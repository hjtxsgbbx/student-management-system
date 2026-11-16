/* ============================================================
   前端原型 · 外壳与视图
   页面：登录 / 教师看板 / 我的课程 / 课程工作台 / 学生我的课程与成绩
   设计依据：系统页面设计详情/pages/*.md（含三态与六组不许合并的语义）
   ============================================================ */

const app = document.getElementById('app');

/* ---------------- 外壳 ---------------- */

function shell(opts) {
  const nav = (Store.me && Store.me.navigation) || [];
  let navHtml = nav.map(n => {
    const icon = ICON[n.key] || ICON.courses;
    const to = n.to.replace('/teacher/courses', '#/teacher/courses')
      .replace('/teacher/classes', '#/teacher/classes')
      .replace('/teacher/dashboard', '#/teacher/dashboard')
      .replace('/student/grades', '#/student/grades');
    const active = opts.activeKey === n.key ? ' active' : '';
    return `<button class="nav-item${active}" title="${esc(n.label)}" data-nav="${esc(to)}">${icon}</button>`;
  }).join('');

  // 教师落点「我的看板」不在服务端 navigation 里（那里只有两项业务入口），
  // 但它是登录落点，必须在轨道上有一个可回去的位置。
  if (Store.me && Store.me.role === 'TEACHER') {
    const dashActive = opts.activeKey === 'dashboard' ? ' active' : '';
    navHtml = `<button class="nav-item${dashActive}" title="我的看板" aria-label="我的看板" data-nav="#/teacher/dashboard">${ICON.dashboard}</button>` + navHtml;
  }

  const me = Store.me;
  const sub = me ? (me.department || '') : '';

  return `
  <div class="shell">
    <div class="rail">
      <div class="logo">学</div>
      ${navHtml}
      <div class="spacer"></div>
      <button class="nav-item" title="退出登录" aria-label="退出登录" data-logout="1">${ICON.logout}</button>
    </div>
    <div class="side">
      <h2>${esc(opts.sideTitle || '')}</h2>
      ${opts.sideHtml || ''}
      <div class="spacer"></div>
      <div class="userbar">
        <div class="avatar">${esc(initialOf(me && me.name))}</div>
        <div class="who">
          <b>${esc(me ? me.name : '')}</b>
          <span>${me && me.role === 'TEACHER' ? '教师' : '学生'}${sub ? ' · ' + esc(sub) : ''}</span>
        </div>
      </div>
    </div>
    <div class="content">
      <div class="topbar">
        <div class="icon-brick">${opts.topIcon || ICON.courses}</div>
        <div>
          <div class="title">${esc(opts.topTitle || '')}</div>
          ${opts.topMeta ? `<div class="meta">${esc(opts.topMeta)}</div>` : ''}
        </div>
        <div class="spacer"></div>
        ${opts.topRight || ''}
      </div>
      <div class="body">${opts.body || ''}</div>
      ${opts.footLeft || opts.footRight ? `
        <div class="footbar">
          ${opts.footLeft || ''}
          <div class="spacer"></div>
          <span class="${opts.footRight && opts.footRight.indexOf('<') === -1 ? 'updated' : ''}">${opts.footRight || ''}</span>
        </div>` : ''}
    </div>
  </div>`;
}

function bindShell() {
  document.querySelectorAll('[data-nav]').forEach(btn => {
    btn.addEventListener('click', () => go(btn.getAttribute('data-nav')));
  });
  const out = document.querySelector('[data-logout]');
  if (out) out.addEventListener('click', async () => {
    try { await api('POST', '/api/auth/logout'); } catch (e) { /* 退出失败也回登录页 */ }
    Store.reset();
    stuCache = null;
    go('#/login');
  });
}

/* ---------------- 通用状态 ---------------- */

function skeletonRows(n) {
  return Array.from({ length: n }).map(() => `
    <div class="sk-row">
      <div class="sk circle"></div>
      <div class="sk w200"></div>
      <div class="sk grow"></div>
      <div class="sk w40"></div>
      <div class="sk w40"></div>
    </div>`).join('');
}

/** 空态：必须给出路（空结果 / 搜索无匹配两种语气） */
function emptyState(o) {
  const tone = o.tone === 'search' ? 'var(--pri)' : 'var(--pri)';
  const icon = o.icon || ICON.book;
  return `
  <div class="empty">
    <div class="brick" style="color:${tone}">${icon}</div>
    <h4>${esc(o.title)}</h4>
    <p>${o.desc || ''}</p>
    ${o.action ? `<button class="btn" id="${o.actionId}">${esc(o.action)}</button>` : ''}
  </div>`;
}

/** 失败态：错误码 + 请求号 + 重试（与「没有数据」必须区分） */
function errorState(err, retryActionId) {
  const reqId = 'req-' + Math.random().toString(36).slice(2, 8);
  return `
  <div class="empty">
    <div class="brick" style="color:var(--bad-fg)">${ICON.alert}</div>
    <h4>读取失败</h4>
    <p>${esc(err.message || '服务暂时不可用')}<br>
       <span class="err-code">${esc(err.error || 'INTERNAL_ERROR')} · ${reqId} · 数据没有丢失</span></p>
    <button class="btn" id="${retryActionId}">重试</button>
  </div>`;
}

/* ---------------- 登录 ---------------- */


/** 学生自助注册（E1-3）：只能给教师已建好的名单补账号，不能凭空造人。 */
function renderRegister() {
  app.innerHTML = `
  <div class="login-wrap">
    <div class="login-card" style="width:560px">
      <div class="login-right" style="width:100%;flex:1;padding:34px 36px">
        <h2>学生注册</h2>
        <div class="sub">凭学号与姓名注册；学号必须已在教师录入的名单中</div>
        <div id="reg-err"></div>
        <div class="field">
          <label for="reg-sno">学号</label>
          <input class="input" id="reg-sno" autocomplete="username" placeholder="如 2026010408">
        </div>
        <div class="field">
          <label for="reg-name">姓名</label>
          <input class="input" id="reg-name" placeholder="与名单一致的姓名">
        </div>
        <div class="field">
          <label for="reg-pwd">口令</label>
          <input class="input" id="reg-pwd" type="password" autocomplete="new-password" placeholder="至少 6 位">
        </div>
        <div class="field">
          <label for="reg-pwd2">确认口令</label>
          <input class="input" id="reg-pwd2" type="password" autocomplete="new-password" placeholder="再输一次">
        </div>
        <button class="btn" id="reg-btn">注册并登录</button>
        <div style="margin-top:14px;font-size:12.5px;text-align:center">
          <a href="#/login" style="color:var(--pri);font-weight:600;text-decoration:none">← 返回登录</a>
        </div>
        <div class="foot">注册不会新建学生档案：学号必须已在教师维护的名单中，且姓名需与名单一致。忘记口令请联系任课教师重置。</div>
      </div>
    </div>
  </div>`;

  const snoEl = document.getElementById('reg-sno');
  const nameEl = document.getElementById('reg-name');
  const pwdEl = document.getElementById('reg-pwd');
  const pwd2El = document.getElementById('reg-pwd2');
  const btn = document.getElementById('reg-btn');
  const errBox = document.getElementById('reg-err');

  const fail = (msg, el) => {
    if (el) el.classList.add('invalid');
    errBox.innerHTML = `<div class="login-err">${ICON.alert}<div>${esc(msg)}</div></div>`;
  };

  async function submit() {
    errBox.innerHTML = '';
    [snoEl, nameEl, pwdEl, pwd2El].forEach(el => el.classList.remove('invalid'));

    const sno = snoEl.value.trim();
    const name = nameEl.value.trim();
    const password = pwdEl.value;
    if (!sno) return fail('学号不能为空', snoEl);
    if (!name) return fail('姓名不能为空', nameEl);
    if (password.length < 6) return fail('口令至少 6 位', pwdEl);
    if (password !== pwd2El.value) return fail('两次输入的口令不一致', pwd2El);

    btn.disabled = true;
    btn.textContent = '注册中…';
    try {
      const res = await api('POST', '/api/auth/register', { sno, name, password });
      Store.setToken(res.token);
      Store.me = await api('GET', '/api/me');
      stuCache = null;
      go(res.redirectTo === '/teacher/dashboard' ? '#/teacher/dashboard' : '#/student/grades');
    } catch (e) {
      btn.disabled = false;
      btn.textContent = '注册并登录';
      const fe = (e.fieldErrors || [])[0];
      if (fe && fe.field === 'sno') { snoEl.classList.add('invalid'); snoEl.focus(); }
      if (fe && fe.field === 'name') { nameEl.classList.add('invalid'); nameEl.focus(); }
      if (fe && fe.field === 'password') { pwdEl.classList.add('invalid'); pwdEl.focus(); }
      if (e.error === 'ALREADY_REGISTERED') { snoEl.classList.add('invalid'); snoEl.focus(); }
      if (e.error === 'NOT_IN_ROSTER') { snoEl.classList.add('invalid'); snoEl.focus(); }
      fail(e.message || '注册失败', null);
    }
  }

  btn.addEventListener('click', submit);
  [snoEl, nameEl, pwdEl].forEach((el, i, arr) => {
    el.addEventListener('keydown', ev => {
      if (ev.key === 'Enter') { (arr[i + 1] || pwd2El).focus(); }
    });
  });
  pwd2El.addEventListener('keydown', ev => { if (ev.key === 'Enter') submit(); });
  snoEl.focus();
}

function renderLogin() {
  const expired = Store.routeState && Store.routeState.expired;
  Store.routeState = null;

  app.innerHTML = `
  <div class="login-wrap">
    <div class="login-card">
      <div class="login-left">
        <div class="mark">学</div>
        <h1>成绩管理系统</h1>
        <div class="sub">教师建课、整班录入、最终确认；学生查看本人在读课程与成绩。<br>权限由服务器按凭据判定，界面只显示你获准访问的数据。</div>
        <div class="tiles">
          <div class="tile">
            <div class="dot" style="background:#E7F2E7">${ICON.directory}</div>
            <b>班级与学生目录</b><span>全体教师共同维护的共享目录</span>
          </div>
          <div class="tile">
            <div class="dot" style="background:#F1F2E0">${ICON.grades}</div>
            <b>整班录入</b><span>按加入时班级分组逐张成绩单</span>
          </div>
          <div class="tile">
            <div class="dot" style="background:#FBEFE0">${ICON.lock}</div>
            <b>状态分档</b><span>未录入 / 未公布 / 未通过 三者不混</span>
          </div>
          <div class="tile">
            <div class="dot" style="background:#F6ECE4">${ICON.users}</div>
            <b>视角隔离</b><span>教师与学生看到的不是同一份数据</span>
          </div>
        </div>
      </div>
      <div class="login-right">
        <h2>登录</h2>
        <div class="sub">使用教学环境分配给你的登录名</div>
        <div id="login-err"></div>
        <div class="field">
          <label for="loginName">登录名</label>
          <input class="input" id="loginName" autocomplete="username" placeholder="如 teacher01">
        </div>
        <div class="field">
          <label for="password">口令</label>
          <input class="input" id="password" type="password" autocomplete="current-password" placeholder="如 123456">
        </div>
        <button class="btn" id="login-btn">登录</button>
        <div style="display:flex;gap:8px;margin-top:10px">
          <button class="btn ghost" id="fill-teacher" style="flex:1;height:32px;font-size:12.5px;font-weight:400">填入教师演示账号</button>
          <button class="btn ghost" id="fill-student" style="flex:1;height:32px;font-size:12.5px;font-weight:400">填入学生演示账号</button>
        </div>
        <div style="margin-top:14px;font-size:12.5px;color:var(--ink-3);text-align:center">
          学生第一次使用？<a href="#/register" style="color:var(--pri);font-weight:600;text-decoration:none">凭学号注册</a>
        </div>
        <div class="foot">教师账号由教学环境预置；学生账号由教师创建，或由学生凭学号+姓名自行注册。</div>
      </div>
    </div>
  </div>`;

  const nameEl = document.getElementById('loginName');
  const passEl = document.getElementById('password');
  const btn = document.getElementById('login-btn');
  const errBox = document.getElementById('login-err');

  if (expired) {
    errBox.innerHTML = `<div class="login-err">${ICON.clock}<div>登录已过期，请重新登录</div></div>`;
  }

  async function submit() {
    errBox.innerHTML = '';
    nameEl.classList.remove('invalid');
    passEl.classList.remove('invalid');

    const loginName = nameEl.value.trim();
    const password = passEl.value;
    if (!loginName) { nameEl.classList.add('invalid'); errBox.innerHTML = fieldErr('登录名不能为空'); return; }
    if (!password) { passEl.classList.add('invalid'); errBox.innerHTML = fieldErr('口令不能为空'); return; }

    btn.disabled = true;
    btn.textContent = '登录中…';
    try {
      const res = await api('POST', '/api/auth/login', { loginName, password });
      Store.setToken(res.token);
      Store.me = await api('GET', '/api/me');
      stuCache = null;
      go(res.redirectTo === '/student/grades' ? '#/student/grades' : '#/teacher/dashboard');
    } catch (e) {
      btn.disabled = false;
      btn.textContent = '登录';
      if (e.error === 'BAD_CREDENTIALS') {
        // 口令字段清空、登录名保留（P1-03）
        passEl.value = '';
        passEl.classList.add('invalid');
        errBox.innerHTML = `<div class="login-err">${ICON.alert}<div>登录名或口令不正确</div></div>`;
        passEl.focus();
      } else {
        errBox.innerHTML = `<div class="login-err">${ICON.alert}<div>${esc(e.message)}</div></div>`;
      }
    }
  }

  function fieldErr(msg) {
    return `<div class="login-err">${ICON.alert}<div>${esc(msg)}</div></div>`;
  }

  btn.addEventListener('click', submit);
  passEl.addEventListener('keydown', e => { if (e.key === 'Enter') submit(); });
  nameEl.addEventListener('keydown', e => { if (e.key === 'Enter') passEl.focus(); });

  // 现场演示用：一键填入固定教学凭据，避免当众敲密码
  document.getElementById('fill-teacher').addEventListener('click', () => {
    nameEl.value = 'teacher01';
    passEl.value = '123456';
    passEl.focus();
  });
  document.getElementById('fill-student').addEventListener('click', () => {
    nameEl.value = 's2026010101';
    passEl.value = '123456';
    passEl.focus();
  });

  nameEl.focus();
}

/* ---------------- 教师看板（只做导航） ---------------- */

function renderTeacherDashboard() {
  const me = Store.me;
  const nav = me.navigation || [];

  const cards = nav.map(n => `
    <button class="panel clickable" style="padding:22px;text-align:left;border:1px solid var(--card-line);background:#fff"
            data-nav="${esc(n.to.replace('/teacher/courses', '#/teacher/courses').replace('/teacher/classes', '#/teacher/classes'))}">
      <div class="badge ${badgeClass(n.key)}" style="width:44px;height:44px;margin-bottom:14px">${ICON[n.key] || ICON.book}</div>
      <div style="font-size:15px;font-weight:700;margin-bottom:6px">${esc(n.label)}</div>
      <div class="muted" style="line-height:1.7">${esc((n.carriesStories || []).join(' · '))}</div>
      <div style="color:var(--pri);font-weight:600;font-size:13px;margin-top:14px">进入 ›</div>
    </button>`).join('');

  app.innerHTML = shell({
    activeKey: 'dashboard',
    sideTitle: '概览',
    sideHtml: `
      <div class="side-row active"><span class="grow">看板总览</span></div>
      <h2>快捷入口</h2>
      ${nav.map(n => `<button class="side-row" data-nav="${esc(n.to.replace('/teacher/courses', '#/teacher/courses').replace('/teacher/classes', '#/teacher/classes'))}">
        <span class="grow">${esc(n.label)}</span></button>`).join('')}`,
    topIcon: ICON.dashboard,
    topTitle: '我的看板',
    topMeta: `${me.name} · 教师 · ${me.loginName}`,
    topRight: '<span class="chip info">教师</span>',
    body: `
      <div style="margin-bottom:18px">
        <div style="font-size:19px;font-weight:700;margin-bottom:6px">欢迎回来，${esc(me.name)}</div>
        <div class="muted">两条路并列：管理本人课程，或维护共享的班级与学生目录。</div>
      </div>
      <div style="display:grid;grid-template-columns:1fr 1fr;gap:24px;margin-bottom:22px">${cards}</div>
      <div class="panel" style="padding:18px 20px">
        <div style="font-size:12px;color:var(--ink-3);margin-bottom:12px">账号与身份</div>
        <div style="display:grid;grid-template-columns:repeat(4,1fr);gap:16px">
          <div><div class="muted">登录名</div><div class="mono">${esc(me.loginName)}</div></div>
          <div><div class="muted">姓名</div><div>${esc(me.name)}</div></div>
          <div><div class="muted">角色</div><div>教师</div></div>
          <div><div class="muted">所属</div><div>${esc(me.department || '—')}</div></div>
        </div>
      </div>
      <div class="notice" style="margin-top:18px">
        <div><b>为什么只看到这些？</b><br>
        导航项由服务端按当前身份下发；教师只见本人创建的课程，班级目录是全体教师共享的。
        <span class="muted">BR02 权限隔离 · BR05 班级快照</span></div>
      </div>`,
    footRight: '数据更新于 ' + nowText()
  });
  bindShell();
}

/* ---------------- 我的课程（P3） ---------------- */

async function renderCourses() {
  app.innerHTML = shell({
    activeKey: 'courses',
    sideTitle: '我的课程',
    sideHtml: skeletonRows(3),
    topIcon: ICON.courses,
    topTitle: '全部课程',
    topMeta: '加载中…',
    body: skeletonRows(4),
    footRight: '加载中…'
  });
  bindShell();

  let data;
  try {
    data = await api('GET', '/api/teacher/courses');
  } catch (e) {
    renderCoursesError(e);
    return;
  }

  const items = data.items || [];
  const sum = items.reduce((a, c) => ({
    s: a.s + c.stats.totalStudents,
    n: a.n + c.stats.notRecorded,
    f: a.f + c.stats.failed
  }), { s: 0, n: 0, f: 0 });

  const rows = items.map(c => `
    <tr class="row-hover clickable" data-course="${esc(c.courseId)}">
      <td style="width:52px"><div class="badge ${badgeClass(c.courseId)}">${esc((c.name || '').slice(0, 1))}</div></td>
      <td>
        <div style="font-weight:600;margin-bottom:3px">${esc(c.name)}</div>
        <div class="muted"><span class="mono">${esc(c.code)}</span> · ${c.stats.totalStudents} 名学生${
          c.stats.notRecorded > 0 ? ` · <span style="color:var(--warn-fg)">${c.stats.notRecorded} 项未录入</span>` : ''
        }</div>
      </td>
      <td class="num" style="width:80px">${c.stats.totalStudents}</td>
      <td class="num" style="width:90px">${c.stats.notRecorded}</td>
      <td class="num" style="width:90px">${c.stats.failed}</td>
      <td style="width:70px;text-align:right">
        <button class="btn text danger" data-del="${esc(c.courseId)}" data-name="${esc(c.name)}" data-code="${esc(c.code)}">删除</button>
      </td>
    </tr>`).join('');

  const bodyHtml = items.length === 0
    ? emptyState({
        icon: ICON.book, title: '还没有课程',
        desc: '你还没有创建任何课程。课程创建后才能加入成员并录入成绩。',
        action: '新建课程', actionId: 'new-course'
      })
    : `
      <div class="stats">
        <div class="stat-card info"><div class="label">学生总数</div><div class="value">${sum.s}</div><div class="note">按课程实际成员计</div></div>
        <div class="stat-card warn"><div class="label">未录入总数</div><div class="value">${sum.n}</div><div class="note">分数为空的成员数</div></div>
        <div class="stat-card bad"><div class="label">不及格总数</div><div class="value">${sum.f}</div><div class="note">已填且低于 60 分（含草稿）</div></div>
      </div>
      <div class="panel">
        <div class="panel-head">
          <h3>全部课程</h3>
          <span class="hint">${items.length} 门课程 · ${sum.s} 名学生</span>
        </div>
        <table>
          <thead><tr>
            <th></th><th>课程</th>
            <th class="num">学生</th><th class="num">未录入</th><th class="num">不及格</th>
            <th></th>
          </tr></thead>
          <tbody>${rows}</tbody>
        </table>
      </div>`;

  app.innerHTML = shell({
    activeKey: 'courses',
    sideTitle: '我的课程',
    sideHtml: items.map(c => `
      <button class="side-row" data-course="${esc(c.courseId)}">
        <span class="badge ${badgeClass(c.courseId)}" style="width:22px;height:22px;flex:0 0 22px;font-size:10px">${esc((c.name || '').slice(0, 1))}</span>
        <span class="grow">${esc(c.name)}</span>
      </button>`).join('') +
      `<h2>快捷入口</h2><button class="side-row" id="new-course-side"><span class="grow">＋ 新建课程</span></button>`,
    topIcon: ICON.courses,
    topTitle: '全部课程',
    topMeta: `${items.length} 门课程 · ${sum.s} 名学生`,
    topRight: `<button class="btn" id="new-course">＋ 新建课程</button>`,
    body: bodyHtml,
    footLeft: `<span>${items.length} 门课程</span><span>${sum.s} 名学生</span>
      <span style="color:var(--warn-fg)">${sum.n} 项未录入</span>
      <span style="color:var(--bad-fg)">${sum.f} 项不及格</span>`,
    footRight: '数据更新于 ' + nowText()
  });
  bindShell();

  document.querySelectorAll('[data-course]').forEach(el => {
    el.addEventListener('click', () => go('#/teacher/courses/' + el.getAttribute('data-course')));
  });

  const openNew = () => openCreateCourse();
  const nb = document.getElementById('new-course');
  if (nb) nb.addEventListener('click', openNew);
  const nbs = document.getElementById('new-course-side');
  if (nbs) nbs.addEventListener('click', openNew);

  document.querySelectorAll('[data-del]').forEach(btn => {
    btn.addEventListener('click', ev => {
      ev.stopPropagation(); // 行内删除要阻止冒泡，否则会进工作台
      confirmDeleteCourse(btn.getAttribute('data-del'), btn.getAttribute('data-name'), btn.getAttribute('data-code'));
    });
  });
}

function renderCoursesError(err) {
  app.innerHTML = shell({
    activeKey: 'courses',
    sideTitle: '我的课程',
    sideHtml: '',
    topIcon: ICON.courses, topTitle: '全部课程',
    body: errorState(err, 'retry-courses'),
    footRight: '读取失败'
  });
  bindShell();
  document.getElementById('retry-courses').addEventListener('click', () => renderCourses());
}

function openCreateCourse() {
  const mask = document.createElement('div');
  mask.className = 'modal-mask';
  mask.innerHTML = `
    <div class="modal">
      <h3>新建课程</h3>
      <div class="sub">课程代码与名称创建后不可修改（BR07）</div>
      <div class="field">
        <label for="c-code">课程代码</label>
        <input class="input" id="c-code" placeholder="2—20 位大写字母、数字或短横线，如 NET-401">
        <div class="err" id="c-code-err" style="display:none"></div>
      </div>
      <div class="field">
        <label for="c-name">课程名称</label>
        <input class="input" id="c-name" placeholder="如 计算机网络基础">
        <div class="err" id="c-name-err" style="display:none"></div>
      </div>
      <div class="actions">
        <button class="btn ghost" id="c-cancel">取消</button>
        <button class="btn" id="c-submit">创建</button>
      </div>
    </div>`;
  document.body.appendChild(mask);

  // 关闭：支持 Esc（WCAG 2.1.2 不能把键盘困在弹窗里），并把焦点还给触发元素
  const trigger = document.activeElement;
  const onKey = ev => { if (ev.key === 'Escape') { ev.preventDefault(); close(); } };
  const close = () => {
    document.removeEventListener('keydown', onKey);
    mask.remove();
    if (trigger && typeof trigger.focus === 'function') trigger.focus();
  };
  document.addEventListener('keydown', onKey);
  mask.querySelector('#c-cancel').addEventListener('click', close);
  mask.addEventListener('click', e => { if (e.target === mask) close(); });

  const codeEl = mask.querySelector('#c-code');
  const nameEl = mask.querySelector('#c-name');
  const codeErr = mask.querySelector('#c-code-err');
  const nameErr = mask.querySelector('#c-name-err');
  const submit = mask.querySelector('#c-submit');

  // 输入时实时提示格式（提交后仍以服务端为准）
  codeEl.addEventListener('input', () => {
    const v = codeEl.value.trim();
    const ok = /^[A-Z0-9-]{2,20}$/.test(v);
    codeEl.classList.toggle('invalid', v.length > 0 && !ok);
    if (v.length > 0 && !ok) {
      codeErr.style.display = 'block';
      codeErr.textContent = '需为 2—20 位大写字母、数字或短横线';
    } else {
      codeErr.style.display = 'none';
    }
  });

  submit.addEventListener('click', async () => {
    codeErr.style.display = 'none';
    nameErr.style.display = 'none';
    codeEl.classList.remove('invalid');
    nameEl.classList.remove('invalid');
    submit.disabled = true;
    try {
      await api('POST', '/api/teacher/courses', {
        code: codeEl.value.trim(), name: nameEl.value
      });
      close();
      toast('课程已创建');
      renderCourses();
    } catch (e) {
      submit.disabled = false;
      const errs = (e.body && e.body.fieldErrors) || [];
      if (errs.length === 0) { toast(e.message, true); return; }
      // 字段级错误回到字段上，弹窗不关闭
      errs.forEach(fe => {
        if (fe.field === 'code') {
          codeEl.classList.add('invalid');
          codeErr.style.display = 'block';
          codeErr.textContent = fe.reason;
        } else if (fe.field === 'name') {
          nameEl.classList.add('invalid');
          nameErr.style.display = 'block';
          nameErr.textContent = fe.reason;
        }
      });
    }
  });
  codeEl.focus();
}

function confirmDeleteCourse(courseId, name, code) {
  const mask = document.createElement('div');
  mask.className = 'modal-mask';
  mask.innerHTML = `
    <div class="modal">
      <h3>删除课程</h3>
      <div class="sub">将删除 <b>${esc(name)}</b>（<span class="mono">${esc(code)}</span>）。此操作不可恢复。</div>
      <div id="del-err"></div>
      <div class="actions">
        <button class="btn ghost" id="d-cancel">取消</button>
        <button class="btn" id="d-ok" style="background:var(--bad-fg)">确认删除</button>
      </div>
    </div>`;
  document.body.appendChild(mask);
  const close = () => mask.remove();
  mask.querySelector('#d-cancel').addEventListener('click', close);
  mask.addEventListener('click', e => { if (e.target === mask) close(); });

  mask.querySelector('#d-ok').addEventListener('click', async () => {
    try {
      await api('DELETE', '/api/teacher/courses/' + encodeURIComponent(courseId));
      close();
      toast('课程已删除');
      renderCourses();
    } catch (e) {
      if (e.error === 'HAS_MEMBERS') {
        const r = e.body.relation || {};
        mask.querySelector('#del-err').innerHTML = `
          <div class="notice bad" style="margin:0">
            <div><b>${esc(e.message)}</b><br>
            成员 ${r.memberCount} 人 · 已有草稿成绩 ${r.membersWithDraftScore} 人 · 成绩记录 ${r.scoreRecordCount} 条<br>
            <span class="muted">只要有成员就不能删除，「还没录成绩」不构成理由（BR06）。课程数据未改变。</span></div>
          </div>`;
      } else {
        mask.querySelector('#del-err').innerHTML = `<div class="notice bad" style="margin:0">${esc(e.message)}</div>`;
      }
    }
  });
}

/* ---------------- 课程工作台（P5） ---------------- */

const ws = { courseId: null, data: null, groupId: null, sheet: null, draft: {}, locked: false, tab: 'scores' };

async function renderWorkspace(courseId) {
  ws.courseId = courseId;
  ws.tab = ws.tab || 'scores';

  app.innerHTML = shell({
    activeKey: 'courses', sideTitle: '课程工作台', sideHtml: skeletonRows(2),
    topIcon: ICON.courses, topTitle: '课程工作台',
    body: skeletonRows(4)
  });
  bindShell();

  try {
    ws.data = await api('GET', `/api/teacher/courses/${encodeURIComponent(courseId)}/members`);
  } catch (e) {
    app.innerHTML = shell({
      activeKey: 'courses', sideTitle: '课程工作台', sideHtml: '',
      topIcon: ICON.courses, topTitle: '课程工作台',
      body: errorState(e, 'retry-ws')
    });
    bindShell();
    document.getElementById('retry-ws').addEventListener('click', () => renderWorkspace(courseId));
    return;
  }

  const groups = ws.data.groups || [];
  if (groups.length === 0) {
    renderWorkspaceEmpty();
    return;
  }
  if (!ws.groupId || !groups.some(g => g.groupId === ws.groupId)) {
    ws.groupId = groups[0].groupId;
  }
  if (ws.tab === 'scores') await loadSheet();
  else renderMembersTab();
}

function renderWorkspaceEmpty() {
  const d = ws.data;
  app.innerHTML = shell({
    activeKey: 'courses', sideTitle: '课程工作台', sideHtml: '',
    topIcon: ICON.courses, topTitle: d.name,
    topMeta: `${d.code} · 0 名成员`,
    body: emptyState({
      icon: ICON.users, title: '这门课还没有成员',
      desc: '成员由「按班批量加入」建立分组；加入时的班级会作为分组快照保留。',
      action: '按班批量加入', actionId: 'bulk-empty'
    })
  });
  bindShell();
  document.getElementById('bulk-empty').addEventListener('click', () => openBulk());
}

async function loadSheet() {
  try {
    ws.sheet = await api('GET',
      `/api/teacher/courses/${encodeURIComponent(ws.courseId)}/scoresheets/${encodeURIComponent(ws.groupId)}`);
  } catch (e) {
    ws.sheet = null;
    renderWorkspaceError(e);
    return;
  }
  ws.locked = !!ws.sheet.locked;
  ws.draft = {};
  (ws.sheet.scores || []).forEach(r => { ws.draft[r.studentId] = r.score === null ? '' : String(r.score); });
  renderScoresTab();
}

function renderWorkspaceError(err) {
  const d = ws.data;
  app.innerHTML = shell({
    activeKey: 'courses', sideTitle: d.name, sideHtml: sideGroupsHtml(d.groups),
    topIcon: ICON.courses, topTitle: d.name, topMeta: `${d.code} · ${d.memberTotal} 名成员`,
    body: errorState(err, 'retry-sheet')
  });
  bindShell();
  bindSideGroups();
  document.getElementById('retry-sheet').addEventListener('click', () => loadSheet());
}

function sideGroupsHtml(groups) {
  return (groups || []).map(g => `
    <button class="side-row ${g.groupId === ws.groupId ? 'active' : ''}" data-group="${esc(g.groupId)}">
      <span class="badge ${badgeClass(g.classId)}" style="width:22px;height:22px;flex:0 0 22px;font-size:10px">${esc(shortLabel(g.className))}</span>
      <span class="grow">${esc(g.className)}</span>
      <span class="meta">${g.memberCount} 人 · ${g.confirmed ? '已确认' : '草稿'}</span>
    </button>`).join('');
}

function bindSideGroups() {
  document.querySelectorAll('[data-group]').forEach(el => {
    el.addEventListener('click', () => {
      const id = el.getAttribute('data-group');
      if (id === ws.groupId) return;
      if (isDirty()) {
        if (!confirm('当前成绩单有未暂存的修改，切换分组会丢失。确定切换吗？')) return;
      }
      ws.groupId = id;
      ws.tab = 'scores';
      renderWorkspace(ws.courseId);
    });
  });
}

function isDirty() {
  if (!ws.sheet || ws.locked) return false;
  return (ws.sheet.scores || []).some(r => {
    const now = ws.draft[r.studentId] === undefined ? '' : String(ws.draft[r.studentId]).trim();
    const orig = r.score === null ? '' : String(r.score);
    return now !== orig;
  });
}

function renderScoresTab() {
  const d = ws.data;
  const sheet = ws.sheet;
  const scores = sheet.scores || [];

  const rows = scores.map(r => {
    const val = ws.draft[r.studentId];
    const empty = val === '' || val === undefined;
    const invalid = !empty && !validScore(val);
    const hasValue = r.score !== null;

    const cell = ws.locked
      ? (hasValue
          ? `<div class="score-box">${esc(fmtScore(r.score))}</div>`
          : `<div class="score-box empty">未录入</div>`)
      : `<input class="score-input${empty ? '' : ' hasvalue'}${invalid ? ' invalid' : ''}" data-student="${esc(r.studentId)}"
             value="${esc(empty ? '' : val)}" placeholder="未录入" inputmode="decimal">`;

    return `
      <tr class="row-hover">
        <td class="mono" style="width:130px">${esc(r.sno)}</td>
        <td>${esc(r.name)}</td>
        <td style="width:180px">${cell}</td>
        <td style="width:110px">${statusChip(hasValue)}</td>
      </tr>`;
  }).join('');

  const notRecorded = scores.filter(r => r.score === null).length;
  const failed = scores.filter(r => r.score !== null && Number(r.score) < 60).length;

  const lockedNotice = ws.locked
    ? `<div class="notice neutral">${ICON.lock}<div><b>整班永久只读</b> —— 本班成绩单已于 ${esc(
        sheet.confirmedAt ? sheet.confirmedAt.replace('T', ' ').slice(0, 16) : '')} 最终确认，不能再修改。
        <span class="muted">同一课程的其他班级不受影响。只读是限制，不是成绩。</span></div></div>`
    : '';

  const pendingNotices = ws.locked ? '' : `
    ${notRecorded > 0 ? `<div class="notice warn">${ICON.alert}<div><b>${notRecorded} 名成员尚未录入</b> ——
      留空表示「未录入」，与 0 分是两种不同的事实；0 分会计入不及格（BR08）。</div></div>` : ''}
    ${failed > 0 ? `<div class="notice bad">${ICON.alert}<div><b>${failed} 名成员不及格</b> —— 及格线 60 分，按已填分数统计（含草稿）。</div></div>` : ''}`;

  const tabBar = `
    <div style="display:flex;gap:18px;border-bottom:1px solid var(--line);margin-bottom:16px">
      <button class="btn text" data-tab="scores" style="height:38px;border-bottom:2px solid var(--pri);border-radius:0;color:var(--pri);font-weight:700">成绩录入</button>
      <button class="btn text" data-tab="members" style="height:38px;border-radius:0;color:var(--ink-3)">成员管理</button>
      <button class="btn text" disabled title="本期不做（设计稿留白页签，保留版式）" style="height:38px;border-radius:0;color:var(--ink-3);cursor:not-allowed">作业</button>
      <button class="btn text" disabled title="本期不做（设计稿留白页签，保留版式）" style="height:38px;border-radius:0;color:var(--ink-3);cursor:not-allowed">设置</button>
    </div>`;

  const group = (d.groups || []).find(g => g.groupId === ws.groupId) || {};

  app.innerHTML = shell({
    activeKey: 'courses',
    sideTitle: d.name,
    sideHtml: sideGroupsHtml(d.groups) + `
      <h2>成员与成绩</h2>
      <div class="side-row"><span class="grow">全部成员</span><span class="meta">${d.memberTotal}</span></div>
      <button class="side-row" id="bulk-btn"><span class="grow">按班批量加入</span></button>`,
    topIcon: ICON.courses,
    topTitle: d.name,
    topMeta: `${d.code} · ${d.memberTotal} 名成员 · ${d.groupCount} 个班级分组`,
    topRight: ws.locked ? '' : '<button class="btn" id="bulk-top">＋ 批量加入</button>',
    body: `${tabBar}
      ${lockedNotice}
      <div style="display:flex;align-items:center;gap:12px;margin-bottom:14px">
        <select class="input" id="group-select" style="width:240px">
          ${(d.groups || []).map(g => `<option value="${esc(g.groupId)}" ${g.groupId === ws.groupId ? 'selected' : ''}>${esc(g.className)}</option>`).join('')}
        </select>
        ${ws.locked ? '<span class="chip ok">已确认 · 整班永久只读</span>' : '<span class="chip warn">草稿 · 未确认</span>'}
        <div class="grow"></div>
        <span class="muted">暂存与确认按整张成绩单，不只当前页 · 版本 v${sheet.version}</span>
      </div>
      <div class="panel">
        <table>
          <thead><tr><th>学号</th><th>姓名</th><th>成绩</th><th>状态</th></tr></thead>
          <tbody>${rows || `<tr><td colspan="4">${emptyState({ icon: ICON.users, title: '该分组没有成员', desc: '成员被全部移除后不会残留空分组。' })}</td></tr>`}</tbody>
        </table>
      </div>
      <div id="ws-msg" style="margin-top:14px"></div>
      ${pendingNotices}`,
    footLeft: `<span>${scores.length} 名成员</span>
      <span style="color:var(--warn-fg)">未录入 ${notRecorded} 名</span>
      <span style="color:var(--bad-fg)">不及格 ${failed} 名</span>
      <span class="muted">本班共 ${sheet.total} 名成员（含其他分页）</span>`,
    footRight: ws.locked
      ? '<span class="chip neutral">整班永久只读</span>'
      : `<button class="btn text" id="ws-save">暂存草稿</button>
         <button class="btn" id="ws-confirm">最终确认</button>`
  });
  bindShell();
  bindSideGroups();
  bindWorkspaceActions();
}

function statusChip(hasValue) {
  return hasValue
    ? '<span class="chip ok">已录入</span>'
    : '<span class="chip warn">未录入</span>';
}

function validScore(v) {
  const n = Number(v);
  if (Number.isNaN(n)) return false;
  if (n < 0 || n > 100) return false;
  const s = String(v).trim();
  const dot = s.indexOf('.');
  return dot < 0 || (s.length - dot - 1) <= 1;
}

function bindWorkspaceActions() {
  const bulkTop = document.getElementById('bulk-top');
  if (bulkTop) bulkTop.addEventListener('click', () => openBulk());
  const bulkSide = document.getElementById('bulk-btn');
  if (bulkSide) bulkSide.addEventListener('click', () => openBulk());

  const sel = document.getElementById('group-select');
  if (sel) sel.addEventListener('change', () => {
    ws.groupId = sel.value;
    renderWorkspace(ws.courseId);
  });

  document.querySelectorAll('[data-tab]').forEach(b => b.addEventListener('click', () => {
    ws.tab = b.getAttribute('data-tab');
    if (ws.tab === 'members') renderMembersTab(); else loadSheet();
  }));

  if (ws.locked) return;

  document.querySelectorAll('[data-student]').forEach(inp => {
    inp.addEventListener('input', () => {
      const id = inp.getAttribute('data-student');
      ws.draft[id] = inp.value;
      const v = inp.value.trim();
      inp.classList.toggle('invalid', v !== '' && !validScore(v));
      inp.classList.toggle('hasvalue', v !== '');
    });
  });

  const save = document.getElementById('ws-save');
  if (save) save.addEventListener('click', () => saveDraft());
  const confirmBtn = document.getElementById('ws-confirm');
  if (confirmBtn) confirmBtn.addEventListener('click', () => confirmSheet());
}

function currentScores() {
  return (ws.sheet.scores || []).map(r => {
    const raw = ws.draft[r.studentId];
    const v = raw === undefined ? '' : String(raw).trim();
    return { studentId: r.studentId, score: v === '' ? null : Number(v) };
  });
}

async function saveDraft() {
  const msg = document.getElementById('ws-msg');
  msg.innerHTML = '';
  const bad = (ws.sheet.scores || []).filter(r => {
    const v = String(ws.draft[r.studentId] === undefined ? '' : ws.draft[r.studentId]).trim();
    return v !== '' && !validScore(v);
  });
  if (bad.length > 0) {
    msg.innerHTML = `<div class="notice bad">${ICON.alert}<div>存在非法分数，本次没有保存任何一行：
      ${bad.map(r => `<b>${esc(r.name)}</b> · ${esc(r.sno)} · ${esc(ws.draft[r.studentId])}`).join('；')}
      <br><span class="muted">分数必须为 0—100 且最多一位小数；不做部分保存。</span></div></div>`;
    return;
  }

  const saveBtn = document.getElementById('ws-save');
  if (saveBtn) { saveBtn.disabled = true; saveBtn.textContent = '暂存中…'; }
  try {
    const res = await api('PUT',
      `/api/teacher/courses/${encodeURIComponent(ws.courseId)}/scoresheets/${encodeURIComponent(ws.groupId)}`,
      { version: ws.sheet.version, scores: currentScores() });
    ws.sheet.version = res.version;
    toast('已暂存草稿（v' + res.version + '）');
    await loadSheet();
  } catch (e) {
    if (saveBtn) { saveBtn.disabled = false; saveBtn.textContent = '暂存草稿'; }
    if (e.error === 'STALE_VERSION') {
      // 并发冲突：保留已填输入，并列两个动作，不自动覆盖（BR12）
      msg.innerHTML = `
        <div class="notice bad">${ICON.alert}<div>
          <b>${esc(e.message)}</b> —— 你的版本 v${esc(e.body.yourVersion)}，服务器当前 v${esc(e.body.currentVersion)}。
          你填的值仍保留在输入框里，请自己决定怎么处理。
          <div style="margin-top:10px;display:flex;gap:10px">
            <button class="btn ghost" id="keep-mine">保留我填的（按最新版本重新暂存）</button>
            <button class="btn ghost" id="see-latest">查看最新值</button>
          </div>
        </div></div>`;
      const keep = document.getElementById('keep-mine');
      keep.addEventListener('click', async () => {
        ws.sheet.version = e.body.currentVersion;
        await saveDraft();
      });
      document.getElementById('see-latest').addEventListener('click', () => {
        const rows = (e.body.latestValues || []).map(v =>
          `<li>${esc(v.name)}：${v.score === null ? '未录入' : esc(v.score)}</li>`).join('');
        msg.innerHTML = `<div class="notice">${ICON.clock}<div><b>服务器上的最新值</b><ul style="margin:6px 0 0 18px">${rows}</ul></div></div>`;
      });
      return;
    }
    if (e.error === 'SHEET_LOCKED') {
      msg.innerHTML = `<div class="notice neutral">${ICON.lock}<div>${esc(e.message)}（只读，未写入任何数据）</div></div>`;
      return;
    }
    msg.innerHTML = `<div class="notice bad">${ICON.alert}<div>暂存失败：${esc(e.message)}<br>
      <span class="muted">你刚填的内容仍保留在页面上，没有丢失。</span></div></div>`;
  }
}

async function confirmSheet() {
  const msg = document.getElementById('ws-msg');
  msg.innerHTML = '';
  const btn = document.getElementById('ws-confirm');
  if (btn) { btn.disabled = true; btn.textContent = '确认中…'; }
  try {
    await api('POST',
      `/api/teacher/courses/${encodeURIComponent(ws.courseId)}/scoresheets/${encodeURIComponent(ws.groupId)}/confirm`);
    toast('已最终确认，整班转为只读');
    await loadSheet();
  } catch (e) {
    if (btn) { btn.disabled = false; btn.textContent = '最终确认'; }
    if (e.error === 'INCOMPLETE_SHEET') {
      const nr = (e.body.notRecorded || []).map(s => esc(s.name)).join('、') || '无';
      const iv = (e.body.invalid || []).map(s => `${esc(s.name)}（${esc(s.value)}）`).join('、') || '无';
      msg.innerHTML = `<div class="notice bad">${ICON.alert}<div>
        <b>${esc(e.message)}</b><br>未录入：${nr}<br>非法：${iv}<br>
        <span class="muted">校验范围含其他分页（第 ${(e.body.scannedPages || []).join('、')} 页）；只要有一项没填好，整班都不公布。</span>
      </div></div>`;
      return;
    }
    msg.innerHTML = `<div class="notice bad">${ICON.alert}<div>${esc(e.message)}</div></div>`;
  }
}

function renderMembersTab() {
  const d = ws.data;
  const groups = d.groups || [];
  const members = d.members || [];

  const tabBar = `
    <div style="display:flex;gap:18px;border-bottom:1px solid var(--line);margin-bottom:16px">
      <button class="btn text" data-tab="scores" style="height:38px;border-radius:0;color:var(--ink-3)">成绩录入</button>
      <button class="btn text" data-tab="members" style="height:38px;border-bottom:2px solid var(--pri);border-radius:0;color:var(--pri);font-weight:700">成员管理</button>
      <button class="btn text" disabled title="本期不做（设计稿留白页签，保留版式）" style="height:38px;border-radius:0;color:var(--ink-3);cursor:not-allowed">作业</button>
      <button class="btn text" disabled title="本期不做（设计稿留白页签，保留版式）" style="height:38px;border-radius:0;color:var(--ink-3);cursor:not-allowed">设置</button>
    </div>`;

  const groupBlocks = groups.map(g => {
    const rows = members.filter(m => m.groupId === g.groupId).map(m => `
      <tr class="row-hover">
        <td class="mono" style="width:130px">${esc(m.sno)}</td>
        <td>${esc(m.name)}</td>
        <td style="width:200px"><span class="muted">加入时班级：${esc(m.joinedClassName)}</span></td>
        <td style="width:120px">${m.hasDraftScore ? '<span class="chip warn">有草稿成绩</span>' : '<span class="chip">无成绩</span>'}</td>
        <td style="width:80px;text-align:right">
          <button class="btn text danger" data-remove="${esc(m.studentId)}" data-mname="${esc(m.name)}">移除</button>
        </td>
      </tr>`).join('');

    return `
      <div class="panel mb14">
        <div class="panel-head">
          <span class="badge ${badgeClass(g.classId)}">${esc(shortLabel(g.className))}</span>
          <h3>${esc(g.className)}</h3>
          <span class="hint">${g.memberCount} 人 · ${g.confirmed ? '已确认' : '草稿'}</span>
          <div class="spacer"></div>
          <span class="muted">加入时班级快照，学生转班后不变（BR05）</span>
        </div>
        <table>
          <thead><tr><th>学号</th><th>姓名</th><th>分组依据</th><th>成绩</th><th></th></tr></thead>
          <tbody>${rows || `<tr><td colspan="5"><div class="empty" style="padding:28px"><p>该分组没有成员</p></div></td></tr>`}</tbody>
        </table>
      </div>`;
  }).join('');

  app.innerHTML = shell({
    activeKey: 'courses',
    sideTitle: d.name,
    sideHtml: sideGroupsHtml(d.groups) + `
      <h2>成员与成绩</h2>
      <div class="side-row active"><span class="grow">全部成员</span><span class="meta">${d.memberTotal}</span></div>
      <button class="side-row" id="bulk-btn"><span class="grow">按班批量加入</span></button>`,
    topIcon: ICON.users,
    topTitle: d.name,
    topMeta: `${d.code} · ${d.memberTotal} 名成员 · ${d.groupCount} 个班级分组`,
    topRight: '<button class="btn" id="bulk-top">＋ 批量加入</button>',
    body: `${tabBar}
      <div id="ws-msg"></div>
      ${groupBlocks || emptyState({ icon: ICON.users, title: '还没有成员', desc: '按班批量加入后才有分组。' })}`,
    footLeft: `<span>${d.memberTotal} 名成员</span><span>${d.groupCount} 个分组</span>`,
    footRight: '成员区 · 按加入时班级分组'
  });
  bindShell();
  bindSideGroups();
  bindWorkspaceActions();

  document.querySelectorAll('[data-remove]').forEach(btn => {
    btn.addEventListener('click', async () => {
      try {
        await api('DELETE',
          `/api/teacher/courses/${encodeURIComponent(ws.courseId)}/members/${encodeURIComponent(btn.getAttribute('data-remove'))}`);
        toast('已移除成员');
        await renderWorkspace(ws.courseId);
      } catch (e) {
        const msg = document.getElementById('ws-msg');
        if (e.error === 'HAS_DRAFT_SCORE') {
          msg.innerHTML = `<div class="notice warn">${ICON.alert}<div>${esc(e.message)}（当前草稿分：${esc(e.body.existingScore)}）</div></div>`;
        } else if (e.error === 'SHEET_LOCKED') {
          msg.innerHTML = `<div class="notice neutral">${ICON.lock}<div>${esc(e.message)}</div></div>`;
        } else {
          msg.innerHTML = `<div class="notice bad">${ICON.alert}<div>${esc(e.message)}</div></div>`;
        }
      }
    });
  });
}

async function openBulk() {
  // 先取共享目录的班级列表
  let classes;
  try {
    classes = (await api('GET', '/api/classes')).items || [];
  } catch (e) {
    toast(e.message, true);
    return;
  }

  const mask = document.createElement('div');
  mask.className = 'modal-mask';
  mask.innerHTML = `
    <div class="modal">
      <h3>按班批量加入</h3>
      <div class="sub">加入时的班级会作为分组快照保留；之后该班新增的学生不会自动进课。</div>
      <div class="field">
        <label for="b-class">目标班级</label>
        <select class="input" id="b-class">
          ${classes.map(c => `<option value="${esc(c.classId)}">${esc(c.name)}（${c.studentCount} 人）</option>`).join('')}
        </select>
      </div>
      <div id="b-preview" class="muted">选择班级后点「预览」查看将要发生什么。</div>
      <div class="actions">
        <button class="btn ghost" id="b-cancel">取消</button>
        <button class="btn ghost" id="b-preview-btn">预览</button>
        <button class="btn" id="b-run" disabled>执行加入</button>
      </div>
    </div>`;
  document.body.appendChild(mask);
  const close = () => mask.remove();
  mask.querySelector('#b-cancel').addEventListener('click', close);
  mask.addEventListener('click', e => { if (e.target === mask) close(); });

  const classSel = mask.querySelector('#b-class');
  const previewBox = mask.querySelector('#b-preview');
  const runBtn = mask.querySelector('#b-run');

  mask.querySelector('#b-preview-btn').addEventListener('click', async () => {
    try {
      const p = await api('POST', `/api/teacher/courses/${encodeURIComponent(ws.courseId)}/members:bulk`,
        { dryRun: true, classId: classSel.value });
      const sample = (p.sample || []).map(s =>
        `<li><span class="mono">${esc(s.sno)}</span> ${esc(s.name)} — ${s.action === 'ADD' ? '将加入' : '已在课程中'}</li>`).join('');
      previewBox.innerHTML = `
        <div class="notice" style="margin-bottom:0">
          <div><b>${esc(p.className)}</b>：该班 ${p.classStudentCount} 人，
          已在课程 ${p.alreadyMember} 人，本次将加入 <b>${p.toAdd}</b> 人。
          <ul style="margin:8px 0 0 18px">${sample}</ul></div>
        </div>`;
      runBtn.disabled = p.toAdd === 0;
    } catch (e) {
      previewBox.innerHTML = `<div class="notice bad" style="margin-bottom:0">${esc(e.message)}</div>`;
    }
  });

  runBtn.addEventListener('click', async () => {
    try {
      const r = await api('POST', `/api/teacher/courses/${encodeURIComponent(ws.courseId)}/members:bulk`,
        { dryRun: false, classId: classSel.value });
      close();
      toast(`已加入 ${r.added} 人，跳过 ${r.skipped} 人`);
      ws.groupId = null;
      await renderWorkspace(ws.courseId);
    } catch (e) {
      previewBox.innerHTML = `<div class="notice bad" style="margin-bottom:0">${esc(e.message)}</div>`;
    }
  });
}

/* ---------------- 学生：我的课程与成绩（P6） ---------------- */

async function renderStudentGrades(filter) {
  const active = filter || 'ALL';

  let me, data;

  if (stuCache) {
    // 已经加载过：直接复用，切筛选不再打接口（也就不会闪骨架）
    me = stuCache.me;
    data = stuCache.data;
  } else {
    app.innerHTML = shell({
      activeKey: 'grades', sideTitle: '我的课程与成绩', sideHtml: skeletonRows(2),
      topIcon: ICON.grades, topTitle: '我的课程与成绩',
      body: skeletonRows(4)
    });
    bindShell();

    try {
      me = await api('GET', '/api/student/me');
      Store.student = me;
      // 只取一次全量，筛选在前端做（之前这里发两次请求，两处口径可能漂移）
      data = await api('GET', '/api/student/courses');
      stuCache = { me, data };
    } catch (e) {
    app.innerHTML = shell({
      activeKey: 'grades', sideTitle: '我的课程与成绩', sideHtml: '',
      topIcon: ICON.grades, topTitle: '我的课程与成绩',
      body: errorState(e, 'retry-stu')
    });
    bindShell();
      document.getElementById('retry-stu').addEventListener('click', () => renderStudentGrades(active));
      return;
    }
  }

  const allItems = data.items || [];
  // 与服务端 ?status= 同口径：已通过/未通过看 passStatus，未公布看 publishStatus
  const items = active === 'ALL'
    ? allItems
    : allItems.filter(c => active === 'UNPUBLISHED'
        ? c.publishStatus === 'UNPUBLISHED'
        : c.passStatus === active);
  const counts = {
    ALL: allItems.length,
    PASSED: allItems.filter(c => c.passStatus === 'PASSED').length,
    FAILED: allItems.filter(c => c.passStatus === 'FAILED').length,
    UNPUBLISHED: allItems.filter(c => c.publishStatus === 'UNPUBLISHED').length
  };

  const classLabel = me.classId ? me.className : (me.classLabel || '未分班');

  const rows = items.map(c => {
    const published = c.publishStatus === 'PUBLISHED';
    const scoreCell = published
      ? `<span class="mono" style="font-size:19px;font-weight:700;${c.passStatus === 'PASSED' ? 'color:var(--ok-fg)' : ''}">${fmtScore(c.score, true)}</span>`
      : '<span class="dash-score" style="font-size:17px">—</span>';
    const chip = c.publishStatus === 'UNPUBLISHED'
      ? '<span class="chip warn">未公布</span>'
      : (c.passStatus === 'PASSED' ? '<span class="chip ok">已通过</span>' : '<span class="chip bad">未通过</span>');
    return `
      <tr class="row-hover">
        <td style="width:52px"><div class="badge ${badgeClass(c.courseId)}">${esc((c.name || '').slice(0, 1))}</div></td>
        <td>
          <div style="font-weight:600;margin-bottom:3px">${esc(c.name)}</div>
          <div class="muted mono">${esc(c.code)}</div>
        </td>
        <td style="width:120px;text-align:right">${scoreCell}</td>
        <td style="width:100px;text-align:right">${chip}</td>
      </tr>`;
  }).join('');

  const filtersHtml = [
    ['ALL', '全部课程', counts.ALL],
    ['PASSED', '已通过', counts.PASSED],
    ['FAILED', '未通过', counts.FAILED],
    ['UNPUBLISHED', '未公布', counts.UNPUBLISHED]
  ].map(([k, label, n]) => `
    <button class="side-row ${active === k ? 'active' : ''}" data-filter="${k}">
      <span class="grow">${label}</span><span class="meta">${n} 门</span>
    </button>`).join('');

  const emptyBlock = active === 'ALL'
    ? emptyState({
        icon: ICON.book, title: '还没有加入任何课程',
        desc: '课程由任课教师加入你之后才会出现在这里；「没有课程」与「成绩未公布」是两种不同的空。'
      })
    : emptyState({
        icon: ICON.search, tone: 'search',
        title: '当前筛选没有课程',
        desc: `筛选「${labelOf(active)}」下没有课程。共 ${counts.ALL} 门课程，都是别的状态。`,
        action: '清除筛选', actionId: 'clear-filter'
      });

  app.innerHTML = shell({
    activeKey: 'grades',
    sideTitle: '我的课程与成绩',
    sideHtml: filtersHtml + `<h2>我的信息</h2>
      <div class="side-row"><span class="grow mono">${esc(me.sno)}</span></div>
      <div class="side-row"><span class="grow">${esc(classLabel)}</span>
        <span class="meta">${me.classId ? '当前班级' : '未分班'}</span></div>`,
    topIcon: ICON.grades,
    topTitle: '我的课程与成绩',
    topMeta: `${me.name} · ${classLabel}`,
    body: `
      <div class="panel" style="padding:16px 20px;margin-bottom:16px;display:flex;align-items:center;gap:12px">
        <div class="badge c3" style="width:38px;height:38px">${esc(initialOf(me.name))}</div>
        <div>
          <div style="font-weight:700;font-size:15px">${esc(me.name)}</div>
          <div class="muted">学号 <span class="mono">${esc(me.sno)}</span> · ${esc(classLabel)}</div>
        </div>
        <div class="grow"></div>
        <div class="muted">共 ${counts.ALL} 门 · 已通过 ${counts.PASSED} · 未通过 ${counts.FAILED} · 未公布 ${counts.UNPUBLISHED}</div>
      </div>
      <div class="panel-head" style="padding-left:0"><h3>我的课程</h3>
        <span class="hint">已加入的全部课程，含尚未公布成绩的</span></div>
      <div class="panel">
        ${items.length === 0 ? emptyBlock : `
          <table>
            <thead><tr><th></th><th>课程</th><th style="text-align:right">分数</th><th style="text-align:right">状态</th></tr></thead>
            <tbody>${rows}</tbody>
          </table>`}
      </div>
      <div class="notice" style="margin-top:16px">${ICON.clock}<div>
        <b>未公布</b>表示教师尚未最终确认整班成绩单，此时不显示分数，<b>也不代表未通过</b>；
        <b>0 分</b>是真实分数，计入未通过。</div></div>`,
    footLeft: `<span>共 ${counts.ALL} 门课程</span>
      <span style="color:var(--ok-fg)">${counts.PASSED} 门已通过</span>
      <span style="color:var(--bad-fg)">${counts.FAILED} 门未通过</span>
      <span style="color:var(--warn-fg)">${counts.UNPUBLISHED} 门未公布</span>`,
    footRight: '通过线 60 分 · 数据更新于 ' + nowText()
  });
  bindShell();

  document.querySelectorAll('[data-filter]').forEach(b => {
    b.addEventListener('click', () => {
      const k = b.getAttribute('data-filter');
      go(k === 'ALL' ? '#/student/grades' : '#/student/grades?status=' + k);
    });
  });
  const cf = document.getElementById('clear-filter');
  if (cf) cf.addEventListener('click', () => go('#/student/grades'));
}

function labelOf(k) {
  return { PASSED: '已通过', FAILED: '未通过', UNPUBLISHED: '未公布' }[k] || k;
}

/* ---------------- 班级与学生目录（P4） ---------------- */

// 学生页数据缓存：本页没有任何写操作，设计稿要求「四块内容共用同一次加载」，
// 所以只加载一次，之后切筛选都在内存里过滤（登出/换账号时清掉）。
let stuCache = null;

const dir = {
  classId: null,
  q: '',
  page: 1,
  pageSize: 5,
  classFilter: '',
  classes: [],
  data: null,
  err: null,
  relation: null
};

async function renderDirectory() {
  app.innerHTML = shell({
    activeKey: 'directory',
    sideTitle: '班级与学生目录',
    sideHtml: skeletonRows(3),
    topIcon: ICON.directory,
    topTitle: '班级与学生目录',
    body: skeletonRows(4)
  });
  bindShell();

  try {
    const res = await api('GET', '/api/classes');
    dir.classes = res.items || [];
    dir.err = null;
  } catch (e) {
    app.innerHTML = shell({
      activeKey: 'directory',
      sideTitle: '班级与学生目录',
      sideHtml: '',
      topIcon: ICON.directory,
      topTitle: '班级与学生目录',
      body: errorState(e, 'retry-dir')
    });
    bindShell();
    document.getElementById('retry-dir').addEventListener('click', () => renderDirectory());
    return;
  }

  if (dir.classes.length === 0) {
    dir.classId = null;
    dir.data = null;
    paintDirectory();
    return;
  }
  if (!dir.classId || !dir.classes.some(c => c.classId === dir.classId)) {
    dir.classId = dir.classes[0].classId;
    dir.page = 1;
    dir.q = '';
    dir.relation = null;
  }
  await loadStudents();
}

async function loadStudents() {
  const qs = new URLSearchParams();
  if (dir.q) qs.set('q', dir.q);
  qs.set('page', String(dir.page));
  qs.set('pageSize', String(dir.pageSize));
  try {
    dir.data = await api('GET',
      `/api/classes/${encodeURIComponent(dir.classId)}/students?` + qs.toString());
    dir.err = null;
    // 数据可能已变（新增/删除学生），上一轮删除被拒的关联数不再可信
    dir.relation = null;
  } catch (e) {
    dir.data = null;
    dir.err = e;
  }
  paintDirectory();
}

function classRowHtml(c) {
  const active = c.classId === dir.classId ? ' active' : '';
  return `<button class="side-row${active}" data-class="${esc(c.classId)}">
    <span class="badge ${badgeClass(c.classId)}" style="width:22px;height:22px;flex:0 0 22px;font-size:9px">${esc(shortLabel(c.name))}</span>
    <span class="grow">${esc(c.name)}</span>
    <span class="meta">${c.studentCount} 人</span>
  </button>`;
}

function paintDirectory() {
  const shown = dir.classes.filter(c =>
    !dir.classFilter || c.name.indexOf(dir.classFilter) >= 0);

  const sideHtml = `
    <div style="padding:0 4px 6px">
      <input class="input" id="class-search" placeholder="搜索班级" value="${esc(dir.classFilter)}" style="height:32px;font-size:12.5px">
    </div>
    ${shown.map(classRowHtml).join('')}
    <h2>快捷操作</h2>
    <button class="side-row" id="new-class-side"><span class="grow">＋ 新建班级</span></button>
    <button class="side-row" id="batch-add-side"><span class="grow">批量添加学生</span></button>`;

  // ① 一个班级都没有
  if (dir.classes.length === 0) {
    app.innerHTML = shell({
      activeKey: 'directory',
      sideTitle: '班级与学生目录',
      sideHtml,
      topIcon: ICON.directory,
      topTitle: '班级与学生目录',
      topMeta: '共享目录',
      topRight: '<button class="btn" id="new-class">＋ 新建班级</button>',
      body: emptyState({
        icon: ICON.directory,
        title: '还没有班级',
        desc: '班级是全体教师共同维护的共享目录。先建班级，才能往里添加学生。',
        action: '新建班级',
        actionId: 'new-class-empty'
      }),
      footLeft: '<span>0 个班级</span>',
      footRight: '数据更新于 ' + nowText()
    });
    bindShell();
    bindDirectorySide();
    const a = document.getElementById('new-class');
    if (a) a.addEventListener('click', () => openClassModal('create'));
    const b = document.getElementById('new-class-empty');
    if (b) b.addEventListener('click', () => openClassModal('create'));
    return;
  }

  const current = dir.classes.find(c => c.classId === dir.classId) || dir.classes[0];
  const totalStudents = dir.classes.reduce((n, c) => n + c.studentCount, 0);
  const d = dir.data;

  let bodyHtml;
  if (dir.err) {
    bodyHtml = errorState(dir.err, 'retry-students');
  } else if (!d) {
    bodyHtml = skeletonRows(4);
  } else {
    bodyHtml = studentsBodyHtml(d, current);
  }

  app.innerHTML = shell({
    activeKey: 'directory',
    sideTitle: '班级与学生目录',
    sideHtml,
    topIcon: ICON.directory,
    topTitle: current.name,
    topMeta: `${current.studentCount} 名学生 · 共享目录`,
    topRight: `<button class="btn ghost" id="rename-class" style="margin-right:8px">重命名</button>
               <button class="btn" id="add-student">＋ 添加学生</button>`,
    body: bodyHtml,
    footLeft: `<span>${dir.classes.length} 个班级</span>
      <span>${totalStudents} 名学生</span>
      <span>当前班级 ${current.studentCount} 名学生</span>`,
    footRight: '数据更新于 ' + nowText()
  });
  bindShell();
  bindDirectorySide();

  const rs = document.getElementById('retry-students');
  if (rs) rs.addEventListener('click', () => loadStudents());

  const addBtn = document.getElementById('add-student');
  if (addBtn) addBtn.addEventListener('click', () => openStudentModal(current.classId, current.name));

  const addEmpty = document.getElementById('add-student-empty');
  if (addEmpty) addEmpty.addEventListener('click', () => openStudentModal(current.classId, current.name));

  const rnBtn = document.getElementById('rename-class');
  if (rnBtn) rnBtn.addEventListener('click', () => openClassModal('rename', current));

  const delClassBtn = document.getElementById('del-class');
  if (delClassBtn) delClassBtn.addEventListener('click', () => {
    openDeleteClass(current);
  });

  const searchEl = document.getElementById('stu-search');
  if (searchEl) {
    let timer = null;
    searchEl.addEventListener('input', () => {
      clearTimeout(timer);
      const v = searchEl.value;
      timer = setTimeout(() => {
        dir.q = v.trim();
        dir.page = 1;
        loadStudents();
      }, 320);
    });
    // 回车立即搜，不等防抖
    searchEl.addEventListener('keydown', e => {
      if (e.key === 'Enter') {
        clearTimeout(timer);
        dir.q = searchEl.value.trim();
        dir.page = 1;
        loadStudents();
      }
    });
  }

  const clearQ = document.getElementById('clear-q');
  if (clearQ) clearQ.addEventListener('click', () => {
    dir.q = '';
    dir.page = 1;
    loadStudents();
  });

  const prev = document.getElementById('page-prev');
  if (prev) prev.addEventListener('click', () => {
    dir.page = Math.max(1, dir.page - 1);
    loadStudents();
  });
  const next = document.getElementById('page-next');
  if (next) next.addEventListener('click', () => {
    dir.page = dir.page + 1;
    loadStudents();
  });

  document.querySelectorAll('[data-del-student]').forEach(btn => {
    btn.addEventListener('click', ev => {
      ev.stopPropagation();
      openDeleteStudent(btn.getAttribute('data-del-student'),
        btn.getAttribute('data-name'), btn.getAttribute('data-sno'));
    });
  });
}

function studentsBodyHtml(d, current) {
  const items = d.items || [];
  const pages = Math.max(1, Math.ceil(d.total / d.pageSize));

  // 搜索态要报「匹配 N 条 · 本班共 M 名」，不能把命中数说成班里人数
  const countLine = dir.q
    ? `匹配 ${d.total} 条 · 本班共 ${d.matchedOf} 名学生`
    : `共 ${d.total} 名学生 · 第 ${d.page} / ${pages} 页`;

  const toolbar = `
    <div style="display:flex;align-items:center;gap:10px;margin-bottom:14px">
      <input class="input" id="stu-search" placeholder="按学号或姓名搜索" value="${esc(dir.q)}" style="width:280px">
      <div class="grow"></div>
      <span class="muted">${countLine}</span>
    </div>`;

  // 三态：搜索无匹配 ≠ 该班没有学生
  let tableHtml;
  if (items.length === 0 && dir.q) {
    tableHtml = emptyState({
      icon: ICON.search,
      tone: 'search',
      title: '没有匹配的学生',
      desc: `搜索「${esc(dir.q)}」没有命中。本班共 ${d.matchedOf} 名学生，0 人匹配。`,
      action: '清除筛选',
      actionId: 'clear-q'
    });
  } else if (items.length === 0) {
    tableHtml = emptyState({
      icon: ICON.users,
      title: '这个班还没有学生',
      desc: '添加学生时会同时创建账号，初始口令只在创建结果里显示一次。',
      action: '添加学生',
      actionId: 'add-student-empty'
    });
  } else {
    const rows = items.map(s => `
      <tr class="row-hover">
        <td class="mono" style="width:150px">${esc(s.sno)}</td>
        <td>${esc(s.name)}${s.registered === false
          ? ' <span class="chip warn" title="教师已建档，学生还没用学号注册">未注册</span>' : ''}</td>
        <td class="muted" style="width:210px">${esc(s.className || '—')}</td>
        <td style="width:90px;text-align:right">
          <button class="btn text danger" data-del-student="${esc(s.studentId)}"
                  data-name="${esc(s.name)}" data-sno="${esc(s.sno)}">删除</button>
        </td>
      </tr>`).join('');
    tableHtml = `
      <table>
        <thead><tr><th>学号</th><th>姓名</th><th>当前班级</th><th></th></tr></thead>
        <tbody>${rows}</tbody>
      </table>
      <div style="display:flex;align-items:center;gap:8px;padding:12px 8px 4px">
        <span class="muted">${countLine}</span>
        <div class="grow"></div>
        <button class="btn ghost" id="page-prev" ${d.page <= 1 ? 'disabled' : ''} style="height:28px">上一页</button>
        <button class="btn ghost" id="page-next" ${d.page >= pages ? 'disabled' : ''} style="height:28px">下一页</button>
      </div>`;
  }

  // 班级信息 + BR06 口径（删除被拒后才拿得到关联数）
  const rel = dir.relation;
  const relationHtml = rel
    ? `<div class="notice bad" style="margin:12px 0 0">
         ${ICON.alert}<div><b>删除会被拒绝</b> —— ${esc(rel.message)}<br>
         学生 ${rel.studentCount} 人 · 被历史课程分组引用 ${rel.historyCourseGroupRefs} 处 · 历史成绩单 ${rel.hasScoreSheet ? '有' : '无'}
         <br><span class="muted">历史成绩保持可查，正是「课程快照引用班级」这条规则在挡（BR06）。</span></div>
       </div>`
    : (current.studentCount === 0
        ? `<div class="notice ok" style="margin:12px 0 0">${ICON.check}<div>
             本班人数为 0。若也未被历史课程分组引用，即可删除（BR06）。</div></div>`
        : `<div class="notice" style="margin:12px 0 0">${ICON.alert}<div>
           删除前会先检查下列关联（BR06）；被引用时会拒绝并说明原因。</div></div>`);

  return `
    ${toolbar}
    <div class="panel">${tableHtml}</div>
    <div class="panel" style="padding:16px 20px;margin-top:16px">
      <div style="display:flex;align-items:center;gap:10px;margin-bottom:12px">
        <h3 style="margin:0;font-size:14px">班级信息</h3>
        <span class="muted">删除前会先检查下列关联（BR06）</span>
        <div class="grow"></div>
        <button class="btn text danger" id="del-class">删除班级</button>
      </div>
      <div style="display:grid;grid-template-columns:repeat(4,1fr);gap:16px">
        <div><div class="muted">班级名称</div><div>${esc(current.name)}</div></div>
        <div><div class="muted">学生人数</div><div class="mono">${current.studentCount}</div></div>
        <div><div class="muted">被历史课程分组引用</div>
          <div class="mono">${rel ? rel.historyCourseGroupRefs + ' 处' : '—'}</div></div>
        <div><div class="muted">历史成绩单</div>
          <div class="mono">${rel ? (rel.hasScoreSheet ? '有' : '无') : '—'}</div></div>
      </div>
      ${relationHtml}
    </div>`;
}

function bindDirectorySide() {
  document.querySelectorAll('[data-class]').forEach(el => {
    el.addEventListener('click', () => {
      const id = el.getAttribute('data-class');
      if (id === dir.classId) return;
      dir.classId = id;
      dir.q = '';
      dir.page = 1;
      dir.relation = null;
      loadStudents();
    });
  });
  const nc = document.getElementById('new-class-side');
  if (nc) nc.addEventListener('click', () => openClassModal('create'));
  const ba = document.getElementById('batch-add-side');
  if (ba) ba.addEventListener('click', () => {
    const cur = dir.classes.find(c => c.classId === dir.classId);
    if (cur) openStudentModal(cur.classId, cur.name);
  });
  const cs = document.getElementById('class-search');
  if (cs) {
    cs.addEventListener('input', () => {
      dir.classFilter = cs.value.trim();
      const focused = document.activeElement === cs;
      paintDirectory();
      if (focused) {
        const again = document.getElementById('class-search');
        if (again) { again.focus(); again.setSelectionRange(again.value.length, again.value.length); }
      }
    });
  }
}

/* ---- 新建 / 重命名班级 ---- */

function openClassModal(mode, current) {
  const isCreate = mode === 'create';
  const mask = document.createElement('div');
  mask.className = 'modal-mask';
  mask.innerHTML = `
    <div class="modal" style="width:520px">
      <h3>${isCreate ? '新建班级' : '重命名班级'}</h3>
      <div class="sub">${isCreate ? '班级是全体教师共享的目录，名称必须全局唯一。' : '只改名称，不改班级标识；学生归属与课程分组都不动。'}</div>
      <div class="field">
        <label for="cls-name">班级名称</label>
        <input class="input" id="cls-name" placeholder="如 2026计算机应用3班" value="${isCreate ? '' : esc(current.name)}">
        <div class="err" id="cls-err" style="display:none"></div>
      </div>
      <div class="actions">
        <button class="btn ghost" id="cls-cancel">取消</button>
        <button class="btn" id="cls-ok">${isCreate ? '创建' : '保存'}</button>
      </div>
    </div>`;
  document.body.appendChild(mask);
  const close = () => mask.remove();
  const nameEl = mask.querySelector('#cls-name');
  const errEl = mask.querySelector('#cls-err');
  const okBtn = mask.querySelector('#cls-ok');

  mask.querySelector('#cls-cancel').addEventListener('click', close);
  mask.addEventListener('click', e => { if (e.target === mask) close(); });

  async function submit() {
    errEl.style.display = 'none';
    nameEl.classList.remove('invalid');
    const name = nameEl.value.trim();
    if (!name) {
      nameEl.classList.add('invalid');
      errEl.style.display = 'block';
      errEl.textContent = '班级名称不能为空';
      return;
    }
    okBtn.disabled = true;
    try {
      if (isCreate) {
        const created = await api('POST', '/api/classes', { name });
        close();
        toast('班级已创建');
        // 新建后直接选中它，省得老师再去找
        dir.classId = created.classId;
        dir.q = '';
        dir.page = 1;
        dir.relation = null;
        renderDirectory();
      } else {
        await api('PATCH', '/api/classes/' + encodeURIComponent(current.classId), { name });
        close();
        toast('已重命名');
        renderDirectory();
      }
    } catch (e) {
      okBtn.disabled = false;
      // 名称冲突与「目标已消失」必须是两种提示
      if (e.error === 'NAME_TAKEN' || e.error === 'VALIDATION_FAILED') {
        nameEl.classList.add('invalid');
        errEl.style.display = 'block';
        errEl.textContent = e.message;
      } else if (e.error === 'NOT_FOUND') {
        close();
        toast('该班级已被删除，请刷新', true);
        renderDirectory();
      } else {
        errEl.style.display = 'block';
        errEl.textContent = e.message;
      }
    }
  }

  okBtn.addEventListener('click', submit);
  nameEl.addEventListener('keydown', e => { if (e.key === 'Enter') submit(); });
  nameEl.focus();
  nameEl.select();
}

/* ---- 添加学生：预览 → 结果（一次性凭据） ---- */

function openStudentModal(classId, className) {
  const mask = document.createElement('div');
  mask.className = 'modal-mask';
  mask.innerHTML = `
    <div class="modal" style="width:560px">
      <h3>添加学生</h3>
      <div class="sub">目标班级：<b>${esc(className)}</b>　学号由学校给定，账号名由系统生成。</div>
      <div class="field">
        <label for="stu-sno">学号</label>
        <input class="input" id="stu-sno" placeholder="如 2026010107" inputmode="numeric">
        <div class="err" id="sno-err" style="display:none"></div>
      </div>
      <div class="field">
        <label for="stu-name">姓名</label>
        <input class="input" id="stu-name" placeholder="如 孙悦">
        <div class="err" id="name-err" style="display:none"></div>
      </div>
      <div class="field">
        <div style="font-size:12.5px;font-weight:600;color:var(--ink-2);margin-bottom:2px">初始口令</div>
        <div class="muted" style="padding:8px 0">由系统生成，创建成功后一次性显示（BR04）</div>
      </div>
      <div id="stu-result"></div>
      <div class="actions">
        <button class="btn ghost" id="stu-cancel">取消</button>
        <button class="btn ghost" id="stu-preview">预览账号</button>
        <button class="btn" id="stu-create">创建</button>
      </div>
    </div>`;
  document.body.appendChild(mask);

  const snoEl = mask.querySelector('#stu-sno');
  const nameEl = mask.querySelector('#stu-name');
  const snoErr = mask.querySelector('#sno-err');
  const nameErr = mask.querySelector('#name-err');
  const resultBox = mask.querySelector('#stu-result');
  const createBtn = mask.querySelector('#stu-create');
  const previewBtn = mask.querySelector('#stu-preview');

  let done = false;
  function close() {
    mask.remove();
    if (done) renderDirectory();
  }
  mask.querySelector('#stu-cancel').addEventListener('click', close);
  mask.addEventListener('click', e => { if (e.target === mask) close(); });

  function body(dryRun) {
    return { name: nameEl.value.trim(), sno: snoEl.value.trim(), classId, dryRun };
  }

  function showErr(e) {
    snoErr.style.display = 'none';
    nameErr.style.display = 'none';
    snoEl.classList.remove('invalid');
    nameEl.classList.remove('invalid');

    if (e.error === 'SNO_TAKEN') {
      const c = e.body.conflictWith || {};
      snoEl.classList.add('invalid');
      snoErr.style.display = 'block';
      snoErr.textContent = `该学号已存在：${c.name || ''}（${c.sno || ''}）`;
      return;
    }
    if (e.error === 'VALIDATION_FAILED') {
      const fes = e.body.fieldErrors || [];
      fes.forEach(fe => {
        if (fe.field === 'sno') { snoEl.classList.add('invalid'); snoErr.style.display = 'block'; snoErr.textContent = fe.reason; }
        if (fe.field === 'name') { nameEl.classList.add('invalid'); nameErr.style.display = 'block'; nameErr.textContent = fe.reason; }
      });
      if (fes.length === 0) resultBox.innerHTML = `<div class="notice bad" style="margin-bottom:0">${esc(e.message)}</div>`;
      return;
    }
    resultBox.innerHTML = `<div class="notice bad" style="margin-bottom:0">${esc(e.message)}</div>`;
  }

  previewBtn.addEventListener('click', async () => {
    resultBox.innerHTML = '';
    try {
      const r = await api('POST', '/api/student-accounts', body(true));
      resultBox.innerHTML = `<div class="notice">
        ${ICON.clock}<div>预览：将使用登录名 <b class="mono">${esc(r.preview.loginName)}</b>，
        口令创建成功后才显示。预览不落库。</div></div>`;
    } catch (e) {
      showErr(e);
    }
  });

  createBtn.addEventListener('click', async () => {
    resultBox.innerHTML = '';
    createBtn.disabled = true;
    try {
      const r = await api('POST', '/api/student-accounts', body(false));
      done = true;
      // 一次性凭据：只在这次结果里显示
      resultBox.innerHTML = `
        <div class="notice ok">
          ${ICON.check}
          <div><b>创建成功</b>　${esc(r.name)}（<span class="mono">${esc(r.sno)}</span>）已加入 ${esc(r.className || className)}
          <div style="margin-top:8px;font-size:13px">
            最终登录名：<b class="mono">${esc(r.account.loginName)}</b><br>
            初始口令：<b class="mono">${esc(r.account.initialPassword)}</b>
          </div>
          <div class="muted" style="margin-top:6px">关闭后不再显示（BR04）；忘记时向教师重新取得同一个凭据，不重建账号。</div>
          </div>
        </div>`;
      createBtn.textContent = '完成';
      createBtn.disabled = false;
      createBtn.onclick = close;
      previewBtn.disabled = true;
    } catch (e) {
      createBtn.disabled = false;
      showErr(e);
    }
  });

  snoEl.focus();
}

/* ---- 删除班级 / 学生 ---- */

function openDeleteClass(current) {
  const mask = document.createElement('div');
  mask.className = 'modal-mask';
  mask.innerHTML = `
    <div class="modal" style="width:560px">
      <h3>删除班级</h3>
      <div class="sub">将删除 <b>${esc(current.name)}</b>（${current.studentCount} 名学生）。此操作不可恢复。</div>
      <div id="dc-err"></div>
      <div class="actions">
        <button class="btn ghost" id="dc-cancel">取消</button>
        <button class="btn" id="dc-ok" style="background:var(--bad-fg)">确认删除</button>
      </div>
    </div>`;
  document.body.appendChild(mask);
  const close = () => mask.remove();
  mask.querySelector('#dc-cancel').addEventListener('click', close);
  mask.addEventListener('click', e => { if (e.target === mask) close(); });

  mask.querySelector('#dc-ok').addEventListener('click', async () => {
    try {
      await api('DELETE', '/api/classes/' + encodeURIComponent(current.classId));
      close();
      toast('班级已删除');
      dir.classId = null;
      renderDirectory();
    } catch (e) {
      if (e.error === 'CLASS_IN_USE') {
        const r = e.body.relation || {};
        dir.relation = {
          message: e.message,
          studentCount: r.studentCount,
          historyCourseGroupRefs: r.historyCourseGroupRefs,
          hasScoreSheet: r.hasScoreSheet
        };
        close();
        paintDirectory();
        toast('删除被拒绝：班级仍被引用', true);
      } else {
        mask.querySelector('#dc-err').innerHTML =
          `<div class="notice bad" style="margin:0">${esc(e.message)}</div>`;
      }
    }
  });
}

function openDeleteStudent(studentId, name, sno) {
  const mask = document.createElement('div');
  mask.className = 'modal-mask';
  mask.innerHTML = `
    <div class="modal" style="width:560px">
      <h3>删除学生</h3>
      <div class="sub">将删除 <b>${esc(name)}</b>（<span class="mono">${esc(sno)}</span>）及其账号。此操作不可恢复。</div>
      <div id="ds-err"></div>
      <div class="actions">
        <button class="btn ghost" id="ds-cancel">取消</button>
        <button class="btn" id="ds-ok" style="background:var(--bad-fg)">确认删除</button>
      </div>
    </div>`;
  document.body.appendChild(mask);
  const close = () => mask.remove();
  mask.querySelector('#ds-cancel').addEventListener('click', close);
  mask.addEventListener('click', e => { if (e.target === mask) close(); });

  mask.querySelector('#ds-ok').addEventListener('click', async () => {
    try {
      await api('DELETE', '/api/students/' + encodeURIComponent(studentId));
      close();
      toast('学生已删除');
      renderDirectory();
    } catch (e) {
      if (e.error === 'STUDENT_IN_COURSE') {
        const r = e.body.relation || {};
        mask.querySelector('#ds-err').innerHTML = `
          <div class="notice bad" style="margin:0">
            ${ICON.alert}<div><b>${esc(e.message)}</b><br>
            已加入课程：${(r.joinedCourses || []).map(esc).join('、') || '无'} ·
            成绩记录 ${r.scoreRecordCount} 条
            <br><span class="muted">原记录不变（BR06）。</span></div>
          </div>`;
      } else {
        mask.querySelector('#ds-err').innerHTML =
          `<div class="notice bad" style="margin:0">${esc(e.message)}</div>`;
      }
    }
  });
}

/* ---------------- 路由 ---------------- */

async function render() {
  const hash = location.hash || '#/login';

  if (hash.startsWith('#/register')) { renderRegister(); return; }
  if (hash.startsWith('#/login')) { renderLogin(); return; }

  // 需要登录的路由
  if (!Store.token) { go('#/login', { expired: false }); return; }
  if (!Store.me) {
    try { Store.me = await api('GET', '/api/me'); }
    catch (e) { go('#/login', { expired: e.status === 401 }); return; }
  }

  const me = Store.me;

  if (hash.startsWith('#/teacher/dashboard')) {
    if (me.role !== 'TEACHER') { go('#/student/grades'); return; }
    renderTeacherDashboard(); return;
  }
  if (hash.startsWith('#/teacher/courses/')) {
    if (me.role !== 'TEACHER') { go('#/student/grades'); return; }
    const id = hash.replace('#/teacher/courses/', '').split('?')[0];
    ws.groupId = null; ws.tab = 'scores';
    renderWorkspace(id); return;
  }
  if (hash.startsWith('#/teacher/courses')) {
    if (me.role !== 'TEACHER') { go('#/student/grades'); return; }
    renderCourses(); return;
  }
  if (hash.startsWith('#/teacher/classes')) {
    if (me.role !== 'TEACHER') { go('#/student/grades'); return; }
    renderDirectory();
    return;
  }
  if (hash.startsWith('#/student/grades')) {
    if (me.role !== 'STUDENT') { go('#/teacher/dashboard'); return; }
    const m = hash.match(/status=([A-Z]+)/);
    renderStudentGrades(m ? m[1] : 'ALL'); return;
  }

  go(me.role === 'TEACHER' ? '#/teacher/dashboard' : '#/student/grades');
}

window.addEventListener('hashchange', render);
window.addEventListener('DOMContentLoaded', render);
render();
