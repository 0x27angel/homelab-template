"""AIOMetadata client: create on the first run, update every run after (ADR 027/028).

    python3 -m unittest discover -s docker/compose/setup/tests -v
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

import clients  # noqa: E402


class AIOMetadataClientTest(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.reply = (200, {"userUUID": "u1", "installUrl": "https://aiom.example/stremio/u1/manifest.json"})
        self._real = clients._request

        def fake(method, url, payload, headers, timeout=45):
            self.calls.append({"method": method, "url": url, "payload": payload, "timeout": timeout})
            return self.reply

        clients._request = fake
        self.client = clients.AIOMetadata("https://aiom.example", "admin")

    def tearDown(self):
        clients._request = self._real

    def test_first_run_creates(self):
        out = self.client.save({"catalogs": []}, "pw")
        self.assertEqual(self.calls[0]["url"], "https://aiom.example/api/config/save")
        self.assertEqual(self.calls[0]["method"], "POST")
        self.assertNotIn("userUUID", self.calls[0]["payload"])
        self.assertEqual(out["user_uuid"], "u1")

    def test_rerun_updates_the_same_configuration(self):
        out = self.client.save({"catalogs": []}, "pw", "u1")
        self.assertEqual(self.calls[0]["url"], "https://aiom.example/api/config/update/u1",
                         "a second save would be refused: save only creates")
        self.assertEqual(self.calls[0]["method"], "PUT",
                         "the addon registers update as PUT, not POST (a POST is a 404 HTML page)")
        self.assertEqual(out["user_uuid"], "u1")
        self.assertEqual(out["install_url"], "https://aiom.example/stremio/u1/manifest.json")

    def test_update_without_install_url_keeps_the_uuid(self):
        self.reply = (200, {"success": True})
        with self.assertRaises(clients.StepError) as ctx:
            self.client.save({"catalogs": []}, "pw", "u1")
        self.assertIn("no installUrl", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
