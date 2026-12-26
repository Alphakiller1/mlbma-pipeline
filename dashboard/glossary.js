/* Glossary: search and sport filter over the static terms in glossary.html. */
(function () {
  'use strict';
  var input = document.getElementById('glossarySearch');
  var count = document.getElementById('glossaryCount');
  var empty = document.getElementById('glossaryEmpty');
  var terms = Array.from(document.querySelectorAll('.gloss-metric-card'));
  var sections = Array.from(document.querySelectorAll('.ca-gloss-section'));
  var chips = Array.from(document.querySelectorAll('[data-gloss-sport]'));
  var sport = 'all';

  function apply() {
    var query = input.value.trim().toLowerCase();
    var shown = 0;
    terms.forEach(function (term) {
      var match = (sport === 'all' || term.dataset.sports.split(' ').indexOf(sport) >= 0) &&
        term.textContent.toLowerCase().indexOf(query) >= 0;
      term.hidden = !match;
      if (match) shown++;
    });
    sections.forEach(function (section) {
      var none = !section.querySelector('.gloss-metric-card:not([hidden])');
      var link = document.querySelector('.ca-gloss-toc a[href="#' + section.getAttribute('aria-labelledby') + '"]');
      section.hidden = none;
      if (link) link.hidden = none;
    });
    count.textContent = shown + (shown === 1 ? ' term' : ' terms');
    empty.hidden = shown > 0;
  }

  function pick(next) {
    sport = next;
    chips.forEach(function (chip) {
      var on = chip.dataset.glossSport === sport;
      chip.classList.toggle('is-on', on);
      chip.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
    apply();
  }

  chips.forEach(function (chip) {
    chip.addEventListener('click', function () { pick(chip.dataset.glossSport); });
  });
  input.addEventListener('input', apply);
  // A link to a term the filters are hiding shows everything first.
  window.addEventListener('hashchange', function () {
    var target = document.getElementById(location.hash.slice(1));
    if (!target || !target.closest('[hidden]')) return;
    input.value = '';
    pick('all');
    target.scrollIntoView();
  });
  if (input.value) apply();
})();
