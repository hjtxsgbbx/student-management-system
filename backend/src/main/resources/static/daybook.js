/* The daybook is a view of this login's own schedule and published results.
   Nothing about a student's choices or scores is persisted across logins. */
const Daybook = (() => {
  'use strict';
  const sessions = new WeakMap();
  function state() {
    if (!sessions.has(Store.me)) sessions.set(Store.me, {lists:new Map(), scroll:new Map()});
    return sessions.get(Store.me);
  }
  const dateOf = session => String(session.session_date).slice(0,10);
  const time = value => String(value).slice(0,5);
  const hours = s => time(s.starts_at) + ' – ' + time(s.ends_at);
  const exam = s => s.kind === 'EXAM';
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const motion = () => !reduced.matches && document.documentElement.dataset.motion !== 'paused' && !document.hidden;
  function onInterrupt(signal, stop) {
    for (const type of ['visibilitychange','folio:motion']) document.addEventListener(type,stop,{signal});
    reduced.addEventListener?.('change',stop,{signal});
    signal.addEventListener('abort',stop,{once:true});
  }
  const resultUrl = c => '#/student/courses/' + encodeURIComponent(c.courseId);

  function header(opts) {
    const path = routeHash().split('?')[0];
    const active = path === '#/student/today' ? 'today' :
      path === '#/student/courses' || path.startsWith('#/lessons/') ? 'courses' :
      path.startsWith('#/student/courses/') ? (state().origin?.key || 'courses') :
      ['#/student/grades','#/student/report','#/student/growth'].includes(path) ? 'grades' : 'campus';
    const nav = Store.me.navigation.map(n => `<a class="${n.key==='campus'?'campus-nav':''}" href="#${esc(n.to)}"
      ${active===n.key?'aria-current="page"':''}><span>${esc(n.label)}</span></a>`).join('');
    document.title = (opts.topTitle || '今日课历') + (Store.me.coreTeaching ? ' · 基础教学' : ' · 扩展版') + ' · 学序 Folio';
    return `<div class="shell scholar${Store.me.coreTeaching?' core-reader':''}" data-view="${esc(opts.activeKey)}" data-page="${esc(path.slice(2).replaceAll('/','-'))}" data-route="${esc(routeHash())}">
      <a class="skip-link" href="#main-content">跳至主要内容</a>
      <header class="scholar-head">${brand()}
        <nav class="rail" aria-label="学生主导航">${nav}</nav>
        <div class="scholar-tools">
          ${Store.me.coreTeaching?daylight()+DisplayPreferences.control():`<a class="inbox" href="#/campus/notices" aria-label="站内通知">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 9a7 7 0 0 1 14 0c0 6 2 6 2 8H3c0-2 2-2 2-8m4 11q3 4 6 0"/></svg><span>通知</span><b></b>
          </a>
          ${Interactions.controls()}`}
          ${Store.me.coreTeaching ? `<button type="button" class="userbar" aria-haspopup="dialog" data-reader-account aria-label="账号与安全" title="${esc(Store.me.name)} · 账号与安全">${esc(initialOf(Store.me.name))}<span class="sr-only">${esc(Store.me.name)}</span></button>` :
            `<a class="userbar" aria-label="账号与安全" title="${esc(Store.me.name)} · 账号与安全" href="#/account/security">${esc(initialOf(Store.me.name))}<span class="sr-only">${esc(Store.me.name)}</span></a>`}
          <button type="button" data-logout aria-label="退出登录" title="退出登录">${ICON.logout}</button>
        </div>
      </header>
      <main class="content" id="main-content" tabindex="-1">${Interactions.feedback()}
        <div class="body"><div class="body-inner">${opts.topRight?`<div class="scholar-actions">${opts.topRight}</div>`:''}${opts.body || ''}</div></div>
      </main></div>`;
  }

  function updateInbox(data) {
    const button = app.querySelector('.scholar .inbox');
    if (!button) return;
    if (data) state().unread = data.unread ?? data.notices.filter(n=>!n.seen_at).length;
    const count = state().unread;
    button.querySelector('b').textContent = count || '';
    button.setAttribute('aria-label', count == null ? '站内通知' : `站内通知，${count} 条未读`);
  }

  function remember() {
    const shell = app.querySelector('.scholar');
    if (!shell || Store.me?.role!=='STUDENT') return;
    const route = shell.dataset.route;
    const data = state();
    const key = route.split('?')[0].split('/').pop();
    const destination = routeHash().split('?')[0];
    // A pending or failed list read may never reach restore() if the student leaves.
    if (data.origin?.route===route && routeHash()!==route) data.origin=null;
    // Navigating from a detail to an unrelated section ends the return journey.
    if (data.origin?.detail===route && routeHash()!==route && routeHash()!==data.origin.route) {
      data.origin=null;
    }
    if ((destination==='#/student/report' || destination==='#/student/growth') && route.split('?')[0]!==destination) {
      data.gradesRoute = key==='grades' ? route : null;
    }
    // A direct return to the grade list should land on the service that opened.
    if (key==='grades' && route!==routeHash()) {
      const links = [...shell.querySelectorAll('.grade-actions a, .growth-entry')].filter(a=>a.hash===destination);
      const action = links.find(a=>a===document.activeElement) || links.find(a=>a.getClientRects().length);
      data.gradeAction = action ? {route, destination, footer:action.matches('.growth-entry')} : null;
    } else if (data.gradeAction && routeHash()!==data.gradeAction.route &&
               destination!==data.gradeAction.destination) {
      data.gradeAction = null;
    }
    if (['courses','grades','today','home'].includes(key)) {
      data.scroll.set(key,shell.querySelector('.body').scrollTop);
      if (routeHash().startsWith('#/student/courses/')) {
        const comparison=key==='grades' && document.activeElement?.matches('.score-strips a') &&
          document.activeElement.hash===routeHash();
        data.origin = {key:key==='home'?'campus':key, route, detail:routeHash(), comparison};
      }
    } else if (routeHash().startsWith('#/student/courses/') && !route.startsWith('#/student/courses/')) {
      data.origin=null;
    }
  }

  function restore(key, restorePosition=true) {
    const body = app.querySelector('.scholar .body');
    if (!body) return;
    const data=state();
    // Consume this return even when the student has already moved to the navigation.
    const origin=data.origin?.route===routeHash() ? data.origin : null;
    if (origin) data.origin=null;
    const action = key==='grades' && data.gradeAction?.route===routeHash() ? data.gradeAction : null;
    if (action) data.gradeAction=null;
    if (!restorePosition) return;
    body.scrollTop = data.scroll.get(key) || 0;
    if (action) {
      const link = [...body.querySelectorAll(action.footer?'.growth-entry':'.grade-actions a')].find(a=>a.hash===action.destination);
      const menu = link?.closest('details');
      if (menu) menu.open=true;
      link?.focus();
    }
    if (origin) {
      if (origin.comparison) {
        const chart=body.querySelector('.course-compare');
        const item=chart && [...chart.querySelectorAll('.score-strips a')].find(a=>a.hash===origin.detail);
        if (item) {
          chart.open=true;
          item.focus({preventScroll:true});
          item.scrollIntoView({block:'nearest',behavior:'instant'});
          return;
        }
      }
      const link=[...body.querySelectorAll('.row-link')].find(a=>a.hash===origin.detail);
      link?.focus({preventScroll:true});
    }
  }

  function services() {
    const groups = [
      ['上课', ['timetable','exams','attendance','enroll']],
      ['成绩', ['weights','reviews','attempts','transcript',...(Store.me.coreTeaching?[]:['growth'])]],
      ['办事与消息', ['requests','notices','security']]
    ];
    const entries = new Map(CampusUI.commands('STUDENT').map(c=>[c.to.split('/').pop(),c]));
    entries.set('growth',{to:'#/student/growth',label:'学期成长档案',icon:'graduation-cap'});
    entries.set('security',{to:'#/account/security',label:'账号与安全',icon:'lock-keyhole'});
    const intro = `<div class="study-title"><div><p class="study-kicker">${esc(Store.me.name)}　/　${esc(Store.me.department || '学生')}</p><h1>校园服务</h1></div>
      <button type="button" class="svc-search" aria-haspopup="dialog">${ICON.search}搜索服务与课程 <kbd>${Interactions.modifierKey('K')}</kbd></button></div>`;
    const list = groups.map(([heading,keys])=>`<section class="svc-group"><h2>${heading}</h2><div>${keys.map(k=>{
      const c=entries.get(k);
      return `<a class="edu-side-link" href="${c.to}">${glyph(c.icon)}<span>${esc(c.label)}</span></a>`;
    }).join('')}</div></section>`).join('');
    return `<div class="service-index">${intro}${list}</div>`;
  }

  function landscape(host) {
    if (River.mount(host)) return;
    // Only request the static fallback when canvas drawing is unavailable.
    const sky = mode => `<div class="weather ${mode}">${['sky','hills','tower','bough'].map((part,i)=>
      `<img class="plane ${part}" alt="" draggable="false" src="/art/shan-${i}-${mode}.webp">`).join('')}</div>`;
    host.innerHTML=sky('day')+sky('night');
  }

  function daysFrom(today, rows) {
    return Array.from({length:7},(_,i)=>{
      const d=new Date(today+'T12:00:00Z');
      d.setUTCDate(d.getUTCDate()+i);
      const key=d.toISOString().slice(0,10);
      const weekday='日一二三四五六'[d.getUTCDay()];
      return {key, weekday, label:i?'周'+weekday:'今天', rows:rows.filter(s=>dateOf(s)===key)};
    });
  }

  function dayStrip(days) {
    return `<div class="week wrap">
      <div class="days" role="group" aria-label="按日期查看课程，可用左右方向键">${days.map(({key,label,rows},i)=>
        `<button type="button" data-day="${i}" ${rows.length?'data-has':''} aria-label="${key}，${label}，${rows.length} 场">${label}<b>${Number(key.slice(8))}</b></button>`).join('')}
      </div>
      <span id="sail" aria-hidden="true"><svg viewBox="0 0 60 33"><path d="M8 24h44l-9 4H16Z" fill="currentColor"/><path d="M31 3L14 21h17zM34 7l10 14H34z" fill="currentColor"/><path d="M32 1v24M11 24l-6-2m43 3 8-3m-42 9h29" fill="none" stroke="currentColor" stroke-width="1.3"/></svg></span>
    </div>`;
  }

  function recentResults(items) {
    // Legacy records without a time remain in server order, after dated results.
    const timeOf = c => c.publishedAt == null ? -Infinity : Date.parse(c.publishedAt);
    return items.filter(c=>c.publishStatus==='PUBLISHED')
      .sort((a,b)=>timeOf(b)-timeOf(a)).slice(0,3);
  }

  function letter(course,index) {
    const suffix=index ? '-'+index : '';
    const action=course.score==null ? 'attempts' : 'reviews';
    return `<div class="grade-letter">
      <button type="button" id="marksNote${suffix}" data-letter aria-expanded="false"
              aria-controls="revealed${suffix} revealedNote${suffix}">
        <span class="noticeSheet" id="sealed${suffix}">
          <svg viewBox="0 0 78 58" aria-hidden="true" stroke="currentColor" fill="none" stroke-width="1.4" stroke-linejoin="round"><path d="M4 13h65v40H4zM4 13l32 23 33-23M4 53l24-22m15 0 26 22"/><path d="M9 9h65v40" opacity=".65"/><circle cx="36" cy="35" r="9" fill="currentColor"/><path d="M31 35h10m-6-5v9l-3-1m6-6-1 4" stroke="var(--paper)" stroke-linecap="round"/></svg>
          <span class="scoretext"><strong>${esc(course.name)}</strong><small>${esc(course.code)}</small></span>
          <span class="lightbtn">展开成绩</span>
        </span>
        <span class="noteindex" id="revealed${suffix}" hidden></span>
      </button>
      <div class="letter-links" id="revealedNote${suffix}" hidden>
        <a href="${resultUrl(course)}">课程详情与反馈</a>
        <a href="#/campus/${action}?course=${encodeURIComponent(course.courseId)}">${course.score==null?'补考与重修':'申请复核'}</a>
      </div>
    </div>`;
  }

  function renderLetters(note, items, signal) {
    const recent=recentResults(items);
    if (!recent.length) {
      note.innerHTML=`<p class="noteexplain">${items.length?'还没有公布的成绩。公布后可在这里拆信查看。':'还没有加入任何课程。'} <a href="#/student/courses">我的课程</a></p>`;
      return;
    }
    note.innerHTML=recent.map(letter).join('')+
      '<p class="noteexplain" id="sealedNote">切到后台，成绩自动收起。</p>';
    const buttons=[...note.querySelectorAll('[data-letter]')];
    let active;
    function close() {
      if (!active) return;
      active.setAttribute('aria-expanded','false');
      active.querySelector('.lightbtn').textContent='展开成绩';
      const result=active.querySelector('.noteindex');
      result.hidden=true;
      result.replaceChildren();
      active.nextElementSibling.hidden=true;
      active=null;
    }
    buttons.forEach((button,index)=>{
      button.onclick=()=>{
        const wasOpen=active===button;
        close();
        if (!wasOpen) {
          active=button;
          const course=recent[index];
          const result=button.querySelector('.noteindex');
          result.innerHTML=`<span class="score">${course.score==null?'—':fmtScore(course.score,true)}</span>
            <span>${esc(course.statusLabel)}</span>`;
          result.classList.toggle('fail',course.passStatus==='FAILED');
          result.hidden=false;
          button.nextElementSibling.hidden=false;
          button.querySelector('.lightbtn').textContent='收起成绩';
          button.setAttribute('aria-expanded','true');
        }
        // The preceding letter may have collapsed above the tapped row.
        const row=button.parentElement;
        const frame=row.getBoundingClientRect();
        const top=note.closest('.body').getBoundingClientRect().top;
        const rail=app.querySelector('.scholar-head .rail')?.getBoundingClientRect();
        const bottom=rail && rail.top>top ? rail.top : innerHeight;
        if (frame.top<top || frame.bottom>bottom) {
          row.scrollIntoView({block:frame.height>bottom-top?'start':'center',behavior:'instant'});
        }
      };
    });
    note.addEventListener('keydown',event=>{
      if (event.key!=='Escape' || !active) return;
      event.preventDefault();
      const button=active;
      close();
      button.focus();
    },{signal});
    document.addEventListener('visibilitychange',()=>{if (document.hidden) close();},{signal});
    window.addEventListener('pagehide',close,{signal});
    signal.addEventListener('abort',close,{once:true});
  }

  function bindSky(root, signal) {
    const plate=root.querySelector('.plate'), scene=plate.querySelector('.landscape');
    let drag;
    plate.onpointerdown=e=>{
      if (e.button!==0 || !e.isPrimary || e.target.closest('.lead') || !motion()) return;
      drag={id:e.pointerId,x:e.clientX,night:document.documentElement.dataset.light==='night'};
      plate.setPointerCapture(e.pointerId);
    };
    plate.onpointermove=e=>{
      if (drag?.id!==e.pointerId) return;
      const distance=Math.abs(e.clientX-drag.x);
      const mix=Math.min(1,distance/Math.min(280,innerWidth*.32));
      scene.style.setProperty('--sky-progress',drag.night?1-mix:mix);
      scene.classList.add('scrub');
      drag.commit=mix>=.5;
    };
    function release(e) {
      if (!drag || (e.pointerId!=null && drag.id!==e.pointerId)) return;
      const {night,commit}=drag;
      drag=null;
      scene.classList.remove('scrub');
      scene.style.removeProperty('--sky-progress');
      if (e.type==='pointerup' && commit) Daylight.commitSky(night);
    }
    plate.onpointerup=plate.onpointercancel=plate.onlostpointercapture=release;
    onInterrupt(signal,release);
  }

  function bindCalendar(root, data, courses, signal) {
    const memory=state(), find=selector=>root.querySelector(selector);
    const rows=data.sessions, dayNames=daysFrom(nowText().slice(0,10),rows);
    const buttons=[...root.querySelectorAll('[data-day]')];
    const scene=find('.landscape'), lead=find('.lead'), sail=find('#sail');
    const boat=sail.querySelector('svg');
    const stop=()=>boat.getAnimations().forEach(a=>a.cancel());
    onInterrupt(signal,stop);
    let active, lastLesson, lastStatus;
    function bindCourse(current) {
      const course=current && courses.find(c=>c.courseId===current.course_id);
      const published=current && Number(current.has_lesson) && !exam(current);
      if ((!published && !course) || !lead.isConnected) return;
      const action=lead.querySelector('.heroactions .primary');
      const button=document.createElement('button');
      button.className='primary';
      button.type='button';
      button.innerHTML=ICON.book+'翻开课程';
      button.onclick=()=>published
        ? go(Lessons.url(current.course_id,current.session_id))
        : Volumes.read([course],[button],Store.me,0,[courses.indexOf(course)]);
      const hasFocus=document.activeElement===action;
      action.replaceWith(button);
      if (hasFocus) button.focus({preventScroll:true});
    }
    function select(i, chosen) {
      const {key,weekday,rows:lessons}=dayNames[i];
      const clock=nowText().slice(11);
      const current=chosen || lessons.find(s=>i || time(s.ends_at)>clock);
      const next=current ? null : rows.find(s=>dateOf(s)>key);
      const status = !current ? '课历' : exam(current) ? '考试' :
        i || time(current.starts_at)>clock ? '下一节' : time(current.ends_at)>clock?'上课中':'已结束';
      buttons.forEach((b,n)=>b.setAttribute('aria-pressed',String(n===i)));
      Ink.dateRing(buttons[i],scene,active===undefined?0:Math.sign(i-active));
      if (active!==undefined && active!==i && motion()) {
        stop();
        River.wake(scene);
        boat.animate([{rotate:'0deg'},{rotate:'5deg'},{rotate:'-2deg'},{rotate:'0deg'}],{duration:430});
      }
      sail.style.left=`calc(${(i+.5)*100/7}% - var(--half-sail))`;
      scene.style.setProperty('--drift',i*3+'px');
      active=i;
      memory.date=key;
      lastLesson=current;
      lastStatus=status;
      const name=current?.course_name || (lessons.length?'今日课程已结束':i?'当天没有安排':'今日没有安排');
      lead.classList.toggle('long',name.length>12);
      const when = current ? `<time>${esc(hours(current))}</time><span>${esc(current.room)}</span>` :
        next ? `<a class="next-session" href="#/campus/${exam(next)?'exams':'timetable'}?session=${encodeURIComponent(next.session_id)}">
          <span>下次${exam(next)?'考试':'上课'} · ${dateOf(next).slice(5).replace('-','/')}</span>
          <strong>${esc(next.course_name)}</strong>
          <small><bdi>${esc(hours(next))}</bdi>${next.room ? '<bdi>'+esc(next.room)+'</bdi>' : ''}</small></a>` :
        '<span>近期暂无课程或考试安排</span>';
      const jump=current && encodeURIComponent(current.session_id);
      lead.innerHTML=`<div class="day-copy"><p class="eyebrow"><span><span class="day-date">${Number(key.slice(5,7))} 月 ${Number(key.slice(8))} 日</span>　<span class="day-period">星期${weekday}  /  ${status}</span></span></p>
        <h1>${esc(name)}</h1><div class="when">${when}</div></div>
        <div class="heroactions"><a class="primary" href="${current?'#/campus/'+(exam(current)?'exams':'timetable')+'?session='+jump:'#/student/courses'}">${ICON.book}${current?'查看课表':'我的课程'}</a>
        ${current?`<a class="lightbtn" href="#/campus/${exam(current)?'exams':'attendance'}?session=${jump}">${exam(current)?'考试安排':'申请请假'}</a>`:
        '<a class="lightbtn" href="#/campus/timetable">查看课表</a>'}
        ${!i ? '<button type="button" class="lightbtn" data-jump-letter aria-controls="marksNote"><svg aria-hidden="true" viewBox="0 0 24 20" width="21" height="18" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round"><path d="M2 4h20v14H2z M2 4l10 8 10-8 M2 18l7-7 M22 18l-7-7"/><circle cx="12" cy="11" r="2.5" fill="currentColor"/></svg>成绩提醒</button>' : ''}</div>`;
      const jumpLetter = lead.querySelector('[data-jump-letter]');
      if (jumpLetter) jumpLetter.onclick = () => {
        // Keep the envelope sealed. Moving to it must not disclose a mark in public.
        const letter = find('#marksNote');
        if (!letter) return;
        letter.focus({preventScroll:true});
        letter.scrollIntoView({block:'center',behavior:'instant'});
      };
      bindCourse(current);
      const upcoming=rows.filter(s=>s!==current && s!==next && (dateOf(s)>key || (dateOf(s)===key && (i || time(s.ends_at)>clock))));
      // The featured session already includes the room, times and direct link.
      find('.upcoming').closest('section').hidden=!!next && !upcoming.length;
      find('.upcoming').innerHTML=upcoming.slice(0,4).map((s,n)=>{
        const date=dateOf(s);
        return `<button type="button" class="agenda-row" data-appointment="${n}">
          <time datetime="${date}">${date.slice(5,7)}<i>/</i>${date.slice(8)}</time>
          <span><b>${esc(s.course_name)}</b><small>${esc(hours(s))}　${esc(s.room)}</small></span>
          <strong class="${exam(s)?'is-exam':''}">${exam(s)?'考试':'上课'}</strong></button>`;
      }).join('') || '<p class="noteexplain">没有其他近期安排</p>';
      find('.upcoming').onclick=e=>{
        const item=e.target.closest('[data-appointment]');
        if (!item) return;
        const entry=upcoming[Number(item.dataset.appointment)];
        const index=dayNames.findIndex(day=>day.key===dateOf(entry));
        if (index<0) return go('#/campus/'+(exam(entry)?'exams':'timetable')+'?session='+encodeURIComponent(entry.session_id));
        select(index,entry);
        buttons[index].focus({preventScroll:true});
        lead.scrollIntoView({block:'nearest'});
      };
    }
    buttons.forEach((button,i)=>{
      button.onclick=()=>select(i);
      button.onkeydown=e=>{
        const delta={ArrowLeft:-1,ArrowRight:1,Home:-i,End:6-i}[e.key];
        if (!Number.isInteger(delta)) return;
        e.preventDefault();
        const n=(i+delta+7)%7;
        select(n);
        buttons[n].focus({preventScroll:true});
      };
    });
    select(Math.max(0,dayNames.findIndex(d=>d.key===memory.date)));
    const tick=()=>{
      if (!root.isConnected || document.hidden || app.querySelector('dialog[open]')) return;
      const now=nowText();
      if (now.slice(0,10)!==dayNames[0].key) return go('#/student/today');
      if (active || !lastLesson) return;
      const clock=now.slice(11);
      if (time(lastLesson.ends_at)<=clock) select(0);
      else if (lastStatus==='下一节' && time(lastLesson.starts_at)<=clock) select(0,lastLesson);
    };
    const timer=setInterval(tick,30000);
    signal.addEventListener('abort',()=>clearInterval(timer));
    document.addEventListener('visibilitychange',tick,{signal});
    return items=>{ courses=items; bindCourse(lastLesson); };
  }

  async function today() {
    app.innerHTML=shell({activeKey:'today',topTitle:'今日课历',body:`<section class="daybook" aria-label="今日课历"></section>`});
    bindShell();
    const root=app.querySelector('.daybook'), view=Enterprise.scope(root);
    const events=new AbortController();
    document.addEventListener('folio:route-start',()=>events.abort(),{once:true,signal:events.signal});
    // Each request can finish, fail or be retried without holding up the other panel.
    root.innerHTML=`<div class="day-scene"><div class="wrap">${skeletonRows(3)}</div></div>
      <div class="after wrap">
        <section><div class="section-title"><h2>近期安排</h2><a href="#/campus/timetable" class="lightbtn">全部课表</a></div><div class="upcoming"></div></section>
        <section><div class="section-title"><h2>成绩提醒</h2><a href="#/student/grades" class="lightbtn">学期成绩</a></div>
        <div class="notation">${skeletonRows(1)}</div></section>
      </div>`;
    const scene=root.querySelector('.day-scene'), note=root.querySelector('.notation');
    // Measure the sealed envelope against the top-of-page viewport, independent
    // of where a swipe, a retry or keyboard navigation has left the reader.
    const scroller = root.closest('.body');
    const rail = app.querySelector('.scholar-head .rail');
    function placeReminder() {
      if (!view.current()) return;
      const letter = note.querySelector('#marksNote');
      const narrow = window.innerWidth <= 790;
      const limit = rail?.getBoundingClientRect().top || window.innerHeight;
      const scroll = scroller?.scrollTop || 0;
      root.toggleAttribute('data-note-below',
        Boolean(narrow && letter && letter.getBoundingClientRect().bottom + scroll > limit));
    }
    if ('ResizeObserver' in window) {
      let frame;
      const observer = new ResizeObserver(() => {
        cancelAnimationFrame(frame);
        frame = requestAnimationFrame(placeReminder);
      });
      for (const el of [scene, note, root, scroller, rail]) if (el) observer.observe(el);
      events.signal.addEventListener('abort', () => {
        observer.disconnect();
        cancelAnimationFrame(frame);
      }, {once:true});
    }
    let items=[], setCourses;
    async function loadCalendar(retrying=false) {
      scene.setAttribute('aria-busy','true');
      try {
        const data=await Enterprise.request(view,'GET','/api/campus/overview');
        if (!view.current()) return;
        updateInbox(data);
        scene.innerHTML=`<div class="plate"><div class="landscape" aria-hidden="true"></div><div class="lead" aria-live="polite" aria-atomic="true"></div></div>
          ${dayStrip(daysFrom(nowText().slice(0,10),data.sessions))}`;
        landscape(scene.querySelector('.landscape'));
        setCourses=bindCalendar(root,data,items,events.signal);
        bindSky(root,events.signal);
      } catch (error) {
        if (!view.current()) return;
        scene.innerHTML=`<div class="wrap">${errorState(error,'retry-day')}</div>`;
        const retry=scene.querySelector('#retry-day');
        retry.onclick=()=>{retry.disabled=true; loadCalendar(true);};
      } finally {
        scene.removeAttribute('aria-busy');
        // The disabled button leaves focus on the document. A grade error
        // or a user navigating elsewhere can take focus before this settles.
        if (view.current() && retrying) {
          StudentCatalog.focusReadTarget(scene.querySelector('#retry-day,[data-day][aria-pressed=true]'));
        }
        // The calendar can grow on its first read or any retry. Keep the student's
        // current control in view without restoring stale scroll or taking focus.
        const active = document.activeElement;
        if (view.current() && note.contains(active)) {
          active.scrollIntoView({block:'nearest', inline:'nearest'});
        }
      }
    }
    async function loadLetter(retry=false) {
      note.setAttribute('aria-busy','true');
      try {
        const grades=await Enterprise.request(view,'GET','/api/student/courses');
        if (!view.current()) return;
        items=StudentCatalog.requireFullCourses(grades);
        renderLetters(note,items,events.signal);
        setCourses?.(items);
        if (retry) StudentCatalog.focusReadTarget(note.querySelector('#marksNote,a'));
      } catch (error) {
        if (!view.current()) return;
        StudentCatalog.readFailure(note,error,'retry-letter',()=>{
          note.innerHTML=skeletonRows(1);
          loadLetter(true);
        });
      } finally { note.removeAttribute('aria-busy'); }
    }
    const letter=loadLetter();
    await loadCalendar();
    if (view.current()) restore('today',document.activeElement===document.body);
    await letter;
  }
  return {header, state, services, today, updateInbox, remember, restore};
})();
