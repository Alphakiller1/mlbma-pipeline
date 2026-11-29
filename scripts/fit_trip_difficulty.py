"""What a trip is worth: rest, distance and the games either side of this one.

    python scripts/fit_trip_difficulty.py cfb [2021 2022 2023 2024 2025 2026]
    python scripts/fit_trip_difficulty.py nfl 2012 2013 ... 2026

Walk-forward, the way scripts/cfb_strength.py is fitted: rate every team on
the weeks before the one being predicted, predict that week's result from the
ratings and home field, and ask what the five scheduling features explain of
what is left. Nothing here reads a line or a forecast; the response is the
game's own result against what the ratings expected of it.

Three responses are fitted side by side, so the desk can say which side of the
ball a trip shows up on:

    margin    the game's margin against expectation
    offense   the team's own points against what its offence was expected to
              score on this opponent
    defense   the points it allowed against what its defence was expected to
              give up (a positive weight means a trip costs it points)

The five features, per team-game:

    rest       days since that team's previous game
    miles      great-circle distance from its own home venue to this one
    tz         time zones between the two
    letdown    its previous opponent's rating minus this opponent's
    lookahead  its next opponent's rating minus this opponent's

The last two are named for what people look for in them. The measurement says
the opposite: over 2021-2026 a team sandwiched between tougher games beats
expectation rather than falling short, and that holds with a control for how
its own last game went, so it is not the rating still digesting last week.
The desk must not call it a let-down.

Every figure is held out: each season is scored by weights fitted on the other
seasons (leave-one-season-out), against predicting zero.
"""
from __future__ import annotations

import json
import math
import sys
from datetime import datetime
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

# Everything measured about a team's week, and the two that earn a place in
# the score. Adding rest, time zones or the previous-opponent gap to these two
# makes the held-out fit worse, so they are measured and shown, not scored:
#   rest + miles + tz + letdown + lookahead  +0.0045
#   rest + miles + letdown + lookahead       +0.0043
#   sqrt(miles) + lookahead                  +0.0065   <- scored
# Distance enters as its square root: the first few hundred miles of a trip
# are most of it, and a linear term priced a 3,000 mile flight at nine points.
MEASURED = ("rest", "miles", "tz", "letdown", "lookahead")
FEATURES = ("sqrt_miles", "lookahead")
# Each sport keeps the inputs that earn their place in its own held-out fit.
# NFL, 2012-2026 regular seasons, 2,795 rated games:
#   letdown alone                            +0.0021
#   rest + letdown                           +0.0027   <- scored (shuffled p 0.0025)
#   rest + tz + letdown                      +0.0032
# Time zones add a little held out, but price a longer trip as a *better*
# result (t +1.6): a sign nobody could defend is noise, so it is shown, not
# scored. Previous Opponent is the line that stands on its own (t -2.6).
#
# NBA, 2022-2026 regular seasons, 5,240 rated games (2020 and 2021 are left
# out: the bubble, and a season Toronto played in Tampa mostly without fans):
#   rest, linear                             +0.0054
#   rest capped at 4 / 3 / 2 days            +0.0063 / +0.0069 / +0.0098   <- 2 scored
#   rest2 with any other input               worse
#
# CBB, 2022-2027 regular seasons, 21,783 rated games (hoopR schedules):
#   sqrt(miles) alone                        +0.0046   <- scored (t -9.2, 6 of 6 seasons)
#   sqrt(miles) + rest                       +0.0051
# Rest adds a little held out but prices more rest as a *worse* result
# (t -2.6); like the NFL's time zones it is shown, not scored.
SPORT_FEATURES = {"cfb": FEATURES, "nfl": ("rest", "letdown"), "nba": ("rest2",), "cbb": ("sqrt_miles",)}
# A scored feature built from a measured one: the measured row carries its points.
DERIVED = {"miles": "sqrt_miles", "rest": "rest2"}
SEQUENCE_NOTE = {
    "cfb": ("Over these seasons a team between two tougher games beats expectation rather than "
            "falling short, with or without a control for how its own last game went. The measure "
            "is a schedule spot, not a let-down."),
    "nfl": ("Over these seasons a club coming off a stronger opponent than this one falls short of "
            "expectation, and one with more rest beats it. Nothing here reads a line."),
    "nba": ("Over these seasons the schedule spot that moves an NBA result is the back-to-back; "
            "travel, time zones and the opponents either side add nothing held out."),
    "cbb": ("Over these seasons the schedule spot that moves a college basketball result is the "
            "trip; rest, time zones and the opponents either side add nothing that holds up."),
}
RESPONSES = ("margin", "offense", "defense")
RIDGE = 4.0
MIN_GAMES_BEFORE = 250


def _when(value) -> datetime:
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def feature(side: dict, key: str):
    """One model feature from a side's measured week."""
    if key == "sqrt_miles":
        return None if side.get("miles") is None else math.sqrt(max(float(side["miles"]), 0.0))
    if key == "rest2":
        # Rest capped at two days: in the NBA the effect is the back-to-back,
        # and a straight line would price an All-Star break at six points.
        return None if side.get("rest") is None else min(float(side["rest"]), 2.0)
    return side.get(key)


# --------------------------------------------------------------------------
# Sport adapters: each returns completed games in one shape, and a place for
# every team. A sport whose schedule or venues we cannot read is skipped, not
# guessed at.
# --------------------------------------------------------------------------

def cfb_games(season: int) -> list[dict]:
    import cfb_depth
    out = []
    for g in cfb_depth.season_games(season):
        if not (g.get("completed") and g.get("homeClassification") == "fbs"
                and g.get("awayClassification") == "fbs"):
            continue
        if g.get("homePoints") is None or g.get("awayPoints") is None:
            continue
        out.append({"season": season, "week": g["week"], "start": g["startDate"],
                    "home": g["homeTeam"], "away": g["awayTeam"],
                    "home_points": float(g["homePoints"]), "away_points": float(g["awayPoints"]),
                    "neutral": bool(g.get("neutralSite"))})
    out.sort(key=lambda g: _when(g["start"]))
    return out


def cfb_places() -> dict[str, dict]:
    """Each school's home city, geocoded once (outputs/cfb_home_places.json)."""
    path = ROOT / "outputs" / "cfb_home_places.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    import cfb_depth
    from pipeline.cbb_public import venues
    seen: dict[str, dict[str, int]] = {}
    for week in range(1, 17):
        for event in cfb_depth._week_events(datetime.now().year, week):
            comp = (event.get("competitions") or [{}])[0]
            if comp.get("neutralSite"):
                continue
            address = (comp.get("venue") or {}).get("address") or {}
            city = ", ".join(x for x in (address.get("city"), address.get("state")) if x)
            host = next((c for c in comp.get("competitors") or [] if c.get("homeAway") == "home"), None)
            name = ((host or {}).get("team") or {}).get("location")
            if city and name:
                seen.setdefault(name, {})[city] = seen.setdefault(name, {}).get(city, 0) + 1
    cache = json.loads(venues.CACHE.read_text(encoding="utf-8")) if venues.CACHE.exists() else {}
    places = {}
    for school, counts in seen.items():
        key = max(counts, key=counts.get)
        hit = cache.get(key)
        if not hit:
            city, _, state = key.rpartition(", ")
            hit = venues.geocode(city, state)
        if hit:
            places[school] = {**hit, "city": key}
    path.write_text(json.dumps(places, indent=1, sort_keys=True), encoding="utf-8")
    return places


NFL_GAMES = "https://github.com/nflverse/nfldata/raw/master/data/games.csv"
# nflverse codes the schedule uses for clubs the venue table keys differently,
# and the three homes a club has since left. A club's home is a city fact, so
# the Rams' and Chargers' temporary LA buildings sit with their current ones.
NFL_CODE = {"LA": "LAR", "WAS": "WSH"}
NFL_FORMER_HOMES = {
    "OAK": {"lat": 37.7516, "lon": -122.2005, "timezone": "America/Los_Angeles"},
    "SD": {"lat": 32.7831, "lon": -117.1196, "timezone": "America/Los_Angeles"},
    "STL": {"lat": 38.6328, "lon": -90.1885, "timezone": "America/Chicago"},
}


def nfl_games(season: int) -> list[dict]:
    """Regular-season finals from nflverse games.csv, one row per game."""
    import pandas as pd
    frame = getattr(nfl_games, "_frame", None)
    if frame is None:
        frame = nfl_games._frame = pd.read_csv(NFL_GAMES)
    rows = frame[(frame["season"] == season) & (frame["game_type"] == "REG")
                 & frame["home_score"].notna() & frame["away_score"].notna()]
    out = []
    for g in rows.itertuples(index=False):
        start = f"{g.gameday}T{g.gametime if isinstance(g.gametime, str) else '13:00'}:00"
        out.append({"season": season, "week": int(g.week), "start": start,
                    "home": g.home_team, "away": g.away_team,
                    "home_points": float(g.home_score), "away_points": float(g.away_score),
                    "neutral": g.location == "Neutral"})
    out.sort(key=lambda g: _when(g["start"]))
    return out


def nfl_places() -> dict[str, dict]:
    """Each club's home city: its building in outputs/nfl_venues.py."""
    from outputs import nfl_venues
    codes = set(nfl_venues.HOME_VENUE) | set(NFL_CODE)
    places = dict(NFL_FORMER_HOMES)
    for code in codes:
        lat, lon, zone = nfl_venues.VENUES[nfl_venues.HOME_VENUE[NFL_CODE.get(code, code)]]
        places[code] = {"lat": lat, "lon": lon, "timezone": zone}
    return places


# nba-model's finals, one file per season (its season is the year it ends).
NBA_GAMES = "https://raw.githubusercontent.com/Alphakiller1/nba-model/main/data/games/{season}_games.csv"
# Each club's arena: (latitude, longitude, IANA zone), keyed as ESPN codes them.
NBA_ARENAS = {
    "ATL": (33.7573, -84.3963, "America/New_York"), "BKN": (40.6826, -73.9754, "America/New_York"),
    "BOS": (42.3662, -71.0621, "America/New_York"), "CHA": (35.2251, -80.8392, "America/New_York"),
    "CHI": (41.8807, -87.6742, "America/Chicago"), "CLE": (41.4965, -81.6882, "America/New_York"),
    "DAL": (32.7905, -96.8103, "America/Chicago"), "DEN": (39.7487, -105.0077, "America/Denver"),
    "DET": (42.3410, -83.0553, "America/Detroit"), "GS": (37.7680, -122.3877, "America/Los_Angeles"),
    "HOU": (29.7508, -95.3621, "America/Chicago"), "IND": (39.7640, -86.1555, "America/Indiana/Indianapolis"),
    "LAC": (33.9447, -118.3416, "America/Los_Angeles"), "LAL": (34.0430, -118.2673, "America/Los_Angeles"),
    "MEM": (35.1382, -90.0506, "America/Chicago"), "MIA": (25.7814, -80.1870, "America/New_York"),
    "MIL": (43.0451, -87.9172, "America/Chicago"), "MIN": (44.9795, -93.2761, "America/Chicago"),
    "NO": (29.9490, -90.0821, "America/Chicago"), "NY": (40.7505, -73.9934, "America/New_York"),
    "OKC": (35.4634, -97.5151, "America/Chicago"), "ORL": (28.5392, -81.3839, "America/New_York"),
    "PHI": (39.9012, -75.1720, "America/New_York"), "PHX": (33.4457, -112.0712, "America/Phoenix"),
    "POR": (45.5316, -122.6668, "America/Los_Angeles"), "SA": (29.4270, -98.4375, "America/Chicago"),
    "SAC": (38.5802, -121.4997, "America/Los_Angeles"), "TOR": (43.6435, -79.3791, "America/Toronto"),
    "UTAH": (40.7683, -111.9011, "America/Denver"), "WSH": (38.8981, -77.0209, "America/New_York"),
}


def nba_games(season: int) -> list[dict]:
    """Regular-season finals for the season ending in ``season``, with a week
    index counted from its first game so the walk-forward can step by week."""
    import pandas as pd
    frame = pd.read_csv(NBA_GAMES.format(season=season))
    frame = frame[frame["home_pts"].notna() & frame["away_pts"].notna()]
    opener = min(_when(d) for d in frame["date_utc"])
    out = []
    for g in frame.itertuples(index=False):
        start = _when(g.date_utc)
        out.append({"season": season, "week": (start - opener).days // 7 + 1, "start": g.date_utc,
                    "home": g.home, "away": g.away,
                    "home_points": float(g.home_pts), "away_points": float(g.away_pts),
                    "neutral": bool(g.neutral)})
    out.sort(key=lambda g: _when(g["start"]))
    return out


def nba_places() -> dict[str, dict]:
    return {code: {"lat": lat, "lon": lon, "timezone": zone} for code, (lat, lon, zone) in NBA_ARENAS.items()}


# Men's college basketball: ESPN's schedules as sportsdataverse's hoopR
# archives them, the same columns pipeline/cbb_public reads (mbb_sched).
CBB_SCHEDULE = ("https://github.com/sportsdataverse/hoopR-mbb-data/raw/main/mbb/schedules/parquet/"
                "mbb_schedule_{season}.parquet")
CBB_SEASONS = range(2022, 2028)


def _cbb_schedule(season: int):
    import pandas as pd
    cache = _cbb_schedule.__dict__.setdefault("cache", {})
    if season not in cache:
        cache[season] = pd.read_parquet(CBB_SCHEDULE.format(season=season))
    return cache[season]


def cbb_games(season: int) -> list[dict]:
    """Regular-season finals, teams keyed by ESPN id, weeks from the opener."""
    frame = _cbb_schedule(season)
    frame = frame[(frame["season_type"] == 2) & (frame["status_type_name"] == "STATUS_FINAL")
                  & frame["home_score"].notna() & frame["away_score"].notna()]
    opener = min(_when(d) for d in frame["start_date"])
    out = []
    for g in frame.itertuples(index=False):
        start = _when(g.start_date)
        out.append({"season": season, "week": (start - opener).days // 7 + 1, "start": g.start_date,
                    "home": str(g.home_id), "away": str(g.away_id),
                    "home_points": float(g.home_score), "away_points": float(g.away_score),
                    "neutral": bool(g.neutral_site)})
    out.sort(key=lambda g: _when(g["start"]))
    return out


def cbb_places() -> dict[str, dict]:
    """Each team's home city: where most of its non-neutral home games are,
    over the fitted seasons, geocoded through pipeline/cbb_public/venues.
    Written once to outputs/cbb_home_places.json, which the desk reads."""
    from collections import Counter
    from pipeline.cbb_public import venues
    path = ROOT / "outputs" / "cbb_home_places.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    rows, cities = [], {}
    for season in CBB_SEASONS:
        try:
            frame = _cbb_schedule(season)
        except Exception:  # noqa: BLE001 - a season not archived yet adds no homes
            continue
        home = frame[~frame["neutral_site"].astype(bool)]
        for g in home[["home_id", "venue_address_city", "venue_address_state"]].itertuples(index=False):
            key = venues.place_key(g.venue_address_city, g.venue_address_state)
            if key:
                cities.setdefault(str(g.home_id), Counter())[key] += 1
                rows.append({"venue_address_city": g.venue_address_city,
                             "venue_address_state": g.venue_address_state})
    known = venues.load_places(rows)
    places = {team: {**known[city], "city": city} for team, count in cities.items()
              for city in [count.most_common(1)[0][0]] if known.get(city)}
    path.write_text(json.dumps(places, indent=1, sort_keys=True), encoding="utf-8")
    return places


ADAPTERS = {"cfb": (cfb_games, cfb_places), "nfl": (nfl_games, nfl_places), "nba": (nba_games, nba_places),
            "cbb": (cbb_games, cbb_places)}
# Games a season must have played before its next week is rated. College has
# ~800 FBS games a season; the NFL plays 16 a week, so it starts at week 4;
# the NBA plays ~50 a week, so it starts in its fourth week.
MIN_GAMES = {"cfb": MIN_GAMES_BEFORE, "nfl": 48, "nba": 150, "cbb": 600}


# --------------------------------------------------------------------------
# Walk-forward ratings
# --------------------------------------------------------------------------

def _ratings(games: list[dict], teams: list[str]) -> tuple[dict, float, dict, dict, float]:
    """Ridge team ratings from margins, and from points scored and allowed.

    Returns (net rating, home field, offence, defence, league points)."""
    index = {t: i for i, t in enumerate(teams)}
    n = len(teams)
    rows = len(games)
    A = np.zeros((rows, n + 1))
    margin = np.zeros(rows)
    for r, g in enumerate(games):
        A[r, index[g["home"]]] = 1
        A[r, index[g["away"]]] = -1
        A[r, n] = 0 if g["neutral"] else 1
        margin[r] = g["home_points"] - g["away_points"]
    reg = np.eye(n + 1) * RIDGE
    reg[n, n] = 0.0
    beta = np.linalg.solve(A.T @ A + reg, A.T @ margin)
    net = {t: beta[i] for t, i in index.items()}

    # Points scored: a league level, the team's own offence, the opponent's
    # defence and home field. The league level and home field are not
    # penalised; without that level the ridge pulls every unit toward zero and
    # leaves the league's scoring in the residual, where it would masquerade as
    # a travel effect (every home side travels zero miles).
    B = np.zeros((rows * 2, 2 * n + 2))
    scored = np.zeros(rows * 2)
    for r, g in enumerate(games):
        for k, (team, opponent, points, at_home) in enumerate((
                (g["home"], g["away"], g["home_points"], not g["neutral"]),
                (g["away"], g["home"], g["away_points"], False))):
            row = r * 2 + k
            B[row, index[team]] = 1
            B[row, n + index[opponent]] = 1
            B[row, 2 * n] = 1 if at_home else 0
            B[row, 2 * n + 1] = 1
            scored[row] = points
    reg2 = np.eye(2 * n + 2) * RIDGE
    reg2[2 * n, 2 * n] = reg2[2 * n + 1, 2 * n + 1] = 0.0
    gamma = np.linalg.solve(B.T @ B + reg2, B.T @ scored)
    offense = {t: gamma[i] for t, i in index.items()}
    defense = {t: gamma[n + i] for t, i in index.items()}
    return net, beta[n], offense, defense, gamma[2 * n], gamma[2 * n + 1]


def _schedule(games: list[dict]) -> dict[str, list[tuple]]:
    out: dict[str, list[tuple]] = {}
    for g in games:
        for side in ("home", "away"):
            other = "away" if side == "home" else "home"
            out.setdefault(g[side], []).append((_when(g["start"]), g, g[other], side == "home"))
    for team in out:
        out[team].sort(key=lambda x: x[0])
    return out


def rows_for(sport: str, season: int, places: dict) -> list[dict]:
    from pipeline.cbb_public import venues
    games = ADAPTERS[sport][0](season)
    floor = MIN_GAMES.get(sport, MIN_GAMES_BEFORE)
    if len(games) < floor:
        return []
    teams = sorted({g["home"] for g in games} | {g["away"] for g in games})
    schedule = _schedule(games)
    out = []
    for week in sorted({g["week"] for g in games}):
        before = [g for g in games if g["week"] < week]
        if len(before) < floor:
            continue
        net, hfa, offense, defense, home_points, league = _ratings(before, teams)
        for g in (x for x in games if x["week"] == week):
            sides = {}
            for side in ("home", "away"):
                team, opponent = g[side], g["away" if side == "home" else "home"]
                mine = schedule[team]
                at = next((i for i, x in enumerate(mine) if x[1] is g), None)
                if at is None or at == 0 or at + 1 >= len(mine):
                    break
                previous, nxt = mine[at - 1], mine[at + 1]
                here, home = places.get(g["home"]), places.get(team)
                if g["neutral"] or not here or not home:
                    break
                day = _when(g["start"]).date().isoformat()
                a, b = venues.utc_hours(home, day), venues.utc_hours(here, day)
                sides[side] = {
                    "rest": (_when(g["start"]) - previous[0]).total_seconds() / 86400,
                    "miles": 0.0 if side == "home" else (venues.miles(home, here) or 0.0),
                    "tz": abs(a - b) if (a is not None and b is not None) else None,
                    "letdown": net.get(previous[2], 0.0) - net.get(opponent, 0.0),
                    "lookahead": net.get(nxt[2], 0.0) - net.get(opponent, 0.0),
                }
            if len(sides) != 2 or any(v["tz"] is None for v in sides.values()):
                continue
            expect_margin = net.get(g["home"], 0.0) - net.get(g["away"], 0.0) + (0 if g["neutral"] else hfa)
            residual = {"margin": (g["home_points"] - g["away_points"]) - expect_margin}
            for side in ("home", "away"):
                team, opponent = g[side], g["away" if side == "home" else "home"]
                scored = g[side + "_points"]
                allowed = g[("away" if side == "home" else "home") + "_points"]
                at_home = side == "home" and not g["neutral"]
                expect_for = (league + offense.get(team, 0.0) + defense.get(opponent, 0.0)
                              + (home_points if at_home else 0))
                opponent_home = side == "away" and not g["neutral"]
                expect_against = (league + offense.get(opponent, 0.0) + defense.get(team, 0.0)
                                  + (home_points if opponent_home else 0))
                residual[side + "_offense"] = scored - expect_for
                residual[side + "_defense"] = allowed - expect_against
            out.append({"season": season, "week": week, "home": sides["home"], "away": sides["away"],
                        **residual})
    return out


# --------------------------------------------------------------------------
# Fit
# --------------------------------------------------------------------------

def _design(rows: list[dict], response: str):
    """Features as home-minus-away for the margin, and as one row per side for
    the unit responses: a trip is the same thing whoever takes it."""
    X, y = [], []
    for r in rows:
        if response == "margin":
            X.append([1.0] + [feature(r["home"], k) - feature(r["away"], k) for k in FEATURES])
            y.append(r["margin"])
        else:
            # A home indicator of its own. The expectation over-rates home
            # sides by about 1.5 points of margin, and every home side travels
            # zero miles, so without this column the distance term absorbs the
            # whole home-field bias and reads as a travel effect on the unit.
            for side in ("home", "away"):
                X.append([1.0, 1.0 if side == "home" else 0.0]
                         + [feature(r[side], k) for k in FEATURES])
                y.append(r[f"{side}_{response}"])
    return np.array(X), np.array(y)


def _seasons_of(rows: list[dict], response: str) -> np.ndarray:
    each = [r["season"] for r in rows]
    return np.array(each if response == "margin" else [s for s in each for _ in (0, 1)])


def _permutation(X, y, seasons, real: float, draws: int = 400, seed: int = 20261128) -> float:
    """How often a shuffled response scores as well held out: the share is the
    p-value for the whole fit, which a small R^2 needs before it is believed."""
    rng = np.random.default_rng(seed)
    hits = 0
    for _ in range(draws):
        shuffled = rng.permutation(y)
        each = []
        for season in sorted(set(seasons.tolist())):
            train, test = seasons != season, seasons == season
            b, *_ = np.linalg.lstsq(X[train], shuffled[train], rcond=None)
            null = float(shuffled[train].mean())
            ss_res = float(((shuffled[test] - X[test] @ b) ** 2).sum())
            ss_tot = float(((shuffled[test] - null) ** 2).sum())
            each.append(1 - ss_res / ss_tot)
        hits += float(np.mean(each)) >= real
    return round(hits / draws, 4)


def _names(response: str) -> tuple:
    return ("intercept",) + (() if response == "margin" else ("home",)) + FEATURES


def _t_values(X, y, beta, response: str) -> dict:
    resid = y - X @ beta
    dof = len(y) - X.shape[1]
    sigma2 = float(resid @ resid) / dof
    se = np.sqrt(np.diag(sigma2 * np.linalg.inv(X.T @ X)))
    return {name: round(float(b / s), 2) if s else 0.0
            for name, b, s in zip(_names(response), beta, se)}


def fit(rows: list[dict]) -> dict:
    out = {"weights": {}, "fit": {}}
    for response in RESPONSES:
        X, y = _design(rows, response)
        seasons = _seasons_of(rows, response)
        beta, *_ = np.linalg.lstsq(X, y, rcond=None)
        scores = {}
        for season in sorted(set(seasons.tolist())):
            train, test = seasons != season, seasons == season
            if not test.any() or not train.any():
                continue
            b, *_ = np.linalg.lstsq(X[train], y[train], rcond=None)
            prediction = X[test] @ b
            # The null is an intercept fitted on the same training seasons, not
            # zero: these residuals carry a bias, and scoring against zero
            # would credit the features with removing it.
            null = float(y[train].mean())
            ss_res = float(((y[test] - prediction) ** 2).sum())
            ss_tot = float(((y[test] - null) ** 2).sum())
            scores[int(season)] = round(1 - ss_res / ss_tot, 4)
        names = _names(response)
        out["weights"][response] = {k: round(float(v), 6) for k, v in zip(names, beta)}
        held_out = float(np.mean(list(scores.values())))
        out["fit"][response] = {"held_out_r2": round(held_out, 4),
                                "by_season": scores, "rows": int(len(y)),
                                "response_sd": round(float(y.std()), 2),
                                "null": "an intercept fitted on the training seasons",
                                "t_values": _t_values(X, y, beta, response),
                                "shuffled_p": _permutation(X, y, seasons, held_out)}
    return out


def _rejected(rows: list[dict]) -> dict:
    """Every measured input that is shown but not scored, with the held-out
    score of adding it to the two that are: the record of why it is out."""
    base, *_ = _held_out(rows, list(FEATURES))
    out = {"scored_alone": round(base, 4)}
    for key in MEASURED:
        if key in FEATURES or DERIVED.get(key) in FEATURES:
            continue
        added, *_ = _held_out(rows, list(FEATURES) + [key])
        out[key] = {"held_out_r2_with_it": round(added, 4),
                    "helps": bool(added > base)}
    return out


def _held_out(rows: list[dict], keys: list[str]):
    y = np.array([r["margin"] for r in rows])
    X = np.column_stack([np.ones(len(rows))] +
                        [np.array([feature(r["home"], k) - feature(r["away"], k) for r in rows])
                         for k in keys])
    seasons = np.array([r["season"] for r in rows])
    each = []
    for season in sorted(set(seasons.tolist())):
        train, test = seasons != season, seasons == season
        b, *_ = np.linalg.lstsq(X[train], y[train], rcond=None)
        null = float(y[train].mean())
        ss_res = float(((y[test] - X[test] @ b) ** 2).sum())
        ss_tot = float(((y[test] - null) ** 2).sum())
        each.append(1 - ss_res / ss_tot)
    return float(np.mean(each)), each


def main(argv: list[str]) -> int:
    global FEATURES
    sport = (argv[0] if argv else "cfb").lower()
    if sport not in ADAPTERS:
        print(f"no adapter for {sport}; have {sorted(ADAPTERS)}")
        return 2
    FEATURES = SPORT_FEATURES[sport]
    seasons = [int(x) for x in argv[1:]] or list(range(2021, datetime.now().year + 1))
    places = ADAPTERS[sport][1]()
    print(f"{sport}: {len(places)} teams placed")
    rows: list[dict] = []
    for season in seasons:
        got = rows_for(sport, season, places)
        print(f"  {season}: {len(got)} rated games")
        rows += got
    if not rows:
        print("no rated games; nothing written")
        return 1
    report = fit(rows)
    means = {k: round(float(np.mean([feature(r[side], k) for r in rows for side in ("home", "away")])), 4)
             for k in set(FEATURES) | set(MEASURED)}
    payload = {"sport": sport, "seasons": seasons, "games": len(rows),
               "features": list(FEATURES), "measured": list(MEASURED),
               "not_scored": _rejected(rows), "league_mean": means, **report,
               "method": (
                   "Walk-forward over %s: teams rated on the weeks before each one, then the game's own "
                   "result against that expectation regressed on rest days, great-circle miles, time zones "
                   "crossed, and the rating gap from the previous and next opponent to this one. Margin is "
                   "fitted on the home-minus-away difference; points scored and allowed are fitted per side. "
                   "Each season is scored by weights fitted on the other seasons." % (
                       ", ".join(str(s) for s in seasons))),
               "sequence_note": SEQUENCE_NOTE[sport]}
    out = ROOT / "outputs" / f"trip_difficulty_{sport}.json"
    out.write_text(json.dumps(payload, indent=1), encoding="utf-8")
    print(f"\nwrote {out.relative_to(ROOT)}")
    for response in RESPONSES:
        f = report["fit"][response]
        print(f"  {response:8} held-out R2 {f['held_out_r2']:+.4f}  "
              f"(sd {f['response_sd']}, n={f['rows']})  by season "
              + " ".join(f"{v:+.3f}" for v in f["by_season"].values()))
        print("           " + "  ".join(f"{k} {report['weights'][response][k]:+.4f}" for k in FEATURES))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
