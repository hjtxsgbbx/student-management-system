/* Directory account tools. Loaded as a classic script; app.js owns the entry
   points. Each dialog owns its requests, input revision and short-lived secrets. */
const DirectoryTools = (() => {
  const MAX_BYTES = 256 * 1024;
  const MAX_ROWS = 100;
  const REQUEST_TIMEOUT = 30000;

  function inputSize(text) {
    if (text.length > MAX_BYTES || new TextEncoder().encode(text).byteLength > MAX_BYTES) {
      throw new Error('输入不能超过 256 KB。请拆分文件，每批最多 100 名学生。');
    }
  }

  // Detect separators outside quoted fields, including a multiline first record.
  function delimiterOf(text) {
    let quoted = false, commas = 0, tabs = 0, content = false;
    for (let index = 0; index < text.length; index += 1) {
      const char = text[index];
      if (char === '"') {
        if (quoted && text[index + 1] === '"') index += 1;
        else quoted = !quoted;
        content = true;
      } else if (!quoted) {
        if (char === ',') commas += 1;
        if (char === '\t') tabs += 1;
        if (char === '\n' && (content || commas || tabs)) break;
        if (char.trim()) content = true;
      }
    }
    return tabs > 0 ? '\t' : ',';
  }

  // Two-column CSV/TSV state machine: no split(',') and no number coercion.
  function parseStudents(raw) {
    inputSize(raw);
    const text = raw.replace(/^\uFEFF/, '').replace(/\r\n?/g, '\n');
    const delimiter = delimiterOf(text);
    const students = [];
    let fields = [], field = '', quoted = false, closedQuote = false;
    let firstRecord = true, physicalLine = 1;
    function endField() {
      fields.push(field.trim());
      field = '';
      closedQuote = false;
    }
    function endRecord() {
      endField();
      const record = fields;
      fields = [];
      if (record.length === 1 && record[0] === '') return;
      const row = students.length + 1;
      if (record.length !== 2) throw new Error(`第 ${row} 条数据应只有学号、姓名两列；请用逗号或制表符分隔。`);
      if (firstRecord) {
        firstRecord = false;
        if (record[0] === '学号' && record[1] === '姓名') return;
        if (record[0] === '姓名' && record[1] === '学号') {
          throw new Error('表头须依次为「学号,姓名」，只支持这两列。');
        }
      }
      if (students.length >= MAX_ROWS) throw new Error('每批最多 100 名学生，请拆分后分别导入。');
      if (!record[0]) throw new Error(`第 ${row} 条数据：学号不能为空。`);
      if (!record[1]) throw new Error(`第 ${row} 条数据：姓名不能为空。`);
      students.push({sno:record[0], name:record[1]});
    }
    for (let index = 0; index < text.length; index += 1) {
      const char = text[index];
      if (quoted) {
        if (char === '"') {
          if (text[index + 1] === '"') { field += '"'; index += 1; }
          else { quoted = false; closedQuote = true; }
        } else {
          field += char;
          if (char === '\n') physicalLine += 1;
        }
      } else if (char === delimiter) {
        endField();
      } else if (char === '\n') {
        endRecord();
        physicalLine += 1;
      } else if (closedQuote) {
        if (char !== ' ' && !(delimiter === ',' && char === '\t')) {
          throw new Error(`文件第 ${physicalLine} 行：闭合引号后只能是分隔符或换行。`);
        }
      } else if (char === '"') {
        if (field.trim()) throw new Error(`文件第 ${physicalLine} 行：字段中的引号须以双引号包裹，并写作两个连续引号。`);
        field = '';
        quoted = true;
      } else {
        field += char;
      }
    }
    if (quoted) throw new Error(`文件第 ${physicalLine} 行：引号尚未闭合，请检查带引号的姓名。`);
    if (field || fields.length || closedQuote) endRecord();
    if (!students.length) throw new Error('请先上传 CSV 或粘贴学号、姓名；表头之外至少需要一名学生。');
    return students;
  }

  function csvCell(value) {
    let text = String(value ?? '');
    // Quoting alone does not stop spreadsheet formula execution. The leading
    // apostrophe is an export escape, not part of the displayed credential.
    if (/^[\s\u0000-\u001f]*[=+@-]/u.test(text) || /^[\u0000-\u001f]/u.test(text)) text = "'" + text;
    return '"' + text.replace(/"/g, '""') + '"';
  }
  function downloadCsv(filename, rows) {
    const csv = '\uFEFF' + rows.map(row => row.map(csvCell).join(',')).join('\r\n') + '\r\n';
    const url = URL.createObjectURL(new Blob([csv], {type:'text/csv;charset=utf-8'}));
    const link = document.createElement('a');
    link.href = url;
    link.download = filename;
    link.hidden = true;
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function sheet(kind, markup, returnTarget = null) {
    const mask = document.createElement('dialog');
    mask.className = `modal-mask directory-tools-dialog directory-${kind}-dialog`;
    mask.innerHTML = `<div class="modal directory-tools-panel">${markup}</div>`;
    // A list response may redraw #app on this same route while a write is in
    // progress. Keep one-time results mounted until the dialog or route closes.
    mountModal(mask, document.body, returnTarget);
    const view = Enterprise.scope(mask);
    const host = mask.parentElement;
    const owner = Enterprise.scope();
    const disposers = new Set();
    let disposed = false;
    const current = () => !disposed && mask.open && view.current() && owner.current();
    function dispose() {
      if (disposed) return;
      disposed = true;
      observer.disconnect();
      window.removeEventListener('storage', checkOwner);
      document.removeEventListener('folio:route-start', abandon);
      disposers.forEach(callback => callback());
      disposers.clear();
      mask.replaceChildren();
      mask.remove();
    }
    function abandon() {
      if (disposed || current()) return;
      if (mask.open) mask.close();
      dispose();
    }
    // A vetoed Back can change the hash for one frame. Only the router can
    // confirm a departure. Still discard credentials on logout or unmount.
    function checkOwner() {
      if (owner.token !== Store.token || !mask.isConnected) abandon();
    }
    const observer = new MutationObserver(checkOwner);
    observer.observe(host, {childList:true});
    window.addEventListener('storage', checkOwner);
    document.addEventListener('folio:route-start', abandon);
    mask.addEventListener('close', dispose, {once:true});
    return {
      mask, view, current, abandon,
      onDispose(callback) { disposers.add(callback); return () => disposers.delete(callback); },
      close(callback = null) {
        if (!current()) { abandon(); return; }
        mask.close();
        // The native close event runs later. Retire the old list before it can accept new input.
        dispose();
        if (callback && owner.current()) callback();
      }
    };
  }

  function request(dialog, method, path, body, ownsResult = () => true) {
    // The shared API owns the only timeout and AbortController. Also bind its
    // response/session checks to this modal and the current input revision.
    const view = {...dialog.view, current:() => dialog.current() && ownsResult()};
    return Enterprise.request(view, method, path, body, false, REQUEST_TIMEOUT);
  }

  function message(element, text = '', state = 'info') {
    element.dataset.state = state;
    element.setAttribute('role', state === 'error' ? 'alert' : 'status');
    element.replaceChildren();
    if (!text) return;
    const icon = state === 'loading' ? '<span class="dt-spinner" aria-hidden="true"></span>' :
      glyph(state === 'error' ? 'triangle-alert' : state === 'success' ? 'check' : 'info');
    element.innerHTML = `${icon}<span>${esc(text)}</span>`;
  }
  function issueTable(issues) {
    if (!issues.length) return '';
    return `<div class="dt-table-wrap" tabindex="0" role="region" aria-label="导入问题列表">
      <table class="dt-table"><caption>需修改的问题（数据行不含表头）</caption>
      <thead><tr><th scope="col">数据行</th><th scope="col">字段</th><th scope="col">问题</th></tr></thead>
      <tbody>${issues.map(issue => `<tr><td class="mono">${esc(issue.row ?? '整批')}</td><td>${esc(({sno:'学号', name:'姓名', classId:'班级'})[issue.field] || issue.field || '整批')}</td><td>${esc(issue.message || '请核对该行数据。')}</td></tr>`).join('')}</tbody></table></div>`;
  }
  function previewHtml(target, result) {
    return `<div class="dt-result-head"><h4>导入预览</h4><span>${esc(target.name)} · ${esc(result.total)} 名学生</span></div>
      ${issueTable(result.issues)}
      <div class="dt-table-wrap" tabindex="0" role="region" aria-label="预览学生名单">
      <table class="dt-table"><caption>待创建名单（仅预览，尚未创建账号）</caption>
      <thead><tr><th scope="col">数据行</th><th scope="col">学号</th><th scope="col">姓名</th></tr></thead>
      <tbody>${result.students.map((student, index) => `<tr><td class="mono">${esc(student.row ?? index + 1)}</td><td class="mono">${esc(student.sno)}</td><td>${esc(student.name)}</td></tr>`).join('')}</tbody></table></div>`;
  }
  function writeFailure(error, action) {
    const detail = error?.message || '连接中断或服务暂不可用。';
    if (error?.status === 409) return `${action}发生冲突：${detail} 请先核对目录中的现有账号与班级，再重新预览；系统不会自动重试写入。`;
    if (error?.name === 'TimeoutError' || error?.name === 'AbortError' || error?.name === 'TypeError' ||
        ['REQUEST_TIMEOUT', 'NETWORK_ERROR'].includes(error?.error) || error?.body?.uncertain || [408, 502, 504].includes(error?.status)) {
      return `未能确认${action}结果：请求超时或连接中断，服务端可能已完成操作。请先核对学生目录，勿直接重复提交；系统不会自动重试写入。`;
    }
    return `${action}失败：${detail} 输入已保留，请先核对目录，再重新预览；系统不会自动重试写入。`;
  }

  function openImport(current) {
    const target = {classId:String(current?.classId ?? ''), name:String(current?.name ?? '当前班级')};
    const dialog = sheet('import', `
      <div class="dt-heading"><span class="dialog-icon">${glyph('users-round')}</span><div><span class="dt-eyebrow" lang="en">STUDENT ROSTER</span><h3>批量导入学生</h3></div></div>
      <p class="sub" id="directory-import-description">导入至 <strong>${esc(target.name)}</strong>。先预览核对整批名单，再确认创建账号。</p>
      <ol class="dt-steps" aria-label="导入进度"><li data-step="input" aria-current="step">1 · 准备名单</li><li data-step="preview">2 · 预览核对</li><li data-step="done">3 · 保管凭据</li></ol>
      <div class="dt-upload field"><div class="dt-upload-head"><label for="directory-import-file">上传 CSV 文件</label><button type="button" class="btn ghost" id="directory-import-template">${glyph('download')}下载 CSV 模板</button></div>
        <input type="file" class="input" id="directory-import-file" accept=".csv,text/csv" aria-describedby="directory-import-format directory-import-message"></div>
      <div class="field"><label for="directory-import-text">或粘贴学号、姓名</label>
        <textarea class="input dt-source" id="directory-import-text" rows="5" spellcheck="false" autocomplete="off" autocapitalize="off" placeholder="学号,姓名&#10;00001,张同学&#10;00002,李同学" aria-describedby="directory-import-format directory-import-message"></textarea>
        <p class="dt-hint" id="directory-import-format">只支持「学号,姓名」两列，表头可省略；可从表格粘贴两列 TSV。每批最多 100 行、256 KB。文件请使用 UTF-8 编码；学号按文本读取，保留前导 0。</p></div>
      <div class="dt-message" id="directory-import-message" role="status" aria-live="polite" aria-atomic="true"></div>
      <section class="dt-results" id="directory-import-results" aria-label="导入预览与结果" data-state="empty"></section>
      <div class="actions dt-actions"><button type="button" class="btn ghost" id="directory-import-cancel">取消</button><button type="button" class="btn ghost" id="directory-import-preview">预览名单</button><button type="button" class="btn" id="directory-import-confirm" disabled>确认创建账号</button></div>`);
    const {mask} = dialog;
    const text = mask.querySelector('#directory-import-text');
    const file = mask.querySelector('#directory-import-file');
    const status = mask.querySelector('#directory-import-message');
    const results = mask.querySelector('#directory-import-results');
    const previewButton = mask.querySelector('#directory-import-preview');
    const confirmButton = mask.querySelector('#directory-import-confirm');
    const cancelButton = mask.querySelector('#directory-import-cancel');
    const templateButton = mask.querySelector('#directory-import-template');
    let revision = 0, ticket = 0, phase = 'input', prepared = null, accounts = [], blocked = '';
    let done = false;

    function controls() {
      const writing = phase === 'creating', locked = writing || done;
      mask.toggleAttribute('data-account-write', locked);
      text.disabled = locked;
      file.disabled = locked;
      templateButton.disabled = writing;
      previewButton.disabled = locked || phase === 'reading' || phase === 'previewing' || Boolean(blocked) || !target.classId;
      confirmButton.disabled = locked || !prepared || prepared.revision !== revision || phase !== 'preview';
      cancelButton.disabled = writing;
      cancelButton.textContent = done ? '完成并关闭' : '取消';
      confirmButton.textContent = writing ? '正在创建…' : done ? (results.dataset.state === 'created' ? '已创建账号' : '已提交创建') : prepared ? `确认创建 ${prepared.students.length} 个账号` : '确认创建账号';
      previewButton.textContent = phase === 'previewing' ? '正在核对…' : '预览名单';
      mask.setAttribute('aria-busy', String(writing || phase === 'reading' || phase === 'previewing'));
      for (const step of mask.querySelectorAll('[data-step]')) {
        const active = done ? 'done' : phase === 'preview' || writing ? 'preview' : 'input';
        if (step.dataset.step === active) step.setAttribute('aria-current', 'step');
        else step.removeAttribute('aria-current');
      }
    }
    function invalidate(reason = '') {
      revision += 1;
      ticket += 1;
      prepared = null;
      blocked = reason;
      phase = 'input';
      results.replaceChildren();
      results.dataset.state = 'empty';
      text.removeAttribute('aria-invalid');
      message(status, reason, reason ? 'error' : 'info');
      controls();
    }
    function onInput() {
      if (!dialog.current() || phase === 'creating' || done) return;
      invalidate();
      file.value = '';
      try { inputSize(text.value); }
      catch (error) { blocked = error.message; text.setAttribute('aria-invalid', 'true'); message(status, blocked, 'error'); controls(); }
    }
    text.addEventListener('input', onInput);
    text.addEventListener('paste', event => {
      if (text.disabled || !event.clipboardData) return;
      const incoming = event.clipboardData.getData('text/plain');
      try {
        inputSize(incoming);
        inputSize(text.value.slice(0, text.selectionStart) + incoming + text.value.slice(text.selectionEnd));
      } catch (error) {
        event.preventDefault();
        invalidate(error.message);
        text.setAttribute('aria-invalid', 'true');
      }
    });
    file.addEventListener('change', async () => {
      if (!dialog.current() || phase === 'creating' || done) return;
      invalidate();
      const selected = file.files?.[0];
      if (!selected) return;
      const ownRevision = revision, ownTicket = ++ticket;
      if (!/\.csv$/i.test(selected.name)) {
        blocked = '只支持 .csv 文件；也可以直接粘贴两列 TSV 或 CSV。';
        message(status, blocked, 'error'); controls(); return;
      }
      if (selected.size > MAX_BYTES) {
        blocked = '文件不能超过 256 KB，请拆分后再上传。';
        message(status, blocked, 'error'); controls(); return;
      }
      phase = 'reading';
      message(status, '正在读取 UTF-8 CSV 文件…', 'loading');
      controls();
      try {
        const bytes = await selected.arrayBuffer();
        if (!dialog.current() || revision !== ownRevision || ticket !== ownTicket) return;
        const decoded = new TextDecoder('utf-8', {fatal:true}).decode(bytes);
        inputSize(decoded);
        text.value = decoded;
        phase = 'input';
        message(status, '文件已读取，请预览名单。');
      } catch (error) {
        if (!dialog.current() || revision !== ownRevision || ticket !== ownTicket) return;
        phase = 'input';
        blocked = error.name === 'TypeError' ? '文件不是有效的 UTF-8 文本。请以 UTF-8 CSV 另存后上传，或直接粘贴两列数据。' : error.message || '文件读取失败，请重新选择文件或粘贴数据。';
        message(status, blocked, 'error');
      }
      if (dialog.current() && revision === ownRevision && ticket === ownTicket) controls();
    });
    templateButton.addEventListener('click', () => {
      if (dialog.current() && phase !== 'creating') downloadCsv('学生导入模板.csv', [['学号', '姓名']]);
    });

    previewButton.addEventListener('click', async () => {
      if (!dialog.current() || previewButton.disabled) return;
      let students;
      try { students = parseStudents(text.value); }
      catch (error) {
        invalidate(error.message);
        text.setAttribute('aria-invalid', 'true');
        return;
      }
      const ownRevision = revision, ownTicket = ++ticket;
      phase = 'previewing';
      prepared = null;
      results.replaceChildren();
      results.dataset.state = 'loading';
      message(status, '正在核对整批名单、学号与班级；此次预览不会创建账号。', 'loading');
      controls();
      try {
        const result = await request(dialog, 'POST', '/api/student-accounts/import', {classId:target.classId, students, dryRun:true},
          () => revision === ownRevision && ticket === ownTicket);
        if (!dialog.current() || revision !== ownRevision || ticket !== ownTicket) return;
        if (!result || result.dryRun !== true || typeof result.valid !== 'boolean' || result.total !== students.length ||
            !Array.isArray(result.students) || !Array.isArray(result.issues) || result.students.length > MAX_ROWS ||
            result.students.some(student => !student || typeof student.sno !== 'string' || typeof student.name !== 'string') ||
            result.issues.some(issue => !issue || typeof issue.message !== 'string')) {
          throw new Error('服务返回的预览不完整，无法确认名单；请重新预览。');
        }
        const valid = result.valid && result.issues.length === 0 && result.students.length === students.length;
        phase = valid ? 'preview' : 'input';
        if (valid) prepared = {revision:ownRevision, students};
        results.innerHTML = previewHtml(target, result);
        results.dataset.state = valid ? 'ready' : 'invalid';
        message(status, valid ? `预览通过：${students.length} 名学生。请核对班级和名单后，点击确认创建账号。` :
          '整批预览未通过，尚未创建任何账号。请修改下方问题后重新预览。', valid ? 'success' : 'error');
      } catch (error) {
        if (!dialog.current()) { dialog.abandon(); return; }
        if (revision !== ownRevision || ticket !== ownTicket) return;
        phase = 'input';
        results.dataset.state = 'empty';
        message(status, `预览失败：${error.message || '连接暂不可用。'} 输入已保留，可以重新预览。`, 'error');
      }
      if (dialog.current() && revision === ownRevision && ticket === ownTicket) controls();
    });

    function credentialsHtml() {
      return `<div class="dt-result-head"><h4>账号已创建</h4><span>${esc(target.name)} · ${esc(accounts.length)} 名学生</span></div>
        <p class="dt-secrets-note">${glyph('lock-keyhole')}登录名与初始口令仅在本次结果中显示。请立即下载并妥善保管，关闭后无法在这里再次查看；不要重复导入。</p>
        <button type="button" class="btn ghost dt-download" id="directory-import-download">${glyph('download')}下载账号凭据 CSV</button>
        <div class="dt-table-wrap" tabindex="0" role="region" aria-label="本次创建的账号凭据"><table class="dt-table dt-credentials"><caption>一次性账号凭据（仅本次可见）</caption><thead><tr>
        <th scope="col">学号</th><th scope="col">姓名</th><th scope="col">班级</th><th scope="col">登录名</th><th scope="col">初始口令</th></tr></thead>
        <tbody>${accounts.map(account => `<tr><td class="mono">${esc(account.sno)}</td><td>${esc(account.name)}</td><td>${esc(account.className)}</td><td class="mono">${esc(account.loginName)}</td><td class="mono dt-secret">${esc(account.initialPassword)}</td></tr>`).join('')}</tbody></table></div>
        <p class="dt-hint">下载文件同样包含初始口令，请仅交付给对应学生。表格软件中的前置单引号用于防止公式执行，不属于凭据本身。</p>`;
    }
    function incompleteCredentials() {
      results.replaceChildren();
      results.dataset.state = 'incomplete';
      message(status, '服务已接受创建，但返回的账号凭据不完整。请先核对学生目录并联系管理员，勿重复创建。关闭后将刷新目录。', 'error');
    }
    confirmButton.addEventListener('click', async () => {
      if (!dialog.current() || confirmButton.disabled || !prepared || prepared.revision !== revision || done) return;
      const students = prepared.students;
      const ownTicket = ++ticket;
      phase = 'creating';
      message(status, '正在创建账号，请等待结果。请求发出后，离开页面不会撤销已经提交的操作。', 'loading');
      controls();
      try {
        const result = await request(dialog, 'POST', '/api/student-accounts/import', {classId:target.classId, students, dryRun:false});
        if (!dialog.current() || ticket !== ownTicket) { dialog.abandon(); return; }
        done = true;
        phase = 'done';
        prepared = null;
        // Any successful HTTP response means the write may have committed. Even
        // malformed success payloads must never enable the create button again.
        if (!result || result.total !== students.length || !Array.isArray(result.accounts) || result.accounts.length !== students.length ||
            result.accounts.some(account => !account || ['studentId', 'sno', 'name', 'classId', 'className', 'loginName', 'initialPassword'].some(key => typeof account[key] !== 'string'))) {
          incompleteCredentials();
        } else {
          accounts = result.accounts.map(account => ({sno:account.sno, name:account.name, className:account.className, loginName:account.loginName, initialPassword:account.initialPassword}));
          results.innerHTML = credentialsHtml();
          results.dataset.state = 'created';
          message(status, `已创建 ${result.total} 个账号。请保管本次凭据；关闭后将刷新目录。`, 'success');
          mask.querySelector('#directory-import-download').addEventListener('click', () => {
            if (!dialog.current() || !done || !accounts.length) return;
            downloadCsv('学生账号凭据.csv', [['学号', '姓名', '班级', '登录名', '初始口令'],
              ...accounts.map(account => [account.sno, account.name, account.className, account.loginName, account.initialPassword])]);
          });
        }
      } catch (error) {
        if (!dialog.current()) { dialog.abandon(); return; }
        if (ticket !== ownTicket) return;
        prepared = null;
        if (error.body?.accepted === true) {
          done = true;
          phase = 'done';
          incompleteCredentials();
        } else {
          phase = 'input';
          results.replaceChildren();
          results.dataset.state = 'empty';
          const issues = error.body?.issues;
          if (Array.isArray(issues) && issues.every(issue => issue && typeof issue.message === 'string')) results.innerHTML = issueTable(issues);
          message(status, writeFailure(error, '创建'), 'error');
        }
      }
      if (dialog.current() && ticket === ownTicket) controls();
    });
    function close() {
      if (phase !== 'creating') dialog.close(done ? () => renderDirectory() : null);
    }
    cancelButton.addEventListener('click', close);
    mask.addEventListener('click', event => { if (event.target === mask) close(); });
    dialog.onDispose(() => {
      revision += 1;
      ticket += 1;
      prepared = null;
      accounts = [];
      text.value = '';
      file.value = '';
      results.replaceChildren();
    });
    if (!target.classId) {
      blocked = '没有可导入的班级，请关闭弹窗并在目录中选择班级。';
      message(status, blocked, 'error');
    }
    controls();
  }

  function openTransfer(student, current, returnTarget) {
    const person = {studentId:String(student?.studentId ?? ''), sno:String(student?.sno ?? ''), name:String(student?.name ?? '')};
    const source = {classId:String(current?.classId ?? ''), name:String(current?.name ?? '当前班级')};
    const seen = new Set();
    const classes = (Array.isArray(dir.classes) ? dir.classes : []).filter(item => {
      const id = String(item?.classId ?? '');
      if (!id || id === source.classId || seen.has(id)) return false;
      seen.add(id);
      return true;
    }).map(item => ({classId:String(item.classId), name:String(item.name ?? item.classId)}));
    const dialog = sheet('transfer', `
      <div class="dt-heading"><span class="dialog-icon">${glyph('users-round')}</span><div><span class="dt-eyebrow" lang="en">CLASS TRANSFER</span><h3>转班</h3></div></div>
      <p class="sub">为 <strong>${esc(person.name)}</strong>（<span class="mono">${esc(person.sno)}</span>）变更当前所属班级。</p>
      <dl class="dt-facts"><div><dt>当前班级</dt><dd>${esc(source.name)}</dd></div><div><dt>学生学号</dt><dd class="mono">${esc(person.sno)}</dd></div></dl>
      <p class="dt-history" id="directory-transfer-history">${glyph('info')}<span>仅变更当前所属班级，不会改变历史课程加入班级，也不会改变已公布成绩。</span></p>
      <div class="field"><label for="directory-transfer-class">目标班级</label><select class="input" id="directory-transfer-class" aria-describedby="directory-transfer-history directory-transfer-message">
      <option value="">${classes.length ? '请选择其他班级' : '暂无其他班级可选'}</option>${classes.map(item => `<option value="${esc(item.classId)}">${esc(item.name)}</option>`).join('')}</select></div>
      <div class="dt-message" id="directory-transfer-message" role="status" aria-live="polite" aria-atomic="true"></div>
      <div class="actions dt-actions"><button type="button" class="btn ghost" id="directory-transfer-cancel">取消</button><button type="button" class="btn ghost" id="directory-transfer-refresh" hidden>关闭并刷新目录</button><button type="button" class="btn" id="directory-transfer-confirm" disabled>确认转班</button></div>`, returnTarget);
    const {mask} = dialog;
    const select = mask.querySelector('#directory-transfer-class');
    const status = mask.querySelector('#directory-transfer-message');
    const confirmButton = mask.querySelector('#directory-transfer-confirm');
    const cancelButton = mask.querySelector('#directory-transfer-cancel');
    const refreshButton = mask.querySelector('#directory-transfer-refresh');
    let busy = false, conflict = false, finished = false, ticket = 0;
    function controls() {
      const selected = classes.find(item => item.classId === select.value);
      select.disabled = busy || !classes.length || finished;
      cancelButton.disabled = busy;
      refreshButton.disabled = busy;
      refreshButton.hidden = !conflict;
      confirmButton.disabled = busy || finished || conflict || !selected || selected.classId === source.classId || !source.classId || !person.studentId;
      confirmButton.textContent = busy ? '正在转班…' : '确认转班';
      mask.setAttribute('aria-busy', String(busy));
      mask.toggleAttribute('data-writing', busy);
    }
    select.addEventListener('change', () => {
      if (!dialog.current() || busy) return;
      if (!conflict) message(status);
      controls();
    });
    confirmButton.addEventListener('click', async () => {
      if (!dialog.current() || confirmButton.disabled) return;
      const target = classes.find(item => item.classId === select.value);
      if (!target || target.classId === source.classId) return;
      const ownTicket = ++ticket;
      busy = true;
      message(status, '正在变更当前班级，请等待结果。', 'loading');
      controls();
      try {
        await request(dialog, 'PATCH', `/api/students/${encodeURIComponent(person.studentId)}/class`, {classId:target.classId, expectedClassId:source.classId});
        if (!dialog.current() || ownTicket !== ticket) { dialog.abandon(); return; }
        finished = true;
        toast(`${person.name} 已转入 ${target.name}`);
        dialog.close(() => renderDirectory());
      } catch (error) {
        if (!dialog.current()) { dialog.abandon(); return; }
        if (ownTicket !== ticket) return;
        conflict = error.status === 409;
        message(status, conflict ? '学生当前班级或目标班级已发生变化。请刷新目录后重新核对，避免覆盖他人的修改。已保留所选班级。' :
          writeFailure(error, '转班').replace('再重新预览', '再确认目标班级'), 'error');
      } finally {
        if (dialog.current() && ownTicket === ticket) { busy = false; controls(); }
      }
    });
    cancelButton.addEventListener('click', () => { if (!busy) dialog.close(); });
    refreshButton.addEventListener('click', () => { if (!busy && conflict) dialog.close(() => renderDirectory()); });
    mask.addEventListener('click', event => { if (event.target === mask && !busy) dialog.close(); });
    dialog.onDispose(() => { ticket += 1; });
    if (!classes.length) message(status, '暂无其他班级可选。请先在目录中创建其他班级。');
    if (!source.classId || !person.studentId) message(status, '学生或当前班级信息不完整，请关闭并刷新目录后重试。', 'error');
    controls();
  }

  return Object.freeze({openImport, openTransfer});
})();
