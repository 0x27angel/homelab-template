#!/usr/bin/env python3
"""notifyd - the homelab notification policy gateway.

Every machine-originated event enters through POST /emit (or /reconcile for
watchdogs that know their full active set). notifyd owns dedupe, cooldowns,
quiet hours, the daily cap, the digest, and the only write credential for the
two ntfy topics. It is reachable only on the internal `sharednet` Docker
network and publishes only to `http://ntfy:80`.

Endpoints (JSON):
  POST /emit       emit one event
  POST /reconcile  close events a source no longer observes
  POST /close      close one event without superseding its queued digest row
  POST /test       force one test message (bypasses dedupe and cap)
  GET  /stats      volume report (?days=7)
  GET  /health     readiness (database + ntfy)
  GET  /live       liveness

Environment:
  NTFY_URL, NTFY_TOKEN, EMIT_TOKEN, STATE_DB
  CRITICAL_TOPIC, DIGEST_TOPIC, CRITICAL_CAP, DIGEST_ITEMS
  HA_URL, HA_TOKEN, HA_NOTIFY_SERVICE
"""

from __future__ import annotations

import hmac
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# --------------------------------------------------------------------------
# Configuration
# --------------------------------------------------------------------------

SELFTEST = "--selftest" in sys.argv


def _secret(name: str) -> str:
    """Read a required secret at call time so --selftest needs no credential."""
    value = os.environ.get(name)
    if value:
        return value
    if SELFTEST:
        return "selftest"
    raise KeyError(f"{name} is required")


NTFY_URL = os.environ.get("NTFY_URL", "http://ntfy:80").rstrip("/")
DB_PATH = os.environ.get("STATE_DB", "/data/notifyd.db")

CRITICAL_TOPIC = os.environ.get("CRITICAL_TOPIC", "homelab-critical")
DIGEST_TOPIC = os.environ.get("DIGEST_TOPIC", "homelab-digest")
CRITICAL_CAP = int(os.environ.get("CRITICAL_CAP", "6"))
DIGEST_ITEMS = int(os.environ.get("DIGEST_ITEMS", "20"))
DIGEST_MAX_AGE_H = float(os.environ.get("DIGEST_MAX_AGE_HOURS", "26"))
REALERT_AFTER = timedelta(hours=float(os.environ.get("REALERT_HOURS", "6")))
WARNING_REMIND_AFTER = timedelta(hours=float(os.environ.get("WARNING_REMIND_HOURS", "24")))
OVERFLOW_AFTER = timedelta(hours=6)
DIGEST_AT_MINUTES = 7 * 60 + 30  # 07:30 local digest time

HA_URL = os.environ.get("HA_URL", "").rstrip("/")
HA_TOKEN = os.environ.get("HA_TOKEN", "")
HA_SERVICE = os.environ.get("HA_NOTIFY_SERVICE", "notify/phone")

TTL = {
    "critical": timedelta(hours=24),
    "warning": timedelta(hours=72),
    "info": timedelta(hours=72),
}
RANK = {"info": 1, "recovery": 1, "warning": 2, "critical": 3}

# --------------------------------------------------------------------------
# Time. The container deliberately does not depend on tzdata: Pacific time is
# a fixed -8/-7 pair with published DST rules.
# --------------------------------------------------------------------------


_NOW_OVERRIDE: datetime | None = None


def utcnow() -> datetime:
    """Wall clock, unless --selftest has pinned it."""
    if _NOW_OVERRIDE is not None:
        return _NOW_OVERRIDE
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def _nth_sunday_utc(year: int, month: int, nth: int, hour_utc: int) -> datetime:
    first = datetime(year, month, 1, tzinfo=timezone.utc)
    offset = (6 - first.weekday()) % 7
    return first + timedelta(days=offset + 7 * (nth - 1), hours=hour_utc)


def pt_offset(dt: datetime) -> int:
    """-7 during PDT, -8 during PST."""
    year = dt.year
    start = _nth_sunday_utc(year, 3, 2, 10)   # 02:00 PST = 10:00 UTC
    end = _nth_sunday_utc(year, 11, 1, 9)     # 02:00 PDT = 09:00 UTC
    return -7 if start <= dt < end else -8


def pt(dt: datetime) -> datetime:
    return dt.astimezone(timezone(timedelta(hours=pt_offset(dt))))


def pt_minutes(dt: datetime) -> int:
    local = pt(dt)
    return local.hour * 60 + local.minute


def pt_date(dt: datetime) -> str:
    return pt(dt).strftime("%Y-%m-%d")


# --------------------------------------------------------------------------
# Database
# --------------------------------------------------------------------------

DB_LOCK = threading.RLock()
EMIT_LOCK = threading.Lock()
_DB: sqlite3.Connection | None = None


def db() -> sqlite3.Connection:
    """Connect lazily so --selftest can point STATE_DB at a temp file first."""
    global _DB
    if _DB is None:
        _DB = sqlite3.connect(DB_PATH, check_same_thread=False, timeout=20)
        _DB.row_factory = sqlite3.Row
    return _DB


def q(sql: str, args: tuple = ()) -> list[sqlite3.Row]:
    with DB_LOCK:
        cur = db().execute(sql, args)
        rows = cur.fetchall()
        db().commit()
        return rows


def x(sql: str, args: tuple = ()) -> int:
    with DB_LOCK:
        cur = db().execute(sql, args)
        db().commit()
        return int(cur.lastrowid or 0)


def init_db() -> None:
    with DB_LOCK:
        db().executescript(
            """
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS events(
                key TEXT PRIMARY KEY,
                source TEXT NOT NULL,
                severity TEXT NOT NULL,
                state TEXT NOT NULL,
                title TEXT NOT NULL,
                body TEXT NOT NULL DEFAULT '',
                first_seen TEXT NOT NULL,
                last_seen TEXT NOT NULL,
                last_notified TEXT,
                count INTEGER NOT NULL DEFAULT 0,
                count_at_notify INTEGER NOT NULL DEFAULT 0,
                reminded INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS ledger(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts TEXT NOT NULL,
                source TEXT NOT NULL,
                key TEXT NOT NULL,
                severity TEXT NOT NULL,
                action TEXT NOT NULL,
                topic TEXT,
                title TEXT
            );
            CREATE INDEX IF NOT EXISTS ledger_ts ON ledger(ts);
            CREATE TABLE IF NOT EXISTS digest(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts TEXT NOT NULL,
                key TEXT NOT NULL,
                severity TEXT NOT NULL,
                title TEXT NOT NULL,
                body TEXT NOT NULL DEFAULT '',
                kind TEXT NOT NULL DEFAULT 'digest',
                sent INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS outbox(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts TEXT NOT NULL,
                topic TEXT NOT NULL,
                title TEXT NOT NULL,
                body TEXT NOT NULL,
                priority INTEGER NOT NULL,
                tags TEXT NOT NULL DEFAULT '',
                attempts INTEGER NOT NULL DEFAULT 0,
                last_error TEXT,
                sent INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT NOT NULL);
            """
        )
        db().commit()
    _ensure_column("events", "reminded", "INTEGER NOT NULL DEFAULT 0")


def _ensure_column(table: str, column: str, decl: str) -> None:
    """Add a column to a database created by an older version of this file."""
    columns = {row["name"] for row in q(f"PRAGMA table_info({table})")}
    if column not in columns:
        x(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")


def meta_get(key: str) -> str | None:
    rows = q("SELECT v FROM meta WHERE k=?", (key,))
    return rows[0]["v"] if rows else None


def meta_set(key: str, value: str) -> None:
    x("INSERT INTO meta(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (key, value))


# --------------------------------------------------------------------------
# Delivery
# --------------------------------------------------------------------------


def ascii_header(value: str, limit: int = 180) -> str:
    cleaned = " ".join((value or "").split())
    if len(cleaned) > limit:
        cleaned = cleaned[: limit - 3].rstrip() + "..."
    return cleaned.encode("ascii", "replace").decode("ascii")


# --selftest redirects every publish here instead of talking to ntfy.
PUBLISH_SINK: list | None = None


def publish_ntfy(topic: str, title: str, body: str, priority: int, tags: str = "") -> None:
    if PUBLISH_SINK is not None:
        PUBLISH_SINK.append({"topic": topic, "title": title, "body": body,
                             "priority": priority, "tags": tags})
        return
    data = (body or title).encode("utf-8")
    req = urllib.request.Request(f"{NTFY_URL}/{topic}", data=data, method="POST")
    req.add_header("Authorization", f"Bearer {_secret('NTFY_TOKEN')}")
    req.add_header("Title", ascii_header(title))
    req.add_header("Priority", str(priority))
    if tags:
        req.add_header("Tags", tags)
    req.add_header("X-Markdown", "yes")
    with urllib.request.urlopen(req, timeout=10) as resp:
        if resp.status not in (200, 201, 202):
            raise RuntimeError(f"ntfy returned HTTP {resp.status}")


def ha_notify(title: str, body: str) -> bool:
    if not (HA_URL and HA_TOKEN):
        return False
    payload = json.dumps({"title": title, "message": body}).encode("utf-8")
    req = urllib.request.Request(f"{HA_URL}/api/services/{HA_SERVICE}", data=payload, method="POST")
    req.add_header("Authorization", f"Bearer {HA_TOKEN}")
    req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=8) as resp:
        return 200 <= resp.status < 300


def ledger(source: str, key: str, severity: str, action: str, topic: str = "", title: str = "") -> None:
    x(
        "INSERT INTO ledger(ts,source,key,severity,action,topic,title) VALUES(?,?,?,?,?,?,?)",
        (iso(utcnow()), source, key, severity, action, topic, title),
    )


def outbox_add(topic: str, title: str, body: str, priority: int, tags: str) -> None:
    x(
        "INSERT INTO outbox(ts,topic,title,body,priority,tags) VALUES(?,?,?,?,?,?)",
        (iso(utcnow()), topic, title, body, priority, tags),
    )


def touch_notified(ev: dict, now: datetime) -> None:
    ev["last_notified"] = iso(now)
    ev["count_at_notify"] = int(ev["count"])


def deliver_critical(ev: dict, title: str, body: str, now: datetime) -> str:
    window = iso(now - timedelta(hours=24))
    sent = q(
        "SELECT COUNT(*) AS c FROM ledger WHERE action='sent' AND severity='critical' "
        "AND source!='test' AND ts>=?",
        (window,),
    )[0]["c"]

    if sent >= CRITICAL_CAP:
        ledger(ev["source"], ev["key"], "critical", "cap_hold", CRITICAL_TOPIC, title)
        maybe_overflow(now, title)
        touch_notified(ev, now)
        return "cap_hold"

    last_error = ""
    for delay in (0, 1, 3):
        if delay:
            time.sleep(delay)
        try:
            publish_ntfy(CRITICAL_TOPIC, title, body, 5, "rotating_light")
            ledger(ev["source"], ev["key"], "critical", "sent", CRITICAL_TOPIC, title)
            touch_notified(ev, now)
            return "sent"
        except Exception as exc:  # noqa: BLE001 - every transport failure is the same signal
            last_error = f"{type(exc).__name__}: {exc}"

    try:
        if ha_notify(title, body):
            ledger(ev["source"], ev["key"], "critical", "fallback_ha", "home-assistant", title)
            touch_notified(ev, now)
            return "fallback_ha"
    except Exception as exc:  # noqa: BLE001
        last_error = f"{last_error}; ha: {type(exc).__name__}: {exc}"

    outbox_add(CRITICAL_TOPIC, title, body, 5, "rotating_light")
    ledger(ev["source"], ev["key"], "critical", "queued", CRITICAL_TOPIC, title)
    touch_notified(ev, now)
    return "queued"


def maybe_overflow(now: datetime, newest_title: str) -> None:
    last = parse_iso(meta_get("overflow_last"))
    if last and now - last < OVERFLOW_AFTER:
        return
    held = q(
        "SELECT key,title,COUNT(*) AS c FROM ledger WHERE action='cap_hold' "
        "AND ts>=? GROUP BY key,title ORDER BY MAX(id) DESC LIMIT 12",
        (iso(now - OVERFLOW_AFTER),),
    )
    if not held:
        return
    total = sum(int(r["c"]) for r in held)
    lines = [f"The critical topic hit its {CRITICAL_CAP}/24h cap; {total} critical event(s) were held.", ""]
    for row in held:
        lines.append(f"- {row['title']} ({row['c']}x)")
    if newest_title and all(newest_title != row["title"] for row in held):
        lines.append(f"- {newest_title}")
    title = f"Notification cap reached - {total} critical(s) held"
    body = "\n".join(lines)
    try:
        publish_ntfy(CRITICAL_TOPIC, title, body, 5, "rotating_light")
        ledger("notifyd", "plane:cap:overflow", "critical", "overflow_sent", CRITICAL_TOPIC, title)
        meta_set("overflow_last", iso(now))
    except Exception as exc:  # noqa: BLE001
        outbox_add(CRITICAL_TOPIC, title, body, 5, "rotating_light")
        meta_set("overflow_last", iso(now))
        ledger("notifyd", "plane:cap:overflow", "critical", "overflow_queued", CRITICAL_TOPIC, title)
        print(f"overflow publish failed: {exc}", flush=True)


def deliver_digest(ev: dict, title: str, body: str, now: datetime, kind: str = "digest") -> str:
    x(
        "INSERT INTO digest(ts,key,severity,title,body,kind,sent) VALUES(?,?,?,?,?,?,0)",
        (iso(now), ev["key"], ev["severity"], title, body, kind),
    )
    ledger(ev["source"], ev["key"], ev["severity"], "digest_queued", DIGEST_TOPIC, title)
    touch_notified(ev, now)
    return "digest_queued"


# --------------------------------------------------------------------------
# Event policy
# --------------------------------------------------------------------------


def _new_event(source: str, key: str, severity: str, title: str, body: str, now: datetime) -> dict:
    return {
        "key": key,
        "source": source,
        "severity": severity,
        "state": "open",
        "title": title,
        "body": body,
        "first_seen": iso(now),
        "last_seen": iso(now),
        "last_notified": None,
        "count": 0,
        "count_at_notify": 0,
        "reminded": 0,
    }


def _load_event(key: str) -> dict | None:
    rows = q("SELECT * FROM events WHERE key=?", (key,))
    return dict(rows[0]) if rows else None


def _save_event(ev: dict) -> None:
    x(
        """INSERT INTO events(key,source,severity,state,title,body,first_seen,last_seen,
                              last_notified,count,count_at_notify,reminded)
           VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
           ON CONFLICT(key) DO UPDATE SET
             source=excluded.source, severity=excluded.severity, state=excluded.state,
             title=excluded.title, body=excluded.body, last_seen=excluded.last_seen,
             last_notified=excluded.last_notified, count=excluded.count,
             count_at_notify=excluded.count_at_notify, reminded=excluded.reminded""",
        (
            ev["key"], ev["source"], ev["severity"], ev["state"], ev["title"], ev["body"],
            ev["first_seen"], ev["last_seen"], ev["last_notified"], ev["count"],
            ev["count_at_notify"], ev.get("reminded", 0),
        ),
    )


def emit(payload: dict) -> dict:
    source = str(payload.get("source") or "").strip()
    key = str(payload.get("key") or "").strip()
    severity = str(payload.get("severity") or "").strip().lower()
    title = str(payload.get("title") or "").strip()
    # Shoutrrr's JSON template emits `message`, not `body`; accept both so native
    # generic webhooks and host scripts share the same event schema.
    body = str(payload.get("body") or payload.get("message") or "").strip()

    if not source or not key or severity not in {"critical", "warning", "info", "recovery"}:
        raise ValueError("source, key and a valid severity are required")
    if not title:
        raise ValueError("title is required")
    if not key.startswith(source + ":"):
        key = f"{source}:{key}"
    # A key names a subject. When a source needs time bucketing it declares it
    # here and the plane appends the bucket, so the emitter never invents dates.
    bucket = str(payload.get("bucket") or "").strip().lower()
    if bucket:
        if bucket not in ("day", "hour"):
            raise ValueError("bucket must be 'day' or 'hour'")
        stamp = utcnow()
        suffix = stamp.strftime("%Y-%m-%d") if bucket == "day" else stamp.strftime("%Y-%m-%dT%H")
        key = f"{key}:{suffix}"
    if len(body) > 4000:
        body = body[:3997] + "..."

    now = utcnow()
    with EMIT_LOCK:
        ev = _load_event(key)

        if severity == "recovery":
            if not ev or ev["state"] != "open":
                return {"ok": True, "action": "noop"}
            ev["state"] = "closed"
            ev["last_seen"] = iso(now)
            _save_event(ev)
            # A queued warning that recovered before the digest is superseded
            # by the recovery line, not repeated as a stale warning.
            x("UPDATE digest SET sent=1, kind='superseded' WHERE key=? AND sent=0", (key,))
            deliver_digest(ev, f"Recovered: {ev['title']}", body or ev["body"], now, "recovery")
            return {"ok": True, "action": "recovered", "key": key}

        if ev is None or ev["state"] in ("closed", "stale"):
            # `stale` is an expiry annotation, not a terminal state: the next
            # occurrence is a NEW incident, never a suppressed echo of an old one.
            if ev is not None and ev["state"] == "stale":
                ledger(source, key, severity, "revived", "", title)
            ev = _new_event(source, key, severity, title, body, now)
        else:
            escalated = RANK.get(severity, 0) > RANK.get(ev["severity"], 0)
            ev["count"] = int(ev["count"]) + 1
            ev["last_seen"] = iso(now)
            ev["title"] = title
            ev["body"] = body
            if escalated:
                ev["severity"] = severity
                x("UPDATE digest SET sent=1, kind='superseded' WHERE key=? AND sent=0", (key,))
            elif severity == "critical":
                ev["severity"] = "critical"
            else:
                ev["severity"] = max(ev["severity"], severity, key=lambda s: RANK.get(s, 0))

            last = parse_iso(ev["last_notified"])
            due_multiplier = int(ev["count"]) >= max(2, int(ev["count_at_notify"]) * 2)
            due_time = bool(last and now - last >= REALERT_AFTER)
            reminder = (
                ev["severity"] == "warning"
                and not escalated
                and not int(ev.get("reminded") or 0)
                and last is not None
                and now - last >= WARNING_REMIND_AFTER
            )
            if reminder:
                ev["reminded"] = 1
                _save_event(ev)
                deliver_digest(ev, f"Reminder: {title}", body or ev["body"], now)
                ledger(source, key, ev["severity"], "reminded", DIGEST_TOPIC, title)
                return {"ok": True, "action": "reminded", "key": key, "count": ev["count"]}
            if not escalated and not (due_multiplier and due_time and ev["severity"] == "critical"):
                _save_event(ev)
                ledger(source, key, ev["severity"], "suppressed", "", title)
                return {
                    "ok": True,
                    "action": "suppressed",
                    "key": key,
                    "count": ev["count"],
                }

        ev["state"] = "open"
        ev["count"] = max(1, int(ev["count"]))

        if ev["severity"] == "critical":
            action = deliver_critical(ev, title, body or title, now)
        else:
            action = deliver_digest(ev, title, body, now)

        _save_event(ev)
        return {"ok": True, "action": action, "key": key, "count": ev["count"]}


def reconcile(payload: dict) -> dict:
    source = str(payload.get("source") or "").strip()
    keys = payload.get("keys") or []
    if not source or not isinstance(keys, list):
        raise ValueError("source and keys[] are required")
    active = {str(k) for k in keys}
    now = utcnow()
    closed = []
    with EMIT_LOCK:
        rows = q("SELECT * FROM events WHERE source=? AND state='open'", (source,))
        for row in rows:
            ev = dict(row)
            if ev["key"] in active:
                continue
            ev["state"] = "closed"
            ev["last_seen"] = iso(now)
            _save_event(ev)
            x("UPDATE digest SET sent=1, kind='superseded' WHERE key=? AND sent=0", (ev["key"],))
            if ev["last_notified"]:
                deliver_digest(ev, f"Recovered: {ev['title']}", ev["body"], now, "recovery")
            closed.append(ev["key"])
    return {"ok": True, "closed": closed}


def close_event(payload: dict) -> dict:
    """Close one event on the emitter's word.

    Unlike `recovery`, a close never supersedes a queued digest row: a report
    emitter emits and closes in the same run to get exactly one line per cycle.
    """
    source = str(payload.get("source") or "").strip()
    key = str(payload.get("key") or "").strip()
    if not source or not key:
        raise ValueError("source and key are required")
    if not key.startswith(source + ":"):
        key = f"{source}:{key}"
    now = utcnow()
    with EMIT_LOCK:
        ev = _load_event(key)
        if not ev or ev["state"] == "closed":
            return {"ok": True, "action": "noop"}
        ev["state"] = "closed"
        ev["last_seen"] = iso(now)
        _save_event(ev)
        ledger(source, key, ev["severity"], "closed", "", ev["title"])
    return {"ok": True, "action": "closed", "key": key}


def force_test(payload: dict) -> dict:
    severity = str(payload.get("severity") or "critical").lower()
    if severity not in {"critical", "warning", "info"}:
        raise ValueError("severity must be critical, warning or info")
    title = str(payload.get("title") or f"Test {severity} notification").strip()
    body = str(payload.get("body") or f"notifyd test at {iso(utcnow())}").strip()
    topic = CRITICAL_TOPIC if severity == "critical" else DIGEST_TOPIC
    priority = 5 if severity == "critical" else 3
    tags = "rotating_light" if severity == "critical" else "information_source"
    publish_ntfy(topic, title, body, priority, tags)
    ledger("test", f"test:{uuid.uuid4().hex[:8]}", severity, "sent", topic, title)
    return {"ok": True, "topic": topic, "severity": severity, "title": title}


# --------------------------------------------------------------------------
# Background loops
# --------------------------------------------------------------------------


def digest_batch(now: datetime) -> list[sqlite3.Row]:
    """Unsent digest rows — recoveries INCLUDED — with rows too old to be useful aged out.

    Recoveries queue as `kind='recovery'` (see deliver_digest) and the digest used to
    select `kind='digest'` only, so every recovery since 2026-11-07 was queued, never
    delivered and never marked sent (19 dead letters by 2026-11-10). Age out anything
    older than DIGEST_MAX_AGE_H first: a backlog must not dump days of stale
    "Recovered:" lines into one morning digest.
    """
    stale_before = iso(now - timedelta(hours=DIGEST_MAX_AGE_H))
    x("UPDATE digest SET sent=1, kind='superseded' WHERE sent=0 AND ts < ?", (stale_before,))
    return q("SELECT * FROM digest WHERE sent=0 ORDER BY id LIMIT 200")


def digest_loop() -> None:
    while True:
        try:
            now = utcnow()
            today = pt_date(now)
            if pt_minutes(now) >= DIGEST_AT_MINUTES and meta_get("last_digest_date") != today:
                rows = digest_batch(now)
                if rows:
                    shown = rows[:DIGEST_ITEMS]
                    lines = [f"Homelab digest - {today}", ""]
                    for row in shown:
                        lines.append(f"[{row['severity']}] {row['title']}")
                        if row["body"]:
                            snippet = " ".join(row["body"].split())
                            lines.append(f"  {snippet[:280]}")
                    if len(rows) > len(shown):
                        lines.append(f"...and {len(rows) - len(shown)} more item(s) in the ledger.")
                    body = "\n".join(lines)
                    title = f"Homelab digest - {today} ({len(rows)} item(s))"
                    try:
                        publish_ntfy(DIGEST_TOPIC, title, body, 3, "information_source")
                        x(
                            "UPDATE digest SET sent=1 WHERE id IN (%s)"
                            % ",".join("?" for _ in shown),
                            tuple(row["id"] for row in shown),
                        )
                        ledger("notifyd", "plane:digest", "info", "sent", DIGEST_TOPIC, title)
                    except Exception as exc:  # noqa: BLE001
                        print(f"digest publish failed: {exc}", flush=True)
                else:
                    meta_set("last_digest_date", today)
        except Exception as exc:  # noqa: BLE001 - one bad digest must not kill the loop
            print(f"digest loop error: {exc}", flush=True)
        time.sleep(30)


def outbox_loop() -> None:
    while True:
        try:
            rows = q("SELECT * FROM outbox WHERE sent=0 ORDER BY id LIMIT 25")
            for row in rows:
                try:
                    publish_ntfy(row["topic"], row["title"], row["body"], int(row["priority"]), row["tags"])
                    x("UPDATE outbox SET sent=1, last_error=NULL WHERE id=?", (row["id"],))
                    ledger("notifyd", f"outbox:{row['id']}", "critical" if row["priority"] >= 5 else "info",
                           "outbox_sent", row["topic"], row["title"])
                    continue
                except Exception as exc:  # noqa: BLE001
                    attempts = int(row["attempts"]) + 1
                    last_error = f"{type(exc).__name__}: {exc}"
                    x("UPDATE outbox SET attempts=?, last_error=? WHERE id=?", (attempts, last_error, row["id"]))
                    if row["priority"] >= 5 and attempts >= 3:
                        try:
                            if ha_notify(row["title"], row["body"]):
                                x("UPDATE outbox SET sent=1 WHERE id=?", (row["id"],))
                                ledger("notifyd", f"outbox:{row['id']}", "critical",
                                       "fallback_ha", "home-assistant", row["title"])
                        except Exception:  # noqa: BLE001
                            pass
                    if row["priority"] < 5 and attempts >= 10:
                        x("UPDATE outbox SET sent=1 WHERE id=?", (row["id"],))
                        ledger("notifyd", f"outbox:{row['id']}", "info", "dropped_stale",
                               row["topic"], row["title"])
        except Exception as exc:  # noqa: BLE001
            print(f"outbox loop error: {exc}", flush=True)
        time.sleep(60)


def expire_once(now: datetime) -> None:
    rows = q("SELECT * FROM events WHERE state='open'")
    for row in rows:
        ev = dict(row)
        seen = parse_iso(ev["last_seen"])
        ttl = TTL.get(ev["severity"], timedelta(hours=72))
        if seen and now - seen > ttl:
            ev["state"] = "stale"
            _save_event(ev)
            ledger(ev["source"], ev["key"], ev["severity"], "stale", "", ev["title"])


def expire_loop() -> None:
    while True:
        try:
            expire_once(utcnow())
        except Exception as exc:  # noqa: BLE001
            print(f"expire loop error: {exc}", flush=True)
        time.sleep(600)


# --------------------------------------------------------------------------
# HTTP
# --------------------------------------------------------------------------


class Handler(BaseHTTPRequestHandler):
    server_version = "notifyd/1.0"

    def log_message(self, format: str, *args) -> None:  # noqa: A003
        print(f"{self.client_address[0]} {format % args}", flush=True)

    def _send(self, code: int, payload: dict) -> None:
        raw = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _authed(self) -> bool:
        got = self.headers.get("X-Emit-Token", "")
        return bool(got) and hmac.compare_digest(got, _secret("EMIT_TOKEN"))

    def _body(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0 or length > 65536:
            raise ValueError("invalid body length")
        raw = self.rfile.read(length)
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("body must be a JSON object")
        return data

    def do_GET(self) -> None:  # noqa: N802
        path = self.path.split("?", 1)[0]
        if path == "/live":
            return self._send(200, {"ok": True})
        if path == "/health":
            ok_db = True
            ok_ntfy = False
            try:
                q("SELECT 1")
            except Exception:  # noqa: BLE001
                ok_db = False
            try:
                with urllib.request.urlopen(f"{NTFY_URL}/v1/health", timeout=3) as resp:
                    ok_ntfy = resp.status == 200
            except Exception:  # noqa: BLE001
                ok_ntfy = False
            code = 200 if (ok_db and ok_ntfy) else 503
            return self._send(code, {"ok": ok_db and ok_ntfy, "db": ok_db, "ntfy": ok_ntfy})
        if path == "/stats":
            if not self._authed():
                return self._send(401, {"ok": False, "error": "unauthorized"})
            try:
                days = int((self.path.split("days=", 1)[1].split("&", 1)[0]) if "days=" in self.path else "7")
            except ValueError:
                days = 7
            days = max(1, min(days, 90))
            cutoff = iso(utcnow() - timedelta(days=days))
            rows = q("SELECT ts,source,key,severity,action,topic,title FROM ledger WHERE ts>=? ORDER BY id", (cutoff,))
            by_day: dict[str, dict] = {}
            actions: dict[str, int] = {}
            keys: dict[str, int] = {}
            for row in rows:
                day = pt_date(datetime.fromisoformat(row["ts"]))
                bucket = by_day.setdefault(day, {"critical": 0, "digest": 0, "suppressed": 0, "cap_hold": 0, "recovery": 0})
                if row["action"] == "sent" and row["severity"] == "critical":
                    bucket["critical"] += 1
                elif row["action"] in ("sent", "digest_queued") and row["topic"] == DIGEST_TOPIC:
                    bucket["digest"] += 1
                elif row["action"] == "suppressed":
                    bucket["suppressed"] += 1
                elif row["action"] == "cap_hold":
                    bucket["cap_hold"] += 1
                elif row["action"] == "recovered":
                    bucket["recovery"] += 1
                actions[row["action"]] = actions.get(row["action"], 0) + 1
                keys[row["key"]] = keys.get(row["key"], 0) + 1
            return self._send(200, {
                "ok": True,
                "days": days,
                "by_day": [{"date": d, **v} for d, v in sorted(by_day.items())],
                "actions": actions,
                "top_keys": sorted(keys.items(), key=lambda kv: kv[1], reverse=True)[:15],
            })
        return self._send(404, {"ok": False, "error": "not found"})

    def do_POST(self) -> None:  # noqa: N802
        path = self.path.split("?", 1)[0]
        if path not in ("/emit", "/reconcile", "/close", "/test"):
            return self._send(404, {"ok": False, "error": "not found"})
        if not self._authed():
            return self._send(401, {"ok": False, "error": "unauthorized"})
        try:
            payload = self._body()
            if path == "/emit":
                result = emit(payload)
            elif path == "/reconcile":
                result = reconcile(payload)
            elif path == "/close":
                result = close_event(payload)
            else:
                result = force_test(payload)
            return self._send(200, result)
        except ValueError as exc:
            print(f"emit rejected: {exc}", flush=True)
            return self._send(400, {"ok": False, "error": str(exc)})
        except Exception as exc:  # noqa: BLE001
            print(f"request error: {type(exc).__name__}: {exc}", flush=True)
            return self._send(500, {"ok": False, "error": f"{type(exc).__name__}: {exc}"})


def selftest() -> None:
    """Drive the lifecycle state machine against a temp DB with no network."""
    global DB_PATH, HA_URL, HA_TOKEN, PUBLISH_SINK, _NOW_OVERRIDE
    tmp = tempfile.mkdtemp(prefix="notifyd-selftest-")
    try:
        DB_PATH = os.path.join(tmp, "selftest.db")
        HA_URL = ""
        HA_TOKEN = ""
        PUBLISH_SINK = []
        init_db()

        base = datetime(2026, 11, 7, 12, 0, tzinfo=timezone.utc)
        checks = 0

        def at(hours: float) -> None:
            global _NOW_OVERRIDE
            _NOW_OVERRIDE = base + timedelta(hours=hours)

        def ok(cond: bool, msg: str) -> None:
            nonlocal checks
            checks += 1
            if not cond:
                raise AssertionError(msg)

        def ev(key: str) -> dict | None:
            return _load_event(key)

        def actions(key: str) -> list[str]:
            return [r["action"] for r in q("SELECT action FROM ledger WHERE key=? ORDER BY id", (key,))]

        # open, then suppress a repeat
        at(0)
        r = emit({"source": "t", "key": "w1", "severity": "warning", "title": "W1", "body": "b"})
        ok(r["action"] == "digest_queued", f"first warning should queue: {r}")
        r = emit({"source": "t", "key": "w1", "severity": "warning", "title": "W1", "body": "b"})
        ok(r["action"] == "suppressed", f"repeat should suppress: {r}")

        # expire, then revive as a NEW incident
        at(73)
        expire_once(_NOW_OVERRIDE)
        ok(ev("t:w1")["state"] == "stale", "warning should be stale after 72h")
        r = emit({"source": "t", "key": "w1", "severity": "warning", "title": "W1 again", "body": "b"})
        ok(r["action"] == "digest_queued", f"stale key must revive: {r}")
        ok(int(ev("t:w1")["count"]) == 1, "revived incident starts at count 1")
        ok("revived" in actions("t:w1"), "revival must be ledgered")

        # warning reminds exactly once at 24h
        at(200)
        emit({"source": "t", "key": "w2", "severity": "warning", "title": "W2", "body": "b"})
        at(224)
        r = emit({"source": "t", "key": "w2", "severity": "warning", "title": "W2", "body": "b"})
        ok(r["action"] == "reminded", f"warning should remind at 24h: {r}")
        at(250)
        r = emit({"source": "t", "key": "w2", "severity": "warning", "title": "W2", "body": "b"})
        ok(r["action"] == "suppressed", f"warning must remind only once: {r}")

        # day bucket rolls the key over
        at(300)
        r = emit({"source": "t", "key": "burst", "severity": "info", "title": "B", "bucket": "day"})
        first = r["key"]
        expected_day = (base + timedelta(hours=300)).strftime("%Y-%m-%d")
        ok(first.endswith(expected_day), f"day bucket should suffix the UTC date {expected_day}: {first}")
        at(324)
        r = emit({"source": "t", "key": "burst", "severity": "info", "title": "B", "bucket": "day"})
        ok(r["key"] != first, "next day must be a distinct key")
        ok(r["action"] == "digest_queued", "new bucket is a new incident")

        # close keeps the queued digest row; recovery on closed is a noop
        at(400)
        emit({"source": "t", "key": "c1", "severity": "warning", "title": "C1", "body": "b"})
        r = close_event({"source": "t", "key": "c1"})
        ok(r["action"] == "closed", f"close should close: {r}")
        ok(ev("t:c1")["state"] == "closed", "event must be closed")
        row = q("SELECT sent FROM digest WHERE key='t:c1' AND kind='digest' ORDER BY id DESC")[0]
        ok(int(row["sent"]) == 0, "close must not supersede the queued digest row")
        r = emit({"source": "t", "key": "c1", "severity": "recovery", "title": "C1"})
        ok(r["action"] == "noop", "recovery on a closed event is a noop")

        # critical keeps its 2x/6h rule
        at(500)
        emit({"source": "t", "key": "k1", "severity": "critical", "title": "K1", "body": "b"})
        at(507)
        r = emit({"source": "t", "key": "k1", "severity": "critical", "title": "K1", "body": "b"})
        ok(r["action"] == "sent", f"critical should re-alert at 2x/6h: {r}")
        at(509)
        r = emit({"source": "t", "key": "k1", "severity": "critical", "title": "K1", "body": "b"})
        ok(r["action"] == "suppressed", f"critical must not spam: {r}")

        # recovery supersedes a queued warning
        at(600)
        emit({"source": "t", "key": "r1", "severity": "warning", "title": "R1", "body": "b"})
        emit({"source": "t", "key": "r1", "severity": "recovery", "title": "R1", "body": "ok"})
        kinds = [row["kind"] for row in q("SELECT kind FROM digest WHERE key='t:r1'")]
        ok("recovery" in kinds, f"recovery should queue a recovery line: {kinds}")
        rows_ = q("SELECT sent,kind FROM digest WHERE key='t:r1' ORDER BY id")
        ok(len(rows_) >= 2, f"recovery should add a line: {[dict(r) for r in rows_]}")
        ok(int(rows_[0]["sent"]) == 1 and rows_[0]["kind"] == "superseded",
           f"queued warning must be superseded by recovery: {dict(rows_[0])}")

        # digest batch: recoveries are INCLUDED and stale rows are aged out (cron 2026-11-10)
        at(620)
        now_ = _NOW_OVERRIDE or utcnow()
        emit({"source": "t", "key": "d1", "severity": "warning", "title": "D1", "body": "b"})
        emit({"source": "t", "key": "d1", "severity": "recovery", "title": "R: D1", "body": "ok"})
        rows_ = digest_batch(now_)
        kinds_ = {r["kind"] for r in rows_}
        ok("recovery" in kinds_, f"digest batch must include recovery rows: {sorted(kinds_)}")
        emit({"source": "t", "key": "d2", "severity": "warning", "title": "D2", "body": "b"})
        rows_ = digest_batch(now_)
        ok(any(r["key"] == "t:d2" and r["kind"] == "digest" for r in rows_),
           "digest batch must still include ordinary digest rows")
        x("UPDATE digest SET ts=? WHERE key='t:d1' AND kind='recovery'",
          (iso(now_ - timedelta(hours=DIGEST_MAX_AGE_H + 1)),))
        rows_ = digest_batch(now_)
        ok(not any(r["key"] == "t:d1" and r["kind"] == "recovery" for r in rows_),
           "a recovery older than the window must not be printed")
        aged = q("SELECT sent FROM digest WHERE key='t:d1' AND kind='superseded'")
        ok(bool(aged) and int(aged[0]["sent"]) == 1,
           f"aged-out row must be marked sent/superseded: {[dict(a) for a in aged]}")

        ok(any(p["topic"] == "homelab-critical" for p in PUBLISH_SINK), "critical publish reaches ntfy sink")
        print(f"notifyd --selftest: {checks} checks passed")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main() -> None:
    if "--selftest" in sys.argv:
        selftest()
        return
    init_db()
    threading.Thread(target=digest_loop, daemon=True).start()
    threading.Thread(target=outbox_loop, daemon=True).start()
    threading.Thread(target=expire_loop, daemon=True).start()
    server = ThreadingHTTPServer(("0.0.0.0", 8080), Handler)
    server.daemon_threads = True
    print("notifyd listening on :8080", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
