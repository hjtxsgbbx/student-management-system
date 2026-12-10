/* Shared presentation primitives; the SVG sprite ships in the same jar. */
function glyph(name) {
  return `<svg class="glyph" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><use href="art/lucide.svg#${name}"></use></svg>`;
}

const ICON = Object.fromEntries(Object.entries({dashboard:'layout-dashboard', courses:'book-open', directory:'users-round', grades:'notebook-pen', users:'users-round', clock:'clock-3', alert:'triangle-alert', search:'search', book:'book-open', check:'check', lock:'lock-keyhole', plus:'plus', logout:'log-out'}).map(([key, name]) => [key, glyph(name)]));

function brand() {
  return '<div class="brand"><img src="art/folio.svg" width="38" height="38" alt=""><span>学序 <b lang="en">Folio</b></span></div>';
}

function authLayout(form, register = false) {
  document.title = `${register ? '学生注册' : '登录'} · 学序 Folio`;
  return `<main class="login-wrap"><div class="login-card">
    <section class="login-left" aria-label="学序成绩册">${brand()}
      <div class="portal-heading"><span class="plate-code" lang="en">CAMPUS RECORDS &nbsp; / &nbsp; FOLIO</span><h1>学序成绩册</h1></div>
      <img class="campus-plate" src="art/reading-room.webp" width="1470" height="1185" alt="原创等距插画：拱廊、阅览室与树木围合的校园庭院">
      <div class="plate-caption"><span>图版 01 <i></i> 校园阅览室</span><span lang="en">FIG. 01</span></div>
    </section>
    <section class="login-right"><div class="auth-inner"><div class="eyebrow"><i></i>${register ? '学生账号' : '教学工作区'}</div>${form}</div></section>
  </div></main>`;
}

function pageIntro(index, title, detail = '') {
  return `<header class="page-intro"><div class="eyebrow"><i></i>${esc(index)}</div><h1>${esc(title)}</h1>${detail ? `<p>${esc(detail)}</p>` : ''}</header>`;
}

function workspaceTabs(active) {
  return `<div class="workspace-tabs" role="group" aria-label="课程工作台视图">${[['overview','book-open','课程总览'],['scores','notebook-pen','成绩录入'],['members','users-round','成员管理']].map(([key,icon,label]) => `<button type="button" data-tab="${key}" aria-pressed="${key === active}">${glyph(icon)}${label}</button>`).join('')}</div>`;
}

function mountModal(mask) {
  const dialog = mask.querySelector('.modal');
  const closeSheet = document.querySelector('.side-open .close-side');
  if (closeSheet) closeSheet.click();
  const trigger = document.activeElement;
  mask.setAttribute('aria-label', dialog.querySelector('h3').textContent);
  app.append(mask);
  mask.addEventListener('cancel', event => {
    event.preventDefault();
    mask.querySelector('[id$="-cancel"]').click();
  });
  mask.addEventListener('close', () => {
    mask.remove();
    if (trigger?.isConnected) trigger.focus({preventScroll:true});
  }, {once:true});
  mask.showModal();
}
