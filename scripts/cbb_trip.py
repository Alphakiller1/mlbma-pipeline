"""The CBB X Factor Score: what a team's scheduling spot is worth in a game.

The same measure as scripts/cfb_trip.py, fitted on men's college basketball
(scripts/fit_trip_difficulty.py cbb, outputs/trip_difficulty_cbb.json):

    scored    Travel, as the square root of great-circle miles from the
              team's own home city to the game
    measured  Rest, Zones, and Previous and Next Opponent (that opponent's
              rating minus this one's, rated from the slate's own finals),
              shown with their values and marked as not in the score

Over the 2022-2027 regular seasons and 21,783 walk-forward games, a visitor
1,000 miles from home is worth 2.75 points of margin less than one playing
next door. Neutral-site games are not priced: the fit has no home side to
measure them against, so the desk prints them as not priced rather than
reading a model past its data.

The CBB slate carries the whole season; games from yesterday through three
days ahead are priced on their own rows, and a score is ranked among the
games played the same day.
"""
from __future__ import annotations

import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from cfb_trip import block  # noqa: E402

FIT = ROOT / "outputs" / "trip_difficulty_cbb.json"
PLACES = ROOT / "outputs" / "cbb_home_places.json"
SCHEMA = "cbb-x-factor/1"
WINDOW_DAYS = 3


def _load(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def attach(games: list[dict], today: str | None = None, fit: dict | None = None,
           homes: dict | None = None) -> int:
    """Set ``away_x_factor`` / ``home_x_factor`` on the slate games from
    yesterday through WINDOW_DAYS ahead that can be priced; returns how many
    sides were. ``fit`` and ``homes`` are for tests.

    The window, and the method text left to the fit file, keep the slate's
    size: priced across the whole season with its prose, one block per side
    took the file from 6 MB to 32 MB. A game weeks out has no rest yet either.
    """
    from pipeline.cbb_public import venues

    fit = fit if fit is not None else _load(FIT)
    homes = homes if homes is not None else _load(PLACES)
    if not fit or not homes:
        return 0
    day0 = date.fromisoformat(today) if today else datetime.now(ZoneInfo("America/New_York")).date()
    first, last = (day0 - timedelta(days=1)).isoformat(), (day0 + timedelta(days=WINDOW_DAYS)).isoformat()
    rating, schedule = opponent_context(games)
    priced = 0
    by_day: dict[str, list[dict]] = {}
    for g in games:
        if g.get("neutral") or g.get("game_state") in ("postponed", "canceled"):
            continue
        if not first <= str(g.get("slate_date") or "") <= last:
            continue
        here = homes.get(str(g.get("home")))
        day = str(g.get("slate_date") or "")
        for side in ("away", "home"):
            home = homes.get(str(g.get(side)))
            load = g.get(side + "_schedule") or {}
            off = load.get("rest_days")
            team, opponent = str(g.get(side)), str(g.get("away" if side == "home" else "home"))
            values = {"rest": float(off) + 1 if off is not None else None,
                      "miles": None, "tz": None, "letdown": None, "lookahead": None}
            # Previous and Next Opponent: that opponent's rating minus this
            # one's, as the fit measured them. Shown, not scored.
            mine = schedule.get(team) or []
            at = next((i for i, x in enumerate(mine) if x is g), None)
            if rating and at is not None and opponent in rating:
                for key, near in (("letdown", mine[at - 1] if at > 0 else None),
                                  ("lookahead", mine[at + 1] if at + 1 < len(mine) else None)):
                    them = near and str(near["away"] if str(near["home"]) == team else near["home"])
                    if them in rating:
                        values[key] = round(float(rating[them] - rating[opponent]), 2)
            if here and home:
                values["miles"] = round(0.0 if side == "home" else (venues.miles(home, here) or 0.0))
                a, b = venues.utc_hours(home, day), venues.utc_hours(here, day)
                values["tz"] = round(abs(a - b), 1) if (a is not None and b is not None) else None
            built = block(fit, values, side == "home", False, SCHEMA)
            if built:
                built.pop("method", None)
                built.pop("sequence_note", None)
                g[side + "_x_factor"] = built
                by_day.setdefault(day, []).append(built)
                priced += 1
    # Each score's place among the sides playing that day (1st = best spot).
    _rank_by_day(by_day)
    return priced


def opponent_context(games: list[dict]) -> tuple[dict[str, float], dict[str, list[dict]]]:
    """({team: net rating}, {team: its games in kickoff order}) from the slate.

    Ratings are the fit's own ridge ratings (fit_trip_difficulty._ratings)
    over this season's finals, so an opponent gap here is the quantity the fit
    measured. Fewer finals than the fit's floor rates no one."""
    from fit_trip_difficulty import MIN_GAMES, _ratings

    live = [g for g in games if g.get("game_state") not in ("postponed", "canceled")]
    schedule: dict[str, list[dict]] = {}
    for g in sorted(live, key=lambda g: (str(g.get("kickoff_utc") or g.get("slate_date") or ""), str(g.get("id")))):
        for side in ("away", "home"):
            schedule.setdefault(str(g.get(side)), []).append(g)
    finals = [{"home": str(g["home"]), "away": str(g["away"]), "neutral": bool(g.get("neutral")),
               "home_points": float(g["home_score"]), "away_points": float(g["away_score"])}
              for g in live if g.get("game_state") == "final"
              and g.get("home_score") not in (None, "") and g.get("away_score") not in (None, "")]
    if len(finals) < MIN_GAMES["cbb"]:
        return {}, schedule
    teams = sorted({g["home"] for g in finals} | {g["away"] for g in finals})
    return _ratings(finals, teams)[0], schedule


def _rank_by_day(by_day: dict[str, list[dict]]) -> None:
    for blocks in by_day.values():
        pool = sorted((b["score"] for b in blocks), reverse=True)
        for b in blocks:
            b["place"] = {"rank": 1 + sum(1 for v in pool if v > b["score"] + 1e-9), "of": len(pool)}
