'use strict';
const $=sel=>document.querySelector(sel);
const icon=id=>`<svg aria-hidden="true"><use href="#${id}"/></svg>`;
const reader=$('#reader'), spread=$('#spread'),info=$('#info');
const minimal=matchMedia('(prefers-reduced-motion:reduce)');
const released=courses.filter(c=>c.score!==null);
const mean=(released.reduce((a,c)=>a+c.score,0)/released.length).toFixed(1);
const score=c=>c.score===null?'未公布':c.score.toFixed(1);
const num=i=>String(i+1).padStart(2,'0');
const volumes=['壹','贰','叁','肆'];
const cloth=['#963721','#24574b','#2a445e','#764927'];
const scenes=['暮山','竹影','潮生','归雁'];
const repeat=(n,f)=>Array.from({length:n},(_,i)=>f(i)).join('');
function etching(i){
 const hills=repeat(22,j=>`<path d="M-20 ${94+j*3.6}Q20 ${94+j*3} 52 ${63+j*3.8}T106 ${60+j*4}Q129 ${83+j*3} 173 ${66+j*4}T260 ${45+j*4}"/>`);
 const bamboo=repeat(4,j=>`<g transform="translate(${j*64-15} ${j%2?32:3}) rotate(${j%2?25:12})">
  <path stroke-width="2.8" d="M40-55v220"/>${repeat(5,k=>`<g transform="translate(40,${k*36-27}) scale(${k%2?1:-1} 1)">
   <path d="M-5 0H4L38-20M20-10l15-19" stroke-width="1.4"/>
   <path fill="currentColor" d="M32-26q6-21 32-24ZM36-20q27-21 50 2Q60-30 36-20M26-14Q54-19 67 6Z M18-9Q39 2 33 28Z"/></g>`)}</g>`);
 const waves=repeat(8,r=>repeat(7,k=>`<path d="M${k*52-60+(r%2)*26} ${99+r*13}a26 26 0 0 1 52 0" stroke-width="1.1" fill="var(--cloth)"/>`+repeat(4,v=>`<path d="M${k*52-55+(r%2)*26+v*5} ${99+r*13}a${21-v*5} ${21-v*5} 0 0 1 ${42-v*10} 0"/>`)));
 const birds=repeat(6,k=>`<path transform="translate(${32+k*30} ${54-29*Math.sin(k*.76)}) rotate(-12)" fill="currentColor" d="M0 0Q8-3 14 3Q20-4 32-2Q21 0 14 7Q8 1 0 0"/>`);
 const moon=`<circle fill="currentColor" cx="${[170,82,124,50][i]}" cy="${[29,64,46,40][i]}" r="${[22,38,40,26][i]}"/>`;
 return `<svg viewBox="0 0 240 144" class="etch" fill="none" stroke="currentColor" stroke-width=".86" aria-hidden="true">${moon}${[hills,bamboo,waves,birds+'<g transform="translate(0,33)">'+hills+'</g>'][i]}</svg>`;
}
const prints=courses.map((_,i)=>etching(i));
function cover(i){
 const c=courses[i];
 return `<span class="cover" style="--cloth:${cloth[i]}">
 <span class="frame"><span class="spine">卷${volumes[i]}　 /　 ${scenes[i]}</span>
 <strong>${c.title.replace('（提高）','<span>（提高）</span>')}</strong><small>${c.code}</small>${prints[i]}</span>
 <span class="gloss"></span></span>`;
}
let filter='all',shown=[],current=0,drag=null,busy=false;
function list(){
 const q=$('input').value.trim().toLowerCase();
 shown=courses.map((c,i)=>i).filter(i=>{
  const c=courses[i];
  return (filter==='all'||filter===(c.score===null?'wait':'pub'))&&(c.title+c.teacher+c.code).toLowerCase().includes(q);
 });
 $('#shelf').innerHTML=shown.map((i,j)=>`<button class="volume" data-i="${i}" style="--j:${j}" aria-label="翻开${courses[i].title}，${score(courses[i])}">
 ${cover(i)}<span class="caption">${courses[i].teacher}老师 <b>${score(courses[i])}</b></span></button>`).join('')||'<div class="empty">没有找到这门课程。 <button data-do="reset">清空筛选</button></div>';
 $('.heading i').textContent=String(shown.length).padStart(2,'0');
 document.querySelectorAll('#filters button').forEach(b=>b.setAttribute('aria-pressed',b.dataset.do===filter));
}
$('input').oninput=list;
$('#shelf').addEventListener('pointermove',e=>{
 const b=e.target.closest('.volume');
 if(!b||minimal.matches||e.pointerType==='touch')return;
 const r=b.getBoundingClientRect(),x=(e.clientX-r.left)/r.width,y=(e.clientY-r.top)/r.height;
 b.style.setProperty('--rx',(y-.5)*-13+'deg');b.style.setProperty('--ry',(x-.5)*19+'deg');
 b.style.setProperty('--shine',x*100+'%');
});
const left=i=>`<div class="leaf left" aria-hidden="true">${cover(i)}</div>`;
function right(i){
 const c=courses[i],published=c.score!==null;
 return `<div class="leaf right">
 <div class="number">卷${volumes[i]}　 /　 ${c.code}</div>
 <h2>${c.title}</h2><p>${c.teacher} 老师　 ·　 2026 秋季学期</p>
 <div class="result">${published?`<span class="points">${score(c)}<small> / 100</small></span><b class="stamp">${c.score>=60?'通过':'未通过'}</b>`:'<span class="pending">成绩尚未公布</span>'}</div>
 <h3>${published?'教师评语':'成绩说明'}</h3><p>${published?(c.feedback||'暂无评语。'):'公布后可在这里查看分数与评语，本课程暂不计入均分。'}</p>
 <div class="folio">学序　 ·　 张伟 <span>—　${num(i)}　—</span></div></div>`;
}
function settle(i){
 current=i;
 spread.innerHTML=left(i)+right(i);
 $('#counter').textContent=`${num(shown.indexOf(i))}　 /　 ${String(shown.length).padStart(2,'0')}`;
 reader.classList.toggle('single',shown.length===1);
 busy=false;
}
const duration=ms=>minimal.matches?0:ms;
async function openBook(i){
 settle(i);
 reader.showModal();
 if(minimal.matches)return;
 busy=true;
 if(matchMedia('(min-width:681px)').matches){
 const origin=$('[data-i="'+i+'"] .cover').getBoundingClientRect();
 const page=spread.querySelector('.left');
 const r=page.getBoundingClientRect(),dx=origin.x+origin.width/2-r.x-r.width/2,dy=origin.y+origin.height/2-r.y-r.height/2;
 const start=`translate(${dx}px,${dy}px) scale(${origin.width/r.width},${origin.height/r.height})`;
 page.animate([{transform:start},{transform:'translate(0,0) scale(1)'}],{duration:580,easing:'cubic-bezier(.18,.78,.22,1)'});
 }
 const sheet=spread.querySelector('.right');
 const frames=matchMedia('(max-width:680px)').matches?
   [{opacity:0,transform:'translateY(-30px)'},{opacity:1,transform:'none'}]:
   [{transform:'rotateY(-108deg)',opacity:0},{transform:'rotateY(-82deg)',opacity:1,offset:.17},{transform:'rotateY(0deg)',opacity:1}];
 await sheet.animate(frames,{duration:570,delay:160,fill:'backwards',easing:'cubic-bezier(.18,.72,.24,1)'}).finished;
 busy=false;
}
function prepare(dir){
 const next=shown[(shown.indexOf(current)+dir+shown.length)%shown.length];
 const small=matchMedia('(max-width:680px)').matches;
 const turn=document.createElement('div');
 turn.className='flip '+(dir===1?'forward':'backward');
 // During a physical page turn the destination is exposed under the moving leaf.
 if(small){
  turn.className='swipe';
  turn.innerHTML=left(current)+right(current);
  spread.innerHTML=left(next)+right(next);
 }else{
  spread.innerHTML=dir===1?left(current)+right(next):left(next)+right(current);
  turn.innerHTML=dir===1?right(current)+left(next):left(current)+right(next);
 }
 turn.setAttribute('aria-hidden','true');
 spread.append(turn);
 const frames=small?[{transform:'none',opacity:1},{transform:`translateX(${-dir*95}%) rotate(${-dir*6}deg)`,opacity:0}]:
  [{transform:'rotateY(0deg)'},{transform:`rotateY(${-dir*86}deg)`,offset:.48},{transform:`rotateY(${-dir*180}deg)`}];
 const animation=turn.animate(frames,{duration:1000,fill:'both'});
 const shadows=small?[]:Array.from(turn.children,leaf=>leaf.animate(
  [{filter:'brightness(1)'},{filter:'brightness(.64)'},{filter:'brightness(1)'}],
  {duration:1000,fill:'both'}));
 for(const a of shadows){a.pause();a.currentTime=0}
 animation.pause();animation.currentTime=0;
 return {dir,next,animation,progress:0,seek(t){for(const a of [animation,...shadows])a.currentTime=t}};
}
async function finishFlip(state,commit){
 busy=true;
 const destination=commit?1:0;
 const from=state.progress;
 const start=performance.now(),length=duration(Math.max(180,Math.abs(destination-from)*610));
 await new Promise(resolve=>{
  function frame(now){
   if(!reader.open||!state.animation.effect.target.isConnected)return resolve();
   const t=length?Math.min(1,Math.max(0,(now-start)/length)):1;
   const ease=t*t*(3-2*t);
   state.seek((from+(destination-from)*ease)*1000);
   if(t<1)requestAnimationFrame(frame);else resolve();
  }
  requestAnimationFrame(frame);
 });
 if(reader.open&&state.animation.effect.target.isConnected)settle(commit?state.next:current);
}
function flip(dir){
 if(busy||drag||shown.length<2)return;
 finishFlip(prepare(dir),true);
}
spread.onpointerdown=e=>{
 if(busy||drag||e.button!==0||shown.length<2)return;
 spread.setPointerCapture(e.pointerId);
 drag={id:e.pointerId,x:e.clientX,at:performance.now()};
};
spread.onpointermove=e=>{
 if(drag?.id!==e.pointerId||minimal.matches)return;
 const dx=drag.x-e.clientX;
 if(!drag.state&&Math.abs(dx)>7)drag.state=prepare(Math.sign(dx));
 const state=drag.state;
 if(state){
  state.progress=Math.max(0,Math.min(1,dx*state.dir/(spread.clientWidth*.69)));
  state.seek(state.progress*1000);
 }
};
function release(e){
 if(drag?.id!==e.pointerId)return;
 const {state,x,at}=drag;drag=null;
 if(state){
  const fast=(x-e.clientX)*state.dir/Math.max(1,performance.now()-at)>.45;
  finishFlip(state,e.type==='pointerup'&&(state.progress>.22||fast));
 }else if(minimal.matches&&e.type==='pointerup'&&Math.abs(x-e.clientX)>38)flip(Math.sign(x-e.clientX));
}
spread.onpointerup=spread.onpointercancel=spread.onlostpointercapture=release;
reader.onclose=()=>{if(!reader.open){drag=null;busy=false;spread.replaceChildren()}};
document.addEventListener('keydown',e=>{
 if(!reader.open)return;
 if(e.key==='ArrowRight')flip(1);
 if(e.key==='ArrowLeft')flip(-1);
});
function show(title,body){
 info.innerHTML=`<div class="top"><h2 id="title">${title}</h2><button data-do="close" aria-label="关闭">${icon('close')}</button></div>${body}`;
 info.showModal();
}
document.addEventListener('click',e=>{
 if(e.target===reader||e.target===info){e.target.close();return}
 const btn=e.target.closest('button');
 if(!btn)return;
 if(btn.dataset.i!==undefined){openBook(+btn.dataset.i);return}
 const action=btn.dataset.do;
 switch(action){
 case 'all':case 'wait':case 'pub':filter=action;list();break;
 case 'reset':filter='all';$('input').value='';list();break;
 case 'read':
  if(!shown.some(i=>courses[i].score!==null)){filter='all';$('input').value='';list()}
  openBook(shown.find(i=>courses[i].score!==null));break;
 case 'prev':flip(-1);break;
 case 'next':flip(1);break;
 case 'close':btn.closest('dialog').close();break;
 case 'light':
  if(btn!==orb||!suppressClick||!e.detail)lightMode(!document.body.classList.contains('dark'));
  break;
 case 'profile':show('学籍信息','<p>张伟　/　2026010101</p><p>2026 计算机应用 1 班</p><p>秋季学期　 ·　 4 门课程</p>');break;
 case 'schedule':show('近期课表',dates.map(([d,w,t,place,k],i)=>`<article><b>${d}　${w}　 ·　 ${i===2?'考试　':''}${courses[k].title}</b><p>${t}　 /　 ${place}</p></article>`).join(''));break;
 case 'scores':show('个人成绩单',`<p>张伟　 ·　 2026010101</p>${courses.map(c=>`<article class="top">${c.title}<b>${score(c)}</b></article>`).join('')}<p>已公布均分　${mean}　 /　 及格线 60 分</p><button class="primary" data-do="print">打印成绩单</button>`);break;
 case 'print':window.print();
 }
});
list();


// Capture the sun so a scrub can finish outside its original hit area.
const orb=$('#orb');
let sunlight=null,suppressClick=false;
function lightMode(dark){
 document.body.classList.toggle('dark',dark);
 landscape.switchTime(dark);
 const btn=$('#light');
 btn.innerHTML=icon(dark?'sun':'moon')+'<span>'+(dark?'日景':'月夜')+'</span>';
 btn.setAttribute('aria-label',dark?'切换到日景':'切换到月夜');
}
orb.onpointerdown=e=>{
 if(sunlight||e.button!==0)return;
 suppressClick=false;
 const dark=document.body.classList.contains('dark');
 sunlight={id:e.pointerId,x:e.clientX,dark,amount:dark?1:0};
 orb.setPointerCapture(e.pointerId);
};
orb.onpointermove=e=>{
 if(sunlight?.id!==e.pointerId)return;
 const dx=Math.abs(e.clientX-sunlight.x);
 if(!suppressClick&&dx<5)return;
 suppressClick=true;
 const t=Math.min(1,dx/Math.min(330,innerWidth*.36));
 sunlight.amount=sunlight.dark?1-t:t;
 document.body.classList.add('scrubbing');
 document.body.style.setProperty('--skyMix',sunlight.amount);
 const dark=sunlight.amount>=.5;
 if(dark!==document.body.classList.contains('dark'))lightMode(dark);
};
orb.onpointerup=orb.onpointercancel=orb.onlostpointercapture=e=>{
 if(sunlight?.id!==e.pointerId)return;
 const dark=e.type==='pointerup'?sunlight.amount>=.5:sunlight.dark;
 sunlight=null;
 document.body.classList.remove('scrubbing');
 document.body.style.removeProperty('--skyMix');
 if(dark!==document.body.classList.contains('dark'))lightMode(dark);
};
