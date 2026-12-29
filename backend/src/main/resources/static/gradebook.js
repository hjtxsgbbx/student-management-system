/* 期末成绩册：看板与报告使用真实会话数据，不依赖 CDN。 */
const Gradebook = (() => {
  const bands = [['below60', '低于 60'], ['from60', '60 至 69.9'], ['from70', '70 至 84.9'], ['from85', '85 至 100']];
  const groupLink = r => '#/teacher/courses/' + encodeURIComponent(r.courseId) + (r.groupId ? '?group=' + encodeURIComponent(r.groupId) : '');
  const total = (rows, key) => rows.reduce((n, row) => n + Number(row[key]), 0);
  const ratio = (n, d) => d ? Math.round(n * 100 / d) + '%' : '—';
  const uniqueCourses = rows => [...new Map(rows.map(r => [r.courseId, r.courseName]))];
  const fmt = n => Number(n).toFixed(1);
  // Scores have one decimal place. Sum integer tenths and round the mean just once.
  const tenths = value => Math.round(Number(value) * 10);
  const mean = (totalTenths, count) => count ? fmt(Math.round(totalTenths / count) / 10) : '—';
  const average = (rows, key, count = rows.length) =>
    mean(rows.reduce((n, row) => n + tenths(row[key]), 0), count);
  const stat = (icon,label,value,detail) => `<div class="metric"><dt>${glyph(icon)}${label}</dt><dd>${value}</dd><small>${detail}</small></div>`;
  const completion = (label, value, detail, amount, size, id = '') => {
    const percent = size ? Math.round(amount*100/size) : 0;
    return `<div class="metric featured"><div><dt>${glyph('list-checks')}${label}</dt><dd${id ? ` id="${id}"` : ''}>${value}</dd><small>${detail}</small></div><div class="meter" style="--progress:${percent}%" aria-label="${size ? percent+'%' : '暂无数据'}"><span aria-hidden="true">${size ? percent+'%' : '—'}</span></div></div>`;
  };

  function distribution(sample, mode) {
    // Progress includes absence and deferral. Only numeric scores are in the four bands.
    const denom = bands.reduce((n,[key]) => n + total(sample,key), 0);
    if (!denom) return `<div class="folio-blank">${glyph('chart-no-axes-column-increasing')}<p>${mode === 'published' ? '暂无已公布分数' : '暂无已录入分数'}</p></div>`;
    return `<div class="chart-numbers"><div><span>平均分</span><strong>${average(sample,'points',denom)}</strong></div><div><span>及格率</span><strong>${ratio(denom-total(sample,'below60'),denom)}</strong></div></div>
      <table class="band-table"><caption class="sr-only">${denom} 项有效分数，各分数段的人次和占比</caption><thead><tr><th scope="col">分数段</th><th scope="col">占比</th><th scope="col" class="num">人次</th></tr></thead><tbody>${bands.map(([key,label],i) => {
      const n = total(sample,key), share = ratio(n,denom);
      return `<tr><th scope="row">${label}</th><td><div class="bar-value"><span class="bar-track" aria-hidden="true"><i class="bar-fill band-${i}" style="width:${share}"></i></span><span>${share}</span></div></td><td class="num" id="band-${key}">${n}</td></tr>`;
    }).join('')}</tbody></table><p class="chart-total">${glyph('rows-3')}有效分数 <b>${denom}</b> 项</p>`;
  }

  const boardChoices = Object.freeze({
    status: ['all', 'missing', 'ready', 'published', 'empty'],
    sort: ['priority', 'progress', 'course'],
    view: ['list', 'compare'],
    mode: ['all', 'published']
  });
  const boardStatus = row => !row.groupId ? 'empty' : row.status === 'CONFIRMED' ? 'published'
    : !row.members ? 'empty' : row.recorded < row.members ? 'missing' : 'ready';
  const boardLabel = row => ({missing:'待补录', ready:'待确认', published:'已公布',
    empty:row.groupId ? '暂无成员' : '待建分组'})[boardStatus(row)];
  const boardText = value => String(value ?? '').replace(/[\u0000-\u001f\u007f]/g, '').slice(0, 120);
  const noDispose = () => {};
  let disposeBoard = noDispose;
  let returnPoint;

  function boardQuery() {
    const params = new URLSearchParams(routeHash().split('?')[1] || '');
    const state = {course:boardText(params.get('course')), q:boardText(params.get('q'))};
    for (const [key, allowed] of Object.entries(boardChoices)) {
      state[key] = allowed.includes(params.get(key)) ? params.get(key) : allowed[0];
    }
    return state;
  }

  function boardRows(data) {
    if (!data || !Array.isArray(data.groups)) throw new Error('教学概览数据格式有误，请刷新重试。');
    const count = value => Number.isFinite(Number(value)) ? Math.max(0, Math.floor(Number(value))) : 0;
    return data.groups.filter(row => row && typeof row.courseId === 'string' && row.courseId).map(row => {
      const groupId = typeof row.groupId === 'string' && row.groupId ? row.groupId : null;
      const members = groupId ? count(row.members) : 0;
      const recorded = Math.min(members, count(row.recorded));
      const code = String(row.code || '');
      const courseName = String(row.courseName || '未命名课程') +
        (row.sectionCode && row.sectionCode !== code ? ' · 班号 ' + row.sectionCode : '');
      const className = String(row.className || '未命名分组');
      return {courseId:row.courseId, courseName, code, groupId, className,
        coverKey:typeof row.coverKey === 'string' ? row.coverKey : '',
        search:`${courseName} ${code} ${groupId ? className : ''}`.toLocaleLowerCase(),
        status:row.status === 'CONFIRMED' ? 'CONFIRMED' : 'DRAFT', members, recorded,
        points:Number.isFinite(Number(row.points)) ? Number(row.points) : 0,
        ...Object.fromEntries(bands.map(([key]) => [key, Math.min(recorded, count(row[key]))]))};
    });
  }

  function boardOrder(sort) {
    const zh = new Intl.Collator('zh-CN'), group = new Intl.Collator('zh-CN', {numeric:true});
    const names = (a, b) => zh.compare(a.courseName, b.courseName)
      || a.courseId.localeCompare(b.courseId)
      || group.compare(a.groupId || '', b.groupId || '')
      || zh.compare(a.className, b.className);
    const priority = row => ({missing:0, ready:1, published:2, empty:3})[boardStatus(row)];
    return (a, b) => (sort === 'course' ? 0 : sort === 'progress'
      ? (a.members ? a.recorded / a.members : 2) - (b.members ? b.recorded / b.members : 2)
      : priority(a) - priority(b) || (b.members - b.recorded) - (a.members - a.recorded)) || names(a, b);
  }

  // Quote every cell and neutralize formula markers after whitespace/control
  // prefixes. Export only the allowlisted aggregate columns, never raw API rows.
  function boardCsv(rows) {
    const cell = value => {
      let text = String(value ?? '');
      if (/^[\s\u0000-\u001f]*[=+\-@]/.test(text) || /^[\t\r\n]/.test(text)) text = "'" + text;
      return '"' + text.replace(/"/g, '""') + '"';
    };
    const fields = [['课程', '课程代码', '班级 / 分组', '已录入', '选课人次', '待补录', '录入进度', '状态'],
      ...rows.map(row => [row.courseName, row.code, row.groupId ? row.className : '尚无分组',
        row.recorded, row.members, row.members - row.recorded, ratio(row.recorded, row.members), boardLabel(row)])];
    return '\ufeff' + fields.map(row => row.map(cell).join(',')).join('\r\n') + '\r\n';
  }

  async function board() {
    disposeBoard();
    const me = Store.me, token = Store.token;
    if (!me || me.role !== 'TEACHER' || !token) return;
    if (me.coreTeaching && routeHash()==='#/teacher/dashboard') {
      returnPoint = null;
      app.innerHTML = shell({activeKey:'dashboard',topTitle:'教学首页',topMeta:me.department,
        body:`<section class="core-home" aria-labelledby="core-title">
          <header class="teaching-intro"><h1 id="core-title">基础教学工作台</h1></header>
          <div class="core-entries">
            <a href="#/teacher/courses">${glyph('book-open')}<strong>我的课程</strong>
              <span>管理成员，录入成绩</span></a>
            <a href="#/teacher/classes">${glyph('users-round')}<strong>班级与学生目录</strong>
              <span>查找学生，办理转班</span></a>
          </div>
          <div class="core-work">
            <a class="lightbtn" href="#/teacher/dashboard?view=progress">查看各班录入进度</a>
          </div>
        </section>`});
      bindShell();
      River.mount(app.querySelector('.teaching-intro'), 0);
      return;
    }
    const state = boardQuery();
    const resume = returnPoint?.token === token && returnPoint.hash === routeHash() ? returnPoint : null;
    returnPoint = null;
    state.page = resume?.page || 1;
    let ownedHash = routeHash(), alive = true, requestId = 0, rows = [], selected = [], loaded = false;
    const thumbnails = new Map();
    let visibleRows = [];
    const lifecycle = new AbortController();
    const dispose = () => {
      alive = false; requestId += 1; lifecycle.abort();
      if (disposeBoard === dispose) disposeBoard = noDispose;
    };
    disposeBoard = dispose;
    document.addEventListener('folio:route-start', dispose, {once:true, signal:lifecycle.signal});
    app.innerHTML = shell({activeKey:'dashboard', sideTitle:'本页目录',
      sideHtml:`<button class="side-row" data-jump="board-stats">${glyph('layout-dashboard')}数据概览</button><button class="side-row" data-jump="queue-section">${glyph('clipboard-list')}班级进度</button><button class="side-row" data-jump="chart-section">${glyph('chart-no-axes-column-increasing')}成绩分布</button>`,
      topTitle:'我的看板', topMeta:me.department,
      body:`<div id="grade-board" class="folio board-studio">
        <div id="board-data" aria-busy="true">
          <div class="shan-overview">
            <div class="intro-line">
              <div class="board-welcome">
                <header class="board-heading">
                  <p class="eyebrow"><time id="board-day"></time><span aria-hidden="true">/</span>教学概览</p>
                  <h1>欢迎回来，${esc(me.name)}</h1>
                </header>
                <div class="board-actions">
                  <div id="board-resume"></div>
                  <a class="board-timetable" aria-label="查看课表" href="#/campus/timetable"><span>查看</span>课表</a>
                  <button type="button" id="queue-shortcut" data-jump="queue-section">班级进度</button>
                </div>
                <a id="board-lesson" href="#/campus/timetable" hidden></a>
              </div>
            </div>
            <dl class="folio-stats" id="board-stats" tabindex="-1">${skeletonRows(1)}</dl>
          </div>
          <div class="board-toolbar" role="region" aria-label="教学分组筛选">
            <button type="button" class="btn ghost" id="board-filter-toggle" aria-expanded="false" aria-controls="board-fields">筛选排序</button>
            <button type="button" id="board-missing" aria-controls="queue" aria-label="只看待补录" aria-pressed="false" disabled>待补录</button>
            <div id="board-fields">
            <div class="board-field" id="board-scope"><label for="board-course">课程范围</label><select class="input" id="board-course"><option value="">全部课程</option>${state.course ? `<option value="${esc(state.course)}">选定课程（正在读取）</option>` : ''}</select></div>
            <div class="board-field"><label for="board-status">工作状态</label><select class="input" id="board-status"><option value="all">全部状态</option><option value="missing">待补录</option><option value="ready">待确认</option><option value="published">已公布</option><option value="empty">空课程 / 分组</option></select></div>
            <div class="board-field board-search-field"><label for="board-search">查找课程与班级</label><input class="input" id="board-search" type="search" maxlength="120" placeholder="课程、代码或班级" autocomplete="off"></div>
            <div class="board-field"><label for="board-sort">排列顺序</label><select class="input" id="board-sort"><option value="priority">优先待办</option><option value="progress">录入进度 · 从低到高</option><option value="course">课程名称</option></select></div>
            </div>
            <div class="board-tools"><button class="btn ghost" type="button" id="board-refresh">${glyph('refresh-cw')}刷新</button><button class="btn ghost" type="button" id="board-export" disabled>${glyph('download')}导出 CSV</button></div>
            <div class="board-range"><span id="board-count">正在读取本人任教分组…</span><button type="button" id="board-reset">清除筛选</button><small id="board-updated"></small></div>
          </div>
          <div id="board-notice" class="board-notice" role="status" aria-live="polite"></div>
          <p class="board-workflow sr-only" id="board-workflow"></p>
          <div class="folio-columns">
            <section id="queue-section" tabindex="-1" aria-labelledby="board-queue-title">
              <div class="section-head"><div class="section-title"><span class="section-index" aria-hidden="true">01</span><h2 id="board-queue-title">班级进度</h2></div>
                <div class="mode-switch" role="group" aria-label="教学分组视图"><button type="button" data-board-view="list" aria-pressed="true">任务列表</button><button type="button" data-board-view="compare" aria-pressed="false">进度比较</button></div>
              </div>
              <p class="board-caption">选择班级，打开成绩册</p>
              <div id="queue" data-view="list">${skeletonRows(3)}</div>
            </section>
            <section id="chart-section" tabindex="-1" aria-labelledby="board-chart-title">
              <div class="section-head"><div class="section-title"><span class="section-index" aria-hidden="true">02</span><h2 id="board-chart-title">成绩分布</h2></div>
                <div class="mode-switch" role="group" aria-label="成绩统计口径"><button type="button" aria-pressed="true" data-mode="all">含草稿</button><button type="button" aria-pressed="false" data-mode="published">仅已公布</button></div>
              </div>
              <p class="board-caption"><strong id="board-sample" role="status"></strong>${me.coreTeaching
                ? '0 分计入成绩。空分、缺考和缓考均待补录。'
                : '统计含 0 分，缺考和缓考只计入录入进度。'}</p>
              <div id="distribution"></div>
            </section>
          </div>
        </div><span id="board-result" class="sr-only" role="status" aria-live="polite" aria-atomic="true"></span>
      </div>`});
    bindShell();
    const boardRoot = document.getElementById('grade-board');
    const root = boardRoot.querySelector('#board-data');
    const find = selector => boardRoot.querySelector(selector);
    const current = () => alive && root.isConnected && routeHash() === ownedHash
      && Store.token === token && Store.me === me && Store.me.role === 'TEACHER';
    const jumpers = app.querySelectorAll('[data-jump]');
    jumpers.forEach(button => { button.disabled = true; });
    find('#board-course').value = state.course;
    find('#board-status').value = state.status;
    find('#board-search').value = state.q;
    find('#board-sort').value = state.sort;
    const queueShortcut = find('#queue-shortcut');
    const scroller = boardRoot.closest('.body');
    const rail = app.querySelector('.scholar-head .rail');
    if ('ResizeObserver' in window) {
      let frame;
      const observer = new ResizeObserver(() => {
        cancelAnimationFrame(frame);
        frame = requestAnimationFrame(() => {
          if (!current()) return;
          const first = find('#queue a[data-entry]');
          const limit = rail?.getBoundingClientRect().top || window.innerHeight;
          const below = window.innerWidth <= 790 && first &&
            first.getBoundingClientRect().bottom + (scroller?.scrollTop || 0) > limit;
          queueShortcut.toggleAttribute('data-needed', Boolean(below));
        });
      });
      for (const el of [boardRoot, find('#queue'), scroller, rail]) if (el) observer.observe(el);
      lifecycle.signal.addEventListener('abort', () => {
        observer.disconnect();
        cancelAnimationFrame(frame);
      }, {once:true});
    }
    const filterToggle = find('#board-filter-toggle');
    const missingToggle = find('#board-missing');
    missingToggle.onclick = () => {
      if (!current() || !loaded) return;
      // Keep the same URL, paging, focus and filtering path as the full selector.
      const status = find('#board-status');
      status.value = state.status === 'missing' ? 'all' : 'missing';
      status.dispatchEvent(new Event('change', {bubbles:true}));
    };
    const showFilters = open => filterToggle.setAttribute('aria-expanded', String(open));
    filterToggle.onclick = () => showFilters(filterToggle.getAttribute('aria-expanded') !== 'true');
    find('#board-fields').addEventListener('focusin', () => showFilters(true));
    find('.board-toolbar').addEventListener('keydown', event => {
      if (event.key !== 'Escape' || event.isComposing || !filterToggle.offsetWidth ||
          event.target.closest('select') || (event.target === find('#board-search') && event.target.value)) return;
      showFilters(false);
      filterToggle.focus();
    });

    function syncUrl() {
      if (!current()) return;
      const query = new URLSearchParams();
      for (const key of ['course', 'status', 'q', 'sort', 'view', 'mode']) {
        if (state[key] && state[key] !== (boardChoices[key]?.[0] || '')) query.set(key, state[key]);
      }
      // The base address belongs to the two-entry teaching home. Keep list mode bookmarkable.
      if (me.coreTeaching && !query.has('view')) query.set('view','progress');
      const hash = '#/teacher/dashboard' + (query.size ? '?' + query.toString() : '');
      // Filter edits must not dispatch hashchange: the router would unmount this
      // board, lose input focus, refetch and abort an in-flight explicit refresh.
      try { history.replaceState(history.state, '', hash); ownedHash = routeHash(); }
      catch (_) { /* Restricted history still permits local filtering. */ }
      app.querySelector('.shell').dataset.route = routeHash();
    }

    // The inputs are DOM percentages produced by completion() and distribution().
    function animateChange(element, from, to) {
      if (!element || from === to || document.documentElement.dataset.motion === 'paused') return;
      element.style.setProperty('--prior', from || '0%');
      element.dataset.change = '';
    }

    function showView() {
      find('#queue').dataset.view = state.view;
      boardRoot.querySelectorAll('[data-board-view]').forEach(button => button.setAttribute('aria-pressed', String(button.dataset.boardView === state.view)));
    }

    function showDistribution() {
      const host = find('#distribution');
      const priorBands = [...host.querySelectorAll('.bar-fill')].map(bar => bar.style.width);
      const sample = selected.filter(row => row.groupId && (state.mode === 'all' || row.status === 'CONFIRMED'));
      const count = bands.reduce((n,[key]) => n + total(sample,key), 0);
      find('#board-sample').textContent = `${state.mode === 'all' ? '含草稿' : '仅已公布'} · 有效成绩 ${count} 人次`;
      host.innerHTML = distribution(sample, state.mode);
      Insights.breakdown(host, sample, bands, groupLink);
      host.querySelectorAll('.bar-fill').forEach((bar, i) => animateChange(bar, priorBands[i], bar.style.width));
      boardRoot.querySelectorAll('[data-mode]').forEach(button => button.setAttribute('aria-pressed', String(button.dataset.mode === state.mode)));
    }

    function paint() {
      if (!current()) return;
      const words = state.q.trim().toLocaleLowerCase().split(/\s+/).filter(Boolean);
      selected = rows.filter(row => (!state.course || row.courseId === state.course)
        && (state.status === 'all' || boardStatus(row) === state.status)
        && words.every(word => row.search.includes(word)));
      // The snapshot is already in priority order. Keep the next task independent
      // of the teacher's display sort, without sorting a second copy on each key.
      const next = selected.find(row => ['missing', 'ready'].includes(boardStatus(row)));
      if (state.sort !== 'priority') selected.sort(boardOrder(state.sort));
      const groups = selected.filter(row => row.groupId);
      const courseCount = uniqueCourses(selected).length;
      const published = groups.filter(row => row.status === 'CONFIRMED');
      const missing = selected.filter(row => boardStatus(row) === 'missing');
      const ready = selected.filter(row => boardStatus(row) === 'ready');
      const empty = selected.filter(row => row.members === 0);
      const members = total(groups, 'members'), recorded = total(groups, 'recorded');
      const priorMeter = find('#board-stats .meter')?.style.getPropertyValue('--progress');
      find('#board-stats').innerHTML = completion('成绩录入进度', `${recorded} / ${members}`, '已录入 / 选课人次', recorded, members, 'metric-recorded')
        + stat('book-open', '任教课程', courseCount, `${groups.length} 个班级分组 · ${selected.length - groups.length} 门待建分组`)
        + stat('file-check-2', '已公布成绩单', `${published.length} / ${groups.length}`, `${missing.length} 个待补录 · ${ready.length} 个待确认`);
      find('#board-count').textContent = `显示 ${selected.length} / ${rows.length} 项 · ${groups.length} 个班级分组 · ${courseCount} 门课程`;
      find('#board-workflow').textContent = `当前范围：${missing.length} 个分组待补录 ${total(missing, 'members') - total(missing, 'recorded')} 项 · ${ready.length} 个分组待确认 · ${empty.length} 项暂无成员。空分组不计为待确认。`;
      find('#board-resume').innerHTML = next
        ? `<span class="board-next-label"><span class="resume-course">${esc(next.courseName)}</span><span class="resume-divider"> · </span>${esc(next.className)} · ${boardStatus(next) === 'missing' ? `还差 ${next.members-next.recorded} 人` : '待确认'}</span><a class="action-link" id="resume-sheet" href="${esc(groupLink(next))}" aria-label="${esc((boardStatus(next) === 'missing' ? '继续录分' : '去确认')+'：'+next.courseName+' · '+next.className)}">${glyph(boardStatus(next) === 'missing' ? 'notebook-pen' : 'file-check-2')}${boardStatus(next) === 'missing' ? '继续录分' : '去确认'}</a>`
        : `<span class="board-next-label">${selected.length ? '当前范围暂无待办' : '调整范围，查看待办'}</span>`;
      showView();
      visibleRows = pageSlice(find('#queue'),selected,state,30,'班级进度',paint);
      find('#queue').innerHTML = selected.length ? `<ul class="folio-queue board-queue">${visibleRows.map((row,index) => {
        const status = boardStatus(row), percent = row.members ? Math.round(row.recorded * 100 / row.members) : 0;
        const bar = row.members ? `<span class="board-progress"><span class="board-progress-copy"><b>${row.recorded} / ${row.members}</b><small>${percent}%</small></span><span class="board-bar" role="progressbar" aria-label="${esc(row.courseName+' · '+row.className+'成绩录入进度')}" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${percent}" aria-valuetext="${row.recorded} / ${row.members}，${percent}%"><i style="width:${percent}%"></i></span></span>`
          : '<span class="board-no-members">暂无成员</span>';
        if (!thumbnails.has(row.courseId)) {
          thumbnails.set(row.courseId, CourseArt.thumbnail({name:row.courseName,courseId:row.courseId,coverKey:row.coverKey},'course-tile'));
        }
        return `<li data-ink-key="${esc(groupLink(row))}" data-board-status="${status}"><a data-entry="${index}" href="${esc(groupLink(row))}">${thumbnails.get(row.courseId)}<span class="queue-name"><strong>${esc(row.courseName)}</strong><small>${esc(row.groupId ? row.className : '尚无成员 · 待建分组')}</small></span>${bar}<span class="state-tag board-state-${status}">${boardLabel(row)}</span></a></li>`;
      }).join('')}</ul>` : `<div class="board-empty">${glyph('book-open')}<h3>${rows.length ? '没有匹配的教学分组' : '还没有任教课程'}</h3><p>${rows.length ? '试试调整课程、状态或搜索词，也可清除筛选查看全部。' : '创建第一门课程后，这里会出现班级录入进度。'}</p>${rows.length ? '<button class="btn ghost" type="button" id="board-clear-empty">清除筛选，查看全部</button>' : '<button class="btn ghost" type="button" id="board-start">进入我的课程</button>'}</div>`;
      find('#board-clear-empty')?.addEventListener('click', reset);
      find('#board-start')?.addEventListener('click', () => { if (current()) go('#/teacher/courses'); });
      showDistribution();
      const meter = find('#board-stats .meter');
      animateChange(meter, priorMeter, meter.style.getPropertyValue('--progress'));
      missingToggle.disabled = !loaded;
      missingToggle.setAttribute('aria-pressed', String(state.status === 'missing'));
      find('#board-export').disabled = !loaded || !selected.length;
      find('#board-reset').disabled = !state.course && state.status === 'all' && !state.q && state.sort==='priority';
      const filterCount = [state.course, state.status !== 'all', state.q.trim(), state.sort !== 'priority'].filter(Boolean).length;
      filterToggle.textContent = filterCount ? `筛选排序 · ${filterCount}` : '筛选排序';
      find('#board-result').textContent = `${find('#board-count').textContent}。已录入 ${recorded} 项，待补录 ${members - recorded} 项。`;
      syncUrl();
    }

    function reset() {
      if (!current()) return;
      Object.assign(state, {course:'', status:'all', q:'', sort:'priority', page:1});
      find('#board-sort').value='priority';
      find('#board-course').value = '';
      find('#board-status').value = 'all';
      find('#board-search').value = '';
      if (loaded) Ink.rearrange(find('#queue'),paint);
      else syncUrl();
      showFilters(true);
      find('#board-search').focus();
    }

    async function nextLesson(view) {
      const link = find('#board-lesson');
      try {
        const data = await Enterprise.request(view, 'GET', '/api/campus/overview');
        if (!view.current()) return;
        const now = nowText();
        const lesson = data.sessions.find(s => s.session_date.slice(0,10)+' '+s.ends_at.slice(0,5) > now);
        link.hidden = !lesson;
        if (!lesson) return;
        const date = lesson.session_date.slice(0,10);
        const exam = lesson.kind === 'EXAM';
        link.href = '#/campus/' + (exam ? 'exams' : 'attendance') + '?session=' + encodeURIComponent(lesson.session_id);
        const day = date === now.slice(0,10) ? '今天' : date.slice(5);
        link.textContent = `${exam?'考试':'课次'}　${day} ${lesson.starts_at.slice(0,5)} · ${lesson.course_name} · ${lesson.room}`;
      } catch {
        if (!view.current()) return;
        link.hidden = false;
        link.href = '#/campus/timetable';
        link.textContent = '课次暂未加载，查看课表';
      }
    }

    async function refresh() {
      if (!current()) return;
      const id = ++requestId;
      // Same-mount query edits are allowed. Older responses, errors and 401s
      // must fail this check before Enterprise can expire a newer session.
      const view = {token, current:() => current() && id === requestId};
      const day = find('#board-day');
      day.dateTime = nowText().slice(0,10);
      day.textContent = new Intl.DateTimeFormat('zh-CN', {month:'long',day:'numeric',weekday:'long'}).format(new Date());
      nextLesson(view);
      root.setAttribute('aria-busy', 'true');
      find('#board-refresh').classList.add('is-refreshing');
      find('#board-notice').textContent = loaded ? '正在刷新，当前仍显示上次读取的数据。' : '正在读取教学数据…';
      find('#board-notice').removeAttribute('data-error');
      try {
        const response = typeof Enterprise !== 'undefined'
          ? await Enterprise.request(view, 'GET', '/api/teacher/gradebook') : await api('GET', '/api/teacher/gradebook');
        if (!view.current()) return;
        const nextRows = boardRows(response);
        const courses = uniqueCourses(nextRows);
        rows = nextRows.sort(boardOrder('priority'));
        thumbnails.clear();
        loaded = true;
        if (!courses.some(([course]) => course === state.course)) state.course = '';
        find('#board-course').innerHTML = `<option value="">全部课程（${courses.length}）</option>${courses.map(([course, name]) => `<option value="${esc(course)}">${esc(name)}</option>`).join('')}`;
        find('#board-course').value = state.course;
        find('#board-updated').textContent = `更新于 ${new Intl.DateTimeFormat('zh-CN', {hour:'2-digit', minute:'2-digit', second:'2-digit', hour12:false}).format(new Date())}`;
        find('#board-notice').textContent = '';
        paint();
        jumpers.forEach(button => { button.disabled = false; });
      } catch (error) {
        if (!view.current()) return;
        find('#board-notice').textContent = (error.message || '暂时无法读取教学数据。') + (loaded ? ' 当前保留上次读取结果，可点击刷新重试。' : ' 点击刷新重试。');
        find('#board-notice').dataset.error = 'true';
        if (!loaded) {
          find('#board-stats').innerHTML = '';
          find('#queue').innerHTML = '<div class="board-empty"><p>尚未读取教学数据，请刷新重试。</p></div>';
        }
      } finally {
        if (view.current()) {
          root.removeAttribute('aria-busy');
          find('#board-refresh').classList.remove('is-refreshing');
        }
      }
    }

    for (const [id, key, event] of [['board-course','course','change'], ['board-status','status','change'], ['board-search','q','input'], ['board-sort','sort','change']]) {
      find('#'+id).addEventListener(event, event => {
        if (!current()) return;
        state.page = 1;
        state[key] = key === 'q' ? boardText(event.target.value) : event.target.value;
        if (loaded) {
          if (event.isComposing) paint();
          else Ink.rearrange(find('#queue'),paint);
        }
      });
    }
    find('#queue').addEventListener('click', event => {
      const entry = event.target.closest('.board-queue a');
      if (!current() || !entry) return;
      const row = visibleRows[entry.dataset.entry];
      if (!event.defaultPrevented && !event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey) {
        returnPoint = {token,hash:routeHash(),page:state.page,scroll:boardRoot.closest('.body').scrollTop,href:entry.hash};
      }
      Volumes.follow(event, entry, {name:row.courseName, code:row.code, courseId:row.courseId, coverKey:row.coverKey});
    });
    boardRoot.querySelectorAll('[data-mode], [data-board-view]').forEach(button => button.addEventListener('click', () => {
      if (!current()) return;
      const key = button.dataset.mode ? 'mode' : 'view';
      const value = button.dataset.mode || button.dataset.boardView;
      if (state[key] === value) return;
      state[key] = value;
      if (loaded && key === 'mode') showDistribution();
      if (key === 'view') showView();
      syncUrl();
    }));
    find('#board-reset').addEventListener('click', reset);
    find('#board-refresh').addEventListener('click', refresh);
    find('#board-export').addEventListener('click', () => {
      if (!current() || !loaded || !selected.length) return;
      const url = URL.createObjectURL(new Blob([boardCsv(selected)], {type:'text/csv;charset=utf-8'}));
      const link = document.createElement('a');
      link.href = url;
      link.download = 'folio-teaching-groups.csv';
      document.body.appendChild(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    });
    jumpers.forEach(button => { button.onclick = () => {
      if (!current()) return;
      const target = find('#'+button.dataset.jump);
      target.focus({preventScroll:true});
      target.scrollIntoView({block:button===queueShortcut ? 'start' : 'nearest'});
    }; });
    await refresh();
    if (current() && resume && !boardRoot.contains(document.activeElement)) {
      const link = [...find('#queue').querySelectorAll('a')].find(a=>a.hash===resume.href);
      if (link) {
        boardRoot.closest('.body').scrollTop = resume.scroll;
        link.focus({preventScroll:true});
      }
    }
  }

  // The breakdown is local to the student. Never render a draft score,
  // even if a malformed unpublished row were to contain a number.
  const countsForMean = c => c.publishStatus === 'PUBLISHED' && !c.examState && Number.isFinite(c.score);

  function meanBreakdown(items) {
    const included = [], excluded = [];
    for (const c of items) {
      const published = c.publishStatus === 'PUBLISHED';
      const counted = countsForMean(c);
      const reason = !published ? '未公布' : c.examState === 'ABSENT' ? '缺考'
        : c.examState === 'DEFERRED' ? '缓考' : '无分数';
      const reference = [c.code,c.termTitle].filter(Boolean).join(' · ');
      const entry = `<div><dt>${esc(c.name || '未命名课程')}${reference ? `<small>${esc(reference)}</small>` : ''}</dt>
        <dd>${counted ? fmt(c.score)+' 分' : reason}</dd></div>`;
      (counted ? included : excluded).push(entry);
    }
    return (included.length ? `<dl class="mean-parts" aria-label="计入均分的课程">${included.join('')}</dl>` : '') +
      (excluded.length ? `<div class="mean-skip">
        <h3>未计入的课程（${excluded.length} 门）</h3>
        <dl class="mean-parts" aria-label="未计入均分的课程">${excluded.join('')}</dl>
      </div>` : '');
  }

  // Apply the same inclusion and rounding rules to the whole transcript and search results.
  function numericSummary(items) {
    let count=0, zeros=0, sum=0;
    for (const item of items) {
      if (!countsForMean(item)) continue;
      count++;
      sum+=tenths(item.score);
      if (item.score===0) zeros++;
    }
    return {count,zeros,sum,displayed:mean(sum,count)};
  }

  function studentStrip(items, active) {
    const pub=items.filter(c=>c.publishStatus==='PUBLISHED');
    const {count,zeros,sum,displayed}=numericSummary(pub);
    const included=count ? `${count} 门计入${zeros ? '，含 '+zeros+' 门零分' : ''}` : '暂无可计分课程';
    const equation=count ? `<p class="mean-equation">${fmt(sum/10)} ÷ ${count} ${sum%count ? '≈' : '='} ${displayed} 分</p>` : '';
    const guide=`<details class="mean-guide">
      <summary>均分计算<span>${included}</span></summary>
      ${equation}
      <p>按全部课程计算，每门课权重相同，保留一位小数。已公布的 0 分也计入均分。</p>
      ${meanBreakdown(items)}
    </details>`;
    const heading = '<section class="study-summary" aria-label="全部课程统计">' +
      '<p class="summary-scope" hidden>全部课程统计 · 不随筛选变化</p>';
    if (Store.me.coreTeaching) {
      return `${heading}<dl class="folio-stats">
        <div class="metric"><dt>在读课程</dt><dd>${items.length}</dd></div>
        <div class="metric"><dt>已公布</dt><dd>${pub.length}</dd></div>
        <div class="metric"><dt>已公布均分</dt><dd>${displayed}</dd></div>
      </dl>${guide}</section>`;
    }
    return `${heading}
      <dl class="folio-stats">
        <div class="metric"><dt><a class="metric-link" href="#/student/grades" aria-label="查看全部在读课程，共 ${items.length} 门">在读课程</a></dt><dd>${items.length}</dd></div>
        <div class="metric"><dt><a class="metric-link" href="${active==='PUBLISHED'?'#/student/grades':'#/student/grades?status=PUBLISHED'}"
          ${active==='PUBLISHED'?'aria-current="true"':''} aria-label="${active==='PUBLISHED'?'清除已公布筛选':'查看已公布课程'}，共 ${pub.length} 门">已公布</a></dt><dd>${pub.length}</dd></div>
        <div class="metric" title="已公布成绩按课程等权计算"><dt><a class="metric-link" href="#/student/report" aria-label="已公布均分，查看各科分数与评语">已公布均分</a></dt><dd>${displayed}</dd></div>
      </dl>${guide}${Insights.student(items)}</section>`;
  }

  async function transcript(retry=false) {
    const token = Store.token, hash = routeHash();
    app.innerHTML = shell({activeKey:'grades',topTitle:'个人成绩单',
      body:`<div id="report-host" aria-busy="true">${skeletonRows(3)}</div>`});
    bindShell();
    const host = document.getElementById('report-host');
    const current = () => host.isConnected && routeHash() === hash && token === Store.token;
    try {
      const [me, data] = await Promise.all([api('GET','/api/student/me'), api('GET','/api/student/courses')]);
      if (!current()) return;
      StudentCatalog.checkProfile(me);
      const pub = StudentCatalog.requireFullCourses(data).filter(c => c.publishStatus === 'PUBLISHED');
      host.removeAttribute('aria-busy');
      host.innerHTML = `<div class="report-actions"><a href="${esc(Daybook.state().gradesRoute || '#/student/grades')}">返回我的成绩</a>${pub.length ? '<button class="btn" id="print-report">打印成绩单</button>' : ''}</div><article id="transcript" class="transcript"><header><span class="folio-kicker">学生学业记录</span><h1>个人成绩单</h1><p>${esc(me.name)} <span>／</span> ${esc(me.sno)} <span>／</span> ${esc(me.className || me.classLabel)}</p></header>${pub.length ? `<table><caption>已公布课程 · ${pub.length} 门</caption><thead><tr><th scope="col">课程 / 代码</th><th scope="col">分数</th><th scope="col">结果</th><th scope="col">教师评语</th></tr></thead><tbody>${pub.map(c => `<tr><th scope="row">${esc(c.name)}<small>${esc(c.code)}</small></th><td class="score-num">${c.score == null ? '—' : fmt(c.score)}</td><td>${esc(c.statusLabel)}</td><td>${esc(c.feedback || '暂无评语')}</td></tr>`).join('')}</tbody></table>` : '<p class="folio-blank">尚无已公布成绩</p>'}<footer><span>仅列入本人已公布成绩</span><span>生成于 ${esc(nowText())}</span></footer></article>`;
      River.mount(host.querySelector('.transcript header'), 1);
      const print = host.querySelector('#print-report'); if (print) print.onclick = () => window.print();
      if (retry) StudentCatalog.focusReadTarget(host.querySelector('h1'));
    } catch (e) {
      if (!current()) return;
      host.removeAttribute('aria-busy');
      StudentCatalog.readFailure(host,e,'retry-report',()=>transcript(true));
    }
  }

  async function exportSheet(btn, course, group) {
    btn.disabled = true;
    try {
      const blob = await api('GET', `/api/teacher/courses/${encodeURIComponent(course)}/scoresheets/${encodeURIComponent(group)}/export`, undefined, true);
      if (!btn.isConnected) return;
      const url = URL.createObjectURL(blob), a = document.createElement('a');
      a.href=url; a.download=`成绩-${course}-${group}.csv`; document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 10000);
    } catch (e) { if (btn.isConnected) toast('未能导出：' + e.message,true); }
    finally { btn.disabled=false; }
  }

  function noteEditor(row, course, group, refresh) {
    const d = document.createElement('dialog'); d.className='note-dialog'; d.setAttribute('aria-labelledby','note-title');
    d.innerHTML=`<form><span class="folio-kicker">已公布成绩 · ${esc(row.sno)}</span><h2 id="note-title">${esc(row.name)}的评语</h2><label for="note-text">给学生的评语</label><textarea id="note-text" required maxlength="240" rows="5">${esc(row.feedback || '')}</textarea><p class="note-hint">仅该学生可见；修改评语不改变分数。</p><p id="note-error" role="alert"></p><div class="actions"><button type="button" class="btn ghost" data-close>取消</button><button class="btn" type="submit">保存评语</button></div></form>`;
    app.append(d); d.addEventListener('close', () => d.remove(), {once:true});
    const form=d.querySelector('form'), save=form.querySelector('[type=submit]'), text=form.querySelector('textarea');
    const cancel = form.querySelector('[data-close]');
    cancel.onclick = async () => {
      if (!noteDirty() || await confirmAction('评语还未保存。放弃修改？')) d.close();
    };
    d.oncancel = event => { event.preventDefault(); cancel.click(); };
    save.setAttribute('aria-live', 'polite');
    const error = d.querySelector('#note-error'), sheetUrl = `/api/teacher/courses/${encodeURIComponent(course)}/scoresheets/${encodeURIComponent(group)}`;
    const reload = document.createElement('button');
    reload.type = 'button'; reload.className = 'btn ghost'; reload.textContent = '查看最新评语'; reload.hidden = true;
    error.after(reload);
    let version = row.feedbackVersion;
    reload.onclick = async () => {
      reload.disabled = true;
      try {
        const sheet = await api('GET', sheetUrl + '?q=' + encodeURIComponent(row.sno));
        const latest = sheet.scores.find(s => s.studentId === row.studentId);
        if (!latest) throw new Error('找不到这名学生的成绩，请重新打开成绩单。');
        version = latest.feedbackVersion;
        error.textContent = `最新评语：${latest.feedback || '暂无评语'}。你的输入仍在上方，请核对后保存。`;
        reload.hidden = true; save.disabled = false; text.focus();
      } catch (e) { error.textContent = e.message; }
      finally { reload.disabled = false; }
    };
    form.onsubmit = async event => {
      event.preventDefault();
      if (save.disabled) return;
      d.setAttribute('data-writing', '');
      text.readOnly = cancel.disabled = save.disabled = true;
      error.textContent = '';
      save.textContent = '保存中…';
      try {
        await api('PUT', sheetUrl + '/feedback/' + encodeURIComponent(row.studentId), {note:text.value, version});
      } catch (e) {
        if (!d.isConnected) return;
        d.removeAttribute('data-writing');
        text.readOnly = cancel.disabled = false;
        save.textContent = '保存评语';
        save.disabled = e.error === 'STALE_FEEDBACK';
        reload.hidden = !save.disabled;
        error.textContent = e.message;
        text.focus();
        return;
      }
      if (!d.isConnected) return;
      d.close();
      toast('评语已保存');
      const position = ScoreEditor.position();
      if (await refresh()) {
        ScoreEditor.resume(position, []);
        const opener = [...app.querySelectorAll('[data-note]')].find(b => b.dataset.note === row.studentId);
        const detail = opener?.closest('tr').querySelector('.expand-score');
        if (detail?.offsetWidth) detail.setAttribute('aria-expanded','true');
        opener?.focus({preventScroll:true});
        opener?.scrollIntoView({block:'nearest'});
      }
    };
    d.showModal(); text.focus();
  }
  function noteDirty() {
    const note = app.querySelector('.note-dialog[open] #note-text');
    return !!note && note.value !== note.defaultValue;
  }
  return {board,studentStrip,numericSummary,transcript,exportSheet,noteEditor,noteDirty,distribution,tenths,mean};
})();
