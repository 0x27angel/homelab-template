"""The poster pattern: the asset holds a sentinel, the real URL (with its access key) never
lives in git. Spec 030 label; ticket #127."""
from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

APP = Path(__file__).resolve().parents[1] / "app"
sys.path.insert(0, str(APP))

import poster_config  # noqa: E402

PATTERN = ("https://posters.example.com/poster?shape={shape}&sash_mode=notch"
           "&imdb_id={imdb_id?}&type={type}&access_key=test")


class PosterPatternTest(unittest.TestCase):
    def test_the_asset_carries_no_url(self):
        base = json.loads((APP / "assets" / "base-config.json").read_text())
        self.assertEqual(base.get("customPosterUrlPattern"), "__POSTERS_URL__",
                         "a real pattern in git would ship the access key with the repo")

    def test_the_configured_pattern_wins(self):
        with mock.patch.dict(os.environ, {"POSTERS_URL": PATTERN}):
            cfg = poster_config.apply_posters(json.loads((APP / 'assets' / 'base-config.json').read_text()), os.environ)
        self.assertEqual(cfg["customPosterUrlPattern"], PATTERN)
        self.assertNotIn("__POSTERS_URL__", json.dumps(cfg))
        self.assertEqual(cfg["posterRatingProvider"], "custom")

    def test_no_pattern_configured_means_no_broken_url(self):
        env = {k: v for k, v in os.environ.items() if k != "POSTERS_URL"}
        with mock.patch.dict(os.environ, env, clear=True):
            cfg = poster_config.apply_posters(json.loads((APP / 'assets' / 'base-config.json').read_text()), os.environ)
        self.assertNotIn("customPosterUrlPattern", cfg,
                         "better no pattern than a literal {shape} the addon cannot fill")

    def test_the_pattern_does_not_disturb_catalogs(self):
        base = json.loads((APP / "assets" / "base-config.json").read_text())
        before = json.dumps(base["catalogs"], sort_keys=True)
        cfg = poster_config.apply_posters(base, {"POSTERS_URL": PATTERN})
        self.assertEqual(json.dumps(cfg["catalogs"], sort_keys=True), before,
                         "posters are a setting, not a catalog edit")
        self.assertTrue(cfg["usePosterProxy"], "the addon resolves posters through the proxy")


class WatchlyTemplateTest(unittest.TestCase):
    """Watchly rejects a {imdb_id?} template with 422 and cannot fill {shape}."""

    def test_it_satisfies_watchly_contract(self):
        out = poster_config.watchly_template(PATTERN)
        self.assertIn("{imdb_id}", out)
        self.assertNotIn("{imdb_id?}", out)
        self.assertNotIn("{shape}", out)
        self.assertIn("shape=poster", out)

    def test_empty_stays_empty(self):
        self.assertEqual(poster_config.watchly_template(""), "")


if __name__ == "__main__":
    unittest.main()
