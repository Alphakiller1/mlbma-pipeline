from __future__ import annotations

import json
import unittest
from unittest.mock import patch

from scripts import publish_public_cfb_slate as cfb
from scripts import validate_public_fields as public_fields


class CfbCurrentSeasonTests(unittest.TestCase):
    def test_scheme_parser_keeps_coverage_front_pressure_and_matchup_plan(self):
        page = '''
        <div class="dm-side"><div><div class="name">Away U</div>
        <div class="sub">Air Raid · Pass-heavy</div>
        <div class="rate">56.0% pass on competitive downs</div></div></div>
        <div class="dm-side"><div><div class="name">Home U</div>
        <div class="sub">Power Spread · Run-heavy</div>
        <div class="rate">42.0% pass on competitive downs</div></div></div>
        <div class="dm-tier t2"><div><strong>Away U offence</strong><dl class="mb-0">
        <dt>Expected play caller</dt><dd>Coach A</dd>
        <dt>Facing</dt><dd>Home U — 3-3-5, Two-high zone-match leaning, Simulated pressure</dd>
        <dt>Attack vs man</dt><dd>Use crossers.</dd><dt>Attack vs zone</dt><dd>Use spacing.</dd>
        <dt>Versus pressure</dt><dd>Use hot throws.</dd><dt>Primary failure mode</dt><dd>Sacks.</dd>
        <dt>Confidence</dt><dd>High</dd></dl></div></div>
        <div class="dm-tier t2"><div><strong>Home U offence</strong><dl class="mb-0">
        <dt>Expected play caller</dt><dd>Coach B</dd>
        <dt>Facing</dt><dd>Away U — 4-2-5, Man-match leaning, Balanced pressure menu</dd>
        </dl></div></div><p>metric season 2025</p>
        '''
        profiles = cfb.parse_scheme_matchup(page, 2026)
        away = profiles["name:awayu"]
        home = profiles["name:homeu"]
        self.assertEqual(away["offense_scheme"]["family"], "Air Raid")
        self.assertEqual(away["defense_scheme"]["coverage_leaning"], "Man-match leaning")
        self.assertEqual(home["defense_scheme"]["front"], "3-3-5")
        self.assertEqual(home["defense_scheme"]["pressure_profile"], "Simulated pressure")
        self.assertEqual(away["matchup_plan"]["attack_vs_zone"], "Use spacing.")
        self.assertEqual(away["metric_season"], 2025)

    def test_sp_plus_parser_publishes_all_four_ranked_units(self):
        rows = []
        for place in range(1, 131):
            rows.append(
                f'<tr wire:key="sp-rating-{place}"><td>{place}. Team {place} (4-0)'
                f'<img src="http://a.espncdn.com/i/teamlogos/ncaa/500/{place}.png"></td>'
                f'<td>{30 - place / 10:.1f}</td><td>{40 - place / 10:.1f} ({place})</td>'
                f'<td>{10 + place / 10:.1f} ({place})</td><td>0.5 ({place})</td></tr>'
            )
        ratings = cfb.parse_sp_plus(
            '<meta content="Updated for the 2026 season">' + "".join(rows), 2026
        )
        team = ratings["id:1"]
        self.assertEqual(team["overall"]["rank"], 1)
        self.assertEqual(team["offense"]["of"], 130)
        self.assertEqual(team["defense"]["value"], 10.1)
        self.assertEqual(team["special_teams"]["rank"], 1)
        self.assertIn("not FTN DVOA", team["method"])

    def test_espn_response_must_match_requested_regular_season(self):
        stale = {
            "requestedSeason": {"year": 2025, "type": {"type": 2}},
            "categories": [],
            "teams": [],
        }
        with patch.object(cfb, "fetch_json", return_value=stale):
            with self.assertRaisesRegex(RuntimeError, "season mismatch"):
                cfb.load_espn_stats(2026)

    def test_postseason_stats_keep_current_season_totals(self):
        payload = {'requestedSeason': {'year': 2026, 'type': {'type': 3}}, 'teams': [], 'categories': []}
        with patch.object(cfb, 'fetch_json', return_value=payload):
            self.assertEqual(cfb.load_espn_stats(2026), {})

    def test_postseason_advances_past_regular_week_and_keeps_tbd_games_distinct(self):
        def event(ident, home):
            return {'id': ident, 'season': {'year': 2026, 'type': 3}, 'week': {'number': 1},
                    'date': '2027-01-15T00:30Z', 'competitions': [{'neutralSite': True,
                    'notes': [{'headline': 'College Football Playoff Semifinal'}],
                    'competitors': [{'homeAway': 'away', 'team': {'id': '-2', 'abbreviation': 'TBD', 'location': 'TBD'}},
                                    {'homeAway': 'home', 'team': {'id': '-1', 'abbreviation': home, 'location': home}}]}]}
        payload = {'season': {'year': 2026, 'type': 3}, 'week': {'number': 1},
                   'events': [event('100', 'TBD'), event('101', 'TBD')]}
        for board_week in (15, 17):
            with self.subTest(board_week=board_week), patch.object(cfb, 'fetch_json', return_value=payload):
                # Once the model reaches week 17 it still carries only assigned
                # matchups. It must not replace the full public bracket.
                week, games, events, source = cfb.load_current_schedule(
                    2026, [{'away': {'school': 'Known'}, 'home': {'school': 'Team'}}], {'week': board_week})
            self.assertEqual((week, source), (17, 'ESPN FBS scoreboard'))
            self.assertEqual(len(games), 2)
            self.assertNotEqual(games[0]['away']['abbreviation'], games[1]['away']['abbreviation'])
            self.assertEqual(events[('TBD-100', 'TBD-100')]['event_name'], 'College Football Playoff Semifinal')
            self.assertTrue(all(g['neutral'] for g in games))

    def test_team_form_rejects_a_prior_season_row(self):
        team = {"season": 2025, "own": {}, "opp": {}}
        self.assertIsNone(cfb.form_for(team, {}, 2026))

    def test_current_fbs_week_can_advance_past_the_model_board(self):
        season = {"year": 2026, "type": 2}
        week = {"number": 13}
        event = {
            "season": season, "week": week, "date": "2026-11-27T22:00Z",
            "competitions": [{
                "competitors": [
                    {"homeAway": "away", "team": {"id": "2084", "abbreviation": "BUFF", "location": "Buffalo"}},
                    {"homeAway": "home", "team": {"id": "195", "abbreviation": "OHIO", "location": "Ohio",
                                                  "conferenceId": "15"}},
                ],
            }],
        }
        scoreboard = {"season": season, "week": week, "events": [event]}
        model_games = [{"away": {"abbreviation": "BUF", "school": "Buffalo", "logo": "https://example.com/2084.png"}}]
        with patch.object(cfb, "fetch_json", return_value=scoreboard):
            found_week, games, events, source = cfb.load_current_schedule(2026, model_games, {"week": 12})
        self.assertEqual((found_week, source), (13, "ESPN FBS scoreboard"))
        self.assertEqual(games[0]["away"]["abbreviation"], "BUF")
        self.assertEqual(games[0]["home"]["conference"], "Mid-American")
        self.assertEqual(events[("buffalo", "ohio")]["kickoff_utc"], event["date"])

    def test_a_wrong_season_scoreboard_keeps_the_model_week(self):
        games = [{"id": "current"}]
        with patch.object(cfb, "fetch_json", return_value={"season": {"year": 2025, "type": 2}, "week": {"number": 13}}), \
             patch.object(cfb, "load_espn_events", return_value=[]) as read_events:
            self.assertEqual(cfb.load_current_schedule(2026, games, {"week": 12}), (12, games, {}, "CFB model board"))
        read_events.assert_called_once_with(12)

    def test_postseason_feed_outage_cannot_publish_a_short_model_only_bracket(self):
        with patch.object(cfb, 'fetch_json', side_effect=RuntimeError('provider unavailable')):
            with self.assertRaisesRegex(RuntimeError, 'full current postseason schedule'):
                cfb.load_current_schedule(2026, [{'id': 'assigned-game'}], {'week': 17})

    def test_completed_bowl_keeps_published_team_code_after_leaving_the_model(self):
        event = {'id': '1', 'season': {'year': 2026, 'type': 3}, 'week': {'number': 1},
                 'date': '2026-12-16T22:00Z', 'competitions': [{'competitors': [
                     {'homeAway': 'away', 'team': {'id': '2084', 'abbreviation': 'BUFF', 'location': 'Buffalo'}},
                     {'homeAway': 'home', 'team': {'id': '249', 'abbreviation': 'UNT', 'location': 'North Texas'}}]}]}
        payload = {'season': {'year': 2026, 'type': 3}, 'week': {'number': 1}, 'events': [event]}
        previous = {'season': 2026, 'games': [{'away': 'BUF', 'away_name': 'Buffalo',
                                             'away_logo': 'https://example.com/2084.png'}]}
        with patch.object(cfb, 'fetch_json', return_value=payload), patch.object(cfb, 'OUT') as output:
            output.read_text.return_value = json.dumps(previous)
            _, games, _, _ = cfb.load_current_schedule(2026, [], {'week': 17})
        self.assertEqual(games[0]['away']['abbreviation'], 'BUF')

    def test_efficiency_and_trench_rates_are_derived_from_observed_counts(self):
        team = {
            "season": 2026,
            "own": {
                "general": {"gamesPlayed": 2, "fumblesRecovered": 1},
                "passing": {
                    "passingAttempts": 50, "sacks": 5, "sackYardsLost": 35,
                    "completions": 32, "passingYards": 400, "totalPoints": 56,
                    "passingTouchdowns": 4, "interceptions": 2,
                },
                "rushing": {"rushingAttempts": 45, "rushingYards": 225},
                "miscellaneous": {
                    "firstDowns": 42, "firstDownsPassing": 24, "firstDownsRushing": 18,
                },
            },
            "opp": {
                "general": {"gamesPlayed": 2},
                "passing": {
                    "passingAttempts": 60, "sacks": 6, "sackYardsLost": 42,
                    "completions": 35, "passingYards": 420, "totalPoints": 34,
                    "passingTouchdowns": 3, "interceptions": 3,
                },
                "rushing": {"rushingAttempts": 34, "rushingYards": 136},
                "miscellaneous": {
                    "firstDowns": 31, "firstDownsPassing": 20, "firstDownsRushing": 11,
                },
            },
        }
        self.assertAlmostEqual(cfb.derived_rate(team, "own", "sack_rate"), 5 / 55)
        self.assertAlmostEqual(cfb.derived_rate(team, "own", "yards_per_play"), 625 / 95)
        self.assertAlmostEqual(cfb.derived_rate(team, "opp", "points_per_play"), 34 / 94)
        self.assertAlmostEqual(cfb.derived_rate(team, "opp", "disruption_rate"), 10 / 94)
        self.assertAlmostEqual(cfb.derived_rate(team, "own", "yards_per_completion"), 12.5)
        self.assertAlmostEqual(cfb.derived_rate(team, "opp", "pass_touchdown_rate"), 3 / 60)
        self.assertAlmostEqual(cfb.derived_rate(team, "opp", "interception_rate"), 3 / 60)
        self.assertAlmostEqual(cfb.derived_rate(team, "own", "dropbacks_per_game"), 27.5)

        pools = {spec[0]: [cfb.derived_rate(team, spec[1], spec[2])]
                 for spec in cfb.DERIVED_SPEC}
        form = cfb.form_for(team, pools, 2026)
        self.assertIn("off_points_per_play", form["rates"])
        self.assertIn("def_sack_rate", form["rates"])
        # Owner 2026-10-01: pace and play mix carry their place too, ranked
        # by "most" (1st = most plays per game).
        self.assertEqual(form["rates"]["off_plays_pg"]["rank"], 1)
        self.assertEqual(form["rates"]["off_plays_pg"]["better"], "neutral")
        self.assertEqual(form["rates"]["def_sack_rate"]["rank"], 1)

    def test_official_play_counts_and_dropbacks(self):
        # Eastern Michigan at Western Michigan, November 17, 2026.
        team = {
            "own": {
                "general": {"gamesPlayed": 1},
                "passing": {"passingAttempts": 25, "sacks": 3},
                "rushing": {"rushingAttempts": 42},
            },
            "opp": {
                "general": {"gamesPlayed": 1},
                "passing": {"passingAttempts": 18, "sacks": 1},
                "rushing": {"rushingAttempts": 43},
            },
        }
        self.assertEqual(cfb.derived_rate(team, "own", "plays_per_game"), 67)
        self.assertEqual(cfb.derived_rate(team, "opp", "plays_per_game"), 61)
        self.assertEqual(cfb.derived_rate(team, "own", "dropbacks_per_game"), 28)
        self.assertAlmostEqual(cfb.derived_rate(team, "opp", "pass_rate"), 19 / 61)

    def test_defensive_rates_keep_their_published_sample(self):
        team = {
            "season": 2026,
            "own": {"general": {"gamesPlayed": 11, "fumblesRecovered": 8}},
            "opp": {
                "general": {"gamesPlayed": 10},
                "passing": {"passingAttempts": 296, "sacks": 15, "interceptions": 7},
                "rushing": {"rushingAttempts": 339},
            },
        }
        form = cfb.form_for(team, {"def_sacks": [1.5]}, 2026)
        self.assertEqual((form["games"], form["opponent_games"]), (11, 10))
        self.assertEqual(form["rates"]["def_sacks"]["value"], 1.5)
        self.assertEqual(form["rates"]["def_plays_pg"]["value"], 63.5)
        self.assertNotIn("def_disruption_rate", form["rates"])
        classification = json.loads(public_fields.CLASSIFICATION.read_text(encoding="utf-8"))
        self.assertEqual(public_fields.classify_artifact(
            classification, {"games": [{"away_form": form, "home_form": form}]}, "CFB slate"
        ), [])


if __name__ == "__main__":
    unittest.main()


def test_publisher_refuses_a_short_pull(tmp_path, monkeypatch):
    """A slate where most games lack unit profiles is a broken pull, not a quiet
    week: the published slate must be kept, not overwritten."""
    out = tmp_path / "slate.json"
    out.write_text('{"games": ["previous"]}', encoding="utf-8")
    monkeypatch.setattr(cfb, "OUT", out)
    monkeypatch.setattr(cfb, "load_board_games",
                        lambda: ([{"id": 1}, {"id": 2}], {"season": cfb.datetime.now(cfb.timezone.utc).year}))
    monkeypatch.setattr(cfb, "load_espn_stats", lambda season: {})
    monkeypatch.setattr(cfb, "load_current_schedule", lambda season, games, board: (8, games, {}, "CFB model board"))
    monkeypatch.setattr(cfb, "load_sp_plus", lambda season: {})
    monkeypatch.setattr(cfb, "load_scheme_profiles", lambda season, week, schools=None: {})
    monkeypatch.setattr(cfb, "event_index", lambda events: {})
    monkeypatch.setattr(cfb, "load_depth", lambda *args: {})
    monkeypatch.setattr(cfb, "public_game", lambda raw, *a: {"id": raw["id"]})
    assert cfb.main() == 1
    assert out.read_text(encoding="utf-8") == '{"games": ["previous"]}'


def test_a_cfbd_outage_keeps_the_power_league_line(tmp_path):
    # 2026-11-20: CFBD answered 429 and the slate kept every school's power
    # block but dropped the league line beside them.
    out = tmp_path / "slate.json"
    out.write_text(json.dumps({"season": 2026, "power": {"home_court": 3.063, "league_mean": 26.59,
                                                          "through_week": 12}}), encoding="utf-8")
    assert cfb.previous_power(2026, out) == {"home_court": 3.063, "league_mean": 26.59, "through_week": 12}
    assert cfb.previous_power(2027, out) is None
    out.write_text(json.dumps({"season": 2026}), encoding="utf-8")
    assert cfb.previous_power(2026, out) is None
