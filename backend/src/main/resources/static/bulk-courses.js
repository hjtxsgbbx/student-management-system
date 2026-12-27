/* One preview belongs to the exact pasted rows or selected course revisions. */
const BulkCourses = (() => {
  const officeUrl = '/api/campus/offerings/batch';
  const options = (list, id, label) => list.map(item =>
    `<option value="${esc(item[id])}">${esc(label(item))}</option>`).join('');

  function attachOffice(offering, ctx, data) {
    const launch = document.createElement('button');
    launch.type = 'button';
    launch.id = 'bulk-offerings';
    launch.className = 'btn ghost';
    launch.textContent = Store.me.coreTeaching ? '批量开课' : '批量开课与跨学期复制';
    offering.before(launch);
    launch.onclick = () => {
      if (ctx.active()) open(ctx.reload, data, offering.elements);
    };
  }

  function officeFields(data) {
    const terms = options(data.terms, 'term_id', term=>term.title);
    const staff = options(data.staff.filter(t=>!t.disabled_at), 'teacher_id', t=>t.name+' · '+t.login_name);
    return `<div class="batch-grid">
      <label>目标学期<select class="input" id="batch-term"><option value="">请选择</option>${terms}</select></label>
      <label>授课教师<select class="input" id="batch-teacher"><option value="">请选择</option>${staff}</select></label>
      <label ${Store.me.coreTeaching ? 'hidden' : ''}>课程来源<select class="input" id="batch-mode"><option value="paste">粘贴新课程</option>
        ${Store.me.coreTeaching ? '' : '<option value="copy">跨学期复制</option>'}</select></label>
      <label id="batch-origin" hidden>原学期<select class="input" id="batch-source"><option value="">请选择</option>${terms}</select></label>
    </div>
    <details id="batch-window"><summary>统一设置选退课日期</summary>
      <div class="batch-grid">${[['addOpensOn','开放日'],['addClosesOn','选课截止'],['dropClosesOn','退课截止']]
        .map(([key,label])=>`<label>${label}<input class="input" type="date" min="1900-01-01" max="2200-12-31" name="${key}"></label>`).join('')}</div>
    </details>
    <p class="paste-help">日期留空时立即开放，选退课截止到学期末。${Store.me.coreTeaching
      ? '请使用未被占用的课程代码。同批有重复或错误时，整批都不会创建。'
      : '复制只沿用代码、名称、学分和容量。原名单、成绩、课表和候补均保留在原课。'}</p>
    <button type="button" hidden class="btn ghost" id="batch-reload">刷新原课并清空选择</button>
    <div id="batch-sources" hidden></div>`;
  }

  function open(refresh, data = null, current = null) {
    const office = Boolean(data), url = office ? officeUrl : '/api/teacher/courses/batch';
    const headers = office ? ['课程代码','课程名称','学分','容量'] : ['课程代码','课程名称'];
    const dialog = document.createElement('dialog');
    dialog.className = 'modal-mask paste-dialog course-batch';
    dialog.innerHTML = `<div class="modal">
      <h3>${office?'批量开课':'批量新建课程'}</h3>
      <fieldset id="batch-fields">
        ${office ? officeFields(data) : '<p class="sub">创建在本人名下。请联系教务员归入学期后开放选课。</p>'}
        <div id="batch-paste">
          <label for="batch-input">${headers.join('、')}</label>
          <p class="paste-help" id="batch-help">按上方顺序粘贴表格或 CSV，每批最多 100 门。可包含表头。</p>
          <textarea class="input" rows="5" id="batch-input" aria-describedby="batch-help" spellcheck="false"
            placeholder="NET-401&#9;计算机网络${office?'&#9;3&#9;40':''}&#10;AI-101&#9;人工智能导论${office?'&#9;2.5&#9;60':''}"></textarea>
        </div>
      </fieldset>
      <div id="batch-report" role="status">预览会逐行核对，确认前不会创建课程。</div>
      <div class="actions"><button class="btn ghost" id="batch-cancel">取消</button>
        <button class="btn ghost" id="batch-preview">预览</button>
        <button class="btn" id="batch-save" disabled>确认创建</button></div>
    </div>`;
    mountModal(dialog);
    const view = Enterprise.scope(dialog);
    const alive = () => dialog.open && view.current();
    const find = selector => dialog.querySelector(selector);
    const input = find('#batch-input'), fields = find('#batch-fields'), report = find('#batch-report');
    const review = find('#batch-preview'), save = find('#batch-save'), cancel = find('#batch-cancel');
    const term = find('#batch-term'), teacher = find('#batch-teacher'), mode = find('#batch-mode');
    const origin = find('#batch-source'), sources = find('#batch-sources');
    const selected = new Map();
    const copying = () => mode?.value === 'copy';
    let version = 0, sourceVersion = 0, snapshot = null, saving = false;
    function invalidate() {
      version++;
      snapshot = null;
      save.disabled = true;
      save.textContent = '确认创建';
      report.textContent = '请预览并核对本批课程。';
    }
    fields.oninput = invalidate;
    fields.onchange = invalidate;
    cancel.onclick = () => { if (!saving) dialog.close(); };

    async function loadPage(page) {
      const ticket = ++sourceVersion;
      if (!origin.value) { sources.textContent = '请选择原学期。'; return; }
      sources.textContent = '正在读取原学期课程…';
      try {
        const path = officeUrl + '/sources?termId=' + encodeURIComponent(origin.value) + '&page=' + page;
        const result = await Enterprise.request(view, 'GET', path);
        if (!alive() || ticket !== sourceVersion) return;
        const {items, window:w} = result;
        if (!items.length) { sources.textContent = '原学期暂无课程。'; return; }
        sources.innerHTML = `<div class="batch-list">${items.map(item=>
          `<label><input type="checkbox" value="${esc(item.courseId)}" ${selected.has(item.courseId)?'checked':''}>
            <span>${esc(item.code)} · ${esc(item.name)}
            <small>${esc(item.teacher)} · ${esc(item.courseId)} · ${item.credits} 学分 · ${item.capacity} 人</small></span></label>`).join('')}</div>
          <div class="batch-pager"><button type="button" class="btn ghost" id="source-prev" ${w.page===1?'disabled':''}>上一页</button>
          <span>${w.page} / ${Math.ceil(w.total/w.size)} 页 · 已选 <b>${selected.size}</b> 门</span>
          <button type="button" class="btn ghost" id="source-next" ${w.page*w.size>=w.total?'disabled':''}>下一页</button></div>`;
        sources.querySelectorAll('input').forEach((box,i) => {
          box.onchange = () => {
            if (box.checked) selected.set(box.value, items[i]);
            else selected.delete(box.value);
            sources.querySelector('b').textContent = selected.size;
          };
        });
        find('#source-prev').onclick = () => loadPage(w.page-1);
        find('#source-next').onclick = () => loadPage(w.page+1);
      } catch (error) {
        if (alive() && ticket === sourceVersion) sources.textContent = error.message;
      }
    }

    if (office) {
      term.value = current.termId.value;
      teacher.value = current.teacherId.value;
      mode.onchange = () => {
        find('#batch-paste').hidden = copying();
        find('#batch-origin').hidden = find('#batch-reload').hidden = sources.hidden = !copying();
        if (copying()) loadPage(1);
      };
      origin.onchange = () => { selected.clear(); loadPage(1); };
      find('#batch-reload').onclick = () => { invalidate(); selected.clear(); loadPage(1); };
      term.focus();
    } else input.focus();

    function collect() {
      const payload = {};
      if (office) {
        if (!term.value || !teacher.value) throw new Error('请选择目标学期和授课教师。');
        Object.assign(payload, {teacherId:teacher.value, termId:term.value});
        for (const field of fields.querySelectorAll('input[type=date]')) {
          if (!field.checkValidity()) {
            find('#batch-window').open = true;
            field.reportValidity();
            throw new Error('请填写完整有效的选退课日期，或清空该日期。');
          }
          payload[field.name] = field.value || null;
        }
      }
      let lines;
      if (copying()) {
        if (origin.value === term.value) throw new Error('请选择不同的原学期和目标学期。');
        lines = [...selected.values()];
        payload.rows = lines.map(item=>({sourceId:item.courseId, revision:item.revision}));
      } else {
        if (input.value.length > 50000) throw new Error('粘贴的内容超过 50000 个字符，请分批处理。');
        lines = Learning.parsePaste(input.value, true);
        if (lines[0]?.cells.length === headers.length && headers.every((h,i)=>lines[0].cells[i]===h)) lines.shift();
        payload.rows = lines.map(({cells}) => {
          const [code,name,credits,capacity] = cells;
          return office ? {code,name,credits,capacity} : {code,name};
        });
      }
      if (!lines.length || lines.length > 100) throw new Error('请每批选择或粘贴 1 至 100 门课程。');
      return {payload, lines};
    }

    function paint(result, lines) {
      if (result.rows?.length !== lines.length) throw new Error('预览不完整，请重试。');
      let invalid = 0;
      const rows = result.rows.map((row,i) => {
        const source = lines[i], issues = [...row.errors];
        if (source.cells && source.cells.length !== headers.length) issues.push('应为 '+headers.length+' 列');
        if (issues.length) invalid++;
        const anchor = source.cells ? `<button data-batch-row="${i}">第 ${source.line} 行</button>` : esc(source.courseId);
        return `<li class="${issues.length?'batch-invalid':''}">${anchor}<div>${esc(row.code)} · ${esc(row.name)}
          ${office && row.credits!=null && row.capacity!=null ? ` · ${row.credits} 学分 · ${row.capacity} 人` : ''}
          <small>${issues.length ? esc(issues.join('，')) : '核对通过'}</small></div></li>`;
      });
      report.innerHTML = `<strong>${invalid ? invalid+' 行有误，整批暂不创建' : '已核对 '+lines.length+' 门课程'}</strong>
        <ul class="batch-list">${rows.join('')}</ul>`;
      report.querySelectorAll('[data-batch-row]').forEach(btn => {
        btn.onclick = () => {
          const line = lines[Number(btn.dataset.batchRow)];
          input.focus();
          input.setSelectionRange(line.start,line.end);
        };
      });
      report.scrollIntoView({block:'nearest'});
      return !invalid;
    }
    review.onclick = async () => {
      invalidate();
      const ticket = version;
      review.disabled = true;
      report.textContent = '正在核对课程…';
      try {
        const draft = collect();
        const result = await Enterprise.request(view, 'POST', url + '/preview', draft.payload);
        if (!alive() || version !== ticket) return;
        if (paint(result,draft.lines)) {
          snapshot = draft;
          save.disabled = false;
          save.textContent = `确认创建 ${draft.lines.length} 门`;
        }
      } catch (error) {
        if (alive() && ticket === version) report.textContent = error.message;
      } finally { review.disabled = false; }
    };
    save.onclick = async () => {
      if (!snapshot || saving || !alive()) return;
      const draft = snapshot;
      snapshot = null;
      saving = fields.disabled = cancel.disabled = review.disabled = save.disabled = true;
      try {
        const result = await Enterprise.request(view, 'POST', url, draft.payload);
        if (!alive()) return;
        if (result?.courseIds?.length !== draft.lines.length) throw new Error('请刷新核对创建结果，避免重复提交。');
        dialog.close();
        toast(`已创建 ${result.courseIds.length} 门课程`);
        refresh();
      } catch (error) {
        if (!alive()) return;
        if (error.body?.rows) paint(error.body,draft.lines);
        else report.textContent = error.message;
      } finally { saving = fields.disabled = cancel.disabled = review.disabled = false; }
    };
  }

  return {attachOffice, open};
})();
