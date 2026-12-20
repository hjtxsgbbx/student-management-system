/* One illustration per chapter. All coordinates are local to the drawing. */
const Chapters = (() => {
  const places = {
    timetable:'bridge', exams:'tower', terms:'hall', staff:'grove', handoff:'bridge',
    directory:'grove', classes:'grove', roster:'grove', notices:'sail', enroll:'sail',
    weights:'tower', attendance:'hall', attempts:'sail', reviews:'bridge',
    security:'hall', alerts:'tower', audit:'tower', transcript:'hall', report:'hall',
    courses:'tower', members:'grove', scores:'bridge'
  };
  const repeat = (length, draw) => Array.from({length}, (_,i)=>draw(i)).join('');

  function pine(x,y,size) {
    return `<g transform="translate(${x} ${y}) scale(${size})" fill="currentColor">
      <path d="M-3 1L1-19 -4-32 0-47 0-66 2-43 -1-32 4-19 2 1Z"/>
      ${repeat(6, i=>`<path transform="translate(0 ${i*7-61}) scale(${(i%2?-1:1)*(.48+.11*i)} .88)"
        d="M0 7Q2 4 12 0L-1 2 -5 0 -1-3 3-3Q7-10 11-5Q13-8 15-5L19-4 18-2 25 0 18 1 16 0 10 2 0 9Z"/>`)}
    </g>`;
  }
  function roof(x,y,k) {
    return `<g transform="translate(${x} ${y}) scale(${k})">
      <path fill="currentColor" d="M-24 1L-21-4H21L24 1V17H-24Z"/>
      <path fill="var(--lantern)" d="M-20 3h7v10h-7zM-9 3H-2v10H-9zM2 3h7v10H2zM13 3h7v10h-7z"/>
      <path d="M-36-9Q-24-3-7-16L0-20 7-16Q24-3 36-9L31-3 21 1H-21L-31-3Z" fill="currentColor" stroke="var(--glint)" stroke-width="1.1"/>
      <path d="M-29-1V13M29-1V13M-30 14H30M0-20V-28" fill="none" stroke="currentColor" stroke-width="2"/>
    </g>`;
  }
  function landmark(place) {
    switch(place) {
      case 'bridge':
        return `<g transform="translate(0 5)">
          <path d="M308 159Q414 67 520 159L517 164H469C448 105 380 105 359 164H309Z" fill="currentColor"/>
          <path d="M310 150Q414 58 518 150M316 155Q414 71 512 155" stroke="var(--glint)" stroke-width="2" fill="none"/>
          ${repeat(19,i=>`<path d="M${315+i*11} ${98+0.005*(i*11-99)**2}v10" stroke="currentColor" stroke-width="3"/>`)}
          <path fill="none" opacity=".5" stroke="var(--glint)" d="M358 159C379 104 449 104 470 159"/>
          ${roof(504,115,.86)}<path d="M480 127h47v20h-47z" fill="currentColor"/>
        </g>`;
      case 'tower':
        return `<path fill="currentColor" d="M443 140h76l-11-16h-54Z"/>
          ${repeat(5,i=>roof(481,52+16*i,.64+.101*i))}
          <path d="M481 13v27" stroke="currentColor" stroke-width="2"/><circle fill="var(--glint)" cx="481" cy="24" r="3"/>`;
      case 'hall':
        return `<g transform="translate(468 107)"><path d="M-72 18h144l19 33h-185Z" fill="currentColor"/>
          ${roof(-53,9,.88)}${roof(53,9,.88)}${roof(0,-12,1.15)}${roof(0,6,1.65)}
          <path d="M-12 20H12L21 45H-21Z" fill="var(--glint)" opacity=".65"/>
          <path d="M-14 26H14M-17 32H17M-19 38H19" stroke="currentColor" stroke-width="2"/></g>`;
      case 'sail':
        return `<g transform="translate(418 162) scale(1.28)" fill="currentColor">
          <path d="M-38-7Q-6 1 46-7L35 3Q-5 7-28 3Z"/><path d="M-4-66V0" stroke="currentColor" stroke-width="2"/>
          <path d="M-6-63Q-32-48-36-11L-6-15ZM0-53Q22-39 24-17L0-13Z" fill="var(--lantern)" stroke="currentColor"/>
          <path d="M-18-52L-6-54M-28-37L-6-41M-33-22L-6-27M0-44L10-42M0-31L21-33M0-22L23-25" stroke="currentColor" opacity=".75"/></g>`;
      default:
        return `${pine(453,144,1.67)}${pine(490,146,1.28)}${pine(518,153,2.1)}${pine(420,153,.9)}${roof(370,134,.72)}`;
    }
  }
  function scene(key) {
    const place = Object.hasOwn(places,key) ? places[key] : 'bridge';
    const sun = {bridge:395,tower:416,grove:396,hall:467,sail:409}[place];
    return `<span class="chapter-art" data-place="${place}" aria-hidden="true">
      <svg viewBox="0 0 640 200" preserveAspectRatio="xMaxYMid slice" focusable="false">
        <g class="far">
          <circle cx="${sun}" cy="85" r="56" fill="var(--sun)"/>
          <g fill="none" stroke="var(--glint)" opacity=".64"><circle cx="${sun}" cy="85" r="64"/>
            <circle cx="${sun}" cy="85" r="73" stroke-dasharray="1 4"/><circle cx="${sun}" cy="85" r="91" opacity=".4"/></g>
          <path d="M31 133 135 58 189 102 267 69 288 74 331 37 360 72 372 74 411 109 483 89 550 48 587 75 625 28 663 51V175H0Z" fill="var(--far)"/>
          <path d="M268 93 331 37 313 76 320 73 285 111ZM507 86 550 48 538 71 545 68 517 100ZM598 62 625 28 615 49Z" fill="var(--glint)" opacity=".55"/>
          <path d="M241 88h126l-33 3H227M425 64h152l-56 3H447M314 55h99l-50 2H306" fill="var(--glint)" opacity=".68"/>
        </g>
        <path class="ridge" d="M-4 99Q76 2 156 100L197 72 223 87 238 78 286 107 301 94 336 120 380 134 410 122 439 130 519 92 539 99 574 79 604 85 642 57V187H-4Z" fill="var(--ridge)"/>
        <path d="M190 112Q278 156 381 148T641 136V210H190Z" fill="var(--lake)"/>
        <g stroke="var(--glint)" stroke-width="1" opacity=".64">
          ${repeat(32,i=>`<path d="M${270+(i*27)%230} ${151+i*19%48}h${8+i*21%45}"/>`)}
        </g>
        <g class="near">${landmark(place)}
          <path d="M-4 104Q90 39 202 115L250 119 286 142 335 152 371 169 300 170 346 178 290 187 316 207H0Z
            M647 62L607 95 572 107 539 134 504 137 468 153 453 166 554 165 500 182 466 187 424 202H650Z" fill="currentColor"/>
          ${pine(298,151,1.07)}${pine(320,155,.66)}${pine(340,161,.35)}
          ${pine(536,143,.69)}${pine(567,128,1.12)}${pine(585,117,.76)}${pine(613,113,1.67)}
          <path d="M247 123l39 21 49 10 28 13M472 154l35-15 33-3 33-27 37-13M478 191l75-20" stroke="var(--glint)" opacity=".7" stroke-width="1.2" fill="none"/>
        </g>
      </svg>
      <span class="cranes">
        <svg viewBox="0 0 640 200" preserveAspectRatio="xMaxYMid slice" focusable="false"
             stroke="currentColor" stroke-linecap="round" fill="none" stroke-width="2">
          <path d="M342 42q8 0 11 6 2-7 10-9M370 30q5-1 8 3 1-4 6-6M375 54q4 0 7 3 3-5 8-6"/>
        </svg>
      </span>
    </span>`;
  }
  // Tables are replaced independently after edits and filters. Reuse their real
  // headings when stacking the records on compact screens.
  function labelTables(view) {
    function label() {
      for (const table of view.querySelectorAll('.edu-table-wrap > table:not(.stackable)')) {
        const headings = table.tHead?.rows[0]?.cells;
        if (!headings || !table.tBodies.length) continue;
        const labels = Array.from(headings, cell => cell.textContent.trim());
        const rows = Array.from(table.tBodies[0].rows);
        if (rows.some(row => row.cells.length !== labels.length)) continue;
        for (const row of rows) {
          Array.from(row.cells).forEach((cell, i) => cell.dataset.label = labels[i]);
        }
        table.classList.add('stackable');
      }
    }
    new MutationObserver(label).observe(view, {childList:true, subtree:true});
    label();
  }
  // Only the illustration moves. Text and action hit areas stay still.
  function bind(shell) {
    const view = shell.querySelector('#campus-view');
    if (view) labelTables(view);
    const shortNames = {'教学概览':'概览','我的课程':'课程','班级目录':'班级','课程与成绩':'成绩','教学历史':'历史','账号与安全':'账号'};
    shell.querySelectorAll('.rail :is(a,button) > span').forEach(label => {
      const name = label.textContent;
      if (!Object.hasOwn(shortNames,name)) return;
      if (!label.parentElement.hasAttribute('aria-label')) label.parentElement.setAttribute('aria-label',name);
      label.dataset.short = shortNames[name];
    });
    const art = shell.querySelector('.chapter-art');
    if (!art) return;
    River.open(art, true);
    const host = art.parentElement;
    const reduce = matchMedia('(prefers-reduced-motion: reduce)');
    host.addEventListener('pointermove', event => {
      if (event.pointerType === 'touch' || reduce.matches || document.documentElement.dataset.motion === 'paused') return;
      const r = host.getBoundingClientRect();
      art.style.setProperty('--look', ((event.clientX - r.left) / r.width - .5) * 14 + 'px');
    }, {passive:true});
    host.addEventListener('pointerleave', () => art.style.removeProperty('--look'));
  }
  return {scene,bind};
})();
