'use strict';
function postcard(i){
 const c=makeCanvas(1080,600),g=c.getContext('2d'),r=randomSource(810+i*40);
 const palette=[
 ['#2f719a','#9fcacf','#ffe5b5','#075569','#122f40','#ec5331'],
 ['#123d58','#467d9a','#efc39e','#354f63','#192a3b','#f95e34'],
 ['#df6545','#ff9867','#ffe4a1','#a34236','#421f38','#ffb833'],
 ['#204a5a','#68a398','#fddfa5','#305142','#122f30','#ebab46']
 ][i];
 const [a,b,d,mid,deep,accent]=palette;
 const rect=(x,y,w,h,col)=>{g.fillStyle=col;g.fillRect(x,y,w,h)};
 const brush=(x,y,radius,col)=>ellipse(g,x,y,radius,radius,col);
 const line=(str,col,w)=>path(g,str,col,w);
 const wash=(y,h,...colors)=>gradient(g.createLinearGradient(0,y,0,h),colors);
 rect(0,0,1080,600,wash(0,430,a,b,d));
 const sun=[[252,174,80],[826,166,92],[609,230,164],[397,152,100]][i];
 brush(...sun,'#fff1bc');
 for(let n=0;n<16;n++){
  const x=r()*1120,y=45+r()*230;
  for(let k=0;k<18;k++)ellipse(g,x+r()*250,y+r()*8,r()*110,1+r()*4,'#fff7dc44');
 }
 function peaks(pts,col){
  let str='M0 600',walk=0,p=1;
  for(let x=0;x<=1080;x+=3){
   if(x>pts[p][0])p++;
   const [l,y]=pts[p-1],[right,end]=pts[p];
   walk=.8*walk+(r()-.5)*6;
   str+='L'+x+' '+(y+(end-y)*(x-l)/(right-l)+walk).toFixed(1);
  }
  path(g,str+'V600Z',col);
 }
 function tree(x,y,h,col){
  rect(x-h*.018,y-h,h*.036,h,col);
  for(let n=0;n<9;n++){
   const w=h*(.04+.016*n),v=y-h+n*h*.09;
   path(g,`M${x} ${v}l${-w} ${h*.21} ${w} ${-h*.04} ${w} ${h*.04}Z`,col);
  }
 }
 function water(y){
  rect(0,y,1080,600-y,wash(y,600,b,mid,deep));
  for(let j=0;j<1620;j++){
   const x=r()*1080,v=y+r()*(600-y);
   rect(x,v,r()*62,1+r()*2,Math.abs(x-sun[0])<r()*170?'#ffedba99':r()>.5?'#fcf8de33':'#05213124');
  }
 }
 if(i===0){
  peaks([[0,290],[184,350],[373,314],[545,351],[794,250],[1080,319]],'#527e89');
  water(356);
  // Lighthouse on a windswept headland
  path(g,'M306 597L482 494 647 463 701 392 850 403 908 341 1080 292V600Z',deep);
  path(g,'M475 502L638 437 682 386 832 381 944 317 888 392 684 465Z','#788647');
  path(g,'M680 390L704 138H751L777 390Z','#fff2cf');
  path(g,'M720 390L733 138H751L777 390Z','#c8b3a1');
  path(g,'M698 205H758L765 264H692Z',accent);
  rect(690,129,76,12,deep);rect(704,88,48,40,deep);rect(711,95,29,29,'#ffd35f');
  path(g,'M693 89L728 59 762 89Z',accent);rect(726,43,3,20,deep);
  for(let v=156;v<357;v+=74)rect(714,v,10,24,deep);
  rect(764,326,94,54,'#fff0c1');path(g,'M754 327L787 296H840L871 327Z',accent);
  for(let j=0;j<240;j++){const x=850+r()*250,y=370+r()*230;brush(x,y,3+r()*11,r()>.38?'#f8af27':'#fe5d2c')}
  path(g,'M118 432L193 428L205 437H131Z M163 423L166 359L136 424ZM172 423L171 380L195 423Z','#fff3d9');
 }else if(i===1){
  peaks([[0,328],[133,285],[428,91],[710,299],[846,237],[1080,352]],'#344f66');
  peaks([[0,333],[132,283],[428,92],[692,282],[950,408],[1080,429]],'#f5e6cd');
  peaks([[0,368],[183,302],[248,244],[278,251],[389,176],[352,231],[465,171],[558,240],[524,200],[774,340],[1080,264]],'#546e80');
  peaks([[0,245],[245,334],[440,391],[734,351],[1080,218]],mid);
  for(let j=0;j<280;j++){
   const x=r()*1100;tree(x,495,64+r()*94+Math.abs(540-x)*.24,deep);
  }
  rect(0,457,1080,143,'#e3e2d2');
  g.save();g.translate(-72,352);g.rotate(.047);
  rect(0,0,865,118,accent);rect(0,14,865,49,'#f0dbad');rect(0,92,865,18,deep);
  path(g,'M864 0q54 7 60 78v36h-60Z',accent);
  rect(870,19,28,39,deep);brush(911,82,7,'#fff4c4');
  for(let k=0;k<12;k++)rect(26+k*70,21,50,33,deep);
  for(let k=0;k<5;k++){rect(k*211,0,5,118,deep);brush(k*190+90,119,16,deep)}
  rect(0,131,1120,10,deep);g.restore();
  for(let x=200;x<1080;x+=342){rect(x,116,7,269,deep);rect(x-27,145,62,5,deep)}
  line('M0 154 Q150 166 200 146Q362 181 542 146Q730 181 884 146 Q1030 179 1120 160',deep,3);
  for(let k=0;k<140;k++)brush(r()*1080,r()*600,r()*2.8,'#fff9ee98');
 }else if(i===2){
  for(let k=0;k<108;k++){
   const x=r()*1100,w=13+r()*55,h=30+r()*128;
   rect(x,446-h,w,h,'#9f4142');
   if(k%4===0)rect(x+w/2,410-h,4,50,'#9f4142');
   for(let j=0;j<25;j++)rect(x+r()*w,446-r()*h,3,3,'#fbc76a');
  }
  water(432);
  for(const x of [212,822]){
   for(let j=0;j<2;j++)rect(x+j*45,114,14,341,deep);
   for(let j=0;j<3;j++)rect(x,128+j*79,56,16,deep);
  }
  const rope='M-10 272Q116 218 237 126Q552 534 851 126Q988 264 1140 279';
  line(rope,deep,7);
  for(let n=0;n<31;n++){
   const t=n/30,y=126+816*t*(1-t);
   rect(237+t*614,y,2,360-y,deep);
  }
  rect(0,356,1080,17,deep);
  for(let j=0;j<48;j++)rect(j*23,352,5,3,'#ffe698');
  for(let k=0;k<23;k++)tree(918+r()*180,610,100+r()*180,deep);
 }else{
  peaks([[0,234],[157,164],[339,270],[742,152],[890,268],[1080,110]],'#618877');
  peaks([[0,146],[307,308],[545,347],[828,233],[1080,99]],mid);
  water(363);
  for(let k=0;k<200;k++){
   const x=r()*1080;
   tree(x,371,18+r()*41+Math.abs(x-550)*.34,deep);
  }
  for(let k=0;k<72;k++)tree(r()*244,628,170+r()*450,deep);
  path(g,'M573 451Q698 476 797 448Q682 511 573 451Z',accent);
  brush(675,412,12,deep);path(g,'M654 462L668 424H685L703 462Z',deep);
  line('M633 411L725 489',deep,5);
  for(let k=0;k<260;k++){
   const x=840+r()*270;ellipse(g,x,556+r()*80,24,5,r()>.42?'#83a948':'#e8a345',r()*3);
  }
 }
 if(i!==1)for(let j=0;j<7;j++){
  g.save();g.translate(300+r()*288,50+r()*108);g.scale(.25+r()*.44,.35+r()*.42);
  path(g,'M-24 -6Q-9 -7 0 2Q10 -8 26 -8Q7 -2 0 8Q-10 -2 -24 -6',deep);g.restore();
 }
 grain(g,29,r);return c;
}
function cinema(signal){
 main.innerHTML=`<div class="film-title"><div><div class="meta">FOLIO PICTURES　 /　 AUTUMN 2026</div><h1>光影档案<span>●</span></h1></div>
 <div><p>张伟　 /　 计算机应用 1 班</p><small>共 04 门课程　 ·　 02 门已公布</small></div></div>
 <section class="film" aria-label="横向拖动胶卷选择课程"><div class="track"></div><div class="finder"></div></section>
 <div class="expose"><div aria-live="polite" class="negative"></div><button class="action" id="develop">冲印成绩</button></div>
 <div class="reel"><div class="frames"></div><p>拖动胶卷或点选底片　 ·　 点击画面冲印</p></div>`;
 const art=courses.map((_,i)=>postcard(i));
 const track=el('.track'),film=el('.film');
 // Cycle through three adjacent copies so wrapping never snaps across the screen.
 let idx=0,target=0,value=0,drag=null,block=false;
 function copies(){
  for(let i=-4;i<=7;i++){
   const j=(i+4)%4;
   const frame=document.createElement('div');frame.className='still';frame.dataset.pos=i;
   const c=makeCanvas(1080,600);c.getContext('2d').drawImage(art[j],0,0);
   frame.append(c);
   const tag=document.createElement('span');tag.textContent='FOLIO   35MM      '+number(j)+'    /    '+courses[j].code;
   frame.append(tag);track.append(frame);
  }
 }
 copies();
 const frames=el('.frames');
 art.forEach((c,i)=>{
  const b=document.createElement('button');b.ariaLabel=courses[i].title;
  b.append(c);b.onclick=()=>go(i);frames.append(b);
 });
 function go(v){
  target=clamp(Math.round(v),-3,6);idx=(target%4+4)%4;
  Array.from(frames.children).forEach((b,i)=>b.setAttribute('aria-pressed',i===idx));
  const c=courses[idx];
  el('.negative').innerHTML=`<div class="meta">NO. ${number(idx)} / ${c.code} · ${c.teacher}老师</div><h2>${c.title}</h2>`;
 }
 function develop(){
  const c=art[idx];
  show(`<div class="proof"><canvas width="1080" height="600"></canvas><small>FOLIO　 /　 35MM　 ·　 ${number(idx)}</small></div><div class="ink">${report(idx,true)}</div>`,'print');
  panel.querySelector('canvas').getContext('2d').drawImage(c,0,0);
 }
 el('#develop').onclick=develop;
 film.onpointerdown=e=>{
  if(e.button||drag)return;
  block=false;
  drag={x:e.clientX,id:e.pointerId,value,dx:0};
  film.setPointerCapture(e.pointerId);
 };
 film.onpointermove=e=>{
  if(drag?.id!==e.pointerId)return;
  const delta=e.clientX-drag.x;
  drag.dx=delta;
  if(Math.abs(delta)>5)block=true;
  value=clamp(drag.value-delta/track.clientWidth,-3.4,6.4);
 };
 film.onpointerup=film.onpointercancel=film.onlostpointercapture=e=>{
  if(drag?.id!==e.pointerId)return;
  if(block){
   const delta=drag.value-value;
   go(Math.abs(delta)>.15&&Math.abs(delta)<.5?Math.round(drag.value)+Math.sign(delta):value);
  }else if(e.type==='pointerup'){
   const x=e.clientX-film.getBoundingClientRect().left-film.clientWidth*.5;
   const offset=Math.round(x/track.clientWidth);
   if(offset)go(target+offset);else develop();
  }
  drag=null;
 };
 window.addEventListener('keydown',e=>{
  if(panel.open||drag)return;
  if(e.key==='ArrowLeft'||e.key==='ArrowRight'){e.preventDefault();go(target+(e.key==='ArrowLeft'?-1:1))}
 },{signal});
 let prev;
 function draw(dt){
  if(!drag){
   value+=(target-value)*(reduced.matches?1:1-Math.exp(-dt*10));
   if(Math.abs(target-value)<.0005){target=value=idx}
  }
  if(prev===value)return;
  prev=value;
  film.style.setProperty('--offset',(-value*track.clientWidth)+'px');
  track.style.transform=`translate3d(${-value*100}%,0,0)`;
  for(const f of track.children){
   const pos=+f.dataset.pos,d=pos-value;
   f.style.left=pos*100+'%';
   f.style.opacity=1-clamp(Math.abs(d))*.57;
   f.firstChild.style.transform=`scale(1.06) translateX(${clamp(-d,-1,1)*2.6}%)`;
  }
 }
 go(0);draw(0);animate(signal,draw);
}
