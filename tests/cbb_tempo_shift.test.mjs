import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import vm from 'node:vm';

const root = new URL('../', import.meta.url);
const source = readFileSync(new URL('dashboard/public_game_detail.js', root), 'utf8');

function declaration(name, oneLine = false) {
  const start = source.indexOf(`  function ${name}(`);
  assert.ok(start >= 0, name);
  const end = oneLine ? source.indexOf('\n', start) : source.indexOf('\n  }', start) + 4;
  return source.slice(start, end);
}

// A pool of season tempos, in possessions per 40, as pace_samples publishes it.
const POOL = [62, 64, 65, 66, 67, 67.9, 68, 69, 69.5, 70, 71, 73];

function sandboxFor(baselines) {
  const window = { ChaseSportCBB: {
    baseline: (year, group, key) => (baselines[group] || {})[key] || null
  } };
  const sandbox = vm.createContext({ window, global: window,
    esc: String,
    cbbYear: () => 2027,
    cbbSeason: () => '2026–27',
    cbbSchool: (game, side) => (side === 'away' ? 'Robert Morris' : 'IU Indy'),
    cbbTeam: (game, side) => game[side],
    cbbTactics: (game, side) => (game[side] || {}).observed_tactics,
    cbbPanel: (title, caption, body) => ({ title, caption, body }),
    cbbTable: (head, rows) => '<<TABLE>>' + JSON.stringify({ head, rows }) + '<</TABLE>>',
    pending: text => '<p class="pending">' + text + '</p>',
    ordinal: () => 'th',
    // Mirrors the real scale closely enough to assert direction: the top of a
    // ranking is the good end and the bottom is the bad one.
    rankTone: (rank, of) => (rank <= of / 3 ? 'c-elite' : rank > (2 * of) / 3 ? 'c-poor' : 'c-average'),
    // Mirrors the real badge closely enough to assert the tone it is given.
    rankBadge: (p, tone) => `<span class="ca-rank ${tone || ''}" data-rank="${p.rank}" ` +
      `data-rank-of="${p.of}">${p.rank}</span>`
  });
  vm.runInContext(readFileSync(new URL('dashboard/chase_icons.js', root), 'utf8'), sandbox);
  // The desk reads `ChaseIcons` bare, as a browser global rather than off
  // `window`, so the sandbox has to carry it the same way.
  sandbox.ChaseIcons = window.ChaseIcons;
  for (const name of ['cbbNumber', 'cbbPlural', 'cbbMissing', 'paceKey']) {
    vm.runInContext(declaration(name, true), sandbox);
  }
  for (const name of ['cbbPlace', 'cbbRanked', 'cbbPace', 'cbbTempoShift']) {
    vm.runInContext(declaration(name), sandbox);
  }
  return sandbox;
}

function paceTable(games = {}, pools = { estimated_per40: POOL }) {
  const sandbox = sandboxFor({ pace_samples: pools });
  const panel = sandbox.cbbPace({
    away: { official_box: { games: 5, pace: { estimated_per40: 67.9, recent5_estimated_per40: 67.7, games: 5 } } },
    home: { official_box: { games: 5, pace: { estimated_per40: 69.5, recent5_estimated_per40: 69.0, games: 5 } } },
    ...games
  });
  return JSON.parse(panel.body.split('<<TABLE>>')[1].split('<</TABLE>>')[0]);
}

test('tempo reads as seconds a possession, and keeps possessions underneath', () => {
  const { head, rows } = paceTable({});
  assert.deepEqual(rows.map(r => r[0]),
    ['Seconds per possession', 'Possessions per 40', 'D-I games']);
  assert.equal(head[0], 'Metric');
  // 1200 / 67.9 = 17.67s; 1200 / 69.5 = 17.27s.
  assert.match(rows[0][1], /17\.7s/);
  assert.match(rows[0][2], /17\.3s/);
  // The familiar figure is still printed, and only once, unranked.
  assert.equal(rows[1][1], '67.9');
  assert.equal(rows[1][2], '69.5');
  assert.ok(!rows[1][1].includes('data-rank'));
});

test('the slow end takes snails, the fast end lightning, in seconds', () => {
  // 1200 / 62 = 19.4s is the longest possession in the pool and so the
  // slowest tempo in it; 1200 / 73 = 16.4s is the shortest and the fastest.
  // Reading the raw seconds the other way round is the bug this guards.
  const { rows } = paceTable({
    away: { official_box: { games: 5, pace: { estimated_per40: 62, games: 5 } } },
    home: { official_box: { games: 5, pace: { estimated_per40: 73, games: 5 } } }
  });
  const [, slowest, fastest] = rows[0];
  assert.match(slowest, /19\.4s/);
  assert.match(slowest, /data-pace-direction="slow" data-pace-tier="3"/);
  assert.match(fastest, /16\.4s/);
  assert.match(fastest, /data-pace-direction="fast" data-pace-tier="3"/);
  // Fastest first, so the slowest team ranks last of the pool.
  const place = cell => Number(/data-rank="(\d+)"/.exec(cell)[1]);
  assert.equal(place(fastest), 1);
  assert.equal(place(slowest), 12);
  assert.match(slowest, /of 12 teams/);
});

test('the published ranks are the ones pace already earned', () => {
  // The screenshot pair: 67.9 trails 69.5, before and after the inversion.
  const { rows } = paceTable();
  const place = cell => Number(/data-rank="(\d+)"/.exec(cell)[1]);
  assert.ok(place(rows[0][1]) > place(rows[0][2]));
});

test('a last-five row appears only once a team has played more than five', () => {
  const played = games => ({
    away: { official_box: { games, pace: { estimated_per40: 67.9, recent5_estimated_per40: 67.7, games } } },
    home: { official_box: { games, pace: { estimated_per40: 69.5, recent5_estimated_per40: 69.0, games } } }
  });
  const sandbox = sandboxFor({ pace_samples: { estimated_per40: POOL } });
  assert.match(sandbox.cbbPace(played(7)).body, /Last 5 seconds per possession/);
  assert.ok(!sandbox.cbbPace(played(5)).body.includes('Last 5 seconds per possession'));
});

test('both rows rank in one pool, so the column reads downwards', () => {
  // The desk used to rank the season in 365 teams and the last five in 330,
  // which let a SLOWER last-five print a BETTER rank than the season above
  // it. Both rows now place against the same season-tempo pool.
  const sandbox = sandboxFor({ pace_samples: { estimated_per40: POOL, recent5_estimated_per40: [17, 18] } });
  const { rows } = JSON.parse(sandbox.cbbPace({
    away: { official_box: { games: 7, pace: { estimated_per40: 67.9, recent5_estimated_per40: 67.7, games: 7 } } },
    home: { official_box: { games: 7, pace: { estimated_per40: 69.5, recent5_estimated_per40: 69.0, games: 7 } } }
  }).body.split('<<TABLE>>')[1].split('<</TABLE>>')[0]);
  const season = rows.find(r => r[0] === 'Seconds per possession');
  const last5 = rows.find(r => r[0] === 'Last 5 seconds per possession');
  const place = cell => Number(/data-rank="(\d+)"/.exec(cell)[1]);
  const of = cell => Number(/data-rank-of="(\d+)"/.exec(cell)[1]);
  assert.equal(of(season[1]), 12);
  assert.equal(of(last5[1]), 12);           // not the 2-team recent pool
  assert.match(season[1], /of 12 teams/);
  assert.match(last5[1], /of 12 teams/);
  // 67.7 possessions (17.73s) is slower than 67.9 (17.67s), so it must rank
  // behind it, not ahead of it.
  assert.ok(place(last5[1]) > place(season[1]),
    `last five ${place(last5[1])} should trail the season ${place(season[1])}`);
});

test('faster grades better and slower grades worse', () => {
  // Owner 2026-12-03. 62 possessions is 19.4s a possession, the slow end of
  // this pool; 73 is 16.4s, the fast end.
  const { rows } = paceTable({
    away: { official_box: { games: 5, pace: { estimated_per40: 62, games: 5 } } },
    home: { official_box: { games: 5, pace: { estimated_per40: 73, games: 5 } } }
  });
  assert.match(rows[0][1], /ca-basketball-value c-poor/);
  assert.match(rows[0][2], /ca-basketball-value c-elite/);
});

test('the value, its pill and its icon all carry one reading', () => {
  // The colour comes off the rank the pill prints, so the three can never
  // disagree about which way a team plays.
  const { rows } = paceTable({
    away: { official_box: { games: 5, pace: { estimated_per40: 62, games: 5 } } },
    home: { official_box: { games: 5, pace: { estimated_per40: 73, games: 5 } } }
  });
  assert.match(rows[0][1], /class="ca-rank c-poor"/);
  assert.match(rows[0][1], /data-pace-direction="slow"/);
  assert.match(rows[0][2], /class="ca-rank c-elite"/);
  assert.match(rows[0][2], /data-pace-direction="fast"/);
});

test('a team two thirds down the league shows a snail, not the neutral gauge', () => {
  // 231st of 365 read as 'average' under the old middle-third gauge, which is
  // not how that team plays. The gauge now holds the middle fifth only.
  const pool = Array.from({ length: 365 }, (_, i) => 60 + i * 0.04);
  const sandbox = sandboxFor({ pace_samples: { estimated_per40: pool } });
  const { rows } = JSON.parse(sandbox.cbbPace({
    away: { official_box: { games: 7, pace: { estimated_per40: pool[364 - 230], games: 7 } } },
    home: { official_box: { games: 7, pace: { estimated_per40: pool[182], games: 7 } } }
  }).body.split('<<TABLE>>')[1].split('<</TABLE>>')[0]);
  assert.match(rows[0][1], /data-rank="231"/);
  assert.match(rows[0][1], /data-pace-direction="slow" data-pace-tier="1"/);
  // Dead centre is still the gauge.
  assert.match(rows[0][2], /data-pace-direction="average"/);
});

test('a tempo pool that has not published leaves the figure unranked, not broken', () => {
  // A render-time throw here would take the whole CBB desk down, so a missing
  // pool must degrade to a bare number.
  const { rows } = paceTable({}, {});
  assert.match(rows[0][1], /17\.7s/);
  assert.ok(!rows[0][1].includes('data-rank'));
  assert.ok(!rows[0][1].includes('of 12 teams'));
});

const LOG = [
  { date: '2026-11-10', opponent: '2', opponent_name: 'Fast State', opponent_per40: 73, per40: 71 },
  { date: '2026-11-14', opponent: '3', opponent_name: 'Slow Tech', opponent_per40: 62, per40: 64 },
  { date: '2026-11-18', opponent: '4', opponent_name: 'Mid A&M', opponent_per40: 67, per40: 67.5 },
  { date: '2026-11-22', opponent: '5', opponent_name: 'Mid B', opponent_per40: 68, per40: 68.5 },
  { date: '2026-11-25', opponent: '6', opponent_name: 'Quick U', opponent_per40: 71, per40: 70 },
  { date: '2026-11-28', opponent: '7', opponent_name: 'Grind St', opponent_per40: 64, per40: 65 }
];

function shift(overrides = {}, pools = { estimated_per40: POOL }) {
  const sandbox = sandboxFor({ pace_samples: pools,
    tempo: { league_follow: 1.01, games: 1380, projection_mae: 2.41, midpoint_mae: 2.98 } });
  const block = extra => ({ official_box: { pace: { interaction: {
    base: 67.9, league_per40: 67.5, games: LOG.length, follow: 0.82,
    vs_faster: { games: 3, per40: 69.67 }, vs_slower: { games: 3, per40: 65.5 },
    games_logged: LOG, ...extra } } } });
  return sandbox.cbbTempoShift({ away: block(), home: block({ follow: 1.21 }), ...overrides });
}

test('each logged game is drawn against the opponent it was played against', () => {
  const panel = shift();
  assert.equal(panel.title, 'Tempo against the tempo it met');
  // One dot per logged game, per side, each naming its opponent.
  assert.equal((panel.body.match(/class="ca-tempo-shift__dot/g) || []).length, 2 * LOG.length);
  assert.match(panel.body, /Fast State · 2026-11-10 · game 16\.9s · opponent season 16\.4s/);
  // The two reference lines and the team's own response are all present.
  assert.match(panel.body, /ca-tempo-shift__own/);
  assert.match(panel.body, /ca-tempo-shift__league/);
  assert.match(panel.body, /ca-tempo-shift__fit/);
});

test('the table carries the response, the splits and a projection with its error', () => {
  const { rows } = JSON.parse(shift().body.split('<<TABLE>>')[1].split('<</TABLE>>')[0]);
  assert.deepEqual(rows.map(r => r[0]), ['Own season tempo', 'Opponent tempo passed through',
    'Vs faster-than-average opponents', 'Vs slower-than-average opponents',
    'Projected game tempo', 'Projection miss, this season']);
  assert.match(rows[1][1], /0\.82/);
  assert.match(rows[1][2], /1\.21/);
  // 67.9 + 67.9 - 67.5 = 68.3 possessions, 1200 / 68.3 = 17.57s.
  assert.equal(rows[4][1].span, 2);
  assert.match(rows[4][1].html, /17\.6s/);
  assert.match(rows[4][1].html, /68\.3 possessions per 40/);
  assert.match(rows[5][1].html, /2\.41/);
  assert.match(rows[5][1].html, /1380 logged games/);
});

test('every tempo in the table grades on the pace pool, faster is better', () => {
  // Owner 2026-12-03: the splits and the projection carry the same reading as
  // the Pace section above them, graded on the one season-tempo pool.
  const { rows } = JSON.parse(shift().body.split('<<TABLE>>')[1].split('<</TABLE>>')[0]);
  const faster = rows[2][1], slower = rows[3][1];
  // 69.67 possessions is 17.2s, 65.5 is 18.3s: the faster split grades better.
  assert.match(faster, /ca-basketball-value c-elite/);
  assert.match(slower, /ca-basketball-value c-poor/);
  // A graded figure prints the rank it was graded on, in the one pool.
  for (const cell of [rows[0][1], faster, slower, rows[4][1].html]) {
    assert.match(cell, /data-rank-of="12"/, cell);
  }
  // The response slope is not a tempo, so faster/slower cannot grade it.
  assert.ok(!/c-(elite|poor|average)/.test(rows[1][1]), rows[1][1]);
});

test('an unpublished pace pool leaves the tempo table ungraded, not broken', () => {
  const { rows } = JSON.parse(shift({}, {}).body.split('<<TABLE>>')[1].split('<</TABLE>>')[0]);
  assert.match(rows[0][1], /17\.7s/);
  assert.ok(!rows[0][1].includes('data-rank'));
  assert.match(rows[4][1].html, /17\.6s/);
});

test('a thin sample is marked rather than fitted, and the key names the league line', () => {
  const panel = shift({ home: { official_box: { pace: { interaction: {
    base: 69.5, league_per40: 67.5, games: 4, follow: null,
    vs_faster: { games: 2, per40: 70 }, vs_slower: { games: 2, per40: 69 },
    games_logged: LOG.slice(0, 4) } } } } });
  const { rows } = JSON.parse(panel.body.split('<<TABLE>>')[1].split('<</TABLE>>')[0]);
  assert.match(rows[1][2], /Under 6 games/);
  assert.match(panel.body, /The league response \(1\.01\)/);
});

test('no published log leaves a plain empty state, not a broken chart', () => {
  const sandbox = sandboxFor({ tempo: {} });
  const panel = sandbox.cbbTempoShift({ away: { official_box: { pace: {} } }, home: {} });
  assert.match(panel.body, /A tempo log publishes once each team has a completed D-I game\./);
  assert.ok(!panel.body.includes('<svg'));
});
