"""DraftKings public betting splits: % of handle vs % of bets, per side.

Ported from nfl-model ``src/nflmodel/sources/dk_splits.py`` (same parser), with
every league the splits page books. DraftKings Network publishes, for every
game, the share of *tickets* and the share of *money* on each side of the
moneyline, spread and total. A side drawing far more of the money than of the
bets has fewer, larger wagers on it - the public proxy for sharp action.

Server-rendered HTML, paginated, one event group per league. Free, no key.
Parsed defensively: a layout change yields no rows, never a wrong number.
"""
from __future__ import annotations

import html as html_lib
import re
import urllib.request
from dataclasses import asdict, dataclass

URL = ("https://dknetwork.draftkings.com/draftkings-sportsbook-betting-splits/"
       "?tb_eg={group}&tb_edate=n7days&tb_emt=0&tb_page={page}")
GROUPS = {"nfl": 88808, "cfb": 87637, "nba": 42648, "cbb": 92483, "nhl": 42133}
USER_AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/128 Safari/537.36")
TIMEOUT = 30
MAX_PAGES = 15


@dataclass(frozen=True)
class Side:
    market: str          # moneyline | spread | total
    selection: str       # "Virginia Tech", "Virginia Tech -2.5", "Over 47.5"
    odds: int | None
    handle_pct: float    # 0-100
    bets_pct: float      # 0-100


@dataclass(frozen=True)
class GameSplits:
    away: str
    home: str
    start: str           # as printed, e.g. "10/2, 07:00PM"
    sides: tuple[Side, ...]

    def to_json(self) -> dict:
        return {"away": self.away, "home": self.home, "start": self.start,
                "sides": [asdict(s) for s in self.sides]}


_TAGS = re.compile(r"<[^>]+>")
_SPACE = re.compile(r"\s+")
_MARKETS = {"Moneyline": "moneyline", "Spread": "spread", "Total": "total"}
_TITLE = re.compile(r"^(?P<away>.+?) @ (?P<home>.+)$")


def _tokens(fragment: str) -> list[str]:
    text = re.sub(r"<script.*?</script>|<style.*?</style>", " ", fragment, flags=re.S)
    text = _TAGS.sub("|", text)
    parts = [_SPACE.sub(" ", html_lib.unescape(t)).strip() for t in text.split("|")]
    return [p for p in parts if p]


def _odds(text: str) -> int | None:
    try:
        return int(text.replace("−", "-").replace("+", ""))
    except ValueError:
        return None


def _pct(text: str) -> float | None:
    m = re.fullmatch(r"(\d{1,3})%", text)
    return float(m.group(1)) if m else None


def parse(page_html: str) -> list[GameSplits]:
    """Every game block on one splits page."""
    out: list[GameSplits] = []
    for chunk in page_html.split('class="tb-se-title')[1:]:
        tokens = _tokens('<x class="tb-se-title' + chunk)
        # Some titles are split across tags: "IND Colts @" | "WAS Commanders".
        for j in range(len(tokens) - 1):
            if tokens[j].endswith("@"):
                tokens[j] = f"{tokens[j]} {tokens[j + 1]}"
                tokens[j + 1] = ""
        tokens = [t for t in tokens if t]
        title = next((t for t in tokens if _TITLE.match(t)), None)
        if title is None:
            continue
        m = _TITLE.match(title)
        start_idx = tokens.index(title)
        start = tokens[start_idx + 1] if start_idx + 1 < len(tokens) else ""
        sides: list[Side] = []
        market = None
        i = start_idx + 1
        while i < len(tokens):
            tok = tokens[i]
            if tok in _MARKETS:
                market = _MARKETS[tok]
                i += 1
                continue
            if market and i + 3 < len(tokens):
                odds = _odds(tokens[i + 1])
                handle, bets = _pct(tokens[i + 2]), _pct(tokens[i + 3])
                if odds is not None and handle is not None and bets is not None:
                    sides.append(Side(market, tok, odds, handle, bets))
                    i += 4
                    continue
            i += 1
        if sides:
            out.append(GameSplits(m["away"].strip(), m["home"].strip(), start, tuple(sides)))
    return out


def _get(url: str) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
        return response.read().decode("utf-8", errors="replace")


def fetch(league: str, get=_get) -> list[GameSplits]:
    """Every game DraftKings lists for ``league`` over the next week."""
    games: dict[tuple[str, str], GameSplits] = {}
    for page in range(1, MAX_PAGES + 1):
        found = parse(get(URL.format(group=GROUPS[league], page=page)))
        new = [g for g in found if (g.away, g.home) not in games]
        for g in found:
            games[(g.away, g.home)] = g
        if not new:
            break
    return list(games.values())
