"""The NFL X Factor Score (owner 2026-11-29: the X Factor on every desk).

scripts/nfl_trip.py prices each club's next game from the NFL fit
(outputs/trip_difficulty_nfl.json) with the block builder CFB uses. These run
on a synthetic nflverse frame, so nothing here reaches the network.
"""
import itertools
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import nfl_trip  # noqa: E402
from project_public_slate import project_slate  # noqa: E402

CLUBS = ["WAS", "LA", "KC", "BUF", "DAL", "SF"]
OPENER = datetime(2026, 9, 13)


def frame(weeks_played: int = 12, upcoming: int = 2, ungraded_stale: bool = False):
    """Six clubs, a round-robin pairing a week, Sunday kickoffs."""
    pairings = [list(p) for p in itertools.combinations(CLUBS, 2)]
    rows = []
    for week in range(1, weeks_played + upcoming + 1):
        day = OPENER + timedelta(days=7 * (week - 1))
        used: set = set()
        for home, away in pairings[week % len(pairings):] + pairings[:week % len(pairings)]:
            if home in used or away in used:
                continue
            used |= {home, away}
            played = week <= weeks_played
            if ungraded_stale and week == weeks_played:
                played = False
            rows.append({"season": 2026, "game_type": "REG", "week": week,
                         "gameday": day.date().isoformat(), "gametime": "13:00",
                         "home_team": home, "away_team": away, "location": "Home",
                         "home_score": float(20 + (hash(home) % 7)) if played else float("nan"),
                         "away_score": float(17 + (hash(away) % 9)) if played else float("nan")})
    return pd.DataFrame(rows)


def as_of(weeks_played: int) -> datetime:
    """Tuesday after the last played week, in UTC."""
    return (OPENER + timedelta(days=7 * (weeks_played - 1) + 2)).replace(tzinfo=timezone.utc)


class NflXFactorTests(unittest.TestCase):
    def test_every_club_is_priced_once_under_its_slate_code(self):
        built = nfl_trip.build(2026, as_of(12), frame())
        self.assertEqual(set(built), {"WSH", "LAR", "KC", "BUF", "DAL", "SF"})
        for block in built.values():
            self.assertEqual(block["schema"], "nfl-x-factor/1")
            self.assertEqual(block["place"]["of"], 6)

    def test_the_score_is_for_the_nearest_game_not_the_one_after(self):
        # Two unplayed weeks sit in the window; rest must be the one-week gap
        # to this week's game, not two weeks to the game after it.
        built = nfl_trip.build(2026, as_of(12), frame(upcoming=2))
        for block in built.values():
            rest = next(p for p in block["inputs"] if p["key"] == "rest")
            self.assertEqual(rest["value"], 7.0)

    def test_only_the_fitted_inputs_are_scored(self):
        block = next(iter(nfl_trip.build(2026, as_of(12), frame()).values()))
        scored = {p["key"] for p in block["inputs"] if p["scored"]}
        self.assertEqual(scored, {"rest", "letdown"})

    def test_a_kickoff_days_gone_but_ungraded_is_not_this_weeks_game(self):
        built = nfl_trip.build(2026, as_of(12), frame(ungraded_stale=True))
        for block in built.values():
            rest = next(p for p in block["inputs"] if p["key"] == "rest")
            self.assertEqual(rest["value"], 7.0)

    def test_too_few_games_publishes_nothing(self):
        self.assertEqual(nfl_trip.build(2026, as_of(2), frame(weeks_played=2)), {})

    def test_no_restricted_word_appears_anywhere_in_a_block(self):
        # The published-artifact check reads quoted values as well as keys:
        # a "rating" unit label failed the deploy gate (2026-11-29).
        import json
        spec = json.loads((ROOT / "design" / "public_restricted_fields.json").read_text(encoding="utf-8"))
        blob = json.dumps(nfl_trip.build(2026, as_of(12), frame()))
        self.assertEqual([k for k in spec["forbidden_keys"] if f'"{k}"' in blob], [])

    def test_the_block_survives_the_public_projection(self):
        block = next(iter(nfl_trip.build(2026, as_of(12), frame()).values()))
        out = project_slate("nfl", {"games": [{"id": "nfl-x", "away": "AAA", "home": "BBB",
                                               "away_x_factor": block, "home_x_factor": block}]})
        self.assertEqual(out["games"][0]["home_x_factor"]["score"], block["score"])


if __name__ == "__main__":
    unittest.main()
