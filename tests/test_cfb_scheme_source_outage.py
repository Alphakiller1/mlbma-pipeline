"""An optional CFB section must never be able to stop the CFB publish.

2026-11-29 to 2026-12-05: the staff-scheme source skipped week 14 and answered
503 for it, the unguarded index fetch raised, and eight consecutive publishes
died on it. The desk froze on the week-13 board for six days -- stale game
logs, no championship games -- while every other source behind it was fine.
"""
import importlib.util
import sys
import unittest
import urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _publisher():
    spec = importlib.util.spec_from_file_location(
        "publish_public_cfb_slate", ROOT / "scripts" / "publish_public_cfb_slate.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class CfbSchemeSourceOutageTests(unittest.TestCase):
    def setUp(self):
        self.publisher = _publisher()

    def _with_fetch(self, fetch):
        original = self.publisher.fetch_text
        self.publisher.fetch_text = fetch
        self.addCleanup(setattr, self.publisher, "fetch_text", original)

    def test_an_unpublished_week_yields_no_profiles_instead_of_raising(self):
        def fetch(url):
            raise urllib.error.HTTPError(url, 503, "Service Unavailable", {}, None)
        self._with_fetch(fetch)
        self.assertEqual(self.publisher.load_scheme_profiles(2026, 14), {})

    def test_a_thin_index_yields_no_profiles_instead_of_raising(self):
        # Week 15 opened with one charted matchup; one is not a week.
        self._with_fetch(lambda url: (
            '<a href="/college-football/2026/scheme-matchup/texas-georgia-week-15">x</a>'))
        self.assertEqual(self.publisher.load_scheme_profiles(2026, 15), {})

    def test_a_school_keeps_the_scheme_profile_last_published_for_it(self):
        # The block is a season read keyed by school, not a matchup split, so
        # it carries exactly like the CFBD blocks when a week is missing.
        self.assertIn("_scheme_profile", self.publisher.DEPTH_KEYS)

    def test_a_total_scheme_loss_still_refuses_the_write(self):
        source = (ROOT / "scripts" / "publish_public_cfb_slate.py").read_text(encoding="utf-8")
        self.assertIn("if not with_scheme and any(game.get(side + \"_scheme_profile\")", source)
        self.assertIn("for game in published_games(season)", source)


if __name__ == "__main__":
    unittest.main()
