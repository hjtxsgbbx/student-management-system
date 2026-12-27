/* Navigation and page motion. Loading data never waits for an animation. */
const PageMotion = (() => {
  'use strict';
  const html = document.documentElement;
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const allowed = () => html.dataset.motion === 'auto' && !reduced.matches &&
    !document.hidden && !html.classList.contains('changing-light') &&
    typeof Element.prototype.animate === 'function';

  const players = new Set();
  let revision = 0, outgoing = null, entrance = null;
  function clear() {
    revision++;
    entrance = null;
    outgoing?.skipTransition();
    outgoing = null;
    html.classList.remove('leaving-page');
    for (const player of players) player.cancel();
    players.clear();
  }
  for (const event of ['pointerdown','keydown','wheel','touchmove','resize','pagehide','visibilitychange','folio:motion','folio:route-start']) {
    window.addEventListener(event, clear, {capture:true, passive:true});
  }
  reduced.addEventListener?.('change', clear);

  // Move the labels and the underline, leaving each link's hit area fixed.
  // Carry only a position across route changes, never the previous user's DOM.
  const fine = matchMedia('(hover:hover) and (pointer:fine)');
  let previousRail = null, railFrame = null;
  const railSelector = '.scholar-head .rail';
  function cancelMove() {
    if (railFrame !== null) cancelAnimationFrame(railFrame);
    railFrame = null;
  }
  function releaseRail(rail) {
    if (!rail) return;
    delete rail.dataset.tracking;
    delete rail.dataset.crossing;
    for (const name of ['--line-x','--line-size','--line-start']) rail.style.removeProperty(name);
    for (const child of rail.children) {
      child.style.removeProperty('--near');
      child.style.removeProperty('--push');
    }
  }
  function resetRail() {
    cancelMove();
    previousRail = null;
    releaseRail(document.querySelector(railSelector));
  }
  window.addEventListener('blur', resetRail);
  for (const event of ['folio:motion','visibilitychange','resize','pagehide']) {
    window.addEventListener(event, resetRail, {capture:true, passive:true});
  }
  fine.addEventListener?.('change', resetRail);
  reduced.addEventListener?.('change', resetRail);
  document.addEventListener('folio:route-start', () => {
    cancelMove();
    const rail = document.querySelector(railSelector);
    previousRail = null;
    if (!rail || !allowed()) return;
    const active = rail.querySelector('[aria-current=page]');
    if (!active) return;
    const box = active.getBoundingClientRect();
    previousRail = {role:rail.getAttribute('aria-label'), center:box.left + box.width/2,
      followed:rail.dataset.tracking === 'hover', time:performance.now()};
  });

  function bindRail(shell) {
    const rail = shell.querySelector(railSelector);
    if (!rail || rail.dataset.boundMotion) return;
    rail.dataset.boundMotion = 'true';
    const links = [...rail.querySelectorAll(':scope > :is(button,a)')];
    const current = rail.querySelector('[aria-current=page]');
    const previous = previousRail;
    let pointer = null;

    function track(mode, target, x) {
      if (!rail.isConnected || !allowed()) return;
      const bounds = rail.getBoundingClientRect();
      const boxes = links.map(link => link.getBoundingClientRect());
      const proximity = mode === 'hover';
      const centers = boxes.map(r => r.left + r.width/2);
      const index = proximity ? centers.reduce((best, c, i) =>
        Math.abs(c-x) < Math.abs(centers[best]-x) ? i : best, 0) : links.indexOf(target);
      if (index < 0 || !boxes[index].width) return releaseRail(rail);
      const width = boxes[index].width;
      const center = centers[index] - bounds.left;
      if (mode === 'route') {
        // The new label may be wider than the old one at the rail's edge.
        const start = Math.max(bounds.left+width/2, Math.min(previous.center,bounds.right-width/2));
        const delta = start - centers[index];
        if (Math.abs(delta) < 2 || Math.abs(delta) > bounds.width) return;
        rail.style.setProperty('--line-start', delta+'px');
        rail.dataset.crossing = 'true';
      } else delete rail.dataset.crossing;
      rail.style.setProperty('--line-x', (center-width/2)+'px');
      rail.style.setProperty('--line-size', width+'px');
      rail.dataset.tracking = mode;
      links.forEach((link,i) => {
        const dx = centers[i]-x;
        const near = proximity ? Math.exp(-Math.pow(dx / Math.max(46,width*.94),2)) : 0;
        link.style.setProperty('--near', near.toFixed(3));
        link.style.setProperty('--push', (near*dx*.19).toFixed(2)+'px');
      });
    }
    function settle() {
      cancelMove();
      if (rail.dataset.tracking) track('rest',current,0);
    }
    if (previous && !previous.followed && previous.role === rail.getAttribute('aria-label') &&
        performance.now()-previous.time < 450 && current) track('route',current,0);
    rail.addEventListener('pointerenter', event => {
      // Start the first glide at the selected link, even on a direct entry.
      if (event.pointerType !== 'touch' && fine.matches && current && !rail.dataset.tracking) {
        track('rest',current,0);
      }
    }, {passive:true});
    rail.addEventListener('pointermove', event => {
      if (event.pointerType === 'touch' || !fine.matches || !allowed()) return;
      pointer = event.clientX;
      if (railFrame === null) railFrame = requestAnimationFrame(() => {
        railFrame = null;
        track('hover', null, pointer);
      });
    }, {passive:true});
    rail.addEventListener('pointerleave', settle);
    rail.addEventListener('pointercancel', settle);
    rail.addEventListener('focusin', event => {
      if (event.target.matches(':focus-visible')) {
        cancelMove();
        track('focus', event.target, 0);
      }
    });
    rail.addEventListener('focusout', event => {
      if (!rail.contains(event.relatedTarget)) settle();
    });
  }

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

  // Capture just the departing content area. The header, dialogs and incoming
  // controls stay live. Never return a network promise to the transition API.
  function leave(main, mount) {
    if (!main || !document.startViewTransition || html.classList.contains('blending-light')) {
      return mount();
    }
    html.classList.add('leaving-page');
    main.style.viewTransitionName = 'folio-outgoing';
    let rendering;
    const transition = document.startViewTransition(() => {
      main.style.removeProperty('view-transition-name');
      rendering = mount();
    });
    outgoing = transition;
    // Skipping a transition rejects ready, but still runs its update callback.
    transition.ready.catch(() => {});
    const done = () => {
      if (outgoing !== transition) return;
      outgoing = null;
      html.classList.remove('leaving-page');
    };
    transition.finished.then(done,done);
    return transition.updateCallbackDone.then(() => rendering);
  }

  function play(el,frames,options) {
    const player = el.animate(frames,options);
    players.add(player);
    player.onfinish = player.oncancel = () => {
      players.delete(player);
      if (entrance?.player === player) entrance = null;
    };
    return player;
  }

  function bindShell(shell) {
    bindRail(shell);
    if (!entrance || shell.dataset.route !== entrance.hash || !allowed()) return;
    const main = shell.querySelector('#main-content');
    if (!main) return;
    // Some routes replace the entire skeleton with a second shell. Transfer
    // the running effect so the real content continues from the same frame.
    if (entrance.player) {
      entrance.player.effect.target = main;
      return;
    }
    const {lift, delay} = entrance;
    entrance.player = play(main, [
      {opacity:0, translate:lift ? '0 10px' : 'none'},
      {opacity:1, translate:'none'}
    ], {id:'folio-enter', duration:345, delay, fill:'backwards', easing:'cubic-bezier(.2,.78,.24,1)'});
    // Give form pages the same sense of arrival without moving their fields.
    const title = !lift && main.querySelector('.page-intro h1');
    if (title) play(title,[{translate:'0 7px'},{translate:'none'}],{
      id:'folio-title', duration:320, delay, fill:'backwards', easing:'cubic-bezier(.2,.78,.24,1)'
    });
  }

  // Restrict the secondary accents to a few visible items.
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
    alerts: '.edu-table-wrap tbody tr, .edu[data-area=alerts] .edu-card > h2',
    notices: '.edu-notice, #notice-empty',
    timetable: '.date-slip',
    exams: '.edu-table-wrap tbody tr',
    enroll: '.sc-head, .ink-gauge',
    attendance: '.sc-summary > *, [data-roster] tbody tr',
    weights: '.rs-panel > h2, .rs-sheet',
    reviews: '.rs-panel > .edu-toolbar, .rs-record',
    attempts: '.rs-record, .rs-panel tbody tr',
    transcript: '.rs-metrics > *, .rs-requirements',
    requests: '.edu[data-area="requests"] .edu-card',
    growth: '#growth .growth-title, #growth article',
    lesson: '#lessons .ls-switcher, #lessons .ls-columns > *, #lessons > .ls-fields'
  };

  function arrive(key) {
    const visible = [];
    for (const el of app.querySelectorAll(scenes[key])) {
      const rect = el.getBoundingClientRect();
      if (visible.length === 6) break;
      if (rect.top >= innerHeight && visible.length) break;
      if (rect.width && rect.height && rect.top < innerHeight && rect.bottom > 0) visible.push(el);
    }
    // Finish measuring before creating animations, to avoid interleaving
    // layout reads and writes for every table row.
    visible.forEach((el, i) => {
      // Give illustrations and reading surfaces more travel. Grade entry,
      // attendance and approval controls are immediately usable in place.
      const expressive = el.matches('.day-copy,.feedback-sheet,.grade-ticket,.date-slip,.overview-stats > div,.metric,.rs-metrics > *,#growth article');
      const frames = expressive ? [{opacity:.74,translate:'0 4px'},{opacity:1,translate:'0 0'}]
        : [{opacity:.83},{opacity:1}];
      play(el,frames, {
        id:'shan-'+key, duration:expressive?260:190, delay:i*(expressive?17:10), fill:'backwards', easing:'cubic-bezier(.21,.78,.24,1)'
      });
    });
  }

  async function run(hash, paint, scope, localKey) {
    const shell = app.querySelector('.shell');
    const before = shell?.dataset.route;
    const key = localKey || page(hash);
    const ticket = revision;
    const newSection = key === 'requests' && before !== hash &&
      new URLSearchParams(before?.split('?')[1]).get('view') !== new URLSearchParams(hash.split('?')[1]).get('view');
    const change = before ? page(before) !== key || before.split('?')[0] !== hash.split('?')[0] : !!Store.me;
    if (!allowed() || !Store.token || !Object.hasOwn(scenes,key) || !(change || newSection || localKey)) {
      return paint();
    }
    const fullPage = change && !localKey;
    const render = async () => {
      if (!scope.current()) return;
      if (fullPage && ticket === revision && allowed()) {
        const lift = ['dashboard','today','courses','home','overview','detail','growth','report','notices','transcript'].includes(key);
        entrance = {hash, lift, delay:outgoing ? 26 : 0};
      }
      await paint();
      if (ticket === revision && scope.current() && allowed()) arrive(key);
    };
    if (!fullPage) return render();
    return leave(shell?.querySelector('#main-content'),render);
  }

  function local(key, paint) {
    clear();
    return run(location.hash, paint, Enterprise.scope(), key);
  }

  return {run, local, bindShell};
})();
