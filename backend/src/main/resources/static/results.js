/* 成绩复核、分项与学期成绩单。所有操作都由服务器重新核验成绩单和身份。 */
(() => {
  'use strict';
  const base = '/api/results';
  // The URL may already point at the next route when the leave guard runs.
  // Keep drafts scoped to the still-mounted view, including hidden sheets and pages.
  const dirtyChecks = new WeakMap();
  const writes = new WeakMap();
  const label = {
    CORRECTION: '更正', SUPPLEMENT: '补录', DEFERRED_EXAM:'缓考', MAKEUP: '补考', RETAKE: '重修',
    ABSENT: '缺考', DEFERRED: '缓考', REGULAR: '正考', PENDING: '待审批',
    APPROVED: '已批准', REJECTED: '已驳回', PASSED: '已通过', FAILED: '未通过', NOT_ENROLLED: '待选修'
  };
  const num = value => value == null ? '—' : Number(value).toFixed(1);
  const courseLabel = g => g.courseName +
    (g.sectionCode && g.sectionCode !== g.subjectCode ? ' · 班号 ' + g.sectionCode : '');
  const state = g => g.score == null ? (label[g.parts?.examState] || '待补录') : num(g.score);
  const time = value => String(value || '').slice(0, 16).replace('T', ' ');
  const option = (value, text, selected) => `<option value="${value}"${selected ? ' selected' : ''}>${text}</option>`;
  const empty = text => `<p class="edu-empty">${text}</p>`;
  const table = (headers, rows) => `<div class="edu-table-wrap"><table>
    <thead><tr>${headers.map(h => `<th scope="col">${h}</th>`).join('')}</tr></thead>
    <tbody>${rows.join('')}</tbody></table></div>`;
  const editor = (name, title) => `<label><span>${title}</span><textarea class="input" name="${name}"
      maxlength="500" rows="3" required></textarea></label>`;
  const button = text => `<button class="btn primary" type="submit">${text}</button>`;
  const scoreField = (name, title, value = '', required = false, step = '0.1') =>
    `<input class="input rs-score" type="number" inputmode="${step==='1'?'numeric':'decimal'}" min="0" max="100" step="${step}" name="${name}"
       aria-label="${title}" value="${value ?? ''}" ${required ? 'required' : ''}>`;

  async function submit(ctx, form, fn, resolved = null) {
    if (form.dataset.busy || !ctx.active()) return;
    form.dataset.busy = 'true';
    writes.set(ctx.root, (writes.get(ctx.root) || 0) + 1);
    const buttons = [...form.querySelectorAll('button')];
    const disabled = buttons.map(b => b.disabled);
    buttons.forEach(b => { b.disabled = true; });
    try {
      const message = await fn();
      if (message === null || !ctx.active()) return;
      ctx.toast(message);
      return await ctx.reload(resolved);
    } catch (error) {
      if (ctx.active()) ctx.toast(error.message, true);
    } finally {
      writes.set(ctx.root, writes.get(ctx.root) - 1);
      delete form.dataset.busy;
      buttons.forEach((b,i) => { b.disabled = disabled[i]; });
    }
  }

  const key = g => JSON.stringify([g.sheetId, g.studentId]);
  function byGrade(items) {
    const groups = new Map();
    items.forEach(item => {
      const id = key(item);
      if (!groups.has(id)) groups.set(id, []);
      groups.get(id).push(item);
    });
    return groups;
  }

  function hasInput(form) {
    return [...form.querySelectorAll('input, textarea, select')].some(field =>
      field.tagName === 'SELECT' ? field.selectedIndex > 0 : field.value !== field.defaultValue || field.validity.badInput);
  }

  function impactPanel(preview, esc) {
    const {before, after, version} = preview;
    const stateLabel = s => s === 'PENDING' ? '待取得成绩' : label[s];
    const column = (item, next) => `<div ${next?'data-after':'data-before'}>
      <small><b>${next?'获批后':'当前'}</b> · ${stateLabel(item.status)}</small>
      <strong>${num(item.earned)} <span>学分</span></strong>
      <span>课程绩点 ${item.points == null?'—':Number(item.points).toFixed(2)}</span>
      <small class="rs-basis">${item.score == null?'':'<span>成绩 '+num(item.score)+' 分</span>'}${esc(item.termTitle || '暂无计分记录')}</small>
      ${next?'<i class="rs-stroke" aria-hidden="true"></i>':''}</div>`;
    const heading = `<div class="rs-impact-title"><b>本门课程的学分变化</b><span>班级成绩册 V${version} 至 V${version+1}</span></div>`;
    if (before.status === 'HISTORY') return heading+'<p>这门历史课程未设置学分，变更不影响学习进度。</p>';
    const delta = after.earned-before.earned;
    const message = delta===0?'已获学分不变':`已获学分${delta>0?'增加':'减少'} ${num(Math.abs(delta))}`;
    return heading + `<div class="rs-effects">${column(before,false)}${column(after,true)}</div>
      <small>${message}。同代码只计一次，优先采用最近一次通过的开课。</small>`;
  }

  function watchDecisions(ctx, host, mergeRecords) {
    const previews = new WeakMap();
    const reads = new WeakMap();
    function invalidate(form) {
      reads.delete(form);
      previews.delete(form);
      form.querySelector('[value=approve]').disabled = true;
      form.querySelector('.rs-impact').removeAttribute('aria-busy');
    }
    async function load(form) {
      if (form.dataset.busy) return;
      // Each opening must own its preview, even when a previous read is in flight.
      invalidate(form);
      const ticket = {};
      reads.set(form, ticket);
      const current = () => reads.get(form) === ticket && ctx.active() && form.isConnected && !form.dataset.busy;
      const panel = form.querySelector('.rs-impact');
      const approve = form.querySelector('[value=approve]');
      panel.setAttribute('aria-busy','true');
      panel.textContent = '正在核对同代码课程的学分…';
      try {
        const preview = await ctx.api('GET',base+'/changes/'+encodeURIComponent(form.dataset.id)+'/impact');
        if (!current()) return;
        panel.innerHTML = impactPanel(preview,ctx.esc);
        if (['score','earned','status','points'].some(k=>preview.before[k]!==preview.after[k])) {
          const next=panel.querySelector('[data-after]');
          // The values stay readable throughout the comparison. Only the rule moves.
          const stroke=next?.querySelector('.rs-stroke');
          if (stroke) {
            stroke.classList.add('active');
            Ink.whenVisible(stroke,[{transform:'scaleX(0)'},{transform:'scaleX(1)'}],240,'version');
          }
        }
        // A decision for another student can advance this sheet while the
        // reviewer keeps a draft. Display the version just reviewed.
        form.closest('.rs-record').querySelector('[data-sheet-version]').textContent = 'V' + preview.version;
        previews.set(form,preview);
        approve.disabled = !!Store.me.coreTeaching;
      } catch (error) {
        if (current() && error.status === 409) {
          try {
            const fresh = await ctx.api('GET',base+'/records');
            if (current()) mergeRecords(fresh);
          } catch (readError) {
            error = new Error(error.message + '。未能刷新审批记录。' + readError.message);
          }
        }
        if (current()) {
          panel.innerHTML = `<span>${ctx.esc(error.message || '暂时无法核对学分')}</span>
            <button type="button" class="btn ghost">重试预览</button>`;
          panel.querySelector('button').onclick = ()=>load(form);
        }
      } finally {
        if (reads.get(form) === ticket) {
          reads.delete(form);
          panel.removeAttribute('aria-busy');
        }
      }
    }
    host.addEventListener('toggle',event=>{
      const form = event.target.querySelector('[data-action=decide]');
      if (!form) return;
      if (event.target.open && !form.querySelector('[data-recheck-preview]')) load(form);
      else invalidate(form);
    },true);
    return {previews,load,invalidate};
  }

  async function records(ctx, snapshot) {
    const {root, esc: e, role, api} = ctx;
    const {grades, reviews, changes} = snapshot ?? await api('GET', base + '/records');
    if (!ctx.active()) return;
    const attempts = ctx.tab === 'attempts';
    const admin = role === 'ADMIN', teacher = role === 'TEACHER', student = role === 'STUDENT';
    const questions = byGrade(reviews), allChanges = byGrade(changes);
    const belongs = change => attempts === ['MAKEUP', 'RETAKE', 'DEFERRED_EXAM'].includes(change.kind);
    const pendingHere = pending => pending && belongs(pending);
    const params = new URLSearchParams(location.hash.split('?')[1]);
    const scope = admin && params.get('termId');
    const termId = scope === 'unassigned' ? 'legacy' : scope;
    function describe(g, review, history) {
      if (attempts) review = [];
      const events = history.filter(belongs);
      const open = review.find(r => !r.reply);
      const pending = history.find(r => r.status === 'PENDING');
      const eligible = g.score == null ? ['ABSENT', 'DEFERRED'].includes(g.parts?.examState)
        ? [g.parts.examState === 'DEFERRED' ? 'DEFERRED_EXAM' : 'MAKEUP'] : ['SUPPLEMENT'] : g.score < 60 ? ['MAKEUP', 'RETAKE', 'CORRECTION'] : ['CORRECTION'];
      const options = Store.me.coreTeaching ? [] : eligible.filter(kind => belongs({kind}));
      const actionable = (admin && pendingHere(pending)) || (teacher && (open || (options.includes('SUPPLEMENT') && !pending)));
      const hasCase = events.length > 0 || review.length > 0 ||
        (attempts && ['ABSENT', 'DEFERRED'].includes(g.parts?.examState));
      return {g, review, history, events, open, pending, options, actionable, hasCase};
    }
    const details = grades.filter(g => !termId || g.termId === termId)
      .map(g => describe(g, questions.get(key(g)) || [], allChanges.get(key(g)) || []))
      .sort((a, b) => Number(!!b.actionable) - Number(!!a.actionable));
    if (!details.length) {
      root.innerHTML = empty('暂无已公布的成绩记录。') +
        (termId ? `<a href="#/campus/${ctx.tab}">查看全部学期</a>` : '');
      return;
    }
    root.innerHTML = `<section class="edu-card rs-panel">
      <h2>${attempts ? '考次与有效成绩' : '成绩复核与变更'}</h2>
      ${termId ? `<p>${e(details[0].g.termTitle)} · <a href="#/campus/${ctx.tab}">查看全部学期</a></p>` : ''}
      <p>${Store.me.coreTeaching ? '基础教学模式下，成绩公布后永久只读。师生仍可申请复核和答复。'
        : attempts ? '缺考、缓考不计零分。未通过可补考或重修，缺考可补考。缓考核分按首次考试记载。以最近一次获批的成绩为准。'
        : '复核答复不改变分数。成绩更正与缺分补录由任课教师申请，教务批准后生效。'}</p>
      <div class="edu-toolbar">
        <input type="search" class="input" aria-label="查找成绩" placeholder="${student ? '课程名称、代码' : '课程、班级、学号或姓名'}">
        <select aria-label="筛选处理进度" class="input">
          ${option('all', '全部成绩')}${option('case', attempts ? '已有考次或异常' : '已有申请')}
          ${!student ? option('todo', '待我处理') : ''}
        </select>
      </div>
      ${admin?`<div class="rs-count"><button type="button" aria-pressed="false" data-pending>待我审批 <b>${details.filter(d=>d.actionable).length}</b></button><span role="status"></span></div>`:''}
      <div class="rs-records${admin?' decision-desk':''}">
        <div class="rs-list"></div>
        ${admin?`<div class="decision-idle">${glyph('file-check-2')}<h3>选择一条成绩记录</h3><p>核对变更依据、学分与审批历史</p></div>`:''}
      </div></section>`;
    const host = root.querySelector('.rs-list');
    const decisions = admin ? watchDecisions(ctx, host, mergeRecords) : null;
    const search = root.querySelector('input[type=search]');
    const filter = root.querySelector('select');
    if (admin && params.get('status')==='todo') filter.value='todo';
    const expandedReplies=new Set();
    function correspondence(review, index, fold) {
      if (!review.length) return '';
      const thread=review.map(r => `<div class="rs-entry rs-exchange">
        <small><b>${student?'我的提问':'学生提问'}</b> · 复核时 ${num(r.original)} 分 · ${e(time(r.requestedAt))}</small>
        <p>${e(r.question)}</p>
        ${r.reply ? `<div class="rs-answer"><small><b>教师答复</b> · ${e(time(r.repliedAt))}</small><p>${e(r.reply)}</p></div>`
          : teacher ? `<form class="edu-form" data-action="reply" data-id="${e(r.id)}">
            ${editor('reply','复核答复')}<small>答复不会改变已公布的分数。</small>${button('答复学生')}</form>` : '<span class="edu-tag">等待教师答复</span>'}
        </div>`).join('');
      if (!fold) return thread;
      const visible=expandedReplies.has(index);
      return `<button type="button" class="rs-replies" aria-expanded="${visible}" aria-controls="replies-${index}">
        <b>复核往来 · ${review.length} 条</b><span>均已答复</span>
      </button><div class="rs-thread" id="replies-${index}"${visible?'':' hidden'}>${thread}</div>`;
    }

    function recordHtml({g, review, history, events, open, pending, options}, i) {
      const missed = ['ABSENT', 'DEFERRED'].includes(g.parts?.examState);
      const recorded = history.filter(d => d.status === 'APPROVED').reverse();
      const original = recorded.length ? recorded[0].original : g.score;
      const notice = pendingHere(pending) ? '待审批' : admin && events.length ? label[events[0].status] : open ? '待答复'
        : review.length ? '已答复' : events.length ? label[events[0].status] : '';
      const action = student && !attempts && !open && g.score != null
        ? `<form class="edu-form" data-action="ask">${editor('question','请说明需要复核的项目')}${button('提交复核')}</form>`
        : teacher && options.length && !pending ? `<form class="edu-form" data-action="propose">
            <div class="edu-toolbar"><label><span>申请类型</span><select class="input" name="kind">
              ${options.map(k => option(k, label[k])).join('')}</select></label>
              <label><span>申请分数</span>${scoreField('score', '申请分数', '', true)}</label></div>
            ${editor('reason','变更依据')}
            <div class="rs-proposal">${e(g.studentName)} · ${e(g.sno)}<br>当前 ${state(g)} · 拟改为 <output>待填写</output>
              <small>教务批准后才会更新有效成绩，驳回则保留原记录。</small></div>
            ${button('提交教务审批')}</form>` : '';
      return `<details class="rs-record" ${admin?'name="decision"':''} data-index="${i}">
        <summary data-ink-key="${e(key(g))}"><span><strong>${e(courseLabel(g))}</strong>
        <small>${e(g.subjectCode)} · ${e(g.termTitle)}${student ? '' : ' · ' + e(g.className)}</small></span>
        ${student ? '' : `<span>${e(g.studentName)}<small>${e(g.sno)}</small></span>`}
        ${notice ? `<span class="edu-tag">${notice}</span>` : ''}
        <strong class="rs-value">${state(g)}</strong></summary>
        <div class="rs-detail">
          ${admin?`<button type="button" class="btn ghost" data-back>返回名单</button>
            <h3>${e(g.studentName)} · ${e(courseLabel(g))}</h3><small>${e(g.sno)} · ${e(g.className)} · ${e(g.termTitle)}</small>`:''}
          <p>当前有效成绩　<strong>${state(g)}</strong>　班级成绩册 <span data-sheet-version>V${g.version}</span></p>
          ${student && missed && g.score==null ? '<p class="rs-guide">如需核对考试状态，请将课程代码和学期告知任课教师。分数公布后可在线申请成绩复核。</p>' : ''}
          ${attempts ? `<ol class="rs-trail"><li>首次记录 <b>${original == null ? (missed ? label[g.parts.examState] : '缺分') : num(original)}</b></li>
              ${recorded.filter(belongs).map((r, n) => `<li>第 ${n+(recorded.some(c=>c.kind==="DEFERRED_EXAM")?1:2)} 次 · ${label[r.kind]} <b>${num(r.proposed)}</b></li>`).join('')}</ol>` : ''}
          ${correspondence(review,i,admin && pendingHere(pending) && !open)}
          ${events.map(d => `<div class="rs-entry">
            <strong>${label[d.kind]} · ${label[d.status]}　${d.original == null ? (missed ? label[g.parts.examState] : '缺分') : num(d.original)} 调整为 ${num(d.proposed)}</strong>
            <small>${e(time(d.requestedAt))}${student ? '' : ' · 申请人 ' + e(d.requestedBy)}</small>
            <p>${e(d.reason)}</p>
            ${d.decision ? `<small>${e(time(d.decidedAt))}${student ? '' : ' · 审批人 ' + e(d.decidedBy)}
              ${d.appliedVersion ? ' · 生效版本 ' + d.appliedVersion : ''}</small><p>批复　${e(d.decision)}</p>`
              : admin ? `<form class="edu-form" data-action="decide" data-id="${e(d.id)}">
                  <section class="rs-impact" aria-live="polite" aria-label="审批影响"></section>
                  ${editor('decision','审批意见')}<div class="edu-toolbar">
                  <button class="btn primary" type="submit" value="approve" disabled ${Store.me.coreTeaching?'hidden':''}>批准并生效</button>
                  <button class="btn ghost" type="submit" value="reject">驳回</button></div></form>` : ''}
            ${retained.has(d.id) ? `<div role="alert">这份申请已处理。以下意见仅在本页保留，请与批复核对。
              <p>${e(retained.get(d.id))}</p>
              <button type="button" class="btn ghost" data-clear-note="${e(d.id)}">丢弃这份意见</button></div>` : ''}
            </div>`).join('')}
          ${pending && !belongs(pending) ? '<p>这条成绩已有其他变更待审批。</p>' : ''}
          ${action}
        </div></details>`;
    }
    // Only mount a page of forms. Keep visited records by original index so
    // changing a page or filter never assigns an unsent reply to another row.
    const records = new Map();
    const retained = new Map();
    const hasDrafts = () => retained.size > 0 || [...records.values()].some(row =>
      [...row.querySelectorAll('form[data-action]')].some(hasInput));
    dirtyChecks.set(root, hasDrafts);
    const indexes = details.map((_, i) => i);
    const pager = document.createElement('div');
    host.parentElement.before(pager);
    let currentPage;
    function record(i) {
      if (!records.has(i)) {
        const template = document.createElement('template');
        template.innerHTML = recordHtml(details[i], i);
        const row = template.content.firstElementChild;
        if (admin) row.dataset.ref = key(details[i].g);
        records.set(i, row);
      }
      return records.get(i);
    }
    const pendingFilter = root.querySelector('[data-pending]');
    function updatePendingCount() {
      pendingFilter.querySelector('b').textContent = details.filter(d => d.actionable).length;
    }
    const body = root.closest('.body');
    function rows(page = 1, focus = -1) {
      const query = search.value.trim().toLowerCase();
      const matches = indexes.filter(i => {
        const {g, hasCase, actionable} = details[i];
        const match = !query || [g.subjectCode, courseLabel(g), g.studentName, g.className, g.sno]
          .some(value => value?.toLowerCase().includes(query));
        return match && (filter.value !== 'todo' || actionable)
          && (filter.value !== 'case' || hasCase);
      });
      const count = matches.length;
      const {start, end, controls, page:number} = CampusLists.pageWindow(count, page, matches.indexOf(focus));
      currentPage = number;
      pager.innerHTML = controls;
      const shown = new Set(matches.slice(start, end));
      host.querySelectorAll('details[open]').forEach(row => {
        if (!shown.has(Number(row.dataset.index))) row.open = false;
      });
      const visible = indexes.length <= end - start ? indexes : [...shown];
      host.replaceChildren(...visible.map(i => {
        const row = record(i);
        row.hidden = !shown.has(i);
        return row;
      }));
      if (!count) host.insertAdjacentHTML('beforeend',empty('未找到符合条件的记录。'));
      if (admin) {
        updatePendingCount();
        pendingFilter.setAttribute('aria-pressed',String(filter.value === 'todo'));
        root.querySelector('.rs-count span').textContent = `显示 ${count} / ${indexes.length} 条${count?'':'，请调整筛选'}`;
      }
      return shown.has(focus) ? records.get(focus) : null;
    }
    pager.onclick = event => {
      const button = event.target.closest('[data-list-page]');
      if (!button || button.disabled) return;
      rows(Number(button.dataset.listPage));
      host.scrollTop = 0;
      pager.querySelector('[data-list-page]:enabled')?.focus({preventScroll:true});
    };
    const linkedStudent = (admin || teacher) && params.get('sheet') && params.get('student');
    // Keep the current URL while other drafts own this view. The next full
    // read must retire the original deep link even if another row finishes last.
    let resolvedTarget = null;
    const course = student && params.get('course');
    const focus = linkedStudent ? details.findIndex(({g})=>g.sheetId===params.get('sheet') && g.studentId===linkedStudent)
      : course ? details.findIndex(d=>d.g.courseId===course) : -1;
    const selected = rows(1, focus);
    if (selected) {
      selected.open = true;
      selected.scrollIntoView({block:teacher ? 'start' : 'nearest'});
    } else if (linkedStudent) ctx.toast('该记录已更新，请重新核对。',true);
    if (admin) {
      host.addEventListener('click', async event => {
        const clear = event.target.closest('[data-clear-note]');
        if (!clear || !await confirmAction('确认丢弃这份未提交的审批意见？')) return;
        if (!ctx.active() || !clear.isConnected) return;
        retained.delete(clear.dataset.clearNote);
        clear.closest('[role=alert]').remove();
      });
      pendingFilter.onclick = () => {
        filter.value = filter.value === 'todo' ? 'all' : 'todo';
        filter.dispatchEvent(new Event('change', {bubbles:true}));
      };
      let top = 0;
      host.onclick = event => {
        const record = event.target.closest('details');
        if (!record) return;
        const replies=event.target.closest('.rs-replies');
        if (replies) {
          // Expanding completed replies must not reopen the record or read a new preview.
          const index=Number(record.dataset.index);
          const thread=record.querySelector('.rs-thread');
          const show=thread.hidden;
          if (show) expandedReplies.add(index);
          else expandedReplies.delete(index);
          thread.hidden=!show;
          replies.setAttribute('aria-expanded',String(show));
          return;
        }
        const back = event.target.closest('[data-back]');
        if (getComputedStyle(record.querySelector('[data-back]')).display === 'none') return;
        if (back || (record.open && event.target.closest('summary'))) {
          event.preventDefault();
          record.open = false;
          record.querySelector('summary').focus({preventScroll:true});
          body.scrollTop = top;
        } else if (event.target.closest('summary')) {
          top = body.scrollTop;
          requestAnimationFrame(() => {
            if (!record.open || !record.isConnected) return;
            const backLink=record.querySelector('[data-back]');
            if (event.detail===0 && (document.activeElement===document.body ||
                document.activeElement===record.querySelector('summary'))) backLink.focus({preventScroll:true});
            record.scrollIntoView({block:'start',behavior:'instant'});
          });
        }
      };
    }
    search.addEventListener('input', event => {
      if (event.isComposing) rows();
      else Ink.rearrange(host,()=>rows());
    });
    filter.addEventListener('change', event => Ink.rearrange(host,()=>rows(event.detail?.page)));

    // A request or reply may be newer even at the same grade version. These
    // histories only grow, and a decision or reply cannot be taken back.
    function progress(item) {
      return [item.g.version, item.history.length, item.history.filter(c => c.status !== 'PENDING').length,
        item.review.length, item.review.filter(r => r.reply).length];
    }
    function advanced(item, next) {
      const before = progress(item), after = progress(next);
      return after.every((n,i) => n >= before[i]) && after.some((n,i) => n > before[i]);
    }
    const deferred = new WeakMap();
    const uncertain = new WeakMap();
    // Mirror ResultStore.note's String.strip(). Java preserves non-breaking
    // spaces and strips the four control separators that JS trim() retains.
    function storedNote(text) {
      const space = /[\t-\r\u001c-\u0020\u1680\u2000-\u2006\u2008-\u200a\u2028\u2029\u205f\u3000]/;
      let start = 0, end = text.length;
      while (start < end && space.test(text[start])) start++;
      while (end > start && space.test(text[end - 1])) end--;
      return text.slice(start, end);
    }
    function confirmedAttempt(form, changes) {
      const attempt = uncertain.get(form);
      return attempt && form.elements.decision.value === attempt.note &&
        changes.find(d => d.id === form.dataset.id && d.decidedBy === ctx.user.userId &&
          d.status === attempt.status && d.decision === storedNote(attempt.note));
    }
    function snapshotOf(items) {
      return {grades:items.map(item => item.g), reviews:items.flatMap(item => item.review),
        changes:items.flatMap(item => item.history)};
    }
    const awaitingRead = () => details.some(d => pendingHere(d.pending) && !d.actionable);
    function snapshotForReload(fresh, form) {
      // Another decision may have finished while this verification was in flight.
      // Include newer observations, including the one deferred for the busy form.
      const latest = new Map(details.map(item => [key(item.g), item]));
      const waiting = deferred.get(form)?.next;
      if (waiting) latest.set(key(waiting.g), waiting);
      const replies = byGrade(fresh.reviews), changes = byGrade(fresh.changes);
      for (const grade of fresh.grades) {
        const ref = key(grade);
        const next = describe(grade, replies.get(ref) || [], changes.get(ref) || []);
        const current = latest.get(ref);
        if (!current || advanced(current, next)) latest.set(ref, next);
      }
      return snapshotOf([...latest.values()]);
    }
    function mergeRecords(fresh) {
      if (!ctx.active() || !root.contains(host)) return;
      const editing = host.querySelector('textarea[name=decision]:focus');
      const selection = editing && [editing.selectionStart, editing.selectionEnd, editing.selectionDirection];
      const grades = new Map(fresh.grades.map(g => [key(g), g]));
      const replies = byGrade(fresh.reviews);
      const history = byGrade(fresh.changes);
      let changed = false;
      details.forEach((item, index) => {
        const ref = key(item.g);
        const grade = grades.get(ref);
        if (!grade) return;
        grades.delete(ref);
        const next = describe(grade, replies.get(ref) || [], history.get(ref) || []);
        if (!advanced(item, next)) return;
        const sameRequest = item.pending?.id === next.pending?.id;
        const previous = records.get(index);
        const form = previous?.querySelector('[data-action=decide]');
        if (form?.dataset.busy) {
          // Keep the newest observation until this POST returns. A conflict
          // must not leave an already resolved request on the pending list.
          const waiting = deferred.get(form);
          if (!waiting || advanced(waiting.next, next)) deferred.set(form, {next, fresh});
          return;
        }
        // A successful POST removes its form before the read-back. Only a
        // snapshot that includes the decision can supersede that pending read.
        if (sameRequest && pendingHere(item.pending) && !item.actionable) return;
        if (form && !sameRequest && hasInput(form) && !confirmedAttempt(form, next.history)) {
          retained.set(form.dataset.id, form.elements.decision.value);
          ctx.toast('申请已处理，本页意见保留在原记录中。');
        }
        details[index] = next;
        changed = true;
        records.delete(index);
        if (!previous) return;
        const updated = record(index);
        if (form && sameRequest) {
          decisions.invalidate(form);
          updated.querySelector('[data-action=decide]').replaceWith(form);
        }
        updated.open = previous.open;
        if (previous.isConnected) previous.replaceWith(updated);
      });
      // A teacher can publish another class while the desk has unsent notes.
      for (const [ref, grade] of grades) {
        if (termId && grade.termId !== termId) continue;
        indexes.push(details.length);
        details.push(describe(grade, replies.get(ref) || [], history.get(ref) || []));
        changed = true;
      }
      if (!changed) return;
      const editingRow = editing?.closest('details');
      rows(currentPage, editingRow ? Number(editingRow.dataset.index) : -1);
      if (editing?.isConnected) {
        editing.focus({preventScroll:true});
        editing.setSelectionRange(...selection);
      }
    }

    async function refreshDecision(row, id, approved, snapshot) {
      const i = Number(row.dataset.index);
      const ref = key(details[i].g);
      const retry = row.querySelector('[data-recheck]');
      if (retry) retry.disabled = true;
      try {
        const fresh = snapshot ?? await api('GET', base + '/records');
        if (!ctx.active()) return;
        const same = item => key(item) === ref;
        const grade = fresh.grades.find(same);
        const changes = fresh.changes.filter(same);
        if (!grade || !changes.some(d => d.id === id && d.status !== 'PENDING')) {
          throw new Error('暂时无法核实审批记录。');
        }
        // Another read may already have replaced this row. Other records in
        // this response can still contain decisions made in the meantime.
        mergeRecords(fresh);
        if (approved && changes.some(d=>d.id===id && d.status==='APPROVED')) {
          const score=records.get(i)?.querySelector('.rs-value');
          score?.classList.add('approved-score');
          Ink.cue(score,[{opacity:.35,translate:'0 -4px'},{opacity:1,translate:'0 0'}],240,'approval');
        }
      } catch (error) {
        if (!root.isConnected || records.get(i) !== row) return;
        row.querySelector('.rs-value').textContent = '待核对';
        const detail = row.querySelector('.rs-detail');
        detail.replaceChildren(detail.querySelector('[data-back]'));
        detail.insertAdjacentHTML('beforeend', `<p role="alert">审批已提交，读取结果失败。请重新核对，勿重复提交。</p>
          <button type="button" class="btn" data-recheck>重新核对结果</button>`);
        detail.querySelector('[data-recheck]').onclick = () => refreshDecision(row, id, approved);
      }
    }

    host.addEventListener('input', event => {
      const score = event.target;
      if (score.name !== 'score' || score.form?.dataset.action !== 'propose') return;
      score.form.querySelector('output').textContent = score.validity.valid ? num(score.value) : '待填写';
    });
    host.addEventListener('submit', event => {
      event.preventDefault();
      const form = event.target;
      const row = form.closest('details');
      const item = details[Number(row.dataset.index)];
      const {g} = item;
      const {action, id} = form.dataset;
      const data = Object.fromEntries(new FormData(form));
      const target = {sheetId:g.sheetId, studentId:g.studentId, version:g.version};
      const approve = event.submitter?.value === 'approve';
      if (action === 'decide') {
        if (!event.submitter) return;
        if (approve) {
          if (!decisions.previews.has(form)) {
            ctx.toast('请重新核对审批预览后再批准。', true);
            decisions.load(form);
            return;
          }
          data.preview = decisions.previews.get(form);
        }
        decisions.invalidate(form);
      }
      const listPosition = host.scrollTop;
      let verifiedRecords;
      const reload = resolved => {
        form.reset();
        if (linkedStudent && resolved?.sheetId === params.get('sheet') && resolved.studentId === linkedStudent) {
          resolvedTarget = resolved;
        }
        const drafts = hasDrafts();
        const nextRow = host.querySelector('details[open]');
        // A reviewer can already be typing in the next record even if the
        // first input event has not fired yet.
        const keepDesk = admin && ((nextRow && nextRow !== row) || document.activeElement === search ||
          writes.get(root) > 1 || (verifiedRecords && awaitingRead()));
        if (!drafts && !keepDesk) {
          const snapshot = verifiedRecords && snapshotForReload(verifiedRecords, form);
          return ctx.reload(resolvedTarget || resolved, snapshot);
        }
        // A second form may be open on this record or on another cached page.
        // Leave its inputs and reviewed grade version intact until the next full read.
        const status = {ask:'待答复', reply:'已答复', propose:'待审批', decide:approve ? '已批准' : '已驳回'}[action];
        const note = document.createElement('p');
        note.textContent = status + ' · ' + (data.reply || data.question || data.decision || (num(data.score) + ' 分 · ' + data.reason));
        form.replaceWith(note);
        const summary = row.querySelector('summary');
        let badge = summary.querySelector('.edu-tag');
        if (!badge) {
          badge = document.createElement('span');
          badge.className = 'edu-tag';
          summary.querySelector('.rs-value').before(badge);
        }
        badge.textContent = action !== 'decide' && pendingHere(item.pending) ? '待审批' : status;
        item.hasCase = true;
        if (action === 'reply') item.actionable = item.options.includes('SUPPLEMENT') && !item.pending;
        if (action === 'propose') {
          item.pending = {kind:data.kind};
          item.actionable = !!row.querySelector('[data-action=reply]');
        }
        if (action === 'decide') {
          item.actionable = false;
          updatePendingCount();
          if (drafts) ctx.toast('已保留其他未提交的审批意见。');
          return refreshDecision(row, id, approve, verifiedRecords);
        }
        if (filter.value === 'todo') rows(currentPage);
        ctx.toast('已保留其他未提交的输入。全部提交后将刷新记录。');
      };
      form.inert = true;
      submit({...ctx, reload}, form, async () => {
        switch (action) {
          case 'ask': await api('POST', base + '/reviews', {...target, ...data}); return '复核申请已提交';
          case 'reply': await api('POST', base + '/reviews/' + id + '/reply', data); return '答复已发送';
          case 'propose': await api('POST', base + '/changes', {...target, ...data, score:Number(data.score)}); return '已提交教务审批';
          case 'decide':
            try {
              await api('POST', base + '/changes/' + id + '/decision', {...data, approve});
            } catch (error) {
              // A timeout or upstream failure can arrive after the decision was committed.
              const lost = error.name === 'AbortError' || error.body?.uncertain ||
                error.status === 408 || error.status >= 500;
              if (lost) uncertain.set(form, {status:approve ? 'APPROVED' : 'REJECTED', note:data.decision});
              if ((lost || error.status === 409) && ctx.active()) {
                try {
                  const fresh = await api('GET', base + '/records');
                  const confirmed = confirmedAttempt(form, fresh.changes);
                  if (confirmed && (confirmed.status === 'APPROVED') === approve) {
                    // This read already has the complete record set for either refresh path.
                    verifiedRecords = fresh;
                    return approve ? '已核实审批通过，成绩已更新' : '已核实申请已驳回';
                  }
                  mergeRecords(fresh);
                } catch (readError) {
                  if (!lost) throw new Error(error.message + '。未能刷新审批记录，请重新核对。' + readError.message);
                  error = new Error(error.message + '。未能核实审批结果。' + readError.message);
                }
              }
              if (lost || (approve && error.status === 409)) {
                const panel = form.querySelector('.rs-impact');
                const warning = lost ? '审批结果尚未核实。请重新核对预览，若申请已处理，请刷新查看结果。'
                  : '原预览已失效。请重新核对成绩和学分变化，再决定是否批准。';
                panel.innerHTML = `<p role="alert">${warning}</p>
                  <button type="button" data-recheck-preview class="btn ghost">重新核对预览</button>`;
                panel.querySelector('button').onclick = () => decisions.load(form);
              }
              throw error;
            }
            return approve ? '审批通过，成绩已更新' : '申请已驳回';
        }
      }, action === 'decide' ? g : null).then(async updated=>{
        form.inert = false;
        const waiting = deferred.get(form);
        if (waiting) {
          deferred.delete(form);
          mergeRecords(waiting.fresh);
        }
        // Overlapping decisions can both update in place. Retire the resolved
        // deep link once the last read settles without disturbing another editor.
        if (resolvedTarget && ctx.active() && !writes.get(root) && !awaitingRead() &&
            !hasDrafts() && !host.querySelector('details[open]') && document.activeElement !== search) {
          updated = await ctx.reload(resolvedTarget, snapshotOf(details));
        }
        if (admin && updated?.isConnected) {
          const panel = updated.querySelector('.rs-panel');
          if (!panel) return;
          panel.querySelector('input[type=search]').value = search.value;
          const choice = panel.querySelector('select');
          choice.value = filter.value;
          choice.dispatchEvent(new CustomEvent('change',{bubbles:true, detail:{page:currentPage}}));
          const list = panel.querySelector('.rs-list');
          list.scrollTop = listPosition;
          const entry = [...list.querySelectorAll('details')].find(row=>row.dataset.ref===key(g));
          if (approve && entry && !entry.hidden) entry.querySelector('.rs-value').classList.add('approved-score');
        }
        if (action==='decide' && !decisions.previews.has(form)) {
          form.querySelector('[value=approve]').disabled=true;
          if (ctx.active() && form.isConnected && !form.querySelector('.rs-impact [role=alert]')) decisions.load(form);
        }
      });
    });
  }

  const parts = [['practice','实训'], ['routine','平时'], ['exam','期末']];
  function weightsOf(g) {
    const {practice, routine, exam} = g.weights || {practice:0, routine:0, exam:100};
    return {practice, routine, exam};
  }
  function componentSnapshot(rows) {
    const g = rows[0];
    return {version:g.version, weights:weightsOf(g), rows:rows.map(r => ({
      studentId:r.studentId, examState:r.parts?.examState || 'REGULAR',
      practice:r.parts?.practice ?? null, routine:r.parts?.routine ?? null, exam:(r.parts ? r.parts.exam : r.score) ?? null
    }))};
  }

  function comparison(snapshot, roster, esc) {
    return table(['学生','考试状态', ...parts.map(([k,t]) => t + ' ' + esc(snapshot.weights[k] ?? '—') + '%')],
      snapshot.rows.map((r,i) => `<tr><td>${esc(roster[i].studentName)}<small>${esc(roster[i].sno)}</small></td>
        <td>${label[r.examState]}</td>${parts.map(([k]) => `<td>${esc(r[k] ?? '—')}</td>`).join('')}</tr>`));
  }

  async function renderWeights(ctx, chosen, drafts = new Map(), savedId = null) {
    const grades = await ctx.api('GET', base + '/weights');
    if (!ctx.active()) return;
    if (savedId != null) drafts.delete(savedId);
    drawWeights(ctx, grades, chosen, drafts);
  }

  function drawWeights(ctx, grades, chosen, drafts) {
    const {root, api, esc:e} = ctx;
    const groups = new Map();
    grades.forEach(g => {
      if (!groups.has(g.sheetId)) groups.set(g.sheetId, []);
      groups.get(g.sheetId).push(g);
    });
    // A removed class must still have a route to its discard action. Never match
    // a draft to a different roster, even when its sheet version did not change.
    for (const [id, saved] of drafts) {
      const rows = groups.get(id);
      if (!rows || rows[0].status !== 'DRAFT' ||
          saved.initial !== JSON.stringify(componentSnapshot(rows)) ||
          saved.roster.some((r,i) => r.sno !== rows[i].sno)) saved.conflict = true;
    }
    const missingTarget = chosen != null && !groups.has(chosen) && !drafts.has(chosen);
    const unavailable = '指定的成绩单不存在或已无权查看。';
    // A number input can contain unfinished text (such as "1e") while its
    // value is empty. It cannot be restored from the numeric draft snapshot.
    const unfinished = () => [...root.querySelectorAll('.rs-draft input:invalid')]
      .find(input => input.validity.badInput);
    dirtyChecks.set(root, () => drafts.size > 0 || !!unfinished());
    if (!groups.size && !drafts.size) {
      root.innerHTML = empty(missingTarget ? unavailable : ctx.role === 'TEACHER' ? '请先为课程添加学生。' : '暂无已公布的成绩。');
      return;
    }
    root.innerHTML = `<section class="edu-card rs-panel">
      <div class="edu-toolbar"><h2>分项计分</h2><select class="input" aria-label="选择成绩单">
        <button type="button"><selectedcontent></selectedcontent></button>
        ${missingTarget ? '<option value="" selected disabled>请重新选择成绩单</option>' : ''}
        ${[...new Set([...groups.keys(), ...drafts.keys()])].map(id => {
          const saved = drafts.get(id);
          const g = (groups.get(id) || saved.roster)[0];
          const status = !groups.has(id) ? '不可用' : g.status === 'DRAFT' ? '草稿' : '已公布';
          return option(e(id), e([courseLabel(g),g.termTitle,g.className,status].join(' · ')) +
            (saved?.conflict ? ' · 本地草稿待核对' : ''), id === chosen);
        }).join('')}</select></div>
      ${[...drafts.values()].some(d => d.conflict) ? '<p role="alert">有本地草稿待核对，请在成绩单列表中选择查看。</p>' : ''}
      <div class="rs-sheet"></div></section>`;
    const select = root.querySelector('select');
    const host = root.querySelector('.rs-sheet');
    let displayed = select.value;
    function renderSheet() {
      const invalid = unfinished();
      if (invalid) {
        select.value = displayed;
        invalid.reportValidity();
        return;
      }
      const id = select.value;
      displayed = id;
      const rows = groups.get(id);
      const saved = drafts.get(id);
      if (saved?.conflict) {
        const reason = !rows ? unavailable : rows[0].status === 'DRAFT' ? '成绩单版本或名单已变化。' : '成绩已公布。';
        host.innerHTML = `<section data-draft-conflict>
          <p role="alert">${reason}本地草稿仅保留在本页，不能暂存或公布。</p>
          <h3>本地草稿 · 原版本 ${saved.draft.version}</h3>
          ${rows ? comparison(saved.draft, saved.roster, e) + `<h3>服务器记录 · 版本 ${rows[0].version}</h3>` +
            comparison(componentSnapshot(rows), rows, e) : '<p>当前无法核对学生明细。</p>'}
          <button class="btn" type="button" data-discard>放弃本地草稿</button></section>`;
        host.querySelector('[data-discard]').onclick = async () => {
          if (!await confirmAction('确认放弃这份本地草稿？未暂存的分项将无法恢复。')) return;
          if (!ctx.active() || select.value !== id) return;
          drafts.delete(id);
          drawWeights(ctx, grades, id, drafts);
        };
        return;
      }
      if (!rows) {
        host.innerHTML = `<p role="alert">${unavailable}请重新选择成绩单并核对课程与班级。</p>`;
        return;
      }
      const g = rows[0];
      const editable = g.status === 'DRAFT' && ctx.role === 'TEACHER';
      const weights = weightsOf(g);
      if (!editable) {
        host.innerHTML = `<p>${g.weights ? '公布时分项方案 · 版本 ' + g.schemeVersion : '单项总分制'}
         　获批变更后的有效成绩另列。</p>` + table(['学生', ...parts.map(([k,t]) => t + ' ' + weights[k] + '%'), '正考状态', '有效成绩'],
          rows.map(r => `<tr><td>${e(r.studentName)}<small>${e(r.sno)}</small></td>
            ${parts.map(([k]) => `<td>${num(r.parts?.[k])}</td>`).join('')}
            <td>${label[r.parts?.examState] || '—'}</td><td><strong>${state(r)}</strong></td></tr>`));
        return;
      }
      host.innerHTML = `<form class="edu-form rs-draft">
        <details class="rs-rules"><summary>计分规则 · 缺考或缓考请清空期末分</summary>
          <p>权重合计须为 100%。正考时，有权重的分项都要填，零分有效，总分四舍五入到一位小数。缺项可暂存，补齐后再公布。${Store.me.coreTeaching ? '基础教学模式下，缺考、缓考仍为空分。请先核实实际成绩，不要用零分代填。' : ''}</p>
        </details>
        ${!g.weights ? '<small>原草稿总分已带入期末列，请核对后暂存。</small>' : ''}
        <div class="edu-toolbar">
          ${parts.map(([key,title]) => `<label><span>${title}权重 %</span>${scoreField(key, title+'权重', weights[key], true, '1')}</label>`).join('')}
          <output class="edu-tag" aria-live="polite"></output>
          <button type="button" class="btn ghost" data-first-issue hidden>定位首个问题</button>
        </div>
        ${table(['学生','考试状态','实训','平时','期末','预计总分'], rows.map((r,i) => `<tr>
          <td>${e(r.studentName)}<small id="rs-sno-${i}">${e(r.sno)}</small></td>
          <td><select class="input" aria-label="${e(r.studentName)}考试状态" aria-describedby="rs-sno-${i}" name="examState">
          ${['REGULAR','ABSENT','DEFERRED'].map(k => option(k, label[k], r.parts?.examState === k)).join('')}</select></td>
          ${parts.map(([k,t]) => `<td>${scoreField(k, e(r.studentName)+t, !r.parts && k === 'exam' ? r.score : r.parts?.[k])}</td>`).join('')}
          <td><output id="rs-total-${i}"></output></td></tr>`))}
        <div class="edu-toolbar">${button('暂存全班分项')}
        <button type="button" class="btn" data-publish disabled>公布本班成绩</button>
        <small>已存版本 ${g.version} · 暂存后核对无误再公布</small></div>
      </form>`;
      const form = host.querySelector('form');
      const publish = form.querySelector('[data-publish]');
      const inputs = [...form.querySelectorAll('.edu-toolbar input')];
      const total = form.querySelector('.edu-toolbar output');
      const locate = form.querySelector('[data-first-issue]');
      let firstIssue;
      locate.onclick = () => {
        firstIssue?.focus({preventScroll:true});
        firstIssue?.scrollIntoView({block:'center'});
      };
      const fields = [...form.querySelectorAll('tbody tr')].map(tr => ({
        state:tr.querySelector('select'), scores:tr.querySelectorAll('input'), projected:tr.querySelector('output')
      }));
      fields.forEach(({scores},i) => {
        for (const input of scores) input.setAttribute('aria-describedby', 'rs-sno-'+i+' rs-total-'+i);
      });
      function read(container) {
        return Object.fromEntries([...container].map(input => [input.name, input.value === '' ? null : Number(input.value)]));
      }
      function snapshot() {
        return {version:g.version, weights:read(inputs), rows:fields.map((field, i) => ({
          studentId:rows[i].studentId, examState:field.state.value, ...read(field.scores)
        }))};
      }
      const initial = JSON.stringify(componentSnapshot(rows));
      if (saved) {
        const {draft} = saved;
        inputs.forEach(input => { input.value = draft.weights[input.name] ?? ''; });
        fields.forEach((field, i) => {
          const row = draft.rows[i];
          field.state.value = row.examState;
          field.scores.forEach(input => { input.value = row[input.name] ?? ''; });
        });
      }
      function recalc() {
        const draft = snapshot();
        const validWeights = inputs.every(input => input.validity.valid);
        const sum = validWeights ? Object.values(draft.weights).reduce((n, w) => n+w, 0) : 0;
        const delta = sum < 100 ? '，还差 ' + (100-sum) + '%' : sum > 100 ? '，超出 ' + (sum-100) + '%' : '';
        const summary = validWeights ? '合计 ' + sum + '%' + delta : '各项须填 0 至 100 的整数';
        if (total.textContent !== summary) total.textContent = summary;
        total.classList.toggle('is-balanced', sum === 100);
        total.style.setProperty('--amount', Math.max(0, Math.min(sum, 100)) + '%');
        inputs.forEach(input => input.style.setProperty('--weight', (input.validity.valid ? input.value : 0) + '%'));
        firstIssue = sum === 100 ? null : inputs.find(input=>!input.validity.valid) || inputs[0];
        draft.rows.forEach((row,i) => {
          const exempt = row.examState !== 'REGULAR';
          const needsMark = Store.me.coreTeaching && exempt;
          const scores = fields[i].scores;
          const invalid = [...scores].find(input=>!input.validity.valid);
          const missing = exempt ? [] : parts.filter(([key])=>draft.weights[key]>0 && row[key]==null);
          const clearExam = exempt && row.exam != null;
          firstIssue ||= invalid || (needsMark && !clearExam && fields[i].state) || (clearExam ? scores[2] : missing.length ? scores[parts.indexOf(missing[0])] : null);
          const weighted = parts.reduce((n,[k]) => n + Math.round(row[k] * 10) * draft.weights[k], 0);
          const projected = invalid ? '请填 0 至 100 的分数，最多一位小数' :
            clearExam ? '请清空期末分' : needsMark ? label[row.examState] + ' · 空分仅可暂存' : exempt ? label[row.examState] :
            sum!==100 ? '请核对权重' : missing.length ? '缺' + missing.map(([,title])=>title).join('、') : num(Math.round(weighted / 100) / 10);
          fields[i].projected.classList.toggle('rs-problem', !!(invalid || clearExam || needsMark || missing.length));
          // Keep the full-class validation, but leave unchanged outputs alone.
          if (fields[i].projected.textContent !== projected) fields[i].projected.textContent = projected;
        });
        const changed = initial !== JSON.stringify(draft);
        if (changed) drafts.set(g.sheetId, {initial, draft, roster:rows});
        else drafts.delete(g.sheetId);
        locate.hidden = !firstIssue;
        publish.disabled = !g.weights || !!firstIssue || changed || !!unfinished();
      }
      recalc();
      form.addEventListener('input', recalc);
      async function saveSheet(write) {
        if (form.dataset.busy) return;
        const reload = () => renderWeights(ctx, id, drafts, id);
        select.disabled = true;
        form.inert = true;
        try {
          await submit({...ctx, reload}, form, async () => {
            try {
              return await write();
            } catch (error) {
              if ([403,404,409].includes(error.status) && ctx.active()) await renderWeights(ctx, id, drafts);
              throw error;
            }
          });
        } finally {
          select.disabled = false;
          form.inert = false;
          if (form.isConnected) recalc();
        }
      }
      form.addEventListener('submit', event => {
        event.preventDefault();
        saveSheet(async () => {
          await api('PUT', base + '/weights/' + encodeURIComponent(g.sheetId), snapshot());
          return '已按权重暂存全班成绩';
        });
      });
      publish.addEventListener('click', async () => {
        if (!await confirmAction('公布“' + courseLabel(g) + '”' + g.className + ' 的 ' + rows.length + ' 人成绩？公布后常规录分将锁定。')) return;
        saveSheet(async () => {
          await api('POST', '/api/teacher/courses/' + encodeURIComponent(g.courseId)
              + '/scoresheets/' + encodeURIComponent(g.groupId) + '/confirm?version=' + g.version);
          return '全班成绩已公布';
        });
      });
    }
    select.addEventListener('change', renderSheet);
    renderSheet();
  }


  async function curriculum(ctx, selected, previous) {
    const {root, api, esc:e} = ctx;
    const data = await api('GET', base + '/curriculum');
    if (!ctx.active()) return;
    if (!data.classes.length) { root.innerHTML = empty('请先创建班级。'); return; }
    root.innerHTML = `<section class="edu-card rs-panel">
      <h2>班级必修清单</h2>
      <p>按课程代码设置必修要求。同一代码跨学期只计一次，未选修的必修课也会显示在学生的培养进度中。</p>
      <form class="edu-form"><div class="edu-toolbar">
        <label><span>适用班级</span><select name="classId" class="input" required>
          ${data.classes.map(c => option(e(c.id), e(c.name + (c.major ? ' · ' + c.major + ' ' + c.year + ' 级' : '')), c.id === selected)).join('')}
        </select></label>
        <label><span>参考开课</span><select name="courseId" class="input" required>
          ${data.subjects.map(c => option(e(c.courseId),e(c.code+' · '+c.name+' · '+c.credits+' 学分 · '+c.term))).join('')}
        </select></label>${button('列为必修')}</div></form>
      <div class="rs-requirements"></div></section>`;
    const form = root.querySelector('form');
    const cohort = form.elements.classId;
    if (previous) {
      const choice = new Option('请重新选择参考开课', '', true, true);
      choice.disabled = true;
      form.elements.courseId.prepend(choice);
      form.elements.courseId.value = '';
      AcademicUI.showChange(form, previous, data.subjects.find(c => c.courseId === previous.courseId));
    }
    const list = root.querySelector('.rs-requirements');
    const local = {...ctx, reload:() => curriculum(ctx, cohort.value)};
    function draw() {
      const selected = data.required.filter(c => c.classId === cohort.value);
      list.innerHTML = selected.length ? table(['课程代码','必修课程','参考学分','操作'], selected.map(c =>
        `<tr><td>${e(c.code)}</td><td>${e(c.name)}</td><td>${num(c.credits)}</td>
        <td><button type="button" class="btn" data-code="${e(c.code)}">移除要求</button></td></tr>`))
        : empty('该班尚未设置必修课程。');
      const c = data.classes.find(c => c.id === cohort.value);
      if (c?.major) list.insertAdjacentHTML('beforeend', '<div class="edu-toolbar"><small>' +
        e(c.faculty + ' · ' + c.major + ' · ' + c.year + ' 级') +
        '</small><button type="button" class="btn ghost" data-release-program>解除专业归属</button></div>');
    }
    draw();
    cohort.addEventListener('change', draw);
    form.addEventListener('submit', event => {
      event.preventDefault();
      submit(local, form, async () => {
        const input = Object.fromEntries(new FormData(form));
        const seen = data.subjects.find(c => c.courseId === input.courseId);
        try {
          await api('POST', base + '/curriculum', {...input, expectedRevision:seen.revision, expectedCode:seen.code});
        } catch (error) {
          if (error.error !== 'OFFERING_CHANGED' || !ctx.active()) throw error;
          await curriculum(ctx, input.classId, seen);
          return null;
        }
        return '已加入班级必修清单';
      });
    });
    list.addEventListener('click', async event => {
      const id = cohort.value;
      if (event.target.closest('[data-release-program]')) {
        const c = data.classes.find(c => c.id === id);
        if (!await confirmAction('解除 ' + c.name + ' 的专业归属“' + c.major + '”？学生、成绩和必修要求仍会保留。')) return;
        submit(local, list, async () => {
          const query = new URLSearchParams({faculty:c.faculty,major:c.major,year:c.year});
          await api('DELETE','/api/campus/programs/'+encodeURIComponent(id)+'?'+query);
          return '已解除专业归属';
        });
        return;
      }
      const b = event.target.closest('button[data-code]');
      if (!b || !await confirmAction('将 ' + b.dataset.code + ' 从本班必修清单移除？已有成绩将保留。')) return;
      submit(local, list, async () => {
        await api('POST', base + '/curriculum/remove', {classId:id, code:b.dataset.code});
        return '已移除必修要求';
      });
    });
  }

  function download(term, revision) {
    const safe = value => {
      const raw = String(value ?? '');
      const text = /^[\t\r\n]|^\s*[=+\-@＝＋－＠]/u.test(raw) ? "'" + raw : raw;
      return '"' + text.replaceAll('"', '""') + '"';
    };
    const rows = [['学期','版本','学号','姓名','代码','课程','学分','考核','次数','分数','绩点'],
      ...term.courses.map(c => [term.title,revision,term.student.sno,term.student.name,c.subjectCode,c.courseName,
        c.credits,label[c.state],c.attempts,c.score,c.points])];
    const file = new Blob(['\uFEFF' + rows.map(r => r.map(safe).join(',')).join('\r\n')], {type:'text/csv;charset=utf-8'});
    const link = document.createElement('a');
    link.href = URL.createObjectURL(file);
    link.download = '学期成绩单-' + revision + '.csv';
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  }

  function courseChanges(before, after) {
    // An archived line contains the subject code and class, but no internal course ID.
    // Never merge parallel classes just because they share a display name.
    const index=rows=>{
      const occurrences=new Map();
      return new Map(rows.map(c=>{
        const pair=JSON.stringify([c.subjectCode,c.className]);
        const n=occurrences.get(pair)||0;
        occurrences.set(pair,n+1);
        return [pair+'#'+n,c];
      }));
    };
    const old=index(before.courses), next=index(after.courses);
    const changes=[];
    for (const id of new Set([...old.keys(),...next.keys()])) {
      const a=old.get(id), b=next.get(id);
      const fields=[];
      if (!a || !b) fields.push(!a?'新增课程':'此版本未列出');
      else {
        for (const [key,title,fmt] of [['score','分数',num],['credits','学分',num],
            ['attempts','有效考次',n=>'第 '+n+' 次'],['state','考核',s=>label[s]||s]]) {
          if (a[key]!==b[key]) fields.push(title+' '+fmt(a[key])+' → '+fmt(b[key]));
        }
      }
      if (fields.length) changes.push({course:b||a,fields});
    }
    return changes;
  }

  async function transcript(ctx, selected, archived, previousBaseline) {
    const {root, api, esc:e} = ctx;
    const {student, terms, versions, progress:p} = await api('GET', base + '/transcript');
    if (!ctx.active()) return;
    const activeTerms = new Map(terms.map(t => [t.termId, t]));
    const periods = new Map(terms.map(t => [t.termId, t.title]));
    for (const {termId} of versions) {
      if (!periods.has(termId)) periods.set(termId, (termId === 'legacy' ? '历史课程' : termId) + '（仅存档）');
    }
    const current = periods.has(selected) ? selected : periods.keys().next().value;
    const exceptions = p.subjects.filter(c=>['ABSENT','DEFERRED'].includes(c.status));
    root.innerHTML = `<section class="edu-card rs-panel">
      <h2>学习进度</h2>
      <p>${e(student.className || '未分班')}${student.major ? ' · ' + e(student.major) + ' ' + e(student.entryYear) + ' 级' : ''}</p>
      <div class="rs-metrics">
        <div><small>已获学分 / 计划学分</small><strong>${num(p.earned)} / ${num(p.planned)}</strong>${Ink.gauge(p.earned,p.planned)}</div>
        <div><small>通过课程加权绩点</small><strong>${p.gpa == null ? '—' : Number(p.gpa).toFixed(2)}</strong></div>
        <div><small>待完成课程</small><strong>${p.subjects.filter(c => c.status !== 'PASSED').length}</strong></div>
      </div>
      ${exceptions.length ? `<section class="rs-exceptions">
        <b>已登记的考试状态</b>
        ${exceptions.map(c=>`<div><strong>${label[c.status]}</strong><span>${e(c.courseName)} · ${e(c.code)}<small>${e(c.termTitle)} · 暂未取得 ${num(c.credits)} 学分</small></span></div>`).join('')}
        <p>缺考和缓考不按零分计算。如需核对，请把课程代码和学期告知任课教师。后续考次获批后，这里会显示有效成绩。</p>
        <a href="#/campus/attempts">查看考次与有效成绩</a></section>` : ''}
      <details><summary>查看课程依据与计算规则</summary>
        <p>计划包括本班必修课和本人已选的学期开课。相同代码取最近一次通过的开课，仅计一次学分。没有通过记录时展示最近一次已公布分数或考试状态。尚未选修则采用必修清单学分。历史课程暂不计入。</p>
        <p>60 分及以上通过。示例绩点按分数除以 10 后减 5 计算，上限 4，未通过记 0。加权平均只使用通过课程，以其学分为权重。</p>
        ${p.subjects.length ? table(['课程','依据','学期','已获 / 计划学分','成绩','状态'], p.subjects.map(c =>
        `<tr><td>${e(c.courseName)}<small>${e(c.code)}</small></td><td>${p.requiredCodes.includes(c.code.toUpperCase()) ? '班级必修' : '已选课程'}</td>
          <td>${e(c.termTitle || '—')}</td><td>${num(c.earned)} / ${num(c.credits)}</td><td>${num(c.score)}</td><td>${c.status === 'PENDING' ? '待取得成绩' : label[c.status]}</td></tr>`))
          : empty('暂无有学分的开课或必修要求。')}
      </details></section>
      ${!current ? empty('暂无已公布的学期成绩。') : `<section class="edu-card rs-panel">
      <div class="edu-toolbar"><select class="input" aria-label="成绩单学期" data-term>
        ${[...periods].map(([id, title]) => option(e(id),e(title),id === current)).join('')}</select>
        <select class="input" aria-label="成绩单版本" data-version></select>
        <button class="btn" data-save>保存当前版本</button>
        <button class="btn" data-export>导出 CSV</button><button class="btn primary" data-print>打印成绩单</button>
      </div>
      <p>更正生效前后自动留档，相同内容复用已有版本。仅导出所选学期、所选版本的公布记录。</p>
      <div class="rs-compare" hidden>
        <label>对照版本<select class="input" data-baseline></select></label>
        <div role="status" data-changes></div>
      </div>
      <div class="rs-paper"></div></section>`}`;
    if (!current) return;
    const period = root.querySelector('[data-term]');
    const revision = root.querySelector('[data-version]');
    const paper = root.querySelector('.rs-paper');
    const save = root.querySelector('[data-save]');
    const print = root.querySelector('[data-print]');
    const csv = root.querySelector('[data-export]');
    const compare=root.querySelector('.rs-compare');
    const baseline=compare.querySelector('[data-baseline]');
    const changes=compare.querySelector('[data-changes]');
    const read=(id,rev)=>rev ? api('GET',base+'/transcript/'+encodeURIComponent(id)+'/'+rev) : activeTerms.get(id);
    const caption=rev=>rev?'存档 V'+rev:'当前成绩';
    let compareToken=0, lastShown;
    async function compareVersions() {
      const token=++compareToken;
      paper.querySelectorAll('.rs-changed').forEach(row=>row.classList.remove('rs-changed'));
      changes.replaceChildren();
      if (!visible || baseline.value==='off') return;
      const rev=baseline.value;
      changes.textContent='正在核对版本…';
      try {
        const source=await read(period.value,rev);
        if (!ctx.active() || token!==compareToken) return;
        const diff=courseChanges(source,visible);
        changes.innerHTML=`<strong>${e(caption(rev))} → ${e(title)} · ${diff.length?diff.length+' 门有变化':'成绩与学分无变化'}</strong>`+
          diff.map(({course:c,fields})=>`<p>${e(c.courseName)} · ${e(c.subjectCode)} · ${e(c.className)}<br>${e(fields.join('，'))}</p>`).join('');
        const rows=new Map(visible.courses.map((c,i)=>[c,i]));
        const lines=paper.querySelectorAll('tbody tr');
        if (diff.length) Ink.cue(changes,[{opacity:.55},{opacity:1}],245,'version');
        for (const {course} of diff) {
          const row=lines[rows.get(course)];
          row?.classList.add('rs-changed');
          if (row && row.getBoundingClientRect().top<innerHeight) Ink.cue(row,[{opacity:.5},{opacity:1}],245,'version');
        }
      } catch (error) {
        if (ctx.active() && token===compareToken) changes.textContent='对照读取失败，请重新选择版本。'+error.message;
      }
    }
    baseline.onchange=compareVersions;
    let visible = null, title = '', request = 0;
    async function show() {
      const token = ++request;
      const id = period.value;
      const rev = revision.value;
      ++compareToken;
      compare.hidden=true;
      changes.replaceChildren();
      print.disabled = csv.disabled = true;
      save.disabled = !!rev || !activeTerms.has(id);
      visible = null;
      paper.replaceChildren();
      try {
        const term = await read(id,rev);
        if (!ctx.active() || token !== request) return;
        title = caption(rev);
        visible = term;
        paper.innerHTML = `<article class="transcript rs-print"><header>
          <small>学序 FOLIO · ${e(title)}</small>
          <h1>${e(term.title)}成绩单</h1><p>${e(term.student.name)} · ${e(term.student.sno)} · ${e(term.student.className || '未分班')}</p>
          </header>
          ${table(['课程','学分','有效成绩','考核','绩点'],term.courses.map(c =>
            `<tr><th scope="row">${e(c.courseName)}<small>${e(c.subjectCode)} · ${e(c.className)}</small></th>
              <td>${num(c.credits)}</td><td class="score-num">${num(c.score)}</td>
              <td>${label[c.state]} · 第 ${c.attempts} 次</td><td>${c.points == null ? '—' : Number(c.points).toFixed(2)}</td></tr>`))}
          <footer><span>仅含已公布的分数和考试状态</span><span>60 分及以上通过</span></footer></article>`;
        print.disabled = csv.disabled = false;
        const choices=Array.from(revision.options).filter(o=>o.value!==rev);
        compare.hidden=!choices.length;
        baseline.replaceChildren(new Option('不对照','off'),...choices.map(o=>new Option(o.text,o.value)));
        if (lastShown?.id===id && lastShown.rev!==rev) baseline.value=lastShown.rev;
        else if (!lastShown && id===selected && choices.some(o=>o.value===previousBaseline)) baseline.value=previousBaseline;
        lastShown={id,rev};
        await compareVersions();
      } catch (error) {
        if (ctx.active() && token === request) ctx.toast(error.message, true);
      }
    }
    function versionsForTerm(initial) {
      revision.innerHTML = (activeTerms.has(period.value) ? option('', '当前成绩') : '') + versions.filter(v => v.termId === period.value)
        .map(v => option(v.revision,'存档 V' + v.revision + ' · ' + e(time(v.createdAt)))).join('');
      if (initial && period.value === selected && Array.from(revision.options).some(o => o.value === initial)) {
        revision.value = initial;
      }
      return show();
    }
    period.addEventListener('change', () => versionsForTerm());
    revision.addEventListener('change', show);
    print.addEventListener('click', () => { if (visible) window.print(); });
    csv.addEventListener('click', () => { if (visible) download(visible, title); });
    save.addEventListener('click', () => {
      const id = period.value;
      if (!activeTerms.has(id) || revision.value) return;
      submit({...ctx, reload:() => transcript(ctx,id)}, save.parentElement, async () => {
        const data = await api('POST', base + '/transcript/' + encodeURIComponent(id));
        return '成绩单已留档 V' + data.revision;
      });
    });
    await versionsForTerm(archived);
  }

  window.ResultsUI = {
    dirty: () => dirtyChecks.get(document.getElementById('campus-view'))?.() ?? false,
    busy: () => !!writes.get(document.getElementById('campus-view')),
    async render(ctx, selected, report, snapshot) {
      if (!ctx.active()) return;
      if (ctx.tab === 'weights') return renderWeights(ctx, selected);
      if (ctx.tab === 'transcript') return ctx.role === 'ADMIN' ? curriculum(ctx) : transcript(ctx, report?.term, report?.revision, report?.baseline);
      return records(ctx, snapshot);
    }
  };
})();
