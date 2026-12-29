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

  function draftStatus(stage, count = 0) {
    const indicator = app.querySelector('#draft-indicator');
    if (!indicator) return;
    const label = {
      draft:'草稿 · 尚未录分', saved:'已暂存', check:'待核对',
      edited:`${count} 项未暂存`, applied:`已应用到本页 · ${count} 项未暂存`
    }[stage];
    if (indicator.dataset.stage === stage && indicator.textContent === label) return;
    indicator.dataset.stage = stage;
    indicator.removeAttribute('aria-label');
    indicator.classList.toggle('pending', !['draft','saved'].includes(stage));
    indicator.textContent = label;
    indicator.title = stage === 'saved' ? `服务器已暂存草稿 v${ws.sheet.version}，学生不可见` : label;
  }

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
    // An unacknowledged PUT may already have changed the baseline. Returning
    // to the old value is still a decision until the teacher has reconciled it.
    if (unverified.get(ws.sheet)?.intent.has(row.studentId) ||
        conflicts.get(ws.sheet)?.carry?.has(row.studentId)) return true;
    const value = text(ws.draft[row.studentId]);
    if (!value) return row.score != null;
    return !valid(value) || row.score == null || Number(value) !== Number(row.score);
  };
  const edits = () => ws.sheet.scores.filter(changed).map(row => {
    const value = text(ws.draft[row.studentId]);
    return {studentId:row.studentId, score:value ? Number(value) : null};
  });

  function progress() {
    return `<div class="score-progress" id="page-tallies" role="group" aria-label="按本页录入情况筛选">
      <span class="sr-only" id="score-summary"></span>
      <button type="button" data-tally="all">
        <svg viewBox="0 0 40 40" aria-hidden="true"><circle cx="20" cy="20" r="16"/>
          <circle class="tally-ring" cx="20" cy="20" r="16" pathLength="100"/></svg>
        <span><span id="tally-scope">本页已录</span><strong></strong></span>
      </button>
      ${ws.locked ? '' : '<button type="button" data-tally="missing"><span>未录入<strong></strong></span></button>'}
      ${readOnly() ? '' : '<button type="button" hidden data-tally="invalid"><span>有误<strong></strong></span></button>'}
      <button type="button" data-tally="failed"><span>低于 60 分<strong></strong></span></button>
    </div>`;
  }

  const ranges = [
    ['failed','低于 60','<60',0], ['from60','60 至 69.9','60–69.9',60],
    ['from70','70 至 84.9','70–84.9',70], ['from85','85 至 100','85–100',85]
  ];

  function analysis() {
    return `<aside class="score-analysis panel" id="sheet-analysis" aria-labelledby="analysis-title" aria-describedby="analysis-basis" hidden>
      <h3>${glyph('chart-no-axes-column-increasing')}<span id="analysis-title">本页分析</span><small>随录入更新</small></h3>
      <p id="analysis-basis" hidden></p>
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
    return `<div class="score-review" id="page-review">
      <div class="input-wrap">${ICON.search}<input class="input" id="score-search" type="search" enterkeyhint="search" placeholder="姓名或学号" title="按回车查询全班" aria-label="本页姓名或学号"></div>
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
      ${readOnly() ? '' : `<button type="button" class="btn text" id="revert-page" aria-label="撤销本页修改" disabled>撤销本页<span>修改</span></button>
        <button type="button" class="btn" id="focus-entry" title="逐个录分（Alt + E）" aria-keyshortcuts="Alt+E">${ICON.grades}逐个录分</button>`}
    </div>`;
  }

  function searchTarget() {
    const search = app.querySelector('#score-search');
    return search?.offsetWidth ? search : app.querySelector('#sheet-filters');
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

  // Keep a single entry button and its keyboard shortcut when a phone rotates.
  const compactEntry = matchMedia('(max-width:790px), (pointer:coarse) and (max-height:520px) and (max-width:960px)');
  const portraitSheet = matchMedia('(max-width:790px) and (min-height:481px)');
  function placeEntry() {
    const entry = app.querySelector('#focus-entry');
    if (!entry) return;
    // The class picker also contains the bulk action. Leave one entrance on phones.
    const picker = app.querySelector('.context-trigger');
    const header = app.querySelector('.scholar-tools');
    const home = app.querySelector('.staff-actions');
    const destination = portraitSheet.matches && header?.querySelector('#personal-tools') ? header : home;
    if (picker && destination && picker.parentElement !== destination) {
      const restore = document.activeElement === picker;
      destination.prepend(picker);
      if (restore) picker.focus({preventScroll:true});
    }
    const identity = app.querySelector('.sheet-version');
    const intro = app.querySelector('.page-intro');
    const groups = app.querySelector('.sheet-group');
    if (identity && intro && groups) {
      if (destination === header) intro.append(identity);
      else groups.after(identity);
    }
    const target = app.querySelector(compactEntry.matches ? '.staff-actions .top-actions' : '.score-review');
    if (!target || target === entry.parentElement) return;
    const focused = document.activeElement === entry;
    target.append(entry);
    if (focused) entry.focus();
  }
  compactEntry.addEventListener('change', placeEntry);
  portraitSheet.addEventListener('change', () => {
    placeEntry();
    // Reflow can otherwise put the filter bar in place of the open receipt.
    requestAnimationFrame(() => {
      const list = app.querySelector('.pending-receipt[open] ul');
      if (!list || document.querySelector('dialog[open]')) return;
      const focus = document.activeElement;
      if (focus === document.body || focus.id === 'check-draft' || list.parentElement.contains(focus)) {
        list.scrollIntoView({block:'center',behavior:'instant'});
      }
    });
  });

  function bind() {
    const root = app.firstElementChild;
    placeEntry();
    const find = selector => root.querySelector(selector);
    find('#jump-scores')?.addEventListener('click', () => {
      const table = find('#score-table');
      table.focus({preventScroll:true});
      table.scrollIntoView({block:'start',inline:'nearest'});
    });
    const rows = [...root.querySelectorAll('.score-table tbody tr[data-row]')];
    // Even on an editable sheet, an approved deferral has no input of its own.
    const fields = rows.map(row => row.querySelector('.score-input'));
    for (const row of rows) {
      const detail = row.querySelector('.expand-score');
      if (!detail) continue;
      detail.onclick = () => {
        const open = detail.getAttribute('aria-expanded') !== 'true';
        detail.setAttribute('aria-expanded', String(open));
        if (open) row.scrollIntoView({block:'nearest'});
      };
    }
    const search = find('#score-search'), filter = find('#score-filter');
    const next = find('#next-unfilled');
    const undo = find('#revert-page'), save = find('#ws-save'), message = find('#ws-msg');
    const filters = find('#sheet-filters');
    const showFilters = open => filters.setAttribute('aria-expanded', String(open));
    filters.onclick = () => showFilters(filters.getAttribute('aria-expanded') !== 'true');
    // Keep a focused control available when rotation or a keyboard reduces the viewport.
    find('.sheet-panel').addEventListener('focusin', event => {
      if (event.target.closest('.score-review,.score-progress')) showFilters(true);
    });
    const records = ws.sheet.scores;
    const core = Store.me.coreTeaching;
    const recordedHere = records.filter(isRecorded).length;
    const classTotal = ws.sheet.classTotal ?? ws.sheet.total;
    const recordedElsewhere = (ws.sheet.classRecorded ?? ws.sheet.recorded ?? recordedHere) - recordedHere;
    const analysis = find('#sheet-analysis'), toggle = find('#toggle-analysis');
    const analysisTitle = find('#analysis-title'), analysisBasis = find('#analysis-basis');
    const pageLabel = toggle.querySelector('.analysis-scope');
    const histogramGroup = analysis.querySelector('.score-bins');
    function explainAnalysis(pending, hidden) {
      const page = pending ? '原页' : '本页';
      if (pageLabel.textContent !== page) {
        pageLabel.textContent = page;
        toggle.setAttribute('aria-label', page + '分析');
        analysisTitle.textContent = page + '分析';
        histogramGroup.setAttribute('aria-label', '按' + page + '分数段筛选');
      }
      const text = [
        pending ? '待核对，按原页输入统计' : '',
        hidden ? `含筛选隐藏的 ${hidden} 人` : ''
      ].filter(Boolean).join('，');
      if (analysisBasis.textContent !== text) analysisBasis.textContent = text;
      analysisBasis.hidden = !text;
    }
    toggle.onclick = () => {
      analysis.hidden = !analysis.hidden;
      toggle.setAttribute('aria-expanded', String(!analysis.hidden));
      if (!analysis.hidden) analysis.scrollIntoView({block:'nearest'});
    };
    const pages = find('.sheet-pages');
    const tallyScope = find('#tally-scope');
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
    let lastField = -1, applied = false;

    function paint(keepFocus = false) {
      const query = search.value.trim().toLowerCase();
      const pendingIds = unverified.get(ws.sheet)?.ids;
      let visible = 0, missing = 0, invalid = 0, dirty = 0, totalTenths = 0;
      let lastVisibleField;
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
        const state = {all:true, missing:empty && (core || !marked), edited, invalid:bad};
        if (marked) state[record.examState] = true;
        if (bin >= 0) state[ranges[bin][0]] = true;
        const matches = state[filter.value] && (record.sno + ' ' + record.name).toLowerCase().includes(query);
        // Keep the active cell in place while the teacher finishes typing.
        row.hidden = !matches && !(keepFocus && field && document.activeElement === field);
        if (!row.hidden) {
          visible++;
          if (field) {
            if (lastVisibleField?.enterKeyHint === 'done') lastVisibleField.enterKeyHint = 'next';
            lastVisibleField = field;
          }
        }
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
        const errorId = 'score-problem-' + index;
        let note = field.nextElementSibling;
        if (bad) {
          if (!note) {
            note = document.createElement('small');
            note.className = 'score-problem';
            note.id = errorId;
            note.setAttribute('role','alert');
            field.after(note);
          }
          if (note.textContent !== field.title) note.textContent = field.title;
        } else if (note?.id === errorId) note.remove();
        field.setAttribute('aria-describedby',bad ? errorId+' score-hint' : 'score-hint');
        const status = row.querySelector('.record-state');
        const chip = bad ? '<span class="chip bad">格式有误</span>'
          : pendingIds?.has(record.studentId) ? '<span class="chip info">待核对</span>'
          : edited ? '<span class="chip info">未暂存</span>' : statusChip(value, record.examState);
        if (status.innerHTML !== chip) status.innerHTML = chip;
      });
      if (lastVisibleField && lastVisibleField.enterKeyHint !== 'done') lastVisibleField.enterKeyHint = 'done';
      if (keepFocus && invalid) Interactions.queueReveal();
      const filtered = !!(query || filter.value !== 'all' || ws.classFilter);
      filters.textContent = filtered ? '已筛选 ' + visible + ' 人' : dirty ? '筛选与撤销' : '查找筛选';
      // A saved mark can leave the filter before the replacement page is verified.
      // The visible row count is local. Hide the old server totals until read-back.
      const pending = Boolean(pendingIds);
      // Paging would replace the unverified rows, even when a saved mark
      // has already left the filtered list on the server.
      if (pages) pages.hidden = pending;
      explainAnalysis(pending, records.length - visible);
      const scope = pending ? '原页已录' : '本页已录';
      if (tallyScope.textContent !== scope) tallyScope.textContent = scope;
      find('#score-result').textContent = pending ? `当前显示 ${visible} 人` : `显示 ${visible}/${records.length} 人`;
      const clearClass = find('#clear-class');
      if (clearClass) {
        const text = pending ? '清除全班筛选' : `清除全班筛选（${ws.sheet.total} 人）`;
        if (clearClass.textContent !== text) clearClass.textContent = text;
      }
      find('#score-no-match').hidden = visible > 0 || !records.length;
      const done = records.length - missing - invalid;
      const overall = recordedElsewhere + done;
      const progress = find('.sheet-completion');
      const caption = progress.querySelector('span');
      const title = pending ? '全班统计' : '全班已录';
      if (caption.textContent !== title) caption.textContent = title;
      find('#class-progress').textContent = pending ? '待核对' : `${overall} / ${classTotal}`;
      progress.style.setProperty('--filled', !pending && classTotal ? overall*100/classTotal+'%' : '0%');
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
      const counts = {all:`${done} / ${records.length}`, missing, failed, invalid};
      find('.tally-ring').style.strokeDashoffset = records.length ? 100 - 100 * done / records.length : 100;
      tallies.forEach(button => {
        if (button.dataset.tally === 'invalid') button.hidden = !invalid && filter.value !== 'invalid';
        button.setAttribute('aria-pressed', String(button.dataset.tally === filter.value));
        button.querySelector('strong').textContent = counts[button.dataset.tally];
      });
      find('#score-summary').textContent = `${scope} ${done} / ${records.length} · 未录入 ${missing} · 低于 60 分 ${failed}`
        + (invalid ? ` · 格式有误 ${invalid}` : '');
      if (!save) return;
      entry.disabled = !fields.some((field, i) => field && !rows[i].hidden);
      const check = pending || (dirty && conflicts.has(ws.sheet));
      save.hidden = find('#ws-confirm').hidden = pending;
      if (!pending) find('#check-draft')?.remove();
      // A new sheet starts at v1, before anyone has written a score.
      const stored = ws.sheet.version > 1 || overall > 0;
      draftStatus(check ? 'check' : dirty ? (applied ? 'applied' : 'edited')
        : stored ? 'saved' : 'draft', dirty);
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
      showFilters(true);
      search.value = ws.classFilter.q;
      filter.value = ws.classFilter.filter;
    }
    find('#search-class').onclick = () => searchClass(false);
    search.onkeydown = event => {
      if (event.key==='Enter' && !event.isComposing) { event.preventDefault(); searchClass(false); }
    };
    if (find('#clear-class')) find('#clear-class').onclick = () => searchClass(true);
    find('#score-reset').onclick = () => { showFilters(true); clear(); search.focus(); };
    search.oninput = () => paint();
    filter.onchange = () => {
      if (filter.value !== 'all' || search.value) showFilters(true);
      paint();
    };
    paint();
    if (!save) return;
    entry.onclick = () => {
      const selection = records.flatMap((record,i) => rows[i].hidden || !fields[i] ? [] : [{record,field:fields[i]}]);
      if (!selection.length || root.hasAttribute('aria-busy')) return;
      rapidEntry(entry, selection, fields[lastField], changes => {
        if (!root.isConnected || root.hasAttribute('aria-busy')) return;
        changes.forEach(({field,record,value}) => { ws.draft[record.studentId] = field.value = value; });
        applied = true;
        if (!needsCheck(ws.sheet)) message.replaceChildren();
        paint();
        toast(`已应用到本页，共 ${changes.length} 项修改。${isDirty() ? '请暂存草稿。' : '与原分一致。'}`);
      });
    };
    undo.onclick = async () => {
      if (!isDirty() || !await confirmAction('撤销本页所有未暂存的修改？')) return;
      records.forEach((row, i) => {
        if (fields[i]) ws.draft[row.studentId] = fields[i].value = text(row.score);
      });
      if (!needsCheck(ws.sheet)) message.replaceChildren();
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
        const first = ws.sheet.scores.findIndex(r => r.score == null && (core || !r.examState));
        const row = app.querySelectorAll('.score-table tbody tr[data-row]')[first];
        const field = row?.querySelector('.score-input');
        if (field) field.focus();
        else if (row && core && ws.sheet.scores[first].examState) {
          row.tabIndex = -1;
          row.focus();
          toast('该生有考试状态，核实前请保留草稿。');
        } else toast('成绩已更新，请重新核对全班进度');
      }
    };
    fields.forEach((field, index) => {
      if (!field) return;
      field.onfocus = () => { lastField = index; };
      field.onkeydown = event => {
        if (event.key !== 'Enter' || event.isComposing) return;
        event.preventDefault();
        if (field.getAttribute('aria-invalid') === 'true') {
          field.select();
          field.closest('tr').scrollIntoView({block:'nearest'});
          return;
        }
        const delta = event.shiftKey ? -1 : 1;
        for (let i = index + delta; i >= 0 && i < fields.length; i += delta) {
          if (fields[i] && !rows[i].hidden) { fields[i].focus(); fields[i].select(); return; }
        }
        if (delta > 0 && matchMedia('(pointer:coarse)').matches) field.blur();
      };
      field.oninput = () => {
        applied = false;
        ws.draft[field.dataset.student] = field.value;
        if (!needsCheck(ws.sheet)) message.replaceChildren();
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
        if (!document.querySelector('dialog[open]')) (find('#check-draft') || save).click();
      }
    });
    save.onclick = () => { if (find('input.invalid')) clear(); saveDraft(); };
    find('#ws-confirm').onclick = reviewPublication;
  }

  // Freeze the filtered selection and stage locally. Only Apply changes the page draft.
  function rapidEntry(entry, selection, activeField, apply) {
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
    // A touch on a button need not focus it in WebKit. Return to the same
    // trigger, including when rotation moved it between toolbars.
    mountModal(mask, app, () => entry);
    show(index);
  }

  // A response must never replace edits made after the submitted snapshot.
  function busy() {
    const root = app.firstElementChild;
    root.setAttribute('aria-busy', 'true');
    const controls = [...root.querySelectorAll('.score-input, [data-note], [data-tally], [data-range], .sheet-pages button, #focus-entry, .score-review button, .score-review select, .score-review input, .score-conflict button, .score-conflict input, #score-reset, #ws-save, #ws-confirm, #check-draft, #paste-scores, #bulk-top, #bulk-btn, #group-select, #toggle-analysis, [data-tab], [data-group], #next-unfilled')].filter(el => !el.disabled);
    controls.forEach(el => { el.disabled = true; });
    return () => {
      root.removeAttribute('aria-busy');
      controls.forEach(el => { el.disabled = false; });
    };
  }

  // Ambiguous writes must be read back before another PUT, including Ctrl+S.
  // Keep marks only in memory and scope the check to the mounted sheet.
  const unverified = new WeakMap();
  const needsCheck = sheet => unverified.has(sheet);
  function uncertain(message, version, submitted, reason, error) {
    const ids = new Set(submitted.map(item => item.studentId));
    // The rejected inputs remain on the page until the write is verified.
    // Keep them separate from the rows actually sent in the PUT.
    const prior = conflicts.get(ws.sheet);
    const accepted = new Map();
    if (prior?.choices?.version === version) {
      const reviewed = reviewedMarks(ws.sheet,prior);
      for (const [id,discarded] of prior.choices.selected) {
        if (!ids.has(id)) accepted.set(id,{discarded,server:reviewed.get(id)});
      }
    }
    const intent = new Set([...ids,...accepted.keys()]);
    unverified.set(ws.sheet,{version,submitted,ids,accepted,intent});
    app.querySelector('#score-filter')?.dispatchEvent(new Event('change'));
    draftStatus('check');
    checkPrompt(message,reason || '暂时无法核实暂存结果。请保留本页。', error);
  }

  // A saved value may leave the active filter. Show exactly what was
  // sent, even when the teacher has since typed a different value.
  function pendingReceipt(sheet) {
    const submitted = unverified.get(sheet)?.submitted;
    if (!submitted?.length) return '';
    const byId = new Map(sheet.scores.map(row => [row.studentId,row]));
    const lines = submitted.map(({studentId,score}) => {
      const row = byId.get(studentId);
      if (!row) return '';
      const value = score == null ? '清空成绩' : esc(score)+' 分';
      return `<li><span>${esc(row.name)} · ${esc(row.sno)}</span><strong>${value}</strong></li>`;
    }).join('');
    if (!lines) return '';
    const list = `<ul>${lines}</ul>`;
    if (submitted.length === 1) return `<div class="pending-receipt">本次提交${list}</div>`;
    return `<details class="pending-receipt"><summary>查看本次提交的 ${submitted.length} 人</summary>${list}</details>`;
  }

  function checkPrompt(message, reason, error) {
    const reference = errorReference(error);
    message.innerHTML = `<div class="notice warn verify-save">${ICON.alert}<div>
      <strong id="check-reason">${esc(reason)}</strong>
      <p id="check-help">核对只读，确认一致后可公布。原页统计包含筛选后隐藏的行，核对后更新全班统计和分页。</p>
      ${pendingReceipt(ws.sheet)}
      ${reference ? `<details class="check-reference"><summary>错误详情</summary>${reference}</details>` : ''}
      </div></div>`;
    // The footer stays reachable even when the receipt is longer than the screen.
    const footer = app.querySelector('#ws-save').parentElement;
    footer.querySelector('#check-draft')?.remove();
    const button = document.createElement('button');
    button.type = 'button';
    button.id = 'check-draft';
    button.className = 'btn';
    button.textContent = '联网核对';
    button.setAttribute('aria-describedby','check-reason check-help');
    footer.append(button);
    button.onclick = () => checkDraft(message);
    if (!document.querySelector('dialog[open]')) button.focus({preventScroll:true});
    message.scrollIntoView({block:'nearest'});
  }

  async function checkDraft(message) {
    const sheet = ws.sheet, attempt = unverified.get(sheet);
    if (!attempt || app.firstElementChild.hasAttribute('aria-busy')) return;
    const invalid = app.querySelector('.score-input[aria-invalid=true]');
    if (invalid) {
      app.querySelector('#score-reset').click();
      invalid.focus();
      invalid.select();
      // The inline field error is live. Keep the recovery prompt independent of it.
      invalid.scrollIntoView({block:'center'});
      return;
    }
    const view = Enterprise.scope(app.firstElementChild);
    const current = () => view.current() && message.isConnected && sheet === ws.sheet;
    const restore = busy(), prior = conflicts.get(sheet);
    const identities = new Map(prior?.identities);
    rememberStudents(identities,sheet.scores);
    const action = app.querySelector('#check-draft');
    if (action) action.textContent = '核对中…';
    message.textContent = '正在核对服务器成绩，输入仍保留在本页…';
    try {
      const read = await readClass(view,sheet,{identities,currentVersion:attempt.version});
      if (!current()) return;
      const changedNow = edits();
      // A choice still applies only to the two exact values compared.
      // Typing another value (even the original blank) requires a new review.
      const selected = new Map();
      for (const {studentId:id,score} of changedNow) {
        const choice = attempt.accepted.get(id);
        if (choice && choice.discarded === score && sameScore(choice.server,read.rows.get(id))) {
          selected.set(id,score);
        }
      }
      const remaining = changedNow.filter(edit => !selected.has(edit.studentId));
      if (read.version > attempt.version && matchesEdits(read.rows,attempt.submitted) && matchesEdits(read.rows,remaining)) {
        // The immediate next version may only contain this save. Later
        // versions can also include another teacher's independent changes.
        if (read.version === attempt.version + 1) {
          const before = reviewedMarks(sheet,prior);
          if (read.rows.size !== (prior ? before.size : sheet.classTotal)) throw new Error('班级人数已变化');
          assertUneditedRows(before,attempt.ids,read.rows);
          if (prior) assertRosterOrder(before,read.rows);
        }
        // Load the original filtered page without unmounting the draft on read failure.
        const {data,error} = await requestSheet(view);
        if (!current()) return;
        if (error) throw error;
        await reconcilePage(view,sheet,data,read,identities);
        if (!current()) return;
        const snapshot = position();
        applySheet(data);
        if (!read.locked && !ScoreEditor.readOnly()) {
          resume(snapshot,remaining);
          if (document.activeElement === document.body) searchTarget()?.focus();
        }
        toast(selected.size ? '已核对，成绩与确认的选择一致' : '已核对，服务器成绩与输入一致');
        return;
      }
      if (read.version === sheet.version && !read.locked && !prior &&
          sheet.scores.every(row => sameScore(read.rows.get(row.studentId),row))) {
        unverified.delete(sheet);
        message.innerHTML = edits().length
          ? '<div class="notice info">服务器尚未保存本次修改。输入已保留，请再次点“暂存草稿”。</div>'
          : '<div class="notice info">已核对，服务器成绩与当前输入一致。</div>';
        message.scrollIntoView({block:'nearest'});
        return;
      }
      rememberStudents(identities,read.rows.values());
      conflicts.set(sheet,{identities,snapshot:read.rows,currentVersion:read.version,
        carry:attempt.intent, choices:{version:read.version,selected}, read,yourVersion:sheet.version,time:read.time});
      unverified.delete(sheet);
      reviewConflict(message,changedNow);
    } catch (error) {
      if (current()) checkPrompt(message,'未能核对完整成绩。输入仍在本页，连接恢复后请重试。', error);
    } finally {
      restore();
      if (current()) {
        app.querySelector('#score-filter').dispatchEvent(new Event('change'));
        if (document.activeElement === document.body) {
          const target = app.querySelector('#check-draft, #conflict-title') ||
            app.querySelector('#ws-save:enabled') || searchTarget();
          target?.focus({preventScroll:true});
        }
      } else if (sheet === ws.sheet && message.isConnected) {
        checkPrompt(message,'切换页面时未能核实暂存结果。输入已保留，请再次核对。');
      }
    }
  }

  // A remounted sheet has its own version and must not inherit this page's conflict.
  const conflicts = new WeakMap();
  const readTime = () => new Date().toLocaleTimeString('zh-CN', {hour12:false});
  const sameScore = (a,b) => !!a && !!b && a.score === b.score && examLabel(a.examState) === examLabel(b.examState);
  const show = (value, state) => value == null ? examLabel(state) || '未录入' : esc(value);
  const showRow = row => row ? show(row.score, row.examState) : '已移除';
  function student(row) {
    const number = String(row.sno ?? '');
    return `<td>${esc(row.name)}<small>${esc(number.slice(0, -4))}<b>${esc(number.slice(-4))}</b></small></td>`;
  }

  // Join by studentId only. A name can be shared and a roster change can shift every page.
  function indexScores(scores, identities, sameVersionRows) {
    const rows = new Map(), numbers = new Set();
    for (const {studentId,name,sno,score,examState} of scores) {
      const previous = identities.get(studentId);
      if (![studentId,name,sno].every(value => typeof value === 'string' && value.trim()) ||
          rows.has(studentId) || numbers.has(sno) ||
          (examState != null && (!examLabel(examState) || score !== null)) ||
          (previous && (previous.sno !== sno || previous.name !== name)) ||
          (score !== null && (!Number.isFinite(score) || !valid(score))) ||
          (sameVersionRows && !sameScore(sameVersionRows.get(studentId),{score,examState}))) {
        throw new Error('学生身份或成绩不一致');
      }
      rows.set(studentId, {studentId,name,sno,score,examState});
      numbers.add(sno);
    }
    if (sameVersionRows && rows.size !== sameVersionRows.size) throw new Error('名单不完整');
    return rows;
  }

  // Keep identity across departures, later additions and repeated 409s. Never retain old scores here.
  function rememberStudents(identities, rows) {
    for (const {studentId,name,sno} of rows) identities.set(studentId, {name,sno});
  }

  function matchesEdits(rows, edits) {
    return edits.every(edit => {
      const row = rows.get(edit.studentId);
      return row && !row.examState && row.score === edit.score;
    });
  }

  function inScoreRange(row, filter) {
    if (filter === 'all') return true;
    if (row.examState) return row.examState === filter || (Store.me.coreTeaching && filter === 'missing');
    if (row.score === null) return filter === 'missing';
    return ranges.findLast(range => row.score >= range[3])?.[0] === filter;
  }

  // Pure name/number searches have stable membership across a score edit.
  // A score filter can change. Reconstruct its page from a full read in the
  // server's order when possible, without guessing the database's collation.
  function verifyRoster(sheet, data, read, submitted) {
    const filter = ws.classFilter?.filter ?? 'all';
    if (!data.scores.every(row => inScoreRange(row,filter))) throw new Error('成绩与筛选条件不符');
    let expected;
    if (read && (!ws.classFilter?.q || read.searchRows)) {
      const rows = [...(read.searchRows ?? read.rows).values()].filter(row => inScoreRange(row,filter));
      if (rows.length !== data.total) throw new Error('筛选人数不一致');
      const start = (data.page - 1) * data.pageSize;
      expected = rows.slice(start,start + data.pageSize);
    } else if (!ws.classFilter && conflicts.has(sheet)) {
      // Both latestValues and the unfiltered class use ScoreMapper's sno order.
      // The mounted page may still show the roster from before the conflict.
      const latest = reviewedMarks(sheet,conflicts.get(sheet));
      const start = (data.page - 1) * data.pageSize;
      expected = [...latest.values()].slice(start,start + data.pageSize);
    } else if (!conflicts.has(sheet) && sheet.classTotal === data.classTotal &&
        (filter === 'all' || submitted?.every(edit => inScoreRange(edit,filter)))) {
      // A score-only save cannot drop other students if every edited value
      // still matches and this page has not been rebased after a conflict.
      if (sheet.total !== data.total) throw new Error('名单人数已变化');
      expected = sheet.scores;
    }
    if (expected && (expected.length !== data.scores.length ||
        expected.some((row,i) => row.studentId !== data.scores[i].studentId))) {
      throw new Error('学生名单或顺序不一致');
    }
  }

  // Mirrors ScoreMapper.missingScore. A numeric zero is recorded in both modes.
  function isRecorded(row) {
    return row.score != null || (!Store.me.coreTeaching && !!row.examState);
  }

  // Search preserves class order (ScoreMapper orders both lists by sno).
  // Test where the first gap could be, without guessing who was filtered out.
  function possibleGap(data, rows, here) {
    const {page, pageSize, total, recorded, classTotal, classRecorded, firstMissingPage} = data;
    if (recorded === total) return true; // The gap can be anywhere outside the matches.
    const outsideRecorded = classRecorded - recorded;
    const outsideHasGap = classTotal - total > outsideRecorded;
    const first = (firstMissingPage - 1) * pageSize;
    // [low, high] counts consecutive recorded matches before their first gap.
    // Excluded marks can precede them. An excluded gap can also occur earlier.
    function intersects(low, high) {
      return (outsideHasGap || low < first + pageSize) && first <= high + outsideRecorded;
    }
    // A completed multi-page read is a single window starting at row zero.
    const start = rows.length === total ? 0 : (page - 1) * pageSize;
    const unseenRecorded = recorded - here;
    const unseenHasGap = total - rows.length > unseenRecorded;
    if (start && unseenHasGap && intersects(0,Math.min(start - 1,unseenRecorded))) return true;
    if (unseenRecorded < start) return false;
    const gap = rows.findIndex(row => !isRecorded(row));
    return gap < 0 ? intersects(start + rows.length,recorded) : intersects(start + gap,start + gap);
  }

  function checkCounts(data, visibleRows, wholeRows, query, narrowed) {
    const {recorded, classRecorded, classTotal, total, firstMissingPage, pageSize} = data;
    const here = visibleRows.filter(isRecorded).length;
    if ((query ? data.query !== query : data.query != null) ||
        (narrowed ? data.matchedOf !== classTotal : data.matchedOf != null) ||
        !Number.isSafeInteger(recorded) || !Number.isSafeInteger(classRecorded) ||
        recorded < here || recorded > here + total - visibleRows.length ||
        classRecorded < recorded || classRecorded > recorded + classTotal - total) {
      throw new Error('查询条件或已录人数不一致');
    }
    const complete = classRecorded === classTotal;
    if (complete ? firstMissingPage != null : !Number.isSafeInteger(firstMissingPage) ||
        firstMissingPage < 1 || firstMissingPage > Math.floor(classRecorded / pageSize) + 1) {
      throw new Error('漏分页码不一致');
    }
    if (!complete && !wholeRows && !possibleGap(data,visibleRows,here)) {
      throw new Error('漏分页码与本页成绩不一致');
    }
    if (wholeRows) {
      const gap = wholeRows.findIndex(row => !isRecorded(row));
      if (classRecorded !== wholeRows.filter(isRecorded).length ||
          (gap >= 0 && firstMissingPage !== Math.floor(gap / pageSize) + 1)) {
        throw new Error('全班进度与成绩不一致');
      }
    }
  }

  // Both the initial receipt and a retry must validate the page before replacing the draft.
  function verifiedPage(sheet, data, version, identities, read, submitted) {
    const {page, pageSize, total, classTotal, scores} = data;
    if (data.scoresheetId !== sheet.scoresheetId || data.courseId !== sheet.courseId ||
        data.groupId !== sheet.groupId || data.version !== version ||
        !Number.isSafeInteger(total) || total < 0 || !Number.isSafeInteger(classTotal) ||
        classTotal < total || (!ws.classFilter && total !== classTotal) ||
        pageSize !== sheet.pageSize || page !== Math.min(sheet.page, Math.max(1, Math.ceil(total / pageSize))) ||
        !Array.isArray(scores) || scores.length !== Math.min(pageSize, total - (page - 1) * pageSize) ||
        typeof data.locked !== 'boolean' || typeof data.componentMode !== 'boolean' || data.rosterIssue) {
      throw new Error('成绩单或分页信息不一致');
    }
    if (read) rememberStudents(identities,read.rows.values());
    const rows = indexScores(scores, identities);
    verifyRoster(sheet,data,read,submitted);
    const whole = read ? [...read.rows.values()] : scores.length === classTotal ? scores : null;
    checkCounts(data,scores,whole,ws.classFilter?.q ?? '',Boolean(ws.classFilter));
    // At the next version only submitted marks can change the previous total.
    // Later versions and conflict retries use a different baseline.
    if (!whole && !conflicts.has(sheet) && submitted && version === sheet.version + 1) {
      const previous = new Map(sheet.scores.map(row => [row.studentId,row]));
      const delta = submitted.reduce((n,edit) =>
        n + Number(isRecorded(edit)) - Number(isRecorded(previous.get(edit.studentId))), 0);
      if (data.classRecorded !== sheet.classRecorded + delta) throw new Error('全班已录人数不一致');
    }
    if (read) {
      if (classTotal !== read.rows.size || read.locked !== (data.locked || data.componentMode) ||
          !scores.every(row => sameScore(read.rows.get(row.studentId),row))) {
        throw new Error('当前页与全班成绩不一致');
      }
    }
    return rows;
  }

  function reviewedMarks(sheet, prior) {
    return prior?.read?.rows ?? prior?.snapshot ?? new Map(sheet.scores.map(row => [row.studentId,row]));
  }

  // A second student can disappear from the visible band in an invalid
  // response. Compare all previously reviewed marks against the full read.
  function assertUneditedRows(before, edited, rows) {
    for (const [id,row] of before) {
      if (!edited.has(id) && !sameScore(rows.get(id),row)) throw new Error('其他成绩有变化');
    }
  }

  async function verifySave(view, sheet, data, version, submitted) {
    const prior = conflicts.get(sheet);
    const identities = new Map(prior?.identities);
    rememberStudents(identities,sheet.scores);
    const rows = verifiedPage(sheet,data,version,identities,null,submitted);
    if (data.locked || data.componentMode) throw new Error('成绩单已锁定');
    // On a conflict retry, compare untouched marks to the teacher's latest
    // reviewed roster, not the stale sheet that is still mounted.
    const before = reviewedMarks(sheet,prior);
    const edited = new Set(submitted.map(edit => edit.studentId));
    if (data.classTotal !== (prior ? before.size : sheet.classTotal)) throw new Error('班级人数已变化');
    // After a 409 the mounted page belongs to an older version. Even when
    // every edit is visible, another student can be missing from a search.
    let needsRoster = Boolean(prior && ws.classFilter);
    for (const [id,row] of rows) {
      if (!before.has(id)) {
        // An edited mark can move a different student into a narrowed page.
        // A complete class or a text-only search cannot gain a new identity.
        if (!ws.classFilter || ws.classFilter.filter === 'all' || before.size === data.classTotal) {
          throw new Error('名单不一致');
        }
        needsRoster = true;
      }
      if (!edited.has(id) && before.has(id) && !sameScore(before.get(id),row)) throw new Error('其他成绩有变化');
    }
    if (!needsRoster && matchesEdits(rows,submitted)) return;
    // Saving can legitimately move a student out of a score filter. Check the
    // unfiltered roster at the acknowledged version without issuing another PUT.
    if (!ws.classFilter || (!needsRoster && !submitted.some(edit => !rows.has(edit.studentId)))) {
      throw new Error('成绩与输入不符');
    }
    const read = await readClass(view,sheet,{identities,currentVersion:version});
    if (read.version !== version || !matchesEdits(read.rows,submitted)) throw new Error('全班成绩与输入不符');
    assertUneditedRows(before,edited,read.rows);
    if (prior) assertRosterOrder(before,read.rows);
    await reconcilePage(view,sheet,data,read,identities);
  }

  // Both SQL queries use the same ordering. Compare IDs, without
  // reimplementing the database collation in the browser.
  function assertRosterOrder(full, subset) {
    const ids = subset.keys();
    let next = ids.next();
    for (const id of full.keys()) {
      if (next.done) return;
      if (id === next.value) next = ids.next();
    }
    if (!next.done) throw new Error('学生名单或顺序不一致');
  }

  // If a mark left a combined text and score filter, the next row may come from
  // another page. Ask the server for the text match in its own collation/order,
  // then apply the band locally and compare with the acknowledged class.
  async function reconcilePage(view,sheet,data,read,identities) {
    const {q,filter} = ws.classFilter ?? {};
    let scope = read;
    if (q && (filter !== 'all' || conflicts.has(sheet))) {
      const search = await readClass(view,sheet,{identities:read.rows,currentVersion:read.version},q);
      if (!view.current() || search.version !== read.version || search.classTotal !== read.rows.size ||
          search.classRecorded !== read.classRecorded ||
          search.locked !== read.locked || ![...search.rows].every(([id,row]) => sameScore(read.rows.get(id),row)) ||
          sheet.scores.some(row => read.rows.has(row.studentId) && !search.rows.has(row.studentId))) {
        throw new Error('搜索名单与全班成绩不一致');
      }
      assertRosterOrder(read.rows,search.rows);
      scope = {...read,searchRows:search.rows};
    }
    verifiedPage(sheet,data,read.version,identities,scope);
  }

  function conflict(message, {latestValues, yourVersion, currentVersion}, submitted) {
    draftStatus('check');
    // A 409 covers the entire class. Keep it distinct from subsequent read-only requests.
    const previous = conflicts.get(ws.sheet);
    const identities = previous?.identities ?? new Map();
    if (!previous) rememberStudents(identities, ws.sheet.scores);
    let snapshot;
    try {
      const minimum = previous?.read?.version ?? previous?.currentVersion ?? ws.sheet.version;
      if (!Number.isSafeInteger(currentVersion) || currentVersion < minimum) throw new Error('成绩单版本不一致');
      const sameVersionRows = previous && currentVersion === minimum
        ? previous.read?.rows ?? previous.snapshot : null;
      snapshot = indexScores(latestValues, identities, sameVersionRows);
    } catch {
      if (previous) previous.invalid = true;
      message.innerHTML = '<div class="notice bad" role="alert">冲突快照中的学生身份或成绩不一致。输入已保留，请重新暂存以核对。</div>';
      message.scrollIntoView({block:'nearest'});
      return;
    }
    rememberStudents(identities, snapshot.values());
    conflicts.set(ws.sheet, {snapshot, identities, yourVersion, currentVersion, carry:previous?.carry, time:readTime()});
    reviewConflict(message, submitted);
  }

  // Never apply a read to the mounted sheet. Its draft still belongs to the original version.
  async function readClass(view, sheet, pending, query = '') {
    const path = `/api/teacher/courses/${encodeURIComponent(sheet.courseId)}/scoresheets/${encodeURIComponent(sheet.groupId)}`;
    const suffix = query ? '&q=' + encodeURIComponent(query) : '';
    const minimumVersion = pending.read?.version ?? pending.currentVersion;
    const scores = [], pageSize = 100;
    let first;
    for (let page=1; ; page++) {
      const data = await Enterprise.request(view,'GET',`${path}?page=${page}&pageSize=${pageSize}${suffix}`);
      first ??= data;
      if (data?.scoresheetId !== sheet.scoresheetId || data.courseId !== sheet.courseId || data.groupId !== sheet.groupId ||
          !Number.isSafeInteger(data.version) || data.version < minimumVersion || data.version !== first.version ||
          typeof data.locked !== 'boolean' || typeof data.componentMode !== 'boolean' ||
          data.page !== page || data.pageSize !== pageSize || data.total !== first.total ||
          !Number.isSafeInteger(data.total) || data.total < 0 ||
          !Number.isSafeInteger(data.classTotal) || data.classTotal !== first.classTotal ||
          (query ? data.classTotal < data.total : data.classTotal !== data.total) ||
          data.classRecorded !== first.classRecorded || data.recorded !== first.recorded ||
          data.firstMissingPage !== first.firstMissingPage ||
          data.locked !== first.locked || data.componentMode !== first.componentMode ||
          data.rosterIssue !== first.rosterIssue ||
          !Array.isArray(data.scores) || data.scores.length !== Math.min(pageSize, data.total - scores.length)) {
        throw new Error('成绩单已变化或名单不完整');
      }
      checkCounts(data,data.scores,null,query,Boolean(query));
      scores.push(...data.scores);
      if (scores.length === data.total) {
        checkCounts(data,scores,data.total === data.classTotal ? scores : null,query,Boolean(query));
        const sameVersionRows = data.version === minimumVersion ? pending.read?.rows ?? pending.snapshot : null;
        const rows = indexScores(scores, pending.identities, sameVersionRows);
        return {rows,classTotal:data.classTotal,classRecorded:data.classRecorded,version:data.version,time:readTime(),
          locked:data.locked || data.componentMode || !!data.rosterIssue};
      }
    }
  }

  // Fill untouched rows from the same version as the teacher's review. A
  // concurrent change must still reach the server with the original version.
  async function submission(view, sheet, version, edits) {
    if (!Store.me.coreTeaching) return edits;
    const pending = conflicts.get(sheet);
    let rows;
    if (pending) {
      const reviewed = pending.read ?? {version:pending.currentVersion,rows:pending.snapshot};
      if (reviewed.version !== version || pending.invalid) throw new Error('请重新核对全班成绩');
      rows = reviewed.rows;
    } else if (sheet.scores.length === sheet.classTotal) {
      rows = indexScores(sheet.scores, new Map());
    } else {
      const identities = new Map();
      rememberStudents(identities,sheet.scores);
      const latest = await readClass(view,sheet,{identities,currentVersion:version});
      if (latest.locked) throw new Error('成绩单不可编辑，请重新核对');
      // A stale write will be rejected before validation and return a 409
      // snapshot. Never rebase the user's draft on a newer version silently.
      if (latest.version !== version) return edits;
      rows = latest.rows;
    }
    return mergeSheet(rows,edits);
  }

  // Keep the teacher's selection separate from marks filled in by the client.
  function saveRequest(version, scores, edits) {
    const request = {version,scores};
    if (Store.me.coreTeaching) request.editedStudentIds = edits.map(row=>row.studentId);
    return request;
  }

  function mergeSheet(rows, edits) {
    const values = new Map(edits.map(row=>[row.studentId,row.score]));
    if (edits.some(row=>!rows.has(row.studentId))) throw new Error('名单已变化，请核对后暂存');
    return [...rows.values()].map(({studentId,score})=>({
      studentId,score:values.has(studentId)?values.get(studentId):score
    }));
  }

  // Paste reads the entire roster twice. Include unchanged rows only after
  // checking that both passes agree on every mark and exam state.
  function pasteSubmission({rows,verified}, changes) {
    const edits = changes.map(({studentId,score}) => ({studentId,score}));
    const before = indexScores(rows,new Map());
    const checked = indexScores(verified,before,before);
    return Store.me.coreTeaching ? mergeSheet(checked,edits) : edits;
  }

  // A pasted batch can span pages. Check the entire acknowledged version and
  // the teacher's filtered page before replacing the visible sheet.
  async function verifyPaste(view, sheet, preview, changes) {
    const version = preview.version + 1;
    const before = indexScores(preview.rows,new Map());
    const read = await readClass(view,sheet,{identities:before,currentVersion:version});
    if (read.version !== version || read.locked || read.rows.size !== before.size ||
        !matchesEdits(read.rows,changes)) throw new Error('全班成绩与本次暂存不一致');
    const edited = new Set(changes.map(row=>row.studentId));
    assertUneditedRows(before,edited,read.rows);
    const {data,error} = await requestSheet(view);
    if (error) throw error;
    await reconcilePage(view,sheet,data,read,new Map());
    return data;
  }

  function classPreview(panel, pending, firstEdit) {
    const {snapshot,currentVersion,read} = pending;
    const rows = [...read.rows.values()];
    const differences = rows.filter(row => !sameScore(row,snapshot.get(row.studentId)));
    const removed = [...snapshot.values()].filter(row => !read.rows.has(row.studentId));
    const added = differences.filter(row => !snapshot.has(row.studentId)).length;
    const roster = added || removed.length
      ? `（现有 ${rows.length} 人，新增 ${added} 人，已移除 ${removed.length} 人）` : '';
    // Include departures after current students without changing the class page boundaries.
    const all = rows.concat(removed), changes = differences.concat(removed);
    const size = 50;
    let page = Math.max(0, Math.floor(all.findIndex(row => row.studentId === firstEdit)/size));
    panel.hidden = false;
    panel.innerHTML = `<h4 id="class-version" tabindex="-1">全班只读 · v${read.version} · ${esc(read.time)} 读取</h4>
      <div class="snapshot-tools">
        <button type="button" class="btn ghost" id="snapshot-changes" aria-pressed="false">只看差异（${changes.length}）</button>
        <button type="button" class="btn ghost" id="snapshot-prev">上一页</button>
        <button type="button" class="btn ghost" id="snapshot-next">下一页</button>
      </div>
      <p id="snapshot-page" role="status"></p>
      <div class="conflict-rows" tabindex="0" role="region" aria-labelledby="class-version" aria-describedby="snapshot-page">
        <table aria-labelledby="class-version"><thead><tr><th scope="col">学生</th>
        <th scope="col">冲突 v${esc(currentVersion)}</th><th scope="col">读取 v${read.version}</th></tr></thead>
        <tbody></tbody></table>
      </div>`;
    const toggle = panel.querySelector('#snapshot-changes');
    const previous = panel.querySelector('#snapshot-prev'), next = panel.querySelector('#snapshot-next');
    const region = panel.querySelector('.conflict-rows');
    function display() {
      const list = toggle.getAttribute('aria-pressed') === 'true' ? changes : all;
      const pages = Math.max(1, Math.ceil(list.length/size));
      // Do not offer empty filters and impossible page turns on a single-screen read.
      toggle.hidden = changes.length === 0;
      previous.hidden = next.hidden = pages === 1;
      toggle.parentElement.hidden = toggle.hidden && previous.hidden;
      previous.setAttribute('aria-disabled',String(page===0));
      next.setAttribute('aria-disabled',String(page===pages-1));
      const range = pages > 1 ? `第 ${page+1} / ${pages} 页 · ` : '';
      const summary = changes.length ? roster : ' · 与冲突时的成绩一致';
      panel.querySelector('#snapshot-page').textContent = `${range}共 ${list.length} 人${summary}`;
      region.hidden = !list.length;
      region.querySelector('tbody').innerHTML = list.slice(page*size,(page+1)*size).map(row => {
        const before = snapshot.get(row.studentId), after = read.rows.get(row.studentId);
        return `<tr data-student-id="${esc(row.studentId)}">${student(row)}<td>${before ? showRow(before) : '未加入'}</td><td>${sameScore(before,after)
          ? showRow(after) : '<strong>'+showRow(after)+'</strong>'}</td></tr>`;
      }).join('');
      region.scrollTop=0;
    }
    toggle.onclick = () => {
      toggle.setAttribute('aria-pressed',String(toggle.getAttribute('aria-pressed')!=='true'));
      page=0;
      display();
    };
    previous.onclick = () => { if (page) { page--; display(); } };
    next.onclick = () => { if (next.getAttribute('aria-disabled')==='false') { page++; display(); } };
    display();
  }

  // Choices belong to the exact values the teacher compared. A fresh 409
  // installs a new pending object. Reopening the same review keeps its choices.
  function scoreChoices(pending, version, own, latest, overlaps) {
    const value = score => score ?? '未录入';
    const ids = new Set(overlaps.map(row => row.studentId));
    const selected = new Map();
    const previous = pending.choices;
    if (previous?.version === version) {
      for (const [id,score] of previous.selected) {
        if (ids.has(id) && own.get(id) === score) selected.set(id,score);
      }
    }
    pending.choices = {version,selected};
    function cell({studentId:id,name,sno}) {
      const server = showRow(latest.get(id));
      if (!ids.has(id)) return server;
      const label = `${name}（${sno}）采用 v${version} 的 ${value(latest.get(id).score)}，放弃我填的 ${value(own.get(id))}`;
      return `<label class="score-choice"><input type="checkbox" data-use-server="${esc(id)}"
        aria-label="${esc(label)}" ${selected.has(id) ? 'checked' : ''}><span>${server}</span></label>`;
    }
    return {selected,cell};
  }

  function reviewConflict(message, submitted, refreshed=false) {
    const sheet = ws.sheet;
    const pending = conflicts.get(sheet);
    if (!pending || pending.invalid) return false;
    draftStatus('check');
    const {snapshot:atConflict, yourVersion, currentVersion, read} = pending;
    const latest = read?.rows || atConflict;
    const version = read?.version ?? currentVersion;
    const own = new Map(submitted.map(row => [row.studentId, row.score]));
    const blocked = new Set();
    const reasons = new Set();
    for (const id of own.keys()) {
      const row = latest.get(id);
      const reason = row ? examLabel(row.examState) : '已移除';
      if (reason) {
        blocked.add(id);
        reasons.add(reason);
      }
    }
    const eligible = own.size - blocked.size;
    // The write includes every eligible input. Some already match the latest
    // read after an uncertain save. Accepting a peer value removes one difference.
    const different = [...own].filter(([id,score])=>!blocked.has(id) && latest.get(id).score!==score).length;
    function saveScope(accepted) {
      const count=eligible-accepted;
      return different===eligible ? `暂存你的 ${count} 项` : `暂存 ${count} 项，其中 ${different-accepted} 项有差异`;
    }
    const restriction = blocked.size ? `${blocked.size} 项涉及${[...reasons].join('、')}，不能按普通成绩暂存。` : '';
    const guidance = read?.locked ? '成绩单当前不可编辑。输入仍保留，请核对后再决定是否放弃修改。' : blocked.size
      ? restriction + (eligible ? `可单独暂存其余 ${eligible} 项。` : '请核对最新值，或放弃修改并重新加载。')
      : `选择“保留我填的”将按 v${version} ${saveScope(0)}。`;
    const action = blocked.size && eligible ? `只暂存其他 ${eligible} 项` : '保留我填的';
    const compared = sheet.scores.filter(row => own.has(row.studentId) || !sameScore(row,latest.get(row.studentId)));
    const overlaps = compared.filter(({studentId:id, score}) => own.has(id) && !blocked.has(id) &&
      latest.get(id).score !== score && latest.get(id).score !== own.get(id));
    const overlapIds = new Set(overlaps.map(row => row.studentId));
    compared.sort((a,b) => Number(overlapIds.has(b.studentId)) - Number(overlapIds.has(a.studentId)));
    const canChoose = !read?.locked && overlaps.length > 0;
    // Once a later read is available, distinguish the original page from the live class result.
    const previewLabel = read ? `冲突快照 v${currentVersion}` : '查看最新值';
    const {selected,cell} = scoreChoices(pending,version,own,latest,canChoose ? overlaps : []);
    message.innerHTML = `<section class="score-conflict" aria-live="off" aria-labelledby="conflict-title">
      <h3 id="conflict-title" tabindex="-1" aria-describedby="conflict-help">${pending.carry ? '服务器成绩与当前输入不同' : '另一窗口已更新成绩'} · v${esc(yourVersion)} → v${esc(version)}</h3>
      <p id="conflict-help">${pending.carry ? '请核对版本，当前输入已保留。' : '本次未暂存，输入已保留。'}${esc(guidance)}</p>
      <div class="conflict-rows" role="region" aria-label="本页成绩差异" tabindex="0">
      <table><thead><tr><th scope="col">学生</th><th scope="col">原分</th><th scope="col">服务器 v${esc(version)}</th><th scope="col">你的修改</th></tr></thead><tbody>
      ${compared.map(row => {
        const id = row.studentId;
        return `<tr${overlapIds.has(id) ? ' data-overlap' : ''}>${student(row)}<td>${showRow(row)}</td><td>${cell(row)}</td><td>${own.has(id) ? show(own.get(id)) : '无修改'}</td></tr>`;
      }).join('')}</tbody></table></div>
      <div class="conflict-actions">
        <button type="button" class="btn ghost" id="preview-latest" aria-expanded="false" aria-controls="latest-snapshot" aria-describedby="snapshot-time">${esc(previewLabel)}</button>
        <button type="button" class="btn" id="keep-mine" aria-describedby="conflict-help" ${eligible && !read?.locked ? '' : 'disabled'}>${esc(action)}</button>
        <button type="button" class="btn text danger" id="see-latest">放弃修改，加载最新成绩</button>
      </div>
      <div class="conflict-rows" id="latest-snapshot" role="region" aria-label="本页冲突快照 v${esc(currentVersion)}" tabindex="0" hidden></div>
      <div class="snapshot-tools">
        <div class="snapshot-label"><span id="snapshot-time">本页快照 v${esc(currentVersion)} · ${esc(pending.time)}</span>
          <span id="refresh-hint">重读全班会保留输入</span></div>
        <button type="button" id="refresh-scores" class="btn ghost" aria-controls="class-snapshot" aria-describedby="refresh-hint">重新读取全班</button>
      </div>
      <p id="refresh-status" role="status"></p>
      <div id="class-snapshot" hidden></div>
    </section>`;
    const preview = message.querySelector('#preview-latest');
    const snapshot = message.querySelector('#latest-snapshot');
    const active = () => preview.isConnected && !preview.disabled && ws.sheet === sheet && !document.querySelector('dialog[open]');
    preview.onclick = () => {
      if (!active()) return;
      if (!snapshot.firstChild) {
        snapshot.innerHTML = `<table aria-labelledby="snapshot-version">
          <colgroup><col><col></colgroup>
          <thead><tr><td colspan="2" id="snapshot-version">冲突时的服务器快照 v${esc(currentVersion)} · 本页 ${sheet.scores.length} 人 · 只读</td></tr>
          <tr><th scope="col">学生</th><th scope="col">冲突时 v${esc(currentVersion)}</th></tr></thead><tbody>
          ${sheet.scores.map(row => `<tr>${student(row)}<td>${showRow(atConflict.get(row.studentId))}</td></tr>`).join('')}</tbody></table>`;
      }
      snapshot.hidden = !snapshot.hidden;
      preview.setAttribute('aria-expanded', String(!snapshot.hidden));
      preview.textContent = snapshot.hidden ? previewLabel : (read ? '收起冲突快照' : '收起最新值');
      if (!snapshot.hidden) {
        // Keep the disclosure control in view when the table cannot fit below it.
        const panel = message.querySelector('.score-conflict');
        const available = message.closest('.body')?.clientHeight || innerHeight;
        const offset = snapshot.getBoundingClientRect().top - panel.getBoundingClientRect().top;
        (offset + 80 <= available ? panel : preview).scrollIntoView({block:'start'});
      }
    };
    const keep = message.querySelector('#keep-mine');
    const refresh = message.querySelector('#refresh-scores');
    const status = message.querySelector('#refresh-status');
    const help = message.querySelector('#conflict-help');
    function syncChoices() {
      const count = eligible - selected.size;
      keep.disabled = !count || !!read?.locked || refresh.hasAttribute('aria-busy');
      if (!canChoose) return;
      const next = count ? `将${saveScope(selected.size)}。` : '无需暂存。';
      help.textContent = `输入已保留。${overlaps.length} 人有冲突。${restriction}勾选采用服务器分数。${next}`;
      keep.textContent = selected.size ? (count ? `暂存我的 ${count} 项` : '无需暂存') : action;
    }
    // Native focus scrolling only reveals the checkbox. Its sticky column header
    // can still cover the number that distinguishes two identically named students.
    function revealChoice(box) {
      if (document.activeElement !== box || !box.matches(':focus-visible')) return;
      const row = box.closest('tr');
      const region = row.closest('.conflict-rows');
      const header = row.closest('table').tHead;
      const area = region.getBoundingClientRect();
      const bounds = row.getBoundingClientRect();
      const above = bounds.top - header.getBoundingClientRect().bottom;
      const below = bounds.bottom - area.bottom;
      if (above < 0) region.scrollTop += Math.floor(above);
      else if (below > 0) region.scrollTop += Math.ceil(below);
      region.scrollIntoView({block:'nearest', behavior:'instant'});
    }
    for (const box of message.querySelectorAll('[data-use-server]')) {
      box.onfocus = () => requestAnimationFrame(() => revealChoice(box));
      box.onchange = () => {
        const id = box.dataset.useServer;
        if (box.checked) selected.set(id,own.get(id));
        else selected.delete(id);
        syncChoices();
      };
    }
    syncChoices();
    if (read) classPreview(message.querySelector('#class-snapshot'), pending, submitted[0]?.studentId);
    refresh.onclick = async () => {
      if (!active() || refresh.hasAttribute('aria-busy')) return;
      const view = Enterprise.scope(refresh);
      const trigger = document.activeElement;
      refresh.setAttribute('aria-busy','true');
      keep.disabled = true;
      status.textContent = '正在核对全班成绩…';
      try {
        const data = await readClass(view, sheet, pending);
        // Switching back to an input or opening another action takes precedence over a late read.
        if (!view.current() || !active() || document.activeElement !== trigger) {
          status.textContent = '操作已切换，未更新预览。需要时请重新读取全班。';
          return;
        }
        rememberStudents(pending.identities, data.rows.values());
        pending.read = data;
        reviewConflict(message, submitted, true);
      } catch {
        status.textContent = '未能读取同一版本的全班成绩。原快照和输入已保留，请重试。';
      } finally {
        refresh.removeAttribute('aria-busy');
        syncChoices();
      }
    };
    keep.onclick = async () => {
      if (!active() || keep.disabled) return;
      const excluded = new Set([...blocked,...selected.keys()]);
      const count = eligible - selected.size;
      const value = score => score ?? '未录入';
      let question = blocked.size ? restriction + `确认只暂存其他 ${count} 项？保存成功后，不能暂存的 ${blocked.size} 项输入将被放弃。` : '';
      if (selected.size) {
        const retained = overlaps.filter(row => selected.has(row.studentId)).map(({studentId:id,name,sno}) =>
          `${name}（${sno}）保留 ${value(latest.get(id).score)}，放弃我填的 ${value(own.get(id))}。`);
        question += [`采用 v${version} 的 ${selected.size} 项，暂存我的 ${count} 项。`,...retained,''].join('\n');
      }
      if (overlaps.length) {
        const details = overlaps.filter(row => !selected.has(row.studentId)).map(({name,sno,studentId:id}) =>
          `${name}（${sno}）在 v${version} 为 ${value(latest.get(id).score)}，你填的是 ${value(own.get(id))}。`);
        const gap = overlaps.length > 1 ? '\n\n' : '';
        if (details.length) question += [`双方都改了${overlaps.length}人的成绩。`, ...details,
          `确认用你的修改覆盖这 ${details.length} 项？`].join(gap);
        else question += '确认按上述选择暂存其余修改？';
      }
      if (question && different!==eligible) question=saveScope(selected.size)+'。\n'+question;
      if (question) {
        // confirmAction uses textContent and owns cancellation on navigation.
        const answer = confirmAction(question);
        if (overlaps.length > 1) {
          const dialog = document.querySelector('.decision-dialog[open]');
          dialog.classList.add('score-overwrites');
          const region = dialog.querySelector('#decision-message');
          region.tabIndex = 0;
          region.setAttribute('role','region');
          region.setAttribute('aria-label','逐人核对将覆盖的成绩');
          dialog.scrollTop = 0;
        }
        if (!await answer || !active()) return;
      }
      saveDraft(version, excluded);
    };
    message.querySelector('#see-latest').onclick = async () => {
      if (active() && await confirmAction('放弃本页未暂存的修改并重新加载？') && active()) loadSheet();
    };
    const target = message.querySelector(refreshed ? '#class-version' : '#conflict-title');
    target.focus({preventScroll:true});
    (refreshed ? target : message.querySelector('.score-conflict')).scrollIntoView({block:'start'});
    return true;
  }
  return {progress, toolbar, analysis, bind, busy, position, resume, valid, problem, renderErrors, changed, edits, submission, pasteSubmission, saveRequest, verifySave, verifyPaste, uncertain, needsCheck, checkDraft, conflict, reviewConflict, readOnly, examLabel, statusChip};
})();
