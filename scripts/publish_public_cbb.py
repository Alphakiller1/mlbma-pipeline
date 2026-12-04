"""Validate and port a cbb-model factual export. Raw inputs and forecasts are refused."""
from pathlib import Path
from datetime import datetime
import argparse,json,math,sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import validate_public_fields as guard

MIN_ALIGNED_SHARE = 0.97
# A few teams' coordinate feed trails their Basketball Quant rate row by one
# game on any given night: 9 of 365 in the publication this replaces, 11 in the
# next, which is a 97.0% share and refused the whole desk for a fourth day.
# The floor is there for the source-wide case - Basketball Quant stalled five
# days in November 2026 and every team's sections disagreed - so a snapshot
# that is no worse aligned than the live one also publishes, never below the
# hard floor, which stops a slow drift from accumulating one publication at a
# time.
ALIGNMENT_HARD_FLOOR = 0.90
ALIGNMENT_REGRESSION = 0.01
# SportsDataverse reprocesses its whole season release on every build, so a
# corrected possession detector can drop one game from a team's reconciled set
# and move that team's tactical evidence backwards. On 2026-11-25 that happened
# to 2 of 365 teams and refused three days of CBB publication, which froze the
# desk. One team's correction retains that team's published tactics; a share of
# the cohort this large is the source breaking, and retains everything.
TACTICAL_RETENTION_SHARE = 0.03


def aligned_sample_share(contexts):
    aligned = rated = 0
    for context in contexts:
        games = context['rates'].get('games_all')
        if not games:
            continue
        rated += 1
        shots = context['shots']['coordinates']['offense']['totals']['games']
        pace = ((context.get('official_box') or {}).get('pace') or {}).get('games')
        aligned += shots == games and pace in (games, games - 1)
    return aligned / rated if rated else 1.0

def alignment_admissible(share, published):
    """May a snapshot aligned this well replace the live one?

    At or above the target, always. Below it, only while the live publication
    is no better aligned (within a tolerance) and the hard floor holds. With
    nothing published yet, the target is the only test.
    """
    if share >= MIN_ALIGNED_SHARE:
        return True
    if published is None or share < ALIGNMENT_HARD_FLOOR:
        return False
    return share >= published - ALIGNMENT_REGRESSION


def rebuild_rank_payloads(staged, contexts):
    """Make aggregate ranks describe every validated team, including skipped files."""
    from pipeline.cbb_public.export import grade_baselines, split_matchup_ranks
    baselines = {str(year): grade_baselines(contexts, year) for year in (2026, 2027)}
    rebuilt = split_matchup_ranks(baselines)
    for index, (rel, value) in enumerate(staged):
        if rel.name == 'matchup-ranks.json':
            staged[index] = (rel, rebuilt)
        elif rel.name == 'teams.json':
            # A rebuild only recomputes the groups grade_baselines() owns. The
            # export publishes blocks of its own beside them - the league tempo
            # summary - so a group the rebuild does not produce is carried
            # forward instead of being dropped. Rebuilt groups still win.
            exported = value.get('grade_baselines') or {}
            merged = {year: {**(exported.get(year) or {}), **groups}
                      for year, groups in baselines.items()}
            staged[index] = (rel, {**value, 'grade_baselines': merged})
    return staged


def validate_context(value,old=None,division=None):
    if not isinstance(value.get('identity',{}).get('name'),str):raise ValueError('Missing team identity')
    for k,n in value['rates'].items():
        if n is not None and (not isinstance(n,(int,float)) or not math.isfinite(n) or n<0):raise ValueError('Invalid CBB rate: '+k)
        if n is not None and k.startswith('efg_') and n>1.5:raise ValueError('eFG uses a fraction, not a 0–100 percentage')
        if n is not None and k.startswith(('fg2_pct','fg3_pct')) and n>1:raise ValueError('FG percentage uses a fraction')
    if (box:=value.get('official_box')):
        if value['season']!=2027 or box['games']<1:raise ValueError('Invalid supplemental box score sample')
        if box.get('rates') and (set(box['rates'])!=set(value['rates']) or box['rates']['games_all']!=box['games']):
            raise ValueError('Supplemental team-rate contract mismatch')
        pace=box.get('pace') or {}
        for key,n in pace.items():
            if key.endswith('per40') and not 20<=n<=120:raise ValueError('Box-estimated pace outside range')
        if pace and not 1<=pace.get('games',0)<=box['games']:raise ValueError('Box pace sample does not reconcile')
        for key in ('fast_break_points','points_off_turnovers'):
            if sample:=box.get(key):
                if not 1<=sample['games']<=box['games'] or not all(
                    math.isfinite(sample[k]) and sample[k]>=0 for k in ('scored','allowed')
                ):raise ValueError('Invalid ESPN box scoring sample: '+key)
        if groups:=box.get('starter_groups'):
            if sum(r['games'] for r in groups)>box['games'] or not math.isclose(sum(r['usage'] for r in groups),1):
                raise ValueError('ESPN starting-group counts do not reconcile')
        if players:=box.get('players'):
            if len({p['athlete_id'] for p in players})!=len(players) or any(
                not p['Name'] or not 1<=p['G']<=box['games'] or not 0<=p['Min_pct']<=100
                or any(p[k] is not None and (not math.isfinite(p[k]) or p[k]<0) for k in ('Pts','Reb','Ast','TS'))
                for p in players
            ):raise ValueError('Invalid ESPN player rotation sample')
    if (press:=value.get('pressure')):
        if press.get('window_seconds')!=10 or not 1<=press.get('games',0):raise ValueError('Invalid pressure sample')
        for side,keys in (('defense',('forced','steals')),('offense',('lost','stolen'))):
            part=press[side];n=part['after_score']
            if not 0<=part[keys[1]]<=part[keys[0]]<=n:raise ValueError('Pressure counts do not reconcile')
            for k in keys:
                rate=part[k+'_per100']
                if (rate is None)!=(not n) or (n and (abs(rate-100*part[k]/n)>0.01 or rate>30)):
                    raise ValueError('Pressure rate does not match its counts')
        # Fewer games over the same or a later window is lost data; a window that
        # ends earlier (live feeds held to the team-rate day) may count fewer.
        before=old.get('pressure') if old and old['season']==value['season'] else None
        if before and before['games']>press['games'] and (press.get('data_through') or '')>=(before.get('data_through') or ''):
            raise ValueError('Pressure sample regressed; existing publication retained')
    if (adj:=value.get('adjusted')):
        rec,exp=adj['record'],adj['expected_record']
        if rec['wins']+rec['losses']>rec['games'] or abs(exp['wins']+exp['losses']-rec['games'])>0.2:
            raise ValueError('Power record does not reconcile')
        for key in ('net','offense','defense','schedule','schedule_offense','schedule_defense','luck'):
            e=adj[key]
            if not (math.isfinite(e['value']) and 1<=e['rank']<=e['of']<=400):raise ValueError('Invalid power place: '+key)
        if not (60<=adj['offense']['value']<=160 and 60<=adj['defense']['value']<=160):raise ValueError('Power rating outside range')
    for g in value.get('games') or []:
        if g.get('adj_points') is not None and (g.get('points') is None or abs(g['adj_points']-g['points'])>30):
            raise ValueError('Noise-adjusted score does not follow its final')
        for key,e in (g.get('box') or {}).items():
            low,high=(20,120) if key=='pace' else (0,1)
            if not (low<=e['value']<=high and 1<=e['rank']<=e['of']):raise ValueError('Invalid game box line: '+key)
    for family in value['shots'].values():
        for p in family.values():
            if {z['id'] for z in p['zones']}!={'atr2','paint2','mid2','c3','atb3','heave3'}:raise ValueError('Incomplete zone schema')
            if sum(z['attempts'] for z in p['zones'])!=p['totals']['attempts']:raise ValueError('Shot count reconciliation failed')
            for z in p['zones']:
                if not 0<=z['made']<=z['attempts']:raise ValueError('Invalid zone counts')
                expected=z['made']/z['attempts'] if z['attempts'] else None
                if expected is None and z['fg_pct'] is not None:raise ValueError('Zero-attempt zone must be null')
                if expected is not None and abs(z['fg_pct']-expected)>1e-9:raise ValueError('Zone FG% does not match its counts')
    tactics=value.get('observed_tactics')
    if tactics:
        if tactics.get('season')!=value['season']:raise ValueError('Tactical season mismatch')
        for family in ('personnel','situations','restart_contexts'):
            for row in tactics.get(family,[]):
                n=row['possessions'];points=row['points']
                if n<0 or points<0 or (n and abs(row['ppp']-points/n)>1e-9):raise ValueError('Invalid tactical efficiency')
                if not n and row['ppp'] is not None:raise ValueError('Zero tactical sample must be null')
                if row.get('ppp_grade') and not row['sample_qualified']:raise ValueError('Thin tactical sample graded')
        for row in tactics['position_size']:
            if row['players']<1 or not 55<=row['mean_height_inches']<=100:raise ValueError('Invalid roster height')
    if old:
        new_n,old_n=value['rates'].get('games_all') or 0,old['rates'].get('games_all') or 0
        if new_n<old_n:
            # A team without a D-I rate row is measured over all its finals; when
            # its D-I row arrives the count drops to its D-I finals - a correction
            # (Missouri State 4 -> 1, 2026-11-19), not a regression. Any other
            # drop still keeps the existing publication.
            through=value.get('data_through')
            d1=sum(1 for g in value.get('games') or [] if g.get('points') is not None
                   and (not through or g['date']<=through) and division and g.get('opponent_id') in division)
            if not (division and new_n>=d1 and old_n>d1):
                raise ValueError('Team game count regressed; existing publication retained')
        if old.get('players') and not value.get('players'):raise ValueError('Player coverage regressed; existing publication retained')
        prior=old.get('observed_tactics') or {}
        if tactics and prior.get('data_through') and (tactics.get('data_through') or '')<prior['data_through']:
            # Reported to the caller, which keeps this team's published tactics
            # as one consistent block and holds the whole publication only when
            # too much of the cohort regresses at once.
            return 'tactics'

def publish(source):
    source=Path(source).resolve();manifest=json.loads((source/'manifest.json').read_text(encoding='utf-8'))
    if manifest.get('sport')!='cbb' or set(manifest.get('seasons',[]))!={2026,2027}:raise ValueError('Wrong competition or seasons')
    spec=json.loads(guard.CLASSIFICATION.read_text(encoding='utf-8'));restricted=json.loads(guard.RESTRICTED.read_text(encoding='utf-8'))
    files=sorted(source.rglob('*.json'));staged=[];contexts={}
    divisions={year:{f.stem for f in (source/str(year)/'teams').glob('*.json')} for year in (2026,2027)}
    retained_tactics={}
    for file in files:
        value=json.loads(file.read_text(encoding='utf-8'));issues=guard.classify_artifact(spec,value,str(file.relative_to(source)))
        def check(v):
            if isinstance(v,dict):
                for k,x in v.items():
                    if k in restricted['forbidden_keys']:raise ValueError('Restricted CBB field: '+k)
                    check(x)
            elif isinstance(v,list):
                for x in v:check(x)
        check(value)
        if issues:raise ValueError('\n'.join(issues[:40]))
        if file.parent.name=='teams':
            old=ROOT/'data/public/cbb'/file.relative_to(source)
            previous=json.loads(old.read_text(encoding='utf-8')) if old.is_file() else None
            verdict=validate_context(value,previous,divisions.get(value.get('season')))
            if verdict=='tactics':
                # Keep the vintage whole: pace, personnel, situations, restarts
                # and data_through all come from the publication they were
                # measured in, and the retained block is classified again.
                value['observed_tactics']=previous['observed_tactics']
                retained_tactics.setdefault(value['season'],[]).append(value['identity']['name'])
                if (issues:=guard.classify_artifact(spec,value,str(file.relative_to(source)))):
                    raise ValueError(chr(10).join(issues[:40]))
            contexts[(value['season'], file.stem)] = value
            if previous and value['season']<manifest['season']:
                before=previous.get('observed_tactics') or {}
                after=value.get('observed_tactics') or {}
                if before and after and previous=={**value,'observed_tactics':{
                    **after,'retrieved_at_utc':before.get('retrieved_at_utc')}}:
                    continue
        staged.append((file.relative_to(source),value))
    if retained_tactics:
        # The export built matchup-ranks.json and teams.json from the contexts
        # it had, before a retained team's published tactics were put back. The
        # ranks a reader sees must be the ranks of the evidence beside them, so
        # they are rebuilt from the staged contexts.
        if contexts:
            staged = rebuild_rank_payloads(staged, contexts)
    for season,names in sorted(retained_tactics.items()):
        cohort=len(divisions.get(season) or ())
        limit=max(5,round(TACTICAL_RETENTION_SHARE*cohort))
        if len(names)>limit:
            raise ValueError(f'Tactical evidence regressed for {len(names)} of {cohort} {season} teams; existing publication retained')
        print(f"::warning::{season}: kept the published tactics of {len(names)} team(s) whose reconciled "
              f"evidence moved backwards: {', '.join(sorted(names))}")
    for year in [2026,2027]:
        if len(list((source/f'{year}/teams').glob('*.json')))!=365:raise ValueError('Incomplete CBB cohort; retaining existing publication')
    sample_share = aligned_sample_share(value for rel, value in staged if rel.parts[:2] == ('2027', 'teams'))
    target=ROOT/'data/public/cbb';old=target/'manifest.json'
    live_share = aligned_sample_share(
        json.loads(path.read_text(encoding='utf-8')) for path in (target/'2027/teams').glob('*.json')
    ) if (target/'2027/teams').is_dir() else None
    if not alignment_admissible(sample_share,live_share):
        raise ValueError(f'CBB rates, shots and pace align for {sample_share:.1%}'
                         + (f' against {live_share:.1%} published' if live_share is not None else '')
                         + '; retaining existing publication')
    if sample_share < MIN_ALIGNED_SHARE:
        print(f'::warning::CBB rates, shots and pace align for {sample_share:.1%} '
              f"({live_share:.1%} published); a few shot charts trail their rate row.")
    if old.exists():
        previous_cutoff=json.loads(old.read_text(encoding='utf-8')).get('data_through_utc')
        cutoff=manifest.get('data_through_utc')
        if previous_cutoff and (not cutoff or datetime.fromisoformat(previous_cutoff)>datetime.fromisoformat(cutoff)):
            previous_share = live_share if live_share is not None else 1.0
            if not cutoff or previous_share >= ALIGNMENT_HARD_FLOOR:
                raise ValueError('Older evidence would replace newer evidence')
            print(f'Correcting the previous misaligned CBB cutoff ({previous_share:.1%} of teams aligned).')
    # Validate every file first; each destination replacement is atomic.
    for rel,value in staged:
        dest=target/rel;dest.parent.mkdir(parents=True,exist_ok=True);temp=dest.with_suffix('.json.tmp')
        temp.write_text(json.dumps(value,ensure_ascii=False,allow_nan=False,separators=(',',':')),encoding='utf-8');temp.replace(dest)
    print(f'Published {len(staged)} factual CBB files; no model outputs.')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--source',required=True);publish(p.parse_args().source)
