"""Predictive tempo must earn its improvement without seeing the next result."""
import copy
from datetime import date, timedelta
import math
import unittest
from unittest.mock import patch

from pipeline.cbb_public import tempo_projection as tp


def season():
    contexts = {str(i): {'official_box': {'pace': {'log': []}}} for i in range(20)}
    start = date(2026, 11, 1)
    ring = list(contexts)
    for day in range(44):
        for i in range(10):
            a, b = ring[i], ring[-i-1]
            actual = 70 + (int(a)%7-3) + (int(b)%7-3) + math.sin(day+i)*2
            for own, opp in ((a,b),(b,a)):
                contexts[own]['official_box']['pace']['log'].append({
                    'date': (start+timedelta(days=day)).isoformat(), 'opponent': opp,
                    'per40': actual, 'opponent_per40': 999})
        ring = [ring[0],ring[-1],*ring[1:-1]]
    return contexts


class TempoProjectionTests(unittest.TestCase):
    def test_numeric_export_keys_match_published_team_files(self):
        published = season()
        exported = {int(tid): team for tid, team in published.items()}
        self.assertEqual(tp.fixtures(exported), tp.fixtures(published))

    def test_game_is_counted_once_and_invalid_or_conflicting_rows_are_omitted(self):
        s = season()
        self.assertEqual(len(tp.fixtures(s)), 440)
        log = s['0']['official_box']['pace']['log']
        log.append(copy.deepcopy(log[0]))
        log.append({'date':'2026-11-01','opponent':'bad','per40':70})
        log.append({'date':'bad','opponent':'1','per40':70})
        self.assertEqual(len(tp.fixtures(s)), 439)

    def test_every_forecast_uses_strictly_earlier_dates(self):
        games = tp.fixtures(season())
        # Encode the newest training date as the prediction so the test can
        # inspect every forecast, including both sides on the same date.
        with patch.object(tp, 'fit', side_effect=lambda rows,*args: rows[-1][0]), \
             patch.object(tp, 'predict', side_effect=lambda model,*args:model):
            trials, _ = tp.walk_forward(games)
        self.assertGreater(len(trials), 200)
        self.assertTrue(all(last < day for day,_,preds in trials for last in preds))

    def test_future_full_season_opponent_averages_are_never_features(self):
        s = season()
        before = tp.build(s)
        for c in s.values():
            for row in c['official_box']['pace']['log']:
                row['opponent_per40'] = -10000
        self.assertEqual(tp.build(s), before)
        self.assertGreaterEqual(before['tempo_validation_games'], 100)
        self.assertLessEqual(before['tempo_validation_mae'], before['tempo_baseline_mae'])
        self.assertGreater(before['tempo_error_p80'], 0)

    def test_small_sample_is_not_presented_as_validated(self):
        s = season()
        for c in s.values():
            c['official_box']['pace']['log'] = c['official_box']['pace']['log'][:5]
        self.assertIsNone(tp.build(s))

    def test_opponent_adjusted_fit_shrinks_thin_samples(self):
        games = tp.fixtures(season())[:100]
        _, raw = tp.fit(games)
        _, adjusted = tp.fit(games, 12)
        self.assertLess(sum(v*v for v in adjusted.values()), sum(v*v for v in raw.values()))


if __name__ == '__main__':
    unittest.main()
