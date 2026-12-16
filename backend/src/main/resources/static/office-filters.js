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
      if (b && !b.disabled) show(Number(b.dataset.listPage)||1,b.dataset.kind);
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
      <form class="edu-toolbar"><label>查找记录 <input type="search" name="q" maxlength="100" class="input" placeholder="${kind==='log'?'事项、操作人或详情':'姓名、学号、班级或原因'}"></label>
      <label>记录起日 <input type="date" class="input" name="start" max="9999-12-31"></label>
      <label>记录止日 <input type="date" class="input" name="end" max="9999-12-31"></label>
      <button class="btn" type="submit">查询记录</button></form>
      <div data-records aria-live="polite">正在读取记录…</div></div>`;
  }

  function bindHistory({root,api,active},table,stamp) {
    const host=root.querySelector('[data-history]');
    if (!host) return;
    const form=host.querySelector('form'), target=host.querySelector('[data-records]');
    const kind=host.dataset.history;
    let ticket=0, applied=new URLSearchParams();
    async function load(page,params) {
      const id=++ticket;
      target.setAttribute('aria-busy','true');
      try {
        const data=await api('GET','/api/campus/history?kind='+kind+'&page='+page+'&'+params);
        if (id!==ticket || !active()) return;
        applied=params;
        const rows=kind==='log' ? table(['操作时间','操作人','事项','详情'],data.rows.map(x=>[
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
    target.onclick=event=>{
      const button=event.target.closest('[data-list-page]');
      if (button && !button.disabled) load(Number(button.dataset.listPage),applied);
    };
    load(1,applied);
  }
  return {query,controls,bind,tasks,history,bindHistory};
})();
