/* Shared presentation primitives; the SVG sprite ships in the same jar. */
function glyph(name) {
  return `<svg class="glyph" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><use href="art/lucide.svg?v=shan6#${name}"></use></svg>`;
}

const ICON = Object.fromEntries(Object.entries({dashboard:'layout-dashboard', courses:'book-open', directory:'users-round', grades:'notebook-pen', users:'users-round', clock:'clock-3', alert:'triangle-alert', search:'search', book:'book-open', check:'check', lock:'lock-keyhole', plus:'plus', logout:'log-out'}).map(([key, name]) => [key, glyph(name)]));

function brand() {
  return '<div class="brand"><img src="art/folio.svg" width="38" height="38" alt=""><span>学序 <b lang="en">Folio</b></span></div>';
}

function authLayout(form, register = false) {
  document.title = `${register ? '学生注册' : '登录'} · 学序 Folio`;
  return `<main class="login-wrap"><div class="login-card">
    <section class="login-left" aria-label="学序成绩册">${brand()}
      <div class="portal-heading"><h1>学序成绩册</h1></div>
      <img class="campus-plate" src="art/shan-2-day.webp" width="1260" height="320" alt="秋山与湖畔楼阁">
    </section>
    <section class="login-right"><div class="shan-tools">${daylight()}${DisplayPreferences.control('auth-preferences')}</div><div class="auth-inner"><div class="eyebrow"><i></i>${register ? '学生账号' : '教学工作区'}</div>${form}</div></section>
  </div></main>`;
}

function pageIntro(index, title, detail = '') {
  const overview = index === '教学概览' || index === '山河学卷';
  const [path,query] = location.hash.split('?');
  const key = path.startsWith('#/teacher/courses/')
    ? new URLSearchParams(query).get('view') || 'scores'
    : path.split('/').pop();
  return `<header class="page-intro${overview ? '' : ' chapter'}">
    <div class="eyebrow"><i></i>${path.startsWith('#/campus/') ? `<a href="#/campus/home" aria-label="返回概览">${esc(index)}</a>` : esc(index)}</div>
    <h1>${esc(title)}</h1>${detail ? `<p>${esc(detail)}</p>` : ''}
    ${overview ? pageMark() : Chapters.scene(key)}</header>`;
}

const captions = {
  staff:'师资', terms:'学期', handoff:'交接', directory:'学籍', alerts:'核查', notices:'信笺',
  timetable:'课表', exams:'考试', attendance:'考勤', enroll:'选课', weights:'分项', reviews:'复核',
  attempts:'补考', transcript:'学业', roster:'名册', audit:'追溯', classes:'班级', security:'账号'
};
function pageBookmark() {
  const [path, query] = location.hash.split('?');
  const section = path.split('/').pop();
  const tab = new URLSearchParams(query).get('view');
  const name = path.includes('/courses/') ?
    (path.startsWith('#/student/') ? '成绩' : tab==='members' ? '名册' : tab==='overview' ? '总览' : '录分') :
    (Object.hasOwn(captions, section) ? captions[section] : '课程');
  return `<i class="silk-mark">${name}</i>`;
}

function pageMark() {
  return `<span class="folio-page-mark shan-mini" aria-hidden="true">${pageBookmark()}</span>`;
}

function daylight() {
  const night = document.documentElement.dataset.light === 'night';
  return `<button type="button" class="shan-switch" aria-label="切换到${night?'日景':'月夜'}" title="切换到${night?'日景':'月夜'}"><span aria-hidden="true">${night?'☀':'☾'}</span><b>${night?'日景':'月夜'}</b></button>`;
}

// Bound the number of SVG covers and interactive rows mounted at once.
// Search, totals and exports always use the full filtered result.
function pageSlice(host, items, state, size, title, render) {
  const pages = Math.ceil(items.length/size);
  const page = state.page = Math.max(1, Math.min(state.page || 1, pages));
  const old = host.nextElementSibling;
  if (old?.classList.contains('folio-pages')) old.remove();
  if (pages <= 1) return items;
  const nav = document.createElement('nav');
  nav.className = 'folio-pages';
  nav.setAttribute('aria-label', title+'分页');
  nav.innerHTML = `<button class="btn ghost" type="button" data-step="-1" ${page===1?'disabled':''}>上一页</button>
    <span role="status">第 ${page} / ${pages} 页</span>
    <button class="btn ghost" type="button" data-step="1" ${page===pages?'disabled':''}>下一页</button>`;
  nav.onclick = event => {
    const button = event.target.closest('[data-step]');
    if (!button || button.disabled) return;
    state.page = page + Number(button.dataset.step);
    render();
    const target = host.querySelector('a') || host;
    if (target === host) host.tabIndex = -1;
    target.focus({preventScroll:true});
    host.scrollIntoView({block:'start'});
  };
  host.after(nav);
  return items.slice((page-1)*size, page*size);
}

function workspaceTabs(active) {
  return `<div class="workspace-tabs" role="group" aria-label="课程工作台视图">${[['overview','book-open','课程总览'],['scores','notebook-pen','成绩录入'],['members','users-round','成员管理']].map(([key,icon,label]) => `<button type="button" data-tab="${key}" aria-pressed="${key === active}">${glyph(icon)}${label}</button>`).join('')}</div>`;
}

function mountModal(mask, host = app, returnTarget = null) {
  const dialog = mask.querySelector('.modal');
  const opener = document.activeElement;
  mask.setAttribute('aria-label', dialog.querySelector('h3').textContent);
  host.append(mask);
  mask.addEventListener('cancel', event => {
    event.preventDefault();
    mask.querySelector('[id$="-cancel"]').click();
  });
  mask.addEventListener('close', () => {
    mask.remove();
    const trigger = returnTarget ? returnTarget() : opener;
    if (trigger?.isConnected) {
      trigger.focus({preventScroll:true});
      // A phone may have rotated while the modal covered the list.
      if (document.activeElement===trigger && trigger.closest('.shell .body')) {
        trigger.scrollIntoView({block:'nearest',inline:'nearest'});
      }
    }
  }, {once:true});
  mask.showModal();
}

/** A pending decision belongs only to the current screen. Esc and navigation cancel. */
function confirmAction(message) {
  const existing = document.querySelector('.decision-dialog');
  if (existing) existing.close();
  const route = location.hash;
  const owner = document.querySelector('.shell');
  const dialog = document.createElement('dialog');
  dialog.className = 'modal-mask decision-dialog';
  dialog.setAttribute('aria-labelledby','decision-title');
  dialog.setAttribute('aria-describedby','decision-message');
  dialog.innerHTML = '<form class="modal" method="dialog"><h3 id="decision-title">确认操作</h3>' +
    '<p id="decision-message"></p><div class="actions"><button class="btn ghost" value="cancel" autofocus>取消</button>' +
    '<button class="btn" value="accept">确认</button></div></form>';
  dialog.querySelector('p').textContent = message;
  document.body.append(dialog);
  return new Promise(resolve => {
    const cancel = () => dialog.close();
    document.addEventListener('folio:route-start', cancel);
    function finish(accepted) {
      dialog.onclose = null;
      document.removeEventListener('folio:route-start', cancel);
      dialog.remove();
      resolve(accepted && owner?.isConnected && route === location.hash);
    }
    // The close event runs on a later frame. A quick forward traversal can
    // change the hash before then, undoing an explicit discard on the back path.
    dialog.onsubmit = event => {
      event.preventDefault();
      const accepted = event.submitter?.value === 'accept';
      dialog.close();
      finish(accepted);
    };
    dialog.onclose = () => finish(false);
    dialog.showModal();
  });
}
