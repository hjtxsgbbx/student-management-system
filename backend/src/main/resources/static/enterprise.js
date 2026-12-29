/* Account security and teaching history. Async results belong to one route,
   DOM mount and captured session; none may act on a later login. */
const Enterprise = (() => {
  let routeEpoch = 0;
  const obsolete = new DOMException('页面或登录已改变', 'AbortError');
  const pending = new Set();
  const policy = Object.freeze({minPasswordLength:15, maxPasswordLength:128});
  const actions = Object.freeze({SCORE_CHANGED:'成绩修改', SHEET_PUBLISHED:'成绩公布', FEEDBACK_CHANGED:'评语修改'});

  function notifyRequests() {
    document.dispatchEvent(new CustomEvent('folio:requests', {detail:{pending:pending.size}}));
  }

  let backgroundRoute=false;
  const active=()=>{backgroundRoute=false;};
  document.addEventListener('pointerdown',active,true);
  document.addEventListener('keydown',active,true);

  function startRoute(background=false) {
    backgroundRoute=background;
    routeEpoch += 1;
    document.dispatchEvent(new Event('folio:route-start'));
    pending.forEach(controller => controller.abort());
    pending.clear();
    notifyRequests();
    document.querySelector('#security-password-form')?.reset();
    document.querySelector('#recovery-code-form')?.reset();
    document.querySelector('#recovery-output')?.replaceChildren();
    document.querySelector('#recover-form')?.reset();
    return routeEpoch;
  }
  function scope(root = null) {
    const epoch = routeEpoch, route = routeHash(), token = Store.token;
    return {token, route, current:() => epoch === routeEpoch && route === routeHash() && token === Store.token && (!root || root.isConnected)};
  }
  function endSession(view, message, expired = false) {
    if (!view.current()) return;
    resetClientSession();
    if (!expired) sessionEvents?.postMessage('closed');
    app.replaceChildren();
    go('#/login', {expired, securityNotice:message});
  }
  // Every API consumer uses this boundary, including legacy views. Check the
  // captured login/route/mount before delivering data or expiring a session.
  async function request(view, method, path, body, asBlob = false, timeoutMs = 15000) {
    if (!view.current()) throw obsolete;
    const headers = Store.headers();
    if (method==='GET' && (view.background || backgroundRoute)) headers['X-Folio-Background']='1';
    if (!Number.isFinite(timeoutMs) || timeoutMs <= 0) throw new RangeError('请求超时须为正数');
    const encoded = body === undefined ? undefined : JSON.stringify(body);
    const controller = new AbortController();
    const uncertain = !['GET','HEAD','OPTIONS'].includes(method.toUpperCase());
    let timedOut = false;
    const timer = setTimeout(() => { timedOut = true; controller.abort(); }, timeoutMs);
    pending.add(controller);
    notifyRequests();
    try {
      let response, text;
      try {
        response = await fetch(path, {method, headers, credentials:'same-origin', signal:controller.signal, body:encoded});
        if (response.ok && asBlob) {
          const blob = await response.blob();
          if (!view.current()) throw obsolete;
          return blob;
        }
        text = await response.text();
      } finally {
        // A discard prompt can outlast the timeout. Only measure network I/O.
        clearTimeout(timer);
      }
      if (view.route !== routeHash()) await waitForProtectedRoute(view);
      if (!view.current()) throw obsolete;
      let data = null;
      try { data = text ? JSON.parse(text) : null; }
      catch (_) {
        if (response.ok) throw new ApiError(response.status, {error:'INVALID_RESPONSE',
          message:uncertain ? '服务已接受操作，但返回的数据无法读取。请刷新核对结果，勿重复提交。' : '服务返回了无法读取的数据，请重试。',
          uncertain, accepted:uncertain}, response.headers.get('X-Request-ID'));
        data = {message:'服务请求失败，请重试。'};
      }
      if (!response.ok) {
        if (view.token && (response.status === 401 || data?.error === 'CSRF_INVALID')) endSession(view, '', true);
        throw new ApiError(response.status, data, response.headers.get('X-Request-ID'));
      }
      if (path === '/api/me') {
        const proof = response.headers.get('X-CSRF-Token');
        if (!proof) throw new Error('无法验证当前会话，请重新登录。');
        Store.csrf = proof;
        Store.live = response.headers.get('X-Folio-Live');
      }
      return data;
    } catch (error) {
      if (error !== obsolete && view.route !== routeHash()) await waitForProtectedRoute(view);
      if (!view.current()) throw obsolete;
      if (timedOut || error instanceof TypeError) {
        const code = timedOut ? 'REQUEST_TIMEOUT' : 'NETWORK_ERROR';
        const reason = timedOut ? '请求超时。' : '网络连接中断，请检查网络。';
        const advice = uncertain ? '操作可能已在服务器完成，请刷新核对结果后再操作。' : '请恢复连接后重试。';
        throw new ApiError(0, {error:code, message:reason + advice, uncertain});
      }
      throw error;
    } finally {
      pending.delete(controller);
      notifyRequests();
    }
  }
  // A mount starts closed. Malformed/unavailable public options cannot enable
  // demo credentials or self registration, nor reset an authenticated session.
  async function authOptions(view) {
    try {
      const response = await fetch('/api/auth/options', {headers:{Accept:'application/json'}, cache:'no-store'});
      if (!response.ok) throw new Error('options unavailable');
      const data = await response.json();
      if (!view.current()) throw obsolete;
      if (!data || typeof data.demoMode !== 'boolean' || typeof data.selfRegistrationEnabled !== 'boolean' ||
          data.minPasswordLength !== 15 || data.maxPasswordLength !== 128) throw new Error('invalid auth options');
      return {...policy, demoMode:data.demoMode, selfRegistrationEnabled:data.selfRegistrationEnabled, available:true};
    } catch (_) { return {...policy, demoMode:false, selfRegistrationEnabled:false, available:false}; }
  }
  const passwordLength = value => Array.from(value).length;
  function passwordError(current, next, confirmation) {
    if (!current) return {field:'current', message:'请输入当前口令。'};
    const size = passwordLength(next);
    if (size < 15 || size > 128) return {field:'new', message:'新口令须为 15–128 个字符；支持空格和 Unicode 字符。'};
    if (next === current) return {field:'new', message:'新口令不能与当前口令相同。'};
    if (next !== confirmation) return {field:'confirm', message:'两次输入的新口令不一致。'};
    return null;
  }
  function dateLabel(value) {
    if (!value) return '未提供';
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? '时间不可用' : new Intl.DateTimeFormat('zh-CN', {
      year:'numeric', month:'2-digit', day:'2-digit', hour:'2-digit', minute:'2-digit', hour12:false
    }).format(date);
  }
  function time(value) { return `<time${value ? ` datetime="${esc(value)}"` : ''}>${esc(dateLabel(value))}</time>`; }
  function message(host, text, bad = false) {
    host.className = 'enterprise-message' + (bad ? ' is-error' : ''); host.textContent = text;
  }
  function writeFailure(host, error, fallback) {
    message(host, error.message || fallback, true);
    const reference = errorReference(error);
    if (reference) host.insertAdjacentHTML('beforeend', reference);
    host.setAttribute('tabindex','-1');
  }
  function loading(text) {
    return `<div class="enterprise-state" role="status"><span class="enterprise-spinner" aria-hidden="true"></span><p>${esc(text)}</p></div>`;
  }
  function failure(error, retryId) {
    return `<div class="enterprise-state is-error" role="alert">${glyph('triangle-alert')}<h3>暂时无法读取</h3><p>${esc(error.message || '连接未完成，请重试。')}${errorReference(error)}</p><button type="button" class="btn ghost" id="${retryId}">重试</button></div>`;
  }

  function recover() {
    app.innerHTML = authLayout(`<h2>找回口令</h2>
      <p class="auth-sub">输入一次性恢复码和新口令，重设后需重新登录。</p>
      <details class="recovery-help"><summary>恢复码遗失或过期了？</summary>
        <p>学生和教师可携本人证件到教务处核验，领取 15 分钟有效的临时恢复码。过期后请重新领取。</p>
      </details>
      <form id="recover-form">
        <div class="field"><label for="recover-login">登录名</label><input class="input" id="recover-login" autocomplete="username" required maxlength="128"></div>
        <div class="field"><label for="recover-code">恢复码</label><input class="input" id="recover-code" autocomplete="off" type="password" placeholder="32 位，可带连字符" required maxlength="128"></div>
        <div class="field"><label for="recover-new">新口令</label><input class="input" id="recover-new" autocomplete="new-password" type="password" placeholder="15–128 个字符" required></div>
        <div class="field"><label for="recover-confirm">确认新口令</label><input class="input" id="recover-confirm" autocomplete="new-password" type="password" required></div>
        <p id="recover-error" class="enterprise-message is-error" role="alert"></p>
        <button class="btn submit" type="submit">重设口令并结束所有会话</button>
      </form><p class="auth-foot"><a href="#/login">返回登录</a></p>`);
    document.title = '找回口令 · 学序 Folio';
    const form = app.querySelector('#recover-form'), view = scope(form);
    const submit = form.querySelector('button'), status = form.querySelector('#recover-error');
    const next = form.querySelector('#recover-new'), confirm = form.querySelector('#recover-confirm');
    form.onsubmit = async event => {
      event.preventDefault();
      if (submit.disabled || !view.current()) return;
      const size = passwordLength(next.value);
      if (size < 15 || size > 128) { message(status, '新口令须为 15–128 个字符。', true); next.focus(); return; }
      if (next.value !== confirm.value) { message(status, '两次输入的新口令不一致。', true); confirm.focus(); return; }
      submit.disabled = true; message(status, '正在验证恢复码…');
      try {
        const result = await request(view, 'POST', '/api/auth/recover', {
          loginName:form.querySelector('#recover-login').value.trim(),
          code:form.querySelector('#recover-code').value.trim(), newPassword:next.value
        });
        if (!view.current()) return;
        if (!result?.changed || !result.reauthenticate) throw new Error('未确认口令是否更新，请使用新口令尝试登录。');
        form.reset();
        go('#/login', {securityNotice:'口令已重设，原恢复码和全部会话已失效。请重新登录并生成新的恢复码。'});
      } catch (error) {
        if (view.current()) {
          submit.disabled = false;
          message(status, error.message, true);
          if (error.error==='RECOVERY_INVALID') {
            const code=form.querySelector('#recover-code');
            form.previousElementSibling.open=true;
            code.value='';
            code.focus();
          }
          status.scrollIntoView({block:'nearest'});
        }
      }
    };
  }

  function security() {
    app.innerHTML = shell({activeKey:'security', topTitle:'账号与安全', body:securityBody(false)});
    bindShell();
    return bindSecurity(app.firstElementChild);
  }

  // Classroom students stay on the current grade list. The dialog owns its
  // requests, so a late response cannot write into a reopened account panel.
  function readerAccount() {
    const owner = app.querySelector('.core-reader');
    if (!owner || !Store.me?.coreTeaching || Store.me.role !== 'STUDENT' ||
        document.querySelector('dialog[open]')) return;
    const dialog = document.createElement('dialog');
    dialog.className = 'reader-account';
    dialog.setAttribute('aria-labelledby','account-heading');
    dialog.innerHTML = `<header class="account-heading">
        <div><h2 id="account-heading">账号与安全</h2><span>${esc(Store.me.name)} · 学生</span></div>
        <button type="button" data-close-account autofocus aria-label="关闭账号与安全">${glyph('x')}</button>
      </header>
      <div class="account-choices" role="group" aria-label="选择账号设置">
        <button type="button" aria-pressed="true" aria-controls="account-sessions">登录会话</button>
        <button type="button" aria-pressed="false" aria-controls="account-password">修改口令</button>
        <button type="button" aria-pressed="false" aria-controls="account-recovery">恢复码</button>
      </div>
      <div class="account-body">${securityBody(true)}</div>`;
    const close = dialog.querySelector('[data-close-account]');
    const choices = [...dialog.querySelectorAll('.account-choices button')];
    const body = dialog.querySelector('.account-body');
    function select(choice) {
      for (const button of choices) {
        const selected = button === choice;
        button.setAttribute('aria-pressed', String(selected));
        body.querySelector('#' + button.getAttribute('aria-controls')).hidden = !selected;
      }
      body.scrollTop = 0;
    }
    for (const button of choices) button.onclick = () => select(button);
    select(choices[0]);
    function discard() {
      if (dialog.open) dialog.close();
      dialog.querySelectorAll('form').forEach(form => form.reset());
      dialog.querySelector('#recovery-output').replaceChildren();
      dialog.remove();
      window.removeEventListener('pagehide', discard);
      document.removeEventListener('folio:route-start', discard);
    }
    window.addEventListener('pagehide', discard);
    document.addEventListener('folio:route-start', discard);
    close.onclick = () => dialog.close();
    dialog.oncancel = event => { if (dialog.hasAttribute('data-writing')) event.preventDefault(); };
    dialog.onclose = () => {
      if (!dialog.isConnected) return;
      discard();
      if (owner.isConnected && !document.querySelector('dialog[open]')) {
        owner.querySelector('#personal-tools, .scholar-tools > .userbar')?.focus({preventScroll:true});
      }
    };
    owner.append(dialog);
    dialog.showModal();
    return bindSecurity(dialog);
  }

  function securityBody(embedded) {
    return `<div class="${embedded ? '' : 'enterprise-page '}security-page">
        ${embedded ? '' : `${pageIntro('账号管理', '账号与安全', '管理登录中的会话，为你的教学与学业记录设置新的口令。')}
        <div class="enterprise-account"><span class="enterprise-account-icon">${glyph('lock-keyhole')}</span><div><strong>${esc(Store.me.name)}</strong><span>${Store.me.role === 'ADMIN' ? '教务账号' : Store.me.role === 'TEACHER' ? '教师账号' : '学生账号'} · 仅显示本人的会话</span></div><span class="enterprise-account-mark">个人安全中心</span></div>`}
        <div class="security-columns">
          <section id="account-sessions" class="enterprise-panel sessions-panel" aria-labelledby="sessions-title">
            <header class="enterprise-panel-head"><div><span class="enterprise-kicker">登录管理</span><h2 id="sessions-title">登录会话</h2></div><button type="button" class="btn ghost" id="refresh-sessions">${glyph('refresh-cw')}刷新</button></header>
            <p class="enterprise-panel-copy" id="session-policy">正在读取会话时限…</p>
            <div id="session-message" role="status" aria-live="polite" aria-atomic="true"></div>
            <div id="session-list" aria-busy="true" data-state="loading">${loading('正在读取登录会话…')}</div>
            <footer class="sessions-footer"><p id="session-count"></p><button type="button" class="btn ghost" id="revoke-others" disabled>撤销其他会话</button></footer>
          </section>
          <section id="account-password" class="enterprise-panel password-panel" aria-labelledby="password-title">
            <header class="enterprise-panel-head"><div><span class="enterprise-kicker">凭据更新</span><h2 id="password-title">修改口令</h2></div>${glyph('key-round')}</header>
            <form id="security-password-form" novalidate>
              <p class="enterprise-panel-copy" id="security-password-policy">使用 15–128 个字符。支持空格与 Unicode，无需特定字符组合。</p>
              <div class="field"><label for="security-current-password">当前口令</label><input class="input" id="security-current-password" type="password" autocomplete="current-password" required></div>
              <div class="field"><label for="security-new-password">新口令</label><input class="input" id="security-new-password" type="password" autocomplete="new-password" aria-describedby="security-password-policy security-password-count" required><span class="enterprise-hint" id="security-password-count">0 / 128 个字符</span></div>
              <div class="field"><label for="security-confirm-password">确认新口令</label><input class="input" id="security-confirm-password" type="password" autocomplete="new-password" required></div>
              <p id="security-password-error" class="enterprise-message is-error" role="alert"></p>
              <div class="password-consequence">${glyph('log-out')}<p>更新成功后，所有登录会话和恢复码都会失效。请使用新口令重新登录。</p></div>
              <button type="submit" class="btn" id="security-password-submit">更新口令 </button>
            </form>
          </section>
        </div>
        <section id="account-recovery" class="enterprise-panel password-panel recovery-panel" aria-labelledby="recovery-title">
          <header class="enterprise-panel-head"><div><span class="enterprise-kicker">忘记口令时使用</span><h2 id="recovery-title">一次性恢复码</h2></div>${glyph('key-round')}</header>
          <form id="recovery-code-form">
            <p class="enterprise-panel-copy">恢复码可在 180 天内使用一次。生成后旧码立即失效。请保存在密码管理器或安全的离线位置，勿向他人透露。</p>
            <div class="field"><label for="recovery-password">输入当前口令以生成恢复码</label><input class="input" id="recovery-password" type="password" autocomplete="current-password" required></div>
            <button type="submit" class="btn ghost">生成新恢复码</button>
            <p id="recovery-status" class="enterprise-message" role="status"></p>
            <div id="recovery-output"></div>
          </form>
        </section>
      </div>`;
  }

  function bindSecurity(root) {
    const view = scope(root);
    const dismiss = root.querySelector('[data-close-account]');
    const list = root.querySelector('#session-list'), status = root.querySelector('#session-message');
    const refresh = root.querySelector('#refresh-sessions'), revokeOthers = root.querySelector('#revoke-others');
    const form = root.querySelector('#security-password-form'), submit = form.querySelector('[type="submit"]');
    const fields = {current:form.querySelector('#security-current-password'), new:form.querySelector('#security-new-password'), confirm:form.querySelector('#security-confirm-password')};
    const passwordStatus = form.querySelector('#security-password-error');
    let sessions = [], sessionTicket = 0, reading = true, mutating = false;
    let sessionPage = 0;
    const pageSize = 3;
    const count = root.querySelector('#session-count');
    const recovery = root.querySelector('#recovery-code-form'), issue = recovery.querySelector('button');
    const recoveryStatus = recovery.querySelector('#recovery-status'), output = recovery.querySelector('#recovery-output');
    recovery.onsubmit = async event => {
      event.preventDefault();
      if (mutating || !view.current()) return;
      const input = recovery.querySelector('#recovery-password');
      mutating = true; busy(); output.replaceChildren(); message(recoveryStatus, '正在验证口令…');
      try {
        const data = await request(view, 'POST', '/api/auth/recovery-code', {currentPassword:input.value});
        if (!view.current()) return;
        if (!/^[A-F0-9]{4}(-[A-F0-9]{4}){7}$/.test(data?.code)) throw new Error('没有收到完整恢复码，请重新生成。');
        message(recoveryStatus, '仅显示这一次，请立即保存。有效期至 ' + dateLabel(data.expiresAt));
        output.innerHTML = '<code tabindex="0"></code><button type="button" class="btn ghost">已保存，隐藏恢复码</button>';
        const code = output.querySelector('code');
        code.textContent = data.code; code.focus();
        output.querySelector('button').onclick = () => {
          output.replaceChildren(); message(recoveryStatus, '恢复码已隐藏。'); issue.focus();
        };
      } catch (error) {
        if (view.current()) message(recoveryStatus, error.message, true);
      } finally {
        input.value = '';
        if (view.current()) { mutating = false; busy(); }
      }
    };

    function validSessions(items) {
      if (!Array.isArray(items)) return false;
      const ids = new Set();
      let current = 0;
      for (const item of items) {
        const id = item?.sessionId;
        if (typeof id !== 'string' || !id.trim() || id !== id.trim() || ids.has(id) ||
            typeof item.current !== 'boolean') return false;
        ids.add(id);
        if (item.current) current++;
      }
      return !items.length || current === 1;
    }

    function sessionRecord(item, index) {
      const current = item.current === true;
      const title = current ? '当前会话' : '其他会话 ' + (index + 1 - Number(sessions[0].current === true));
      return `<li class="session-record ${current ? 'is-current' : ''}">
        <details>
          <summary>
            <span class="session-device">${glyph(current ? 'user-round' : 'clock-3')}</span>
            <span class="session-label"><strong>${title}</strong><span>最近活动 ${time(item.lastSeenAt)}</span></span>
            ${glyph('chevron-right')}
          </summary>
          <dl class="session-times">
            <div><dt>登录时间</dt><dd>${time(item.createdAt)}</dd></div>
            <div><dt>最近活动</dt><dd>${time(item.lastSeenAt)}</dd></div>
            <div><dt>空闲到期</dt><dd>${time(item.expiresAt)}</dd></div>
            <div><dt>绝对到期</dt><dd>${time(item.absoluteExpiresAt)}</dd></div>
          </dl>
        </details>
        <button type="button" class="btn text danger" data-revoke-session="${index}" data-current="${current}" aria-label="${current ? '结束当前会话' : '撤销' + title}">${current ? '结束当前' : '撤销'}</button>
      </li>`;
    }

    function renderSessions() {
      const pinned = Number(sessions[0]?.current === true);
      const total = sessions.length - pinned;
      const pages = Math.ceil(total / pageSize);
      sessionPage = Math.max(0, Math.min(sessionPage, pages - 1));
      const start = pinned + sessionPage * pageSize;
      count.textContent = total ? `其他会话 ${total} 个` : (pinned ? '仅当前会话' : '');
      if (!sessions.length) {
        list.innerHTML = '<div class="enterprise-state"><h3>没有可显示的会话</h3><p>刷新列表，确认当前登录的状态。</p></div>';
        return;
      }
      const visible = sessions.slice(start, start + pageSize);
      list.innerHTML = `<ul class="session-records">
        ${pinned ? sessionRecord(sessions[0],0) : ''}
        ${visible.map((item,i) => sessionRecord(item,start+i)).join('')}
        </ul>${pages > 1 ? `<nav class="session-pages" aria-label="其他会话分页">
          <button type="button" class="btn ghost" data-session-page="-1" ${sessionPage === 0 ? 'disabled' : ''}>上一页</button>
          <span role="status">第 ${sessionPage+1} / ${pages} 页</span>
          <button type="button" class="btn ghost" data-session-page="1" ${sessionPage+1 >= pages ? 'disabled' : ''}>下一页</button>
        </nav>` : ''}`;
    }

    function busy() {
      if (dismiss) {
        root.toggleAttribute('data-writing', mutating);
        dismiss.disabled = mutating;
        root.querySelectorAll('.account-choices button').forEach(button => { button.disabled = mutating; });
      }
      list.inert = reading || mutating;
      refresh.disabled = reading || mutating;
      revokeOthers.disabled = reading || mutating || !sessions.some(item => !item.current);
      list.querySelectorAll('[data-revoke-session]').forEach(button => { button.disabled = reading || mutating; });
      submit.disabled = mutating;
      issue.disabled = mutating;
    }
    const policyText = root.querySelector('#session-policy');
    function focusSessions(target) {
      if (list.closest('[hidden]') || reading || mutating) return;
      // Disabling refresh or replacing retry leaves focus on the document.
      // Keep a new selection made while the network request was pending.
      const active = document.activeElement;
      if (active && active !== document.body && active !== root && active !== refresh) return;
      (target || list.querySelector('#retry-sessions') || refresh).focus();
    }
    async function loadSessions(focus = false) {
      const ticket = ++sessionTicket;
      reading = true; busy(); list.dataset.state = 'loading'; list.setAttribute('aria-busy','true');
      count.textContent = '';
      policyText.textContent = '正在读取会话时限…';
      list.innerHTML = loading('正在读取登录会话…');
      try {
        const data = await request(view, 'GET', '/api/auth/sessions');
        if (!view.current() || ticket !== sessionTicket) return;
        if (!validSessions(data?.items)) throw new Error('会话列表格式不正确，请重试。');
        // Preserve server order among other sessions, even if this login is older.
        sessions = [...data.items].sort((a,b) => Number(b.current === true) - Number(a.current === true));
        const minutes = value => Number.isFinite(Number(value)) && Number(value) > 0 ? `${Number(value)} 分钟` : '以服务端设置为准';
        policyText.textContent = `空闲时限 ${minutes(data.idleTimeoutMinutes)} · 最长登录 ${minutes(data.absoluteTimeoutMinutes)}。时限由服务端校验。`;
        renderSessions();
        list.dataset.state = 'ready';
      } catch (error) {
        if (!view.current() || ticket !== sessionTicket) return;
        policyText.textContent = '本次未能获取登录时限。';
        sessions = []; list.dataset.state = 'error'; list.innerHTML = failure(error, 'retry-sessions');
        list.querySelector('#retry-sessions').onclick = () => loadSessions(true);
      } finally {
        if (view.current() && ticket === sessionTicket) {
          reading = false; list.setAttribute('aria-busy','false'); busy();
          if (focus) focusSessions();
        }
      }
    }
    async function revoke(session) {
      if (reading || mutating || !view.current()) return;
      const prompt = session ? (session.current ? '结束当前会话？你需要重新登录。' : '撤销此会话？该处登录将立即失效。') : '撤销其他所有会话？你当前的登录会保留。';
      if (!await confirmAction(prompt) || !view.current()) return;
      let reloaded = false;
      mutating = true; busy(); message(status, '正在更新会话…');
      try {
        const result = session
          ? await request(view, 'DELETE', '/api/auth/sessions/' + encodeURIComponent(session.sessionId))
          : await request(view, 'POST', '/api/auth/sessions/revoke-others');
        if (!view.current()) return;
        if (session && result?.revoked !== true) throw new Error('服务未确认会话撤销，请刷新后重试。');
        if (session && (session.current || result.current === true)) { endSession(view, '当前会话已结束，请重新登录。'); return; }
        if (!session && (!Number.isInteger(result?.revokedCount) || result.revokedCount < 0)) throw new Error('服务未确认撤销结果，请刷新后重试。');
        message(status, session ? '该会话已撤销。' : `已撤销 ${result.revokedCount} 个其他会话。`);
        await loadSessions();
        reloaded = true;
      } catch (error) {
        if (view.current()) writeFailure(status, error, '会话更新失败，请先刷新核对。');
      } finally {
        if (view.current()) {
          mutating = false; busy();
          focusSessions(reloaded ? null : status);
        }
      }
    }
    list.onclick = event => {
      if (reading || mutating) return;
      const page = event.target.closest('[data-session-page]');
      if (page) {
        sessionPage += Number(page.dataset.sessionPage);
        renderSessions();
        const next = list.querySelector(`[data-session-page="${page.dataset.sessionPage}"]:enabled`);
        (next || list.querySelector('[data-session-page]:enabled'))?.focus({preventScroll:true});
        return;
      }
      const button = event.target.closest('[data-revoke-session]');
      if (button) revoke(sessions[Number(button.dataset.revokeSession)]);
    };
    refresh.onclick = () => { message(status, ''); loadSessions(true); };
    revokeOthers.onclick = () => revoke(null);
    fields.new.oninput = () => { form.querySelector('#security-password-count').textContent = `${passwordLength(fields.new.value)} / 128 个字符`; };
    form.addEventListener('input', event => {
      event.target.removeAttribute('aria-invalid'); event.target.removeAttribute('aria-errormessage');
      event.target.classList.remove('invalid'); passwordStatus.textContent = '';
    });
    function showPasswordError(error, name = error.field) {
      writeFailure(passwordStatus, error, '口令更新失败，请先核对登录状态。');
      if (!name) {
        // An uncertain response does not identify any invalid input.
        if ([document.body, root, submit].includes(document.activeElement)) passwordStatus.focus();
        return;
      }
      const field = fields[name];
      field.classList.add('invalid'); field.setAttribute('aria-invalid','true'); field.setAttribute('aria-errormessage','security-password-error'); field.focus();
    }
    form.onsubmit = async event => {
      event.preventDefault();
      if (mutating || !view.current()) return;
      passwordStatus.textContent = '';
      Object.values(fields).forEach(field => { field.classList.remove('invalid'); field.removeAttribute('aria-invalid'); field.removeAttribute('aria-errormessage'); });
      const invalid = passwordError(fields.current.value, fields.new.value, fields.confirm.value);
      if (invalid) { showPasswordError(invalid); return; }
      mutating = true; busy(); form.setAttribute('aria-busy','true'); submit.textContent = '正在更新…';
      try {
        const result = await request(view, 'PUT', '/api/auth/password', {currentPassword:fields.current.value, newPassword:fields.new.value});
        if (!view.current()) return;
        if (result?.changed !== true || result?.reauthenticate !== true) throw new Error('服务未确认更新结果，请先核对登录状态，勿重复提交。');
        form.reset(); endSession(view, '口令已更新，所有会话已结束。请使用新口令重新登录。');
      } catch (error) {
        if (!view.current()) return;
        const field = error.status === 400 ? error.body?.fieldErrors?.[0]?.field : null;
        const current = field === 'currentPassword' ||
          (error.status === 403 && error.error === 'CURRENT_PASSWORD_INVALID');
        showPasswordError(error, current ? 'current' : field === 'newPassword' ? 'new' : null);
      } finally {
        if (view.current()) { mutating = false; form.removeAttribute('aria-busy'); submit.innerHTML = `更新口令 `; busy(); }
      }
    };
    if (!dismiss) {
      const title = root.querySelector('.page-intro h1');
      title.setAttribute('tabindex','-1');
      title.focus({preventScroll:true});
    }
    return loadSessions();
  }

  const score = value => value === null || value === undefined ? '<span class="audit-unset">未录入</span>' : `<strong class="audit-score">${esc(value)}</strong>`;
  const note = value => value === null || value === undefined ? '<span class="audit-unset">未录入</span>' : (value === '' ? '<span class="audit-unset">空评语</span>' : `<p class="audit-note">${esc(value)}</p>`);
  const version = value => value === null || value === undefined ? '未提供' : 'v' + value;
  function change(item) {
    if (item.action === 'SCORE_CHANGED') return `<div class="audit-score-change"><span><small>原成绩</small>${score(item.beforeScore)}</span>${glyph('arrow-right')}<span><small>新成绩</small>${score(item.afterScore)}</span></div>`;
    if (item.action === 'FEEDBACK_CHANGED') return `<div class="audit-note-change"><div><small>原评语</small>${note(item.beforeNote)}</div><div><small>新评语</small>${note(item.afterNote)}</div></div>`;
    if (item.action === 'SHEET_PUBLISHED') return '<p class="audit-published">成绩已公布，班级分数锁定。</p>';
    return '<p>变更详情未提供。</p>';
  }
  function eventRecord(item) {
    return `<li class="audit-event"><article aria-label="${esc(actions[item.action] || '教学记录')}">
      <header class="audit-event-head"><span class="audit-action ${item.action === 'SHEET_PUBLISHED' ? 'is-published' : ''}">${glyph(item.action === 'SHEET_PUBLISHED' ? 'lock-keyhole' : item.action === 'FEEDBACK_CHANGED' ? 'file-text' : 'notebook-pen')}${esc(actions[item.action] || '教学记录')}</span>${time(item.recordedAt)}</header>
      <div class="audit-event-body"><div class="audit-subject"><h3>${esc(item.courseName || '课程名称未提供')}</h3><p><span class="mono">${esc(item.courseCode || '课程代码未提供')}</span>${item.className ? ` · ${esc(item.className)}` : ''}</p>${item.studentId || item.sno || item.studentName ? `<p class="audit-student"><strong>${esc(item.studentName || '姓名未提供')}</strong>${item.sno ? `<span class="mono">${esc(item.sno)}</span>` : ''}</p>` : ''}</div><div class="audit-change">${change(item)}</div></div>
      <footer class="audit-event-foot"><span>操作人 <strong>${esc(item.actorName || '未提供')}</strong></span><span>版本 ${esc(version(item.fromVersion))} → ${esc(version(item.toVersion))}</span><details><summary>追溯信息</summary><dl><div><dt>事件 ID</dt><dd>${esc(item.eventId || '未提供')}</dd></div><div><dt>请求 ID</dt><dd>${esc(item.requestId || '未提供')}</dd></div>${[['课程 ID',item.courseId],['分组 ID',item.groupId],['成绩单 ID',item.scoresheetId],['学生 ID',item.studentId],['操作人 ID',item.actorId]].filter(([,value]) => value !== null && value !== undefined).map(([label,value]) => `<div><dt>${label}</dt><dd>${esc(value)}</dd></div>`).join('')}</dl></details></footer>
    </article></li>`;
  }

  // Keep search text in this login's memory, not in the URL or browser storage.
  const auditFilters = new WeakMap();
  function audit() {
    const params = new URLSearchParams(routeHash().split('?')[1] || '');
    if (!auditFilters.has(Store.me)) auditFilters.set(Store.me,new Map());
    const entries = auditFilters.get(Store.me);
    const entry = window.navigation?.currentEntry?.key ?? history.state?.auditEntry ?? entries.size;
    if (!window.navigation?.currentEntry) history.replaceState({...history.state,auditEntry:entry}, '');
    const state = entries.get(entry) || {courseId:params.get('courseId') || '', action:actions[params.get('action')] ? params.get('action') : '', q:params.get('q') || '', page:Math.max(1, Number.parseInt(params.get('page'),10) || 1)};
    entries.set(entry,state);
    app.innerHTML = shell({activeKey:'audit', topTitle:'教学历史',
      body:`<div class="enterprise-page audit-page">
        ${pageIntro('教学追溯', '教学历史', '查看本人课程中的成绩修改、公布与评语记录。每条记录保留当时的变更与操作人。')}
        <section class="enterprise-panel audit-filters" aria-labelledby="audit-filter-title">
          <header class="enterprise-panel-head"><div><span class="enterprise-kicker">记录查询</span><h2 id="audit-filter-title">筛选教学记录</h2></div><span class="audit-readonly">${glyph('lock-keyhole')}只读记录</span></header>
          <form id="audit-filter-form" class="audit-filter-form">
            <div class="field"><label for="audit-course">课程</label><select class="input" id="audit-course" disabled><option value="">全部课程</option></select></div>
            <div class="field"><label for="audit-action">操作类型</label><select class="input" id="audit-action"><option value="">全部操作</option>${Object.entries(actions).map(([key,label]) => `<option value="${key}" ${state.action === key ? 'selected' : ''}>${label}</option>`).join('')}</select></div>
            <div class="field audit-search"><label for="audit-search">搜索教学历史</label><input class="input" id="audit-search" type="search" value="${esc(state.q)}" placeholder="课程、学生或操作人" autocomplete="off"></div>
            <div class="audit-filter-actions"><button class="btn" type="submit">应用筛选</button><button class="btn ghost" type="button" id="audit-reset">重置筛选</button></div>
          </form><div id="audit-course-message" role="status" aria-live="polite"></div>
        </section>
        <section class="audit-ledger" aria-labelledby="audit-results-title"><header class="audit-ledger-head"><h2 id="audit-results-title" tabindex="-1">变更记录</h2><span id="audit-count" role="status" aria-live="polite">正在读取…</span></header>
          <div id="audit-results" aria-busy="true" data-state="loading">${loading('正在读取教学记录…')}</div>
          <nav class="audit-pagination" aria-label="教学历史分页"><button class="btn ghost" type="button" id="audit-prev" disabled>上一页</button><span id="audit-page-label">第 1 页</span><button class="btn ghost" type="button" id="audit-next" disabled>下一页</button></nav>
        </section>
      </div>`});
    bindShell();
    const root = app.firstElementChild, view = scope(root);
    const form = root.querySelector('#audit-filter-form'), courses = form.querySelector('#audit-course');
    const result = root.querySelector('#audit-results'), count = root.querySelector('#audit-count');
    const previous = root.querySelector('#audit-prev'), next = root.querySelector('#audit-next');
    let ticket = 0, courseTicket = 0, total = 0, reading = false;
    function pagination() {
      previous.disabled = reading || state.page <= 1;
      next.disabled = reading || state.page * 20 >= total;
      root.querySelector('#audit-page-label').textContent = `第 ${state.page} / ${Math.max(1,Math.ceil(total / 20))} 页`;
    }
    async function loadCourses() {
      const currentTicket = ++courseTicket, host = root.querySelector('#audit-course-message');
      courses.disabled = true; host.replaceChildren();
      try {
        const data = await request(view, 'GET', '/api/teacher/courses');
        if (!view.current() || currentTicket !== courseTicket) return;
        if (!Array.isArray(data?.items)) throw new Error('课程列表格式不正确。');
        courses.innerHTML = '<option value="">全部课程</option>' + data.items.map(course => `<option value="${esc(course.courseId)}">${esc(course.code)} · ${esc(course.name)}</option>`).join('');
        // Preserve a route's course restriction even if it is not in the current
        // list, rather than silently widening the query to every course.
        if (state.courseId && !data.items.some(course => course.courseId === state.courseId)) {
          courses.add(new Option('当前筛选课程（不在课程列表中）',state.courseId));
        }
        courses.value = state.courseId; courses.disabled = false;
      } catch (error) {
        if (!view.current() || currentTicket !== courseTicket) return;
        host.innerHTML = '<p class="enterprise-inline-error">课程选项暂时无法读取。现有筛选仍然有效。 <button type="button" class="btn text" id="retry-audit-courses">重试课程列表</button></p>';
        host.querySelector('button').onclick = loadCourses;
      }
    }
    async function load(focus = false) {
      const currentTicket = ++ticket;
      reading = true; pagination();
      result.dataset.state = 'loading'; result.setAttribute('aria-busy','true');
      result.innerHTML = loading('正在读取教学记录…'); count.textContent = '正在读取…';
      const query = new URLSearchParams({courseId:state.courseId, action:state.action, q:state.q, page:String(state.page), pageSize:'20'});
      try {
        const data = await request(view, 'GET', '/api/teacher/audit?' + query);
        if (!view.current() || currentTicket !== ticket) return;
        if (!Array.isArray(data?.items) || !Number.isInteger(data.total) || data.total < 0 || !Number.isInteger(data.page) || data.page < 1 || data.pageSize !== 20) throw new Error('教学记录格式不正确，请重试。');
        total = data.total; state.page = data.page; count.textContent = `共 ${total} 条记录`;
        result.innerHTML = data.items.length ? `<ol class="audit-events" aria-label="教学变更记录">${data.items.map(eventRecord).join('')}</ol>` : `<div class="enterprise-state audit-empty">${glyph('clipboard-list')}<h3>${state.courseId || state.action || state.q ? '没有符合筛选的记录' : '还没有教学变更记录'}</h3><p>${state.courseId || state.action || state.q ? '调整课程、操作类型或搜索内容后重新查询。' : '成绩修改、成绩公布或评语修改后，真实记录会出现在这里。'}</p>${state.courseId || state.action || state.q ? '<button class="btn ghost" type="button" id="audit-empty-reset">清除筛选</button>' : ''}</div>`;
        result.dataset.state = 'ready';
        const emptyReset = result.querySelector('#audit-empty-reset'); if (emptyReset) emptyReset.onclick = reset;
      } catch (error) {
        if (!view.current() || currentTicket !== ticket) return;
        total = 0; count.textContent = '记录读取失败'; result.dataset.state = 'error'; result.innerHTML = failure(error, 'retry-audit');
        result.querySelector('button').onclick = () => load(true);
      } finally {
        if (view.current() && currentTicket === ticket) {
          reading = false; result.setAttribute('aria-busy','false'); pagination();
          if (focus) root.querySelector('#audit-results-title').focus({preventScroll:true});
        }
      }
    }
    function reset() {
      state.courseId = ''; state.action = ''; state.q = ''; state.page = 1;
      form.reset(); courses.value = ''; form.querySelector('#audit-action').value = ''; form.querySelector('#audit-search').value = '';
      load(true);
    }
    form.onsubmit = event => {
      event.preventDefault();
      state.courseId = courses.disabled ? state.courseId : courses.value;
      state.action = form.querySelector('#audit-action').value;
      state.q = form.querySelector('#audit-search').value.trim(); state.page = 1; load(true);
    };
    root.querySelector('#audit-reset').onclick = reset;
    previous.onclick = () => { if (!reading && state.page > 1) { state.page -= 1; load(true); } };
    next.onclick = () => { if (!reading && state.page * 20 < total) { state.page += 1; load(true); } };
    root.querySelector('.page-intro h1').setAttribute('tabindex','-1'); root.querySelector('.page-intro h1').focus({preventScroll:true});
    loadCourses(); return load();
  }
  return {startRoute, scope, request, hasPending:() => pending.size > 0, authOptions, passwordLength, security, readerAccount, recover, audit};
})();
