from __future__ import annotations

import json
import subprocess
import re
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


MAIN_RE = re.compile(r"<main[^>]*>(.*?)</main>", re.S | re.I)
SCRIPT_RE = re.compile(r"<script.*?</script>", re.S | re.I)


def visible_main(html: str) -> str:
    """The page's <main> region with scripts stripped - what a reader sees."""
    m = MAIN_RE.search(html)
    return SCRIPT_RE.sub("", m.group(1)) if m else ""


class SportRouteBuilderTests(unittest.TestCase):
    _GENERATED = tuple(
        ROOT / sport / name
        for sport in ("mlb", "nfl", "wnba", "cfb", "nba", "cbb")
        for name in (("index.html", "matchups.html", "matchup.html") if sport != "wnba" else ("index.html", "matchups.html"))
    )

    @classmethod
    def setUpClass(cls):
        cls._snapshots = {
            path: path.read_bytes() if path.is_file() else None for path in cls._GENERATED
        }
        subprocess.check_call(["python3", str(ROOT / "scripts" / "build_sport_routes.py")], cwd=ROOT)

    @classmethod
    def tearDownClass(cls):
        for path, original in cls._snapshots.items():
            if original is not None:
                path.write_bytes(original)

    def test_public_sport_indexes_and_matchups(self):
        for sport in ("cbb", "nfl", "cfb", "nba"):
            path = ROOT / sport / "index.html"
            self.assertTrue(path.is_file(), path)
            text = path.read_text(encoding="utf-8")
            self.assertIn("hamburgerBtn", text)
            self.assertIn(f"sports/{sport}.js", text)
            self.assertNotIn("http-equiv=\"refresh\"", text)
            others = {"mlb", "nfl", "wnba", "cfb"} - {sport}
            for o in others:
                self.assertNotIn(f"sports/{o}.js", text)
            self.assertIn('class="ca-public-page__lede"', text)
            # The eyebrow was removed 2026-09-10: the nav wordmark, the active
            # sport tab and the H1 already said "Chase Analytics" and the sport,
            # so it was the fourth mention of both on one screen. The controls
            # host that replaced it is what the toolbar mounts into.
            self.assertNotIn(f">Chase Analytics · {sport.upper()}</p>", text)
            self.assertIn("data-desk-toolbar-host", text)
            self.assertIn(f">{sport.upper()} Matchups</h1>", text)
            self.assertIn("sports/chase_public_slate.js", text)
            self.assertIn("matchup_card.js", text)
            self.assertIn("styles/chase-public.css", text)
            self.assertNotIn("mlbma_design_system.css", text)
            self.assertNotIn("responsive.css", text)
            self.assertNotIn("sports/chase_board.js", text)

    def test_wnba_is_parked_off_the_public_desk(self):
        nav = (ROOT / "dashboard" / "chase_nav.html").read_text(encoding="utf-8")
        home = (ROOT / "index.html").read_text(encoding="utf-8")
        select = (ROOT / "dashboard" / "chase_sport_select.js").read_text(encoding="utf-8")
        # WNBA remains unavailable; CFB is now a live public desk.
        self.assertNotIn("/wnba/", nav)
        self.assertIn('data-nav="cfb"', nav)
        self.assertIn("CFB", home)
        self.assertNotIn("WNBA", home)
        self.assertNotIn("id: 'wnba'", select)
        self.assertNotIn("id: 'cfb'", select)
        text = (ROOT / "wnba" / "index.html").read_text(encoding="utf-8")
        self.assertIn("noindex", text)
        self.assertIn("not on the public desk", text)
        self.assertNotIn("sports/wnba.js", text)
        self.assertNotIn("ChaseSportSelect", text)

    def test_every_sport_has_matchups(self):
        for sport in ("cbb", "nfl", "cfb", "nba"):
            matchups = (ROOT / sport / "matchups.html").read_text(encoding="utf-8")
            self.assertIn("ChaseShell", matchups)
            self.assertIn("sport: sport", matchups)
            self.assertNotIn("sport: 'nfl'", matchups)

    def test_cfb_generation_preserves_public_card_detail(self):
        slate = (ROOT / "cfb" / "index.html").read_text(encoding="utf-8")
        detail = (ROOT / "cfb" / "matchup.html").read_text(encoding="utf-8")
        self.assertIn('window.CHASE_SPORT_PICKS_LABEL = "Public slate"', slate)
        self.assertIn("Every Game On This Week’s Board", slate)
        self.assertIn('data-nav="cfb"', slate)
        self.assertIn("ChasePublicGameDetail.mount", detail)
        self.assertIn("public_game_detail.js", detail)
        self.assertNotIn("ChaseMatchupCard.cardHtml('cfb', game)", detail)
        js = (ROOT / "dashboard" / "public_game_detail.js").read_text(encoding="utf-8")
        self.assertIn("function cfbSections", js)
        # The CFB desk reads in the NFL desk's design layer (2026-09-29).
        self.assertIn("var CFB_TABS", js)
        # Owner 2026-10-03: every unit comparison is one matchup ledger (stat,
        # offense + rank, centre rank bars, defense + rank), the two directions
        # side by side with the same rows, and each stat appears once.
        self.assertIn("function cfbLedgerPanel", js)
        self.assertIn("function cfbLedgerRow", js)
        self.assertIn("function cfbHeadToHead", js)
        self.assertIn("ca-cfb-ledger-table", js)
        self.assertIn("function cfbSpecialBody", js)
        self.assertIn("function cfbDvoaBody", js)
        self.assertIn("['units', 'Units', ['cfb-power', 'cfb-strength', 'cfb-dvoa', 'cfb-efficiency', 'cfb-predictability']]", js)
        self.assertIn("['passing', 'Passing', ['cfb-passing', 'cfb-pass-map', 'cfb-quarterbacks', 'cfb-receivers']]", js)
        self.assertIn("['defense', 'Defense', ['cfb-defenders']]", js)
        self.assertIn("['rushing', 'Rushing', ['cfb-rushing', 'cfb-run-direction', 'cfb-rushers']]", js)
        # 2026-11-18: the official scorer's charting (scripts/cfb_charting.py).
        self.assertIn("['situational', 'Situational', ['cfb-situational', 'cfb-pace', 'cfb-formation']]", js)
        self.assertIn("function cfbQbLooks", js)
        for fn in ("cfbQbPanel", "cfbRushersPanel", "cfbGameLogPanel"):
            self.assertIn("function " + fn, js)
        for gone in ("function cfbUnitPanel", "function cfbCoverageBody", "function cfbSchemeStatsPanel",
                     "function cfbRunGamePanel", "function cfbSchemeBody", "'cfb-trenches'",
                     "'cfb-coverage'", "'cfb-units'", "CFB_UNIT_COLUMNS"):
            self.assertNotIn(gone, js)
        ledger = js[js.index("var CFB_LEDGER = {"):js.index("var CFB_LEDGER_UNITS")]
        import re
        specs = re.findall(r"\['(form|scheme|run|model|chart)', '([a-z_A-Z]+)', '([^']+)'\]", ledger)
        self.assertGreater(len(specs), 40)
        self.assertEqual(len(specs), len({(f, k) for f, k, _ in specs}), "a stat repeats on the desk")
        for label in ("Yds/Comp", "TD%", "INT%", "Sack%", "Pts/Play", "Line Yds/Rush", "Havoc%"):
            self.assertIn("'" + label + "'", ledger)
        # 2026-10-01: schedule strength under Games, the injury report tab.
        # 2026-11-28: the X Factor Score joins them - a section in no tab is
        # reachable only by deep link, which is how it shipped invisible.
        self.assertIn("['games', 'Games', ['cfb-game-log', 'cfb-regression', 'cfb-schedule', 'cfb-x-factor']]", js)
        self.assertIn("['availability', 'Injuries', ['cfb-availability']]", js)
        self.assertIn("function cfbScheduleBody", js)
        self.assertIn("function cfbInjuryPanel", js)
        self.assertIn("'SP+ Ratings', 'Opponent-Adjusted Efficiency By Unit'", js)
        self.assertIn("game.away_adjusted_efficiency", js)
        self.assertIn("host.__deskTabs = deskTabsFor(sport)", js)
        self.assertIn("return sport === 'cbb' ? CBB_TABS : (sport === 'cfb' ? CFB_TABS : (sport === 'nba' ? NBA_TABS : NFL_TABS));", js)
        self.assertIn("Matchup Analysis", js)
        self.assertNotIn("function nflScriptLens", js)
        # Evidence, never verdicts: CFB no longer ranks the widest gaps for the reader.
        self.assertNotIn("Largest unit gaps", js)
        self.assertNotIn("Largest Percentile Gaps", js)
        self.assertNotIn("function cfbEdges", js)
        self.assertIn("Number(form.season) !== season", js)
        # No research-path menu, dynamics cards, verdict tallies or gap ordering.
        for gone in ("function cfbDecisionPaths", "function cfbScriptLens", "function cfbClashTally",
                     "grades ahead of", "return absB - absA", "How The Matchup Can Change Possessions"):
            self.assertNotIn(gone, js)
        # Section explanations are gone site-wide (owner direction 2026-09-26):
        # no reading key, metric guide, card impact copy or verdict lines.
        for gone in ("function cfbReadingKey", "function cfbMetricGuide", "How To Read The CFB Metrics",
                     "season-to-date results only", "esc(lens.impact)", "esc(verdict)"):
            self.assertNotIn(gone, js)
        self.assertIn("side + '_logo'", js)
        self.assertIn("ca-arsenal-table", js)
        self.assertIn("usageSquares", js)
        adapter = (ROOT / "dashboard" / "sports" / "cfb.js").read_text(encoding="utf-8")
        self.assertIn("function seasonGames(payload, season)", adapter)
        self.assertIn("boardSeason === currentYear", adapter)
        self.assertIn("Number(gameSeason) === Number(season)", adapter)
        self.assertIn("form.season == null", adapter)
        self.assertIn("slate.json", adapter)
        self.assertIn("mergePublic", adapter)
        self.assertIn("side + '_adjusted_efficiency'", adapter)
        self.assertIn("side + '_scheme_profile'", adapter)

    def test_cfb_public_slate_carries_unit_profiles(self):
        payload = json.loads(
            (ROOT / "data" / "public" / "cfb" / "slate.json").read_text(encoding="utf-8")
        )
        games = payload.get("games") or []
        now = datetime.now(timezone.utc)
        season = now.year - (1 if now.month < 3 else 0)
        self.assertEqual(payload.get("season"), season)
        self.assertGreater(len(games), 0)
        profiled = [g for g in games if g.get("away_form") and g.get("home_form")]
        assigned = [(g, side) for g in games for side in ('away', 'home')
                    if g.get(side + '_name') != 'TBD']
        self.assertTrue(assigned)
        self.assertGreaterEqual(sum(bool(g.get(side + '_form')) for g, side in assigned) / len(assigned), .95)
        for game in games:
            for side in ('away', 'home'):
                if game.get(side + '_name') == 'TBD':
                    self.assertFalse(game.get(side + '_form'), 'TBD must not receive fabricated statistics')
                else:
                    self.assertTrue(game.get(side + '_form'), 'Every assigned bowl/CFP team needs a profile')
        schemed = [g for g in games if g.get("away_scheme_profile") and g.get("home_scheme_profile")]
        # The staff-scheme block is one optional section fed by a third party
        # that charts the schools it chooses, so its share of the slate is not
        # a contract -- publish_public_cfb_slate.py refuses only a total loss,
        # and it says why. A 0.9 floor here outlived that decision and became
        # the thing that froze the site: championship week 2026 carried 8 of 10
        # games (the two it missed were an FCS visitor the source has never
        # charted and a school new to the slate), this assertion failed, the
        # deploy's quality gate failed with it, and every desk stopped shipping
        # over an optional section of one of them. What is a contract is that
        # the section is not empty and that every profile in it is complete.
        self.assertTrue(schemed, "no game on the slate carries a staff-scheme profile")
        for game in schemed:
            for side in ("away", "home"):
                scheme = game[side + "_scheme_profile"]
                self.assertTrue(scheme["offense_scheme"]["family"])
                self.assertTrue(scheme["defense_scheme"]["front"])
                self.assertTrue(scheme["defense_scheme"]["coverage_leaning"])
                self.assertTrue(scheme["defense_scheme"]["pressure_profile"])
                self.assertIn("snap rates unavailable", scheme["method"])
        for game in profiled:
            self.assertEqual(game.get("season"), season)
            for side in ("away", "home"):
                form = game[side + "_form"]
                self.assertEqual(form.get("season"), season)
                rates = form.get("rates") or {}
                # Box-score rates carry names of their own; the CFB model's
                # efficiency names (off_ppa, off_successRate...) never appear here.
                self.assertIn("off_ppg", rates)
                self.assertIn("def_ppg", rates)
                self.assertIn("off_third_down", rates)
                self.assertIn("def_third_down", rates)
                self.assertIn("off_points_per_play", rates)
                self.assertIn("def_yards_per_play", rates)
                self.assertIn("off_sack_rate", rates)
                self.assertIn("def_sack_rate", rates)
                self.assertIn("off_rush_first_rate", rates)
                self.assertIn("def_rush_first_rate", rates)
                self.assertIn("off_yards_per_completion", rates)
                self.assertIn("def_yards_per_completion", rates)
                self.assertIn("off_pass_td_rate", rates)
                self.assertIn("def_pass_td_rate", rates)
                self.assertIn("off_interception_rate", rates)
                self.assertIn("def_interception_rate", rates)
                self.assertIn("off_dropbacks_pg", rates)
                self.assertIn("def_dropbacks_pg", rates)
                # Owner 2026-10-01: pace and play mix are ranked too, by "most".
                self.assertIn("rank", rates["off_plays_pg"])
                self.assertIn("rank", rates["off_pass_rate"])
                self.assertFalse({"off_ppa", "off_successRate", "off_explosiveness",
                                  "off_stuffRate"} & set(rates))
                self.assertEqual(form.get("source"), "espn")
                adjusted = game[side + "_adjusted_efficiency"]
                self.assertEqual(adjusted.get("season"), season)
                self.assertIn("not FTN DVOA", adjusted.get("method", ""))
                for unit in ("overall", "offense", "defense", "special_teams"):
                    self.assertIsInstance(adjusted[unit]["value"], (int, float))
                    self.assertGreaterEqual(adjusted[unit]["rank"], 1)
                    self.assertGreaterEqual(adjusted[unit]["of"], 130)

    def test_past_results_are_not_a_public_destination(self):
        """Completed games belong inside a matchup breakdown, nowhere else.

        The route, its generator branch and any link to it are all gone, so
        this asserts the absence three ways rather than trusting one.
        """
        for sport in ("mlb", "nfl", "wnba", "cfb", "nba", "cbb"):
            self.assertFalse((ROOT / sport / "results.html").exists(),
                             f"{sport}/results.html is a public results destination")
        src = (ROOT / "scripts" / "build_sport_routes.py").read_text(encoding="utf-8")
        self.assertNotIn("results.html", src)
        self.assertNotIn("RESULTS_JS", src)
        for sport in ("cbb", "nfl", "cfb", "nba"):
            for name in ("index.html", "matchups.html", "matchup.html"):
                page = (ROOT / sport / name).read_text(encoding="utf-8")
                self.assertNotIn("results.html", page, f"{sport}/{name} links a results route")

    def test_root_home_is_not_a_relative_redirect_stub(self):
        home = (ROOT / "index.html").read_text(encoding="utf-8")
        self.assertIn('data-mode="entry"', home)
        self.assertIn('id="matchupDesk"', home)
        self.assertIn('id="openingCbbSlate"', home)
        for sport in ("Nfl", "Cfb", "Nba", "Cbb"):
            self.assertIn(f'id="opening{sport}Slate"', home)
        # sports/cfb.js reads the model's projection board, which home never loads.
        for adapter in ("nfl", "cfb_cards", "nba", "cbb"):
            self.assertIn(f"sports/{adapter}.js", home)
        self.assertNotIn("location.replace('dashboard/", home)
        self.assertNotIn("http-equiv=\"refresh\"", home)

    def test_opening_no_longer_links_public_team_rankings(self):
        opening = (ROOT / "dashboard" / "index.html").read_text(encoding="utf-8")
        cards = (ROOT / "dashboard" / "platform_dashboard.js").read_text(encoding="utf-8")
        self.assertNotIn("href='team_rankings.html'", opening)
        self.assertNotIn('href="team_rankings.html"', opening)
        self.assertIn("window.location.replace('/'", opening)
        self.assertIn("matchup_compare.html", cards)

    def test_matchup_scopebar_is_two_control(self):
        view = (ROOT / "dashboard" / "lineup_view.js").read_text(encoding="utf-8")
        self.assertIn("renderMatchupScope", view)
        self.assertIn("matchupStatedContext", view)
        self.assertIn("ChaseScopeBar.render", view)

    def test_glossary_covers_the_live_sports_as_static_text(self):
        """The terms are in the HTML itself, so nothing moves while it loads,
        and the retired baseball metrics are gone from it."""
        page = (ROOT / "dashboard" / "glossary.html").read_text(encoding="utf-8")
        js = (ROOT / "dashboard" / "glossary.js").read_text(encoding="utf-8")
        ids = re.findall(r'class="gloss-metric-card" id="([^"]+)" data-sports="([^"]+)"', page)
        self.assertGreater(len(ids), 80)
        self.assertEqual(len(ids), len({i for i, _ in ids}))
        for sport in ("nfl", "cfb", "nba", "cbb"):
            self.assertGreater(sum(sport in s.split() for _, s in ids), 30, sport)
            self.assertIn(f'data-gloss-sport="{sport}"', page)
        for term in ("power-ranking", "noise-adjusted", "x-factor", "epa", "ppa", "efg", "xefg", "quadrants"):
            self.assertIn(f'id="{term}"', page)
        for retired in ("PitchScore", "ABQ", "bullpen", "wRC+", "WNBA"):
            self.assertNotIn(retired, page + js)
        for anchor in re.findall(r'<a href="#([^"]+)"', page):
            self.assertIn(f'id="{anchor}"', page)
        self.assertNotIn("innerHTML", js)

    def test_boundary_crawl_honors_only_declared_public_paths(self):
        try:
            from scripts import public_boundary_crawl as crawl
        except ModuleNotFoundError as error:  # the browser is only in the deploy gate
            if error.name != "playwright":
                raise
            self.skipTest("playwright is not installed")
        self.assertFalse(crawl.is_private("metrics", "$.games[].away_profile.coach.philosophy.metrics"))
        self.assertTrue(crawl.is_private("metrics", "$.games[].metrics"))
        self.assertTrue(crawl.is_private("metrics", "$.games[].away_profile.coach.metrics"))
        engine = (ROOT / "outputs" / "content_engine.py").read_text(encoding="utf-8")
        self.assertIn('"glossary_term"', engine)
        self.assertIn('"page": "glossary.html"', engine)

    def test_nav_integrator_does_not_restore_demoted_surfaces(self):
        src = (ROOT / "scripts" / "integrate_chase_nav.py").read_text(encoding="utf-8")
        self.assertNotIn("data-nav=\\\"team-rankings\\\"", src)
        self.assertNotIn("section-research-lab", src)
        # The context strip is gone from every generated route: it repeated, in
        # eight-point grey, the two facts the toolbar and the card already
        # carry (owner decision 2026-09-10). The nav integrator still names it
        # in a lookahead, which only stops the nav block before a strip that a
        # page declares for itself - it never writes one.
        routes = (ROOT / "scripts" / "build_sport_routes.py").read_text(encoding="utf-8")
        self.assertNotIn("caContextBar", routes)
        shell = (ROOT / "dashboard" / "chase_shell.js").read_text(encoding="utf-8")
        self.assertIn("if (!ctx) return null;", shell)
        text = (ROOT / "nfl" / "matchups.html").read_text(encoding="utf-8")
        slate = (ROOT / "dashboard" / "sports" / "chase_public_slate.js").read_text(encoding="utf-8")
        self.assertNotIn("ca-nfl-channels", text)
        self.assertNotIn("edge_withheld_reason", text)
        self.assertNotIn("marginAxisHtml", text)
        self.assertNotIn("ChaseModelStatus", text)
        self.assertIn("kickoffWindow", slate)
        self.assertIn("matchup_card.js", text)
        self.assertIn("chase_public_slate.js", text)
        self.assertIn("hamburgerBtn", text)
        self.assertIn("ChaseShell", text)
        self.assertNotIn("RECORD_URL", text)
        self.assertNotIn("sports/mlb.js", text)
        self.assertNotIn("= None;", text)
        self.assertIn("ChaseMatchupCard.mount", text)

    def test_public_nav_has_no_compare_item(self):
        nav = (ROOT / "dashboard" / "chase_nav.html").read_text(encoding="utf-8")
        opening = (ROOT / "dashboard" / "index.html").read_text(encoding="utf-8")
        js = (ROOT / "dashboard" / "chase_nav.js").read_text(encoding="utf-8")
        self.assertNotIn('data-nav="compare"', nav)
        self.assertNotIn(">Compare</a>", nav)
        self.assertNotIn('data-nav="compare"', opening)
        self.assertNotIn('ca-tool-card__title">Compare<', opening)
        self.assertIn("matchup_compare.html') return 'matchups'", js)

    def test_sport_home_is_the_matchup_card_slate(self):
        src = (ROOT / "scripts" / "build_sport_routes.py").read_text(encoding="utf-8")
        card = (ROOT / "dashboard" / "matchup_card.js").read_text(encoding="utf-8")
        cbb_home = (ROOT / "cbb" / "index.html").read_text(encoding="utf-8")
        self.assertIn("matchup_card.js", cbb_home)
        self.assertIn("chase_public_slate.js", cbb_home)
        self.assertIn("data/public/mlb/slate.json", (ROOT / "dashboard" / "sports" / "mlb.js").read_text(encoding="utf-8"))
        self.assertIn("ca-matchup-card", card)
        self.assertIn("Expand Matchup", card)
        self.assertIn("Full Matchup Analysis", card)
        self.assertIn("ca-desk-toolbar", card)
        self.assertIn("var officialRequest", card)
        self.assertNotIn("Board overview", cbb_home)
        patterns = (ROOT / "dashboard" / "styles" / "chase-public.css").read_text(
            encoding="utf-8"
        )
        self.assertIn(".ca-matchup-card {", patterns)
        self.assertIn("background: var(--surface-panel);", patterns)
        self.assertIn(".ca-matchup-card__expand", patterns)
        self.assertIn(".ca-detail-page", patterns)

    def test_generated_pages_do_not_emit_python_none(self):
        for path in self._GENERATED:
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("= None;", text, path)
            if path.parent.name in ("cbb", "nfl", "cfb", "nba"):
                self.assertIn("chase_shell.js", text, path)
            else:
                self.assertIn("noindex", text, path)

    def test_cfb_card_states_facts_not_the_model_read(self):
        # Owner 2026-10-01: the CFB matchup card drops model margin, win
        # probability and projected total; those live in Model Center.
        card = (ROOT / "dashboard" / "matchup_card.js").read_text(encoding="utf-8")
        summary = card.split("function summaryRow", 1)[1].split("function cfbAnalysis", 1)[0]
        for gone in ("Model margin", "Win probability", "Projected total"):
            self.assertNotIn(gone, summary)
        cfb = summary.split("if (sport === 'cfb')", 1)[1].split("return '<div", 2)[1]
        for fact in ("'Records'", "lineCell(game)", "'Site'"):
            self.assertIn(fact, cfb)
        # Owner 2026-11-12: every NFL, CFB and NBA card carries the posted line
        # (spread and total from ESPN's listed book), never a model number.
        line = card.split("function lineCell", 1)[1].split("function summaryRow", 1)[0]
        self.assertIn("market_lines", line)
        for gone in ("margin", "probability", "projected", "edge"):
            self.assertNotIn(gone, line.lower())
        self.assertEqual(summary.count("lineCell(game)"), 3)

    def test_scope_bar_omits_defaults(self):
        js = (ROOT / "dashboard" / "chase_scope.js").read_text(encoding="utf-8")
        self.assertIn("function omitDefaults", js)
        self.assertIn("function searchFrom", js)
        view = (ROOT / "dashboard" / "lineup_view.js").read_text(encoding="utf-8")
        self.assertIn("ChaseScopeBar.omitDefaults", view)
        self.assertIn("scope-reset", view)

    def test_entity_escapes_name(self):
        js = (ROOT / "dashboard" / "chase_entity.js").read_text(encoding="utf-8")
        self.assertIn("replace(/</g, '&lt;')", js)
        self.assertIn("ca-entity-fallback", js)

    def test_legacy_matchup_compare_redirects_to_public_detail(self):
        html = (ROOT / "dashboard" / "matchup_compare.html").read_text(encoding="utf-8")
        self.assertIn("location.replace('/mlb/matchup.html'", html)
        self.assertIn("'gamePk'", html)
        self.assertIn("'away'", html)
        self.assertNotIn("matchup_compare.js", html)
        self.assertNotIn("mlbma_design_system.css", html)


class AdapterHoleTests(unittest.TestCase):
    def test_chase_board_helper_present(self):
        js = (ROOT / "dashboard" / "sports" / "chase_board.js").read_text(encoding="utf-8")
        self.assertIn("chase-board/1", js)
        self.assertIn("kickoff_utc", js)
        self.assertIn("edge_withheld_reason", js)
        self.assertIn("away_score", js)
        self.assertIn("function pickScore", js)
        self.assertIn("market_gap", js)
        self.assertIn("sport === 'mlb' ? 2.5 : 6", js)
        self.assertIn("g.projected_away", js)
        self.assertIn("g.projected_home", js)
        self.assertIn("g.key", js)

    def test_model_center_cards_pair_scores_with_line_view(self):
        js = (ROOT / "dashboard" / "model_center.js").read_text(encoding="utf-8")
        css = (ROOT / "dashboard" / "styles" / "chase-model-center.css").read_text(
            encoding="utf-8")
        self.assertIn('class="mc-score', js)
        self.assertIn('class="mc-game__visuals"', js)
        self.assertIn("scores published", js)
        self.assertIn("games.map(function (g)", js)
        self.assertIn("MLBMAAssets.teamLogoImg(code, 28, 'mc-chip__crest', sport)", js)
        self.assertIn('<span class="mc-chip__mark" aria-hidden="true">', js)
        self.assertIn('<span class="mc-chip__code">', js)
        self.assertIn(".mc-chip__crest,", css)
        self.assertIn("box-shadow: inset 3px 0 0 var(--club, var(--accent));", css)
        self.assertIn("function totalRead(g)", js)
        self.assertIn("Market total not published · no lean available", js)
        self.assertIn("['nfl', 'NFL'], ['nba', 'NBA'], ['cfb', 'CFB'], ['cbb', 'CBB']", js)

    def test_public_adapters_do_not_fetch_performance_ledgers(self):
        for sport in ("mlb", "nfl", "wnba", "cfb", "nba"):
            js = (ROOT / "dashboard" / "sports" / f"{sport}.js").read_text(encoding="utf-8")
            self.assertNotIn("RECORD_URL", js)

    def test_model_center_omits_trust_and_performance_panel(self):
        js = (ROOT / "dashboard" / "model_center.js").read_text(encoding="utf-8")
        css = (ROOT / "dashboard" / "styles" / "chase-model-center.css").read_text(
            encoding="utf-8")
        self.assertNotIn("Model trust and performance", js)
        self.assertNotIn("Research only", js)
        self.assertNotIn("trustPanel", js)
        self.assertNotIn(".mc-trust", css)

    def test_model_center_sport_switch_has_square_corners(self):
        css = (ROOT / "dashboard" / "styles" / "chase-model-center.css").read_text(
            encoding="utf-8")
        sport_switch = css.split(".mc-sports {", 1)[1].split("}", 1)[0]
        sport_link = css.split(".mc-sports a {", 1)[1].split("}", 1)[0]
        self.assertIn("border-radius: 0;", sport_switch)
        self.assertIn("border-radius: 0;", sport_link)

    def test_mlb_matchup_uses_lineup_model_ranker(self):
        adapter = (ROOT / "dashboard" / "sports" / "mlb.js").read_text(encoding="utf-8")
        view = (ROOT / "dashboard" / "lineup_view.js").read_text(encoding="utf-8")
        compare = (ROOT / "dashboard" / "matchup_compare.js").read_text(encoding="utf-8")
        self.assertIn("mountMatchupRankings", adapter)
        self.assertIn("LM.rankAll(matchupFilter", view)
        self.assertIn("mcTeamRankings", compare)
        self.assertIn("mc-header-ranks", compare)
        self.assertIn("paintHeaderRanks", view)
        self.assertIn("Team context", view)
        self.assertNotIn("family('status', 'Projection')", view)
        self.assertIn("lv-matchup-heading", view)
        self.assertIn('<h2 class="mc-pane-title">Lineup vs Lineup</h2>', compare)
        self.assertIn("label: 'Overview'", compare)
        self.assertIn("label: 'Starting Pitchers'", compare)
        self.assertIn("label: 'Offensive Splits'", compare)
        self.assertIn("label: 'Pitch Mix'", compare)
        self.assertIn("mc-model-cta", compare)
        self.assertIn("matchupFromLive", compare)
        self.assertIn("requestedGamePk", compare)
        self.assertIn("mc-overview-packet", compare)
        self.assertIn("usageBarsHtml", compare)
        self.assertIn("mcDeskBpAway", compare)
        self.assertIn('<h1 class="mc-header-matchup">', compare)
        overview = compare.split("function renderPaneOverview", 1)[1].split("function renderPaneSplits", 1)[0]
        packet = overview.split("mc-overview-packet", 1)[1]
        self.assertLess(packet.index("mcTeamRankings"), packet.index("lineups"))
        self.assertLess(packet.index("lineups"), packet.index("renderTeamCompareRadar"))
        lineups = compare.split("function renderPaneLvL", 1)[1].split("function renderPaneLvP", 1)[0]
        self.assertIn("MatchupLineupCompare.renderSection", lineups)
        self.assertNotIn('id="mcTeamRankings"', lineups)

    def test_public_team_rankings_is_not_a_standalone_section(self):
        html = (ROOT / "dashboard" / "team_rankings.html").read_text(encoding="utf-8")
        nav = (ROOT / "dashboard" / "chase_nav.html").read_text(encoding="utf-8")
        lab = (ROOT / "dashboard" / "research_lab.js").read_text(encoding="utf-8")
        view = (ROOT / "dashboard" / "lineup_view.js").read_text(encoding="utf-8")
        render = (ROOT / "dashboard" / "render" / "team_rankings.html").read_text(encoding="utf-8")
        self.assertIn("index.html#section-matchups-hero", html)
        self.assertIn("__MLBMA_PUBLIC_RANKINGS_REDIRECT", html)
        self.assertNotIn('data-nav="team-rankings"', nav)
        self.assertNotIn("Team Rankings", nav)
        self.assertNotIn("href: 'team_rankings.html'", lab)
        self.assertNotIn('href: "team_rankings.html"', lab)
        self.assertIn("caSectionHeadHtml(icon || 'bar-chart-3', 'Team Rankings'", view)
        self.assertIn("title>Chase Analytics - Team Rankings v20260604", render)
        self.assertNotIn("__MLBMA_PUBLIC_RANKINGS_REDIRECT", render)
        self.assertNotIn("location.replace('index.html#section-matchups-hero')", render)

    def test_opening_is_matchup_centered_and_legacy_dashboard_redirects(self):
        opening = (ROOT / "index.html").read_text(encoding="utf-8")
        legacy = (ROOT / "dashboard" / "index.html").read_text(encoding="utf-8")
        status = (ROOT / "dashboard" / "chase_datastatus.js").read_text(encoding="utf-8")
        nav = (ROOT / "dashboard" / "chase_nav.js").read_text(encoding="utf-8")
        shell = (ROOT / "dashboard" / "chase_shell.js").read_text(encoding="utf-8")
        self.assertEqual(opening.count("<h1"), 1)
        self.assertIn("Every Game. The Context That Decides It.", opening)
        self.assertIn('id="openingCbbSlate"', opening)
        self.assertIn('id="openingNflSlate"', opening)
        self.assertIn('id="matchupDesk"', opening)
        self.assertIn("styles/chase-public.css", opening)
        self.assertNotIn("mlbma_design_system.css", opening)
        self.assertNotIn("projected score", opening.lower())
        self.assertNotIn("win probability", opening.lower())
        self.assertIn("window.location.replace('/'", legacy)
        self.assertIn("#matchupDesk", legacy)
        self.assertIn("source === 'public-slate'", status)
        self.assertIn("function contextLabel", status)
        self.assertIn("aria-current", nav)
        self.assertIn("shellMain", shell)
        self.assertNotIn("caContextBar", opening)
        self.assertIn("matchup_card.js", opening)
        # 2026-09-10 owner decision: the reference top chrome carries a header
        # search, and it drives the same slate filter as the old toolbar field
        # (matchup_card.js binds #chaseNavSearch), so it is a real control
        # rather than the dead ornament the original rule guarded against.
        self.assertIn("chase-nav-search", opening)
        self.assertIn("chaseNavSearch", opening)
        self.assertNotIn("Search teams, players, or topics", opening)
        # chase_nav.html is the synced template, so it carries the search too -
        # scripts/apply_desk_shell.py writes the same block into every page.
        self.assertIn(
            "chase-nav-search",
            (ROOT / "dashboard" / "chase_nav.html").read_text(encoding="utf-8"),
        )
        diag = (ROOT / "scripts" / "dashboard_runtime_diag.py").read_text(encoding="utf-8")
        self.assertIn("openingCbbSlate", diag)

    def test_public_game_detail_script_is_design_stamped(self):
        stamp = (ROOT / "design" / "DESIGN_LAYER_VERSION").read_text(encoding="utf-8").strip()
        for sport in ("cbb", "nfl", "cfb", "nba"):
            html = (ROOT / sport / "matchup.html").read_text(encoding="utf-8")
            self.assertIn("public_game_detail.js?v=" + stamp, html)
            self.assertNotIn("matchup_compare.js", html)
            self.assertIn("context: false", html)
        shell = (ROOT / "dashboard" / "chase_shell.js").read_text(encoding="utf-8")
        self.assertIn("opts.context !== false", shell)

    def test_nfl_detail_has_real_season_scope_and_two_unit_lineups(self):
        """The NFL desk is built from the MLB page's three components.

        Owner direction 2026-09-26: the NFL matchup reads in the MLB table
        language (Probable Starters, Club Batting Splits, Pitch Mix), and the
        page presents evidence without ever naming a gap for the reader.
        """
        detail = (ROOT / "dashboard" / "public_game_detail.js").read_text(encoding="utf-8")
        css = (ROOT / "dashboard" / "styles" / "chase-public.css").read_text(encoding="utf-8")
        adapter = (ROOT / "dashboard" / "sports" / "chase_public_slate.js").read_text(
            encoding="utf-8")
        nfl = detail[detail.index("function nflLeaguePool"):detail.index("function nflSections")]
        # Lineups and the injury report are unchanged. There is no season
        # toggle: coverage charting has no current-season sample to switch to,
        # so each panel names the seasons it is drawn from instead.
        # The evidence window is back (owner direction 2026-09-27); an empty
        # section under 2026 Only says so instead of standing blank.
        for text in ("function seasonToggle", "data-season-scope"):
            self.assertIn(text, detail)
        # Every scheme section carries a current-season window built from FTN
        # charting and play-by-play; nothing reports "no 2026 charting".
        for text in ("function nflBothWindows", "'_scheme_current'", "schemeCurrent"):
            self.assertIn(text, detail)
        self.assertNotIn("-only scheme charting is published yet", detail)
        self.assertIn("function nflSampleLabel", detail)
        # The window changes the data: both seasons combined look by look and
        # re-ranked on the slate, or the current season alone.
        for text in ("function nflMergeSplits", "function nflRankMerged", "function nflCombineRows",
                     "function nflCombineTeam", 'data-season-view="combined"',
                     "node.hidden = node.getAttribute('data-season-view') !== scope"):
            self.assertIn(text, detail)
        self.assertIn("single_high: 'Single High (MFC)', two_high: 'Two High (MFO)'", detail)
        for text in (
            "data-lineup-unit", "data-lineup-panel", "Offensive Line", "Linebackers",
            "status: Array.isArray(entries) ? 'Active' : 'Report pending'",
            "var status = designation.status || 'Active'", "Report pending", "Full Injury Report",
            "Quarterbacks", "Running Backs", "league_ranks",
        ):
            self.assertIn(text, detail)
        # Every NFL block is one of the three MLB components, in an away | home duo.
        self.assertIn('class="ca-starter-panel"', nfl)
        self.assertIn('class="ca-form-panel"', nfl)
        self.assertIn('class="ca-arsenal-panel"', nfl)
        self.assertIn("ca-lineup-table ca-arsenal-table", nfl)
        self.assertIn("ca-lineup-table ca-split-table", nfl)
        self.assertIn('<div class="ca-detail-duo ca-nfl-duo">', nfl)
        # The pairs stack before a table must scroll, keeping the other club's column on screen.
        self.assertRegex(css, r"@media \(max-width: 1379px\) \{\s+\.ca-nfl-duo \{ grid-template-columns: minmax\(0, 1fr\); \}")
        for section_id in ("efficiency", "dvoa", "pass-game", "quarterbacks", "coverage", "looks", "rushing",
                           "trenches", "receivers", "redzone", "tendencies", "availability", "radar",
                           "team-context"):
            self.assertIn("section('" + section_id + "'", detail)
        self.assertIn("function nflPassGamePanel", detail)
        self.assertIn("'Pass Defense Allowed'", detail)
        self.assertIn("['pass_epa', 'EPA/Dropback', 'epa']", detail)
        self.assertIn("['pass_epa_man', 'EPA vs Man', 'epa']", detail)
        self.assertIn("['pass_epa_blitz', 'EPA vs Blitz', 'epa']", detail)
        self.assertIn("['passing', 'Passing', ['pass-game', 'quarterbacks', 'coverage', 'looks']]", detail)
        # 2026-11-19: DVOA sits in Units beside the other team-strength reads (no tab of its own).
        self.assertIn("['units', 'Units', ['power', 'strength', 'efficiency', 'dvoa', 'predictability']]", detail)
        self.assertNotIn("['dvoa', 'DVOA', ['dvoa']]", detail)
        self.assertIn("function nflDvoaPanel", detail)
        self.assertIn("special_teams_dvoa", detail)
        self.assertIn("NFL_DVOA_DETAIL_ROWS.filter", detail)
        self.assertIn("Licensed FTN DVOA feed required", detail)
        # A mix row is usage squares beside a ranked result, with the other
        # club's result in the last column (Pitch Mix's opposing xwOBA).
        self.assertIn("usageSquares(pct)", nfl)
        self.assertIn("rankBadge(entry)", nfl)
        self.assertIn("nflResultRank(oScheme, 'offense'", nfl)
        self.assertIn("nflResultRank(dScheme, 'defense'", nfl)
        # Scheme rank pills use comparable clubs in the active evidence window.
        self.assertIn("nflSections(sport, game, (result && result.games) || [])", detail)
        self.assertIn("nflTeamRank(nflPlace(pool, raw, phase === 'offense')", nfl)
        # Evidence, never verdicts: no gap summaries, no winner labels, no side toggles.
        for gone in ("Largest Matchup Gaps", "Quick Read", "ca-nfl-signal", "is-off", "is-def",
                     "data-matchup-side", "data-scheme-direction", "data-player-side"):
            self.assertNotIn(gone, nfl)
        # Tendencies are how often, not how well: that table carries no grade.
        tendency = nfl[nfl.index("function nflTendencyPanel"):nfl.index("var NFL_BACK")]
        self.assertNotIn("rankTone", tendency)
        self.assertNotIn("nflResultCell", tendency)
        # Frequencies carry their league rank as a tier-coloured pill (owner
        # 2026-10-01: rank, not arrows), read from the published frequency ranks.
        self.assertIn("function nflFreqMark(rank, invert)", nfl)
        mark = nfl[nfl.index("function nflFreqMark"):nfl.index("function nflUsageCell")]
        self.assertIn("rankBadge(place, '', words, 'ca-freq-mark')", mark)
        self.assertNotIn("\u25b2", mark)
        self.assertNotIn("\u25bc", mark)
        self.assertIn("nflFreqRank(oScheme, 'offense', 'personnel', spec[1])", tendency)
        self.assertNotIn(".ca-freq-mark.is-up", css)
        # A split under its sample floor is printed, dimmed, and never graded.
        self.assertIn("floor: 10", nfl)
        self.assertIn("floor: 5", nfl)
        self.assertIn("ranks[col[2]] : null", nfl)
        self.assertIn(".ca-lineup-table tr.is-thin td", css)
        self.assertIn('class="ca-thin-tag"', nfl)
        # Looks are read in families, and sack rate is read once (Unit Matchups).
        self.assertIn('<tr class="ca-split-group">', nfl)
        self.assertIn("['Pass Rush', ['blitz', 'no_blitz', 'pressure', 'clean']]", nfl)
        trench_cols = nfl[nfl.index("var NFL_TRENCH_COLS"):nfl.index("var NFL_LANES")]
        self.assertNotIn("sack_rate", trench_cols)
        # The section nav is one row on every sport.
        self.assertRegex(css, r"\.ca-detail-nav \{\s+grid-auto-flow: column;\s+grid-template-columns: none;")
        # Middle-field closed/open duplicate single/two-high and are not repeated.
        self.assertNotIn("middle_field_closed", nfl)
        # The QB table carries how often this opponent shows each look.
        self.assertIn("nflOppShows(opp.defense, r.look)", nfl)
        self.assertIn(".ca-split-table td.ca-opp-shows", css)
        self.assertIn("away_lineups", adapter)
        self.assertIn("away_player_scheme", adapter)
        self.assertIn("away_line_stats", adapter)
        self.assertIn("away_dvoa", adapter)
        self.assertIn("home_dvoa", adapter)
        self.assertIn("kickoffTime(game.kickoff_utc)", detail)
        self.assertIn("home_lineups", adapter)
        self.assertIn(".ca-lineup-board", css)
        self.assertIn("min-height: var(--touch-min)", css)
        self.assertIn("grid-template-columns: repeat(10, minmax(0, 1fr))", css)
        self.assertIn(".ca-season-toggle", css)
        self.assertIn("game.slate_date ||", (ROOT / "dashboard" / "matchup_card.js").read_text(encoding="utf-8"))
        self.assertIn("game.slate_date = date", (ROOT / "dashboard" / "matchup_card.js").read_text(encoding="utf-8"))
        self.assertNotIn("ca-matchup-lens", detail)
        self.assertNotIn(".ca-matchup-lens", css)
        self.assertNotIn(".ca-formation", css)
        self.assertNotIn("Charted from the ", detail)
        self.assertNotIn("Charted ' + esc(charted)", detail)

    def test_detail_pages_carry_no_section_explanations(self):
        """Only status lines (loading, not published) use the source-note style."""
        js = (ROOT / "dashboard" / "public_game_detail.js").read_text(encoding="utf-8")
        opener = "'<p class=\"ca-detail-source-note\">"
        allowed = ("' + esc(message) + '", "Team form is not published", "Batting order not published yet")
        start = 0
        while True:
            i = js.find(opener, start)
            if i < 0:
                break
            head = js[i + len(opener):i + len(opener) + 60]
            self.assertTrue(any(head.startswith(a) for a in allowed), head)
            start = i + 1
        card = (ROOT / "dashboard" / "matchup_card.js").read_text(encoding="utf-8")
        self.assertNotIn('class="ca-ctx-note"', card)
        self.assertNotIn("ca-wx-note", js)
        self.assertNotIn("ca-analysis-scope__copy", js)
        # 2026-11-18 audit: the NBA desk carried explanations in other classes.
        for cls in ("ca-coach-note", "ca-coach-summary", "ca-scheme-flag"):
            self.assertNotIn(cls, js, cls)
        # A ca-cbb-note is a citation, the pace key or a data line - never prose.
        notes = ("<p class=\"ca-cbb-note", "'<p class=\"ca-cbb-note")
        allowed_notes = (" ca-cbb-cite", " ca-cbb-status", " ca-pace-legend", "\">Offense FGM/FGA")
        for opener in notes:
            start = 0
            while (i := js.find(opener, start)) >= 0:
                self.assertTrue(any(js[i + len(opener):].startswith(a) for a in allowed_notes),
                                js[i:i + 120])
                start = i + 1
        icons = (ROOT / "dashboard" / "chase_icons.js").read_text(encoding="utf-8")
        self.assertNotIn("marks the outer", icons)

    def test_nba_matchup_map_ranks_no_gaps(self):
        """Both sides keep their own rank and grade in a fixed category order."""
        js = (ROOT / "dashboard" / "public_game_detail.js").read_text(encoding="utf-8")
        start = js.index("function nbaMapMetric")
        block = js[start:js.index("function nbaButterfly", start)]
        for verdict in ("Rank gap", "Math.abs(b.edge)", "' +' + Math.abs", "is-' + lead", "Gap In Rank"):
            self.assertNotIn(verdict, block, verdict)
        self.assertIn("rankPosition(entry, NBA_TEAM_COUNT)", block)
        self.assertIn("cfbLedgerRow(metric[1], off, def", block)

    def test_mlb_detail_has_active_bullpen_splits_and_workload(self):
        detail = (ROOT / "dashboard" / "public_game_detail.js").read_text(encoding="utf-8")
        css = (ROOT / "dashboard" / "styles" / "chase-public.css").read_text(
            encoding="utf-8")
        for text in (
            "function loadActiveBullpen", "function bullpenStatTotal",
            "Season Quality And Matchup Splits", "Full Season", "On Road", "At Home",
            "Vs LHB", "Vs RHB", "Pitch Count By Day",
        ):
            self.assertIn(text, detail)
        self.assertIn("stat.earnedRuns != null", detail)
        self.assertIn("(sums.so / sums.bf) * 100", detail)
        self.assertIn("(sums.bb / sums.bf) * 100", detail)
        self.assertIn("loadPeople(ids, 'pitching', season, 'vl')", detail)
        self.assertIn("loadPeople(ids, 'pitching', season, 'vr')", detail)
        self.assertIn(".ca-bullpen-split-table", css)
        self.assertIn("tr.is-matchup", css)
        self.assertIn("min-width: 600px", css)

    def test_mlb_lineups_read_the_published_person_id(self):
        """The slate names a hitter as person_id / name. The page read pl.id and
        pl.fullName, so every lineup row on the live site was blank."""
        detail = (ROOT / "dashboard" / "public_game_detail.js").read_text(encoding="utf-8")
        self.assertIn("pl.id || pl.person_id", detail)
        self.assertIn("pl.fullName || pl.name", detail)
        self.assertNotIn("people[pl.id]", detail)
        slate = json.loads((ROOT / "data" / "public" / "mlb" / "slate.json").read_text(encoding="utf-8"))
        for game in slate.get("games", []):
            for row in game.get("away_lineup") or []:
                self.assertTrue(row.get("id") or row.get("person_id"), row)

    def test_mlb_playoff_depth_sections(self):
        detail = (ROOT / "dashboard" / "public_game_detail.js").read_text(encoding="utf-8")
        for text in ("section('pitch-matchup'", "section('series'", "function reliefArmsPanel",
                     "loadPeople(ids, 'pitching', season, 'lc')",
                     "loadPeople(ids, 'pitching', season, 'risp')",
                     "hydrate=seriesStatus", "/data/public/batter_pitch_types.json",
                     "/data/public/bullpen_board.json", "section('bvp'", "type=[vsPlayer]",
                     "gameType=[R,F,D,L,W]", "BVP_PA_VARIANCE", "sitCodes=h,a,vl,vr,sp,rp,risp,risp2,lc",
                     "/data/public/team_index_splits.json", "function indexSplitTable",
                     "Likely Starters From The Last 10 Games", "function wireFormSplit",
                     "sitCodes=h,a,vl,vr,sp,rp&season=", "section('runs-hand'",
                     "/data/public/team_runs_by_hand.json", "function h2hPanel"):
            self.assertIn(text, detail)
        # Owner rule: MLB ranks print on team and pitch-mix stats only.
        bvp = detail[detail.index("function bvpRateCells"):detail.index("function bvpCountCells")]
        self.assertNotIn("Badge", bvp)
        self.assertNotIn("penMixPanel", detail)

    def test_no_formatclock_in_nav(self):
        nav = (ROOT / "dashboard" / "chase_nav.js").read_text(encoding="utf-8")
        self.assertNotIn("function formatClock", nav)
        self.assertIn("ChaseDataStatus", nav)
        self.assertIn("return 'matchups'", nav)
        self.assertNotIn("return 'team-rankings'", nav)
        self.assertIn(r"/\/nfl(\/|$)/.test(path)", nav)

    def test_mlbma_ui_footer_uses_datastatus(self):
        ui = (ROOT / "dashboard" / "mlbma_ui.js").read_text(encoding="utf-8")
        self.assertIn("ChaseDataStatus.fetchLastUpdated", ui)
        self.assertNotIn("Last Updated", ui)

    def test_public_home_and_team_profile_use_shared_last_updated_fetch(self):
        opening = (ROOT / "index.html").read_text(encoding="utf-8")
        profile = (ROOT / "dashboard" / "team_profile.html").read_text(encoding="utf-8")
        self.assertIn("chase_datastatus.js", opening)
        self.assertIn("chase_nav.js", opening)
        self.assertIn("ChaseDataStatus.fetchLastUpdated", profile)
        self.assertNotIn("gvizUrl('Last_Updated')", profile)

    def test_demoted_public_pages_are_noindex_and_smoke_uses_render(self):
        for name in (
            "team_rankings.html",
            "team_profile.html",
            "pitcher_profile.html",
            "bullpen_report.html",
            "reliever_profile.html",
        ):
            html = (ROOT / "dashboard" / name).read_text(encoding="utf-8")
            self.assertIn("noindex", html, name)
        robots = (ROOT / "robots.txt").read_text(encoding="utf-8")
        self.assertIn("Disallow: /dashboard/team_rankings", robots)
        self.assertIn("Disallow: /wnba", robots)
        # CFB is a public desk sport now (owner decision 2026-09-19), crawlable.
        self.assertNotIn("Disallow: /cfb", robots)
        workflow = (ROOT / ".github" / "workflows" / "pages.yml").read_text(encoding="utf-8")
        self.assertIn("render/team_rankings.html", workflow)
        self.assertIn("public_site_runtime_diag.py", workflow)
        self.assertIn('base-url "http://127.0.0.1:8765/index.html"', workflow)
        self.assertNotIn("scope=team&team=NYY", workflow)
        self.assertNotIn("branches: [master]", workflow.split("pull_request:", 1)[1][:80])
        deploy_job = workflow.split("\n  deploy:", 1)[1][:400]
        self.assertIn("if: false", deploy_job)
        audit = (ROOT / "scripts" / "mobile_overflow_audit.py").read_text(encoding="utf-8")
        self.assertIn('"cbb/index.html"', audit)
        self.assertIn('"nfl/index.html"', audit)
        self.assertIn('"cbb/matchup.html?', audit)
        self.assertNotIn("scope=team&team=NYY", audit)

    def test_brand_assets_resolve_from_dashboard_root(self):
        assets = (ROOT / "dashboard" / "mlbma_assets.js").read_text(encoding="utf-8")
        self.assertIn("DASHBOARD_ASSET_ROOT", assets)
        self.assertIn("brandAsset(", assets)
        self.assertNotIn("iconFilled: 'assets/chase-icon-filled.png'", assets)
        ui = (ROOT / "dashboard" / "mlbma_ui.js").read_text(encoding="utf-8")
        self.assertIn("/dashboard/assets/chase-icon-filled.png", ui)
        self.assertIn('querySelector(\'script[src*="mlbma_icons.js"]\')', ui)
        self.assertNotIn("s.src = 'mlbma_icons.js", ui)

    def test_public_surface_overlap_is_collapsed(self):
        opening = (ROOT / "dashboard" / "index.html").read_text(encoding="utf-8")
        compare = (ROOT / "dashboard" / "matchup_compare.html").read_text(encoding="utf-8")
        self.assertIn("window.location.replace('/'", opening)
        self.assertIn("location.replace('/mlb/matchup.html'", compare)
        self.assertNotIn("mlbma_design_system.css", opening + compare)
        self.assertNotIn("matchup_compare.js", compare)
        redirects = (ROOT / "_redirects").read_text(encoding="utf-8")
        self.assertIn("/dashboard/chase_analytics_mlb_oem_v7.html  /  301", redirects)
        self.assertIn("/dashboard/matchup_sheet.html     /mlb/matchup.html  301", redirects)
        self.assertIn("/dashboard/matchup_compare        /mlb/matchup.html  301", redirects)
        root = (ROOT / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="matchupDesk"', root)
        self.assertIn("styles/chase-public.css", root)
        self.assertNotIn("chase_sport_select.js", root)
        diag = (ROOT / "scripts" / "run_full_diagnostic.py").read_text(encoding="utf-8")
        self.assertIn("render/team_rankings.html", diag)
        self.assertNotIn("chase_analytics_mlb_oem_v7.html", diag)
        nav_src = (ROOT / "dashboard" / "chase_nav.html").read_text(encoding="utf-8")
        self.assertNotIn("chase-dropdown-menu", nav_src)
        self.assertNotIn(">Tools<", nav_src)
        self.assertIn('data-nav="nfl"', nav_src)
        self.assertIn('data-nav="models"', nav_src)
        self.assertNotIn("fonts.googleapis.com/css2", root)
        self.assertNotIn("@import url('responsive.css", (ROOT / "dashboard" / "mlbma_design_system.css").read_text(encoding="utf-8"))
        self.assertIn("var(--mark-positive)", (ROOT / "dashboard" / "mlbma_assets.js").read_text(encoding="utf-8"))
        cfg = (ROOT / "core" / "config.py").read_text(encoding="utf-8")
        self.assertIn('"file": "index.html"', cfg)
        self.assertNotIn("chase_analytics_mlb_oem_v7.html", cfg)
        audit = (ROOT / "scripts" / "mobile_overflow_audit.py").read_text(encoding="utf-8")
        self.assertNotIn("chase_analytics_mlb_oem_v7.html", audit)

    def test_starters_rankings_registry_uses_render_route(self):
        engine = (ROOT / "outputs" / "content_engine.py").read_text(encoding="utf-8")
        self.assertIn('"page": "render/pitcher_intelligence.html"', engine)
        starters = engine.split('"starters_rankings":', 1)[1].split('"trends_heatmap":', 1)[0]
        self.assertNotIn('"page": "index.html"', starters)

    def test_slate_age_is_separate_from_publication_age(self):
        status = (ROOT / "dashboard" / "chase_datastatus.js").read_text(encoding="utf-8")
        self.assertIn("parseNewestSlateDateCsv", status)
        self.assertIn("Slate shown:", status)
        self.assertIn("slateAgeDays", status)
        self.assertIn("Retry slate", status)


class CaptureGuardTests(unittest.TestCase):
    def test_shared_relaxes_on_hubdebug(self):
        js = (ROOT / "dashboard" / "matchup_shared.js").read_text(encoding="utf-8")
        self.assertIn("function captureSlateRelax", js)
        self.assertIn("hubdebug", js)
        self.assertIn("127.0.0.1", js)
