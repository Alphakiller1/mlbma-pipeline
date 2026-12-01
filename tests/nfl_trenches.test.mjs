import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import vm from 'node:vm';

const source = readFileSync(new URL('../dashboard/public_game_detail.js', import.meta.url), 'utf8');

function declaration(name) {
  const start = source.indexOf(`  function ${name}(`);
  assert.ok(start >= 0, `${name} not found`);
  let depth = 0;
  let opened = false;
  for (let i = source.indexOf('{', start); i < source.length; i++) {
    if (source[i] === '{') { depth++; opened = true; }
    if (source[i] === '}') depth--;
    if (opened && depth === 0) return source.slice(start, i + 1);
  }
  throw new Error(`${name} is not balanced`);
}

function constant(name) {
  const start = source.indexOf(`  var ${name} = `);
  assert.ok(start >= 0, `${name} not found`);
  const end = source.indexOf('\n  ];', start);
  assert.ok(end > start, `${name} is not an array`);
  return source.slice(start, end + 5);
}

function render(offense, defense) {
  const sandbox = vm.createContext({
    esc: value => String(value == null ? '' : value),
    nflOther: side => side === 'away' ? 'home' : 'away',
    nflNick: (_sport, _game, side) => side === 'away' ? 'Away' : 'Home',
    nflVs: () => 'Away O-Line vs Home D-Line',
    nflSeasonNote: () => '',
    pending: text => `<p>${text}</p>`,
    nflSplitTable: (headers, rows) => `<table><thead>${headers.join('|')}</thead><tbody>${rows.join('')}</tbody></table>`,
    nflGradedCell: value => `<td class="num c-good">${value}<span class="ca-rank">1st</span></td>`,
    nflUsageCell: () => '<td></td>',
    nflRunLaneCell: () => '<td></td>',
    nflRunLanePlace: () => null,
    nflAsFreq: () => null,
    nflMixTable: () => '',
  });
  vm.runInContext([
    constant('NFL_TRENCH_COLS'), constant('NFL_LANES'),
    declaration('nflTrenchPanel'),
  ].join('\n'), sandbox);
  return vm.runInContext('nflTrenchPanel', sandbox)('nfl', {
    away_line_stats: { offense },
    home_line_stats: { defense },
  }, 'away');
}

const BASE = { line_yards: 3.2, stuff_rate: 0.15, short_success: 0.63, havoc_rate: 0.05 };

test('a wholly unpublished trench metric column is omitted', () => {
  const html = render({ ...BASE }, { ...BASE, line_yards: 2.6 });
  assert.doesNotMatch(html, /Yds Before Contact/);
  assert.doesNotMatch(html, /&mdash;|>—</);
});

test('a partially published trench metric names the uncharted unit', () => {
  const html = render({ ...BASE }, { ...BASE, yards_before_contact: 1.35 });
  assert.match(html, /Yds Before Contact/);
  assert.match(html, /ca-vs-none">Not Charted/);
  assert.match(html, />1\.35</);
  assert.doesNotMatch(html, /&mdash;|>—</);
});
