'use strict';
function sky(signal){
 main.innerHTML=`<canvas class="universe" aria-hidden="true"></canvas>
 <section class="atlas">
  <div class="observations" aria-live="polite"></div>
  <div class="chart" aria-label="拖动星盘旋转，点选行星查看课程">
   <div class="dial"></div>
   <div class="sun"></div>
   ${courses.map((c,i)=>`<button class="planet" data-star="${i}" aria-label="查看${c.title}"><span>${number(i)}　${c.code}</span></button>`).join('')}
   <div class="hint">拖动星盘旋转　 ·　 点选行星查分</div>
  </div>
 </section>`;
 const chart=el('.chart'),info=el('.observations');
 const nodes=Array.from(chart.querySelectorAll('.planet'));
 const rand=randomSource(750);
 const values=Float32Array.from({length:65536},rand);
 function noise(x,y){
  const ix=Math.floor(x),iy=Math.floor(y);
  let u=x-ix,v=y-iy;
  u=u*u*(3-2*u);v=v*v*(3-2*v);
  const k=ix+iy*256;
  return ((1-u)*values[k&65535]+u*values[(k+1)&65535])*(1-v)+((1-u)*values[(k+256)&65535]+u*values[(k+257)&65535])*v;
 }
 function fbm(x,y){
  let out=0;
  for(let scale=.55;scale>.018;scale*=.53){out+=noise(x,y)*scale;x=x*2.14+10;y=y*2.06-8}
  return out;
 }
 const sky=el('.universe');sky.width=1740;sky.height=1050;
 const s=sky.getContext('2d');
 const haze=s.createImageData(sky.width,sky.height);
 for(let y=0,k=0;y<sky.height;y++){
  for(let x=0;x<sky.width;x++,k+=4){
   const a=x/350,b=y/330,n=fbm(a,b);
   const d=(y+x*.52-1140)/320+n*1.85-1;
   const light=Math.exp(-d*d*2.6)*Math.pow(n,3.6)*2.7;
   const edge=rand()*5;
   haze.data[k]=7+edge+light*102;
   haze.data[k+1]=14+edge+light*90;
   haze.data[k+2]=26+edge+light*85;
   haze.data[k+3]=255;
  }
 }
 s.putImageData(haze,0,0);
 for(let i=0;i<5200;i++){
  const x=rand()*1740,y=rand()*1050,r=rand()**6*1.4+.2;
  ellipse(s,x,y,r,r,'rgba(248,231,201,'+(rand()*.69+.15)+')');
  if(i%92===0){
   path(s,`M${x-6} ${y}h12M${x} ${y-6}v12`,'#fff2d0aa',.7);
   ellipse(s,x,y,10,10,gradient(s.createRadialGradient(x,y,1,x,y,10),['#ffebac70','#ffda9000']));
  }
 }
 const plate=makeCanvas(1300,1300),p=plate.getContext('2d');
 el('.dial').append(plate);p.translate(650,650);
 for(const radius of [155,184,291,296,396,486,570,578,611]){
  p.beginPath();p.arc(0,0,radius,0,tau);p.strokeStyle='#eec57a80';p.lineWidth=radius<500?1:1.5;p.stroke();
 }
 for(let i=0;i<360;i++){
  p.rotate(tau/360);
  const h=i%30===0?30:i%5===0?17:7;
  path(p,`M0 -609v${h}`,'#f2cc88bb',i%5===0?2:1);
  if(i%30===0){
   p.fillStyle='#f9dfaa';p.font='24px Georgia';p.textAlign='center';
   p.fillText(String(i)+'°',0,-622);
   path(p,'M0 -570L7 -555 0 -540 -7 -555Z','#f3cf87');
   path(p,'M0 -540V-200','#fff4bd38',1);
  }
 }
 for(let i=0;i<75;i++){
  const r=200+rand()*360,a=rand()*tau;
  ellipse(p,r*Math.cos(a),r*Math.sin(a),1.6,1.6,'#ffe5b8');
 }
 function globe(i){
  const size=i<0?320:436;
  const c=makeCanvas(size,size),g=c.getContext('2d'),img=g.createImageData(size,size);
  const base=[[121,194,232],[241,116,66],[230,176,99],[135,221,195]][i]||[255,184,74];
  for(let y=0,k=0;y<size;y++){
   for(let x=0;x<size;x++,k+=4){
    const u=x*2/size-1,v=y*2/size-1,z2=1-u*u-v*v;
    if(z2<0)continue;
    const z=Math.sqrt(z2),a=u*3+z*1.3,b=v*4+z*.4;
    const n=fbm(a,b);
    const clouds=fbm(a+n*2,b+n*1.6);
    const swirls=noise(a*.5,b*6+clouds*3);
    let t=i===2||i===3?.34*clouds+.55*swirls+.22*noise(a,b*21):clouds;
    const light=i<0?1:clamp(-u*.69-v*.55+z*.49,.04,1);
    for(let j=0;j<3;j++){
     img.data[k+j]=i<0?base[j]*(.8+n*.45)+clouds*66-z*24+rand()*20:
       (base[j]*(.49+t*.86)+Math.max(0,t-.58)*315)*(light**.74)+((1-z)**5)*(80+light*105)+rand()*6;
    }
    img.data[k+3]=255;
   }
  }
  g.putImageData(img,0,0);return c;
 }
 el('.sun').append(globe(-1));
 nodes.forEach((b,i)=>b.append(globe(i)));
 let target=0,angle=0,velocity=0,drag=null,selected=-1,skip=false,focus=0;
 const start=[-2.35,-.69,.76,2.56],radii=[.31,.38,.34,.365];
 function overview(){
  info.innerHTML=`<div class="meta">FOLIO　 /　 OBSERVATORY</div><h1>星象台</h1>
   <p>张伟　 ·　 2026 秋季学期</p>
   <div class="index">${courses.map((c,i)=>`<button data-star="${i}"><i>${number(i)}</i><span>${c.title}</span><b>${score(c)}</b></button>`).join('')}</div>
   <div class="legend">已公布　${released.length} / 4<span></span>均分　${average}</div>`;
 }
 function select(i){
  selected=selected===i?-1:i;
  chart.classList.toggle('zoomed',selected>=0);
  chart.querySelector('.hint').textContent=selected<0?'拖动星盘旋转　 ·　 点选行星查分':'点选其他行星切换　 ·　 轻触空白返回';
  if(innerWidth<851&&window.scrollY>info.offsetTop-160)info.scrollIntoView({block:'nearest'});
  if(selected<0){overview();return}
  velocity=0;
  const shift=Math.atan2(Math.sin(-start[i]-target),Math.cos(-start[i]-target));
  target+=shift;
  info.innerHTML=`<div class="reading">${report(i)}<button class="action" data-star="-1">返回星图</button></div>`;
 }
 overview();
 main.onclick=e=>{
  const btn=e.target.closest('[data-star]');
  if(btn&&(!skip||!e.detail||!chart.contains(btn)))select(Number(btn.dataset.star));
 };
 signal.addEventListener('abort',()=>{main.onclick=null},{once:true});
 function phase(e){
  const b=chart.getBoundingClientRect();return Math.atan2(e.clientY-b.top-b.height/2,e.clientX-b.left-b.width/2);
 }
 chart.onpointerdown=e=>{
  if(e.button||drag)return;
  skip=false;drag={id:e.pointerId,last:phase(e),dist:0};velocity=0;
  e.target.setPointerCapture(e.pointerId);
 };
 chart.onpointermove=e=>{
  if(e.pointerId!==drag?.id||selected>=0)return;
  const now=phase(e),d=now-drag.last;
  const delta=Math.atan2(Math.sin(d),Math.cos(d));
  drag.last=now;drag.dist+=Math.abs(delta);
  if(drag.dist>.035)skip=true;
  target+=delta;velocity=clamp(delta,-.06,.06);
 };
 chart.onpointerup=chart.onpointercancel=chart.onlostpointercapture=e=>{if(e.pointerId===drag?.id)drag=null};
 chart.onclick=e=>{if(selected>=0&&!e.target.closest('[data-star]'))select(-1)};
 window.addEventListener('keydown',e=>{
  if(panel.open)return;
  if(e.key==='Escape'&&selected>=0)select(-1);
  if(['ArrowRight','ArrowLeft'].includes(e.key)){
   const dir=e.key==='ArrowRight'?1:-1;
   if(selected<0)target+=dir*.45;else select((selected+dir+4)%4);
  }
 },{signal});
 const dial=el('.dial');
 function draw(dt){
  if(!drag&&selected<0&&!reduced.matches){
   target+=dt*(.012+velocity*42);velocity*=Math.exp(-dt*5);
  }
  const step=reduced.matches?1:1-Math.exp(-dt*8);
  angle+=(target-angle)*step;focus+=((selected>=0?1:0)-focus)*step;
  dial.style.transform='rotate('+angle+'rad)';
  nodes.forEach((b,i)=>{
   const highlight=i===selected?focus:0;
   const r=radii[i]*100*(1-highlight),t=start[i]+angle;
   const x=Math.cos(t)*r,y=Math.sin(t)*r;
   b.style.left=50+x+'%';b.style.top=50+y+'%';
   b.firstChild.style.translate=(x*-.48)+'% 0';
   b.firstChild.classList.toggle('above',y>28);
   b.style.transform=`translate(-50%,-50%) scale(${1+highlight*(i===2?1.55:2.38)})`;
   b.classList.toggle('chosen',i===selected);
  });
 }
 draw(1);animate(signal,draw);
}
