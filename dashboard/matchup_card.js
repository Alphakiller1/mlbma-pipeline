/** Public matchup desk — factual MLB/NFL/CFB/NBA cards, expansion, and slate loading. */
(function (global) {
  'use strict';

  var availability = global.ChasePlayerAvailability;

  function esc(value) {
    return String(value == null ? '' : value)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;')
      .replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  }

  function query() {
    try { return new URLSearchParams(global.location.search || ''); }
    catch (err) { return new URLSearchParams(); }
  }

  function easternDateIso(date) {
    return (date || new Date()).toLocaleDateString('en-CA', { timeZone: 'America/New_York' });
  }

  function shiftIso(iso, amount) {
    var parts = String(iso || easternDateIso()).split('-').map(Number);
    var date = new Date(Date.UTC(parts[0], (parts[1] || 1) - 1, parts[2] || 1));
    date.setUTCDate(date.getUTCDate() + amount);
    return date.toISOString().slice(0, 10);
  }

  function longDate(iso) {
    var parts = String(iso || '').split('-').map(Number);
    if (parts.length < 3) return 'Date unavailable';
    return new Date(Date.UTC(parts[0], parts[1] - 1, parts[2], 16)).toLocaleDateString('en-US', {
      weekday: 'long', month: 'short', day: 'numeric', timeZone: 'UTC'
    });
  }

  /* Day and time, nothing else. The date was redundant on a slate that is
     already scoped to one day, and the published kickoff_display carried
     whatever the source felt like ("Sun, Sep 9 · night"). */
  function clock(iso) {
    var date = new Date(iso || '');
    if (!iso || isNaN(date.getTime())) return '';
    var day = date.toLocaleDateString('en-US', {
      weekday: 'long', timeZone: 'America/New_York'
    });
    var time = date.toLocaleTimeString('en-US', {
      hour: 'numeric', minute: '2-digit', timeZone: 'America/New_York'
    });
    return day + ' · ' + time + ' ET';
  }

  function teamName(sport, abbr, supplied) {
    var registry = global.ChasePublicSportRegistry;
    if (registry && registry.teamName) return registry.teamName(sport, abbr, supplied);
    return supplied || abbr || 'Team unavailable';
  }

  function logoKey(sport, abbr) {
    var registry = global.ChasePublicSportRegistry;
    return registry && registry.logoKey ? registry.logoKey(sport, abbr) : abbr;
  }

  function logoHtml(sport, abbr, supplied, size, className) {
    var name = teamName(sport, abbr, supplied);
    var key = logoKey(sport, abbr);
    if (global.MLBMAAssets && MLBMAAssets.teamLogoImg) {
      return MLBMAAssets.teamLogoImg(key, size || 48, className || 'ca-matchup-logo', sport)
        .replace('alt="' + esc(String(key || '').toUpperCase()) + '"', 'alt="' + esc(name) + ' logo"');
    }
    return '<span class="ca-team-logo-placeholder" aria-hidden="true"></span>';
  }

  /* Baseball headshots resolve from a person id; football ones arrive as a
     published URL, because the league hosts them under an opaque asset hash
     rather than anything derivable from the player. Both land in the same
     frame. */
  function headshot(id, name, url) {
    var src = url || null;
    if (!src && id && global.MLBMAAssets && MLBMAAssets.headshotUrl) {
      src = MLBMAAssets.headshotUrl(id, 40, 'matchup');
    }
    if (src) {
      return '<img class="ca-matchup-card__shot" src="' + esc(src) +
        '" width="40" height="40" alt="' + esc(name || 'Probable starter') + '" loading="lazy" decoding="async">';
    }
    return '<span class="ca-matchup-card__shot ca-matchup-card__shot--empty" aria-hidden="true"></span>';
  }

  function gameStateLabel(state) {
    var value = String(state || 'scheduled').toLowerCase();
    if (value === 'live') return { label: 'Live', tone: 'is-live' };
    if (value === 'final') return { label: 'Final', tone: 'is-final' };
    if (value === 'postponed') return { label: 'Postponed', tone: 'is-watch' };
    if (value === 'delayed') return { label: 'Delayed', tone: 'is-watch' };
    if (value === 'canceled') return { label: 'Canceled', tone: 'is-muted' };
    return { label: 'Scheduled', tone: 'is-muted' };
  }

  function lineupLabel(value) {
    var state = String(value || '').toLowerCase();
    if (state.indexOf('confirm') >= 0) return { label: 'Confirmed', tone: 'is-ok' };
    if (state.indexOf('project') >= 0 || state.indexOf('expected') >= 0) return { label: 'Expected', tone: 'is-muted' };
    if (state.indexOf('partial') >= 0) return { label: 'Partial', tone: 'is-watch' };
    return { label: 'Not published', tone: 'is-muted' };
  }

  function safeNumber(value, digits) {
    if (value == null || value === '') return '';
    var number = Number(value);
    return Number.isFinite(number) ? number.toFixed(digits == null ? 2 : digits) : '';
  }

  function sideValue(game, side, suffix, fallback) {
    var value = game[side + '_' + suffix];
    return value == null || value === '' ? fallback : value;
  }

  function starterName(game, side, sport) {
    if (sport === 'nfl') {
      var qb = availability.nflStarter(game, side, 'QB');
      return qb ? qb.name : 'Quarterback Not Published';
    }
    return sideValue(game, side, 'starter', 'Probable Starter Not Published');
  }

  /* MLB had not posted a probable, so the slate named the arm RotoWire lists:
     "primary" is its PRIM tag - the bulk-innings arm behind an opener - and
     "projected" any other arm listed ahead of the announcement. */
  function starterRole(game, side) {
    var role = String(sideValue(game, side, 'starter_role', '')).toLowerCase();
    if (role === 'primary') return 'Primary';
    if (role === 'projected') return 'Projected';
    return '';
  }

  function starterMeta(game, side, sport) {
    if (sport === 'nfl') {
      var qb = availability.nflStarter(game, side, 'QB');
      if (!qb) return '';
      var designation = availability.status(game, side, qb);
      var depth = 'QB' + (qb.depth_rank || '');
      return depth + (designation ? ' · ' + designation : qb.depth_rank > 1 ? ' · Next on depth chart' : '');
    }
    var bits = [];
    var role = starterRole(game, side);
    if (role) bits.push(role);
    var hand = String(sideValue(game, side, 'hand', '')).toUpperCase();
    if (hand === 'R' || hand === 'RHP') bits.push('RHP');
    if (hand === 'L' || hand === 'LHP') bits.push('LHP');
    var wl = sideValue(game, side, 'starter_record', '');
    if (wl) bits.push(String(wl));
    return bits.join(' · ');
  }

  function indoors(game) {
    return game.weather_kind === 'indoor' || /^(indoor|dome|closed)/i.test(game.roof || '');
  }

  function conditions(game) {
    if (indoors(game)) return 'Indoors · Weather Not A Factor';
    var bits = [game.weather_temp != null && game.weather_temp !== '' ? game.weather_temp + '°F' : '',
      game.weather_cond, game.weather_wind,
      game.weather_precip_pct != null && game.weather_precip_pct !== '' ? game.weather_precip_pct + '% precip' : ''].filter(Boolean);
    var label = /retractable/i.test(game.roof || '') ? 'Outside forecast · ' : game.weather_kind === 'forecast' ? 'Forecast · ' : '';
    return bits.length ? label + bits.join(' · ') + (/retractable/i.test(game.roof || '') ? ' · Roof unconfirmed' : '')
      : game.conditions || 'Conditions Not Published';
  }

  /* The collapsed card's one line of weather: where the reading applies, the
     temperature and the sky. The full reading (wind, gusts, rain chance, roof)
     printed over the kickoff time on a third-width card, so it now rides in
     the title and in the expanded card. */
  function conditionsShort(game) {
    if (indoors(game)) return 'Indoors';
    var bits = [game.weather_temp != null && game.weather_temp !== '' ? game.weather_temp + '°F' : '',
      game.weather_cond].filter(Boolean);
    if (!bits.length) return conditions(game);
    return (/retractable/i.test(game.roof || '') ? 'Outside ' : '') + bits.join(' · ');
  }

  function venue(game) {
    return [game.venue, game.venue_city].filter(Boolean).join(' · ') || 'Venue Not Published';
  }

  /* ---------------------------------------------------------------------
   * Weather as a symbol, and numbers that carry their own grade.
   *
   * A card is scanned, not read. A condition spelled out in eight-point grey
   * ("Partly Cloudy, 12 mph, L To R") is the same weight as everything around
   * it, so nobody sees it; a symbol reads before the eye has finished landing.
   * The words stay beside it - the symbol is a second channel, never the only
   * one, and every icon carries its text in the label a screen reader gets.
   * ------------------------------------------------------------------ */

  /* Weather symbols now come from the shared desk set (dashboard/chase_icons.js)
     rather than from a filled 16x16 table kept here. Two icon vocabularies on
     one card - a filled weather glyph beside stroked outlines everywhere else -
     read as two different products stacked. */

  /* A number on a card should say how good it is without the reader having to
     know the league. The chip class comes from the published league baseline,
     so the colour is a statement about this season's distribution and not a
     threshold someone once typed in. */
  function gradeClass(value, context) {
    var A = global.MLBMAAssets;
    var n = Number(value);
    if (value == null || value === '' || !isFinite(n) || !A || !A.valueTier) return '';
    var tier = A.valueTier(n, context);
    return tier ? A.TIER_CHIP[tier] : '';
  }

  /* The same rank scale as the game page - the rank's place in its own
     denominator. This copy used to cut at 0.88/0.65/0.35/0.15, so 26th of 30
     read poor here and weak one click away. */
  function rankClass(rank, of) {
    var A = global.MLBMAAssets;
    return A && A.rankChipClass ? A.rankChipClass(rank, of) : '';
  }

  function hasScore(game) {
    return /^(live|final)$/i.test(game.game_state) && game.away_score != null && game.home_score != null;
  }

  function kickoff(game) {
    var state = String(game.game_state || '').toLowerCase();
    if (hasScore(game)) {
      return esc(game.away_score) + '–' + esc(game.home_score) + ' · ' + (state === 'final' ? 'Final' : 'Live');
    }
    return esc(clock(game.kickoff_utc) || game.kickoff_display || 'Time Not Published');
  }

  function fullMatchupUrl(sport, game) {
    var href = '/' + sport + '/matchup.html?game=' + encodeURIComponent(game.id || '');
    if (game.game_pk) href += '&gamePk=' + encodeURIComponent(game.game_pk);
    var slateDate = game.slate_date || (game.kickoff_utc && easternDateIso(new Date(game.kickoff_utc)));
    if (slateDate) href += '&date=' + encodeURIComponent(slateDate);
    return href;
  }

  function teamBlock(sport, game, side) {
    var score = hasScore(game) ? '<strong class="ca-phone-only ca-phone-score">' + esc(game[side + '_score']) + '</strong>' : '';
    // CFB crests are published as URLs on the board (college logos are not in
    // the MLB/NFL asset pipeline), and the club line carries conference rather
    // than a W-L record, which the model board does not publish.
    if (sport === 'cfb') {
      var cfbName = game[side + '_name'] || game[side] || 'Team';
      var cfbConf = game[side + '_conf'];
      var cfbColor = game[side + '_color'];
      var cfbLogo = game[side + '_logo'];
      var cfbAccent = cfbColor ? ' style="--team-accent:' + esc(cfbColor) + '"' : '';
      var cfbCrest = cfbLogo
        ? '<img class="ca-matchup-logo" src="' + esc(cfbLogo) + '" width="44" height="44" alt="' + esc(cfbName) + ' logo" loading="lazy" decoding="async">'
        : '<span class="ca-team-logo-placeholder" aria-hidden="true"></span>';
      return '<div class="ca-matchup-card__club ca-matchup-card__club--' + side + '"' + cfbAccent + '>' +
        cfbCrest +
        '<div class="ca-matchup-card__club-copy">' +
        '<span class="ca-matchup-card__name">' + esc(cfbName) + '</span>' +
        (cfbConf ? '<span class="ca-matchup-card__record">' + esc(cfbConf) + '</span>' : '') +
        '</div>' + score + '</div>';
    }
    // NBA crests arrive as ESPN URLs on the published slate, like CFB's; the
    // club line keeps its W-L record.
    if (sport === 'nba' || sport === 'cbb') {
      var nbaName = teamName(sport, game[side], game[side + '_name']);
      var nbaColor = game[side + '_color'] || (sport === 'nba' && global.MLBMAAssets && MLBMAAssets.teamColor
        ? MLBMAAssets.teamColor(game[side], 'nba') : null);
      var nbaLogo = game[side + '_logo'];
      var nbaRecord = game[side + '_record'];
      return '<div class="ca-matchup-card__club ca-matchup-card__club--' + side + '"' +
        (nbaColor ? ' style="--team-accent:' + esc(nbaColor) + '"' : '') + '>' +
        (nbaLogo
          ? '<img class="ca-matchup-logo" src="' + esc(nbaLogo) + '" width="44" height="44" alt="' + esc(nbaName) +
            ' logo" loading="lazy" decoding="async">'
          : sport === 'nba' && game[side] ? logoHtml('nba', game[side], nbaName, 44, 'ca-matchup-logo')
          : '<span class="ca-team-logo-placeholder" aria-hidden="true">' + ico('landmark', 'ca-phone-only', 20) + '</span>') +
        '<div class="ca-matchup-card__club-copy">' +
        '<span class="ca-matchup-card__name">' + esc(nbaName) + '</span>' +
        (nbaRecord ? '<span class="ca-matchup-card__record">' + esc(nbaRecord) + '</span>' : '') +
        '</div>' + score + '</div>';
    }
    var abbr = game[side];
    var supplied = game[side + '_name'];
    var name = teamName(sport, abbr, supplied);
    var record = game[side + '_record'];
    // Identity is the official crest plus the full team name (owner decision
    // 2026-09-10, and what the matchup IA asks for). The club colour survives
    // as a restrained left rule on the block rather than a filled tab, so the
    // crest is the thing that carries the club.
    //
    // Crest legibility is measured, not assumed: mlbma_assets.js composites
    // every logo over the card ground and picks the full-colour asset, ESPN's
    // dark variant, or a light plate accordingly.
    var code = String(abbr || '').toUpperCase();
    var accent = '';
    if (global.MLBMAAssets && MLBMAAssets.teamColor) {
      var clubColor = MLBMAAssets.teamColor(code, sport);
      if (clubColor) accent = ' style="--team-accent:' + esc(clubColor) + '"';
    }
    var crest = logoHtml(sport, abbr, supplied, 44, 'ca-matchup-logo');
    return '<div class="ca-matchup-card__club ca-matchup-card__club--' + side + '"' + accent + '>' +
      crest +
      '<div class="ca-matchup-card__club-copy">' +
      '<span class="ca-matchup-card__name">' + esc(name) + '</span>' +
      (record ? '<span class="ca-matchup-card__record">' + esc(record) + '</span>' : '') +
      '</div>' + score + '</div>';
  }

  function starterBlock(sport, game, side) {
    var name = starterName(game, side, sport);
    var id = sideValue(game, side, 'starter_id', '');
    return '<div class="ca-matchup-card__starter">' +
      headshot(id, name) + '<div><span class="ca-matchup-card__starter-label">' +
      (sport === 'nfl' ? 'Quarterback'
        : starterRole(game, side) === 'Primary' ? 'Primary pitcher' : 'Probable starter') + '</span>' +
      '<strong>' + esc(name) + '</strong><span>' + esc(starterMeta(game, side, sport)) + '</span></div></div>';
  }

  /* The desk symbol set (dashboard/chase_icons.js, glyphs from Lucide).
     Guarded, because a card must still render every word if the icon file has
     not loaded - the symbol is a second channel beside the label, never the
     label itself. */
  function ico(name, cls, px) {
    return (global.ChaseIcons && ChaseIcons.icon) ? ChaseIcons.icon(name, cls, px) : '';
  }

  function wxIco(text) {
    return (global.ChaseIcons && ChaseIcons.weatherIcon)
      ? ChaseIcons.weatherIcon(text, 'ca-matchup-card__ico', 16)
      : '';
  }

  /* A fact reads as symbol, then label, then value. The symbol is what makes a
     row of three cells scannable at a glance instead of three grey captions
     that all look alike. */
  function miniFact(label, value, tone, glyph, suffix, club, title) {
    return '<div class="ca-matchup-card__fact"' + (title ? ' title="' + esc(title) + '"' : '') + '><span>' +
      (glyph ? ico(glyph, 'ca-matchup-card__ico') : '') +
      (club ? '<span class="ca-preview-prefix">' + esc(club) + ' </span>' : '') + esc(label) + '</span><strong class="' +
      esc(tone || '') + '">' + esc(value === 0 ? '0' : value || 'Not published') + (suffix || '') + '</strong></div>';
  }


  /* Offensive context, straight from the published team-rankings snapshot.
     Rendered as value plus league rank so it reads as a description of the
     season, never as a forecast. projOSI and ppGap are absent from
     PUBLIC_RANK_METRICS and the snapshot's `status` family is never read, so
     the model-private fields are excluded by construction. */
  function ordinal(n) {
    var v = n % 100;
    if (v >= 11 && v <= 13) return 'th';
    return ['th', 'st', 'nd', 'rd'][n % 10] || 'th';
  }

  function contextStrip(game, side) {
    var ctx = game[side + '_context'];
    if (!ctx) return '';
    var cells = ['osi', 'wrc', 'woba', 'abq'].map(function (key) {
      var entry = ctx[key];
      var spec = PUBLIC_RANK_METRICS[key];
      if (!entry || !spec) return '';
      var value = Number(entry.value);
      if (!isFinite(value)) return '';
      var shown = spec.digits === 3
        ? value.toFixed(3).replace(/^0/, '')
        : value.toFixed(spec.digits);
      return '<div class="ca-ctx-cell">' +
        '<span class="ca-ctx-label">' + esc(spec.label) + '</span>' +
        '<strong class="ca-ctx-value ' + rankClass(entry.rank, entry.of) + '">' +
        esc(shown) + '</strong>' +
        '<span class="ca-ctx-rank">' + entry.rank + ordinal(entry.rank) +
        ' Of ' + entry.of + '</span>' +
        '</div>';
    }).filter(Boolean).join('');
    return cells ? '<div class="ca-ctx-strip">' + cells + '</div>' : '';
  }


  /* Matchup previews show undecided designations and a count of ruled-out
     players. Names and reasons remain in the full injury report. */
  function nflReportNote(game, side) {
    var report = (game.__nflCardReports || {})[side];
    var note = report ? report.sources || 'Injury report' : '';
    if (report && Number.isFinite(Date.parse(report.checked_at_utc))) note += ' · Checked ' +
      new Date(report.checked_at_utc).toLocaleTimeString('en-US',
        { hour: 'numeric', minute: '2-digit', timeZone: 'America/New_York', timeZoneName: 'short' });
    if (game.__nflCardStatus === 'unavailable') note = 'Live check unavailable. ' +
      (note || 'Showing the published report.');
    return note;
  }

  function availabilityPanel(game, side, teamLabel) {
    var list = game[side + '_availability_list'];
    if (!list) return '';
    var note = nflReportNote(game, side);
    var source = note ? '<p class="ca-avail-more" data-nfl-card-source="' + side + '">' + esc(note) + '</p>' : '';
    if (!list.length) {
      return '<section class="ca-avail"><h4 class="ca-ctx-head">' + esc(teamLabel) +
        '</h4><p class="ca-avail-empty">No designations reported</p>' + source + '</section>';
    }
    var remaining = list.filter(function (p) { return !availability.isOut(p.status); });
    var shown = remaining.slice(0, 5);
    var rows = shown.map(function (p) {
      var tone = p.status === 'Doubtful' || p.status === 'Did Not Practice' ? 'is-doubtful' : 'is-questionable';
      return '<li class="ca-avail-row">' +
        '<span class="ca-avail-pos">' + esc(p.position || '--') + '</span>' +
        '<span class="ca-avail-name">' + esc(p.name) + '</span>' +
        (p.detail ? '<span class="ca-avail-detail">' + esc(p.detail) + '</span>' : '<span></span>') +
        '<span class="ca-avail-status ' + tone + '">' + esc(p.status) + '</span>' +
        '</li>';
    }).join('');
    var more = remaining.length - shown.length;
    var ruledOut = list.length - remaining.length;
    var summary = [more > 0 ? '+' + more + ' more designated' : '',
      ruledOut ? ruledOut + ' ruled out' : ''].filter(Boolean).join(' · ');
    return '<section class="ca-avail"><h4 class="ca-ctx-head">' + esc(teamLabel) +
      '</h4>' + (rows ? '<ul class="ca-avail-list">' + rows + '</ul>' : '') +
      (summary ? '<p class="ca-avail-more">' + esc(summary) + '</p>' : '') +
      source + '</section>';
  }

  function previewClub(name) {
    return '<h4 class="ca-phone-only ca-preview-club">' + esc(name) + '</h4>';
  }

  function expandedHtml(sport, game, panelId) {
    var awayName = teamName(sport, game.away, game.away_name);
    var homeName = teamName(sport, game.home, game.home_name);
    // No starter blocks here: the collapsed card already shows both faces, and
    // repeating them made the same two headshots appear twice on expand.
    var html = '<div class="ca-matchup-card__expand" id="' + esc(panelId) + '" hidden>';
    if (sport === 'cbb') {
      return html + '<p class="ca-ctx-head">2026–27 observed team shooting · current-season sample</p>' +
        '<div class="ca-matchup-card__detail-grid">' + ['away', 'home'].map(function (side) {
          var r = game[side + '_summary'] || {};
          var name = side === 'away' ? awayName : homeName;
          var tone = r.source ? 'c-na' : global.MLBMAAssets.baselineChipClass(r.efg_pct,
            global.ChaseSportCBB.baseline(game.season || 2027, 'team', 'efg_o_all'), true);
          return previewClub(name) + miniFact('eFG%', r.efg_pct == null ? 'Not published' :
            (100 * r.efg_pct).toFixed(1) + '%', tone, '', '', name) +
            miniFact(r.source ? 'ESPN final boxes' : 'Reported games', r.games == null ? 'Not published' : r.games);
        }).join('') + '</div><div class="ca-matchup-card__detail-grid">' +
        miniFact('Broadcast', game.broadcast || 'Not published', '', 'tv') + '</div></div>';
    }
    if (sport === 'cfb') {
      return html + cfbAnalysis(game, awayName, homeName) + '</div>';
    }
    if (sport === 'nba') {
      return html + nbaAnalysis(game, awayName, homeName) + '</div>';
    }
    if (sport === 'nfl') {
      var awayAv = availabilityPanel(game, 'away', awayName);
      var homeAv = availabilityPanel(game, 'home', homeName);
      if (awayAv || homeAv) {
        html += '<div class="ca-ctx-duo">' + awayAv + homeAv + '</div>';
      }
    }
    if (sport === 'mlb') {
      var awayCtx = contextStrip(game, 'away'), homeCtx = contextStrip(game, 'home');
      if (awayCtx || homeCtx) {
        html += '<div class="ca-ctx-duo">' +
          '<section><h4 class="ca-ctx-head">' + esc(awayName) + ' Offense</h4>' + awayCtx + '</section>' +
          '<section><h4 class="ca-ctx-head">' + esc(homeName) + ' Offense</h4>' + homeCtx + '</section>' +
          '</div>';
      }
    }
    if (sport === 'mlb') {
      var awayLineup = lineupLabel(game.away_lineup_state);
      var homeLineup = lineupLabel(game.home_lineup_state);
      html += '<div class="ca-matchup-card__detail-grid">' +
        miniFact(awayName + ' lineup', awayLineup.label, awayLineup.tone) +
        miniFact(homeName + ' lineup', homeLineup.label, homeLineup.tone) +
        miniFact(awayName + ' bullpen', game.away_bullpen || 'Availability Not Published') +
        miniFact(homeName + ' bullpen', game.home_bullpen || 'Availability Not Published') +
        '</div>';
    } else {
      html += '<div class="ca-matchup-card__detail-grid">' +
        miniFact(awayName + ' availability', game.away_availability || game.availability_summary || 'Report Not Published') +
        miniFact(homeName + ' availability', game.home_availability || game.availability_summary || 'Report Not Published') +
        miniFact(awayName + ' rest', game.away_rest_days ? game.away_rest_days + ' days' : 'Not published') +
        miniFact(homeName + ' rest', game.home_rest_days ? game.home_rest_days + ' days' : 'Not published') +
        '</div>';
    }
    return html + '<div class="ca-matchup-card__environment">' +
      miniFact('Venue', venue(game)) + miniFact(sport === 'nfl' ? 'Weather and surface' : 'Conditions',
        [conditions(game), game.surface].filter(Boolean).join(' · ')) +
      (sport === 'nfl' ? miniFact('Broadcast', game.broadcast || 'Not Published', '', 'tv') : '') + '</div></div>';
  }


  /* The collapsed card carries the starter faces, the way the earlier Chase
     matchup cards did: a probable pitcher or a quarterback is the single most
     identifying fact about a game, and a name alone does not read at a glance.
     Both sides are built from the same template so the row is symmetric even
     when one side has no published starter. */
  function starterFace(sport, game, side) {
    var name = starterName(game, side, sport);
    var id = sideValue(game, side, 'starter_id', '');
    var shotUrl = null;
    if (sport === 'nfl') {
      var qb = availability.nflStarter(game, side, 'QB');
      shotUrl = qb && qb.headshot_url;
      id = null;
    }
    var meta = starterMeta(game, side, sport);
    var era = sport === 'mlb' ? safeNumber(sideValue(game, side, 'era', ''), 2) : '';
    var eraChip = era
      ? '<span class="ca-matchup-card__arm-era ' + gradeClass(era, 'era') + '">' +
        esc(era) + '<i>ERA</i></span>'
      : '';
    var metaHtml = meta
      ? '<span class="ca-matchup-card__arm-meta">' + esc(meta) + '</span>'
      // An unpublished line is an absence, not a headline, so it takes the
      // muted treatment rather than the tracked caps real data gets.
      : '<span class="ca-matchup-card__arm-meta is-absent">Season Line Not Published</span>';
    return '<div class="ca-matchup-card__arm">' +
      headshot(id, name, shotUrl) +
      '<div class="ca-matchup-card__arm-copy">' +
      '<span class="ca-matchup-card__arm-name">' + esc(name) + '</span>' +
      metaHtml + '</div>' + eraChip + '</div>';
  }

  function restSummary(game) {
    var away = game.away_rest_days, home = game.home_rest_days;
    if (away == null && home == null) return 'Rest Not Published';
    var fmt = function (v) { return v == null ? '--' : v + 'd'; };
    return fmt(away) + ' / ' + fmt(home);
  }

  /* Arms used over pitches thrown, in the three days before this game, away
     club first. It read "Workload Not Published" on every card of every slate
     because nothing published the field; it is published now, and the label
     beside it says what the two numbers are. */
  function bullpenSummary(game) {
    var away = game.away_bullpen, home = game.home_bullpen;
    if (!away && !home) return 'Workload Not Published';
    // Arms over pitches, away club first. The label names the window; the
    // slash is what says these are two numbers and not one.
    return [away || '—', home || '—'].join(' · ');
  }

  /* CFB middle band + facts. The middle band is each school's lead
     quarterback, as on the NFL card: his ESPN college headshot, his name and
     a season line, with yards per attempt as the graded chip (its FBS rank's
     tier colour). Owner 2026-10-01: the card states facts, never the model's
     read, so no projected points here; the three summary facts are records,
     conference and site. */
  function cfbHeadshotUrl(id) {
    return id ? 'https://a.espncdn.com/combiner/i?img=/i/headshots/college-football/players/full/' +
      encodeURIComponent(id) + '.png&w=96&h=96' : '';
  }

  function cfbInitials(name) {
    return String(name || '').split(/\s+/).filter(Boolean).slice(0, 2)
      .map(function (w) { return w.charAt(0); }).join('').toUpperCase();
  }

  function cfbArm(game, side) {
    var qb = availability.available(game, side, game[side + '_qbs'])[0];
    if (!qb || !qb.player_name) {
      return '<div class="ca-matchup-card__arm">' +
        '<span class="ca-matchup-card__shot ca-matchup-card__shot--empty" aria-hidden="true"></span>' +
        '<div class="ca-matchup-card__arm-copy">' +
        '<span class="ca-matchup-card__arm-name">' + esc(teamName('cfb', game[side], game[side + '_name'])) +
        '</span><span class="ca-matchup-card__arm-meta is-absent">Quarterback Not Published</span></div></div>';
    }
    var line = qb.line || {};
    var url = cfbHeadshotUrl(qb.player_id);
    var shot = url
      ? '<img class="ca-matchup-card__shot" src="' + esc(url) + '" width="40" height="40" alt="' +
        esc(qb.player_name) + '" loading="lazy" decoding="async" data-initials="' +
        esc(cfbInitials(qb.player_name)) + '">'
      : '<span class="ca-matchup-card__shot ca-matchup-card__shot--empty" aria-hidden="true">' +
        esc(cfbInitials(qb.player_name)) + '</span>';
    var pct = line.completion_pct && line.completion_pct.value != null
      ? (Number(line.completion_pct.value) * 100).toFixed(1) + '%' : null;
    var tds = line.touchdowns && line.touchdowns.value != null ? Math.round(Number(line.touchdowns.value)) + ' TD' : null;
    // A questionable starter is still named, with the designation beside him.
    var meta = ['QB', availability.status(game, side, qb)].concat([pct, tds]).filter(Boolean).join(' · ');
    var ypa = line.yards_per_attempt;
    var tone = ypa && ypa.rank && ypa.of && global.MLBMAAssets && MLBMAAssets.rankChipClass
      ? MLBMAAssets.rankChipClass(ypa.rank, ypa.of) : '';
    var chip = ypa && ypa.value != null
      ? '<span class="ca-matchup-card__arm-era ' + esc(tone) + '">' + esc(Number(ypa.value).toFixed(1)) +
        '<i>YPA</i></span>'
      : '';
    return '<div class="ca-matchup-card__arm">' + shot +
      '<div class="ca-matchup-card__arm-copy">' +
      '<span class="ca-matchup-card__arm-name">' + esc(qb.player_name) + '</span>' +
      '<span class="ca-matchup-card__arm-meta">' + esc(meta) + '</span></div>' + chip + '</div>';
  }

  // A portrait ESPN does not have (404) becomes the player's initials.
  if (global.document && !global.__caCardShotFallback) {
    global.__caCardShotFallback = true;
    global.document.addEventListener('error', function (event) {
      var img = event.target;
      if (!img || img.tagName !== 'IMG' || !img.classList.contains('ca-matchup-card__shot') ||
          !img.hasAttribute('data-initials')) return;
      var span = global.document.createElement('span');
      span.className = 'ca-matchup-card__shot ca-matchup-card__shot--empty';
      span.setAttribute('aria-hidden', 'true');
      span.textContent = img.getAttribute('data-initials');
      img.replaceWith(span);
    }, true);
  }
  /* NBA middle band: each club's leading scorer - the face a reader knows the
     club by - with his per-game line and his scoring average as the chip. The
     line is this season's once the club has played a few games, and last
     season's (for players on the current roster) until then. */
  function nbaLead(game, side) {
    var players = availability.available(game, side, game[side + '_rotation']).filter(function (p) {
      return p.player_name;
    });
    var lead = players.sort(function (a, b) { return (b.ppg || 0) - (a.ppg || 0); })[0];
    if (!lead) {
      return '<div class="ca-matchup-card__arm">' +
        '<span class="ca-matchup-card__shot ca-matchup-card__shot--empty" aria-hidden="true"></span>' +
        '<div class="ca-matchup-card__arm-copy"><span class="ca-matchup-card__arm-name">Leading Scorer</span>' +
        '<span class="ca-matchup-card__arm-meta is-absent">Not Published Yet</span></div></div>';
    }
    var meta = [lead.position, availability.status(game, side, lead),
      lead.rpg != null ? Number(lead.rpg).toFixed(1) + ' RPG' : null,
      lead.apg != null ? Number(lead.apg).toFixed(1) + ' APG' : null].filter(Boolean).join(' · ');
    var shot = lead.headshot
      ? '<img class="ca-matchup-card__shot" src="' + esc(lead.headshot) + '" width="40" height="40" alt="' +
        esc(lead.player_name) + '" loading="lazy" decoding="async" data-initials="' +
        esc(cfbInitials(lead.player_name)) + '">'
      : '<span class="ca-matchup-card__shot ca-matchup-card__shot--empty" aria-hidden="true">' +
        esc(cfbInitials(lead.player_name)) + '</span>';
    return '<div class="ca-matchup-card__arm">' + shot +
      '<div class="ca-matchup-card__arm-copy">' +
      '<span class="ca-matchup-card__arm-name">' + esc(lead.player_name) + '</span>' +
      '<span class="ca-matchup-card__arm-meta">' + esc(meta) + '</span></div>' +
      (lead.ppg != null ? '<span class="ca-matchup-card__arm-era">' + esc(Number(lead.ppg).toFixed(1)) +
        '<i>PPG</i></span>' : '') + '</div>';
  }

  function armsRow(sport, game) {
    if (sport === 'cbb') {
      return '<div class="ca-matchup-card__arms">' + cbbSpread(game, 'away') + cbbSpread(game, 'home') + '</div>';
    }
    if (sport === 'nba') {
      return '<div class="ca-matchup-card__arms" role="group" aria-label="Leading Scorers">' +
        nbaLead(game, 'away') + nbaLead(game, 'home') + '</div>';
    }
    if (sport === 'cfb') {
      return '<div class="ca-matchup-card__arms" role="group" aria-label="Quarterbacks">' +
        cfbArm(game, 'away') + cfbArm(game, 'home') + '</div>';
    }
    return '<div class="ca-matchup-card__arms" role="group" aria-label="' +
      (sport === 'mlb' ? 'Probable Starters' : 'Quarterbacks') + '">' +
      starterFace(sport, game, 'away') + starterFace(sport, game, 'home') + '</div>';
  }
  /* Posted market lines (ESPN's listed book, DraftKings). CBB cards read
     them from the fixture refresh and show each school's spread under that
     school with the opener; NFL, CFB and NBA cards read /api/market-lines
     after the slate paints (withLines) and show one Line cell. */
  function lineNumber(n, signed) {
    if (n == null) return null;
    if (signed && n === 0) return 'PK';
    var text = Math.abs(n).toFixed(1).replace(/\.0$/, '');
    return signed ? (n < 0 ? '−' : '+') + text : text;
  }
  function lineSource(game) {
    var l = game.market_lines;
    return l && l.provider ? ' (' + (l.provider === 'DraftKings' ? 'DK' : l.provider) + ')' : '';
  }
  function lineState(game) {
    if (game.lines_state === 'unavailable') return 'Unavailable';
    if (!(game.cbb_lines_checked || game.lines_state === 'checked')) return 'Checking';
    // The book takes a game's line down once it starts.
    return game.game_state === 'live' || game.game_state === 'final' ? 'Off board' : 'Not posted';
  }
  function sideLine(game, side) {
    var l = game.market_lines || {}, sign = side === 'home' ? 1 : -1;
    var now = lineNumber(l.home_current == null ? null : sign * l.home_current, true);
    var was = lineNumber(l.home_open == null ? null : sign * l.home_open, true);
    var who = game[side + '_abbr'] || game[side];
    return { now: now && who ? who + ' ' + now : now, was: was };
  }
  function cbbSpread(game, side) {
    var line = sideLine(game, side);
    return '<div>' + miniFact('Spread' + lineSource(game), line.now || lineState(game),
      line.now ? '' : 'is-pending') + '<span class="ca-cbb-card-sample">' + (line.now && line.was ? 'Open ' + line.was : ' ') + '</span></div>';
  }
  function cbbTotal(game) {
    var l = game.market_lines || {}, now = lineNumber(l.total_current), was = lineNumber(l.total_open);
    return miniFact(was && now ? 'Total · Open' : 'Total', now ? now + (was ? ' · ' + was : '') :
      lineState(game), now ? '' : 'is-pending', 'gauge');
  }
  /* NFL, CFB and NBA: one summary cell, the line as it is quoted - the
     favourite's spread, then the total ("NYG −2.5 · 40.5"). The opener and the
     book ride in the cell's title. Keeping it to one of the three cells holds
     the collapsed card to the style lock's height. */
  function lineCell(game) {
    var l = game.market_lines || {}, spread = null, total = lineNumber(l.total_current);
    if (l.home_current != null) {
      spread = l.home_current === 0 ? 'PK' :
        (l.home_current < 0 ? game.home : game.away) + ' −' + lineNumber(Math.abs(l.home_current));
    }
    var now = spread && total ? spread + ' · ' + total : spread || (total ? 'Total ' + total : null);
    var title = '';
    if (now) {
      var opened = [];
      if (l.home_open != null) {
        opened.push(l.home_open === 0 ? 'PK' :
          (l.home_open < 0 ? game.home : game.away) + ' −' + lineNumber(Math.abs(l.home_open)));
      }
      if (l.total_open != null) opened.push('total ' + lineNumber(l.total_open));
      title = 'Spread and total' + (l.provider ? ' at ' + l.provider + ' (via ESPN)' : '') +
        (opened.length ? '. Opened ' + opened.join(', ') : '');
    }
    return '<div class="ca-matchup-card__fact"' + (title ? ' title="' + esc(title) + '"' : '') + '><span>' +
      ico('gauge', 'ca-matchup-card__ico') + 'Line' + esc(lineSource(game)) + '</span><strong class="' +
      (now ? '' : 'is-pending') + '">' + esc(now || lineState(game)) + '</strong></div>';
  }
  function summaryRow(sport, game, statusLine) {
    if (sport === 'cbb') {
      var listed = (game.away_cbb_availability || []).length + (game.home_cbb_availability || []).length;
      var report = listed ? listed + (listed === 1 ? ' player listed' : ' players listed') :
        game.cbb_availability_pending ? 'Checking report' : game.cbb_fixture_check ? 'Matchup report checked' : 'No verified listing';
      return '<div class="ca-matchup-card__summary">'+cbbTotal(game)+
        miniFact('Availability',report)+
        miniFact('Site',game.neutral?'Neutral court':'Home court')+'</div>';
    }

    if (sport === 'nba') {
      var pending = 'Rest Pending';
      var rest = [game.away_rest_short, game.home_rest_short].every(function (r) { return !r || r === pending; })
        ? 'Pending'
        : (game.away || '') + ' ' + (game.away_rest_short || 'Pending') + ' · ' +
          (game.home || '') + ' ' + (game.home_rest_short || 'Pending');
      return '<div class="ca-matchup-card__summary">' +
        miniFact('Rest', rest, rest === 'Pending' ? 'is-pending' : '', 'calendar') +
        miniFact('Availability', /report pending/i.test(statusLine) ? 'Pending' : statusLine,
          /report pending/i.test(statusLine) ? 'is-pending' : '', 'whistle') +
        lineCell(game) +
        '</div>';
    }
    if (sport === 'cfb') {
      // Owner 2026-10-01: the card states facts, not the model's read - the
      // margin, win probability and total live in Model Center.
      var aCode = game.away || '', hCode = game.home || '';
      var records = (game.away_record || game.home_record)
        ? aCode + ' ' + (game.away_record || 'Not Published') + ' · ' + hCode + ' ' +
          (game.home_record || 'Not Published')
        : 'Not Published';
      return '<div class="ca-matchup-card__summary">' +
        miniFact('Records', records, '', 'users', '', '', records) +
        lineCell(game) +
        miniFact('Site', game.neutral ? 'Neutral site' : (game.stadium || game.venue || 'Not Published'),
          '', 'plane') +
        '</div>';
    }
    // The cell holds the distance and the two heaviest designations whole;
    // the origin city and the full count are in its title and the panel below.
    var travel = sport === 'mlb' ? bullpenSummary(game) : (game.away_travel || restSummary(game));
    var brief = sport === 'mlb' ? statusLine : String(statusLine).split(' · ').slice(0, 2).join(' · ');
    return '<div class="ca-matchup-card__summary">' +
      miniFact(sport === 'mlb' ? 'Bullpen, L3' : 'Travel',
        sport === 'mlb' ? travel : String(travel).replace(/ from .*$/, ''),
        '', sport === 'mlb' ? 'users' : 'plane', '', '', travel) +
      miniFact(sport === 'mlb' ? 'Lineup Status' : 'Availability', brief,
        '', sport === 'mlb' ? 'lineup' : 'whistle', '', '', statusLine) +
      (sport === 'nfl' ? lineCell(game) : miniFact('Broadcast', game.broadcast || 'Not Published', '', 'tv')) +
      '</div>';
  }
  /* Expanded CFB card: facts only (owner 2026-10-01 - the model's margins,
     totals and edges live in Model Center). Each school's SP+ and season
     rates, each with its FBS rank. */
  function cfbFact(entry, signed) {
    if (!entry || entry.value == null || !isFinite(Number(entry.value))) return 'Not published';
    var v = Number(entry.value);
    var text = (signed && v > 0 ? '+' : '') + v.toFixed(1);
    if (entry.rank && entry.of) {
      var r = entry.rank, mod = r % 100;
      var ord = mod >= 11 && mod <= 13 ? 'th' : (['th', 'st', 'nd', 'rd'][r % 10] || 'th');
      text += ' · ' + r + ord + ' of ' + entry.of;
    }
    return text;
  }

  function cfbAnalysis(game, awayName, homeName) {
    function rates(side) {
      var form = game[side + '_form'] || {};
      return form.rates || {};
    }
    function facts(side, name) {
      var r = rates(side), sp = game[side + '_adjusted_efficiency'] || {};
      return previewClub(name) + miniFact('SP+', cfbFact(sp.overall, true), '', '', '', name) +
        miniFact('Points/G', cfbFact(r.off_ppg), '', '', '', name) +
        miniFact('Allowed/G', cfbFact(r.def_ppg), '', '', '', name) +
        miniFact('Yds/play', cfbFact(r.off_yards_per_play), '', '', '', name);
    }
    return '<div class="ca-matchup-card__detail-grid">' +
      facts('away', awayName) + facts('home', homeName) + '</div>';
  }

  /* Expanded NBA card: facts only. Each club's ratings per 100 possessions
     and pace with its place among the 30 clubs, the basis they are read on,
     then everyone on the injury report. */
  function nbaAnalysis(game, awayName, homeName) {
    function facts(side, name) {
      var r = game[side + '_rates'] || {};
      var pace = r.pace || {}, games = game[side + '_rates_games'];
      var indicator = global.ChaseIcons && ChaseIcons.rankedPace(pace.rank, pace.of, false, 'NBA teams',
        games ? games + ' games · possessions per game' : 'Possessions per game');
      return previewClub(name) + miniFact('Net rating', cfbFact(r.net_rtg, true), '', '', '', name) +
        miniFact('Offense /100', cfbFact(r.off_rtg), '', '', '', name) +
        miniFact('Defense /100', cfbFact(r.def_rtg), '', '', '', name) +
        miniFact('Pace', cfbFact(r.pace), '', '', indicator, name);
    }
    var basis = game.away_rates_basis === game.home_rates_basis
      ? game.away_rates_basis
      : (game.away || '') + ' ' + game.away_rates_basis + ' · ' + (game.home || '') + ' ' + game.home_rates_basis;
    var awayAv = availabilityPanel(game, 'away', awayName);
    var homeAv = availabilityPanel(game, 'home', homeName);
    return '<p class="ca-ctx-head">Ratings: ' + esc(basis || 'Not Published') + '</p>' +
      '<div class="ca-matchup-card__detail-grid">' + facts('away', awayName) + facts('home', homeName) + '</div>' +
      (awayAv || homeAv ? '<div class="ca-ctx-duo">' + awayAv + homeAv + '</div>' : '') +
      '<div class="ca-matchup-card__detail-grid">' + miniFact('Broadcast', game.broadcast || 'Not Published', '', 'tv') + '</div>';
  }

  function cardHtml(sport, game) {
    var id = 'matchup-' + String(game.id || '').replace(/[^a-z0-9_-]/gi, '-');
    var panelId = id + '-details';
    var matchup = teamName(sport, game.away, game.away_name) + (game.neutral ? ' vs ' : ' at ') +
      teamName(sport, game.home, game.home_name);
    var state = gameStateLabel(game.game_state);
    var statusLine;
    if (sport === 'mlb') {
      var awayLineup = lineupLabel(game.away_lineup_state);
      var homeLineup = lineupLabel(game.home_lineup_state);
      statusLine = awayLineup.label === homeLineup.label ? awayLineup.label :
        awayLineup.label + ' / ' + homeLineup.label;
    } else if (sport === 'nfl' && Array.isArray(game.away_availability_list) && Array.isArray(game.home_availability_list)) {
      statusLine = availability.nflSummary(game.away_availability_list.concat(game.home_availability_list));
    } else {
      statusLine = game.availability_summary || 'Availability Report Pending';
    }
    var wxText = conditions(game);
    var hasWx = wxText && !/not published/i.test(wxText);
    var roof = game.roof || (sport === 'mlb' ? null : game.surface);
    return '<article class="ca-matchup-card" id="' + esc(id) + '" data-game="' + esc(game.id) +
      '" data-sport="' + esc(sport) + '">' +
      // Where the game is played is the first thing a reader orients on, so it
      // sits above everything else rather than fourth in a row of small facts.
      // The building's own facts - roof, surface - travel with its name.
      '<div class="ca-matchup-card__venue">' +
            // `landmark` for both sports. The stadium bowl is the more literal symbol
      // but at fifteen pixels two nested ellipses read as an eye, and a venue
      // line is the wrong place to make a reader work out what they are seeing.
      ico('landmark', 'ca-matchup-card__ico ca-matchup-card__ico--venue', 15) +
      '<span class="ca-matchup-card__venue-name">' +
      esc((sport === 'cfb' && game.event_name || '').replace(/^College Football Playoff\b/, 'CFP') || game.venue || 'Venue Not Published') + '</span>' +
      (game.venue_city ? '<span class="ca-matchup-card__venue-city"><span>' + esc(game.venue_city) + '</span></span>' : '') +
      (roof ? '<span class="ca-matchup-card__venue-tag">' +
        (/dome|indoor|closed|retract/i.test(String(roof)) ? ico('roof', 'ca-matchup-card__ico', 13) : '') +
        esc(String(roof).replace(/\s*·\s*status unconfirmed/i, '')) + '</span>' : '') +
      '<span class="ca-status-chip ' + state.tone + '">' + state.label + '</span></div>' +
      '<header class="ca-matchup-card__head"><span class="ca-matchup-card__kick">' +
      ico('clock', 'ca-matchup-card__ico') +
      (hasScore(game) ? '<span class="ca-card-scoreline">' + kickoff(game) + '</span>' +
        '<span class="ca-phone-only ca-phone-result ' + state.tone + '">' + state.label + '</span>' : kickoff(game)) + '</span>' +
      (state.label === 'Scheduled' || (/^(Live|Final)$/.test(state.label) && game.away_score != null && game.home_score != null)
        ? '' : '<span class="ca-phone-only ca-status-chip ' + state.tone + '">' + state.label + '</span>') +
      (hasWx ? '<span class="ca-matchup-card__wx"' + (indoors(game) ? ' data-indoor' : '') + '>' + wxIco(game.weather_cond || wxText) +
        '<span class="ca-wx-full">' + esc(wxText) + '</span><span class="ca-wx-short" title="' + esc(wxText) + '" aria-hidden="true">' +
        esc(conditionsShort(game)) + '</span></span>' : '') +
      '</header>' +
      '<div class="ca-matchup-card__teams">' + teamBlock(sport, game, 'away') +
      '<span class="ca-matchup-card__versus" aria-hidden="true">At</span>' + teamBlock(sport, game, 'home') + '</div>' +
      // The middle band and the three summary facts are sport-specific: MLB/NFL
      // carry starter faces + ops facts, CFB carries the model projection.
      armsRow(sport, game) +
      summaryRow(sport, game, statusLine) +
      expandedHtml(sport, game, panelId) +
      '<footer class="ca-matchup-card__actions">' +
      '<button type="button" class="ca-matchup-card__expand-btn" data-expand-matchup aria-expanded="false" aria-controls="' +
      esc(panelId) + '"><span>Expand Matchup</span>' +
      '<span class="ca-phone-only">Preview</span><span aria-hidden="true">+</span></button>' +
      '<a class="ca-matchup-card__detail-link" href="' + esc(fullMatchupUrl(sport, game)) + '"><span class="ca-matchup-card__detail-full">Full Matchup Analysis</span>' +
      '<span class="ca-phone-only ca-matchup-card__detail-short">Analyze Matchup: ' + esc(matchup) + '</span> <span aria-hidden="true">→</span></a>' +
      '</footer></article>';
  }

  function loadJson(url) {
    return fetch(url, { cache: 'no-store' }).then(function (response) {
      if (!response.ok) throw new Error('Request failed: ' + response.status);
      return response.json();
    });
  }

  function mlbState(game) {
    var abstractState = String(game && game.status && game.status.abstractGameState || '').toLowerCase();
    var detailed = String(game && game.status && game.status.detailedState || '').toLowerCase();
    if (abstractState === 'final') return 'final';
    if (abstractState === 'live') return 'live';
    if (detailed.indexOf('postpon') >= 0) return 'postponed';
    if (detailed.indexOf('delay') >= 0) return 'delayed';
    return 'scheduled';
  }

  function broadcasts(game) {
    var names = [];
    (game.broadcasts || []).forEach(function (item) {
      var name = item && (item.name || item.callSign);
      var type = String(item && item.type || '').toUpperCase();
      if (name && (!type || type === 'TV') && names.indexOf(name) < 0) names.push(name);
    });
    return names.slice(0, 2).join(', ');
  }

  function mapOfficialMlbGame(game) {
    var awayNode = game && game.teams && game.teams.away;
    var homeNode = game && game.teams && game.teams.home;
    var awayTeam = awayNode && awayNode.team;
    var homeTeam = homeNode && homeNode.team;
    if (!awayTeam || !homeTeam) return null;
    var away = String(awayTeam.abbreviation || '').trim();
    var home = String(homeTeam.abbreviation || '').trim();
    if (!away || !home) return null;
    var awayStarter = awayNode.probablePitcher || {};
    var homeStarter = homeNode.probablePitcher || {};
    var location = game.venue && game.venue.location || {};
    var weather = game.weather || {};
    var lineup = game.lineups || {};
    function record(node) {
      var leagueRecord = node && node.leagueRecord;
      return leagueRecord && leagueRecord.wins != null && leagueRecord.losses != null
        ? leagueRecord.wins + '-' + leagueRecord.losses : '';
    }
    function lineupState(players) { return players && players.length ? 'Confirmed' : 'Expected'; }
    return {
      id: String(game.gamePk), game_pk: game.gamePk, sport: 'mlb', game_state: mlbState(game),
      kickoff_utc: game.gameDate || null, away: away, home: home,
      away_name: awayTeam.name || '', home_name: homeTeam.name || '',
      away_record: record(awayNode), home_record: record(homeNode),
      away_score: awayNode.score, home_score: homeNode.score,
      venue: game.venue && game.venue.name || '',
      venue_id: game.venue && game.venue.id || null,
      away_team_id: awayTeam.id || null, home_team_id: homeTeam.id || null,
      venue_city: [location.city, location.stateAbbrev].filter(Boolean).join(', '),
      broadcast: broadcasts(game),
      conditions: [weather.temp != null ? weather.temp + '°F' : '', weather.condition, weather.wind].filter(Boolean).join(' · '),
      weather_temp: weather.temp != null ? weather.temp : '', weather_cond: weather.condition || '', weather_wind: weather.wind || '',
      away_starter: awayStarter.fullName || '', home_starter: homeStarter.fullName || '',
      away_starter_id: awayStarter.id || null, home_starter_id: homeStarter.id || null,
      away_hand: awayStarter.pitchHand && awayStarter.pitchHand.code || '',
      home_hand: homeStarter.pitchHand && homeStarter.pitchHand.code || '',
      away_era: awayStarter.era || '', home_era: homeStarter.era || '',
      away_lineup_state: lineupState(lineup.awayPlayers), home_lineup_state: lineupState(lineup.homePlayers),
      // The batting orders arrive on this same payload. They were being
      // discarded, which is why the analysis page had to re-request the
      // schedule to show a lineup at all.
      away_lineup: lineup.awayPlayers || [], home_lineup: lineup.homePlayers || [],
      freshness: 'Official schedule'
    };
  }

  function sameGame(left, right) {
    if (!left || !right) return false;
    if (left.game_pk && right.game_pk && String(left.game_pk) === String(right.game_pk)) return true;
    // A club pair repeats on every day of a series. Two games on different
    // days are never the same game, whatever clubs they share.
    if (left.kickoff_utc && right.kickoff_utc &&
        easternDateIso(new Date(left.kickoff_utc)) !== easternDateIso(new Date(right.kickoff_utc))) {
      return false;
    }
    return String(left.away || '').toUpperCase() === String(right.away || '').toUpperCase() &&
      String(left.home || '').toUpperCase() === String(right.home || '').toUpperCase();
  }

  function mergeGames(official, curated) {
    if (!official.length) return curated;
    return official.map(function (game) {
      var extra = curated.find(function (candidate) { return sameGame(game, candidate); });
      if (!extra) return game;
      var merged = Object.assign({}, game);
      Object.keys(extra).forEach(function (key) {
        if (extra[key] != null && extra[key] !== '') merged[key] = extra[key];
      });
      // Once MLB names a probable it is the arm, whatever RotoWire listed
      // when the slate was published.
      ['away', 'home'].forEach(function (side) {
        if (!game[side + '_starter']) return;
        ['starter', 'starter_id', 'hand', 'era'].forEach(function (field) {
          if (game[side + '_' + field]) merged[side + '_' + field] = game[side + '_' + field];
        });
        merged[side + '_starter_role'] = null;
      });
      merged.id = String(game.id);
      merged.game_pk = game.game_pk;
      return merged;
    });
  }

  function withScoreboard(result, sport) {
    if (!result.games.length || (sport === 'nba' && !result.dateIso)) return result;
    var url = '/api/game-status?sport=' + sport + (sport === 'nba' ? '&date=' + encodeURIComponent(result.dateIso) : '');
    result.statusReady = loadJson(url).then(function (payload) {
      var byId = new Map((payload.games || []).map(function (row) { return [row.id, row]; }));
      var observed = false;
      result.games.forEach(function (game) {
        var current = byId.get(String(game.id));
        if (!current || (game.game_state === 'final' && current.state !== 'final') ||
            (game.game_state === 'live' && current.state === 'scheduled')) return;
        var scored = current.state === 'live' || current.state === 'final';
        if (scored && (current.away.score == null || current.home.score == null)) return;
        game.game_state = current.state;
        game.away_score = current.away.score;
        game.home_score = current.home.score;
        if (current.away.record) game.away_record = current.away.record;
        if (current.home.record) game.home_record = current.home.record;
        observed = true;
      });
      if (observed) result.statusObservedAt = new Date().toISOString();
      return result;
    }).catch(function () { return result; });
    return result;
  }

  /* One /api/market-lines call for the days an NFL, CFB or NBA slate covers.
     A card is matched on ESPN's event id, then on both club codes, then on the
     school or club names; a pair seen on the card's own day wins over the
     same pair on another day. */
  var LINE_SPORTS = { nfl: 1, cfb: 1, nba: 1 };
  function lineKey(text) {
    return String(text || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase()
      .replace(/&/g, 'and').replace(/[^a-z0-9]/g, '');
  }
  function lineMatch(game, rows) {
    var id = String(game.id);
    var direct = rows.filter(function (r) { return r.id === id; })[0];
    if (direct) return direct;
    function sameSide(side, club) {
      club = club || {};
      var code = String(game[side] || '').toUpperCase();
      if (code && club.abbr && code === String(club.abbr).toUpperCase()) return true;
      var name = lineKey(game[side + '_name']);
      return !!name && (name === lineKey(club.location) || name === lineKey(club.name));
    }
    var pairs = rows.filter(function (r) { return sameSide('away', r.away) && sameSide('home', r.home); });
    var day = game.kickoff_utc ? easternDateIso(new Date(game.kickoff_utc)) : null;
    return pairs.filter(function (r) {
      return day && r.kickoff_utc && easternDateIso(new Date(r.kickoff_utc)) === day;
    })[0] || (pairs.length === 1 ? pairs[0] : null);
  }
  // Bowl season spans more than eight dates. Each endpoint retains its bounded
  // request size while the client covers the entire published schedule.
  function datedFeed(path, sport, days) {
    var sorted = days.slice().sort(), requests = [];
    for (var i = 0; i < sorted.length; i += 8) {
      var dates = sorted.slice(i, i + 8).map(function (d) { return d.replace(/-/g, ''); }).join(',');
      requests.push(loadJson(path + '?sport=' + sport + '&dates=' + dates).catch(function () { return null; }));
    }
    return Promise.all(requests).then(function (parts) {
      var good = parts.filter(function (p) { return p && p.status !== 'unavailable' && Array.isArray(p.games); });
      return good.length ? {games: good.reduce(function (all, p) { return all.concat(p.games); }, [])} : null;
    });
  }
  function withLines(result, sport) {
    if (!LINE_SPORTS[sport] || !result || !(result.games || []).length) return result;
    var days = [];
    result.games.forEach(function (game) {
      var when = game.kickoff_utc ? new Date(game.kickoff_utc) : null;
      var day = when && isFinite(when.valueOf()) ? easternDateIso(when) : result.dateIso;
      if (day && days.indexOf(day) < 0) days.push(day);
      if (!game.market_lines) game.lines_state = 'checking';
    });
    if (!days.length) return result;
    var prior = (result.statusReady || Promise.resolve(result)).catch(function () { return result; });
    var request = datedFeed('/api/market-lines', sport, days);
    result.statusReady = Promise.all([prior, request]).then(function (parts) {
      var updated = parts[0] || result, payload = parts[1];
      var rows = payload && payload.status !== 'unavailable' && Array.isArray(payload.games) ? payload.games : null;
      updated.games.forEach(function (game) {
        var hit = rows && lineMatch(game, rows);
        if (hit) game.market_lines = hit.lines;
        game.lines_state = rows || game.market_lines ? 'checked' : 'unavailable';
      });
      updated.linesObservedAt = new Date().toISOString();
      return updated;
    });
    return result;
  }

  function withWeather(result, sport) {
    if (!/^(nfl|cfb|nba|cbb)$/.test(sport) || !result) return result;
    var days = [];
    function addDay(day) { if (/^\d{4}-\d{2}-\d{2}$/.test(day || '') && days.indexOf(day) < 0) days.push(day); }
    addDay(result.dateIso);
    (result.games || []).forEach(function (game) {
      var when = new Date(game.kickoff_utc);
      if (Number.isFinite(when.valueOf())) addDay(easternDateIso(when));
    });
    if (!days.length) return result;
    var prior = (result.statusReady || Promise.resolve(result)).catch(function () { return result; });
    var request = datedFeed('/api/game-weather', sport, days);
    result.weatherReady = Promise.all([prior, request]).then(function (parts) {
      var updated = parts[0] || result, payload = parts[1], observed = false;
      if (!payload || !Array.isArray(payload.games)) return updated;
      updated.games.forEach(function (game) {
        var hit = lineMatch(game, payload.games);
        // A rescheduled fixture must not inherit a forecast for its old start.
        if (!hit || Date.parse(hit.kickoff_utc) !== Date.parse(game.kickoff_utc)) return;
        if (hit.roof) game.roof = hit.roof;
        if (sport === 'cfb') {
          if (hit.venue) game.stadium = hit.venue;
          game.neutral = hit.neutral === true;
          if (game.neutral) ['away','home'].forEach(function (side) {
            var km = hit[side + '_travel_km'];
            game[side + '_travel_km'] = km == null ? null : km;
            game[side + '_travel'] = km == null ? 'Not Measured' : Math.round(km/1.609344).toLocaleString() + ' miles';
            game[side + '_rest_days'] = hit[side + '_rest_days'] == null ? null : hit[side + '_rest_days'];
          });
        }
        if (hit.weather_kind === 'forecast' || hit.weather_kind === 'indoor') {
          ['weather_temp', 'weather_cond', 'weather_wind', 'weather_precip_pct', 'weather_kind',
            'weather_source', 'weather_source_url', 'weather_updated_at_utc'].forEach(function (key) { game[key] = hit[key]; });
          game.conditions = null;
        }
        observed = true;
      });
      if (observed) updated.weatherObservedAt = new Date().toISOString();
      return updated;
    });
    return result;
  }

  function loadGames(sport, adapter, dateIso) {
    return readGames(sport, adapter, dateIso).then(function (result) { return withWeather(result, sport); });
  }

  function readGames(sport, adapter, dateIso) {
    // Sports whose producer publishes a model board instead of an ops slate
    // (CFB) own their fetch + mapping through adapter.load(); it returns the
    // same desk result shape the SLATE_URL path does.
    if (adapter && typeof adapter.load === 'function') {
      var loaded = adapter.load(dateIso);
      return sport === 'nba' ? loaded.then(function (result) {
        return result.scoreboardLoaded ? result : withScoreboard(result, sport);
      }) : loaded;
    }
    if (!adapter || !adapter.SLATE_URL) return Promise.reject(new Error('Public slate URL missing.'));
    // Chips are graded as cards and game pages paint, so this season's league
    // baselines must be in the registry first. It never rejects: a failed fetch
    // leaves cells ungraded rather than holding the slate back.
    var baselines = (global.MLBMAAssets && global.MLBMAAssets.baselinesReady) || Promise.resolve(null);
    var publicRequest = loadJson(adapter.SLATE_URL).then(function (slate) {
      var normalized = global.ChasePublicSlate.normalize(sport, slate);
      return { normalized: normalized, error: null };
    }).catch(function (error) { return { normalized: { games: [] }, error: error }; });
    if (sport !== 'mlb') {
      return Promise.all([publicRequest, baselines]).then(function (parts) {
        var result = parts[0];
        if (result.error && !result.normalized.games.length) throw result.error;
        var desk = {
          games: result.normalized.games, generatedAt: result.normalized.generated_at,
          dataThrough: result.normalized.data_through, source: 'Published slate'
        };
        return sport === 'nfl' ? withScoreboard(desk, sport) : desk;
      });
    }
    var explicit = dateIso || query().get('date');
    return (explicit ? Promise.resolve(explicit) : nextMlbDate(easternDateIso()))
      .then(function (date) { return loadMlbDay(date, publicRequest, baselines); });
  }

  /* The day the desk opens on: today when anything is scheduled, else the
     next day with games. On an off day - the eve of the Wild Card Series,
     the gaps between postseason rounds, the All-Star break - today's schedule
     is empty and the desk used to fall back to the last published slate,
     which painted the regular-season finale as today's games. */
  function nextMlbDate(today) {
    return loadJson('https://statsapi.mlb.com/api/v1/schedule?sportId=1&startDate=' + today +
      '&endDate=' + shiftIso(today, 7)).then(function (payload) {
      var found = (payload.dates || []).filter(function (block) {
        return block.date >= today && (block.games || []).length;
      })[0];
      return found ? found.date : today;
    }).catch(function () { return today; });
  }

  function loadMlbDay(date, publicRequest, baselines) {
    var officialUrl = 'https://statsapi.mlb.com/api/v1/schedule?sportId=1&date=' + encodeURIComponent(date) +
      // NOTE: probablePitcher cannot be hydrated with stats on this endpoint -
      // probablePitcher(stats(...)) returns identity only (verified 2026-09-10),
      // so away_era/home_era stay empty and the card says so. Sourcing a season
      // line needs either a second call per pitcher
      // (/api/v1/people/{id}/stats?stats=season&group=pitching) or the slate
      // producer publishing away_era/home_era, which the public schema in
      // chase_public_slate.js already allows.
      '&hydrate=probablePitcher,team,venue,weather,broadcasts,lineups';
    var officialRequest = loadJson(officialUrl).then(function (payload) {
      var games = [];
      (payload.dates || []).forEach(function (block) {
        (block.games || []).forEach(function (game) {
          var mapped = mapOfficialMlbGame(game);
          if (mapped) games.push(mapped);
        });
      });
      return games;
    }).catch(function () { return []; });
    return Promise.all([publicRequest, officialRequest, baselines]).then(function (parts) {
      var published = parts[0].normalized;
      var official = parts[1];
      var games = mergeGames(official, published.games || []);
      games.forEach(function (game) { game.slate_date = date; });
      if (!games.length && parts[0].error) throw parts[0].error;
      // Season lines and team context are additive; both resolve to empty on
      // failure so the slate still renders.
      return Promise.all([loadStarterLines(games, date), loadTeamContext()])
        .then(function (extra) {
          return { games: applyEvidence(games, extra[0], extra[1]), published: published, official: official };
        });
    }).then(function (bundle) {
      var games = bundle.games, published = bundle.published, official = bundle.official;
      // Freshness has to describe what the cards are actually showing. It used
      // to report the published file's timestamp while the cards were drawn
      // from the live schedule - two provenances presented as one, and the
      // strip could say "data through yesterday" above today's fixtures. When
      // the official schedule supplies the games, the observation time is this
      // fetch; the file's own timestamp only applies when the file supplied
      // them.
      var fromOfficial = official.length > 0;
      return {
        games: games,
        generatedAt: fromOfficial ? new Date().toISOString() : (published.generated_at || null),
        dataThrough: fromOfficial ? new Date().toISOString() : (published.data_through || date),
        dateIso: date,
        source: fromOfficial
          ? (published.games && published.games.length
              ? 'Official MLB schedule, read live · published context merged in'
              : 'Official MLB schedule, read live')
          : 'Published MLB slate'
      };
    });
  }

  /* ---------------------------------------------------------------------
   * Evidence enrichment (2026-09-10).
   *
   * Two facts the collapsed card needs were reachable all along; neither was
   * being fetched.
   *
   * 1. The starter's season line. probablePitcher cannot be hydrated with
   *    stats on the /schedule endpoint (verified: it returns identity only),
   *    but /api/v1/people accepts a personIds list and DOES hydrate them - so
   *    the whole slate's starters cost one request, not thirty.
   *
   * 2. Team offensive context. OSI / RCV / ABQ / OBR / wRC+ / wOBA / Pitch
   *    Score already ship in dashboard/team_rankings_snapshot.json, which is
   *    already served publicly. Only the `status` family is withheld: it
   *    carries projOSI and ppGap, which design/public_metric_classification
   *    .json lists as model_private.
   *
   * Both are additive and fail soft: if either request fails the card renders
   * exactly as it did before, with the value explicitly unpublished.
   * ------------------------------------------------------------------ */

  // The public projection, not the snapshot. The snapshot's `status` family
  // carries projOSI and ppGap for all thirty clubs, and serving the whole file
  // published them to every visitor even though nothing rendered them.
  var TEAM_CONTEXT_URL = '/data/public/team_context.json';

  // Which metrics the card is allowed to show, and how to print them. The
  // exclusion of projOSI and ppGap now happens in the producer, so they are not
  // in the artifact this file reads at all.
  var PUBLIC_RANK_METRICS = {
    osi: { label: 'OSI', hi: true, digits: 1 },
    wrc: { label: 'wRC+', hi: true, digits: 0 },
    woba: { label: 'wOBA', hi: true, digits: 3 },
    rcv: { label: 'RCV', hi: true, digits: 1 },
    abq: { label: 'ABQ', hi: true, digits: 1 },
    obr: { label: 'OBR', hi: true, digits: 1 },
    pitchScore: { label: 'Pitch Score', hi: true, digits: 0 }
  };

  // The rankings snapshot keeps Baseball-Reference style codes; the schedule
  // endpoint keeps the club's own. Seven of thirty disagree, so an unaliased
  // join silently dropped ARI, CHW, KCR, SDP, SFG, TBR and WSN - nearly half
  // the sides on a normal slate.
  var TEAM_ALIAS = {
    ARI: 'AZ', ARZ: 'AZ', CHW: 'CWS', CWS: 'CWS', KCR: 'KC', SDP: 'SD',
    SFG: 'SF', TBR: 'TB', TBD: 'TB', WSN: 'WSH', WAS: 'WSH'
  };

  function canonTeam(code) {
    var key = String(code || '').toUpperCase().trim();
    return TEAM_ALIAS[key] || key;
  }

  var teamContextPromise = null;

  function loadTeamContext() {
    if (teamContextPromise) return teamContextPromise;
    teamContextPromise = loadJson(TEAM_CONTEXT_URL).then(function (payload) {
      // Ranks arrive already recomputed from each descriptive value against the
      // same league pool (scripts/publish_public_context.py), so there is one
      // ranking service and the matchup page and the league board cannot
      // disagree on a boundary team.
      return {
        teams: (payload && payload.teams) || {},
        generatedAt: (payload && payload.data_through_utc) || null,
        formulas: (payload && payload.formulas) || {}
      };
    }).catch(function () { return { teams: {}, generatedAt: null, formulas: {} }; });
    return teamContextPromise;
  }

  function seasonYear(dateIso) {
    var year = parseInt(String(dateIso || '').slice(0, 4), 10);
    return Number.isFinite(year) ? year : new Date().getFullYear();
  }

  /** One request for every probable starter on the slate. */
  function loadStarterLines(games, dateIso) {
    var ids = [];
    games.forEach(function (game) {
      ['away', 'home'].forEach(function (side) {
        var id = game[side + '_starter_id'];
        if (id && ids.indexOf(id) < 0) ids.push(id);
      });
    });
    if (!ids.length) return Promise.resolve({});
    var url = 'https://statsapi.mlb.com/api/v1/people?personIds=' + ids.join(',') +
      '&hydrate=stats(group=[pitching],type=[season],season=' + seasonYear(dateIso) + ')';
    return loadJson(url).then(function (payload) {
      var byId = {};
      (payload.people || []).forEach(function (person) {
        var stat = {};
        (person.stats || []).forEach(function (block) {
          var split = (block.splits || [])[0];
          if (split && split.stat) stat = split.stat;
        });
        byId[person.id] = {
          hand: person.pitchHand && person.pitchHand.code || '',
          era: stat.era != null ? stat.era : '',
          wins: stat.wins, losses: stat.losses,
          whip: stat.whip != null ? stat.whip : '',
          strikeouts: stat.strikeOuts, walks: stat.baseOnBalls,
          innings: stat.inningsPitched
        };
      });
      return byId;
    }).catch(function () { return {}; });
  }

  function applyEvidence(games, lines, context) {
    games.forEach(function (game) {
      ['away', 'home'].forEach(function (side) {
        var line = lines[game[side + '_starter_id']];
        if (line) {
          if (!game[side + '_hand'] && line.hand) game[side + '_hand'] = line.hand;
          if (line.era !== '' && line.era != null) game[side + '_era'] = line.era;
          if (line.wins != null && line.losses != null) {
            game[side + '_starter_record'] = line.wins + '-' + line.losses;
          }
          if (line.whip !== '' && line.whip != null) game[side + '_whip'] = line.whip;
        }
        var team = canonTeam(game[side]);
        if (context.teams[team]) game[side + '_context'] = context.teams[team];
      });
      game.context_generated_at = context.generatedAt;
    });
    return games;
  }

  function updateStatus(sport, result) {
    var fields = {
      sport: sport, state: result.games.length ? 'ok' : 'empty', publishedAt: result.generatedAt,
      dataCutoff: result.dataThrough, source: result.source, issues: [],
      slateDateEt: result.dateIso, gameCount: result.games.length
    };
    if (global.ChaseShell && ChaseShell.setContext) ChaseShell.setContext(fields);
    var context = document.getElementById('caContextBar');
    if (context && !result.generatedAt) {
      // AUDIT B3: this printed result.source verbatim, so the bar read
      // "MLB · ok" — a machine status value rendered as visible copy.
      var reading = result.games.length
        ? result.games.length + (result.games.length === 1 ? ' game' : ' games') + ' on the published slate'
        : 'No games on the published slate';
      context.textContent = sport.toUpperCase() + ' · ' + reading +
        (result.dateIso ? ' · ' + longDate(result.dateIso) : '');
      context.setAttribute('data-state', fields.state);
    }
    if (global.ChaseNav && ChaseNav.applyDataStatus && result.generatedAt) ChaseNav.applyDataStatus(fields);
  }

  /* A game that has ended leaves the matchup cards (owner, 2026-11-21): the
     board lists what is still to be played or under way. Ended means a feed
     says final (or canceled), or - when no feed says it is live or delayed -
     it started longer ago than a game of that sport runs, so a slate that
     has not been republished since still clears. A past day picked with the
     date controls keeps its finals: that is a look back, not the board. */
  var GAME_HOURS = { nfl: 4.5, cfb: 5, nba: 3.5, cbb: 3, mlb: 5.5 };
  // Desks a reader moves through day by day.
  var DATE_DESKS = { mlb: 1, cbb: 1 };
  var COMPLETED_DESKS = { nfl: 1, cfb: 1, nba: 1, cbb: 1 };
  function gameEnded(sport, game, now) {
    var state = String(game.game_state || '').toLowerCase();
    if (state === 'final' || state === 'canceled' || state === 'cancelled') return true;
    if (state === 'live' || state === 'delayed') return false;
    var start = Date.parse(game.kickoff_utc || '');
    return isFinite(start) && now - start > (GAME_HOURS[sport] || 4) * 3600000;
  }
  function showsEnded(desk) {
    return !!desk.results || (desk.viewChosen !== 'upcoming' && !!desk.chosenDate && !!desk.dateIso && desk.dateIso < easternDateIso());
  }

  function displayedGames(desk) {
    var games = desk.games || [];
    if (!desk.results || !desk.completedGames) return games;
    var used = new Set(games.map(function (game) { return game.id + '|' + String(game.kickoff_utc || '').slice(0, 10); }));
    return games.concat(desk.completedGames.filter(function (game) {
      return !used.has(game.id + '|' + String(game.kickoff_utc || '').slice(0, 10));
    }));
  }

  function filterGames(host, games) {
    var desk = host.__desk || {};
    var term = String(desk.query || '').trim().toLowerCase();
    var filter = desk.filter || 'all';
    var now = Date.now(), keepEnded = showsEnded(desk);
    return games.filter(function (game) {
      if (desk.results && String(game.game_state || '').toLowerCase() !== 'final') return false;
      if (!keepEnded && gameEnded(desk.sport, game, now)) return false;
      if (filter === 'confirmed' && sportLineupState(game).indexOf('Confirmed') < 0) return false;
      if (!term) return true;
      function starter(side) {
        if (desk.sport === 'nfl') return (availability.nflStarter(game, side, 'QB') || {}).name;
        if (desk.sport === 'cfb') return (availability.available(game, side, game[side + '_qbs'])[0] || {}).player_name;
        return game[side + '_starter'];
      }
      var text = [game.away, game.home, teamName(desk.sport, game.away, game.away_name),
        teamName(desk.sport, game.home, game.home_name), game.venue, game.broadcast,
        starter('away'), starter('home')].join(' ').toLowerCase();
      return text.indexOf(term) >= 0;
    });
  }

  function sportLineupState(game) {
    return lineupLabel(game.away_lineup_state).label + ' ' + lineupLabel(game.home_lineup_state).label;
  }

  // The home page carries four sports, so each shows its next six games and
  // links to the full slate.
  var EMBEDDED_LIMIT = 6;

  function toolbarHtml(host, sport, count) {
    var desk = host.__desk || {};
    var countText = (desk.embedded && count > EMBEDDED_LIMIT ? EMBEDDED_LIMIT + ' of ' : '') +
      count + (count === 1 ? ' game' : ' games');
    if (desk.embedded) {
      return '<div class="ca-embedded-slate-head"><span aria-live="polite">' + countText + '</span>' +
        '<a href="/' + sport + '/"><span>View full ' + sport.toUpperCase() + ' slate</span>' +
        '<span class="ca-phone-only">Full slate</span> <span aria-hidden="true">→</span></a></div>';
    }
    var html = '<div class="ca-desk-toolbar" data-desk-sport="' + esc(sport) + '"><div class="ca-desk-toolbar__primary">';
    if (sport === 'mlb' || sport === 'cbb') {
      html += '<div class="ca-desk-dates" aria-label="Choose matchup date">' +
        '<button type="button" data-date-shift="-1" aria-label="Previous day">←</button>' +
        '<button type="button" class="ca-desk-dates__today" data-date-today>' + longDate(desk.dateIso || easternDateIso()) + '</button>' +
        '<button type="button" data-date-shift="1" aria-label="Next day">→</button></div>';
    } else {
      html += '<strong class="ca-desk-window-label">' +
        (desk.results ? 'Completed games' : (sport === 'nfl' ? 'NFL Weeks' :
          (sport === 'nba' ? esc(longDate(desk.dateIso)) + ' · Tip-Off Times' : 'Kickoff windows'))) + '</strong>';
    }
    // Search moved to the header (#chaseNavSearch drives the same filter), so
    // the toolbar no longer carries a duplicate field.
    html += '</div><div class="ca-desk-toolbar__secondary">';
    if (COMPLETED_DESKS[sport]) {
      html += '<div class="ca-desk-views" role="group" aria-label="Game status">' +
        ['upcoming', 'completed'].map(function (view) {
          var selected = view === (desk.results || showsEnded(desk) ? 'completed' : 'upcoming');
          return '<button type="button" class="ca-desk-chip' + (selected ? ' is-on' : '') +
            '" data-slate-view="' + view + '" aria-pressed="' + selected + '">' +
            (view === 'upcoming' ? 'Upcoming' : 'Completed') + '</button>';
        }).join('') + '</div>';
    } else {
      html += '<button type="button" class="ca-desk-chip' +
        ((desk.filter || 'all') === 'all' ? ' is-on' : '') + '" data-filter="all">All games</button>';
    }
    if (sport === 'mlb' && !desk.results) {
      html += '<button type="button" class="ca-desk-chip' + (desk.filter === 'confirmed' ? ' is-on' : '') +
        '" data-filter="confirmed">Confirmed lineups</button>';
    }
    html += '<span class="ca-desk-count" aria-live="polite">' + countText + '</span></div></div>';
    return html;
  }

  function renderGroups(sport, games) {
    if (sport !== 'nfl') return '<div class="ca-slate-grid">' + games.map(function (game) { return cardHtml(sport, game); }).join('') + '</div>';
    var groups = [];
    var byKey = {};
    games.forEach(function (game) {
      var week = global.ChasePublicSlate.nflWeek(game);
      var key = week == null ? 'unknown' : String(week);
      if (!byKey[key]) {
        byKey[key] = { label: week == null ? 'Week Unavailable' : 'Week ' + week, games: [] };
        groups.push(byKey[key]);
      }
      byKey[key].games.push(game);
    });
    return groups.map(function (group) {
      var ordered = global.ChasePublicSlate.sortGames(group.games);
      return '<section class="ca-kickoff-window"><header><h2>' + esc(group.label) + '</h2><span>' + ordered.length +
        (ordered.length === 1 ? ' game' : ' games') + ' · chronological</span></header><div class="ca-slate-grid">' +
        ordered.map(function (game) { return cardHtml(sport, game); }).join('') + '</div></section>';
    }).join('');
  }

  /* The toolbar was moved onto the page head, so its controls are no longer
     inside the .ca-async slate host they drive. closest('.ca-async') therefore
     returned null and every date and filter control silently did nothing -
     next day did not advance, filters did not filter. Resolve the desk by
     walking up first, then falling back to the mounted slate on the page. */
  function deskHostFor(el) {
    var host = el && el.closest ? el.closest('.ca-async') : null;
    if (host && host.__desk) return host;
    var mounted = [].slice.call(document.querySelectorAll('.ca-async'))
      .filter(function (node) { return node.__desk; });
    if (!mounted.length) return null;
    // A page can carry more than one desk (the home route has MLB and NFL);
    // prefer the one this toolbar was rendered for.
    var scope = el && el.closest ? el.closest('[data-desk-sport]') : null;
    var want = scope && scope.getAttribute('data-desk-sport');
    if (want) {
      for (var i = 0; i < mounted.length; i++) {
        if (mounted[i].__desk.sport === want) return mounted[i];
      }
    }
    return mounted[0];
  }

  function render(host) {
    var desk = host.__desk || {};
    var shown = filterGames(host, displayedGames(desk));
    if (desk.results) shown.sort(function (a, b) { return String(b.kickoff_utc || '').localeCompare(String(a.kickoff_utc || '')); });
    var totalShown = shown.length;
    if (desk.embedded) shown = global.ChasePublicSlate.sortGames(shown).slice(0, EMBEDDED_LIMIT);
    host.setAttribute('data-state', shown.length ? 'ready' : 'empty');
    var toolbar = toolbarHtml(host, desk.sport, totalShown);
    // The date and filter controls belong on the title row, not in a band of
    // their own - a page that carries the mount point gets them there, and the
    // slate holds only the games.
    var controlHost = document.querySelector('[data-desk-toolbar-host]');
    var allEnded = !shown.length && !desk.results && !showsEnded(desk) && (desk.games || []).length > 0 &&
      (desk.games || []).every(function (game) { return gameEnded(desk.sport, game, Date.now()); });
    // A published slate carrying no game at all is not a filtered-out board.
    // College basketball goes dark from Christmas Eve and every league has off
    // days, so "adjust the filters" sent the reader after a game nobody had
    // scheduled. It also left the empty state undeclared, and the deploy gate
    // waits for a card or a declared empty state: on 2026-12-24 it saw neither,
    // timed out, and froze every desk's data for 17 hours. A failed fetch never
    // reaches here - loadGames rejects and mount paints .ca-error-state.
    var noneScheduled = !shown.length && !desk.results && !showsEnded(desk) && !allEnded &&
      !(desk.games || []).length;
    var searching = String(desk.query || '').trim();
    var empty = searching && !desk.completedLoading && !allEnded && !noneScheduled
      ? ['No matching ' + desk.sport.toUpperCase() + ' games', 'Try a different search or clear the field.']
      : desk.results ? (desk.completedLoading ? ['Loading completed games', ''] :
      ['No completed games', 'Final scores will appear here when games finish.'])
      : allEnded ? ['Every game on this slate has finished', DATE_DESKS[desk.sport] &&
        !desk.embedded ? 'Use the next-day arrow for the games ahead.' : 'The next slate appears here when it is published.']
      : noneScheduled ? ['No ' + desk.sport.toUpperCase() + ' games scheduled', DATE_DESKS[desk.sport] && !desk.embedded
        ? 'Use the next-day arrow for the games ahead.' : 'The next slate appears here when it is published.']
      : ['No matching games', 'Adjust the date, filters, or search.'];
    var emptyKind = allEnded ? 'ended' : noneScheduled ? 'none' : '';
    var body = renderGroups(desk.sport, shown) +
      (!shown.length ? '<div class="ca-empty-state"' + (emptyKind ? ' data-empty="' + emptyKind + '"' : '') + '><h2>' + empty[0] +
        '</h2>' + (empty[1] ? '<p>' + empty[1] + '</p>' : '') +
        (allEnded && COMPLETED_DESKS[desk.sport] && !desk.embedded
          ? '<button type="button" class="ca-desk-chip" data-slate-view="completed">View completed games</button>' : '') + '</div>' : '');
    if (controlHost) {
      controlHost.innerHTML = toolbar;
      host.innerHTML = body;
    } else {
      host.innerHTML = toolbar + body;
    }
    host.setAttribute('data-state', shown.length ? 'ready' : 'empty');
    // On the home page a sport with nothing scheduled drops below the ones
    // with games, so the first screen is always a matchup.
    var opening = desk.embedded && host.closest('.ca-opening-sport');
    if (opening) opening.classList.toggle('is-idle', !shown.length);
  }

  function renderPreservingState(host) {
    var open = Array.from(host.querySelectorAll('[data-expand-matchup][aria-expanded="true"]')).map(function (button) {
      return button.getAttribute('aria-controls');
    });
    var input = document.activeElement;
    var search = input && input.matches && input.matches('[data-desk-search]')
      ? { start: input.selectionStart, end: input.selectionEnd } : null;
    render(host);
    open.forEach(function (id) {
      var panel = document.getElementById(id), button = host.querySelector('[aria-controls="' + id + '"]');
      if (panel && button) {
        panel.hidden = false;
        button.setAttribute('aria-expanded', 'true');
        button.querySelector('span').textContent = 'Collapse matchup';
        button.closest('.ca-matchup-card').classList.add('is-expanded');
      }
    });
    if (search) {
      var next = host.querySelector('[data-desk-search]');
      if (next) { next.focus(); next.setSelectionRange(search.start, search.end); }
    }
  }

  function watchNflCards(host) {
    var games = (host.__desk.games || []).filter(function (game) {
      var kickoff = Date.parse(game.kickoff_utc);
      return game.game_state !== 'final' && Number.isFinite(kickoff) &&
        Math.abs(kickoff - Date.now()) <= 7 * 86400000;
    });
    if (!games.length) return;
    var snapshots = games.map(function (game) {
      return { away: game.away_availability_list, home: game.home_availability_list };
    });
    host.__stopNflInjuryWatch = availability.watch(function (signal) {
      return Promise.all(games.map(function (game) {
        return availability.nflReport(game, signal).catch(function () { return { status: 'unavailable' }; });
      }));
    }, function (updates) {
      var changed = false;
      games.forEach(function (game, index) {
        var data = (Array.isArray(updates) ? updates[index] : null) || { status: 'unavailable' };
        if (game.__nflCardStatus !== data.status) changed = true;
        game.__nflCardStatus = data.status;
        var reports = game.__nflCardReports = game.__nflCardReports || {};
        ['away', 'home'].forEach(function (side) {
          var next = (data.reports || {})[side], previous = reports[side];
          if (!next || (previous && previous.coverage === 'official' && next.coverage !== 'official')) return;
          var evidence = function (report) { return JSON.stringify(report &&
            { players: report.players, coverage: report.coverage, has_roster_updates: report.has_roster_updates }); };
          reports[side] = next;
          if (previous && evidence(previous) === evidence(next)) return;
          availability.applyNflReport(game, side, next, snapshots[index][side]);
          changed = true;
        });
      });
      if (changed) renderPreservingState(host);
      else games.forEach(function (game) {
        ['away', 'home'].forEach(function (side) {
          var node = host.querySelector('#matchup-' + game.id + ' [data-nfl-card-source="' + side + '"]');
          if (node) node.textContent = nflReportNote(game, side);
        });
      });
    }, function () {
      return host.isConnected && games.some(function (game) {
        return game.game_state !== 'final' && Date.now() < Date.parse(game.kickoff_utc) + 4 * 3600000;
      });
    });
  }

  function mount(opts) {
    opts = opts || {};
    var host = opts.host;
    if (!host) return Promise.reject(new Error('Slate host missing.'));
    if (host.__stopNflInjuryWatch) host.__stopNflInjuryWatch();
    host.__desk = host.__desk || {};
    host.__desk.sport = opts.sport;
    host.__desk.adapter = opts.adapter;
    host.__desk.embedded = !!opts.embedded;
    host.__desk.results = !!opts.results;
    host.__desk.viewChosen = opts.viewChosen || null;
    host.__desk.chosenDate = !!(opts.dateIso || query().get('date'));
    host.__desk.dateIso = opts.dateIso || query().get('date') || easternDateIso();
    host.setAttribute('data-state', 'loading');
    host.innerHTML = '<div class="ca-loading-state" role="status">Loading ' + esc(opts.sport.toUpperCase()) + ' matchups…</div>';
    // Only a date somebody chose is passed down; with none, the MLB loader
    // opens on the next day with games rather than on an empty today.
    return loadGames(opts.sport, opts.adapter,
      opts.dateIso || query().get('date') || null).then(function (result) {
      result = withLines(result, opts.sport);
      // Today's games are all over on a date desk: open on tomorrow's (once).
      if (DATE_DESKS[opts.sport] && !host.__desk.chosenDate && !opts.advanced && result.games.length &&
          result.games.every(function (game) { return gameEnded(opts.sport, game, Date.now()); })) {
        return mount(Object.assign({}, opts, { dateIso: shiftIso(result.dateIso || easternDateIso(), 1), advanced: true }));
      }
      host.__desk.games = result.games;
      host.__desk.dateIso = result.dateIso || host.__desk.dateIso;
      if (!host.__desk.embedded) updateStatus(opts.sport, result);
      render(host);
      if (opts.sport === 'nfl') watchNflCards(host);
      if (result.statusReady) result.statusReady.then(function(updated){
        if(!(updated.statusObservedAt || updated.availabilityChecked || updated.linesObservedAt) || (updated.dateIso && host.__desk.dateIso!==updated.dateIso))return;
        host.__desk.games=updated.games;renderPreservingState(host);
      });
      if (result.weatherReady) result.weatherReady.then(function (updated) {
        if (updated.weatherObservedAt && host.__desk.games === updated.games) renderPreservingState(host);
      });
      return result;
    }).catch(function (error) {
      host.setAttribute('data-state', 'error');
      host.innerHTML = '<div class="ca-error-state" role="alert"><h2>Matchups unavailable</h2><p>' +
        esc(error.message || 'The published slate could not be loaded.') + '</p><button type="button" data-retry-slate>Retry</button></div>';
      throw error;
    });
  }

  function bind() {
    document.addEventListener('click', function (event) {
      var expand = event.target.closest('[data-expand-matchup]');
      if (expand) {
        var card = expand.closest('.ca-matchup-card');
        var panel = document.getElementById(expand.getAttribute('aria-controls'));
        var opening = expand.getAttribute('aria-expanded') !== 'true';
        var host = card && card.closest('.ca-async');
        if (host) {
          host.querySelectorAll('[data-expand-matchup][aria-expanded="true"]').forEach(function (button) {
            if (button === expand) return;
            button.setAttribute('aria-expanded', 'false');
            button.querySelector('span').textContent = 'Expand matchup';
            var oldPanel = document.getElementById(button.getAttribute('aria-controls'));
            if (oldPanel) oldPanel.hidden = true;
            var oldCard = button.closest('.ca-matchup-card');
            if (oldCard) oldCard.classList.remove('is-expanded');
          });
        }
        expand.setAttribute('aria-expanded', opening ? 'true' : 'false');
        expand.querySelector('span').textContent = opening ? 'Collapse matchup' : 'Expand matchup';
        if (panel) panel.hidden = !opening;
        if (card) card.classList.toggle('is-expanded', opening);
        return;
      }
      var filter = event.target.closest('[data-filter]');
      if (filter) {
        var filterHost = deskHostFor(filter);
        if (filterHost && filterHost.__desk) {
          filterHost.__desk.filter = filter.getAttribute('data-filter');
          render(filterHost);
        }
        return;
      }
      var slateView = event.target.closest('[data-slate-view]');
      if (slateView) {
        var viewHost = deskHostFor(slateView);
        if (!viewHost) return;
        var desk = viewHost.__desk;
        desk.viewChosen = slateView.dataset.slateView;
        desk.results = desk.viewChosen === 'completed';
        if (desk.results && desk.adapter.loadCompleted && !desk.completedGames && !desk.completedLoading) {
          desk.completedLoading = true;
          desk.adapter.loadCompleted().then(function (games) {
            desk.completedGames = games;
          }).finally(function () {
            desk.completedLoading = false;
            if (desk.results) renderPreservingState(viewHost);
          });
        }
        render(viewHost);
        var control = document.querySelector('[data-desk-toolbar-host]') || viewHost;
        var next = control.querySelector('[data-slate-view="' + desk.viewChosen + '"]');
        if (next) next.focus({ preventScroll: true });
        return;
      }
      var shift = event.target.closest('[data-date-shift]');
      var today = event.target.closest('[data-date-today]');
      if (shift || today) {
        var dateHost = deskHostFor(shift || today);
        if (!dateHost || !dateHost.__desk) return;
        var nextDate = today ? easternDateIso() : shiftIso(dateHost.__desk.dateIso, Number(shift.getAttribute('data-date-shift')));
        mount({ sport: dateHost.__desk.sport, adapter: dateHost.__desk.adapter, host: dateHost,
          dateIso: nextDate, results: dateHost.__desk.results, viewChosen: dateHost.__desk.viewChosen });
        return;
      }
      var retry = event.target.closest('[data-retry-slate]');
      if (retry) {
        var retryHost = deskHostFor(retry);
        if (retryHost && retryHost.__desk) mount({ sport: retryHost.__desk.sport, adapter: retryHost.__desk.adapter,
          host: retryHost, dateIso: retryHost.__desk.dateIso, results: retryHost.__desk.results, viewChosen: retryHost.__desk.viewChosen });
      }
    });
    // Both home slates share the same search field. Keep the longer hint
    // when the desktop navigation has room for it.
    var phone = global.matchMedia && global.matchMedia('(max-width: 719px)');
    var search = phone && document.getElementById('chaseNavSearch');
    if (search && document.querySelector('.ca-opening-desk, [data-desk-toolbar-host]')) {
      var placeholder = search.placeholder;
      function searchHint() { search.placeholder = phone.matches ? 'Search teams or venues' : placeholder; }
      searchHint();
      if (phone.addEventListener) phone.addEventListener('change', searchHint);
      search.setAttribute('enterkeyhint', 'search');
    }
    document.addEventListener('input', function (event) {
      if (event.target.id !== 'chaseNavSearch') return;
      var value = event.target.value;
      // A filter started halfway down a long slate should show its first hit.
      if (phone && phone.matches && global.scrollY > event.target.offsetHeight) {
        global.scrollTo(0, 0);
      }
      document.querySelectorAll('.ca-async').forEach(function (host) {
        if (!host.__desk) return;
        host.__desk.query = value;
        render(host);
      });
    });

    document.addEventListener('input', function (event) {
      if (!event.target.matches('[data-desk-search]')) return;
      var host = event.target.closest('.ca-async');
      if (!host || !host.__desk) return;
      host.__desk.query = event.target.value;
      var start = event.target.selectionStart;
      render(host);
      var next = host.querySelector('[data-desk-search]');
      if (next) { next.focus(); next.setSelectionRange(start, start); }
    });
  }

  bind();

  global.ChaseMatchupCard = {
    mount: mount,
    mountSlate: function (opts) { return mount(opts); },
    mountMlb: function (opts) {
      opts = opts || {};
      opts.sport = 'mlb';
      opts.adapter = opts.adapter || global.ChaseSportMLB;
      return mount(opts);
    },
    loadGames: loadGames, canonTeam: canonTeam, gameEnded: gameEnded,
    fullMatchupUrl: fullMatchupUrl,
    teamName: teamName,
    logoHtml: logoHtml,
    cardHtml: cardHtml,
    conditions: conditions,
    withWeather: withWeather
  };
})(typeof window !== 'undefined' ? window : this);
