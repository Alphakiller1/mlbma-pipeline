"""Every CFB player's value and games missed, for the live official report
(scripts/cfb_injury_value.table and the desk's join, 2026-11-21)."""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

from scripts import cfb_injuries, cfb_injury_value as civ

ROOT = Path(__file__).resolve().parents[1]
COEF = {"QB": 10.0, "RB": 4.0, "WR": 3.0}


class TableTests(unittest.TestCase):
    def test_every_box_score_player_with_value_and_games_missed(self):
        usage = {
            "1": {"name": "Will Wilson", "shares": {"att": 0.9}, "recent": {"att": 0.3}, "missed": 2,
                  "plays": 140, "played": 8},
            "2": {"name": "Ronnie Royal III", "shares": {"tkl": 0.1}, "recent": {"tkl": 0.1}, "missed": 0,
                  "plays": 31, "played": 10},
            "3": {"name": "", "shares": {"car": 1.0}, "recent": {}, "missed": 0},
        }
        rows = civ.table(usage, COEF)
        self.assertEqual(rows, [["Ronnie Royal III", None, None, 0, 31, 10, civ.UNPRICED, 0],
                                ["Will Wilson", 9.0, 3.0, 2, 140, 8, civ.PRICED, 0]])

    def test_every_listed_player_reads_as_one_of_three_things(self):
        """Owner 2026-11-28: rate everyone, and say Negligible when a player
        genuinely cannot move the game."""
        # A share the fit priced.
        self.assertEqual(civ.basis({"att": 0.9}), civ.PRICED)
        self.assertEqual(civ.basis({"rec": 0.002}), civ.PRICED)
        # A defensive regular: measured, but tackle share carries no price.
        self.assertEqual(civ.basis({"tkl": 0.07}), civ.UNPRICED)
        self.assertEqual(civ.basis({"tkl": 0.31}), civ.UNPRICED)
        # A regular in no unit: the closing lines never moved for him.
        self.assertEqual(civ.basis({"tkl": 0.069}), civ.NEGLIGIBLE)
        self.assertEqual(civ.basis({"att": 0.0, "car": 0.0, "rec": 0.0, "tkl": 0.0}), civ.NEGLIGIBLE)
        self.assertEqual(civ.basis({}), civ.NEGLIGIBLE)
        self.assertEqual(civ.basis(None), civ.NEGLIGIBLE)

    def test_the_regular_shares_are_the_ones_the_fit_was_built_on(self):
        """One gate, one number: the reading and the fit must not drift apart."""
        source = (ROOT / "scripts" / "fit_cfb_injury_value.py").read_text(encoding="utf-8")
        for stat, share in civ.REGULAR.items():
            self.assertIn(f'"{stat}", {share:.2f}', source)

    def test_a_player_the_box_scores_never_name_stays_unrated(self):
        entries = [{"player": "Ghost Player"}]
        self.assertEqual(civ.attach(entries, {}, COEF), 0)
        self.assertIsNone(entries[0]["value"])
        self.assertNotIn("value_basis", entries[0])

    def test_a_matched_player_carries_his_reading(self):
        usage = {"1": {"name": "Ronnie Royal III", "shares": {"tkl": 0.2}, "recent": {"tkl": 0.2}, "missed": 1},
                 "2": {"name": "Deep Reserve", "shares": {"tkl": 0.01}, "recent": {}, "missed": 0}}
        entries = [{"player": "Ronnie Royal III"}, {"player": "Deep Reserve"}]
        civ.attach(entries, usage, COEF)
        self.assertEqual([e["value_basis"] for e in entries], [civ.UNPRICED, civ.NEGLIGIBLE])
        self.assertTrue(all(e["value"] is None for e in entries))

    def test_the_table_is_a_classified_slate_key(self):
        spec = json.loads((ROOT / "design" / "public_metric_classification.json").read_text(encoding="utf-8"))
        classified = {k for v in spec.values() if isinstance(v, list) for k in v}
        self.assertLessEqual({"away_value_table", "home_value_table"}, classified)


NAMES = ["Ronnie Royal, III", "Brenten \"Inky\" Jones", "Ja’Kobi Jackson", "J. Dawson", "Jalen Dawson Jr.",
         "Max Riley", "Phillip Daniels", "D'Andre Smith-Jones"]


@unittest.skipUnless(shutil.which("node"), "requires Node")
class DeskKeyTests(unittest.TestCase):
    def test_the_desk_keys_names_as_the_publisher_does(self):
        script = r"""
const fs = require('fs'), vm = require('vm');
const src = fs.readFileSync(process.argv[1] + '/dashboard/public_game_detail.js', 'utf8');
const start = src.indexOf('function cfbPlayerKey('), end = src.indexOf('function watchCfbInjuries(');
vm.runInThisContext(src.slice(start, end));
const names = JSON.parse(process.argv[2]);
const game = { away_value_table: [['Will Wilson', 9, 3, 2, 140, 8], ['Will Walker', 1, 1, 0, 0, 1],
  ['Ronnie Royal III', null, null, 0, 31, 10], ['Max Riley', null, null, 3, 31, 6]] };
const values = { wwilson: cfbPlayerRow(game, 'away', 'W. Wilson'), rroyal: cfbPlayerRow(game, 'away', 'Ronnie Royal, III') };
process.stdout.write(JSON.stringify({ keys: names.map(cfbPlayerKey), values: values,
  logged: ['Will Wilson', 'Ronnie Royal, III', 'Max Riley', 'Will Walker', 'Nobody Here'].map(n => cfbLogged(game, 'away', n)) }));
"""
        done = subprocess.run([shutil.which("node"), "-e", script, str(ROOT), json.dumps(NAMES)],
                              capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr[-1500:])
        out = json.loads(done.stdout)
        self.assertEqual(out["keys"], [cfb_injuries._key(n) for n in NAMES])
        # Will Wilson and Will Walker share "wwilson"? No: "wwilson" and "wwalker" - both kept.
        self.assertEqual(out["values"]["wwilson"], ["Will Wilson", 9, 3, 2, 140, 8])
        self.assertEqual(out["values"]["rroyal"], ["Ronnie Royal III", None, None, 0, 31, 10])
        # Plays logged ranked among the roster's players with any; ties share a place.
        wilson, royal, riley, walker, nobody = out["logged"]
        self.assertEqual(wilson, {"count": 140, "games": 8, "starts": 0, "place": {"rank": 1, "of": 3}})
        self.assertEqual((royal["place"], riley["place"]), ({"rank": 2, "of": 3}, {"rank": 2, "of": 3}))
        self.assertEqual(walker, {"count": 0, "games": 1, "starts": 0, "place": None})
        self.assertIsNone(nobody)

    def test_teammates_who_share_a_key_are_told_apart_by_full_name(self):
        script = r"""
const fs = require('fs'), vm = require('vm');
const src = fs.readFileSync(process.argv[1] + '/dashboard/public_game_detail.js', 'utf8');
vm.runInThisContext(src.slice(src.indexOf('function cfbPlayerKey('), src.indexOf('function watchCfbInjuries(')));
const game = { home_value_table: [['Jalen Smith', 2, 2, 0, 9, 2], ['Jordan Smith', 1, 1, 0, 4, 2], ['Max Riley', null, null, 3, 0, 0]] };
process.stdout.write(JSON.stringify(['Jalen Smith', 'Jordan Smith', 'J. Smith', 'M. Riley'].map(n => (cfbPlayerRow(game, 'home', n) || [null])[0])));
"""
        done = subprocess.run([shutil.which("node"), "-e", script, str(ROOT)],
                              capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr[-1500:])
        self.assertEqual(json.loads(done.stdout), ["Jalen Smith", "Jordan Smith", None, "Max Riley"])


if __name__ == "__main__":
    unittest.main()
