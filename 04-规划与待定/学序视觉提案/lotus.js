'use strict';
function lotus(signal){
 main.innerHTML=`<section class="pool">
 <canvas id="bed" aria-hidden="true"></canvas><canvas id="life" aria-hidden="true"></canvas>
 <div class="poem"><div class="meta">二〇二六　 ·　 秋</div><h1>莲池游记</h1><p>张伟　 /　 已公布 2 门成绩</p></div>
 ${courses.map((c,i)=>`<button class="flower bud${i}" data-lotus="${i}"><span class="petals"></span><span class="lotus-label"><strong>${c.title}</strong><small>${c.code}　 /　 ${score(c)}</small></span></button>`).join('')}
 <div class="hint">轻触水面引鱼　 ·　 点开莲花查看评语</div></section>`;
 const pool=el('.pool'),bed=el('#bed'),life=el('#life');
 const g=bed.getContext('2d'),water=life.getContext('2d');
 const buds=Array.from(pool.querySelectorAll('.flower'));
 const rand=randomSource(352);
 buds.forEach((b,i)=>{
  const petals=b.firstChild;
  for(let j=0;j<21;j++){
   const leaf=document.createElement('i');leaf.style.setProperty('--a',((j%7)*360/7+j*.9+Math.floor(j/7)*17)+'deg');
   leaf.style.setProperty('--k',1.02-.21*Math.floor(j/7));petals.append(leaf);
  }
  b.onclick=()=>{
   b.classList.add('bloom');
   const r=petals.getBoundingClientRect(),zone=pool.getBoundingClientRect();
   attract(r.left+r.width/2-zone.left,r.top+r.height/2-zone.top);
   show(`<div class="lotus-print">${petals.outerHTML}</div>${report(i,true)}`,'lotus-note');
   panel.addEventListener('close',()=>b.classList.remove('bloom'),{once:true});
  };
 });
 function pad(x,y,size,rot){
  g.save();g.translate(x,y);g.rotate(rot);g.scale(size/90,size/90);
  g.shadowColor='#062f33aa';g.shadowOffsetY=13;g.shadowBlur=13;
  const leaf=new Path2D();
  leaf.moveTo(0,0);
  for(let j=0;j<151;j++){
   const angle=.17+(tau-.34)*j/150,r=88+Math.sin(7*angle+rot)*3+Math.cos(13*angle)*1.9;
   leaf.lineTo(Math.cos(angle)*r,Math.sin(angle)*r*.86);
  }
  leaf.closePath();
  g.fillStyle=gradient(g.createRadialGradient(8,6,1,0,0,94),rand()>.48?['#7d9b4d','#4e8859','#285e4b','#75a264']:['#9caf53','#769746','#4b7b4c','#aec773']);
  g.fill(leaf);g.shadowColor='transparent';g.clip(leaf);
  for(let j=0;j<31;j++){
   g.save();g.rotate(j*tau/31);
   path(g,'M0 0Q36 -6 98 3','#d9e49e60',.84);
   for(let v=22;v<95;v+=8)path(g,`M${v} -2l19 11`,'#d9e49e41',.5);
   g.restore();
  }
  for(let j=0;j<6;j++){
   const u=rand()*114-57,v=rand()*105-52,r=1+rand()*4;
   ellipse(g,u,v,r,r,'#184e4c77');ellipse(g,u,v-1,r*.83,r*.83,'#d6fee969');ellipse(g,u-1,v-2,r*.38,r*.38,'#fff');
  }
  g.restore();
 }
 let w,h,time=0,goal=null,rings=[];
 const fish=Array.from({length:6},(_,i)=>({x:[.13,.75,.59,.33,.88,.48][i],y:[.46,.46,.79,.29,.82,.1][i],angle:i*1.74+.75,speed:23+i*3,trail:[]}));
 function resize(){
  const r=randomSource(654),scale=Math.min(1.5,window.devicePixelRatio);
  w=pool.clientWidth;h=pool.clientHeight;
  for(const c of [life,bed]){c.width=w*scale;c.height=h*scale;c.getContext('2d').scale(scale,scale)}
  const base=gradient(g.createRadialGradient(w*.51,h*.34,0,w*.49,h*.45,w*.77),['#d9e8cc','#8ec7af','#3c948d','#164e58']);
  g.fillStyle=base;g.fillRect(0,0,w,h);
  for(let i=0;i<240;i++){
   const x=w*r(),y=h*r(),radius=25+r()*118;
   ellipse(g,x,y,radius,radius,gradient(g.createRadialGradient(x,y,0,x,y,radius),[i%2?'#fffacb18':'#034e5620','#8bfed800']));
  }
  for(let j=0;j<230;j++){
   const x=w*r(),y=h*r(),length=18+r()*146;
   path(g,`M${x} ${y}q${length/3} -9 ${length} 2`,'#f1ffe92c',r()*2);
  }
  for(let k=0;k<4;k++){
   const ox=k%2?w:0,oy=k>1?h:0;
   for(let j=0;j<16;j++){
    const t=r()*tau,d=r()*Math.min(w*.24,h*.36);
    pad(ox+d*Math.cos(t),oy+d*Math.sin(t),(.38+r()*.85)*Math.min(w*.075,96),t);
   }
  }
  grain(g,13,r);
  for(const f of fish)f.trail=[];
 }
 const observer=new ResizeObserver(resize);
 observer.observe(pool);signal.addEventListener('abort',()=>observer.disconnect(),{once:true});
 function attract(x,y){
  goal={x,y,until:time+4};
  rings.push({x,y,birth:time});if(rings.length>8)rings.shift();
 }
 pool.onpointerdown=e=>{
  const r=pool.getBoundingClientRect();
  if(!e.target.closest('button'))attract(e.clientX-r.left,e.clientY-r.top);
 };
 pool.onpointermove=e=>{
  if(e.buttons&&e.target===life){
   const r=pool.getBoundingClientRect();goal={x:e.clientX-r.left,y:e.clientY-r.top,until:time+3};
  }
 };
 function swim(f,i,dt){
  const size=Math.min(w<680?w*.228:w*.12,176)*(1-.065*(i%4));
  let x=f.x*w,y=f.y*h;
  const near=goal&&time<goal.until;
  const dx=(near?goal.x:w*.5)-x,dy=(near?goal.y:h*.5)-y;
  const edge=Math.min(x,w-x,y,h-y);
  const heading=near||edge<size*.6?Math.atan2(dy,dx):f.angle+.43*Math.sin(time*.87+i*5);
  const delta=Math.atan2(Math.sin(heading-f.angle),Math.cos(heading-f.angle));
  f.angle+=clamp(delta,-1.4,1.4)*dt*(near?2.5:1.5);
  const step=dt*f.speed*(near?2.4:1)*(w<680?.6:1);
  x+=Math.cos(f.angle)*step;y+=Math.sin(f.angle)*step;f.x=x/w;f.y=y/h;
  const parts=f.trail,unit=size/23;
  parts[0]={x,y,theta:f.angle};
  for(let j=1;j<=24;j++){
   const prev=parts[j-1],old=parts[j];
   const theta=old?Math.atan2(prev.y-old.y,prev.x-old.x):f.angle;
   parts[j]={x:prev.x-unit*Math.cos(theta),y:prev.y-unit*Math.sin(theta),theta};
  }
  function position(j){
   const p=parts[j],k=j/24,osc=Math.sin(time*4-j*.28+i);
   const bend=osc*unit*(k*k*3.2+.15);
   return [p.x-Math.sin(p.theta)*bend,p.y+Math.cos(p.theta)*bend,p.theta];
  }
  const colors=['#f5ede0','#ef7134','#fff1dd','#ffc455','#f4ebdb','#efeadb'];
  const markings=['#cf401d','#faab51','#282a24','#e4982a','#db5a21','#e24521'];
  const [tx,ty,ta]=position(21);
  water.save();water.translate(tx,ty);water.rotate(ta+Math.sin(time*4+i)*.37);water.scale(unit,unit);
  path(water,'M2 0Q-1 -3 -6 -4Q-5 -1 -3 0Q-5 2 -6 4Q-1 3 2 0','#fff3dfac');
  water.restore();
  for(const side of [1,-1]){
   const [ax,ay,aa]=position(6);
   water.save();water.translate(ax,ay);water.rotate(aa);water.scale(unit,unit*side);
   path(water,'M1 1Q2 6 -4 5Q-4 3 -2 2Z','#fcf0dabe');
   water.restore();
  }
  water.beginPath();
  for(let j=21;j>=0;j--){
   const [x,y,a]=position(j),radius=unit*(.55+2.5*Math.sin(.35+j*.128)*(1-j*.026));
   water.moveTo(x+6,y+10);
   water.ellipse(x+6,y+10,unit*2.2,radius*1.07,a,0,tau);
  }
  water.fillStyle='#003b493d';water.fill();
  for(let j=21;j>=0;j--){
   const [x,y,a]=position(j),radius=unit*(.55+2.5*Math.sin(.35+j*.128)*(1-j*.026));
   ellipse(water,x,y,unit*2.2,radius,colors[i],a);
  }
  for(let j=0;j<5;j++){
   const [x,y,a]=position([1,5,7,12,16][j]),d=Math.sin(i+j*8)*unit*.7;
   ellipse(water,x-d*Math.sin(a),y+d*Math.cos(a),unit*(j===4?1:1.65),unit*(j===4?.74:1.32),j===2&&i===2?'#d04b21':markings[i],a+j*.13);
  }
  for(let j=2;j<=16;j++){
   const [x,y,a]=position(j);
   water.save();water.translate(x,y);water.rotate(a);water.scale(unit,unit);
   for(let row=-1;row<=1;row++){
    water.beginPath();
    water.arc((row===0?.4:0),row*.93,.68,2.3,4.1);
    water.strokeStyle='#a658203d';water.lineWidth=.065;water.stroke();
   }
   water.restore();
  }
  const [hx,hy,ha]=position(0);
  for(const side of [1,-1])ellipse(water,hx-side*Math.sin(ha)*unit*1.25,hy+side*Math.cos(ha)*unit*1.25,unit*.27,unit*.29,'#192a24');
 }
 let still=false;
 animate(signal,dt=>{
  if(!w)return;
  if(reduced.matches&&still&&fish[0].trail.length)return;
  still=reduced.matches;
  time+=dt;water.clearRect(0,0,w,h);
  fish.forEach((f,i)=>swim(f,i,dt));
  for(let k=0;k<75;k++){
   const x=(k*.618%1)*w+Math.sin(time*.44+k)*12,y=(k*.311%1)*h+Math.cos(time*.23+k)*20;
   ellipse(water,x,y,1.5+1.3*Math.sin(k+time*1.8),1.3,'#fffedeae');
  }
  for(const wave of rings){
   const age=time-wave.birth;
   for(let j=0;j<3;j++){
    const t=age-j*.21;
    if(t<0||t>2)continue;
    water.beginPath();water.ellipse(wave.x,wave.y,8+t*87,5+t*62,0,0,tau);
    water.lineWidth=2;water.strokeStyle='rgba(244,255,234,'+(.8-.4*t)+')';water.stroke();
   }
  }
 });
}
