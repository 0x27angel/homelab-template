"""The member sees five rows. These tests are what keeps that true."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

from app.user_view import GROUPS, MAX_ROWS, STANDALONE, group_steps

APP = Path(__file__).resolve().parent.parent / "app"

# The order and wording the provisioner actually emits on a healthy run (verified against the
# receipts in setup.sqlite3 on 2026-11-02).
HEALTHY = [
    {"step": "keys", "ok": True, "detail": "own keys"},
    {"step": "login", "ok": True, "detail": "profile 1"},
    {"step": "aiometadata", "ok": True, "detail": "417 catalogs+ twin"},
    {"step": "aiostreams", "ok": True, "detail": "shared streams config"},
    {"step": "watchly", "ok": True, "detail": "account linked to Nuvio history"},
    {"step": "addons", "ok": True, "detail": "4 addons ordered, profile named 'x'"},
    {"step": "collections", "ok": True, "detail": "4 collections / 112 folders"},
    {"step": "badges", "ok": True, "detail": "badge URL set on tv + mobile"},
    {"step": "register", "ok": True, "detail": "chain registered (unchanged)"},
    {"step": "cloud state", "ok": True, "detail": "merged"},
    {"step": "session live", "ok": True, "detail": "refreshed (token 902 chars)"},
    {"step": "visible in AIOManager", "ok": True, "detail": "account 1a1e98f2 in 9 accounts"},
]


class UserViewTests(unittest.TestCase):
    def test_healthy_run_is_five_green_rows(self):
        rows = group_steps(HEALTHY)
        self.assertEqual(len(rows), 5)
        self.assertEqual(MAX_ROWS, 5)
        self.assertTrue(all(r["ok"] for r in rows), rows)
        self.assertEqual([r["step"] for r in rows], [label for label, _, _ in GROUPS])

    def test_failure_surfaces_the_real_step_name(self):
        steps = [dict(s) for s in HEALTHY]
        for s in steps:
            if s["step"] == "badges":
                s["ok"] = False
                s["detail"] = "badge URL rejected (500)"
        rows = group_steps(steps)
        self.assertEqual(len(rows), 5)
        bad = [r for r in rows if not r["ok"]]
        self.assertEqual(len(bad), 1, rows)
        self.assertEqual(bad[0]["step"], "Addons, collections & badges")
        # The support code has to keep pointing at something diagnosable.
        self.assertTrue(bad[0]["detail"].startswith("badges:"), bad[0]["detail"])
        self.assertIn("500", bad[0]["detail"])

    def test_first_failing_member_wins_inside_a_group(self):
        steps = [dict(s) for s in HEALTHY]
        for s in steps:
            if s["step"] == "cloud state":
                s["ok"] = False
                s["detail"] = "envelope has no data"
        rows = group_steps(steps)
        last = rows[-1]
        self.assertFalse(last["ok"])
        self.assertTrue(last["detail"].startswith("cloud state:"), last["detail"])

    def test_unknown_step_cannot_add_a_sixth_row(self):
        steps = [dict(s) for s in HEALTHY] + [{"step": "brand new thing", "ok": False, "detail": "broke"}]
        rows = group_steps(steps)
        self.assertEqual(len(rows), MAX_ROWS)
        self.assertFalse(rows[-1]["ok"])
        self.assertIn("brand new thing", rows[-1]["detail"])

    def test_start_only_is_one_row(self):
        rows = group_steps([{"step": "start", "ok": False, "detail": "couldn't start"}])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["step"], "start")

    def test_every_provisioner_step_is_claimed_by_a_group(self):
        """A new step must not silently disappear from the member's view."""
        source = (APP / "provisioner.py").read_text()
        emitted = set(re.findall(r"_step\(\s*\"([^\"]+)\"", source))
        emitted |= set(re.findall(r"\"step\":\s*\"([^\"]+)\"", source))
        claimed = {n for _, names, _ in GROUPS for n in names} | set(STANDALONE)
        self.assertTrue(emitted, "no step names found — did provisioner.py change shape?")
        orphans = sorted(emitted - claimed)
        self.assertEqual(orphans, [], f"unclaimed step names: {orphans}")


if __name__ == "__main__":
    unittest.main()
