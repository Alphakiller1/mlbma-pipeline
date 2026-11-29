"""The NBA X Factor Score (owner 2026-11-29: the X Factor on every desk).

scripts/nba_trip.py prices tonight's clubs from the NBA fit
(outputs/trip_difficulty_nba.json): rest, capped at two days, is the score.
Synthetic finals and no scoreboard, so nothing here reaches the network.
"""
import sys
import unittest
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import nba_trip  # noqa: E402

FINALS = pd.DataFrame([
    {"date_utc": "2026-11-27T00:30Z", "home": "BOS", "away": "NY", "neutral": 0, "home_pts": 110, "away_pts": 101},
    {"date_utc": "2026-11-28T00:30Z", "home": "MIA", "away": "ORL", "neutral": 0, "home_pts": 99, "away_pts": 104},
])


def slate(away_rest, home_rest):
    return [{"away": "ORL", "home": "BOS", "kickoff_utc": "2026-11-29T00:30Z",
             "away_rest_days": away_rest, "home_rest_days": home_rest}]


class NbaXFactorTests(unittest.TestCase):
    def build(self, away_rest=0, home_rest=1):
        return nba_trip.build(slate(away_rest, home_rest), 2027, FINALS, upcoming=[])

    def test_the_back_to_back_is_the_score(self):
        built = self.build(away_rest=0, home_rest=1)
        # One off day is a two-day gap, the cap: the rested side is worth the
        # fitted rest2 weight more than the club on its second night.
        weight = nba_trip._load(nba_trip.FIT)["weights"]["margin"]["rest2"]
        self.assertAlmostEqual(built["BOS"]["score"] - built["ORL"]["score"], weight, places=1)
        self.assertEqual(built["BOS"]["place"]["rank"], 1)

    def test_rest_past_the_cap_scores_no_more(self):
        two, five = self.build(home_rest=1), self.build(home_rest=4)
        self.assertEqual(two["BOS"]["score"], five["BOS"]["score"])

    def test_rest_is_the_slates_not_the_lagging_finals(self):
        rest = next(p for p in self.build(away_rest=0)["ORL"]["inputs"] if p["key"] == "rest")
        self.assertEqual(rest["value"], 1.0)
        self.assertTrue(rest["scored"])

    def test_a_stale_final_is_not_read_as_the_previous_game(self):
        # The finals' last BOS game is two days back, but the slate says three:
        # a game is missing from the file, so the previous opponent is unknown.
        letdown = next(p for p in self.build(home_rest=2)["BOS"]["inputs"] if p["key"] == "letdown")
        self.assertIsNone(letdown["value"])

    def test_a_slate_without_rest_is_not_priced(self):
        self.assertEqual(nba_trip.build(slate(None, None), 2027, FINALS, upcoming=[]), {})


if __name__ == "__main__":
    unittest.main()
