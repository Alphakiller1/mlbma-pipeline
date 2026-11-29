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

    def test_blocks_leave_the_prose_to_the_fit_file(self):
        g = game("3", "1")
        cbb_trip.attach([g], "2026-11-29", homes=HOMES)
        self.assertNotIn("method", g["away_x_factor"])
        self.assertIn("held_out_r2", g["away_x_factor"]["fit"])


if __name__ == "__main__":
    unittest.main()
