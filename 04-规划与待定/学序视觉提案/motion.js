'use strict';
const el=s=>document.querySelector(s);
const main=el('main'), panel=el('#panel');
const reduced=matchMedia('(prefers-reduced-motion: reduce)');
const tau=Math.PI*2;
const number=n=>String(n+1).padStart(2,'0');
const clamp=(v,a=0,b=1)=>Math.min(b,Math.max(a,v));
function randomSource(seed){
 return ()=> (seed=(Math.imul(1664525,seed)+1013904223)>>>0)/4294967296;
}
function makeCanvas(w,h){
 const c=document.createElement('canvas');c.width=w;c.height=h;return c;
}
function ellipse(ctx,x,y,rx,ry,paint,a=0){
 ctx.beginPath();ctx.ellipse(x,y,rx,ry,a,0,tau);ctx.fillStyle=paint;ctx.fill();
}
function gradient(g,colors){
 colors.forEach((c,i)=>g.addColorStop(i/(colors.length-1),c));return g;
}
function path(ctx,d,color,width=0){
 const p=new Path2D(d);
 if(width){ctx.strokeStyle=color;ctx.lineWidth=width;ctx.stroke(p)}
 else{ctx.fillStyle=color;ctx.fill(p)}
}
function grain(ctx,amount,rand){
 const {width:w,height:h}=ctx.canvas;
 const img=ctx.getImageData(0,0,w,h),px=img.data;
 for(let i=0;i<px.length;i+=4){
  const n=(rand()-.5)*amount;px[i]+=n;px[i+1]+=n;px[i+2]+=n;
 }
 ctx.putImageData(img,0,0);
}
const score=c=>c.score===null?'未公布':c.score.toFixed(1);
const released=courses.filter(c=>c.score!==null);
const average=(released.reduce((a,c)=>a+c.score,0)/released.length).toFixed(1);
function report(i,heading=false){
 const c=courses[i],pub=c.score!==null;
 return `<div class="metadata">${c.code}　 /　 ${c.teacher}老师</div>
 <h2 ${heading?'id="dialog-title"':''}>${c.title}</h2>
 <div class="result">${pub?`<strong>${score(c)}</strong><span> / 100　 ·　 ${c.score>=60?'通过':'未通过'}</span>`:'<b>成绩尚未公布</b>'}</div>
 <h3>${pub?'教师评语':'成绩说明'}</h3>
 <p>${pub?(c.feedback||'暂无评语。'):'成绩公布后可以在这里查看分数和评语，当前不计入均分。'}</p>`;
}
function show(body,kind=''){
 panel.className=kind;
 panel.innerHTML=`<button class="close" aria-label="关闭" data-action="close">×</button>${body}`;
 panel.showModal();
}
const views={h:sky,i:cinema,j:lotus};
let active,controller;
function mount(){
 panel.close();
 controller?.abort();
 controller=new AbortController();
 const {signal}=controller;
 const key=location.hash.slice(1);
 active=Object.hasOwn(views,key)?key:'h';
 document.body.className=active;
 for(const a of document.querySelectorAll('nav a')){
  if(a.hash==='#'+active){
   a.setAttribute('aria-current','page');document.title='学序 · '+a.querySelector('span').textContent;
  }else a.removeAttribute('aria-current');
 }
 main.replaceChildren();
 window.scrollTo(0,0);
 views[active](signal);
}
function animate(signal,draw){
 let id=0,last=0;
 function run(time){
  if(signal.aborted||document.hidden||panel.open){id=0;return}
  draw(Math.min(0.05,(time-last)/1000));last=time;
  id=requestAnimationFrame(run);
 }
 const wake=()=>{if(!id&&!signal.aborted)id=requestAnimationFrame(run)};
 document.addEventListener('visibilitychange',wake,{signal});
 panel.addEventListener('close',wake,{signal});
 signal.addEventListener('abort',()=>cancelAnimationFrame(id),{once:true});wake();
}
document.addEventListener('click',e=>{
 if(e.target===panel&&e.target.closest('#panel')){
  const b=panel.getBoundingClientRect();
  if(e.clientX<b.left||e.clientX>b.right||e.clientY<b.top||e.clientY>b.bottom)panel.close();
 }
 const action=e.target.closest('[data-action]')?.dataset.action;
 if(action==='close')panel.close();
 if(action==='profile')show('<h2 id="dialog-title">学籍信息</h2><p>张伟　 /　 2026010101</p><p>2026 计算机应用 1 班</p><p>秋季学期　 ·　 学生端示例</p>');
 if(action==='schedule')show(`<h2 id="dialog-title">近期课表</h2>${dates.map(([d,w,t,place,k],i)=>`<article><b>${d}　${w}　 ·　 ${i===2?'考试　':''}${courses[k].title}</b><p>${t}　 /　 ${place}</p></article>`).join('')}`);
 if(action==='grades')show(`<h2 id="dialog-title">张伟的成绩单</h2>${courses.map(c=>`<article>${c.title}<b>${score(c)}</b></article>`).join('')}<p>已公布均分　${average}　 /　 及格线 60 分</p><button class="action" data-action="print">打印成绩单</button>`);
 if(action==='print')window.print();
});
window.addEventListener('hashchange',mount);
mount();
