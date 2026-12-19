/* The server counts the full result set. A late search cannot replace a newer page. */
const CampusLists = (() => {
  function pager({page, size, total}) {
    const last = Math.max(1, Math.ceil(total / size));
    return `<div class="edu-toolbar" role="group" aria-label="分页">
      <span role="status">共 ${total} 条 · 第 ${page} / ${last} 页</span>
      <button class="btn ghost" type="button" data-list-page="${page-1}" ${page===1?'disabled':''}>上一页</button>
      <button class="btn ghost" type="button" data-list-page="${page+1}" ${page===last?'disabled':''}>下一页</button></div>`;
  }

  // These endpoints return the full roster. Filter it before taking a page
  // so a deep link can open the page containing its intended record.
  function pageWindow(total, page = 1, focus = -1) {
    const size = 50;
    if (focus >= 0) page = Math.floor(focus / size) + 1;
    page = Math.max(1, Math.min(page, Math.ceil(total / size)));
    const start = (page - 1) * size;
    return {page, start, end:start + size, controls:total > size ? pager({page, size, total}) : ''};
  }

  function bind(ctx, data, rows) {
    const {root, tab, api, active, role} = ctx;
    const inbox = tab === 'notices';
    const form = root.querySelector('#edu-search');
    const target = root.querySelector('#list-content');
    const unread = root.querySelector('#only-unread');
    const input = form.elements.query;
    const items = inbox ? 'notices' : 'students';
    let ticket = 0, timer, applied = '';
    async function load(page, query) {
      clearTimeout(timer);
      const id = ++ticket;
      const params = new URLSearchParams({page, q:query});
      if (inbox) params.set('unreadOnly', unread.getAttribute('aria-pressed'));
      target.setAttribute('aria-busy','true');
      try {
        const result = await api('GET', '/api/campus/'+tab+'?'+params);
        if (!active() || id !== ticket) return;
        applied = query;
        data[items] = result[items];
        if (inbox) {
          data.unread = result.unread;
          root.querySelector('.edu-card h2').textContent = '站内通知 · '+result.unread+' 条未读';
          if (role==='STUDENT') Daybook.updateInbox(data);
        } else {
          root.querySelector('#transfer-box').replaceChildren();
        }
        target.innerHTML = rows(result) + pager(result);
        if (page !== 1 || document.activeElement !== input) target.scrollIntoView({block:'nearest'});
      } catch (error) {
        if (active() && id===ticket) toast(error.message || '读取失败，请重新查找', true);
      } finally {
        if (id===ticket) target.removeAttribute('aria-busy');
      }
    }
    form.onsubmit = e => { e.preventDefault(); load(1, input.value); };
    target.addEventListener('click', event => {
      const button = event.target.closest('[data-list-page]');
      if (button && !button.disabled) load(Number(button.dataset.listPage), applied);
    });
    if (inbox) {
      input.oninput = () => {
        ++ticket;
        clearTimeout(timer);
        timer = setTimeout(() => { if (active()) load(1,input.value); }, 180);
      };
      unread.onclick = () => {
        unread.setAttribute('aria-pressed',String(unread.getAttribute('aria-pressed')!=='true'));
        load(1,input.value);
      };
    }
  }
  return {pager,pageWindow,bind};
})();
