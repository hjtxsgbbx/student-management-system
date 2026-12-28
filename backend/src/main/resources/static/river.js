/* One motion policy for the long scroll, its chapter vignettes and answer marks.
 * Navigation stays with the router. These animations never delay a write or a click. */
const River = (() => {
  'use strict';
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const enabled = () => document.documentElement.dataset.motion === 'auto'
    && !reduced.matches && !document.hidden && typeof Element.prototype.animate === 'function';
  const running = new Set();
  const easing = 'cubic-bezier(.2,.72,.22,1)';
  function play(element, frames, duration, delay = 0) {
    if (!element || !enabled()) return;
    const player = element.animate(frames, {id:'folio-river', duration, delay, fill:'backwards', easing});
    running.add(player);
    player.oncancel = player.onfinish = () => running.delete(player);
  }
  function stop() {
    for (const player of running) player.cancel();
    running.clear();
  }
  for (const type of ['folio:motion','folio:route-start','visibilitychange']) {
    document.addEventListener(type, stop);
  }
  reduced.addEventListener?.('change',stop);
  window.addEventListener('pagehide',stop);

  // A ragged brush edge moves over the illustration. Text, form fields and
  // the keyboard focus outline stay outside the clip at all times.
  const edge = [0,3,-1,2,-2,4,0,3,-2,1,-1,3,0];
  function mask(at) {
    const points = edge.map((x,i) => (at+x)+'% '+100*i/(edge.length-1)+'%');
    return 'polygon(100% 0,'+points.join(',')+',100% 100%)';
  }
  const layers = [
    ['.river-sun', 0, 57], ['.river-far, .far', 54, 7], ['.river-mid, .ridge', 90, 4],
    ['.river-front, .near', 156, 0], ['.river-flock, .cranes', 360, -42], ['.river-boat', -1140, 0]
  ];
  function open(art, compact = false) {
    if (!enabled()) return;
    const time = compact ? 520 : 1060;
    play(art,[{clipPath:mask(105)},{clipPath:mask(-6)}],time*.81);
    for (const [selector,x,y] of layers) {
      const layer=art.querySelector(selector);
      if (!layer) continue;
      // Unroll full-width mountain layers against the right edge. Sliding the
      // entire canvas past it would enlarge the scrollable area mid-animation.
      if (layer.matches('.river-far,.river-mid,.river-front')) {
        play(layer,[{scale:(1-x/720)+' 1',translate:'0 '+y/4+'%'},{scale:'1 1',translate:'0 0'}],time);
      } else {
        play(layer,[{translate:x/14.4+'% '+y/4+'%'},{translate:'0 0'}],time);
      }
    }
  }
  function mount(host, variant = 1, animate = true) {
    if (!host) return;
    let art;
    try {
      art = RiverArt.create(variant%3);
    } catch (error) {
      // The static daybook/chapter illustrations remain usable without 2D canvas.
      console.warn('长卷画层不可用，保留静态插画。',error);
      return;
    }
    host.querySelector('.river-art')?.remove();
    host.prepend(art);
    host.classList.add('river-host');
    if (animate) open(art);
    return art;
  }
  function wake(host) {
    if (!enabled()) return;
    const wave=host.querySelector('.river-wave');
    play(wave,[{opacity:0,scale:'.32'},{opacity:.97,offset:.28},{opacity:0,scale:'1.4'}],1060);
    play(host.querySelector('.river-boat'),[{rotate:'0deg'},{rotate:'-4deg',offset:.38},{rotate:'0deg'}],620);
  }
  function lesson(root, i, count, navigate, animate) {
    const host=root.querySelector('.ls-panorama');
    if (!host) return;
    const stage=host.querySelector('.ls-landscape');
    mount(stage,i,animate);
    if (animate && enabled()) {
      play(host.querySelector('h1'),[{opacity:.46,translate:'0 8px'},{opacity:1,translate:'0 0'}],380);
    }
    if (count<2) return;
    const possible = delta => i+delta>=0 && i+delta<count;
    host.classList.add('can-pan');
    let drag;
    host.onpointerdown = e => {
      if (!e.isPrimary || e.button!==0 || e.target.closest('a,button,input,select') || root.inert) return;
      drag={id:e.pointerId,x:e.clientX};
      host.setPointerCapture(e.pointerId);
    };
    host.onpointermove = e => {
      if (e.pointerId!==drag?.id || !enabled()) return;
      const dx=e.clientX-drag.x;
      if (!drag.moved && Math.abs(dx)<6) return;
      if (!drag.moved) stop();
      drag.moved=true;
      const delta=possible(-Math.sign(dx)) ? dx : dx*.18;
      stage.style.setProperty('--pan',Math.max(-100,Math.min(100,delta*.38))+'px');
      stage.classList.add('tracking');
    };
    function release(e) {
      if (e.pointerId!==drag?.id) return;
      const dx=e.clientX-drag.x, direction=-Math.sign(dx);
      drag=null;
      stage.classList.remove('tracking');
      stage.style.removeProperty('--pan');
      if (e.type==='pointerup' && !root.inert && Math.abs(dx)>=Math.min(host.clientWidth*.2,96) && possible(direction)) {
        navigate(direction);
      }
    }
    host.onpointerup=host.onpointercancel=host.onlostpointercapture=release;
  }
  function responded(root,box,action,folded) {
    if (!enabled()) return;
    if (action==='FOLD') {
      const frames=[{transform:'perspective(180px) rotate3d(1,1,0,0deg)',opacity:0},
        {transform:'perspective(180px) rotate3d(1,1,0,-180deg)',opacity:1}];
      Ink.cue(box.querySelector('.ls-fold'),folded?frames:frames.reverse(),270,'fold');
      return;
    }
    if (action!=='ANSWER' && action!=='REVISIT') return;
    const panel=action==='REVISIT'?box.querySelector('.ls-revisit'):box;
    const note=panel?.querySelector('.ls-feedback');
    play(note,[{opacity:.32,translate:'0 6px'},{opacity:1,translate:'0 0'}],285);
    if (!note?.classList.contains('ls-correct')) return;
    wake(root);
    note.querySelectorAll('.ls-stamp > *').forEach((path,i)=>{
      play(path,[{strokeDashoffset:1},{strokeDashoffset:0}],i?260:395,i*155);
    });
  }
  return {mount,open,wake,lesson,responded};
})();
