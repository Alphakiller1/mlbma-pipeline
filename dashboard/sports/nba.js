/**
 * NBA public-desk adapter.
 *
 * Reads /data/public/nba/slate.json (scripts/publish_public_nba_slate.py, from
 * the nba-model public slate): identity, venue, rest, injuries, observed team
 * rates and player lines. Fields are picked by name, never rest-spread, and
 * the producer's slate carries no model output (its PUBLIC_FORBIDDEN gate and
 * scripts/validate_public_fields.py both refuse it).
 *
 * Early in a season a club's own rates rest on a game or two, so each side
 * reads this season's rates once it has played MIN_GAMES and last season's
 * until then, and says which it is showing.
 */
(function (global) {
  'use strict';

  var SLATE_URL = '/data/public/nba/slate.json';
  var EVIDENCE_URL = '/data/public/nba/evidence.json';
  var evidenceReady;
  var MIN_GAMES = 5;
  var MIN_ROTATION_GAMES = 3;

  function loadJson(url, signal) {
    return fetch(url, { cache: 'no-store', signal: signal }).then(function (r) {
      if (!r.ok) throw new Error('Request failed: ' + r.status);
      return r.json();
    });
  }

  function easternToday() {
    return new Date().toLocaleDateString('en-CA', { timeZone: 'America/New_York' });
  }

  function seasonLabel(season) {
    var end = Number(season);
    return isFinite(end) && end > 2000 ? (end - 1) + '-' + String(end).slice(2) : 'Season';
  }

  function chooseForm(current, prior) {
    var games = current && Number(current.games) || 0;
    if (current && current.rates && games >= MIN_GAMES) {
      return { form: current, basis: seasonLabel(current.season) + ' · ' + games + ' Games', current: true };
    }
    if (prior && prior.rates) {
      return {
        form: prior,
        basis: seasonLabel(prior.season) + ' Season' + (games ? ' · ' + games + ' Played This Season' : ''),
        current: false
      };
    }
    if (current && current.rates) {
      return { form: current, basis: seasonLabel(current.season) + ' · ' + games + (games === 1 ? ' Game' : ' Games'),
        current: true };
    }
    return { form: null, basis: 'Not Rated Yet', current: false };
  }

  function chooseRotation(g, side) {
    var form = g[side + '_form'] || {};
    var now = g[side + '_players'] || [];
    var prior = g[side + '_players_prior'] || [];
    if (now.length && Number(form.games || 0) >= MIN_ROTATION_GAMES) {
      return { players: now, basis: seasonLabel(g.season) + ' Per Game' };
    }
    if (prior.length) return { players: prior, basis: seasonLabel(Number(g.season) - 1) + ' Per Game, Current Roster' };
    return { players: now, basis: seasonLabel(g.season) + ' Per Game' };
  }

  /* Why a player is listed, from the official report's reason (nba-model
     official_report.Row.category). */
  function reasonCategory(reason) {
    var r = String(reason || '').toLowerCase();
    if (/^injury/.test(r)) return 'injury';
    if (/^g league/.test(r)) return 'g-league';
    if (/rest/.test(r)) return 'rest';
    if (/personal/.test(r)) return 'personal';
    if (/suspension/.test(r)) return 'suspension';
    return 'other';
  }

  /* How often a player listed this way played (nba-model
     scripts/designation_rates.py: the official report an hour before tip
     joined to box scores). The status-and-reason rate when it rests on at
     least 20 listings, else the status rate; none for ESPN's own
     "Day-To-Day", which is not an official designation. */
  var RATE_FLOOR = 20;
  function playRate(rates, status, reason, official) {
    if (!rates || !official) return null;
    var both = (rates.by_status_reason || {})[status + '|' + reasonCategory(reason)];
    if (both && both.n >= RATE_FLOOR) return { played: both.played, n: both.n, basis: status + ', ' + reasonCategory(reason) };
    var one = (rates.by_status || {})[status];
    return one && one.n >= RATE_FLOOR ? { played: one.played, n: one.n, basis: status } : null;
  }

  function injuryReport(list, rates) {
    var order = { Out: 0, Doubtful: 1, Questionable: 2, 'Day-To-Day': 3, Probable: 4 };
    var official = false;
    var players = (list || []).map(function (i) {
      var isOfficial = i.source === 'official';
      official = official || isOfficial;
      var rate = playRate(rates, i.status, i.reason, isOfficial);
      return { player: i.player_name, status: i.status, injury: i.detail || (i.reason || '').replace(/^[^-]*-\s*/, '') || null,
        detail: [i.reason, i.comment].filter(Boolean).join(' · ') || null, 'return': i.return_date || null,
        updated: i.date ? String(i.date).slice(0, 10) : null, player_id: i.player_id || null,
        value: i.value != null ? Number(i.value) : null, official: isOfficial,
        value_recent: i.value_recent != null ? Number(i.value_recent) : null,
        missed: i.missed != null ? Number(i.missed) : null,
        plays: rate ? rate.played : null, plays_n: rate ? rate.n : null, plays_basis: rate ? rate.basis : null };
    }).sort(function (a, b) {
      return (order[a.status] == null ? 9 : order[a.status]) - (order[b.status] == null ? 9 : order[b.status]) ||
        (b.value || 0) - (a.value || 0);
    });
    return { players: players, sources: official ? 'NBA official injury report, ESPN' : 'ESPN injury report',
      value_note: 'Points of the spread his club gives up without him: closing lines (2025–26) priced ' +
        'a missing regular’s minutes and his box-score production, read over his last ten appearances',
      plays_note: rates && rates.seasons ? 'official report an hour before tip, joined to box scores, ' +
        rates.seasons.length + ' seasons' : null };
  }

  // The injury feed names no position; the club's player lines do.
  function availabilityList(list, positions) {
    return (list || []).map(function (i) {
      return { name: i.player_name, status: i.status === 'Day-To-Day' ? 'Questionable' : i.status,
        detail: i.detail || '', position: positions[i.player_id] || '' };
    }).sort(function (a, b) { return (a.status === 'Out' ? 0 : 1) - (b.status === 'Out' ? 0 : 1); });
  }

  function positionsOf(g, side) {
    var out = {};
    (g[side + '_players_prior'] || []).concat(g[side + '_players'] || []).forEach(function (p) {
      if (p && p.player_id && p.position) out[p.player_id] = p.position;
    });
    return out;
  }

  function restLabel(days, b2b) {
    if (b2b) return 'Back-To-Back';
    if (days == null) return 'Season Opener';
    return days + (days === 1 ? ' Day Rest' : ' Days Rest');
  }

  // The card's three-up summary row holds about twenty characters a cell.
  function restShort(days, b2b) {
    if (b2b) return 'B2B';
    if (days == null) return 'Opener';
    return days + 'd Rest';
  }

  function availabilitySummary(g) {
    function count(side) {
      var list = g[side + '_injuries'] || [];
      return list.filter(function (i) { return i.status === 'Out' || i.status === 'Doubtful'; }).length;
    }
    return (g.away || '') + ' ' + count('away') + ' · ' + (g.home || '') + ' ' + count('home') + ' Out';
  }

  function mapGame(g, slate) {
    g = g || {};
    var mapped = {
      id: String(g.id || ''), sport: 'nba', season: g.season || slate.season || null,
      slate_date: slate.slate_date || null,
      game_state: String(g.game_state || 'scheduled').toLowerCase(),
      status_detail: g.status_detail || null,
      kickoff_utc: g.kickoff_utc || null,
      away: g.away, home: g.home, away_name: g.away_name || null, home_name: g.home_name || null,
      away_logo: g.away_logo || null, home_logo: g.home_logo || null,
      away_color: g.away_color || null, home_color: g.home_color || null,
      away_record: g.away_record || null, home_record: g.home_record || null,
      away_split_record: g.away_split_record || null, home_split_record: g.home_split_record || null,
      away_score: g.away_score != null ? g.away_score : null,
      home_score: g.home_score != null ? g.home_score : null,
      venue: g.venue || null, venue_city: g.venue_city || null, broadcast: g.broadcast || null,
      neutral: g.neutral === true,
      nba_fixture_only: slate.fixture_only === true,
      availability_summary: slate.fixture_only ? 'Injury Report Pending' : availabilitySummary(g),
      // League history, shared by every game: drawn as the age-curve chart.
      aging_curve: ((slate.profile_sources || {}).aging_curve) || null,
      __nbaInjuryRates: slate.designation_play_rates
    };
    ['away', 'home'].forEach(function (side) {
      var pick = chooseForm(g[side + '_form'], g[side + '_form_prior']);
      mapped[side + '_rates'] = (pick.form && pick.form.rates) || {};
      mapped[side + '_rates_basis'] = pick.basis;
      mapped[side + '_rates_games'] = pick.form && pick.form.games || null;
      mapped[side + '_rates_current'] = pick.current;
      mapped[side + '_season_games'] = Number((g[side + '_form'] || {}).games || 0);
      var rot = chooseRotation(g, side);
      mapped[side + '_rotation'] = rot.players;
      mapped[side + '_rotation_basis'] = rot.basis;
      mapped[side + '_injuries'] = slate.fixture_only ? null : injuryReport(g[side + '_injuries'], slate.designation_play_rates);
      mapped[side + '_availability_list'] = slate.fixture_only ? null : availabilityList(g[side + '_injuries'], positionsOf(g, side));
      mapped[side + '_injury_values'] = g[side + '_player_values'] || [];
      var report = mapped[side + '_injuries'];
      if (report && /^https:\/\/ak-static\.cms\.nba\.com\/referee\/injury\//.test(slate.official_injury_report || '')) {
        report.source_url = slate.official_injury_report;
      }
      mapped[side + '_game_log'] = g[side + '_game_log'] || [];
      // How the club plays and who it plays (nba-model profiles.py), and the
      // schedule's toll into tonight.
      mapped[side + '_profile'] = g[side + '_profile'] || null;
      mapped[side + '_schedule'] = g[side + '_schedule'] || null;
      // The X Factor Score (scripts/nba_trip.py): what tonight's spot is worth.
      mapped[side + '_x_factor'] = g[side + '_x_factor'] || null;
      mapped[side + '_lineup_units'] = g[side + '_lineup_units'] || null;
      mapped[side + '_splits'] = g[side + '_splits'] || null;
      mapped[side + '_rest_days'] = g[side + '_rest_days'] != null ? g[side + '_rest_days'] : null;
      mapped[side + '_b2b'] = g[side + '_b2b'] === true;
      mapped[side + '_rest_label'] = slate.fixture_only ? 'Not Published' : restLabel(g[side + '_rest_days'], g[side + '_b2b'] === true);
      mapped[side + '_rest_short'] = slate.fixture_only ? 'Rest Pending' : restShort(g[side + '_rest_days'], g[side + '_b2b'] === true);
    });
    return mapped;
  }

  function sortGames(games) {
    return games.slice().sort(function (a, b) {
      var ka = String(a.kickoff_utc || ''), kb = String(b.kickoff_utc || '');
      if (ka !== kb) return ka.localeCompare(kb);
      return String(a.id).localeCompare(String(b.id));
    });
  }

  function selectSeason(game, year) {
    var window = game.__nbaEvidence && game.__nbaEvidence.seasons[String(year)];
    if (!window) return false;
    game.__nbaYear = Number(year);
    game.__nbaWindow = window;
    ['away', 'home'].forEach(function (side) {
      var team = window.teams[game[side]] || {}, form = team.form || {};
      game[side + '_rates'] = form.rates || {};
      game[side + '_rates_basis'] = seasonLabel(year) + ' · ' + (form.games || 0) + ' Games';
      game[side + '_rates_games'] = form.games || null;
      game[side + '_profile'] = team.profile || null;
      game[side + '_rotation'] = game.nba_fixture_only ? [] : team.players || [];
      game[side + '_rotation_basis'] = game.nba_fixture_only ? 'Availability Report Pending'
        : seasonLabel(year) + ' Per Game · Historical Club';
      game[side + '_measured_coverage'] = team.measured_coverage || null;
      game[side + '_databallr'] = team.databallr || null;
    });
    return true;
  }

  function evidence() {
    if (!evidenceReady) evidenceReady = loadJson(EVIDENCE_URL).then(function (data) {
      if (data.schema !== 'chase-basketball-evidence/1' || data.sport !== 'nba' || !data.seasons) {
        throw new Error('NBA evidence is not published.');
      }
      return data;
    }).catch(function (error) {
      evidenceReady = null;
      throw error;
    });
    return evidenceReady;
  }

  function detail(game) {
    var stats = game.nba_fixture_only && game.slate_date !== easternToday() ? Promise.resolve(null)
      : evidence().catch(function () { game.__nbaEvidenceError = true; return null; });
    return Promise.all([stats, loadJson('/data/public/nba/film-coverage.json').catch(function () { return null; })]).then(function (items) {
      if (items[0]) {
        game.__nbaEvidence = items[0];
        selectSeason(game, game.__nbaYear || game.season);
      }
      game.nba_film_coverage = items[1];
      return game;
    });
  }

  function desk(slate, source) {
    return {
      games: sortGames(slate.games.map(function (g) { return mapGame(g, slate); })),
      generatedAt: slate.generated_at_utc || null,
      dataThrough: slate.data_through_utc || null,
      dateIso: slate.slate_date,
      source: source,
      scoreboardLoaded: slate.fixture_only === true
    };
  }

  function loadFixtures(date, today) {
    return loadJson('/api/game-status?sport=nba&fixtures=1&date=' + encodeURIComponent(date)).then(function (feed) {
      if (feed.status === 'unavailable' || !Array.isArray(feed.games)) {
        throw new Error('The NBA schedule for this date could not be verified.');
      }
      var season = Number(date.slice(0, 4)) + (Number(date.slice(5, 7)) >= 10 ? 1 : 0);
      var context = date === today && feed.games.length ? evidence().catch(function () { return null; }) : Promise.resolve(null);
      return context.then(function (data) {
        var windows = data && data.seasons || {};
        var current = windows[season] || {}, prior = windows[season - 1] || {};
        feed.games.forEach(function (game) {
          ['away', 'home'].forEach(function (side) {
            game[side + '_form'] = ((current.teams || {})[game[side]] || {}).form;
            game[side + '_form_prior'] = ((prior.teams || {})[game[side]] || {}).form;
          });
        });
        return desk({
          season: season, slate_date: date, games: feed.games, fixture_only: true,
          generated_at_utc: new Date().toISOString(), data_through_utc: current.data_through_utc
        }, 'ESPN schedule');
      });
    });
  }

  /* ESPN's injury lists as they stand now (/api/injuries), laid over the
     published slate's: the slate is written when GitHub's scheduler gets to
     it, which can be hours before tip-off. Requested beside the slate, so it
     adds no wait; when it fails the published lists stand. */
  function liveInjuries(signal) {
    return loadJson('/api/injuries?sport=nba', signal).then(function (feed) {
      return feed && feed.teams && typeof feed.teams === 'object' ? feed : null;
    }).catch(function () { return null; });
  }

  function injuryEvidence(game, side, data, snapshot) {
    var lists = global.ChasePlayerAvailability;
    var previous = { away_injuries: snapshot };
    var rotation = { away_injuries: { players: game[side + '_rotation'] || [] } };
    var values = game[side + '_injury_values'] || [];
    var rows = data.players.map(function (row) {
      var prior = lists.designation(previous, 'away', row) || {};
      var player = lists.designation(rotation, 'away', row) || {};
      var id = row.player_id || prior.player_id || player.player_id;
      var value = values.find(function (entry) { return String(entry.player_id) === String(id); }) || {};
      return Object.assign({}, row, {
        player_id: id, value: prior.value != null ? prior.value : value.value, value_recent: prior.value_recent,
        missed: prior.missed
      });
    });
    var report = injuryReport(rows.filter(function (row) { return row.status !== 'Available'; }), game.__nbaInjuryRates);
    Object.assign(report, {
      coverage: data.coverage, sources: data.sources, source_url: data.source_url,
      published_at_utc: data.published_at_utc, checked_at_utc: data.checked_at_utc
    });
    return report;
  }

  function injuryUpdates(game, signal) {
    var query = new URLSearchParams({
      away: game.away, home: game.home, away_name: game.away_name, home_name: game.home_name, kickoff: game.kickoff_utc
    });
    return loadJson('/api/nba-availability?' + query, signal).catch(function () {
      return { status: 'unavailable', reports: {} };
    }).then(function (result) {
      if (result.status === 'ok' || game.slate_date !== easternToday() || game.game_state === 'final') return result;
      return liveInjuries(signal).then(function (feed) {
        if (!feed) return result;
        result.reports = result.reports || {};
        ['away', 'home'].forEach(function (side) {
          var entries = feed.teams[game[side]];
          if (!result.reports[side] && Array.isArray(entries) && entries.length) {
            var cutoff = Date.parse(game.kickoff_utc) - 36 * 3600000;
            var rows = entries.filter(function (row) {
              return Date.parse(row.date) >= cutoff || (/^(out|injured reserve|suspended)$/i.test(row.status) &&
                Boolean(row.return_date) && row.return_date >= game.slate_date);
            });
            if (rows.length) result.reports[side] = { players: rows, coverage: 'secondary',
              sources: 'ESPN injury listings', source_url: 'https://www.espn.com/nba/injuries',
              checked_at_utc: feed.retrieved_at_utc };
          }
        });
        return result;
      });
    });
  }

  /* ESPN's live list, keeping what the published slate knows that ESPN does
     not: a player's official designation (ESPN's later "Out" is newer news
     and wins; its "Day-To-Day" does not), the officially listed players ESPN
     omits, and every player's value. */
  function withLiveInjuries(slate, live) {
    if (!live) return slate;
    slate.games.forEach(function (g) {
      ['away', 'home'].forEach(function (side) {
        var published = g[side + '_injuries'] || [], byId = {}, values = {}, seen = {};
        published.forEach(function (r) { if (r.player_id) byId[r.player_id] = r; });
        (g[side + '_player_values'] || []).forEach(function (v) { values[v.player_id] = v.value; });
        var merged = (live.teams[g[side]] || []).map(function (r) {
          var pub = byId[r.player_id], official = !!pub && pub.source === 'official';
          seen[r.player_id] = true;
          var row = {};
          Object.keys(r).forEach(function (k) { row[k] = r[k]; });
          row.status = official && !/^out$/i.test(r.status) ? pub.status : r.status;
          row.source = official ? 'official' : 'espn';
          row.reason = pub ? pub.reason || null : null;
          row.value = pub && pub.value != null ? pub.value : (values[r.player_id] != null ? values[r.player_id] : null);
          // A player listed since the publish has no recent read; his value stands.
          row.value_recent = pub && pub.value_recent != null ? pub.value_recent : null;
          row.missed = pub && pub.missed != null ? pub.missed : null;
          return row;
        });
        published.forEach(function (r) { if (r.source === 'official' && !seen[r.player_id]) merged.push(r); });
        g[side + '_injuries'] = merged;
      });
    });
    return slate;
  }

  // ChaseMatchupCard.loadGames() calls load(); it returns the desk result shape.
  function load(date) {
    var today = easternToday();
    var day = date || today;
    var gameId = new URLSearchParams(global.location.search).get('game');
    var live = day === today && !gameId ? liveInjuries() : Promise.resolve(null);
    return Promise.all([loadJson(SLATE_URL).catch(function () { return null; }), live]).then(function (parts) {
      var slate = parts[0];
      if (slate && slate.sport === 'nba' && Array.isArray(slate.games) &&
          (slate.slate_date === day || (!date && gameId && slate.games.some(function (game) {
            return String(game.id) === gameId;
          })))) return desk(slate.slate_date === today ? withLiveInjuries(slate, parts[1]) : slate, 'Published slate');
      return loadFixtures(day, today);
    });
  }

  global.ChaseSportNBA = {
    SLATE_URL: SLATE_URL,
    EVIDENCE_URL: EVIDENCE_URL,
    MIN_GAMES: MIN_GAMES,
    load: load,
    mapGame: mapGame,
    detail: detail,
    injuryUpdates: injuryUpdates,
    injuryEvidence: injuryEvidence,
    selectSeason: selectSeason,
    chooseForm: chooseForm
  };
})(typeof window !== 'undefined' ? window : this);
