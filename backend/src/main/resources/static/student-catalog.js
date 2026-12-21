/* One set of course results, two ways to read them. Filtering and sorting
   never issue requests. Only the chosen jacket needs a full illustration. */
const StudentCatalog = (() => {
  'use strict';
  const labels = {ALL:'全部课程', PUBLISHED:'已公布', PASSED:'已通过', FAILED:'未通过',
    UNPUBLISHED:'未公布', ABSENT:'缺考', DEFERRED:'缓考'};
  const matches = (c, filter) => filter==='ALL' || c.publishStatus===filter || c.passStatus===filter || c.examState===filter;
  const url = (key,filter) => '#/student/'+key+(filter==='ALL'?'':'?status='+filter);
  const termOf = c => c.termTitle || '未归入学期';
  const choiceLabel = (c, selected) => (selected?'翻阅':'选择')+c.name+' · '+termOf(c);
  function row(c,i,reading,number) {
    const published = c.publishStatus==='PUBLISHED' && c.score!=null;
    const grade = published ? fmtScore(c.score,true) : '<span class="dash-score">—</span>';
    const tone = !published?'warn':c.passStatus==='PASSED'?'ok':'bad';
    const name = `<b>${esc(c.name)}</b><small>${esc(c.code)} · ${esc(termOf(c))}</small>`;
    const detail = esc('查看'+c.name+'的课程详情'+(c.termTitle?' · '+c.termTitle:''));
    const href = '#/student/courses/'+encodeURIComponent(c.courseId);
    return `<tr data-order="${i}" data-number="${number}" data-name="${esc(c.name)}"
        style="--cloth:${CourseArt.describe(c).color}">
      <td>${reading?`<button type="button" data-choose aria-pressed="false" aria-label="${esc(choiceLabel(c,false))}">${name}</button>`:
          `<a href="${href}" aria-label="${detail}" class="row-link">${name}</a>`}</td>
      <td class="result-number">${grade}</td>
      <td><span class="chip ${tone}">${esc(c.statusLabel || '未公布')}</span></td>
      ${reading?`<td><a class="row-link" aria-label="${detail}" href="${href}">详情</a></td>`:''}
    </tr>`;
  }

  async function render(filter,reading=false) {
    const key=reading?'courses':'grades', title=reading?'我的课程':'我的成绩';
    const active=Object.hasOwn(labels,filter)?filter:'ALL';
    const lists=Daybook.state().lists;
    if (!lists.has(key)) lists.set(key,{search:'',sort:'original',term:'',selected:null});
    const memory=lists.get(key);
    const layout=body=>shell({activeKey:key,topTitle:title,body});
    const reload=!stuCache || stuCache.token!==Store.token || !app.querySelector('[data-page="student-'+key+'"]');
    if (reload) {
      app.innerHTML=layout(skeletonRows(4));
      bindShell();
      const view=Enterprise.scope(app.firstElementChild);
      try {
        const [me,data]=await Promise.all([api('GET','/api/student/me'),api('GET','/api/student/courses')]);
        if (!view.current()) return;
        stuCache={token:Store.token,me,data,fetchedAt:nowText()};
      } catch (error) {
        if (!view.current()) return;
        app.innerHTML=layout(errorState(error,'retry-stu'));
        bindShell();
        document.getElementById('retry-stu').onclick=()=>render(active,reading);
        return;
      }
    }
    const {me,data,fetchedAt}=stuCache;
    const all=data.items, items=all.filter(c=>matches(c,active));
    const numbers=new Map(all.map((c,i)=>[c,i]));
    const terms=[...new Set(all.map(termOf))];
    if (!terms.includes(memory.term)) memory.term='';
    const statuses=Object.keys(labels).map(status=>{
      const n=all.filter(c=>matches(c,status)).length;
      if (['ABSENT','DEFERRED'].includes(status) && !n && status!==active) return '';
      return `<option value="${status}" ${active===status?'selected':''}>${labels[status]}（${n}）</option>`;
    }).join('');
    const tools=`<div class="study-filters">
      <label class="input-wrap">${ICON.search}<input class="input" type="search" id="student-course-search" aria-label="搜索我的课程" placeholder="查找课程名称或代码"></label>
      ${terms.length>1 || (terms.length && all.length>8)?`<select class="input" id="student-term" aria-label="学期筛选"><option value="">全部学期</option>
        ${terms.map(t=>`<option>${esc(t)}</option>`).join('')}</select>`:''}
      <select class="input" id="student-status" aria-label="按公布或通过状态筛选">${statuses}</select>
      <select class="input" id="student-course-sort" aria-label="课程排序"><option value="original">课程顺序</option>
        <option value="name">课程名称</option><option value="score">分数从高到低</option></select>
      <button class="icon-button" id="refresh-grades" aria-label="刷新成绩" title="刷新成绩">${glyph('refresh-cw')}</button></div>`;
    const empty=all.length?emptyState({title:'当前筛选没有课程',desc:'没有「'+labels[active]+'」的课程。',action:'清除筛选',actionId:'clear-filter'}):
      emptyState({title:'还没有加入任何课程',desc:'可查看开放选课的课程，或请任课教师把你加入教学班。',action:'选课与候补',actionId:'choose-course'});
    const table=items.length?`<table class="student-courses" aria-label="${title}">
        <thead class="sr-only"><tr><th>课程</th><th>分数</th><th>状态</th>${reading?'<th>详情</th>':''}</tr></thead>
        <tbody>${items.map((c,i)=>row(c,i,reading,numbers.get(c))).join('')}</tbody>
      </table>`:empty;
    const heading=reading ? (terms.length===1?terms[0]:'已选课程') : me.name+'　/　'+(me.className||me.classLabel||'未分班');
    app.innerHTML=layout(`<article class="${reading?'reading-desk':'results-list'}${!items.length?' no-books':''}">
      ${reading && items.length?'<div class="bookstage"><div id="featured-book"></div><button class="read-selected" id="open-volume" type="button">翻阅成绩</button></div>':''}
      <div class="study-index">
        <div class="study-title"><div><p class="study-kicker">${esc(heading)}</p><h1>${title}</h1></div>
          <span id="student-match-count" role="status"></span></div>
        ${reading?(all.length?'<div class="study-links"><a href="#/campus/enroll">选课与候补</a></div>':''):`<div class="study-links"><a href="#/campus/transcript">学期成绩单</a><a href="#/student/report">个人成绩单</a>
          <a href="#/student/growth">学期成长档案</a><a href="#/campus/weights">分项成绩</a><a href="#/campus/reviews">成绩复核</a><a href="#/campus/attempts">补考与重修</a></div>
          ${Gradebook.studentStrip(all,active)}`}
        ${tools}${table}
        <div id="student-search-empty" hidden>${emptyState({icon:ICON.search,title:'没有匹配的课程',desc:'试试其他学期、名称或课程代码。',action:'清除搜索',actionId:'student-clear-search'})}</div>
        <p class="study-hint">${reading?'选择一行换书，轻点封面翻阅成绩。也可用方向键切换。':'已公布的 0 分计入均分，未公布、缺考和缓考不计入。通过线 60 分。'}<span>更新于 ${esc(fetchedAt)}</span></p>
      </div></article>`);
    const root=app.querySelector('.study-index'), find=selector=>root.querySelector(selector);
    const query=find('#student-course-search'), sort=find('#student-course-sort'), term=find('#student-term');
    const book=app.querySelector('#featured-book'), trigger=app.querySelector('#open-volume');
    const rows=Array.from(root.querySelectorAll('tbody tr[data-order]'));
    const course=r=>items[Number(r.dataset.order)];
    let visible=[], selected, order='original';
    function mark(r, pressed) {
      const button=r.querySelector('[data-choose]');
      button.setAttribute('aria-pressed',String(pressed));
      button.setAttribute('aria-label',choiceLabel(course(r),pressed));
    }
    function choose(r,moveFocus=false) {
      if (!book || !r) return;
      if (selected===r && book.firstElementChild) { if (moveFocus) r.querySelector('button').focus(); return; }
      if (selected) mark(selected,false);
      selected=r;
      mark(r,true);
      memory.selected=course(r).courseId;
      book.innerHTML=Volumes.cover(course(r),Number(r.dataset.number));
      book.firstElementChild.onclick=()=>read(book.firstElementChild);
      if (moveFocus) r.querySelector('button').focus();
    }
    function read(source) {
      const index=visible.indexOf(selected);
      if (index<0 || app.querySelector('.book-reader')) return;
      Volumes.read(visible.map(course),visible.map(()=>source),me,index,
        visible.map(r=>Number(r.dataset.number)),i=>choose(visible[i]));
    }
    function paint() {
      memory.search=query.value;
      memory.sort=sort.value;
      memory.term=term?.value||'';
      const text=memory.search.trim().toLocaleLowerCase();
      if (order!==memory.sort) {
        order=memory.sort;
        rows.sort((a,b)=>order==='score'?(course(b).score??-1)-(course(a).score??-1):
          order==='name'?course(a).name.localeCompare(course(b).name,'zh-CN'):Number(a.dataset.order)-Number(b.dataset.order));
        for (const r of rows) r.parentNode.append(r);
      }
      for (const r of rows) {
        const c=course(r);
        const hidden=!!(memory.term && termOf(c)!==memory.term) || !(c.name+' '+c.code).toLocaleLowerCase().includes(text);
        if (r.hidden!==hidden) r.hidden=hidden;
      }
      visible=rows.filter(r=>!r.hidden);
      find('#student-match-count').textContent=visible.length+' / '+rows.length+' 门';
      find('#student-search-empty').hidden=!!visible.length || !rows.length;
      if (book) {
        trigger.disabled=!visible.length;
        book.parentNode.hidden=!visible.length;
        root.parentNode.classList.toggle('no-books',!visible.length);
        choose(visible.find(r=>course(r).courseId===memory.selected)||visible[0]);
      }
    }
    query.value=memory.search;
    query.oninput=paint;
    sort.value=memory.sort;
    sort.onchange=()=>{ memory.selected=null; Ink.rearrange(find('table'),paint); };
    if (term) { term.value=memory.term; term.onchange=paint; }
    find('#student-clear-search').onclick=()=>{query.value='';if(term)term.value='';paint();query.focus();};
    find('#student-status').onchange=e=>go(url(key,e.target.value));
    find('#refresh-grades').onclick=()=>{Daybook.remember();stuCache=null;render(active,reading);};
    if (find('#clear-filter')) find('#clear-filter').onclick=()=>go(url(key,'ALL'));
    if (find('#choose-course')) find('#choose-course').onclick=()=>go('#/campus/enroll');
    for (const r of rows) {
      if (reading) {
        r.querySelector('button').onclick=e=>{
          if (r===selected) read(e.currentTarget);
          else choose(r);
        };
        r.querySelector('button').onkeydown=e=>{
          if (!['ArrowLeft','ArrowRight','ArrowDown','ArrowUp'].includes(e.key)) return;
          e.preventDefault();
          const delta=['ArrowLeft','ArrowUp'].includes(e.key)?-1:1;
          choose(visible[(visible.indexOf(r)+visible.length+delta)%visible.length],true);
        };
      }
      r.querySelector('.row-link').onclick=e=>{
        if (reading && r!==selected) choose(r);
        const jacket=book?.firstElementChild;
        const bounds=jacket?.getBoundingClientRect();
        const stage=root.closest('.body').getBoundingClientRect();
        const source=bounds && bounds.bottom>stage.top && bounds.top<stage.bottom ? jacket : r;
        Volumes.follow(e,source,course(r));
      };
    }
    if (trigger) trigger.onclick=()=>read(trigger);
    paint();
    bindShell();
    River.mount(find('.study-title'), reading ? 0 : 1);
    Daybook.restore(key);
    // Bind this optional request to the final mount, not the replaced skeleton.
    if (reload) {
      const view=Enterprise.scope(app.firstElementChild);
      Enterprise.request(view,'GET','/api/campus/notices?size=1').then(inbox=>{
        if (view.current() && inbox) Daybook.updateInbox(inbox);
      },()=>{}); // Keep the last known count if notifications are unavailable.
    }
  }
  return {render};
})();
