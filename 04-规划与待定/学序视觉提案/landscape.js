'use strict';
const landscape=(()=>{
 const host=document.getElementById('land');
 const reduce=matchMedia('(prefers-reduced-motion: reduce)');
 const TAU=Math.PI*2;
 let seed=86,ctx,night=false;
 const rand=()=> (seed=(Math.imul(1664525,seed)+1013904223)>>>0)/4294967296;
 const tone=(a,b)=>night?b:a;
 function dot(x,y,r,color,ry=r){
  ctx.fillStyle=color;ctx.beginPath();ctx.ellipse(x,y,r,ry,0,0,TAU);ctx.fill();
 }
 function rect(x,y,w,h,color){ctx.fillStyle=color;ctx.fillRect(x,y,w,h)}
 function stroke(d,color,width=1){
  ctx.strokeStyle=color;ctx.lineWidth=width;ctx.stroke(new Path2D(d));
 }
 function shape(d,color){ctx.fillStyle=color;ctx.fill(new Path2D(d))}
 function fade(x,y,u,v,...colors){
  const grad=ctx.createLinearGradient(x,y,u,v);
  colors.forEach((col,i)=>grad.addColorStop(i/(colors.length-1),col));return grad;
 }
 function canvas(parent,w,h,scale){
  const c=document.createElement('canvas');parent.append(c);c.width=w*scale;c.height=h*scale;
  ctx=c.getContext('2d');ctx.scale(scale,scale);return c;
 }
 function sky(){
  rect(0,0,1600,550,fade(0,0,0,550,...(night?['#0a1b30','#23415b','#53667b','#14283a']:['#f5eedc','#f8eacf','#f1d5af','#e5cfaa'])));
  if(night){
   for(let i=0;i<580;i++)dot(rand()*1600,rand()*380,rand()*.96,'#fff5cfb0');
  }
  seed=637;
  const x=1100,y=219;
  const g=ctx.createRadialGradient(x,y,80,x,y,295);
  g.addColorStop(0,tone('#f7945555','#bdd8ff55'));g.addColorStop(1,'#ffe8a500');
  rect(800,0,600,540,g);
  dot(x,y,133,fade(0,90,0,342,tone('#b92f1f','#fff4cb'),tone('#ed7853','#e4dbc0')));
  ctx.save();ctx.beginPath();ctx.arc(x,y,133,0,TAU);ctx.clip();
  for(let i=0;i<8300;i++)dot(x-134+rand()*268,y-134+rand()*268,.4+rand()*.9,rand()>.5?'#fff8cc30':'#3c110c18');
  ctx.restore();
  for(const r of [154,158,205]){
   ctx.beginPath();ctx.arc(x,y,r,0,TAU);ctx.strokeStyle=tone('#ab6a3266','#fad99f4d');ctx.lineWidth=.8;ctx.stroke();
  }
  for(let i=0;i<110;i++){
   const x=rand()*1700,y=80+rand()*240;
   rect(x,y,rand()*190,.3+rand(),tone('#fff9dc77','#f4cc8b26'));
  }
 }
 function pine(x,y,h,col){
  ctx.save();ctx.translate(x,y);ctx.scale(h/80,h/80);
  shape('M-1.4 1 L0 -82 1.6 1Z',col);
  for(let i=0;i<15;i++){
   const a=-81+i*4,w=(3+i*.94)*(.65+rand()*.7);
   shape(`M0 ${a}l${-w} 11 5 -1 -3 4 7 -3 5 2 ${w-14} -2 ${w} 2Z`,col);
  }
  ctx.restore();
 }
 function ridge(points,color,fog,trees=0){
  let p=1,walk=0;
  const ridge=new Path2D();ridge.moveTo(-5,438);
  for(let x=0;x<=1600;x++){
   if(x>points[p][0])p++;
   const [start,a]=points[p-1],[end,b]=points[p];
   const t=(x-start)/(end-start);
   walk=.91*walk+(rand()-.5)*4;
   const y=a+(b-a)*t+walk+Math.cos(x/17)*5+Math.sin(x/8)*2;
   ridge.lineTo(x,y);
   if(trees&&rand()<.39)pine(x,y+7,(9+rand()*trees),color);
  }
  ridge.lineTo(1600,440);ridge.closePath();ctx.fillStyle=color;ctx.fill(ridge);
  ctx.save();ctx.clip(ridge);
  for(let i=0;i<4100;i++){
   const x=rand()*1610,y=rand()*285+140,h=rand()*70;
   stroke(`M${x} ${y}l${-h*.51} ${h}`,rand()>.53?'#11190c12':'#ffe4ac15',rand()*1.7);
  }
  rect(0,140,1600,301,fade(0,250,0,440,'#ffffff00',fog));ctx.restore();
 }
 function mountains(){
  const fog=tone('#f3dfc3','#456076');
  ridge([[0,305],[113,300],[420,394],[600,287],[683,215],[752,271],[889,150],[948,220],[1001,200],[1093,300],[1346,161],[1423,197],[1520,120],[1600,156]],tone('#aaa490','#475874'),fog);
  ridge([[0,309],[365,415],[636,388],[710,311],[785,267],[825,291],[949,220],[1020,315],[1121,341],[1235,222],[1300,247],[1424,162],[1480,197],[1600,132]],tone('#797f71','#263e55'),fog,10);
  ridge([[0,340],[200,417],[537,443],[770,370],[869,317],[925,337],[1001,302],[1240,379],[1385,251],[1437,291],[1600,180]],tone('#455a54','#142f43'),fog,26);
  rect(0,431,1600,122,fade(0,431,0,550,tone('#f2dfbf','#58748b'),tone('#90a399','#112937')));
  for(let i=0;i<1550;i++){
   let x=rand()*1600,y=431+rand()*120;
   rect(x,y,rand()*65,rand()*1.3,Math.abs(x-1080)<rand()*120?'#fff1b6bf':rand()>.5?'#fdf4de65':'#223f3e26');
  }
  shape('M758 470q38 8 77-1l-14 8h-46z M786 468q1-20 17-5v8h-17z',tone('#373735','#071b26'));
  stroke('M782 454l-12 28 M782 472v-14',tone('#373735','#071b26'),1.8);
  dot(782,456,2,tone('#373735','#071b26'));
 }
 function tower(x,y,size){
  ctx.save();ctx.translate(x,y);ctx.scale(size,size);
  const ink=tone('#322c26','#101621'),wood=tone('#6d3b28','#202331'),light=tone('#e9b779','#ffbf5b');
  stroke('M0 -226v96',ink,2);
  for(let i=0;i<8;i++)dot(0,-216+i*4,1.9+i*.65,ink,1.8);
  for(let j=0;j<5;j++){
   ctx.save();ctx.translate(0,-150+34*j);ctx.scale(.65+.11*j,1);
   rect(-39,0,78,38,ink);rect(-38,4,76,22,wood);
   for(let i=-4;i<=4;i++){
    rect(i*8-2,7,4.1,12,light);rect(i*8-.5,7,.9,12,ink);
    rect(i*8-3,12,6,.8,ink);
   }
   for(let i=-3;i<=3;i++)rect(i*15-1.4,0,2.8,32,ink);
   for(let i=-12;i<=12;i++)rect(i*4,20,1,7,ink);
   rect(-51,20,102,1.4,ink);rect(-49,26,98,3,ink);
   const h=j===0?-36:-19;
   const roof=`M-75 -13Q-66 0 -41 -6L0 ${h}L41 -6Q66 0 75 -13Q67 4 42 4H-42Q-67 4 -75 -13Z`;
   shape(roof,ink);stroke(roof,ink,1.8);
   for(let k=-15;k<=15;k++)stroke(`M${k*2.3} ${h+(Math.abs(k)/15)*(-5-h)}L${k*3.6} 0`,'#dda76577',.8);
   stroke('M-72 -9Q-65 1 -39 1H39Q65 1 72 -9','#eac88aaa',1.1);
   for(let s of [-1,1]){
    rect(s*68,-6,1,11,ink);dot(s*68,5,2.3,light,3);
   }
   ctx.restore();
  }
  ctx.restore();
 }
 function island(){
  const ink=tone('#233b36','#0b1a24');
  tower(1202,366,1.08);tower(1447,341,.55);
  for(let i=0;i<460;i++){
   const x=950+rand()*710;
   const y=454-Math.min(135,(x-930)*.365)+11*Math.sin(x/35);
   const h=(12+rand()*(x>1310?102:47))*Math.min(1,(x-925)/250);
   pine(x,y,h,ink);
   if(i%3===0){
    const red=tone(i%2?'#ad4925':'#cc722c','#564944');
    for(let j=0;j<36;j++)dot(x+rand()*28,y-9-rand()*h*.5,rand()*4,red,rand()*3);
   }
  }
  shape('M856 456L953 440 973 424 1020 421 1080 390 1125 395 1195 366 1245 361 1280 340 1312 348 1390 311 1600 301V558L1424 526 1350 481 1268 473 1235 454Z',ink);
  for(let i=0;i<2500;i++){
   const x=960+rand()*650,y=455-Math.min(110,(x-955)*.35)+rand()*95;
   if(y<450||x>1280)rect(x,y,rand()*7,.8,tone('#efc28244','#acb7ca24'));
  }
  for(let i=0;i<320;i++)rect(902+rand()*478,451+rand()*54,rand()*60,rand()*2,ink+'66');
  for(let i=0;i<100;i++)pine(1410+rand()*210,500,50+rand()*215,ink);
 }
 function maple(x,y,s,angle,col){
  ctx.save();ctx.translate(x,y);ctx.rotate(angle);ctx.scale(s,s);
  shape('M0 6L-8 7 -7 4 -14 -1 -7 -1 -10 -10 -3 -6 0 -16 3 -6 10 -10 7 -1 14 -1 7 4 8 7 1 6 0 12Z',col);
  stroke('M0 8v-20M0 5l9-6M0 4l-9-6','#ffe48360',.6);ctx.restore();
 }
 function branch(){
  ctx.translate(54,72);
  const ink=tone('#312c23','#0b1822');
  shape('M1620 36Q1461 110 1340 56Q1486 93 1620 0Z',ink);
  stroke('M1620 28Q1525 154 1374 143L1305 167M1537 101Q1489 168 1495 250M1430 141l-71-52M1433 144l-57 56',ink,5);
  for(let i=0;i<90;i++){
   const x=1350+rand()*286,y=rand()*123+45+(x-1450)*.11;
   const b=x>1490?125:140;
   stroke(`M${x+35} ${b}L${x} ${y}`,ink,1.1);
   for(let j=0;j<9;j++)maple(x-26+rand()*54,y+rand()*56-25,.2+rand()*.68,rand()*5,tone(['#bc4822','#a4371a','#d2682c','#712a19','#e38c3d'][j%5],['#182532','#223745','#6b4130'][j%3]));
  }
 }


 const planes=[];
 for(const paint of [sky,mountains,island,branch]){
  const layer=document.createElement('div');host.append(layer);planes.push(layer);
  for(const dark of [false,true]){
   night=dark;seed=861;
   canvas(layer,1600,550,1.25);
   paint();
  }
 }
 // A single tiled grain layer keeps the sky, paper and cloth on the same stock.
 const texture=document.createElement('canvas');texture.width=texture.height=180;
 const pen=texture.getContext('2d'),noise=pen.createImageData(180,180);
 for(let i=0;i<noise.data.length;i+=4){
  const level=rand()*255;
  noise.data.set([level,level,level,21],i);
 }
 pen.putImageData(noise,0,0);
 document.body.style.setProperty('--grain','url('+texture.toDataURL()+')');
 const air=canvas(host,1600,550,1.25);
 const leaves=Array.from({length:23},()=>({x:rand()*1750,y:rand()*600,k:rand(),u:rand()*TAU}));
 const cursor={x:0,y:0},pos={x:0,y:0};
 let t=0,last=0,id=0,visible=true,wind=0;
 function flight(){
  ctx.clearRect(0,0,1600,550);
  for(let i=0;i<9;i++){
   const a=i*1.39;
   const x=850+Math.sin(t*.075)*142+Math.cos(a)*95+i*9;
   const y=168+Math.sin(a*2)*41+Math.sin(t*.84+i)*6;
   const wing=9*Math.sin(t*3.7+a);
   ctx.save();ctx.translate(x,y);ctx.scale(.58+i*.065,.58+i*.065);ctx.rotate(Math.cos(a)*.28);
   shape(`M0 0 Q-6 ${-wing-4} -18 ${-wing} Q-8 ${-wing+3} 0 4 Q7 ${-wing-2} 16 ${-wing-4} Q6 ${-wing-5} 0 0`,night?'#d5d8cf':'#332e24');
   ctx.restore();
  }
  for(const l of leaves){
   const x=l.x+Math.cos(t*1.1+l.u)*32,y=l.y+Math.sin(t*.67+l.u)*19;
   if(night){
    dot(x,y,2.6+l.k,'#fac56a25');dot(x,y,1+l.k,'#ffe3a4');
   }else{
    maple(x,y,.26+.54*l.k,t*1.4+l.u,l.k>.5?'#b23d1dce':'#d9802aa6');
   }
  }
 }
 function tick(now){
  id=0;
  const dt=Math.min((now-last)/1000,.045);last=now;
  if(!reduce.matches){
   t+=dt;
   for(const l of leaves){
    l.y+=dt*(18+32*l.k);l.x-=dt*(32+34*l.k+wind);
    if(l.y>585||l.x<-25){l.y=-25;l.x=660+rand()*1220}
   }
   wind*=Math.exp(-dt*3);
   const ease=1-Math.exp(-dt*5.4);
   pos.x+=(cursor.x-pos.x)*ease;pos.y+=(cursor.y-pos.y)*ease;
  }else{pos.x=pos.y=0}
  [...planes,air].forEach((layer,i)=>{
   const z=[5,12,20,34,40][i];
   layer.style.transform=`translate3d(${-pos.x*z}px,${-pos.y*z*.38}px,0)`;
  });
  flight();
  if(!reduce.matches)resume();
 }
 function resume(){
  if(!id&&visible&&!document.hidden&&!document.querySelector('dialog[open]'))id=requestAnimationFrame(tick);
 }
 document.addEventListener('pointermove',e=>{
  if(e.pointerType==='touch')return;
  cursor.x=e.clientX/innerWidth*2-1;cursor.y=e.clientY/innerHeight*2-1;
  wind=Math.min(150,wind+Math.abs(e.movementX)*.08);
 });
 document.documentElement.addEventListener('pointerleave',()=>{cursor.x=cursor.y=0});
 new IntersectionObserver(entries=>{visible=entries[0].isIntersecting;resume()}).observe(host);
 document.addEventListener('visibilitychange',resume);
 document.addEventListener('close',resume,true);
 reduce.addEventListener('change',resume);
 night=false;resume();
 return {switchTime(dark){night=dark;wind=420;resume()}};
})();

