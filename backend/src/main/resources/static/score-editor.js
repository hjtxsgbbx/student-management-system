/* One sheet mount owns its fields, filters and pending operations. No student
   records are kept in localStorage or the address bar. */
const ScoreEditor = (() => {
  const readOnly = () => ws.locked || ws.sheet.componentMode;
  const examLabel = state => state === 'ABSENT' ? '缺考' : state === 'DEFERRED' ? '缓考' : '';
  function statusChip(score, state) {
    if (score == null || score === '') {
      const label = examLabel(state);
      return label ? `<span class="chip info">${label}</span>` : '<span class="chip warn">未录入</span>';
    }
    return Number(score) < 60 ? '<span class="chip bad">不及格</span>' : '<span class="chip ok">已录入</span>';
  }
  const text = value => value == null ? '' : String(value).trim();
  function problem(value) {
    const raw = text(value);
    if (!/^-?(?:\d+(?:\.\d+)?|\.\d+)$/.test(raw)) return '请输入 0—100 的十进制数字';
    if (raw.startsWith('-')) return '分数不能低于 0，请输入 0—100';
    if (Number(raw)>100) return '分数超过 100，请输入 0—100';
    if (/\.\d{2,}$/.test(raw)) return '分数最多保留一位小数';
    return '';
  }
  const valid = value => !problem(value);

  function renderErrors(message, errors) {
    const fields = [...app.querySelectorAll('.score-input')];
    const byId = new Map(ws.sheet.scores.map(row=>[row.studentId,row]));
    message.innerHTML = `<div class="notice bad" role="alert">${ICON.alert}<div>存在非法分数，本次没有保存任何一行
      <ul class="score-problems">${errors.map((error,i)=>{
        const row = byId.get(error.studentId) || error;
        return `<li><button type="button" data-score-error="${i}">${esc(row.name||'待核对')} · ${esc(row.sno||error.studentId)}</button>
          ${esc(error.value)} · ${esc(error.reason)}</li>`;
      }).join('')}</ul></div></div>`;
    message.querySelectorAll('[data-score-error]').forEach((button,i)=>{
      button.onclick = () => {
        const field = fields.find(el=>el.dataset.student === errors[i].studentId);
        if (!field) return;
        if (field.closest('tr').hidden) app.querySelector('#score-reset').click();
        field.focus();
        field.select();
      };
    });
    message.querySelector('[data-score-error]')?.click();
  }
  const changed = row => {
    if (examLabel(row.examState)) return false;
    const value = text(ws.draft[row.studentId]);
    if (!value) return row.score != null;
    return !valid(value) || row.score == null || Number(value) !== Number(row.score);
  };
  const edits = () => ws.sheet.scores.filter(changed).map(row => {
    const value = text(ws.draft[row.studentId]);
    return {studentId:row.studentId, score:value ? Number(value) : null};
  });

  function progress() {
    return `<div class="score-progress" role="group" aria-label="按本页录入情况筛选">
      <span class="sr-only" id="score-summary"></span>
      <button type="button" data-tally="all">
        <svg viewBox="0 0 40 40" aria-hidden="true"><circle cx="20" cy="20" r="16"/>
          <circle class="tally-ring" cx="20" cy="20" r="16" pathLength="100"/></svg>
        <span>本页已录<strong></strong></span>
      </button>
      ${ws.locked ? '' : '<button type="button" data-tally="missing"><span>未录入<strong></strong></span></button>'}
      <button type="button" data-tally="failed"><span>低于 60 分<strong></strong></span></button>
    </div>`;
  }

  const ranges = [
    ['failed','低于 60','<60',0], ['from60','60 至 69.9','60–69.9',60],
    ['from70','70 至 84.9','70–84.9',70], ['from85','85 至 100','85–100',85]
  ];

  function analysis() {
    return `<aside class="score-analysis panel" id="sheet-analysis" hidden>
      <h3>${glyph('chart-no-axes-column-increasing')}本页分析<small>随录入更新</small></h3>
      <dl><div><dt>平均分</dt><dd id="sheet-average">—</dd></div>
        <div><dt>及格率</dt><dd id="sheet-rate">—</dd></div></dl>
      <div class="score-bins" role="group" aria-label="按本页分数段筛选">
        ${ranges.map(([key,label,short])=>`<button type="button" data-range="${key}" title="${label} 分">
          <b></b><i></i><span>${esc(short)}</span></button>`).join('')}
      </div>
      <p id="sheet-sample"></p>
    </aside>`;
  }

  function toolbar() {
    return `<div class="score-review">
      <div class="input-wrap">${ICON.search}<input class="input" id="score-search" type="search" placeholder="姓名或学号，回车查全班" aria-label="本页姓名或学号"></div>
      <select class="input" id="score-filter" aria-label="本页成绩筛选">
        <option value="all">全部成绩</option>
        <option value="missing">未录入</option>
        <option value="DEFERRED">缓考</option>
        ${readOnly() ? '<option value="ABSENT">缺考</option>'
          : '<option value="edited">有修改</option><option value="invalid">格式有误</option>'}
        ${ranges.map(([key,label])=>`<option value="${key}">${label} 分</option>`).join('')}
      </select>
      <button type="button" class="btn ghost" id="search-class">查全班</button>
      ${ws.classFilter ? `<button type="button" class="btn text" id="clear-class">清除全班筛选（${ws.sheet.total} 人）</button>` : ''}
      <span id="score-result" role="status"></span>
      ${readOnly() ? '' : `<button type="button" class="btn text" id="revert-page" disabled>撤销本页修改</button>
        <button type="button" class="btn" id="focus-entry" title="逐个录分（Alt + E）" aria-keyshortcuts="Alt+E">${ICON.grades}逐个录分</button>`}
    </div>`;
  }

  function position() {
    const find = selector => app.querySelector(selector);
    return {
      query:find('#score-search').value, filter:find('#score-filter').value,
      top:find('.body').scrollTop, analysis:!find('#sheet-analysis').hidden,
      student:document.activeElement?.dataset.student
    };
  }

  function resume(snapshot, edits) {
    const find = selector => app.querySelector(selector);
    const filter = find('#score-filter');
    find('#score-search').value = snapshot.query;
    if ([...filter.options].some(o => o.value === snapshot.filter)) filter.value = snapshot.filter;
    filter.dispatchEvent(new Event('change', {bubbles:true}));
    if (snapshot.analysis) find('#toggle-analysis').click();
    const saved = new Set(edits.map(item => item.studentId));
    for (const field of app.querySelectorAll('.score-input')) {
      if (saved.has(field.dataset.student)) field.closest('tr').classList.add('just-saved');
      if (field.dataset.student === snapshot.student && !field.closest('tr').hidden) field.focus({preventScroll:true});
    }
    find('.body').scrollTop = snapshot.top;
  }

  function bind() {
    const root = app.firstElementChild;
    const find = selector => root.querySelector(selector);
    const rows = [...root.querySelectorAll('.score-table tbody tr[data-row]')];
    // Even on an editable sheet, an approved deferral has no input of its own.
    const fields = rows.map(row => row.querySelector('.score-input'));
    for (const row of rows) {
      const detail = row.querySelector('.expand-score');
      detail.onclick = () => detail.setAttribute('aria-expanded', String(detail.getAttribute('aria-expanded') !== 'true'));
    }
    const search = find('#score-search'), filter = find('#score-filter');
    const next = find('#next-unfilled'), indicator = find('#draft-indicator');
    const undo = find('#revert-page'), save = find('#ws-save'), message = find('#ws-msg');
    const records = ws.sheet.scores;
    const recordedHere = records.filter(r => r.score != null || r.examState).length;
    const classTotal = ws.sheet.classTotal ?? ws.sheet.total;
    const recordedElsewhere = (ws.sheet.classRecorded ?? ws.sheet.recorded ?? recordedHere) - recordedHere;
    const analysis = find('#sheet-analysis'), toggle = find('#toggle-analysis');
    toggle.onclick = () => {
      analysis.hidden = !analysis.hidden;
      toggle.setAttribute('aria-expanded', String(!analysis.hidden));
      if (!analysis.hidden) analysis.scrollIntoView({block:'nearest'});
    };
    const tallies = [...root.querySelectorAll('[data-tally]')];
    const bins = [...root.querySelectorAll('[data-range]')];
    const entry = find('#focus-entry');
    [...tallies,...bins].forEach(button => {
      button.onclick = () => {
        const key = button.dataset.tally || button.dataset.range;
        filter.value = key === filter.value ? 'all' : key;
        filter.dispatchEvent(new Event('change', {bubbles:true}));
        if (button.dataset.range) search.scrollIntoView({block:'nearest'});
      };
    });
    let lastField = -1;

    function paint(keepFocus = false) {
      const query = search.value.trim().toLowerCase();
      let visible = 0, missing = 0, invalid = 0, dirty = 0, totalTenths = 0;
      const histogram = ranges.map(() => 0);
      records.forEach((record, index) => {
        const row = rows[index], field = fields[index];
        const value = text(field ? field.value : record.score);
        const empty = !value, bad = !empty && !valid(value);
        const bin = empty || bad ? -1 : ranges.findLastIndex(range => Number(value) >= range[3]);
        if (bin >= 0) { histogram[bin]++; totalTenths += Gradebook.tenths(value); }
        const low = bin === 0;
        const edited = Boolean(field) && changed(record);
        const marked = empty && examLabel(record.examState);
        const state = {all:true, missing:empty && !marked, edited, invalid:bad};
        if (marked) state[record.examState] = true;
        if (bin >= 0) state[ranges[bin][0]] = true;
        const matches = state[filter.value] && (record.sno + ' ' + record.name).toLowerCase().includes(query);
        // Keep the active cell in place while the teacher finishes typing.
        row.hidden = !matches && !(keepFocus && field && document.activeElement === field);
        if (!row.hidden) visible++;
        if (state.missing) missing++;
        if (bad) invalid++;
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
        field.title = bad ? problem(value) : '';
        const status = row.querySelector('.record-state');
        const chip = bad ? '<span class="chip bad">格式有误</span>'
          : edited ? '<span class="chip info">未暂存</span>' : statusChip(value, record.examState);
        if (status.innerHTML !== chip) status.innerHTML = chip;
      });
      find('#score-result').textContent = `显示 ${visible} / ${records.length} 人`;
      find('#score-no-match').hidden = visible > 0 || !records.length;
      const done = records.length - missing - invalid;
      const overall = recordedElsewhere + done;
      find('#class-progress').textContent = `${overall} / ${classTotal}`;
      find('.sheet-completion').style.setProperty('--filled', classTotal ? overall*100/classTotal+'%' : '0%');
      const failed = histogram[0];
      const graded = histogram.reduce((a,b) => a+b, 0);
      find('#sheet-average').textContent = Gradebook.mean(totalTenths, graded);
      find('#sheet-rate').textContent = graded ? ((graded-failed)*100/graded).toFixed(1)+'%' : '—';
      find('#sheet-sample').textContent = `有效成绩 ${graded} 人`
        + (done > graded ? ` · 缺考或缓考 ${done-graded} 人不计入分数统计` : ' · 点击柱形筛选');
      const peak = Math.max(1,...histogram);
      bins.forEach((button, i) => {
        button.setAttribute('aria-pressed', String(filter.value === button.dataset.range));
        button.setAttribute('aria-label', `${ranges[i][1]} 分，${histogram[i]} 人`);
        button.querySelector('b').textContent = histogram[i];
        button.querySelector('i').style.height = (histogram[i]/peak * 65) + '%';
      });
      const counts = {all:`${done} / ${records.length}`, missing, failed};
      find('.tally-ring').style.strokeDashoffset = records.length ? 100 - 100 * done / records.length : 100;
      tallies.forEach(button => {
        button.setAttribute('aria-pressed', String(button.dataset.tally === filter.value));
        button.querySelector('strong').textContent = counts[button.dataset.tally];
      });
      find('#score-summary').textContent = `本页已录 ${done} / ${records.length} · 未录入 ${missing} · 低于 60 分 ${failed}`
        + (invalid ? ` · 格式有误 ${invalid}` : '');
      if (!save) return;
      entry.disabled = !fields.some((field, i) => field && !rows[i].hidden);
      indicator.textContent = dirty ? `${dirty} 项未暂存` : '已暂存';
      indicator.classList.toggle('pending', !!dirty);
      next.disabled = !missing && (overall + invalid >= classTotal ||
        (ws.sheet.rosterIssue && !ws.sheet.firstMissingPage));
      undo.disabled = !dirty;
      save.disabled = !dirty;
    }

    function clear() {
      search.value = '';
      filter.value = 'all';
      paint();
    }
    async function searchClass(reset) {
      if (isDirty()) { toast('请先暂存本页修改，再查询全班'); return; }
      if (!reset && ['invalid','edited'].includes(filter.value)) {
        toast('未暂存的修改只能在本页筛选');
        return;
      }
      const q = search.value.trim();
      ws.classFilter = reset || (!q && filter.value==='all') ? null : {q,filter:filter.value};
      ws.page = 1;
      busy();
      await loadSheet();
    }
    if (ws.classFilter) {
      search.value = ws.classFilter.q;
      filter.value = ws.classFilter.filter;
    }
    find('#search-class').onclick = () => searchClass(false);
    search.onkeydown = event => {
      if (event.key==='Enter' && !event.isComposing) { event.preventDefault(); searchClass(false); }
    };
    if (find('#clear-class')) find('#clear-class').onclick = () => searchClass(true);
    find('#score-reset').onclick = () => { clear(); search.focus(); };
    search.oninput = () => paint();
    filter.onchange = () => paint();
    paint();
    if (!save) return;
    entry.onclick = () => {
      const selection = records.flatMap((record,i) => rows[i].hidden || !fields[i] ? [] : [{record,field:fields[i]}]);
      if (!selection.length || root.hasAttribute('aria-busy')) return;
      rapidEntry(selection, fields[lastField], changes => {
        if (!root.isConnected || root.hasAttribute('aria-busy')) return;
        changes.forEach(({field,record,value}) => { ws.draft[record.studentId] = field.value = value; });
        message.replaceChildren();
        paint();
        toast(`已应用 ${changes.length} 项修改，请暂存草稿`);
      });
    };
    undo.onclick = async () => {
      if (!isDirty() || !await confirmAction('撤销本页所有未暂存的修改？')) return;
      records.forEach((row, i) => {
        if (fields[i]) ws.draft[row.studentId] = fields[i].value = text(row.score);
      });
      message.replaceChildren();
      clear();
      fields.find(Boolean)?.focus();
    };
    next.onclick = async () => {
      for (let step = 1; step <= fields.length; step++) {
        const i = (lastField + step) % fields.length;
        if (fields[i] && !fields[i].value.trim() && !records[i].examState) {
          clear();
          fields[i].focus();
          return;
        }
      }
      // A different page would replace the entire local draft. Never discard it silently.
      if (isDirty()) { toast('请先暂存本页修改，再定位其他页的漏分'); return; }
      if (!ws.sheet.firstMissingPage) return;
      busy();
      ws.classFilter = null;
      ws.page = ws.sheet.firstMissingPage;
      if (await loadSheet()) {
        const first = ws.sheet.scores.findIndex(r => r.score == null && !r.examState);
        const field = app.querySelectorAll('.score-table tbody tr[data-row]')[first]?.querySelector('.score-input');
        if (field) field.focus();
        else toast('成绩已更新，请重新核对全班进度');
      }
    };
    fields.forEach((field, index) => {
      if (!field) return;
      field.onfocus = () => { lastField = index; };
      field.onkeydown = event => {
        if (event.key !== 'Enter' || event.isComposing) return;
        event.preventDefault();
        const delta = event.shiftKey ? -1 : 1;
        for (let i = index + delta; i >= 0 && i < fields.length; i += delta) {
          if (fields[i] && !rows[i].hidden) { fields[i].focus(); fields[i].select(); break; }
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

  // Freeze the filtered selection and stage locally. Only Apply changes the page draft.
  function rapidEntry(selection, activeField, apply) {
    const items = selection.map(row => ({...row, value:text(row.field.value)}));
    const changes = () => items.filter(item => item.value !== text(item.field.value));
    const mask = document.createElement('dialog');
    mask.className = 'modal-mask rapid-panel';
    mask.innerHTML = `<div class="modal">
      <header><h3>${ICON.grades}逐个录分</h3><span id="rapid-position"></span></header>
      <div class="rapid-track"><i></i></div>
      <div class="rapid-current">
        <div aria-live="polite"><strong></strong><span></span></div>
        <input id="rapid-value" type="text" inputmode="none" autocomplete="off" spellcheck="false"
          placeholder="—" aria-describedby="rapid-status" autofocus>
      </div>
      <div id="rapid-status" role="status"></div>
      <div class="rapid-keys">
        ${['7','8','9','4','5','6','1','2','3','.','0','退格'].map(key=>
          `<button type="button" data-digit="${key}">${key}</button>`).join('')}
      </div>
      <div class="rapid-nav">
        <button id="rapid-prev" type="button">上一位</button>
        <button id="rapid-clear" type="button">清空</button>
        <button id="rapid-next" type="button">下一位</button>
      </div>
      <p>仅修改当前筛选结果，应用后请暂存草稿。<span>Enter 下一位 · Shift + Enter 上一位</span></p>
      <footer><button id="rapid-cancel" class="btn ghost">取消</button>
        <button id="rapid-apply" class="btn"></button></footer>
    </div>`;
    const find = selector => mask.querySelector(selector);
    const input = find('#rapid-value'), commit = find('#rapid-apply');
    const prev = find('#rapid-prev'), next = find('#rapid-next');
    let index = items.findIndex(item=>item.field===activeField);
    if (index < 0) index = Math.max(0,items.findIndex(item=>!item.value));

    function update() {
      const value = text(input.value);
      items[index].value = value;
      const bad = !!value && !valid(value);
      input.setAttribute('aria-invalid',String(bad));
      find('#rapid-status').textContent = bad ? problem(value)
        : !value ? '未录入' : Number(value)<60 ? '低于 60 分' : '已达及格线';
      const count = changes().length;
      commit.disabled = bad || !count;
      commit.textContent = count ? `应用 ${count} 项修改` : '应用到本页';
      prev.disabled = bad || index === 0;
      next.disabled = bad || index === items.length-1;
    }
    function show(i) {
      index = i;
      const {record,value} = items[i];
      find('#rapid-position').textContent = `第 ${i+1} / ${items.length} 人`;
      find('.rapid-track i').style.width = (i+1)*100/items.length + '%';
      find('.rapid-current div').innerHTML = `<strong>${esc(record.name)}</strong><span>${esc(record.sno)}</span>`;
      input.setAttribute('aria-label',`${record.name}的成绩`);
      input.value = value;
      update();
      input.focus({preventScroll:true});
      input.select();
    }
    input.oninput = update;
    input.onkeydown = e => {
      if (e.isComposing || !['Enter','ArrowUp','ArrowDown'].includes(e.key)) return;
      e.preventDefault();
      if (e.key==='ArrowUp' || (e.key==='Enter' && e.shiftKey)) prev.click();
      else if (index===items.length-1 && !commit.disabled) commit.focus();
      else next.click();
    };
    mask.onkeydown = e => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase()==='s') e.preventDefault();
    };
    find('.rapid-keys').onclick = e => {
      const key = e.target.dataset.digit;
      if (!key) return;
      const start = input.selectionStart, end = input.selectionEnd;
      if (key==='退格') input.setRangeText('', start===end ? Math.max(0,start-1) : start, end, 'end');
      else input.setRangeText(key,start,end,'end');
      input.focus({preventScroll:true});
      update();
    };
    find('#rapid-clear').onclick = () => { input.value=''; input.focus(); update(); };
    prev.onclick = () => show(index-1);
    next.onclick = () => show(index+1);
    find('#rapid-cancel').onclick = () => mask.close();
    commit.onclick = () => { mask.close(); apply(changes()); };
    mountModal(mask);
    show(index);
  }

  // A response must never replace edits made after the submitted snapshot.
  function busy() {
    const root = app.firstElementChild;
    root.setAttribute('aria-busy', 'true');
    const controls = [...root.querySelectorAll('.score-input, [data-note], [data-tally], [data-range], .sheet-pages button, .score-review button, .score-review select, .score-review input, #score-reset, #ws-save, #ws-confirm, #paste-scores, #bulk-top, #bulk-btn, #group-select, #toggle-analysis, [data-tab], [data-group], #next-unfilled')].filter(el => !el.disabled);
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
  return {progress, toolbar, analysis, bind, busy, position, resume, valid, problem, renderErrors, changed, edits, conflict, readOnly, examLabel, statusChip};
})();
