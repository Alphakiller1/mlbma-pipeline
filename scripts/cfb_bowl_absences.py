"""Bowl opt-outs on the matchup desk, read from the CFB model's board.

A draft opt-out is in neither injury report and never enters the transfer
portal, so on 2026-12-29 the desk had Drew Mestemaker starting a bowl he had
opted out of on Dec 12. cfb-model reads the bowl tracker and files each
absence on its board (cfbmodel/sources/bowl_absences.py). The desk takes the
same rows from there, so the two cannot name different starters.

A board that cannot be read, or that has dropped a game at kickoff, does not
put anyone back: the last published absences for that same game are kept.
"""
from __future__ import annotations

import json
from pathlib import Path

try:  # beside the slate publisher (scripts/ on the path) or imported as scripts.*
    import cfb_depth
    from cfb_injuries import _key
except ImportError:  # pragma: no cover - package import in tests
    from scripts import cfb_depth
    from scripts.cfb_injuries import _key

SOURCE = "Bowl Absences"
REPORT = "Bowl absences"  # cfb-model's name for the report


def _game(school: str, kickoff) -> tuple[str, str]:
    """One school's one game. Both feeds carry the kickoff in UTC."""
    return cfb_depth._norm(school), str(kickoff or "")[:10]


def load(board_games: list[dict], published: Path) -> dict[tuple[str, str], list[dict]]:
    """{(normalized school, kickoff day): [entry, ...]}."""
    out: dict[tuple[str, str], list[dict]] = {}
    try:
        previous = json.loads(published.read_text(encoding="utf-8")).get("games") or []
    except (OSError, ValueError):
        previous = []
    for game in previous:
        for side in ("away", "home"):
            held = [e for e in (game.get(side + "_injuries") or {}).get("players") or []
                    if e.get("source") == SOURCE]
            if held and game.get(side + "_name"):
                out[_game(game[side + "_name"], game.get("kickoff_utc"))] = [
                    {k: v for k, v in e.items() if k in ("player", "position", "status", "injury", "source")}
                    for e in held]
    for game in board_games:
        for side in ("away", "home"):
            school = (game.get(side) or {}).get("school")
            if not school:
                continue
            report = ((game.get("availability") or {}).get(side) or {}).get("report") or {}
            key = _game(school, game.get("kickoff"))
            if report.get("conference") != REPORT:
                # Read, and nobody is listed now: that replaces an older list.
                out.pop(key, None)
                continue
            # A first-half suspension still plays; the desk has no word for it.
            out[key] = [{"player": d["player"], "position": d.get("position"), "status": "Out",
                         "injury": d.get("reason") or None, "source": SOURCE}
                        for d in report.get("designations") or [] if d.get("status") == "out"]
    return {key: rows for key, rows in out.items() if rows}


def merge_into(players: list[dict], absences: dict, school: str, kickoff) -> list[dict]:
    """The report with this game's absences in it. A stated absence replaces a
    softer designation (or an older one) for the same player."""
    out = absences.get(_game(school, kickoff)) or []
    names = {_key(e["player"]) for e in out}
    return [dict(e) for e in out] + [e for e in players if _key(e.get("player")) not in names]
