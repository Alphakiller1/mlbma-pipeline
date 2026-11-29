"""The NFL X Factor Score: what a club's scheduling spot is worth this week.

The same measure as scripts/cfb_trip.py, fitted on the NFL's own games
(scripts/fit_trip_difficulty.py nfl, outputs/trip_difficulty_nfl.json):

    scored    Rest, days since the club's previous game, and Previous
              Opponent, that opponent's rating minus this one's
    measured  Travel, Zones and Next Opponent, each shown with its value and
              marked as not in the score

Over 2012-2026 regular seasons and 2,795 walk-forward games, a club coming off
an opponent ten points better than this week's falls 0.76 points short of
expectation, and three extra days of rest are worth +0.41. The Previous
Opponent half lands on the club's own offence and stands on its own; the
score is small, so the panel prints its size.

Keys are the slate's club codes (WSH, LAR), not nflverse's (WAS, LA).
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from cfb_trip import WINDOW_DAYS, block, ranked  # noqa: E402

FIT = ROOT / "outputs" / "trip_difficulty_nfl.json"
SCHEMA = "nfl-x-factor/1"
# Fewer completed games than this and the ratings are a guess (week 3).
MIN_PLAYED = 32


def _load(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def build(season: int, as_of: datetime | None = None, frame=None) -> dict[str, dict]:
    """{slate club code: its X Factor block} for this week's games.

    Returns {} when the fit or the schedule is unavailable: the desk prints
    nothing rather than a score built on a guess. ``frame`` is a DataFrame
    shaped like nflverse games.csv, for tests.
    """
    from fit_trip_difficulty import NFL_GAMES, _ratings, _when, nfl_places
    from outputs.nfl_public_context import canon
    from pipeline.cbb_public import venues

    fit = _load(FIT)
    if not fit:
        return {}
    if frame is None:
        import pandas as pd
        try:
            frame = pd.read_csv(NFL_GAMES)
        except Exception as exc:  # noqa: BLE001 - no schedule, no score
            print(f"  nfl x factor: schedule unavailable ({exc})")
            return {}
    rows = frame[(frame["season"] == season) & (frame["game_type"] == "REG")]
    games = []
    for g in rows.itertuples(index=False):
        clock = g.gametime if isinstance(g.gametime, str) else "13:00"
        # nflverse kickoffs are US Eastern; a UTC instant is only needed to
        # find this week, so the zone is attached rather than converted.
        start = _when(f"{g.gameday}T{clock}:00-05:00")
        done = g.home_score == g.home_score and g.away_score == g.away_score
        games.append({"start": start, "home": g.home_team, "away": g.away_team,
                      "neutral": g.location == "Neutral", "completed": bool(done),
                      "home_points": float(g.home_score) if done else None,
                      "away_points": float(g.away_score) if done else None})
    games.sort(key=lambda g: g["start"])
    played = [g for g in games if g["completed"]]
    if len(played) < MIN_PLAYED:
        return {}
    teams = sorted({g["home"] for g in played} | {g["away"] for g in played})
    rating = _ratings(played, teams)[0]
    places = nfl_places()
    now = as_of or datetime.now(timezone.utc)

    schedule: dict[str, list] = {}
    for g in games:
        for side, other in (("home", "away"), ("away", "home")):
            schedule.setdefault(g[side], []).append((g["start"], g, g[other]))

    out: dict[str, dict] = {}
    for g in games:
        # A kickoff more than a day gone is played, graded or not.
        if g["completed"] or (now - g["start"]).days >= 1 or (g["start"] - now).days > WINDOW_DAYS:
            continue
        for side in ("home", "away"):
            team, opponent = g[side], g["away" if side == "home" else "home"]
            # Games run in kickoff order, so a club already priced has an
            # earlier game in the window: that one is this week's.
            if canon(team) in out:
                continue
            mine = schedule.get(team) or []
            at = next((i for i, x in enumerate(mine) if x[1] is g), None)
            if at is None:
                continue
            # The previous scheduled game, played or not yet graded: rest is
            # the gap between kickoffs, as the fit measured it.
            previous = mine[at - 1] if at > 0 else None
            nxt = mine[at + 1] if at + 1 < len(mine) else None
            here, home = places.get(g["home"]), places.get(team)
            values: dict = {
                "rest": round((g["start"] - previous[0]).total_seconds() / 86400, 1) if previous else None,
                "miles": None, "tz": None,
                "letdown": round(rating.get(previous[2], 0.0) - rating.get(opponent, 0.0), 2) if previous else None,
                "lookahead": round(rating.get(nxt[2], 0.0) - rating.get(opponent, 0.0), 2) if nxt else None,
            }
            # A neutral site's travel is not measured (the fit skips those
            # games), so it prints as unavailable rather than as zero.
            if here and home and not g["neutral"]:
                values["miles"] = round(0.0 if side == "home" else (venues.miles(home, here) or 0.0))
                day = g["start"].date().isoformat()
                a, b = venues.utc_hours(home, day), venues.utc_hours(here, day)
                values["tz"] = round(abs(a - b), 1) if (a is not None and b is not None) else None
            built = block(fit, values, side == "home" and not g["neutral"], g["neutral"], SCHEMA)
            if built:
                out[canon(team)] = built
    return ranked(out)


if __name__ == "__main__":  # pragma: no cover - a look at this week
    year = int(sys.argv[1]) if len(sys.argv) > 1 else datetime.now().year
    built = build(year)
    print(str(len(built)) + " clubs")
    for name, b in sorted(built.items(), key=lambda kv: kv[1]["score"], reverse=True):
        print("  %-4s %+6.2f  rank %2d/%d   scores %+5.2f  allows %+5.2f   %s"
              % (name, b["score"], b["place"]["rank"], b["place"]["of"],
                 b["units"]["offense"]["points"], b["units"]["defense"]["points"],
                 "  ".join(f"{p['label']} {p['value']}" for p in b["inputs"])))
