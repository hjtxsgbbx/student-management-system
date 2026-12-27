/* Keep the selected term and page in the URL so Back returns to the same task. */
const OfficeFilters = (() => {
  const selections = () => new URLSearchParams(location.hash.split('?')[1] || '');
  const categories = {full:'名额已满',pending:'待审批',missing:'公布后缺分',setup:'开课未完成'};
  function query(tab) {
    if (!['home','terms','handoff','alerts'].includes(tab)) return '';
    const filters = new URLSearchParams(), params = selections();
    for (const key of ['termId','courseId','page',...(tab==='alerts'?['category']:[])]) {
      if (params.get(key)) filters.set(key,params.get(key));
    }
    if (tab==='alerts' && !filters.has('category')) filters.set('category','all');
    return filters.size ? '?' + filters : '';
  }
  function controls(tab,d) {
    const params=selections(), term=params.get('termId'), category=params.get('category')==='all'?'':params.get('category');
    const data=tab==='alerts'?d.alerts:d;
    const termOption=(id,title)=>`<option value="${esc(id)}" ${id===term?'selected':''}>${esc(title)}</option>`;
    const buttons=tab==='alerts' ? Object.entries({'':'全部',...categories}).map(([key,title])=>
      `<button type="button" class="btn ${(category||'')===key?'primary':'ghost'}" aria-pressed="${(category||'')===key}" data-kind="${key}">
      ${title} ${key?d.alertCounts[key]:d.alertTotal}</button>`).join('') : '';
    return `<div class="office-filters" role="group" aria-label="按学期查看">
      <div class="edu-toolbar"><label>查看学期 <select class="input" data-office-term>
        <option value="">全部学期</option>${d.terms.map(t=>termOption(t.term_id,t.title)).join('')}
        ${termOption('unassigned','未归入学期')}</select></label>
      ${params.get('courseId')?'<button type="button" class="btn ghost" data-show-all>查看全部课程</button>':''}
      ${buttons}</div>${data.total>data.size?CampusLists.pager(data):''}</div>`;
  }
  // The course directory sits below two independent forms. A term filter
  // changes the hash and remounts the shell, but is not a form submission.
  function rememberDirectory(tab) {
    if (tab !== 'terms' || selections().has('courseId')) return;
    const shell = app.querySelector('.shell[data-page="campus-terms"]');
    if (!shell || shell.dataset.route === location.hash) return;
    const term = shell.querySelector('[data-office=term]');
    const offering = shell.querySelector('[data-office=offering]');
    if (!term || !offering) return;
    const values = new FormData(term);
    const draft = new FormData(offering);
    const cover = offering.coverSelection.key();
    const reference = offering.referenceCourse();
    function restore(root) {
      const fields = root.querySelector('[data-office=term]').elements;
      for (const [name,value] of values) fields.namedItem(name).value = value;
      const form = root.querySelector('[data-office=offering]');
      const f = form.elements;
      f.mode.value = draft.get('mode');
      f.mode.onchange();
      if (f.mode.value === 'archive') {
        f.ref.value = draft.get('ref');
        f.ref.onchange();
      }
      for (const [name,value] of draft) f.namedItem(name).value = value;
      f.termId.onchange();
      if (f.mode.value !== 'archive') form.coverSelection.reset(cover);
      const filter = root.querySelector('[data-office-term]');
      filter.scrollIntoView({block:'center',behavior:'instant'});
      filter.focus({preventScroll:true});
    }
    return {reference, restore};
  }
  function bind({root,tab},d) {
    const controls=root.querySelector('.office-filters');
    if (!controls) return;
    const show=(page,kind)=>{
      const params=new URLSearchParams(query(tab));
      params.delete('courseId');
      const term=controls.querySelector('select').value;
      if (term) params.set('termId',term); else params.delete('termId');
      if (page>1) params.set('page',page); else params.delete('page');
      if (kind!==undefined) {
        if (kind) params.set('category',kind); else params.delete('category');
      }
      go('#/campus/'+tab+(params.size?'?'+params:''));
    };
    controls.querySelector('select').onchange=()=>show(1);
    controls.onclick=event=>{
      const b=event.target.closest('button');
      if (b && !b.disabled && b.getAttribute('aria-pressed')!=='true') show(Number(b.dataset.listPage)||1,b.dataset.kind);
    };
    const id=selections().get('courseId');
    if (!id || !d.courses.some(c=>c.course_id===id)) return;
    if (tab==='handoff') root.querySelector('[name=courseId]').value=id;
    if (tab==='terms') {
      const edit=root.querySelector('[data-edit-offering]');
      if (edit) edit.click();
      else {
        const fields=root.querySelector('[data-office=offering]').elements;
        fields.mode.value='archive';
        fields.mode.onchange();
        fields.ref.value=id;
        fields.ref.onchange();
        fields.termId.focus();
      }
    }
  }

  function tasks(d,table) {
    const rows=d.alerts.rows.map(a=>{
      const query=new URLSearchParams({courseId:a.course_id});
      if (a.sheet) {
        const term = selections().get('termId');
        if (term) query.set('termId',term);
        query.set('sheet',a.sheet);
        query.set('student',a.student_id);
        if (a.kind==='pending') query.set('status','todo');
      }
      const action={full:'查看容量',pending:'去审批',missing:'查看成绩',setup:a.target==='terms'?'归入学期':'查看授课'}[a.kind];
      return [esc(a.reason),esc(a.course_name)+'<small>'+esc(a.section_code)+'</small>',esc(a.term_title||'未归档'),
        esc(a.teacher_name||'待分配'),esc([a.student_name,a.sno].filter(Boolean).join(' · ')||'—'),
        `<a href="#/campus/${a.target}?${esc(query.toString())}">${action}</a>`];
    });
    return controls('alerts',d)+table(['事项','课程与班号','学期','任课教师','学生','办理'],rows,'当前范围暂无待处理事项。');
  }

  function history(kind) {
    return `<div data-history="${kind}">
      <form class="edu-toolbar">
      ${kind==='log' ? `<label>记录类型 <select class="input" data-record-kind>
        <option value="log">教务操作</option><option value="roster">选课与候补</option>
      </select></label>` : ''}
      <label>查找记录 <input type="search" name="q" maxlength="100" class="input" placeholder="${kind==='log'?'事项、操作人或详情':'姓名、学号、班级或原因'}"></label>
      <label>记录起日 <input type="date" class="input" name="start" max="9999-12-31"></label>
      <label>记录止日 <input type="date" class="input" name="end" max="9999-12-31"></label>
      <button class="btn" type="submit">查询记录</button></form>
      <div data-records aria-live="polite">正在读取记录…</div></div>`;
  }

  function bindHistory({root,api,active},table,stamp) {
    const host=root.querySelector('[data-history]');
    if (!host) return;
    const form=host.querySelector('form'), target=host.querySelector('[data-records]');
    const selector=form.querySelector('[data-record-kind]');
    const labels={JOINED:'加入课程',LEFT:'退出课程',QUEUED:'加入候补',CANCELLED:'取消候补',
      PROMOTED:'候补转正',BLOCKED:'递补受阻',DRAWN:'抽签录取'};
    const roles={STUDENT:'学生',TEACHER:'教师',ADMIN:'教务',SYSTEM:'系统'};
    let ticket=0, applied=new URLSearchParams();
    async function load(page,params) {
      const kind=selector?.value || host.dataset.history;
      const id=++ticket;
      target.setAttribute('aria-busy','true');
      try {
        const data=await api('GET','/api/campus/history?kind='+kind+'&page='+page+'&'+params);
        if (id!==ticket || !active()) return;
        applied=params;
        const rows=kind==='roster' ? table(['操作时间','课程编号','学生编号','变更','触发人','关联请求'],data.rows.map(x=>[
          stamp(x.created_at),esc(x.course_id),esc(x.student_id),esc(labels[x.event_type] || x.event_type),
          esc(roles[x.actor_role] || x.actor_role)+' '+esc(x.actor_id),
          `<button class="btn text" type="button" data-related="${esc(x.request_id)}" title="${esc(x.request_id)}">同次操作 · ${esc(x.request_id.slice(0,8))}</button>`])) :
          kind==='log' ? table(['操作时间','操作人','事项','详情'],data.rows.map(x=>[
          stamp(x.created_at),esc(x.actor),esc(x.action_name),esc(x.details)])) :
          table(['记录时间','生效日','学生','原班级','新班级','原因','经办人'],data.rows.map(x=>[
            stamp(x.recorded_at),esc(String(x.effective_on).slice(0,10)),esc(x.student_name||'已离校'),esc(x.old_class),esc(x.new_class),esc(x.reason),esc(x.actor)]));
        target.innerHTML=rows+CampusLists.pager(data);
      } catch (error) {
        if (id===ticket && active()) target.textContent=error.message||'读取失败，请重新查询。';
      } finally {
        if (id===ticket) target.removeAttribute('aria-busy');
      }
    }
    form.onsubmit=event=>{event.preventDefault();load(1,new URLSearchParams(new FormData(form)));};
    if (selector) selector.onchange=()=>{
      form.elements.q.value='';
      form.elements.q.placeholder=selector.value==='roster'?'课程、学生、触发人或请求编号':'事项、操作人或详情';
      target.textContent='正在读取记录…';
      load(1,new URLSearchParams(new FormData(form)));
    };
    target.onclick=event=>{
      const related=event.target.closest('[data-related]');
      if (related) {
        form.elements.q.value=related.dataset.related;
        form.requestSubmit();
        return;
      }
      const button=event.target.closest('[data-list-page]');
      if (button && !button.disabled) load(Number(button.dataset.listPage),applied);
    };
    load(1,applied);
  }
  function creationRecord(ctx, trigger, kind, key) {
    const {active, api, esc, root, role} = ctx;
    if (role !== 'ADMIN' || !active() || !trigger.isConnected) return;
    const dialog = document.createElement('dialog');
    dialog.className = 'edu-receipt';
    dialog.setAttribute('data-creation-record', '');
    dialog.setAttribute('aria-labelledby', 'creation-title');
    dialog.innerHTML = '<header><h2 id="creation-title">创建记录</h2>' +
      '<button type="button" class="btn ghost" autofocus>关闭</button></header>' +
      '<div role="status"></div><div data-creation-detail></div>';
    const status = dialog.querySelector('[role=status]');
    const detail = dialog.querySelector('[data-creation-detail]');
    const close = dialog.querySelector('button');
    close.onclick = () => dialog.close();
    dialog.onclose = () => {
      dialog.remove();
      if (active() && trigger.isConnected) trigger.focus({preventScroll:true});
    };
    root.append(dialog);
    dialog.showModal();

    const current = () => active() && dialog.open && trigger.isConnected && dialog.isConnected;
    async function load() {
      detail.replaceChildren();
      status.textContent = '正在查找创建记录…';
      try {
        const data = await api('GET', '/api/campus/history?' + new URLSearchParams({kind, q:key}));
        if (!current()) return;
        if (data.rows.length === 0) {
          status.textContent = '没有找到创建记录。早期安排可能没有留存记录。';
          return;
        }
        const r = data.rows[0];
        const session = kind === 'creationSession';
        const index = r.sessionIds.indexOf(key);
        if (data.rows.length !== 1 || (session ? index < 0 : r.applicationId !== key)) {
          status.textContent = '无法唯一确认创建记录，请到「异常与记录」核对。';
          return;
        }
        const total = r.sessionIds.length;
        status.textContent = r.action + ' · ' + (r.sessionType === 'EXAM' ? '考试' : '上课') +
          ' · 共 ' + total + ' 场' + (session ? '，当前第 ' + (index + 1) + ' 场' : '');
        const ids = r.sessionIds.map((id,i) =>
          '<li' + (i === index ? ' aria-current="true"' : '') + '>' + esc(id) + '</li>').join('');
        detail.innerHTML = '<dl><dt>操作人</dt><dd>' + esc(r.actor) + '</dd>' +
          '<dt>创建时间</dt><dd>' + esc(r.createdAt.replace('T',' ')) + '</dd>' +
          (session ? '<dt>当前课次</dt><dd>' + esc(key) + '</dd>' : '') +
          (r.applicationId ? '<dt>申请号</dt><dd>' + esc(r.applicationId) + '</dd>' : '') +
          '<dt>请求号</dt><dd>' + esc(r.requestId) + '</dd></dl>' +
          '<details><summary>全部课次编号（' + total + '）</summary><ol>' + ids + '</ol></details>';
      } catch {
        if (!current()) return;
        status.textContent = '创建记录读取失败，请重试。';
        const retry = document.createElement('button');
        retry.type = 'button';
        retry.className = 'btn primary';
        retry.textContent = '重试';
        retry.onclick = () => { close.focus(); load(); };
        detail.replaceChildren(retry);
      }
    }
    load();
  }

  return {query,controls,rememberDirectory,bind,tasks,history,bindHistory,creationRecord};
})();
