"""A played CBB game must not sit on the desk as scheduled.

Basketball Quant's schedule is the CBB desk's calendar, and it backfills a
finished game's result days late: on 2026-12-05 its rows for December 2 were
still "pre" and were stamped final at 10:34 that morning. Until then 71 played
games were published as scheduled with no score and were missing from every
team's game log, while ESPN had carried the finals since the night they were
played (pipeline/cbb_public/espn_boxes.fill_late_finals).
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pipeline.cbb_public.espn_boxes import espn_results, fill_late_finals  # noqa: E402

AS_OF = "2026-12-05"


def row(game_id, day="2026-12-02", state="pre", name="STATUS_SCHEDULED", home="1", away="2"):
    return {"game_id": game_id, "game_date": day, "status_type_state": state,
            "status_type_name": name, "home_id": home, "away_id": away,
            "home_score": None, "away_score": None}


class Response:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


def event(game_id, home_points, away_points, name="STATUS_FINAL", home="1", away="2"):
    return {"id": game_id, "status": {"type": {"name": name, "state": "post"}},
            "competitions": [{"competitors": [{"team": {"id": home}, "score": home_points},
                                              {"team": {"id": away}, "score": away_points}]}]}


def feed(*events, calls=None):
    def fetch(url, params):
        if calls is not None:
            calls.append(params["dates"])
        return Response({"events": list(events)})
    return fetch


class CbbLateFinalTests(unittest.TestCase):
    def test_a_played_game_takes_espns_result(self):
        schedule = [row("401", home="10", away="20")]
        filled = fill_late_finals(schedule, AS_OF, fetch=feed(event("401", "77", "61", home="10", away="20")))
        self.assertEqual(filled, {"2026-12-02": 1})
        self.assertEqual(schedule[0]["status_type_name"], "STATUS_FINAL")
        self.assertEqual(schedule[0]["status_type_state"], "post")
        self.assertIs(schedule[0]["status_type_completed"], True)
        self.assertEqual((schedule[0]["home_score"], schedule[0]["away_score"]), (77, 61))

    def test_the_schedules_own_final_is_never_rewritten(self):
        schedule = [{**row("401"), "status_type_name": "STATUS_FINAL", "status_type_state": "post",
                     "home_score": 70, "away_score": 68}]
        self.assertEqual(fill_late_finals(schedule, AS_OF, fetch=feed(event("401", "99", "11"))), {})
        self.assertEqual((schedule[0]["home_score"], schedule[0]["away_score"]), (70, 68))

    def test_a_postponement_is_left_where_the_source_put_it(self):
        for name in ("STATUS_POSTPONED", "STATUS_CANCELED"):
            with self.subTest(name=name):
                schedule = [{**row("401"), "status_type_name": name}]
                self.assertEqual(fill_late_finals(schedule, AS_OF, fetch=feed(event("401", "77", "61"))), {})
                self.assertEqual(schedule[0]["status_type_name"], name)

    def test_todays_game_is_not_promoted(self):
        schedule = [row("401", day=AS_OF)]
        self.assertEqual(fill_late_finals(schedule, AS_OF, fetch=feed(event("401", "77", "61"))), {})
        self.assertEqual(schedule[0]["status_type_name"], "STATUS_SCHEDULED")

    def test_a_game_older_than_the_window_is_left_alone(self):
        schedule = [row("401", day="2026-11-01")]
        self.assertEqual(fill_late_finals(schedule, AS_OF, fetch=feed(event("401", "77", "61"))), {})

    def test_espn_must_name_this_rows_own_two_sides(self):
        """The cross-match guard: a result is taken only when ESPN's two team
        ids are the ones the schedule row carries."""
        schedule = [row("401", home="10", away="20")]
        self.assertEqual(fill_late_finals(schedule, AS_OF,
                                          fetch=feed(event("401", "77", "61", home="10", away="99"))), {})
        self.assertIsNone(schedule[0]["home_score"])

    def test_an_espn_game_still_in_progress_is_not_a_final(self):
        schedule = [row("401")]
        self.assertEqual(fill_late_finals(schedule, AS_OF,
                                          fetch=feed(event("401", "40", "38", name="STATUS_IN_PROGRESS"))), {})

    def test_a_game_espn_does_not_carry_is_left_alone(self):
        schedule = [row("401")]
        self.assertEqual(fill_late_finals(schedule, AS_OF, fetch=feed(event("999", "77", "61"))), {})
        self.assertEqual(schedule[0]["status_type_state"], "pre")

    def test_no_game_is_invented(self):
        schedule = [row("401")]
        fill_late_finals(schedule, AS_OF, fetch=feed(event("401", "77", "61"), event("402", "80", "70")))
        self.assertEqual(len(schedule), 1)

    def test_an_unreadable_day_leaves_the_slate_on_its_own_rows(self):
        def broken(url, params):
            raise OSError("ESPN is down")
        schedule = [row("401")]
        self.assertEqual(fill_late_finals(schedule, AS_OF, fetch=broken), {})
        self.assertEqual(schedule[0]["status_type_state"], "pre")

    def test_one_call_per_day_that_needs_one(self):
        calls = []
        schedule = [row("401"), row("402"), row("403", day="2026-12-03"),
                    {**row("404", day="2026-12-04"), "status_type_name": "STATUS_FINAL"}]
        fill_late_finals(schedule, AS_OF, fetch=feed(calls=calls))
        self.assertEqual(calls, ["20261202", "20261203"])

    def test_a_scoreless_event_is_not_read_as_a_result(self):
        payload = event("401", None, None)
        schedule = [row("401")]
        self.assertEqual(fill_late_finals(schedule, AS_OF, fetch=feed(payload)), {})

    def test_results_are_keyed_by_the_event_id(self):
        got = espn_results("2026-12-02", feed(event("401", "77", "61", home="10", away="20")))
        self.assertEqual(got, {"401": ({"10": 77, "20": 61}, "STATUS_FINAL")})


if __name__ == "__main__":
    unittest.main()
