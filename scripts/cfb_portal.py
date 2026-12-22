"""Who has left each school for the transfer portal.

Bowl season is the one stretch where the desk's two injury reports go quiet
and are not wrong to: Covers and RotoWire carry injuries, and the biggest
reason a player misses a bowl is not an injury. On 2026-12-22 the whole
47-game bowl slate carried 61 listed players across 94 team-sides - 0.65 a
team - and exactly one of them was a departure, while CFBD had 351 portal
entries at those same schools.

CFBD's /player/portal files the window that opens during a season under the
following year, so the 2026 bowls' departures are year=2027. Each entry names
the school left, the position and the date, which makes a departure before
kickoff a fact rather than an inference.

A departure is not an injury and is not published as one: it carries its own
designation, and the desk prints the date he left. What it does not cover is a
player sitting the game out to prepare for the NFL draft - he never enters the
portal, and no free structured feed lists him.
"""
from __future__ import annotations

from datetime import datetime, timezone

try:  # beside the slate publisher (scripts/ on the path) or imported as scripts.*
    import cfb_depth
except ImportError:  # pragma: no cover - package import in tests
    from scripts import cfb_depth

DESIGNATION = "Transfer Portal"
SOURCE = "CFBD transfer portal"


def _name(row: dict) -> str:
    """A first and last name, or nothing.

    The desk keys a player by initial and surname, against the box score and
    against the injury report. One token cannot be keyed either way, so a row
    missing a part is left out rather than printed as a name nobody can match.
    """
    first, last = str(row.get("firstName") or "").strip(), str(row.get("lastName") or "").strip()
    return f"{first} {last}" if first and last else ""


def _entered(value) -> datetime | None:
    if not value:
        return None
    try:
        moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def departures(season: int) -> dict[str, list[dict]]:
    """{normalized school: [departure, ...], newest first}.

    An empty map when CFBD cannot be read: the desk says the report is not
    published rather than implying nobody left.
    """
    rows = cfb_depth.cfbd("/player/portal", year=season + 1)
    if not isinstance(rows, list):
        return {}
    out: dict[str, list[dict]] = {}
    for row in rows:
        origin, player = row.get("origin"), _name(row)
        if not origin or not player:
            continue
        out.setdefault(cfb_depth._norm(origin), []).append({
            "player": player,
            "position": row.get("position"),
            # The desk's own vocabulary: he does not play, and the reason is
            # not an injury.
            "status": "Out",
            "injury": DESIGNATION,
            "departed": True,
            "entered": str(row.get("transferDate") or "")[:10] or None,
            # The desk's Updated column renders an ISO date, and when he left
            # is the only date a departure has. Without it the row reads
            # "Date not listed" beside a date we hold.
            "updated": str(row.get("transferDate") or "")[:10] or None,
            "destination": row.get("destination") or None,
            "source": SOURCE,
        })
    for school in out:
        out[school].sort(key=lambda d: d.get("entered") or "", reverse=True)
    return out


def before(entries: list[dict] | None, kickoff: datetime | None) -> list[dict]:
    """Only the departures that had happened by kickoff: a player who left
    after a game was played did not miss it."""
    if not entries:
        return []
    if kickoff is None:
        return list(entries)
    kept = []
    for entry in entries:
        moment = _entered(entry.get("entered"))
        if moment is None or moment.date() <= kickoff.date():
            kept.append(entry)
    return kept


def merge_into(reports: dict[str, list[dict]], left: dict[str, list[dict]]) -> int:
    """Add each school's departures to its injury report, in place.

    A player the injury reports already name keeps their row - RotoWire
    sometimes files a departure itself, and two rows for one player would
    double him. Returns how many were added.
    """
    added = 0
    for school, entries in left.items():
        held = reports.setdefault(school, [])
        seen = {_key(e.get("player")) for e in held}
        for entry in entries:
            if _key(entry["player"]) in seen:
                continue
            held.append(dict(entry))
            seen.add(_key(entry["player"]))
            added += 1
    return added


def _key(name: str | None) -> str:
    try:
        from cfb_injuries import _key as injury_key
    except ImportError:  # pragma: no cover
        from scripts.cfb_injuries import _key as injury_key
    return injury_key(name or "")
