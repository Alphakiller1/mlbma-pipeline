/**
 * CFB cards for the home page, from the public slate only. The CFB desk's own
 * adapter (cfb.js) also reads the model's projection board, which the home
 * page never loads (scripts/validate_public_fields.py). The deploy writes a
 * light cards file beside the per-game payloads
 * (scripts/build_cfb_game_payloads.py); the full slate stands in without it.
 */
(function (global) {
  'use strict';

  var CARDS_URL = '/data/public/cfb/game-payloads/cards.json';
  var SLATE_URL = '/data/public/cfb/slate.json';

  function loadJson(url) {
    return fetch(url, { cache: 'no-store' }).then(function (r) {
      if (!r.ok) throw new Error('Request failed: ' + r.status);
      return r.json();
    });
  }

  // Named as the shared card reads them; an event's name leads its card, and
  // the building it is played in goes beside it.
  function mapGame(row, slate) {
    var game = Object.assign({}, row, {
      sport: 'cfb', season: slate.season, week: slate.week, public_game_id: row.id,
      away_conf: row.away_conference || null, home_conf: row.home_conference || null,
      stadium: row.venue || null, venue: row.event_name || row.venue || null
    });
    ['away', 'home'].forEach(function (side) {
      var report = row[side + '_injuries'];
      if (report) {
        game[side + '_injuries'] = Object.assign({}, report, { snapshot_at_utc: slate.generated_at_utc });
      }
    });
    return game;
  }

  function load() {
    return loadJson(CARDS_URL).catch(function () { return loadJson(SLATE_URL); }).then(function (slate) {
      if (!Array.isArray(slate.games)) throw new Error('The CFB slate is malformed.');
      return {
        games: global.ChasePublicSlate.sortGames(slate.games.map(function (row) { return mapGame(row, slate); })),
        generatedAt: slate.generated_at_utc || null, dataThrough: slate.data_through_utc || null,
        source: 'Public slate'
      };
    });
  }

  global.ChaseSportCFBCards = { load: load };
})(typeof window !== 'undefined' ? window : this);
