#!/usr/bin/env python3
"""Build the public CFB research slate with observed team rates.

Fixtures can advance with ESPN when the model board is behind. Season-to-date
rates come from ESPN's published team statistics and are ranked against that
same FBS pool. Nothing here is a projection or a priced edge.
"""
from __future__ import annotations

import json
import re
import unicodedata
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from html import unescape
from html.parser import HTMLParser
from pathlib import Path

try:  # run as a script (scripts/ on the path) or imported as scripts.*
    import cfb_charting
    import cfb_depth
    import cfb_pace
    import cfb_penalties
    import cfb_run_lanes
    import cfb_strength
    import cfb_bowl_absences
    import cfb_portal
    import cfb_trip
    import cfb_injuries
    import cfb_injury_value
    import cfb_power
except ImportError:  # pragma: no cover - package import in tests
    from scripts import (cfb_charting, cfb_depth, cfb_injuries, cfb_injury_value, cfb_pace, cfb_penalties,
                         cfb_bowl_absences, cfb_portal, cfb_power, cfb_run_lanes, cfb_strength,
                         cfb_trip)

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "public" / "cfb" / "slate.json"
# Share of games that must carry both schools' unit profiles before the slate
# is written; below it the pull is treated as broken, not as a quiet week.
MIN_FORM_SHARE = 0.6
BOARD_URL = "https://alphakiller1.github.io/cfb-model/board.json"
STATS_URL = (
    "https://site.web.api.espn.com/apis/common/v3/sports/football/"
    "college-football/statistics/byteam?region=us&lang=en&contentorigin=espn&limit=300"
)
# groups=80 is FBS. Without it ESPN serves only its featured (Top 25) games:
# 17 of the 56 on 2026-10-20, so the rest of the slate published no venue,
# broadcast, weather, score or state - finals stayed "scheduled".
FBS_SCOREBOARD_URL = ("https://site.api.espn.com/apis/site/v2/sports/football/college-football/"
                      "scoreboard?groups=80&limit=400")
SCOREBOARD_URL = FBS_SCOREBOARD_URL + "&seasontype=2&week={week}"
FBS_CONFERENCES = {
    "1": "ACC", "4": "Big 12", "5": "Big Ten", "8": "SEC", "9": "Pac-12",
    "12": "Conference USA", "15": "Mid-American", "17": "Mountain West",
    "18": "FBS Independents", "37": "Sun Belt", "151": "American Athletic",
}
SP_PLUS_URL = "https://cfbupdate.com/sp-ratings"
SCHEME_WEEK_URL = (
    "https://deepmetricanalytics.com/college-football/{season}/scheme-matchups/week-{week}"
)
SCHEME_ORIGIN = "https://deepmetricanalytics.com"
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json",
    "Referer": "https://www.espn.com/college-football/scoreboard",
}

# Keys name what they hold. They once reused the CFB model's efficiency names
# (off_ppa held points per game, off_successRate third-down rate,
# off_explosiveness yards per pass, off_stuffRate yards per rush), so merging
# the model's slate would have printed PPA under "Points/G" and a stuff rate,
# where lower is better, under "Yds/Rush".
FORM_SPEC = (
    ("off_ppg", "own", "passing", "totalPointsPerGame",
     "Points per game", "high", "num"),
    ("def_ppg", "opp", "passing", "totalPointsPerGame",
     "Points allowed per game", "low", "num"),
    ("off_ypg", "own", "passing", "yardsPerGame",
     "Yards per game", "high", "num"),
    ("def_ypg", "opp", "passing", "yardsPerGame",
     "Yards allowed per game", "low", "num"),
    ("off_third_down", "own", "miscellaneous", "thirdDownConvPct",
     "Offense third-down rate", "high", "pct"),
    ("def_third_down", "opp", "miscellaneous", "thirdDownConvPct",
     "Third-down rate allowed", "low", "pct"),
    ("off_fourth", "own", "miscellaneous", "fourthDownConvPct",
     "Fourth-down rate", "high", "pct"),
    ("def_fourth", "opp", "miscellaneous", "fourthDownConvPct",
     "Fourth-down rate allowed", "low", "pct"),
    ("off_first_downs", "own", "miscellaneous", "firstDowns",
     "First downs per game", "high", "pg"),
    ("def_first_downs", "opp", "miscellaneous", "firstDowns",
     "First downs allowed per game", "low", "pg"),
    ("off_ypa", "own", "passing", "yardsPerPassAttempt",
     "Yards per pass attempt", "high", "num"),
    ("def_ypa", "opp", "passing", "yardsPerPassAttempt",
     "Yards per pass allowed", "low", "num"),
    ("off_pass_ypg", "own", "passing", "passingYardsPerGame",
     "Passing yards per game", "high", "num"),
    ("def_pass_ypg", "opp", "passing", "passingYardsPerGame",
     "Passing yards allowed per game", "low", "num"),
    ("off_comp", "own", "passing", "completionPct",
     "Completion rate", "high", "pct"),
    ("def_comp", "opp", "passing", "completionPct",
     "Completion rate allowed", "low", "pct"),
    ("off_qbr", "own", "passing", "QBRating",
     "Passer rating", "high", "num"),
    ("def_qbr", "opp", "passing", "QBRating",
     "Passer rating allowed", "low", "num"),
    ("off_pass_td", "own", "passing", "passingTouchdowns",
     "Passing TDs per game", "high", "pg"),
    ("def_pass_td", "opp", "passing", "passingTouchdowns",
     "Passing TDs allowed per game", "low", "pg"),
    ("off_int", "own", "passing", "interceptions",
     "INTs thrown per game", "low", "pg"),
    ("def_int", "opp", "passing", "interceptions",
     "INTs forced per game", "high", "pg"),
    ("off_sacks", "own", "passing", "sacks",
     "Sacks taken per game", "low", "pg"),
    ("def_sacks", "opp", "passing", "sacks",
     "Sacks per game", "high", "pg"),
    ("off_ypc", "own", "rushing", "yardsPerRushAttempt",
     "Yards per rush attempt", "high", "num"),
    ("def_ypc", "opp", "rushing", "yardsPerRushAttempt",
     "Yards per rush allowed", "low", "num"),
    ("off_rush_ypg", "own", "rushing", "rushingYardsPerGame",
     "Rushing yards per game", "high", "num"),
    ("def_rush_ypg", "opp", "rushing", "rushingYardsPerGame",
     "Rushing yards allowed per game", "low", "num"),
    ("off_rush_td", "own", "rushing", "rushingTouchdowns",
     "Rushing TDs per game", "high", "pg"),
    ("def_rush_td", "opp", "rushing", "rushingTouchdowns",
     "Rushing TDs allowed per game", "low", "pg"),
    ("off_fg", "own", "kicking", "fieldGoalPct",
     "Field-goal rate", "high", "pct"),
    ("off_punt", "own", "punting", "netAvgPuntYards",
     "Net punt average", "high", "num"),
    ("off_kr", "own", "returning", "yardsPerKickReturn",
     "Kick-return average", "high", "num"),
    ("off_pr", "own", "returning", "yardsPerPuntReturn",
     "Punt-return average", "high", "num"),
    ("off_pen", "own", "miscellaneous", "totalPenaltyYards",
     "Penalty yards per game", "low", "pg"),
)

# Rates ESPN does not publish directly, derived only from the same season and
# split as FORM_SPEC.  These are the football equivalents the NFL desk uses to
# describe efficiency, pace and line play.  They are deliberately named for
# their observable inputs: no derived value is relabelled as DVOA, havoc or
# another proprietary/charted statistic.
DERIVED_SPEC = (
    ("off_points_per_play", "own", "points_per_play",
     "Points per offensive play", "high", "num2"),
    ("def_points_per_play", "opp", "points_per_play",
     "Points allowed per defensive play", "low", "num2"),
    ("off_yards_per_play", "own", "yards_per_play",
     "Yards per offensive play", "high", "num"),
    ("def_yards_per_play", "opp", "yards_per_play",
     "Yards allowed per defensive play", "low", "num"),
    ("off_first_down_rate", "own", "first_down_rate",
     "First downs per offensive play", "high", "pct"),
    ("def_first_down_rate", "opp", "first_down_rate",
     "First downs allowed per defensive play", "low", "pct"),
    ("off_plays_pg", "own", "plays_per_game",
     "Offensive plays per game", "neutral", "num"),
    ("def_plays_pg", "opp", "plays_per_game",
     "Defensive plays faced per game", "neutral", "num"),
    ("off_pass_rate", "own", "pass_rate",
     "Dropback share", "neutral", "pct"),
    ("def_pass_rate", "opp", "pass_rate",
     "Opponent dropback share", "neutral", "pct"),
    ("off_sack_rate", "own", "sack_rate",
     "Sacks allowed per dropback", "low", "pct"),
    ("def_sack_rate", "opp", "sack_rate",
     "Sacks generated per opponent dropback", "high", "pct"),
    ("off_sack_yards_pg", "own", "sack_yards_per_game",
     "Sack yards lost per game", "low", "num"),
    ("def_sack_yards_pg", "opp", "sack_yards_per_game",
     "Opponent sack yards lost per game", "high", "num"),
    ("off_rush_attempts_pg", "own", "rush_attempts_per_game",
     "Rushing attempts per game", "neutral", "num"),
    ("def_rush_attempts_pg", "opp", "rush_attempts_per_game",
     "Opponent rushing attempts per game", "neutral", "num"),
    ("off_rush_first_rate", "own", "rush_first_down_rate",
     "Rushing first downs per attempt", "high", "pct"),
    ("def_rush_first_rate", "opp", "rush_first_down_rate",
     "Rushing first downs allowed per attempt", "low", "pct"),
    ("off_pass_first_rate", "own", "pass_first_down_rate",
     "Passing first downs per attempt", "high", "pct"),
    ("def_pass_first_rate", "opp", "pass_first_down_rate",
     "Passing first downs allowed per attempt", "low", "pct"),
    ("off_yards_per_completion", "own", "yards_per_completion",
     "Yards per completion", "high", "num"),
    ("def_yards_per_completion", "opp", "yards_per_completion",
     "Yards allowed per completion", "low", "num"),
    ("off_pass_td_rate", "own", "pass_touchdown_rate",
     "Passing touchdowns per attempt", "high", "pct"),
    ("def_pass_td_rate", "opp", "pass_touchdown_rate",
     "Passing touchdowns allowed per attempt", "low", "pct"),
    ("off_interception_rate", "own", "interception_rate",
     "Interceptions thrown per attempt", "low", "pct"),
    ("def_interception_rate", "opp", "interception_rate",
     "Interceptions forced per opponent attempt", "high", "pct"),
    ("off_dropbacks_pg", "own", "dropbacks_per_game",
     "Dropbacks per game", "neutral", "num"),
    ("def_dropbacks_pg", "opp", "dropbacks_per_game",
     "Opponent dropbacks per game", "neutral", "num"),
    ("def_disruption_rate", "opp", "disruption_rate",
     "Sacks plus takeaways per defensive play", "high", "pct"),
)


def fetch_json(url: str) -> dict:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=45) as response:
        raw = response.read()
    if not raw:
        raise RuntimeError(f"empty response from {url}")
    return json.loads(raw)


def fetch_text(url: str) -> str:
    headers = dict(HEADERS)
    headers["Accept"] = "text/html,application/xhtml+xml"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=45) as response:
        raw = response.read()
    if not raw:
        raise RuntimeError(f"empty response from {url}")
    return raw.decode("utf-8", errors="replace")


class _SpPlusParser(HTMLParser):
    """Read the public SP+ table without depending on its presentation CSS."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: list[tuple[list[str], str | None]] = []
        self._active = False
        self._in_cell = False
        self._cells: list[list[str]] = []
        self._team_id: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if tag == "tr" and str(values.get("wire:key") or "").startswith("sp-rating-"):
            self._active = True
            self._cells = []
            self._team_id = None
        elif self._active and tag == "td":
            self._in_cell = True
            self._cells.append([])
        elif self._active and tag == "img" and self._team_id is None:
            hit = re.search(r"/ncaa/(?:500|500-dark)/(\d+)\.png", values.get("src") or "")
            if hit:
                self._team_id = hit.group(1)

    def handle_data(self, data: str) -> None:
        if self._active and self._in_cell and self._cells:
            self._cells[-1].append(data)

    def handle_endtag(self, tag: str) -> None:
        if self._active and tag == "td":
            self._in_cell = False
        elif self._active and tag == "tr":
            cells = [" ".join("".join(parts).split()) for parts in self._cells]
            self.rows.append((cells, self._team_id))
            self._active = False
            self._in_cell = False


def normalize_school(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(value or "").lower())


def _sp_component(text: str) -> tuple[float, int | None]:
    value = re.search(r"[-+]?\d+(?:\.\d+)?", text)
    place = re.search(r"\((\d+)\)", text)
    if not value:
        raise ValueError(f"missing SP+ value in {text!r}")
    return float(value.group()), int(place.group(1)) if place else None


def parse_sp_plus(html: str, season: int) -> dict[str, dict]:
    season_hit = re.search(r"Updated for the (\d{4}) season", html, re.IGNORECASE)
    if not season_hit or int(season_hit.group(1)) != season:
        raise RuntimeError(
            f"SP+ season mismatch: requested {season}, page says "
            f"{season_hit.group(1) if season_hit else 'unknown'}"
        )
    parser = _SpPlusParser()
    parser.feed(html)
    parsed = []
    for cells, team_id in parser.rows:
        if len(cells) < 5:
            continue
        identity = re.match(r"^(\d+)\.\s*(.+?)(?:\s+\(\d+-\d+\))?$", cells[0])
        if not identity:
            continue
        overall, offense, defense, special = (
            _sp_component(cells[1]), _sp_component(cells[2]),
            _sp_component(cells[3]), _sp_component(cells[4]),
        )
        parsed.append((identity.group(2), team_id, int(identity.group(1)),
                       overall, offense, defense, special))
    if len(parsed) < 130:
        raise RuntimeError(f"SP+ pull is incomplete: parsed {len(parsed)} FBS teams")
    size = len(parsed)
    ratings: dict[str, dict] = {}
    for school, team_id, overall_rank, overall, offense, defense, special in parsed:
        profile = {
            "source": "CFB Update SP+",
            "season": season,
            "method": "Opponent-adjusted CFB efficiency; not FTN DVOA",
            "overall": {"value": round(overall[0], 1), "rank": overall_rank, "of": size},
            "offense": {"value": round(offense[0], 1), "rank": offense[1], "of": size},
            "defense": {"value": round(defense[0], 1), "rank": defense[1], "of": size},
            "special_teams": {"value": round(special[0], 1), "rank": special[1], "of": size},
        }
        if any(profile[key]["rank"] is None for key in
               ("offense", "defense", "special_teams")):
            raise RuntimeError(f"SP+ rank missing for {school}")
        ratings["name:" + normalize_school(school)] = profile
        if team_id:
            ratings["id:" + team_id] = profile
    return ratings


def load_sp_plus(season: int) -> dict[str, dict]:
    return parse_sp_plus(fetch_text(SP_PLUS_URL), season)


def adjusted_for(team: dict | None, school: str, ratings: dict[str, dict]) -> dict | None:
    if team and team.get("id"):
        match = ratings.get("id:" + str(team["id"]))
        if match:
            return match
    return ratings.get("name:" + normalize_school(school))


def _clean_markup(value: str) -> str:
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", value or "")).split())


def parse_scheme_matchup(page: str, season: int) -> dict[str, dict]:
    """Parse one public CFB scheme matchup into two clearly sourced profiles."""
    metric_hit = re.search(r"metric season\s+(\d{4})", page, re.IGNORECASE)
    generated_hit = re.search(r"generated\s+([0-9-]+ [0-9:]+Z)", page, re.IGNORECASE)
    sides: dict[str, dict] = {}
    side_pattern = re.compile(
        r'<div class="dm-side(?: [^"]*)?">.*?'
        r'<div class="name">(.*?)</div>.*?'
        r'<div class="sub">(.*?)</div>.*?'
        r'<div class="rate">\s*([0-9.]+)% pass', re.DOTALL,
    )
    for school_html, style_html, pass_rate in side_pattern.findall(page):
        school = _clean_markup(school_html)
        style = _clean_markup(style_html).split(" · ", 1)
        sides[normalize_school(school)] = {
            "school": school,
            "offense_scheme": {
                "family": style[0],
                "tendency": style[1] if len(style) > 1 else "",
                "competitive_down_pass_rate": round(float(pass_rate) / 100, 4),
            },
        }

    card_pattern = re.compile(
        r'<div class="dm-tier t2">\s*<div.*?<strong>(.*?) offence</strong>.*?'
        r'<dl class="mb-0">(.*?)</dl>\s*</div>', re.DOTALL,
    )
    for school_html, body in card_pattern.findall(page):
        school = _clean_markup(school_html)
        key = normalize_school(school)
        if key not in sides:
            continue
        fields = {
            _clean_markup(label).lower(): _clean_markup(value)
            for label, value in re.findall(
                r'<dt[^>]*>(.*?)</dt>\s*<dd[^>]*>(.*?)</dd>', body, re.DOTALL
            )
        }
        facing = fields.get("facing", "")
        opponent, sep, defense = facing.partition(" — ")
        defense_parts = [part.strip() for part in defense.split(",", 2)] if sep else []
        if len(defense_parts) == 3:
            opp_key = normalize_school(opponent)
            if opp_key in sides:
                sides[opp_key]["defense_scheme"] = {
                    "front": defense_parts[0],
                    "coverage_leaning": defense_parts[1],
                    "pressure_profile": defense_parts[2],
                }
        sides[key]["matchup_plan"] = {
            "expected_play_caller": fields.get("expected play caller"),
            "attack_vs_man": fields.get("attack vs man"),
            "attack_vs_zone": fields.get("attack vs zone"),
            "versus_pressure": fields.get("versus pressure"),
            "primary_failure_mode": fields.get("primary failure mode"),
            "source_confidence": fields.get("confidence"),
        }

    out: dict[str, dict] = {}
    for key, profile in sides.items():
        if not profile.get("defense_scheme"):
            continue
        profile.update({
            "source": "Deep Metric Analytics",
            "season": season,
            "metric_season": int(metric_hit.group(1)) if metric_hit else None,
            "observed_at_utc": generated_hit.group(1).replace(" ", "T") if generated_hit else None,
            "method": "Staff-derived scheme expectation; actual man/zone snap rates unavailable",
        })
        out["name:" + key] = {
            field: value for field, value in profile.items() if value not in (None, "")
        }
    return out


SCHEME_INDEX_FLOOR = 40
SCHEME_PROFILE_FLOOR = 100
# How many weeks the pull may reach back over, this week included: a staff
# scheme is a season read keyed by school, so a charted week shortly before this
# one is a better answer than a carry-store entry of unknown age.
SCHEME_LOOKBACK = 3


def scheme_index_paths(season: int, week: int) -> list[str] | None:
    """The matchup paths the source charted for a week, or None when it has no
    such week. The index fetch is guarded: the source answers 503 for a week it
    skipped, and an unguarded raise here froze the desk for six days."""
    try:
        index = fetch_text(SCHEME_WEEK_URL.format(season=season, week=week))
    except Exception as error:  # noqa: BLE001
        print(f"  scheme: week {week} is not published ({type(error).__name__})")
        return None
    return sorted(set(re.findall(
        rf'href="(/college-football/{season}/scheme-matchup/[^"]+-week-{week})"', index
    )))


def schools_in_scheme_paths(paths: list[str], week: int) -> set[str]:
    """The schools a week's matchup slugs name, normalised like the slate's."""
    schools: set[str] = set()
    for path in paths:
        slug = re.sub(rf"-week-{week}$", "", path.rsplit("/", 1)[-1])
        for side in slug.split("-at-"):
            school = normalize_school(side)
            if school:
                schools.add(school)
    return schools


def parse_scheme_matchups(paths: list[str], season: int) -> dict[str, dict]:
    """Every school profile these matchup pages carry."""
    def load(path: str) -> dict[str, dict]:
        # One truncated page (IncompleteRead, 2026-11-18) failed the whole
        # publish. Each page gets a second try and is otherwise skipped; the
        # completeness floor in the caller still refuses a pull that lost too
        # many.
        for attempt in (1, 2):
            try:
                return parse_scheme_matchup(fetch_text(SCHEME_ORIGIN + path), season)
            except Exception as error:  # noqa: BLE001
                if attempt == 2:
                    print(f"  scheme matchup {path}: skipped ({type(error).__name__})")
        return {}

    profiles: dict[str, dict] = {}
    with ThreadPoolExecutor(max_workers=8) as pool:
        for parsed in pool.map(load, paths):
            profiles.update(parsed)
    return profiles


def load_scheme_profiles(season: int, week: int,
                         needed: set[str] | None = None) -> dict[str, dict]:
    """The staff-scheme profiles for this slate, or {} when the source has no
    usable week within SCHEME_LOOKBACK of this one.

    This block is one optional section of the desk, and it must never be able
    to stop the publish. It did: the source serves only the weeks it has
    charted and answers 503 for the rest, so when it skipped week 14 entirely
    and opened week 15 with a single matchup, the unguarded index fetch raised
    and every CFB publish from 2026-11-29 to 2026-12-05 died on it -- eight
    straight runs, six days of a frozen desk, while the schedule, scores, game
    logs and injuries behind it were all fine. A school keeps the profile last
    published for it (DEPTH_KEYS), so an empty pull leaves last week's staff
    scheme standing rather than blanking the section.

    Two things the first guard still got wrong, both on 2026-12-06:

    * A week is thin relative to the slate, not to a constant. Week 15 held one
      charted matchup, Navy at Army -- and the slate held that one game and
      nothing else. The floor of 40 threw away the only profiles the week
      needed, left no game with a scheme, and the total-loss guard below then
      refused the write: the publisher failed on a week it had complete data
      for, and the desk froze on championship week.
    * A skipped week is not a reason to ignore the charted week before it. The
      source had week 13 published in full (63 matchups, 126 schools) while 14
      and 16 answered 503. A profile from last week is a season read keyed by
      school -- the same thing DEPTH_KEYS carries -- so stepping back one week
      beats serving a store entry of unknown age, and it is what gives a school
      new to the slate (San Diego State and Boise State in the Pac-12 title
      game) a profile at all.
    """
    needed = {s for s in (needed or set()) if s}
    profiles: dict[str, dict] = {}
    charted_week: int | None = None
    for candidate in range(week, max(week - SCHEME_LOOKBACK, 0), -1):
        paths = scheme_index_paths(season, candidate)
        if paths is None:
            continue

        if profiles:
            # A week the source charted is in hand. Older weeks are read only
            # to fill the schools it did not name: San Diego State and Boise
            # State met in the Pac-12 title game having last been charted in
            # week 12, because championship week follows a bye. Fetch only the
            # matchups that name a school still missing.
            missing = {school for school in needed if "name:" + school not in profiles}
            if not missing:
                break
            wanted = [path for path in paths
                      if schools_in_scheme_paths([path], candidate) & missing]
            if not wanted:
                continue
            found = {key: value for key, value in parse_scheme_matchups(wanted, season).items()
                     if key not in profiles}
            if found:
                profiles.update(found)
                print(f"  scheme: {len(found)} more team profiles from week {candidate} for "
                      f"schools week {charted_week} did not chart")
            continue

        if len(paths) >= SCHEME_INDEX_FLOOR:
            minimum = SCHEME_PROFILE_FLOOR
        elif needed and needed <= schools_in_scheme_paths(paths, candidate):
            # Not a thin index: the source charted every school this slate
            # holds. Army-Navy week is one game, and one game is the week.
            minimum = len(needed)
        else:
            print(f"  scheme: week {candidate} index holds {len(paths)} matchups, under the "
                  f"floor of {SCHEME_INDEX_FLOOR} and short of this slate")
            continue

        parsed = parse_scheme_matchups(paths, season)
        if len(parsed) < minimum:
            print(f"  scheme: parsed {len(parsed)} team profiles from week {candidate}, "
                  f"under the floor of {minimum}")
            continue
        profiles, charted_week = parsed, candidate
        if candidate == week:
            print(f"  scheme: {len(parsed)} team profiles from week {candidate}")
        else:
            print(f"  scheme: week {week} is not charted; {len(parsed)} team profiles "
                  f"from week {candidate}")

    if not profiles:
        print(f"  scheme: no charted week within {SCHEME_LOOKBACK} of week {week}; "
              f"carrying the published profiles")
    return profiles


def scheme_for(school: str, profiles: dict[str, dict]) -> dict | None:
    return profiles.get("name:" + normalize_school(school))


def as_rate(value, fmt: str, games: float | None = None):
    if value is None:
        return None
    number = float(value)
    if fmt == "pct" and number > 1.5:
        number = number / 100.0
    if fmt == "pg":
        if not games or games <= 0:
            return None
        number = number / games
    return number


def _number(team: dict, split: str, category: str, field: str) -> float | None:
    value = ((team.get(split) or {}).get(category) or {}).get(field)
    try:
        return float(value) if value is not None and value != "" else None
    except (TypeError, ValueError):
        return None


def _ratio(numerator: float | None, denominator: float | None) -> float | None:
    if numerator is None or denominator is None or denominator <= 0:
        return None
    return numerator / denominator


def split_games(team: dict, split: str) -> float | None:
    return _number(team, split, "general", "gamesPlayed")


def derived_rate(team: dict, split: str, metric: str) -> float | None:
    """Calculate transparent season-to-date rates from ESPN counting stats."""
    games = split_games(team, split)
    pass_attempts = _number(team, split, "passing", "passingAttempts")
    sacks = _number(team, split, "passing", "sacks")
    rush_attempts = _number(team, split, "rushing", "rushingAttempts")
    dropbacks = None if pass_attempts is None or sacks is None else pass_attempts + sacks
    # The NCAA box score counts sacks as rushes. They belong in dropbacks
    # for passing rates, but are already included in scrimmage plays.
    plays = None if pass_attempts is None or rush_attempts is None else pass_attempts + rush_attempts

    if metric == "plays_per_game":
        return _ratio(plays, games)
    if metric == "pass_rate":
        return _ratio(dropbacks, plays)
    if metric == "sack_rate":
        return _ratio(sacks, dropbacks)
    if metric == "sack_yards_per_game":
        return _ratio(_number(team, split, "passing", "sackYardsLost"), games)
    if metric == "rush_attempts_per_game":
        return _ratio(rush_attempts, games)
    if metric == "yards_per_play":
        passing = _number(team, split, "passing", "passingYards")
        rushing = _number(team, split, "rushing", "rushingYards")
        yards = None if passing is None or rushing is None else passing + rushing
        return _ratio(yards, plays)
    if metric == "points_per_play":
        return _ratio(_number(team, split, "passing", "totalPoints"), plays)
    if metric == "first_down_rate":
        return _ratio(_number(team, split, "miscellaneous", "firstDowns"), plays)
    if metric == "rush_first_down_rate":
        return _ratio(_number(team, split, "miscellaneous", "firstDownsRushing"), rush_attempts)
    if metric == "pass_first_down_rate":
        return _ratio(_number(team, split, "miscellaneous", "firstDownsPassing"), pass_attempts)
    if metric == "yards_per_completion":
        return _ratio(
            _number(team, split, "passing", "passingYards"),
            _number(team, split, "passing", "completions"),
        )
    if metric == "pass_touchdown_rate":
        return _ratio(_number(team, split, "passing", "passingTouchdowns"), pass_attempts)
    if metric == "interception_rate":
        return _ratio(_number(team, split, "passing", "interceptions"), pass_attempts)
    if metric == "dropbacks_per_game":
        return _ratio(dropbacks, games)
    if metric == "disruption_rate":
        # Recoveries are on the defending team's own line. Its opponent
        # split sometimes lags by a game, so only combine matching samples.
        if not games or games != split_games(team, "own"):
            return None
        interceptions = _number(team, split, "passing", "interceptions")
        fumbles = _number(team, "own", "general", "fumblesRecovered")
        if sacks is None or interceptions is None or fumbles is None:
            return None
        return _ratio(sacks + interceptions + fumbles, plays)
    return None


def rank(pool: list[float], value: float, better: str) -> int:
    if better == "high":
        return 1 + sum(1 for other in pool if other > value + 1e-12)
    return 1 + sum(1 for other in pool if other < value - 1e-12)


def category_map(block: dict, names: list[str]) -> dict[str, float]:
    values = block.get("values") or []
    out: dict[str, float] = {}
    for name, raw in zip(names, values):
        try:
            if raw is None or raw == "":
                continue
            out[name] = float(raw)
        except (TypeError, ValueError):
            continue
    return out


def load_espn_stats(season: int) -> dict[str, dict]:
    """Load current-season cumulative team statistics; reject other years."""
    payload = fetch_json(f"{STATS_URL}&season={season}&seasontype=2")
    requested = payload.get("requestedSeason") or {}
    requested_type = requested.get("type") or {}
    if int(requested.get("year") or 0) != season or int(requested_type.get("type") or 0) not in (2, 3):
        raise RuntimeError(
            "ESPN CFB statistics season mismatch: "
            f"requested {season} season totals, received {requested!r}"
        )
    names_by_cat = {
        cat["name"]: list(cat.get("names") or [])
        for cat in payload.get("categories") or []
    }
    teams: dict[str, dict] = {}
    for row in payload.get("teams") or []:
        meta = row.get("team") or {}
        own: dict[str, dict] = {}
        opp: dict[str, dict] = {}
        for block in row.get("categories") or []:
            split = "opp" if str(block.get("splitId")) == "900" else "own"
            bucket = opp if split == "opp" else own
            cat = block.get("name")
            bucket[cat] = category_map(block, names_by_cat.get(cat) or [])
        entry = {
            "id": str(meta.get("id") or ""),
            "season": season,
            "abbreviation": str(meta.get("abbreviation") or "").upper(),
            "school": meta.get("nickname") or meta.get("shortDisplayName") or meta.get("displayName"),
            "display": meta.get("displayName") or "",
            "own": own,
            "opp": opp,
        }
        for key in filter(None, (
            entry["abbreviation"],
            str(entry["school"] or "").lower(),
            str(meta.get("shortDisplayName") or "").lower(),
            str(meta.get("displayName") or "").lower(),
        )):
            teams.setdefault(key, entry)
    return teams


def load_espn_events(week: int) -> list[dict]:
    """The board's week, not ESPN's current one: the board rolls on Sunday."""
    try:
        payload = fetch_json(SCOREBOARD_URL.format(week=week))
    except (RuntimeError, OSError):
        return []
    return payload.get("events") or []


def espn_weather(event: dict) -> tuple[int | None, str | None]:
    """(temperature, condition). ESPN's college events swap the fields
    (`displayValue: "2"`, `conditionId: "Mostly sunny"`), so the condition is
    whichever of the two is words."""
    weather = event.get("weather") or {}
    temperature = weather.get("temperature")
    try:
        temperature = int(round(float(temperature))) if temperature is not None else None
    except (TypeError, ValueError):
        temperature = None
    condition = next((str(v).strip() for v in (weather.get("displayValue"), weather.get("conditionId"))
                      if v is not None and re.search(r"[A-Za-z]", str(v))), None)
    return temperature, condition


def event_index(events: list[dict]) -> dict[tuple[str, str], dict]:
    out: dict[tuple[str, str], dict] = {}
    for event in events:
        comps = event.get("competitions") or []
        if not comps:
            continue
        comp = comps[0]
        sides = {}
        for competitor in comp.get("competitors") or []:
            team = competitor.get("team") or {}
            sides[competitor.get("homeAway")] = {
                "id": str(team.get("id") or ""),
                "abbr": ("TBD-" + str(event.get("id")) if str(team.get("abbreviation") or "").upper() == "TBD" else str(team.get("abbreviation") or "").upper()),
                "school": team.get("nickname") or team.get("location") or team.get("shortDisplayName"),
                "conference": FBS_CONFERENCES.get(str(team.get("conferenceId"))),
                "color": ("#" + team["color"]) if team.get("color") else None,
                "logo": team.get("logo"),
                "record": ((competitor.get("records") or [{}])[0] or {}).get("summary"),
                "score": competitor.get("score"),
            }
        away, home = sides.get("away") or {}, sides.get("home") or {}
        if not away.get("abbr") or not home.get("abbr"):
            continue
        venue = comp.get("venue") or {}
        address = venue.get("address") or {}
        city = ", ".join(part for part in (address.get("city"), address.get("state")) if part)
        broadcasts = []
        for item in comp.get("broadcasts") or []:
            broadcasts.extend(item.get("names") or [])
        state = str(((comp.get("status") or {}).get("type") or {}).get("state") or "pre").lower()
        game_state = "live" if state == "in" else ("final" if state == "post" else "scheduled")
        qbs = {}
        for leader in event.get("competitions", [{}])[0].get("leaders") or event.get("leaders") or []:
            if str(leader.get("name") or "").lower() not in {"passingyards", "passing yards", "qb"}:
                continue
            for item in leader.get("leaders") or []:
                athlete = item.get("athlete") or {}
                team = (item.get("team") or {}).get("abbreviation") or ""
                if athlete.get("displayName") and team:
                    qbs[str(team).upper()] = athlete.get("displayName")
        temperature, condition = espn_weather(event)
        payload = {
            "weather_temp": temperature,
            "weather_cond": condition,
            "kickoff_utc": event.get("date") or comp.get("date"),
            "event_name": next((n.get("headline") for n in comp.get("notes") or [] if n.get("headline")), None),
            "venue": venue.get("fullName"),
            "venue_city": city or None,
            "roof": "Indoor" if venue.get("indoor") else "Outdoor",
            "surface": "Indoor" if venue.get("indoor") else None,
            "broadcast": ", ".join(broadcasts[:2]) or None,
            "neutral": True if comp.get("neutralSite") else None,
            "game_state": game_state,
            "away": away,
            "home": home,
            "qbs": qbs,
        }
        out[(away["abbr"], home["abbr"])] = payload
        if away.get("school") and home.get("school"):
            if away["school"] != "TBD" and home["school"] != "TBD":
                out[(str(away["school"]).lower(), str(home["school"]).lower())] = payload
    return out


def lookup_team(stats: dict[str, dict], abbr: str, school: str) -> dict | None:
    return (
        stats.get(str(abbr or "").upper())
        or stats.get(str(school or "").lower())
        or stats.get(re.sub(r"\s+", " ", str(school or "").lower()))
    )


def form_for(team: dict | None, pools: dict[str, list[float]], season: int) -> dict | None:
    if not team or int(team.get("season") or 0) != season:
        return None
    rates = {}
    for key, split, cat, field, label, better, fmt in FORM_SPEC:
        bucket = team[split].get(cat) or {}
        value = as_rate(bucket.get(field), fmt, split_games(team, split))
        pool = pools.get(key) or []
        if value is None or not pool:
            continue
        rates[key] = {
            "label": label,
            "value": round(value, 4),
            "better": better,
            "rank": rank(pool, value, better),
            "of": len(pool),
            "format": "num" if fmt == "pg" else fmt,
        }
    for key, split, metric, label, better, fmt in DERIVED_SPEC:
        value = derived_rate(team, split, metric)
        pool = pools.get(key) or []
        if value is None:
            continue
        entry = {
            "label": label,
            "value": round(value, 4),
            "better": better,
            "format": fmt,
        }
        # Pace and play mix are context, not performance, but the owner asked
        # for their place too (2026-10-01): a neutral rate is ranked by "most"
        # (1st = most plays per game, the highest pass rate), the same reading
        # as the NFL desk's frequency pills.
        if pool:
            entry["rank"] = rank(pool, value, "high" if better == "neutral" else better)
            entry["of"] = len(pool)
        rates[key] = entry
    if not rates:
        return None
    out = {"rates": rates, "source": "espn", "season": season}
    games = split_games(team, "own")
    opponent_games = split_games(team, "opp")
    if games:
        out["games"] = int(games)
    if opponent_games:
        out["opponent_games"] = int(opponent_games)
    return out


def load_board_games() -> tuple[list[dict], dict]:
    board = fetch_json(BOARD_URL)
    return board.get("games") or [], board


def load_current_schedule(season: int, board_games: list[dict], board: dict) -> tuple[int, list[dict], dict, str]:
    board_week = int(board.get("week") or 0)
    try:
        scoreboard = fetch_json(FBS_SCOREBOARD_URL)
    except (RuntimeError, OSError, ValueError):
        scoreboard = {}
    period = scoreboard.get("season") or {}
    postseason = period.get("type") == 3
    source_week = int((scoreboard.get("week") or {}).get("number") or 0)
    week = 16 + source_week if postseason else source_week
    if board_week >= 17 and (period.get("year") != season or not postseason or week < board_week):
        raise RuntimeError("Cannot verify the full current postseason schedule; retaining the published slate")
    if (period.get("year") != season or period.get("type") not in (2, 3) or week < board_week
            or (week == board_week and board_games and not postseason)):
        return board_week, board_games, event_index(load_espn_events(board_week)), "CFB model board"

    events = scoreboard.get("events") or []
    if not events or any((event.get("season") or {}).get("year") != season
                         or (event.get("week") or {}).get("number") != source_week for event in events):
        raise RuntimeError("ESPN FBS schedule did not contain a matching season and week")

    # Keep established desk names and IDs when an ESPN ID matches a model logo.
    known = {}
    for game in board_games:
        for side in ("away", "home"):
            team = game.get(side) or {}
            logo_id = re.search(r"/(\d+)\.png$", team.get("logo") or "")
            if logo_id:
                known[logo_id[1]] = team
    # A completed bowl leaves the active model board. Keep its published
    # canonical team codes so old links and carried team profiles still join.
    try:
        previous = json.loads(OUT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        previous = {}
    if previous.get("season") == season:
        for game in previous.get("games", []):
            for side in ("away", "home"):
                logo_id = re.search(r"/(\d+)\.png$", game.get(side + "_logo") or "")
                if logo_id and game.get(side + "_name"):
                    known.setdefault(logo_id[1], {"abbreviation": game.get(side),
                        "school": game[side + "_name"], "logo": game[side + "_logo"],
                        "conference": game.get(side + "_conference"), "color": game.get(side + "_color")})
    indexed = event_index(events)
    games = []
    for key, event in indexed.items():
        if key != (event["away"]["abbr"], event["home"]["abbr"]):
            continue
        row = {"kickoff": event["kickoff_utc"], "neutral": event["neutral"]}
        for side in ("away", "home"):
            team = event[side]
            row[side] = known.get(team["id"]) or {
                "abbreviation": team["abbr"], "school": team["school"], "conference": team["conference"],
                "color": team["color"], "logo": team["logo"],
            }
        games.append(row)
    if len(games) != len(events) or any(not game["kickoff"] or not all(game[s]["school"] for s in ("away", "home"))
                                        for game in games):
        raise RuntimeError("ESPN FBS schedule has missing or duplicate matchups")
    return week, games, indexed, "ESPN FBS scoreboard"


def _record(log: list[dict] | None) -> str | None:
    """W-L (and T) from a team's completed games."""
    if not log:
        return None
    wins = sum(1 for g in log if g.get("result") == "W")
    losses = sum(1 for g in log if g.get("result") == "L")
    ties = sum(1 for g in log if g.get("result") == "T")
    return f"{wins}-{losses}" + (f"-{ties}" if ties else "")


# Designations that keep a player off the field. Questionable and Probable do
# not: they usually play, so the card names them with the designation shown.
UNAVAILABLE = re.compile(r"\bout\b|doubtful|injured list|\bir\b|suspen|reserve", re.I)
NAME_SUFFIXES = {"jr", "sr", "ii", "iii", "iv", "v"}


def person_key(name: str | None) -> tuple[str, str] | None:
    """(first initial, surname): the injury feeds print "N. Minicucci" where
    the stat feeds print "Nick Minicucci"."""
    text = unicodedata.normalize("NFKD", str(name or "")).encode("ascii", "ignore").decode()
    words = re.sub(r"[^a-z\s]", " ", text.lower()).split()
    # Suffixes only after the first name: "V. Ellison" is an initial, not "the fifth".
    words = words[:1] + [w for w in words[1:] if w not in NAME_SUFFIXES]
    return (words[0][0], words[-1]) if len(words) >= 2 else None


def report_date(text: str | None, season: int) -> datetime | None:
    """"Sat, Oct 17" -> that date in the season (January belongs to season + 1)."""
    match = re.search(r"([A-Za-z]{3})[a-z]*\.?\s+(\d{1,2})", str(text or ""))
    if not match:
        return None
    try:
        month = datetime.strptime(match.group(1).title(), "%b").month
    except ValueError:
        return None
    return datetime(season + (1 if month <= 2 else 0), month, int(match.group(2)), tzinfo=timezone.utc)


def _game_day(iso: str | None) -> datetime | None:
    """A kickoff's calendar day in US Eastern terms (UTC minus five hours)."""
    try:
        moment = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    except ValueError:
        return None
    moment = moment.astimezone(timezone.utc) - timedelta(hours=5)
    return datetime(moment.year, moment.month, moment.day, tzinfo=timezone.utc)


# Season attempts at which a player listed elsewhere has done the job himself.
QB_JOB_ATTEMPTS = 20


def is_quarterback(player: dict, lead) -> bool:
    """A receiver who threw one trick pass is not in the quarterback room.

    The room is built from everyone with an attempt, so once the real
    quarterbacks were ruled out the next man up was whoever had thrown a pass:
    on 2026-12-29 Louisiana Tech's starter was a receiver with four attempts.
    """
    if str(player.get("position") or "QB").upper() == "QB":
        return True
    started = lead[0] and lead[2] >= 10 and str(player.get("player_id")) == str(lead[0])
    return bool(started) or ((player.get("line") or {}).get("attempts") or 0) >= QB_JOB_ATTEMPTS


def apply_availability(games: list[dict], last_game: dict[str, dict], season: int) -> dict[str, int]:
    """Make the QB room, the ball carriers and the injury report agree.

    - A report entry is dropped when the box score shows that player playing
      on a later day than the report is dated: the designation is stale.
    - Every QB and ball carrier carries his designation (status, injury).
    - The starter (depth_rank 1) is the passer who led the school's last game,
      unless he is ruled out; then the next available QB by attempts. The
      season attempts leader is not the starter when he is hurt or has lost
      the job - Delaware's Nick Minicucci (out, leg) led the room on
      2026-10-20 while Tyler Bell started.
    """
    counts = {"stale": 0, "ruled_out_qb1": 0, "changed_starter": 0}
    for game in games:
        for side in ("away", "home"):
            played = last_game.get(str(game.get(side))) or {}
            day = _game_day(played.get("date"))
            appeared = {person_key(name) for _pid, name in played.get("appeared") or []}
            report = game.get(side + "_injuries") or {}
            kept = []
            for entry in report.get("players") or []:
                dated = report_date(entry.get("updated"), season)
                if (UNAVAILABLE.search(str(entry.get("status") or "")) and day and dated
                        and day > dated and person_key(entry.get("player")) in appeared):
                    counts["stale"] += 1
                    continue
                kept.append(entry)
            if report:
                report["players"] = kept
            designation = {person_key(e.get("player")): e for e in kept}

            def mark(player: dict) -> dict:
                entry = designation.get(person_key(player.get("player_name")))
                player = {k: v for k, v in player.items() if k not in ("status", "injury", "depth_rank")}
                if entry:
                    player["status"] = entry.get("status")
                    if entry.get("injury"):
                        player["injury"] = entry["injury"]
                return player

            if game.get(side + "_rushers"):
                game[side + "_rushers"] = [mark(r) for r in game[side + "_rushers"]]
            lead = (played.get("passers") or [[None, None, 0]])[0]
            listed = game.get(side + "_qbs") or []
            qbs = [mark(q) for q in listed if is_quarterback(q, lead)]
            # The man who threw most of the last game is in the room even when
            # the season lines do not list him (a CFBD outage carries last
            # week's room forward); ten attempts is a start, not a trick play.
            if (lead[0] and lead[2] >= 10 and qbs
                    and not any(str(q.get("player_id")) == str(lead[0]) for q in qbs)):
                qbs.append(mark({"player_id": str(lead[0]), "player_name": lead[1],
                                 "position": "QB", "ranked": False, "line": {}}))
            if not qbs:
                if listed:  # only trick-play passers: nobody to name
                    game.pop(side + "_qbs")
                    game.pop(side + "_starter", None)
                continue
            qbs.sort(key=lambda q: -((q.get("line") or {}).get("attempts") or 0))
            out = [q for q in qbs if UNAVAILABLE.search(str(q.get("status") or ""))]
            available = [q for q in qbs if q not in out]
            # Last game's passers within a quarter of its leader's attempts
            # shared the job; the one with the larger season workload gets it.
            passers = played.get("passers") or []
            shared = {str(p[0]) for p in passers if passers and p[2] >= 0.75 * passers[0][2]}
            starter = next((q for q in available if str(q.get("player_id")) in shared),
                           available[0] if available else None)
            if starter is None:
                room = qbs[:2]
            else:
                room = [starter] + [q for q in available if q is not starter][:1]
                # A ruled-out QB1 stays in the room, marked, so the reader sees
                # why the man ahead of him is starting.
                room += [q for q in out if (q.get("line") or {}).get("attempts", 0) >
                         (starter.get("line") or {}).get("attempts", 0)][:1]
                counts["ruled_out_qb1"] += qbs[0] in out
                counts["changed_starter"] += starter is not qbs[0]
            for rank, q in enumerate(room, 1):
                q["depth_rank"] = rank
            game[side + "_qbs"] = room
            if starter is not None:
                game[side + "_starter"] = starter.get("player_name")
            else:  # every quarterback who has played is out: name nobody
                game.pop(side + "_starter", None)
    return counts


def public_game(raw: dict, stats: dict, events: dict, pools: dict,
                adjusted: dict, schemes: dict, season: int, depth: dict | None = None) -> dict:
    away_meta, home_meta = raw.get("away") or {}, raw.get("home") or {}
    away_abbr = away_meta.get("abbreviation") or away_meta.get("school")
    home_abbr = home_meta.get("abbreviation") or home_meta.get("school")
    away_school = away_meta.get("school")
    home_school = home_meta.get("school")
    event = events.get((str(away_abbr).upper(), str(home_abbr).upper())) or events.get(
        (str(away_school).lower(), str(home_school).lower())
    ) or {}
    away_side = (event.get("away") or {})
    home_side = (event.get("home") or {})
    away_team = lookup_team(stats, away_abbr, away_school)
    home_team = lookup_team(stats, home_abbr, home_school)
    row = {
        "id": f"{away_abbr}@{home_abbr}",
        "sport": "cfb",
        "season": season,
        "game_state": event.get("game_state") or "scheduled",
        "kickoff_utc": event.get("kickoff_utc") or raw.get("kickoff"),
        "away": away_abbr,
        "home": home_abbr,
        "away_name": away_school,
        "home_name": home_school,
        "away_conference": away_meta.get("conference"),
        "home_conference": home_meta.get("conference"),
        "away_logo": away_meta.get("logo"),
        "home_logo": home_meta.get("logo"),
        "away_color": away_meta.get("color"),
        "home_color": home_meta.get("color"),
        "away_record": away_side.get("record"),
        "home_record": home_side.get("record"),
        "away_score": away_side.get("score"),
        "home_score": home_side.get("score"),
        "event_name": event.get("event_name"),
        "venue": event.get("venue"),
        "venue_city": event.get("venue_city"),
        "roof": event.get("roof"),
        "surface": event.get("surface"),
        "broadcast": event.get("broadcast"),
        "weather_temp": event.get("weather_temp"),
        "weather_cond": event.get("weather_cond"),
        "neutral": event.get("neutral") or (True if raw.get("neutral") else None),
        "away_starter": (event.get("qbs") or {}).get(str(away_abbr).upper()),
        "home_starter": (event.get("qbs") or {}).get(str(home_abbr).upper()),
        "away_form": form_for(away_team, pools, season),
        "home_form": form_for(home_team, pools, season),
        "away_adjusted_efficiency": adjusted_for(away_team, away_school, adjusted),
        "home_adjusted_efficiency": adjusted_for(home_team, home_school, adjusted),
        "away_scheme_profile": scheme_for(away_school, schemes),
        "home_scheme_profile": scheme_for(home_school, schemes),
        "home_travel": None if (event.get("neutral") or raw.get("neutral")) else "Home",
    }
    depth = depth or {}
    for side, abbr, school in (("away", away_abbr, away_school), ("home", home_abbr, home_school)):
        key = cfb_depth._norm(school)
        team = (depth.get("advanced") or {}).get(key) or {}
        log = (depth.get("logs") or {}).get(abbr)
        row[side + "_run_game"] = team.get("run_game")
        row[side + "_scheme_stats"] = team.get("scheme")
        # Formation, pass depth and direction, air yards, pressure and run
        # direction from the official scorer's play text (cfb_charting).
        row[side + "_charting"] = ((depth.get("charting") or {}).get("teams") or {}).get(key)
        # OSI, DSI and NSI (scripts/cfb_strength.py, outputs/strength_index.py).
        row[side + "_strength"] = (depth.get("strength") or {}).get(key)
        # The X Factor Score: what this week's spot is worth (scripts/cfb_trip.py).
        row[side + "_x_factor"] = (depth.get("x_factor") or {}).get(key)
        # Fouls by team and unit (scripts/cfb_penalties.py), keyed like the game logs.
        row[side + "_penalties"] = (depth.get("penalties") or {}).get(abbr)
        # Tempo by situation and time of possession (scripts/cfb_pace.py), keyed like the game logs.
        row[side + "_pace"] = (depth.get("pace") or {}).get(abbr)
        # Ball carriers by run lane (scripts/cfb_run_lanes.py), keyed like the game logs.
        row[side + "_run_lanes"] = (depth.get("run_lanes") or {}).get(abbr)
        # Ordered and trimmed to the room by apply_availability.
        row[side + "_qbs"] = (depth.get("qbs") or {}).get(key)
        row[side + "_defense_splits"] = (depth.get("defense_splits") or {}).get(key)
        row[side + "_rushers"] = (depth.get("rushers") or {}).get(key)
        row[side + "_receivers"] = (depth.get("receivers") or {}).get(key)
        row[side + "_defenders"] = (depth.get("defenders") or {}).get(key)
        power = depth.get("power") or {}
        row[side + "_power"] = (power.get("teams") or {}).get(key)
        row[side + "_predictability"] = (power.get("predictability") or {}).get(key)
        row[side + "_regression"] = (power.get("regression") or {}).get(key)
        for entry in (log or {}).get("games") or []:
            hit = (power.get("games") or {}).get((key, str(entry.get("date") or "")[:10]))
            if hit and hit["week"] == entry.get("week"):
                entry["adj_points"], entry["adj_opponent_points"] = hit["adj_points"], hit["adj_opponent_points"]
        row[side + "_game_log"] = log
        row[side + "_schedule_strength"] = (depth.get("schedule") or {}).get(key)
        # An empty list is a published report with nobody listed; None is no report.
        # Every player's value and games missed, for the live official report (cfb_injury_value.table).
        row[side + "_value_table"] = cfb_injury_value.table((depth.get("usage") or {}).get(abbr) or {}) or None
        injuries = depth.get("injuries") or {}
        departures = (depth.get("portal") or {}).get(key)
        # A bowl is non-conference and the injury reports go quiet for it, so
        # the portal is most of what is knowable: merged per game, because only
        # the departures before this kickoff describe it.
        left = cfb_portal.before(departures, _game_day(row.get("kickoff_utc")))
        absences = depth.get("bowl_absences") or {}
        school = away_school if side == "away" else home_school
        # Bowl opt-outs, from the model's board (scripts/cfb_bowl_absences.py).
        sitting = cfb_bowl_absences.merge_into([], absences, school, row.get("kickoff_utc"))
        if injuries or left or sitting:
            # Each listed player's value to the spread (cfb_injury_value.py).
            players = [dict(entry) for entry in injuries.get(key, [])]
            if sitting:
                players = cfb_bowl_absences.merge_into(players, absences, school, row.get("kickoff_utc"))
            added = cfb_portal.merge_into({key: players}, {key: left}) if left else 0
            cfb_injury_value.attach(players, (depth.get("usage") or {}).get(abbr) or {})
            sources = "Covers, RotoWire" + (f", {cfb_portal.SOURCE}" if added else "") \
                + (f", {cfb_bowl_absences.SOURCE}" if sitting else "")
            row[side + "_injuries"] = {"players": players, "sources": sources}
        if not row.get(side + "_record"):
            row[side + "_record"] = _record((log or {}).get("games"))
    return {key: value for key, value in row.items() if value not in (None, "", [], {})}


def load_power(season: int) -> dict:
    """Power ranking, noise-adjusted scores and predictability (scripts/cfb_power.py);
    empty when CFBD is unavailable, so the published blocks carry forward."""
    try:
        built = cfb_power.build(season)
    except Exception as exc:  # noqa: BLE001 - the slate still publishes without it
        print(f"  power: unavailable ({exc})")
        return {}
    if built:
        print(f"  power: {len(built['teams'])} FBS schools rated through week {built['through_week']}, "
              f"{len(built['predictability'])} offenses scored, {len(built['games'])} team-games adjusted")
    return built


def previous_injuries(path: Path = OUT) -> dict[str, list[dict]]:
    """The last published injury report by school, for cfb_injuries.carry_forward."""
    try:
        slate = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    out: dict[str, list[dict]] = {}
    for game in slate.get("games") or []:
        for side in ("away", "home"):
            players = (game.get(side + "_injuries") or {}).get("players")
            if game.get(side + "_name") and players:
                out[cfb_depth._norm(game[side + "_name"])] = players
    return out


def load_depth(season: int, week: int, games_in: list[dict], adjusted: dict | None = None) -> dict:
    """Run game, scheme stats, QBs, ball carriers and game logs (cfb_depth)."""
    rows = cfb_depth.advanced_rows(season)
    advanced = cfb_depth.team_advanced(rows)
    fbs = set(advanced)
    if not fbs:
        # CFBD's season rows are the usual FBS list; without them (its allowance
        # spent, 2026-11-20) every rank pool had taken in FCS schools (of 236).
        fbs = cfb_depth.fbs_names(season)
        print(f"  FBS pool from ESPN: {len(fbs)} schools")
    wanted: dict[str, str] = {}
    for raw in games_in:
        for side in ("away", "home"):
            meta = raw.get(side) or {}
            abbr = meta.get("abbreviation") or meta.get("school")
            if not abbr or meta.get("school") == "TBD":
                continue
            wanted[str(abbr).upper()] = abbr
            wanted[cfb_depth._norm(meta.get("school"))] = abbr
    depth = {
        "advanced": advanced,
        "qbs": cfb_depth.quarterbacks(season, fbs) if fbs else {},
        "defense_splits": cfb_depth.defense_splits(rows),
        "rushers": cfb_depth.rushers(season, fbs) if fbs else {},
        "receivers": cfb_depth.receivers(season, fbs) if fbs else {},
        "defenders": cfb_depth.defenders(season, fbs) if fbs else {},
        "logs": cfb_depth.game_logs(season, week, wanted, fbs),
        "schedule": cfb_depth.schedule_strength(
            season,
            *(({key[5:]: profile[part]["value"] for key, profile in (adjusted or {}).items()
                if key.startswith("name:") and (profile.get(part) or {}).get("value") is not None}
               for part in ("overall", "offense", "defense")))),
        "injuries": cfb_injuries.load(previous_injuries()),
        "last_game": cfb_depth.last_game_players(season, week, wanted),
        "usage": cfb_depth.recent_usage(season, week, wanted),
        "power": load_power(season),
    }
    try:
        depth["charting"] = cfb_charting.build(season, week, fbs) if fbs else {}
    except Exception as exc:  # noqa: BLE001 - the slate still publishes without it
        print(f"  charting: unavailable ({exc})")
        depth["charting"] = {}
    matched = cfb_charting.attach_qbs(depth["qbs"], depth["charting"])
    try:
        # Who has left each program (scripts/cfb_portal.py). A bowl files no
        # conference report, so without this the desk shows an empty one.
        depth["portal"] = cfb_portal.departures(season)
        print(f"  portal: {sum(len(v) for v in depth['portal'].values())} departures "
              f"across {len(depth['portal'])} schools")
    except Exception as exc:  # noqa: BLE001 - the slate still publishes without it
        print(f"  portal: unavailable ({exc})")
        depth["portal"] = {}
    try:
        depth["strength"] = cfb_strength.build(season)
    except Exception as exc:  # noqa: BLE001 - the slate still publishes without it
        print(f"  strength: unavailable ({exc})")
        depth["strength"] = {}
    try:
        depth["x_factor"] = cfb_trip.build(season)
        print(f"  x factor: {len(depth['x_factor'])} schools priced this week")
    except Exception as exc:  # noqa: BLE001 - the slate still publishes without it
        print(f"  x factor: unavailable ({exc})")
        depth["x_factor"] = {}
    try:
        depth["penalties"] = cfb_penalties.build(season, week, wanted, fbs)
    except Exception as exc:  # noqa: BLE001 - the slate still publishes without it
        print(f"  penalties: unavailable ({exc})")
        depth["penalties"] = {}
    try:
        depth["pace"] = cfb_pace.build(season, week, wanted, fbs)
    except Exception as exc:  # noqa: BLE001 - the slate still publishes without it
        print(f"  pace: unavailable ({exc})")
        depth["pace"] = {}
    try:
        depth["run_lanes"] = cfb_run_lanes.build(season, week, wanted, fbs)
    except Exception as exc:  # noqa: BLE001 - the slate still publishes without it
        print(f"  run lanes: unavailable ({exc})")
        depth["run_lanes"] = {}
    print(f"  charting: {matched} passers carry looks")
    print(f"  depth: {len(advanced)} CFBD team profiles, {len(depth['qbs'])} QB rooms, "
          f"{len(depth['logs'])} game logs")
    return depth


DEPTH_KEYS = ("_run_game", "_scheme_stats", "_charting", "_strength", "_penalties", "_run_lanes", "_qbs", "_defense_splits", "_rushers", "_receivers",
              "_defenders",
              "_schedule_strength", "_power", "_predictability", "_regression", "_value_table", "_pace",
              # A staff's scheme is a season read keyed by school, not a
              # matchup split, so it carries when the source skips a week.
              "_scheme_profile")
# The X Factor Score is this week's spot, not a season figure: a school that
# was not priced this run must not keep last week's trip.


def published_games(season: int, path: Path | None = None) -> list[dict]:
    """The games in the slate last published this season, or []."""
    try:
        previous = json.loads((path or OUT).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if int(previous.get("season") or 0) != season:
        return []
    return previous.get("games") or []


def previous_power(season: int, path: Path | None = None) -> dict | None:
    """The power ranking's league line (home field, league mean, week)
    last published this season, or None."""
    try:
        previous = json.loads((path or OUT).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if int(previous.get("season") or 0) != season:
        return None
    return previous.get("power") or None


# Every block computed for a school this season, beside the box-score cache
# that CI restores between runs. The published slate only carries the schools
# on it, so when the slate rolled from 66 games to 69 on 2026-11-23 - four days
# into the spent CFBD allowance - the schools that came back into the window
# (Alabama, Auburn, Ole Miss, Mississippi State, James Madison) had nothing to
# carry, and their Strength Index and quarterback room stayed empty for the
# rest of the outage. This store is what a school comes back to.
DEPTH_STORE = cfb_depth.CACHE / "depth_carry.json"


def read_depth_store(season: int) -> dict:
    try:
        store = json.loads(DEPTH_STORE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return store.get("teams") or {} if int(store.get("season") or 0) == season else {}


def write_depth_store(games: list[dict], season: int) -> int:
    """Keep this run's blocks, carried ones included: a school that leaves the
    window must still find its last known blocks when it returns."""
    teams = read_depth_store(season)
    for game in games:
        for side in ("away", "home"):
            abbr = game.get(side)
            if not abbr:
                continue
            for key in DEPTH_KEYS:
                if game.get(side + key):
                    teams.setdefault(str(abbr), {})[key] = game[side + key]
    try:
        DEPTH_STORE.parent.mkdir(parents=True, exist_ok=True)
        DEPTH_STORE.write_text(json.dumps(
            {"season": season, "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
             "teams": teams}, separators=(",", ":")), encoding="utf-8")
    except OSError as exc:  # the slate still publishes without the store
        print(f"  depth: the carry store could not be written ({exc})")
        return 0
    return len(teams)


def carry_forward_depth(games: list[dict], season: int) -> int:
    """A CFBD outage (no key, a spent allowance) must not blank the desk:
    a school whose CFBD blocks are missing this run keeps the ones last
    published for it this season, and otherwise the last ones computed for it.
    Returns how many blocks were carried."""
    try:
        previous = json.loads(OUT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0
    if int(previous.get("season") or 0) != season:
        return 0
    last: dict[tuple[str, str], object] = {}
    for game in previous.get("games") or []:
        for side in ("away", "home"):
            for key in DEPTH_KEYS:
                if game.get(side + key) and game.get(side):
                    last[(str(game[side]), key)] = game[side + key]
    stored = read_depth_store(season)
    carried = 0
    for game in games:
        for side in ("away", "home"):
            abbr = str(game.get(side))
            for key in DEPTH_KEYS:
                if game.get(side + key):
                    continue
                block = last.get((abbr, key)) or (stored.get(abbr) or {}).get(key)
                if block:
                    if key == "_scheme_stats":
                        block = cfb_depth.own_yard_line_starts(block)
                    game[side + key] = block
                    carried += 1
    return carried


def main() -> int:
    now = datetime.now(timezone.utc)
    season = now.year - (1 if now.month < 3 else 0)
    try:
        board_games, board = load_board_games()
    except (RuntimeError, OSError, ValueError):
        board_games, board = [], {}
    if board.get("season") != season:
        board_games, board = [], {}
    week, games_in, events, schedule_source = load_current_schedule(season, board_games, board)
    if not games_in:
        raise RuntimeError(f"No verified FBS schedule for {season}")
    if OUT.exists():
        previous = json.loads(OUT.read_text(encoding="utf-8"))
        if previous.get("season") == season and week < int(previous.get("week") or 0):
            raise RuntimeError(f"CFB schedule moved back to week {week}; retaining the published slate")
    print(f"  schedule: {len(games_in)} games for week {week} from {schedule_source}")
    stats = load_espn_stats(season)
    unique = []
    seen = set()
    for entry in stats.values():
        ident = entry["id"]
        if ident in seen:
            continue
        seen.add(ident)
        unique.append(entry)
    pools: dict[str, list[float]] = {
        spec[0]: [] for spec in FORM_SPEC + DERIVED_SPEC
    }
    for team in unique:
        for key, split, cat, field, _label, _better, fmt in FORM_SPEC:
            value = as_rate((team[split].get(cat) or {}).get(field), fmt, split_games(team, split))
            if value is not None:
                pools[key].append(value)
        for key, split, metric, _label, better, _fmt in DERIVED_SPEC:
            value = derived_rate(team, split, metric)
            if value is not None:
                pools[key].append(value)
    adjusted = load_sp_plus(season)
    # The scheme pull is judged against the schools this slate actually needs:
    # a one-game week is a complete week when its one game is charted.
    needed_schools = {normalize_school((raw.get(side) or {}).get("school"))
                      for raw in games_in for side in ("away", "home")}
    schemes = load_scheme_profiles(season, week, needed_schools)
    depth = load_depth(season, week + 1 if week >= 17 else week, games_in, adjusted)
    depth["bowl_absences"] = cfb_bowl_absences.load(board_games, OUT) if week >= 17 else {}
    print(f"  bowl absences: {sum(map(len, depth['bowl_absences'].values()))} players "
          f"across {len(depth['bowl_absences'])} teams")
    games = [public_game(raw, stats, events, pools, adjusted, schemes, season, depth)
             for raw in games_in]
    carried = carry_forward_depth(games, season)
    if carried:
        print(f"  depth: carried {carried} school blocks forward from the published slate and the carry store")
    kept = write_depth_store(games, season)
    if kept:
        print(f"  depth: the carry store holds {kept} schools")
    counts = apply_availability(games, depth.get("last_game") or {}, season)
    print(f"  availability: {len(depth.get('last_game') or {})} schools' last games read; "
          f"{counts['changed_starter']} starters differ from the attempts leader "
          f"({counts['ruled_out_qb1']} ruled out); {counts['stale']} stale report entries dropped")
    games.sort(key=lambda row: (row.get("kickoff_utc") or "9999", row.get("id") or ""))
    stamp = datetime.now(timezone.utc).replace(microsecond=0)
    payload = {
        "schema": "chase-public-slate/1",
        "sport": "cfb",
        "season": season,
        "week": week,
        "generated_at_utc": stamp.isoformat().replace("+00:00", "Z"),
        "data_through_utc": (board.get("generated_at") if schedule_source == "CFB model board"
                             else stamp.isoformat().replace("+00:00", "Z")),
        "games": games,
    }
    power = depth.get("power") or {}
    if power:
        payload["power"] = {"home_court": power["home_court"], "league_mean": power["league_mean"],
                            "through_week": power["through_week"]}
    elif previous_power(season):
        # A CFBD outage carries each school's power blocks forward
        # (carry_forward_depth); the league line they were built on comes with them.
        payload["power"] = previous_power(season)
    resolved = [g for g in games if all(g.get(side + "_name") != "TBD" for side in ("away", "home"))]
    with_form = sum(1 for game in resolved if game.get("away_form") and game.get("home_form"))
    with_adjusted = sum(1 for game in games if game.get("away_adjusted_efficiency")
                        and game.get("home_adjusted_efficiency"))
    with_scheme = sum(1 for game in games if game.get("away_scheme_profile")
                      and game.get("home_scheme_profile"))
    # Validate before writing: an ESPN outage or a renamed stats field must
    # leave the last good slate in place rather than publish a week of blank
    # unit tables. The scheduled workflow fails loudly instead.
    if not games or with_form < MIN_FORM_SHARE * len(resolved):
        print(f"refusing to write {OUT}: {with_form} of {len(games)} games carry both unit "
              f"profiles (need {MIN_FORM_SHARE:.0%}); keeping the published slate")
        return 1
    if sum(bool(g.get("away_adjusted_efficiency") and g.get("home_adjusted_efficiency")) for g in resolved) != len(resolved):
        missing = [game.get("id") for game in resolved
                   if not game.get("away_adjusted_efficiency")
                   or not game.get("home_adjusted_efficiency")]
        print(f"refusing to write {OUT}: SP+ profiles missing for {missing}; "
              "keeping the published slate")
        return 1
    # The staff-scheme block is one optional section fed by a third party that
    # charts the schools it chooses, so its coverage is not evidence about the
    # rest of the desk. A 90% floor here froze everything for championship week
    # 2026: the source skipped the week, carry-forward restored 8 of 10 games,
    # and the two it could not cover were schools it had never charted. Refuse
    # only a total loss -- nothing pulled and nothing carried -- which is what a
    # parser break or a dead source actually looks like.
    if not with_scheme and any(game.get(side + "_scheme_profile")
                               for game in published_games(season) for side in ("away", "home")):
        print(f"refusing to write {OUT}: no game carries a CFB scheme profile and the "
              "published slate had them; keeping the published slate")
        return 1
    if with_scheme < len(games):
        short = [game.get("id") for game in games if not game.get("away_scheme_profile")
                 or not game.get("home_scheme_profile")]
        print(f"  scheme: {with_scheme} of {len(games)} games carry both profiles; "
              f"the source has not charted {short}")
    print(f"  {cfb_depth.allowance_line()}")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {OUT} ({len(games)} games, {with_form} with both unit profiles, "
          f"{with_adjusted} with both SP+ profiles, {with_scheme} with both scheme profiles)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
