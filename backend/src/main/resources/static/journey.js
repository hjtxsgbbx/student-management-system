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

  // Desktop tracks pointer and focus. The mobile boat follows the active
  // destination only. Neither moves the links' hit areas.
  const fine = matchMedia('(hover:hover) and (pointer:fine)');
  const bottomBar = matchMedia('(max-width:790px)');
  let previousRail = null, railFrame = null;
  const railSelector = '.scholar-head .rail';

  // Keep one decorative layer per login. A loading shell and the finished
  // page can mount the same rail twice during a single crossing.
  const rivers = new WeakMap();
  function makeRiver() {
    const water = document.createElement('div');
    water.className = 'rail-water';
    water.setAttribute('aria-hidden','true');
    water.innerHTML = `
      <svg class="rail-ripples" viewBox="0 0 390 20" preserveAspectRatio="none" fill="none" stroke="currentColor" stroke-linecap="round">
        <path d="M1 5h28m4 0h7m12 5h41m-24 4h25m8 0h11m-7-9h31m42 2h17m5 0h39m-13 5h32m6-7h23m21 3h37m5 0h39M2 13h23m-8 4h23m264-2h24m31 0h16"/>
        <path opacity=".55" d="M0 8h18m22 5h12m29 4h71m-18-5h57m-20 4h27m15 2h51m-14-3h44m-7-5h16m30 2h30m13-2h17"/>
      </svg>
      <svg class="rail-boat" viewBox="0 0 68 31">
        <g class="rail-rig">
          <path fill="currentColor" d="M14 19c9 1.8 29 1.8 40-1.1l-6.8 5.5H21Z"/>
          <path stroke="currentColor" stroke-width="1.3" d="M35 1v20"/>
          <g class="rail-sail" fill="var(--accent)">
            <path d="M33 2Q26 10 22 18h11ZM35 1 27 .8l8 2.5Z"/>
            <path opacity=".82" d="M37 5q8 8 8 13l-8-2Z"/>
            <path stroke="var(--paper)" stroke-width=".8" opacity=".8" d="M28 9.5h5m-8 4h8m4-2 5 1"/>
          </g>
        </g>
        <path class="rail-wake" fill="none" stroke="currentColor" stroke-linecap="round"
          d="M4 24h15m30 0h14m-48 2.5h38m-27 2.5h14M9 21h4m42 5h4"/>
      </svg>`;
    return water;
  }

  // The office rail gives its longer label a wider touch area on narrow phones.
  function berthFor(rail, link) {
    const bar = rail.getBoundingClientRect();
    const box = link.getBoundingClientRect();
    return ((box.left + box.width / 2 - bar.left) / bar.width * 100).toFixed(4) + '%';
  }

  function moor(rail) {
    const links = [...rail.querySelectorAll(':scope > :is(a,button)')];
    const index = links.findIndex(link => link.matches('[aria-current=page]'));
    const existing = rivers.get(Store.me);
    if (!bottomBar.matches || links.length < 2 || index < 0) {
      existing?.remove();
      rivers.delete(Store.me);
      return;
    }
    const water = existing || makeRiver();
    if (!existing) rivers.set(Store.me, water);
    rail.append(water);
    const boat = water.querySelector('.rail-boat');
    const berth = berthFor(rail, links[index]);
    if (Math.abs(parseFloat(boat.style.left) - parseFloat(berth)) < .001) return;

    // Read the live position before cancelling, so a quick reversal never
    // jumps to the previous destination. Only accepted routes call bindRail.
    const effects = boat.getAnimations?.({subtree:true}) || [];
    if (!existing || !allowed()) {
      for (const effect of effects) effect.cancel();
      boat.style.left = berth;
      return;
    }
    const from = boat.getBoundingClientRect().left;
    const rig = boat.querySelector('.rail-rig');
    const sail = boat.querySelector('.rail-sail');
    const wake = boat.querySelector('.rail-wake');
    const tilt = getComputedStyle(rig).transform;
    const ripple = {opacity:getComputedStyle(wake).opacity, transform:getComputedStyle(wake).transform};
    const facing = effects.some(effect => effect.effect.target === sail) ? getComputedStyle(sail).transform :
      sail.style.transform || 'scaleX(1)';
    for (const effect of effects) effect.cancel();
    boat.style.left = berth;
    const delta = from - boat.getBoundingClientRect().left;
    if (Math.abs(delta) < 1) return;
    const direction = delta > 0 ? -1 : 1;
    const duration = Math.min(410, 270 + Math.abs(delta) * .65);
    sail.style.transform = 'scaleX(' + direction + ')';
    boat.animate([{transform:'translateX('+delta+'px)'},{transform:'none'}],
      {id:'rail-crossing', duration, easing:'cubic-bezier(.24,.62,.23,1)'});
    if (facing !== sail.style.transform) {
      sail.animate([{transform:facing},{transform:sail.style.transform}], {duration:145, easing:'ease-out'});
    }
    wake.animate([
      ripple,
      {opacity:.85,transform:'translateX('+(-direction*5)+'px) scaleX(1.3)',offset:.32},
      {opacity:.52,transform:'none'}
    ], {duration:duration+120, easing:'ease-out'});
    const landing = duration / (duration+180);
    rig.animate([
      {transform:tilt,easing:'ease-out'}, {transform:'rotate('+(-direction*5)+'deg)',offset:.18},
      {transform:'none',offset:landing,easing:'ease-out'},
      {transform:'translateY(-1.4px)',offset:(1+landing)/2,easing:'ease-in-out'}, {transform:'none'}
    ], {duration:duration+180});
  }

  bottomBar.addEventListener('change', () => {
    const rail = document.querySelector(railSelector);
    if (rail) moor(rail);
  });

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
  function resetRail(event) {
    cancelMove();
    previousRail = null;
    const water = rivers.get(Store.me);
    for (const effect of water?.getAnimations?.({subtree:true}) || []) effect.cancel();
    const rail = document.querySelector(railSelector);
    releaseRail(rail);
    if (event?.type === 'resize' && water?.isConnected && bottomBar.matches) {
      const link = rail?.querySelector('[aria-current=page]');
      if (link) water.querySelector('.rail-boat').style.left = berthFor(rail, link);
    }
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
    if (!rail || bottomBar.matches || !allowed()) return;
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
    moor(rail);
    const links = [...rail.querySelectorAll(':scope > :is(button,a)')];
    const current = rail.querySelector('[aria-current=page]');
    const previous = previousRail;
    let pointer = null;

    function track(mode, target, x) {
      if (!rail.isConnected || bottomBar.matches || !allowed()) return;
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
    if (!main || !Ink.canSnapshot() || html.classList.contains('blending-light')) {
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
    // A document snapshot can own the first hit-test frame even with
    // pointer-events:none on the old image. Keep mobile controls and the
    // enrollment desk live, using their existing entry and rail animations.
    if (!fullPage || bottomBar.matches || key === 'enroll') return render();
    return leave(shell?.querySelector('#main-content'),render);
  }

  function local(key, paint) {
    clear();
    return run(routeHash(), paint, Enterprise.scope(), key);
  }

  return {run, local, bindShell};
})();
