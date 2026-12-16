/* The in-person check is confirmed here. Never collect or store identity document data. */
const StaffRecovery = (() => {
  function button(id, name) {
    return ` <button type="button" class="btn" data-assist="${esc(id)}"
      aria-label="为${esc(name)}找回账号" aria-haspopup="dialog">找回账号</button>`;
  }

  function open(ctx, data, targetId) {
    if (ctx.role !== 'ADMIN' || !ctx.active()) return;
    const student = ctx.tab === 'directory';
    const target = student ? data.students.find(s => s.student_id === targetId)
                           : data.staff.find(t => t.teacher_id === targetId && !t.disabled_at);
    if (!target) return ctx.toast('名册已更新，请重新选择。', true);
    const dialog = document.createElement('dialog');
    dialog.className = 'edu-receipt';
    dialog.setAttribute('aria-labelledby', 'assist-title');
    dialog.innerHTML = `<h2 id="assist-title">协助找回账号</h2>
      <p>${student?'学生':'教师'}　<b>${esc(target.name)}</b> · ${esc(student ? target.class_name || '未分班' : target.department || '未填写院系')}</p>
      <form>
        <div class="field"><label for="assist-identifier">${student?'核对学生学号':'核对教师登录名'}</label>
          <input class="input" id="assist-identifier" autocomplete="off" maxlength="64" required autofocus></div>
        <div class="field"><label for="assist-password">经办教务员的当前口令</label>
          <input class="input" id="assist-password" type="password" autocomplete="current-password" required></div>
        <p><label><input type="checkbox" id="assist-verified" required> 我已当面核验本人证件与名册一致</label></p>
        <p class="edu-hint">签发后旧恢复码立即失效。临时码仅显示一次，15 分钟内有效。重设口令后原有登录全部失效。</p>
        <p class="edu-error" role="alert"></p>
        <p><button type="button" class="btn">取消</button> <button type="submit" class="btn primary">签发临时恢复码</button></p>
      </form>`;
    ctx.root.append(dialog);
    const form = dialog.querySelector('form');
    const password = form.querySelector('#assist-password');
    const submit = form.querySelector('[type=submit]');
    const cancel = form.querySelector('[type=button]');
    const error = form.querySelector('[role=alert]');
    let timer;
    function clear() {
      clearTimeout(timer);
      form.reset();
      dialog.replaceChildren();
      dialog.remove();
      document.removeEventListener('folio:route-start', clear);
      window.removeEventListener('pagehide', clear);
    }
    document.addEventListener('folio:route-start', clear);
    window.addEventListener('pagehide', clear);
    dialog.onclose = clear;
    cancel.onclick = () => dialog.close();
    dialog.oncancel = event => { if (submit.disabled && form.isConnected) event.preventDefault(); };
    form.onsubmit = async event => {
      event.preventDefault();
      if (submit.disabled || !ctx.active()) return;
      submit.disabled = cancel.disabled = true;
      error.textContent = '';
      try {
        const receipt = await ctx.api('POST', '/api/auth/assisted-recovery', {
          targetRole:student ? 'STUDENT' : 'TEACHER', targetId,
          identifier:form.querySelector('#assist-identifier').value.trim(),
          identityVerified:form.querySelector('#assist-verified').checked,
          currentPassword:password.value
        });
        if (!ctx.active() || !dialog.isConnected) return;
        const expires = new Date(receipt.expiresAt);
        dialog.innerHTML = `<h2 id="assist-title">临时恢复码已签发</h2>
          <p>登录名　<b>${esc(receipt.loginName)}</b></p>
          <p>请仅当面交给本人。请其在 ${esc(expires.toLocaleString('zh-CN'))} 前，从登录页选择「忘记口令？使用恢复码」重设口令。</p>
          <code>${esc(receipt.code)}</code>
          <button type="button" class="btn primary">已交付，隐藏恢复码</button>`;
        const done = dialog.querySelector('button');
        done.onclick = () => dialog.close();
        done.focus();
        timer = setTimeout(() => dialog.close(), Math.max(0, expires.getTime() - Date.now()));
      } catch (failure) {
        if (!ctx.active() || !dialog.isConnected) return;
        error.textContent = failure.message || '签发失败，请重新核对。';
        submit.disabled = cancel.disabled = false;
      } finally {
        password.value = '';
      }
    };
    dialog.showModal();
  }

  return {button, open};
})();
