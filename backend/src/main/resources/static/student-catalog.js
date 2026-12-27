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
  const hasText = value => typeof value==='string' && value.trim().length>0;
  // Times.of supplies an offset. Date.parse alone also accepts dates such as February 30.
  function validPublication(value) {
    if (value == null) return true; // Older publications have no recorded time.
    if (typeof value !== 'string' ||
        !/^\d{4}-\d\d-\d\dT(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d{1,9})?(?:Z|[+-](?:(?:0\d|1[0-7]):[0-5]\d|18:00))$/.test(value)) return false;
    const day = value.slice(0,10);
    return Number.isFinite(Date.parse(value)) && new Date(day).toISOString().slice(0,10)===day;
  }
  // StudentSelfService publishes either a mark or an exam state.
  function validResult(c) {
    const {publishStatus,score,passStatus,statusLabel,examState,serverDraftScoreHidden,feedback}=c;
    if (publishStatus==='UNPUBLISHED') {
      return score===null && passStatus===null && statusLabel===labels.UNPUBLISHED &&
        serverDraftScoreHidden===true && examState==null && feedback==null && c.publishedAt==null;
    }
    if (publishStatus!=='PUBLISHED' || serverDraftScoreHidden!=null || !validPublication(c.publishedAt)) return false;
    if (score===null) {
      return passStatus===null && feedback==null && (examState==='ABSENT' || examState==='DEFERRED') &&
        statusLabel===labels[examState];
    }
    if (!Number.isFinite(score) || score<0 || score>100 || !Number.isInteger(score*10) ||
        examState!=null || (feedback!=null && typeof feedback!=='string')) return false;
    const expected=score>=60?'PASSED':'FAILED';
    return passStatus===expected && statusLabel===labels[expected];
  }
  function checkProfile(me) {
    const assigned = hasText(me?.classId) && hasText(me.className) && me.classLabel==null;
    const unassigned = me?.classId===null && me.className===null && me.classLabel==='未分班';
    if (!hasText(me?.studentId) || me.studentId!==Store.me?.userId ||
        !hasText(me.name) || !hasText(me.sno) || !(assigned || unassigned)) {
      throw new Error('个人资料不完整或与当前账号不符，请重试。');
    }
  }
  // All student views fetch the full list. A filtered result can have a matching total, even zero.
  function requireFullCourses(data) {
    if (!hasText(data?.studentId) || data.studentId!==Store.me?.userId ||
        !Array.isArray(data.items) || data.total!==data.items.length || data.passLine!==60 ||
        Object.hasOwn(data,'filter') || Object.hasOwn(data,'matchedOf') ||
        !data.items.every(c=>hasText(c?.courseId) && hasText(c.name) && hasText(c.code) && validResult(c)) ||
        new Set(data.items.map(c=>c.courseId)).size!==data.items.length) {
      throw new Error('课程数据不完整或存在冲突，请重试。');
    }
    return data.items;
  }
  function row(c,i,reading,number) {
    const published = c.publishStatus==='PUBLISHED' && c.score!=null;
    const grade = published ? fmtScore(c.score,true) : '<span class="dash-score">—</span>';
    const tone = !published?'warn':c.passStatus==='PASSED'?'ok':'bad';
    const name = `<b>${esc(c.name)}</b><small>${esc(c.code)} · ${esc(termOf(c))}</small>`;
    const detail = esc('查看'+c.name+'的课程详情'+(c.termTitle?' · '+c.termTitle:''));
    const href = '#/student/courses/'+encodeURIComponent(c.courseId);
    return `<tr data-order="${i}" data-number="${number}" data-name="${esc(c.name)}"
        style="--cloth:${CourseArt.describe(c).color}">
      <td>${Store.me.coreTeaching?`<span class="row-link">${name}${c.feedback?`<small>评语 · ${esc(c.feedback)}</small>`:''}</span>`:
          reading?`<button type="button" data-choose aria-pressed="false" aria-label="${esc(choiceLabel(c,false))}">${name}</button>`:
          `<a href="${href}" aria-label="${detail}" class="row-link">${name}</a>`}</td>
      <td class="result-number">${grade}</td>
      <td><span class="chip ${tone}">${esc(c.statusLabel)}</span></td>
      ${reading?`<td><a class="row-link" aria-label="${detail}" href="${href}">详情</a></td>`:''}
    </tr>`;
  }

  async function render(filter,reading=false,action='') {
    const key=reading?'courses':'grades', title=Store.me.coreTeaching?'我的成绩 · 基础教学':reading?'我的课程':'我的成绩';
    const active=Object.hasOwn(labels,filter)?filter:'ALL';
    const lists=Daybook.state().lists;
    if (!lists.has(key)) lists.set(key,{search:'',sort:'original',term:'',selected:null});
    const memory=lists.get(key);
    // Keep the header live if the student tabs away while the two reads are pending.
    const sameRoute=()=>app.querySelector('.scholar')?.dataset.route===location.hash;
    const foreground=!!action || !sameRoute();
    function mount(body) {
      if (sameRoute()) {
        app.querySelector('.body-inner').innerHTML=body;
      } else {
        app.innerHTML=shell({activeKey:key,topTitle:Store.me.coreTeaching?'我的成绩':title,body});
        bindShell();
      }
    }
    function focusTitle(selector) {
      if (foreground && document.activeElement===document.body) app.querySelector(selector).focus();
    }
    const reload=!stuCache || stuCache.token!==Store.token || !app.querySelector('[data-page="student-'+key+'"]');
    if (reload) {
      // The error view has the destination page key. A retry must fetch both resources.
      stuCache=null;
      mount(skeletonRows(4));
      const view=Enterprise.scope(app.querySelector('.sk-row'));
      try {
        const [me,data]=Store.me.coreTeaching
          ? await Enterprise.request(view,'GET','/api/student/courses?includeProfile=true').then(data=>[data.profile,data])
          : await Promise.all([
          Enterprise.request(view,'GET','/api/student/me'),
          Enterprise.request(view,'GET','/api/student/courses')
        ]);
        if (!view.current()) return;
        checkProfile(me);
        requireFullCourses(data);
        stuCache={token:Store.token,me,data,fetchedAt:nowText()};
      } catch (error) {
        if (!view.current()) return;
        mount(`<div class="empty study-error">
          <div class="brick" aria-hidden="true">${ICON.alert}</div>
          <h1 tabindex="-1">${title}读取失败</h1>
          <p id="student-load-error" role="alert">${esc(error.message || '服务暂时不可用，请稍后重试。')}${
            error.error && error.error!=='ERROR'?`<br><span class="err-code">${esc(error.error)}</span>`:''}</p>
          <button type="button" class="btn" id="retry-stu" aria-describedby="student-load-error">重试</button>
        </div>`);
        const retry=document.getElementById('retry-stu');
        const failedView=Enterprise.scope(retry);
        retry.onclick=()=>{if (failedView.current()) render(active,reading,'retry');};
        focusTitle('.study-error h1');
        return;
      }
    }
    const {me,data,fetchedAt}=stuCache;
    const all=data.items, items=all.filter(c=>matches(c,active));
    const numbers=new Map(all.map((c,i)=>[c,i]));
    const terms=[...new Set(all.map(termOf))];
    if (!terms.includes(memory.term)) memory.term='';
    const counts=Object.fromEntries(Object.keys(labels).map(status=>[status,all.filter(c=>matches(c,status)).length]));
    const statuses=Object.keys(labels).map(status=>{
      const n=counts[status];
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
      Store.me.coreTeaching ? emptyState({title:'还没有加入任何课程',desc:'请联系任课教师核对教学班名单。'}) :
      emptyState({title:'还没有加入任何课程',desc:'可查看开放选课的课程，或请任课教师把你加入教学班。',action:'选课与候补',actionId:'choose-course'});
    const table=items.length?`<table class="student-courses" aria-label="${title}">
        <thead class="sr-only"><tr><th>课程</th><th>分数</th><th>状态</th>${reading?'<th>详情</th>':''}</tr></thead>
        <tbody>${items.map((c,i)=>row(c,i,reading,numbers.get(c))).join('')}</tbody>
      </table>`:empty;
    const heading=reading ? esc(terms.length===1?terms[0]:'已选课程') :
      `<span>${esc(me.name)} · 学号 ${esc(me.sno)}</span><span>${esc(me.className||me.classLabel||'未分班')}</span>`;
    const breakdown=reading || !all.length ? '' : `<p class="study-breakdown"><span>全部课程</span>${
      ['PASSED','FAILED','UNPUBLISHED','ABSENT','DEFERRED']
        .filter(status=>counts[status] || !['ABSENT','DEFERRED'].includes(status))
        .map(status=>`<span>${labels[status]} ${counts[status]}</span>`).join('')
    }</p>`;
    mount(`<article class="${reading?'reading-desk':'results-list'}${!items.length?' no-books':''}">
      ${reading && items.length?'<div class="bookstage"><div id="featured-book"></div><button class="read-selected" id="open-volume" type="button">翻阅成绩</button></div>':''}
      <div class="study-index">
        <div class="study-title"><div><p class="study-kicker">${heading}</p><h1 tabindex="-1">${title}</h1>${breakdown}</div>
          <span id="student-match-count" role="status"></span></div>
        ${Store.me.coreTeaching?'':reading?(all.length?'<div class="study-links"><a href="#/campus/enroll">选课与候补</a></div>':''):`<div class="study-links"><a href="#/campus/transcript">学期成绩单</a><a href="#/student/report">个人成绩单</a>
          <a href="#/student/growth">学期成长档案</a><a href="#/campus/weights">分项成绩</a><a href="#/campus/reviews">成绩复核</a><a href="#/campus/attempts">补考与重修</a></div>`}
        ${tools}${table}
        <div id="student-search-empty" hidden>${emptyState({icon:ICON.search,title:'没有匹配的课程',desc:'试试其他学期、名称或课程代码。',action:'清除搜索',actionId:'student-clear-search'})}</div>
        <p class="study-hint">${reading?'选择一行换书，轻点封面翻阅成绩。也可用方向键切换。':'未公布表示教师尚未确认成绩，不代表未通过。通过线为 60 分。已公布的 0 分计入均分，未公布、缺考和缓考不计入。'}<span>更新于 ${esc(fetchedAt)}</span></p>
        ${reading?'':Gradebook.studentStrip(all,active)}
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
    find('#refresh-grades').onclick=()=>{Daybook.remember();stuCache=null;render(active,reading,'refresh');};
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
      if (Store.me.coreTeaching) continue;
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
    River.mount(find('.study-title'), reading ? 0 : 1);
    Daybook.restore(key,document.activeElement===document.body);
    // The shell was bound before the return link and its jacket were available.
    Volumes.arrive();
    if (action==='retry') focusTitle('.study-title h1');
    if (reload && !Store.me.coreTeaching) {
      const view=Enterprise.scope(root);
      Enterprise.request(view,'GET','/api/campus/notices?size=1').then(inbox=>{
        if (view.current() && inbox) Daybook.updateInbox(inbox);
      },()=>{}); // Keep the last known count if notifications are unavailable.
    }
  }
  // Only move focus left on the document by a route or the removed retry button.
  // In particular, leave the navigation alone if the student has tabbed away.
  function focusReadTarget(target) {
    if (document.activeElement!==document.body || !target?.isConnected) return;
    if (!target.matches('button,a[href]')) target.tabIndex=-1;
    target.focus();
  }

  function readFailure(host,error,id,retry) {
    host.innerHTML=errorState(error,id);
    const message=host.querySelector('[role="alert"]');
    message.id=id+'-message';
    const button=host.querySelector('button');
    button.setAttribute('aria-describedby',message.id);
    button.onclick=retry;
    focusReadTarget(host.querySelector('h4'));
  }

  return {render,checkProfile,requireFullCourses,readFailure,focusReadTarget};
})();
