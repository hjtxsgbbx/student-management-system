/* Course discovery, class overview, reviewed paste entry and private student detail.
   Uses the existing authenticated API; no grades are persisted by the browser. */
const Learning = (() => {
  let catalogState = {};
  const sum = (rows, key) => rows.reduce((n, row) => n + Number(row[key] || 0), 0);
  const courseUrl = id => '#/teacher/courses/' + encodeURIComponent(id);
  const overviewUrl = id => courseUrl(id) + '?view=overview';
  const sheetUrl = (id, group) => courseUrl(id) + '?group=' + encodeURIComponent(group);
  const percent = (n, total) => total ? Math.round(n * 100 / total) : 0;
  const courseState = c => !c.stats.totalStudents ? 'empty' : c.stats.notRecorded ? 'pending' : 'complete';
  const stateLabel = c => ({empty:'暂无成员', pending:'待补录', complete:'录分完整'})[courseState(c)];
  const tone = c => ({empty:'neutral', pending:'warn', complete:'ok'})[courseState(c)];
  const catalogStats = [['totalStudents','学生数'], ['notRecorded','未录入'], ['failed','不及格']];

  function catalog(items) {
    if (catalogState.token !== Store.token) catalogState = {token:Store.token, q:'', status:'all', sort:'priority', view:'cards'};
    const st = catalogState;
    const total = items.reduce((n, c) => ({members:n.members+c.stats.totalStudents, missing:n.missing+c.stats.notRecorded, failed:n.failed+c.stats.failed}), {members:0, missing:0, failed:0});
    const matches = (c,key) => key === 'all' || (key === 'low' ? c.stats.failed > 0 : courseState(c) === key);
    const counts = key => items.filter(c => matches(c,key)).length;
    const summary = (key,label,count,tone) => `<div class="stat-card ${tone}">
      <dt>${items.length ? `<button type="button" class="metric-link" data-catalog-filter="${key}" aria-label="${label} ${count}，${key==='all'?'显示全部课程':'筛选相关课程'}">${label}</button>` : label}</dt>
      <dd class="value">${count}</dd></div>`;
    const empty = emptyState({icon:ICON.book, title:'还没有课程', desc:'先创建课程，再按班加入成员。课程目录会显示每门课的录入进度。', action:'新建课程', actionId:'new-course-empty'});
    app.innerHTML = shell({activeKey:'courses', sideTitle:'我的课程',
      sideHtml:items.map((c,i) => `<a class="side-row" data-course-shortcut="${i}" href="${overviewUrl(c.courseId)}">${items.length<=18?CourseArt.thumbnail(c):''}<span class="grow" title="${esc(c.name)}">${esc(c.name)}</span></a>`).join(''),
      topTitle:'课程目录',
      topRight:`<button class="btn ghost" id="batch-courses">批量新建</button>
        <button class="btn" id="new-course">${ICON.plus}新建课程</button>`,
      body:`<div class="library-head">
        ${pageIntro('教学资料库','我的课程')}
        <dl class="catalog-summary">
          ${summary('all','选课人次',total.members,'info')}
          ${summary('pending','待补录',total.missing,'warn')}
          ${summary('low','低于 60 分',total.failed,'bad')}
        </dl>
      </div>
        ${items.length ? `<section aria-label="课程目录"><div class="catalog-toolbar"><div class="input-wrap catalog-search">${ICON.search}<input class="input" type="search" id="catalog-search" aria-label="搜索课程" placeholder="课程名或代码" value="${esc(st.q)}"></div><label class="select-label"><select aria-label="课程状态" class="input" id="catalog-status"><option value="all">全部课程（${items.length}）</option><option value="pending">待补录（${counts('pending')}）</option><option value="low">有低分（${counts('low')}）</option><option value="complete">录分完整（${counts('complete')}）</option><option value="empty">暂无成员（${counts('empty')}）</option></select></label><label class="select-label"><select aria-label="排序" class="input" id="catalog-sort"><option value="priority">优先处理待办</option><option value="name">课程名称</option><option value="members">成员最多</option></select></label><div class="view-switch" role="group" aria-label="课程显示方式"><button class="icon-button" data-catalog-view="cards" aria-label="卡片视图" title="卡片视图">${glyph('layout-dashboard')}</button><button class="icon-button" data-catalog-view="list" aria-label="列表视图" title="列表视图">${glyph('rows-3')}</button></div></div><span id="catalog-count" role="status"></span><div id="catalog-results"></div></section>` : empty}
        <p class="library-note">统计包含草稿 · 更新于 ${nowText()}</p>`});
    bindShell();
    ['new-course','new-course-empty'].forEach(id => {const b=document.getElementById(id); if(b) b.onclick=()=>openCreateCourse();});
    document.getElementById('batch-courses').onclick = () => BulkCourses.open(() => {
      st.q = '';
      st.status = 'all';
      st.page = 1;
      renderCourses();
    });
    if (!items.length) return;
    const shortcuts=app.querySelectorAll('[data-course-shortcut]');
    shortcuts.forEach((link,i)=>{link.onclick=e=>Volumes.follow(e,link,items[i]);});
    const query = document.getElementById('catalog-search'), status=document.getElementById('catalog-status'), sort=document.getElementById('catalog-sort');
    status.value=st.status; sort.value=st.sort;
    const host=document.getElementById('catalog-results');
    const filters=app.querySelectorAll('[data-catalog-filter]');
    filters.forEach(button => {
      button.onclick=()=>{
        const key=button.dataset.catalogFilter;
        status.value=key===st.status?'all':key;
        status.dispatchEvent(new Event('change',{bubbles:true}));
      };
    });
    // Keep a reference to each item while filtering and sorting the visible cards.
    const positions = new Map(items.map((c,i) => [c.courseId, i]));
    const section = c => c.sectionCode && c.sectionCode!==c.code ? ' · 班号 '+esc(c.sectionCode) : '';
    const editCover=c=>`${!Store.me.coreTeaching&&!c.termTitle&&!c.stats.totalStudents?`<button type="button" class="icon-button edit-cover" data-edit-course="${esc(c.courseId)}" title="修改课程" aria-label="修改${esc(c.name)}的课程信息">${glyph('square-pen')}</button>`:''}
      <button type="button" class="icon-button edit-cover" data-edit-cover="${esc(c.courseId)}" title="换封面" aria-label="更换${esc(c.name)}的封面">${glyph('layers')}</button>`;
    function paint() {
      const q=st.q.trim().toLocaleLowerCase();
      filters.forEach(button=>button.setAttribute('aria-pressed',String(button.dataset.catalogFilter===st.status)));
      const results=items.filter(c => (!q || `${c.name} ${c.code} ${c.sectionCode||''}`.toLocaleLowerCase().includes(q)) && matches(c,st.status));
      results.sort((a,b) => st.sort==='name' ? a.name.localeCompare(b.name,'zh-CN') : st.sort==='members' ? b.stats.totalStudents-a.stats.totalStudents : b.stats.notRecorded-a.stats.notRecorded || b.stats.totalStudents-a.stats.totalStudents);
      document.getElementById('catalog-count').textContent=q || st.status!=='all' ? `显示 ${results.length} / ${items.length} 门` : '';
      const selected=pageSlice(host,results,st,18,'课程目录',paint);
      document.querySelectorAll('[data-catalog-view]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.catalogView===st.view)));
      if (!selected.length) {
        host.innerHTML=emptyState({icon:ICON.search,title:'没有匹配的课程',desc:'试试其他课程名称、代码或状态。全部课程的数据仍保留在上方。',action:'清除条件',actionId:'catalog-clear'});
        document.getElementById('catalog-clear').onclick=()=>{st.q='';st.status='all';query.value='';status.value='all';paint();query.focus();};
        return;
      }
      host.innerHTML=st.view==='cards' ? `<div class="course-grid">${selected.map(c=>{
        const recorded=c.stats.totalStudents-c.stats.notRecorded;
        const index=positions.get(c.courseId);
        const jacket=Volumes.jacketArt(c);
        const progress=percent(recorded,c.stats.totalStudents);
        return `<article class="course-card ${badgeClass(c.courseId)}" data-ink-key="${esc(c.courseId)}" data-volume="${index}" style="--cloth:${jacket.color}">
          <header>
            ${jacket.print}
            <p class="course-code mono">${esc(c.code)}${section(c)}</p>
            <h3${c.name.length>22?' data-long':''}><a href="${overviewUrl(c.courseId)}" title="${esc(c.name)}">${esc(c.name)}</a></h3>
            <span class="binding-status">${esc(c.termTitle||'未归入学期')} · ${c.stats.totalStudents
              ? stateLabel(c)+`<span class="binding-count"> · ${esc(c.stats.totalStudents)} 名成员</span>`
              : '待加入成员'}</span>
          </header>
          <dl class="course-stats">
            ${catalogStats.map(([key,label])=>`<div><dt>${label}</dt><dd>${esc(c.stats[key])}</dd></div>`).join('')}
          </dl>
          <footer>
            <div class="course-counts">
              <div class="progress-label"><span>${c.stats.totalStudents ? '已录 '+recorded+' / '+c.stats.totalStudents : '暂无成员'}</span>
                ${c.stats.failed ? `<span>${c.stats.failed} 项低于 60 分</span>` : ''}
              </div>
              <div class="course-progress" role="meter" aria-label="${esc(c.name)}录入进度" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${progress}"><i style="width:${progress}%"></i></div>
            </div>
            <a class="course-open" href="${overviewUrl(c.courseId)}" aria-label="查看${esc(c.name)}的课程总览">课程总览</a>
            ${editCover(c)}<button class="btn text danger" data-catalog-delete="${esc(c.courseId)}" title="删除课程" aria-label="删除 ${esc(c.name)}"><svg class="glyph" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" aria-hidden="true"><path d="M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7M14 10v7"/></svg></button>
          </footer>
        </article>`;
      }).join('')}</div>` : `<div class="panel"><table class="course-list">
        <thead><tr><th></th><th>课程 / 代码</th>
          ${catalogStats.map(([,label])=>`<th class="num" scope="col">${label}</th>`).join('')}
          <th>录入状态</th><th></th>
        </tr></thead>
        <tbody>${selected.map(c=>`<tr data-ink-key="${esc(c.courseId)}" data-list-index="${positions.get(c.courseId)}">
          <td>${CourseArt.thumbnail(c)}</td>
          <td><a class="row-link" href="${overviewUrl(c.courseId)}">${esc(c.name)}</a><div class="muted mono">${esc(c.code)}${section(c)} · ${esc(c.termTitle||'未归入学期')}</div></td>
          ${catalogStats.map(([key,label])=>`<td class="num" data-label="${label}">${esc(c.stats[key])}</td>`).join('')}
          <td><span class="chip ${tone(c)}">${stateLabel(c)}</span></td>
          <td>${editCover(c)}<button class="btn text danger" data-catalog-delete="${esc(c.courseId)}" aria-label="删除 ${esc(c.name)}">删除</button></td>
        </tr>`).join('')}</tbody>
      </table></div>`;
    }
    host.onclick=e=>{
      const change=e.target.closest('[data-edit-course]');
      if(change) {
        openCreateCourse(items.find(c=>c.courseId===change.dataset.editCourse));
        return;
      }
      const edit=e.target.closest('[data-edit-cover]');
      if(edit) {
        const course=items.find(c=>c.courseId===edit.dataset.editCover);
        CoverPicker.edit(course,()=>{
          const thumb=shortcuts[positions.get(course.courseId)]?.querySelector('.cover-thumb');
          if(thumb)thumb.outerHTML=CourseArt.thumbnail(course);
          paint();
          host.querySelectorAll('[data-edit-cover]').forEach(b=>{
            if(b.dataset.editCover===course.courseId)b.focus({preventScroll:true});
          });
          toast('课程封面已更新');
        });
        return;
      }
      const b=e.target.closest('[data-catalog-delete]');
      if(b){
        const c=items.find(c=>c.courseId===b.dataset.catalogDelete);
        confirmDeleteCourse(c.courseId,c.name,c.code);
        return;
      }
      const link=e.target.closest('a[href]');
      if(link && !e.defaultPrevented && !e.ctrlKey && !e.metaKey && !e.shiftKey && !e.altKey){
        st.returnPoint={href:link.hash,scroll:host.closest('.body').scrollTop};
      }
      const row=e.target.closest('[data-list-index]');
      if(row)Volumes.follow(e,row,items[Number(row.dataset.listIndex)]);
      const card=e.target.closest('.course-card');
      if(card){
        const index=Number(card.dataset.volume);
        Volumes.follow(e,card,items[index]);
      }
    };
    query.oninput=e=>{st.q=query.value;st.page=1;if(e.isComposing)paint();else Ink.rearrange(host,paint);};
    status.onchange=()=>{st.status=status.value;st.page=1;Ink.rearrange(host,paint);};
    sort.onchange=()=>{st.sort=sort.value;st.page=1;Ink.rearrange(host,paint);};
    document.querySelectorAll('[data-catalog-view]').forEach(b=>b.onclick=()=>{
      if(st.view!==b.dataset.catalogView){st.view=b.dataset.catalogView;paint();}
    });
    paint();
    const point=st.returnPoint;
    st.returnPoint=null;
    if(point){
      const link=[...host.querySelectorAll('a')].find(a=>a.hash===point.href);
      if(link){
        host.closest('.body').scrollTop=point.scroll;
        link.focus({preventScroll:true});
      }
    }
    Volumes.arrive();
  }

  async function overview(id) {
    const token=Store.token, route=location.hash;
    app.innerHTML=shell({activeKey:'courses',sideTitle:'课程导航',sideHtml:`<a class="side-row" href="#/teacher/courses">${glyph('chevron-left')}全部课程</a>`,topTitle:'课程总览',body:skeletonRows(4)});
    bindShell();
    const marker=app.querySelector('.shell'), current=()=>marker.isConnected && Store.token===token && location.hash===route;
    let course, groups;
    try {
      const [list,book]=await Promise.all([api('GET','/api/teacher/courses'),api('GET','/api/teacher/gradebook')]);
      if(!current()) return;
      course=list.items.find(c=>c.courseId===id);
      groups=book.groups.filter(g=>g.courseId===id && g.groupId);
      if(!course) throw new Error('这门课程不存在或不属于当前教师。');
    } catch(e) {
      if(!current())return;
      marker.querySelector('.body-inner').innerHTML=errorState(e,'retry-overview');
      document.getElementById('retry-overview').onclick=()=>overview(id);return;
    }
    const members=sum(groups,'members'), recorded=sum(groups,'recorded'), published=groups.filter(g=>g.status==='CONFIRMED').length;
    const ordered=[...groups].sort((a,b)=>(a.status==='CONFIRMED')-(b.status==='CONFIRMED') || (b.members-b.recorded)-(a.members-a.recorded));
    const next=ordered.find(g=>g.status!=='CONFIRMED');
    app.innerHTML=shell({activeKey:'courses',sideTitle:'课程导航',sideHtml:`<a class="side-row" href="#/teacher/courses">${glyph('chevron-left')}全部课程</a><div class="side-row active">${glyph('book-open')}课程总览</div>${groups.map(g=>`<a class="side-row" href="${sheetUrl(id,g.groupId)}"><span class="grow">${esc(g.className)}</span><span class="meta">${g.members} 人</span></a>`).join('')}`,
      topTitle:course.name,topMeta:course.sectionCode && course.sectionCode!==course.code ? course.code+' · 班号 '+course.sectionCode : course.code,topRight:next?`<a class="btn" href="${sheetUrl(id,next.groupId)}">${glyph('notebook-pen')}继续录分</a>`:'',
      body:`<div id="course-overview">${Volumes.heading(course,'课程档案 · '+(course.termTitle||'未归入学期')+' · '+(course.ownerName || Store.me.name))}${workspaceTabs('overview')}
        <dl class="overview-stats"><div><dt>成绩录入进度</dt><dd id="course-recorded">${recorded} / ${members}</dd><small>已录入 / 全课成员</small></div><div><dt>教学班级</dt><dd>${groups.length}</dd><small>按加入时的班级分组</small></div><div><dt>已公布班级</dt><dd>${published} / ${groups.length}</dd><small>学生可查看已公布成绩</small></div></dl>
        <div class="overview-columns"><section><div class="section-head"><h2>班级工作台</h2><span class="muted">${groups.length} 个分组</span><a class="btn ghost" href="${Lessons.url(id)}">课次学习</a></div><div id="course-groups">${ordered.length ? ordered.map(g=>{
          const locked=g.status==='CONFIRMED',missing=g.members-g.recorded;
          return `<a class="class-progress-row" data-overview-group="${esc(g.groupId)}" href="${sheetUrl(id,g.groupId)}"><span class="badge ${badgeClass(g.groupId)}">${esc(shortLabel(g.className))}</span><span class="class-progress-copy"><strong>${esc(g.className)}</strong><span>${g.recorded} / ${g.members} 已录入${missing?' · 尚缺 '+missing+' 项':''}</span><span class="course-progress"><i style="width:${percent(g.recorded,g.members)}%"></i></span></span><span class="chip ${locked?'ok':missing?'warn':'info'}">${locked?'已公布':missing?'待补录':'待确认'}</span></a>`;
        }).join('') : emptyState({title:'先为课程加入成员',desc:'按班加入后，每个班级的进度会显示在这里。',action:'按班加入成员',actionId:'overview-add'})}</div></section><section><div class="section-head"><h2>本课成绩分布</h2></div><div class="mode-switch" role="group" aria-label="课程成绩统计口径"><button data-overview-mode="all" aria-pressed="true">含草稿</button><button data-overview-mode="published" aria-pressed="false">仅已公布</button></div><div id="course-distribution"></div><p class="reading-note">按当前统计口径计算；未录入不计入，真实零分计入。</p></section></div>
        <aside class="workflow-note">${glyph('list-checks')}<div><strong>从录入到反馈，每一步都有边界。</strong><p>暂存只保存草稿；确认公布会锁定本班分数。公布后仍可写评语，并导出本班成绩。</p></div></aside></div>`,
      footLeft:`${groups.length} 个班级 · ${members} 名成员`,footRight:'本课程数据 · '+nowText()});
    bindShell();
    River.mount(app.querySelector('#course-overview .binding-hills'), 0);
    document.querySelectorAll('[data-tab]').forEach(b=>b.onclick=()=>{if(b.dataset.tab!=='overview')go(courseUrl(id)+'?view='+b.dataset.tab);});
    const add=document.getElementById('overview-add');if(add)add.onclick=()=>go(courseUrl(id));
    const chart=document.getElementById('course-distribution');
    chart.innerHTML=Gradebook.distribution(groups,'all');
    document.querySelectorAll('[data-overview-mode]').forEach(b=>b.onclick=()=>{const mode=b.dataset.overviewMode;document.querySelectorAll('[data-overview-mode]').forEach(el=>el.setAttribute('aria-pressed',String(el===b)));chart.innerHTML=Gradebook.distribution(groups.filter(g=>mode==='all'||g.status==='CONFIRMED'),mode);});
  }

  async function studentDetail(id,retry=false) {
    const token=Store.token,route=location.hash;
    const origin=Daybook.state().origin;
    const back=origin?.route || '#/student/courses';
    const backText={today:'返回今日课历',grades:'返回我的成绩',campus:'返回校园服务'}[origin?.key] || '返回我的课程';
    app.innerHTML=shell({activeKey:'grades',topTitle:'课程成绩详情',body:skeletonRows(3)});
    bindShell();
    const marker=app.querySelector('.shell');
    const content=marker.querySelector('.body-inner');
    const current=()=>marker.isConnected&&Store.token===token&&location.hash===route;
    let courses, me;
    try {
      const [data,profile]=await Promise.all([api('GET','/api/student/courses'),api('GET','/api/student/me')]);
      if (!current()) return;
      StudentCatalog.checkProfile(profile);
      courses=StudentCatalog.requireFullCourses(data);
      me=profile;
    } catch (e) {
      if (current()) StudentCatalog.readFailure(content,e,'retry-detail',()=>studentDetail(id,true));
      return;
    }
    if(!current())return;
    stuCache = null;
    const c=courses.find(c=>c.courseId===id);
    if (!c) {
      content.innerHTML=emptyState({title:'未找到这门课程',desc:'这门课程不在你的选课记录中。',action:backText,actionId:'detail-back'});
      document.getElementById('detail-back').onclick=()=>go(back);
      if (retry) StudentCatalog.focusReadTarget(content.querySelector('h4'));
      return;
    }
    const pub=c.publishStatus==='PUBLISHED'&&c.score!=null,passed=c.passStatus==='PASSED';
    const marked=c.publishStatus==='PUBLISHED'&&['ABSENT','DEFERRED'].includes(c.examState);
    // Preserve the header and any focus the student moved there during the request.
    content.innerHTML=`<div class="scholar-actions"><button class="btn ghost icon-button" id="refresh-detail" aria-label="刷新课程成绩" title="刷新课程成绩">${glyph('refresh-cw')}</button></div>
      <article id="student-course-detail"><a class="back-link" href="${esc(back)}">${glyph('chevron-left')}${backText}</a>${Volumes.heading(c,(c.termTitle||'未归入学期')+' · 成绩详情')}
        <div class="student-detail-grid"><section class="grade-ticket ${pub?'':'unpublished'}" aria-label="课程成绩"><div class="ticket-top">${glyph(pub?'file-check-2':'clock-3')}<span>${pub?'已公布成绩':marked?'考试状态已公布':'等待教师公布'}</span></div>${pub?`<div class="ticket-score"><strong id="detail-score">${Number(c.score).toFixed(1)}</strong><span>/ 100</span></div><span class="chip ${passed?'ok':'bad'}">${passed?'已通过':'未通过'}</span><div class="score-scale" aria-hidden="true"><i style="width:${Number(c.score)}%"></i><b></b></div><p>通过线 60 分 · ${passed?'已达到通过要求':'尚未达到通过要求'}</p>`:marked?`<div class="unpublished-mark">${glyph('clock-3')}</div><h2>${esc(c.statusLabel)}</h2><p>当前没有有效分数，暂不计入均分。可在<a href="#/campus/attempts?course=${encodeURIComponent(c.courseId)}">补考与重修</a>查看考次记录。</p>`:`<div class="unpublished-mark">${glyph('clock-3')}</div><h2>成绩尚未公布</h2><p>教师公布后，你会在这里看到分数与反馈。未公布不等于零分，也不计入均分。</p>`}<footer>${esc(me.name)}<span class="mono">${esc(me.sno)}</span></footer></section>
        <section class="feedback-sheet"><div class="section-head"><h2>教师反馈</h2>${glyph('square-pen')}</div>${pub?`<div class="feedback-copy">${c.feedback?`<span class="quote-mark" aria-hidden="true">“</span><p>${esc(c.feedback)}</p>`:`<div class="quiet-feedback">${glyph('circle-dashed')}<h3>暂时没有评语</h3><p>成绩已公布。教师添加反馈后，刷新即可查看。</p></div>`}</div><p class="reading-note">这份反馈仅你本人可见。需要了解评分细节时，可向任课教师询问。</p>`:`<div class="quiet-feedback">${glyph('lock-keyhole')}<h3>随成绩一起公开给你</h3><p>草稿分数和草稿反馈不会显示在学生页面。</p></div>`}<dl class="detail-facts"><div><dt>课程代码</dt><dd class="mono">${esc(c.code)}</dd></div><div><dt>当前班级</dt><dd>${esc(me.className||me.classLabel)}</dd></div><div><dt>数据更新</dt><dd>${nowText()}</dd></div></dl></section></div>
        <div class="detail-next"><div>${glyph('file-text')}<span>查看所有已公布成绩与教师反馈</span></div>
          ${pub?'<a href="#/campus/reviews?course='+encodeURIComponent(c.courseId)+'">申请复核</a>':''}
          ${marked||pub&&!passed?'<a href="#/campus/attempts?course='+encodeURIComponent(c.courseId)+'">补考与重修</a>':''}<a class="btn ghost" href="${Lessons.url(id)}">课次学习</a><a class="btn ghost" href="#/student/report">个人成绩单 </a></div></article>`;
    Volumes.arrive();
    if (retry) StudentCatalog.focusReadTarget(content.querySelector('h1'));
    River.mount(app.querySelector('#student-course-detail .binding-hills'), 1);
    document.getElementById('refresh-detail').onclick=()=>studentDetail(id);
  }

  const pasteHeaders = {
    sno: ['学号','学生学号','sno','student number','student no','student id','student_id'],
    score: ['成绩','分数','总分','总评成绩','score','grade','points'],
    name: ['姓名','学生姓名','name','student name']
  };

  // Keep a header selectable in the dialog. Existing callers receive just
  // the records, with physical line numbers even after a multiline CSV field.
  function parsePaste(text, includeHeader=false) {
    const source=text.replace(/\r\n?/g,'\n');
    const delimiter=source.split('\n').find(line=>line.trim())?.includes('\t')?'\t':',';
    const rows=[];let row=[],cell='',quoted=false,closed=false,line=1,rowLine=1;
    let start=source.startsWith('\uFEFF')?1:0;
    for(let i=start;i<=source.length;i++){
      const ch=i===source.length?'\n':source[i];
      if(quoted){
        if(ch==='"'){if(source[i+1]==='"'){cell+='"';i++;}else{quoted=false;closed=true;}}
        else if(i===source.length)throw new Error('第 '+rowLine+' 行的引号没有闭合。');
        else {cell+=ch;if(ch==='\n')line++;}
      }else if(ch==='"'&&!cell&&!closed){quoted=true;}
      else if(ch===delimiter||ch==='\n'){
        row.push(cell.trim());cell='';closed=false;
        if(ch==='\n'){
          if(row.some(Boolean)){
            const record={line:rowLine,cells:row};
            if(includeHeader) Object.assign(record,{start,end:i});
            rows.push(record);
          }
          row=[];line++;rowLine=line;start=i+1;
        }
      }else {if(closed&&ch.trim())throw new Error('第 '+rowLine+' 行的引号后有多余文字。');cell+=ch;}
    }
    if(!includeHeader && rows[0]?.cells.some(c=>pasteHeaders.sno.includes(c.toLowerCase()))) rows.shift();
    return rows;
  }

  function guessPasteColumns(cells) {
    const names = cells.map(value=>value.toLowerCase());
    const header = names.some(value=>pasteHeaders.sno.includes(value));
    if (!header) {
      // Preserve the two existing headerless formats. Wider sheets need
      // explicit choices so a serial number cannot silently become a score.
      const standard = cells.length===2 || cells.length===3;
      return {header, sno:standard ? 0 : '', score:standard ? cells.length-1 : '', name:cells.length===3 ? 1 : ''};
    }
    const match = key => {
      const indexes = names.flatMap((name,i)=>pasteHeaders[key].includes(name) ? [i] : []);
      return indexes.length===1 ? indexes[0] : '';
    };
    return {header, sno:match('sno'), score:match('score'), name:match('name')};
  }

  function bindPasteColumns(dialog, input, invalidate) {
    const panel = dialog.querySelector('#paste-columns');
    const header = panel.querySelector('#paste-header');
    const keys = ['sno','score','name'];
    const selects = keys.map(key=>panel.querySelector('#paste-'+key));
    let records = [], syntaxError = null;
    panel.onchange = invalidate;
    input.oninput = () => {
      invalidate();
      panel.hidden = true;
      syntaxError = null;
      try {
        if (input.value.length>200000) throw new Error('数据过长，请每次粘贴不超过 200000 个字符。');
        const parsed = parsePaste(input.value,true);
        if (!parsed.length) { records=[]; return; }
        const cells = parsed[0].cells;
        const sameColumns = records[0]?.cells.length===cells.length && cells.every((c,i)=>c===records[0].cells[i]);
        records = parsed;
        if (!sameColumns) {
          const defaults = guessPasteColumns(cells);
          const options = cells.map((value,i)=>`<option value="${i}">第 ${i+1} 列 · ${esc(value.slice(0,32)||'空白')}</option>`).join('');
          header.checked = defaults.header;
          selects.forEach((select,i)=>{
            select.innerHTML = `<option value="">${keys[i]==='name'?'不核对姓名':'请选择'}</option>`+options;
            select.value = defaults[keys[i]];
          });
        }
        panel.hidden = false;
      } catch (error) { syntaxError = error; }
    };
    return () => {
      if (syntaxError) throw syntaxError;
      const lines = header.checked ? records.slice(1) : records;
      if (!lines.length) throw new Error('请先粘贴至少一行学号和成绩。');
      const indexes = selects.map(select=>select.value);
      const [sno,score,name] = indexes;
      if (!sno || !score) throw new Error('请选择学号列和成绩列。');
      if (new Set(indexes).size!==indexes.length) throw new Error('学号、成绩和姓名需要选择不同的列。');
      return {lines,sno,score,name,width:records[0].cells.length};
    };
  }

  function checkPaste({lines,sno,score,name,width}, students) {
    const members = new Map(students.map(row=>[row.sno,row]));
    const first = new Map(), repeated = new Map();
    for (const {line,cells} of lines) {
      const id = cells[sno];
      if (!id) continue;
      if (first.has(id)) repeated.set(id,line);
      else first.set(id,line);
    }
    const changes = [], errors = [];
    let skipped = 0, unchanged = 0;
    for (const {line,cells,start,end} of lines) {
      const id = cells[sno] || '', raw = cells[score] || '', label = cells[name] || '';
      const member = members.get(id), issues = [];
      if (cells.length!==width) issues.push(`列数不一致，应为 ${width} 列，实际 ${cells.length} 列`);
      if (repeated.has(id)) issues.push(`重复学号（另见第 ${line===first.get(id)?repeated.get(id):first.get(id)} 行）`);
      if (!id) issues.push('学号为空');
      else if (!member) issues.push('学号不在本班');
      else if (label && label!==member.name) issues.push('姓名应为 '+member.name);
      if (raw && member?.examState === 'DEFERRED') issues.push('已批准缓考，请留空成绩，公布后通过缓考核分办理');
      const reason = raw && ScoreEditor.problem(raw);
      if (reason) issues.push(`分数 ${raw}，${reason}`);
      if (issues.length) errors.push({line,start,end,id,label:label||member?.name||'',raw,reason:issues.join('，')});
      else if (!raw) skipped++;
      else if (member.score!=null && Number(member.score)===Number(raw)) unchanged++;
      else changes.push({...member,line,start,end,old:member.score,score:Number(raw)});
    }
    return {changes,errors,skipped,unchanged};
  }

  function exportPasteErrors(errors) {
    // Export only the mapped fields. Escape even quoted formula prefixes,
    // since the source and names may be opened in Excel or WPS.
    const cell = value => {
      let text = String(value);
      if (/^[\s\u0000-\u001f]*[=+@\-＝＋＠－]|^[\u0000-\u001f]/u.test(text)) text = "'" + text;
      return '"' + text.replace(/"/g,'""') + '"';
    };
    const rows = [['原表行号','学号','姓名','成绩','错误原因'],...errors.map(e=>[e.line,e.id,e.label,e.raw,e.reason])];
    const csv = '\uFEFF'+rows.map(row=>row.map(cell).join(',')).join('\r\n')+'\r\n';
    const url = URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8'}));
    const a = document.createElement('a');
    a.href=url; a.download='成绩导入错误行.csv';
    a.click();
    setTimeout(()=>URL.revokeObjectURL(url),1000);
  }

  function paintPastePreview(preview, input, data, {changes,errors,skipped,unchanged}) {
    const replaced = changes.filter(r=>r.old!=null).length;
    const decreased = row => row.old != null && row.score < Number(row.old);
    const lowerCount = changes.filter(decreased).length;
    const pageSize = 20;
    preview.innerHTML = `
      <div class="paste-summary" role="group" tabindex="-1" aria-label="录分预览摘要">
        <span><b>${changes.length}</b> 项变更</span>
        ${lowerCount?`<strong class="paste-lower">其中 ${lowerCount} 人降分</strong>`:''}
        <div class="paste-counts">
          <span>新录 ${changes.length-replaced}</span><span>替换 ${replaced}</span>
          <span>跳过 ${skipped}</span><span>未变 ${unchanged}</span>
        </div>
      </div>
      ${errors.length?`<div class="notice bad paste-issues">
        <strong id="paste-error-count">${errors.length} 行有误，整批暂不写入</strong>
        <ul></ul>
        ${errors.length>pageSize?`<div class="paste-pages">
          <button class="btn ghost" id="paste-prev">上一页</button>
          <span id="paste-page"></span>
          <button class="btn ghost" id="paste-next">下一页</button>
        </div>`:''}
        <button class="btn ghost" id="paste-export-errors">${glyph('download')}导出错误行 CSV</button>
      </div>`:''}
      ${lowerCount && changes.length>4?`<div class="paste-locate">
        <button type="button" class="btn ghost" id="paste-find-lower" aria-controls="paste-changes">定位降分行</button>
        <span id="paste-location"></span><span class="sr-only" id="paste-current-change"></span>
      </div>`:''}
      ${changes.length?`<div class="paste-table-wrap" id="paste-changes" tabindex="0" role="region" aria-label="成绩变更明细"><table>
        <caption>变更预览 · 本班共 ${data.rows.length} 人 · 版本 v${data.version}</caption>
        <thead><tr><th aria-label="原表行号">行号</th><th>学号 / 姓名</th><th>原分数</th><th>新分数</th></tr></thead>
        <tbody>${changes.map(r=>`<tr>
          <td>${r.line}</td>
          <th scope="row"><span class="mono">${esc(r.sno)}</span><small>${esc(r.name)}</small></th>
          <td>${r.old==null?'未录入':fmtScore(r.old)}</td>
          <td><span class="new-score">${fmtScore(r.score)}</span>${decreased(r)?'<small class="paste-lower">降分</small>':''}</td>
        </tr>`).join('')}</tbody>
      </table></div>`:'<p class="reading-note">没有需要修改的成绩。</p>'}
      <p class="reading-note">未粘贴的成员保持原样。暂存后学生仍看不到草稿，需要另行确认公布。</p>`;
    const jump = preview.querySelector('#paste-find-lower');
    if (jump) {
      // Move through the ordered preview without filtering the batch to be saved.
      const scroller = preview.querySelector('#paste-changes');
      const heading = scroller.querySelector('thead');
      const rows = [...scroller.querySelectorAll('tbody tr')].filter((_,i)=>decreased(changes[i]));
      let active = -1;
      jump.onclick = () => {
        rows[active]?.removeAttribute('aria-current');
        active = (active + 1) % rows.length;
        const row = rows[active];
        row.setAttribute('aria-current','true');
        // Keep the column labels, the jump button and the batch actions in view.
        const area = scroller.getBoundingClientRect(), target = row.getBoundingClientRect();
        const middle = (area.top + heading.getBoundingClientRect().height + area.bottom) / 2;
        scroller.scrollTop += (target.top + target.bottom) / 2 - middle;
        jump.textContent = rows.length === 1 ? '定位降分行' : '下一处降分';
        preview.querySelector('#paste-location').textContent =
          `${active + 1} / ${rows.length} · 第 ${row.cells[0].textContent} 行`;
        preview.querySelector('#paste-current-change').textContent =
          `${row.cells[1].innerText}，从 ${row.cells[2].textContent} 分调至 ${row.querySelector('.new-score').textContent} 分`;
      };
    }
    if (!errors.length) return;
    preview.querySelector('#paste-export-errors').onclick = ()=>exportPasteErrors(errors);
    const list = preview.querySelector('.paste-issues ul');
    const prev = preview.querySelector('#paste-prev'), next = preview.querySelector('#paste-next');
    const showErrors = offset=>{
      const batch = errors.slice(offset,offset+pageSize);
      list.innerHTML = batch.map(e=>`<li><button data-paste-line="${e.line}" aria-label="定位第 ${e.line} 行" aria-describedby="paste-error-count paste-error-${e.line}">第 ${e.line} 行</button><span id="paste-error-${e.line}">${esc(e.id||'（空）')} ${esc(e.label)} · ${esc(e.reason)}</span></li>`).join('');
      list.scrollTop = 0;
      list.querySelectorAll('button').forEach((button,index)=>{
        button.onclick = ()=>{
          input.focus();
          input.setSelectionRange(batch[index].start,batch[index].end);
        };
      });
      if (offset || document.activeElement === prev || document.activeElement === next) {
        list.querySelector('button')?.focus();
      }
      if (!prev) return;
      prev.disabled = offset===0;
      next.disabled = offset+batch.length===errors.length;
      prev.onclick = ()=>showErrors(offset-pageSize);
      next.onclick = ()=>showErrors(offset+pageSize);
      preview.querySelector('#paste-page').textContent = `${offset+1}–${offset+batch.length} / ${errors.length} 行`;
    };
    showErrors(0);
  }

  async function readWholeSheet(url) {
    const first=await api('GET',url+'?page=1&pageSize=100');
    if(first.locked)throw new Error('本班成绩已公布，不能再导入分数。');
    if(!Number.isSafeInteger(first.version)||first.pageSize!==100||!Number.isSafeInteger(first.total)||first.total<0)
      throw new Error('成绩单信息不完整，请重新预览。');
    const pageCount=Math.ceil(first.total/first.pageSize);
    const readPass=async(firstPage)=>{
      const rows=[];
      for(let page=1;page<=pageCount;page++){
        const chunk=page===1 && firstPage ? firstPage : await api('GET',url+`?page=${page}&pageSize=100`);
        if(chunk.version!==first.version||chunk.total!==first.total||chunk.locked!==false||chunk.page!==page||chunk.pageSize!==first.pageSize||
           chunk.scoresheetId!==ws.sheet.scoresheetId||chunk.groupId!==ws.groupId||chunk.courseId!==ws.courseId||
           chunk.classTotal!==first.total||chunk.componentMode!==false||chunk.rosterIssue||
           chunk.scores.length!==Math.min(first.pageSize,first.total-rows.length))
          throw new Error('成绩或班级成员在读取期间发生了变化，请重新预览。');
        rows.push(...chunk.scores);
      }
      return rows;
    };
    // Recheck identities as well as version and totals across all pages.
    const rows=await readPass(first);
    if(rows.length!==first.total||new Set(rows.map(r=>r.studentId)).size!==first.total)throw new Error('未能完整读取本班成员，请重新预览。');
    const verified=await readPass();
    const identity=row=>`${row.studentId}\u0000${row.sno}\u0000${row.name}`;
    if(verified.length!==rows.length||verified.some((row,index)=>identity(row)!==identity(rows[index])))
      throw new Error('班级成员在读取期间发生了变化，请重新预览。');
    return {version:first.version,rows,verified};
  }

  function openPaste() {
    if(ScoreEditor.readOnly())return;
    if(isDirty()){toast('请先暂存当前页的修改，再粘贴录分。',true);return;}
    const course=ws.courseId,group=ws.groupId,token=Store.token,route=location.hash;
    const url=`/api/teacher/courses/${encodeURIComponent(course)}/scoresheets/${encodeURIComponent(group)}`;
    const d=document.createElement('dialog');d.className='modal-mask paste-dialog';
    const groupName=ws.data.groups.find(g=>g.groupId===group)?.className||'';
    d.innerHTML=`<div class="modal">
      <div class="paste-heading"><div class="dialog-icon">${glyph('clipboard-list')}</div><div>
        <h3>粘贴录分</h3><p class="sub">${esc(ws.data.name)} · ${esc(groupName)}</p>
      </div></div>
      <ol class="paste-steps"><li><b>1</b>粘贴表格</li><li><b>2</b>选列核对</li><li><b>3</b>暂存草稿</li></ol>
      <label for="paste-data">表格数据</label>
      <p class="paste-help" id="paste-help">从 Excel / WPS 复制单元格，或粘贴 CSV。可自选列顺序，学号请保留前导零。空白成绩跳过，0 分有效。</p>
      <textarea class="input" id="paste-data" rows="4" autocomplete="off" spellcheck="false" aria-describedby="paste-help" placeholder="学号&#9;成绩&#10;2026010101&#9;78&#10;2026010102&#9;0"></textarea>
      <fieldset id="paste-columns" hidden>
        <legend>核对列对应关系</legend>
        <label class="paste-header"><input type="checkbox" id="paste-header"> 首行为表头</label>
        <div>
          <div><label for="paste-sno">学号列</label><select id="paste-sno" class="input"></select></div>
          <div><label for="paste-score">成绩列</label><select id="paste-score" class="input"></select></div>
          <div><label for="paste-name">姓名列（可选）</label><select id="paste-name" class="input"></select></div>
        </div>
      </fieldset>
      <div class="paste-check">
        <div id="paste-preview" role="status" aria-live="polite"><p class="reading-note">预览只核对数据，不会写入或公布成绩。</p></div>
        <div class="actions"><button class="btn ghost" id="paste-cancel">取消</button><button class="btn ghost" id="paste-review">预览变更</button><button class="btn" id="paste-save" disabled>暂存这批成绩</button></div>
      </div>
    </div>`;
    mountModal(d);
    const input=d.querySelector('#paste-data'),preview=d.querySelector('#paste-preview'),review=d.querySelector('#paste-review'),save=d.querySelector('#paste-save'),cancel=d.querySelector('#paste-cancel');
    let snapshot=null,ticket=0,saving=false;
    const alive=()=>d.isConnected&&d.open&&token===Store.token&&route===location.hash&&course===ws.courseId&&group===ws.groupId;
    cancel.onclick=()=>{if(!saving)d.close();};
    const columns=d.querySelector('#paste-columns');
    const readColumns=bindPasteColumns(d,input,()=>{
      ticket++; snapshot=null; save.disabled=true;
      preview.innerHTML='<p class="reading-note">数据或列选项已修改，请重新预览。</p>';
    });
    function presentPreview() {
      // A disabled action releases focus. Keep any focus the user moved while waiting.
      if (!alive() || ![document.body, d, review, save].includes(document.activeElement)) return;
      const check = preview.closest('.paste-check');
      check.scrollIntoView({block:check.offsetHeight > d.clientHeight ? 'start' : 'nearest'});
      const target = preview.querySelector('[data-paste-line]') ||
        preview.querySelector('.paste-summary, .notice');
      if (!target) return;
      if (target.matches('.notice')) target.tabIndex = -1;
      target.focus({preventScroll:true});
      target.scrollIntoView({block:'nearest'});
    }
    review.onclick=async()=>{
      const attempt=++ticket; save.disabled=true; snapshot=null; review.disabled=true;
      preview.innerHTML='<p class="reading-note">正在核对本班全部成员…</p>';
      try{
        const mapping=readColumns();
        const data=await readWholeSheet(url);
        if(!alive()||ticket!==attempt)return;
        const result=checkPaste(mapping,data.rows);
        paintPastePreview(preview,input,data,result);
        if(!result.errors.length&&result.changes.length){
          const scores=ScoreEditor.pasteSubmission(data,result.changes);
          snapshot={data,result,scores};
          save.disabled=false;
        }
      }catch(e){if(alive()&&ticket===attempt)preview.innerHTML=`<div class="notice bad">${esc(e.message)}</div>`;}
      finally{
        if (d.isConnected) review.disabled=false;
        if (ticket===attempt) presentPreview();
      }
    };
    save.onclick=()=>submitBatch(snapshot,false);

    async function submitBatch(draft,checkOnly){
      if(!draft||saving||!alive())return;
      const view=Enterprise.scope(app.firstElementChild), sheet=ws.sheet;
      const current=()=>alive()&&view.current()&&sheet===ws.sheet;
      const expected=draft.data.version+1;
      let acknowledged=false;
      snapshot=null;saving=true;save.disabled=true;review.disabled=true;input.disabled=true;cancel.disabled=true;
      columns.disabled=true;
      const releaseWrite=protectSheetWrite();
      preview.setAttribute('aria-busy','true');
      try{
        if(!checkOnly){
          const payload=ScoreEditor.saveRequest(draft.data.version,draft.scores,draft.result.changes);
          const result=await Enterprise.request(view,'PUT',url,payload);
          if(!current())return;
          acknowledged=true;
          if(result?.version!==expected)throw new Error('回执版本与预览不符');
        }
        preview.textContent='正在核对全班名单和分数…';
        const data=await ScoreEditor.verifyPaste(view,sheet,draft.data,draft.result.changes);
        if(!current())return;
        d.close();
        applySheet(data);
        app.querySelector('#paste-scores')?.focus({preventScroll:true});
        toast(`已暂存 ${draft.result.changes.length} 项成绩（v${data.version}），尚未公布`);
      }catch(e){
        if(!current())return;
        if(checkOnly||acknowledged||!e.status||e.status>=500||e.body?.uncertain){
          preview.innerHTML=`<div class="notice bad"><div><strong>暂存结果待核对，粘贴内容已保留。</strong>
            <p>请先核对服务器记录，不要重复提交。如有其他修改，请重新预览。</p>
            <button class="btn ghost" id="paste-check" type="button">只核对，不重提</button></div></div>`;
          const check=preview.querySelector('#paste-check');
          check.onclick=()=>submitBatch(draft,true);
          check.focus();
          return;
        }
        let issues=e.error==='INVALID_SCORE' ? e.body.fieldErrors : null;
        if(e.error==='STALE_VERSION' && Array.isArray(e.body.latestValues)) {
          const members=new Set(e.body.latestValues.map(row=>row.studentId));
          issues=draft.result.changes.filter(row=>!members.has(row.studentId)).map(row=>({
            studentId:row.studentId,reason:'该学生已不在本成绩单中，请核对名单后重新预览'
          }));
        }
        if(Array.isArray(issues)) {
          const byId=new Map(draft.result.changes.map(row=>[row.studentId,row]));
          const errors=issues.flatMap(error=>{
            const row=byId.get(error.studentId);
            return row ? [{...row,id:row.sno,label:row.name,raw:row.score,reason:error.reason}] : [];
          });
          if(errors.length) {
            paintPastePreview(preview,input,draft.data,{...draft.result,changes:[],errors});
            presentPreview();
            return;
          }
        }
        const hint=e.error==='STALE_VERSION'?'成绩已在另一窗口更新。粘贴文本仍在，请重新预览并核对最新分数后再暂存。':e.error==='SHEET_LOCKED'?'本班已被另一窗口公布，不能再写入。粘贴文本已保留。':'暂存未能确认成功。文本已保留，请重新预览服务端当前数据后再决定。';
        preview.innerHTML=`<div class="notice bad"><div><strong>${esc(hint)}</strong><p>${esc(e.message)}</p></div></div>`;
        presentPreview();
      }finally{
        releaseWrite();
        saving=false;
        if(d.isConnected){preview.removeAttribute('aria-busy');review.disabled=false;columns.disabled=false;input.disabled=false;cancel.disabled=false;}
      }
    }
    input.focus();
  }

  return {catalog,overview,studentDetail,openPaste,parsePaste};
})();
