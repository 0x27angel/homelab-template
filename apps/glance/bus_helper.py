#!/usr/bin/env python3
"""bus-helper: next-bus predictions for a configured transit route and stop poles.

Combines TransLink static GTFS (schedule baseline) with the GTFS-RT V3 trip
updates feed (live delay overlay). Pure stdlib — includes a minimal protobuf
wire-format decoder for the GTFS-RT FeedMessage schema, so no pip deps.

Feeds (TransLink GTFS-RT V3, RTTI API retired 2024-12-03):
  - realtime:  https://gtfsapi.translink.ca/v3/gtfsrealtime?apikey=KEY
  - static:    https://gtfs-static.translink.ca/gtfs/google_transit.zip

Config (env):
  TRANSLINK_API_KEY  required
  ROUTE_SHORT_NAME   required — transit route short name
  STOP_POLES         required — comma list of stop pole codes
  POLL_INTERVAL_S    default 30
  HTTP_PORT          default 8788
"""
import csv
import io
import json
import os
import re
import threading
import time
import zipfile

from helper_common import HelperHandler, http_get, make_server

RT_URL = os.environ.get("RT_URL", "https://gtfsapi.translink.ca/v3/gtfsrealtime")
GTFS_URL = os.environ.get("GTFS_URL", "https://gtfs-static.translink.ca/gtfs/google_transit.zip")
API_KEY = os.environ.get("TRANSLINK_API_KEY", "")
ROUTE_SHORT = os.environ.get("ROUTE_SHORT_NAME", "").strip()
STOP_POLES = [s.strip() for s in os.environ.get("STOP_POLES", "").split(",") if s.strip()]
POLL_INTERVAL_S = int(os.environ.get("POLL_INTERVAL_S", "30"))
HTTP_PORT = int(os.environ.get("HTTP_PORT", "8788"))
CACHE_DIR = os.environ.get("CACHE_DIR", "/tmp")
GTFS_ZIP_PATH = os.path.join(CACHE_DIR, "gtfs.zip")
GTFS_CACHE_PATH = os.path.join(CACHE_DIR, "bus_gtfs_cache.json")

MAX_ROWS = 3
ALERTS_URL = os.environ.get("ALERTS_URL", "https://gtfsapi.translink.ca/v3/gtfsalerts")
FEED_STALE_S = 15 * 60
ALERT_POLL_EVERY = 10  # every Nth rt poll, fetch alerts (10 * 30s = 5 min)
EXTRA_ALERT_ROUTES = [s.strip() for s in os.environ.get("EXTRA_ALERT_ROUTES", "").split(",") if s.strip()]

# ---------------------------------------------------------------------------
# minimal protobuf wire-format helpers (GTFS-RT v2 schema subset)
# ---------------------------------------------------------------------------

def _varint(b, i):
    r = 0
    shift = 0
    while True:
        x = b[i]
        i += 1
        r |= (x & 0x7F) << shift
        if x < 0x80:
            return r, i
        shift += 7


def _fields(b):
    """Yield (field_number, wire_type, value) for a serialized message."""
    i, n = 0, len(b)
    while i < n:
        tag, i = _varint(b, i)
        fnum, wt = tag >> 3, tag & 7
        if wt == 0:
            v, i = _varint(b, i)
        elif wt == 2:
            ln, i = _varint(b, i)
            v = b[i:i + ln]
            i += ln
        elif wt == 1:
            v = b[i:i + 8]
            i += 8
        elif wt == 5:
            v = b[i:i + 4]
            i += 4
        else:
            break
        yield fnum, wt, v


def _s64(v):
    if v >= 1 << 63:
        v -= 1 << 64
    return v


def _s(v):
    return v.decode("utf-8", errors="replace") if isinstance(v, bytes) else v


def _get(fields, n):
    for f, wt, v in fields:
        if f == n:
            return v
    return None


# ---------------------------------------------------------------------------
# GTFS-RT feed parsing
# ---------------------------------------------------------------------------

def parse_feed(data, route_ids):
    """Return (updates, canceled_set, feed_ts, trip_stops).

    updates:    {(trip_id, stop_id): (arrival_epoch_or_None, delay_or_None)}
    trip_stops: {trip_id: [(stop_id, stop_sequence, arr_epoch_or_None), ...]}
    """
    updates = {}
    canceled = set()
    trip_stops = {}
    feed_ts = None
    for f, wt, v in _fields(data):
        if f == 1:  # FeedHeader
            for hf, hwt, hv in _fields(v):
                if hf == 4:
                    feed_ts = hv
        elif f == 2:  # FeedEntity
            trip_update = None
            for ef, ewt, ev in _fields(v):
                if ef == 3:
                    trip_update = ev
            if trip_update is None:
                continue
            trip_id = route_id = None
            trip_canceled = False
            stop_updates = []
            stop_list = []
            for tf, twt, tv in _fields(trip_update):
                if tf == 1:  # TripDescriptor
                    for qf, qwt, qv in _fields(tv):
                        if qf == 1:
                            trip_id = _s(qv)
                        elif qf == 4:
                            if qv == 1:  # CANCELED
                                trip_canceled = True
                        elif qf == 5:
                            route_id = _s(qv)
                elif tf == 2:  # StopTimeUpdate
                    stop_id = None
                    seq = None
                    arr_t = arr_d = dep_t = dep_d = None
                    for sf, swt, sv in _fields(tv):
                        if sf == 1:
                            seq = sv
                        elif sf == 2:  # arrival StopTimeEvent
                            for af, awt, av in _fields(sv):
                                if af == 1:
                                    arr_d = _s64(av)
                                elif af == 2:
                                    arr_t = _s64(av)
                        elif sf == 3:  # departure StopTimeEvent
                            for af, awt, av in _fields(sv):
                                if af == 1:
                                    dep_d = _s64(av)
                                elif af == 2:
                                    dep_t = _s64(av)
                        elif sf == 4:
                            stop_id = _s(sv)
                    if trip_id and stop_id:
                        stop_updates.append((stop_id, arr_t, arr_d, dep_t, dep_d))
                        stop_list.append((stop_id, seq, arr_t if arr_t is not None else dep_t))
            if trip_id is None:
                continue
            if route_id not in route_ids:
                continue
            if trip_canceled:
                canceled.add(trip_id)
            for stop_id, arr_t, arr_d, dep_t, dep_d in stop_updates:
                t = arr_t if arr_t is not None else dep_t
                d = arr_d if arr_d is not None else dep_d
                updates[(trip_id, stop_id)] = (t, d)
            trip_stops[trip_id] = stop_list
    return updates, canceled, feed_ts, trip_stops


# ---------------------------------------------------------------------------
# static GTFS schedule
# ---------------------------------------------------------------------------

def _download_gtfs():
    data = http_get(GTFS_URL, headers={"User-Agent": "bus-helper/1.0"}, timeout=120)
    tmp = GTFS_ZIP_PATH + ".part"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, GTFS_ZIP_PATH)
    return GTFS_ZIP_PATH


def _load_zip():
    if os.path.exists(GTFS_ZIP_PATH):
        age = time.time() - os.path.getmtime(GTFS_ZIP_PATH)
        if age < 48 * 3600:
            return GTFS_ZIP_PATH
    for attempt in range(3):
        try:
            return _download_gtfs()
        except Exception as e:
            if attempt == 2:
                raise
            time.sleep(2 * (attempt + 1))
    raise RuntimeError("gtfs download failed")


def build_schedule():
    """Return dict: {stop_id: [(arr_sec, trip_id, direction_id, headsign), ...]}"""
    zip_path = _load_zip()
    z = zipfile.ZipFile(zip_path)

    def read(name):
        return io.TextIOWrapper(z.open(name), encoding="utf-8-sig")

    # routes: short_name -> route_id(s)
    route_ids = set()
    with read("routes.txt") as f:
        for r in csv.DictReader(f):
            if r.get("route_short_name") == ROUTE_SHORT:
                route_ids.add(r["route_id"])
    if not route_ids:
        raise RuntimeError("route short name %r not found in GTFS" % ROUTE_SHORT)

    # stops: pole stop_code -> stop_id
    pole_to_stop = {}
    stop_names = {}
    with read("stops.txt") as f:
        for s in csv.DictReader(f):
            code = s.get("stop_code") or ""
            if code in STOP_POLES:
                pole_to_stop[code] = s["stop_id"]
            stop_names[s["stop_id"]] = s.get("stop_name", "")
    target_stops = set(pole_to_stop.values())
    if not target_stops:
        raise RuntimeError("none of %r found in GTFS stops" % STOP_POLES)

    # calendar: which service_ids run today (local date)
    today = time.strftime("%Y%m%d")
    wd = time.strftime("%A").lower()
    active = set()
    with read("calendar.txt") as f:
        for c in csv.DictReader(f):
            if c["start_date"] <= today <= c["end_date"] and c.get(wd) == "1":
                active.add(c["service_id"])
    with read("calendar_dates.txt") as f:
        for c in csv.DictReader(f):
            if c["date"] == today:
                if c["exception_type"] == "1":
                    active.add(c["service_id"])
                else:
                    active.discard(c["service_id"])

    # trips: route + active service
    trips = {}
    with read("trips.txt") as f:
        for t in csv.DictReader(f):
            if t["route_id"] in route_ids and t.get("service_id") in active:
                trips[t["trip_id"]] = (t.get("direction_id", ""), t.get("trip_headsign", ""))

    # stop_times: stream (large file) -> per-stop sorted schedule
    sched = {}
    with z.open("stop_times.txt") as raw:
        f = io.TextIOWrapper(raw, encoding="utf-8-sig")
        rdr = csv.reader(f)
        try:
            header = next(rdr)
        except StopIteration:
            header = []
        idx = {name: i for i, name in enumerate(header)}
        ti, si, at = idx["trip_id"], idx["stop_id"], idx["arrival_time"]
        di = idx.get("departure_time")
        for row in rdr:
            tid = row[ti]
            if tid not in trips:
                continue
            if row[si] not in target_stops:
                continue
            a = row[at]
            if not a and di is not None:
                a = row[di]
            if not a:
                continue
            try:
                h, m, s = a.split(":")
                sec = int(h) * 3600 + int(m) * 60 + int(s)
            except ValueError:
                continue
            d, hs = trips[tid]
            sched.setdefault(row[si], []).append((sec, tid, d, hs))

    for k in sched:
        sched[k].sort()

    meta = {"date": today, "route_ids": sorted(route_ids)}
    for code in STOP_POLES:
        sid = pole_to_stop[code]
        meta[code] = {"stop_id": sid, "name": stop_names.get(sid, "")}
    return sched, meta


def parse_alerts(data, route_ids):
    """Return list of alert texts relevant to the target routes."""
    texts = []
    for f, wt, v in _fields(data):
        if f != 2:  # FeedEntity
            continue
        alert = None
        for ef, ewt, ev in _fields(v):
            if ef == 5:
                alert = ev
        if alert is None:
            continue
        match = False
        header = desc = None
        for af, awt, av in _fields(alert):
            if af == 5:  # informed_entity
                for sf, swt, sv in _fields(av):
                    if sf == 2:  # route_id
                        rid = _s(sv)
                        if rid in route_ids or rid == ROUTE_SHORT or rid in EXTRA_ALERT_ROUTES:
                            match = True
            elif af == 10:  # header_text
                for tf, twt, tv in _fields(av):
                    if tf == 1:
                        header = _s(tv)
            elif af == 11:  # description_text
                for tf, twt, tv in _fields(av):
                    if tf == 1:
                        desc = _s(tv)
        if match:
            texts.append(header or desc or "")
    return [t for t in texts if t]


def clean_alert_text(text):
    """Strip TransLink internal codes and locale artifacts for display."""
    t = text.strip()
    t = re.sub(r"^[a-zA-Z]?\d{2,3}\s+", "", t)          # "y112 " / "z112 " trip-code prefix
    t = re.sub(r"\.(en|fr)\s*$", "", t)                 # trailing locale suffix glued to last word
    t = t.replace("@ Bay", "at Bay")                    # "@ Bay 10" -> "at Bay 10"
    def _to24(m):
        h, mi, ap = int(m.group(1)), m.group(2), m.group(3).lower()
        if ap == "pm" and h != 12:
            h += 12
        elif ap == "am" and h == 12:
            h = 0
        return "at %02d:%02d" % (h, int(mi))
    t = re.sub(r"\bat\s+(\d{1,2}):(\d{2})\s*([ap]m)\b", _to24, t)
    return t


def alert_is_stale(text, now=None):
    """True if the alert references a trip time that has already passed."""
    m = re.search(r"\bat\s+(\d{1,2}):(\d{2})\b", text)
    if not m:
        return False
    h, mi = int(m.group(1)), int(m.group(2))
    now = time.time() if now is None else now
    lt = time.localtime(now)
    trip_epoch = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, h, mi, 0, 0, 0, -1))
    return trip_epoch < now - 120


# ---------------------------------------------------------------------------
# state
# ---------------------------------------------------------------------------

lock = threading.Lock()
STATE = {
    "sched": {},          # stop_id -> [(arr_sec, trip_id, dir, headsign)]
    "meta": {},           # date, route_ids, pole mapping
    "rt": {},             # (trip_id, stop_id) -> (epoch, delay)
    "trip_stops": {},     # trip_id -> [(stop_id, seq, arr_epoch_or_None)]
    "canceled": set(),
    "feed_ts": None,
    "alerts": [],
    "ready": False,
    "error": "",
}


def _tod_to_epoch(sec):
    lt = time.localtime()
    day = sec // 86400
    tod = sec % 86400
    h, m, s = tod // 3600, (tod // 60) % 60, tod % 60
    st = time.struct_time((lt.tm_year, lt.tm_mon, lt.tm_mday + day, h, m, s, 0, 0, -1))
    return time.mktime(st)


def _save_cache(sched, meta):
    try:
        with open(GTFS_CACHE_PATH, "w") as f:
            json.dump({"date": meta["date"], "sched": sched}, f)
    except Exception:
        pass


def _load_cache():
    try:
        with open(GTFS_CACHE_PATH) as f:
            data = json.load(f)
        if data.get("date") == time.strftime("%Y%m%d"):
            return data["sched"]
    except Exception:
        pass
    return None


def init_static():
    try:
        cached = _load_cache()
        if cached is not None:
            with lock:
                STATE["sched"] = {k: [tuple(x) for x in v] for k, v in cached.items()}
                STATE["meta"] = {"date": time.strftime("%Y%m%d"), "cached": True}
                STATE["ready"] = True
            return
        sched, meta = build_schedule()
        with lock:
            STATE["sched"] = sched
            STATE["meta"] = meta
            STATE["ready"] = True
        _save_cache({k: [list(x) for x in v] for k, v in sched.items()}, meta)
    except Exception as e:
        with lock:
            STATE["error"] = "static: %s" % e


def rt_loop():
    poll = 0
    while True:
        poll += 1
        try:
            route_ids = set(STATE["meta"].get("route_ids", []))
            if API_KEY and route_ids:
                url = "%s?apikey=%s" % (RT_URL, API_KEY)
                data = http_get(url, headers={"User-Agent": "bus-helper/1.0"}, timeout=20)
                updates, canceled, feed_ts, trip_stops = parse_feed(data, route_ids)
                with lock:
                    STATE["rt"] = updates
                    STATE["trip_stops"] = trip_stops
                    STATE["canceled"] = canceled
                    STATE["feed_ts"] = feed_ts
            if poll % ALERT_POLL_EVERY == 0 and API_KEY:
                try:
                    url = "%s?apikey=%s" % (ALERTS_URL, API_KEY)
                    adata = http_get(url, headers={"User-Agent": "bus-helper/1.0"}, timeout=20)
                    alerts = parse_alerts(adata, route_ids)
                    with lock:
                        STATE["alerts"] = alerts
                except Exception:
                    pass
        except Exception as e:
            with lock:
                STATE["error"] = "rt: %s" % e
        time.sleep(POLL_INTERVAL_S)


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------

def compute_stop(stop_id, limit=MAX_ROWS):
    now = time.time()
    lt = time.localtime(now)
    now_tod = lt.tm_hour * 3600 + lt.tm_min * 60 + lt.tm_sec
    sched = STATE["sched"].get(stop_id, [])
    with lock:
        rt = dict(STATE["rt"])
        canceled = set(STATE["canceled"])
        trip_stops = dict(STATE["trip_stops"])
    last_arr = sched[-1][0] if sched else None
    rows = []
    for arr_sec, tid, dir_id, hs in sched:
        if arr_sec < now_tod - 120:
            continue
        if tid in canceled:
            continue
        sched_epoch = _tod_to_epoch(arr_sec)
        pred_epoch = sched_epoch
        u = rt.get((tid, stop_id))
        status = "on_time"
        stops_away = None
        if u:
            t_e, d = u
            if t_e is not None:
                pred_epoch = t_e
            elif d is not None:
                pred_epoch = sched_epoch + d
            diff = pred_epoch - sched_epoch
            status = "on_time" if abs(diff) <= 60 else ("late" if diff > 0 else "early")
            # how many stops until it reaches us (from live stop sequence)
            ts = trip_stops.get(tid)
            if ts:
                our_seq = next((seq for sid2, seq, _ in ts if sid2 == stop_id), None)
                passed = max((seq for sid2, seq, t in ts if t is not None and t < now),
                             default=None)
                if our_seq is not None and passed is not None and our_seq > passed:
                    stops_away = our_seq - passed
        if pred_epoch < now - 60:
            continue
        mins = max(0, int(round((pred_epoch - now) / 60)))
        row = {
            "mins": str(mins),
            "scheduled": time.strftime("%H:%M", time.localtime(sched_epoch)),
            "predicted": time.strftime("%H:%M", time.localtime(pred_epoch)),
            "status": status,
            "headsign": hs,
        }
        if stops_away is not None:
            row["stops_away"] = str(stops_away)
        if last_arr is not None and arr_sec >= last_arr:
            row["last"] = "true"
        rows.append(row)
        if len(rows) >= limit:
            break
    return rows


def stop_direction(stop_id):
    """Derive the short direction label (e.g. 'To Downtown') for a stop."""
    sched = STATE["sched"].get(stop_id, [])
    if not sched:
        return ""
    hs = sched[0][3]
    return hs.split("/")[-1].strip() if "/" in hs else hs


class Handler(HelperHandler):
    def do_GET(self):
        path = self.path.split("?")[0]
        qs = {}
        if "?" in self.path:
            for kv in self.path.split("?", 1)[1].split("&"):
                if "=" in kv:
                    k, v = kv.split("=", 1)
                    qs[k] = v
        if path == "/healthz":
            with lock:
                ready = STATE["ready"]
                err = STATE["error"]
            self._send({"ok": True, "ready": ready, "error": err})
            return
        if path == "/api/bus":
            if not (API_KEY and ROUTE_SHORT and STOP_POLES):
                self._send({"error": "bus-helper not configured (TRANSLINK_API_KEY, ROUTE_SHORT_NAME, STOP_POLES)"})
                return
            if not STATE["ready"]:
                self._send({"error": "schedule not loaded yet"})
                return
            try:
                limit = max(1, min(int(qs.get("limit", str(MAX_ROWS))), 5))
            except ValueError:
                limit = MAX_ROWS
            meta = STATE["meta"]
            feed_ts = STATE["feed_ts"]
            live = feed_ts is not None and (time.time() - feed_ts) < FEED_STALE_S
            with lock:
                alerts = list(STATE["alerts"])
            cleaned_alerts = []
            for a in alerts[:4]:
                c = clean_alert_text(a)
                if c and not alert_is_stale(c):
                    cleaned_alerts.append(c)
            now = time.localtime()
            updated = time.strftime("%H:%M", now)
            pole = qs.get("pole")
            if pole and pole in STOP_POLES:
                sid = meta.get(pole, {}).get("stop_id")
                name = meta.get(pole, {}).get("name", "")
                rows = compute_stop(sid, limit) if sid else []
                direction = ""
                if rows:
                    hs = rows[0]["headsign"]
                    direction = hs.split("/")[-1].strip() if "/" in hs else hs
                self._send({
                    "updated": updated,
                    "live": "true" if live else "false",
                    "alerts": cleaned_alerts,
                    "stop_code": pole,
                    "name": name,
                    "direction": direction,
                    "empty": "true" if not rows else "false",
                    "rows": rows,
                })
                return
            # flat shape: one row per stop, direction baked in (minimal widget)
            out_rows = []
            for code in STOP_POLES:
                sid = meta.get(code, {}).get("stop_id")
                name = meta.get(code, {}).get("name", "")
                rows = compute_stop(sid, limit) if sid else []
                direction = stop_direction(sid) if sid else ""
                if rows:
                    for r in rows:
                        r = dict(r)
                        r["direction"] = direction
                        r["name"] = name
                        r["stop_code"] = code
                        r["empty"] = "false"
                        out_rows.append(r)
                else:
                    out_rows.append({
                        "direction": direction,
                        "name": name,
                        "stop_code": code,
                        "mins": "",
                        "scheduled": "",
                        "predicted": "",
                        "status": "",
                        "headsign": "",
                        "empty": "true",
                    })
            self._send({"updated": updated, "live": "true" if live else "false", "alerts": cleaned_alerts, "rows": out_rows})
            return
        self._send({"error": "not found"}, 404)


def main():
    if not (API_KEY and ROUTE_SHORT and STOP_POLES):
        print("WARNING: bus-helper requires TRANSLINK_API_KEY, ROUTE_SHORT_NAME and STOP_POLES — API disabled", flush=True)
    # load static in background so HTTP is up immediately
    t = threading.Thread(target=init_static, daemon=True)
    t.start()
    rt = threading.Thread(target=rt_loop, daemon=True)
    rt.start()
    srv = make_server(Handler, HTTP_PORT)
    print("bus-helper listening on :%d" % HTTP_PORT, flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
