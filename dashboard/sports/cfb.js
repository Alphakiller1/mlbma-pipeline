/**
 * CFB public-desk adapter.
 *
 * The college-football producer publishes a model board (projections, win
 * probability, totals) rather than an ops slate, so this adapter exposes a
 * load() hook that ChaseMatchupCard.mount() calls directly: it fetches the
 * board + build, maps each game into the desk's card model, and carries the
 * producer honesty fields through untouched (authority, may_bet, unmet gates,
 * unpublished market/edge). It never invents a market or upgrades authority.
 */
(function (global) {
  'use strict';

  var BOARD_URL = 'https://alphakiller1.github.io/cfb-model/board.json';
  var BUILD_URL = 'https://alphakiller1.github.io/cfb-model/build.json';
  var SLATE_URL = 'https://alphakiller1.github.io/cfb-model/slate.json';
  var MATCHUP_ROOT = '/data/public/cfb/game-payloads/';

  function num(v) {
    if (v == null || v === '') return null;
    var n = Number(v);
    return isFinite(n) ? n : null;
  }

  function loadJson(url, signal) {
    return fetch(url, { cache: 'no-store', signal: signal }).then(function (r) {
      if (!r.ok) throw new Error('Request failed: ' + r.status);
      return r.json();
    });
  }

  function side(raw) {
    raw = raw || {};
    if (typeof raw === 'string') return { abbr: raw, school: raw, conference: null, color: null, logo: null };
    return {
      abbr: raw.abbreviation || raw.abbr || raw.school || raw.name || '',
      school: raw.school || raw.name || raw.abbreviation || raw.abbr || '',
      conference: raw.conference || null,
      color: raw.color || null,
      logo: raw.logo || null
    };
  }

  // Context label shown where an MLB/NFL card shows the venue: neutral-site
  // and conference framing, which are the "where/what" facts CFB publishes.
  function contextLabel(away, home, g, week) {
    var bits = [];
    if (g.neutral) bits.push('Neutral site');
    if (away.conference && home.conference) {
      bits.push(away.conference === home.conference ? (away.conference + ' game') : 'Non-conference');
    }
    if (week != null) bits.push(Number(week) >= 17 ? 'Bowls & Playoff' : 'Week ' + week);
    return bits.join(' · ') || 'FBS matchup';
  }

  function mapGame(g, board) {
    g = g || {};
    var away = side(g.away);
    var home = side(g.home);
    var margin = g.published_margin != null ? g.published_margin : g.model_margin; // home − away
    return {
      id: String(g.key || g.id || (away.abbr + '@' + home.abbr)),
      sport: 'cfb',
      game_state: 'scheduled',
      kickoff_utc: g.kickoff || g.kickoff_utc || null,
      away: away.abbr,
      home: home.abbr,
      away_name: away.school,
      home_name: home.school,
      away_conf: away.conference,
      home_conf: home.conference,
      away_color: away.color,
      home_color: home.color,
      away_logo: away.logo,
      home_logo: home.logo,
      neutral: g.neutral === true,
      venue: contextLabel(away, home, g, board.week),
      // Model outputs (the CFB producer's published fields).
      win_probability: num(g.win_probability),        // P(home)
      model_margin: num(margin),
      raw_model_margin: num(g.raw_model_margin),
      preseason_margin: num(g.preseason_margin),
      efficiency_margin: num(g.efficiency_margin),
      efficiency_reliability: num(g.efficiency_reliability),
      proj_away: num(g.projected_away_score),
      proj_home: num(g.projected_home_score),
      proj_total: num(g.projected_total),
      independent_total: num(g.independent_total),
      total_model_weight: num(g.total_model_weight),
      total_basis: g.total_basis || null,
      market_margin: num(g.market_margin),
      market_total: num(g.market_total),
      edge_points: num(g.edge_points),
      edge_withheld_reason: g.edge_withheld_reason || null,
      model_regime: g.model_regime || null,
      forecast_source: g.forecast_source || null,
      in_validated_regime: g.in_validated_regime === true,
      action: g.action || null,
      evidence: (board.authority && board.authority.evidence) || ''
    };
  }

  function publicKey(g) {
    return String(g.away_name === 'TBD' ? g.away : g.away_name || g.away || '').toLowerCase() + '|' +
      String(g.home_name === 'TBD' ? g.home : g.home_name || g.home || '').toLowerCase();
  }

  function indexPublic(games) {
    var idx = {};
    (games || []).forEach(function (g) {
      idx[publicKey(g)] = g;
    });
    return idx;
  }

  function keep(next, prev) {
    return next == null || next === '' ? prev : next;
  }

  // Box-score rates (this site's ESPN slate) and the CFB model's efficiency
  // form are different measures; each lands in its own field.
  function isModelForm(form) { return !!form && form.source !== 'espn'; }

  function mergePublic(mapped, pub, publishedAt) {
    if (!pub) return mapped;
    var sameGame = !mapped.kickoff_utc || !pub.kickoff_utc ||
      Math.abs(Date.parse(mapped.kickoff_utc) - Date.parse(pub.kickoff_utc)) < 12 * 3600000;
    ['away', 'home'].forEach(function (side) {
      var form = pub[side + '_form'];
      if (form) {
        if (isModelForm(form)) mapped[side + '_model_form'] = form;
        else mapped[side + '_form'] = form;
      }
      var adjusted = pub[side + '_adjusted_efficiency'];
      if (adjusted) mapped[side + '_adjusted_efficiency'] = adjusted;
      var scheme = pub[side + '_scheme_profile'];
      if (scheme) mapped[side + '_scheme_profile'] = scheme;
      // CFBD depth (scripts/cfb_depth.py): run game and lines, scheme rates,
      // quarterbacks with the defense's splits, ball carriers, game logs.
      ['_run_game', '_scheme_stats', '_charting', '_strength', '_penalties', '_run_lanes', '_qbs', '_defense_splits', '_rushers', '_receivers',
        '_defenders', '_game_log', '_schedule_strength', '_power', '_predictability', '_regression', '_value_table', '_pace',
        '_x_factor']
        .forEach(function (key) {
          if (pub[side + key]) mapped[side + key] = pub[side + key];
        });
      if (sameGame && pub[side + '_injuries']) {
        mapped[side + '_injuries'] = Object.assign({}, pub[side + '_injuries'], { snapshot_at_utc: publishedAt });
      }
    });
    mapped.away_record = keep(pub.away_record, mapped.away_record);
    mapped.home_record = keep(pub.home_record, mapped.home_record);
    mapped.away_conference = keep(pub.away_conference, mapped.away_conf);
    mapped.home_conference = keep(pub.home_conference, mapped.home_conf);
    if (!sameGame) return mapped;
    mapped.public_game_id = pub.id || mapped.public_game_id;
    mapped.away_travel = keep(pub.away_travel, mapped.away_travel);
    mapped.home_travel = keep(pub.home_travel, mapped.home_travel);
    // ESPN's facts about the fixture itself: where it airs, the forecast, and
    // where it stands. The board only ever knows a game as scheduled.
    mapped.broadcast = keep(pub.broadcast, mapped.broadcast);
    mapped.weather_temp = keep(pub.weather_temp, mapped.weather_temp);
    mapped.weather_cond = keep(pub.weather_cond, mapped.weather_cond);
    if (pub.game_state === 'live' || pub.game_state === 'final') {
      mapped.game_state = pub.game_state;
      mapped.away_score = keep(pub.away_score, mapped.away_score);
      mapped.home_score = keep(pub.home_score, mapped.home_score);
    }
    mapped.stadium = keep(pub.venue, mapped.stadium);
    mapped.event_name = keep(pub.event_name, mapped.event_name);
    if (pub.event_name) mapped.venue = pub.event_name;
    mapped.roof = keep(pub.roof, mapped.roof);
    mapped.surface = keep(pub.surface, mapped.surface);
    mapped.away_recent = keep(pub.away_recent, mapped.away_recent);
    mapped.home_recent = keep(pub.home_recent, mapped.home_recent);
    mapped.away_starter = keep(pub.away_starter, mapped.away_starter);
    mapped.home_starter = keep(pub.home_starter, mapped.home_starter);
    mapped.away_logo = keep(pub.away_logo, mapped.away_logo);
    mapped.home_logo = keep(pub.home_logo, mapped.home_logo);
    mapped.away_color = keep(pub.away_color, mapped.away_color);
    mapped.home_color = keep(pub.home_color, mapped.home_color);
    if (pub.neutral === true) mapped.neutral = true;
    return mapped;
  }

  /* Season-to-date facts that belong to a team, not to a pairing. Injury
     reports and schedule strength are left out: a week-old copy of either is
     wrong, not merely older. */
  var TEAM_FACTS = ['_qbs', '_adjusted_efficiency', '_scheme_profile', '_run_game',
    '_scheme_stats', '_charting', '_strength', '_penalties', '_run_lanes', '_defense_splits', '_rushers', '_receivers', '_defenders', '_game_log', '_power',
    '_predictability', '_regression', '_value_table', '_pace'];

  /* When the week's slate is published without a team's facts (the model's
     stats source was out of calls, or the model board rolled to next week
     before the site's slate did - 2026-10-20, every week-8 card read
     "Quarterback Not Published" and no SP+), each team keeps its most recent
     published facts - the latest slate that carries them wins - rather than
     the card and matchup page going blank. */
  function teamFacts(payloads, season) {
    var facts = {};
    payloads.forEach(function (payload) {
      if (!payload || Number(payload.season) !== Number(season)) return;
      var week = Number(payload.week || 0);
      (payload.games || []).forEach(function (g) {
        ['away', 'home'].forEach(function (side) {
          var name = String(g[side + '_name'] || g[side] || '').toLowerCase();
          if (!name) return;
          var entry = facts[name] || (facts[name] = {});
          function take(key, value) {
            if (!entry[key] || week >= entry[key].week) entry[key] = { value: value, week: week };
          }
          var form = g[side + '_form'];
          if (form && form.source === 'espn' && Number(form.season) === Number(season)) {
            take('form', form);
          }
          TEAM_FACTS.forEach(function (key) {
            var value = g[side + key];
            if (value && (!Array.isArray(value) || value.length)) take(key, value);
          });
        });
      });
    });
    return facts;
  }

  function seasonGames(payload, season) {
    if (!payload || Number(payload.season) !== Number(season)) return [];
    return (payload.games || []).filter(function (game) {
      // chase-analytics' ESPN slate stamps the season on every game/form. The
      // cfb-model public slate stamps it once at payload level because every
      // row is built in one point-in-time run. Accept that schema without
      // weakening the top-level current-season gate.
      var gameSeason = game && game.season != null ? game.season : payload.season;
      function formSeason(form) {
        return !form || form.season == null || Number(form.season) === Number(season);
      }
      return Number(gameSeason) === Number(season) &&
        formSeason(game.away_form) && formSeason(game.home_form);
    });
  }

  function sortGames(games) {
    return games.slice().sort(function (a, b) {
      var ka = String(a.kickoff_utc || ''), kb = String(b.kickoff_utc || '');
      if (ka && kb && ka !== kb) return ka.localeCompare(kb);
      if (ka && !kb) return -1;
      if (!ka && kb) return 1;
      return String(a.id || '').localeCompare(String(b.id || ''));
    });
  }

  /* The week's games from this site's own public slate, shaped like a board
     with no model fields. 2026-11-18 audit: the public desk read its game
     list only from the cfb-model site, so an outage there blanked every CFB
     card although /data/public/cfb/slate.json carried every game. */
  function boardFromPublic(slate) {
    if (!slate || !Array.isArray(slate.games) || !slate.games.length) return null;
    function team(g, side) {
      return { school: g[side + '_name'] || g[side], abbreviation: g[side],
        conference: g[side + '_conference'] || null, logo: g[side + '_logo'] || null,
        color: g[side + '_color'] || null };
    }
    return {
      season: slate.season, week: slate.week, generated_at_utc: slate.generated_at_utc, fromPublic: true,
      authority: { level: 'public-slate', may_bet: false, unmet_gates: [], evidence: '' },
      games: slate.games.map(function (g) {
        return { key: g.id, kickoff_utc: g.kickoff_utc, neutral: g.neutral === true,
          away: team(g, 'away'), home: team(g, 'home') };
      })
    };
  }

  function mapPublishedGame(payload, row, remote) {
    var board = boardFromPublic(Object.assign({}, payload, { games: [row] }));
    var mapped = mapGame(board.games[0], board);
    mapped.season = Number(payload.season || row.season);
    mapped.slate_date = row.slate_date;
    mapped.__cfbPower = payload.power || null;
    if (remote && Number(remote.season) === mapped.season && Number(remote.week) === Number(payload.week)) {
      var counterpart = seasonGames(remote, mapped.season).find(function (game) {
        return game.id === row.id || publicKey(game) === publicKey(row);
      });
      if (counterpart) mergePublic(mapped, counterpart, remote.generated_at_utc);
    }
    return mergePublic(mapped, row, payload.generated_at_utc);
  }

  function loadMatchup(gameId, date, preview) {
    if (!/^[a-z0-9&._-]+@[a-z0-9&._-]+$/i.test(gameId)) return Promise.resolve(null);
    var explicitDate = /^\d{4}-\d{2}-\d{2}$/.test(date || '');
    var gameDate = explicitDate ? Promise.resolve(date) : loadJson(MATCHUP_ROOT + 'index.json').then(function (index) {
      var hits = (index.games || []).filter(function (game) { return game.id === gameId; });
      return hits.length && hits[hits.length - 1].slate_date;
    });
    return gameDate.then(function (day) {
      if (!/^\d{4}-\d{2}-\d{2}$/.test(day || '')) return null;
      var stem = MATCHUP_ROOT + day + '/' + encodeURIComponent(gameId);
      function fetchEvidence() {
        var timeout = global.AbortSignal && global.AbortSignal.timeout && global.AbortSignal.timeout(2400);
        return Promise.all([
          loadJson(stem + '-evidence.json'),
          loadJson(SLATE_URL, timeout || undefined).catch(function () { return null; })
        ]).then(function (parts) {
          var game = parts[0].games[0];
          if (!game || game.id !== gameId) throw new Error('The published evidence did not match the game.');
          return { payload: parts[0], game: mapPublishedGame(parts[0], Object.assign({}, game, { slate_date: day }), parts[1]) };
        });
      }
      var gameRequest = preview ? loadJson(stem + '.json').then(function (payload) {
        var row = payload.games[0];
        if (!row || row.id !== gameId || row.slate_date !== day) throw new Error('The published fixture did not match the game.');
        return { payload: payload, game: mapPublishedGame(payload, row) };
      }) : fetchEvidence();
      return gameRequest.then(function (found) {
        return {
          games: [found.game], generatedAt: found.payload.generated_at_utc,
          dataThrough: found.payload.data_through_utc, source: 'Public slate',
          loadEvidence: preview ? function () { return fetchEvidence().then(function (result) { return result.game; }); } : null
        };
      });
    }).catch(function () { return null; });
  }

  function loadCompleted() {
    return loadJson(MATCHUP_ROOT + 'index.json').then(function (index) {
      return (index.games || []).filter(function (row) { return row.game_state === 'final'; }).map(function (row) {
        return mapPublishedGame({ week: row.week }, row);
      });
    }).catch(function () { return []; });
  }

  // ChaseMatchupCard.mount() calls load(dateIso). Returns the desk result shape.
  function load() {
    return Promise.all([
      loadJson(BOARD_URL).catch(function () { return null; }),
      loadJson(BUILD_URL).catch(function () { return {}; }),
      loadJson('/data/public/cfb/slate.json').catch(function () { return { games: [] }; }),
      loadJson(SLATE_URL).catch(function () { return { games: [] }; })
    ]).then(function (parts) {
      var now = new Date();
      var currentYear = now.getUTCFullYear() - (now.getUTCMonth() < 2 ? 1 : 0);
      var model = parts[0] || {};
      var publicBoard = boardFromPublic(parts[2]);
      var modelHasGames = Array.isArray(model.games) && model.games.length > 0;
      var publicIsAhead = publicBoard && Number(publicBoard.season) === currentYear &&
        (Number(model.season) !== currentYear || Number(publicBoard.week) > Number(model.week || 0));
      var fromModel = modelHasGames && !publicIsAhead;
      var board = fromModel ? model : (publicBoard || {});
      var build = parts[1] || {};
      var boardSeason = Number(board.season);
      var statsSeason = boardSeason === currentYear ? currentYear : null;
      var local = indexPublic(seasonGames(parts[2], statsSeason));
      var remote = indexPublic(seasonGames(parts[3], statsSeason));
      var facts = teamFacts([parts[2], parts[3]], statsSeason);
      var raw = Array.isArray(board.games) ? board.games : [];
      // A forecast board contains assigned matchups. Keep the public playoff
      // placeholders visible when that board becomes current again.
      if (fromModel && publicBoard && Number(publicBoard.season) === boardSeason &&
          Number(publicBoard.week) === Number(board.week)) {
        var represented = new Set(raw.map(function (g) { return publicKey(mapGame(g, board)); }));
        raw = raw.concat(publicBoard.games.filter(function (g) {
          return !represented.has(publicKey(mapGame(g, publicBoard)));
        }));
      }
      var games = sortGames(raw.map(function (g) {
        var mapped = mapGame(g, board);
        var key = publicKey(mapped);
        mapped.season = statsSeason;
        // The power ranking's league context (scripts/cfb_power.py): through week, home field.
        mapped.__cfbPower = ((parts[2] && Number(parts[2].season) === statsSeason && parts[2].power) ||
          (parts[3] && Number(parts[3].season) === statsSeason && parts[3].power)) || null;
        mapped = mergePublic(mergePublic(mapped, remote[key], (parts[3] || {}).generated_at_utc),
          local[key], (parts[2] || {}).generated_at_utc);
        ['away', 'home'].forEach(function (side) {
          var name = String((g[side] && (g[side].school || g[side].name)) || g[side] || '').toLowerCase();
          var known = facts[name] || {};
          if (!mapped[side + '_form'] && known.form) mapped[side + '_form'] = known.form.value;
          TEAM_FACTS.forEach(function (key) {
            var have = mapped[side + key];
            if (known[key] && (!have || (Array.isArray(have) && !have.length))) {
              mapped[side + key] = known[key].value;
            }
          });
        });
        return mapped;
      }));
      var auth = board.authority || {};
      return {
        games: games,
        generatedAt: board.generated_at || board.generated_at_utc || null,
        dataThrough: fromModel ? (build.generated_at || build.generated_at_utc || null)
          : ((parts[2] || {}).data_through_utc || board.generated_at_utc || null),
        state: fromModel ? (build.state || null) : null,
        source: fromModel ? 'CFB model board' : 'Public slate',
        authority: {
          level: auth.level || 'unknown',
          may_bet: auth.may_bet === true,
          unmet_gates: auth.unmet_gates || [],
          evidence: auth.evidence || ''
        },
        meta: {
          season: board.season != null ? board.season : null,
          week: board.week != null ? board.week : null,
          regime: board.regime || null,
          total_model_weights: board.total_model_weights || null
        }
      };
    });
  }

  var REPORT_CONFERENCES = {
    'SEC': 'SEC', 'ACC': 'ACC', 'Big 12': 'B12', 'Big Ten': 'B10', 'Sun Belt': 'SBC', 'Pac-12': 'P12',
    'American Athletic': 'American', 'American': 'American', 'Mid-American': 'MAC',
    'Mountain West': 'MW', 'Conference USA': 'CUSA'
  };

  function injuryReport(game, signal) {
    var conferences = ['away', 'home'].map(function (side) {
      return REPORT_CONFERENCES[game[side + '_conference'] || game[side + '_conf']];
    }).filter(Boolean);
    var query = new URLSearchParams({
      away: game.away_name, home: game.home_name, kickoff: game.kickoff_utc,
      conferences: conferences.join(',')
    });
    return fetch('/api/cfb-availability?' + query, { cache: 'no-store', signal: signal }).then(function (response) {
      if (!response.ok) throw new Error('Availability request failed');
      return response.json();
    });
  }

  global.ChaseSportCFB = {
    BOARD_URL: BOARD_URL,
    BUILD_URL: BUILD_URL,
    SLATE_URL: SLATE_URL,
    load: load,
    loadMatchup: loadMatchup,
    loadCompleted: loadCompleted,
    injuryReport: injuryReport,
    mapGame: mapGame
  };
})(typeof window !== 'undefined' ? window : this);
