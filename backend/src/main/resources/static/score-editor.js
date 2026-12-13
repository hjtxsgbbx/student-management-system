/* One sheet mount owns its fields, filters and pending operations. No student
   records are kept in localStorage or the address bar. */
const ScoreEditor = (() => {
  const text = value => value == null ? '' : String(value).trim();
  const valid = value => /^(?:\d+(?:\.\d)?|\.\d)$/.test(text(value)) && Number(value) <= 100;
  const changed = row => {
    const value = text(ws.draft[row.studentId]);
    if (!value) return row.score != null;
    return !valid(value) || row.score == null || Number(value) !== Number(row.score);
  };
  const edits = () => ws.sheet.scores.filter(changed).map(row => {
    const value = text(ws.draft[row.studentId]);
    return {studentId:row.studentId, score:value ? Number(value) : null};
  });

  function toolbar() {
    return `<div class="score-review">
      <div class="input-wrap">${ICON.search}<input class="input" id="score-search" type="search" placeholder="本页姓名或学号" aria-label="本页姓名或学号"></div>
      <select class="input" id="score-filter" aria-label="本页成绩筛选">
        <option value="all">全部成绩</option>
        ${ws.locked ? '' : '<option value="missing">未录入</option><option value="edited">有修改</option><option value="invalid">格式有误</option>'}
        <option value="failed">低于 60 分</option>
      </select>
      <span id="score-result" role="status"></span>
      ${ws.locked ? '' : '<button type="button" class="btn text" id="revert-page" disabled>撤销本页修改</button>'}
    </div>`;
  }

  function bind() {
    const root = app.firstElementChild;
    const find = selector => root.querySelector(selector);
    const fields = [...root.querySelectorAll('.score-input')];
    const rows = [...root.querySelectorAll('.score-table tbody tr[data-row]')];
    const search = find('#score-search'), filter = find('#score-filter');
    const next = find('#next-unfilled'), indicator = find('#draft-indicator');
    const undo = find('#revert-page'), save = find('#ws-save'), message = find('#ws-msg');
    const records = ws.sheet.scores;
    let lastField = -1;

    function paint(keepFocus = false) {
      const query = search.value.trim().toLowerCase();
      let visible = 0, missing = 0, invalid = 0, failed = 0, dirty = 0;
      records.forEach((record, index) => {
        const row = rows[index], field = fields[index];
        const value = text(field ? field.value : record.score);
        const empty = !value, bad = !empty && !valid(value);
        const low = !empty && !bad && Number(value) < 60;
        const edited = Boolean(field) && changed(record);
        const state = {all:true, missing:empty, edited, failed:low, invalid:bad};
        const matches = state[filter.value] && (record.sno + ' ' + record.name).toLowerCase().includes(query);
        // Keep the active cell in place while the teacher finishes typing.
        row.hidden = !matches && !(keepFocus && field && document.activeElement === field);
        if (!row.hidden) visible++;
        if (empty) missing++;
        if (bad) invalid++;
        if (low) failed++;
        if (edited) dirty++;
        row.classList.toggle('edited', edited);
        row.classList.toggle('low-score', low);
        const cell = field || row.querySelector('.score-box');
        const amount = empty || bad ? '0%' : Number(value) + '%';
        if (cell && cell.style.getPropertyValue('--amount') !== amount) cell.style.setProperty('--amount', amount);
        if (!field) return;
        field.classList.toggle('invalid', bad);
        field.classList.toggle('hasvalue', !empty);
        field.setAttribute('aria-invalid', String(bad));
        const status = row.querySelector('.record-state');
        const label = bad ? '格式有误' : edited ? '未暂存' : empty ? '未录入' : '已录入';
        if (status.textContent !== label) {
          status.innerHTML = bad ? '<span class="chip bad">格式有误</span>'
            : edited ? '<span class="chip info">未暂存</span>' : statusChip(!empty);
        }
      });
      find('#score-result').textContent = `显示 ${visible} / ${records.length} 人`;
      find('#score-no-match').hidden = visible > 0 || !records.length;
      const done = records.length - missing - invalid;
      find('#score-summary').style.setProperty('--amount', (records.length ? 100 * done / records.length : 0) + '%');
      find('#score-summary').textContent = `本页已录 ${done} / ${records.length} · 未录入 ${missing} · 低于 60 分 ${failed}`
        + (invalid ? ` · 格式有误 ${invalid}` : '');
      if (!save) return;
      indicator.textContent = dirty ? `${dirty} 项未暂存` : '已暂存';
      indicator.classList.toggle('pending', !!dirty);
      next.disabled = !missing;
      undo.disabled = !dirty;
      save.disabled = !dirty;
    }

    function clear() {
      search.value = '';
      filter.value = 'all';
      paint();
    }
    find('#score-reset').onclick = () => { clear(); search.focus(); };
    search.oninput = () => paint();
    filter.onchange = () => paint();
    paint();
    if (!save) return;
    undo.onclick = async () => {
      if (!isDirty() || !await confirmAction('撤销本页所有未暂存的修改？')) return;
      records.forEach((row, i) => { ws.draft[row.studentId] = fields[i].value = text(row.score); });
      message.replaceChildren();
      clear();
      fields[0]?.focus();
    };
    next.onclick = () => {
      clear();
      for (let step = 1; step <= fields.length; step++) {
        const field = fields[(lastField + step) % fields.length];
        if (!field.value.trim()) { field.focus(); return; }
      }
    };
    fields.forEach((field, index) => {
      field.onfocus = () => { lastField = index; };
      field.onkeydown = event => {
        if (event.key !== 'Enter' || event.isComposing) return;
        event.preventDefault();
        const delta = event.shiftKey ? -1 : 1;
        for (let i = index + delta; i >= 0 && i < fields.length; i += delta) {
          if (!rows[i].hidden) { fields[i].focus(); fields[i].select(); break; }
        }
      };
      field.oninput = () => {
        ws.draft[field.dataset.student] = field.value;
        message.replaceChildren();
        paint(true);
      };
      field.onblur = () => {
        // Refilter after the click target has received its click, not during pointerdown.
        if (filter.value !== 'all') {
          setTimeout(() => { if (root.isConnected && !root.hasAttribute('aria-busy')) paint(true); }, 0);
        }
      };
    });
    root.addEventListener('keydown', event => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 's' && !event.isComposing) {
        event.preventDefault();
        if (!save.disabled && !document.querySelector('dialog[open]')) save.click();
      }
    });
    save.onclick = () => { if (find('input.invalid')) clear(); saveDraft(); };
    find('#ws-confirm').onclick = reviewPublication;
  }

  // A response must never replace edits made after the submitted snapshot.
  function busy() {
    const root = app.firstElementChild;
    root.setAttribute('aria-busy', 'true');
    const controls = [...root.querySelectorAll('.score-input, .sheet-pages button, .score-review button, .score-review select, .score-review input, #ws-save, #ws-confirm, #paste-scores, #bulk-top, #bulk-btn, #group-select, [data-tab], [data-group], #next-unfilled')].filter(el => !el.disabled);
    controls.forEach(el => { el.disabled = true; });
    return () => {
      root.removeAttribute('aria-busy');
      controls.forEach(el => { el.disabled = false; });
    };
  }

  function conflict(message, data, submitted) {
    const latest = new Map(data.latestValues.map(row => [row.studentId, row]));
    const own = new Map(submitted.map(row => [row.studentId, row.score]));
    const compared = ws.sheet.scores.filter(row => own.has(row.studentId) || latest.get(row.studentId)?.score !== row.score);
    const show = value => value == null ? '未录入' : esc(value);
    message.innerHTML = `<section class="score-conflict" role="alert">
      <h3>另一窗口已更新成绩 · v${esc(data.yourVersion)} → v${esc(data.currentVersion)}</h3>
      <p>请核对差异。再次暂存只提交你改过的行，同一学生以你的输入为准。</p>
      <table><thead><tr><th>学生</th><th>原分</th><th>最新</th><th>你的修改</th></tr></thead><tbody>
      ${compared.map(row => {
        const id = row.studentId;
        return `<tr><td>${esc(row.name)}<small>${esc(row.sno)}</small></td><td>${show(row.score)}</td><td>${latest.has(id) ? show(latest.get(id).score) : '已移除'}</td><td>${own.has(id) ? show(own.get(id)) : '无修改'}</td></tr>`;
      }).join('')}</tbody></table>
      <div><button class="btn ghost" id="see-latest">放弃修改，加载最新成绩</button>
      <button class="btn" id="keep-mine">仅暂存我的 ${own.size} 项修改</button></div></section>`;
    message.querySelector('#keep-mine').onclick = () => saveDraft(data.currentVersion);
    message.querySelector('#see-latest').onclick = async () => {
      if (await confirmAction('放弃本页未暂存的修改并重新加载？')) loadSheet();
    };
    message.scrollIntoView({block:'nearest'});
  }
  return {toolbar, bind, busy, valid, changed, edits, conflict};
})();
