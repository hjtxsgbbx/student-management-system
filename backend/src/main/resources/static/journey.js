/* Route changes keep the old sheet of paper over the live destination.
   The course cover has its own measured path in Volumes and takes priority. */
const PageMotion = (() => {
  'use strict';
  const html = document.documentElement;
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const allowed = () => html.dataset.motion === 'auto' && !reduced.matches &&
    !document.hidden && !html.classList.contains('changing-light') &&
    typeof Element.prototype.animate === 'function';

  const players = new Set();
  let turn, revision = 0;
  function resetPaper() {
    html.classList.remove('turning-page');
    delete html.dataset.unfold;
  }
  function clear() {
    revision++;
    turn?.skipTransition();
    turn = null;
    resetPaper();
    for (const player of players) player.cancel();
    players.clear();
  }
  for (const event of ['pointerdown','keydown','wheel','resize','pagehide','visibilitychange','folio:motion','folio:route-start']) {
    window.addEventListener(event, clear, {capture:true, passive:true});
  }
  reduced.addEventListener?.('change', clear);

  function page(hash) {
    const [path, query] = hash.split('?');
    if (path.startsWith('#/student/courses/')) return 'detail';
    if (path.startsWith('#/teacher/courses/')) {
      const view = new URLSearchParams(query).get('view');
      return view === 'overview' || view === 'members' ? view : 'scores';
    }
    return path.split('/').pop();
  }

  // The browser captures only the old scrollport. The rail, toolbar and new
  // page stay live. A slow request must never hold the browser's paint lock.
  function overlap(outgoing, key, mount) {
    // Reveal the new page along the reading direction of its content.
    if (['courses','grades','overview','home','exams','security'].includes(key)) {
      html.dataset.unfold = 'open';
    } else if (['classes','roster','members','scores','timetable','attendance','audit','staff','alerts'].includes(key)) {
      html.dataset.unfold = 'down';
    } else if (['report','transcript','notices','detail'].includes(key)) {
      html.dataset.unfold = 'lift';
    }
    html.classList.add('turning-page');
    const transition = turn = document.startViewTransition(async () => {
      outgoing.classList.remove('leaving-sheet');
      const work = mount();
      let timer;
      try {
        await Promise.race([work, new Promise(resolve => { timer = setTimeout(resolve, 170); })]);
      } finally {
        clearTimeout(timer);
      }
    });
    transition.ready.catch(() => {}); // Skipping a transition rejects ready.
    const restore = () => {
      outgoing.classList.remove('leaving-sheet');
      if (turn !== transition) return;
      resetPaper();
      turn = null;
    };
    transition.finished.then(restore, restore);
    return transition;
  }

  const rise = {translate:'0 17px', opacity:0};
  const unfold = {clipPath:'inset(0 100% 0 0)', opacity:.5};
  const roll = {clipPath:'inset(0 0 94% 0)', opacity:.55};
  const stamp = [{scale:'1.32',rotate:'-9deg',opacity:0},{scale:'.92',opacity:1,offset:.72},{}];
  const hinge = {rotate:'x -20deg',translate:'0 -9px',opacity:0};
  const spread = {clipPath:'inset(0 47% round 12px)',opacity:.45};
  const shelf = i => ({translate:'0 24px',rotate:(i%3-1)*3+'deg',scale:'.965',opacity:.05});
  const pair = i => ({
    translate:innerWidth < 700 ? (i%2 ? '0 12px' : '0 -12px') : (i%2 ? '10px 0' : '-10px 0'),
    opacity:.08
  });
  const entry = {translate:'-16px 0',opacity:0};
  const sheet = {translate:'0 26px',scale:'.985',opacity:.15};
  const row = '.edu-table-wrap tbody tr';
  const empty = ', .edu-empty';

  // Each cue belongs to an actual object on the page. Only the first visible
  // items participate, independent of the number of courses, students or rows.
  const scenes = {
    dashboard(add) {
      add('#board-stats .metric', rise, 46);
      add('.board-queue li, .board-queue > a', entry, 36);
      add('.band-table .bar-fill', unfold, 22, 490);
    },
    today(add) {
      add('.day-copy', rise, 0, 300);
      add('.daybook .after > section', rise, 36, 300);
    },
    courses(add) {
      add('.reading-desk .volume-cover', shelf, 0, 380);
      add('.reading-desk tbody tr', entry, 24, 300);
      add('.catalog-summary .stat-card', hinge, 32);
      add('.course-card', shelf, 38, 440);
      add('.course-list tbody tr', entry);
    },
    overview(add) {
      add('.bound-heading', spread, 0, 420);
      add('.overview-stats > div, .overview-columns > section', pair, 38);
    },
    scores(add) {
      add('.sheet-tools', unfold);
      add('.score-table tbody tr, .sheet-panel .empty', {translate:'0 -9px',opacity:.1}, 22);
    },
    members(add) {
      add('.member-table tbody tr', entry, 32);
      add('.member-table thead', roll);
    },
    classes(add) {
      add('.class-details', rise);
      add('.directory-table tbody tr', pair);
    },
    roster(add) {
      add('.class-details', hinge);
      add('.directory-table tbody tr', i => ({translate:'0 '+(-7-i*4)+'px',opacity:0}));
    },
    audit(add) {
      add('.audit-ledger-head', unfold);
      add('.audit-event, .audit-ledger .enterprise-state', {translate:'-9px -12px',opacity:0}, 53);
    },
    security(add) {
      add('.security-page .enterprise-panel', pair, 0, 420);
      add('.enterprise-account-icon', stamp, 0, 440);
    },
    grades(add) {
      add('.folio-stats > *', rise, 37);
      add('.results-list tbody tr', entry, 24, 280);
    },
    detail(add) {
      add('.grade-ticket', hinge);
      add('.feedback-sheet', sheet);
      add('.ticket-score strong', stamp, 0, 470);
    },
    report(add) {
      add('.transcript', sheet, 0, 460);
      add('.transcript header', spread);
    },
    home(add) {
      add('.svc-group', rise, 45, 320);
      add('.edu-hero', {clipPath:'inset(15% 0 0 round 18px)',scale:'.98',opacity:.3}, 0, 460);
      add('.edu-metrics > a', rise, 42);
      add('.edu-picks .edu-jump', entry, 28);
    },
    staff(add) {
      add('.edu-form label', entry, 35);
      add(row + empty, hinge);
    },
    terms(add) {
      add('.edu-card > h2', pair, 48);
      add('.edu-form', roll, 45, 430);
    },
    handoff(add) {
      add('.edu-form label', i => ({translate:(i%2 ? '-10px' : '10px')+' 0',opacity:0}), 42);
      add(row + empty, unfold);
    },
    directory(add) {
      add('.edu-card > h2', unfold);
      add('#student-rows tbody tr, .edu-form', rise);
    },
    alerts(add) {
      add('.edu-card > h2', {scale:'.96',translate:'-10px 0',opacity:0});
      add(row + empty, {clipPath:'circle(0% at 5% 50%)',opacity:.3}, 38, 450);
    },
    notices(add) {
      add('.edu-card > h2', hinge);
      add('.edu-notice' + empty, i => ({translate:'0 '+(16+i*3)+'px',rotate:'-1deg',opacity:0}), 46);
      add('.edu-notice .letter, .quiet-water', stamp, 46, 420);
    },
    timetable(add) {
      add('.sc-head', unfold);
      add('.date-slip' + empty, {transform:'perspective(280px) rotateX(72deg)',transformOrigin:'top',opacity:0}, 49, 420);
    },
    exams(add) {
      add('.sc-head', hinge);
      add(row + empty, spread, 52, 430);
    },
    enroll(add) {
      add('.sc-head', entry);
      add(row + empty, {translate:'0 14px',scale:'.98',opacity:0}, 42);
      add('.ink-gauge', unfold, 42, 480);
    },
    attendance(add) {
      add('.sc-select, .edu-empty', rise);
      add('.sc-summary > *, [data-roster] tbody tr', {translate:'-7px 0',scale:'.98',opacity:0}, 31);
    },
    weights(add) {
      add('.rs-panel > h2', spread);
      add('.rs-sheet, .rs-panel > .edu-empty', {rotate:'-1deg',scale:'.975',translate:'0 13px',opacity:.1}, 45, 440);
    },
    reviews(add) {
      add('.rs-panel > .edu-toolbar', entry);
      add('.rs-record' + empty, roll, 46, 410);
    },
    attempts(add) {
      add('.rs-panel', {translate:'0 -10px',opacity:.25});
      add('.rs-record, .rs-panel tbody tr' + empty, i => ({rotate:(i%2 ? -1 : 1)+'deg',translate:'-12px 0',opacity:0}));
    },
    transcript(add) {
      add('.rs-metrics > *, .rs-requirements', hinge, 40);
      add('.rs-print, .rs-panel .edu-table-wrap, .rs-panel .edu-empty', roll, 36, 510);
    },
    register(add) { add('.auth-inner form', {translate:'18px 0',opacity:0}); },
    login(add) { add('.auth-inner form', entry); }
  };

  function arrive(key, delay) {
    let count = 0;
    function add(selector, pose, interval = 28, duration = 360) {
      let i = 0;
      for (const el of app.querySelectorAll(selector)) {
        if (i >= 6 || count >= 12) break;
        const rect = el.getBoundingClientRect();
        if (rect.top >= innerHeight) break;
        if (!rect.width || !rect.height || rect.bottom <= 0) continue;
        const first = typeof pose === 'function' ? pose(i) : pose;
        const frames = Array.isArray(first) ? first : [first, {}];
        const player = el.animate(frames, {
          id:'shan-'+key, duration, delay:delay+i*interval, fill:'backwards', easing:'cubic-bezier(.19,.74,.24,1)'
        });
        players.add(player);
        player.onfinish = player.oncancel = () => players.delete(player);
        count++;
        i++;
      }
    }
    scenes[key](add);
    if (!count) add('.page-intro h1, .empty, .enterprise-state', rise);
  }

  async function run(hash, paint, scope, localKey) {
    const shell = app.querySelector('.shell');
    const before = shell?.dataset.route;
    const key = localKey || page(hash);
    const forms = !shell && app.querySelector('.auth-inner') && ['login','register'].includes(key);
    if (!allowed() || !Object.hasOwn(scenes,key) ||
        (!localKey && !forms && (!before || !Store.token ||
          (page(before) === key && before.split('?')[0] === hash.split('?')[0])))) return paint();

    const ticket = revision;
    const outgoing = shell?.querySelector('.body');
    let work;
    const mount = () => {
      if (scope.current()) work = paint();
      return work;
    };
    if (outgoing && document.startViewTransition && CSS.supports('mask-image', 'linear-gradient(black, transparent)') &&
        key !== 'login' && key !== 'register') {
      outgoing.classList.add('leaving-sheet');
      const transition = overlap(outgoing, key, mount);
      await transition.updateCallbackDone;
      await transition.ready.catch(() => {});
    } else {
      mount();
    }
    await work;
    if (ticket === revision && scope.current() && allowed()) arrive(key, turn ? 90 : 0);
  }

  function local(key, paint) {
    clear();
    return run(location.hash, paint, Enterprise.scope(), key);
  }

  return {run, local};
})();
