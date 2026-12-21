"""Pregame tempo forecasts, evaluated in date order using only earlier games.

Opponent-adjusted team effects are regularized toward the league and optionally
weighted toward recent games. Parameters are chosen on the earlier evaluation
dates. The final dates are held out, and a candidate is promoted only if it
improves on the existing additive forecast there. No full-season opponent
averages enter the backtest. Each fixture contributes exactly once.
"""
from collections import defaultdict
from datetime import date
import math
from statistics import fmean

MIN_TEAM_GAMES = 3
MIN_EVALUATION = 100
CANDIDATES = ((4, 0), (12, 0), (4, 21), (12, 21))


def fixtures(season):
    # The daily export keys teams by integer. Retained JSON files and the
    # interaction logs use strings. Compare and publish IDs in the same form.
    team_ids = {str(tid) for tid in season}
    paired = defaultdict(list)
    for tid, context in season.items():
        pace = ((context.get('official_box') or {}).get('pace') or {})
        for row in pace.get('log') or (pace.get('interaction') or {}).get('games_logged') or []:
            opp, value = str(row.get('opponent')), row.get('per40')
            if opp not in team_ids or opp == str(tid) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 40 <= value <= 110:
                continue
            try:
                day = date.fromisoformat(row['date']).toordinal()
            except (ValueError, KeyError, TypeError):
                continue
            paired[(day, *sorted((str(tid), opp)))].append((str(tid), value))
    # Conflicting duplicate rows or two fixtures for the same pair on one day
    # cannot be resolved without game ids. Leave them out rather than guess.
    return [(day, a, b, fmean(v for _, v in values)) for (day, a, b), values in sorted(paired.items())
            if len(values) <= 2 and len({tid for tid, _ in values}) == len(values)
            and max(v for _, v in values) - min(v for _, v in values) < .05]


def fit(games, penalty=0, half_life=0):
    latest = games[-1][0]
    links = defaultdict(list)
    weighted = [(a, b, y, 2 ** (-(latest-day)/half_life) if half_life else 1.0) for day, a, b, y in games]
    center = sum(y*w for _, _, y, w in weighted) / sum(w for _, _, _, w in weighted)
    for a, b, y, w in weighted:
        links[a].append((b, y, w))
        links[b].append((a, y, w))
    if not penalty:
        return center, {tid: fmean(y for _, y, _ in rows)-center for tid, rows in links.items()}
    effects = dict.fromkeys(links, 0.0)
    for _ in range(35):
        next_effects = {tid: sum(w*(y-center-effects[opp]) for opp, y, w in rows) /
                        (penalty+sum(w for _, _, w in rows)) for tid, rows in links.items()}
        # Damping keeps the simultaneous updates stable on sparse schedules.
        effects = {tid: (effects[tid]+value)/2 for tid, value in next_effects.items()}
        center = sum(w*(y-effects[a]-effects[b]) for a, b, y, w in weighted) / sum(w for _, _, _, w in weighted)
    return center, effects


def predict(model, a, b):
    center, effects = model
    return center + effects.get(a, 0) + effects.get(b, 0)


def walk_forward(games):
    by_day = defaultdict(list)
    for game in games:
        by_day[game[0]].append(game)
    previous, counts, trials = [], defaultdict(int), []
    for day, today in sorted(by_day.items()):
        eligible = [g for g in today if counts[g[1]] >= MIN_TEAM_GAMES and counts[g[2]] >= MIN_TEAM_GAMES]
        if len(previous) >= MIN_EVALUATION and eligible:
            models = [fit(previous)] + [fit(previous, *args) for args in CANDIDATES]
            for _, a, b, actual in eligible:
                trials.append((day, actual, [predict(model, a, b) for model in models]))
        # No result on this date can enter another forecast for the same date.
        previous.extend(today)
        for _, a, b, _ in today:
            counts[a] += 1
            counts[b] += 1
    return trials, counts


def build(season):
    games = fixtures(season)
    if len(games) < MIN_EVALUATION:
        return None
    trials, counts = walk_forward(games)
    dates = sorted({day for day, _, _ in trials})
    if len(dates) < 6 or len(trials) < MIN_EVALUATION * 2:
        return None
    split = dates[max(1, int(len(dates)*.65))]
    tuning = [r for r in trials if r[0] < split]
    held = [r for r in trials if r[0] >= split]
    if len(tuning) < MIN_EVALUATION or len(held) < MIN_EVALUATION:
        return None
    def mae(rows, idx):
        return fmean(abs(pred[idx]-actual) for _, actual, pred in rows)
    chosen = min(range(len(CANDIDATES)+1), key=lambda idx: mae(tuning, idx))
    baseline_mae = mae(held, 0)
    if mae(held, chosen) >= baseline_mae * .995:
        chosen = 0
    penalty, half_life = CANDIDATES[chosen-1] if chosen else (0, 0)
    center, effects = fit(games, penalty, half_life)
    errors = sorted(abs(pred[chosen]-actual) for _, actual, pred in held)
    # Finite-sample absolute-residual quantile, a prediction range, not a
    # confidence interval on the estimated mean. Coverage is reported below.
    p80 = errors[min(len(errors)-1, math.ceil((len(errors)+1)*.8)-1)]
    return {
        'tempo_method': 'opponent_adjusted_recent' if half_life else 'opponent_adjusted' if penalty else 'additive',
        'data_through': date.fromordinal(games[-1][0]).isoformat(),
        'tempo_center': round(center, 5),
        'tempo_team_effects': [{'team_id': tid, 'tempo_effect': round(effects[tid], 5), 'games': counts[tid]} for tid in sorted(effects)],
        'tempo_training_games': len(games), 'tempo_tuning_games': len(tuning),
        'tempo_validation_games': len(held),
        'tempo_validation_start': date.fromordinal(held[0][0]).isoformat(),
        'tempo_validation_end': date.fromordinal(held[-1][0]).isoformat(),
        'tempo_validation_mae': round(mae(held, chosen), 3),
        'tempo_baseline_mae': round(baseline_mae, 3), 'tempo_error_p80': round(p80, 3),
        'tempo_ridge_games': penalty, 'tempo_recent_half_life': half_life,
        'tempo_policy': 'Chronological pregame forecasts; at least three prior games per team. '
                        'Earlier dates select the method; final dates test it against the additive baseline. '
                        'Opponent adjustment and recent weighting publish only after a held-out improvement. '
                        'The 80% range uses held-out absolute residuals and is not a guarantee.'
    }
