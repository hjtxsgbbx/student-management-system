/* Shared interaction feedback and role-aware navigation. No persisted student data. */
const Interactions = (() => {
  let requestCount = 0;
  let offline = !navigator.onLine;
  let activePanel = null;
  let pendingShortcut = null;
  const mac = /Mac|iPhone|iPad/.test(navigator.platform);
  const modifierKey = key => mac ? '⌘' + key : 'Ctrl+' + key;
  // The soft keyboard may resize only the visual viewport, leaving the inner
  // scroller and its last input below the keyboard. Avoid moving a visible row.
  const viewport = window.visualViewport;
  let resizeFrame;
  function revealField() {
    const field = document.activeElement;
    const scroller = field?.closest('.shell .body');
    if (!scroller || !field.matches('textarea,input:not([type=checkbox],[type=radio])') ||
        (viewport && viewport.scale !== 1) || !matchMedia('(max-width:960px), (pointer:coarse)').matches) return;
    const bounds = scroller.getBoundingClientRect();
    const top = Math.max(bounds.top, viewport?.offsetTop || 0);
    const bottom = Math.min(bounds.bottom, viewport ? viewport.offsetTop + viewport.height : innerHeight);
    if (bottom <= top) return;
    const inset = Math.max(0, bounds.bottom - bottom);
    if (inset) scroller.style.setProperty('--keyboard-inset', inset + 'px');
    else scroller.style.removeProperty('--keyboard-inset');
    const draft = field.closest('.rs-draft tbody tr');
    if (draft && getComputedStyle(draft).display==='grid') {
      // A small visual viewport can fit the student and current component even
      // when it cannot fit the whole card. Account for the sticky identity line.
      const card = draft.getBoundingClientRect();
      const header = draft.cells[0].getBoundingClientRect();
      const cell = field.closest('td').getBoundingClientRect();
      const room = bottom-top;
      if (card.height+8 <= room) {
        if (card.top<top || card.bottom>bottom) scroller.scrollTop += card.top-top-4;
      } else if (header.height+cell.height+8 <= room) {
        if (cell.top<top+header.height || cell.bottom>bottom || header.top<top) {
          scroller.scrollTop += cell.top-top-header.height-4;
        }
      } else {
        const r = field.getBoundingClientRect();
        scroller.scrollTop += r.bottom-bottom+4;
      }
      return;
    }
    const row = field.closest('tr[data-row]')?.getBoundingClientRect();
    const box = row && row.height + 16 <= bottom-top ? row : field.getBoundingClientRect();
    let results;
    if (field.id === 'student-course-search') {
      results = scroller.querySelector('#student-search-empty:not([hidden]),#student-status-empty');
      if (!results && bottom-top <= 400) {
        results = scroller.querySelector('.student-courses tr[data-order]:not([hidden])');
      }
    }
    if (results && (box.top < top+8 || results.getBoundingClientRect().bottom > bottom-8)) {
      // Keep the first match or recovery action below the query in a short viewport.
      scroller.scrollTop += box.top - top - 8;
    } else if (box.top < top+8 || box.bottom > bottom-8) {
      scroller.scrollTop += (box.top + box.bottom - top - bottom) / 2;
    }
  }
  function queueReveal() {
    cancelAnimationFrame(resizeFrame);
    resizeFrame = requestAnimationFrame(revealField);
  }
  window.addEventListener('resize', queueReveal);
  viewport?.addEventListener('resize', queueReveal);
  document.addEventListener('focusin', queueReveal);
  document.addEventListener('focusout', event => {
    const source = event.target;
    source.closest('.shell .body')?.style.removeProperty('--keyboard-inset');
    // A wider layout replaces the focused disclosure with its visible fields.
    const next = source.id === 'study-toggle' ? '#student-status'
      : source.id === 'sheet-filters' ? '#score-search' : null;
    if (!next || event.relatedTarget || !source.isConnected || source.offsetWidth) return;
    requestAnimationFrame(() => {
      if (!source.isConnected || source.offsetWidth || document.activeElement !== document.body) return;
      const field = source.closest('.body')?.querySelector(next);
      if (!field?.offsetWidth) return;
      field.focus({preventScroll:true});
      field.scrollIntoView({block:'center',inline:'nearest'});
    });
  });

  const shortcuts = [
    ['#focus-entry','逐个录分','notebook-pen','Alt + E'],
    ['#next-unfilled','定位漏分','list-end','Alt + N','下一项空分'],
    ['#paste-scores','粘贴录分','clipboard-list'],
    ['#open-volume','翻阅成绩','book-open'],
    ['#resume-sheet',null,'notebook-pen'],
    ['#board-refresh','刷新教学数据','refresh-cw'],
    ['#new-course','新建课程','plus'],
    ['#add-student','添加学生','user-round'],
    ['#import-students','批量导入学生','upload'],
    ['[data-new]','新增安排','calendar-days'],
    ['#only-unread','只看未读','file-text',null,'切换未读通知筛选'],
    ['.course-compare summary','展开或收起单科对比','chart-no-axes-column-increasing']
  ];
  function usable(element) {
    return element?.isConnected && !element.matches(':disabled') &&
      !element.closest('[hidden],[inert],[aria-disabled="true"]') &&
      element.getClientRects().length && getComputedStyle(element).visibility === 'visible';
  }
  function target(selector) {
    return [...app.querySelectorAll(selector)].find(usable);
  }
  function searchField() {
    return target('#stu-search') || target('.shell .body input[type=search]');
  }
  function actions() {
    const items = [];
    for (const [selector,label,icon,key,alias] of shortcuts) {
      const button = target(selector);
      if (button) items.push({selector,button,label:label || button.textContent.trim(),icon,key,alias,hint:'本页操作'});
    }
    const links = app.querySelectorAll('.section-index-links button, .workspace-tabs button:not([aria-pressed=true]), .edu-picks a');
    for (const button of links) {
      if (!usable(button)) continue;
      const label = (button.querySelector('b') || button).textContent.trim();
      items.push({label,button,icon:'rows-3',hint:button.matches('a')?'常用操作':'页内导航'});
    }
    if (searchField()) items.unshift({selector:'search',label:'搜索当前列表',key:'/',icon:'search',hint:'本页操作'});
    return items;
  }
  function perform(selector) {
    if (selector === 'search') {
      const field = searchField();
      field?.focus();
      field?.select();
    } else target(selector)?.click();
  }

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
    return `<button type="button" class="quick-jump" aria-label="快捷跳转" aria-keyshortcuts="${mac?'Meta':'Control'}+K" title="快捷跳转（${modifierKey('K')}）">${glyph('search')}<span>搜索与操作</span><kbd>${modifierKey('K')}</kbd></button>${daylight()}${DisplayPreferences.control()}`;
  }
  function feedback() {
    return '<div class="request-progress" role="progressbar" aria-label="正在与服务器同步" hidden></div><div id="connection-banner" class="connection-banner" role="status" hidden></div>';
  }
  // Keep the same controls, listeners and current theme when rotating.
  const handset = matchMedia('(max-width: 790px)');
  function arrangeAccount() {
    const tools = app.querySelector('.scholar-tools');
    if (!tools || !('showPopover' in HTMLElement.prototype)) return;
    const panel = tools.querySelector('.account-options');
    if (!handset.matches && panel) {
      const trigger = tools.querySelector('#personal-tools');
      const focused = panel.contains(document.activeElement) ? document.activeElement :
        document.activeElement === trigger ? panel.querySelector('.userbar') : null;
      if (panel.matches(':popover-open')) panel.hidePopover();
      panel.replaceWith(...panel.querySelectorAll('button,a'));
      trigger.remove();
      focused?.focus({preventScroll:true});
    }
    if (!handset.matches || panel) return;
    const actions = [...tools.querySelectorAll('.shan-switch,.display-preferences,.userbar,[data-logout]')];
    if (!actions.length) return;
    const focused = actions.includes(document.activeElement);
    const button = document.createElement('button');
    button.id = 'personal-tools';
    button.type = 'button';
    button.setAttribute('aria-label', Store.me.name + '的个人菜单');
    button.setAttribute('popovertarget', 'account-options');
    button.textContent = initialOf(Store.me.name);
    const menu = document.createElement('div');
    menu.className = menu.id = 'account-options';
    menu.popover = 'auto';
    menu.setAttribute('role', 'group');
    menu.setAttribute('aria-label', '个人菜单');
    const heading = document.createElement('strong');
    heading.textContent = Store.me.name;
    menu.append(heading, ...actions);
    tools.append(button, menu);
    if (focused) button.focus({preventScroll:true});
    menu.addEventListener('click', event => {
      if (!event.target.closest('a,button') || event.target.closest('.shan-switch')) return;
      menu.hidePopover();
      button.focus({preventScroll:true});
    }, true);
  }
  handset.addEventListener('change', arrangeAccount);
  function bind() {
    const shell = app.querySelector('.shell');
    arrangeAccount();
    shell.querySelectorAll('.rail a').forEach(a=>a.title=a.getAttribute('aria-label')||a.textContent.trim());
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
      {label:'今日课历', hint:'下一节与近期安排', to:'#/student/today', icon:'calendar-days'},
      {label:'我的课程', hint:'查看课程目录与书封', to:'#/student/courses', icon:'book-open'},
      {label:'我的成绩', hint:'本人课程与公布状态', to:'#/student/grades', icon:'book-open'},
      {label:'个人成绩单', hint:'查看与打印已公布成绩', to:'#/student/report', icon:'file-text'},
      {label:'学期成长档案', hint:'查看学期学习记录', to:'#/student/growth', icon:'graduation-cap'},
      {label:'账号与安全', hint:'口令、设备与会话', to:'#/account/security', icon:'lock-keyhole'}
    ];
  }

  document.addEventListener('folio:route-start', () => {
    if (pendingShortcut?.route !== location.hash) pendingShortcut = null;
    const panel = activePanel; activePanel = null;
    if (panel?.open) panel.close();
  });

  function open() {
    if (Store.me?.role==='STUDENT' && Store.me.coreTeaching) return;
    if (!Store.token || !Store.me || document.querySelector('dialog[open]')) return;
    // close() clears open synchronously, but its cleanup event runs later.
    document.querySelector('dialog.command-panel:not([open])')?.remove();
    const mask = document.createElement('dialog');
    mask.className = 'modal-mask command-panel';
    mask.innerHTML = `<div class="modal"><header class="command-heading"><h3>快捷跳转</h3><button type="button" class="icon-button" id="command-cancel" aria-label="关闭快捷跳转">${glyph('x')}</button></header>
      <div class="command-search">${glyph('search')}<input id="command-query" autocomplete="off" placeholder="搜索操作、页面或课程…" aria-label="搜索页面或课程" role="combobox" aria-autocomplete="list" aria-expanded="true" aria-controls="command-results"><button type="button" id="command-clear" aria-label="清空搜索" hidden>${glyph('x')}</button></div>
      <div class="command-scopes"><button type="button" aria-pressed="true">全部</button><button type="button" aria-pressed="false">本页操作</button></div>
      <div id="command-results" class="command-results" role="listbox" aria-label="可跳转页面"></div>
      <div class="command-pages" hidden>
        <button type="button" aria-label="上一页结果">上一页</button>
        <span role="status"></span>
        <button type="button" aria-label="下一页结果">下一页</button>
      </div>
      <p id="command-load" class="command-load" role="status">正在读取课程…</p>
      <footer class="command-help"><span><kbd>↑</kbd><kbd>↓</kbd> 选择 <kbd>Enter</kbd> 打开</span><span><kbd>Esc</kbd> 关闭</span></footer></div>`;
    // The page may finish loading and replace #app while the panel is open.
    mountModal(mask, document.body);
    activePanel = mask;
    const view = Enterprise.scope(mask), input = mask.querySelector('input'), results = mask.querySelector('#command-results');
    const destinations = [...pages(), ...CampusUI.commands(Store.me.role)];
    // 教务主导航与服务目录可使用不同名称，同一目标只列一次。
    for (const link of app.querySelectorAll('.rail a.staff-link[aria-label]')) {
      const item = destinations.find(page => page.to === link.hash);
      const label = link.getAttribute('aria-label');
      if (item && item.label !== label) {
        item.hint = item.label + ' · ' + item.hint;
        item.label = label;
      }
    }
    let courses = [], pageActions = [], filtered = [], selected = 0, local = false;
    const pageSize = 30;
    const pager = mask.querySelector('.command-pages');
    const [previous, next] = pager.querySelectorAll('button');
    const clear = mask.querySelector('#command-clear');
    clear.onclick = () => { input.value = ''; paint(); input.focus(); };
    previous.onclick = () => { select(pageStart() - pageSize); input.focus(); };
    next.onclick = () => { select(pageStart() + pageSize); input.focus(); };
    const scopes = mask.querySelectorAll('.command-scopes button');
    scopes.forEach((b,i)=>b.onclick=()=>{
      local = Boolean(i);
      scopes.forEach(btn=>btn.setAttribute('aria-pressed',String(btn===b)));
      paint(); input.focus();
    });
    function pageStart() { return Math.floor(selected / pageSize) * pageSize; }
    function renderPage() {
      const start = pageStart(), end = Math.min(start + pageSize, filtered.length);
      pager.hidden = filtered.length <= pageSize;
      previous.disabled = start === 0;
      next.disabled = end === filtered.length;
      pager.querySelector('span').textContent = pager.hidden ? '' : `${start + 1}–${end} / 共 ${filtered.length} 项`;
      results.innerHTML = filtered.length ? filtered.slice(start, end).map((item,i) => `
        <div id="command-option-${start+i}" class="command-option" role="option" data-index="${start+i}"
          aria-posinset="${start+i+1}" aria-setsize="${filtered.length}" aria-selected="false">
          ${glyph(item.icon)}<div><strong>${esc(item.label)}</strong><span>${esc(item.hint)}</span></div>
          ${item.key ? `<kbd>${item.key}</kbd>` : ''}
        </div>`).join('') : `<p class="command-empty">${local?'没有匹配的本页操作':'没有匹配的页面或课程，试试课程代码。'}</p>`;
    }
    function select(index, refresh = false, byPointer = false) {
      const oldStart = pageStart();
      selected = filtered.length ? (index + filtered.length) % filtered.length : 0;
      if (refresh || pageStart() !== oldStart) renderPage();
      if (!filtered.length) { input.removeAttribute('aria-activedescendant'); return; }
      const previous = results.querySelector('[aria-selected=true]');
      const row = results.children[selected - pageStart()];
      // A page change or a new query has no previous highlight to follow.
      if (previous === row) return;
      if (previous && document.documentElement.dataset.motion === 'auto') {
        const dy = previous.offsetTop-row.offsetTop;
        row.style.setProperty('--option-from', Math.abs(dy) <= row.offsetHeight*2 ? dy+'px' : '0px');
      }
      previous?.setAttribute('aria-selected','false');
      row.setAttribute('aria-selected','true');
      input.setAttribute('aria-activedescendant', row.id);
      if (!byPointer) row.scrollIntoView({block:'nearest'});
    }
    function choose(index) {
      const item = filtered[index];
      if (!item || !view.current()) return;
      if (item.selector || item.button) {
        // The dashboard can replace an action with the same ID for another class.
        const button = item.selector === 'search' ? searchField() : item.button;
        if (!usable(button)) {
          paint();
          mask.querySelector('#command-load').textContent = '本页操作已更新，请重新选择。';
          return;
        }
        mask.addEventListener('close', () => {
          if (view.token !== Store.token || view.route !== location.hash) return;
          if (item.selector === 'search') perform('search');
          else if (usable(button)) button.click();
          else toast('此操作已不可用，请重新选择。',true);
        },{once:true});
        mask.close();
      } else { mask.close(); go(item.to); }
    }
    function paint(preserveSelection = false) {
      const id = item => item?.to || item?.selector || item?.button;
      const chosen = preserveSelection ? id(filtered[selected]) : null;
      const query = input.value.trim().toLocaleLowerCase();
      // An asynchronous course list must not silently rebind an existing
      // shortcut to a different class after the dashboard refreshes.
      if (!preserveSelection) pageActions = actions();
      const available = local ? pageActions : [...destinations, ...pageActions, ...courses];
      clear.hidden = !input.value;
      filtered = available.filter(item => `${item.label} ${item.hint} ${item.alias || ''}`.toLocaleLowerCase().includes(query));
      select(chosen ? Math.max(0, filtered.findIndex(item => id(item) === chosen)) : 0, true);
    }
    mask.querySelector('#command-cancel').onclick = () => mask.close();
    mask.addEventListener('close', () => {
      if (activePanel === mask) activePanel = null;
      if (view.token === Store.token && location.hash === view.route && document.activeElement === document.body) document.querySelector('.quick-jump')?.focus({preventScroll:true});
    }, {once:true});
    results.onclick = event => { const row = event.target.closest('[data-index]'); if (row) choose(Number(row.dataset.index)); };
    results.addEventListener('pointermove', event => {
      if (event.pointerType !== 'mouse' || event.buttons || (!event.movementX && !event.movementY)) return;
      const row = event.target.closest('[data-index]');
      if (row && Number(row.dataset.index) !== selected) select(Number(row.dataset.index),false,true);
    }, {passive:true});
    input.oninput = () => paint();
    input.onkeydown = event => {
      if (event.isComposing || event.keyCode === 229) return;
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
      const items = teacher ? (data.items || []) : StudentCatalog.requireFullCourses(data);
      courses = items.map(course => ({label:course.name || course.courseName, hint:`${course.code || course.courseCode || ''} · 课程`, to:teacher ? `#/teacher/courses/${encodeURIComponent(course.courseId)}?view=overview` : `#/student/courses/${encodeURIComponent(course.courseId)}`, icon:'book-open'}));
      mask.querySelector('#command-load').textContent = '页面与课程 · 仅当前账号可访问的内容';
      paint(true);
    }).catch(error => {
      if (view.current()) mask.querySelector('#command-load').textContent = '课程暂时无法读取，仍可跳转到上方页面。' + error.message;
    });
  }
  window.addEventListener('keydown', event => {
    if (event.defaultPrevented || event.isComposing || event.keyCode === 229) return;
    if (Store.token && !event.ctrlKey && !event.metaKey && !event.shiftKey && !document.querySelector('dialog[open]')) {
      const key = event.key.toLowerCase();
      if (!event.altKey && key==='/' && !event.target.closest?.('input,textarea,select,[contenteditable]') && searchField()) {
        event.preventDefault(); perform('search'); return;
      }
      if (event.altKey && ['e','n'].includes(key)) {
        const selector = key==='e' ? '#focus-entry' : '#next-unfilled';
        if (target(selector)) { event.preventDefault(); perform(selector); return; }
      }
    }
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
  return {controls, feedback, bind, modifierKey, queueReveal};
})();
