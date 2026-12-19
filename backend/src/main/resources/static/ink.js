/* Local visual cues. No requests, saved data or extra navigation. */
const Ink = (() => {
  'use strict';
  const html = document.documentElement;
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const active = () => html.dataset.motion === 'auto' && !reduced.matches &&
    !document.hidden && typeof Element.prototype.animate === 'function';
  const ease = 'cubic-bezier(.2,.72,.26,1)';
  const animations = new Set();
  function play(el, frames, duration) {
    const player = el.animate(frames, {duration, easing:ease});
    animations.add(player);
    player.onfinish = player.oncancel = () => animations.delete(player);
    return player;
  }

  // Reveal the live page through the old snapshot. A second click reverses
  // the same expanding circle without flashing either endpoint.
  let blend;
  function resetBlend() {
    blend = null;
    html.classList.remove('blending-light','live-light');
    html.style.removeProperty('--light-origin');
  }
  function blendLight(mode, apply, origin) {
    if (!origin || !active() || !document.startViewTransition || !CSS.registerProperty ||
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
  }
  document.addEventListener('visibilitychange', clear);
  document.addEventListener('folio:route-start', clear);
  document.addEventListener('folio:motion', clear);
  reduced.addEventListener?.('change', clear);

  // Follow a selected book across a sort. Measure only the cards near the
  // viewport and leave the actual DOM order to the existing list renderer.
  function rearrange(host, paint) {
    if (!active() || !host || host.querySelectorAll('.course-card,[data-order]').length > 60) return paint();
    function visible() {
      const items = new Map();
      for (const el of host.querySelectorAll('.course-card,[data-order]:not([hidden])')) {
        const r = el.getBoundingClientRect();
        if (r.width && r.bottom > 0 && r.top < innerHeight) items.set(el.dataset.volume ?? el.dataset.order, {el, r});
      }
      return items;
    }
    const before = visible();
    paint();
    for (const [id, {el, r}] of visible()) {
      const old = before.get(id)?.r;
      if (!old || (r.x === old.x && r.y === old.y)) continue;
      play(el, [{translate:`${old.x - r.x}px ${old.y - r.y}px`}, {translate:'0 0'}], 390);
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
  return {rearrange, blendLight, switchLight, gauge};
})();
