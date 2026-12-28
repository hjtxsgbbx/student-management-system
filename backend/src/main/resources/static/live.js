/* A single authenticated long poll per visible, signed-in tab. Only counters cross this channel. */
const FolioLive = (() => {
  let owner=null, cursor=null, timer, controller, delay=500;
  let queued=false, retry;
  const stop=()=>{
    owner=null;
    clearTimeout(timer);
    clearTimeout(retry);
    controller?.abort();
    controller=null;
    queued=false;
    cursor=null;
  };
  function schedule(ms) {
    clearTimeout(timer);
    if (owner && !document.hidden) timer=setTimeout(poll,ms);
  }

  // Route changes cancel requests. Let foreground reads and writes finish before a background refresh.
  function blocked() {
    return document.hidden || Enterprise.hasPending() || document.querySelector('dialog[open]') ||
      app.querySelector('input:focus,textarea:focus,select:focus') || (typeof Lessons !== 'undefined' && Lessons.dirty()) ||
      (app.querySelector('.score-table') && (isDirty() || app.firstElementChild.matches('[aria-busy="true"]')));
  }
  function refresh(view) {
    if (!view.current()) return;
    const defer=()=>{
      clearTimeout(retry);
      retry=setTimeout(()=>refresh(view),750);
    };
    if (blocked()) return defer();
    if (app.querySelector('.score-table')) return syncScoreSheet(blocked, defer);
    if (queued) return;
    queued=true;
    queueMicrotask(()=>{
      queued=false;
      if (!view.current()) return;
      if (blocked()) return defer();
      render({background:true});
    });
  }

  function deliver(last, next) {
    const grades=last.grades!==next.grades, lessons=last.lessons!==next.lessons;
    const calendar=last.calendar!==next.calendar;
    if (!grades && !lessons && !calendar) return;
    const route=location.hash.split('?')[0];
    if (grades) {
      stuCache=null;
      if (Store.me?.role==='STUDENT') toast('成绩或教师评语有更新，可到「成绩」查看。', false, true);
    }
    if (calendar) stuCache=null;
    if ((lessons || calendar) && route.startsWith('#/lessons/')) {
      app.querySelector('#lessons')?.dispatchEvent(new CustomEvent('folio:lesson-update',{detail:{stamp:next.lessons,calendar}}));
      return;
    }
    if (Store.me?.role==='TEACHER') {
      if ((grades || calendar) && (route==='#/teacher/dashboard' || app.querySelector('.score-table'))) {
        refresh(Enterprise.scope());
      } else if (calendar) {
        const message='课表或授课范围已更新，请核对最新安排。';
        // The request desk stays open while a teacher reviews rejected weeks.
        // Announce calendar changes in the page flow, clear of its draft and submit button.
        const status=app.querySelector('.ac-desk [data-calendar-change]');
        if (status) status.textContent=message;
        else toast(message, false, true, 'calendar');
      }
      return;
    }
    if (Store.me?.role!=='STUDENT') return;
    if (lessons && route!=='#/student/growth') toast('课次学习有更新，可查看最新内容。', false, true);
    const gradesView=/^#\/student\/(grades|report|courses)(\/|$)/.test(route) ||
      ['#/campus/transcript','#/campus/weights'].includes(route);
    const timetable=['#/campus/timetable','#/campus/exams'].includes(route);
    if ((grades && gradesView) || (calendar && (timetable || gradesView)) || route==='#/student/today'
        || ((lessons || calendar) && route==='#/student/growth')) {
      refresh(Enterprise.scope());
    }
  }

  async function poll() {
    if (!owner || owner!==Store.token || controller || document.hidden) return;
    const current=owner, request=new AbortController();
    controller=request;
    const timeout=setTimeout(()=>request.abort(),28000);
    let nextDelay=50;
    try {
      const url='/api/live?'+new URLSearchParams(cursor);
      const response=await fetch(url,{headers:Store.headers(),signal:request.signal,credentials:'same-origin',cache:'no-store'});
      if (current!==Store.token || request!==controller) return;
      if (response.status===401 || response.status===403) {
        resetClientSession();
        go('#/login',{expired:true});
        return;
      }
      if (!response.ok) throw new Error('同步暂不可用');
      const next=await response.json();
      if (current!==Store.token || request!==controller) return;
      if (![next.lessons,next.grades,next.calendar].every(Number.isSafeInteger)) throw new Error('无效的更新版本');
      const last=cursor;
      cursor=next;
      delay=500;
      deliver(last,next);
    } catch {
      // Retain the last cursor across an interrupted connection, including a missed publication.
      nextDelay=delay;
      delay=Math.min(15000,delay*2);
    } finally {
      clearTimeout(timeout);
      if (request===controller) {
        controller=null;
        schedule(nextDelay);
      }
    }
  }

  function start() {
    if (!Store.token || owner===Store.token || Store.me?.role==='ADMIN') return;
    if (!/^\d+,\d+,\d+$/.test(Store.live||'')) return;
    stop();
    owner=Store.token;
    const [lessons,grades,calendar]=Store.live.split(',').map(Number);
    cursor={lessons,grades,calendar};
    delay=500;
    schedule(0);
  }
  function suspend() {
    clearTimeout(timer);
    controller?.abort();
    controller=null;
  }
  window.addEventListener('pagehide',suspend);
  window.addEventListener('pageshow',()=>schedule(0));
  window.addEventListener('online',()=>schedule(0));
  document.addEventListener('visibilitychange',()=>document.hidden?suspend():schedule(0));
  return {start,stop};
})();
