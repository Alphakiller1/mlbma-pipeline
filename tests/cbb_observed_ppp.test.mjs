import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import vm from 'node:vm';

/* `cbbObservedPpp` renders the possession-tagged PPP cells (Transition And
   Half Court, starts, lineups). Reported 2026-12-01: a graded row printed its
   rank pill twice, and graded and ungraded rows in one column were ranked in
   different pools - "66th" of the 95 teams with 100+ transition possessions
   beside "347th" of all 365. Every row is now placed in one pool, once. */

const source = readFileSync(new URL('../dashboard/public_game_detail.js', import.meta.url), 'utf8');

function declaration(name) {
  const start = source.indexOf(`  function ${name}(`);
  assert.ok(start >= 0, `${name} not found`);
  return source.slice(start, source.indexOf('\n  }', start) + 4);
}

// A 365-team pool of transition defense PPP allowed, 0.855 to 1.714.
const POOL = Array.from({ length: 365 }, (_, i) => 0.855 + i * (1.714 - 0.855) / 364);

function render(row) {
  const sandbox = vm.createContext({
    global: {
      ChaseSportCBB: { comparisonRanks: () => POOL, rankSamples: () => POOL },
      ChaseCbbCharts: { value: (text, tone) => `<span class="ca-basketball-value ${tone || 'c-na'}">${text}</span>` },
    },
    cbbYear: () => 2027,
    cbbMissing: (t) => `<span class="ca-vs-none">${t}</span>`,
    cbbNumber: (v, d) => Number(v).toFixed(d),
    rankTone: (rank, of) => (rank <= of / 5 ? 'c-elite' : rank > of * 0.8 ? 'c-poor' : 'c-mid'),
    ordinal: () => 'th',
    rankBadge: (place) => `<b class="ca-rank" data-rank="${place.rank}" data-of="${place.of}"></b>`,
  });
  vm.runInContext(['cbbPlace', 'cbbRanked', 'cbbComparison', 'cbbObservedPpp'].map(declaration).join('\n'), sandbox);
  return vm.runInContext('cbbObservedPpp', sandbox)({ year: 2027 }, 'situations', row);
}

const pills = (html) => [...html.matchAll(/data-rank="(\d+)" data-of="(\d+)"/g)].map((m) => [Number(m[1]), Number(m[2])]);

test('a row the pipeline graded prints one pill, in the full pool', () => {
  const html = render({ side: 'defense', kind: 'transition', ppp: 1.4455, possessions: 101,
    ppp_grade: { rank: 66, of: 95, better: 'low' } });
  const found = pills(html);
  assert.equal(found.length, 1);
  assert.equal(found[0][1], 365);
  // 1.446 allowed is near the bottom of a pool topping out at 1.714, not 66th.
  assert.ok(found[0][0] > 240, `placed ${found[0][0]}`);
  assert.match(html, /c-poor|c-mid/);
});

test('graded and ungraded rows in one column share the pool', () => {
  const graded = pills(render({ side: 'offense', kind: 'transition', ppp: 1.376, possessions: 186,
    ppp_grade: { rank: 56, of: 102, better: 'high' } }));
  const ungraded = pills(render({ side: 'offense', kind: 'transition', ppp: 1.060, possessions: 67 }));
  assert.equal(graded[0][1], ungraded[0][1]);
});

test('under 10 possessions is printed, flagged and not ranked', () => {
  const html = render({ side: 'offense', kind: 'transition', ppp: 2.0, possessions: 4 });
  assert.deepEqual(pills(html), []);
  assert.match(html, /Low n/);
  assert.match(html, /c-na/);
});
