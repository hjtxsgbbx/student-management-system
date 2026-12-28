/* The two staff workspaces use the Daybook masthead. Campus permissions and
   labels come from CampusUI, including on deep links and account screens. */
const Staff = (() => {
  'use strict';
  const narrow = matchMedia('(max-width:790px)');
  const groups = [
    ['概览与消息', ['home','requests','notices','alerts']],
    ['人员与课程', ['staff','directory','terms','handoff']],
    ['教学安排', ['timetable','exams','enroll','attendance']],
    ['成绩管理', ['weights','reviews','attempts','transcript']]
  ];

  function serviceIndex(role, path) {
    const pages = new Map(CampusUI.commands(role).map(item => [item.to.split('/').pop(),item]));
    return groups.map(([name,keys]) => {
      const links = keys.filter(key => pages.has(key)).map(key => {
        const item = pages.get(key);
        return `<a class="edu-side-link" href="${esc(item.to)}"${path===item.to?' aria-current="page"':''}>${glyph(item.icon)}${esc(item.label)}</a>`;
      });
      return links.length ? `<section><h3>${name}</h3>${links.join('')}</section>` : '';
    }).join('');
  }

  const current = on => on ? ' aria-current="page"' : '';
  const text = (label,short) => `<span>${label}</span><small aria-hidden="true">${short}</small>`;
  function header(opts) {
    const me = Store.me;
    const admin = me.role === 'ADMIN';
    const path = location.hash.split('?')[0];
    const active = opts.activeKey;
    const title = me.coreTeaching ? '基础教学' : admin ? '山河教务' : '山河讲堂';
    const campus = admin || active==='campus';
    const pages = admin ? me.navigation : [{key:'dashboard',label:'我的看板',to:'/teacher/dashboard'},...me.navigation];
    const labels = {dashboard:['教学概览','概览'], courses:['我的课程','课程'], directory:['班级目录','班级'], campus:['教务概览','概览']};
    const nav = pages.map(n => {
      const name = Object.hasOwn(labels,n.key) ? labels[n.key] : [esc(n.label),esc(n.label)];
      return `<button type="button" class="nav-item" data-nav="#${esc(n.to)}" aria-label="${name[0]}"${current(n.key==='campus'?path==='#/campus/home':active===n.key)}>${text(...name)}</button>`;
    }).join('');
    const links = admin ? [
      ['#/campus/timetable','排课中心','排课'], ['#/campus/reviews','成绩审批','成绩审批']
    ] : [['#/campus/home','校园服务','服务'], ['#/teacher/audit','教学历史','历史']];
    const more = links.map(([url,label,short]) => {
      const service = !admin && url==='#/campus/home';
      return `<a href="${url}" class="${service?'campus-nav':'staff-link'}" aria-label="${label}"${current(service?campus:path===url)}>${text(label,short)}</a>`;
    }).join('');
    const secondary = admin && active==='campus' && !['#/campus/home',...links.map(([url])=>url)].includes(path);
    const menu = `<button type="button" class="service-toggle" aria-controls="staff-services" aria-expanded="false" aria-haspopup="dialog" aria-label="${admin?'全部教务':'全部服务'}"${current(secondary)}>${text(admin?'全部教务':'全部服务','全部')}${glyph('chevron-right')}</button>`;
    const local = Boolean(opts.sideHtml);
    const directory = active==='directory';
    const label = directory ? '切换班级' : path==='#/teacher/courses' ? '课程速查' : opts.sideTitle;
    const trigger = local ? `<button type="button" class="context-trigger" aria-haspopup="dialog" aria-controls="app-sidebar" aria-expanded="false" aria-label="${esc(label)}" title="${esc(label)}">${glyph('menu')}<span>${esc(label)}</span></button>` : '';
    const panel = (id,heading,html) => `<div id="${id}" class="staff-panel" aria-label="${esc(heading)}">
      <header><h2>${esc(heading)}</h2><button type="button" class="close-side" aria-label="关闭菜单">${glyph('x')}</button></header>${html}</div>`;
    const context = local ? panel('app-sidebar',opts.sideTitle,opts.sideHtml) : '';
    const actions = opts.topRight || '';
    const subtitle = [me.name,admin?'教务员':'教师',me.department].filter(Boolean).join(' · ');
    document.title = (opts.topTitle || title) + (me.coreTeaching ? ' · 基础教学' : ' · 扩展版') + ' · 学序 Folio';
    return `<div class="shell staff" data-role="${me.role}" data-view="${esc(active)}" data-page="${esc(path.slice(2).replaceAll('/','-'))}" data-route="${esc(location.hash)}">
      <a class="skip-link" href="#main-content">跳至主要内容</a>
      <header class="scholar-head">
        <div class="staff-brand">${brand()}<strong>${title}</strong></div>
        <nav class="rail" aria-label="${admin?'教务':'教师'}主导航">${nav}${more}${admin?menu:''}</nav>
        <div class="scholar-tools">
          ${!admin && campus ? menu : ''}
          ${active==='dashboard'?trigger:''}
          <a href="#/campus/notices" aria-label="站内通知" title="站内通知">${glyph('file-text')}</a>
          ${Interactions.controls()}
          <a class="userbar" href="#/account/security" aria-label="账号与安全" title="${esc(subtitle)} · 账号与安全"${current(active==='security')}>${esc(initialOf(me.name))}<span class="sr-only">${esc(subtitle)}</span></a>
          <button type="button" data-logout aria-label="退出登录" title="退出登录">${ICON.logout}</button>
        </div>
      </header>
      <main id="main-content" tabindex="-1" class="content">${Interactions.feedback()}
        <div class="body"><div class="body-inner">
          <div class="topbar staff-actions${actions || (local && active!=='dashboard')?'':' sr-only'}">
            ${active==='dashboard'?'':trigger}
            <span class="title sr-only">${esc(opts.topTitle)}</span>
            ${opts.topMeta?`<span class="meta">${esc(opts.topMeta)}</span>`:''}
            ${actions?`<div class="top-actions">${actions}</div>`:''}
          </div>
          ${directory?context:''}${opts.body || ''}
        </div></div>
        ${opts.footLeft || opts.footRight ? `<footer class="footbar"><div class="foot-info">${opts.footLeft || ''}</div><div class="foot-actions">${opts.footRight || ''}</div></footer>` : ''}
      </main>
      ${directory?'':context}
      ${campus?panel('staff-services',admin?'全部教务':'全部服务',''):''}
    </div>`;
  }

  // Only an open menu enters the top layer. The inline class strip and its
  // mobile picker share the same nodes, so search text and listeners survive.
  function placeContextTrigger(shell) {
    if (shell?.dataset.view !== 'directory' && shell?.dataset.page !== 'teacher-courses') return;
    const picker = shell.querySelector('.context-trigger');
    const target = shell.querySelector(narrow.matches && shell.querySelector('#personal-tools')
      ? '.scholar-tools' : '.staff-actions');
    if (!picker || !target || picker.parentElement === target) return;
    const focused = document.activeElement === picker;
    target.prepend(picker);
    if (focused) picker.focus({preventScroll:true});
  }
  narrow.addEventListener('change',event => {
    if (!event.matches) app.querySelector('[data-view="directory"] .staff-popup #app-sidebar .close-side')?.click();
    placeContextTrigger(app.querySelector('.staff'));
  });
  function bind(shell) {
    placeContextTrigger(shell);
    const strip = shell.querySelector('.class-strip');
    const selected = strip?.querySelector('.active:not([hidden])');
    if (selected && !narrow.matches) strip.scrollLeft = selected.offsetLeft - strip.offsetLeft - 12;
    for (const trigger of shell.querySelectorAll('.service-toggle,.context-trigger')) {
      const panel = document.getElementById(trigger.getAttribute('aria-controls'));
      const inline = panel.parentElement.classList.contains('body-inner');
      const anchor = panel.parentElement;
      trigger.onclick = () => {
        if (panel.id==='staff-services' && !panel.querySelector('section')) {
          panel.insertAdjacentHTML('beforeend',serviceIndex(shell.dataset.role,location.hash.split('?')[0]));
        }
        const popup = document.createElement('dialog');
        popup.className = 'staff-popup';
        popup.setAttribute('aria-label',panel.getAttribute('aria-label'));
        const close = () => {
          if (!popup.open) return;
          popup.close();
          trigger.setAttribute('aria-expanded','false');
          if (inline) anchor.querySelector('.staff-actions').after(panel);
          else anchor.append(panel);
          popup.remove();
          if (trigger.getClientRects().length) trigger.focus({preventScroll:true});
          else panel.querySelector('#class-search')?.focus({preventScroll:true});
        };
        popup.oncancel = event => { event.preventDefault(); close(); };
        // Commands can open another dialog. Links must measure their visible
        // cover first so the course transition starts at its actual position.
        popup.addEventListener('click', event => {
          if (event.target===popup || event.target.closest('button')) close();
        },true);
        popup.addEventListener('click', event => {
          if (event.target.closest('a')) close();
        });
        shell.append(popup);
        popup.append(panel);
        trigger.setAttribute('aria-expanded','true');
        popup.showModal();
        const target = panel.querySelector('#class-search,[aria-current=page],button.active') || panel.querySelector('a,.side-row:is(button)');
        target?.focus({preventScroll:true});
        target?.scrollIntoView({block:'nearest'});
      };
    }
  }
  return {header,bind};
})();
