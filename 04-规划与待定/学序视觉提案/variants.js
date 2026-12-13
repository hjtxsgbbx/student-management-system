'use strict';

// D — a desk vignette in warm gouache colors
function sketch(){
 const stack=(x,y,width,tint)=>`<g transform="translate(${x} ${y})">
   <rect x="4" y="2" width="${width-8}" height="21" rx="8" fill="#f7e7cb"/>
   <path d="M${width} 0H14Q0 0 0 12T14 24H${width}" stroke="${tint}" fill="none" stroke-width="5"/>
   <path d="M8 1h24v22H8Q-3 10 8 1" fill="${tint}" stroke="none"/>
   <path d="M43 8h${width*.6}M62 14h${width*.55}" stroke="#cbab82" stroke-width="1.5"/>
 </g>`;
 return `<svg viewBox="0 0 510 345" class="studio" aria-hidden="true" fill="none" stroke="#493b30" stroke-width="3.6" stroke-linejoin="round" stroke-linecap="round">
 <path d="M65 307C21 246 89 197 89 131 89 -3 279 -19 345 52S490 90 486 213Q484 289 427 307Z" fill="#f6ddaf" stroke="none"/>
 <circle cx="219" cy="104" r="56" fill="#fff6d7" stroke="none"/>
 <ellipse cx="251" cy="308" rx="232" ry="14" fill="#79533d" opacity=".17" stroke="none"/>
 <g transform="translate(407 84)">
 <path d="M11 150Q-8 58 -58 31M10 145Q-1 80 41 0M9 135Q22 89 65 80"/>
 <g fill="#6d9166"><path d="M0 100Q-24 81 -76 82Q-53 128 0 100M-18 70Q-8 22 -32 0Q-48 44 -18 70M-43 45Q-43 14 -85 16Q-77 48 -43 45M16 74Q37 31 74 32Q65 69 16 74M15 57Q-2 37 11 7Q27 27 15 57"/><path d="M23 105Q58 63 84 81Q69 118 23 105M27 28Q20 -6 51 -21Q65 12 27 28" fill="#a5b772"/></g>
 <path d="M-33 134L-24 209Q-18 218 33 214L49 134Z" fill="#c96a40"/><rect x="-38" y="129" width="93" height="19" rx="4" fill="#ef9462"/>
 <path d="M-16 161l5 38" stroke="#ffd39e" stroke-width="5"/>
 </g>
 ${stack(125,282,256,'#bb5c3c')}${stack(145,255,224,'#5c8767')}${stack(117,228,245,'#ce9f42')}
 <path d="M185 258v40l11-7 11 7v-40" fill="#e17b48" stroke-width="2"/>
 <g fill="#e7954c">
 <path d="M201 226C234 99 354 119 358 195Q360 226 331 226Z"/>
 <path class="tail" d="M322 209q51-12 56 22t-24 33q-28-6-9-24q14 3 12-4t-34-5q-23-10-1-22" />
 <path d="M136 164L142 115Q146 109 182 142Q211 131 238 143Q272 118 275 125L274 171C296 251 84 251 136 164Z"/>
 <path d="M147 219c-18 5-19 20 0 20h20q19-2 6-19M255 216q-22 9 0 20h26q15-8-2-19"/>
 </g>
 <path fill="#fbc1a2" stroke="none" d="M143 154l5-26 19 17M248 148l20-14-2 25"/>
 <path d="M191 141l4 15 5-17 7 23 5-23 6 16 5-16M282 147l10 25 4-26M309 149l11 21-1-19" fill="#a5582c" stroke="none"/>
 <path d="M160 211Q172 180 202 181T247 213Q201 243 160 211" fill="#fff3dc" stroke="none"/>
 <path d="M159 180q9 10 20 0M226 180q9 10 19 0M191 201q7 5 12-3 5 8 11 3M199 192h8l-4 4Z"/>
 <path d="M155 194l-33-6M154 201l-30 5M251 195l32-7M252 201l30 4" stroke-width="2"/>
 <g transform="translate(12 230)">
 <path d="M32 10Q0-5 2 26Q3 48 33 43" fill="none" stroke-width="10"/><path d="M32 10Q0-5 2 26Q3 48 33 43" stroke="#fdf5e3" stroke-width="5"/>
 <path d="M20 0h82Q104 78 65 78T20 0" fill="#fff9e9"/><ellipse cx="61" cy="0" rx="41" ry="8" fill="#965338"/>
 <path d="M62 34c-14-20-29 2 0 17 27-17 13-37 0-17" stroke="none" fill="#cc6043"/>
 <g class="steam" stroke="#9a7754"><path d="M55-18c-18-15 16-23 0-40M71-19q-7-7 2-19"/></g>
 </g>
 <g class="snooze" fill="#805835" stroke="none" font-family="Georgia" font-weight="bold">
 <text x="248" y="112" font-size="24">z</text><text x="267" y="93" font-size="32">z</text><text x="287" y="67" font-size="37">Z</text></g>
 <path d="M71 116v28m-13-13h26M375 31v24m-11-12h22" stroke="#bb6527" stroke-width="5"/>
 </svg>`;
}

// E — successive ink washes along a lake
function lake(){
 const r=seed(386);
 function ridge(base,amplitude,tone,phase){
   let noise=0,line='';
   for(let x=-5;x<=1010;x+=2){
     noise=.82*noise+4*(r()-.5);
     const y=base+noise+amplitude*(.63*Math.sin(x/82+phase)+.22*Math.sin(x/30)+.12*Math.sin(x/14+phase)+.04*Math.cos(x*.6));
     line+='L'+x+' '+y.toFixed(1);
   }
   return `<path fill="${tone}" d="M-5 215${line}V218H-5Z"/>`;
 }
 function pine(x,y,h){
  return `<g transform="translate(${x} ${y}) scale(${h/80})" fill="#1b5049"><path d="M0 1l1-82 2 82Z"/>
    ${repeat(19,i=>`<path d="M1 ${-80+i*3.5}l${(i%2?-1:1)*(3+i*r())} ${6+r()*6}L1 ${-68+i*3.5}Z"/>`)}</g>`;
 }
 return `<svg viewBox="0 0 1000 260" class="lake" aria-hidden="true" preserveAspectRatio="xMaxYMax meet">
 <defs>
 <linearGradient id="fog" x2="0" y2="1"><stop stop-color="#f4f8f6" stop-opacity="0"/><stop offset="1" stop-color="#f4f8f6"/></linearGradient>
 <linearGradient id="west"><stop stop-color="#f4f8f6"/><stop offset=".45" stop-color="#f4f8f6" stop-opacity="0"/></linearGradient>
 </defs>
 <circle cx="616" cy="75" r="44" fill="#e8936e" class="redsun"/>
 ${ridge(110,59,'#a1bfb6',.65)}<rect width="1000" y="55" height="115" fill="url(#fog)"/>
 ${ridge(145,55,'#679b92',1.24)}<rect width="1000" y="82" height="133" fill="url(#fog)"/>
 ${ridge(185,33,'#39796f',3)}<rect width="1000" y="143" height="90" fill="url(#fog)"/>
 <path d="M0 217H1000V260H0Z" fill="#c2dcd5"/>
 ${repeat(115,()=>`<path stroke="#f5f9f6" stroke-opacity=".74" d="M${r()*1000} ${217+r()*43}h${r()*110}"/>`)}
 ${repeat(70,()=>{const x=740+265*r();return pine(x,229-(x-740)*.21,7+(x-728)*r()*.31)})}
 <path fill="#1b5049" d="M669 234Q795 231 1000 163V239Z"/>
 <g fill="#163e37" transform="translate(545 228)"><path d="M-35 0q26 5 63-1l-11 6h-41Z"/><circle cy="-14" r="3"/><path d="M-5 0l3-12h4L6 0Z"/><path d="M-11-17L19 8" stroke="#163e37" stroke-width="1.7"/></g>
 <g class="flock" fill="none" stroke="#234741" stroke-width="1.9">${repeat(6,i=>`<path transform="translate(${427+i*25} ${32+r()*32}) scale(${.44+r()*.61})" d="M-12 0Q-4 0 0 6Q4-1 13-3"/>`)}</g>
 <rect width="1000" height="260" fill="url(#west)"/></svg>`;
}

// F — a die-cut record sleeve
function vinyl(){
 return `<svg viewBox="0 0 540 360" class="vinyl" aria-hidden="true">
 <path d="M0 209L107 58L216 209L108 355Z" fill="#e0ff42" stroke="#191815" stroke-width="4"/>
 <g class="disc">
 <circle cx="310" cy="180" r="171" fill="#171716"/>
 ${repeat(28,i=>`<circle cx="310" cy="180" r="${70+i*3.45}" fill="none" stroke="${i%6?'#42413e':'#72716d'}" stroke-width=".95"/>`)}
 <path fill="#fff" opacity=".16" d="M310 180L149 140Q161 92 198 59ZM310 180L470 220Q460 268 422 302Z"/>
 <circle cx="310" cy="180" r="65" fill="#c4b4ff"/>
 <path id="sleeve-type" d="M310 180m-47 0a47 47 0 1 1 94 0a47 47 0 1 1-94 0" fill="none"/>
 <text font-family="Arial" font-size="13" font-weight="900" letter-spacing="1.55"><textPath href="#sleeve-type">FOLIO　 ✦　 CAMPUS　 ✦　 2026　 ✦　 </textPath></text>
 <circle cx="310" cy="180" r="12" fill="#151515"/></g>
 <g fill="#fff5e9" stroke="#171716" stroke-width="4">
 <path d="M119 1Q126 72 190 74Q129 81 119 148Q108 82 47 74Q110 66 119 1Z"/>
 <path d="M464 168Q474 226 527 232Q470 240 464 296Q455 240 401 232Q456 223 464 168Z"/>
 </g>
 <g transform="translate(140 271) rotate(-14)">
 <circle r="58" fill="#fdda39" stroke="#171716" stroke-width="5"/>
 <path d="M-22 -25v17M17-25v17M-35 6C-23 43 23 43 35 6" stroke="#171716" stroke-width="9" stroke-linecap="round" fill="none"/>
 </g></svg>`;
}


const reviewed=new Set();
let selectedCode='DB-201';
function extraBoard(){
 const head=`<header class="newhead">${logo}${nav()}${me()}</header>`;
 const results=`<div class="heading"><h2>${mode==='d'?'课程清单':mode==='f'?'本学期曲目':'课程成绩'}</h2>${actions()}</div>${tabs()}<div id="rows"></div>`;
 if(mode==='d'){
   return `<div class="wrap diary">${head}
    <div class="notebook"><div class="spiral" aria-hidden="true">${repeat(14,()=>'<i></i>')}</div>
    <aside class="memo"><div class="semester">2026　/　秋季学期</div>
    <h1>张伟的学习手账</h1>${sketch()}
    <div class="postit"><h3>${icon('calendar-days')} 下一堂课</h3>${timeline(1)}</div>
    </aside>
    <section class="pages">${results}
    <div class="footnote"><span>已公布 <b>2 / 4</b>　 均分 <b>21.0</b></span><span id="review-count"></span></div>
    </section></div></div>`;
 }
 if(mode==='e'){
  return `<div class="estate"><div class="wrap">${head}</div>
   <section class="vista hero"><div class="wrap">${lake()}<div class="copy">
    <div class="kicker">二〇二六　 /　 秋季学期</div><h1>学业概览</h1>
    <p>张伟　 ·　 计算机应用 1 班</p></div></div></section>
   <div class="wrap workspace"><section class="ledger">${results}</section>
   <aside id="detail" aria-live="polite"></aside></div></div>`;
 }
 return `<div class="wrap fm">${head}
  <section class="cover hero">${vinyl()}
  <div class="copy"><div class="catalog">FOLIO 　 ✳ 　 VOL. 26　 /　 FALL</div>
  <h1>学期唱片<span>。</span></h1>
  <div class="ticker"><b>张伟</b>　 /　 计算机应用 1 班</div></div></section>
  <div class="fm-columns"><section>${results}</section>
  <aside><article class="broadcast"><h3>本期成绩 <span>ON RECORD</span></h3>
  <div><span>已公布</span><b>02 <small>/ 04</small></b></div>
  <div><span>均分</span><b>21.0</b></div>${btn('sheet','完整成绩单','arrow-up-right')}</article>
  <article class="onair"><h3>下一堂课 <span>UP NEXT</span></h3>${timeline(1)}</article></aside></div></div>`;
}

function updateNotes(){
 main.querySelector('#review-count').textContent=`已读 ${reviewed.size} / 2 份成绩`;
 courses.forEach((course,index)=>{
   const row=main.querySelector('.cl'+index);
   if(row&&reviewed.has(course.code)){
     row.classList.add('read');
     row.querySelector('.status').textContent='未通过 · 已读';
   }
 });
}
function reviewButton(course){
 return `<button data-act="review-${course.code}" aria-pressed="${reviewed.has(course.code)}">${reviewed.has(course.code)?'取消已读':'标为已读'}</button>`;
}
function setDetail(course,scroll){
 const panel=main.querySelector('#detail');
 if(course)selectedCode=course.code;
 main.querySelectorAll('.row').forEach(row=>{
   const selected=course===courses[Number(row.dataset.act.slice(-1))];
   row.setAttribute('aria-pressed',selected);
 });
 panel.innerHTML=course?`<section class="reading"><div class="kicker">课程详情　 /　 ${course.code}</div><h2>${course.title}</h2>
 <div class="mentor">任课教师　 ${course.teacher}</div>
 <div class="scoreline"><strong>${course.score===null?'—':course.score.toFixed(1)}</strong><span>${course.score===null?'尚未公布':'未通过　 /　 100 分制'}</span></div>
 <h3>教师评语</h3><p>${course.feedback||(course.score===null?'等待教师公布成绩。':'暂无评语。')}</p>
 ${btn('sheet','查看完整成绩单','arrow-up-right')}</section>`:'';
 if(scroll&&window.matchMedia('(max-width: 850px)').matches)panel.scrollIntoView({block:'start'});
}

