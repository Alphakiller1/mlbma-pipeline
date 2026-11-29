"""The NBA X Factor Score: what a club's scheduling spot is worth tonight.

The same measure as scripts/cfb_trip.py, fitted on the NBA's own games
(scripts/fit_trip_difficulty.py nba, outputs/trip_difficulty_nba.json):

    scored    Rest, days since the club's previous game day, capped at two:
              the back-to-back is the whole effect. The fit measured it from
              tip-offs; a back-to-back is one day either way and anything
              longer is capped, so the two agree wherever the score can tell.
    measured  Travel, Zones, Previous Opponent and Next Opponent, each shown
              with its value and marked as not in the score

Over the 2022-2026 regular seasons and 5,240 walk-forward games a club on the
second night of a back-to-back gives up 2.9 points of margin to the same club
rested, split about evenly between the points it scores and the points it
allows.

Rest is the slate's own rest_days, which nba-model rebuilds hourly. The
opponent ratings come from its committed finals, which lag; they print as not
measured until those finals reach this club's previous game. None of them is
scored, so the score never waits on them.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from cfb_trip import block, ranked  # noqa: E402

FIT = ROOT / "outputs" / "trip_difficulty_nba.json"
SCHEMA = "nba-x-factor/1"
SCOREBOARD = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates={date}"
# Fewer finals than this and the opponent ratings are a guess (the fit's floor).
MIN_RATED = 150
LOOK_AHEAD_DAYS = 6


def _load(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def upcoming_games(after: datetime, days: int = LOOK_AHEAD_DAYS) -> list[dict]:
    """{start, home, away} for the days after ``after``, from ESPN's scoreboard."""
    out = []
    for offset in range(1, days + 1):
        day = (after + timedelta(days=offset)).strftime("%Y%m%d")
        try:
            req = Request(SCOREBOARD.format(date=day), headers={"User-Agent": "ChaseAnalytics/1.0"})
            with urlopen(req, timeout=20) as resp:
                payload = json.load(resp)
        except Exception as exc:  # noqa: BLE001 - Next Opponent is measured, not scored
            print(f"  nba x factor: scoreboard {day} unavailable ({exc})")
            continue
        for event in payload.get("events") or []:
            comp = (event.get("competitions") or [{}])[0]
            sides = {c.get("homeAway"): (c.get("team") or {}).get("abbreviation")
                     for c in comp.get("competitors") or []}
            if sides.get("home") and sides.get("away") and event.get("date"):
                out.append({"start": event["date"], "home": sides["home"], "away": sides["away"]})
    return out


def build(games: list[dict], season: int, frame=None, upcoming: list[dict] | None = None) -> dict[str, dict]:
    """{club code: its X Factor block} for the slate's ``games`` ({away, home,
    kickoff_utc}). ``season`` is the year the season ends, as nba-model files
    it. ``frame`` (nba-model's finals) and ``upcoming`` are for tests.

    Returns {} when the fit or the finals are unavailable.
    """
    from fit_trip_difficulty import NBA_GAMES, _ratings, _when, nba_places
    from pipeline.cbb_public import venues

    fit = _load(FIT)
    if not fit or not games:
        return {}
    if frame is None:
        import pandas as pd
        try:
            frame = pd.read_csv(NBA_GAMES.format(season=season))
        except Exception as exc:  # noqa: BLE001 - no finals, no rest, no score
            print(f"  nba x factor: finals unavailable ({exc})")
            return {}
    finals = [{"start": _when(g.date_utc), "home": g.home, "away": g.away, "neutral": bool(g.neutral),
               "home_points": float(g.home_pts), "away_points": float(g.away_pts)}
              for g in frame.itertuples(index=False)
              if g.home_pts == g.home_pts and g.away_pts == g.away_pts]
    teams = sorted({g["home"] for g in finals} | {g["away"] for g in finals})
    rating = _ratings(finals, teams)[0] if len(finals) >= MIN_RATED else {}
    if upcoming is None:
        upcoming = upcoming_games(max(_when(g["kickoff_utc"]) for g in games))
    later = sorted(({"start": _when(g["start"]), **{k: g[k] for k in ("home", "away")}} for g in upcoming),
                   key=lambda g: g["start"])
    places = nba_places()

    out: dict[str, dict] = {}
    for g in games:
        kickoff = _when(g["kickoff_utc"])
        for side in ("home", "away"):
            team, opponent = g[side], g["away" if side == "home" else "home"]
            # Rest is the slate's own (nba-model counts off days, so the gap
            # between game days is one more). The finals file is committed on
            # nba-model's schedule, not hourly, so its last game is trusted as
            # the previous one only when it sits exactly that far back.
            off = g.get(side + "_rest_days")
            rest = float(off) + 1 if off is not None else None
            previous = max((f for f in finals if team in (f["home"], f["away"]) and f["start"] < kickoff),
                           key=lambda f: f["start"], default=None)
            if previous is not None and (rest is None or round(
                    (kickoff - previous["start"]).total_seconds() / 86400) != rest):
                previous = None
            nxt = next((f for f in later if team in (f["home"], f["away"]) and f["start"] > kickoff), None)

            def gap(other):
                if not rating or other is None:
                    return None
                them = other["away"] if other["home"] == team else other["home"]
                return round(rating.get(them, 0.0) - rating.get(opponent, 0.0), 2)

            here, home = places.get(g["home"]), places.get(team)
            values: dict = {
                "rest": rest,
                "miles": None, "tz": None, "letdown": gap(previous), "lookahead": gap(nxt),
            }
            if here and home:
                values["miles"] = round(0.0 if side == "home" else (venues.miles(home, here) or 0.0))
                day = kickoff.date().isoformat()
                a, b = venues.utc_hours(home, day), venues.utc_hours(here, day)
                values["tz"] = round(abs(a - b), 1) if (a is not None and b is not None) else None
            built = block(fit, values, side == "home", False, SCHEMA)
            if built:
                out[team] = built
    return ranked(out)


if __name__ == "__main__":  # pragma: no cover - a look at tonight
    slate = json.loads((ROOT / "data" / "public" / "nba" / "slate.json").read_text(encoding="utf-8"))
    year = int(sys.argv[1]) if len(sys.argv) > 1 else datetime.now(timezone.utc).year + 1
    built = build(slate.get("games") or [], year)
    print(str(len(built)) + " clubs")
    for name, b in sorted(built.items(), key=lambda kv: kv[1]["score"], reverse=True):
        print("  %-4s %+6.2f  rank %2d/%d   %s" % (name, b["score"], b["place"]["rank"], b["place"]["of"],
              "  ".join(f"{p['label']} {p['value']}" for p in b["inputs"])))
