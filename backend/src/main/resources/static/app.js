/* ============================================================
   前端原型 · 外壳与视图
   页面：登录 / 教师看板 / 我的课程 / 课程工作台 / 学生我的课程与成绩
   设计依据：系统页面设计详情/pages/*.md（含三态与六组不许合并的语义）
   ============================================================ */

const app = document.getElementById('app');
// A failed optional shortcut script must not hide a saved approval or draft.
if (typeof Interactions === 'undefined') {
  window.Interactions = {
    controls:()=>'', bind:()=>{}, modifierKey:key=>/Mac|iPhone|iPad/.test(navigator.platform)?'⌘'+key:'Ctrl+'+key,
    feedback:()=>'<div class="notice warn" role="status">快捷导航未加载。仍可通过页面菜单操作，刷新可重试。</div>'
  };
}
function resetClientSession() {
  FolioLive.stop();
  Store.live=null;
  Enterprise.startRoute();
  Store.reset();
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

// Use the verified identity for sign-in, registration and session changes in another tab.
function openHome(role) {
  go('#' + homePaths[role]);
}

async function completeAuthentication(result, view) {
  if (!view.current()) return;
  if (!result?.user?.role) throw new Error('服务未返回有效登录，请重试。');
  resetClientSession();
  Store.start();
  app.innerHTML = authLayout('<h2>正在打开工作区</h2><p class="auth-sub" role="status">正在读取账号与导航…</p>');
  const identity = Enterprise.scope(app.firstElementChild);
  try {
    const me = await api('GET', '/api/me');
    if (!identity.current()) return;
    if (!me || !['TEACHER','STUDENT','ADMIN'].includes(me.role) || !Array.isArray(me.navigation)) throw new Error('服务未返回有效账号，请重新登录。');
    if (me.role !== result.user.role || me.userId !== result.user.userId) throw new Error('登录账号已改变，请刷新页面。');
    if (me.coreTeaching && result.redirectTo !== homePaths[me.role]) {
      throw new Error('登录入口和账号身份不一致，请重新登录。');
    }
    Store.me = me;
    sessionEvents?.postMessage('opened');
    if (me.coreTeaching) go('#' + result.redirectTo);
    else openHome(me.role);
  } catch (error) {
    if (!identity.current()) return;
    resetClientSession();
    go('#/login', {securityNotice:error.message || '暂时无法读取账号，请重新登录。'});
  }
}

function shell(opts) {
  return Store.me?.role === 'STUDENT' ? Daybook.header(opts) : Staff.header(opts);
}

// Keep the original stylesheet order. In-flight downloads belong to the asset, not to a route.
const loadFeature = (() => {
  const loaded = new Map();
  function load(marker, type, url) {
    if (loaded.has(url)) return loaded.get(url);
    const work = new Promise((resolve,reject) => {
      const asset = document.createElement(type);
      asset.onload = resolve;
      asset.onerror = () => {
        asset.remove();
        loaded.delete(url);
        reject(new Error('页面资源加载失败，请检查网络后重试。'));
      };
      if (type === 'link') {
        asset.rel = 'stylesheet';
        asset.href = url;
        marker.after(asset);
      } else {
        asset.src = url;
        document.head.append(asset);
      }
    });
    loaded.set(url,work);
    return work;
  }
  return name => {
    const markers = document.querySelectorAll('head [data-feature="'+name+'"]');
    if (!markers.length) throw new Error('未找到页面资源。');
    return Promise.all([...markers].flatMap(marker => {
      const {style,script} = marker.dataset;
      const work = [];
      if (style) work.push(load(marker,'link',style));
      if (script) work.push(load(marker,'script',script));
      return work;
    }));
  };
})();

// Once the role bundle is ready, route dispatch must remain synchronous so
// the roster and sheet can start together before the next microtask.
const readyWorkspaces = new Set();

function campusWriting() {
  return window.ResultsUI?.busy() || window.AcademicUI?.busy() ||
    !!document.querySelector('dialog[open]:is([data-account-write],[data-writing]), #app > [data-sheet-write]');
}

function protectSheetWrite() {
  const root = app.firstElementChild;
  root.setAttribute('data-sheet-write', '');
  return () => root.removeAttribute('data-sheet-write');
}

function waitForCampusWrite() {
  if (!Store.token || !campusWriting()) return false;
  toast(document.querySelector('dialog[open][data-account-write]')
    ? '请先核对建档结果并关闭弹窗。' : '正在提交并核对结果，请稍后再离开。');
  return true;
}

// Keep the request's original hash until its write and read-back are complete.
window.navigation?.addEventListener('navigate', event => {
  if (!restoringShell && event.hashChange && event.cancelable && waitForCampusWrite()) event.preventDefault();
});

function bindShell() {
  Volumes.arrive();
  const shell = app.querySelector('.shell');
  PageMotion.bindShell(shell);
  Interactions.bind();
  if (shell.classList.contains('scholar')) Daybook.updateInbox();
  Chapters.bind(shell);
  if (shell.classList.contains('staff')) Staff.bind(shell);
  shell.querySelector('[data-reader-account]')?.addEventListener('click', Enterprise.readerAccount);
  shell.querySelector('.skip-link').onclick = e => { e.preventDefault(); shell.querySelector('main').focus(); };
  shell.querySelectorAll('[data-nav]').forEach(btn => { btn.onclick = () => go(btn.dataset.nav); });
  shell.querySelector('[data-logout]').onclick = async () => {
    if (waitForCampusWrite()) return;
    if (app.querySelector('.score-table') && isDirty() && !await confirmAction('还有未暂存的成绩。放弃修改并退出？')) return;
    if (typeof Lessons !== 'undefined' && Lessons.dirty() && !await confirmAction('还有未保存的学习内容。放弃修改并退出？')) return;
    if (window.ResultsUI?.dirty() && !await confirmAction('还有未保存的成绩或复核内容。放弃修改并退出？')) return;
    if (window.AcademicUI?.dirty() && !await confirmAction('还有未提交的申请或办理意见。放弃修改并退出？')) return;
    await logout(Store.headers());
  };
}

async function logout(headers) {
  const token = Store.token;
  let confirmed = false;
  try {
    // Navigation can abort ordinary reads. Let logout finish even after changing tabs.
    const response = await fetch('/api/auth/logout', {method:'POST', headers, credentials:'same-origin',
      signal:AbortSignal.timeout(15000)});
    confirmed = response.ok || response.status === 401;
  } catch (_) { /* Show a retry action until the server confirms logout. */ }
  if (Store.token !== token) return;
  resetClientSession();
  if (confirmed) sessionEvents?.postMessage('closed');
  go('#/login', confirmed ? {} : {securityNotice:'尚未确认退出。请恢复网络并重试，暂勿离开此设备。', retryLogout:headers});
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
    <p role="alert">${esc(err.message || '服务暂时不可用')}${errorReference(err)}</p>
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
  app.innerHTML = authLayout(`<h2>学生注册</h2><p class="auth-sub">请先确认老师已将你加入班级名册，再填写名册上的学号和姓名。</p>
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
    if (el) {
      el.classList.add('invalid');
      el.setAttribute('aria-invalid','true');
      el.setAttribute('aria-errormessage','reg-err');
      el.closest('.field').after(errBox);
      el.focus();
    } else btn.before(errBox);
    errBox.innerHTML = `<div class="login-err">${ICON.alert}<div>${esc(msg)}</div></div>`;
    errBox.scrollIntoView({block:'nearest'});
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
    if (!event.target.matches('[aria-invalid]') && root.querySelector('#register-form [aria-invalid]')) return;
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
  section.setAttribute('aria-labelledby', 'demo-heading');
  section.innerHTML = '<h3 id="demo-heading">演示账号<span>选择身份自动填写</span></h3><div><button type="button" id="fill-teacher" aria-pressed="false">' + ICON.book + '教师</button><button type="button" id="fill-student" aria-pressed="false">' + glyph('graduation-cap') + '学生</button></div>';
  if (typeof accounts.admin === 'string') {
    section.querySelector('div').insertAdjacentHTML('beforeend','<button type="button" id="fill-admin" aria-pressed="false">' + glyph('layout-dashboard') + '教务</button>');
  }
  const form = root.querySelector('#login-form');
  // Late demo data must not put an autofill button under a user's next tap.
  if (form.matches(':focus-within') || form.querySelector('input:not(:placeholder-shown)')) {
    root.querySelector('#auth-options').prepend(section);
  } else form.before(section);
  const buttons = section.querySelectorAll('button');
  for (const button of buttons) button.disabled = root.querySelector('#login-btn').disabled;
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
    <div id="logout-notice" role="status"></div>
    <form id="login-form" novalidate><div id="login-err" role="alert"></div>
      <div class="field"><label for="loginName">登录名</label><div class="input-wrap">${glyph('user-round')}<input class="input" id="loginName" autocomplete="username" autocapitalize="none" spellcheck="false" placeholder="输入登录名"></div></div>
      <div class="field password-field">
        <label for="password">口令</label>
        <div class="input-wrap">${glyph('key-round')}<input class="input" id="password" type="password" autocomplete="current-password" enterkeyhint="go" placeholder="输入口令"><button type="button" class="icon-button" id="eye" aria-label="显示口令" title="显示口令">${glyph('eye')}</button></div>
        <a href="#/recover" title="使用恢复码找回口令">忘记口令？</a>
      </div>
      <button class="btn submit" type="submit" id="login-btn"><span>登录</span></button>
    </form><div id="auth-options"></div>`);
  const root = app.firstElementChild, view = Enterprise.scope(root);
  const nameEl = root.querySelector('#loginName'), passEl = root.querySelector('#password');
  const btn = root.querySelector('#login-btn'), errBox = root.querySelector('#login-err');
  const logoutNotice = root.querySelector('#logout-notice');
  function lockIdentity(busy) {
    btn.disabled = nameEl.readOnly = passEl.readOnly = busy;
    root.querySelectorAll('.demo-roles button').forEach(button => { button.disabled = busy; });
    const retry = logoutNotice.querySelector('button');
    if (retry) retry.disabled = busy;
  }
  function fieldErr(msg, error) { return `<div class="login-err">${ICON.alert}<div>${esc(msg)}${errorReference(error)}</div></div>`; }
  if (state.retryLogout) {
    // Editing credentials must not dismiss a still-unconfirmed sign-out.
    logoutNotice.innerHTML = fieldErr(state.securityNotice);
    const retry = document.createElement('button');
    retry.type = 'button'; retry.className = 'btn ghost'; retry.textContent = '重试退出';
    retry.onclick = () => { lockIdentity(true); logout(state.retryLogout); };
    logoutNotice.append(retry);
  } else if (state.securityNotice || state.expired) {
    errBox.innerHTML = fieldErr(state.securityNotice || '登录已过期，请重新登录');
  }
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
    lockIdentity(true); btn.textContent = '登录中…';
    try {
      const result = await api('POST', '/api/auth/login', {loginName, password});
      if (!view.current()) return;
      await completeAuthentication(result, view);
    } catch (error) {
      if (!view.current()) return;
      lockIdentity(false); btn.innerHTML = `<span>登录</span>`;
      if (error.error === 'BAD_CREDENTIALS') {
        passEl.value = ''; passEl.classList.add('invalid'); passEl.setAttribute('aria-invalid','true');
        root.querySelectorAll('.demo-roles button').forEach(button => button.setAttribute('aria-pressed','false'));
        errBox.innerHTML = fieldErr('登录名或口令不正确'); passEl.focus();
      } else errBox.innerHTML = fieldErr(error.message || '登录失败，请重试。', error);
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
  // Start only shared CSS on first input. A failed fetch is retried by the workspace loader.
  root.querySelector('#login-form').addEventListener('input', () => {
    if (!navigator.connection?.saveData) void loadFeature('workspace-paper').catch(() => null);
  }, {once:true});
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
    [data] = await Promise.all([api('GET', '/api/teacher/courses'), loadFeature('bulk-courses')]);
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

function openCreateCourse(course = null) {
  const mask = document.createElement('dialog');
  mask.className = 'modal-mask';
  mask.innerHTML = `
    <div class="modal">
      <h3>${course?'修改课程':'新建课程'}</h3>
      <div class="sub">${Store.me.coreTeaching?'课程代码和名称创建后不能修改，请先核对。':'未归入学期且无教学记录时可由本人修改。'}进入选课目录需由教务员安排开课。</div>
      ${course?'':'<div class="course-preview" aria-hidden="true"></div>'}
      <div class="field">
        <label for="c-code">课程代码</label>
        <input class="input" id="c-code" placeholder="2—20 位大写字母、数字或短横线，如 NET-401">
        <div class="err" id="c-code-err" style="display:none"></div>
      </div>
      <div class="field">
        <label for="c-name">课程名称</label>
        <input class="input" id="c-name" aria-describedby="c-name-err" placeholder="如 计算机网络基础，最多 100 个字符">
        <div class="err" role="alert" id="c-name-err" style="display:none"></div>
      </div>
      <div class="actions">
        <button class="btn ghost" id="c-cancel">取消</button>
        <button class="btn" id="c-submit">${course?'保存':'创建'}</button>
      </div>
    </div>`;
  mountModal(mask);
  const view = Enterprise.scope(mask);

  const close = () => mask.close();
  mask.querySelector('#c-cancel').addEventListener('click', close);
  mask.addEventListener('click', e => { if (e.target === mask) mask.querySelector('#c-cancel').click(); });

  const codeEl = mask.querySelector('#c-code');
  const nameEl = mask.querySelector('#c-name');
  if (course) {
    codeEl.value = course.code;
    nameEl.value = course.name;
  }
  const artwork = course ? null : CoverPicker.attach(mask.querySelector('.course-preview'),nameEl,codeEl);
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
    nameEl.removeAttribute('aria-invalid');
    const restore = lockModalWrite(mask);
    try {
      const body = {code: codeEl.value.trim(), name: nameEl.value.trim()};
      if (course) {
        await api('PUT', '/api/teacher/courses/'+encodeURIComponent(course.courseId),
          {...body,expectedCode:course.code,expectedName:course.name});
      } else {
        await api('POST', '/api/teacher/courses', {...body,coverKey:artwork.key()});
      }
      if (!view.current()) return;
      close();
      toast(course?'课程已修改':'课程已创建');
      renderCourses();
    } catch (e) {
      if (!view.current()) return;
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
          nameEl.setAttribute('aria-invalid', 'true');
          nameErr.style.display = 'block';
          nameErr.textContent = fe.reason;
        }
      });
    } finally {
      restore();
    }
  });
  codeEl.focus();
}

function lockModalWrite(mask) {
  const enabled = [...mask.querySelectorAll('button:enabled, input:enabled, select:enabled')];
  enabled.forEach(control => { control.disabled = true; });
  mask.setAttribute('data-writing', '');
  return () => {
    mask.removeAttribute('data-writing');
    enabled.forEach(control => { control.disabled = false; });
  };
}

function bindDeleteDialog(mask, remove) {
  mountModal(mask);
  const cancel = mask.querySelector('[id$="-cancel"]');
  cancel.onclick = () => mask.close();
  mask.addEventListener('click', e => { if (e.target === mask) cancel.click(); });
  mask.querySelector('[id$="-ok"]').onclick = async () => {
    if (!mask.open || mask.hasAttribute('data-writing')) return;
    const restore = lockModalWrite(mask);
    try {
      await remove();
    } finally {
      restore();
    }
  };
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
  const view = Enterprise.scope(mask);
  const close = () => mask.close();
  bindDeleteDialog(mask, async () => {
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
  ws.classFilter = null;
  ws.tab = ws.tab || 'scores';

  app.innerHTML = shell({
    activeKey: 'courses', sideTitle: '课程工作台', sideHtml: skeletonRows(2),
    topIcon: ICON.courses, topTitle: '课程工作台',
    body: skeletonRows(4)
  });
  bindShell();

  const view = Enterprise.scope(app.firstElementChild);
  // A class link already identifies its sheet. Read it alongside the roster,
  // but only use it if the fresh roster still contains that exact group.
  const group = ws.groupId;
  const sheet = ws.tab === 'scores' && group ? requestSheet() : null;
  try {
    const [data] = await Promise.all([
      api('GET', `/api/teacher/courses/${encodeURIComponent(courseId)}/members`), loadFeature('score-editor')
    ]);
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
    if (group) {
      // Removing the last member deletes the group. A later admission creates a new ID.
      ws.groupId = null;
      ws.page = 1;
      const [path, query] = routeHash().split('?');
      const params = new URLSearchParams(query);
      params.delete('group');
      history.replaceState(history.state, '', path + (params.size ? '?' + params : ''));
    }
    renderWorkspaceEmpty();
    return;
  }
  if (group && ws.tab === 'scores' && !groups.some(g => g.groupId === group)) {
    // A stale class link must never open a different editable grade sheet.
    renderWorkspaceError({message:'该教学班已变更，请从教学班菜单重新选择。', error:'分组已变更'}, true);
    return;
  }
  if (!ws.groupId || !groups.some(g => g.groupId === ws.groupId)) {
    ws.groupId = groups[0].groupId;
  }
  if (ws.tab === 'scores') await loadSheet(sheet);
  else renderMembersTab();
}

function renderWorkspaceEmpty() {
  ws.sheet = null; ws.draft = {};
  const d = ws.data;
  app.innerHTML = shell({
    activeKey: 'courses', sideTitle: '课程工作台', sideHtml: '',
    topIcon: ICON.courses, topTitle: d.name,
    topMeta: `${d.code} · 0 名成员`,
    body: pageIntro('课程工作台', d.name, `${d.code} · 0 名成员`) + workspaceTabs(ws.tab) + emptyState({
      icon: ICON.users, title: '这门课还没有成员',
      desc: '成员由「按班批量加入」建立分组；加入时的班级会作为分组快照保留。',
      action: '按班批量加入', actionId: 'bulk-empty'
    })
  });
  bindShell();
  app.querySelectorAll('[data-tab]').forEach(button => {
    button.onclick = () => {
      if (button.dataset.tab !== ws.tab) go('#/teacher/courses/' + encodeURIComponent(ws.courseId) + '?view=' + button.dataset.tab);
    };
  });
  document.getElementById('bulk-empty').addEventListener('click', () => openBulk());
}

async function requestSheet(view = Enterprise.scope(app.firstElementChild)) {
  // A member request can fail or supersede this read before it is awaited.
  try {
    const params = new URLSearchParams({page:ws.page, pageSize:50, ...ws.classFilter});
    const data = await Enterprise.request(view, 'GET',
      `/api/teacher/courses/${encodeURIComponent(ws.courseId)}/scoresheets/${encodeURIComponent(ws.groupId)}?${params}`);
    if (!Array.isArray(data?.scores)) throw new Error('成绩单数据不完整，请重试。');
    return {data};
  } catch (error) { return {error}; }
}

async function loadSheet(pending) {
  const view = Enterprise.scope(app.firstElementChild), ticket = ++sheetRequest;
  const course = ws.courseId, group = ws.groupId, page = ws.page;
  const current = () => view.current() && ticket === sheetRequest && course === ws.courseId && group === ws.groupId && page === ws.page;
  // The old page stays on screen during a read. Don't accept new edits
  // that would silently disappear when the incoming page replaces it.
  const release = app.querySelector('.score-table') ? ScoreEditor.busy() : null;
  const {data, error} = await (pending || requestSheet());
  release?.();
  if (!current()) return;
  if (error) {
    ws.sheet = null;
    renderWorkspaceError(error);
    return;
  }
  applySheet(data);
  return true;
}

function applySheet(data) {
  ws.sheet = data; ws.page = data.page;
  ws.locked = !!ws.sheet.locked;
  const selected = ws.data.groups.find(g => g.groupId === ws.groupId);
  if (selected) selected.confirmed = ws.locked;
  ws.draft = {};
  (ws.sheet.scores || []).forEach(r => { ws.draft[r.studentId] = r.score === null ? '' : String(r.score); });
  renderScoresTab();
}

// A delayed notification can arrive after pagination or while another edit is starting.
// Keep the existing table usable until both reads finish, then check ownership again.
let syncTicket = 0;
async function syncScoreSheet(blocked, retry) {
  const ticket = ++syncTicket, read = sheetRequest;
  const view = {...Enterprise.scope(app.firstElementChild), background:true};
  const course = ws.courseId, group = ws.groupId;
  const current = () => ticket === syncTicket && view.current() && read === sheetRequest &&
      course === ws.courseId && group === ws.groupId && ws.tab === 'scores';
  try {
    const [members, sheet] = await Promise.all([
      Enterprise.request(view, 'GET', `/api/teacher/courses/${encodeURIComponent(course)}/members`),
      requestSheet(view)
    ]);
    if (!current()) return;
    if (blocked()) return retry();
    if (sheet.error) throw sheet.error;
    if (!members.groups.some(g => g.groupId === group)) return render({background:true});
    if (JSON.stringify(ws.sheet) === JSON.stringify(sheet.data) &&
        JSON.stringify(ws.data) === JSON.stringify(members)) return;
    const position = ScoreEditor.position();
    ws.data = members;
    applySheet(sheet.data);
    ScoreEditor.resume(position, []);
  } catch (err) {
    if (!current()) return;
    if (blocked()) return retry();
    if (err.status === 403 || err.status === 404) return render({background:true});
    toast('成绩单更新未完成，请刷新核对。', true, true);
  }
}

function renderWorkspaceError(err, reloadMembers = false) {
  const d = ws.data;
  app.innerHTML = shell({
    activeKey: 'courses', sideTitle: '教学班', sideHtml: sideGroupsHtml(d.groups),
    topIcon: ICON.courses, topTitle: d.name, topMeta: `${d.code} · ${d.memberTotal} 名成员`,
    body: pageIntro('课程工作台', d.name, d.code) + errorState(err, 'retry-sheet')
  });
  bindShell();
  bindSideGroups();
  document.getElementById('retry-sheet').addEventListener('click', () => reloadMembers ? renderWorkspace(ws.courseId) : loadSheet());
}

function sideGroupsHtml(groups) {
  return (groups || []).map(g => `
    <button class="side-row ${ws.tab === 'scores' && g.groupId === ws.groupId ? 'active' : ''}" data-group="${esc(g.groupId)}">
      <span class="badge ${badgeClass(g.classId)}" style="width:22px;height:22px;flex:0 0 22px;font-size:10px">${esc(shortLabel(g.className))}</span>
      <span class="grow side-copy"><b>${esc(g.className)}</b><small>${g.memberCount} 人 · ${g.confirmed ? '已确认' : '草稿'}</small></span>
    </button>`).join('');
}

function switchWorkspace(tab, group = ws.groupId) {
  if (ws.groupId !== group) { ws.page = 1; ws.classFilter = null; }
  ws.groupId = group;
  ws.tab = tab;
  const query = new URLSearchParams();
  if (tab === 'members') query.set('view', tab);
  if (group) query.set('group', group);
  history.replaceState(history.state, '', routeHash().split('?')[0] + '?' + query);
  return PageMotion.local(tab, () => tab === 'members' ? renderMembersTab() : renderWorkspace(ws.courseId));
}

function bindSideGroups() {
  document.querySelectorAll('[data-group]').forEach(el => {
    el.addEventListener('click', async () => {
      const id = el.getAttribute('data-group');
      if (id === ws.groupId && ws.tab === 'scores' && ws.sheet) return;
      if (isDirty()) {
        if (!await confirmAction('当前成绩单有未暂存的修改，切换分组会丢失。确定切换吗？')) return;
      }
      return switchWorkspace('scores', id);
    });
  });
}

function isDirty() {
  return Boolean(ws.tab === 'scores' && ws.sheet && !ws.locked && ws.sheet.scores.some(ScoreEditor.changed));
}

window.addEventListener('beforeunload', event => {
  if (!campusWriting() && !leavePrompt()) return;
  event.preventDefault();
  event.returnValue = '';
});

function renderScoresTab() {
  const d = ws.data;
  const sheet = ws.sheet;
  const scores = sheet.scores || [];
  const activeClass = d.groups?.find(group => group.groupId === ws.groupId);

  function publishedActions(row) {
    const target = new URLSearchParams({sheet:sheet.scoresheetId,student:row.studentId});
    const note = row.score != null
      ? `<button type="button" class="btn text" data-note="${esc(row.studentId)}">${row.feedback ? '编辑评语' : '写评语'}</button>` : '';
    const exam = !!ScoreEditor.examLabel(row.examState);
    const correction = Store.me.coreTeaching || exam ? '' : `<a href="#/campus/reviews?${esc(target.toString())}">申请变更</a>`;
    const attempt = !Store.me.coreTeaching && (exam || (row.score != null && row.score < 60))
      ? `<a href="#/campus/attempts?${esc(target.toString())}">${row.examState === 'DEFERRED' ? '缓考核分' : '补考或重修'}</a>` : '';
    return `<td><div class="published-actions" role="group" aria-label="${esc(row.name)}（${esc(row.sno)}）">${note}${correction}${attempt}</div></td>`;
  }

  const rows = scores.map(r => {
    const val = ws.draft[r.studentId];
    const empty = val === '' || val === undefined;
    const invalid = !empty && !ScoreEditor.valid(val);
    const hasValue = r.score != null;

    const cell = ScoreEditor.readOnly() || ScoreEditor.examLabel(r.examState)
      ? (hasValue
          ? `<div class="score-box">${esc(fmtScore(r.score))}</div>`
          : `<div class="score-box score-blank">${r.examState ? '—' : '未录入'}</div>`)
      : `<input class="score-input${empty ? '' : ' hasvalue'}${invalid ? ' invalid' : ''}" data-student="${esc(r.studentId)}"
             value="${esc(empty ? '' : val)}" aria-describedby="score-hint" aria-label="${esc(r.name)}的成绩，学号${esc(r.sno)}" placeholder="未录入" inputmode="decimal" enterkeyhint="next" autocomplete="off">`;

    return `
      <tr class="row-hover" data-row>
        <td class="mono">${esc(r.sno)}</td>
        <td><span class="sheet-name">${esc(r.name)}</span>
          ${ws.locked ? `<button type="button" class="expand-score" aria-expanded="false" aria-label="${esc(r.name)}的学号${esc(r.sno)}与成绩操作"><span>${esc(r.name)}</span><span aria-hidden="true" class="locked-number">${esc(r.sno)}</span></button>` : ''}</td>
        <td>${cell}</td>
        <td class="record-state">${ScoreEditor.statusChip(r.score, r.examState)}</td>
        ${ws.locked ? publishedActions(r) : ''}
      </tr>`;
  }).join('');

  const weightsLink = `#/campus/weights?sheet=${encodeURIComponent(sheet.scoresheetId)}`;
  const lockedNotice = ws.locked
    ? `<div class="notice neutral published-notice" role="status" tabindex="-1">${ICON.lock}<div><b>成绩已公布</b> · ${esc(
        sheet.confirmedAt ? sheet.confirmedAt.replace('T', ' ').slice(0, 16) : '')}
        <div><span class="sr-only">原成绩单已锁定。</span>${Store.me.coreTeaching
          ? '本班分数永久只读。填写评语不会改变成绩。'
          : '分数已锁定，评语可编辑。<span class="published-guide">点姓名写评语或申请变更。</span>变更须经教务审批。'}</div></div></div>`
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
    topRight: ws.locked ? `<button class="btn ghost" id="export-sheet">${glyph('download')}导出成绩 CSV</button>` : `<button class="btn" id="bulk-top">${ICON.plus}批量加入</button>
      <button class="btn ghost" type="button" id="jump-scores" aria-controls="score-table">跳至成绩表</button>`,
    body: `${pageIntro('课程工作台',d.name,`${d.code} · ${d.memberTotal} 名成员`)}${tabBar}
      ${lockedNotice}
      ${sheet.publicationHold ? `<div class="notice warn" role="status" id="publication-hold">${esc(sheet.publicationHold)}</div>` : ''}
      ${sheet.rosterIssue ? `<div class="notice warn" role="alert">${esc(sheet.rosterIssue)}</div>` : ''}
      <div class="sheet-calendar" role="status"></div>
      <div class="sheet-tools">
        <div class="sheet-group">
          <span class="sheet-group-name" aria-hidden="true">${esc(activeClass?.className || '选择班级')}</span>
          <select class="input" id="group-select" aria-label="班级分组" style="width:240px">
            ${(d.groups || []).map(g => `<option value="${esc(g.groupId)}" ${g.groupId === ws.groupId ? 'selected' : ''}>${esc(g.className)}</option>`).join('')}
          </select>
        </div>
        <div class="sheet-version">
          ${ws.locked ? '<span class="chip ok"><span>已确认 · </span>已公布</span>' : '<span class="chip warn">草稿<span> · 未确认</span><span class="draft-audience"> · 学生不可见</span></span>'}
          <div class="grow"></div>
          <span class="muted"><span>版本 </span>v${sheet.version}</span>
        </div>
        <div class="sheet-progress-tools">
          <div class="sheet-completion"><span>全班已录</span> <strong id="class-progress"></strong></div>
          ${ScoreEditor.readOnly()?'':`<button class="btn ghost" id="next-unfilled">${glyph('list-end')}<span>定位</span>漏分</button>`}
        </div>
      </div>
      <div class="sheet-grid">
      <div class="panel sheet-panel"><div class="panel-head"><h3>班级成绩册</h3>
        <button type="button" class="btn ghost" id="sheet-filters" aria-controls="page-tallies page-review" aria-expanded="false">查找筛选</button>
        <div class="spacer"></div>
        <button class="btn ghost" id="toggle-analysis" aria-label="本页分析" aria-expanded="false" aria-controls="sheet-analysis">${glyph('chart-no-axes-column-increasing')}<span><span class="analysis-scope">本页</span>分析</span></button>
        ${sheet.componentMode ? `<a class="btn ghost" href="${weightsLink}">${ws.locked ? '查看分项' : '编辑分项'}</a>`
          : ws.locked ? '' : `<button class="btn ghost" id="paste-scores">${glyph('clipboard-list')}粘贴录分</button>`}</div>
        ${ScoreEditor.progress()}
        ${ScoreEditor.toolbar()}
        <table id="score-table" tabindex="-1" aria-label="班级成绩表" class="score-table${ws.locked ? ' is-locked' : ''}">
          <thead><tr><th>学号</th><th>姓名</th><th>成绩</th><th>状态</th>${ws.locked ? (Store.me.coreTeaching?'<th>评语</th>':'<th>评语与变更</th>') : ''}</tr></thead>
          <tbody>${rows || `<tr><td colspan="${ws.locked ? 5 : 4}">${emptyState({ icon: ICON.users, title: ws.classFilter ? '全班没有匹配的学生' : '该分组没有成员', desc: ws.classFilter ? '请调整查询条件或清除全班筛选。' : '成员被全部移除后不会残留空分组。' })}</td></tr>`}</tbody>
        </table>
        <div id="score-no-match" hidden>本页没有匹配的学生 <button type="button" class="btn text" id="score-reset">清除筛选</button></div>
      </div>
      ${ScoreEditor.analysis()}
      </div>
      ${sheet.total > sheet.pageSize ? `<nav class="sheet-pages" aria-label="成绩单分页"><button class="btn ghost" data-sheet-page="${sheet.page-1}" ${sheet.page<=1?'disabled':''}>上一页</button><span>第 ${sheet.page} / ${Math.ceil(sheet.total/sheet.pageSize)} 页</span><button class="btn ghost" data-sheet-page="${sheet.page+1}" ${sheet.page*sheet.pageSize>=sheet.total?'disabled':''}>下一页</button></nav>` : ''}
      <div id="ws-msg" role="status" style="margin-top:14px"></div>
      ${ScoreEditor.readOnly() ? '' : `<p class="score-hint" id="score-hint">填写 0–100 分，最多一位小数。留空表示未录入。<span>Enter 下一行 · Shift + Enter 上一行 · ${Interactions.modifierKey('S')} 暂存</span></p>`}`,
    footLeft: `<span>全班 ${sheet.classTotal ?? sheet.total} 人</span><span>${ws.locked ? '成绩已公布' : '暂存后学生仍不可见'}</span>`,
    footRight: ws.locked
      ? '<span class="chip neutral">分数已锁定 · 评语可编辑</span>'
      : sheet.componentMode ? `<a class="btn primary" href="${weightsLink}">前往分项计分</a>`
          : `<span id="draft-indicator" role="status"></span><button class="btn ghost" id="ws-save">${glyph('notebook-pen')}<span class="save-label">暂存草稿</span><span class="review-label">核对差异</span></button>
         <button class="btn" id="ws-confirm" ${sheet.rosterIssue || sheet.publicationHold ? 'disabled' : ''} ${sheet.publicationHold ? 'aria-describedby="publication-hold"' : ''}>${glyph('file-check-2')}最终确认</button>`
  });
  bindShell();
  bindSideGroups();
  moveNoticeInline('calendar',app.querySelector('.sheet-calendar'));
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
    return switchWorkspace('scores', sel.value);
  });

  document.querySelectorAll('[data-tab]').forEach(b => b.addEventListener('click', async () => {
    if (b.dataset.tab === ws.tab) return;
    // Overview changes the route; the shared route guard asks once about unsaved scores.
    if (b.dataset.tab === 'overview') { go('#/teacher/courses/' + encodeURIComponent(ws.courseId) + '?view=overview'); return; }
    if (ws.tab === 'scores' && isDirty() && !await confirmAction('当前页有未暂存的修改。要放弃修改并切换吗？')) return;
    return switchWorkspace(b.dataset.tab);
  }));

  if (ws.tab !== 'scores') return;
  const paste = document.getElementById('paste-scores');
  if (paste) paste.onclick = Learning.openPaste;
  ScoreEditor.bind();
}

function reviewPublication() {
  const msg = document.getElementById('ws-msg');
  if (ScoreEditor.needsCheck(ws.sheet)) {
    const button = document.getElementById('check-draft');
    if (button) { button.focus(); button.scrollIntoView({block:'nearest'}); }
    else saveDraft();
    return;
  }
  if (isDirty()) { msg.innerHTML='<div class="notice warn">请先暂存当前页的修改，再最终确认。</div>'; msg.scrollIntoView({block:'nearest'}); return; }
  const group = ws.data.groups.find(g => g.groupId === ws.groupId);
  const d = document.createElement('dialog'); d.className = 'modal-mask publish-dialog';
  d.innerHTML = `<div class="modal"><div class="dialog-icon">${glyph('file-check-2')}</div><h3>公布本班成绩？</h3><p class="sub">公布后学生即可查看，整班分数将锁定，不能撤回。</p><dl class="publish-facts"><dt>课程</dt><dd>${esc(ws.data.name)}</dd><dt>班级</dt><dd>${esc(group.className)}</dd><dt>本班成员</dt><dd>${ws.sheet.classTotal ?? ws.sheet.total} 名</dd><dt>核对版本</dt><dd>v${ws.sheet.version}</dd></dl><div class="actions"><button class="btn ghost" id="publish-cancel" autofocus>返回检查</button><button class="btn" id="publish-now">${glyph('file-check-2')}确认公布</button></div></div>`;
  mountModal(d);
  d.querySelector('#publish-cancel').onclick = () => d.close();
  d.querySelector('#publish-now').onclick = () => { d.close(); confirmSheet(); };
}

async function saveDraft(version = ws.sheet.version, excluded = null) {
  if (app.firstElementChild?.hasAttribute('aria-busy')) return;
  const msg = document.getElementById('ws-msg'), view = Enterprise.scope(app.firstElementChild);
  // A pending write still needs the read-back action, including after a validation error.
  if (ScoreEditor.needsCheck(ws.sheet)) return ScoreEditor.checkDraft(msg);
  msg.innerHTML = '';
  const bad = (ws.sheet.scores || []).filter(r => {
    const v = String(ws.draft[r.studentId] === undefined ? '' : ws.draft[r.studentId]).trim();
    return v !== '' && !ScoreEditor.valid(v);
  });
  if (bad.length > 0) {
    ScoreEditor.renderErrors(msg,bad.map(row=>{
      const value = ws.draft[row.studentId];
      return {studentId:row.studentId,value,reason:ScoreEditor.problem(value)};
    }));
    return;
  }

  // A new conflict must present all unsaved edits, even those excluded from this attempt.
  const draft = ScoreEditor.edits();
  // Both the toolbar and Ctrl+S must reopen the review before a stale retry.
  if (!excluded && draft.length && ScoreEditor.reviewConflict(msg, draft)) return;
  const submitted = excluded ? draft.filter(row => !excluded.has(row.studentId)) : draft;
  if (!submitted.length) return;
  const position = ScoreEditor.position();
  const restore = ScoreEditor.busy();
  const saveBtn = document.getElementById('ws-save');
  const label = saveBtn.innerHTML;
  let sent = false;
  saveBtn.textContent = '暂存中…';
  try {
    const sheet = ws.sheet;
    const scores = await ScoreEditor.submission(view, sheet, version, submitted);
    if (!view.current() || !msg.isConnected || sheet !== ws.sheet) return;
    sent = true;
    const res = await api('PUT',
      `/api/teacher/courses/${encodeURIComponent(ws.courseId)}/scoresheets/${encodeURIComponent(ws.groupId)}`,
      ScoreEditor.saveRequest(version, scores, submitted));
    if (!view.current() || !msg.isConnected) return;
    if (!Number.isInteger(res?.version) || res.version !== version + 1) {
      return ScoreEditor.uncertain(msg, version, submitted, null, {error:'RECEIPT_MISMATCH'});
    }
    // Only applySheet can install a version together with the rows it describes.
    // A cancelled navigation during read-back must leave the old version intact.
    const {data, error} = await requestSheet(view);
    if (!view.current() || !msg.isConnected || sheet !== ws.sheet) return;
    if (error) return ScoreEditor.uncertain(msg,version,submitted,null,error);
    try {
      await ScoreEditor.verifySave(view,sheet,data,res.version,submitted);
    } catch (error) {
      if (view.current() && msg.isConnected && sheet === ws.sheet) {
        ScoreEditor.uncertain(msg,version,submitted,'已收到暂存回执，暂时无法核实学生和分数。输入已保留，请先核对。',
          error instanceof ApiError ? error : {error:'RECEIPT_MISMATCH'});
      }
      return;
    }
    if (!view.current() || !msg.isConnected || sheet !== ws.sheet) return;
    applySheet(data);
    if (!ScoreEditor.readOnly()) {
      ScoreEditor.resume(position, submitted);
      Ink.seal(app.querySelector('#draft-indicator[data-stage=saved]'));
    }
    const saved=app.querySelector('#draft-indicator[data-stage=saved]');
    if (saved) saved.setAttribute('aria-label',saved.title);
  } catch (e) {
    if (!view.current() || !msg.isConnected) return;
    if (e.error === 'STALE_VERSION' && Array.isArray(e.body.latestValues)) {
      ScoreEditor.conflict(msg, e.body, draft);
      return;
    }
    if (e.error === 'INVALID_SCORE' && e.body?.fieldErrors?.length) {
      ScoreEditor.renderErrors(msg,e.body.fieldErrors);
      return;
    }
    if (e.error === 'SHEET_LOCKED') {
      msg.innerHTML = `<div class="notice neutral">${ICON.lock}<div>${esc(e.message)}（只读，未写入任何数据）</div></div>`;
      return;
    }
    if (sent && (e.body?.uncertain || e.status >= 500)) return ScoreEditor.uncertain(msg,version,submitted,null,e);
    msg.innerHTML = `<div class="notice bad">${ICON.alert}<div>暂存失败：${esc(e.message)}${errorReference(e)}<br>
      <span class="muted">输入仍保留在页面上。</span></div></div>`;
    msg.scrollIntoView({block:'nearest'});
  } finally {
    // A cancelled departure can keep this editor mounted even if the hash briefly changed.
    if (saveBtn.isConnected) {
      restore();
      saveBtn.innerHTML = label;
      if (!view.current() && msg.isConnected) {
        if (sent) ScoreEditor.uncertain(msg,version,submitted);
        else msg.textContent = '切换页面期间无法核实暂存结果。输入已保留，请先核对最新版本。';
      }
    }
  }
}

async function confirmSheet() {
  const msg = document.getElementById('ws-msg'), view = Enterprise.scope(app.firstElementChild);
  if (ScoreEditor.needsCheck(ws.sheet)) return ScoreEditor.checkDraft(msg);
  if (isDirty()) { msg.innerHTML = '<div class="notice warn">请先暂存当前页的修改，再最终确认。</div>'; return; }
  msg.innerHTML = '';
  const restore = ScoreEditor.busy();
  const btn = document.getElementById('ws-confirm'), label = btn.innerHTML;
  const releaseWrite = protectSheetWrite();
  btn.textContent = '确认中…';
  try {
    const result = await api('POST',
      `/api/teacher/courses/${encodeURIComponent(ws.courseId)}/scoresheets/${encodeURIComponent(ws.groupId)}/confirm?version=${ws.sheet.version}`);
    if (result?.status !== 'CONFIRMED' || result.locked !== true) throw new Error('公布结果未能核实，请刷新后核对。');
    if (!view.current() || !msg.isConnected) return;
    // A toast would cover the first rows on small screens. Use the persistent
    // receipt for this group, and distinguish a failed read from a failed write.
    const course = ws.courseId, group = ws.groupId;
    const refreshed = await loadSheet();
    if (course !== ws.courseId || group !== ws.groupId || ws.tab !== 'scores') return;
    if (refreshed && ws.locked) {
      app.querySelector('.published-notice')?.focus();
    } else if (app.querySelector('#retry-sheet')) {
      toast('成绩已公布，读取名册失败。请重试查看。');
    }
  } catch (e) {
    if (btn.isConnected) {
      restore();
      btn.innerHTML = label;
    }
    if (!view.current() || !msg.isConnected) return;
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
      const acrossPages = !canJump && Number.isInteger(target) && target > 0 && (ws.classFilter || target !== ws.page);
      const jumpLabel = canJump ? '定位本页空分' : `定位第 ${target} 页空分`;
      msg.innerHTML = `<div class="notice bad">${ICON.alert}<div>
        <b>${esc(e.message)}</b>
        ${missing.length ? `<p>待补录 ${missing.length} 人 · ${missing.slice(0,3).map(student).join('、')}</p>` : ''}
        ${missing.length > 3 ? `<details><summary>其余 ${missing.length - 3} 人</summary>${missing.slice(3).map(student).join('、')}</details>` : ''}
        ${invalid.length ? `<p>请核对分数 · ${invalid.map(r => student(r) + ' ' + esc(r.value) + ' ' + esc(r.reason)).join('、')}</p>` : ''}
        ${canJump || acrossPages ? `<button type="button" class="btn ghost" id="fix-missing">${jumpLabel}</button>` :
          '<span class="muted">已检查全班成绩，请按学号核对其他页面或刷新名单。</span>'}
      </div></div>`;
      if (canJump) msg.querySelector('#fix-missing').onclick = () => next.click();
      if (acrossPages) msg.querySelector('#fix-missing').onclick = async () => {
        if (isDirty()) { toast('请先暂存当前页的修改。', true); return; }
        const sheetId = ws.sheet.scoresheetId;
        ws.classFilter = null;
        ws.page = target;
        if (!await loadSheet() || ws.sheet?.scoresheetId !== sheetId || ws.page !== target || ws.tab !== 'scores') return;
        const field = [...app.querySelectorAll('.score-input')].find(el => el.dataset.student === first.studentId);
        if (field && !field.value.trim()) field.focus();
        else toast('名单或成绩有更新，请重新核对空分。', true);
      };
      msg.scrollIntoView({block:'nearest'});
      return;
    }
    msg.innerHTML = `<div class="notice bad">${ICON.alert}<div>${esc(e.message)}</div></div>`;
    msg.scrollIntoView({block:'nearest'});
  } finally {
    releaseWrite();
  }
}

function renderMembersTab() {
  const d = ws.data;
  const groups = d.groups || [];
  const members = d.members || [];

  const tabBar = workspaceTabs('members');

  function groupBlock(g, visible) {
    const rows = visible.map(m => `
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
  }

  app.innerHTML = shell({
    activeKey: 'courses',
    sideTitle: '教学班',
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
      <div id="member-list"></div>`,
    footLeft: `<span>${d.memberTotal} 名成员</span><span>${d.groupCount} 个分组</span>`,
    footRight: '成员区 · 按加入时班级分组'
  });
  bindShell();
  bindSideGroups();
  bindWorkspaceActions();

  const search = app.querySelector('#member-search');
  const list = app.querySelector('#member-list'), count = app.querySelector('#member-count');
  const grouped = new Map(groups.map(g => [g.groupId, []]));
  for (const m of members) grouped.get(m.groupId)?.push(m);
  const entries = groups.flatMap(g => {
    const rows = grouped.get(g.groupId);
    return rows.length ? rows.map(m => ({
      g, m, text:[m.sno, m.name, m.joinedClassName, g.className].join(' ').toLowerCase()
    })) : [{g, text:''}];
  });
  const state = {page:1};
  function paintMembers() {
    const term = search?.value.trim().toLowerCase();
    const matches = term ? entries.filter(entry => entry.text.includes(term)) : entries;
    const visible = new Map();
    for (const {g,m} of pageSlice(list, matches, state, 50, '课程成员', paintMembers)) {
      if (!visible.has(g)) visible.set(g, []);
      if (m) visible.get(g).push(m);
    }
    list.innerHTML = [...visible].map(([g,rows]) => groupBlock(g, rows)).join('');
    const found = term ? matches.length : members.length;
    if (count) count.textContent = found ? `显示 ${found} / ${members.length} 人` : '没有匹配的成员';
  }
  if (search) search.oninput = () => { state.page = 1; paintMembers(); };
  paintMembers();
  const view = Enterprise.scope(app.firstElementChild);
  list.addEventListener('click', async event => {
    const btn = event.target.closest('[data-remove]');
    if (!btn || btn.disabled || !view.current()) return;
    btn.disabled = true;
    try {
      const student = members.find(m => m.studentId === btn.dataset.remove);
      if (student?.rosterVersion == null) {
        toast('请核对刷新后的成员名单。', true);
        return renderWorkspace(ws.courseId);
      }
      const path = `/api/teacher/courses/${encodeURIComponent(ws.courseId)}/members/${encodeURIComponent(student.studentId)}`;
      await api('DELETE', path + '?expectedRosterVersion=' + encodeURIComponent(student.rosterVersion));
      if (!view.current()) return;
      toast('已移除成员');
      await renderWorkspace(ws.courseId);
    } catch (e) {
      if (!view.current()) return;
      if (e.error === 'ROSTER_CHANGED') {
        toast(e.message, true);
        return renderWorkspace(ws.courseId);
      }
      btn.disabled = false;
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
}

// Compare consecutive previews only within the same class and modal. Never persist student names.
function bulkRoster(previous, current) {
  const person = s => `<span class="mono">${esc(s.sno)}</span> ${esc(s.name)}`;
  const changes = [];
  if (previous) {
    const old = new Map(previous.roster.map(s => [s.sno, s]));
    for (const student of current.roster) {
      const before = old.get(student.sno);
      old.delete(student.sno);
      if (!before) changes.push('名单新增　' + person(student));
      else if (before.name !== student.name || before.action !== student.action) {
        changes.push(`${person(student)}　${student.action === 'ADD' ? '现需加入' : '已在课程中'}`);
      }
    }
    for (const student of old.values()) changes.push('名单移出　' + person(student));
    if (previous.className !== current.className) changes.push('原班名　' + esc(previous.className));
  }
  const row = s => `<li>${person(s)} · ${s.action === 'ADD' ? '将加入' : '已在课程中'}</li>`;
  const diff = changes.length ? `<div class="bulk-changes"><strong>与上次预览相比</strong>
    <ul>${changes.map(item => '<li>' + item + '</li>').join('')}</ul></div>` : '';
  const all = current.roster.length > current.sample.length ? `<details>
    <summary>核对全部 ${current.roster.length} 人</summary>
    <ul class="bulk-roster" tabindex="0" aria-label="完整班级名单">${current.roster.map(row).join('')}</ul>
    </details>` : '';
  return `<div class="notice"><div><b>${esc(current.className)}</b> · 全班 ${current.classStudentCount} 人，
    已在课程 ${current.alreadyMember} 人，本次将加入 <b>${current.toAdd}</b> 人。
    ${diff}<ul class="bulk-sample">${current.sample.map(row).join('')}</ul>${all}</div></div>`;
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
      <p class="bulk-course"><strong>${esc(ws.data.name)}</strong> · ${esc(ws.data.code)}</p>
      <div class="sub">加入时的班级会作为分组快照保留。之后该班新增的学生不会自动进课。</div>
      <div class="field">
        <label for="b-class">目标班级</label>
        <select class="input" id="b-class">
          ${classes.map(c => `<option value="${esc(c.classId)}">${esc(c.name)}（${c.studentCount} 人）</option>`).join('')}
        </select>
      </div>
      <div id="b-preview" class="muted" aria-live="polite">选择班级后点「预览」查看将要发生什么。</div>
      <div class="actions">
        <button class="btn ghost" id="b-cancel">取消</button>
        <button class="btn ghost" id="b-preview-btn">预览</button>
        <button class="btn" id="b-run" disabled>执行加入</button>
      </div>
    </div>`;
  mountModal(mask);
  const view = Enterprise.scope(mask);
  let saving = false, previewId = 0, review = null, previous = null;
  const close = () => { if (!saving) mask.close(); };
  mask.querySelector('#b-cancel').addEventListener('click', close);
  mask.addEventListener('click', e => { if (e.target === mask) close(); });

  const classSel = mask.querySelector('#b-class');
  const previewBox = mask.querySelector('#b-preview');
  const runBtn = mask.querySelector('#b-run');

  const previewBtn = mask.querySelector('#b-preview-btn');
  const courseVersion = ws.data.courseVersion;
  function showBulkError(error) {
    review = null;
    runBtn.disabled = true;
    previewBox.innerHTML = `<div class="notice bad" role="alert">${esc(error.message)}</div>`;
    if (error.error === 'OFFERING_CHANGED') {
      const refresh = document.createElement('button');
      refresh.type = 'button';
      refresh.className = 'btn ghost';
      refresh.textContent = '刷新课程';
      refresh.onclick = () => {
        if (!view.current()) return;
        close();
        renderWorkspace(ws.courseId);
      };
      previewBox.append(refresh);
    }
  }
  classSel.onchange = () => {
    previous = null;
    previewId++;
    review = null;
    runBtn.disabled = true;
    previewBtn.disabled = false;
    previewBox.textContent = '已更换班级，请重新预览。';
  };
  previewBtn.addEventListener('click', async () => {
    const id = ++previewId, classId = classSel.value;
    review = null;
    previewBtn.disabled = runBtn.disabled = true;
    previewBox.textContent = '正在核对成员…';
    try {
      const p = await api('POST', `/api/teacher/courses/${encodeURIComponent(ws.courseId)}/members:bulk`,
        { dryRun: true, classId, expectedCourseVersion: courseVersion });
      if (!view.current() || id !== previewId || classSel.value !== classId) return;
      if (!courseVersion || p.preview?.courseVersion !== courseVersion) {
        showBulkError({error: 'OFFERING_CHANGED', message: '课程信息已更新，请刷新课程并重新核对。'});
        return;
      }
      previewBox.innerHTML = bulkRoster(previous, p);
      previous = p;
      review = { classId, preview: p.preview };
      runBtn.disabled = !(p.toAdd > 0);
    } catch (e) {
      if (!view.current() || id !== previewId) return;
      showBulkError(e);
    } finally {
      if (view.current() && id === previewId) previewBtn.disabled = false;
    }
  });

  runBtn.addEventListener('click', async () => {
    if (saving || !review || review.classId !== classSel.value) return;
    saving = true;
    mask.setAttribute('data-writing', '');
    classSel.disabled = previewBtn.disabled = runBtn.disabled = mask.querySelector('#b-cancel').disabled = true;
    try {
      const r = await api('POST', `/api/teacher/courses/${encodeURIComponent(ws.courseId)}/members:bulk`,
        { dryRun: false, classId: review.classId, preview: review.preview });
      if (!view.current()) return;
      saving = false;
      close();
      toast(`已加入 ${r.added} 人，跳过 ${r.skipped} 人`);
      // Keep the selected group and the deep link in agreement after a roster update.
      ws.page = 1;
      await renderWorkspace(ws.courseId);
    } catch (e) {
      if (!view.current()) return;
      saving = false;
      classSel.disabled = previewBtn.disabled = mask.querySelector('#b-cancel').disabled = false;
      showBulkError(e);
    } finally {
      mask.removeAttribute('data-writing');
    }
  });
}

/* ---------------- 班级与学生目录（P4） ---------------- */

// 仅本次登录、本页内的筛选可复用课程响应。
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
    const [res] = await Promise.all([api('GET', '/api/classes'),loadFeature('directory-tools')]);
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
  const previousRelation = dir.relation;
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
    dir.page = response.page;
    dir.err = null;
    // 数据可能已变（新增/删除学生），上一轮删除被拒的关联数不再可信
    if (dir.relation === previousRelation) dir.relation = null;
  } catch (e) {
    if (!current()) return;
    dir.data = null;
    dir.err = e;
  }
  // 查询和翻页只刷新名单，保留正在输入的搜索框和已打开的目录弹窗。
  if (app.querySelector('#student-list')) paintStudentList(dir.classes.find(c => c.classId === classId));
  else paintDirectory();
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
    <div>
      <input class="input" type="search" id="class-search" aria-label="搜索班级" placeholder="搜索班级" value="${esc(dir.classFilter)}">
    </div>
    <div class="class-strip">${dir.classes.map(classRowHtml).join('')}</div>
    <p class="muted" data-no-class role="status" ${dir.classFilter && !shown.length ? '' : 'hidden'}>没有匹配的班级</p>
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
  const bodyHtml = `
    <div class="directory-tools">
      <label class="input-wrap">${ICON.search}<input class="input" type="search" id="stu-search" aria-label="搜索学生" aria-keyshortcuts="/" placeholder="按学号或姓名搜索" value="${esc(dir.q)}"></label>
      <div class="grow"></div>
      <span class="muted" id="student-count" role="status"></span>
    </div>
    <div id="student-list"></div>`;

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

  document.getElementById('import-students')?.addEventListener('click', () => DirectoryTools.openImport(current));

  const addBtn = document.getElementById('add-student');
  if (addBtn) addBtn.addEventListener('click', () => openStudentModal(current.classId, current.name));

  const rnBtn = document.getElementById('rename-class');
  if (rnBtn) rnBtn.addEventListener('click', () => openClassModal('rename', current));

  const searchEl = document.getElementById('stu-search');
  const searchView = Enterprise.scope(searchEl);
  function search() {
    if (!searchView.current()) return;
    dir.q = searchEl.value.trim();
    dir.page = 1;
    loadStudents();
  }
  function queueSearch(e) {
    if (!searchView.current()) return;
    directoryRequest += 1;
    clearTimeout(directoryTimer);
    if (e.isComposing) return;
    // 防抖期间保留新关键词，避免旧列表的翻页或重试取消新查询。
    dir.q = searchEl.value.trim();
    dir.page = 1;
    app.querySelectorAll('#page-prev,#page-next,#retry-students').forEach(button => { button.disabled = true; });
    directoryTimer = setTimeout(search, 320);
  }
  searchEl.addEventListener('input', queueSearch);
  searchEl.addEventListener('compositionend', queueSearch);
  searchEl.addEventListener('keydown', e => {
    if (e.key === 'Enter' && !e.isComposing && e.keyCode !== 229 && !e.repeat) search();
  });
  paintStudentList(current);
}

function paintStudentList(current) {
  const list = document.getElementById('student-list');
  const loading = !dir.data && !dir.err;
  app.querySelectorAll('#rename-class,#import-students,#add-student,#batch-add-side,#new-class-side,#stu-search')
    .forEach(control => { control.disabled = loading; });
  const count = document.getElementById('student-count');
  count.textContent = '';
  if (loading) {
    list.innerHTML = skeletonRows(4);
    return;
  }
  if (dir.err) {
    list.innerHTML = errorState(dir.err, 'retry-students');
    list.querySelector('#retry-students').onclick = () => loadStudents();
    return;
  }
  const d = dir.data;
  const pages = Math.max(1, Math.ceil(d.total / d.pageSize));
  const countLine = dir.q
    ? `匹配 ${d.total} 条 · 本班共 ${d.matchedOf} 名学生`
    : `共 ${d.total} 名学生 · 第 ${d.page} / ${pages} 页`;
  count.textContent = countLine;
  // An in-flight search can replace the row before or after a transfer dialog closes.
  const focusedId = list.contains(document.activeElement) && document.activeElement.dataset.transferStudent;
  const transferTarget = id => list.isConnected
    ? list.querySelector(`[data-transfer-student="${CSS.escape(id)}"]`) || document.getElementById('stu-search')
    : null;
  list.innerHTML = studentsBodyHtml(d, current, pages, countLine);
  if (focusedId) transferTarget(focusedId)?.focus();
  list.querySelectorAll('[data-transfer-student]').forEach(button => {
    button.onclick = () => {
      const student = d.items.find(item => item.studentId === button.dataset.transferStudent);
      if (student) DirectoryTools.openTransfer(student, current, () => transferTarget(student.studentId));
    };
  });
  list.querySelector('#add-student-empty')?.addEventListener('click', () => openStudentModal(current.classId, current.name));
  list.querySelector('#del-class').onclick = () => openDeleteClass(current);

  const clearQ = document.getElementById('clear-q');
  if (clearQ) clearQ.addEventListener('click', () => {
    document.getElementById('stu-search').value = '';
    dir.q = '';
    dir.page = 1;
    loadStudents();
  });

  const prev = document.getElementById('page-prev');
  if (prev) prev.addEventListener('click', () => {
    dir.page = Math.max(1, d.page - 1);
    loadStudents();
  });
  const next = document.getElementById('page-next');
  if (next) next.addEventListener('click', () => {
    dir.page = d.page + 1;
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

function studentsBodyHtml(d, current, pages, countLine) {
  const items = d.items || [];

  // 三态：搜索无匹配 ≠ 该班没有学生
  let tableHtml;
  if (items.length === 0 && dir.q) {
    tableHtml = emptyState({
      icon: ICON.search,
      tone: 'search',
      title: '没有匹配的学生',
      desc: `搜索「${esc(dir.q)}」，${d.matchedOf} 人中 0 人命中。`,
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
                  aria-label="删除学生 ${esc(s.name)}，学号 ${esc(s.sno)}" data-name="${esc(s.name)}" data-sno="${esc(s.sno)}">删除</button>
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

  return `<div class="panel">${tableHtml}</div>${classDetailsHtml(current)}`;
}

function classDetailsHtml(current) {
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
      // Make the new selection visible immediately. Never leave the old
      // students or write actions active beneath a newly selected class.
      dir.data = dir.err = null;
      paintDirectory();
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

function trimClassName(value) {
  // 与 ClassService 一致，除浏览器 trim 的空白外还去掉首尾的 ASCII 控制字符。
  const padding = /[\s\x00-\x1f]/;
  let start = 0, end = value.length;
  while (start < end && padding.test(value[start])) start++;
  while (end > start && padding.test(value[end - 1])) end--;
  return value.slice(start, end);
}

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
        <input class="input" id="cls-name" aria-describedby="cls-err" placeholder="如 2026计算机应用3班" value="${isCreate ? '' : esc(current.name)}">
        <div class="err" id="cls-err" role="alert" hidden></div>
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
  const cancelBtn = mask.querySelector('#cls-cancel');

  cancelBtn.addEventListener('click', close);
  mask.addEventListener('click', e => { if (e.target === mask) cancelBtn.click(); });

  function clearNameError() {
    nameEl.classList.remove('invalid');
    nameEl.removeAttribute('aria-invalid');
    errEl.hidden = true;
    errEl.textContent = '';
  }
  function showNameError(message) {
    nameEl.classList.add('invalid');
    nameEl.setAttribute('aria-invalid', 'true');
    errEl.hidden = false;
    errEl.textContent = message;
    nameEl.focus();
  }
  nameEl.addEventListener('input', clearNameError);

  async function submit() {
    if (okBtn.disabled || !mask.open || !view.current()) return;
    clearNameError();
    const name = trimClassName(nameEl.value);
    if (!name) return showNameError('班级名称不能为空');
    if (name.length > 100) return showNameError('班级名称过长，最多 100 个长度单位（常用汉字占 1，表情通常占 2）');
    okBtn.disabled = cancelBtn.disabled = nameEl.readOnly = true;
    mask.setAttribute('data-writing', '');
    try {
      if (isCreate) {
        const created = await Enterprise.request(view, 'POST', '/api/classes', { name });
        if (!view.current()) return;
        close();
        toast('班级已创建');
        // 新建后直接选中它，省得老师再去找
        dir.classId = created.classId;
        dir.classFilter = '';
        dir.q = '';
        dir.page = 1;
        dir.relation = null;
        renderDirectory();
      } else {
        await Enterprise.request(view, 'PATCH', '/api/classes/' + encodeURIComponent(current.classId), { name });
        if (!view.current()) return;
        close();
        toast('已重命名');
        if (!name.includes(dir.classFilter)) dir.classFilter = '';
        renderDirectory();
      }
    } catch (e) {
      if (!view.current()) return;
      okBtn.disabled = cancelBtn.disabled = nameEl.readOnly = false;
      mask.removeAttribute('data-writing');
      // 名称冲突与「目标已消失」必须是两种提示
      if (e.error === 'NAME_TAKEN' || e.error === 'VALIDATION_FAILED') {
        showNameError(e.message);
      } else if (e.error === 'NOT_FOUND') {
        close();
        toast('该班级已被删除', true);
        renderDirectory();
      } else {
        errEl.hidden = false;
        errEl.textContent = e.message;
      }
    }
  }

  okBtn.addEventListener('click', submit);
  nameEl.addEventListener('keydown', e => {
    if (e.key === 'Enter' && !e.isComposing && e.keyCode !== 229 && !e.repeat) {
      e.preventDefault();
      submit();
    }
  });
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
        <input class="input" id="stu-sno" aria-describedby="sno-err" placeholder="如 2026010107" inputmode="numeric">
        <div class="err" id="sno-err" role="alert" hidden></div>
      </div>
      <div class="field">
        <label for="stu-name">姓名</label>
        <input class="input" id="stu-name" aria-describedby="name-err" placeholder="如 孙悦">
        <div class="err" id="name-err" role="alert" hidden></div>
      </div>
      <div class="field">
        <div style="font-size:12.5px;font-weight:600;color:var(--ink-2);margin-bottom:2px">初始口令</div>
        <div class="muted" style="padding:8px 0">由系统生成，创建成功后一次性显示</div>
      </div>
      <div id="stu-result" role="status"></div>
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
  const closeBtn = mask.querySelector('#stu-cancel');

  let phase = 'editing', revision = 0;
  function setPhase(next) {
    phase = next;
    const locked = phase !== 'editing';
    mask.toggleAttribute('data-account-write', locked);
    snoEl.readOnly = nameEl.readOnly = locked;
    createBtn.disabled = previewBtn.disabled = locked;
    closeBtn.disabled = phase === 'saving';
    createBtn.textContent = phase === 'saving' ? '正在创建…' : '创建';
    if (phase === 'done') {
      createBtn.hidden = previewBtn.hidden = true;
      closeBtn.classList.remove('ghost');
      closeBtn.textContent = '完成';
      closeBtn.focus();
    }
  }
  function close() {
    if (phase === 'saving' || !mask.open) return;
    const refresh = phase === 'done' && view.current();
    mask.close();
    if (refresh) renderDirectory();
  }
  closeBtn.addEventListener('click', close);
  mask.addEventListener('click', e => { if (e.target === mask) close(); });

  function body(dryRun) {
    return { name: nameEl.value.trim(), sno: snoEl.value.trim(), classId, dryRun };
  }

  function invalidatePreview() {
    if (phase !== 'editing') return;
    revision++;
    previewBtn.disabled = false;
    resultBox.replaceChildren();
    for (const [input, error] of [[snoEl, snoErr], [nameEl, nameErr]]) {
      error.hidden = true;
      error.textContent = '';
      input.classList.remove('invalid');
      input.removeAttribute('aria-invalid');
    }
  }
  snoEl.addEventListener('input', invalidatePreview);
  nameEl.addEventListener('input', invalidatePreview);

  function showFieldError(input, error, reason) {
    input.classList.add('invalid');
    input.setAttribute('aria-invalid', 'true');
    error.textContent = reason;
    error.hidden = false;
  }

  function showErr(e) {
    if (e.error === 'SNO_TAKEN') {
      const c = e.body.conflictWith || {};
      showFieldError(snoEl, snoErr, `该学号已存在：${c.name || ''}（${c.sno || ''}）`);
      snoEl.focus();
      return;
    }
    if (e.error === 'VALIDATION_FAILED') {
      const fes = e.body.fieldErrors || [];
      fes.forEach(fe => {
        if (fe.field === 'sno') showFieldError(snoEl, snoErr, fe.reason);
        if (fe.field === 'name') showFieldError(nameEl, nameErr, fe.reason);
      });
      if (!snoErr.hidden) return snoEl.focus();
      if (!nameErr.hidden) return nameEl.focus();
    }
    resultBox.innerHTML = `<div class="notice bad" style="margin-bottom:0">${esc(e.message)}</div>`;
  }

  previewBtn.addEventListener('click', async () => {
    if (phase !== 'editing' || previewBtn.disabled || !mask.open) return;
    invalidatePreview();
    const ticket = revision;
    const current = () => view.current() && mask.open && phase === 'editing' && ticket === revision;
    previewBtn.disabled = true;
    try {
      const r = await Enterprise.request({...view, current}, 'POST', '/api/student-accounts', body(true));
      if (!current()) return;
      resultBox.innerHTML = `<div class="notice">
        ${ICON.clock}<div>预览：将使用登录名 <b class="mono">${esc(r.preview.loginName)}</b>，
        口令创建成功后才显示。预览不落库。</div></div>`;
    } catch (e) {
      if (!current()) return;
      showErr(e);
    } finally {
      if (current()) previewBtn.disabled = false;
    }
  });

  createBtn.addEventListener('click', async () => {
    if (phase !== 'editing' || !mask.open || !view.current()) return;
    invalidatePreview();
    setPhase('saving');
    try {
      const r = await Enterprise.request(view, 'POST', '/api/student-accounts', body(false));
      if (!view.current() || !mask.open) return;
      setPhase('done');
      if (!r?.account?.loginName || !r.account.initialPassword) {
        showErr({message:'创建响应缺少账号或口令。请关闭后核对目录，勿重复创建。'});
        return;
      }
      // 一次性凭据：只在这次结果里显示
      resultBox.innerHTML = `
        <div class="notice ok">
          ${ICON.check}
          <div><b>创建成功</b>　${esc(r.name)}（<span class="mono">${esc(r.sno)}</span>）已加入 ${esc(r.className || className)}
          <div style="margin-top:8px;font-size:13px">
            最终登录名：<b class="mono">${esc(r.account.loginName)}</b><br>
            初始口令：<b class="mono">${esc(r.account.initialPassword)}</b>
          </div>
          <div class="muted" style="margin-top:6px">请保存登录名和初始口令，关闭后不再显示。</div>
          </div>
        </div>`;
    } catch (e) {
      if (!view.current() || !mask.open) return;
      setPhase(e.body?.uncertain ? 'done' : 'editing');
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
      <div class="sub">将删除 <b>${esc(current.name)}</b>（${current.studentCount} 名学生）。有专业归属或必修要求的班级不能删除。此操作不可恢复。</div>
      <div id="dc-err"></div>
      <div class="actions">
        <button class="btn ghost" id="dc-cancel">取消</button>
        <button class="btn" id="dc-ok">确认删除</button>
      </div>
    </div>`;
  const view = Enterprise.scope(mask);
  const close = () => mask.close();
  bindDeleteDialog(mask, async () => {
    try {
      await api('DELETE', '/api/classes/' + encodeURIComponent(current.classId));
      if (!view.current()) return;
      close();
      toast('班级已删除');
      dir.classId = null;
      renderDirectory();
    } catch (e) {
      if (!view.current()) return;
      if (e.error === 'CLASS_CONFIGURED') {
        const detail = e.body || {};
        mask.querySelector('#dc-err').textContent = '专业 ' + (detail.major || '未设置') +
          '，必修 ' + (detail.required || 0) + ' 门。请教务在班级必修清单核对并解除关联后重试。';
      } else if (e.error === 'CLASS_IN_USE') {
        const r = e.body.relation || {};
        dir.relation = {
          message: e.message,
          studentCount: r.studentCount,
          historyCourseGroupRefs: r.historyCourseGroupRefs,
          hasScoreSheet: r.hasScoreSheet
        };
        close();
        const details = app.querySelector('#student-list .class-details');
        if (details) {
          details.outerHTML = classDetailsHtml(current);
          app.querySelector('#del-class').onclick = () => openDeleteClass(current);
        }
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
  const view = Enterprise.scope(mask);
  const close = () => mask.close();
  bindDeleteDialog(mask, async () => {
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

// On a cancelled hash navigation, return to the existing entry. Replacing the
// target URL instead would leave two identical entries or overwrite the prior page.
let activeEntry = null;
let routedPath = location.pathname;
let restoringShell = null;
let pendingLeave = null;
function currentEntry() {
  if (window.navigation?.currentEntry) {
    const {index,key} = window.navigation.currentEntry;
    return {index,key};
  }
  if (history.state?.folioIndex == null) {
    history.replaceState({...history.state,folioIndex:(activeEntry?.index ?? 0) + 1}, '');
  }
  return {index:history.state.folioIndex};
}

function restoreHistory(shell, entry) {
  // History can trim old entries, shifting the index of the page we kept.
  const prior = activeEntry.key ? window.navigation.entries().find(e => e.key === activeEntry.key) : null;
  const delta = (prior?.index ?? activeEntry.index) - entry.index;
  if (delta) {
    restoringShell = shell;
    history.go(delta);
  }
}

function leavePrompt() {
  return typeof Gradebook !== 'undefined' && Gradebook.noteDirty() ? '评语还未保存。放弃修改并离开？'
    : app.querySelector('.score-table') && isDirty() ? '还有未暂存的成绩。放弃修改并离开？'
    : typeof Lessons !== 'undefined' && Lessons.dirty() ? '学习内容尚未保存。放弃修改并离开？'
    : window.AcademicUI?.dirty() ? '还有未提交的申请或办理意见。放弃修改并离开？'
    : window.ResultsUI?.dirty() ? '还有未保存的成绩或复核内容。放弃修改并离开？' : '';
}

// A hash can change before navigation is accepted. A pending preview or
// write belongs to the original view until it is restored or replaced.
function waitForProtectedRoute(view) {
  const shell = app.querySelector('.shell');
  if (view.token !== Store.token || view.route !== shell?.dataset.route) return;
  // The score editor reports an interrupted draft save immediately. Only the
  // results forms keep their pending previews while a discard is undecided.
  if (!campusWriting() && !window.ResultsUI?.dirty()) return;
  return new Promise(resolve => {
    const finish = () => {
      window.removeEventListener('hashchange', check);
      window.removeEventListener('popstate', check);
      document.removeEventListener('folio:route-start', finish);
      clearTimeout(timer);
      resolve();
    };
    const check = () => {
      if (view.route === routeHash() || !shell.isConnected) finish();
    };
    // If the browser ignores a traversal, keep the original view and its
    // receipt together. Never restore an old URL after a session or view change.
    let timer = setTimeout(function recover() {
      if (shell.isConnected && view.token === Store.token && view.route === shell.dataset.route &&
          view.route !== routeHash()) {
        // Never decide on behalf of someone still reading the discard prompt.
        if (pendingLeave?.shell === shell) {
          timer = setTimeout(recover, 5000);
          return;
        }
        if (campusWriting() || restoringShell === shell) {
          history.replaceState(history.state, '', '/' + view.route);
          routedPath = location.pathname;
          activeEntry = currentEntry();
          restoringShell = null;
        }
      }
      finish();
    }, 5000);
    window.addEventListener('hashchange', check);
    window.addEventListener('popstate', check);
    document.addEventListener('folio:route-start', finish, {once:true});
  });
}

async function render(options) {
  // A fragment link from a bookmarked page must still resolve to the original
  // root route. Replace this entry without adding an extra Back step.
  if (location.hash && isClassroomPath(location.pathname)) {
    history.replaceState(history.state, '', '/' + location.hash);
  }
  routedPath = location.pathname;
  const requestedHash = routeHash();
  const hash = requestedHash || '#/login';
  const shell = app.querySelector('.shell');
  const previous = shell?.dataset.route;
  if (restoringShell) {
    const restored = shell === restoringShell && hash === previous;
    restoringShell = null;
    if (restored) return;
  }
  const entry = currentEntry();
  if (pendingLeave) {
    const prior = pendingLeave;
    pendingLeave = null;
    prior.dialog?.close();
    // Back can return directly to the mounted editor before the user has
    // answered the discard prompt. Keep its DOM and invalidate the old answer.
    if (shell === prior.shell && requestedHash === previous) {
      activeEntry = entry;
      return;
    }
  }
  if (Store.token && previous) {
    if (waitForCampusWrite()) {
      if (hash !== previous) restoreHistory(shell, entry);
      return;
    }
    const prompt = leavePrompt();
    if (prompt) {
      const answer = confirmAction(prompt);
      const check = {shell, dialog:document.querySelector('.decision-dialog[open]')};
      pendingLeave = check;
      const leave = await answer;
      if (pendingLeave !== check) return;
      pendingLeave = null;
      if (routeHash() !== requestedHash || !shell.isConnected) return;
      if (!leave) {
        restoreHistory(shell, entry);
        return;
      }
    }
  }
  activeEntry = entry;
  if (typeof Daybook !== 'undefined') Daybook.remember();
  Enterprise.startRoute(options?.background===true);
  if (!Store.token && !/^#\/(login|register|recover)/.test(hash)) Store.start();
  clearTimeout(directoryTimer);
  app.querySelectorAll('dialog').forEach(dialog => { if (dialog.open) dialog.close(); dialog.remove(); });
  const routeView = Enterprise.scope();
  const paint = () => renderPage(hash, routeView);
  if (typeof Volumes !== 'undefined' && Volumes.opening()) return paint();
  // The router dispatches immediately. Only the transition needs the data-ready
  // promise, so a remount can supersede a pending request on the same URL.
  PageMotion.run(hash, paint, routeView);
}

async function renderPage(hash, routeView) {
  if (hash.startsWith('#/recover')) {
    if (Store.token) resetClientSession();
    return Enterprise.recover();
  }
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
  const landing = homePaths[me.role];
  if (me.coreTeaching && isClassroomPath(landing) && hash === '#' + landing &&
      (location.pathname !== landing || location.hash || location.search)) {
    history.replaceState(history.state, '', landing);
    routedPath = location.pathname;
  }
  const bundle = me.role!=='STUDENT' ? 'staff' : me.coreTeaching ? 'basicReader' : 'reader';
  try {
    if (!readyWorkspaces.has(bundle)) {
      const groups = bundle==='basicReader' ? ['common','catalog']
        : bundle==='reader' ? ['common','catalog','workspace','reader'] : ['common','workspace','staff'];
      await Promise.all(['workspace-paper', ...groups].map(loadFeature));
      readyWorkspaces.add(bundle);
    }
  } catch (error) {
    if (!routeView.current()) return;
    app.innerHTML = authLayout(`<h2>工作区暂时无法打开</h2><p class="auth-sub" role="alert">${esc(error.message)}</p>
      <button type="button" class="btn" id="retry-workspace">重新加载工作区</button>
      <a href="#/login">返回登录</a>`);
    const retry = document.getElementById('retry-workspace');
    retry.onclick = () => { retry.disabled = true; render(); };
    retry.focus();
    return;
  }
  if (!routeView.current()) return;
  FolioLive.start();
  if (hash === '#/account/security') {
    if (me.role !== 'STUDENT' || !me.coreTeaching) return Enterprise.security();
    // Old bookmarks still open account controls, within the single classroom view.
    history.replaceState(history.state, '', homePaths.STUDENT);
    routedPath = location.pathname;
    const reader = Enterprise.scope();
    await StudentCatalog.render();
    if (reader.current()) return Enterprise.readerAccount();
    return;
  }
  if (me.role === 'STUDENT' && me.coreTeaching && hash.split('?')[0] !== '#/student/grades') {
    go('#/student/grades');
    return;
  }
  if (hash === '#/campus/roster' && me.role === 'ADMIN') { await renderDirectory(); return; }
  if (hash.startsWith('#/campus/')) { await CampusUI.render(hash.split('?')[0].slice(9)); return; }
  if (me.role === 'ADMIN') { go('#/campus/home'); return; }
  if (hash.startsWith('#/lessons/')) {
    const id = courseIdFromRoute(hash.slice('#/lessons/'.length).split('?')[0], me.role==='TEACHER'?'#/teacher/courses':'#/student/courses');
    if (id === null) return;
    return Lessons.render(id,new URLSearchParams(hash.split('?')[1]||'').get('session'));
  }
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
  if (hash === '#/student/today' || hash.split('?')[0] === '#/student/courses') {
    if (me.role !== 'STUDENT') { go('#/teacher/dashboard'); return; }
    if (hash === '#/student/today') return Daybook.today();
    return StudentCatalog.render(new URLSearchParams(hash.split('?')[1] || '').get('status'), true);
  }
  if (hash.startsWith('#/student/courses/')) {
    if (me.role !== 'STUDENT') { go('#/teacher/dashboard'); return; }
    const id = courseIdFromRoute(hash.split('/')[3].split('?')[0], '#/student/grades');
    if (id !== null) return Learning.studentDetail(id);
    return;
  }
  if (hash.split('?')[0] === '#/student/growth') {
    if (me.role !== 'STUDENT') { go('#/teacher/dashboard'); return; }
    return Growth.render(new URLSearchParams(hash.split('?')[1]||'').get('term'));
  }
  if (hash === '#/student/report') {
    if (me.role !== 'STUDENT') { go('#/teacher/dashboard'); return; }
    stuCache = null; return Gradebook.transcript();
  }
  if (hash.startsWith('#/student/grades')) {
    if (me.role !== 'STUDENT') { go('#/teacher/dashboard'); return; }
    const status = new URLSearchParams(hash.split('?')[1] || '').get('status');
    return StudentCatalog.render(status);
  }

  openHome(me.role);
}

sessionEvents?.addEventListener('message', event => {
  if (!['opened', 'closed'].includes(event.data)) return;
  resetClientSession();
  if (event.data === 'closed') { go('#/login'); return; }
  // No credentials are sent between tabs. Resolve identity again from the cookie.
  go('#/');
});
// A history traversal across different pathnames emits popstate without a
// hashchange. A normal fragment click can emit both, so handle it only once.
window.addEventListener('popstate', () => {
  if (location.pathname !== routedPath) render();
});
window.addEventListener('hashchange', render);
render();
