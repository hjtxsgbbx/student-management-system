/* Folio / 山河学卷. Layered landscape; no business state, media,
   network, scrolling or focus handling. A single demand-driven frame scheduler
   serves visible scenes and transient card springs. */
(() => {
  'use strict';
  if (window.FolioAtmosphere) { window.FolioAtmosphere.refresh(); return; }
  const KEY = 'folio.atmosphere.motion';
  const TAU = Math.PI * 2;
  const selectors = [['.login-left', 'login'], ['#grade-board .intro-line', 'teacher'], ['.student-strip .page-intro', 'student'], ['.edu-hero','campus']];
  const scenes = new Map(), cards = new Map();
  const reduced = window.matchMedia?.('(prefers-reduced-motion: reduce)');
  const fine = window.matchMedia?.('(hover: hover) and (pointer: fine)');
  let preference = 'auto';
  try { if (localStorage.getItem(KEY) === 'paused') preference = 'paused'; } catch (_) { /* Storage is optional. */ }
  let root = null, mutation = null, installed = false, queued = false, routePending = false;
  let covered = false;
  let raf = null, previous = null, elapsed = 0, frames = 0;
  let drawCost = 0, peakCost = 0, quality = 2, slowFrames = 0, lightFrames = 0;
  let policyTimer = 0, policyReduced = Boolean(reduced?.matches);
  const removers = [];
  const clamp = (value, min, max) => Math.min(max, Math.max(min, value));
  const motion = () => preference !== 'paused' && !reduced?.matches;
  const finePointer = () => Boolean(fine?.matches);
  function listen(target, type, fn, options) {
    target.addEventListener(type, fn, options);
    return () => target.removeEventListener(type, fn, options);
  }
  function mediaListen(media, callback) {
    if (!media) return () => {};
    if (media.addEventListener) return listen(media, 'change', callback);
    media.addListener(callback);
    return () => media.removeListener(callback);
  }
  function cancelFrame() {
    if (raf !== null) cancelAnimationFrame(raf);
    raf = null; previous = null;
  }
  // Some embedded Chromium versions update MediaQueryList.matches without
  // delivering change events. Check while painting, then use a low-frequency
  // policy check only while a visible surface is paused. No unchanged
  // policy check repaints a canvas or advances a frame.
  function watchPolicy() {
    if (policyTimer) clearTimeout(policyTimer);
    policyTimer = 0;
    if (!installed || covered || document.hidden || (preference !== 'paused' && !reduced?.matches)) return;
    if (![...scenes.values(), ...cards.values()].some(surface => surface.exposed())) return;
    policyTimer = setTimeout(() => {
      policyTimer = 0;
      if (policyReduced !== Boolean(reduced?.matches)) sync();
      else watchPolicy();
    }, 400);
  }
  function needsFrames() {
    if (!installed || routePending || covered || document.hidden || !motion()) return false;
    return [...scenes.values()].some(scene => scene.active()) || [...cards.values()].some(card => card.active());
  }
  function schedule() {
    if (!needsFrames()) { cancelFrame(); watchPolicy(); return; }
    if (raf === null) raf = requestAnimationFrame(tick);
  }
  function tick(time) {
    raf = null;
    if (policyReduced !== Boolean(reduced?.matches)) { sync(); return; }
    if (!needsFrames()) { previous = null; return; }
    // The display's clock drives motion; a 120Hz panel gets 120 distinct poses.
    // Background suspension never advances the simulation or catches up in bursts.
    const dt = previous === null ? 0 : clamp((time - previous) / 1000, 0, .1);
    previous = time; elapsed += dt;
    const start = performance.now();
    for (const scene of scenes.values()) if (scene.active()) scene.paint(elapsed, dt);
    for (const card of cards.values()) if (card.active()) card.step(dt);
    const cost = performance.now() - start;
    drawCost = drawCost ? drawCost * .9 + cost * .1 : cost;
    peakCost = Math.max(peakCost, cost);
    // Preserve cadence and velocity on slow devices; reduce decorative work first.
    slowFrames = drawCost > 5 ? slowFrames + 1 : 0;
    lightFrames = drawCost < 1.5 ? lightFrames + 1 : 0;
    if (slowFrames >= 24 && quality > 0) { quality -= 1; slowFrames = 0; lightFrames = 0; }
    if (lightFrames >= 240 && quality < 2) { quality += 1; lightFrames = 0; }
    schedule();
  }
  function sync() {
    const changed = policyReduced !== Boolean(reduced?.matches);
    policyReduced = Boolean(reduced?.matches);
    if (changed) document.dispatchEvent?.(new CustomEvent('folio:motion', {detail:preference}));
    watchPolicy();
    for (const scene of scenes.values()) scene.sync();
    if (covered || !motion() || document.hidden || !finePointer()) for (const card of cards.values()) card.reset();
    schedule();
  }
  function setMotion(value) {
    preference = value === 'paused' || value === false ? 'paused' : 'auto';
    try { localStorage.setItem(KEY, preference); } catch (_) { /* Retain preference for this page. */ }
    document.dispatchEvent?.(new CustomEvent('folio:motion', {detail:preference}));
    sync();
  }

  function createScene(host, kind) {
    const wrap = document.createElement('div');
    wrap.className = 'folio-flight-scene';
    wrap.dataset.kind = kind;
    wrap.setAttribute('aria-hidden', 'true');
    wrap.innerHTML = [0,1,2,3].map(i=>`<i class="peak peak-${i}"></i>`).join('')+
      '<canvas class="folio-flight-back" aria-hidden="true"></canvas><canvas class="folio-flight-front" aria-hidden="true"></canvas>' +
      '<div class="folio-flight-fallback" aria-hidden="true"></div>';
    host.classList.add('folio-atmosphere-host');
    host.dataset.atmosphereKind = kind;
    host.append(wrap);
    if (typeof River !== 'undefined') River.mount(wrap, kind === 'campus' ? 0 : 1);
    const canvas = wrap.querySelector('.folio-flight-back'), front = wrap.querySelector('.folio-flight-front');
    let ctx = null, foreground = null;
    try { ctx = canvas.getContext?.('2d', {alpha:true}); foreground = front.getContext?.('2d', {alpha:true}); } catch (_) { /* Decorative fallback remains. */ }
    const lostContexts = new Set();
    let spriteUnavailable = false;
    const usable = () => Boolean(ctx && foreground && !lostContexts.size && !spriteUnavailable);
    let width = 0, height = 0, pixelRatio = 1, visible = true, intersectionVisible = null, dead = false;
    let px = 0, py = 0, tx = 0, ty = 0, measured = false;
    const cleanup = [];
    const low = () => !finePointer() || width < 500;
    const immersive = kind === 'login';
    const start = elapsed;
    let glow = null;
    function exposed() { return !dead && usable() && visible && width > 0 && height > 0 && host.isConnected; }
    function active() { return exposed() && motion() && !document.hidden; }

    function prepareGlow() {
      if (glow || spriteUnavailable) return;
      const image = document.createElement('canvas');
      image.width = image.height = 192;
      let pen;
      try { pen = image.getContext('2d'); } catch (_) { /* Fall through to static artwork. */ }
      if (!pen) { spriteUnavailable = true; return; }
      const light = pen.createRadialGradient(96,96,0,96,96,96);
      light.addColorStop(0,'#fff4badd');
      light.addColorStop(.09,'#ffdf8880');
      light.addColorStop(.35,'#f4c57028');
      light.addColorStop(1,'#f4c57000');
      pen.fillStyle = light; pen.fillRect(0,0,192,192);
      glow = image;
    }

    // Only the sky effects are repainted. The four engraved landscape layers
    // stay on the compositor, so pointer motion never redraws the mountains.
    function paint(time = elapsed, dt = 0) {
      if (covered || document.hidden || dead || !usable() || !width || !height) return;
      const t = time-start;
      if (motion() && !low()) {
        const follow=1-Math.exp(-5*dt);
        px+=(tx-px)*follow; py+=(ty-py)*follow;
      } else { px=0; py=0; }
      wrap.style?.setProperty('--wind-x',px.toFixed(2)+'px');
      wrap.style?.setProperty('--wind-y',py.toFixed(2)+'px');
      for(const c of [ctx,foreground]){
        c.setTransform(pixelRatio,0,0,pixelRatio,0,0);
        c.clearRect(0,0,width,height);
      }
      const night=document.documentElement?.dataset?.light==='night';
      const unit=clamp(width/860,.55,1.18);
      const sign=night?'#fff2d2':'#493625';
      ctx.fillStyle=sign;
      for(let i=0;i<7;i++){
        const x=width*(.54+.085*Math.cos(i*1.4)+.06*Math.sin(.18*t))+px;
        const y=height*(.28+.115*Math.sin(i*2.8)+.035*Math.cos(t+i))+py;
        const wing=6*Math.sin(3.6*t+i);
        ctx.save();ctx.translate(x,y);ctx.scale(unit*(.47+i*.06),unit*(.47+i*.06));
        ctx.beginPath();ctx.moveTo(0,0);ctx.quadraticCurveTo(-6,-wing-4,-16,-wing);
        ctx.quadraticCurveTo(-7,-wing+2,0,3);ctx.quadraticCurveTo(6,-wing-1,15,-wing-4);
        ctx.quadraticCurveTo(6,-wing-4,0,0);ctx.fill();ctx.restore();
      }
      const c=foreground;
      for(let i=0;i<10+quality*4;i++){
        const x=width*((i*.618+2-(t*(.032+i*.0005))%1)%1)+px*1.7;
        const y=height*((i*.413+t*(.075+i*.002))%1)+py+Math.sin(t+i)*7;
        if(night){c.drawImage(glow,x-11,y-11,22,22);continue}
        c.save();c.translate(x,y);c.rotate(i+t*1.4);c.scale(unit*.46,unit*.46);
        c.fillStyle=i%2?'#ac3619bb':'#d887349c';
        c.beginPath();c.moveTo(0,9);c.lineTo(-10,0);c.lineTo(-6,-1);c.lineTo(-8,-8);
        c.lineTo(-3,-5);c.lineTo(0,-13);c.lineTo(3,-5);c.lineTo(10,-8);
        c.lineTo(6,-1);c.lineTo(11,0);c.fill();c.restore();
      }
      frames++;
    }
    function syncState() {
      if (dead) return;
      const system = Boolean(reduced?.matches);
      wrap.dataset.state = !usable() ? 'fallback' : system ? 'reduced' : preference === 'paused' ? 'paused' : document.hidden ? 'hidden' : covered ? 'covered' : !visible || !width || !height ? 'offscreen' : 'running';
      if (!motion() && usable()) paint(elapsed);
    }
    function measure() {
      if (dead) return;
      const rect = wrap.getBoundingClientRect();
      width = Math.max(0, Math.round(rect.width)); height = Math.max(0, Math.round(rect.height));
      const ratio = Math.min(window.devicePixelRatio || 1, low() ? 1.35 : 1.75, 1800 / Math.max(width,1), 1400 / Math.max(height,1));
      pixelRatio = Math.max(.5, ratio);
      for (const target of [canvas, front]) {
        const w = Math.max(1,Math.round(width * pixelRatio)), h = Math.max(1,Math.round(height * pixelRatio));
        if (target.width !== w) target.width = w;
        if (target.height !== h) target.height = h;
      }
      // Geometry cannot detect clipping by scroll containers. Preserve the observer result.
      visible = intersectionVisible !== false && rect.width > 0 && rect.height > 0 && rect.bottom > 0 && rect.top < innerHeight && rect.right > 0 && rect.left < innerWidth;
      measured = true;
      if (usable()) prepareGlow();
      if (motion() && usable()) paint(elapsed);
      syncState(); schedule();
    }
    for (const target of [canvas, front]) {
      cleanup.push(listen(target, 'contextlost', () => {
        if (dead) return;
        // Do not preventDefault: the browser must remain free to restore its context.
        lostContexts.add(target); syncState(); schedule();
      }));
      cleanup.push(listen(target, 'contextrestored', () => {
        if (dead || !lostContexts.delete(target)) return;
        try {
          const restored = target.getContext('2d', {alpha:true});
          if (target === canvas) ctx = restored; else foreground = restored;
        } catch (_) {
          if (target === canvas) ctx = null; else foreground = null;
        }
        if (!lostContexts.size) {
          glow = null; spriteUnavailable = false;
          measure();
        } else { syncState(); schedule(); }
      }));
    }
    if (window.ResizeObserver) {
      const resize = new ResizeObserver(measure); resize.observe(wrap); cleanup.push(() => resize.disconnect());
    } else cleanup.push(listen(window, 'resize', measure, {passive:true}));
    if (window.IntersectionObserver) {
      const intersection = new IntersectionObserver(entries => {
        if (dead) return;
        intersectionVisible = entries[entries.length - 1].isIntersecting;
        visible = intersectionVisible;
        syncState(); schedule();
      }, {threshold:0});
      intersection.observe(wrap); cleanup.push(() => intersection.disconnect());
    } else cleanup.push(listen(document, 'scroll', measure, {passive:true,capture:true}));
    cleanup.push(listen(host, 'pointermove', event => {
      if (!active() || !finePointer() || low() || event.pointerType === 'touch') return;
      const rect = wrap.getBoundingClientRect();
      tx = clamp((event.clientX - rect.left) / Math.max(rect.width,1) - .5,-.5,.5) * 24;
      ty = clamp((event.clientY - rect.top) / Math.max(rect.height,1) - .5,-.5,.5) * 15;
    }, {passive:true}));
    cleanup.push(listen(host, 'pointerleave', () => { tx = 0; ty = 0; }, {passive:true}));
    const api = {active, exposed, paint, measure, sync:syncState, destroy() {
      if (dead) return;
      dead = true; cleanup.forEach(remove => remove());
      wrap.remove(); host.classList.remove('folio-atmosphere-host'); delete host.dataset.atmosphereKind;
      canvas.width = canvas.height = front.width = front.height = 1;
      glow = null; lostContexts.clear();
      ctx = null; foreground = null;
    }};
    // Registration precedes measurement; the shared scheduler sees this scene.
    scenes.set(host, api); measure();
    cleanup.push(listen(document,'shan:light',()=>{if(!motion())paint(elapsed)}));
    if (!measured) syncState();
    return api;
  }

  function createCard(element) {
    const light = document.createElement('span');
    light.className = 'folio-card-light'; light.setAttribute('aria-hidden','true'); element.append(light);
    element.classList.add('folio-atmosphere-card');
    const jacket = element.querySelector('header .etch, .frame .etch');
    let x = 0, y = 0, vx = 0, vy = 0, tx = 0, ty = 0, hovering = false, focused = false, visible = true, dead = false;
    const cleanup = [];
    function eligible() { return !dead && !covered && visible && element.isConnected && motion() && !document.hidden && finePointer() && !focused; }
    function active() { return eligible() && (Math.abs(x - tx) + Math.abs(y - ty) + Math.abs(vx) + Math.abs(vy) > .025); }
    function render() {
      const angle = Math.hypot(x,y);
      element.style.setProperty('--folio-card-rotate', angle > .008 ? `${x / angle} ${y / angle} 0 ${angle}deg` : 'none');
      if (jacket) jacket.style.setProperty('--foil-offset', `${(y*2.2).toFixed(2)}px ${(-x*1.7).toFixed(2)}px`);
      const lit = hovering && eligible();
      element.toggleAttribute('data-lift', lit);
      light.style.opacity = lit ? '.8' : '0';
    }
    function reset() {
      x = y = vx = vy = tx = ty = 0; hovering = false;
      element.removeAttribute('data-lift');
      jacket?.style.removeProperty('--foil-offset');
      element.style.removeProperty('--folio-card-rotate'); light.style.opacity = '0';
    }
    function step(dt) {
      const steps = Math.max(1, Math.ceil(dt * 120));
      const tick = dt / steps;
      for (let i = 0; i < steps; i += 1) {
        vx += ((tx - x) * 320 - vx * 26) * tick;
        vy += ((ty - y) * 320 - vy * 26) * tick;
        x += vx * tick; y += vy * tick;
      }
      if (Math.abs(x - tx) + Math.abs(y - ty) + Math.abs(vx) + Math.abs(vy) <= .025) { x = tx; y = ty; vx = vy = 0; }
      render();
      if (!hovering && !active()) reset();
    }
    function leave() {
      hovering = false; tx = ty = 0; render(); schedule();
    }
    cleanup.push(listen(element, 'pointermove', event => {
      if (!eligible() || event.pointerType === 'touch') return;
      // A move from the artwork onto edit/delete must not move those buttons.
      if (event.target.closest('footer')) { if (hovering) reset(); return; }
      hovering = true;
      const rect = element.getBoundingClientRect();
      const fx = clamp((event.clientX - rect.left) / Math.max(rect.width,1),0,1);
      const fy = clamp((event.clientY - rect.top) / Math.max(rect.height,1),0,1);
      tx = -(fy - .5) * 5; ty = (fx - .5) * 5;
      light.style.setProperty('--folio-light-x', `${fx * 100}%`); light.style.setProperty('--folio-light-y', `${fy * 100}%`);
      if (!element.hasAttribute('data-lift')) render();
      schedule();
    }, {passive:true}));
    cleanup.push(listen(element, 'pointerleave', leave, {passive:true}));
    cleanup.push(listen(element, 'pointercancel', leave, {passive:true}));
    cleanup.push(listen(element, 'focusin', () => { focused = true; reset(); schedule(); }));
    cleanup.push(listen(element, 'focusout', event => { if (!element.contains(event.relatedTarget)) focused = false; }));
    if (window.IntersectionObserver) {
      const io = new IntersectionObserver(entries => {
        visible = entries[entries.length-1].isIntersecting;
        if (!visible) reset(); schedule();
      });
      io.observe(element); cleanup.push(() => io.disconnect());
    }
    const api = {active, exposed:() => !dead && visible && element.isConnected, step, reset, destroy() {
      if (dead) return; dead = true; cleanup.forEach(remove => remove()); reset();
      light.remove(); element.classList.remove('folio-atmosphere-card');
    }};
    cards.set(element, api); return api;
  }

  function clearSurfaces() {
    cancelFrame();
    if (policyTimer) clearTimeout(policyTimer);
    policyTimer = 0;
    scenes.forEach(scene => scene.destroy()); cards.forEach(card => card.destroy());
    scenes.clear(); cards.clear();
  }
  function scan() {
    queued = false;
    if (!installed || routePending || !root?.isConnected) return;
    for (const [host, scene] of scenes) if (!root.contains(host) || !host.querySelector(':scope > .folio-flight-scene')) { scene.destroy(); scenes.delete(host); }
    for (const [element, card] of cards) if (!root.contains(element) || !element.querySelector(':scope > .folio-card-light')) { card.destroy(); cards.delete(element); }
    for (const [selector, kind] of selectors) for (const host of root.querySelectorAll(selector)) if (!scenes.has(host)) createScene(host,kind);
    for (const element of root.querySelectorAll('.course-card, .volume-cover')) if (!cards.has(element)) createCard(element);
    schedule();
  }
  function queueScan() { if (!queued && installed) { queued = true; queueMicrotask(scan); } }
  function refresh() {
    if (!installed) install();
    routePending = false; scan();
  }
  function routeStart() {
    // Freeze the departing landscape for the page snapshot. The next scan
    // disposes its canvases as soon as the original host leaves the DOM.
    routePending = true;
    cancelFrame();
  }
  function install() {
    if (installed) return;
    root = document.getElementById('app');
    if (!root) return;
    installed = true;
    // Modal dialogs can be siblings of #app or disappear with a route.
    // Recheck the whole stack after a batch; never poll the DOM in tick().
    const modal = window.CSS?.supports?.('selector(dialog:modal)') ? 'dialog:modal' : 'dialog[open]';
    covered = Boolean(document.querySelector(modal));
    mutation = new MutationObserver(records => {
      const changes = records.filter(record => record.type === 'childList');
      const dialogChanged = records.some(record => record.type === 'attributes' && record.target.localName === 'dialog') ||
        changes.some(record => [...record.addedNodes,...record.removedNodes].some(node =>
          node.nodeType === 1 && (node.localName === 'dialog' || node.querySelector('dialog[open]'))));
      if (dialogChanged) {
        const next = Boolean(document.querySelector(modal));
        if (covered !== next) { covered = next; sync(); }
      }
      // Ignore mutations generated by our own decoration.
      // A real DOM replacement, even on the same route, is a new mount.
      const external = changes.some(record => root.contains(record.target) && !record.target.closest?.('.folio-flight-scene,.folio-card-light') &&
        [...record.addedNodes,...record.removedNodes].some(node => node.nodeType === 1 && !node.matches?.('.folio-flight-scene,.folio-card-light')));
      if (external) { routePending = false; queueScan(); }
    });
    mutation.observe(document.body, {subtree:true,childList:true,attributeFilter:['open']});
    removers.push(listen(document,'folio:route-start',routeStart));
    removers.push(listen(document,'visibilitychange',sync));
    removers.push(mediaListen(reduced,sync), mediaListen(fine,sync));
    removers.push(listen(window,'resize',() => { scenes.forEach(scene => scene.measure()); schedule(); }, {passive:true}));
    removers.push(listen(window,'storage',event => {
      if (event.key !== KEY) return;
      preference = event.newValue === 'paused' ? 'paused' : 'auto'; sync();
    }));
    scan();
  }
  function destroy() {
    installed = false; queued = false; routePending = false;
    mutation?.disconnect(); mutation = null; covered = false;
    removers.splice(0).forEach(remove => remove()); clearSurfaces(); root = null;
  }
  window.FolioAtmosphere = Object.freeze({refresh,destroy,setMotion,getState:() => ({
    covered,scenes:scenes.size,cards:cards.size,raf:raf !== null,policyTimer:Boolean(policyTimer),frames,elapsed,quality,drawCost,peakCost,motion:motion(),preference,reduced:Boolean(reduced?.matches),finePointer:finePointer()
  })});
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded',install,{once:true});
  else install();
})();
