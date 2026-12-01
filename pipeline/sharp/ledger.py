"""Collect and grade sharp-money snapshots across sports.

Why a ledger: in 18,175 CBB games (cbb-model walk-forward record, 2024-2027)
the side a DraftKings line moves toward covered the OPENER 53-69% by size of
move but the moved CLOSE only 46-50%. The value of sharp money is the number
before it moves, so the question worth answering is which money-vs-tickets
spots, at what time before the start, are followed by a move and a cover -
and no history of the splits exists to answer it. This builds that history.

collect  every run: for each sport, every game not yet started in the next two
         ET days, both sides of the spread and total - DraftKings % handle,
         % bets and price (dk_splits), the DraftKings opening and current line
         (ESPN scoreboard odds) and minutes to the start. Appended, never
         rewritten: snapshots/<sport>/<ET date>.jsonl.
grade    once a day's games are final: each snapshot's result at its own line
         and price, and its closing-line value against the last line logged
         before the start. graded/<sport>/<ET date>.jsonl, rebuilt each time.

Lines are kept from the side's point of view: a spread side's own handicap
(home -3.5 / away +3.5), a total's number for both sides.
"""
from __future__ import annotations

import json
import re
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from . import dk_splits

ET = ZoneInfo("America/New_York")
ESPN = "https://site.api.espn.com/apis/site/v2/sports/{path}"
SPORTS = {
    "nfl": "football/nfl/scoreboard",
    "cfb": "football/college-football/scoreboard?groups=80&limit=300",
    "nba": "basketball/nba/scoreboard",
    "cbb": "basketball/mens-college-basketball/scoreboard?groups=50&limit=400",
    "nhl": "hockey/nhl/scoreboard",
}
HORIZON_DAYS = 2


def _json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 ChaseAnalytics/1.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def scoreboard(sport: str, day: date, get=_json) -> list[dict]:
    path = SPORTS[sport]
    url = ESPN.format(path=path) + ("&" if "?" in path else "?") + f"dates={day:%Y%m%d}"
    return get(url).get("events") or []


def _num(text) -> float | None:
    m = re.search(r"[-+]?\d+(\.\d+)?", str(text or ""))
    return float(m.group(0)) if m else None


def _words(*names) -> set[str]:
    out: set[str] = set()
    for n in names:
        out |= {w for w in re.findall(r"[a-z0-9&']+", (n or "").lower()) if len(w) > 2 or w.isdigit()}
    return out


def _team_words(team: dict) -> set[str]:
    return _words(team.get("displayName"), team.get("shortDisplayName"), team.get("name"),
                  team.get("abbreviation"), team.get("location"))


def event_view(ev: dict) -> dict | None:
    """The fields the ledger keeps from one ESPN event, or None without odds."""
    comp = (ev.get("competitions") or [{}])[0]
    teams = {c.get("homeAway"): c for c in comp.get("competitors") or []}
    if "home" not in teams or "away" not in teams:
        return None
    odds = (comp.get("odds") or [{}])[0]
    ps, tot = odds.get("pointSpread") or {}, odds.get("total") or {}

    def line(block, side, phase):
        return _num(((block.get(side) or {}).get(phase) or {}).get("line"))

    return {
        "event_id": str(ev.get("id")), "start": comp.get("date") or ev.get("date"),
        "state": ((comp.get("status") or {}).get("type") or {}).get("state"),
        "home": teams["home"]["team"], "away": teams["away"]["team"],
        "home_score": _num(teams["home"].get("score")), "away_score": _num(teams["away"].get("score")),
        "lines": {
            ("spread", "home"): (line(ps, "home", "open"), line(ps, "home", "close")),
            ("spread", "away"): (line(ps, "away", "open"), line(ps, "away", "close")),
            ("total", "over"): (line(tot, "over", "open"), line(tot, "over", "close")),
            ("total", "under"): (line(tot, "under", "open"), line(tot, "under", "close")),
        },
    }


def match(game: dk_splits.GameSplits, events: list[dict]) -> dict | None:
    """The ESPN event both of whose teams share words with the DraftKings title."""
    best, score = None, 0
    for e in events:
        h, a = _words(game.home) & _team_words(e["home"]), _words(game.away) & _team_words(e["away"])
        if h and a and len(h) + len(a) > score:
            best, score = e, len(h) + len(a)
    return best


def _side_of(market: str, selection: str, event: dict) -> str | None:
    if market == "total":
        low = selection.lower()
        return "over" if low.startswith("over") else "under" if low.startswith("under") else None
    team = _words(re.sub(r"\s*[+-]?\d+(\.\d+)?$", "", selection))
    home, away = team & _team_words(event["home"]), team & _team_words(event["away"])
    if bool(home) == bool(away):
        return None
    return "home" if home else "away"


def snapshot_rows(sport: str, game: dk_splits.GameSplits, event: dict, now: datetime) -> list[dict]:
    start = datetime.fromisoformat(event["start"].replace("Z", "+00:00"))
    minutes = round((start - now).total_seconds() / 60)
    rows = []
    for s in game.sides:
        if s.market not in ("spread", "total"):
            continue
        side = _side_of(s.market, s.selection, event)
        if side is None:
            continue
        opened, current = event["lines"][(s.market, side)]
        if current is None:
            continue
        rows.append({
            "ts": now.isoformat(timespec="seconds"), "sport": sport, "event_id": event["event_id"],
            "start": start.isoformat(), "day": start.astimezone(ET).date().isoformat(),
            "home": event["home"].get("displayName"), "away": event["away"].get("displayName"),
            "market": s.market, "side": side, "selection": s.selection, "odds": s.odds,
            "handle": s.handle_pct, "bets": s.bets_pct, "open": opened, "line": current, "minutes": minutes,
        })
    return rows


def collect(root: Path, sports=tuple(SPORTS), now: datetime | None = None,
            fetch_splits=dk_splits.fetch, fetch_board=scoreboard) -> dict:
    """Append one snapshot of every not-yet-started game's splits and lines."""
    now = now or datetime.now(timezone.utc)
    today = now.astimezone(ET).date()
    summary = {}
    for sport in sports:
        try:
            events = [e for d in range(HORIZON_DAYS) for e in map(event_view, fetch_board(sport, today + timedelta(days=d)))
                      if e and e["state"] == "pre"]
            games = fetch_splits(sport) if events else []
        except Exception as exc:  # noqa: BLE001 - one source down must not stop the others
            summary[sport] = f"unavailable: {type(exc).__name__}: {exc}"[:200]
            continue
        rows = []
        for g in games:
            e = match(g, events)
            if e:
                rows.extend(snapshot_rows(sport, g, e, now))
        for day in sorted({r["day"] for r in rows}):
            path = root / "snapshots" / sport / f"{day}.jsonl"
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as fh:
                for r in rows:
                    if r["day"] == day:
                        fh.write(json.dumps(r) + "\n")
        summary[sport] = f"{len(events)} upcoming, {len({r['event_id'] for r in rows})} with splits, {len(rows)} sides"
    return summary


def _toward(market: str, side: str, before: float, after: float) -> float:
    """Points the market moved toward ``side`` from ``before`` to ``after``.

    A spread side's own handicap shrinks as the market moves toward it
    (-3 -> -4.5 is 1.5 toward); an over's number rises, an under's falls."""
    if market == "spread":
        return before - after
    return (after - before) if side == "over" else (before - after)


def _profit(odds: int | None, result: int) -> float:
    if result == 0:
        return 0.0
    if result < 0:
        return -1.0
    o = odds if odds else -110
    return o / 100 if o > 0 else 100 / -o


def grade_rows(rows: list[dict], finals: dict[str, dict]) -> list[dict]:
    """Every snapshot of a final game, with result, profit and closing-line value."""
    close: dict[tuple, tuple[str, float]] = {}
    for r in rows:
        if r["ts"] < r["start"]:
            key = (r["event_id"], r["market"], r["side"])
            if key not in close or r["ts"] > close[key][0]:
                close[key] = (r["ts"], r["line"])
    out = []
    for r in rows:
        f = finals.get(r["event_id"])
        if not f or f["home_score"] is None or f["away_score"] is None:
            continue
        if r["market"] == "spread":
            own = f["home_score"] - f["away_score"] if r["side"] == "home" else f["away_score"] - f["home_score"]
            diff = own + r["line"]
        else:
            total = f["home_score"] + f["away_score"]
            diff = (total - r["line"]) if r["side"] == "over" else (r["line"] - total)
        result = (diff > 0) - (diff < 0)
        closing = close.get((r["event_id"], r["market"], r["side"]))
        out.append({**r, "result": result, "profit": round(_profit(r["odds"], result), 4),
                    "close": closing[1] if closing else None,
                    "clv": round(_toward(r["market"], r["side"], r["line"], closing[1]), 2) if closing else None,
                    "moved_before": round(_toward(r["market"], r["side"], r["open"], r["line"]), 2)
                    if r["open"] is not None else None})
    return out


def grade(root: Path, now: datetime | None = None, fetch_board=scoreboard) -> dict:
    """Grade every logged day whose games have all finished."""
    now = now or datetime.now(timezone.utc)
    today = now.astimezone(ET).date()
    summary = {}
    for path in sorted((root / "snapshots").glob("*/*.jsonl")):
        sport, day = path.parent.name, date.fromisoformat(path.stem)
        if day >= today:
            continue
        out = root / "graded" / sport / path.name
        if out.exists() and out.stat().st_mtime >= path.stat().st_mtime:
            continue
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        try:
            events = [e for e in map(event_view, fetch_board(sport, day)) if e]
        except Exception as exc:  # noqa: BLE001
            summary[f"{sport} {day}"] = f"unavailable: {exc}"[:160]
            continue
        finals = {e["event_id"]: e for e in events if e["state"] == "post"}
        graded = grade_rows(rows, finals)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text("".join(json.dumps(g) + "\n" for g in graded), encoding="utf-8")
        summary[f"{sport} {day}"] = f"{len(graded)} of {len(rows)} snapshots graded"
    return summary
