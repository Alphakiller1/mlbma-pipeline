import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

from pipeline.cbb_public import tempo

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")


def context(tid, base, log):
    return {'identity': {'short_name': f'Team {tid}'},
            'official_box': {'pace': {'estimated_per40': base, 'log': log}}}


def season_from(paces, response):
    """A synthetic league where each game's tempo is a known function.

    response(own, opponent, league) returns the game's possessions per 40, so
    a test can build an additive league, a league of teams that impose their
    own tempo, or anything between, and check what the module reads back.
    """
    league = sum(paces.values()) / len(paces)
    ids = list(paces)
    logs = {tid: [] for tid in ids}
    for i, own in enumerate(ids):
        for opponent in ids:
            if own == opponent:
                continue
            logs[own].append({'date': f'2026-11-{10 + len(logs[own]):02d}', 'opponent': opponent,
                              'per40': response(paces[own], paces[opponent], league)})
    # estimated_per40 is the mean of the logged games, so the fixture rebases
    # exactly as the export does rather than using the generating want.
    return ({tid: context(tid, sum(r['per40'] for r in logs[tid]) / len(logs[tid]), logs[tid])
             for tid in ids}, league)


PACES = {'1': 62.0, '2': 65.0, '3': 68.0, '4': 71.0, '5': 74.0, '6': 66.5, '7': 69.5, '8': 72.5}


class TempoInteractionTests(unittest.TestCase):
    def test_additive_league_reads_the_round_robin_reference(self):
        """The published tempo is already shrunk, so the neutral slope is ~1.0.

        In a full round robin of N teams it is exactly (N-1)/(N-2): a team's
        own base is built from the very opponents it is being regressed
        against, which tilts the fit slightly. The real league is 365 teams on
        a partial schedule, where that term is 1.003 - see the large-league
        test below. 0.5 is never the answer.
        """
        season, league = season_from(PACES, lambda own, opp, lg: own + opp - lg)
        summary = tempo.attach(season)
        self.assertEqual(summary['league_follow'], round(7 / 6, 4))
        self.assertEqual(summary['league_per40'], round(league, 3))
        for tid in PACES:
            block = season[tid]['official_box']['pace']['interaction']
            self.assertAlmostEqual(block['follow'], 7 / 6, places=6)
            self.assertEqual(block['games'], 7)
            # The log is replaced by the resolved points, never published twice.
            self.assertNotIn('log', season[tid]['official_box']['pace'])
            self.assertEqual(len(block['games_logged']), 7)
            self.assertTrue(all(p['opponent_name'] for p in block['games_logged']))

    def test_a_team_that_imposes_its_tempo_reads_below_the_league(self):
        season, _ = season_from(PACES, lambda own, opp, lg: own)
        summary = tempo.attach(season)
        self.assertAlmostEqual(summary['league_follow'], 0.0, places=6)
        self.assertAlmostEqual(season['1']['official_box']['pace']['interaction']['follow'], 0.0, places=6)

    def test_averaging_what_each_team_wants_also_reads_a_unit_slope(self):
        """The other story about a shared possession count, same reference.

        Here a game lands at the midpoint of what the two teams want, so a
        published tempo is a shrunk copy of the want. Measured against those
        published tempos the slope is still 1.0 - which is why the module
        reads 1.0 as neutral and not 0.5.
        """
        league_want = sum(PACES.values()) / len(PACES)
        season, _ = season_from(PACES, lambda own, opp, lg: (own + opp) / 2)
        summary = tempo.attach(season)
        self.assertEqual(summary['league_follow'], round(7 / 6, 4))
        self.assertEqual(summary['league_per40'], round(league_want, 3))

    def test_a_large_league_puts_the_reference_at_one(self):
        """The round-robin tilt is a small-N artifact, not the statistic."""
        wants = {str(i): 60.0 + (i % 17) for i in range(1, 61)}
        season, _ = season_from(wants, lambda own, opp, lg: own + opp - lg)
        self.assertEqual(tempo.attach(season)['league_follow'], round(59 / 58, 4))
        self.assertLess(abs(tempo.attach(season)['league_follow'] - 1.0), .02)

    def test_additive_projection_beats_the_plainer_candidates_when_it_should(self):
        season, _ = season_from(PACES, lambda own, opp, lg: own + opp - lg)
        summary = tempo.attach(season)
        self.assertLess(summary['projection_mae'], summary['midpoint_mae'])
        self.assertLess(summary['projection_mae'], summary['league_only_mae'])
        # The boundary classifies by leaf name, so the errors stay flat and
        # distinctively named rather than nesting generic ones.
        self.assertNotIn('teams', summary)
        self.assertIn('tempo_policy', summary)

    def test_a_short_or_flat_schedule_publishes_no_slope(self):
        few = {tid: PACES[tid] for tid in ('1', '2', '3', '4')}
        season, _ = season_from(few, lambda own, opp, lg: own + opp - lg)
        tempo.attach(season)
        block = season['1']['official_box']['pace']['interaction']
        self.assertIsNone(block['follow'])          # 3 games, under MIN_GAMES
        self.assertEqual(block['games'], 3)
        self.assertIsNotNone(block['vs_faster']['per40'])

        flat = {str(i): 68.0 for i in range(1, 9)}
        season, _ = season_from(flat, lambda own, opp, lg: own + opp - lg)
        summary = tempo.attach(season)
        self.assertIsNone(season['1']['official_box']['pace']['interaction']['follow'])
        self.assertIsNone(summary['league_follow'])  # no opponent spread to fit against

    def test_an_unknown_opponent_is_dropped_rather_than_guessed(self):
        season, _ = season_from(PACES, lambda own, opp, lg: own + opp - lg)
        season['1']['official_box']['pace']['log'].append(
            {'date': '2026-11-30', 'opponent': '999', 'per40': 70.0})
        tempo.attach(season)
        block = season['1']['official_box']['pace']['interaction']
        self.assertNotIn('999', [p['opponent'] for p in block['games_logged']])
        self.assertEqual(block['games'], 7)

    def test_a_team_with_no_resolvable_game_publishes_no_block(self):
        season, _ = season_from(PACES, lambda own, opp, lg: own + opp - lg)
        season['1']['official_box']['pace']['log'] = [
            {'date': '2026-11-20', 'opponent': '999', 'per40': 70.0}]
        tempo.attach(season)
        self.assertNotIn('interaction', season['1']['official_box']['pace'])


class TempoBoundaryTests(unittest.TestCase):
    """Every key tempo.py publishes must classify at the public boundary.

    The first publish run failed on exactly this: ten new keys arrived
    unclassified and scripts/validate_public_fields.py refused the whole
    export. The gate did its job, but nothing in the test suite caught it
    first, so this runs the real classifier over the real output.
    """

    def _classify(self, payload, label):
        sys.path.insert(0, str(ROOT / 'scripts'))
        try:
            import validate_public_fields as gate
        finally:
            sys.path.pop(0)
        spec = json.loads(gate.CLASSIFICATION.read_text(encoding='utf-8'))
        return gate.classify_artifact(spec, payload, label)

    def test_a_published_team_block_classifies(self):
        season, _ = season_from(PACES, lambda own, opp, lg: own + opp - lg)
        tempo.attach(season)
        team = {'official_box': season['1']['official_box']}
        self.assertEqual(self._classify(team, '2027/teams/1.json'), [])

    def test_the_league_summary_classifies(self):
        season, _ = season_from(PACES, lambda own, opp, lg: own + opp - lg)
        summary = tempo.attach(season)
        baselines = {'grade_baselines': {'2027': {'tempo': summary}}}
        self.assertEqual(self._classify(baselines, 'teams.json'), [])


class TempoRenderTests(unittest.TestCase):
    @unittest.skipUnless(NODE, "requires Node")
    def test_the_desk_renders_seconds_the_chart_and_the_empty_states(self):
        result = subprocess.run([NODE, "--test", "tests/cbb_tempo_shift.test.mjs"], cwd=ROOT,
                                capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == '__main__':
    unittest.main()
