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

  function catalog(items) {
    if (catalogState.token !== Store.token) catalogState = {token:Store.token, q:'', status:'all', sort:'priority', view:'cards'};
    const st = catalogState;
    const total = items.reduce((n, c) => ({members:n.members+c.stats.totalStudents, missing:n.missing+c.stats.notRecorded, failed:n.failed+c.stats.failed}), {members:0, missing:0, failed:0});
    const counts = key => items.filter(c => courseState(c) === key).length;
    const empty = emptyState({icon:ICON.book, title:'还没有课程', desc:'先创建课程，再按班加入成员。课程目录会显示每门课的录入进度。', action:'新建课程', actionId:'new-course-empty'});
    app.innerHTML = shell({activeKey:'courses', sideTitle:'我的课程',
      sideHtml:items.map(c => `<a class="side-row" href="${overviewUrl(c.courseId)}"><span class="badge ${badgeClass(c.courseId)}">${esc(c.name.slice(0,1))}</span><span class="grow">${esc(c.name)}</span></a>`).join('') + '<h2>快捷入口</h2><button class="side-row" id="new-course-side">＋ 新建课程</button>',
      topTitle:'全部课程', topMeta:`${items.length} 门课程 · ${total.members} 选课人次`,
      topRight:`<button class="btn" id="new-course">${ICON.plus}新建课程</button>`,
      body:`${pageIntro('教学资料库','我的课程','从一门课程开始，安排班级、补齐成绩，再交给学生。')}
        <div class="catalog-summary stats"><div class="stat-card info"><div class="label">选课人次</div><div class="value">${total.members}</div><div class="note">${items.length} 门任教课程</div></div><div class="stat-card warn"><div class="label">待补录成绩</div><div class="value">${total.missing}</div><div class="note">${counts('pending')} 门课程仍有空分</div></div><div class="stat-card bad"><div class="label">低于及格线</div><div class="value">${total.failed}</div><div class="note">含草稿 · 通过线 60 分</div></div></div>
        ${items.length ? `<section aria-label="课程目录"><div class="catalog-toolbar"><div class="input-wrap catalog-search">${ICON.search}<input class="input" type="search" id="catalog-search" aria-label="搜索课程" placeholder="搜索课程名称或代码" value="${esc(st.q)}"></div><label class="select-label">课程状态<select class="input" id="catalog-status"><option value="all">全部课程（${items.length}）</option><option value="pending">待补录（${counts('pending')}）</option><option value="complete">录分完整（${counts('complete')}）</option><option value="empty">暂无成员（${counts('empty')}）</option></select></label><label class="select-label">排序<select class="input" id="catalog-sort"><option value="priority">优先处理待办</option><option value="name">课程名称</option><option value="members">成员最多</option></select></label><div class="view-switch" role="group" aria-label="课程显示方式"><button class="icon-button" data-catalog-view="cards" aria-label="卡片视图" title="卡片视图">${glyph('layout-dashboard')}</button><button class="icon-button" data-catalog-view="list" aria-label="列表视图" title="列表视图">${glyph('rows-3')}</button></div></div><div class="catalog-caption"><h2>课程目录</h2><span id="catalog-count" role="status"></span></div><div id="catalog-results"></div></section>` : empty}`,
      footLeft:`${items.length} 门课程 · ${total.members} 选课人次`, footRight:'统计包含草稿 · '+nowText()});
    bindShell();
    ['new-course','new-course-side','new-course-empty'].forEach(id => {const b=document.getElementById(id); if(b) b.onclick=openCreateCourse;});
    if (!items.length) return;
    const query = document.getElementById('catalog-search'), status=document.getElementById('catalog-status'), sort=document.getElementById('catalog-sort');
    status.value=st.status; sort.value=st.sort;
    const host=document.getElementById('catalog-results');
    function paint() {
      const q=st.q.trim().toLocaleLowerCase();
      const selected=items.filter(c => (!q || `${c.name} ${c.code}`.toLocaleLowerCase().includes(q)) && (st.status==='all' || courseState(c)===st.status));
      selected.sort((a,b) => st.sort==='name' ? a.name.localeCompare(b.name,'zh-CN') : st.sort==='members' ? b.stats.totalStudents-a.stats.totalStudents : b.stats.notRecorded-a.stats.notRecorded || b.stats.totalStudents-a.stats.totalStudents);
      document.getElementById('catalog-count').textContent=`显示 ${selected.length} / ${items.length} 门`;
      document.querySelectorAll('[data-catalog-view]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.catalogView===st.view)));
      if (!selected.length) {
        host.innerHTML=emptyState({icon:ICON.search,title:'没有匹配的课程',desc:'试试其他课程名称、代码或状态。全部课程的数据仍保留在上方。',action:'清除条件',actionId:'catalog-clear'});
        document.getElementById('catalog-clear').onclick=()=>{st.q='';st.status='all';query.value='';status.value='all';paint();query.focus();};
        return;
      }
      host.innerHTML=st.view==='cards' ? `<div class="course-grid">${selected.map(c=>{
        const recorded=c.stats.totalStudents-c.stats.notRecorded;
        return `<article class="course-card ${badgeClass(c.courseId)}"><header><span class="course-emblem">${glyph('book-open')}</span><span class="chip ${tone(c)}">${stateLabel(c)}</span></header><p class="course-code mono">${esc(c.code)}</p><h3><a href="${overviewUrl(c.courseId)}">${esc(c.name)}</a></h3><div class="course-counts"><span>${glyph('users-round')}${c.stats.totalStudents} 名成员</span><span>${c.stats.failed} 项低于 60</span></div><div class="progress-label"><span>成绩录入</span><b>${recorded} / ${c.stats.totalStudents}</b></div><div class="course-progress" role="meter" aria-label="${esc(c.name)}录入进度" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${percent(recorded,c.stats.totalStudents)}"><i style="width:${percent(recorded,c.stats.totalStudents)}%"></i></div><footer><a class="course-open" href="${overviewUrl(c.courseId)}">课程总览 ${glyph('arrow-up-right')}</a><button class="btn text danger" data-catalog-delete="${esc(c.courseId)}" aria-label="删除 ${esc(c.name)}">删除</button></footer></article>`;
      }).join('')}</div>` : `<div class="panel"><table class="course-list"><thead><tr><th></th><th>课程 / 代码</th><th class="num">成员</th><th class="num">待补录</th><th>录入状态</th><th></th></tr></thead><tbody>${selected.map(c=>`<tr><td><span class="badge ${badgeClass(c.courseId)}">${esc(c.name.slice(0,1))}</span></td><td><a class="row-link" href="${overviewUrl(c.courseId)}">${esc(c.name)}</a><div class="muted mono">${esc(c.code)} · ${c.stats.totalStudents} 名成员</div></td><td class="num">${c.stats.totalStudents}</td><td class="num">${c.stats.notRecorded}</td><td><span class="chip ${tone(c)}">${stateLabel(c)}</span></td><td><button class="btn text danger" data-catalog-delete="${esc(c.courseId)}" aria-label="删除 ${esc(c.name)}">删除</button></td></tr>`).join('')}</tbody></table></div>`;
    }
    host.onclick=e=>{const b=e.target.closest('[data-catalog-delete]');if(!b)return;const c=items.find(c=>c.courseId===b.dataset.catalogDelete);confirmDeleteCourse(c.courseId,c.name,c.code);};
    query.oninput=()=>{st.q=query.value;paint();};
    status.onchange=()=>{st.status=status.value;paint();};
    sort.onchange=()=>{st.sort=sort.value;paint();};
    document.querySelectorAll('[data-catalog-view]').forEach(b=>b.onclick=()=>{st.view=b.dataset.catalogView;paint();});
    paint();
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
      course=list.items.find(c=>c.courseId===id);groups=book.groups.filter(g=>g.courseId===id && g.groupId);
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
      topTitle:course.name,topMeta:course.code,topRight:next?`<a class="btn" href="${sheetUrl(id,next.groupId)}">${glyph('notebook-pen')}继续录分</a>`:'',
      body:`<div id="course-overview">${pageIntro('课程档案',course.name,course.code+' · '+(course.ownerName || Store.me.name))}${workspaceTabs('overview')}
        <dl class="overview-stats"><div><dt>成绩录入进度</dt><dd id="course-recorded">${recorded} / ${members}</dd><small>已录入 / 全课成员</small></div><div><dt>教学班级</dt><dd>${groups.length}</dd><small>按加入时的班级分组</small></div><div><dt>已公布班级</dt><dd>${published} / ${groups.length}</dd><small>学生可查看已公布成绩</small></div></dl>
        <div class="overview-columns"><section><div class="section-head"><h2>班级工作台</h2><span class="muted">${groups.length} 个分组</span></div><div id="course-groups">${ordered.length ? ordered.map(g=>{
          const locked=g.status==='CONFIRMED',missing=g.members-g.recorded;
          return `<a class="class-progress-row" data-overview-group="${esc(g.groupId)}" href="${sheetUrl(id,g.groupId)}"><span class="badge ${badgeClass(g.groupId)}">${esc(shortLabel(g.className))}</span><span class="class-progress-copy"><strong>${esc(g.className)}</strong><span>${g.recorded} / ${g.members} 已录入${missing?' · 尚缺 '+missing+' 项':''}</span><span class="course-progress"><i style="width:${percent(g.recorded,g.members)}%"></i></span></span><span class="chip ${locked?'ok':missing?'warn':'info'}">${locked?'已公布':missing?'待补录':'待确认'}</span>${glyph('chevron-right')}</a>`;
        }).join('') : emptyState({title:'先为课程加入成员',desc:'按班加入后，每个班级的进度会显示在这里。',action:'按班加入成员',actionId:'overview-add'})}</div></section><section><div class="section-head"><h2>本课成绩分布</h2></div><div class="mode-switch" role="group" aria-label="课程成绩统计口径"><button data-overview-mode="all" aria-pressed="true">含草稿</button><button data-overview-mode="published" aria-pressed="false">仅已公布</button></div><div id="course-distribution"></div><p class="reading-note">按当前统计口径计算；未录入不计入，真实零分计入。</p></section></div>
        <aside class="workflow-note">${glyph('list-checks')}<div><strong>从录入到反馈，每一步都有边界。</strong><p>暂存只保存草稿；确认公布会锁定本班分数。公布后仍可写评语，并导出本班成绩。</p></div></aside></div>`,
      footLeft:`${groups.length} 个班级 · ${members} 名成员`,footRight:'本课程数据 · '+nowText()});
    bindShell();
    document.querySelectorAll('[data-tab]').forEach(b=>b.onclick=()=>{if(b.dataset.tab!=='overview')go(courseUrl(id)+'?view='+b.dataset.tab);});
    const add=document.getElementById('overview-add');if(add)add.onclick=()=>go(courseUrl(id));
    const chart=document.getElementById('course-distribution');
    chart.innerHTML=Gradebook.distribution(groups,'all');
    document.querySelectorAll('[data-overview-mode]').forEach(b=>b.onclick=()=>{const mode=b.dataset.overviewMode;document.querySelectorAll('[data-overview-mode]').forEach(el=>el.setAttribute('aria-pressed',String(el===b)));chart.innerHTML=Gradebook.distribution(groups.filter(g=>mode==='all'||g.status==='CONFIRMED'),mode);});
  }

  async function studentDetail(id) {
    const token=Store.token,route=location.hash;
    app.innerHTML=shell({activeKey:'grades',sideTitle:'我的学习',sideHtml:`<a class="side-row" href="#/student/grades">${glyph('chevron-left')}我的课程与成绩</a>`,topTitle:'课程成绩详情',body:skeletonRows(3)});
    bindShell();const marker=app.querySelector('.shell');
    const current=()=>marker.isConnected&&Store.token===token&&location.hash===route;
    let data, me;
    try {
      [data,me]=await Promise.all([api('GET','/api/student/courses'),api('GET','/api/student/me')]);
    }catch(e){if(current()){marker.querySelector('.body-inner').innerHTML=errorState(e,'retry-detail');document.getElementById('retry-detail').onclick=()=>studentDetail(id);}return;}
    if(!current())return;
    stuCache = {me, data, token};
    const c=data.items.find(c=>c.courseId===id);
    if(!c){marker.querySelector('.body-inner').innerHTML=emptyState({title:'未找到这门课程',desc:'这门课程不在你的选课记录中。',action:'返回我的课程',actionId:'detail-back'});document.getElementById('detail-back').onclick=()=>go('#/student/grades');return;}
    const pub=c.publishStatus==='PUBLISHED'&&c.score!=null,passed=c.passStatus==='PASSED';
    app.innerHTML=shell({activeKey:'grades',sideTitle:'我的学习',sideHtml:`<a class="side-row" href="#/student/grades">${glyph('chevron-left')}我的课程与成绩</a><div class="side-row active">${glyph('file-text')}${esc(c.name)}</div><h2>学生信息</h2><div class="side-row">${esc(me.name)} · ${esc(me.sno)}</div>`,
      topTitle:'课程成绩详情',topRight:`<button class="btn ghost icon-button" id="refresh-detail" aria-label="刷新课程成绩" title="刷新课程成绩">${glyph('refresh-cw')}</button>`,
      body:`<article id="student-course-detail"><a class="back-link" href="#/student/grades">${glyph('chevron-left')}返回我的课程</a>${pageIntro('我的课程 · '+c.code,c.name)}
        <div class="student-detail-grid"><section class="grade-ticket ${pub?'':'unpublished'}" aria-label="课程成绩"><div class="ticket-top">${glyph(pub?'file-check-2':'clock-3')}<span>${pub?'已公布成绩':'等待教师公布'}</span></div>${pub?`<div class="ticket-score"><strong id="detail-score">${Number(c.score).toFixed(1)}</strong><span>/ 100</span></div><span class="chip ${passed?'ok':'bad'}">${passed?'已通过':'未通过'}</span><div class="score-scale" aria-hidden="true"><i style="width:${Number(c.score)}%"></i><b></b></div><p>通过线 60 分 · ${passed?'已达到通过要求':'尚未达到通过要求'}</p>`:`<div class="unpublished-mark">${glyph('clock-3')}</div><h2>成绩尚未公布</h2><p>教师公布后，你会在这里看到分数与反馈。未公布不等于零分，也不计入均分。</p>`}<footer>${esc(me.name)}<span class="mono">${esc(me.sno)}</span></footer></section>
        <section class="feedback-sheet"><div class="section-head"><h2>教师反馈</h2>${glyph('square-pen')}</div>${pub?`<div class="feedback-copy">${c.feedback?`<span class="quote-mark" aria-hidden="true">“</span><p>${esc(c.feedback)}</p>`:`<div class="quiet-feedback">${glyph('circle-dashed')}<h3>暂时没有评语</h3><p>成绩已公布。教师添加反馈后，刷新即可查看。</p></div>`}</div><p class="reading-note">这份反馈仅你本人可见。需要了解评分细节时，可向任课教师询问。</p>`:`<div class="quiet-feedback">${glyph('lock-keyhole')}<h3>随成绩一起公开给你</h3><p>草稿分数和草稿反馈不会显示在学生页面。</p></div>`}<dl class="detail-facts"><div><dt>课程代码</dt><dd class="mono">${esc(c.code)}</dd></div><div><dt>当前班级</dt><dd>${esc(me.className||'未分班')}</dd></div><div><dt>数据更新</dt><dd>${nowText()}</dd></div></dl></section></div>
        <div class="detail-next"><div>${glyph('file-text')}<span>查看所有已公布成绩与教师反馈</span></div><a class="btn ghost" href="#/student/report">个人成绩单 ${glyph('arrow-right')}</a></div></article>`,footLeft:pub?'仅本人已公布成绩':'成绩未公布 · 不展示草稿',footRight:'我的学业记录'});
    bindShell();document.getElementById('refresh-detail').onclick=()=>studentDetail(id);
  }

  function bindStudentTools() {
    const query=document.getElementById('student-course-search'), sort=document.getElementById('student-course-sort');
    if(!query)return;
    const table=document.querySelector('.student-courses'), rows=table?[...table.tBodies[0].rows]:[];
    const empty=document.getElementById('student-search-empty'),count=document.getElementById('student-match-count');
    function paint(){
      const q=query.value.trim().toLocaleLowerCase();
      rows.sort((a,b)=>sort.value==='score' ? Number(b.dataset.score)-Number(a.dataset.score) : sort.value==='name' ? a.dataset.name.localeCompare(b.dataset.name,'zh-CN') : Number(a.dataset.order)-Number(b.dataset.order));
      rows.forEach(row=>{row.hidden=!row.dataset.search.includes(q);table.tBodies[0].append(row);});
      const n=rows.filter(row=>!row.hidden).length;
      if(table)table.hidden=!n;empty.hidden=Boolean(n)||!rows.length;
      count.textContent=`${n} / ${rows.length} 门`;
    }
    query.oninput=paint;sort.onchange=paint;
    document.getElementById('student-clear-search').onclick=()=>{query.value='';paint();query.focus();};paint();
  }

  // Parse a two- or three-column spreadsheet without interpreting formulas.
  // Quoted CSV names may contain commas; TSV from Excel/WPS is accepted too.
  function parsePaste(text) {
    const source=text.replace(/^\uFEFF/,'').replace(/\r\n?/g,'\n');
    const delimiter=source.split('\n').find(line=>line.trim())?.includes('\t')?'\t':',';
    const rows=[];let row=[],cell='',quoted=false,closed=false,line=1,rowLine=1;
    for(let i=0;i<=source.length;i++){
      const ch=i===source.length?'\n':source[i];
      if(quoted){
        if(ch==='"'){if(source[i+1]==='"'){cell+='"';i++;}else{quoted=false;closed=true;}}
        else if(i===source.length)throw new Error('第 '+rowLine+' 行的引号没有闭合。');
        else {cell+=ch;if(ch==='\n')line++;}
      }else if(ch==='"'&&!cell&&!closed){quoted=true;}
      else if(ch===delimiter||ch==='\n'){
        row.push(cell.trim());cell='';closed=false;
        if(ch==='\n'){if(row.some(Boolean))rows.push({line:rowLine,cells:row});row=[];line++;rowLine=line;}
      }else {if(closed&&ch.trim())throw new Error('第 '+rowLine+' 行的引号后有多余文字。');cell+=ch;}
    }
    if(rows.length&&['学号','sno','student number'].includes(rows[0].cells[0].toLowerCase()))rows.shift();
    return rows;
  }

  async function readWholeSheet(url) {
    const first=await api('GET',url+'?page=1&pageSize=100');
    if(first.locked)throw new Error('本班成绩已公布，不能再导入分数。');
    const pageCount=Math.ceil(first.total/first.pageSize);
    const readPass=async()=>{
      const rows=[];
      for(let page=1;page<=pageCount;page++){
        const chunk=await api('GET',url+`?page=${page}&pageSize=100`);
        if(chunk.version!==first.version||chunk.total!==first.total||chunk.locked||chunk.page!==page||chunk.pageSize!==first.pageSize)
          throw new Error('班级数据在读取过程中发生了变化，请重新预览。');
        rows.push(...chunk.scores);
      }
      return rows;
    };
    // Membership writes do not advance the scoresheet version. A second identity
    // pass catches same-count remove/add races that version+total alone miss.
    const rows=[...first.scores];
    for(let page=2;page<=pageCount;page++){
      const chunk=await api('GET',url+`?page=${page}&pageSize=100`);
      if(chunk.version!==first.version||chunk.total!==first.total||chunk.locked||chunk.page!==page||chunk.pageSize!==first.pageSize)
        throw new Error('班级数据在读取过程中发生了变化，请重新预览。');
      rows.push(...chunk.scores);
    }
    if(rows.length!==first.total||new Set(rows.map(r=>r.studentId)).size!==first.total)throw new Error('未能完整读取本班成员，请重新预览。');
    const verified=await readPass();
    const identity=row=>`${row.studentId}\u0000${row.sno}\u0000${row.name}`;
    if(verified.length!==rows.length||verified.some((row,index)=>identity(row)!==identity(rows[index])))
      throw new Error('班级成员在读取期间发生了变化，请重新预览。');
    return {version:first.version,rows};
  }

  function openPaste() {
    if(ws.locked)return;
    if(isDirty()){toast('请先暂存当前页的修改，再粘贴录分。',true);return;}
    const course=ws.courseId,group=ws.groupId,token=Store.token,route=location.hash;
    const url=`/api/teacher/courses/${encodeURIComponent(course)}/scoresheets/${encodeURIComponent(group)}`;
    const d=document.createElement('dialog');d.className='modal-mask paste-dialog';
    const groupName=ws.data.groups.find(g=>g.groupId===group)?.className||'';
    d.innerHTML=`<div class="modal"><div class="paste-heading"><div class="dialog-icon">${glyph('clipboard-list')}</div><span class="eyebrow">从表格到成绩册</span></div><h3>粘贴录分</h3><p class="sub">${esc(ws.data.name)} · ${esc(groupName)}</p><ol class="paste-steps"><li><b>1</b>粘贴表格</li><li><b>2</b>核对变更</li><li><b>3</b>暂存草稿</li></ol><label for="paste-data">表格数据</label><p class="paste-help" id="paste-help">支持「学号、成绩」或「学号、姓名、成绩」两/三列。复制 Excel / WPS 单元格或粘贴 CSV，可带表头。空白成绩跳过，0 分有效。</p><textarea class="input" id="paste-data" rows="6" maxlength="200000" spellcheck="false" aria-describedby="paste-help" placeholder="学号&#9;成绩&#10;2026010101&#9;78&#10;2026010102&#9;0"></textarea><div id="paste-preview" role="status" aria-live="polite"><p class="reading-note">预览只核对数据，不会写入或公布成绩。</p></div><div class="actions"><button class="btn ghost" id="paste-cancel">取消</button><button class="btn ghost" id="paste-review">预览变更</button><button class="btn" id="paste-save" disabled>暂存这批成绩</button></div></div>`;
    mountModal(d);
    const input=d.querySelector('#paste-data'),preview=d.querySelector('#paste-preview'),review=d.querySelector('#paste-review'),save=d.querySelector('#paste-save'),cancel=d.querySelector('#paste-cancel');
    let snapshot=null,ticket=0,saving=false;
    const alive=()=>d.isConnected&&d.open&&token===Store.token&&route===location.hash&&course===ws.courseId&&group===ws.groupId;
    cancel.onclick=()=>{if(!saving)d.close();};
    input.oninput=()=>{ticket++;snapshot=null;save.disabled=true;preview.innerHTML='<p class="reading-note">数据已修改，请重新预览。</p>';};
    review.onclick=async()=>{
      const attempt=++ticket;save.disabled=true;snapshot=null;review.disabled=true;
      preview.innerHTML='<p class="reading-note">正在核对本班全部成员…</p>';
      try{
        if(input.value.length>200000)throw new Error('数据过长，请每次粘贴不超过 200000 个字符。');
        const lines=parsePaste(input.value);if(!lines.length)throw new Error('请先粘贴至少一行学号和成绩。');
        const data=await readWholeSheet(url);if(!alive()||ticket!==attempt)return;
        const members=new Map(data.rows.map(r=>[r.sno,r])),seen=new Set(),changes=[],errors=[];let skipped=0,unchanged=0;
        for(const {line,cells} of lines){
          if(cells.length!==2&&cells.length!==3){errors.push(`第 ${line} 行：应为 2 或 3 列。`);continue;}
          const [sno]=cells,raw=cells.at(-1),member=members.get(sno);
          if(seen.has(sno))errors.push(`第 ${line} 行：重复学号 ${sno}。`);seen.add(sno);
          if(!member){errors.push(`第 ${line} 行：学号 ${sno||'（空）'} 不在本班。`);continue;}
          if(cells.length===3&&cells[1]&&cells[1]!==member.name){errors.push(`第 ${line} 行：${sno} 的姓名应为 ${member.name}。`);continue;}
          if(!raw){skipped++;continue;}
          if(!/^(?:\d+(?:\.\d)?|\.\d)$/.test(raw)||Number(raw)>100){errors.push(`第 ${line} 行：${sno} 的分数 ${raw} 不符合 0—100、最多一位小数。`);continue;}
          const score=Number(raw);
          if(member.score!=null&&Number(member.score)===score){unchanged++;continue;}
          changes.push({...member,old:member.score,score});
        }
        const replaced=changes.filter(r=>r.old!=null).length;
        preview.innerHTML=`<div class="paste-summary"><span><b>${changes.length}</b> 项变更</span><span>新录 ${changes.length-replaced}</span><span>替换 ${replaced}</span><span>跳过 ${skipped}</span><span>未变 ${unchanged}</span></div>${errors.length?`<div class="notice bad"><div><strong>${errors.length} 处问题，整批暂不写入</strong><ul>${errors.slice(0,20).map(e=>`<li>${esc(e)}</li>`).join('')}</ul>${errors.length>20?'<p>仅列出前 20 处，请分批修正后重新预览。</p>':''}</div></div>`:''}${changes.length?`<div class="paste-table-wrap"><table><caption>变更预览 · 本班共 ${data.rows.length} 人 · 版本 v${data.version}</caption><thead><tr><th>学号 / 姓名</th><th>原分数</th><th>新分数</th></tr></thead><tbody>${changes.map(r=>`<tr><th scope="row"><span class="mono">${esc(r.sno)}</span><small>${esc(r.name)}</small></th><td>${r.old==null?'未录入':fmtScore(r.old)}</td><td class="new-score">${fmtScore(r.score)}</td></tr>`).join('')}</tbody></table></div>`:'<p class="reading-note">没有需要修改的成绩。</p>'}<p class="reading-note">未粘贴的成员保持原样。暂存后学生仍看不到草稿，需要另行确认公布。</p>`;
        if(!errors.length&&changes.length){snapshot={version:data.version,scores:changes.map(r=>({studentId:r.studentId,score:r.score}))};save.disabled=false;}
      }catch(e){if(alive()&&ticket===attempt)preview.innerHTML=`<div class="notice bad">${esc(e.message)}</div>`;}
      finally{if(d.isConnected)review.disabled=false;}
    };
    save.onclick=async()=>{
      if(!snapshot||saving||!alive())return;
      const payload=snapshot;snapshot=null;saving=true;save.disabled=true;review.disabled=true;input.disabled=true;cancel.disabled=true;
      preview.setAttribute('aria-busy','true');
      try{
        const result=await api('PUT',url,payload);
        if(!alive())return;d.close();toast(`已暂存 ${payload.scores.length} 项成绩（v${result.version}），尚未公布`);await loadSheet();
      }catch(e){
        if(!alive())return;
        const hint=e.error==='STALE_VERSION'?'成绩已在另一窗口更新。粘贴文本仍在，请重新预览并核对最新分数后再暂存。':e.error==='SHEET_LOCKED'?'本班已被另一窗口公布，不能再写入。粘贴文本已保留。':'暂存未能确认成功。文本已保留，请重新预览服务端当前数据后再决定。';
        preview.innerHTML=`<div class="notice bad"><div><strong>${esc(hint)}</strong><p>${esc(e.message)}</p></div></div>`;
      }finally{saving=false;if(d.isConnected){preview.removeAttribute('aria-busy');review.disabled=false;input.disabled=false;cancel.disabled=false;}}
    };
    input.focus();
  }

  return {catalog,overview,studentDetail,bindStudentTools,openPaste,parsePaste};
})();
