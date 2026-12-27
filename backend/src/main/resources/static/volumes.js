/* Course covers and the page-turn reader use only the authenticated, visible rows. */
const Volumes=(()=>{
 'use strict';
 const quiet=()=>document.documentElement.dataset.motion==='paused' || document.hidden || matchMedia('(prefers-reduced-motion: reduce)').matches;
 const duration=ms=>quiet()?0:ms;
 // The printed volume number belongs to the full shelf. Only the navigation
 // counter below the book follows the currently filtered reading order.
 function volumeLabel(index){
   const n=index+1, digits='零壹贰叁肆伍陆柒捌玖';
   if(n<10)return '卷'+digits[n];
   if(n>=100)return '卷'+n;
   return '卷'+(n<20?'':digits[Math.floor(n/10)])+'拾'+(n%10?digits[n%10]:'');
 }
 const {jacketArt} = CourseArt;
 function jacket(c,index) {
   const art=jacketArt(c);
   return `<span class="cover" style="--cloth:${art.color}"><span class="frame"><span class="spine">${volumeLabel(index)}　 /　 ${art.scene}</span>
     <strong>${esc(c.name)}</strong><small>${esc(c.code)}</small>${art.print}</span></span>`;
 }
 function cover(c,index){
   return `<button type="button" class="volume-cover" data-jacket="${index}" title="${esc(c.name)}" aria-label="翻阅${esc(c.name)}">${jacket(c,index)}</button>`;
 }
 // The same spine anchors a temporary title spread and the live grade reader.
 // Keep the link native. Rendering and network requests run during the turn.
 function canOpen() {
   return !quiet() && !document.hidden && !matchMedia('(prefers-reduced-motion: reduce)').matches &&
     typeof Element.prototype.animate === 'function';
 }

 // The same jacket is used at both ends of a route. Keep the live reader
 // separate: only a student opening a book actually needs a modal.
 function heading(course,detail){
   const art=jacketArt(course);
   return `<header class="bound-heading" data-motif="${art.motif}" style="--cloth:${art.color}">
     <div class="binding-art" aria-hidden="true"><div class="binding-hills"></div>${art.print}</div>
     <div class="binding-code">${glyph('book-open')}${esc(course.code)}</div>
     <h1${course.name.length>22?' data-long':''}>${esc(course.name)}</h1><p>${esc(detail)}</p>
     <span class="binding-seal" aria-hidden="true">${art.scene}</span>
   </header>`;
 }

 let flight=null, bookmark=null;
 const glide='cubic-bezier(.28,.68,.22,1)';
 function measure(el){
   const title=el.querySelector('h1,h3,.frame strong,.queue-name strong,[data-choose] b,.row-link,.grow')||el;
   const box=el.getBoundingClientRect(), text=title.getBoundingClientRect();
   return {box,x:text.left-box.left,y:text.top-box.top,width:text.width,size:parseFloat(getComputedStyle(title).fontSize)};
 }
 function place(node,box){
   Object.assign(node.style,{left:box.left+'px',top:box.top+'px',width:box.width+'px',height:box.height+'px'});
 }
 function begin(source,course,route,reverse=false){
   flight?.finish();
   const from=measure(source);
   if(!from.box.width || from.box.bottom<0 || from.box.top>=innerHeight)return;
   const layer=document.createElement('div');
   layer.className='course-flight';
   layer.setAttribute('aria-hidden','true');
   layer.inert=true;
   const compact=source.matches('.board-queue a');
   const art=compact ? {color:'var(--jade)',print:''} : jacketArt(course);
   layer.style.setProperty('--cloth',art.color);
   layer.innerHTML=`<div class="binding-art"><div class="binding-hills"></div>${art.print}</div>
     <div class="opening-title"><small>${glyph('book-open')}${esc(course.code)}</small><strong>${esc(course.name)}</strong></div>`;
   place(layer,from.box);
   const label=layer.querySelector('.opening-title');
   Object.assign(label.style,{left:from.x+'px',top:from.y+'px',width:Math.ceil(from.width)+'px',fontSize:from.size+'px'});
   if(reverse)layer.classList.add('returning');
   document.body.append(layer);
   const controls=new AbortController(), players=[];
   function finish(){
     if(controls.signal.aborted)return;
     controls.abort();
     clearTimeout(deadline);
     for(const a of players)a.cancel();
     layer.remove();
     flight=null;
   }
   // A slow request must always leave the normal skeleton or error UI usable.
   const deadline=setTimeout(finish,compact?120:220);
   for(const event of ['pointerdown','keydown','wheel','resize','pagehide','visibilitychange','folio:motion']){
     window.addEventListener(event,finish,{capture:true,passive:true,signal:controls.signal});
   }
   matchMedia('(prefers-reduced-motion: reduce)').addEventListener?.('change',finish,{signal:controls.signal});
   flight={route,layer,from,label,players,finish,reverse,deadline,compact,awaiting:!reverse,
     jacket:!!source.closest('.course-card')};
 }

 function follow(event,source,course){
   const link=event.target.closest('a[href]');
   if(!canOpen() || !link || event.defaultPrevented || event.button!==0 ||
      event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || link.target)return;
   const origin=source.querySelector('header')||source;
   begin(origin,course,link.hash);
   if(!flight)return;
   bookmark=source.matches('.course-card,.volume-cover,[data-list-index],[data-order]')?
     {catalog:location.hash,detail:link.hash,scroll:app.querySelector('.body').scrollTop,courseId:course.courseId,coverKey:course.coverKey}:null;
 }

 document.addEventListener('folio:route-start',()=>{
   if(flight?.awaiting && flight.route===location.hash){
     flight.awaiting=false;
     return;
   }
   const interrupted=!!flight;
   flight?.finish();
   const item=bookmark;
   bookmark=null;
   const banner=app.querySelector('.bound-heading');
   if(interrupted || !item || !banner || !canOpen() || location.hash!==item.catalog ||
      banner.closest('.shell')?.dataset.route!==item.detail)return;
   begin(banner,{courseId:item.courseId,coverKey:item.coverKey,name:banner.querySelector('h1').textContent,code:banner.querySelector('.binding-code').textContent.trim()},item.catalog,true);
   if(flight)flight.item=item;
 });

 // A cover is a visual cue, never a prerequisite for starting the request.
 const opening=()=>flight?.route===location.hash;

 // Called after the real data is mounted. Never guess a destination rectangle
 // from a viewport breakpoint or from the temporary loading skeleton.
 function arrive(){
   const f=flight;
   if(!f || f.moving || f.route!==location.hash || f.awaiting)return;
   const {layer,from,label,players,finish,reverse}=f;
   const body=app.querySelector('.body');
   // Class rows lead straight to an editable sheet. Keep the cue on the
   // source row only, never fly a full-size cover across the table.
   if(f.compact)return finish();
   let target;
   if(reverse){
     const link=Array.from(body.querySelectorAll('.course-card h3 a,.course-list .row-link,.student-courses .row-link')).find(a=>a.hash===f.item.detail);
     if(!link)return;
     body.scrollTop=f.item.scroll;
     const book=body.querySelector('.bookstage .volume-cover');
     const bounds=book?.getBoundingClientRect(), frame=body.getBoundingClientRect();
     const visible=bounds && bounds.bottom>frame.top && bounds.top<frame.bottom;
     target=link.closest('.course-card')?.querySelector('header')||link.closest('[data-list-index]')||(visible?book:link.closest('tr'));
   }else{
     target=body.querySelector('.bound-heading,.page-intro');
   }
   if(!target)return;
   f.moving=true;
   clearTimeout(f.deadline);
   const card=target.closest('.course-card');
   for(const a of (card||target).getAnimations()){
     if(['page-arrive','folio-enter'].includes(a.animationName))a.finish();
   }
   const to=measure(target);
   if(!to.box.width || !to.box.height || to.box.bottom<=0 || to.box.top>=innerHeight)return finish();
   // The jacket has farther to travel than a row. Short rows shouldn't
   // expand across a table for the full duration of a cover transition.
   const jacket = !!(reverse ? card : f.jacket);
   const ms=jacket ? (reverse?325:395) : (reverse?170:225);
   const settle=jacket?'cubic-bezier(.22,.77,.18,1)':glide;
   function play(el,frames,start=0,end=1,easing=glide){
     const a=el.animate(frames,{delay:start*ms,duration:(end-start)*ms,fill:'both',easing});
     players.push(a);
     return a;
   }
   // Lay out the final cover once. Animate transforms instead of reflowing
   // the SVG, text and margins on every frame. Counter-scale the title.
   place(layer,to.box);
   const sx=from.box.width/to.box.width, sy=from.box.height/to.box.height;
   const dx=from.box.left-to.box.left, dy=from.box.top-to.box.top;
   play(layer,[{transform:`translate(${dx}px,${dy}px) scale(${sx},${sy})`},{transform:'none'}],0,.8,settle);
   Object.assign(label.style,{left:to.x+'px',top:to.y+'px',width:Math.ceil(to.width)+'px',fontSize:to.size+'px'});
   const steps=jacket?18:8;
   play(label,Array.from({length:steps+1},(_,i)=>{
     const t=i/steps, x=sx+(1-sx)*t, y=sy+(1-sy)*t;
     const size=from.size/to.size*(1-t)+t;
     const left=(from.x*(1-t)+to.x*t)/x-to.x, top=(from.y*(1-t)+to.y*t)/y-to.y;
     return {transform:`translate(${left}px,${top}px) scale(${size/x},${size/y})`};
   }),0,.8,settle);
   const picture=layer.querySelector('.binding-art');
   const tint=picture.querySelector('.etch');
   if(jacket){
     // Counter the layer's non-uniform scaling so the drawing stays in proportion.
     tint.style.transformOrigin='right center';
     play(tint,Array.from({length:steps+1},(_,i)=>{
       const t=i/steps;
       return {transform:`scaleX(${(sy+(1-sy)*t)/(sx+(1-sx)*t)})`};
     }),0,.8,settle);
     if(!reverse)body.querySelectorAll('.overview-stats,.overview-columns').forEach((group,i)=>{
       play(group,[{opacity:.42},{opacity:1}],.12+i*.1,.83+i*.1);
     });
   }
   const {motif,binding}=tint.dataset;
   picture.dataset.binding=binding;
   picture.dataset.motif=motif;
   picture.classList.add('opening-cover');
   picture.style.setProperty('--cloth',layer.style.getPropertyValue('--cloth'));
   layer.prepend(picture);
   const hills=picture.querySelector('.binding-hills');
   const reveal={transform:'translateX(0)',opacity:1};
   const rolled={transform:'translateX(35%)',opacity:0};
   play(hills,reverse?[reveal,rolled]:[rolled,reveal],0,.91);
   if(!reverse){
     const stripe=picture.appendChild(document.createElement('i'));
     stripe.className='binding-fold';
     play(stripe,[{transform:'translateX(95%)',opacity:0},{opacity:.7,offset:.28},{transform:'translateX(-4%)',opacity:0}],.06,.92);
     CourseArt.animate(tint,play);
   }
   const other=reverse?target.closest('.course-card')||target:target;
   // The final part of the movement and the live heading occupy the same space.
   play(other,[{opacity:0},{opacity:1}],.72,.83,'ease-in-out');
   const track=play(layer,[{opacity:1},{opacity:0}],.82,1,'ease-in-out');
   track.onfinish=track.oncancel=finish;
 }

 // Each binding has its own paper. Never animate opacity on a 3D hinge:
 // that flattens its children, including the curve of the turning sheet.
 function turnPaper(binding,viewport,sheet,cover,left,right,play){
   const turn='cubic-bezier(.42,.03,.18,1)';
   const ease='cubic-bezier(.24,.72,.22,1)';
   const roll=(element,a,b,start,end)=>play(element,[{transform:a},{transform:b}],start,end,turn);
   const fade=(element,start,end)=>play(element,[{opacity:1},{opacity:0}],start,end);
   const pieces=(parent,count,kind)=>Array.from({length:count},(_,i)=>{
     const piece=parent.appendChild(document.createElement('i'));
     piece.className=kind;
     piece.style.setProperty('--part',i);
     return piece;
   });
   if(binding==='scroll'){
     // The gold-capped roller follows the reveal edge, including on single pages.
     const closed='inset(0 100% 0 0)', open='inset(-6% -8% -9% 0)';
     play(right,[{clipPath:closed},{clipPath:open}],.19,.7,turn);
     roll(sheet,'translateX(-100%)','translateX(8%)',.19,.7);
     play(cover,[{transform:'none'},{transform:'translateX(-100%)'}],.12,.59,ease);
     play(left,[{opacity:0},{opacity:1}],.46,.56);
     fade(cover,.49,.61);
     fade(viewport,.61,.72);
   }else{
     roll(cover,'rotateY(0deg)','rotateY(-180deg)',.13,.68);
     roll(left,'rotateY(180deg)','rotateY(0deg)',.13,.68);
     if(binding==='wave'){
       // Three independently moving banks of waves recede from the title.
       const surf=pieces(sheet,3,'surf');
       surf[2].append(cover.querySelector('.etch').cloneNode(true));
       surf.forEach((wave,i)=>play(wave,[
         {transform:'translate(0,-18%)'},
         {transform:`translate(${i%2?13:-13}%,80%)`}
       ],.22+i*.065,.61+i*.065,turn));
       for(const [i,ring] of pieces(viewport,3,'tide-ring').entries()){
         play(ring,[{transform:'scale(.02)',opacity:.9},{transform:'scale(1.45)',opacity:0}],.3+i*.08,.68+i*.08,ease);
       }
     }else{
       const concertina=binding==='fold';
       const sections=concertina?10:7;
       sheet.style.setProperty('--sections',sections);
       let edge=sheet;
       for(let i=0;i<sections;i++){
         edge=edge.appendChild(document.createElement('i'));
         edge.style.setProperty('--strip',100*i/(sections-1)+'%');
         if(concertina){
           // Alternating joint angles keep every other edge on the paper.
           const angle=i===0?-86:i%2?172:-172;
           roll(edge,'rotateY(0deg)',`rotateY(${angle}deg)`,.22,.73);
         }else{
           play(edge,[{transform:'none'},{transform:'rotateY(8deg)',offset:.38},{transform:'none'}],.23,.8,'ease-in-out');
         }
       }
       if(!concertina)roll(sheet,'rotateY(-1deg)','rotateY(-180deg)',.23,.8);
       fade(viewport,.57,.73);
     }
   }

   // Ink settles on the actual left page as the paper reaches the spine.
   CourseArt.animate(left.querySelector('.etch'),play);
   CourseArt.animate(cover.querySelector('.etch'),play);
 }

 function unfold(spread, source) {
   const reader=spread.closest('dialog');
   const left=spread.querySelector('.left'), right=spread.querySelector('.right');
   const rect=spread.getBoundingClientRect(), page=right.getBoundingClientRect();
   let from=source.getBoundingClientRect();
   // The toolbar can open a book whose cover is below the fold.
   if(reader && (from.top>=innerHeight || from.bottom<=0)){
     from=(document.getElementById('open-volume') || source).getBoundingClientRect();
   }
   const cover=left.firstElementChild.cloneNode(true);
   cover.setAttribute('aria-hidden','true');
   cover.classList.add('opening-cover');

   const {motif,binding}=cover.querySelector('.etch').dataset;
   const viewport=document.createElement('div');
   viewport.className='opening-viewport';
   viewport.dataset.motif=motif;
   viewport.dataset.binding=binding;
   viewport.setAttribute('aria-hidden','true');
   const sheet=viewport.appendChild(document.createElement('div'));
   sheet.className='opening-paper';
   spread.append(viewport,cover);
   const controls=new AbortController();
   const {signal}=controls;
   const players=[];
   function finish(){
     if(signal.aborted) return;
     controls.abort();
     for(const player of players) player.cancel();
     viewport.remove();
     cover.remove();
   }
   document.addEventListener('folio:route-start',finish,{signal});
   for(const event of ['keydown','wheel','resize','pagehide','visibilitychange','folio:motion']){
     window.addEventListener(event,finish,{signal,capture:true,passive:true});
   }
   // Finishing on press would move the native link before release and touch click.
   window.addEventListener('pointerdown',event=>{
     if(!event.target.closest?.('.book-reader .folio a'))return finish();
     for(const player of players)player.pause();
     // A drag off the link produces no click. Let the opening continue in that case.
     window.addEventListener('pointerup',()=>requestAnimationFrame(()=>{
       if(!signal.aborted)for(const player of players)player.play();
     }),{signal,capture:true,once:true});
     window.addEventListener('pointercancel',finish,{signal,capture:true,once:true});
     window.addEventListener('blur',finish,{signal,once:true});
   },{signal,capture:true,passive:true});
   matchMedia('(prefers-reduced-motion: reduce)').addEventListener?.('change',finish,{signal});
   reader?.addEventListener('close',finish,{signal});

   const duration=535;
   function play(element,frames,start=0,end=1,easing='linear'){
     const animation=element.animate(frames,{delay:start*duration,duration:(end-start)*duration,fill:'both',easing});
     players.push(animation);
     return animation;
   }

   const cx=r=>r.left+r.width/2, cy=r=>r.top+r.height/2;
   const scale=Math.max(.1,Math.min(.94,from.width/page.width,from.height/page.height));
   const offset=cx(rect)-cx(page);
   // The folded book is one page wide. Start at its visual centre and take
   // one continuous path to the open spread, without a stop halfway.
   const pickup=`translate(${cx(from)-cx(rect)+scale*offset}px,${cy(from)-cy(rect)}px) scale(${scale})`;
   const glide='cubic-bezier(.32,0,.24,1)';
   const lift='cubic-bezier(.19,.7,.21,1)';
   const travel=[
     {transform:pickup,offset:0,easing:lift},
     {transform:'translate(0,0) scale(1)',offset:1}
   ];
   play(spread,travel,0,.78);
   turnPaper(binding,viewport,sheet,cover,left,right,play);
   const last=play(right,[{filter:'brightness(.62)'},{filter:'brightness(1)',offset:.68},{filter:'none'}]);
   for(const element of reader.querySelectorAll('.booktop,.turn,.hint')){
     play(element,[{opacity:0,translate:'0 6px'},{opacity:1,translate:'0 0'}],.44,.98,glide);
   }
   last.onfinish=last.oncancel=finish;
 }

 function read(books,source,me,start,numbers,onTurn){
 if (!books[start] || app.querySelector('.book-reader')) return;
 source[start].focus({preventScroll:true});
 const reader=document.createElement('dialog');
 reader.className='book-reader';
 reader.setAttribute('aria-label','翻阅课程成绩');
 reader.innerHTML=`<div class="stage"><div class="booktop"><span>学序　 /　 个人成绩册</span><button type="button" aria-label="合上成绩册" class="shut">${glyph('x')}</button></div>
   <div class="spread"></div><div class="turn"><button type="button" class="prev">上一门</button><span aria-live="polite"></span><button type="button" class="next">下一门</button></div>
   <p class="hint">左右拖动书页，或使用方向键翻阅</p></div>`;
 app.append(reader);
 const spread=reader.querySelector('.spread');
 let current=start,drag=null,turningTo=null;
 const left=i=>`<div class="leaf left" aria-hidden="true">${jacket(books[i],numbers[i])}</div>`;
 function right(i){
   const c=books[i], published=c.publishStatus==='PUBLISHED'&&c.score!=null;
   return `<div class="leaf right"><div class="number">${esc(c.code)}　 /　 ${esc(me.name)}</div>
    <h2${c.name.length>22?' data-long':''}>${esc(c.name)}</h2><div class="result">${published?`<span class="points">${fmtScore(c.score,true)}<small> / 100</small></span><b class="stamp">${c.passStatus==='PASSED'?'已通过':'未通过'}</b>`:`<span class="pending">${esc(c.statusLabel||'未公布')}</span>`}</div>
    <h3>${published?'教师评语':'成绩说明'}</h3><p>${published?esc(c.feedback||'暂无评语。'):'当前没有有效分数，不计入均分。'}</p>
    <div class="folio"><a href="#/student/courses/${encodeURIComponent(c.courseId)}">课程详情</a><span>${volumeLabel(numbers[i])}</span></div></div>`;
 }
 function settle(i){
   if(i!==current)onTurn?.(i);
   current=i;spread.innerHTML=left(i)+right(i);
   reader.querySelector('.turn span').textContent=(i+1)+'　 /　 '+books.length;
   reader.classList.toggle('single',books.length===1);
   turningTo=null;
 }
 function openBook(i){
   settle(i);
   reader.showModal();
   if(canOpen())unfold(spread,source[i]);
 }
function prepare(dir){
 const next=(current+dir+books.length)%books.length;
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
 turningTo=commit?state.next:current;
 const destination=commit?1:0;
 const from=state.progress;
 const start=performance.now(),length=duration(Math.max(90,Math.abs(destination-from)*210));
 await new Promise(resolve=>{
  function frame(now){
   if(!reader.open||quiet()||!state.animation.effect.target.isConnected)return resolve();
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
 if(drag||books.length<2)return;
 // Another click completes the previous turn before advancing. Its
 // detached leaf cannot overwrite the newer selection in finishFlip.
 if(turningTo!==null)settle(turningTo);
 if(quiet())return settle((current+dir+books.length)%books.length);
 finishFlip(prepare(dir),true);
}
spread.onpointerdown=e=>{
 if(e.target.closest('a')||drag||e.button!==0||books.length<2)return;
 if(turningTo!==null)settle(turningTo);
 spread.setPointerCapture(e.pointerId);
 drag={id:e.pointerId,x:e.clientX,at:performance.now()};
};
spread.onpointermove=e=>{
 if(drag?.id!==e.pointerId||quiet())return;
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
 }else if(quiet()&&e.type==='pointerup'&&Math.abs(x-e.clientX)>38)flip(Math.sign(x-e.clientX));
}
spread.onpointerup=spread.onpointercancel=spread.onlostpointercapture=release;


 reader.querySelector('.shut').onclick=()=>reader.close();
 reader.querySelector('.next').onclick=()=>flip(1);
 reader.querySelector('.prev').onclick=()=>flip(-1);
 reader.onclick=e=>{if(e.target===reader)reader.close()};
 reader.onkeydown=e=>{
   if(e.key==='ArrowRight')flip(1);
   if(e.key==='ArrowLeft')flip(-1);
 };
 const turns=new AbortController();
 const stopTurn=()=>{
   if(!drag&&turningTo===null)return;
   drag=null;
   settle(turningTo??current);
 };
 document.addEventListener('visibilitychange',stopTurn,{signal:turns.signal});
 document.addEventListener('folio:motion',stopTurn,{signal:turns.signal});
 matchMedia('(prefers-reduced-motion: reduce)').addEventListener?.('change',stopTurn,{signal:turns.signal});
 reader.onclose=()=>{turns.abort();reader.remove()};
 reader.querySelector('.spread').addEventListener('click',e=>{if(e.target.closest('a'))reader.close()});
 openBook(start);
 }
 return {read,cover,jacketArt,follow,heading,arrive,opening};
})();

/* A local preference, shared by the login portal and all three workspaces. */
const Daylight = (() => {
 const html=document.documentElement;
 const key='folio.shan.light';
 let selected, restoreFrame;
 function apply(mode,syncSky){
   if(html.dataset.light===mode)return;
   if(html.dataset.light){
     // Keep transitions off through the first paint without forcing layout.
     cancelAnimationFrame(restoreFrame);
     html.classList.add('changing-light');
     // Keep the sky in sync on the last frame of a reversal, too.
     // A manual sky drag still settles with its own transitions.
     html.classList.toggle('sync-sky',syncSky);
     restoreFrame=requestAnimationFrame(()=>{
       restoreFrame=requestAnimationFrame(()=>html.classList.remove('changing-light','sync-sky'));
     });
   }
   html.dataset.light=mode;
   document.querySelectorAll('.shan-switch').forEach(b=>{
     const night=mode==='night',label=night?'日景':'月夜';
     b.setAttribute('aria-label','切换到'+label);b.title='切换到'+label;
     b.querySelector('b').textContent=label;
     b.querySelector('span').textContent=night?'☀':'☾';
   });
   document.querySelector('meta[name="theme-color"]')?.setAttribute('content',mode==='night'?'#101f2e':'#f6efdf');
   document.dispatchEvent(new Event('shan:light'));
 }
 function light(value,save=false,origin=null){
   const mode=value==='night'?'night':'day';
   if(selected===mode)return;
   // Use the most recent intent even before the browser captures its first frame.
   selected=mode;
   if(save){try{localStorage.setItem(key,mode)}catch(_){/* Session-only when storage is disabled. */}}
   Ink.blendLight(mode,next=>apply(next,!!origin),origin);
 }
 try{light(localStorage.getItem(key))}catch(_){light('day')}
 window.addEventListener('storage',e=>{if(e.key===key||e.key===null)light(e.newValue)});
 const toggle=origin=>light(selected==='night'?'day':'night',true,origin);
 const commitSky=wasNight=>light(wasNight?'day':'night',true);
 document.addEventListener('click',e=>{
   const button=e.target.closest('.shan-switch');
   if(button){toggle(button.querySelector('span'));Ink.switchLight(button)}
   const option=e.target.closest('[data-light-mode]');
   if(option)light(option.dataset.lightMode,true,option);
 });
 let drag=null;
 document.addEventListener('pointerdown',e=>{
   const host=e.target.closest('.folio-atmosphere-host');
   if(!host||drag||e.button!==0||e.target.closest('a,button,select,input,label'))return;
   const scene=host.querySelector('.folio-flight-scene');
   if(!scene)return;
   const r=scene.getBoundingClientRect();
   if(!r.width||!r.height)return;
   const dx=(e.clientX-r.left)/r.width,dy=(e.clientY-r.top)/r.height;
   if(dx<.47||dy<.13||dy>.72)return;
   drag={id:e.pointerId,x:e.clientX,y:e.clientY,scene,host,night:html.dataset.light==='night',amount:0};
   host.setPointerCapture(e.pointerId);
 });
 document.addEventListener('pointermove',e=>{
   if(drag?.id!==e.pointerId)return;
   drag.amount=Math.min(1,Math.abs(e.clientX-drag.x)/Math.min(300,innerWidth*.35));
   drag.scene.style.setProperty('--sky-mix',drag.night?1-drag.amount:drag.amount);
   drag.scene.classList.add('scrub');
 });
 function finish(e){
   if(drag?.id!==e.pointerId)return;
   drag.scene.classList.remove('scrub');
   drag.scene.style.removeProperty('--sky-mix');
   if(e.type==='pointerup'){
     if(drag.amount>=.5)commitSky(drag.night);
     else if(Math.hypot(e.clientX-drag.x,e.clientY-drag.y)<5)toggle({x:drag.x,y:drag.y});
   }
   drag=null;
 }
 for(const event of ['pointerup','pointercancel','lostpointercapture'])document.addEventListener(event,finish);
 document.addEventListener('folio:route-start',()=>{drag=null});
 return {commitSky};
})();

