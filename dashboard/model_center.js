/**
 * Model Center client. All published producer boards load through the public,
 * read-only /api/model-center/board proxy.
 */
(function (global) {
  'use strict';

  function $(id) { return document.getElementById(id); }

  function esc(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }

  function qs() {
    try { return new URLSearchParams(location.search || ''); }
    catch (e) { return new URLSearchParams(); }
  }

  function setContext(text) {
    var el = $('mcContext');
    if (el) el.textContent = text;
  }

  function paintGate(sport, title, body) {
    var host = $('mcBoard');
    if (!host) return;
    host.innerHTML = boardToolbar(sport) + '<div class="mc-panel mc-empty"><h2>' +
      esc(title) + '</h2><p>' + esc(body) + '</p></div>';
  }

  /* ---------------------------------------------------------------------
   * Board rendering (2026-09-09). Implements the Model Center reference
   * renderings: a model-versus-market slate board, and a game detail view
   * when ?game= names one.
   *
   * Every value here comes from the public /api/model-center/board payload.
   * A field the board did not publish renders as "Not published", never as 0
   * or a guess. The one arithmetic presentation is projected total = away +
   * home when both scores exist. Edge is read from the payload and is never
   * recomputed client-side (chase-board/1).
   * ------------------------------------------------------------------ */

  function num(v) {
    if (v == null || v === '') return null;
    var n = Number(v);
    return Number.isFinite(n) ? n : null;
  }

  function signed(v, digits) {
    var n = num(v);
    if (n == null) return null;
    return (n > 0 ? '+' : '') + n.toFixed(digits == null ? 1 : digits);
  }

  function fixed(v, digits) {
    var n = num(v);
    return n == null ? null : n.toFixed(digits == null ? 1 : digits);
  }

  /* Official crest plus abbreviation, matching the public matchup cards.
     mlbma_assets.js selects the legible logo variant for the dark ground and
     provides an initials fallback if both CDN requests fail. The abbreviation
     remains visible beside the crest, so team identity never depends on the
     image alone. */
  function chip(sport, abbr, fullName, suppliedLogo, suppliedColor) {
    var code = String(abbr || '').toUpperCase();
    var tint = '';
    var crest = '';
    if (suppliedColor && /^#[0-9a-f]{6}$/i.test(String(suppliedColor))) {
      tint = ' style="--club:' + esc(suppliedColor) + '"';
    } else if (code && global.MLBMAAssets && MLBMAAssets.teamBarColor) {
      var hex = MLBMAAssets.teamBarColor(code, sport);
      if (hex) tint = ' style="--club:' + esc(hex) + '"';
    }
    if (suppliedLogo && /^https:\/\//i.test(String(suppliedLogo))) {
      crest = '<img class="mc-chip__crest" src="' + esc(suppliedLogo) +
        '" width="28" height="28" alt="" loading="lazy" decoding="async">';
    } else if (code && global.MLBMAAssets && MLBMAAssets.teamLogoImg) {
      crest = MLBMAAssets.teamLogoImg(code, 28, 'mc-chip__crest', sport);
    }
    return '<span class="mc-chip"' + tint +
      (fullName ? ' title="' + esc(fullName) + '"' : '') + '>' +
      (crest ? '<span class="mc-chip__mark" aria-hidden="true">' + crest + '</span>' : '') +
      '<span class="mc-chip__code">' + esc(code || '--') + '</span></span>';
  }

  /* One axis places both marks and both tick labels, and the domain is fixed
     per sport so every card on the board shares a scale and can be compared.
     MLB is run margin, NFL is point margin. */
  function domainFor(sport) {
    sport = String(sport).toLowerCase();
    if (sport === 'cfb' || sport === 'cbb') return 20;
    if (sport === 'nfl' || sport === 'wnba' || sport === 'nba') return 10;
    return 3;
  }

  /* The scale under the track, drawn as a scale.
     Three numbers at the ends and the middle tell a reader the domain but not
     where a mark sits inside it - a pin two thirds along is read as "somewhere
     past zero". Ticks at quarter intervals turn the track into something a
     value can be read off, which is the entire point of plotting it rather
     than printing it. */
  function axis(half) {
    // Ticks on round numbers of the unit being measured - runs for MLB, points
    // for NFL - rather than on fractions of the track. A baseball axis reading
    // "-0.8" describes nothing anybody scores; one reading "-1" does.
    // Five or seven labels, not thirteen. A crowded axis stops being a scale
    // and becomes a grey band of digits under the track - the reader counts
    // ticks instead of reading the mark that sits on them.
    var step = half >= 10 ? 5 : (half >= 5 ? 2 : 1);
    var steps = [];
    for (var v = -half; v <= half + 0.001; v += step) steps.push(Math.round(v * 100) / 100);
    var marks = steps.map(function (value) {
      var left = ((value / half + 1) / 2) * 100;
      var zero = Math.abs(value) < 0.001;
      var text = zero ? '0' : (value > 0 ? '+' : '') +
        (Math.abs(value % 1) > 0.001 ? value.toFixed(1) : String(value));
      return '<span class="mc-gauge__tick' + (zero ? ' is-zero' : '') +
        '" style="left:' + left.toFixed(2) + '%"><i></i><b>' + esc(text) + '</b></span>';
    }).join('');
    return '<div class="mc-gauge__axis">' + marks + '</div>';
  }

  function gauge(sport, modelVal, marketVal) {
    var m = num(modelVal), k = num(marketVal);
    if (m == null && k == null) {
      return '<p class="mc-withheld">Model and market lines are not published for this game.</p>';
    }
    var half = domainFor(sport);
    var clamp = function (v) { return Math.max(-half, Math.min(half, v)); };
    var pct = function (v) { return ((clamp(v) + half) / (2 * half)) * 100; };
    // Labels sit directly above their own mark, so the number and the position
    // on the axis read as one object. A label is roughly a fifth of the track
    // wide, so when the two marks are closer than that the labels would print
    // over each other ("MODMARKET"); below the threshold they fall back to
    // opposite ends of the track, which still reads correctly.
    // A legend is about 52px wide against a ~300px track, so two of them need
    // roughly 18% of the track between their centres to clear each other. The
    // threshold was 30, which on a three-run axis sent almost every card's
    // labels to opposite ends - furthest from the marks they name.
    var LABEL_CLEARANCE = 20;
    var apart = (m != null && k != null) ? Math.abs(pct(m) - pct(k)) : 100;
    var label = function (cls, name, v, side) {
      var align;
      if (side) {
        align = side === 'left' ? 'left:0;transform:none' : 'right:0;transform:none';
      } else {
        var x = pct(v);
        align = x < 15 ? 'left:0;transform:none'
          : (x > 85 ? 'right:0;transform:none'
            : 'left:' + x.toFixed(2) + '%;transform:translateX(-50%)');
      }
      return '<div class="mc-gauge__leg ' + cls + '" style="' + align + '">' +
        '<span>' + name + '</span><strong>' + esc(signed(v)) + '</strong></div>';
    };
    var crowded = apart < LABEL_CLEARANCE;
    var parts = '<div class="mc-gauge">';
    parts += '<div class="mc-gauge__legend">' +
      (m != null ? label('is-model', 'Model', m, crowded ? 'left' : null) : '') +
      (k != null ? label('is-market', 'Market', k, crowded ? 'right' : null) : '') + '</div>';
    parts += '<div class="mc-gauge__track">' +
      '<div class="mc-gauge__zero" style="left:' + pct(0).toFixed(2) + '%"></div>';
    if (m != null && k != null) {
      var lo = Math.min(pct(m), pct(k)), hi = Math.max(pct(m), pct(k));
      parts += '<div class="mc-gauge__span" style="left:' + lo.toFixed(2) +
        '%;width:' + (hi - lo).toFixed(2) + '%"></div>';
    }
    if (k != null) parts += '<div class="mc-gauge__pin mc-gauge__pin--market" style="left:' + pct(k).toFixed(2) + '%"></div>';
    if (m != null) parts += '<div class="mc-gauge__pin" style="left:' + pct(m).toFixed(2) + '%"></div>';
    parts += '</div>';
    parts += axis(half);
    return parts + '</div>';
  }

  function readRow(g, showMargin) {
    var lean = g.lean || g.model_lean || '';
    var withheld = g.edge_withheld_reason;
    // ChaseBoard.mapGame fills edge_withheld_reason with the literal string
    // "not published" whenever a board carries no edge_points. That is the
    // normal case, not a notice worth its own line, so only a real reason
    // is surfaced.
    if (withheld && String(withheld).toLowerCase() === 'not published') withheld = '';
    var vals = '';
    var mm = signed(g.model_margin), km = signed(g.market_margin);
    if (showMargin && mm) vals += '<span>Model ' + esc(mm) + '</span>';
    if (showMargin && km) vals += '<span>Market ' + esc(km) + '</span>';
    // The book's moneylines, both sides, as quoted.
    var ml = function (v) { return v == null ? null : (v > 0 ? '+' : '') + Math.round(v); };
    if (g.away_moneyline != null && g.home_moneyline != null) {
      vals += '<span>ML ' + esc(g.away || 'Away') + ' ' + esc(ml(g.away_moneyline)) + ' · ' +
        esc(g.home || 'Home') + ' ' + esc(ml(g.home_moneyline)) + '</span>';
    }
    if (g.market_book) vals += '<span class="mc-game__book">' + esc(g.market_book) + '</span>';
    return '<div class="mc-game__read">' +
      '<div><span class="mc-game__lean">' + esc(lean || 'No lean published') + '</span>' +
      (withheld ? '<span class="mc-withheld mc-game__note">' + esc(withheld) + '</span>' : '') +
      '</div>' +
      (vals ? '<div class="mc-game__values">' + vals + '</div>' : '') + '</div>';
  }

  function projectedScore(sport, g) {
    var away = fixed(g.away_projected, 1);
    var home = fixed(g.home_projected, 1);
    var published = away != null && home != null;
    var kick = kickoffLabel(g);
    return '<section class="mc-score" aria-label="Projected score">' +
      '<header class="mc-game__head"><span class="mc-score__label">Projected score</span>' +
      (kick ? '<span class="mc-game__time">' + esc(kick) + '</span>' : '') + '</header>' +
      '<div class="mc-score__match"><div class="mc-score__side">' +
      chip(sport, g.away, g.away_name, g.away_logo, g.away_color) +
      (published ? '<strong>' + esc(away) + '</strong>' : '') +
      '</div><span class="mc-score__divider" aria-hidden="true">–</span><div class="mc-score__side">' +
      chip(sport, g.home, g.home_name, g.home_logo, g.home_color) +
      (published ? '<strong>' + esc(home) + '</strong>' : '') +
      '</div></div>' +
      (published ? '' : '<p class="mc-score__pending">Score not published</p>') + '</section>';
  }

  function projectedTotal(g) {
    var total = num(g.total_projected);
    var away = num(g.away_projected), home = num(g.home_projected);
    if (total == null && away != null && home != null) total = away + home;
    return total;
  }

  function totalRead(g) {
    var model = projectedTotal(g), market = num(g.market_total);
    if (model == null) {
      return '<section class="mc-total is-withheld"><span class="mc-total__label">Total lean</span>' +
        '<strong>Not published</strong></section>';
    }
    if (market == null) {
      return '<section class="mc-total is-withheld"><span class="mc-total__label">Projected total</span>' +
        '<strong>' + esc(model.toFixed(1)) + '</strong>' +
        '<span class="mc-total__detail">Market total not published · no lean available</span></section>';
    }
    if (g.starters_pending) {
      return '<section class="mc-total is-withheld"><span class="mc-total__label">Projected total</span>' +
        '<strong>' + esc(model.toFixed(1)) + '</strong>' +
        '<span class="mc-total__detail">Market ' + esc(market.toFixed(1)) +
        ' · starters not announced · no lean</span></section>';
    }
    var delta = model - market;
    var direction = Math.abs(delta) < 0.05 ? 'At market' : (delta > 0 ? 'Over' : 'Under');
    var cls = delta > 0.05 ? ' is-over' : (delta < -0.05 ? ' is-under' : ' is-even');
    return '<section class="mc-total' + cls + '" aria-label="Total lean: ' + esc(direction) +
      '. Model ' + esc(model.toFixed(1)) + ', market ' + esc(market.toFixed(1)) + '">' +
      '<span class="mc-total__label">Total lean</span><strong>' + esc(direction) + '</strong>' +
      '<span class="mc-total__detail">Model ' + esc(model.toFixed(1)) + ' · Market ' +
      esc(market.toFixed(1)) + ' · ' + esc(signed(delta)) + '</span></section>';
  }

  function kickoffLabel(g) {
    var raw = g.kickoff_display || g.time || g.kickoff_utc || '';
    if (!/^\d{4}-\d{2}-\d{2}T/.test(String(raw))) return raw;
    var date = new Date(raw);
    if (isNaN(date.getTime())) return raw;
    return date.toLocaleString('en-US', {
      timeZone: 'America/New_York',
      month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit'
    }) + ' ET';
  }

  function matchupLabel(g) {
    return (g.away_name || g.away) + ' at ' + (g.home_name || g.home);
  }

  function cbbResearchLink(g) {
    return '<a class="ca-text-link mc-cbb-research" href="/cbb/matchup.html?game=' +
      encodeURIComponent(g.id) + '" aria-label="' + esc('Analyze matchup: ' + matchupLabel(g)) +
      '">Analyze matchup <span aria-hidden="true">→</span></a>';
  }

  function gameCard(sport, g, props) {
    var html = '<article class="mc-game" aria-label="' + esc(matchupLabel(g)) + '">';
    if (sport === 'cfb' && g.event_name) html += '<p class="mc-slot__title">' + esc(g.event_name) + '</p>';
    if (sport === 'cbb') {
      // A CBB game with a DraftKings line reads like every other sport's card:
      // the model against the market, the total, and any flagged opener edge.
      if (cbbPriced(g)) {
        return html + '<div class="mc-game__visuals">' + projectedScore(sport, g) +
          '<section class="mc-line"><span class="mc-line__label">Model vs market</span>' +
          gauge(sport, g.model_margin, g.market_margin) + '</section></div>' +
          totalRead(g) + cbbFirstHalf(g) + readRow(g, false) +
          '<footer class="mc-game__actions">' + cbbResearchLink(g) + '</footer></article>';
      }
      return html + projectedScore(sport, g) + cbbScoreSummary(g) + cbbFirstHalf(g) +
        '<footer class="mc-game__actions">' + cbbResearchLink(g) + '</footer></article>';
    }
    var key = modelGameKey(sport, g);
    var players = props.get(key);
    var action = players
      ? propsButton(key, matchupLabel(g), players.length)
      : (WEEKLY_PROPS[sport] || sport === 'wnba'
        ? '<p class="mc-game__props-status">No props published</p>' : '');
    return html + '<div class="mc-game__visuals">' + projectedScore(sport, g) +
      (action ? '<div class="mc-game__actions">' + action + '</div>' : '') +
      '<section class="mc-line"><span class="mc-line__label">Model vs market</span>' +
      gauge(sport, g.model_margin, g.market_margin) + '</section></div>' +
      totalRead(g) + readRow(g, false) +
      '</article>';
  }

  function cbbPriced(g) {
    return num(g.market_margin) != null || num(g.market_total) != null;
  }

  function tile(label, value) {
    return '<div class="mc-tile"><span>' + esc(label) + '</span><strong>' +
      esc(value == null ? 'Not published' : value) + '</strong></div>';
  }

  function cbbScoreSummary(g) {
    var margin = num(g.model_margin);
    var leader = margin >= 0 ? g.home : g.away;
    var read = margin == null ? 'Not published' : (Math.abs(margin) < 0.05
      ? 'Even' : leader + ' by ' + Math.abs(margin).toFixed(1));
    return '<dl class="mc-cbb-summary"><div><dt class="mc-total__label">Projected total</dt>' +
      '<dd>' + esc(fixed(projectedTotal(g), 1) || 'Not published') +
      '</dd></div><div><dt class="mc-total__label">Scoring margin</dt><dd>' +
      esc(read) + '</dd></div></dl>';
  }

  /* The first half (cbb-model halves.py): a fitted share of the full-game
     total and margin, so it is shown beside the game, never instead of it.
     A board without one prints nothing rather than "Not published" on every
     card. */
  function cbbFirstHalf(g) {
    var h = g.first_half;
    if (!h || num(h.projected_away) == null || num(h.projected_home) == null) return '';
    var margin = num(h.model_margin);
    var read = Math.abs(margin) < 0.05 ? 'Even' : (margin > 0 ? g.home : g.away) + ' by ' + Math.abs(margin).toFixed(1);
    return '<dl class="mc-cbb-summary mc-cbb-half" aria-label="First-half projection"><div>' +
      '<dt class="mc-total__label">First half</dt><dd><span>' + esc(g.away) + ' <b>' +
      esc(fixed(h.projected_away, 1)) + '</b></span><span class="mc-half-divider"> – </span><span><b>' +
      esc(fixed(h.projected_home, 1)) + '</b> ' + esc(g.home) + '</span></dd></div>' +
      '<div><dt class="mc-total__label">1H total</dt><dd>' + esc(fixed(h.projected_total, 1)) + '</dd></div>' +
      '<div><dt class="mc-total__label">1H margin</dt><dd>' + esc(read) + '</dd></div></dl>';
  }

  function detailView(sport, g) {
    var html = '<section class="mc-panel"><p class="mc-eyebrow">' +
      esc(sport.toUpperCase()) + ' · Game detail</p><div class="mc-hero">' +
      '<div class="mc-hero__side">' + chip(sport, g.away, g.away_name, g.away_logo, g.away_color) +
      '<span class="mc-hero__name">' + esc(g.away_name || g.away || '') + '</span>' +
      (g.away_record ? '<span class="mc-hero__sub">' + esc(g.away_record) + '</span>' : '') + '</div>';

    var aScore = fixed(g.away_projected, 1), hScore = fixed(g.home_projected, 1);
    html += '<div class="mc-hero__center"><div class="mc-hero__score">' +
      (aScore != null && hScore != null ? esc(aScore) + ' - ' + esc(hScore) : 'Not published') +
      '</div><div class="mc-hero__label">Projected score</div></div>';

    html += '<div class="mc-hero__side">' + chip(sport, g.home, g.home_name, g.home_logo, g.home_color) +
      '<span class="mc-hero__name">' + esc(g.home_name || g.home || '') + '</span>' +
      (g.home_record ? '<span class="mc-hero__sub">' + esc(g.home_record) + '</span>' : '') +
      '</div></div></section>';

    if (sport === 'cbb') {
      var market = cbbPriced(g) ? '<section class="mc-panel"><h2 class="mc-panel__title">Model versus market</h2>' +
        gauge(sport, g.model_margin, g.market_margin) + totalRead(g) + readRow(g, true) + '</section>' : '';
      return html + market + '<section class="mc-panel">' + cbbScoreSummary(g) + cbbFirstHalf(g) +
        cbbResearchLink(g) + '</section>';
    }

    html += '<section class="mc-panel"><h2 class="mc-panel__title">Model versus market</h2>' +
      gauge(sport, g.model_margin, g.market_margin) + totalRead(g) + readRow(g, true) + '</section>';

    var totalLabel = sport === 'mlb' ? 'Total runs' : 'Total points';
    html += '<section class="mc-panel"><h2 class="mc-panel__title">Key projections</h2>' +
      '<div class="mc-tiles">' +
      tile((g.away || 'Away') + ' projected', aScore) +
      tile((g.home || 'Home') + ' projected', hScore) +
      tile(totalLabel, fixed(projectedTotal(g), 1)) +
      tile('Market total', fixed(g.market_total, 1)) +
      tile('Win probability', g.win_probability == null ? null :
        Math.round(Number(g.win_probability) * (Number(g.win_probability) <= 1 ? 100 : 1)) + '%') +
      '</div></section>';

    return html;
  }

  /* An NFL week is not a flat list. It is Thursday, then four or five Sunday
     windows, then Sunday night and Monday night - and a reader looks for a
     window before they look for a game. A single grid of sixteen cards throws
     that structure away and makes them read every kickoff time to rebuild it.

     The slot label comes from the kickoff itself, so a flexed game moves
     between windows on its own and nothing here has to be told. */
  function slotOf(g) {
    var raw = g.kickoff_utc || g.kickoff || g.start_time || g.kickoff_display;
    var d = raw ? new Date(raw) : null;
    if (!d || isNaN(d.getTime())) return g.kickoff_display || 'Kickoff not published';
    var opts = { timeZone: 'America/New_York' };
    var day = d.toLocaleDateString('en-US', Object.assign({ weekday: 'long' }, opts));
    var hour = Number(d.toLocaleString('en-US', Object.assign({ hour: 'numeric', hour12: false }, opts)));
    if (day === 'Sunday' && hour >= 19) return 'Sunday Night';
    if (day === 'Monday' && hour >= 17) return 'Monday Night';
    if (day === 'Thursday') return 'Thursday Night';
    if (day !== 'Sunday') return day;
    var time = d.toLocaleTimeString('en-US',
      Object.assign({ hour: 'numeric', minute: '2-digit' }, opts));
    return 'Sunday ' + time;
  }

  function kickoffMs(g) {
    var raw = g.kickoff_utc || g.kickoff || g.start_time || g.kickoff_display;
    var t = raw ? Date.parse(raw) : NaN;
    return isNaN(t) ? Infinity : t;
  }

  function groupedGrid(sport, games, props) {
    var order = [];
    var bySlot = {};
    var earliest = {};
    games.forEach(function (g) {
      var slot = slotOf(g);
      if (sport === 'cfb' && Number.isFinite(kickoffMs(g))) {
        slot = new Date(kickoffMs(g)).toLocaleDateString('en-US', {
          timeZone: 'America/New_York', weekday: 'long', month: 'short', day: 'numeric', year: 'numeric'
        });
      }
      if (!bySlot[slot]) { bySlot[slot] = []; order.push(slot); }
      bySlot[slot].push(g);
      var t = kickoffMs(g);
      if (!(slot in earliest) || t < earliest[slot]) earliest[slot] = t;
    });
    // Windows read in the order they are played. Grouping alone left a 4:25
    // window above a 4:05 one whenever the board happened to list them that
    // way, which is exactly the structure the grouping exists to show.
    order.sort(function (a, b) { return earliest[a] - earliest[b]; });
    if (order.length < 2) {
      return '<div class="mc-grid">' +
        games.map(function (g) { return gameCard(sport, g, props); }).join('') + '</div>';
    }
    return order.map(function (slot) {
      var rows = bySlot[slot];
      // Every window uses the same columns, so a card is the same size whether
      // its window holds one game or nine and the rails line up down the page.
      return '<section class="mc-slot"><h3 class="mc-slot__title">' + esc(slot) + '</h3>' +
        '<div class="mc-grid">' +
        rows.map(function (g) { return gameCard(sport, g, props); }).join('') + '</div></section>';
    }).join('');
  }

  /* ---- MLB starter prop projections ----------------------------------
     Each probable starter's simulated distribution per prop: the projection,
     its 10th-90th percentile band drawn on a scale, the median, and the book's
     line where one is posted, with the model's over probability against the
     market's no-vig one. A missing posted line stays unavailable. */
  var MLB_PROPS = [
    ['K', 'Strikeouts', 12], ['Outs', 'Outs Recorded', 27], ['H', 'Hits Allowed', 12],
    ['BB', 'Walks', 6], ['ER', 'Earned Runs', 8]
  ];

  function overProbability(dist, line) {
    var pmf = dist && dist.pmf;
    if (!pmf) return ladderOver(dist, line);
    var p = 0;
    Object.keys(pmf).forEach(function (k) { if (Number(k) > line) p += Number(pmf[k]); });
    return p;
  }

  /* CFB yardage and volume carry a quantile ladder (value at each level)
     instead of a pmf: P(over) is read off it by linear interpolation, flat
     beyond the outermost levels. */
  function ladderOver(dist, line) {
    var q = dist && dist.q, levels = dist && dist.q_levels;
    if (!q || !levels || q.length !== levels.length) return null;
    if (line < q[0]) return 1 - levels[0];
    if (line >= q[q.length - 1]) return 1 - levels[levels.length - 1];
    for (var i = 0; i < q.length - 1; i++) {
      if (line >= q[i] && line < q[i + 1]) {
        var span = q[i + 1] - q[i];
        var at = span ? levels[i] + (levels[i + 1] - levels[i]) * (line - q[i]) / span : levels[i];
        return 1 - at;
      }
    }
    return null;
  }

  function pctText(v) { return v == null ? '' : Math.round(v * 100) + '%'; }

  function propMetric(key) {
    return ({ rush_attempts: 'carries', rush_car: 'carries', pass_yds: 'passing_yards',
      pass_att: 'pass_attempts', pass_cmp: 'completions', pass_td: 'passing_tds',
      pass_int: 'interceptions', rush_yds: 'rushing_yards', rec: 'receptions',
      rec_yds: 'receiving_yards' })[key] || key;
  }

  function quoteTime(value) {
    var date = new Date(value || '');
    return Number.isFinite(date.getTime()) ? date.toLocaleString('en-US', {
      month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit',
      timeZone: 'America/New_York'
    }) + ' ET' : '';
  }

  function playerKey(value) {
    return String(value || '').normalize('NFKD').replace(/[\u0300-\u036f]/g, '')
      .toLowerCase().replace(/[^a-z0-9]/g, '').replace(/(?:jr|sr|iii|ii|iv)$/, '');
  }

  function applyPropLines(players, quotes, state, replace) {
    players.forEach(function (player) {
      var matches = (quotes || []).filter(function (quote) {
        if (quote.team_id && player.team_id && String(quote.team_id) !== String(player.team_id)) return false;
        if (quote.espn_id && /^\d+$/.test(String(player.player_id || ''))) {
          return String(quote.espn_id) === String(player.player_id);
        }
        if (quote.team && quote.team !== player.team) return false;
        if (quote.opponent && quote.opponent !== player.opponent) return false;
        if (quote.player_id && player.player_id) return quote.player_id === player.player_id;
        var aliases = quote.player_aliases || [quote.player || quote.player_name];
        return aliases.some(function (name) {
          var key = playerKey(name);
          return key && key === playerKey(player.player_name) && players.filter(function (p) {
            return p.team === player.team && playerKey(p.player_name) === key;
          }).length === 1;
        });
      }).map(function (quote) {
        return Object.assign({}, quote, { prop: quote.metric || quote.prop, side: quote.side || 'over',
          best_book: quote.book_name || quote.book || quote.best_book,
          quote_status: state || 'snapshot' });
      });
      player.lines = replace ? matches : (player.lines || []).concat(matches);
      if (state) player.prop_quote_state = state;
    });
  }

  function propRow(stat, dist, lines, quoteState) {
    var scale = stat[2];
    var at = function (v) { return Math.max(0, Math.min(100, (Number(v) / scale) * 100)); };
    var posted = (lines || []).filter(function (l) {
      return propMetric(l.prop) === propMetric(stat[0]) && num(l.line) != null &&
        String(l.best_book || l.book || '').toLowerCase() !== 'model';
    }).sort(function (a, b) {
      return String(b.checked_at || b.quote_updated_at || b.last_update || '')
        .localeCompare(String(a.checked_at || a.quote_updated_at || a.last_update || ''));
    })[0];
    var line = posted ? Number(posted.line) : null;
    var modelOver = posted ? overProbability(dist, line) : null;
    var modelUnder = modelOver == null ? null : 1 - modelOver;
    var push = 0;
    if (posted && dist.pmf && Number.isInteger(line)) {
      push = Number(dist.pmf[String(line)] || 0);
      modelUnder = Math.max(0, modelUnder - push);
    }
    var label = stat[1] + ': projected ' + fixed(dist.mean, 1) + ', middle 80% ' + dist.p10 +
      ' to ' + dist.p90 + (posted ? ', sportsbook line ' + line : ', no posted line');
    var bar = '<div class="mc-prop__bar" role="img" aria-label="' + esc(label) + '">' +
      '<span class="mc-prop__band" style="left:' + at(dist.p10).toFixed(1) + '%;width:' +
      Math.max(1, at(dist.p90) - at(dist.p10)).toFixed(1) + '%"></span>' +
      '<span class="mc-prop__median" style="left:' + at(dist.p50).toFixed(1) + '%"></span>' +
      (posted ? '<span class="mc-prop__line" style="left:' + at(line).toFixed(1) + '%"></span>' : '') + '</div>';
    var BOOKS = { draftkings: 'DraftKings', fanduel: 'FanDuel', betmgm: 'BetMGM',
      bovada: 'Bovada', caesars: 'Caesars', prizepicks: 'PrizePicks', underdog: 'Underdog',
      sleeper: 'Sleeper', espnbet: 'ESPN BET', betrivers: 'BetRivers' };
    var bookKey = String((posted && (posted.best_book || posted.book)) || '').toLowerCase();
    var source = posted ? (BOOKS[bookKey] || posted.best_book || posted.book || 'Book') : '';
    var checked = posted && quoteTime(posted.checked_at || posted.quote_updated_at || posted.last_update);
    var snapshot = posted && posted.quote_status !== 'current';
    var gap = posted ? Math.round((Number(dist.mean) - line) * 10) / 10 : null;
    var unavailable = quoteState === 'checking' ? 'Checking…'
      : quoteState === 'closed' ? 'Market closed' : quoteState === 'error' ? 'Unavailable' : 'Not posted';
    function american(price) { return (Number(price) > 0 ? '+' : '') + String(Number(price)); }
    var odds = posted && posted.priced === true && posted.over_price != null && posted.under_price != null
      ? '<small>O ' + american(posted.over_price) + ' / U ' + american(posted.under_price) + '</small>' : '';
    return '<tr' + (posted ? ' class="has-line"' : '') + '><th scope="row">' + esc(stat[1]) + '</th>' +
      '<td class="mc-prop__proj"><strong>' + esc(fixed(dist.mean, 1)) + '</strong>' +
      '<small>' + esc(dist.p10 + '–' + dist.p90) + '</small>' + bar + '</td>' +
      '<td class="mc-prop__price mc-prop__posted">' + (posted
        ? '<strong>' + esc(line) + '</strong><span>' + esc(source) + '</span>' + odds +
          '<small>' + esc((snapshot ? 'Snapshot' : 'Checked') + (checked ? ' ' + checked : '')) + '</small>'
        : '<span>' + esc(unavailable) + '</span>') + '</td>' +
      '<td class="mc-prop__price mc-prop__compare">' + (posted
        ? '<strong>' + esc((gap > 0 ? '+' : '') + fixed(gap, 1)) + '</strong>' +
          '<span>' + (gap > 0 ? 'Above line' : gap < 0 ? 'Below line' : 'At line') + '</span>' +
          (modelOver == null ? '' : '<small>Model O ' + esc(pctText(modelOver)) +
            ' / U ' + esc(pctText(modelUnder)) + '</small>' +
            (push > 0.005 ? '<small>Push ' + esc(pctText(push)) + '</small>' : ''))
        : '<span>No line</span>') + '</td></tr>';
  }

  /* ---- Player prop projections (CFB, NFL, NBA) --------------------------
     cfb-model's and nfl-model's player layers (every QB, back and receiver
     on the week's board) and nba-model's (every rotation player tonight),
     one game at a time. Comparisons require a real posted threshold. */
  var WEEKLY_PROPS = {
    cfb: [
      ['pass_yds', 'Pass Yds', 450, 'untoned'], ['pass_att', 'Pass Att', 55, 'untoned'],
      ['pass_cmp', 'Comp', 40, 'untoned'], ['pass_td', 'Pass TD', 5, 'untoned'],
      ['pass_int', 'INT', 3, 'untoned'], ['rush_yds', 'Rush Yds', 200, 'untoned'],
      ['rush_car', 'Carries', 30, 'untoned'], ['rec', 'Rec', 12, 'untoned'], ['rec_yds', 'Rec Yds', 180, 'untoned']
    ],
    nfl: [
      ['passing_yards', 'Pass Yds', 450, 'untoned'], ['pass_attempts', 'Pass Att', 55, 'untoned'],
      ['completions', 'Comp', 40, 'untoned'], ['passing_tds', 'Pass TD', 5, 'untoned'],
      ['interceptions', 'INT', 3, 'untoned'], ['rushing_yards', 'Rush Yds', 200, 'untoned'],
      ['rush_attempts', 'Rush Att', 15, 'untoned'], ['carries', 'Carries', 30, 'untoned'],
      ['targets', 'Targets', 15, 'untoned'], ['receptions', 'Rec', 12, 'untoned'],
      ['receiving_yards', 'Rec Yds', 180, 'untoned']
    ],
    nba: [
      ['points', 'Pts', 45, 'untoned'], ['rebounds', 'Reb', 20, 'untoned'],
      ['assists', 'Ast', 15, 'untoned'], ['threes', '3PM', 8, 'untoned'], ['pra', 'PRA', 70, 'untoned']
    ]
  };
  var PROP_POSITION_ORDER = { QB: 0, RB: 1, WR: 2, TE: 3 };
  // A market the player barely has a role in is not shown: a back's "0.2
  // receptions" line is noise, not a prop. Same floors cfb-model applies.
  var PROP_MIN_MEAN = { receptions: 0.5, rec: 0.5, targets: 0.7, receiving_yards: 4, rec_yds: 4,
    carries: 1.5, rush_attempts: 1.5, rush_car: 2, rushing_yards: 4, rush_yds: 4 };

  function propShown(p, stat) {
    var dist = p.stats[stat[0]];
    var mean = num(dist && dist.mean);
    var floor = PROP_MIN_MEAN[stat[0]];
    return mean != null && (floor == null || mean >= floor);
  }

  // The board game a projection belongs to: cfb-model names it; an NFL
  // projection carries its club, opponent and side, and NFL games are AWAY@HOME.
  // (WNBA rows are grouped by wnbaPlayers, which keys them itself.)
  function propGameKey(sport, p) {
    if (sport === 'cfb') return p.game_key;
    if (sport === 'nba') return p.game_id == null ? null : String(p.game_id);
    return p.home ? p.opponent + '@' + p.team : p.team + '@' + p.opponent;
  }

  /* WNBA rows are one player-market each (projection, DraftKings line and the
     model's probability for its side); a card gathers a player's markets. */
  var WNBA_MARKETS = [['player_points', 'Points'], ['player_rebounds', 'Rebounds'],
    ['player_assists', 'Assists'], ['player_threes', '3PM']];

  function wnbaPlayers(rows) {
    var byId = {}, order = [];
    rows.forEach(function (r) {
      if (!r || !r.player || r.projection == null || !r.away || !r.home) return;
      var id = r.away + '@' + r.home + ':' + (r.player_id || r.player);
      if (!byId[id]) {
        byId[id] = {
          player_name: r.player, team: r.team,
          game: r.away + '@' + r.home,             // AWAY@HOME, matched on the clubs
          home: r.team === r.home,                 // which side of that game
          opponent: r.team === r.home ? r.away : r.home,
          markets: {}
        };
        order.push(id);
      }
      byId[id].markets[r.market] = r;
    });
    return order.map(function (id) { return byId[id]; });
  }

  function wnbaOver(row) {
    if (row.model_prob == null || !row.side) return null;
    var pr = Number(row.model_prob);
    return String(row.side).toLowerCase() === 'over' ? pr : 1 - pr;
  }

  function wnbaMarketShown(p, market) {
    return p.markets[market[0]] && num(p.markets[market[0]].projection) >= 0.25;
  }

  function wnbaPropCard(p, g) {
    var side = p.home ? 'home' : 'away';
    // A market projected under a quarter of a unit (a 0.0 3PM) is no role.
    var body = WNBA_MARKETS.filter(function (m) { return wnbaMarketShown(p, m); }).map(function (m) {
      var r = p.markets[m[0]];
      var over = wnbaOver(r);
      var odds = r.odds == null ? '' : ' (' + (Number(r.odds) > 0 ? '+' : '') + r.odds + ')';
      return '<tr><th scope="row">' + esc(m[1]) + '</th>' +
        '<td class="mc-prop__proj"><strong>' + esc(fixed(r.projection, 1)) + '</strong></td>' +
        '<td class="mc-prop__price"><span>' + esc(r.line == null ? 'Model only' : 'DraftKings') + '</span>' +
        (r.line == null ? '' : '<span>' + esc('O/U ' + r.line + odds) + '</span>') + '</td>' +
        '<td class="mc-prop__price' + (over == null ? '' : (over >= 0.55 ? ' is-over' : (over <= 0.45 ? ' is-under' : ''))) +
        '"><span>Over</span><strong>' + esc(over == null ? 'Unpriced' : pctText(over)) + '</strong></td></tr>';
    }).join('');
    return '<article class="mc-prop">' +
      '<header class="mc-prop__head">' + chip('wnba', g ? g[side] : p.team, p.team) +
      '<div><h3>' + esc(p.player_name) + '</h3><p>' + esc(p.team + ' vs ' + p.opponent) + '</p></div></header>' +
      '<table class="mc-prop__table"><thead><tr><th>Prop</th><th>Proj</th>' +
      '<th>Line</th><th>Model</th></tr></thead><tbody>' + body + '</tbody></table></article>';
  }

  function propPlayerAvailable(player) {
    return player && !global.ChasePlayerAvailability.isOut(player.injury_status || player.availability || player.status);
  }

  function modelGameKey(sport, g) {
    // WNBA board IDs include spaces. Match its props on the club codes.
    return sport === 'wnba' ? g.away + '@' + g.home : String(g.id || g.game_id || g.key || '');
  }

  function propsByGame(sport, rows) {
    var groups = new Map();
    var markets = WEEKLY_PROPS[sport];
    if (!markets && sport !== 'wnba') return groups;
    var wnba = sport === 'wnba';
    var players = wnba ? wnbaPlayers(rows) : rows;
    players.forEach(function (player) {
      var eligible = wnba
        ? WNBA_MARKETS.some(function (market) { return wnbaMarketShown(player, market); })
        : propPlayerAvailable(player) && player.stats &&
          markets.some(function (stat) { return propShown(player, stat); });
      if (!eligible) return;
      var key = wnba ? player.game : propGameKey(sport, player);
      if (!key) return;
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(player);
    });
    return groups;
  }

  function anytimeTd(p) {
    var v = p.anytime_td != null ? p.anytime_td : (p.metrics || {}).anytime_td_probability;
    return v == null ? null : Number(v);
  }

  function weeklyPropCard(sport, p, g) {
    var side = p.home ? 'home' : 'away';
    var body = WEEKLY_PROPS[sport].filter(function (stat) { return propShown(p, stat); })
      .map(function (stat) { return propRow(stat, p.stats[stat[0]], p.lines, p.prop_quote_state); }).join('');
    var games = Number(sport === 'cfb' || sport === 'nba' ? p.games : p.history_games) || 0;
    var td = anytimeTd(p);
    var meta = [p.team, p.position,
      sport === 'nba' && p.minutes != null ? fixed(p.minutes, 1) + ' min expected' : '',
      sport === 'nba' && !games && p.history_games
        ? p.history_games + ' games last season'
        : games + (games === 1 ? ' game' : ' games') + (sport === 'nba' ? ' this season' : ''),
      p.injury_status || p.availability || '',
      td != null ? 'Anytime TD ' + pctText(td) : ''
    ].filter(Boolean).join(' \u00b7 ');
    return '<article class="mc-prop">' +
      '<header class="mc-prop__head">' +
      chip(sport, g ? g[side] : p.team, p.team, g && g[side + '_logo'], g && g[side + '_color']) +
      '<div><h3>' + esc(p.player_name) + '</h3><p>' + esc(meta) + '</p></div></header>' +
      '<table class="mc-prop__table mc-prop__table--compare"><thead><tr><th>Prop</th><th>Proj</th>' +
      '<th>Line</th><th>vs Line</th></tr></thead><tbody>' + body + '</tbody></table>' +
      '</article>';
  }

  function propLead(p) {
    var st = p.stats;
    var s = st.points || st.pass_yds || st.passing_yards || st.rush_yds || st.rushing_yards ||
      st.rec_yds || st.receiving_yards || {};
    return Number(s.mean) || 0;
  }

  function weeklyGameCards(sport, players, g) {
    if (sport === 'wnba') {
      return players.slice().sort(function (a, b) {
        if (a.home !== b.home) return a.home ? 1 : -1;
        return (Number((b.markets.player_points || {}).projection) || 0) -
          (Number((a.markets.player_points || {}).projection) || 0);
      }).map(function (p) { return wnbaPropCard(p, g); }).join('');
    }
    return players.slice().sort(function (a, b) {
      if (a.home !== b.home) return a.home ? 1 : -1;
      var pa = PROP_POSITION_ORDER[a.position], pb = PROP_POSITION_ORDER[b.position];
      if (pa !== pb) return (pa == null ? 9 : pa) - (pb == null ? 9 : pb);
      return propLead(b) - propLead(a);
    }).map(function (p) { return weeklyPropCard(sport, p, g); }).join('');
  }

  function propsButton(key, matchup, count) {
    var text = 'View Prop Projections';
    return '<button type="button" class="ca-btn mc-props-button" data-mc-props="' + esc(key) +
      '" aria-haspopup="dialog" aria-controls="mcPropsDialog"' +
      (matchup ? ' aria-label="' + esc(text + ' for ' + matchup + ', ' + count + ' players') + '"' : '') +
      '><span>' + text + '</span>' +
      (count ? '<small>' + count + (count === 1 ? ' player' : ' players') + '</small>' :
        '<span aria-hidden="true">→</span>') + '</button>';
  }

  function propsDialog(sport, covered) {
    var options = covered.map(function (g) {
      var label = matchupLabel(g);
      if (label.length > 27 && g.away && g.home) label = g.away + ' at ' + g.home;
      return '<option value="' + esc(modelGameKey(sport, g)) + '">' + esc(label) + '</option>';
    }).join('');
    return '<dialog class="ca-dialog mc-props-dialog" id="mcPropsDialog" aria-labelledby="mcPropsTitle">' +
      '<header class="mc-props-dialog__head"><h2 id="mcPropsTitle">Player Prop Projections</h2>' +
      '<form method="dialog"><button type="submit" class="ca-btn mc-props-close" ' +
      'aria-label="Close prop projections" autofocus>×</button></form></header>' +
      '<div class="mc-props-dialog__toolbar"><label class="mc-props__pick"><span>Matchup</span>' +
      '<select id="mcPropsGame">' + options + '</select></label>' +
      '<label class="mc-props__pick"><span>Player</span><select id="mcPropsPlayer"><option value="">All players</option></select></label>' +
      '<p class="mc-board__status" id="mcPropsCount" role="status"></p>' +
      '<p class="mc-props__quotes" id="mcPropsQuotes" role="status"></p></div>' +
      '<div class="mc-props-dialog__body" tabindex="0" role="region" aria-label="Projected players">' +
      '<div class="mc-grid mc-props__grid" id="mcPropsGrid"></div></div></dialog>';
  }

  function quoteStatus(payload) {
    if (payload.state === 'closed') return 'Pregame prop markets closed';
    return 'DraftKings via ESPN · Checked ' + quoteTime(payload.checked_at) +
      ' · Lines are thresholds; prices may be unavailable';
  }

  function fetchCurrentProps(game, board, sport, players) {
    var spec = { sport: sport, home: game.home, away: game.away,
      season: board.season, week: board.week, event_id: String((players || [])[0]?.event_id || '') };
    var params = new URLSearchParams({ sport: sport, home: game.home, away: game.away,
      season: String(board.season), week: String(board.week), event_id: String((players || [])[0]?.event_id || '') });
    // Public ESPN endpoints allow CORS. Browser access avoids provider blocks
    // on shared Cloudflare egress; the same source parser serves both paths.
    return import('/dashboard/model_prop_sources_shared.js?v=20261121endedcards1&rev=1')
      .then(function (source) {
        return sport === 'cfb' ? source.loadCollegePropLines(spec) : source.loadNflPropLines(spec);
      }).catch(function () { return fetch('/api/model-center/prop-lines?' + params, {
      headers: { Accept: 'application/json' }, cache: 'no-store', signal: AbortSignal.timeout(20000)
    }).then(function (response) {
      if (!response.ok) throw new Error('Current quotes unavailable');
      return response.json();
    }); }).then(function (payload) {
      if (!['ok', 'closed'].includes(payload.state) || !Array.isArray(payload.lines)) {
        throw new Error('Invalid quote response');
      }
      return payload;
    });
  }

  function wirePropsDialog(host, sport, groups, covered, board) {
    var dialog = $('mcPropsDialog');
    var pick = $('mcPropsGame');
    var playerPick = $('mcPropsPlayer');
    var count = $('mcPropsCount');
    var grid = $('mcPropsGrid');
    var quoteNote = $('mcPropsQuotes');
    var selected;
    var pending = false;
    var lastChecked = 0;

    function renderPlayers(players, game, resetScroll) {
      var index = playerPick.value;
      var showing = index === '' ? players : players.filter(function (_, i) { return String(i) === index; });
      grid.innerHTML = weeklyGameCards(sport, showing, game);
      if (resetScroll) grid.parentElement.scrollTop = 0;
      count.textContent = index === '' ? players.length + (players.length === 1 ? ' player projected' : ' players projected') :
        'Showing 1 of ' + players.length + ' projected players';
    }

    function refreshQuotes(force) {
      if (!['nfl', 'cfb'].includes(sport) || !selected || pending || (!force && Date.now() - lastChecked < 60000)) return;
      var game = selected;
      var key = modelGameKey(sport, game);
      var players = groups.get(key);
      pending = true;
      lastChecked = Date.now();
      players.forEach(function (p) { p.prop_quote_state = 'checking'; });
      quoteNote.textContent = 'Checking current DraftKings prop lines…';
      renderPlayers(players, game);
      fetchCurrentProps(game, board, sport, players).then(function (payload) {
        applyPropLines(players, payload.lines, payload.state === 'closed' ? 'closed' : 'current', true);
        if (selected !== game) return;
        quoteNote.textContent = quoteStatus(payload);
        renderPlayers(players, game);
      }).catch(function () {
        players.forEach(function (p) { p.prop_quote_state = 'error';
          (p.lines || []).forEach(function (line) { line.quote_status = 'snapshot'; }); });
        if (selected !== game) return;
        quoteNote.textContent = 'Current quotes unavailable. Any retained lines are labeled as snapshots.';
        renderPlayers(players, game);
      }).finally(function () {
        pending = false;
        if (selected !== game) refreshQuotes(true);
      });
    }

    function selectGame(key) {
      var game = covered.find(function (g) { return modelGameKey(sport, g) === key; });
      if (!game) return;
      if (game === selected) { refreshQuotes(false); return; }
      selected = game;
      lastChecked = 0;
      var players = groups.get(key);
      pick.value = key;
      var names = players.map(function (player, index) {
        return { key: index, label: player.player_name + (player.team ? ' · ' + player.team : '') };
      }).sort(function (a, b) { return a.label.localeCompare(b.label); });
      playerPick.innerHTML = '<option value="">All players</option>' + names.map(function (player) {
        return '<option value="' + player.key + '">' + esc(player.label) + '</option>';
      }).join('');
      renderPlayers(players, game, true);
      refreshQuotes(true);
    }

    pick.addEventListener('change', function () { selectGame(pick.value); });
    playerPick.addEventListener('change', function () {
      if (selected) renderPlayers(groups.get(modelGameKey(sport, selected)), selected, true);
    });
    host.querySelectorAll('[data-mc-props]').forEach(function (button) {
      button.addEventListener('click', function () {
        selectGame(button.dataset.mcProps || pick.value);
        dialog.showModal();
      });
    });
    var timer = setInterval(function () {
      if (!dialog.isConnected) { clearInterval(timer); return; }
      if (dialog.open && !document.hidden) refreshQuotes(false);
    }, 60000);
    function resumeQuotes() { if (dialog.isConnected && dialog.open && !document.hidden) refreshQuotes(false); }
    global.addEventListener('focus', resumeQuotes);
    document.addEventListener('visibilitychange', resumeQuotes);
  }

  function starterPropsSection(rows) {
    rows = rows.filter(function (p) { return propPlayerAvailable(p) && p.stats; });
    if (!rows.length) return '';
    var cards = rows.map(function (p) {
      var body = MLB_PROPS.filter(function (stat) { return p.stats[stat[0]]; })
        .map(function (stat) { return propRow(stat, p.stats[stat[0]], p.lines); }).join('');
      var meta = [p.team + ' vs ' + p.opponent, p.hand ? p.hand + 'HP' : '',
        p.expected_ip != null ? fixed(p.expected_ip, 1) + ' IP projected' : '',
        p.trust === 'thin' ? 'Thin sample' : ''].filter(Boolean).join(' · ');
      return '<article class="mc-prop">' +
        '<header class="mc-prop__head">' + chip('mlb', p.team) +
        '<div><h3>' + esc(p.player_name) + '</h3><p>' + esc(meta) + '</p></div></header>' +
        '<table class="mc-prop__table mc-prop__table--compare"><thead><tr><th>Prop</th><th>Proj</th>' +
        '<th>Line</th><th>vs Line</th></tr></thead><tbody>' + body + '</tbody></table>' +
        '</article>';
    }).join('');
    return '<section class="mc-props" aria-labelledby="mcPropsTitle">' +
      '<header class="mc-board__head">' +
      '<h2 class="mc-board__title" id="mcPropsTitle">Starter Prop Projections</h2>' +
      '<div class="mc-board__status"><strong>' + rows.length + '</strong><span>starters projected</span></div>' +
      '</header><div class="mc-grid mc-props__grid">' + cards + '</div></section>';
  }

  function boardToolbar(sport, action) {
    return '<div class="mc-toolbar"><nav class="mc-sports" aria-label="Model Center sports">' +
      [['nfl', 'NFL'], ['nba', 'NBA'], ['cfb', 'CFB'], ['cbb', 'CBB']].map(function (pair) {
        return '<a href="?sport=' + pair[0] + '"' +
          (pair[0] === sport ? ' aria-current="page"' : '') + '>' + pair[1] + '</a>';
      }).join('') + '</nav>' + (action || '') + '</div>';
  }

  function cbbSnapshot(board) {
    return '<p class="mc-cbb-method">Model snapshot: ' + esc(board.as_of_date || 'not published') +
      ' · Outcomes through ' + esc(String(board.data_through_utc || '').slice(0, 10)) +
      '. ' + esc(board.method_note || '') + '</p>';
  }

  // Use the rendered order, including kickoff groups and games without scores.
  function wireGamePicker(host) {
    var board = host.querySelector('.mc-board');
    var cards = board.querySelectorAll('.mc-game[aria-label]');
    if (cards.length < 2) return;
    var picker = document.createElement('select');
    picker.className = 'mc-game-picker';
    picker.setAttribute('aria-label', 'Jump to a matchup');
    picker.add(new Option('Find matchup', ''));
    cards.forEach(function (card, index) {
      picker.add(new Option(card.getAttribute('aria-label'), String(index)));
    });
    picker.addEventListener('change', function () {
      if (!picker.value) return;
      var card = cards[Number(picker.value)];
      card.tabIndex = -1;
      card.focus({ preventScroll: true });
      card.scrollIntoView({ block: 'start' });
      picker.value = '';
    });
    var nav = document.createElement('div');
    nav.className = 'mc-slate-nav';
    var toggle = document.createElement('button');
    toggle.type = 'button';
    toggle.textContent = 'Scores only';
    toggle.addEventListener('click', function () {
      var anchor = Array.from(cards).find(function (card) {
        return card.getBoundingClientRect().bottom > nav.getBoundingClientRect().bottom;
      });
      var compact = board.classList.toggle('is-scores-only');
      toggle.textContent = compact ? 'Full details' : 'Scores only';
      if (anchor && window.scrollY > board.offsetTop) anchor.scrollIntoView({ block: 'start' });
    });
    nav.append(picker, toggle);
    board.querySelector('.mc-board__head').after(nav);
  }

  function renderBoard(sport, payload) {
    var host = $('mcBoard');
    if (!host) return;
    var board = payload && payload.board;
    if (!board) {
      paintGate(sport, 'Board unavailable', 'This sport’s model feed returned no published board.');
      return;
    }
    var mapped = global.ChaseBoard && ChaseBoard.normalize
      ? ChaseBoard.normalize(sport, board)
      : board;
    var games = mapped.games || [];
    var rows = mapped.player_projections || [];
    applyPropLines(rows, board.player_prop_comparisons || [], null, false);
    var groups = propsByGame(sport, rows);
    var covered = games.filter(function (g) { return groups.has(modelGameKey(sport, g)); });
    var want = qs().get('game');
    var snapshot = sport === 'cbb' ? cbbSnapshot(board) : '';
    var pending = sport === 'cfb' ? (board.pending_games || []) : [];
    var pendingSection = pending.length ? '<section class="mc-panel"><h2 class="mc-panel__title">' +
      'Playoff rounds awaiting teams</h2><div class="mc-grid">' + pending.map(function (g) {
        return '<article class="mc-game"><h3 class="mc-slot__title">' + esc(g.event_name) +
          '</h3><p>' + esc(g.away) + ' vs ' + esc(g.home) + '</p><p>' +
          esc(new Date(g.kickoff).toLocaleString('en-US', { timeZone: 'America/New_York',
            month: 'short', day: 'numeric', year: 'numeric', hour: 'numeric', minute: '2-digit' })) +
          ' ET</p><p class="mc-game__props-status">Prediction pending until both teams are assigned.</p></article>';
      }).join('') + '</div></section>' : '';

    if (want) {
      var one = games.find(function (g) {
        return String(g.id || g.game_id || '') === want;
      });
      if (!one) {
        paintGate(sport, 'Game not on this board',
          'The requested game is not in the currently published Model Center rows.');
        return;
      }
      var players = groups.get(modelGameKey(sport, one));
      var gameProps = players
        ? '<section class="mc-panel" aria-labelledby="mcPropsTitle">' +
          '<h2 class="mc-panel__title" id="mcPropsTitle" tabindex="-1">Player Prop Projections</h2>' +
          '<div class="mc-grid mc-props__grid">' + weeklyGameCards(sport, players, one) + '</div></section>'
        : '';
      var jump = players ? '<a class="ca-btn mc-props-button" href="#mcPropsTitle">' +
        '<span>View Prop Projections</span><span aria-hidden="true">↓</span></a>' : '';
      host.innerHTML = boardToolbar(sport, jump) + snapshot +
        '<div class="mc-board">' + detailView(sport, one) + gameProps + '</div>';
      if (players && location.hash === '#mcPropsTitle') $('mcPropsTitle').scrollIntoView();
      if (['nfl', 'cfb'].includes(sport) && players) {
        var panel = host.querySelector('.mc-props__grid');
        var note = document.createElement('p');
        note.className = 'mc-props__quotes';
        note.setAttribute('role', 'status');
        panel.parentElement.insertBefore(note, panel);
        var detailPending = false;
        function updateDetailQuotes() {
          if (detailPending || !panel.isConnected || document.hidden) return;
          detailPending = true;
          note.textContent = 'Checking current DraftKings prop lines…';
          fetchCurrentProps(one, board, sport, players).then(function (payload) {
            applyPropLines(players, payload.lines, payload.state === 'closed' ? 'closed' : 'current', true);
            note.textContent = quoteStatus(payload);
          }).catch(function () {
            players.forEach(function (p) { p.prop_quote_state = 'error';
              (p.lines || []).forEach(function (line) { line.quote_status = 'snapshot'; }); });
            note.textContent = 'Current quotes unavailable. Any retained lines are labeled as snapshots.';
          }).finally(function () {
            if (panel.isConnected) panel.innerHTML = weeklyGameCards(sport, players, one);
            detailPending = false;
          });
        }
        updateDetailQuotes();
        var detailTimer = setInterval(function () {
          if (!panel.isConnected) { clearInterval(detailTimer); return; }
          updateDetailQuotes();
        }, 60000);
        global.addEventListener('focus', updateDetailQuotes);
        document.addEventListener('visibilitychange', updateDetailQuotes);
      }
      return;
    }

    var action = covered.length ? propsButton('')
      : '<p class="mc-toolbar__status">' +
        (sport === 'cbb' ? 'CBB publishes score projections only' : 'No player props published') + '</p>';
    var controls = boardToolbar(sport, action) + snapshot;
    if (!games.length) {
      host.innerHTML = controls + '<div class="mc-panel mc-empty"><h2>No games on this slate</h2>' +
        '<p>The published model board has no games for this selection.</p></div>' + pendingSection;
      return;
    }
    var weekly = sport === 'nfl' || sport === 'cfb';
    var title = weekly ? 'This Week’s Slate' : "Today's Slate";
    if (sport === 'cfb' && Number(board.week) >= 17) title = 'Bowls & Playoff';
    if (sport === 'cbb' && board.slate_day &&
        board.slate_day !== new Date().toLocaleDateString('en-CA', { timeZone: 'America/New_York' })) {
      title = new Date(board.slate_day + 'T12:00:00Z').toLocaleDateString('en-US',
        { weekday: 'long', month: 'long', day: 'numeric', timeZone: 'UTC' });
    }
    var body = weekly ? groupedGrid(sport, games, groups)
      : '<div class="mc-grid' + (sport === 'cbb' ? ' mc-grid--cbb' : '') + '">' + games.map(function (g) {
          return gameCard(sport, g, groups);
        }).join('') + '</div>';
    var projected = games.filter(function (g) {
      return num(g.away_projected) != null && num(g.home_projected) != null;
    }).length;
    host.innerHTML = controls + '<div class="mc-board"><header class="mc-board__head">' +
      '<h2 class="mc-board__title">' + esc(title) + '</h2>' +
      '<div class="mc-board__status"><strong>' + projected + '/' + games.length + '</strong>' +
      '<span>scores published</span></div></header>' +
      body + pendingSection + (sport === 'mlb' ? starterPropsSection(rows) : '') + '</div>' +
      (covered.length ? propsDialog(sport, covered) : '');
    if (host.querySelector) wireGamePicker(host);
    if (covered.length) wirePropsDialog(host, sport, groups, covered, board);
  }

  function loadBoard(sport) {
    return fetch('/api/model-center/board?sport=' + encodeURIComponent(sport), {
      headers: { Accept: 'application/json' },
      cache: 'no-store'
    }).then(function (r) {
      if (r.status === 503 || r.status === 404) {
        paintGate(sport, 'Board unavailable', 'This sport’s model feed is not attached to the current environment.');
        return;
      }
      if (!r.ok) {
        paintGate(sport, 'Unavailable', 'Model Center could not load this sport’s published board.');
        return;
      }
      return r.json().then(function (payload) {
        if (sport === 'cbb' && payload.board) {
          var day = qs().get('date') || new Date().toLocaleDateString('en-CA', { timeZone: 'America/New_York' });
          if (!qs().get('game')) {
            var published = payload.board.games || [];
            // With no date asked for and nothing today (the Christmas break, an
            // off day), open on the next published day with games.
            if (!qs().get('date') && !published.some(function (g) { return g.slate_date === day; })) {
              day = published.map(function (g) { return g.slate_date; })
                .filter(function (d) { return d > day; }).sort()[0] || day;
            }
            payload.board.games = published.filter(function (g) { return g.slate_date === day; });
            payload.board.slate_day = day;
          }
          if (global.ChaseNav && ChaseNav.applyDataStatus) ChaseNav.applyDataStatus({sport:'cbb',publishedAt:payload.board.generated_at_utc,dataCutoff:payload.board.data_through_utc,source:'Chase CBB score model'});
        }
        renderBoard(sport, payload);
      });
    }).catch(function () {
      paintGate(sport, 'Unavailable', 'Model Center could not reach the board service.');
    });
  }

  function boot() {
    var sport = (qs().get('sport') || 'nfl').toLowerCase();
    if (['nfl', 'nba', 'cfb', 'cbb'].indexOf(sport) < 0) sport = 'nfl';
    if (sport === 'cbb') {
      var lede = document.querySelector('.ca-public-page__lede');
      if (lede) lede.textContent = 'Model projections set against DraftKings lines, with matchup analysis.';
    }
    var game = qs().get('game');
    setContext(game
      ? ('Requested ' + sport.toUpperCase() + ' game ' + game + '.')
      : ('Loading the latest published ' + sport.toUpperCase() + ' board.'));
    paintGate(sport, 'Loading board', 'Fetching the latest published projections.');
    loadBoard(sport);
  }

  global.ChaseModelCenter = { renderBoard: renderBoard };

  // The fixture harness under dashboard/mockups/ sets this so it can drive
  // renderBoard directly without starting a network request.
  if (global.CHASE_MC_NO_BOOT) return;
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})(window);
