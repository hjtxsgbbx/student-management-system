/* Local visual cues. No requests, saved data or extra navigation. */
const Ink = (() => {
  'use strict';
  const html = document.documentElement;
  const webkit = CSS.supports('-webkit-hyphens', 'none');
  const motionQuery = '(prefers-reduced-motion: reduce)';
  const reduced = matchMedia(motionQuery);
  // WebKit may notify existing queries a frame after the system preference changes.
  const active = () => html.dataset.motion === 'auto' && !reduced.matches &&
    (!webkit || !matchMedia(motionQuery).matches) &&
    html.dataset.pageHidden!=='true' && !document.hidden && typeof Element.prototype.animate === 'function';
  const ease = 'cubic-bezier(.2,.72,.26,1)';
  const animations = new Set();
  const cues = new WeakMap();
  function play(el, frames, duration, id='folio-ink') {
    const player = el.animate(frames, {duration, easing:ease, id});
    animations.add(player);
    player.onfinish = player.oncancel = () => animations.delete(player);
    return player;
  }

  // Leave the final state in the DOM. Cancelling a cue must never undo an action.
  function cue(el, frames, duration, id) {
    if (!el?.isConnected || !active()) return;
    cues.get(el)?.cancel();
    const player=play(el,frames,duration,'folio-'+id);
    cues.set(el,player);
    return player;
  }

  // Never scroll to a background update. A clipped note keeps its text while
  // waiting for its first visible frame, including inside a nested scroller.
  let observer;
  const waiting = new Map();
  function whenVisible(el, frames, duration, id, anchor=el) {
    if (!el?.isConnected || !active() || !window.IntersectionObserver) return;
    if (!observer) {
      observer=new IntersectionObserver((entries, source)=>{
        if (source!==observer) return;
        for (const {target,isIntersecting,intersectionRatio} of entries) {
          if (!isIntersecting || intersectionRatio<.25) continue;
          const start=waiting.get(target);
          source.unobserve(target);
          waiting.delete(target);
          start?.();
        }
      },{threshold:.25});
    }
    // Reopening an impact preview replaces its contents without changing route.
    for (const previous of waiting.keys()) {
      if (previous.isConnected) continue;
      observer.unobserve(previous);
      waiting.delete(previous);
    }
    waiting.set(anchor,()=>cue(el,frames,duration,id));
    observer.observe(anchor);
  }

  function seal(receipt) {
    if (!receipt?.isConnected || receipt.querySelector('.ink-seal')) return;
    const stamp=document.createElement('i');
    stamp.className='ink-seal';
    stamp.setAttribute('aria-hidden','true');
    receipt.prepend(stamp);
    cue(stamp,[{transform:'scale(1.32) rotate(-9deg)',opacity:0},
      {transform:'scale(.93) rotate(-4deg)',opacity:1,offset:.74},
      {transform:'scale(1) rotate(-4deg)',opacity:1}],245,'seal');
  }

  function dateRing(button,scene,direction) {
    const anchor=button.querySelector('b,strong') || button;
    let ring=anchor.querySelector('.ink-day');
    if (!ring) {
      anchor.classList.add('ink-date');
      anchor.insertAdjacentHTML('beforeend',`<svg class="ink-day" aria-hidden="true" viewBox="0 0 64 42"
        preserveAspectRatio="none"><path d="M52 7 C32 -1 4 5 4 23 C4 44 56 41 60 22 C63 8 42 2 22 7"
        pathLength="1" stroke-dasharray="1" vector-effect="non-scaling-stroke"/></svg>`);
      ring=anchor.lastElementChild;
    }
    if (!direction) return;
    cue(ring.firstElementChild,[{strokeDashoffset:1},{strokeDashoffset:0}],290,'date');
    const hills=scene?.querySelector('.river-far,.plane.hills,.chapter-art .far,.peak');
    if (hills) cue(hills,[{translate:(direction*9)+'px 0'},{translate:'0 0'}],350,'ridge');
  }

  // WebKit can lose the renderer on route changes or resizing after a theme
  // snapshot, even on desktop. Keep live entrances and the theme icon there.
  const canSnapshot = () => !webkit && typeof document.startViewTransition==='function';

  // Reveal the live page through the old snapshot. A second click reverses
  // the same expanding circle without flashing either endpoint.
  let blend;
  function resetBlend() {
    blend = null;
    html.classList.remove('blending-light','live-light');
    html.style.removeProperty('--light-origin');
  }
  function blendLight(mode, apply, origin) {
    if (!origin || !active() || !canSnapshot() || !CSS.registerProperty ||
        !CSS.supports('mask-image', 'radial-gradient(transparent, black)')) {
      blend?.transition.skipTransition();
      resetBlend();
      return apply(mode);
    }
    function direction() {
      return blend.target === html.dataset.light ? 1 : -1;
    }
    if (blend) {
      blend.target = mode;
      if (blend.frame?.playState === 'running') blend.frame.updatePlaybackRate(direction());
      return;
    }
    const state = blend = {target:mode};
    // Controls (including keyboard activation) use their center. A tap on
    // the landscape supplies a viewport point directly.
    const {x, y, width=0, height=0} = origin instanceof Element ? origin.getBoundingClientRect() : origin;
    html.style.setProperty('--light-origin', `${x + width/2}px ${y + height/2}px`);
    html.classList.add('blending-light');
    const transition = state.transition = document.startViewTransition(() => {
      if (blend !== state) return;
      if (state.target === html.dataset.light) return transition.skipTransition();
      html.classList.add('live-light');
      apply(state.target);
    });
    transition.ready.then(() => {
      if (blend !== state) return;
      state.frame = document.getAnimations().find(a =>
        a.effect?.pseudoElement === '::view-transition-old(root)');
      if (state.frame && direction() < 0) state.frame.updatePlaybackRate(-1);
    }, () => {}); // Skipping a transition rejects ready.
    const done = () => {
      if (blend !== state) return;
      resetBlend();
      apply(state.target); // A reverse finishes on the old frame.
    };
    transition.finished.then(done, done);
  }

  function switchLight(button) {
    if (!active()) return;
    const icon = button.querySelector('span');
    // Querying getAnimations() after a theme change forces a style flush.
    for (const player of animations) {
      if (player.effect?.target === icon) player.cancel();
    }
    play(icon, [{transform:'rotate(-25deg) scale(.85)'}, {transform:'none'}], 160);
  }
  function clear() {
    blend?.transition.skipTransition();
    for (const player of animations) player.cancel();
    animations.clear();
    observer?.disconnect();
    observer=null;
    waiting.clear();
  }
  document.addEventListener('visibilitychange', clear);
  document.addEventListener('folio:route-start', clear);
  document.addEventListener('folio:motion', clear);
  window.addEventListener('pagehide',clear);
  reduced.addEventListener?.('change', clear);

  // Follow a selected book across a sort. Measure only the cards near the
  // viewport and leave the actual DOM order to the existing list renderer.
  function rearrange(host, paint) {
    const selector='[data-ink-key]:not([hidden])';
    if (!active() || !host || host.querySelectorAll(selector).length > 80) return paint();
    function visible() {
      const items = new Map();
      const boundary=host.closest('.body')?.getBoundingClientRect();
      for (const el of host.querySelectorAll(selector)) {
        if (el.closest('details[open].rs-record') || el.querySelector('input,textarea,[contenteditable=true]') ||
            el.contains(document.activeElement)) continue;
        const r = el.getBoundingClientRect();
        if (r.width && r.bottom > (boundary?.top ?? 0) && r.top < (boundary?.bottom ?? innerHeight)) {
          items.set(el.dataset.inkKey,{el,r});
        }
      }
      return items;
    }
    const before = visible();
    for (const {el} of before.values()) cues.get(el)?.cancel();
    paint();
    const after=visible();
    const moves=new Set();
    for (const [id,{r}] of after) {
      const old=before.get(id)?.r;
      if (old && (old.x!==r.x || old.y!==r.y)) moves.add(Math.sign(old.y-r.y));
    }
    const crossing=moves.has(-1) && moves.has(1);
    for (const [id, {el, r}] of after) {
      const old = before.get(id)?.r;
      if (!old || (r.x === old.x && r.y === old.y)) continue;
      // Keep a filtered grade, its course and its tap target in the same place.
      // Draw on the row separator so a zero or a failing mark never fades.
      if (el.matches('.student-courses tr')) {
        cue(el, [
          {boxShadow:'inset 0 -2px color-mix(in srgb, var(--jade) 68%, transparent)'},
          {boxShadow:'inset 0 0 transparent'}
        ],230,'filter');
        continue;
      }
      const dy=crossing?0:Math.sign(old.y-r.y)*Math.min(Math.abs(old.y-r.y),r.height*.10,9);
      cue(el,[{translate:`0 ${dy}px`,opacity:.68},
        {translate:'0 0',opacity:1}],230,'filter');
    }
  }

  // Never infer progress from an empty denominator.
  function gauge(value, total) {
    if (value == null || !Number.isFinite(+value) || !Number.isFinite(+total) || total <= 0) return '';
    const percent = Math.max(0, Math.min(100, 100 * value / total));
    return `<i class="ink-gauge" aria-hidden="true" style="--amount:${percent}%"></i>`;
  }

  // Deliberately limit feedback to the actual control. It never covers an
  // adjacent action, moves focus or changes whether a click is accepted.
  document.addEventListener('change', event => {
    const control = event.target.closest('.shell select,.shell input[type=checkbox],dialog select');
    if (!control || !active() || !control.isConnected) return;
    play(control, [{boxShadow:'0 0 0 0 #c79b54b0'}, {boxShadow:'0 0 0 8px #c79b5400'}], 430);
  });
  document.addEventListener('pointerdown', event => {
    if (event.button!==0 || !active()) return;
    const control = event.target.closest('.shell :is(.btn,.action-link,.edu-hero a),dialog .btn');
    if (!control || control.matches(':disabled,.danger,.text,[aria-disabled=true]')) return;
    const rect = control.getBoundingClientRect();
    control.style.setProperty('--ink-x', (event.clientX-rect.left)+'px');
    control.style.setProperty('--ink-y', (event.clientY-rect.top)+'px');
    if (control.classList.contains('ink-tap')) {
      control.classList.remove('ink-tap');
      void control.offsetWidth;
    }
    control.classList.add('ink-tap');
  }, {passive:true});
  function finishTap(event) {
    const el = event.target;
    if (event.animationName !== 'ink-drop' || !el.classList.contains('ink-tap')) return;
    if (event.type === 'animationcancel' && el.getAnimations().some(a => a.animationName === 'ink-drop')) return;
    el.classList.remove('ink-tap');
    el.style.removeProperty('--ink-x');
    el.style.removeProperty('--ink-y');
  }
  document.addEventListener('animationend', finishTap);
  document.addEventListener('animationcancel', finishTap);
  return {cue, whenVisible, seal, dateRing, rearrange, blendLight, switchLight, gauge, canSnapshot};
})();

/* A local preference, shared by the login portal and all three workspaces. */
const Daylight = (() => {
 const html=document.documentElement;
 const key='folio.shan.light';
 let selected, restoreFrame;
 function apply(mode,syncSky){
   if(html.dataset.light===mode)return;
   if(html.dataset.light){
     // Keep transitions off through the first paint without forcing layout.
     cancelAnimationFrame(restoreFrame);
     html.classList.add('changing-light');
     // Keep the sky in sync on the last frame of a reversal, too.
     // A manual sky drag still settles with its own transitions.
     html.classList.toggle('sync-sky',syncSky);
     restoreFrame=requestAnimationFrame(()=>{
       restoreFrame=requestAnimationFrame(()=>html.classList.remove('changing-light','sync-sky'));
     });
   }
   html.dataset.light=mode;
   document.querySelectorAll('.shan-switch').forEach(b=>{
     const night=mode==='night',label=night?'日景':'月夜';
     b.setAttribute('aria-label','切换到'+label);b.title='切换到'+label;
     b.querySelector('b').textContent=label;
     b.querySelector('span').textContent=night?'☀':'☾';
   });
   document.querySelector('meta[name="theme-color"]')?.setAttribute('content',mode==='night'?'#101f2e':'#f6efdf');
   document.dispatchEvent(new Event('shan:light'));
 }
 function light(value,save=false,origin=null){
   const mode=value==='night'?'night':'day';
   if(selected===mode)return;
   // Use the most recent intent even before the browser captures its first frame.
   selected=mode;
   if(save){try{localStorage.setItem(key,mode)}catch(_){/* Session-only when storage is disabled. */}}
   Ink.blendLight(mode,next=>apply(next,!!origin),origin);
 }
 try{light(localStorage.getItem(key))}catch(_){light('day')}
 window.addEventListener('storage',e=>{if(e.key===key||e.key===null)light(e.newValue)});
 const toggle=origin=>light(selected==='night'?'day':'night',true,origin);
 const commitSky=wasNight=>light(wasNight?'day':'night',true);
 document.addEventListener('click',e=>{
   const button=e.target.closest('.shan-switch');
   if(button){toggle(button.querySelector('span'));Ink.switchLight(button)}
   const option=e.target.closest('[data-light-mode]');
   if(option)light(option.dataset.lightMode,true,option);
 });
 let drag=null;
 document.addEventListener('pointerdown',e=>{
   const host=e.target.closest('.folio-atmosphere-host');
   if(!host||drag||e.button!==0||e.target.closest('a,button,select,input,label'))return;
   const scene=host.querySelector('.folio-flight-scene');
   if(!scene)return;
   const r=scene.getBoundingClientRect();
   if(!r.width||!r.height)return;
   const dx=(e.clientX-r.left)/r.width,dy=(e.clientY-r.top)/r.height;
   if(dx<.47||dy<.13||dy>.72)return;
   drag={id:e.pointerId,x:e.clientX,y:e.clientY,scene,host,night:html.dataset.light==='night',amount:0};
   host.setPointerCapture(e.pointerId);
 });
 document.addEventListener('pointermove',e=>{
   if(drag?.id!==e.pointerId)return;
   drag.amount=Math.min(1,Math.abs(e.clientX-drag.x)/Math.min(300,innerWidth*.35));
   drag.scene.style.setProperty('--sky-mix',drag.night?1-drag.amount:drag.amount);
   drag.scene.classList.add('scrub');
 });
 function finish(e){
   if(drag?.id!==e.pointerId)return;
   drag.scene.classList.remove('scrub');
   drag.scene.style.removeProperty('--sky-mix');
   if(e.type==='pointerup'){
     if(drag.amount>=.5)commitSky(drag.night);
     else if(Math.hypot(e.clientX-drag.x,e.clientY-drag.y)<5)toggle({x:drag.x,y:drag.y});
   }
   drag=null;
 }
 for(const event of ['pointerup','pointercancel','lostpointercapture'])document.addEventListener(event,finish);
 document.addEventListener('folio:route-start',()=>{drag=null});
 return {commitSky};
})();
