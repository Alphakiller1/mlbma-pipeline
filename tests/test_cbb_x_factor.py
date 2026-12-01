"""The CBB X Factor Score (owner 2026-11-29: the X Factor on every desk).

scripts/cbb_trip.py prices slate games from the CBB fit
(outputs/trip_difficulty_cbb.json): travel from a team's home is the score.
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import cbb_trip  # noqa: E402

HOMES = {
    "1": {"lat": 40.0, "lon": -75.0, "timezone": "America/New_York"},
    "2": {"lat": 40.0, "lon": -75.0, "timezone": "America/New_York"},   # next door to 1
    "3": {"lat": 34.0, "lon": -118.0, "timezone": "America/Los_Angeles"},
}


def game(away, home, day="2026-11-29", neutral=False, state="scheduled"):
    return {"away": away, "home": home, "slate_date": day, "neutral": neutral, "game_state": state,
            "away_schedule": {"rest_days": 2}, "home_schedule": {"rest_days": 2}}


class CbbXFactorTests(unittest.TestCase):
    def test_the_long_trip_costs_points(self):
        near, far = game("2", "1"), game("3", "1")
        cbb_trip.attach([near, far], "2026-11-29", homes=HOMES)
        self.assertGreater(near["away_x_factor"]["score"], far["away_x_factor"]["score"])
        self.assertEqual(far["away_x_factor"]["place"], {"rank": 4, "of": 4})
        scored = {p["key"] for p in far["away_x_factor"]["inputs"] if p["scored"]}
        self.assertEqual(scored, {"miles"})

    def test_neutral_sites_are_not_priced(self):
        g = game("3", "1", neutral=True)
        self.assertEqual(cbb_trip.attach([g], "2026-11-29", homes=HOMES), 0)
        self.assertNotIn("away_x_factor", g)

    def test_only_games_near_today_are_priced(self):
        games = [game("2", "1", day) for day in ("2026-11-27", "2026-11-28", "2026-12-02", "2026-12-03")]
        cbb_trip.attach(games, "2026-11-29", homes=HOMES)
        self.assertEqual([("away_x_factor" in g) for g in games], [False, True, True, False])

    def test_previous_and_next_opponent_are_measured_from_the_slate(self):
        # They printed "Not Measured" on every CBB game (owner 2026-12-01).
        import itertools
        import random
        rng = random.Random(7)
        teams = [str(t) for t in range(1, 41)]
        strength = {t: rng.gauss(0, 10) for t in teams}
        slate, day = [], 0
        for a, b in itertools.islice(itertools.cycle(itertools.combinations(teams, 2)), 700):
            day += 1
            margin = strength[b] - strength[a] + 3 + rng.gauss(0, 8)
            slate.append({"id": str(day), "away": a, "home": b, "neutral": False, "game_state": "final",
                          "slate_date": "2026-11-01", "kickoff_utc": f"2026-11-01T{day // 60 % 24:02d}:{day % 60:02d}:00Z",
                          "away_score": 70.0, "home_score": 70.0 + margin,
                          "away_schedule": {"rest_days": 2}, "home_schedule": {"rest_days": 2}})
        before = game("2", "3", "2026-11-28")
        before.update(id="b", game_state="final", kickoff_utc="2026-11-28T20:00:00Z", away_score=70.0, home_score=71.0)
        tonight = game("2", "1")
        tonight.update(id="t", kickoff_utc="2026-11-29T20:00:00Z")
        after = game("4", "2", "2026-12-02")
        after.update(id="a", kickoff_utc="2026-12-02T20:00:00Z")
        homes = {t: HOMES["1"] for t in teams}
        cbb_trip.attach(slate + [before, tonight, after], "2026-11-29", homes=homes)
        parts = {p["key"]: p for p in tonight["away_x_factor"]["inputs"]}
        rating, _ = cbb_trip.opponent_context(slate + [before, tonight, after])
        self.assertAlmostEqual(parts["letdown"]["value"], rating["3"] - rating["1"], places=2)
        self.assertAlmostEqual(parts["lookahead"]["value"], rating["4"] - rating["1"], places=2)
        self.assertFalse(parts["letdown"]["scored"])
        self.assertIsInstance(parts["letdown"]["value"], float)

    def test_blocks_leave_the_prose_to_the_fit_file(self):
        g = game("3", "1")
        cbb_trip.attach([g], "2026-11-29", homes=HOMES)
        self.assertNotIn("method", g["away_x_factor"])
        self.assertIn("held_out_r2", g["away_x_factor"]["fit"])


if __name__ == "__main__":
    unittest.main()
