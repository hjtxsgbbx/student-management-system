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

  // Recheck the route after waiting for a reader, search box or dialog. Never navigate a new user.
  function refresh(view) {
    if (!view.current()) return;
    if (document.hidden || document.querySelector('dialog[open]') ||
        app.querySelector('input:focus,textarea:focus,select:focus') || Lessons.dirty()) {
      clearTimeout(retry);
      retry=setTimeout(()=>refresh(view),750);
      return;
    }
    if (queued) return;
    queued=true;
    queueMicrotask(()=>{
      queued=false;
      if (view.current()) render();
    });
  }

  function deliver(last, next) {
    const grades=last.grades!==next.grades, lessons=last.lessons!==next.lessons;
    if (!grades && !lessons) return;
    const route=location.hash.split('?')[0];
    if (grades) {
      stuCache=null;
      toast('成绩或教师评语有更新，可到「成绩」查看。');
    }
    if (lessons && route.startsWith('#/lessons/')) {
      app.querySelector('#lessons')?.dispatchEvent(new CustomEvent('folio:lesson-update',{detail:next.lessons}));
      return;
    }
    if (Store.me?.role!=='STUDENT') return;
    if (lessons && route!=='#/student/growth') toast('课次学习有更新，可查看最新内容。');
    const gradesView=/^#\/student\/(grades|report|courses)(\/|$)/.test(route) ||
      ['#/campus/transcript','#/campus/weights'].includes(route);
    if ((grades && gradesView) || route==='#/student/today' || (lessons && route==='#/student/growth')) {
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
      if (![next.lessons,next.grades].every(Number.isSafeInteger)) throw new Error('无效的更新版本');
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
    if (!/^\d+,\d+$/.test(Store.live||'')) return;
    stop();
    owner=Store.token;
    const [lessons,grades]=Store.live.split(',').map(Number);
    cursor={lessons,grades};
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
