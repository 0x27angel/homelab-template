"""Receipt keyed on (nuvio_user_id, profile_index) — ADR 028.

Needs `cryptography`, so it runs inside the setup image, not on the host:

    docker run --rm -e SETUP_SECRET=$(python3 -c 'from cryptography.fernet import Fernet;print(Fernet.generate_key().decode())') \
      -e RECEIPT_DB=/tmp/r.sqlite3 -v $PWD/app:/app:ro -v $PWD/tests:/tests:ro \
      --entrypoint python3 setup:dev -m unittest discover -s /tests -p 'test_receipt.py' -v
"""
from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, "/app")

try:  # the receipt module needs Fernet; on the host it is absent, so skip rather than error
    import cryptography  # noqa: F401
    HAVE_CRYPTO = True
except Exception:  # noqa: BLE001
    HAVE_CRYPTO = False

LEGACY = """
CREATE TABLE receipts (
  nuvio_user_id TEXT PRIMARY KEY,
  email         TEXT,
  display_name  TEXT,
  profile_index INTEGER,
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
  updated_at    TEXT
);
"""


@unittest.skipUnless(HAVE_CRYPTO, "runs inside the setup image (needs cryptography)")
class ReceiptTest(unittest.TestCase):
    def setUp(self):
        # The receipt module reads RECEIPT_DB from the environment; nothing set it here, so these
        # tests raised KeyError the moment anything actually ran them (the old runner skipped the
        # file entirely). Give each test its own temp DB.
        self.db = os.environ.get("RECEIPT_DB") or tempfile.mkstemp(prefix="receipt-test-", suffix=".sqlite3")[1]
        os.environ["RECEIPT_DB"] = self.db
        for path in (self.db,):
            if os.path.exists(path):
                os.unlink(path)
        con = sqlite3.connect(self.db)
        con.executescript(LEGACY)
        con.execute("INSERT INTO receipts (nuvio_user_id, email, profile_index, aiom_uuid, steps, status)"
                    " VALUES ('u1','m@example.com',NULL,'old-uuid','[]','ok')")
        con.commit()
        con.close()
        # `receipt` binds its DB path at import time (DB_PATH = os.environ.get("RECEIPT_DB", ...)),
        # and the module stays cached across tests, so the second test would keep writing to the
        # first test's database — that is why this test saw 'new' where it expected 'old-uuid'.
        # Reload after pointing RECEIPT_DB at this test's own temp file.
        import importlib
        if "receipt" in sys.modules:
            self.receipt = importlib.reload(sys.modules["receipt"])
        else:
            import receipt
            self.receipt = receipt

    def test_legacy_single_column_pk_is_rebuilt_not_lost(self):
        data = self.receipt.get("u1")
        self.assertIsNotNone(data, "the legacy row survives the rebuild")
        self.assertEqual(data["profile_index"], 1, "a missing profile defaults to 1")
        self.assertEqual(data["aiom_uuid"], "old-uuid")
        con = sqlite3.connect(self.db)
        pk = [r[1] for r in sorted((r for r in con.execute("PRAGMA table_info(receipts)") if r[5]), key=lambda r: r[5])]
        con.close()
        self.assertEqual(pk, ["nuvio_user_id", "profile_index"])

    def test_two_profiles_are_two_rows(self):
        self.receipt.save("u1", 2, email="m@example.com", aiom_uuid="second")
        first = self.receipt.get("u1", 1)
        second = self.receipt.get("u1", 2)
        self.assertEqual(first["aiom_uuid"], "old-uuid", "profile 1 is untouched")
        self.assertEqual(second["aiom_uuid"], "second")
        self.assertEqual(first["profile_index"], 1)
        self.assertEqual(second["profile_index"], 2)

    def test_save_upserts_in_place(self):
        self.receipt.save("u1", 1, aiom_uuid="new")
        self.receipt.save("u1", 1, watchly_token="tok")
        row = self.receipt.get("u1", 1)
        self.assertEqual(row["aiom_uuid"], "new", "a later save does not clear earlier fields")
        self.assertEqual(row["watchly_token"], "tok")
        con = sqlite3.connect(self.db)
        self.assertEqual(con.execute("select count(*) from receipts").fetchone()[0], 1)
        con.close()


if __name__ == "__main__":
    unittest.main()
