#!/usr/bin/env python3
"""Generate the public MLB/NFL/CFB/NBA slate and factual game-detail routes.

Each route loads only that sport's adapter. Regenerating is the source of truth
for these files — edit this script, then re-run.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STAMP = (ROOT / "design" / "DESIGN_LAYER_VERSION").read_text(encoding="utf-8").strip()
CFB_REVISION = "cfb-week-rollover"
MOBILE_REVISION = "mobile-matchups-5"
WEATHER_REVISION = "weather-tempo-20261204"
NAV = (ROOT / "dashboard" / "chase_nav.html").read_text(encoding="utf-8").strip()
CBB_CHART_LINK = ('<a class="ca-cbb-tool-link" href="/cbb/shot-charts.html"><span>Compare team shot charts</span>'
                  '<span class="ca-phone-only">Shot charts</span> →</a>')
PUBLIC_SPORTS = ("nfl", "cfb", "nba", "cbb")
PARKED_SPORTS = ("wnba",)
SPORTS = {
    "cbb": {"title":"CBB — Chase Analytics", "adapter":"cbb", "global":"ChaseSportCBB", "picks_label":"Public slate", "gems_label":None, "lede":"Every Matchup, With The Shooting, Possession Battle And Players Behind It.", "matchups_href":"/cbb/matchups.html"},
    "mlb": {
        "title": "MLB — Chase Analytics",
        "adapter": "mlb",
        "global": "ChaseSportMLB",
        "picks_label": "Public slate",
        "gems_label": None,
        "lede": "Every Game On Today’s Board, With The Arms, The Orders And The Ballpark That Decide It.",
        "matchups_href": "/mlb/matchups.html",
    },
    "nfl": {
        "title": "NFL — Chase Analytics",
        "adapter": "nfl",
        "global": "ChaseSportNFL",
        "picks_label": "Public slate",
        "gems_label": None,
        "lede": "Every Game On This Week’s Board, With The Quarterbacks, The Schemes And The Travel Behind It.",
        "matchups_href": "/nfl/matchups.html",
    },
    "wnba": {
        "title": "WNBA — Chase Analytics",
        "adapter": "wnba",
        "global": "ChaseSportWNBA",
        "picks_label": "Priced markets",
        "gems_label": None,
        "lede": "WNBA research slate.",
        "matchups_href": "/wnba/matchups.html",
    },
    "cfb": {
        "title": "CFB — Chase Analytics",
        "adapter": "cfb",
        "global": "ChaseSportCFB",
        "picks_label": "Public slate",
        "gems_label": None,
        "lede": "Every Game On This Week’s Board, With Team Analysis And Model Projections Where Available.",
        "matchups_href": "/cfb/matchups.html",
    },
    "nba": {
        "title": "NBA — Chase Analytics",
        "adapter": "nba",
        "global": "ChaseSportNBA",
        "picks_label": "Public slate",
        "gems_label": None,
        "lede": "Every Game On Tonight’s Board, With The Rotations, The Rest And The Four Factors Behind It.",
        "matchups_href": "/nba/matchups.html",
    },
}


def sport_nav() -> str:
    html = NAV
    html = re.sub(
        r'href="(?!/|http|#)([^"]+)"',
        r'href="/dashboard/\1"',
        html,
    )
    html = re.sub(
        r'src="(?!/|http)([^"]+)"',
        r'src="/dashboard/\1"',
        html,
    )
    return html


def model_nav() -> str:
    """Model Center is fully public, so its header has no account control."""
    return re.sub(
        r'\s*<button type="button" class="chase-account" id="chaseAccount".*?</button>',
        '',
        sport_nav(),
        flags=re.DOTALL,
    )


def parked_page(sport: str) -> str:
    label = sport.upper()
    if sport == "mlb":
        return '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="robots" content="noindex"><meta http-equiv="refresh" content="0;url=/"><link rel="canonical" href="https://chase-analytics.com/"><title>Chase Analytics</title></head><body><a href="/">Continue to matchup analysis</a></body></html>'
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <meta name="robots" content="noindex,nofollow">
  <title>{label} — Chase Analytics</title>
  <link rel="stylesheet" href="/dashboard/assets/fonts/chase-fonts.css?v={STAMP}">
  <link rel="stylesheet" href="/design/chase-tokens-v1.css?v={STAMP}">
  <link rel="stylesheet" href="/dashboard/styles/chase-semantic.css?v={STAMP}">
  <link rel="stylesheet" href="/dashboard/styles/chase-primitives.css?v={STAMP}">
  <link rel="stylesheet" href="/dashboard/styles/chase-components.css?v={STAMP}">
  <link rel="stylesheet" href="/dashboard/styles/chase-patterns.css?v={STAMP}">
  <link rel="stylesheet" href="/dashboard/styles/chase-shell.css?v={STAMP}&amp;rev={MOBILE_REVISION}">
  <link rel="stylesheet" href="/dashboard/chase_nav.css?v={STAMP}">
  <link rel="stylesheet" href="/dashboard/styles/chase-public.css?v={STAMP}&amp;wx={WEATHER_REVISION}">
  <link rel="icon" type="image/png" href="/dashboard/assets/chase-icon-filled.png">
</head>
<body data-mode="entry" data-sport="{sport}">
{sport_nav()}
  <main class="ca-public-page ca-shell-main">
    <header class="ca-public-page__head">
      <div class="ca-public-page__copy">
        <p class="ca-public-page__eyebrow">Chase Analytics</p>
        <h1 class="ca-public-page__title">{label} is not on the public desk</h1>
        <p class="ca-public-page__lede">Chase Analytics is posting MLB and NFL only for now. {label} remains documented for a future release.</p>
      </div>
    </header>
    <div class="ca-public-page__links"><a href="/mlb/">MLB</a><a href="/nfl/">NFL</a><a href="/">Home</a></div>
  </main>
  <footer class="ca-shell-footer">Chase Analytics</footer>
  <script src="/dashboard/design_layer_version.js?v={STAMP}"></script>
  <script src="/dashboard/chase_datastatus.js?v={STAMP}"></script>
  <script src="/dashboard/chase_nav.js?v={STAMP}&amp;rev={MOBILE_REVISION}"></script>
</body>
</html>
"""


def page(sport: str, *, kind: str = "index") -> str:
    """The slate route. Completed games are reachable only through a matchup
    breakdown, so there is no separate past-results destination to generate
    (owner decision 2026-09-10)."""
    spec = SPORTS[sport]
    matchups = kind == "matchups"
    title = sport.upper() + " Matchups — Chase Analytics" if matchups else spec["title"]
    extra_scripts = f"""
  <script src="/dashboard/chase_shell.js?v={STAMP}"></script>"""
    body_js = MATCHUPS_JS
    body_js_prefix = "" if sport == "cfb" else "  "
    mode = "slate"
    more_html = ""
    lede = spec["lede"]
    h1 = sport.upper() + " Matchups"
    postseason_assets = "&amp;postseason=20261215&amp;model=postseason-union-1" if sport == "cfb" else ""
    card_assets = f"{STAMP}&amp;rev={MOBILE_REVISION}&amp;wx={WEATHER_REVISION}" + postseason_assets
    adapter_assets = card_assets if sport in {"cfb", "cbb"} else STAMP
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{title}</title>
  <link rel="stylesheet" href="/dashboard/assets/fonts/chase-fonts.css?v={STAMP}">
  <link rel="stylesheet" href="/design/chase-tokens-v1.css?v={STAMP}">
  <link rel="stylesheet" href="/dashboard/styles/chase-semantic.css?v={STAMP}">
  <link rel="stylesheet" href="/dashboard/styles/chase-primitives.css?v={STAMP}">
  <link rel="stylesheet" href="/dashboard/styles/chase-components.css?v={STAMP}">
  <link rel="stylesheet" href="/dashboard/styles/chase-patterns.css?v={STAMP}">
  <link rel="stylesheet" href="/dashboard/styles/chase-shell.css?v={STAMP}&amp;rev={MOBILE_REVISION}">
  <link rel="stylesheet" href="/dashboard/chase_nav.css?v={STAMP}">
  <link rel="stylesheet" href="/dashboard/styles/chase-public.css?v={card_assets}">
  <link rel="icon" type="image/png" href="/dashboard/assets/chase-icon-filled.png">
</head>
<body data-mode="{mode}" data-sport="{sport}" data-ca-product="research">
{sport_nav()}
  <main class="ca-public-page ca-shell-main">
    <header class="ca-public-page__head">
      <div class="ca-public-page__copy">
        <h1 class="ca-public-page__title">{h1}</h1>
        <p class="ca-public-page__lede">{lede}</p>
      </div>
      <div class="ca-public-page__controls" data-desk-toolbar-host></div>
{more_html}
{CBB_CHART_LINK if sport == "cbb" else ""}
    </header>
    <div class="ca-public-page__content"><div id="slate" class="ca-async" data-state="loading">Loading {sport.upper()} slate…</div></div>
  </main>
  <footer class="ca-shell-footer">Chase Analytics</footer>
  <script src="/dashboard/design_layer_version.js?v={STAMP}"></script>
  <script src="/dashboard/mlbma_assets.js?v={STAMP}"></script>
  <script src="/dashboard/chase_datastatus.js?v={adapter_assets}"></script>
  <script src="/dashboard/sports/public_sport_registry.js?v={STAMP}"></script>
  <script src="/dashboard/sports/chase_public_slate.js?v={STAMP}&amp;wx={WEATHER_REVISION}{postseason_assets}"></script>
  <script src="/dashboard/player_availability_shared.js?v={STAMP}"></script>
  <script src="/dashboard/chase_icons.js?v={STAMP}"></script>
  <script src="/dashboard/matchup_card.js?v={card_assets}"></script>
  <script src="/dashboard/sports/{spec["adapter"]}.js?v={adapter_assets}"></script>
  <script src="/dashboard/chase_asyncstate.js?v={STAMP}"></script>
  <script src="/dashboard/chase_nav.js?v={STAMP}&amp;rev={MOBILE_REVISION}"></script>{extra_scripts}
  <script>
  window.CHASE_SPORT_PAGE = {spec["global"]};
  window.CHASE_SPORT_ID = {json.dumps(sport)};
  window.CHASE_SPORT_PICKS_LABEL = {json.dumps(spec["picks_label"])};
  window.CHASE_SPORT_GEMS_LABEL = {json.dumps(spec["gems_label"])};
  window.CHASE_SPORT_IS_MATCHUPS = true;
{body_js_prefix}{body_js}
  </script>
</body>
</html>
"""


HUB_JS = r"""
(function () {
  var adapter = window.CHASE_SPORT_PAGE;
  var sport = window.CHASE_SPORT_ID;
  if (window.ChaseShell) ChaseShell.mount({ sport: sport, mode: 'slate', surface: 'index', search: false });
  if (window.ChaseMatchupCard) ChaseMatchupCard.mount({ sport: sport, adapter: adapter, host: document.getElementById('slate') });
})();
"""

MATCHUPS_JS = r"""
(function () {
  var adapter = window.CHASE_SPORT_PAGE;
  var sport = window.CHASE_SPORT_ID;
  if (window.ChaseShell) ChaseShell.mount({ sport: sport, mode: 'slate', surface: 'matchups', search: false });
  if (window.ChaseMatchupCard) ChaseMatchupCard.mount({ sport: sport, adapter: adapter, host: document.getElementById('slate') });
})();
"""



def matchup_page(sport: str) -> str:
    spec = SPORTS[sport]
    detail_revision = {"nba": "nba-live-availability", "cfb": CFB_REVISION,
                       "nfl": "nfl-live-availability", "cbb": "cbb-tempo-ranks-20261204"}.get(sport, "active-desk-audit")
    postseason_assets = "&amp;postseason=20261215&amp;model=postseason-union-1" if sport == "cfb" else ""
    detail_assets = f"{STAMP}&amp;rev={detail_revision}&amp;mobile={MOBILE_REVISION}&amp;wx={WEATHER_REVISION}" + postseason_assets
    detail_css = detail_js = detail_assets
    if sport == "cbb":
        detail_css = detail_assets.replace(detail_revision, "cbb-tempo-cleanup-20261214")
        detail_js = detail_assets.replace(detail_revision, "cbb-quadrant-records-20261214")
    card_assets = f"{STAMP}&amp;rev={MOBILE_REVISION}&amp;wx={WEATHER_REVISION}" if sport in PUBLIC_SPORTS else f"{STAMP}&amp;wx={WEATHER_REVISION}"
    card_assets += postseason_assets
    adapter_assets = detail_assets if sport in {"nba", "cbb", "cfb"} else STAMP
    availability_assets = detail_assets if sport in {"nfl", "nba", "cbb", "cfb"} else STAMP
    cbb_runtime = f'  <script src="/dashboard/cbb_charts.js?v={STAMP}&amp;rev={MOBILE_REVISION}"></script>' if sport == "cbb" else ""
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{sport.upper()} Matchup Analysis — Chase Analytics</title>
  <link rel="stylesheet" href="/dashboard/assets/fonts/chase-fonts.css?v={STAMP}">
  <link rel="stylesheet" href="/design/chase-tokens-v1.css?v={STAMP}">
  <link rel="stylesheet" href="/dashboard/styles/chase-semantic.css?v={STAMP}">
  <link rel="stylesheet" href="/dashboard/styles/chase-primitives.css?v={STAMP}">
  <link rel="stylesheet" href="/dashboard/styles/chase-components.css?v={STAMP}">
  <link rel="stylesheet" href="/dashboard/styles/chase-patterns.css?v={STAMP}">
  <link rel="stylesheet" href="/dashboard/styles/chase-shell.css?v={STAMP}&amp;rev={MOBILE_REVISION}">
  <link rel="stylesheet" href="/dashboard/chase_nav.css?v={STAMP}">
  <link rel="stylesheet" href="/dashboard/styles/chase-public.css?v={detail_css}">
  <link rel="icon" type="image/png" href="/dashboard/assets/chase-icon-filled.png">
</head>
<body data-mode="evidence" data-sport="{sport}" data-ca-product="research">
{sport_nav()}
  <main id="matchupDetail" class="ca-detail-page ca-shell-main" data-state="loading">
    <div class="ca-loading-state" role="status">Loading matchup analysis…</div>
  </main>
  <footer class="ca-shell-footer">Chase Analytics</footer>
  <script src="/dashboard/design_layer_version.js?v={STAMP}"></script>
  <script src="/dashboard/mlbma_assets.js?v={STAMP}"></script>
  <script src="/dashboard/chase_datastatus.js?v={card_assets}"></script>
  <script src="/dashboard/sports/public_sport_registry.js?v={STAMP}"></script>
  <script src="/dashboard/sports/chase_public_slate.js?v={STAMP}&amp;wx={WEATHER_REVISION}{postseason_assets}"></script>
  <script src="/dashboard/sports/{spec['adapter']}.js?v={adapter_assets}"></script>
  <script src="/dashboard/player_availability_shared.js?v={availability_assets}"></script>
  <script src="/dashboard/chase_icons.js?v={STAMP}"></script>
  <script src="/dashboard/matchup_card.js?v={card_assets}"></script>
  <script src="/dashboard/chase_nav.js?v={STAMP}&amp;rev={MOBILE_REVISION}"></script>
  <script src="/dashboard/chase_shell.js?v={STAMP}"></script>
{cbb_runtime}
  <script src="/dashboard/public_game_detail.js?v={detail_js}"></script>
  <script>
    window.CHASE_SPORT_PAGE = {spec['global']};
    if (window.ChaseShell) ChaseShell.mount({{ sport: {json.dumps(sport)}, mode: 'evidence', surface: 'matchup', search: false, context: false }});
    if (window.ChasePublicGameDetail) ChasePublicGameDetail.mount({{
      sport: {json.dumps(sport)}, adapter: window.CHASE_SPORT_PAGE, host: document.getElementById('matchupDetail')
    }});
  </script>
</body>
</html>
"""


def shot_charts_page() -> str:
    html = page("cbb")
    html = html.replace("CBB — Chase Analytics", "CBB Shot Charts — Chase Analytics").replace(">CBB Matchups</h1>", ">CBB Shot Charts</h1>")
    html = html.replace(SPORTS["cbb"]["lede"], "Shooting By Zone, With Exact Makes, Attempts And The Same-Season D-I Baseline.")
    html = re.sub(r'<div class="ca-public-page__controls" data-desk-toolbar-host></div>', '', html)
    html = html.replace(CBB_CHART_LINK, '<a class="ca-cbb-tool-link" href="/cbb/">← Back to matchup analysis</a>')
    html = html.replace('<div id="slate" class="ca-async" data-state="loading">Loading CBB slate…</div>', '<div class="ca-cbb-controls" id="cbbChartControls"></div><p class="ca-cbb-note" id="cbbChartStatus" role="status">Loading team evidence…</p><div class="ca-slate-grid" id="cbbShotMatrix" aria-busy="true"></div>')
    start = html.index('  <script>\n  window.CHASE_SPORT_PAGE')
    end = html.index('  </script>', start) + len('  </script>')
    return html[:start] + f'<script src="/dashboard/cbb_charts.js?v={STAMP}&amp;rev={MOBILE_REVISION}"></script><script src="/dashboard/cbb_shot_charts.js?v={STAMP}"></script>' + html[end:]


def models_page() -> str:
    model_assets = f"{STAMP}&amp;rev={MOBILE_REVISION}&amp;postseason=20261215"
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Model Center — Chase Analytics</title>
  <link rel="stylesheet" href="/dashboard/assets/fonts/chase-fonts.css?v={STAMP}">
  <link rel="stylesheet" href="/design/chase-tokens-v1.css?v={STAMP}">
  <link rel="stylesheet" href="/dashboard/styles/chase-semantic.css?v={STAMP}">
  <link rel="stylesheet" href="/dashboard/styles/chase-primitives.css?v={STAMP}">
  <link rel="stylesheet" href="/dashboard/styles/chase-components.css?v={STAMP}">
  <link rel="stylesheet" href="/dashboard/styles/chase-patterns.css?v={STAMP}">
  <link rel="stylesheet" href="/dashboard/styles/chase-shell.css?v={STAMP}&amp;rev={MOBILE_REVISION}">
  <link rel="stylesheet" href="/dashboard/mlbma_design_system.css?v={STAMP}">
  <link rel="stylesheet" href="/dashboard/chase_nav.css?v={STAMP}">
  <link rel="stylesheet" href="/dashboard/styles/chase-model-center.css?v={model_assets}">
  <link rel="icon" type="image/png" href="/dashboard/assets/chase-icon-filled.png">
</head>
<body data-mode="evidence" data-ca-product="research">
{model_nav()}
  <main class="ca-public-page ca-shell-main mc-page">
    <header class="ca-public-page__head">
      <div class="ca-public-page__copy">
        <h1 class="ca-public-page__title">Model Center</h1>
        <p class="ca-public-page__lede">Matchup scores, market comparisons, and player prop projections.</p>
      </div>
    </header>
    <div id="mcBoard"></div>
    <p class="sr-only" id="mcContext">Loading the latest published model board.</p>
  </main>
  <footer class="ca-shell-footer">Chase Analytics</footer>
  <script src="/dashboard/design_layer_version.js?v={STAMP}"></script>
  <!-- The board's team chips need the asset registry for crests; without it
       MLBMAAssets is undefined and every chip fell back to bare text. -->
  <script src="/dashboard/mlbma_assets.js?v={STAMP}"></script>
  <script src="/dashboard/chase_datastatus.js?v={STAMP}"></script>
  <script src="/dashboard/chase_nav.js?v={STAMP}&amp;rev={MOBILE_REVISION}"></script>
  <script src="/dashboard/sports/chase_board.js?v={STAMP}&amp;postseason=20261215"></script>
  <script src="/dashboard/player_availability_shared.js?v={STAMP}"></script>
  <script src="/dashboard/model_center.js?v={model_assets}"></script>
</body>
</html>
"""


def main() -> int:
    def nfl_assets(markup: str, sport: str) -> str:
        if sport == "nfl":
            markup = re.sub(rf'(player_availability_shared\.js\?v={STAMP})(?:&amp;rev=[^"\']+)?',
                            rf'\1&amp;rev=nfl-player-20261122', markup)
        return markup

    for sport in SPORTS:
        dest = ROOT / sport
        dest.mkdir(parents=True, exist_ok=True)
        if sport not in PUBLIC_SPORTS:
            parked = parked_page(sport)
            (dest / "index.html").write_text(parked, encoding="utf-8")
            (dest / "matchups.html").write_text(parked, encoding="utf-8")
            if sport == "mlb": (dest / "matchup.html").write_text(parked, encoding="utf-8")
            print("wrote", sport, "parked (not on public desk)")
            continue
        (dest / "index.html").write_text(nfl_assets(page(sport, kind="index"), sport), encoding="utf-8")
        (dest / "matchups.html").write_text(nfl_assets(page(sport, kind="matchups"), sport), encoding="utf-8")
        (dest / "matchup.html").write_text(nfl_assets(matchup_page(sport), sport), encoding="utf-8")
        print("wrote", sport, "index/matchups/matchup")
    (ROOT / "cbb" / "shot-charts.html").write_text(shot_charts_page(), encoding="utf-8")
    (ROOT / "models").mkdir(parents=True, exist_ok=True)
    models = models_page()
    (ROOT / "models" / "index.html").write_text(models, encoding="utf-8")
    mc = ROOT / "model-center"
    mc.mkdir(parents=True, exist_ok=True)
    (mc / "index.html").write_text(models.replace(
        "<title>Model Center — Chase Analytics</title>",
        "<title>Model Center — Chase Analytics</title>",
        1,
    ), encoding="utf-8")
    print("wrote models/index.html")
    print("wrote model-center/index.html")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
