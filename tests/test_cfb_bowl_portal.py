"""Bowl availability on the CFB desk (owner 2026-12-22).

Covers and RotoWire carry injuries. The biggest reason a player misses a bowl
is not an injury, and a bowl is non-conference so no availability report is
filed for it either. The whole 47-game bowl slate carried 61 listed players
across 94 team-sides - 0.65 a team, one of them a departure - while CFBD had
351 portal entries at those same schools.
"""
import json
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from scripts import cfb_depth, cfb_portal

ROOT = Path(__file__).resolve().parents[1]

ROWS = [
    {"firstName": "Baylor", "lastName": "Hayes", "position": "QB", "origin": "Tulsa",
     "destination": None, "transferDate": "2026-12-01T00:00:00.000Z"},
    {"firstName": "Late", "lastName": "Leaver", "position": "WR", "origin": "Tulsa",
     "destination": "Texas", "transferDate": "2026-12-19T00:00:00.000Z"},
    {"firstName": "No", "lastName": "Date", "position": "RB", "origin": "Tulsa",
     "destination": None, "transferDate": None},
    {"firstName": "Nameless", "lastName": "", "position": "LB", "origin": "Tulsa",
     "transferDate": "2026-12-02T00:00:00.000Z"},
]
TULSA = cfb_depth._norm("Tulsa")
BOWL = datetime(2026, 12, 15, tzinfo=timezone.utc)


def departures(rows=ROWS):
    with mock.patch.object(cfb_portal.cfb_depth, "cfbd", return_value=rows):
        return cfb_portal.departures(2026)


class PortalTests(unittest.TestCase):
    def test_the_window_is_filed_under_the_following_year(self):
        """CFBD files the window that opens during a season under year+1, so
        asking for the season being played returns last winter's cycle."""
        with mock.patch.object(cfb_portal.cfb_depth, "cfbd", return_value=[]) as call:
            cfb_portal.departures(2026)
        self.assertEqual(call.call_args.kwargs.get("year"), 2027)

    def test_a_departure_is_not_published_as_an_injury(self):
        entry = departures()[TULSA][0]
        self.assertEqual(entry["injury"], "Transfer Portal")
        self.assertTrue(entry["departed"])
        self.assertEqual(entry["source"], cfb_portal.SOURCE)
        self.assertEqual(entry["status"], "Out")

    def test_a_row_with_no_player_name_is_dropped(self):
        self.assertNotIn("Nameless", [e["player"] for e in departures()[TULSA]])

    def test_only_departures_before_kickoff_describe_the_game(self):
        kept = [e["player"] for e in cfb_portal.before(departures()[TULSA], BOWL)]
        self.assertIn("Baylor Hayes", kept)
        self.assertNotIn("Late Leaver", kept)   # left four days after the bowl
        self.assertIn("No Date", kept)          # undated: kept, never hidden

    def test_no_kickoff_keeps_them_all(self):
        self.assertEqual(len(cfb_portal.before(departures()[TULSA], None)), 3)

    def test_an_unreadable_portal_is_empty_not_an_error(self):
        with mock.patch.object(cfb_portal.cfb_depth, "cfbd", return_value=None):
            self.assertEqual(cfb_portal.departures(2026), {})
        self.assertEqual(cfb_portal.before(None, BOWL), [])

    def test_a_player_the_injury_report_already_names_is_not_doubled(self):
        """RotoWire files some departures itself; two rows would count him twice."""
        held = {TULSA: [{"player": "Baylor Hayes", "status": "Out", "injury": "Transfer Portal"}]}
        added = cfb_portal.merge_into(held, {TULSA: departures()[TULSA]})
        names = [e["player"] for e in held[TULSA]]
        self.assertEqual(added, 2)
        self.assertEqual(names.count("Baylor Hayes"), 1)

    def test_merging_into_a_school_with_no_report_still_lists_them(self):
        held = {}
        cfb_portal.merge_into(held, {TULSA: departures()[TULSA]})
        self.assertEqual(len(held[TULSA]), 3)


class DeskTests(unittest.TestCase):
    def test_the_desk_zeroes_a_departure_play_rate(self):
        js = (ROOT / "dashboard" / "public_game_detail.js").read_text(encoding="utf-8")
        self.assertIn("if (pl.departed)", js)
        self.assertIn("Entered the transfer portal", js)
        self.assertIn("he has left the program", js)

    def test_the_date_he_left_reaches_the_updated_column(self):
        """It is the only date a departure has, and the desk renders an ISO
        date; without it the row read "Date not listed" beside one we hold."""
        entry = departures()[TULSA][0]
        self.assertEqual(entry["updated"], entry["entered"])
        js = (ROOT / "dashboard" / "public_game_detail.js").read_text(encoding="utf-8")
        self.assertIn("function injuryDate", js)   # parses YYYY-MM-DD

    def test_the_published_departure_fields_are_classified(self):
        """An unclassified key stops the whole CFB slate at the boundary."""
        spec = json.loads((ROOT / "design" / "public_metric_classification.json").read_text(encoding="utf-8"))
        classified = {k for v in spec.values() if isinstance(v, list) for k in v}
        entry = departures()[TULSA][0]
        missing = sorted(k for k in entry if k not in classified)
        self.assertEqual(missing, [], missing)


if __name__ == "__main__":
    unittest.main()
