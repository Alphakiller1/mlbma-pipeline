"""Each team's tempo against the tempo it met.

Pace is published as a season average, which cannot say whether a team set
that tempo or took the one it was given. A 17.7s team that played only
walk-it-up opponents and a 17.7s team that dragged sprinters down to its own
speed are the same number and a different team.

This module keeps every game's tempo beside the opponent it was played
against, so the desk can show the two separately:

* ``base`` - the team's own season tempo, the figure already published.
* ``follow`` - how far a game's tempo moved when the opponent's tempo moved,
  the slope of game tempo on the opponent's own season tempo.

  The reference is 1.0, and it is worth saying why, because 0.5 is the
  tempting answer and it is wrong. Possessions are shared, so a game lands
  between what the two teams want. But a team's published tempo is already
  the average of games played that way, so it is a shrunk copy of what the
  team wants, not the thing itself. Run the algebra for either story - a
  league that adds the two tendencies, or one that averages what each team
  wants - and the slope against the published tempo comes out at 1.0 both
  times. The unit tests pin both.

  So ``follow`` reads as the share of an opponent's tempo that passes
  straight through: near 1.0 a team plays the game its opponent wanted, near
  0.0 it plays its own whatever it meets. The pooled league slope is measured
  here rather than assumed, and published as the line to read against.

Nothing here ranks a team or says who a matchup favours: the per-game points
are published so the desk can draw them and the reader can see the spread
they came from (`design` rule, evidence over verdicts).
"""

from statistics import fmean as mean
from . import tempo_projection


# A slope needs a schedule that actually varied in tempo. Below this many
# games, or with the opponents effectively all the same speed, the fit is a
# line through noise and is published as None rather than a number.
MIN_GAMES = 6
MIN_SPREAD = 1.0  # possessions per 40, standard deviation of opponent tempo


def _base(context):
    pace = ((context.get('official_box') or {}).get('pace') or {})
    value = pace.get('estimated_per40')
    return value if isinstance(value, (int, float)) else None


def _slope(points):
    """OLS slope of game tempo on opponent tempo, with an intercept."""
    xs = [p['opponent_per40'] for p in points]
    ys = [p['per40'] for p in points]
    mx, my = mean(xs), mean(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx <= 0:
        return None, 0.0
    spread = (sxx / len(xs)) ** .5
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx, spread


def attach(season, *, identity=None):
    """Resolve each logged opponent's own tempo and measure the response.

    season: {team_id: context}. Mutates each context's published pace block
    and returns the league summary the desk prints beside a projection.
    """
    bases = {str(tid): _base(c) for tid, c in season.items()}
    bases = {tid: value for tid, value in bases.items() if value is not None}
    if not bases:
        return None
    league = mean(bases.values())
    names = {}
    for tid, context in season.items():
        ident = (context.get('identity') or {})
        names[str(tid)] = ident.get('short_name') or ident.get('name')
    projected = []  # (predicted, actual) over every logged game, for the error
    for tid, context in season.items():
        pace = ((context.get('official_box') or {}).get('pace') or {})
        log = pace.pop('log', None) or (pace.get('interaction') or {}).get('games_logged')
        if not log:
            continue
        own = bases.get(str(tid))
        points = []
        for row in log:
            opponent = str(row.get('opponent'))
            against = bases.get(opponent)
            if against is None or not isinstance(row.get('per40'), (int, float)):
                continue
            points.append({'date': row['date'], 'opponent': opponent,
                           'opponent_name': names.get(opponent),
                           'opponent_per40': against, 'per40': row['per40']})
            if own is not None:
                projected.append((own + against - league, row['per40']))
        if not points:
            continue
        follow, spread = (None, 0.0) if len(points) < MIN_GAMES else _slope(points)
        if spread < MIN_SPREAD:
            follow = None
        faster = [p['per40'] for p in points if p['opponent_per40'] > league]
        slower = [p['per40'] for p in points if p['opponent_per40'] <= league]
        pace['interaction'] = {
            'base': own, 'league_per40': league, 'games': len(points),
            'follow': follow, 'opponent_spread': spread,
            'vs_faster': {'games': len(faster), 'per40': mean(faster) if faster else None},
            'vs_slower': {'games': len(slower), 'per40': mean(slower) if slower else None},
            'games_logged': points,
        }
    return _summary(season, bases, league, projected)


def summary(season):
    """Rebuild the league record from retained team logs after publisher merges."""
    bases = {str(tid): _base(c) for tid, c in season.items() if _base(c) is not None}
    if not bases:
        return None
    league = mean(bases.values())
    projected = []
    for tid, context in season.items():
        pace = ((context.get('official_box') or {}).get('pace') or {})
        for p in (pace.get('interaction') or {}).get('games_logged') or []:
            if str(tid) in bases and str(p.get('opponent')) in bases:
                projected.append((bases[str(tid)] + bases[str(p['opponent'])] - league, p['per40']))
    return _summary(season, bases, league, projected)


def _summary(season, bases, league, projected):
    """The league's own slope, and how well a projection has actually done.

    The projection the desk prints is additive - a team's tempo plus its
    opponent's, less the league's, which is what a shared possession count
    implies. It is published next to the error it earned over every logged
    game this season, and next to the plainer midpoint of the two tempos, so
    the choice is visible rather than asserted.
    """
    pooled, weight = 0.0, 0.0
    for context in season.values():
        block = ((context.get('official_box') or {}).get('pace') or {}).get('interaction') or {}
        points = block.get('games_logged') or []
        if len(points) < MIN_GAMES:
            continue
        slope, spread = _slope(points)
        if slope is None or spread < MIN_SPREAD:
            continue
        pooled += slope * len(points)
        weight += len(points)
    # Flat, distinctive keys: the public boundary classifies by leaf name, so
    # a nested {additive, midpoint, league_only} would put three very generic
    # names into the global classification spec (scripts/validate_public_fields.py).
    errors = {}
    if projected:
        errors['projection_mae'] = round(mean(abs(p - a) for p, a in projected), 3)
        errors['midpoint_mae'] = round(mean(abs((p + league) / 2 - a) for p, a in projected), 3)
        errors['league_only_mae'] = round(mean(abs(league - a) for p, a in projected), 3)
    forecast = tempo_projection.build(season)
    return {'league_per40': round(league, 3),
            'games': len(projected), 'league_follow': round(pooled / weight, 4) if weight else None,
            **errors,
            **({'tempo_model': forecast} if forecast else {}),
            'tempo_policy': 'Game tempo is possessions per 40 over both teams, overtime normalized, '
                            'from ESPN final boxes. The additive fit errors describe the same logged '
                            'sample, not pregame accuracy. Pregame forecasts and chronological '
                            'validation are published separately under tempo_model.'}
