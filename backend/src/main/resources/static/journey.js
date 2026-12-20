/* Mount the destination immediately. Keep hit targets at their final
   coordinates, even if another click interrupts the entrance. */
const PageMotion = (() => {
  'use strict';
  const html = document.documentElement;
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const allowed = () => html.dataset.motion === 'auto' && !reduced.matches &&
    !document.hidden && !html.classList.contains('changing-light') &&
    typeof Element.prototype.animate === 'function';

  const players = new Set();
  let revision = 0;
  function clear() {
    revision++;
    for (const player of players) player.cancel();
    players.clear();
  }
  for (const event of ['pointerdown','keydown','wheel','resize','pagehide','visibilitychange','folio:motion','folio:route-start']) {
    window.addEventListener(event, clear, {capture:true, passive:true});
  }
  reduced.addEventListener?.('change', clear);

  function page(hash) {
    const [path, query] = hash.split('?');
    if (path.startsWith('#/lessons/')) return 'lesson';
    if (path.startsWith('#/student/courses/')) return 'detail';
    if (path.startsWith('#/teacher/courses/')) {
      const view = new URLSearchParams(query).get('view');
      return view === 'overview' || view === 'members' ? view : 'scores';
    }
    return path.split('/').pop();
  }

  // Keep the motion on a small number of visible objects. A full-page
  // snapshot would defer both the first fetch and the first usable paint.
  const scenes = {
    dashboard: '#board-stats .metric, .board-queue li',
    today: '.day-copy, .daybook .after > section',
    courses: '.reading-desk .volume-cover, .course-card, .course-list tbody tr',
    overview: '.overview-stats > div, .overview-columns > section',
    scores: '.sheet-tools, .score-table tbody tr',
    members: '.member-table tbody tr',
    classes: '.class-details, .directory-table tbody tr',
    roster: '.class-details, .directory-table tbody tr',
    audit: '.audit-ledger-head, .audit-event',
    security: '.security-page .enterprise-panel',
    grades: '.results-list tbody tr',
    detail: '.grade-ticket, .feedback-sheet',
    report: '.transcript header',
    home: '.svc-group, .edu-metrics > a, .edu-picks .edu-jump',
    staff: '.edu-form label',
    terms: '.edu-card > h2',
    handoff: '.edu-form label',
    directory: '#student-rows tbody tr, .edu-form',
    alerts: '.edu-table-wrap tbody tr',
    notices: '.edu-notice',
    timetable: '.date-slip',
    exams: '.edu-table-wrap tbody tr',
    enroll: '.sc-head, .ink-gauge',
    attendance: '.sc-summary > *, [data-roster] tbody tr',
    weights: '.rs-panel > h2, .rs-sheet',
    reviews: '.rs-panel > .edu-toolbar, .rs-record',
    attempts: '.rs-record, .rs-panel tbody tr',
    transcript: '.rs-metrics > *, .rs-requirements',
    requests: '.edu[data-area="requests"] .edu-card',
    growth: '#growth article',
    lesson: '#lessons .ls-switcher, #lessons .ls-columns > *',
    recover: '.auth-inner form',
    register: '.auth-inner form',
    login: '.auth-inner form'
  };

  function arrive(key) {
    const visible = [];
    for (const el of app.querySelectorAll(scenes[key])) {
      const rect = el.getBoundingClientRect();
      if (rect.top >= innerHeight || visible.length === 6) break;
      if (rect.width && rect.height && rect.bottom > 0) visible.push(el);
    }
    // Finish measuring before creating animations, to avoid interleaving
    // layout reads and writes for every table row.
    visible.forEach((el, i) => {
      const player = el.animate([{opacity:el.matches('.date-slip') ? .62 : .78}, {opacity:1}], {
        id:'shan-'+key, duration:135, delay:i*8, fill:'backwards', easing:'ease-out'
      });
      players.add(player);
      player.onfinish = player.oncancel = () => players.delete(player);
    });
  }

  async function run(hash, paint, scope, localKey) {
    const before = app.querySelector('.shell')?.dataset.route;
    const key = localKey || page(hash);
    const ticket = revision;
    const animate = allowed() && Object.hasOwn(scenes,key) &&
      (localKey || (before && Store.token && (page(before) !== key ||
        before.split('?')[0] !== hash.split('?')[0])));
    await paint();
    if (animate && ticket === revision && scope.current() && allowed()) arrive(key);
  }

  function local(key, paint) {
    clear();
    return run(location.hash, paint, Enterprise.scope(), key);
  }

  return {run, local};
})();
