/* Shared interaction feedback and role-aware navigation. No persisted student data. */
const Interactions = (() => {
  let requestCount = 0;
  let offline = !navigator.onLine;
  let activePanel = null;
  let pendingShortcut = null;

  function updateStatus() {
    const banner = document.getElementById('connection-banner');
    if (banner) { banner.hidden = !offline; banner.textContent = offline ? '当前离线 · 输入仍保留在此页面，恢复网络后可重试。' : ''; }
    const progress = document.querySelector('.request-progress');
    if (progress) {
      progress.hidden = requestCount === 0;
      progress.setAttribute('aria-label', '正在与服务器同步');
    }
  }
  document.addEventListener('folio:requests', event => { requestCount = event.detail.pending; updateStatus(); });
  window.addEventListener('offline', () => { offline = true; updateStatus(); });
  window.addEventListener('online', () => { offline = false; updateStatus(); });

  function controls() {
    return `<button type="button" class="quick-jump" aria-label="快捷跳转" title="快捷跳转（Ctrl / ⌘ + K）">${glyph('search')}<span>快捷跳转</span><kbd>⌘ K</kbd></button>${daylight()}${DisplayPreferences.control()}`;
  }
  function feedback() {
    return '<div class="request-progress" role="progressbar" aria-label="正在与服务器同步" hidden></div><div id="connection-banner" class="connection-banner" role="status" hidden></div>';
  }
  function bind() {
    document.querySelector('.quick-jump')?.addEventListener('click', open);
    updateStatus();
    // A keypress can land after location.hash changes but before the next shell mounts.
    if (pendingShortcut) {
      const {route, user} = pendingShortcut;
      pendingShortcut = null;
      if (route === location.hash && user === Store.me) open();
    }
  }

  function pages() {
    if (Store.me.role === 'ADMIN') return [
      {label:'班级目录',hint:'学生建档、批量导入与转班',to:'#/campus/roster',icon:'users-round'},
      {label:'账号与安全',hint:'口令、设备与会话',to:'#/account/security',icon:'lock-keyhole'}];
    return Store.me.role === 'TEACHER' ? [
      {label:'教学概览', hint:'录入进度与班级待办', to:'#/teacher/dashboard', icon:'layout-dashboard'},
      {label:'我的课程', hint:'筛选课程、成绩录入', to:'#/teacher/courses', icon:'book-open'},
      {label:'班级目录', hint:'学生建档、批量导入与转班', to:'#/teacher/classes', icon:'users-round'},
      {label:'教学历史', hint:'成绩与评语修改记录', to:'#/teacher/audit', icon:'clipboard-list'},
      {label:'账号与安全', hint:'口令、设备与会话', to:'#/account/security', icon:'lock-keyhole'}
    ] : [
      {label:'课程与成绩', hint:'本人课程与公布状态', to:'#/student/grades', icon:'book-open'},
      {label:'成绩单', hint:'查看与打印已公布成绩', to:'#/student/report', icon:'file-text'},
      {label:'账号与安全', hint:'口令、设备与会话', to:'#/account/security', icon:'lock-keyhole'}
    ];
  }

  document.addEventListener('folio:route-start', () => {
    if (pendingShortcut?.route !== location.hash) pendingShortcut = null;
    const panel = activePanel; activePanel = null;
    if (panel?.open) panel.close();
  });

  function open() {
    if (!Store.token || !Store.me || document.querySelector('dialog[open]')) return;
    const mask = document.createElement('dialog');
    mask.className = 'modal-mask command-panel';
    mask.innerHTML = `<div class="modal"><header class="command-heading"><h3>快捷跳转</h3><button type="button" class="icon-button" id="command-cancel" aria-label="关闭快捷跳转">${glyph('x')}</button></header>
      <label class="command-search">${glyph('search')}<input id="command-query" autocomplete="off" placeholder="搜索页面或课程…" aria-label="搜索页面或课程" role="combobox" aria-autocomplete="list" aria-expanded="true" aria-controls="command-results"></label>
      <div id="command-results" class="command-results" role="listbox" aria-label="可跳转页面"></div>
      <p id="command-load" class="command-load" role="status">正在读取课程…</p>
      <footer class="command-help"><span><kbd>↑</kbd><kbd>↓</kbd> 选择 <kbd>Enter</kbd> 打开</span><span><kbd>Esc</kbd> 关闭</span></footer></div>`;
    // The page may finish loading and replace #app while the panel is open.
    mountModal(mask, document.body);
    activePanel = mask;
    const view = Enterprise.scope(mask), input = mask.querySelector('input'), results = mask.querySelector('#command-results');
    let all = [...pages(), ...CampusUI.commands(Store.me.role)], filtered = [], selected = 0;
    function select(index) {
      if (!filtered.length) { input.removeAttribute('aria-activedescendant'); return; }
      selected = (index + filtered.length) % filtered.length;
      results.querySelectorAll('[role="option"]').forEach((row,i) => row.setAttribute('aria-selected', String(i === selected)));
      const row = results.children[selected];
      input.setAttribute('aria-activedescendant', row.id);
      row.scrollIntoView({block:'nearest'});
    }
    function choose(index) {
      const item = filtered[index];
      if (!item || !view.current()) return;
      mask.close(); go(item.to);
    }
    function paint(preserveSelection = false) {
      const chosen = preserveSelection ? filtered[selected]?.to : null;
      const query = input.value.trim().toLocaleLowerCase();
      filtered = all.filter(item => `${item.label} ${item.hint}`.toLocaleLowerCase().includes(query)).slice(0,30);
      results.innerHTML = filtered.length ? filtered.map((item,i) => `<div id="command-option-${i}" class="command-option" role="option" aria-selected="${i === 0}" data-index="${i}">${glyph(item.icon)}<div><strong>${esc(item.label)}</strong><span>${esc(item.hint)}</span></div></div>`).join('') : '<p class="command-empty">没有匹配的页面或课程，试试课程代码。</p>';
      select(chosen ? Math.max(0, filtered.findIndex(item => item.to === chosen)) : 0);
    }
    mask.querySelector('#command-cancel').onclick = () => mask.close();
    mask.addEventListener('close', () => {
      if (activePanel === mask) activePanel = null;
      if (view.token === Store.token && location.hash === view.route && document.activeElement === document.body) document.querySelector('.quick-jump')?.focus({preventScroll:true});
    }, {once:true});
    results.onclick = event => { const row = event.target.closest('[data-index]'); if (row) choose(Number(row.dataset.index)); };
    input.oninput = () => paint();
    input.onkeydown = event => {
      if (event.isComposing) return;
      if (['ArrowDown','ArrowUp','Enter'].includes(event.key)) {
        event.preventDefault();
        if (event.key === 'Enter') choose(selected);
        else select(selected + (event.key === 'ArrowDown' ? 1 : -1));
      }
    };
    paint(); input.focus();
    if (Store.me.role === 'ADMIN') {
      mask.querySelector('#command-load').textContent = '教务中心 · 选择功能直接前往';
      return;
    }
    const teacher = Store.me.role === 'TEACHER';
    Enterprise.request(view, 'GET', teacher ? '/api/teacher/courses' : '/api/student/courses').then(data => {
      if (!view.current()) return;
      all = [...all, ...(data.items || []).map(course => ({label:course.name || course.courseName, hint:`${course.code || course.courseCode || ''} · 课程`, to:teacher ? `#/teacher/courses/${encodeURIComponent(course.courseId)}?view=overview` : `#/student/courses/${encodeURIComponent(course.courseId)}`, icon:'book-open'}))];
      mask.querySelector('#command-load').textContent = '页面与课程 · 仅当前账号可访问的内容';
      paint(true);
    }).catch(error => {
      if (view.current()) mask.querySelector('#command-load').textContent = '课程暂时无法读取，仍可跳转到上方页面。' + error.message;
    });
  }
  window.addEventListener('keydown', event => {
    if (!(event.ctrlKey || event.metaKey) || event.altKey || event.key.toLowerCase() !== 'k') return;
    if (!Store.token || !Store.me) return;
    event.preventDefault();
    const shell = app.querySelector('.shell');
    if (shell && shell.dataset.route !== location.hash) {
      pendingShortcut = {route:location.hash, user:Store.me};
      return;
    }
    if (activePanel?.open) activePanel.close(); else open();
  });
  return {controls, feedback, bind};
})();
