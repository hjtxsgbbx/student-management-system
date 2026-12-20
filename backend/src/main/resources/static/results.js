/* 成绩复核、分项与学期成绩单。所有操作都由服务器重新核验成绩单和身份。 */
(() => {
  'use strict';
  const base = '/api/results';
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
    `<input class="input rs-score" type="number" min="0" max="100" step="${step}" name="${name}"
       aria-label="${title}" value="${value ?? ''}" ${required ? 'required' : ''}>`;

  async function submit(ctx, form, fn, resolved = null) {
    if (form.dataset.busy || !ctx.active()) return;
    form.dataset.busy = 'true';
    const buttons = [...form.querySelectorAll('button')];
    buttons.forEach(b => { b.disabled = true; });
    try {
      const message = await fn();
      if (message === null || !ctx.active()) return;
      ctx.toast(message);
      return await ctx.reload(resolved);
    } catch (error) {
      if (ctx.active()) ctx.toast(error.message, true);
    } finally {
      delete form.dataset.busy;
      buttons.forEach(b => { b.disabled = false; });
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

  function impactPanel(preview, esc) {
    const {before, after, version} = preview;
    const stateLabel = s => s === 'PENDING' ? '待取得成绩' : label[s];
    const tile = (item, next) => `<div ${next?'data-after':'data-before'}>
      <small>${next?'获批后':'当前'} · ${stateLabel(item.status)}</small>
      <strong>${num(item.earned)} 学分</strong>
      <span>课程绩点 ${item.points == null?'—':Number(item.points).toFixed(2)}</span>
      <small>${esc(item.termTitle || '暂无计分记录')}${item.score == null?'':' · '+num(item.score)+' 分'}</small></div>`;
    const heading = `<div class="rs-impact-title"><b>本门课程的学分变化</b><span>班级成绩册 V${version} 至 V${version+1}</span></div>`;
    if (before.status === 'HISTORY') return heading+'<p>这门历史课程未设置学分，变更不影响学习进度。</p>';
    const delta = after.earned-before.earned;
    const message = delta===0?'已获学分不变':`已获学分${delta>0?'增加':'减少'} ${num(Math.abs(delta))}`;
    return heading + `<div class="rs-effects">${tile(before,false)}${tile(after,true)}</div>
      <small>${message}。同代码只计一次，优先采用最近一次通过的开课。</small>`;
  }

  function watchDecisions(ctx, host) {
    const previews = new WeakMap();
    async function load(form) {
      const panel = form.querySelector('.rs-impact');
      if (panel.hasAttribute('aria-busy') || form.dataset.busy) return;
      const approve = form.querySelector('[value=approve]');
      approve.disabled = true;
      previews.delete(form);
      panel.setAttribute('aria-busy','true');
      panel.textContent = '正在核对同代码课程的学分…';
      try {
        const preview = await ctx.api('GET',base+'/changes/'+encodeURIComponent(form.dataset.id)+'/impact');
        if (!ctx.active() || !form.isConnected || form.dataset.busy) return;
        panel.innerHTML = impactPanel(preview,ctx.esc);
        previews.set(form,preview);
        approve.disabled = false;
      } catch (error) {
        if (ctx.active() && form.isConnected) {
          panel.innerHTML = `<span>${ctx.esc(error.message || '暂时无法核对学分')}</span>
            <button type="button" class="btn ghost">重试预览</button>`;
          panel.querySelector('button').onclick = ()=>load(form);
        }
      } finally {
        panel.removeAttribute('aria-busy');
      }
    }
    host.addEventListener('toggle',event=>{
      if (!event.target.open) return;
      const form = event.target.querySelector('[data-action=decide]');
      if (form) load(form);
    },true);
    return {previews,load};
  }

  async function records(ctx) {
    const {root, esc: e, role, api} = ctx;
    const {grades, reviews, changes} = await api('GET', base + '/records');
    if (!ctx.active()) return;
    const attempts = ctx.tab === 'attempts';
    const admin = role === 'ADMIN', teacher = role === 'TEACHER', student = role === 'STUDENT';
    const questions = byGrade(reviews), allChanges = byGrade(changes);
    const belongs = change => attempts === ['MAKEUP', 'RETAKE', 'DEFERRED_EXAM'].includes(change.kind);
    const params = new URLSearchParams(location.hash.split('?')[1]);
    const scope = admin && params.get('termId');
    const termId = scope === 'unassigned' ? 'legacy' : scope;
    const details = grades.filter(g => !termId || g.termId === termId).map(g => {
      const review = attempts ? [] : questions.get(key(g)) || [];
      const history = allChanges.get(key(g)) || [];
      const events = history.filter(belongs);
      const open = review.find(r => !r.reply);
      const pending = history.find(r => r.status === 'PENDING');
      const eligible = g.score == null ? ['ABSENT', 'DEFERRED'].includes(g.parts?.examState)
        ? [g.parts.examState === 'DEFERRED' ? 'DEFERRED_EXAM' : 'MAKEUP'] : ['SUPPLEMENT'] : g.score < 60 ? ['MAKEUP', 'RETAKE', 'CORRECTION'] : ['CORRECTION'];
      const options = eligible.filter(kind => belongs({kind}));
      const actionable = (admin && pending && belongs(pending)) || (teacher && (open || options.includes('SUPPLEMENT')));
      return {g, review, history, events, open, pending, options, actionable};
    }).sort((a, b) => Number(!!b.actionable) - Number(!!a.actionable));
    if (!details.length) {
      root.innerHTML = empty('暂无已公布的成绩记录。') +
        (termId ? `<a href="#/campus/${ctx.tab}">查看全部学期</a>` : '');
      return;
    }
    root.innerHTML = `<section class="edu-card rs-panel">
      <h2>${attempts ? '考次与有效成绩' : '成绩复核与变更'}</h2>
      ${termId ? `<p>${e(details[0].g.termTitle)} · <a href="#/campus/${ctx.tab}">查看全部学期</a></p>` : ''}
      <p>${attempts ? '缺考、缓考不计零分。未通过可补考或重修，缺考可补考。缓考核分按首次考试记载。以最近一次获批的成绩为准。'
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
    const decisions = admin ? watchDecisions(ctx, host) : null;
    const search = root.querySelector('input[type=search]');
    const filter = root.querySelector('select');
    if (admin && params.get('status')==='todo') filter.value='todo';
    function recordHtml({g, review, history, events, open, pending, options}, i) {
      const missed = ['ABSENT', 'DEFERRED'].includes(g.parts?.examState);
      const recorded = history.filter(d => d.status === 'APPROVED').reverse();
      const original = recorded.length ? recorded[0].original : g.score;
      const notice = pending && belongs(pending) ? '待审批' : open ? '待答复'
        : review.length ? '已答复' : events.length ? label[events[0].status] : '';
      const action = student && !attempts && !open && g.score != null
        ? `<form class="edu-form" data-action="ask">${editor('question','请说明需要复核的项目')}${button('提交复核')}</form>`
        : teacher && options.length && !pending ? `<form class="edu-form" data-action="propose">
            <div class="edu-toolbar"><label><span>申请类型</span><select class="input" name="kind">
              ${options.map(k => option(k, label[k])).join('')}</select></label>
              <label><span>申请分数</span>${scoreField('score', '申请分数', '', true)}</label></div>
            ${editor('reason','变更依据')}${button('提交教务审批')}</form>` : '';
      return `<details class="rs-record" ${admin?'name="decision"':''} data-index="${i}">
        <summary><span><strong>${e(courseLabel(g))}</strong>
        <small>${e(g.subjectCode)} · ${e(g.termTitle)}${student ? '' : ' · ' + e(g.className)}</small></span>
        ${student ? '' : `<span>${e(g.studentName)}<small>${e(g.sno)}</small></span>`}
        ${notice ? `<span class="edu-tag">${notice}</span>` : ''}
        <strong class="rs-value">${state(g)}</strong></summary>
        <div class="rs-detail">
          ${admin?`<button type="button" class="btn ghost" data-back>返回名单</button>
            <h3>${e(g.studentName)} · ${e(courseLabel(g))}</h3><small>${e(g.sno)} · ${e(g.className)} · ${e(g.termTitle)}</small>`:''}
          <p>当前有效成绩　<strong>${state(g)}</strong>　班级成绩册 V${g.version}</p>
          ${student && missed && g.score==null ? '<p class="rs-guide">如需核对考试状态，请将课程代码和学期告知任课教师。分数公布后可在线申请成绩复核。</p>' : ''}
          ${attempts ? `<ol class="rs-trail"><li>首次记录 <b>${original == null ? (missed ? label[g.parts.examState] : '缺分') : num(original)}</b></li>
              ${recorded.filter(belongs).map((r, n) => `<li>第 ${n+(recorded.some(c=>c.kind==="DEFERRED_EXAM")?1:2)} 次 · ${label[r.kind]} <b>${num(r.proposed)}</b></li>`).join('')}</ol>` : ''}
          ${review.map(r => `<div class="rs-entry">
            <small>复核时 ${num(r.original)} 分 · ${e(time(r.requestedAt))}</small><p>${e(r.question)}</p>
            ${r.reply ? `<small>教师答复 · ${e(time(r.repliedAt))}</small><p>${e(r.reply)}</p>`
              : teacher ? `<form class="edu-form" data-action="reply" data-id="${e(r.id)}">
                ${editor('reply','复核答复')}${button('答复学生')}</form>` : '<span class="edu-tag">等待教师答复</span>'}
            </div>`).join('')}
          ${events.map(d => `<div class="rs-entry">
            <strong>${label[d.kind]} · ${label[d.status]}　${d.original == null ? (missed ? label[g.parts.examState] : '缺分') : num(d.original)} 调整为 ${num(d.proposed)}</strong>
            <small>${e(time(d.requestedAt))}${student ? '' : ' · 申请人 ' + e(d.requestedBy)}</small>
            <p>${e(d.reason)}</p>
            ${d.decision ? `<small>${e(time(d.decidedAt))}${student ? '' : ' · 审批人 ' + e(d.decidedBy)}
              ${d.appliedVersion ? ' · 生效版本 ' + d.appliedVersion : ''}</small><p>批复　${e(d.decision)}</p>`
              : admin ? `<form class="edu-form" data-action="decide" data-id="${e(d.id)}">
                  <section class="rs-impact" aria-live="polite" aria-label="审批影响"></section>
                  ${editor('decision','审批意见')}<div class="edu-toolbar">
                  <button class="btn primary" type="submit" value="approve" disabled>批准并生效</button>
                  <button class="btn ghost" type="submit" value="reject">驳回</button></div></form>` : ''}
            </div>`).join('')}
          ${pending && !belongs(pending) ? '<p>这条成绩已有其他变更待审批。</p>' : ''}
          ${action}
        </div></details>`;
    }
    // Only mount a page of forms. Keep visited records by original index so
    // changing a page or filter never assigns an unsent reply to another row.
    const records = new Map();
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
    const body = root.closest('.body');
    function rows(page = 1, focus = -1) {
      const query = search.value.trim().toLowerCase();
      const matches = indexes.filter(i => {
        const {g, events, review, actionable} = details[i];
        const match = !query || [g.subjectCode, courseLabel(g), g.studentName, g.className, g.sno]
          .some(value => value?.toLowerCase().includes(query));
        const missed = attempts && ['ABSENT', 'DEFERRED'].includes(g.parts?.examState);
        return match && (filter.value !== 'todo' || actionable)
          && (filter.value !== 'case' || events.length || review.length || missed);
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
    const target = admin && params.get('sheet') && params.get('student');
    const course = student && params.get('course');
    const focus = target ? details.findIndex(({g})=>g.sheetId===params.get('sheet') && g.studentId===target)
      : course ? details.findIndex(d=>d.g.courseId===course) : -1;
    const selected = rows(1, focus);
    if (selected) {
      selected.open = true;
      selected.scrollIntoView({block:'nearest'});
    } else if (target) toast('该记录已更新，请重新核对。');
    if (admin) {
      pendingFilter.onclick = () => {
        filter.value = filter.value === 'todo' ? 'all' : 'todo';
        filter.dispatchEvent(new Event('change', {bubbles:true}));
      };
      let top = 0;
      host.onclick = event => {
        const record = event.target.closest('details');
        if (!record) return;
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
            if (record.open && record.isConnected) record.scrollIntoView({block:'start'});
          });
        }
      };
    }
    search.addEventListener('input', () => rows());
    filter.addEventListener('change', event => rows(event.detail?.page));
    host.addEventListener('submit', event => {
      event.preventDefault();
      const form = event.target;
      const {g} = details[Number(form.closest('details').dataset.index)];
      const {action, id} = form.dataset;
      const data = Object.fromEntries(new FormData(form));
      const target = {sheetId:g.sheetId, studentId:g.studentId, version:g.version};
      const approve = event.submitter?.value === 'approve';
      if (action === 'decide') {
        if (!event.submitter) return;
        if (approve) {
          if (!decisions.previews.has(form)) return;
          data.preview = decisions.previews.get(form);
        }
      }
      const listPosition = host.scrollTop;
      submit(ctx, form, async () => {
        switch (action) {
          case 'ask': await api('POST', base + '/reviews', {...target, ...data}); return '复核申请已提交';
          case 'reply': await api('POST', base + '/reviews/' + id + '/reply', data); return '答复已发送';
          case 'propose': await api('POST', base + '/changes', {...target, ...data, score:Number(data.score)}); return '已提交教务审批';
          case 'decide':
            try {
              await api('POST', base + '/changes/' + id + '/decision', {...data, approve});
            } catch (error) {
              decisions.previews.delete(form);
              throw error;
            }
            return approve ? '审批通过，成绩已更新' : '申请已驳回';
        }
      }, action === 'decide' ? g : null).then(updated=>{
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
        if (action==='decide' && form.isConnected && ctx.active() && !decisions.previews.has(form)) {
          form.querySelector('[value=approve]').disabled=true;
          decisions.load(form);
        }
      });
    });
  }

  const parts = [['practice','实训'], ['routine','平时'], ['exam','期末']];
  async function renderWeights(ctx, chosen, drafts = new Map()) {
    const {root, api, esc:e} = ctx;
    const grades = await api('GET', base + '/weights');
    if (!ctx.active()) return;
    const groups = new Map();
    grades.forEach(g => {
      if (!groups.has(g.sheetId)) groups.set(g.sheetId, []);
      groups.get(g.sheetId).push(g);
    });
    if (!groups.size) {
      root.innerHTML = empty(ctx.role === 'TEACHER' ? '请先为课程添加学生。' : '暂无已公布的成绩。');
      return;
    }
    root.innerHTML = `<section class="edu-card rs-panel">
      <div class="edu-toolbar"><h2>分项计分</h2><select class="input" aria-label="选择成绩单">
        <button type="button"><selectedcontent></selectedcontent></button>
        ${[...groups.values()].map(([g]) => option(e(g.sheetId),
        e(courseLabel(g) + ' · ' + g.termTitle + ' · ' + g.className + (g.status === 'DRAFT' ? ' · 草稿' : ' · 已公布')),
        g.sheetId === chosen)).join('')}</select></div>
      <div class="rs-sheet"></div></section>`;
    const select = root.querySelector('select');
    const host = root.querySelector('.rs-sheet');
    function renderSheet() {
      const rows = groups.get(select.value);
      const g = rows[0];
      const editable = g.status === 'DRAFT' && ctx.role === 'TEACHER';
      const weights = g.weights || {practice:0, routine:0, exam:100};
      if (!editable) {
        host.innerHTML = `<p>${g.weights ? '公布时分项方案 · 版本 ' + g.schemeVersion : '单项总分制'}
         　获批变更后的有效成绩另列。</p>` + table(['学生', ...parts.map(([k,t]) => t + ' ' + weights[k] + '%'), '正考状态', '有效成绩'],
          rows.map(r => `<tr><td>${e(r.studentName)}<small>${e(r.sno)}</small></td>
            ${parts.map(([k]) => `<td>${num(r.parts?.[k])}</td>`).join('')}
            <td>${label[r.parts?.examState] || '—'}</td><td><strong>${state(r)}</strong></td></tr>`));
        return;
      }
      host.innerHTML = `<form class="edu-form rs-draft">
        <p>权重合计须为 100%。有权重的分项都要填，零分有效，总分四舍五入到一位小数。缺考或缓考时请清空期末分。</p>
        ${!g.weights ? '<p>首次使用会把原草稿总分带入期末列。请核对后再暂存全班分项。</p>' : ''}
        <div class="edu-toolbar">
          ${parts.map(([key,title]) => `<label><span>${title}权重 %</span>${scoreField(key, title+'权重', weights[key], true, '1')}</label>`).join('')}
          <output class="edu-tag" aria-live="polite"></output>
        </div>
        ${table(['学生','考试状态','实训','平时','期末','预计总分'], rows.map(r => `<tr>
          <td>${e(r.studentName)}<small>${e(r.sno)}</small></td>
          <td><select class="input" aria-label="${e(r.studentName)}考试状态" name="examState">
          ${['REGULAR','ABSENT','DEFERRED'].map(k => option(k, label[k], r.parts?.examState === k)).join('')}</select></td>
          ${parts.map(([k,t]) => `<td>${scoreField(k, e(r.studentName)+t, !r.parts && k === 'exam' ? r.score : r.parts?.[k])}</td>`).join('')}
          <td><output></output></td></tr>`))}
        <div class="edu-toolbar">${button('暂存全班分项')}
        <button type="button" class="btn" data-publish disabled>公布本班成绩</button>
        <small>已存版本 ${g.version} · 暂存后核对无误再公布</small></div>
      </form>`;
      const form = host.querySelector('form');
      const publish = form.querySelector('[data-publish]');
      const inputs = [...form.querySelectorAll('.edu-toolbar input')];
      const total = form.querySelector('.edu-toolbar output');
      const fields = [...form.querySelectorAll('tbody tr')].map(tr => ({
        state:tr.querySelector('select'), scores:tr.querySelectorAll('input'), projected:tr.querySelector('output')
      }));
      function read(container) {
        return Object.fromEntries([...container].map(input => [input.name, input.value === '' ? null : Number(input.value)]));
      }
      function snapshot() {
        return {version:g.version, weights:read(inputs), rows:fields.map((field, i) => ({
          studentId:rows[i].studentId, examState:field.state.value, ...read(field.scores)
        }))};
      }
      const initial = JSON.stringify(snapshot());
      // Drafts live only in this view. Never apply one to a changed roster or version.
      const saved = drafts.get(g.sheetId);
      if (saved && saved.initial === initial) {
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
        const summary = validWeights ? '合计 ' + sum + '%' : '各项须填 0 至 100 的整数';
        if (total.textContent !== summary) total.textContent = summary;
        total.classList.toggle('is-balanced', sum === 100);
        total.style.setProperty('--amount', Math.max(0, Math.min(sum, 100)) + '%');
        inputs.forEach(input => input.style.setProperty('--weight', (input.validity.valid ? input.value : 0) + '%'));
        let complete = sum === 100;
        draft.rows.forEach((row,i) => {
          const missing = parts.some(([key]) => draft.weights[key] > 0 && row[key] == null);
          const exempt = row.examState !== 'REGULAR';
          if ((missing && !exempt) || (exempt && row.exam != null)) complete = false;
          const weighted = parts.reduce((n,[k]) => n + Math.round(row[k] * 10) * draft.weights[k], 0);
          const projected = exempt ? label[row.examState]
            : missing || sum !== 100 ? '待补齐' : num(Math.round(weighted / 100) / 10);
          // Keep the full-class validation, but leave unchanged outputs alone.
          if (fields[i].projected.textContent !== projected) fields[i].projected.textContent = projected;
        });
        const changed = initial !== JSON.stringify(draft);
        if (changed) drafts.set(g.sheetId, {initial, draft});
        else drafts.delete(g.sheetId);
        publish.disabled = !g.weights || !complete || changed;
      }
      recalc();
      form.addEventListener('input', recalc);
      async function saveSheet(write) {
        if (form.dataset.busy) return;
        const reload = () => {
          drafts.delete(g.sheetId);
          return renderWeights(ctx, g.sheetId, drafts);
        };
        select.disabled = true;
        form.inert = true;
        try {
          await submit({...ctx, reload}, form, write);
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

  async function transcript(ctx, selected, archived) {
    const {root, api, esc:e} = ctx;
    const {student, terms, versions, progress:p} = await api('GET', base + '/transcript');
    if (!ctx.active()) return;
    const current = terms.find(t => t.termId === selected) || terms[0];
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
        ${terms.map(t => option(e(t.termId),e(t.title),t === current)).join('')}</select>
        <select class="input" aria-label="成绩单版本" data-version></select>
        <button class="btn" data-save>保存当前版本</button>
        <button class="btn" data-export>导出 CSV</button><button class="btn primary" data-print>打印成绩单</button>
      </div>
      <p>更正生效前后自动留档，相同内容复用已有版本。仅导出所选学期、所选版本的公布记录。</p>
      <div class="rs-paper"></div></section>`}`;
    if (!current) return;
    const period = root.querySelector('[data-term]');
    const revision = root.querySelector('[data-version]');
    const paper = root.querySelector('.rs-paper');
    const save = root.querySelector('[data-save]');
    const print = root.querySelector('[data-print]');
    const csv = root.querySelector('[data-export]');
    let visible = null, title = '', request = 0;
    async function show() {
      const token = ++request;
      const id = period.value;
      const rev = revision.value;
      print.disabled = csv.disabled = true;
      save.disabled = !!rev;
      visible = null;
      paper.replaceChildren();
      try {
        const term = rev ? await api('GET', base + '/transcript/' + encodeURIComponent(id) + '/' + rev)
          : terms.find(t => t.termId === id);
        if (!ctx.active() || token !== request) return;
        title = rev ? '存档 V' + rev : '当前成绩';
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
      } catch (error) {
        if (ctx.active() && token === request) ctx.toast(error.message, true);
      }
    }
    function versionsForTerm(initial) {
      revision.innerHTML = option('', '当前成绩') + versions.filter(v => v.termId === period.value)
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
      submit({...ctx, reload:() => transcript(ctx,id)}, save.parentElement, async () => {
        const data = await api('POST', base + '/transcript/' + encodeURIComponent(id));
        return '成绩单已留档 V' + data.revision;
      });
    });
    await versionsForTerm(archived);
  }

  window.ResultsUI = {
    async render(ctx, selected, report) {
      if (!ctx.active()) return;
      if (ctx.tab === 'weights') return renderWeights(ctx, selected);
      if (ctx.tab === 'transcript') return ctx.role === 'ADMIN' ? curriculum(ctx) : transcript(ctx, report?.term, report?.revision);
      return records(ctx);
    }
  };
})();
