'use strict';
const interactive={
 h:['星象台','拖动星盘，点选行星','旋转星盘寻找课程。选中行星，镜头会拉近并显示成绩。'],
 i:['光影档案','滑动胶卷，冲印成绩','在四张风景底片之间切换，点击照片，让评语随相纸显影。'],
 j:['莲池游记','轻点水面，触碰莲花','锦鲤随涟漪游来。点开一朵莲花，查看这门课的分数和评语。']
};
const themes={
 d:['午后手账','活页笔记 · 成绩已读','翻看成绩后标为已读，猫咪和便签陪你记下学期进度。'],
 e:['青岚学府','水墨山景 · 双栏查分','左边挑课程，右边看分数和教师评语，切换时不用关弹窗。'],
 f:['学期唱片','复古唱片 · 海报排版','把课程排成曲目单，点开票根查看成绩与评语。'],
 a:['晴空校园','横向导航 · 插画卡片','点开课程卡片看评语，近期日程和成绩概览放在一起。'],b:['星环夜航','深色工作台 · 进度仪表','点选课程后详情从右侧滑出，关上就能接着看原来的列表。'],c:['学序画报','校园版画 · 纸质成绩册','在成绩表里直接展开教师评语，方便逐行对照。']};
const main=document.querySelector('#screen'),modal=document.querySelector('#modal');
let mode='a',filter='all',query='',ascending=false;
const icon=name=>`<svg class="ic" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round" fill="none" aria-hidden="true"><use href="#${name}"/></svg>`;
const btn=(key,label,glyph)=>`<button type="button" data-act="${key}">${icon(glyph)}${label}</button>`;
const logo=`<div class="logo"><svg viewBox="0 0 40 40" aria-hidden="true"><path fill="currentColor" d="M1 29 15 5h9L10 29Zm12 5L28 8h10L23 34z"/><path fill="var(--brand2)" d="M3 34l2-3h8l-2 3z"/></svg>学序 <i>Folio</i></div>`;
const nav=()=>`<nav class="nav" aria-label="学生工作区">${btn('home','课程与成绩','book-open')}${btn('calendar','我的课表','calendar-days')}${btn('sheet','成绩单','file-text')}</nav>`;
const me=()=>`<button data-act="me" aria-label="张伟的学籍信息"><span class="avatar">张</span><span>张伟<small>计算机应用 1 班</small></span>${icon('chevron-right')}</button>`;
const actions=()=>`<div class="tools"><label>${icon('search')}<input type="search" id="course-query" placeholder="搜索课程或代码" aria-label="搜索课程或代码" maxlength="64"></label><button type="button" data-act="sort" aria-label="切换分数排序" title="切换分数排序" aria-pressed="${ascending}">${icon('list-filter')}<span>${ascending?'高分优先':'默认排序'}</span></button></div>`;
const tabs=()=>`<div class="tabs" role="group" aria-label="筛选课程">${[['all','全部',4],['pub','已公布',2],['wait','未公布',2]].map(([k,name,num])=>`<button data-act="${k}" aria-pressed="${filter===k}">${name} <small>${num}</small></button>`).join('')}</div>`;
function timeline(limit=dates.length){
  return dates.slice(0,limit).map(([d,week,time,where,index],i)=>`<button class="event" data-act="event${i}">
    <span class="day"><b>${d}</b>${week}</span><span><em>${i===2?'考试 · ':''}${courses[index].title}</em>
    <small>${time}</small><small>${where}</small></span></button>`).join('');
}
const dial=()=>`<div class="dial"><svg viewBox="0 0 110 110"><circle cx="55" cy="55" r="48"/><circle class="sweep" cx="55" cy="55" r="48" stroke-dasharray="150.8 302"/></svg><strong>50<small>%</small></strong></div>`;
function summary(){
  return `<section class="summary"><div>${icon('library-big')}<span>在读课程</span><b>04</b></div><div>${icon('file-check-2')}<span>已公布</span><b>02 <small>/ 04</small></b></div><div>${icon('chart-no-axes-column-increasing')}<span>已公布均分</span><b>21.0</b></div></section>`;
}
function board(){
  if(['d','e','f'].includes(mode))return extraBoard();
  if(mode==='a')return `<header class="atop"><div class="wrap">${logo}${nav()}${me()}</div></header>
  <div class="wrap skybody"><section class="sky hero">${daytime()}<div class="copy"><div class="kicker">${icon('graduation-cap')} 2026 秋季学期</div>
  <h1>你好，张伟<span>！</span></h1><p>已公布 <strong>2</strong> 门成绩，还有 <strong>2</strong> 门等待公布。</p>${btn('sheet','查看成绩单','file-text')}</div></section>
  <div class="acols"><section class="amod"><div class="heading"><h2>我的课程</h2>${actions()}</div>${tabs()}<div id="rows"></div></section>
  <aside class="aright"><article class="progress"><h3>成绩概览</h3>${dial()}<div><b>21.0</b><small>已公布均分</small></div><div><b>2 / 4</b><small>公布进度</small></div></article>
  <article class="planner"><div class="heading"><h3>近期日程</h3>${btn('calendar','课表','arrow-up-right')}</div>${timeline()}</article></aside></div></div>`;
  if(mode==='b')return `<div class="night"><aside class="dock">${logo}${nav()}<div class="dock-bottom"><span class="constellation">✧　·　✦  　.</span><small>2026　/　秋季学期</small>${me()}</div></aside>
  <div class="orbitbody"><div class="btop"><div><b class="beacon"></b> 学生工作区 <span> / </span> 课程与成绩</div>${btn('calendar','近期日程','calendar-days')}</div>
  <section class="hero nebula">${orbit()}<div class="copy"><div class="kicker">FOLIO　/　AUTUMN　26</div><h1>学业总览<span>.</span></h1>
  <p>张伟 <i></i> 2026 计算机应用 1 班</p>${btn('sheet','查看成绩单','arrow-up-right')}</div></section>
  <div class="bcols"><section class="bmod"><div class="heading"><h2>课程与成绩</h2>${actions()}</div>${tabs()}<div id="rows"></div></section>
  <aside class="instruments"><div class="heading"><h3>成绩公布进度</h3>${icon('circle-dashed')}</div><div class="gauge">${dial()}<div><b>02 <small>/ 04</small></b><span>已公布课程</span></div></div>
  <div class="bars">${repeat(32,i=>`<i class="${i<16?'full':''}" style="--i:${i}"></i>`)}</div>
  <div class="mean">已公布均分 <b>21.0</b></div><div class="next"><small>下一堂课　/　12.14</small>${btn('event0','JavaWeb 应用开发','chevron-right')}<span>09:00　明德楼 302</span></div></aside></div></div></div>`;
  return `<div class="paper wrap"><header class="printhead">${logo}${nav()}${me()}</header>
  <div class="edition"><span>学生专刊　 /　 第 01 期</span><span>FOLIO　 ACADEMIC　 JOURNAL</span><span>2026　·　秋</span></div>
  <section class="hero journal">${engraving()}<div class="copy"><div class="kicker"><i></i> 我的学期　 /　 AUTUMN</div>
  <h1>课程与成绩<span>学<br>序</span></h1><p><b>张伟</b>　 ·　2026 计算机应用 1 班</p></div></section>
  ${summary()}<div class="cedit"><div class="heading"><h2><i>壹</i>课程明细</h2>${tabs()}${actions()}</div>
  <div class="chead"><span>序</span><span>课程名称</span><span>任课教师</span><span>状态</span><span>成绩</span><span></span></div><div id="rows"></div></div>
  <footer><span>※ 及格线为 60 分，未公布课程不计入均分。</span>${btn('sheet','打印成绩单','printer')}</footer></div>`;
}

function mark(i){
 const paths=[
 '<path d="M6 13h8v4a4 4 0 0 1-8 0zM14 14h2a2 2 0 010 4h-2M4 22h14M9 10C5 6 13 6 10 2M13 10c-3-3 3-3 1-6"/>',
 '<rect x="2" y="4" width="20" height="16" rx="3"/><path d="M2 9h20M6 6.5h.1m2.9 0h.1M9 12l-3 2.5 3 2.5m6-5 3 2.5-3 2.5"/>',
 '<ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M3 5v14a9 3 0 0018 0V5M3 12a9 3 0 0018 0"/>',
 '<path d="M8 5V4q0-2 4-2t4 2v6q0 2-3 2H8q-3 0-3 4H4Q2 16 2 12t2-4h8M16 19v1q0 2-4 2t-4-2v-5M19 8h1q2 0 2 4t-2 4h-8M11 5h.1M13 19h.1"/>'
 ];
 return `<span class="mark"><svg viewBox="0 0 24 24" aria-hidden="true" stroke-width="1.7" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round">${paths[i]}</svg></span>`;
}
function list(){
 const area=document.getElementById('rows');
 const found=courses.filter(c=>(filter==='all'||(c.score===null?'wait':'pub')===filter)&&(c.title+c.code+c.teacher).toLowerCase().includes(query.trim().toLowerCase()));
 if(ascending)found.sort((x,y)=>(y.score??-1)-(x.score??-1));
 area.innerHTML=found.map((c,k)=>{
   const i=courses.indexOf(c), pub=c.score!==null;
   return `<button data-act="course${i}" ${["c","f"].includes(mode)?'aria-expanded="false"':""} class="row cl${i} ${pub?'released':'waiting'}" style="--i:${k}">${['c','f'].includes(mode)?`<span class="num">0${i+1}</span>`:mark(i)}
     <span class="name"><b>${c.title}</b><small>${c.code}${['a','d','e','f'].includes(mode)?'　·　'+c.teacher:''}</small></span>
     ${mode==='c'?`<span class="tutor">${c.teacher}</span>`:''}
     <span class="status">${pub?'未通过':'未公布'}</span><strong class="grade">${pub?c.score.toFixed(1):'—'}</strong>
     ${icon(mode==='c'?'arrow-up-right':'chevron-right')}</button>`
 }).join('')||'<div class="empty">没有匹配的课程 <button data-act="clear">清空筛选</button></div>';
 if(mode==='d')updateNotes();
 if(mode==='e')setDetail(found.find(c=>c.code===selectedCode)||found[0],false);
}
function popup(title,html){
  modal.innerHTML=`<div class="pophead"><h2 id="title">${title}</h2><button type="button" aria-label="关闭" data-act="close">${icon('x')}</button></div>${html}`;
  if(!modal.open)modal.showModal();
}
function act(key){
 if(key==='home'||key==='clear'){query='';filter='all';ascending=false;render();return}
 if(key.startsWith('review-')){
   const code=key.slice(7);
   if(reviewed.has(code))reviewed.delete(code);else reviewed.add(code);
   list();modal.close();main.querySelector('[data-act=course'+courses.findIndex(c=>c.code===code)+']')?.focus();
   return;
 }
 if(key==='close')return modal.close();
 if(key==='print')return window.print();
 if(['all','pub','wait'].includes(key)){
    filter=key;
    document.querySelectorAll('.tabs button').forEach(b=>b.setAttribute('aria-pressed',b.dataset.act===key));list();return;
 }
 if(key==='sort'){
    ascending=!ascending;
    const b=main.querySelector('[data-act=sort]');b.setAttribute('aria-pressed',ascending);
    b.querySelector('span').textContent=ascending?'高分优先':'默认排序';list();return;
 }
 if(key==='me')popup('学籍信息','<p>张伟　 /　 2026010101</p><p>2026 计算机应用 1 班</p><p>2026 秋季学期</p>');
 if(key==='sheet')popup('个人成绩单',`<p>张伟　·　2026010101</p>${courses.filter(c=>c.score!==null).map(c=>`<div class="pair">${c.title}<b>${c.score.toFixed(1)}</b></div>`).join('')}<p>已公布均分 21.0　 ·　 及格线 60 分</p>${btn('print','打印成绩单','printer')}`);
 if(key==='calendar')popup('近期课表',timeline());
 if(key.startsWith('event')){
    let i=Number(key.slice(-1)),[date,week,time,where,index]=dates[i];
    popup(i===2?'考试安排':'课程安排',`<h3>${courses[index].title}</h3><p>${date}　${week}　${time}</p><p>${where}　·　${courses[index].teacher}老师</p>${btn('calendar','返回课表','chevron-left')}`);
 }
 if(key.startsWith('course')){
    const c=courses[Number(key.slice(-1))];
    const content=`<p>${c.code}　 ·　${c.teacher}老师</p>
    <div class="pair">${c.score===null?'成绩尚未公布':'成绩已公布　·　未通过'}<b>${c.score===null?'—':c.score.toFixed(1)}</b></div>
    <p>${c.score===null?'等待教师公布，不计入均分。':'满分 100 分，及格线 60 分。'}</p>
    ${c.feedback?`<h3>教师评语</h3><p>${c.feedback}</p>`:''}${btn('sheet','查看成绩单','file-text')}`;
    if(mode==='e'){setDetail(c,true);return}
    if(mode==='c'||mode==='f'){
      const row=main.querySelector('[data-act="'+key+'"]');
      const wasOpen=row.getAttribute('aria-expanded')==='true';
      main.querySelector('.insert')?.remove();
      main.querySelector('[aria-expanded=true]')?.setAttribute('aria-expanded','false');
      if(!wasOpen){
        row.setAttribute('aria-expanded','true');
        row.insertAdjacentHTML('afterend',`<div class="insert">${content}</div>`);
      }
      return;
    }
    popup(c.title,content+(mode==='d'&&c.score!==null?reviewButton(c):''));
 }
}
document.addEventListener('keydown',e=>{
  if(e.key==='Escape'&&!modal.open){
    const row=main.querySelector('[aria-expanded=true]');
    if(row){row.click();row.focus()}
  }
});
function welcome(){
 const art={a:daytime,b:orbit,c:engraving,d:sketch,e:lake,f:vinyl}[mode]();
 const label=mode==='c'?'学序 · 校园专刊':'学序 · 学生服务';
 return `<div class="entry">
   <section class="scene hero">
     ${logo}<div class="intro"><div class="kicker">FOLIO　 /　 2026　秋</div>
     <h1>${['新学期，见面了。','探索你的学期。','学期新章。','午后，翻开手账。','静读新章。','学期唱片。']['abcdef'.indexOf(mode)]}</h1>
     <p>${label}</p></div>${art}
   </section>
   <section class="access">
    <div class="login">
     <div class="kicker">${icon('graduation-cap')} 学生端</div>
     <h2>欢迎回来</h2>
     <p>使用示例账号体验课程、成绩与课表。</p>
     <div class="identity"><span class="avatar">张</span><div><b>张伟</b><small>2026 计算机应用 1 班</small></div></div>
     <label>学号<input readonly value="2026010101"></label>
     <label>密码<input readonly value="••••••••" aria-label="演示密码，预填只读"></label>
     <a href="#${mode}" class="enter">登录体验 ${icon('arrow-up-right')}</a>
     <small>仅供预览，无需输入真实账号或密码</small>
    </div>
   </section>
 </div>`;
}
function render(){
  modal.close();
  const entry=/^#[abcdef]-login$/.test(location.hash);
  mode=location.hash.slice(1).replace(/-login$/,'');
  document.querySelectorAll('.picker nav a:not(.g-link)').forEach(a=>{
    a.hash='#'+a.hash[1]+(entry?'-login':'');
    a.setAttribute('aria-label',a.textContent);
  });
  if(!Object.hasOwn(themes,mode))mode='compare';
  const switcher=document.querySelector('.picker>span');
  switcher.innerHTML=mode==='compare'?'学生端选稿 · 示例数据':`<small>示例数据</small><a href="#${mode}${entry?'':'-login'}">${entry?'成绩页':'登录页'} ${icon('arrow-up-right')}</a>`;
  document.querySelectorAll('.picker nav a:not(.g-link),#all-versions').forEach(a=>a.hash==='#'+mode+(entry?'-login':'')?a.setAttribute('aria-current','page'):a.removeAttribute('aria-current'));
  document.body.className=mode;
  document.title=`学序 · ${themes[mode]?.[0]||'学生端视觉方案'}`;
  if(mode==='compare'){
    main.innerHTML=`<section class="overview"><div class="eyebrow">FOLIO　 /　 DESIGN STUDIES　　 01—10</div><h1>学序 · 交互设计对照</h1><p>选一版打开体验。顶部可直接切换 G、H、I、J。</p>
    <div class="comparisons">${Object.entries(interactive).map(([key,t])=>`<a href="motion.html#${key}" class="option opt-${key}"><img src="${key}.jpg" alt="${t[0]}交互页面"><div><h2><b>${key.toUpperCase()}</b>${t[0]}</h2><small>${t[1]}</small><p>${t[2]}</p></div></a>`).join('')}</div>
    <section class="trio"><a class="feature" href="scroll.html">G　山河学卷</a><a href="motion-demo.mp4">观看三版操作演示</a></section>
    <h2 class="earlier">前六版设计</h2>
    <div class="comparisons">${Object.entries(themes).map(([key,t])=>`<a href="#${key}" class="option opt-${key}"><img src="${key}.png" alt="${t[0]}学生成绩页"><div><h2><b>${key.toUpperCase()}</b>${t[0]}</h2><small>${t[1]}</small><p>${t[2]}</p></div></a>`).join('')}</div></section>`;
  }else if(entry){
    main.innerHTML=welcome();
  }else{
    main.innerHTML=board();
    let input=document.getElementById('course-query');
    input.value=query;input.oninput=()=>{query=input.value;list()};list();
  }
  window.scrollTo(0,0);
}
document.addEventListener('click',e=>{
  const b=e.target.closest('button[data-act]');
  if(b)act(b.dataset.act);
  if(e.target===modal){
   const r=modal.getBoundingClientRect();
   if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)modal.close();
  }
});
window.addEventListener('hashchange',render);
render();
