"""An optional CFB section must never be able to stop the CFB publish.

2026-11-29 to 2026-12-05: the staff-scheme source skipped week 14 and answered
503 for it, the unguarded index fetch raised, and eight consecutive publishes
died on it. The desk froze on the week-13 board for six days -- stale game
logs, no championship games -- while every other source behind it was fine.
"""
import importlib.util
import re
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

    def _index_source(self, weeks):
        """Serve a scheme index per week and echo each matchup path back."""
        def fetch(url):
            matchup = re.search(r"/scheme-matchup/(\S+)$", url)
            if matchup:
                return "MATCHUP:" + matchup.group(1)
            week = int(re.search(r"/scheme-matchups/week-(\d+)$", url).group(1))
            if week not in weeks:
                raise urllib.error.HTTPError(url, 503, "Service Unavailable", {}, None)
            return "".join(
                f'<a href="/college-football/2026/scheme-matchup/{slug}-week-{week}">x</a>'
                for slug in weeks[week])
        self._with_fetch(fetch)

        def parse(html, season):
            slug = html.split("MATCHUP:", 1)[1]
            away, home = re.sub(r"-week-\d+$", "", slug).split("-at-")
            return {"name:" + side.replace("-", ""): {"defense_scheme": {"front": "4-2-5"}}
                    for side in (away, home)}
        original = self.publisher.parse_scheme_matchup
        self.publisher.parse_scheme_matchup = parse
        self.addCleanup(setattr, self.publisher, "parse_scheme_matchup", original)

    def test_a_one_game_week_is_complete_when_its_one_game_is_charted(self):
        """2026-12-06: week 15 held one charted matchup, Navy at Army, and the
        slate held that one game. The floor of 40 threw the only profiles the
        week needed away, so no game carried a scheme, and the total-loss guard
        then refused the write -- the publisher failed on a week it had
        complete data for and froze the desk on championship week."""
        self._index_source({15: ["navy-at-army"]})
        profiles = self.publisher.load_scheme_profiles(2026, 15, {"navy", "army"})
        self.assertEqual(set(profiles), {"name:navy", "name:army"})

    def test_a_thin_week_is_still_thin_when_it_misses_the_slate(self):
        # The relative floor must not turn every thin index into a week: one
        # charted matchup out of a ten-game slate is still not a week.
        self._index_source({15: ["navy-at-army"]})
        self.assertEqual(
            self.publisher.load_scheme_profiles(2026, 15, {"navy", "army", "texas", "georgia"}),
            {})

    def test_a_skipped_week_steps_back_to_the_charted_week_before_it(self):
        """The source had week 13 charted in full while 14 answered 503. A
        staff scheme is a season read keyed by school, so last week's pull beats
        carrying a store entry of unknown age -- and it is the only thing that
        gives a school new to the slate a profile at all."""
        full = [f"away{n}-at-home{n}" for n in range(55)]
        self._index_source({13: full})
        profiles = self.publisher.load_scheme_profiles(2026, 14, {"away1", "home1"})
        self.assertEqual(len(profiles), 110)
        self.assertIn("name:away1", profiles)

    def test_the_step_back_does_not_reach_past_the_lookback(self):
        full = [f"away{n}-at-home{n}" for n in range(55)]
        self._index_source({10: full})
        self.assertEqual(self.publisher.load_scheme_profiles(2026, 14, {"away1"}), {})

    def test_a_total_scheme_loss_still_refuses_the_write(self):
        source = (ROOT / "scripts" / "publish_public_cfb_slate.py").read_text(encoding="utf-8")
        self.assertIn("if not with_scheme and any(game.get(side + \"_scheme_profile\")", source)
        self.assertIn("for game in published_games(season)", source)


if __name__ == "__main__":
    unittest.main()
