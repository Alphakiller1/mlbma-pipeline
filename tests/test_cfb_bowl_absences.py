"""Opt-outs reach the desk from the model's board (owner 2026-12-29: the site
had Drew Mestemaker playing the Pop-Tarts Bowl)."""
import json
import tempfile
import unittest
from pathlib import Path

from scripts import cfb_bowl_absences as absences
from scripts import publish_public_cfb_slate as publisher

KICK = "2026-12-29T22:30:00Z"


def board(conference="Bowl absences", kickoff=KICK):
    return [{"kickoff": kickoff, "home": {"school": "Clemson"}, "away": {"school": "Oklahoma State"},
             "availability": {"home": {"report": None}, "away": {"report": {
                 "conference": conference, "designations": [
                     {"player": "Drew Mestemaker", "position": "QB", "status": "out", "reason": "Opt-Out (NFL Draft)"},
                     {"player": "Half Game", "position": "DE", "status": "out_first_half"}]}}}}]


class BowlAbsenceTests(unittest.TestCase):
    def setUp(self):
        self.slate = Path(tempfile.mkdtemp()) / "slate.json"

    def test_the_backup_starts_and_the_opt_out_stays_marked(self):
        held = absences.load(board(), self.slate)
        softer = [{"player": "D. Mestemaker", "position": "QB", "status": "Questionable"}]
        players = absences.merge_into(softer, held, "Oklahoma State", "2026-12-29T22:30Z")
        self.assertEqual([(p["player"], p["status"]) for p in players], [("Drew Mestemaker", "Out")])
        game = {"away": "OKST", "home": "CLEM", "away_injuries": {"players": players}, "away_qbs": [
            {"player_id": "1", "player_name": "Drew Mestemaker", "line": {"attempts": 435}},
            {"player_id": "2", "player_name": "Broderick Vehrs", "line": {"attempts": 16}}]}
        last = {"OKST": {"date": "2026-11-28T00:00Z", "passers": [["1", "Drew Mestemaker", 38]],
                         "appeared": [["1", "Drew Mestemaker"]]}}
        publisher.apply_availability([game], last, 2026)
        self.assertEqual(game["away_starter"], "Broderick Vehrs")
        self.assertEqual([(q["player_name"], q.get("status")) for q in game["away_qbs"]],
                         [("Broderick Vehrs", None), ("Drew Mestemaker", "Out")])

    def test_an_unreadable_board_keeps_the_published_absences(self):
        entry = absences.load(board(), self.slate)
        rows = next(iter(entry.values()))
        self.slate.write_text(json.dumps({"games": [{"kickoff_utc": KICK, "away_name": "Oklahoma State",
                                                     "away_injuries": {"players": rows}}]}), encoding="utf-8")
        self.assertEqual(absences.load([], self.slate), entry)

    def test_a_conference_report_and_another_game_are_not_read(self):
        self.assertEqual(absences.load(board("SEC"), self.slate), {})
        held = absences.load(board(), self.slate)
        self.assertEqual(absences.merge_into([], held, "Oklahoma State", "2027-01-15T00:30Z"), [])


if __name__ == "__main__":
    unittest.main()
