"""Admin page: receipt join, rendering, host gate. Pure functions, no FastAPI needed."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

import admin  # noqa: E402

A1 = {
    "account_id": "acct-1", "sub": "sub-1", "profile_index": 1, "account_name": "example",
    "addon_count": 6, "drift": None,
    "rules": [
        {"id": "r1", "name": "chain-1", "is_active": True,
         "chain": ["https://aiometadata.example.com/stremio/a/manifest.json",
                   "https://aiometadatafortheweebs.midnightignite.me/stremio/b/manifest.json"]},
        {"id": "r2", "name": "chain-2", "is_active": True,
         "chain": ["https://aiostreams.example.com/stremio/shared/pw/manifest.json"]},
    ],
}
A2 = {"account_id": "acct-2", "sub": None, "profile_index": None, "account_name": "",
      "addon_count": 2, "drift": "no rules", "rules": []}


class AdminTest(unittest.TestCase):
    def test_receipt_is_matched_by_account_id(self):
        rows = admin.join_receipts([A1], [{"aiomanager_account_id": "acct-1", "display_name": "Example",
                                          "nuvio_user_id": "sub-1", "profile_index": 1}])
        self.assertEqual(admin.owner_of(rows[0]), "Example")

    def test_receipt_falls_back_to_sub_and_profile(self):
        rows = admin.join_receipts([A1], [{"nuvio_user_id": "sub-1", "profile_index": 1, "email": "m@example.com"}])
        self.assertEqual(admin.owner_of(rows[0]), "m@example.com")

    def test_a_receipt_for_another_profile_does_not_match(self):
        rows = admin.join_receipts([A1], [{"nuvio_user_id": "sub-1", "profile_index": 2, "email": "other@example.com"}])
        self.assertIsNone(rows[0]["receipt"])

    def test_account_with_no_identity_says_so(self):
        rows = admin.join_receipts([A2], [])
        html = admin.render_accounts(rows)
        self.assertIn("no identity", html)
        self.assertNotIn("<i>&lt;", html, "markup must not be escaped into visible tags")

    def test_owner_falls_back_to_the_credential_name_then_the_sub(self):
        named = {**A1, "receipt": None, "account_name": "VoiceAssistant"}
        self.assertEqual(admin.owner_of(named), "VoiceAssistant")
        anon = {**A1, "receipt": None, "account_name": None}
        self.assertTrue(admin.owner_of(anon).startswith("sub sub-1"))

    def test_rendering_shows_chains_state_and_drift(self):
        html = admin.render_accounts(admin.join_receipts([A1, A2], []))
        self.assertIn("aiometadata.example.com", html)
        self.assertIn("aiostreams.example.com", html)
        self.assertIn("(on)", html)
        self.assertIn("orphan", html, "a rule-less canonical row is labelled an orphan")
        self.assertIn("0</b> with drift · 1 orphan(s)", html)

    def test_paused_account_offers_resume(self):
        paused = {**A1, "rules": [{**r, "is_active": False} for r in A1["rules"]]}
        html = admin.render_accounts(admin.join_receipts([paused], []))
        self.assertIn("action='/admin/resume'", html)

    def test_manager_error_renders_a_banner_not_a_crash(self):
        html = admin.render_accounts(admin.join_receipts([A1], []), error="aiomanager: 503")
        self.assertIn("aiomanager: 503", html)
        self.assertIn("account", html)

    def test_relative_time_is_coarse_and_never_crashes(self):
        now = int(__import__("time").time() * 1000)
        self.assertEqual(admin.ago(now - 30_000), "30s ago")
        self.assertEqual(admin.ago(now - 600_000), "10m ago")
        self.assertEqual(admin.ago(now - 7_200_000), "2h ago")
        self.assertEqual(admin.ago(None), "—")
        self.assertEqual(admin.ago("garbage"), "—")

    def test_rendering_carries_enforced_and_receipt_columns(self):
        rows = admin.join_receipts([{**A1, "last_enforced_at": 1_700_000_000_000}],
                                   [{"aiomanager_account_id": "acct-1",
                                     "nuvio_user_id": "abcdef12-3456", "status": "done"}])
        html = admin.render_accounts(rows)
        self.assertIn("enforced", html)
        self.assertIn("abcdef12", html)
        self.assertIn("ago", html)

    def test_admin_host_gate(self):
        self.assertTrue(admin.host_allowed("setup.example.com", {"setup.example.com"}))
        self.assertTrue(admin.host_allowed("setup.example.com:443", {"setup.example.com"}))
        self.assertFalse(admin.host_allowed("welcome.example.com", {"setup.example.com"}),
                         "the members' host proxies the same app and must not reach /admin")
        self.assertFalse(admin.host_allowed("", {"setup.example.com"}))


if __name__ == "__main__":
    unittest.main()
