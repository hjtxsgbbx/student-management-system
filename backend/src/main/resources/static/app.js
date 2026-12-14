/* ============================================================
   前端原型 · 外壳与视图
   页面：登录 / 教师看板 / 我的课程 / 课程工作台 / 学生我的课程与成绩
   设计依据：系统页面设计详情/pages/*.md（含三态与六组不许合并的语义）
   ============================================================ */

const app = document.getElementById('app');
// Keep the shared api() signature while enforcing route and session ownership
// for every consumer, including the existing gradebook/learning modules.
api = (method, path, body, asBlob = false) =>
  Enterprise.request(Enterprise.scope(app.firstElementChild), method, path, body, asBlob);

function resetClientSession({clearToken = true} = {}) {
  Enterprise.startRoute();
  if (clearToken) Store.reset();
  else Store.me = null;
  Store.routeState = null;
  stuCache = null;
  directoryRequest += 1;
  sheetRequest += 1;
  clearTimeout(directoryTimer);
  Object.assign(ws, {courseId:null, data:null, groupId:null, page:1, sheet:null, draft:{}, locked:false, tab:'scores'});
  Object.assign(dir, {classId:null, q:'', page:1, pageSize:5, classFilter:'', classes:[], data:null, err:null, relation:null});
  app.querySelectorAll('input[type="password"]').forEach(input => { input.value = ''; });
  app.querySelectorAll('dialog').forEach(dialog => { if (dialog.open) dialog.close(); dialog.remove(); });
  app.replaceChildren();
  document.getElementById('toast-host').replaceChildren();
}

async function completeAuthentication(result, view) {
  if (!view.current()) return;
  if (typeof result?.token !== 'string' || !result.token) throw new Error('服务未返回有效登录，请重试。');
  resetClientSession();
  Store.setToken(result.token);
  app.innerHTML = authLayout('<h2>正在打开工作区</h2><p class="auth-sub" role="status">正在读取账号与导航…</p>');
  const identity = Enterprise.scope(app.firstElementChild);
  try {
    const me = await api('GET', '/api/me');
    if (!identity.current()) return;
    if (!me || !['TEACHER','STUDENT','ADMIN'].includes(me.role) || !Array.isArray(me.navigation)) throw new Error('服务未返回有效账号，请重新登录。');
    Store.me = me;
    go(me.role === 'ADMIN' ? '#/campus/home' : me.role === 'TEACHER' ? '#/teacher/dashboard' : '#/student/grades');
  } catch (error) {
    if (!identity.current()) return;
    resetClientSession();
    go('#/login', {securityNotice:error.message || '暂时无法读取账号，请重新登录。'});
  }
}
const compactShell = matchMedia('(max-width:760px)');
compactShell.addEventListener('change', event => {
  const open = app.querySelector('.side-open');
  if (!event.matches && open) {
    open.querySelector('.close-side').click();
    open.querySelector('.rail [aria-current="page"]')?.focus({preventScroll:true});
  }
});

/* ---------------- 外壳 ---------------- */

function shell(opts) {
  const me = Store.me || {};
  const teacher = me.role === 'TEACHER';
  const admin = me.role === 'ADMIN';
  const entries = [...(teacher ? [{key:'dashboard', label:'我的看板', to:'/teacher/dashboard'}] : []), ...(me.navigation || [])];
  const short = {dashboard:'教学概览', courses:'我的课程', directory:'班级目录', grades:'课程与成绩'};
  const zone = admin ? '教务工作区' : teacher ? '教学工作区' : '学生工作区';
  const section = short[opts.activeKey] || zone;
  const activeNav = location.hash === '#/student/report' ? 'report' : opts.activeKey;
  const nav = entries.map(n => `<button type="button" class="nav-item ${activeNav === n.key ? 'active' : ''}" aria-label="${esc(n.label)}" title="${esc(n.label)}" ${activeNav === n.key ? 'aria-current="page"' : ''} data-nav="#${esc(n.to)}">${ICON[n.key] || ICON.book}<span>${esc(short[n.key] || n.label)}</span></button>`).join('');
  const report = me.role === 'STUDENT' ? `<a class="report-nav" href="#/student/report" ${location.hash === '#/student/report' ? 'aria-current="page"' : ''}>${glyph('file-text')}<span>成绩单</span></a>` : '';
  const hasContext = Boolean(opts.sideHtml);
  const actions = opts.topRight || '';
  document.title = `${opts.topTitle || section} · 学序 Folio`;
  return `<div class="shell" data-view="${esc(opts.activeKey)}" data-page="${esc(location.hash.split('?')[0].split('/').slice(1).join('-'))}" data-route="${esc(location.hash)}">
    <a class="skip-link" href="#main-content">跳至主要内容</a>
    <aside class="side" id="app-aside" aria-label="工作区导航">${brand()}
      <nav class="rail" aria-label="主导航"><span class="nav-label">工作空间</span>${nav}${report}${admin ? '' : CampusUI.link(opts.activeKey)}${Enterprise.navigation(opts.activeKey, teacher)}
        <button type="button" class="nav-item logout" data-logout title="退出登录" aria-label="退出登录">${ICON.logout}<span>退出</span></button>
      </nav>
      <div class="side-context" id="app-sidebar"><header><h2>${esc(opts.sideTitle || '页面导航')}</h2><button type="button" class="close-side icon-button" title="收起侧栏" aria-label="收起侧栏">${glyph('x')}</button></header>${opts.sideHtml || ''}</div>
      <div class="userbar"><span class="avatar">${esc(initialOf(me.name))}</span><div class="who"><b>${esc(me.name)}</b><span>${admin ? '教务员' : teacher ? '教师' : '学生'}${me.department ? ' · '+esc(me.department) : ''}</span></div></div>
    </aside>
    <button type="button" class="side-shade" tabindex="-1" aria-label="关闭页面导航"></button>
    <main class="content" id="main-content" tabindex="-1"><header class="topbar">
      <button type="button" class="fold-rail icon-button" aria-controls="app-aside" aria-expanded="true" aria-label="折叠导航栏">${glyph('panel-left-open')}</button>
      ${hasContext ? `<button type="button" class="side-toggle icon-button" aria-controls="app-sidebar" aria-expanded="false" aria-label="展开侧栏" title="展开侧栏">${glyph('panel-left-open')}</button>` : ''}
      <div class="breadcrumb"><span>${zone}</span>${glyph('chevron-right')}<div class="title">${esc(opts.topTitle || section)}</div></div>
      ${opts.mobileNav || ''}
      ${opts.topMeta ? `<span class="meta">${esc(opts.topMeta)}</span>` : ''}<div class="spacer"></div>
      ${Interactions.controls()}
      ${actions ? `<div class="top-actions">${actions}</div>` : `<time class="bar-date" datetime="${nowText().slice(0,10)}">${glyph('calendar-days')}${esc(new Intl.DateTimeFormat('zh-CN',{month:'long',day:'numeric',weekday:'long'}).format(new Date()))}</time>`}
    </header>${Interactions.feedback()}<div class="body"><div class="body-inner">${opts.body || ''}</div></div>
    ${opts.footLeft || opts.footRight ? `<footer class="footbar"><div class="foot-info">${opts.footLeft || ''}</div><div class="foot-actions">${opts.footRight || ''}</div></footer>` : ''}</main></div>`;
}

function bindShell() {
  Volumes.arrive();
  const shell = app.querySelector('.shell');
  Interactions.bind();
  Chapters.bind(shell);
  const toggle = shell.querySelector('.side-toggle');
  const context = shell.querySelector('.side-context');
  const setOpen = open => {
    shell.classList.toggle('side-open', open);
    toggle.setAttribute('aria-expanded', String(open));
    if (open) { context.setAttribute('role','dialog'); context.setAttribute('aria-modal','true'); context.setAttribute('aria-label','页面导航'); }
    else { context.removeAttribute('role'); context.removeAttribute('aria-modal'); context.removeAttribute('aria-label'); }
    shell.querySelector('.content').inert = open;
    shell.querySelector('.rail').inert = open;
    (open ? context.querySelector('.close-side') : toggle).focus();
  };
  if (toggle) {
    toggle.onclick = () => setOpen(true);
    context.querySelector('.close-side').onclick = shell.querySelector('.side-shade').onclick = () => setOpen(false);
    context.onkeydown = e => {
      if (!shell.classList.contains('side-open')) return;
      if (e.key === 'Escape') { e.preventDefault(); setOpen(false); }
      if (e.key === 'Tab') {
        const targets = [...context.querySelectorAll('a[href],button:not(:disabled),input:not(:disabled)')].filter(el => el.getClientRects().length);
        const first = targets[0], last = targets[targets.length-1];
        if ((e.shiftKey && document.activeElement === first) || (!e.shiftKey && document.activeElement === last)) { e.preventDefault(); (e.shiftKey ? last : first).focus(); }
      }
    };
  }
  shell.querySelector('.skip-link').onclick = e => { e.preventDefault(); shell.querySelector('main').focus(); };
  shell.querySelectorAll('[data-nav]').forEach(btn => { btn.onclick = () => go(btn.dataset.nav); });
  shell.querySelector('[data-logout]').onclick = async () => {
    if (app.querySelector('.score-table') && isDirty() && !await confirmAction('还有未暂存的成绩。放弃修改并退出？')) return;
    const token = Store.token;
    try { await api('POST', '/api/auth/logout'); } catch (e) { /* 本地退出仍有效 */ }
    // Logout belongs to the captured login, even after its page is replaced.
    if (Store.token !== token) return;
    resetClientSession(); go('#/login');
  };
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

/** 读取失败不等于没有记录；只回显服务端实际提供的诊断信息。 */
function errorState(err, retryActionId) {
  return `
  <div class="empty">
    <div class="brick" style="color:var(--bad-fg)">${ICON.alert}</div>
    <h4>读取失败</h4>
    <p>${esc(err.message || '服务暂时不可用')}<br>
       <span class="err-code">${esc(err.error || '连接失败')}</span></p>
    <button class="btn" id="${retryActionId}">重试</button>
  </div>`;
}

/* ---------------- 登录 ---------------- */


/** 学生自助注册（E1-3）：只能给教师已建好的名单补账号，不能凭空造人。 */
async function renderRegister() {
  if (Store.token) resetClientSession();
  app.innerHTML = authLayout('<h2>学生注册</h2><p class="auth-sub" id="registration-policy" role="status">正在确认注册方式…</p><p class="auth-foot"><a href="#/login">返回登录</a></p>', true);
  const gate = Enterprise.scope(app.firstElementChild);
  const options = await Enterprise.authOptions(gate);
  if (!gate.current()) return;
  if (!options.selfRegistrationEnabled) {
    app.querySelector('#registration-policy').textContent = options.available
      ? '学生自助注册暂未开放，请联系教师获取账号。'
      : '暂时无法确认注册方式，请返回登录后重试。';
    return;
  }
  app.innerHTML = authLayout(    `<h2>学生注册</h2><p class="auth-sub">使用班级名册中的学号和姓名创建账号。</p>
    <form id="register-form" novalidate><div id="reg-err" role="alert"></div>
      <div class="field"><label for="reg-sno">学号</label><input class="input" id="reg-sno" autocomplete="username" placeholder="输入学号"></div>
      <div class="field"><label for="reg-name">姓名</label><input class="input" id="reg-name" autocomplete="name" placeholder="与班级名册一致"></div>
      <div class="field"><label for="reg-pwd">口令</label><input class="input" id="reg-pwd" type="password" autocomplete="new-password" placeholder="15–128 个字符" aria-describedby="reg-password-policy"><span class="enterprise-hint" id="reg-password-policy">15–128 个字符，支持空格与 Unicode。前后空格会原样保留。</span></div>
      <div class="field"><label for="reg-pwd2">确认口令</label><input class="input" id="reg-pwd2" type="password" autocomplete="new-password" placeholder="再次输入口令"></div>
      <button class="btn submit" type="submit" id="reg-btn"><span>注册并登录</span></button>
    </form><p class="auth-foot"><a href="#/login">${glyph('chevron-left')}返回登录</a></p>`, true);

  const root = app.firstElementChild, view = Enterprise.scope(root);
  const snoEl = root.querySelector('#reg-sno'), nameEl = root.querySelector('#reg-name');
  const pwdEl = root.querySelector('#reg-pwd'), pwd2El = root.querySelector('#reg-pwd2');
  const btn = root.querySelector('#reg-btn'), errBox = root.querySelector('#reg-err');
  const fail = (msg, el) => {
    if (el) { el.classList.add('invalid'); el.setAttribute('aria-invalid','true'); el.focus(); }
    errBox.innerHTML = `<div class="login-err">${ICON.alert}<div>${esc(msg)}</div></div>`;
  };
  root.querySelector('#register-form').onsubmit = async event => {
    event.preventDefault();
    if (btn.disabled || !view.current()) return;
    errBox.innerHTML = '';
    [snoEl, nameEl, pwdEl, pwd2El].forEach(el => { el.classList.remove('invalid'); el.removeAttribute('aria-invalid'); });
    const sno = snoEl.value.trim(), name = nameEl.value.trim(), password = pwdEl.value;
    if (!sno) return fail('学号不能为空', snoEl);
    if (!name) return fail('姓名不能为空', nameEl);
    const length = Array.from(password).length;
    if (length < 15 || length > 128) return fail('口令须为 15–128 个字符', pwdEl);
    if (password !== pwd2El.value) return fail('两次输入的口令不一致', pwd2El);
    btn.disabled = true; btn.textContent = '注册中…';
    try {
      const result = await api('POST', '/api/auth/register', {sno, name, password});
      if (!view.current()) return;
      await completeAuthentication(result, view);
    } catch (error) {
      if (!view.current()) return;
      btn.disabled = false; btn.textContent = '注册并登录';
      const field = error.body?.fieldErrors?.[0]?.field;
      const target = {sno:snoEl, name:nameEl, password:pwdEl}[field] ||
        (['ALREADY_REGISTERED','NOT_IN_ROSTER'].includes(error.error) ? snoEl : null);
      fail(error.message || '注册失败', target);
    }
  };
  root.querySelector('#register-form').oninput = event => {
    root.querySelectorAll('.demo-roles button').forEach(button => button.setAttribute('aria-pressed','false'));
    event.target.removeAttribute('aria-invalid'); event.target.classList.remove('invalid'); errBox.textContent = '';
  };
}

// Teaching credentials live beside the local fixture, never inside the deployed frontend.
async function demoChoices(root, view) {
  let accounts;
  try {
    const response = await fetch('/demo-accounts.json', {cache:'no-store'});
    if (!response.ok) return;
    accounts = await response.json();
  } catch { return; }
  if (!view.current() || !['teacher','student','password'].every(key => typeof accounts?.[key] === 'string')) return;
  const section = document.createElement('section');
  section.className = 'demo-roles';
  section.innerHTML = '<h3>演示账号 · 选择身份填写</h3><div><button type="button" id="fill-teacher" aria-pressed="false">' + ICON.book + '教师</button><button type="button" id="fill-student" aria-pressed="false">' + glyph('graduation-cap') + '学生</button></div>';
  if (typeof accounts.admin === 'string') {
    section.querySelector('div').insertAdjacentHTML('beforeend','<button type="button" id="fill-admin" aria-pressed="false">' + glyph('layout-dashboard') + '教务</button>');
  }
  root.querySelector('#auth-options').prepend(section);
  const buttons = section.querySelectorAll('button');
  for (const button of buttons) button.onclick = () => {
    const name = root.querySelector('#loginName'), password = root.querySelector('#password');
    name.value = accounts[button.id.slice(5)];
    password.value = accounts.password;
    for (const field of [name, password]) field.dispatchEvent(new Event('input', {bubbles:true}));
    for (const option of buttons) option.setAttribute('aria-pressed', String(option === button));
    root.querySelector('#login-btn').focus();
  };
}

function renderLogin() {
  const state = Store.routeState || {};
  if (Store.token) resetClientSession();
  Store.routeState = null;
  app.innerHTML = authLayout(`<h2>登录工作区</h2><p class="auth-sub">使用教务、教师或学生账号登录。</p>
    <form id="login-form" novalidate><div id="login-err" role="alert"></div>
      <div class="field"><label for="loginName">登录名</label><div class="input-wrap">${glyph('user-round')}<input class="input" id="loginName" autocomplete="username" placeholder="输入登录名"></div></div>
      <div class="field"><label for="password">口令</label><div class="input-wrap">${glyph('key-round')}<input class="input" id="password" type="password" autocomplete="current-password" placeholder="输入口令"><button type="button" class="icon-button" id="eye" aria-label="显示口令" title="显示口令">${glyph('eye')}</button></div></div>
      <button class="btn submit" type="submit" id="login-btn"><span>登录</span></button>
    </form><div id="auth-options"></div>`);
  const root = app.firstElementChild, view = Enterprise.scope(root);
  const nameEl = root.querySelector('#loginName'), passEl = root.querySelector('#password');
  const btn = root.querySelector('#login-btn'), errBox = root.querySelector('#login-err');
  function fieldErr(msg) { return `<div class="login-err">${ICON.alert}<div>${esc(msg)}</div></div>`; }
  if (state.securityNotice || state.expired) errBox.innerHTML = fieldErr(state.securityNotice || '登录已过期，请重新登录');
  root.querySelector('#login-form').onsubmit = async event => {
    event.preventDefault();
    if (btn.disabled || !view.current()) return;
    errBox.innerHTML = '';
    [nameEl, passEl].forEach(el => { el.classList.remove('invalid'); el.removeAttribute('aria-invalid'); });
    const loginName = nameEl.value.trim(), password = passEl.value;
    if (!loginName || !password) {
      const el = !loginName ? nameEl : passEl;
      el.classList.add('invalid'); el.setAttribute('aria-invalid','true');
      errBox.innerHTML = fieldErr(!loginName ? '登录名不能为空' : '口令不能为空'); el.focus(); return;
    }
    btn.disabled = true; btn.textContent = '登录中…';
    try {
      const result = await api('POST', '/api/auth/login', {loginName, password});
      if (!view.current()) return;
      await completeAuthentication(result, view);
    } catch (error) {
      if (!view.current()) return;
      btn.disabled = false; btn.innerHTML = `<span>登录</span>`;
      if (error.error === 'BAD_CREDENTIALS') {
        passEl.value = ''; passEl.classList.add('invalid'); passEl.setAttribute('aria-invalid','true');
        errBox.innerHTML = fieldErr('登录名或口令不正确'); passEl.focus();
      } else errBox.innerHTML = fieldErr(error.message || '登录失败，请重试。');
    }
  };
  root.querySelector('#eye').onclick = event => {
    const show = passEl.type === 'password'; passEl.type = show ? 'text' : 'password';
    const eye = event.currentTarget; eye.innerHTML = glyph(show ? 'eye-off' : 'eye');
    eye.title = show ? '隐藏口令' : '显示口令'; eye.setAttribute('aria-label', eye.title);
  };
  Enterprise.authOptions(view).then(options => {
    if (!view.current()) return;
    if (options.demoMode) demoChoices(root, view);
    root.querySelector('#auth-options').innerHTML = options.selfRegistrationEnabled ? `<p class="auth-foot">首次使用？ <a href="#/register">凭学号注册 </a></p>` : '<p class="auth-foot">账号由学校或任课教师提供。</p>';
  });
  root.querySelector('#login-form').oninput = event => {
    root.querySelectorAll('.demo-roles button').forEach(button => button.setAttribute('aria-pressed','false'));
    event.target.removeAttribute('aria-invalid'); event.target.classList.remove('invalid'); errBox.textContent = '';
  };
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
  const view = Enterprise.scope(app.firstElementChild);
  try {
    data = await api('GET', '/api/teacher/courses');
  } catch (e) {
    if (view.current()) renderCoursesError(e);
    return;
  }
  if (!view.current()) return;

  Learning.catalog(data.items || []);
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
  const mask = document.createElement('dialog');
  mask.className = 'modal-mask';
  mask.innerHTML = `
    <div class="modal">
      <h3>新建课程</h3>
      <div class="sub">课程代码与名称创建后不可修改</div>
      <div class="course-preview" aria-hidden="true"></div>
      <div class="field">
        <label for="c-code">课程代码</label>
        <input class="input" id="c-code" placeholder="2—20 位大写字母、数字或短横线，如 NET-401">
        <div class="err" id="c-code-err" style="display:none"></div>
      </div>
      <div class="field">
        <label for="c-name">课程名称</label>
        <input class="input" id="c-name" maxlength="100" placeholder="如 计算机网络基础">
        <div class="err" id="c-name-err" style="display:none"></div>
      </div>
      <div class="actions">
        <button class="btn ghost" id="c-cancel">取消</button>
        <button class="btn" id="c-submit">创建</button>
      </div>
    </div>`;
  mountModal(mask);
  const view = Enterprise.scope(mask);

  const close = () => mask.close();
  mask.querySelector('#c-cancel').addEventListener('click', close);
  mask.addEventListener('click', e => { if (e.target === mask) close(); });

  const codeEl = mask.querySelector('#c-code');
  const nameEl = mask.querySelector('#c-name');
  const artwork = CoverPicker.attach(mask.querySelector('.course-preview'),nameEl,codeEl);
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
        code: codeEl.value.trim(), name: nameEl.value, coverKey: artwork.key()
      });
      if (!view.current()) return;
      close();
      toast('课程已创建');
      renderCourses();
    } catch (e) {
      if (!view.current()) return;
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
  const mask = document.createElement('dialog');
  mask.className = 'modal-mask';
  mask.innerHTML = `
    <div class="modal">
      <h3>删除课程</h3>
      <div class="sub">将删除 <b>${esc(name)}</b>（<span class="mono">${esc(code)}</span>）。此操作不可恢复。</div>
      <div id="del-err"></div>
      <div class="actions">
        <button class="btn ghost" id="d-cancel">取消</button>
        <button class="btn" id="d-ok">确认删除</button>
      </div>
    </div>`;
  mountModal(mask);
  const view = Enterprise.scope(mask);
  const close = () => mask.close();
  mask.querySelector('#d-cancel').addEventListener('click', close);
  mask.addEventListener('click', e => { if (e.target === mask) close(); });

  mask.querySelector('#d-ok').addEventListener('click', async () => {
    try {
      await api('DELETE', '/api/teacher/courses/' + encodeURIComponent(courseId));
      if (!view.current()) return;
      close();
      toast('课程已删除');
      renderCourses();
    } catch (e) {
      if (!view.current()) return;
      if (e.error === 'HAS_MEMBERS') {
        const r = e.body.relation || {};
        mask.querySelector('#del-err').innerHTML = `
          <div class="notice bad" style="margin:0">
            <div><b>${esc(e.message)}</b><br>
            成员 ${r.memberCount} 人 · 已有草稿成绩 ${r.membersWithDraftScore} 人 · 成绩记录 ${r.scoreRecordCount} 条<br>
            <span class="muted">请先移除课程成员，再删除课程。</span></div>
          </div>`;
      } else {
        mask.querySelector('#del-err').innerHTML = `<div class="notice bad" style="margin:0">${esc(e.message)}</div>`;
      }
    }
  });
}

/* ---------------- 课程工作台（P5） ---------------- */

const ws = { courseId: null, data: null, groupId: null, page: 1, sheet: null, draft: {}, locked: false, tab: 'scores' };
let sheetRequest = 0;

async function renderWorkspace(courseId) {
  ws.sheet = null; ws.draft = {};
  ws.courseId = courseId;
  ws.tab = ws.tab || 'scores';

  app.innerHTML = shell({
    activeKey: 'courses', sideTitle: '课程工作台', sideHtml: skeletonRows(2),
    topIcon: ICON.courses, topTitle: '课程工作台',
    body: skeletonRows(4)
  });
  bindShell();

  const view = Enterprise.scope(app.firstElementChild);
  try {
    const data = await api('GET', `/api/teacher/courses/${encodeURIComponent(courseId)}/members`);
    if (!view.current()) return;
    ws.data = data;
  } catch (e) {
    if (!view.current()) return;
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
  ws.sheet = null; ws.draft = {};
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
  const view = Enterprise.scope(app.firstElementChild), ticket = ++sheetRequest;
  const course = ws.courseId, group = ws.groupId, page = ws.page;
  const current = () => view.current() && ticket === sheetRequest && course === ws.courseId && group === ws.groupId && page === ws.page;
  try {
    const data = await api('GET',
      `/api/teacher/courses/${encodeURIComponent(ws.courseId)}/scoresheets/${encodeURIComponent(group)}?page=${page}&pageSize=50`);
    if (!current()) return;
    ws.sheet = data; ws.page = data.page;
  } catch (e) {
    if (!current()) return;
    ws.sheet = null;
    renderWorkspaceError(e);
    return;
  }
  ws.locked = !!ws.sheet.locked;
  const selected = ws.data.groups.find(g => g.groupId === group);
  if (selected) selected.confirmed = ws.locked;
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
      <span class="grow side-copy"><b>${esc(g.className)}</b><small>${g.memberCount} 人 · ${g.confirmed ? '已确认' : '草稿'}</small></span>
    </button>`).join('');
}

function bindSideGroups() {
  document.querySelectorAll('[data-group]').forEach(el => {
    el.addEventListener('click', async () => {
      const id = el.getAttribute('data-group');
      if (id === ws.groupId) return;
      if (isDirty()) {
        if (!await confirmAction('当前成绩单有未暂存的修改，切换分组会丢失。确定切换吗？')) return;
      }
      ws.groupId = id; ws.page = 1;
      ws.tab = 'scores';
      return PageMotion.local(ws.tab, () => renderWorkspace(ws.courseId));
    });
  });
}

function isDirty() {
  return Boolean(ws.tab === 'scores' && ws.sheet && !ws.locked && ws.sheet.scores.some(ScoreEditor.changed));
}

window.addEventListener('beforeunload', event => {
  if (!app.querySelector('.score-table') || !isDirty()) return;
  event.preventDefault();
  event.returnValue = '';
});

function renderScoresTab() {
  const d = ws.data;
  const sheet = ws.sheet;
  const scores = sheet.scores || [];

  const rows = scores.map(r => {
    const val = ws.draft[r.studentId];
    const empty = val === '' || val === undefined;
    const invalid = !empty && !ScoreEditor.valid(val);
    const hasValue = r.score != null;

    const cell = ScoreEditor.readOnly()
      ? (hasValue
          ? `<div class="score-box">${esc(fmtScore(r.score))}</div>`
          : `<div class="score-box score-blank">${r.examState ? '—' : '未录入'}</div>`)
      : `<input class="score-input${empty ? '' : ' hasvalue'}${invalid ? ' invalid' : ''}" data-student="${esc(r.studentId)}"
             value="${esc(empty ? '' : val)}" aria-describedby="score-hint" aria-label="${esc(r.name)}的成绩" placeholder="未录入" inputmode="decimal">`;

    return `
      <tr class="row-hover" data-row>
        <td class="mono">${esc(r.sno)}</td>
        <td>${esc(r.name)}</td>
        <td>${cell}</td>
        <td class="record-state">${ScoreEditor.statusChip(r.score, r.examState)}</td>
        ${ws.locked ? `<td>${hasValue ? `<button type="button" class="btn text" data-note="${esc(r.studentId)}">${r.feedback ? '查看评语' : '写评语'}</button>` : '—'}</td>` : ''}
      </tr>`;
  }).join('');

  const notRecorded = scores.filter(r => r.score == null && !r.examState).length;
  const weightsLink = `#/campus/weights?sheet=${encodeURIComponent(sheet.scoresheetId)}`;
  const lockedNotice = ws.locked
    ? `<div class="notice neutral">${ICON.lock}<div><b>成绩已公布</b> · ${esc(
        sheet.confirmedAt ? sheet.confirmedAt.replace('T', ' ').slice(0, 16) : '')}
        <div>原成绩单已锁定，可继续写评语。<a href="#/campus/reviews">更正或补录</a>、<a href="#/campus/attempts">补考或重修</a>须经教务审批。</div></div></div>`
    : sheet.componentMode ? `<div class="notice neutral">${ICON.lock}<div><b>分项计分草稿</b> · 总分由各项成绩计算。请在分项计分中修改成绩、登记考试状态或公布。</div></div>` : '';

  const tabBar = workspaceTabs('scores');

  app.innerHTML = shell({
    activeKey: 'courses',
    sideTitle: '教学班',
    sideHtml: sideGroupsHtml(d.groups) + `
      <h2>成员与成绩</h2>
      <div class="side-row"><span class="grow">全部成员</span><span class="meta">${d.memberTotal}</span></div>
      <button class="side-row" id="bulk-btn"><span class="grow">按班批量加入</span></button>`,
    topIcon: ICON.courses,
    topTitle: d.name,
    topMeta: `${d.code} · ${d.memberTotal} 名成员 · ${d.groupCount} 个班级分组`,
    topRight: ws.locked ? `<button class="btn ghost" id="export-sheet">${glyph('download')}导出成绩 CSV</button>` : `<button class="btn" id="bulk-top">${ICON.plus}批量加入</button>`,
    body: `${pageIntro('课程工作台',d.name,`${d.code} · ${d.memberTotal} 名成员`)}${tabBar}
      ${lockedNotice}
      <div class="sheet-tools">
        <select class="input" id="group-select" aria-label="班级分组" style="width:240px">
          ${(d.groups || []).map(g => `<option value="${esc(g.groupId)}" ${g.groupId === ws.groupId ? 'selected' : ''}>${esc(g.className)}</option>`).join('')}
        </select>
        ${ws.locked ? '<span class="chip ok">已确认 · 已公布</span>' : '<span class="chip warn">草稿 · 未确认</span>'}
        <div class="grow"></div>
        <span class="muted">版本 v${sheet.version}</span>
      </div>
      <div class="sheet-grid">
      <div class="panel sheet-panel"><div class="panel-head"><h3>班级成绩册</h3><div class="spacer"></div>
        ${sheet.componentMode ? `<a class="btn ghost" href="${weightsLink}">${ws.locked ? '查看分项' : '编辑分项'}</a>`
          : ws.locked ? '' : `<button class="btn ghost" id="paste-scores">${glyph('clipboard-list')}粘贴录分</button><button class="btn ghost" id="next-unfilled" ${notRecorded ? '' : 'disabled'}>${glyph('list-end')}下一项空分</button>`}</div>
        ${ScoreEditor.progress()}
        ${ScoreEditor.toolbar()}
        <table class="score-table${ws.locked ? ' is-locked' : ''}">
          <thead><tr><th>学号</th><th>姓名</th><th>成绩</th><th>状态</th>${ws.locked ? '<th>教师反馈</th>' : ''}</tr></thead>
          <tbody>${rows || `<tr><td colspan="${ws.locked ? 5 : 4}">${emptyState({ icon: ICON.users, title: '该分组没有成员', desc: '成员被全部移除后不会残留空分组。' })}</td></tr>`}</tbody>
        </table>
        <div id="score-no-match" hidden>本页没有匹配的学生 <button type="button" class="btn text" id="score-reset">清除筛选</button></div>
      </div>
      ${ScoreEditor.analysis()}
      </div>
      ${sheet.total > sheet.pageSize ? `<nav class="sheet-pages" aria-label="成绩单分页"><button class="btn ghost" data-sheet-page="${sheet.page-1}" ${sheet.page<=1?'disabled':''}>上一页</button><span>第 ${sheet.page} / ${Math.ceil(sheet.total/sheet.pageSize)} 页</span><button class="btn ghost" data-sheet-page="${sheet.page+1}" ${sheet.page*sheet.pageSize>=sheet.total?'disabled':''}>下一页</button></nav>` : ''}
      <div id="ws-msg" role="status" style="margin-top:14px"></div>
      ${ScoreEditor.readOnly() ? '' : '<p class="score-hint" id="score-hint">填写 0–100 分，最多一位小数。留空表示未录入。<span>Enter 下一行 · Shift + Enter 上一行 · Ctrl / ⌘ + S 暂存</span></p>'}`,
    footLeft: `<span>全班 ${sheet.total} 人</span><span>${ws.locked ? '成绩已公布' : '暂存后学生仍不可见'}</span>`,
    footRight: ws.locked
      ? '<span class="chip neutral">原成绩单已锁定</span>'
      : sheet.componentMode ? `<a class="btn primary" href="${weightsLink}">前往分项计分</a>`
      : `<span id="draft-indicator" role="status">已暂存</span><button class="btn ghost" id="ws-save">${glyph('notebook-pen')}暂存草稿</button>
         <button class="btn" id="ws-confirm">${glyph('file-check-2')}最终确认</button>`
  });
  bindShell();
  bindSideGroups();
  bindWorkspaceActions();
}

function bindWorkspaceActions() {
  const exportBtn = document.getElementById('export-sheet');
  if (exportBtn) exportBtn.onclick = () => Gradebook.exportSheet(exportBtn, ws.courseId, ws.groupId);
  document.querySelectorAll('[data-note]').forEach(b => b.onclick = () => {
    const row = ws.sheet.scores.find(r => r.studentId === b.dataset.note);
    Gradebook.noteEditor(row, ws.courseId, ws.groupId, loadSheet);
  });
  document.querySelectorAll('[data-sheet-page]').forEach(b => b.onclick = async () => {
    if (isDirty() && !await confirmAction('当前页有未暂存的修改。要放弃修改并翻页吗？')) return;
    ws.page = Number(b.dataset.sheetPage); loadSheet();
  });
  const bulkTop = document.getElementById('bulk-top');
  if (bulkTop) bulkTop.addEventListener('click', () => openBulk());
  const bulkSide = document.getElementById('bulk-btn');
  if (bulkSide) bulkSide.addEventListener('click', () => openBulk());

  const sel = document.getElementById('group-select');
  if (sel) sel.addEventListener('change', async () => {
    if (isDirty() && !await confirmAction('当前成绩单有未暂存的修改。要放弃修改并切换分组吗？')) { sel.value=ws.groupId; return; }
    ws.groupId = sel.value; ws.page = 1;
    return PageMotion.local(ws.tab, () => renderWorkspace(ws.courseId));
  });

  document.querySelectorAll('[data-tab]').forEach(b => b.addEventListener('click', async () => {
    if (b.dataset.tab === ws.tab) return;
    // Overview changes the route; the shared route guard asks once about unsaved scores.
    if (b.dataset.tab === 'overview') { go('#/teacher/courses/' + encodeURIComponent(ws.courseId) + '?view=overview'); return; }
    if (ws.tab === 'scores' && isDirty() && !await confirmAction('当前页有未暂存的修改。要放弃修改并切换吗？')) return;
    ws.tab = b.getAttribute('data-tab');
    return PageMotion.local(ws.tab, () => ws.tab === 'members' ? renderMembersTab() : loadSheet());
  }));

  if (ws.tab !== 'scores') return;
  const paste = document.getElementById('paste-scores');
  if (paste) paste.onclick = Learning.openPaste;
  ScoreEditor.bind();
}

function reviewPublication() {
  const msg = document.getElementById('ws-msg');
  if (isDirty()) { msg.innerHTML='<div class="notice warn">请先暂存当前页的修改，再最终确认。</div>'; msg.scrollIntoView({block:'nearest'}); return; }
  const group = ws.data.groups.find(g => g.groupId === ws.groupId);
  const d = document.createElement('dialog'); d.className = 'modal-mask publish-dialog';
  d.innerHTML = `<div class="modal"><div class="dialog-icon">${glyph('file-check-2')}</div><h3>公布本班成绩？</h3><p class="sub">公布后学生即可查看，整班分数将锁定，不能撤回。</p><dl class="publish-facts"><dt>课程</dt><dd>${esc(ws.data.name)}</dd><dt>班级</dt><dd>${esc(group.className)}</dd><dt>本班成员</dt><dd>${ws.sheet.total} 名</dd><dt>核对版本</dt><dd>v${ws.sheet.version}</dd></dl><div class="actions"><button class="btn ghost" id="publish-cancel" autofocus>返回检查</button><button class="btn" id="publish-now">${glyph('file-check-2')}确认公布</button></div></div>`;
  mountModal(d);
  d.querySelector('#publish-cancel').onclick = () => d.close();
  d.querySelector('#publish-now').onclick = () => { d.close(); confirmSheet(); };
}

async function saveDraft(version = ws.sheet.version) {
  const msg = document.getElementById('ws-msg'), view = Enterprise.scope(app.firstElementChild);
  msg.innerHTML = '';
  const bad = (ws.sheet.scores || []).filter(r => {
    const v = String(ws.draft[r.studentId] === undefined ? '' : ws.draft[r.studentId]).trim();
    return v !== '' && !ScoreEditor.valid(v);
  });
  if (bad.length > 0) {
    msg.innerHTML = `<div class="notice bad">${ICON.alert}<div>存在非法分数，本次没有保存任何一行：
      ${bad.map(r => `<b>${esc(r.name)}</b> · ${esc(r.sno)} · ${esc(ws.draft[r.studentId])}`).join('；')}
      <br><span class="muted">分数必须为 0—100 且最多一位小数；不做部分保存。</span></div></div>`;
    document.querySelector('input.score-input.invalid')?.focus();
    return;
  }

  const submitted = ScoreEditor.edits();
  if (!submitted.length) return;
  const restore = ScoreEditor.busy();
  const saveBtn = document.getElementById('ws-save');
  const label = saveBtn.innerHTML;
  saveBtn.textContent = '暂存中…';
  try {
    const res = await api('PUT',
      `/api/teacher/courses/${encodeURIComponent(ws.courseId)}/scoresheets/${encodeURIComponent(ws.groupId)}`,
      { version, scores: submitted });
    if (!view.current() || !msg.isConnected) return;
    if (!Number.isInteger(res?.version) || res.version !== version + 1) {
      throw new Error('未能核实保存结果，请重新核对成绩。');
    }
    ws.sheet.version = res.version;
    toast('已暂存草稿（v' + res.version + '）');
    await loadSheet();
  } catch (e) {
    if (!view.current() || !msg.isConnected) return;
    restore();
    saveBtn.innerHTML = label;
    if (e.error === 'STALE_VERSION' && Array.isArray(e.body.latestValues)) {
      ScoreEditor.conflict(msg, e.body, submitted);
      return;
    }
    if (e.error === 'SHEET_LOCKED') {
      msg.innerHTML = `<div class="notice neutral">${ICON.lock}<div>${esc(e.message)}（只读，未写入任何数据）</div></div>`;
      return;
    }
    msg.innerHTML = `<div class="notice bad">${ICON.alert}<div>暂存失败：${esc(e.message)}<br>
      <span class="muted">输入仍保留在页面上。</span></div></div>`;
    msg.scrollIntoView({block:'nearest'});
  }
}

async function confirmSheet() {
  const msg = document.getElementById('ws-msg'), view = Enterprise.scope(app.firstElementChild);
  if (isDirty()) { msg.innerHTML = '<div class="notice warn">请先暂存当前页的修改，再最终确认。</div>'; return; }
  msg.innerHTML = '';
  const restore = ScoreEditor.busy();
  const btn = document.getElementById('ws-confirm'), label = btn.innerHTML;
  btn.textContent = '确认中…';
  try {
    const result = await api('POST',
      `/api/teacher/courses/${encodeURIComponent(ws.courseId)}/scoresheets/${encodeURIComponent(ws.groupId)}/confirm?version=${ws.sheet.version}`);
    if (result?.status !== 'CONFIRMED' || result.locked !== true) throw new Error('公布结果未能核实，请刷新后核对。');
    if (!view.current() || !msg.isConnected) return;
    toast('已最终确认，整班转为只读');
    await loadSheet();
  } catch (e) {
    if (!view.current() || !msg.isConnected) return;
    restore();
    btn.innerHTML = label;
    if (e.error === 'STALE_VERSION' || e.error === 'SHEET_LOCKED') {
      msg.innerHTML = `<div class="notice warn">${esc(e.message)} <button class="btn ghost" id="reload-review">重新核对</button></div>`;
      document.getElementById('reload-review').onclick = async () => {
        if (!isDirty() || await confirmAction('放弃本页修改并重新核对？')) loadSheet();
      };
      msg.scrollIntoView({block:'nearest'});
      return;
    }
    if (e.error === 'INCOMPLETE_SHEET') {
      const missing = e.body.notRecorded || [], invalid = e.body.invalid || [];
      const student = row => `${esc(row.name)}（${esc(row.sno)}）`;
      const next = document.getElementById('next-unfilled');
      const canJump = !next.disabled && missing.some(row => ws.sheet.scores.some(r => r.studentId === row.studentId));
      const first = missing[0];
      const target = Math.ceil(first?.position / ws.sheet.pageSize);
      const acrossPages = !canJump && Number.isInteger(target) && target > 0 && target !== ws.page;
      const jumpLabel = canJump ? '定位本页空分' : `定位第 ${target} 页空分`;
      msg.innerHTML = `<div class="notice bad">${ICON.alert}<div>
        <b>${esc(e.message)}</b>
        ${missing.length ? `<p>待补录 ${missing.length} 人 · ${missing.slice(0,3).map(student).join('、')}</p>` : ''}
        ${missing.length > 3 ? `<details><summary>其余 ${missing.length - 3} 人</summary>${missing.slice(3).map(student).join('、')}</details>` : ''}
        ${invalid.length ? `<p>请核对分数 · ${invalid.map(r => student(r) + ' ' + esc(r.value)).join('、')}</p>` : ''}
        ${canJump || acrossPages ? `<button type="button" class="btn ghost" id="fix-missing">${jumpLabel}</button>` :
          '<span class="muted">已检查全班成绩，请按学号核对其他页面或刷新名单。</span>'}
      </div></div>`;
      if (canJump) msg.querySelector('#fix-missing').onclick = () => next.click();
      if (acrossPages) msg.querySelector('#fix-missing').onclick = async () => {
        if (isDirty()) { toast('请先暂存当前页的修改。', true); return; }
        const sheetId = ws.sheet.scoresheetId;
        ws.page = target;
        await loadSheet();
        if (ws.sheet?.scoresheetId !== sheetId || ws.page !== target || ws.tab !== 'scores') return;
        const field = [...app.querySelectorAll('.score-input')].find(el => el.dataset.student === first.studentId);
        if (field && !field.value.trim()) field.focus();
        else toast('名单或成绩有更新，请重新核对空分。', true);
      };
      msg.scrollIntoView({block:'nearest'});
      return;
    }
    msg.innerHTML = `<div class="notice bad">${ICON.alert}<div>${esc(e.message)}</div></div>`;
    msg.scrollIntoView({block:'nearest'});
  }
}

function renderMembersTab() {
  const d = ws.data;
  const groups = d.groups || [];
  const members = d.members || [];

  const tabBar = workspaceTabs('members');

  const groupBlocks = groups.map(g => {
    const rows = members.filter(m => m.groupId === g.groupId).map(m => `
      <tr class="row-hover">
        <td class="mono" style="width:130px">${esc(m.sno)}</td>
        <td>${esc(m.name)}</td>
        <td style="width:200px"><span class="muted">加入时班级：${esc(m.joinedClassName)}</span></td>
        <td style="width:120px">${m.examState ? `<span class="chip info">${ScoreEditor.examLabel(m.examState)}</span>`
          : m.hasDraftScore ? (g.confirmed ? '<span class="chip ok">已公布</span>' : '<span class="chip warn">有草稿成绩</span>')
          : m.hasComponents ? '<span class="chip warn">分项待补齐</span>' : '<span class="chip">无成绩</span>'}</td>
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
          <span class="muted">加入时班级快照，学生转班后不变</span>
        </div>
        <table class="member-table">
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
    topRight: `<button class="btn" id="bulk-top">${ICON.plus}批量加入</button>`,
    body: `${pageIntro('课程工作台',d.name,`${d.code} · ${d.memberTotal} 名成员`)}${tabBar}
      ${members.length ? `<div class="collection-tools">
        <label class="input-wrap">${ICON.search}<input class="input" type="search" id="member-search" maxlength="100"
          aria-label="查找课程成员" placeholder="姓名、学号或班级"></label>
        <span id="member-count" role="status"></span>
      </div>` : ''}
      <div id="ws-msg"></div>
      ${groupBlocks || emptyState({ icon: ICON.users, title: '还没有成员', desc: '按班批量加入后才有分组。' })}`,
    footLeft: `<span>${d.memberTotal} 名成员</span><span>${d.groupCount} 个分组</span>`,
    footRight: '成员区 · 按加入时班级分组'
  });
  bindShell();
  bindSideGroups();
  bindWorkspaceActions();

  const search = app.querySelector('#member-search');
  if (search) {
    const groups = [...app.querySelectorAll('.member-table')].map(table => ({
      panel:table.closest('.panel'),
      entries:[...table.querySelectorAll('tbody .row-hover')].map(row => ({
        row, text:[...row.cells].slice(0,3).map(cell=>cell.textContent).join(' ').toLowerCase()
      }))
    }));
    const count = app.querySelector('#member-count');
    search.oninput = () => {
      const term = search.value.trim().toLowerCase();
      let found = 0;
      for (const {panel,entries} of groups) {
        const before = found;
        for (const {row,text} of entries) {
          row.hidden = !text.includes(term);
          if (!row.hidden) found++;
        }
        panel.hidden = Boolean(term) && before === found;
      }
      count.textContent = found ? `显示 ${found} / ${members.length} 人` : '没有匹配的成员';
    };
    search.oninput();
  }
  const view = Enterprise.scope(app.firstElementChild);
  document.querySelectorAll('[data-remove]').forEach(btn => {
    btn.addEventListener('click', async () => {
      try {
        await api('DELETE',
          `/api/teacher/courses/${encodeURIComponent(ws.courseId)}/members/${encodeURIComponent(btn.getAttribute('data-remove'))}`);
        if (!view.current()) return;
        toast('已移除成员');
        await renderWorkspace(ws.courseId);
      } catch (e) {
        if (!view.current()) return;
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
  if (isDirty()) { toast('请先暂存当前页的修改，再批量加入成员。', true); return; }
  const pageView = Enterprise.scope(app.firstElementChild);
  // 先取共享目录的班级列表
  let classes;
  try {
    classes = (await api('GET', '/api/classes')).items || [];
    if (!pageView.current() || isDirty() || app.querySelector('dialog[open]')) return;
  } catch (e) {
    if (!pageView.current()) return;
    toast(e.message, true);
    return;
  }

  const mask = document.createElement('dialog');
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
  mountModal(mask);
  const view = Enterprise.scope(mask);
  let saving = false, previewId = 0, reviewedClass = null;
  const close = () => { if (!saving) mask.close(); };
  mask.querySelector('#b-cancel').addEventListener('click', close);
  mask.addEventListener('click', e => { if (e.target === mask) close(); });

  const classSel = mask.querySelector('#b-class');
  const previewBox = mask.querySelector('#b-preview');
  const runBtn = mask.querySelector('#b-run');

  const previewBtn = mask.querySelector('#b-preview-btn');
  classSel.onchange = () => {
    previewId++;
    reviewedClass = null;
    runBtn.disabled = true;
    previewBtn.disabled = false;
    previewBox.textContent = '已更换班级，请重新预览。';
  };
  previewBtn.addEventListener('click', async () => {
    const id = ++previewId, classId = classSel.value;
    reviewedClass = null;
    previewBtn.disabled = runBtn.disabled = true;
    previewBox.textContent = '正在核对成员…';
    try {
      const p = await api('POST', `/api/teacher/courses/${encodeURIComponent(ws.courseId)}/members:bulk`,
        { dryRun: true, classId });
      if (!view.current() || id !== previewId || classSel.value !== classId) return;
      reviewedClass = classId;
      const sample = (p.sample || []).map(s =>
        `<li><span class="mono">${esc(s.sno)}</span> ${esc(s.name)} — ${s.action === 'ADD' ? '将加入' : '已在课程中'}</li>`).join('');
      previewBox.innerHTML = `
        <div class="notice" style="margin-bottom:0">
          <div><b>${esc(p.className)}</b>：该班 ${p.classStudentCount} 人，
          已在课程 ${p.alreadyMember} 人，本次将加入 <b>${p.toAdd}</b> 人。
          <ul style="margin:8px 0 0 18px">${sample}</ul></div>
        </div>`;
      runBtn.disabled = !(p.toAdd > 0);
    } catch (e) {
      if (!view.current() || id !== previewId) return;
      previewBox.innerHTML = `<div class="notice bad" style="margin-bottom:0">${esc(e.message)}</div>`;
    } finally {
      if (view.current() && id === previewId) previewBtn.disabled = false;
    }
  });

  runBtn.addEventListener('click', async () => {
    if (saving || !reviewedClass || reviewedClass !== classSel.value) return;
    saving = true;
    classSel.disabled = previewBtn.disabled = runBtn.disabled = mask.querySelector('#b-cancel').disabled = true;
    try {
      const r = await api('POST', `/api/teacher/courses/${encodeURIComponent(ws.courseId)}/members:bulk`,
        { dryRun: false, classId: reviewedClass });
      if (!view.current()) return;
      saving = false;
      close();
      toast(`已加入 ${r.added} 人，跳过 ${r.skipped} 人`);
      ws.groupId = null;
      await renderWorkspace(ws.courseId);
    } catch (e) {
      if (!view.current()) return;
      saving = false;
      reviewedClass = null;
      classSel.disabled = previewBtn.disabled = mask.querySelector('#b-cancel').disabled = false;
      previewBox.innerHTML = `<div class="notice bad" style="margin-bottom:0">${esc(e.message)}</div>`;
    }
  });
}

/* ---------------- 学生：我的课程与成绩（P6） ---------------- */

async function renderStudentGrades(filter) {
  const active = ['PASSED','FAILED','PUBLISHED','UNPUBLISHED','ABSENT','DEFERRED'].includes(filter) ? filter : 'ALL';
  let fetchedAt;

  let me, data;

  if (stuCache && stuCache.token === Store.token && app.querySelector('[data-page="student-grades"]')) {
    // 已经加载过：直接复用，切筛选不再打接口（也就不会闪骨架）
    fetchedAt = stuCache.fetchedAt;
    me = stuCache.me;
    data = stuCache.data;
  } else {
    app.innerHTML = shell({
      activeKey: 'grades', sideTitle: '我的课程与成绩', sideHtml: skeletonRows(2),
      topIcon: ICON.grades, topTitle: '我的课程与成绩',
      body: skeletonRows(4)
    });
    bindShell();

    const view = Enterprise.scope(app.firstElementChild), token = Store.token;
    try {
      [me,data] = await Promise.all([api('GET','/api/student/me'), api('GET','/api/student/courses')]);
      if (!view.current()) return;
      fetchedAt = nowText();
      stuCache = { me, data, token, fetchedAt };
    } catch (e) {
    if (!view.current()) return;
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
    : allItems.filter(c => active === 'UNPUBLISHED' || active === 'PUBLISHED'
        ? c.publishStatus === active
        : c.passStatus === active || c.examState === active);
  const counts = {
    ALL: allItems.length,
    PASSED: allItems.filter(c => c.passStatus === 'PASSED').length,
    FAILED: allItems.filter(c => c.passStatus === 'FAILED').length,
    PUBLISHED: allItems.filter(c => c.publishStatus === 'PUBLISHED').length,
    UNPUBLISHED: allItems.filter(c => c.publishStatus === 'UNPUBLISHED').length
  };

  for (const state of ['ABSENT', 'DEFERRED']) {
    const count = allItems.filter(c => c.examState === state).length;
    if (count || active === state) counts[state] = count;
  }
  const classLabel = me.classId ? me.className : (me.classLabel || '未分班');

  const rows = items.map((c, index) => {
    const published = c.publishStatus === 'PUBLISHED' && c.score != null;
    const scoreCell = published
      ? `<span class="mono" style="font-size:19px;font-weight:700;${c.passStatus === 'PASSED' ? 'color:var(--ok-fg)' : ''}">${fmtScore(c.score, true)}</span>`
      : '<span class="dash-score" style="font-size:17px">—</span>';
    const chip = !published
      ? `<span class="chip warn">${esc(c.statusLabel || '未公布')}</span>`
      : (c.passStatus === 'PASSED' ? '<span class="chip ok">已通过</span>' : '<span class="chip bad">未通过</span>');
    return `
      <tr class="row-hover" data-order="${index}" data-name="${esc(c.name)}" data-search="${esc((c.name+' '+c.code).toLocaleLowerCase())}" data-score="${published&&c.score!=null?Number(c.score):-1}">
        <td class="book-cell">${Volumes.cover(c,allItems.indexOf(c))}</td>
        <td>
          <a class="row-link" aria-label="查看${esc(c.name)}的课程详情" href="#/student/courses/${encodeURIComponent(c.courseId)}">课程详情</a>
          <div class="muted mono">${esc(c.code)}</div>
        </td>
        <td style="width:120px;text-align:right">${scoreCell}</td>
        <td style="width:100px;text-align:right">${chip}</td>
      </tr>`;
  }).join('');

  const filtersHtml = [
    ['ALL', '全部课程', counts.ALL],
    ['PUBLISHED', '已公布', counts.PUBLISHED],
    ['PASSED', '已通过', counts.PASSED],
    ['FAILED', '未通过', counts.FAILED],
    ['UNPUBLISHED', '未公布', counts.UNPUBLISHED],
    ...['ABSENT','DEFERRED'].filter(key => key in counts).map(key => [key, labelOf(key), counts[key]])
  ].map(([k, label, n]) => `
    <button class="side-row ${active === k ? 'active' : ''}" data-filter="${k}">
      <span class="grow">${label}</span><span class="meta">${n} 门</span>
    </button>`).join('');

  const emptyBlock = active === 'ALL'
    ? emptyState({
        icon: ICON.book, title: '还没有加入任何课程',
        desc: '任课教师将你加入课程后，这里会显示课程和成绩。'
      })
    : emptyState({
        icon: ICON.search, tone: 'search',
        title: '当前筛选没有课程',
        desc: `没有「${labelOf(active)}」的课程，可返回查看全部 ${counts.ALL} 门课程。`,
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
    topRight: `<button class="btn ghost icon-button" id="refresh-grades" title="刷新成绩" aria-label="刷新成绩">${glyph('refresh-cw')}</button><a class="btn ghost btn-link" href="#/student/report">${glyph('file-text')}个人成绩单</a>`,
    body: `
      ${Gradebook.studentStrip(allItems,active)}
      <div class="student-course-tools"><div class="input-wrap">${ICON.search}<input class="input" type="search" id="student-course-search" aria-label="搜索我的课程" placeholder="查找课程名称或代码"></div><select class="input" id="student-status" aria-label="按公布或通过状态筛选">${Object.keys(counts).map(key => `<option value="${key}" ${active === key ? 'selected' : ''}>${key === 'ALL' ? '全部课程' : labelOf(key)}（${counts[key]}）</option>`).join('')}</select><select class="input" id="student-course-sort" aria-label="课程排序"><option value="original">课程顺序</option><option value="name">课程名称</option><option value="score">分数从高到低</option></select></div>
      <div class="list-heading"><h2>${active === 'ALL' ? '我的课程' : labelOf(active)+'课程'}</h2><span class="hint" id="student-match-count" role="status">${items.length} 门</span>${items.length ? `<button type="button" class="btn" id="open-volume">${glyph('book-open')}翻阅成绩</button>` : ''}</div>
      <div class="panel volume-case">
        ${items.length === 0 ? emptyBlock : `
          <table class="student-courses">
            <thead><tr><th></th><th>课程</th><th style="text-align:right">分数</th><th style="text-align:right">状态</th></tr></thead>
            <tbody>${rows}</tbody>
          </table>`}
      </div>
      <div id="student-search-empty" hidden>${emptyState({icon:ICON.search,title:'没有匹配的课程',desc:'试试其他名称或课程代码。',action:'清除搜索',actionId:'student-clear-search'})}</div>
      <p class="grade-legend">${ICON.clock} 未公布的课程不计入均分，已公布的 0 分计入。${counts.ABSENT || counts.DEFERRED ? '缺考和缓考暂不计入均分。' : ''}通过线 60 分 · 更新于 ${esc(fetchedAt)}</p>`
  });
  bindShell();

  document.querySelectorAll('[data-filter]').forEach(b => {
    b.addEventListener('click', () => {
      const k = b.getAttribute('data-filter');
      go(k === 'ALL' ? '#/student/grades' : '#/student/grades?status=' + k);
    });
  });
  document.getElementById('student-status').onchange = event => {
    const key = event.target.value;
    go(key === 'ALL' ? '#/student/grades' : '#/student/grades?status=' + key);
  };
  document.getElementById('refresh-grades').onclick = () => { stuCache=null; renderStudentGrades(active); };
  Learning.bindStudentTools();
  Volumes.bind(items,me);
  const cf = document.getElementById('clear-filter');
  if (cf) cf.addEventListener('click', () => go('#/student/grades'));
}

function labelOf(k) {
  return { PASSED: '已通过', FAILED: '未通过', PUBLISHED: '已公布', UNPUBLISHED: '未公布', ABSENT: '缺考', DEFERRED: '缓考' }[k] || k;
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
let directoryRequest = 0;
let directoryTimer = null;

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

  const view = Enterprise.scope(app.firstElementChild);
  try {
    const res = await api('GET', '/api/classes');
    if (!view.current()) return;
    dir.classes = res.items || [];
    dir.err = null;
  } catch (e) {
    if (!view.current()) return;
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
  clearTimeout(directoryTimer);
  const ticket = ++directoryRequest, view = Enterprise.scope(app.firstElementChild), classId = dir.classId;
  const current = () => ticket === directoryRequest && view.current() && classId === dir.classId;
  const qs = new URLSearchParams();
  if (dir.q) qs.set('q', dir.q);
  qs.set('page', String(dir.page));
  qs.set('pageSize', String(dir.pageSize));
  try {
    const response = await api('GET',
      `/api/classes/${encodeURIComponent(dir.classId)}/students?` + qs.toString());
    if (!current()) return;
    dir.data = response;
    dir.err = null;
    // 数据可能已变（新增/删除学生），上一轮删除被拒的关联数不再可信
    dir.relation = null;
  } catch (e) {
    if (!current()) return;
    dir.data = null;
    dir.err = e;
  }
  const input = document.activeElement;
  const focused = input?.id === 'stu-search';
  const caret = focused ? input.selectionStart : 0;
  paintDirectory();
  if (focused) { const next=document.getElementById('stu-search'); next?.focus({preventScroll:true}); next?.setSelectionRange(caret,caret); }
}

function classRowHtml(c) {
  const active = c.classId === dir.classId ? ' active' : '';
  return `<button class="side-row${active}" data-class="${esc(c.classId)}" ${c.name.includes(dir.classFilter) ? '' : 'hidden'}>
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
      <input class="input" id="class-search" aria-label="搜索班级" placeholder="搜索班级" value="${esc(dir.classFilter)}">
    </div>
    ${dir.classes.map(classRowHtml).join('')}
    <p class="muted" data-no-class role="status" ${dir.classFilter && !shown.length ? '' : 'hidden'}>没有匹配的班级</p>
    <h2>快捷操作</h2>
    <button class="side-row" id="new-class-side"><span class="grow">＋ 新建班级</span></button>
    <button class="side-row" id="batch-add-side" ${dir.classes.length ? '' : 'disabled'}><span class="grow">添加学生</span></button>`;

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
    topRight: `<button class="btn ghost" id="rename-class">${glyph('square-pen')}重命名</button>
               <button class="btn secondary" id="import-students">${glyph('upload')}批量导入</button>
               <button class="btn" id="add-student">${ICON.plus}添加学生</button>`,
    body: pageIntro('班级目录', current.name) + bodyHtml,
    footLeft: `<span>${dir.classes.length} 个班级</span>
      <span>${totalStudents} 名学生</span>
      <span>当前班级 ${current.studentCount} 名学生</span>`,
    footRight: '数据更新于 ' + nowText()
  });
  bindShell();
  bindDirectorySide();

  const rs = document.getElementById('retry-students');
  if (rs) rs.addEventListener('click', () => loadStudents());

  document.getElementById('import-students')?.addEventListener('click', () => DirectoryTools.openImport(current));
  app.querySelectorAll('[data-transfer-student]').forEach(button => {
    button.onclick = () => {
      const student = (dir.data?.items || []).find(item => item.studentId === button.dataset.transferStudent);
      if (student) DirectoryTools.openTransfer(student, current);
    };
  });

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
    const searchView = Enterprise.scope(searchEl);
    searchEl.addEventListener('input', () => {
      // 旧响应可能在下一次搜索发出前到达，立即作废，避免重绘吞掉新输入。
      directoryRequest += 1;
      clearTimeout(directoryTimer);
      const v = searchEl.value;
      directoryTimer = setTimeout(() => {
        if (!searchView.current()) return;
        dir.q = v.trim();
        dir.page = 1;
        loadStudents();
      }, 320);
    });
    // 回车立即搜，不等防抖
    searchEl.addEventListener('keydown', e => {
      if (e.key === 'Enter') {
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
    <div class="directory-tools">
      <label class="input-wrap">${ICON.search}<input class="input" id="stu-search" aria-label="搜索学生" placeholder="按学号或姓名搜索" value="${esc(dir.q)}"></label>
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
        <td class="student-row-actions">
          <button type="button" class="btn text" data-transfer-student="${esc(s.studentId)}" aria-label="为${esc(s.name)}转班">转班</button>
          <button class="btn text danger" data-del-student="${esc(s.studentId)}"
                  data-name="${esc(s.name)}" data-sno="${esc(s.sno)}">删除</button>
        </td>
      </tr>`).join('');
    tableHtml = `
      <table class="directory-table">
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
         <br><span class="muted">保留班级档案可确保历史成绩仍可查询。</span></div>
       </div>`
    : (current.studentCount === 0
        ? `<div class="notice ok" style="margin:12px 0 0">${ICON.check}<div>
             本班人数为 0。若也未被历史课程分组引用，即可删除。</div></div>`
        : `<div class="notice" style="margin:12px 0 0">${ICON.alert}<div>
           有学生或历史课程引用的班级不能删除。</div></div>`);

  return `
    ${toolbar}
    <div class="panel">${tableHtml}</div>
    <div class="class-details">
      <div style="display:flex;align-items:center;gap:10px;margin-bottom:12px">
        <h3 style="margin:0;font-size:14px">班级信息</h3>
        <div class="grow"></div>
        <button class="btn text danger" id="del-class">删除班级</button>
      </div>
      <div class="class-facts">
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
      const rows = [...document.querySelectorAll('[data-class]')];
      rows.forEach(row => { row.hidden = !row.querySelector('.grow').textContent.includes(dir.classFilter); });
      document.querySelector('[data-no-class]').hidden = !dir.classFilter || rows.some(row => !row.hidden);
    });
  }
}

/* ---- 新建 / 重命名班级 ---- */

function openClassModal(mode, current) {
  const isCreate = mode === 'create';
  const mask = document.createElement('dialog');
  mask.className = 'modal-mask';
  mask.innerHTML = `
    <div class="modal">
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
  mountModal(mask);
  const view = Enterprise.scope(mask);
  const close = () => mask.close();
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
        if (!view.current()) return;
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
        if (!view.current()) return;
      close();
        toast('已重命名');
        renderDirectory();
      }
    } catch (e) {
      if (!view.current()) return;
      okBtn.disabled = false;
      // 名称冲突与「目标已消失」必须是两种提示
      if (e.error === 'NAME_TAKEN' || e.error === 'VALIDATION_FAILED') {
        nameEl.classList.add('invalid');
        errEl.style.display = 'block';
        errEl.textContent = e.message;
      } else if (e.error === 'NOT_FOUND') {
        if (!view.current()) return;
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
  const mask = document.createElement('dialog');
  mask.className = 'modal-mask';
  mask.innerHTML = `
    <div class="modal">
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
        <div class="muted" style="padding:8px 0">由系统生成，创建成功后一次性显示</div>
      </div>
      <div id="stu-result"></div>
      <div class="actions">
        <button class="btn ghost" id="stu-cancel">取消</button>
        <button class="btn ghost" id="stu-preview">预览账号</button>
        <button class="btn" id="stu-create">创建</button>
      </div>
    </div>`;
  mountModal(mask);
  const view = Enterprise.scope(mask);

  const snoEl = mask.querySelector('#stu-sno');
  const nameEl = mask.querySelector('#stu-name');
  const snoErr = mask.querySelector('#sno-err');
  const nameErr = mask.querySelector('#name-err');
  const resultBox = mask.querySelector('#stu-result');
  const createBtn = mask.querySelector('#stu-create');
  const previewBtn = mask.querySelector('#stu-preview');

  let done = false;
  function close() {
    const refresh = done && view.current();
    mask.close();
    if (refresh) renderDirectory();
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
      if (!view.current()) return;
      resultBox.innerHTML = `<div class="notice">
        ${ICON.clock}<div>预览：将使用登录名 <b class="mono">${esc(r.preview.loginName)}</b>，
        口令创建成功后才显示。预览不落库。</div></div>`;
    } catch (e) {
      if (!view.current()) return;
      showErr(e);
    }
  });

  createBtn.addEventListener('click', async () => {
    resultBox.innerHTML = '';
    createBtn.disabled = true;
    try {
      const r = await api('POST', '/api/student-accounts', body(false));
      if (!view.current()) return;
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
          <div class="muted" style="margin-top:6px">关闭后不再显示；忘记时向教师重新取得同一个凭据，不重建账号。</div>
          </div>
        </div>`;
      createBtn.textContent = '完成';
      createBtn.disabled = false;
      createBtn.onclick = close;
      previewBtn.disabled = true;
    } catch (e) {
      if (!view.current()) return;
      createBtn.disabled = false;
      showErr(e);
    }
  });

  snoEl.focus();
}

/* ---- 删除班级 / 学生 ---- */

function openDeleteClass(current) {
  const mask = document.createElement('dialog');
  mask.className = 'modal-mask';
  mask.innerHTML = `
    <div class="modal">
      <h3>删除班级</h3>
      <div class="sub">将删除 <b>${esc(current.name)}</b>（${current.studentCount} 名学生）。此操作不可恢复。</div>
      <div id="dc-err"></div>
      <div class="actions">
        <button class="btn ghost" id="dc-cancel">取消</button>
        <button class="btn" id="dc-ok">确认删除</button>
      </div>
    </div>`;
  mountModal(mask);
  const view = Enterprise.scope(mask);
  const close = () => mask.close();
  mask.querySelector('#dc-cancel').addEventListener('click', close);
  mask.addEventListener('click', e => { if (e.target === mask) close(); });

  mask.querySelector('#dc-ok').addEventListener('click', async () => {
    try {
      await api('DELETE', '/api/classes/' + encodeURIComponent(current.classId));
      if (!view.current()) return;
      close();
      toast('班级已删除');
      dir.classId = null;
      renderDirectory();
    } catch (e) {
      if (!view.current()) return;
      if (e.error === 'CLASS_IN_USE') {
        const r = e.body.relation || {};
        dir.relation = {
          message: e.message,
          studentCount: r.studentCount,
          historyCourseGroupRefs: r.historyCourseGroupRefs,
          hasScoreSheet: r.hasScoreSheet
        };
        if (!view.current()) return;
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
  const mask = document.createElement('dialog');
  mask.className = 'modal-mask';
  mask.innerHTML = `
    <div class="modal">
      <h3>删除学生</h3>
      <div class="sub">将删除 <b>${esc(name)}</b>（<span class="mono">${esc(sno)}</span>）及其账号。此操作不可恢复。</div>
      <div id="ds-err"></div>
      <div class="actions">
        <button class="btn ghost" id="ds-cancel">取消</button>
        <button class="btn" id="ds-ok">确认删除</button>
      </div>
    </div>`;
  mountModal(mask);
  const view = Enterprise.scope(mask);
  const close = () => mask.close();
  mask.querySelector('#ds-cancel').addEventListener('click', close);
  mask.addEventListener('click', e => { if (e.target === mask) close(); });

  mask.querySelector('#ds-ok').addEventListener('click', async () => {
    try {
      await api('DELETE', '/api/students/' + encodeURIComponent(studentId));
      if (!view.current()) return;
      close();
      toast('学生已删除');
      renderDirectory();
    } catch (e) {
      if (!view.current()) return;
      if (e.error === 'STUDENT_IN_COURSE') {
        const r = e.body.relation || {};
        mask.querySelector('#ds-err').innerHTML = `
          <div class="notice bad" style="margin:0">
            ${ICON.alert}<div><b>${esc(e.message)}</b><br>
            已加入课程：${(r.joinedCourses || []).map(esc).join('、') || '无'} ·
            成绩记录 ${r.scoreRecordCount} 条
            <br><span class="muted">原记录不变。</span></div>
          </div>`;
      } else {
        mask.querySelector('#ds-err').innerHTML =
          `<div class="notice bad" style="margin:0">${esc(e.message)}</div>`;
      }
    }
  });
}

/* ---------------- 路由 ---------------- */

function courseIdFromRoute(raw, fallback) {
  try { return decodeURIComponent(raw); }
  catch (_) {
    toast('课程链接格式有误，已返回课程目录。', true);
    go(fallback);
    return null;
  }
}

async function render() {
  const hash = location.hash || '#/login';
  const previous = app.querySelector('.shell')?.dataset.route;
  if (Store.token && previous && app.querySelector('.score-table') && isDirty()) {
    const leave = await confirmAction('还有未暂存的成绩。放弃修改并离开？');
    if (location.hash !== hash) return;
    if (!leave) {
      history.replaceState(history.state, '', previous); return;
    }
  }

  Enterprise.startRoute();
  clearTimeout(directoryTimer);
  app.querySelectorAll('dialog').forEach(dialog => { if (dialog.open) dialog.close(); dialog.remove(); });
  const routeView = Enterprise.scope();
  const departure = Volumes.depart();
  if (departure) {
    await departure;
    if (!routeView.current()) return;
  }
  const paint = () => renderPage(hash, routeView);
  if (departure) return paint();
  // The router dispatches immediately. Only the transition needs the data-ready
  // promise, so a remount can supersede a pending request on the same URL.
  PageMotion.run(hash, paint, routeView);
}

async function renderPage(hash, routeView) {
  if (hash.startsWith('#/register')) return renderRegister();
  if (hash.startsWith('#/login')) { return renderLogin(); }

  // 需要登录的路由
  if (!Store.token) { go('#/login', { expired: false }); return; }
  if (!Store.me) {
    try {
      const me = await api('GET', '/api/me');
      if (!routeView.current()) return;
      if (!me || !['TEACHER','STUDENT','ADMIN'].includes(me.role) || !Array.isArray(me.navigation)) throw new Error('服务未返回有效账号，请重新登录。');
      Store.me = me;
    } catch (error) {
      if (!routeView.current()) return;
      resetClientSession();
      go('#/login', {expired:error.status === 401, securityNotice:error.status === 401 ? '' : error.message});
      return;
    }
  }

  if (!routeView.current()) return;
  const me = Store.me;
  if (hash === '#/account/security') { return Enterprise.security(); }
  if (hash === '#/campus/roster' && me.role === 'ADMIN') { await renderDirectory(); return; }
  if (hash.startsWith('#/campus/')) { await CampusUI.render(hash.split('?')[0].slice(9)); return; }
  if (me.role === 'ADMIN') { go('#/campus/home'); return; }
  if (hash.split('?')[0] === '#/teacher/audit') {
    if (me.role !== 'TEACHER') { go('#/student/grades'); return; }
    return Enterprise.audit();
  }

  if (hash.startsWith('#/teacher/dashboard')) {
    if (me.role !== 'TEACHER') { go('#/student/grades'); return; }
    return Gradebook.board();
  }
  if (hash.startsWith('#/teacher/courses/')) {
    if (me.role !== 'TEACHER') { go('#/student/grades'); return; }
    const id = courseIdFromRoute(hash.replace('#/teacher/courses/', '').split('?')[0], '#/teacher/courses');
    if (id === null) return;
    const view = new URLSearchParams(hash.split('?')[1] || '').get('view');
    if (view === 'overview') { return Learning.overview(id); }
    ws.groupId = new URLSearchParams(hash.split('?')[1] || '').get('group'); ws.page = 1; ws.tab = view === 'members' ? 'members' : 'scores';
    return renderWorkspace(id);
  }
  if (hash.startsWith('#/teacher/courses')) {
    if (me.role !== 'TEACHER') { go('#/student/grades'); return; }
    return renderCourses();
  }
  if (hash.startsWith('#/teacher/classes')) {
    if (me.role !== 'TEACHER') { go('#/student/grades'); return; }
    return renderDirectory();
  }
  if (hash.startsWith('#/student/courses/')) {
    if (me.role !== 'STUDENT') { go('#/teacher/dashboard'); return; }
    const id = courseIdFromRoute(hash.split('/')[3].split('?')[0], '#/student/grades');
    if (id !== null) return Learning.studentDetail(id);
    return;
  }
  if (hash === '#/student/report') {
    if (me.role !== 'STUDENT') { go('#/teacher/dashboard'); return; }
    stuCache = null; return Gradebook.transcript();
  }
  if (hash.startsWith('#/student/grades')) {
    if (me.role !== 'STUDENT') { go('#/teacher/dashboard'); return; }
    const status = new URLSearchParams(hash.split('?')[1] || '').get('status');
    return renderStudentGrades(status);
  }

  go(me.role === 'ADMIN' ? '#/campus/home' : me.role === 'TEACHER' ? '#/teacher/dashboard' : '#/student/grades');
}

window.addEventListener('storage', event => {
  if (event.key !== TOKEN_KEY && event.key !== null) return;
  resetClientSession({clearToken:false});
  if (!Store.token) { go('#/login'); return; }
  // Resolve an external login through an authenticated route, preserving its token.
  if (location.hash.startsWith('#/login') || location.hash.startsWith('#/register')) go('#/');
  else render();
});
window.addEventListener('hashchange', render);
render();
