"""Sharp-money ledger (pipeline/sharp): owner 2026-12-01, "bolster our analysis
of sharp money and its ability to indicate an edge". These pin the parts a
wrong number would come from: the side and line of each snapshot, the grading
arithmetic, closing-line value, one bet per game per segment, and the gate."""
import unittest
from datetime import datetime, timezone

from pipeline.sharp import dk_splits, gate, ledger

PAGE = """
<div class="tb-se-title"><span>IND Pacers @</span><span>CLE Cavaliers</span></div><div>12/1, 7:00PM</div>
<div>Spread</div><div>IND Pacers +3.5</div><div>-110</div><div>70%</div><div>40%</div>
<div>CLE Cavaliers -3.5</div><div>-110</div><div>30%</div><div>60%</div>
<div>Total</div><div>Over 238.5</div><div>-112</div><div>20%</div><div>55%</div>
<div>Under 238.5</div><div>-108</div><div>80%</div><div>45%</div>
"""

EVENT = {"id": "1", "competitions": [{
    "date": "2026-12-02T00:00Z", "status": {"type": {"state": "pre"}},
    "competitors": [
        {"homeAway": "home", "score": "0", "team": {"displayName": "Cleveland Cavaliers", "shortDisplayName": "Cavaliers",
                                                   "abbreviation": "CLE", "name": "Cavaliers", "location": "Cleveland"}},
        {"homeAway": "away", "score": "0", "team": {"displayName": "Indiana Pacers", "shortDisplayName": "Pacers",
                                                   "abbreviation": "IND", "name": "Pacers", "location": "Indiana"}}],
    "odds": [{"pointSpread": {"home": {"open": {"line": "-5.5"}, "close": {"line": "-3.5"}},
                              "away": {"open": {"line": "+5.5"}, "close": {"line": "+3.5"}}},
              "total": {"over": {"open": {"line": "o237.5"}, "close": {"line": "o238.5"}},
                        "under": {"open": {"line": "u237.5"}, "close": {"line": "u238.5"}}}}]}]}

NOW = datetime(2026, 12, 1, 21, 0, tzinfo=timezone.utc)


class LedgerTests(unittest.TestCase):
    def rows(self):
        game = dk_splits.parse(PAGE)[0]
        event = ledger.event_view(EVENT)
        self.assertIs(ledger.match(game, [event]), event)
        return ledger.snapshot_rows("nba", game, event, NOW)

    def test_each_side_carries_its_own_line_and_split(self):
        rows = {(r["market"], r["side"]): r for r in self.rows()}
        away = rows[("spread", "away")]
        self.assertEqual((away["open"], away["line"], away["handle"], away["bets"]), (5.5, 3.5, 70.0, 40.0))
        self.assertEqual(rows[("spread", "home")]["line"], -3.5)
        self.assertEqual(rows[("total", "under")]["line"], 238.5)
        self.assertEqual(away["minutes"], 180)
        self.assertEqual(away["day"], "2026-12-01")      # 7 PM ET, not the UTC date

    def test_movement_is_read_from_the_sides_point_of_view(self):
        # Pacers opened +5.5 and now get +3.5: the market moved 2 toward Indiana.
        self.assertEqual(ledger._toward("spread", "away", 5.5, 3.5), 2.0)
        self.assertEqual(ledger._toward("spread", "home", -5.5, -3.5), -2.0)
        self.assertEqual(ledger._toward("total", "over", 237.5, 238.5), 1.0)
        self.assertEqual(ledger._toward("total", "under", 237.5, 238.5), -1.0)

    def test_grading_result_price_and_closing_line_value(self):
        rows = self.rows()
        late = [dict(r, ts="2026-12-01T23:50:00+00:00", line=r["line"] - 1.0 if r["side"] == "away" else r["line"])
                for r in rows]
        finals = {"1": {"home_score": 110.0, "away_score": 108.0}}   # Cleveland by 2
        graded = {(g["market"], g["side"], g["ts"]): g for g in ledger.grade_rows(rows + late, finals)}
        early_away = graded[("spread", "away", NOW.isoformat(timespec="seconds"))]
        self.assertEqual(early_away["result"], 1)                      # +3.5 covers a 2-point loss
        self.assertAlmostEqual(early_away["profit"], 100 / 110, places=4)
        self.assertEqual(early_away["close"], 2.5)                     # last line before the start
        self.assertEqual(early_away["clv"], 1.0)                       # got +3.5, closed +2.5
        self.assertEqual(early_away["moved_before"], 2.0)
        under = graded[("total", "under", NOW.isoformat(timespec="seconds"))]
        self.assertEqual(under["result"], 1)                           # 218 under 238.5

    def test_a_game_without_a_final_is_not_graded(self):
        self.assertEqual(ledger.grade_rows(self.rows(), {}), [])


class GateTests(unittest.TestCase):
    def bets(self, n, win_rate, gap=30.0, moved=0.0, minutes=500, sport="nba"):
        out = []
        for i in range(n):
            won = i < round(n * win_rate)
            out.append({"ts": f"2026-12-01T{i % 24:02d}:00:00", "day": "2026-12-01", "sport": sport,
                        "event_id": f"{sport}{i}", "market": "spread", "side": "home",
                        "handle": 50 + gap / 2, "bets": 50 - gap / 2, "moved_before": moved,
                        "minutes": minutes, "result": 1 if won else -1,
                        "profit": 100 / 110 if won else -1.0, "clv": 0.5})
        return out

    def test_one_game_counts_once_per_segment(self):
        row = self.bets(1, 1.0)[0]
        later = dict(row, ts="2026-12-01T23:00:00")
        segs = gate.segments([row, later])
        key = ("nba", "spread", "money 20+", "unmoved", "early (6h+)")
        self.assertEqual(len(segs[key]), 1)
        self.assertEqual(segs[key][0]["ts"], row["ts"])

    def test_a_strong_large_segment_is_proven_and_noise_is_not(self):
        rows = self.bets(400, 0.62) + self.bets(400, 0.50, gap=-20, sport="nhl")
        report = gate.report(rows)
        proven = {(s["sport"], s["gap"]) for s in report["proven"]}
        self.assertIn(("nba", "money 30+"), proven)
        self.assertFalse(any(s["sport"] == "nhl" for s in report["proven"]))

    def test_too_few_bets_is_never_proven(self):
        report = gate.report(self.bets(60, 0.70))
        self.assertEqual(report["proven"], [])

    def test_benjamini_hochberg(self):
        self.assertEqual(gate.benjamini_hochberg([0.001, 0.01, 0.04, 0.5], q=0.1), [True, True, True, False])


if __name__ == "__main__":
    unittest.main()
