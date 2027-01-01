"""CFBD depth and ESPN game logs for the CFB matchup (scripts/cfb_depth.py)."""
from scripts import cfb_depth as d


def _adv(team, line_yards, stuff, pass_rate):
    return {"team": team,
            "offense": {"lineYards": line_yards, "stuffRate": stuff, "passingPlays": {"rate": pass_rate}},
            "defense": {"lineYards": line_yards + 1, "stuffRate": stuff + 0.05,
                        "passingPlays": {"rate": pass_rate}, "ppa": 0.1}}


def test_team_advanced_ranks_both_sides_in_the_right_direction():
    rows = [_adv("A", 3.5, 0.10, 0.6), _adv("B", 2.5, 0.20, 0.4)]
    out = d.team_advanced(rows)
    a = out["a"]["run_game"]["rates"]
    assert a["off_line_yards"]["rank"] == 1          # more line yards is better
    assert a["off_stuff_rate"]["rank"] == 1          # fewer stuffs is better for an offense
    assert a["def_stuff_rate"]["rank"] == 2          # more stuffs is better for a defense
    # A tendency is ranked by "most".
    assert out["a"]["scheme"]["rates"]["off_pass_rate"]["rank"] == 1
    assert out["a"]["scheme"]["rates"]["off_pass_rate"]["better"] == "neutral"


def test_drive_start_is_the_own_yard_line_not_yards_to_the_end_zone():
    rows = [{"team": name, "offense": {"fieldPosition": {"averageStart": off}},
             "defense": {"fieldPosition": {"averageStart": deff}}}
            for name, off, deff in (("A", 69.0, 74.0), ("B", 74.0, 69.0), ("C", 71.2, 71.2))]
    out = d.team_advanced(rows)
    a = out["a"]["scheme"]["rates"]
    assert a["off_field_position"]["value"] == 31.0
    assert a["off_field_position"]["rank"] == 1       # starts closest to midfield
    assert a["def_field_position"]["value"] == 26.0
    assert a["def_field_position"]["rank"] == 3
    # A block already on the own yard line is never flipped back.
    assert d.own_yard_line_starts(out["a"]["scheme"]) == out["a"]["scheme"]


def test_a_carried_drive_start_moves_to_the_own_yard_line_once():
    old = {"rates": {
        "off_field_position": {"label": "Average starting field position", "value": 69.0,
                               "better": "neutral", "format": "num", "rank": 117, "of": 138},
        "off_pass_rate": {"label": "Pass play share", "value": 0.5}}}
    new = d.own_yard_line_starts(old)
    assert new["rates"]["off_field_position"]["value"] == 31.0
    assert new["rates"]["off_field_position"]["rank"] == 22
    assert new["rates"]["off_pass_rate"] == old["rates"]["off_pass_rate"]
    assert old["rates"]["off_field_position"]["value"] == 69.0
    assert d.own_yard_line_starts(new) == new
    assert d.own_yard_line_starts({}) == {}


def test_below_threshold_player_keeps_pool_size_at_the_lower_endpoint():
    entry = d._entry("Passing yards", 10, "high", "int", [100, 120, 140], place_outside=True)
    assert entry == {"label": "Passing yards", "value": 10, "better": "high", "format": "int", "rank": 3, "of": 3}
    assert "rank" not in d._entry("Passing yards", 10, "high", "int", [100, 120, 140])


def test_game_logs_rank_against_fbs_only_and_build_a_season_row(monkeypatch):
    def event(eid, home, away, hs, as_):
        return {"id": eid, "date": "2026-09-06T00:00Z", "status": {"type": {"completed": True}},
                "competitions": [{"neutralSite": False, "competitors": [
                    {"homeAway": "home", "score": str(hs), "team": {"id": home, "abbreviation": home, "location": home}},
                    {"homeAway": "away", "score": str(as_), "team": {"id": away, "abbreviation": away, "location": away}},
                ]}]}
    weeks = {1: [event("1", "AAA", "FCS", 50, 3), event("2", "BBB", "CCC", 20, 24)]}
    monkeypatch.setattr(d, "_week_events", lambda season, week: weeks.get(week, []))
    monkeypatch.setattr(d, "_box", lambda eid: {"teams": {}})
    logs = d.game_logs(2026, 2, {"AAA": "AAA", "CCC": "CCC"}, fbs={"aaa", "bbb", "ccc"})
    assert set(logs) == {"AAA", "CCC"}
    game = logs["AAA"]["games"][0]
    assert game["result"] == "W" and game["opponent"] == "FCS"
    assert game["points"] == {"value": 50.0, "rank": 1, "of": 3}   # the FCS side is not in the pool
    assert logs["CCC"]["season"]["points"]["of"] == 3


def test_record_and_starter_ordering():
    from scripts import publish_public_cfb_slate as cfb
    assert cfb._record([{"result": "W"}, {"result": "L"}, {"result": "W"}]) == "2-1"
    # Starter selection lives in apply_availability (tests/test_cfb_availability.py):
    # with no last game to read, the room is ordered by season attempts.
    game = {"home": "X", "home_qbs": [{"player_id": "2", "player_name": "Starter Jr.", "line": {"attempts": 40}},
                                      {"player_id": "1", "player_name": "Backup", "line": {"attempts": 90}}]}
    cfb.apply_availability([game], {}, 2026)
    assert game["home_qbs"][0]["player_name"] == "Backup"
