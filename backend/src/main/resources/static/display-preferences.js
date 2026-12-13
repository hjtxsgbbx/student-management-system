/* Local display preferences. No account, student, or grade data is stored. */
const DisplayPreferences = (() => {
  const motionKey = 'folio.atmosphere.motion', densityKey = 'folio.display.density';
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)');
  let preference = 'auto', density = 'comfortable', panel = null;
  try { preference = localStorage.getItem(motionKey) === 'paused' ? 'paused' : 'auto'; density = localStorage.getItem(densityKey) === 'compact' ? 'compact' : 'comfortable'; } catch (_) { /* Preferences work in memory when storage is blocked. */ }
  function sync() {
    const quiet = preference === 'paused' || reduced.matches;
    document.documentElement.dataset.motion = quiet ? 'paused' : 'auto';
    document.documentElement.dataset.density = density;
    document.documentElement.dataset.pageHidden = String(document.hidden);
    if (window.FolioAtmosphere && window.FolioAtmosphere.getState().preference !== preference) window.FolioAtmosphere.setMotion(preference);
    if (panel?.open) {
      panel.querySelectorAll('[data-light-mode]').forEach(button => button.setAttribute('aria-pressed', String(button.dataset.lightMode === document.documentElement.dataset.light)));
      panel.querySelectorAll('[name="display-motion"]').forEach(input => { input.checked = input.value === preference; });
      panel.querySelectorAll('[name="display-density"]').forEach(input => { input.checked = input.value === density; });
      panel.querySelector('#display-system-note').textContent = reduced.matches ? '系统已开启减少动态效果，装饰动画保持静止。' : preference === 'paused' ? '已减少装饰动画，页面操作照常可用。' : '动画跟随系统偏好；后台与离屏时自动停止。';
    }
  }
  function control(extra = '') { return '<button type="button" class="display-preferences ' + extra + '" aria-label="显示偏好" title="显示偏好">' + glyph('sliders-horizontal') + '<span>显示偏好</span></button>'; }
  function open() {
    if (document.querySelector('dialog[open]')) return;
    const trigger = document.activeElement;
    const dialog = document.createElement('dialog');
    dialog.className = 'modal-mask display-dialog';
    dialog.setAttribute('aria-labelledby','display-title');
    dialog.innerHTML = '<div class="modal"><header class="display-heading"><div><span class="folio-kicker">个人显示设置</span><h3 id="display-title">让工作区更合你意</h3></div><button type="button" class="icon-button" aria-label="关闭显示偏好">' + glyph('x') + '</button></header><p class="sub">偏好仅保存在当前浏览器，不影响账号和教学记录。</p><fieldset><legend>山河画卷</legend><div class="light-options"><button type="button" data-light-mode="day">秋日</button><button type="button" data-light-mode="night">月夜</button></div></fieldset><fieldset><legend>动态效果</legend><label class="preference-choice"><input type="radio" name="display-motion" value="auto"><span><b>跟随系统</b><small>柔和的场景与交互反馈</small></span>' + glyph('sparkles') + '</label><label class="preference-choice"><input type="radio" name="display-motion" value="paused"><span><b>减少动态效果</b><small>静止画面，更专注于阅读与录入</small></span>' + glyph('book-open') + '</label><p id="display-system-note" class="preference-note" role="status"></p></fieldset><fieldset><legend>表格密度</legend><label class="preference-choice"><input type="radio" name="display-density" value="comfortable"><span><b>舒适</b><small>更宽松的行间距</small></span></label><label class="preference-choice"><input type="radio" name="display-density" value="compact"><span><b>紧凑</b><small>在同一屏查看更多记录</small></span></label></fieldset><div class="actions"><button type="button" class="btn" id="display-done">完成</button></div></div>';
    document.body.append(dialog); panel = dialog;
    const close = () => dialog.close();
    dialog.querySelector('.display-heading button').onclick = close;
    dialog.querySelector('#display-done').onclick = close;
    dialog.addEventListener('change', event => {
      if (event.target.name === 'display-motion') { preference = event.target.value === 'paused' ? 'paused' : 'auto'; try { localStorage.setItem(motionKey,preference); } catch (_) {} }
      if (event.target.name === 'display-density') { density = event.target.value === 'compact' ? 'compact' : 'comfortable'; try { localStorage.setItem(densityKey,density); } catch (_) {} }
      sync();
    });
    dialog.addEventListener('close', () => { dialog.remove(); if (panel === dialog) panel = null; if (trigger?.isConnected && !trigger.closest('[inert]')) trigger.focus({preventScroll:true}); },{once:true});
    dialog.showModal(); sync();
  }
  document.addEventListener('click', event => { if (event.target.closest('.display-preferences')) open(); });
  document.addEventListener('folio:route-start', () => panel?.close());
  document.addEventListener('folio:motion', event => { preference = event.detail; sync(); });
  document.addEventListener('shan:light', sync);
  document.addEventListener('visibilitychange', sync);
  if (reduced.addEventListener) reduced.addEventListener('change',sync); else reduced.addListener(sync);
  window.addEventListener('storage', event => {
    if (event.key === motionKey || event.key === null) preference = event.newValue === 'paused' && event.key !== null ? 'paused' : 'auto';
    if (event.key === densityKey || event.key === null) density = event.newValue === 'compact' && event.key !== null ? 'compact' : 'comfortable';
    if (event.key === motionKey || event.key === densityKey || event.key === null) sync();
  });
  sync();
  return Object.freeze({control,open,sync});
})();
