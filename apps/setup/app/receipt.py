"""Setup receipts: one row per Member, holding what their Setup consists of."""
from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timezone

from cryptography.fernet import Fernet

DB_PATH = os.environ.get("RECEIPT_DB", "/data/setup.sqlite3")
_FERNET = Fernet(os.environ["SETUP_SECRET"].encode()) if os.environ.get("SETUP_SECRET") else None

SCHEMA = """
CREATE TABLE IF NOT EXISTS receipts (
  nuvio_user_id TEXT NOT NULL,
  profile_index INTEGER NOT NULL DEFAULT 1,
  email         TEXT,
  display_name  TEXT,
  aiom_uuid     TEXT,
  aiom_secret   TEXT,
  aiom_url      TEXT,
  aio_uuid      TEXT,
  aio_secret    TEXT,
  aio_url       TEXT,
  watchly_token TEXT,
  watchly_url   TEXT,
  steps         TEXT,
  status        TEXT,
  created_at    TEXT,
  updated_at    TEXT,
  aiom_backup_url TEXT,
  key_fingerprint TEXT,
  aiomanager_account_id TEXT,
  PRIMARY KEY (nuvio_user_id, profile_index)
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _conn() -> sqlite3.Connection:
    os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    _migrate_pk(con)
    con.executescript(SCHEMA)
    columns = {row[1] for row in con.execute("PRAGMA table_info(receipts)")}
    for name, decl in (
        ("display_name", "TEXT"),
        ("aiom_backup_url", "TEXT"),
        ("key_fingerprint", "TEXT"),
        ("aiomanager_account_id", "TEXT"),
    ):
        if name not in columns:
            con.execute(f"ALTER TABLE receipts ADD COLUMN {name} {decl}")
    return con


def _migrate_pk(con: sqlite3.Connection) -> None:
    """One Member can own several Profiles, so the receipt is keyed on (user, profile).

    Older DBs have `nuvio_user_id` alone. Rebuild once, defaulting a missing profile to 1, and
    copy every column the old table actually had — a very old DB predates the newer columns.
    """
    info = list(con.execute("PRAGMA table_info(receipts)"))
    if not info:
        return
    pk = [row[1] for row in sorted((row for row in info if row[5]), key=lambda row: row[5])]
    if pk != ["nuvio_user_id"]:
        return
    old = {row[1] for row in info}
    targets = ["nuvio_user_id", "profile_index", "email", "display_name", "aiom_uuid", "aiom_secret",
               "aiom_url", "aio_uuid", "aio_secret", "aio_url", "watchly_token", "watchly_url",
               "steps", "status", "created_at", "updated_at", "aiom_backup_url", "key_fingerprint",
               "aiomanager_account_id"]
    present = [c for c in targets if c in old]
    select = ["COALESCE(profile_index, 1)" if c == "profile_index" else c for c in present]
    con.executescript(f"""
        ALTER TABLE receipts RENAME TO receipts_legacy;
        {SCHEMA}
        INSERT OR IGNORE INTO receipts ({", ".join(present)})
            SELECT {", ".join(select)} FROM receipts_legacy;
        DROP TABLE receipts_legacy;
    """)


def _enc(value: str | None) -> str | None:
    if not value or _FERNET is None:
        return None
    return _FERNET.encrypt(value.encode()).decode()


def _dec(value: str | None) -> str | None:
    if not value or _FERNET is None:
        return None
    return _FERNET.decrypt(value.encode()).decode()


def get(nuvio_user_id: str, profile_index: int = 1) -> dict | None:
    with _conn() as con:
        row = con.execute("SELECT * FROM receipts WHERE nuvio_user_id=? AND profile_index=?",
                          (nuvio_user_id, int(profile_index))).fetchone()
    if not row:
        return None
    data = dict(row)
    data["aiom_password"] = _dec(data.pop("aiom_secret", None))
    data["aio_password"] = _dec(data.pop("aio_secret", None))
    data["steps"] = json.loads(data.get("steps") or "[]")
    return data


def save(nuvio_user_id: str, profile_index: int = 1, **fields) -> None:
    fields.pop("profile_index", None)
    fields.pop("nuvio_user_id", None)
    existing = get(nuvio_user_id, profile_index) or {}
    merged = {**existing, **fields}
    steps = merged.get("steps") or []
    with _conn() as con:
        con.execute(
            """INSERT INTO receipts (nuvio_user_id, profile_index, email, display_name, aiom_uuid, aiom_secret, aiom_url,
                                     aiom_backup_url, key_fingerprint, aiomanager_account_id,
                                     aio_uuid, aio_secret, aio_url, watchly_token, watchly_url, steps, status,
                                     created_at, updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(nuvio_user_id, profile_index) DO UPDATE SET
                 email=excluded.email, display_name=excluded.display_name,
                 aiom_uuid=excluded.aiom_uuid, aiom_secret=excluded.aiom_secret, aiom_url=excluded.aiom_url,
                 aiom_backup_url=excluded.aiom_backup_url, key_fingerprint=excluded.key_fingerprint,
                 aiomanager_account_id=excluded.aiomanager_account_id,
                 aio_uuid=excluded.aio_uuid, aio_secret=excluded.aio_secret, aio_url=excluded.aio_url,
                 watchly_token=excluded.watchly_token, watchly_url=excluded.watchly_url,
                 steps=excluded.steps, status=excluded.status, updated_at=excluded.updated_at""",
            (
                nuvio_user_id,
                int(profile_index),
                merged.get("email"),
                merged.get("display_name"),
                merged.get("aiom_uuid"),
                _enc(merged.get("aiom_password")),
                merged.get("aiom_url"),
                merged.get("aiom_backup_url"),
                merged.get("key_fingerprint"),
                merged.get("aiomanager_account_id"),
                merged.get("aio_uuid"),
                _enc(merged.get("aio_password")),
                merged.get("aio_url"),
                merged.get("watchly_token"),
                merged.get("watchly_url"),
                json.dumps(steps),
                merged.get("status", "running"),
                merged.get("created_at") or _now(),
                _now(),
            ),
        )


def all_receipts() -> list[dict]:
    with _conn() as con:
        rows = con.execute("SELECT nuvio_user_id, email, status, steps, updated_at FROM receipts ORDER BY updated_at DESC").fetchall()
    out = []
    for row in rows:
        item = dict(row)
        item["steps"] = json.loads(item.get("steps") or "[]")
        out.append(item)
    return out
