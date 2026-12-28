/* Each render owns its listeners and requests. Replacing the mount discards all transient form state. */
window.ScheduleUI = (() => {
  const BASE = '/api/schedule';
  const labels = {UNMARKED:'未点名', PRESENT:'出勤', ABSENT:'缺勤', LEAVE:'已准假'};
  const leaveLabels = {PENDING:'待审批', APPROVED:'已批准', REJECTED:'已驳回'};
  const dateText = date => date + ' 周' + '日一二三四五六'[new Date(date+'T12:00:00Z').getUTCDay()];
  const span = s => s.start.slice(0,5) + '–' + s.end.slice(0,5);
  const shifted = (date, days) => {
    const d = new Date(date+'T12:00:00Z');
    d.setUTCDate(d.getUTCDate()+days);
    return d.toISOString().slice(0,10);
  };
  const table = (headers, rows) => `<div class="edu-table-wrap" role="region" aria-label="${headers[0]}列表" tabindex="0"><table><thead><tr>${headers.map(h=>`<th scope="col">${h}</th>`).join('')}</tr></thead><tbody>${rows}</tbody></table></div>`;
  const empty = message => `<div class="edu-empty">${message}</div>`;
  const tag = text => `<span class="edu-tag">${text}</span>`;
  const seatLimit = c => Math.min(c.capacity,c.roomLimit ?? c.capacity);
  const remainingSeats = c => Math.max(0,seatLimit(c)-c.enrolled);

  const minutes = text => Number(text.slice(0,2))*60 + Number(text.slice(3,5));
  const shiftText = diff => diff ? `${diff>0?'推后':'提前'} ${Math.abs(diff)} 分钟` : '时间不变';
  const weeklyRows = (slot, weeks) => Array.from({length:weeks}, (_,i)=>({...slot,date:shifted(slot.date,i*7)}));

  function comparison(slot, items, esc, adopted = false) {
    const all = [slot, ...items];
    const low = Math.min(...all.map(s=>minutes(s.start)));
    const high = Math.max(...all.map(s=>minutes(s.end)));
    const percent = amount => (amount * 100 / (high-low)).toFixed(3) + '%';
    const width = percent(minutes(slot.end)-minutes(slot.start));
    return all.map((item,i)=>`<div class="slot-track">
        <span>${!i ? '原安排' : adopted ? '已回填' : '方案 ' + i}</span>
        <div><i style="left:${percent(minutes(item.start)-low)};width:${width}"></i></div>
        <span>${esc(span(item))}</span>
      </div>`).join('');
  }

  // Both tracks use one time scale. Animate the actual block from the original
  // track, leaving the original outline in place for comparison.
  function moveSlot(from, to) {
    const start = from.querySelector('i').getBoundingClientRect();
    const block = to.querySelector('i');
    const end = block.getBoundingClientRect();
    const viewport = block.closest('.body')?.getBoundingClientRect();
    if (start.top < Math.max(0, viewport?.top ?? 0) ||
        end.bottom > Math.min(innerHeight, viewport?.bottom ?? innerHeight)) return;
    Ink.cue(block, [
      {translate:`${start.x-end.x}px ${start.y-end.y}px`,opacity:.6},
      {translate:'0px 0px',opacity:1}
    ],320,'slot');
  }

  function coverage(items) {
    if (items.length < 2) return '仅此一个可行时段';
    const duration = minutes(items[0].end) - minutes(items[0].start);
    const times = items.map(s=>s.shiftMinutes).sort((a,b)=>a-b);
    const overlap = times.slice(1).reduce((sum,t,i)=>sum+Math.max(0,duration-(t-times[i])),0);
    return overlap ? `重复覆盖 ${overlap} 分钟` : '时段互不重叠';
  }

  function roomTimeline(host, plan, slot, original, esc, apply) {
    const windows = plan.roomTimeline;
    if (!windows?.length) return;
    const expired = w => plan.approvalRequired && (slot.date < plan.today ||
      (slot.date === plan.today && w.start.slice(0,5) <= plan.localTime.slice(0,5)));
    const free = windows.filter(w=>!expired(w) && !w.conflictWeeks.length).length;
    host.innerHTML = `<details data-timeline>
      <summary>原教室常规时段 · ${esc(original.name)} · ${free} / ${windows.length} 可用</summary>
      <p>选择起点查看整段时间和冲突日期。每格相隔 15 分钟，保留原时长。</p>
      <div class="room-grid" role="group" aria-label="原教室可选起点">${windows.map(w=>{
        const n = w.conflictWeeks.length;
        const time = w.start.slice(0,5);
        const status = expired(w)?'已开始':n===0?'可用':n===1?`第 ${w.conflictWeeks[0]} 周冲突`:`共 ${n} 周冲突`;
        return `<button type="button" data-start="${esc(time)}" class="${n || expired(w)?'blocked':''}">
          <b>${esc(time)}</b><span>${esc(status)}</span></button>`;
      }).join('')}</div>
      <div class="slot-summary"><span role="status"></span>
        <button type="button" class="btn ghost" data-adopt>回填此时段</button></div>
    </details>`;
    const buttons = host.querySelectorAll('[data-start]');
    const adopt = host.querySelector('[data-adopt]');
    const message = host.querySelector('[role=status]');
    function select(w) {
      buttons.forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.start===w.start.slice(0,5))));
      const dates = w.conflictWeeks.map(i=>`第 ${i} 周（${shifted(slot.date,7*(i-1))}）`);
      message.textContent = span(w)+' · '+(expired(w)?'首周已开始，请另选时段。':dates.length ? dates.join('、')+' 有冲突' :
        plan.weeks===1?'当日可用':`连续 ${plan.weeks} 周均可用`);
      adopt.disabled = expired(w) || dates.length>0;
      adopt.onclick = adopt.disabled ? null : ()=>apply({...w,roomId:slot.roomId,roomName:original.name});
    }
    buttons.forEach((b,i)=>b.onclick=()=>select(windows[i]));
    select(windows.find(w=>w.start.slice(0,5)===slot.start.slice(0,5)));
  }

  function slotPicker(host, plan, slot, esc, apply) {
    const modes = {spread:'错开时段', choices:'少调时间', sameRoom:'原教室'};
    const explanations = {
      spread:'保留最近空档，再尽量错开其余方案。',
      choices:'优先调整最少的时间，同距离先看推后。',
      sameRoom:'只列原教室可用的最近空档。'
    };
    host.innerHTML = `<div class="slot-switch" role="group" aria-label="时段排序">
        ${Object.entries(modes).map(([id,name])=>`<button type="button" data-mode="${id}">${name}</button>`).join('')}
      </div><div class="slot-comparison"></div>`;
    const chart = host.querySelector('.slot-comparison');
    const tabs = host.querySelectorAll('[data-mode]');
    function show(mode) {
      tabs.forEach(b=>b.setAttribute('aria-pressed', String(b.dataset.mode===mode)));
      const items = plan[mode];
      if (!items.length) {
        chart.innerHTML = `<p>${plan.roomTooSmall?'原教室座位不足。':'原教室没有各周通用的常规时段。'}请切换其他策略查看可替代的教室。</p>`;
        return;
      }
      chart.innerHTML = `<div class="slot-tip"><span>${explanations[mode]}</span>
        <strong class="slot-coverage">${coverage(items)}</strong></div>
        <div class="slot-plot" aria-hidden="true">${comparison(slot, items, esc)}</div>
        <div class="slot-options">${items.map((item,i)=>`<button type="button" data-slot="${i}">
          <span>方案 ${i+1} · ${shiftText(item.shiftMinutes)}</span>
          <strong>${esc(span(item))}</strong>
          <span>${item.roomId===slot.roomId?'原教室':'换教室'} · ${esc(item.roomName)} · ${item.capacity} 座</span>
          <b>采用</b></button>`).join('')}</div>`;
      const tracks = chart.querySelectorAll('.slot-track');
      const options = chart.querySelectorAll('[data-slot]');
      function highlight(i,animate=true) {
        if (tracks[i+1].classList.contains('is-active')) return;
        tracks.forEach((t,k)=>t.classList.toggle('is-active', k===i+1));
        options.forEach((b,k)=>b.classList.toggle('is-active', k===i));
        if (animate) moveSlot(tracks[0],tracks[i+1]);
      }
      options.forEach((b,i)=>{
        b.onpointerenter = b.onfocus = ()=>highlight(i);
        b.onclick = ()=>apply(items[i]);
      });
      highlight(0,false);
    }
    tabs.forEach(b=>b.onclick=()=>show(b.dataset.mode));
    show('spread');
  }

  // Restore the current student view on refresh. A different deep link owns its own selection.
  function rememberCalendar(app) {
    const shell = app.querySelector('.shell.scholar');
    if (shell?.dataset.route !== location.hash) return null;
    const dates = shell.querySelector('.sc-dates');
    const week = shell.querySelector('[data-week]');
    if (!week || !dates) return null;
    return {
      week: week.value,
      date: dates.querySelector('[aria-pressed=true]')?.dataset.date || '',
      page: Number(shell.querySelector('[data-list]')?.dataset.page) || 1,
      scroll: dates.scrollTop,
      focusedDate: dates.querySelector('button:focus')?.dataset.date
    };
  }

  async function render(ctx, previousOffering, calendar = null) {
    const {root, tab, role, api, esc, active, reload, toast} = ctx;
    const student = role === 'STUDENT';
    const exam = tab === 'exams';
    const params = new URLSearchParams(location.hash.split('?')[1]);
    const sessionId = params.get('session');
    const query = new URLSearchParams();
    for (const key of ['termId','q','page','size']) {
      if (params.get(key)) query.set(key,params.get(key));
    }
    const data = await api('GET', BASE + (tab === 'enroll' ? '/enroll' + (query.size ? '?' + query : '') : ''));
    if (!active()) return;
    const {today, courses, sessions, rooms} = data;
    // Use the school's wall clock even if the browser is in another time zone.
    let schoolTime, sampledAt;
    function updateClock(board) {
      if (!board.today || !board.localTime) return;
      schoolTime = Date.parse(board.today + 'T' + board.localTime + 'Z');
      sampledAt = performance.now();
    }
    updateClock(data);
    function upcoming(row) {
      if (!Number.isFinite(schoolTime)) return row.date > today;
      const startsAt = Date.parse(row.date + 'T' + row.start + 'Z');
      return startsAt > schoolTime + (performance.now() - sampledAt);
    }
    const courseMap = new Map(courses.map(c=>[c.courseId,c]));
    const roomMap = new Map(rooms?.map(r=>[r.roomId,r]));
    const course = id => courseMap.get(id);
    const room = id => roomMap.get(id);
    const roomLabel = r => r.name+' · '+r.capacity+' 座';
    const sectionName = c => c.name + ' · 班号 ' + c.sectionCode;
    const title = c => esc(c.code + ' · ' + c.name);
    const option = (value, label, selected) => `<option value="${esc(value)}" ${value===selected?'selected':''}>${esc(label)}</option>`;
    const mount = document.createElement('div');
    mount.className = 'sc-view';
    root.replaceChildren(mount);
    const live = () => active() && mount.isConnected;
    const find = selector => mount.querySelector(selector);
    const call = (method, path, body) => api(method, BASE + path, body);
    let busy = false;
    async function run(task) {
      if (busy || !live()) return;
      busy = true;
      mount.setAttribute('aria-busy','true');
      try {
        await task();
      } catch (error) {
        if (live()) {
          toast(error.message || '未完成操作，请刷新后重试', true);
          if (error.body?.conflicts) displayConflicts(error.body.conflicts);
        }
      } finally {
        busy = false;
        mount.removeAttribute('aria-busy');
      }
    }
    function done(message) {
      if (!live()) return;
      toast(message);
      reload();
    }
    if (tab === 'enroll') {
      const {terms,total,page,size} = data;
      const pages = Math.max(1,Math.ceil(total/size));
      const pager = pages > 1 ? `<nav aria-label="选课翻页" class="edu-toolbar">
        <button class="btn ghost" data-enroll-page="${page-1}" ${page<=1?'disabled':''}>上一页</button>
        <span>第 ${page} / ${pages} 页</span>
        <button class="btn ghost" data-enroll-page="${page+1}" ${page>=pages?'disabled':''}>下一页</button></nav>` : '';
      mount.innerHTML = `<section class="edu-card sc-catalog${student?' sc-student-catalog':''}">
        <div class="sc-head"><h2>${student?'开课列表':'开课与候补'} ${tag(esc(total)+' 个教学班')}</h2>${pager}</div>
        <form class="edu-form" data-catalog>
          <label><span>学期</span><select class="input" name="termId"><option value="">全部学期</option>
            ${terms.map(t=>option(t.termId,t.title,query.get('termId'))).join('')}</select></label>
          <label><span>关键词</span><input class="input" type="search" name="q" maxlength="100"
            placeholder="课程、教师或班号" value="${esc(query.get('q')||'')}"></label>
          <div class="edu-toolbar"><button class="btn primary" type="submit">查询</button>
            <button class="btn ghost" data-reset type="button">重置</button></div>
          <details class="sc-rules"><summary>选课规则</summary>
            <p>可按科目代码、名称、教师、班号或开课编号查询。同一学期同一科目只能选一个教学班。名额取课程容量和最小教室座位数中的较小值。</p>
            <p>选课期内有空位时按候补顺序递补。如遇时间冲突、班级失效或成绩已确认，系统会通知本人并顺延。</p>
            ${student ? '<p>开学所在周为第 1 周，每周一开始。提交时会重新核对课表、名额和候补顺序。换平行班无需先退课，成功后才会让出原班名额。超限或冲突申请获批后，仍须完成选课或换班。</p>' : ''}
          </details>
        </form>
        ${courses.length ? table(['课程 / 学期','安排','已选 / 名额','候补','操作'], courses.map(enrollmentRow).join('')) :
          empty(query.get('termId')||query.get('q')?'没有符合条件的教学班，请调整学期或关键词。':'暂无学期开课记录')}
        </section>`;
      if (previousOffering) {
        let current = course(previousOffering.courseId);
        if (!current) {
          // A rename can move the row off the current page or out of the active search.
          const filtered = await call('GET', '/enroll?courseId=' + encodeURIComponent(previousOffering.courseId));
          if (!live()) return;
          current = filtered.courses.find(c => c.courseId === previousOffering.courseId);
        }
        AcademicUI.showChange(find('.edu-card'), previousOffering, current);
      }
      const form = find('[data-catalog]');
      form.onsubmit = event => {
        event.preventDefault();
        if (busy) return;
        const next = new URLSearchParams(new FormData(form));
        next.set('q',next.get('q').trim());
        if (size!==20) next.set('size',size);
        ctx.navigate('enroll?'+next);
      };
      form.elements.termId.onchange = () => form.requestSubmit();
      find('[data-reset]').onclick = () => { if (!busy) ctx.navigate('enroll'); };
      mount.querySelectorAll('[data-enroll-page]').forEach(btn=>btn.onclick=()=>{
        if (busy) return;
        query.set('page',btn.dataset.enrollPage);
        ctx.navigate('enroll?'+query);
      });
      mount.querySelectorAll('[data-meetings]').forEach(details=>{
        const target = details.querySelector('[role=status]');
        let loading = false;
        details.ontoggle = async () => {
          if (!details.open || loading || !live()) return;
          loading = true;
          target.textContent = '正在读取安排…';
          try {
            const rows = await call('GET','/enroll/'+encodeURIComponent(details.dataset.meetings)+'/sessions');
            if (!live()) return;
            target.innerHTML = rows.map(s=>`<div class="sc-nowrap">${s.kind==='EXAM'?'考试':'上课'}
              ${esc(s.date+' '+span(s)+' '+s.roomName)}</div>`).join('') || '暂未安排';
            details.ontoggle = null;
          } catch (error) {
            if (live()) target.textContent = (error.message || '读取失败') + '，请收起后重试。';
          } finally {
            loading = false;
          }
        };
      });
      mount.addEventListener('click', e => {
        const btn = e.target.closest('[data-enroll]');
        if (!btn || busy) return;
        const action = btn.dataset.enroll;
        const courseId = btn.closest('[data-course]').dataset.course;
        const source = data.switchSources?.[courseId];
        if (action === 'drop') {
          confirmAction(btn, 'withdraw', '退课会撤销未点名课次的请假。', '确认退课', '保留');
          return;
        }
        if (action === 'switch') {
          compareSections(btn,source,course(courseId));
          return;
        }
        if (action === 'refresh') {
          run(() => refreshCourse(courseId));
          return;
        }
        const id = encodeURIComponent(courseId);
        const path = ['cancel','retry'].includes(action) ? '/waitlist/' : '/enroll/';
        const seen = course(courseId);
        const params = new URLSearchParams();
        if (['join','replace','withdraw','cancel'].includes(action)) {
          if (seen?.rosterVersion == null) return run(() => refreshCourse(courseId));
          params.set('expectedRosterVersion', seen.rosterVersion);
        }
        if (action === 'join' || action === 'replace') {
          params.set('expectedRevision', seen.revision);
          params.set('expectedCode', seen.code);
          params.set('expectedTeacherId', seen.teacherId);
        }
        if (action === 'replace') {
          if (source?.rosterVersion == null) return run(() => refreshCourse(courseId));
          params.set('expectedSourceRosterVersion', source.rosterVersion);
          params.set('replaceCourseId', source.courseId);
          params.set('expectedSourceTeacherId', source.sourceTeacherId);
          params.set('expectedTargetTeacherId', source.targetTeacherId);
        }
        const suffix = params.size ? '?' + params : '';
        run(async () => {
          let switchOrigin;
          try {
            const result = await call(['withdraw','cancel'].includes(action) ? 'DELETE' : 'POST', path+id+suffix);
            if (!live()) return;
            if (result.status==='SWITCHED') {
              switchOrigin = btn.parentElement.querySelector('.sc-switch .edu-tag')?.getBoundingClientRect();
            }
            toast({CANCELLED:'已取消候补',WITHDRAWN:'已退课',ENROLLED:'已选入课程',WAITING:'已加入候补',
              SWITCHED:'换班成功，已加入 '+sectionLabel(course(courseId)),
              CHECKED:'已核对候补，递补 '+result.promoted+' 人'}[result.status]);
          } catch (error) {
            if (live() && ['ROSTER_CHANGED','WAITLIST_CHANGED'].includes(error.error)) {
              toast(error.message, true);
              return refreshCourse(courseId);
            }
            if (!['replace','join'].includes(action) || ![404,409].includes(error.status)) throw error;
            if (live() && error.error === 'OFFERING_CHANGED') return reload({previousOffering:seen});
            if (live()) toast((action==='replace'?'换班':'选课')+'未完成，'+error.message, true);
          }
          await refreshCourse(courseId,switchOrigin);
        });
      });
      return;
    }

    async function refreshCourse(courseId,switchOrigin) {
      if (!live()) return;
      const top = mount.closest('.body').scrollTop;
      const updated = await reload();
      if (!updated?.isConnected) return;
      updated.closest('.body').scrollTop = top;
      const row = [...updated.querySelectorAll('[data-course]')].find(el=>el.dataset.course===courseId);
      if (!row) return;
      row.classList.add('updated-seats');
      row.tabIndex = -1;
      row.focus({preventScroll:true});
      const stamp = row.querySelector('[data-joined] .edu-tag');
      if (!switchOrigin || !stamp) return;
      stamp.scrollIntoView({block:'nearest',behavior:'instant'});
      const end = stamp.getBoundingClientRect();
      const visible = switchOrigin.bottom>0 && switchOrigin.top<innerHeight;
      const dx = visible ? switchOrigin.x-end.x : 0;
      const dy = visible ? switchOrigin.y-end.y : 16;
      Ink.cue(stamp,[
        {translate:`${dx}px ${dy}px`,opacity:.5},
        {translate:'0px 0px',scale:1.12,opacity:1,offset:.8},
        {translate:'0px 0px',scale:1,opacity:1}
      ],390,'switch');
    }
    function sectionLabel(c) {
      return c.teacher+' · 班号 '+c.sectionCode+'（'+c.courseId+'）';
    }
    async function compareSections(btn,source,target) {
      const affected = data.previews[target.courseId].affectedLeaves;
      const confirm = confirmAction(btn,'replace',
        `换班成功将撤销原班未点名课次的请假（当前 ${affected} 条）。失败保留原班名额和请假，不会新增候补。`,
        '确认换班','保留原班',true);
      const toolbar = confirm.parentElement;
      const panel = document.createElement('div');
      panel.className = 'sc-switch';
      panel.id = confirm.getAttribute('aria-describedby')+'-compare';
      confirm.setAttribute('aria-describedby',panel.id+' '+confirm.getAttribute('aria-describedby'));
      panel.setAttribute('role','status');
      toolbar.prepend(panel);
      const loadMeetings = c => c.sessionCount===0 ? [] :
        call('GET','/enroll/'+encodeURIComponent(c.courseId)+'/sessions');
      function section(c,rows,original) {
        const meeting = s => `<small>${s.kind==='EXAM'?'考试':'上课'} · ${esc(dateText(s.date))}<br>${esc(span(s)+' · '+s.roomName)}</small>`;
        return `<div><strong>${original?'原班 '+tag('已选'):'目标班'} · ${esc(c.teacher)}</strong>
          <small>班号 ${esc(c.sectionCode)} · 余 ${remainingSeats(c)} 席</small>
          ${rows.length ? meeting(rows[0]) : '<small>时间、教室暂未安排</small>'}
          ${rows.length>1 ? `<details><summary>其余 ${rows.length-1} 场</summary>${rows.slice(1).map(meeting).join('')}</details>` : ''}</div>`;
      }
      async function load() {
        panel.textContent = '正在核对两个班的名额和安排…';
        try {
          // The source can be outside the current search and page.
          const [current,oldTimes,newTimes] = await Promise.all([
            course(source.courseId) || call('GET','/enroll?courseId='+encodeURIComponent(source.courseId))
              .then(result=>result.courses.find(c=>c.courseId===source.courseId)),
            loadMeetings(source),loadMeetings(target)
          ]);
          if (!live() || !panel.isConnected) return;
          if (!current?.joined || current.teacherId!==source.sourceTeacherId || current.rosterVersion!==source.rosterVersion) {
            panel.textContent = '原班信息已变化，请重新核对。';
            confirm.dataset.enroll = 'refresh';
            confirm.textContent = '重新核对';
          } else {
            panel.innerHTML = section(current,oldTimes,true)+section(target,newTimes,false);
          }
          confirm.disabled = false;
          if (document.activeElement===document.body || toolbar.contains(document.activeElement)) confirm.focus();
        } catch (error) {
          if (!live() || !panel.isConnected) return;
          panel.innerHTML = `<span>${esc(error.message || '无法读取教学班安排')}。尚未换班。</span>
            <button type="button" class="btn ghost">重新读取</button>`;
          panel.querySelector('button').onclick = load;
        }
      }
      await load();
    }
    function confirmAction(btn, action, message, confirm, cancel, loading = false) {
      const toolbar = btn.parentElement;
      const original = [...toolbar.childNodes];
      const note = 'sc-confirm-'+btn.closest('tr').rowIndex;
      toolbar.innerHTML = `<small id="${note}">${esc(message)}</small>
        <button type="button" class="btn ${action==='withdraw'?'danger':'primary'}" data-enroll="${action}" aria-describedby="${note}">${confirm}</button>
        <button type="button" class="btn ghost">${cancel}</button>`;
      toolbar.lastElementChild.onclick = () => {
        if (busy) return;
        toolbar.replaceChildren(...original);
        btn.focus();
      };
      const actionButton = toolbar.querySelector('[data-enroll]');
      actionButton.disabled = loading;
      if (!loading) actionButton.focus();
      return actionButton;
    }
    function conflictPreview(preview, sessionCount) {
      if (!preview) return '';
      const rows = preview.conflicts;
      if (!rows.length) return sessionCount ? '<small>与已选课表无冲突</small>' : '<small>排定后需再核对</small>';
      const weeks = [...new Set(rows.map(r=>r.week))].join('、');
      const kind = value => value==='EXAM'?'考试':'上课';
      const detail = r => `<small>${esc(dateText(r.date)+' '+span(r))} · 本班${kind(r.kind)}与${esc(r.otherCode+' '+r.otherName)}的${kind(r.otherKind)}重叠</small>`;
      return `<small class="sc-warn"><b>第 ${esc(weeks)} 周冲突</b></small>${detail(rows[0])}` +
        (rows.length>1 ? `<details><summary>另有 ${rows.length-1} 处冲突</summary>${rows.slice(1).map(detail).join('')}</details>` : '');
    }
    function enrollmentRow(c, index) {
      const limit = seatLimit(c);
      const ended = c.endsOn < today;
      const early = c.addOpensOn && today < c.addOpensOn;
      const canAdd = !ended && !early && today<=c.addClosesOn;
      const canDrop = !ended && !early && today<=c.dropClosesOn;
      const remaining = remainingSeats(c);
      const seats = ended ? '学期已结束' : remaining ? '余 ' + remaining + ' 席' : '已满额';
      const source = !c.joined && data.switchSources?.[c.courseId];
      const canLeaveSource = !source || ((!source.addOpensOn || today >= source.addOpensOn) && today <= source.dropClosesOn);
      const preview = data.previews?.[c.courseId];
      const blocked = preview && (preview.blockedReason || (preview.conflicts.length && !(c.conflictAllowed && c.conflictApproved)));
      const action = (key, label) => `<button type="button" class="btn ${['join','switch'].includes(key)?'primary':'ghost'}" data-enroll="${key}"
        aria-describedby="sc-course-${index} sc-times-${index} sc-queue-${index}">${label}</button>`;
      let control = '';
      if (student) {
        if (c.preselectThrough && !ended) {
          control = '<a class="btn primary" href="#/campus/requests?view=draw">预选与抽签</a>';
        } else if (source && canAdd && !canLeaveSource) {
          control = today > source.dropClosesOn ? '<small>原班退课已截止</small>' : '<small>原班尚未开放退课</small>';
        } else if (blocked && canAdd) {
          control = action('refresh','重新核对');
        } else if (source && canAdd) {
          control = remaining ? action('switch','换到此班') : '<small>满额，暂不能换班</small>';
        } else if (c.joined && canDrop && !c.position) control = action('drop','退课');
        else if (!c.joined && canAdd && !c.position) control = action('join',remaining ? '选课' : '申请候补');
        const canRequest = !c.preselectThrough || (!source && today <= c.preselectThrough);
        if (canRequest && canAdd && canLeaveSource && !c.joined && preview?.conflicts.length &&
            !preview.blockedReason && c.conflictAllowed && !c.conflictApproved) {
          const args = new URLSearchParams({view:'apply',conflict:c.courseId,
            expectedRevision:c.revision,expectedCode:c.code});
          if (source) {
            args.set('replaceCourseId',source.courseId);
            if (source.rosterVersion!=null) args.set('expectedSourceRosterVersion',source.rosterVersion);
          }
          control += '<a href="#/campus/requests?'+esc(args.toString())+'">申请冲突选课</a>';
        }
        if (c.position) control += action('cancel','取消候补');
        if (c.blockedReason && !c.joined) control += action('cancel','撤销申请');
      } else if (canAdd && c.waiting > 0) control = action('retry','检查递补');
      if (ctx.role==='ADMIN' && c.canStartLottery)
        control += '<a href="#/campus/requests?view=draw&course='+encodeURIComponent(c.courseId)+'">预选与抽签</a>';
      const status = ended ? '' : early ? esc(c.addOpensOn)+' 开放' :
        c.joined && !canDrop ? '退课已截止' : !canAdd ? '选课已截止' : '';
      const times = c.sessionCount ? `<details data-meetings="${esc(c.courseId)}"><summary>查看 ${c.sessionCount} 场</summary>
        <div role="status"></div></details>` : '暂未安排';
      const ahead = c.position ? c.position - 1 : c.waiting;
      const queue = c.position ? `<small>我的位置 · 第 ${esc(c.position)} 位</small>` :
        preview?.estimatedPosition ? `<small>预计候补第 ${esc(preview.estimatedPosition)} 位${remaining?'，有空位将按序递补':''}</small>` : '';
      const personal = c.joined ? '已选' : c.position ? '候补第 '+c.position+' 位' :
        c.blockedReason ? '递补未成功' : source ? '已选平行班' : '未选';
      return `<tr data-course="${esc(c.courseId)}"><td id="sc-course-${index}"><b>${title(c)}</b>
        <div class="sc-seat-status" ${c.joined?'data-joined':''}>${student ? tag(esc(personal)) : ''}<span>${esc(seats)}</span></div>
        <small>${esc(c.term+' · '+c.teacher+' · '+c.credits+' 学分')}</small>
        <small>班号 ${esc(c.sectionCode)} · 开课编号 ${esc(c.courseId)}</small>
        ${source ? `<small>已选平行班 · ${esc(sectionLabel(source))}</small>` : ''}
        <small>选课截止 ${esc(c.addClosesOn)} · 退课截止 ${esc(c.dropClosesOn)}</small>
        ${c.blockedReason&&!c.joined ? `<small class="sc-warn">递补未成功，${esc(c.blockedReason)}。${canAdd&&!source?'请核对后重新申请，满员时会重新排到队尾。':''}</small>`:''}</td>
        <td id="sc-times-${index}">${times}${conflictPreview(preview,c.sessionCount)}
          ${student && c.conflictApproved && !c.joined && !c.position && canAdd && !c.preselectThrough ? '<small>冲突申请已获批，仍须完成选课或换班。</small>' : ''}
          ${preview?.blockedReason?`<small class="sc-warn">${esc(preview.blockedReason)}</small>`:''}</td>
        <td>${esc(c.enrolled+' / '+limit)}${Ink.gauge(c.enrolled,limit)}</td>
        <td id="sc-queue-${index}">${esc(c.waiting)} 人${queue}
          ${source && canAdd ? `<small>${ahead ? '前面有 '+esc(ahead)+' 人优先递补。':''}换班失败保留原席，不会新增候补。</small>
            ${preview.affectedLeaves?`<small class="sc-warn">成功后撤销原班 ${esc(preview.affectedLeaves)} 条请假</small>`:''}` : ''}</td>
        <td>${status?`<small>${status}</small>`:''}<div class="edu-toolbar">${control||(status?'':'—')}</div></td></tr>`;
    }

    const visible = sessions.filter(s => s.kind === (exam ? 'EXAM' : 'CLASS'));
    if (sessionId && !visible.some(s=>s.sessionId===sessionId)) {
      mount.innerHTML = `<section class="edu-card">${empty('该课次已调整或不在当前课表中。')}<button type="button" class="btn ghost">查看最新安排</button></section>`;
      find('button').onclick = () => ctx.navigate(tab);
      return;
    }
    if (tab === 'attendance') {
      if (!visible.length) {
        mount.innerHTML = `<section class="edu-card">${empty('暂无可点名的上课安排')}<button type="button" class="btn ghost">查看课表</button></section>`;
        find('button').onclick = () => ctx.navigate('timetable');
        return;
      }
      const next = visible.find(s=>s.sessionId===sessionId) || visible.find(s=>s.pending>0) || visible.find(s=>s.date>=today) || visible.at(-1);
      const lessonLabel = s => (s.pending ? '请假待审 '+s.pending+' · ' : '') +
        dateText(s.date)+' '+span(s)+' · '+sectionName(course(s.courseId))+' · '+course(s.courseId).teacher+' · '+room(s.roomId).name;
      mount.innerHTML = `<section class="edu-card">
        <label class="sc-select"><b>选择课次</b><select class="input">
          <button type="button"><selectedcontent></selectedcontent></button>
          ${visible.map(s=>option(s.sessionId,lessonLabel(s),next.sessionId)).join('')}</select></label>
        <div class="sc-lesson"></div>
        <div class="sc-draft-note" role="status"></div>
        <div class="reading-note" role="status" data-attendance-status></div>
        <div data-attendance-drafts></div>
        <div data-roster></div></section>`;
      const select = find('select');
      const area = find('[data-roster]');
      const notice = find('[data-attendance-status]');
      const held = find('[data-attendance-drafts]');
      // Never persist leave or correction reasons in browser storage. The drafts live only in this view.
      const drafts = new Map();
      const forLesson = () => [...drafts.values()].filter(d=>d.session===select.value);
      function describeDrafts() {
        const count = forLesson().length;
        find('.sc-draft-note').textContent = count ? `本课次有 ${count} 份理由未提交。切换课次后可返回继续，离开本页将丢失。` :
          drafts.size ? '其他课次有未提交的理由，离开本页将丢失。' : '';
      }
      function draftKey(session,form) {
        return JSON.stringify([session,form.dataset.student,form.dataset.version,form.querySelector('button')?.value]);
      }
      area.addEventListener('input', e=>{
        const field = e.target;
        if (field.name!=='reason' || !field.form) return;
        const key = draftKey(select.value,field.form);
        if (!field.value) drafts.delete(key);
        else drafts.set(key, {key,session:select.value,text:field.value,
          who:field.closest('tr').querySelector('td b').textContent,
          action:field.closest('details').querySelector('summary').textContent});
        describeDrafts();
      });
      function restoreDrafts() {
        held.replaceChildren();
        const editable = new Map([...area.querySelectorAll('input[name=reason]')].map(field=>
          [draftKey(select.value,field.form),field]));
        for (const draft of forLesson()) {
          const field = editable.get(draft.key);
          if (field) {
            if (field.value!==draft.text) {
              field.value = draft.text;
              field.closest('details').open = true;
            }
            continue;
          }
          // The same student's action can have reversed. Keep the reason available for review only.
          const warning = document.createElement('div');
          warning.className = 'notice warn';
          warning.dataset.heldReason = '';
          const text = document.createElement('span');
          text.textContent = `${draft.who}的考勤已变化。原“${draft.action}”理由未再提交，请核对记录。草稿内容为“${draft.text}”`;
          const discard = document.createElement('button');
          discard.type = 'button';
          discard.className = 'btn ghost';
          discard.textContent = '放弃这份草稿';
          discard.onclick = () => { drafts.delete(draft.key); warning.remove(); describeDrafts(); };
          warning.append(text,discard);
          held.append(warning);
        }
      }
      let request = 0;
      let roster;
      async function loadRoster() {
        const current = ++request;
        roster = null;
        describeDrafts();
        notice.textContent = '';
        held.replaceChildren();
        const lesson = visible[select.selectedIndex];
        find('.sc-lesson').innerHTML = `${glyph('book-open')}<div><b>${esc(sectionName(course(lesson.courseId)))}</b>
          <span>${esc(room(lesson.roomId).name)} · ${esc(dateText(lesson.date))} · ${esc(span(lesson))}</span></div>`;
        area.innerHTML = empty('正在读取考勤…');
        try {
          const result = await call('GET','/attendance/'+encodeURIComponent(select.value));
          if (live() && current === request) drawRoster(result);
        } catch(error) {
          if (live() && current === request) area.innerHTML = empty(esc(error.message)) + '<button type="button" class="btn ghost" data-refresh>重新读取</button>';
        }
      }
      function drawRoster(result, submittedId) {
        const {students,changes,rollTaken,cancelledLeaves} = result;
        const processed = students.filter(s=>s.mark!=='UNMARKED').length;
        const totals = Object.keys(labels).map(mark=>tag(labels[mark]+' '+students.filter(s=>s.mark===mark).length)).join('');
        const pending = students.filter(s=>s.leaveStatus==='PENDING').length;
        if (!student) {
          const selected = visible[select.selectedIndex];
          selected.pending = pending;
          select.selectedOptions[0].textContent = lessonLabel(selected);
        }
        const summary = student ? '' : `<div class="edu-toolbar sc-summary"><strong>已处理 ${processed} / ${students.length}</strong>${totals}${pending ? tag('请假待审 '+pending) : ''}</div>
          <p>${rollTaken?'名单已按本课次留存，后续选退课不改变本次考勤。':'第一次点名时保存本课次名单。未点名的学生不会记为缺勤。'}</p>`;
        const history = () => `${cancelledLeaves.length ? `<details class="sc-archive">
            <summary>退课撤销的请假 · ${cancelledLeaves.length} 条</summary>
            ${table(['学生','原上课时间','撤销前状态','申请理由','撤销时间'],cancelledLeaves.map(row=>`<tr>
              <td>${esc(row.name||row.studentId)}<small>${esc(row.sno)}</small></td>
              <td>${esc(row.date+' '+span(row))}</td><td>${esc(leaveLabels[row.status])}</td>
              <td>${esc(row.reason)}</td><td>${esc(row.cancelledAt.slice(0,16).replace('T',' '))}</td>
              </tr>`).join(''))}</details>` : ''}
          ${changes.length ? `<h3>补签与更正</h3>${table(['学生','原状态','现状态','理由','记录时间'],
            changes.map(m=>`<tr><td>${esc(students.find(s=>s.studentId===m.studentId)?.name)}</td>
              <td>${esc(labels[m.oldMark])}</td><td>${esc(labels[m.newMark])}</td><td>${esc(m.reason)}</td>
              <td>${esc(m.changedAt.slice(0,16).replace('T',' '))}</td></tr>`).join(''))}` : ''}`;
        const sameList = roster && students.length && roster.students.length===students.length &&
          students.every((s,i)=>s.studentId===roster.students[i].studentId);
        if (!sameList) {
          area.innerHTML = `<div data-roll-summary role="status">${summary}</div>
            ${students.length ? table(['学生','出勤状态','请假','操作'], students.map(attendanceRow).join('')) : empty('本课次没有考勤名单')}
            <div data-roll-history>${history()}</div>`;
        } else {
          // The first mark freezes the roster. Later responses may include changes from another window.
          const rows = area.querySelector('tbody').rows;
          const historyNode = area.querySelector('[data-roll-history]');
          area.querySelector('[data-roll-summary]').innerHTML = summary;
          students.forEach((s,i)=>{
            const previous = roster.students[i];
            if (s.version===previous.version && s.name===previous.name && s.sno===previous.sno) return;
            const row = rows[i];
            const updated = document.createElement('tbody');
            updated.innerHTML = attendanceRow(s);
            // Keep the responsive labels set once by the table helper.
            Array.from(row.cells).forEach((cell,index)=>cell.replaceChildren(...updated.rows[0].cells[index].childNodes));
          });
          if (changes.length!==roster.changes.length || cancelledLeaves.length!==roster.cancelledLeaves.length) {
            const expanded = historyNode.querySelector('.sc-archive')?.open;
            historyNode.innerHTML = history();
            if (expanded && historyNode.querySelector('.sc-archive')) historyNode.querySelector('.sc-archive').open = true;
          }
        }
        roster = result;
        restoreDrafts();
        describeDrafts();
        if (submittedId) {
          const index = students.findIndex(s=>s.studentId===submittedId);
          const row = area.querySelector('tbody')?.rows[index];
          if (!row) return;
          if (document.activeElement===document.body) {
            row.tabIndex = -1;
            row.focus({preventScroll:true});
          }
          if (!student && students[index].mark!=='UNMARKED') {
            const status = row.cells[1].querySelector('.edu-tag');
            status.insertAdjacentHTML('beforeend',`<svg class="sc-roll-check" viewBox="0 0 24 24" aria-hidden="true">
              <path d="M3 12 Q6 13 9 19 Q13 11 22 4" pathLength="1" stroke-dasharray="1" fill="none"
                stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/></svg>`);
            Ink.cue(status.querySelector('path'),[{strokeDashoffset:'1'},{strokeDashoffset:'0'}],260,'attendance');
          }
        }
      }
      select.addEventListener('change',loadRoster);
      area.addEventListener('click', e => {
        if (e.target.closest('[data-refresh]')) loadRoster();
      });
      area.addEventListener('submit', e => {
        e.preventDefault();
        const form = e.target;
        const value = e.submitter?.value || form.querySelector('[type=submit]')?.value;
        const isMark = ['PRESENT','ABSENT'].includes(value);
        const session = visible.find(s=>s.sessionId===select.value);
        run(async()=>{
          const key = draftKey(session.sessionId,form);
          const controls = [...area.querySelectorAll('form button:enabled, form input:enabled')];
          select.disabled = true;
          controls.forEach(control=>{control.disabled=true;});
          notice.textContent = '正在保存考勤，请稍候…';
          try {
            const result = await call('POST','/attendance/'+encodeURIComponent(session.sessionId),
              {studentId:form.dataset.student, version:Number(form.dataset.version), sessionVersion:session.version,
                action:isMark?'MARK':value, mark:isMark?value:null, reason:form.elements.reason?.value});
            if (live()) {
              drafts.delete(key);
              notice.textContent = '';
              drawRoster(result,form.dataset.student);
              toast(value==='LEAVE'?'请假申请已提交':'考勤已更新');
            }
          } catch (error) {
            if (live() && error.error==='STALE_ATTENDANCE') {
              await loadRoster();
              notice.textContent = '另一窗口已更新考勤。本次未保存，请核对最新状态和原因。';
              return;
            }
            if (live()) notice.textContent = '未能确认保存结果，输入已保留。请核对记录后再操作。';
            throw error;
          } finally {
            select.disabled=false;
            controls.forEach(control=>{control.disabled=false;});
          }
        });
      });
      await loadRoster();
      return;
    }

    function attendanceRow(s) {
      const button = (key, label, primary = false) => `<button type="submit" value="${key}" class="btn ${primary?'primary':'ghost'}">${label}</button>`;
      const reason = (key,label) => `<details><summary>${label}</summary>
          <label><span>理由</span><input class="input" name="reason" required maxlength="240"></label>${button(key,'提交',true)}</details>`;
      const pending = s.leaveStatus==='PENDING';
      let actions = '';
      if (student) {
        if (!s.leaveStatus && s.mark==='UNMARKED') actions = reason('LEAVE','申请请假');
      } else if (pending) actions = button('APPROVE','批准',true)+button('REJECT','驳回');
      else if (s.mark==='UNMARKED') actions = button('PRESENT','出勤',true)+button('ABSENT','缺勤');
      else if (s.mark==='ABSENT') actions = reason('PRESENT','补签');
      else if (s.mark==='PRESENT') actions = reason('ABSENT','更正为缺勤');
      return `<tr><td><b>${esc(s.name)}</b><small>${esc(s.sno)}</small></td>
        <td>${tag(esc(labels[s.mark]))}</td>
        <td>${esc(leaveLabels[s.leaveStatus]||'—')}<small>${esc(s.leaveReason)}</small></td>
        <td><form class="edu-toolbar" data-student="${esc(s.studentId)}" data-version="${esc(s.version)}">${actions||'—'}</form></td></tr>`;
    }

    const scheduleName = exam?'考试':'上课';
    const weekStart = date => shifted(date,-((new Date(date+'T12:00:00Z').getUTCDay()+6)%7));
    const weeks = [...new Set(visible.map(s=>weekStart(s.date)))];
    mount.innerHTML = `<section class="edu-card${student?' sc-agenda':''}">
      <div class="sc-head"><h2 tabindex="-1">${exam?'考试安排':'课次一览'}</h2>
        <div class="edu-toolbar">
          ${student?'<button type="button" class="sc-date-toggle" aria-expanded="false" aria-controls="sc-find-date">查找日期</button>':''}
          <form id="sc-find-date" class="sc-jump" aria-label="直达日期">
            <input type="text" aria-label="查找日期" class="input" inputmode="numeric" autocomplete="off"
              maxlength="12" placeholder="如 20261216" aria-describedby="sc-jump-feedback">
            <button type="submit" class="btn ghost">定位日期</button>
          </form>
          <select aria-label="按周筛选" class="input" data-week><option value="">所有周次</option>${weeks.map(w=>option(w,w+' 至 '+shifted(w,6))).join('')}</select>
          ${student?'':'<button type="button" class="btn primary" data-new>新增安排</button>'}
        </div>
      </div>
      <div id="sc-jump-feedback" role="status"></div>
      <div data-editor></div>
      <div class="sc-dates" role="group" aria-label="按日期筛选"></div>
      <div data-list></div>
    </section>
    ${student?'':`<div class="edu-grid">
      <details class="edu-card"><summary>登记教室 · 现有 ${rooms.length} 间</summary>
        <form class="edu-form sc-form" data-room>
          <label><span>教室名称</span><input name="name" class="input" placeholder="如 实训楼 302" required maxlength="100"></label>
          <label><span>座位数</span><input name="capacity" class="input" type="number" min="1" max="100000" required></label>
          <button class="btn ghost" type="submit">登记教室</button>
        </form>
        <div class="edu-toolbar" data-room-list>${rooms.map(r=>tag(esc(roomLabel(r)))).join('')}</div>
      </details>
      <details class="edu-card"><summary>批量导入${scheduleName}安排</summary>
        ${exam?'':'<p>收到教务清单时，直接粘贴整份清单。检查冲突后，逐周核对教师、课程、时间和教室。</p>'}
        <p>每行按开课编号、日期、开始时间、结束时间、教室名称排列，使用制表符或逗号分隔。最多 100 行。</p>
        <form data-batch class="edu-form">
          <label><span>粘贴表格内容</span>
            <textarea class="input" required rows="5" aria-label="批量安排" placeholder="${esc([courses[0]?.courseId||'开课编号',courses[0]?.startsOn||today,'09:00','10:30',rooms[0]?.name||'教室名称'].join(','))}" name="lines"></textarea>
          </label>
          <div class="edu-toolbar"><button type="submit" value="preview" class="btn ghost">检查冲突</button>
            <div role="status" data-preview tabindex="-1"></div>
            <button type="submit" value="save" class="btn primary" disabled>确认导入</button></div>
        </form>
        <details><summary>查看开课编号</summary>
          ${table(['开课编号','课程','学期','教师'],courses.map(c=>`<tr><td>${esc(c.courseId)}</td><td>${title(c)}<small>班号 ${esc(c.sectionCode)}</small></td><td>${esc(c.term)}</td><td>${esc(c.teacher)}</td></tr>`).join(''))}</details>
      </details>
    </div>`}
    <div class="sc-warn" role="alert" data-errors></div>`;
    const dates = find('.sc-dates');
    const listing = find('[data-list]');
    let weekRows, dateRows;
    function showWeek(focus = null, previous = null) {
      const weekValue = find('[data-week]').value;
      weekRows = visible.filter(s=>!weekValue || weekStart(s.date)===weekValue);
      const days = new Map();
      let low = 360, high = 1320;
      for (const row of weekRows) {
        if (!days.has(row.date)) days.set(row.date,[]);
        days.get(row.date).push(row);
        low = Math.min(low, Math.floor(minutes(row.start)/60)*60);
        high = Math.max(high, Math.ceil(minutes(row.end)/60)*60);
      }
      const percent = value => (value*100/(high-low)).toFixed(3)+'%';
      dates.hidden = !days.size;
      const hour = value => String(Math.floor(value/60)).padStart(2,'0')+(value%60?':30':':00');
      dates.innerHTML = `<div class="time-scale">
        <button type="button" data-date="">全部日期</button>
        <span aria-hidden="true"><b>${hour(low)}</b><b>${hour((high+low)/2)}</b><b>${hour(high)}</b></span>
        <strong>${weekRows.length} 场</strong></div>` +
        [...days].map(([date, sessions]) => `<button type="button" data-date="${esc(date)}"
            aria-label="${esc(dateText(date))}，${sessions.length} 场">
          <strong>${esc(date.slice(5).replace('-','/'))} · ${date===today?'今天':esc(dateText(date).slice(11))}</strong>
          <span class="time-band" aria-hidden="true">${sessions.map(s=>`<i
            title="${esc(span(s)+' · '+sectionName(course(s.courseId)))}"
            style="left:${percent(minutes(s.start)-low)};width:${percent(minutes(s.end)-minutes(s.start))}"></i>`).join('')}</span>
          <small>${sessions.length} 场</small></button>`).join('');
      const expired = previous?.date && !days.has(previous.date);
      dates.scrollTop = previous?.scroll || 0;
      list(focus?.date || (expired ? '' : previous?.date) || '', focus, expired ? 1 : previous?.page);
      if (expired) feedback.textContent = previous.date + ' 的安排已变更，已显示当前范围内的全部日期。';
      if (previous?.focusedDate !== undefined && document.activeElement===document.body) {
        const focused = [...dates.querySelectorAll('button')].find(b=>b.dataset.date===previous.focusedDate);
        const target = dates.hidden ? week : (focused || dates.querySelector('[aria-pressed=true]'));
        target.focus({preventScroll:true});
        target.scrollIntoView({block:'nearest'});
      }
    }
    function list(date, focus, page = 1) {
      dates.querySelectorAll('button').forEach(button => button.setAttribute('aria-pressed', String(button.dataset.date === date)));
      dateRows = date ? weekRows.filter(s=>s.date===date) : weekRows;
      showPage(page, focus ? dateRows.indexOf(focus) : -1);
    }
    function showPage(page, index) {
      const {start, end, controls, page: current} = CampusLists.pageWindow(dateRows.length, page, index);
      listing.dataset.page = String(current);
      const rows = dateRows.slice(start, end);
      listing.innerHTML = rows.length ? controls + table(['日期','时间','课程 / 学期','任课教师',exam?'考场':'教室',...(student ? [] : ['操作'])],rows.map(s=>{
        const c=course(s.courseId);
        return `<tr><td class="sc-nowrap"><b class="date-slip">${esc(dateText(s.date))}</b>${s.date===today?tag('今天'):''}</td>
          <td class="sc-nowrap">${esc(span(s))}</td>
          <td>${title(c)}<small>${esc(c.term+' · 班号 '+c.sectionCode)}</small>
            ${!exam && Store.me.role!=='ADMIN'? `<a href="${Lessons.url(s.courseId,s.sessionId)}">课次学习</a>`:''}</td>
          <td>${esc(c.teacher)}</td>
          <td>${esc(room(s.roomId).name)}${student?'':`<small>${esc(c.enrolled+' 人 / '+room(s.roomId).capacity+' 座')}</small>`}</td>
          ${student?'':`<td><div class="edu-toolbar">${s.rollTaken?tag('已点名'):s.hasLeave?tag('已有请假记录'):`<button type="button" class="btn ghost" data-move="${esc(s.sessionId)}">${exam?'调整':'调课'}</button>`}
            ${role==='ADMIN'?`<button type="button" class="btn ghost" data-creation-session="${esc(s.sessionId)}">查创建记录</button>`:''}
            ${exam?'':`<a href="#/campus/attendance?session=${encodeURIComponent(s.sessionId)}">${s.pending?'请假待审 '+esc(s.pending):'考勤'}</a>`}</div></td>`}</tr>`;
      }).join('')) : empty(student?'本周次暂无'+scheduleName+'安排':'暂无'+scheduleName+'安排，可新增单次安排或批量导入');
    }
    listing.onclick = event => {
      const audit = event.target.closest('[data-creation-session]');
      if (audit) return OfficeFilters.creationRecord(ctx, audit, 'creationSession', audit.dataset.creationSession);
      const button = event.target.closest('[data-list-page]');
      if (!button || button.disabled) return;
      showPage(Number(button.dataset.listPage));
      listing.querySelector('[data-list-page]:enabled')?.focus({preventScroll:true});
    };
    dates.onclick = event => {
      const button = event.target.closest('[data-date]');
      if (!button || button.getAttribute('aria-pressed')==='true') return;
      const previous=dates.querySelector('[aria-pressed=true]')?.dataset.date || '';
      jump.reset();
      resetJump();
      list(button.dataset.date);
      Ink.dateRing(button,root.closest('.edu') || root,button.dataset.date>previous?1:-1);
      button.scrollIntoView({block:'nearest', inline:'nearest'});
    };
    const week = find('[data-week]');
    const jump = find('.sc-jump');
    const input = jump.querySelector('input');
    const feedback = find('#sc-jump-feedback');
    const dateToggle = find('.sc-date-toggle');
    function showDateField(open) {
      if (!dateToggle) return;
      dateToggle.setAttribute('aria-expanded',String(open));
      dateToggle.textContent = open ? '收起查找' : '查找日期';
    }
    if (dateToggle) {
      dateToggle.onclick = () => {
        const open = dateToggle.getAttribute('aria-expanded') !== 'true';
        showDateField(open);
        if (open) input.focus();
      };
      // Keep the field visible if the screen narrows while typing.
      jump.addEventListener('focusin', () => showDateField(true));
      jump.addEventListener('keydown', event => {
        if (event.key !== 'Escape' || !dateToggle.offsetWidth) return;
        event.preventDefault();
        dateToggle.focus();
        showDateField(false);
      });
    }
    function resetJump() {
      input.removeAttribute('aria-invalid');
      feedback.textContent = '';
    }
    input.addEventListener('input', resetJump);
    jump.addEventListener('submit', event => {
      event.preventDefault();
      const date = input.value.trim().replace(/^(\d{4})(\d{2})(\d{2})$/, '$1-$2-$3');
      if (!/^\d{4}-\d{2}-\d{2}$/.test(date) || !Number.isFinite(Date.parse(date)) || shifted(date,0) !== date) {
        input.setAttribute('aria-invalid','true');
        feedback.textContent = '请填入有效日期，如 20261216 或 2026-12-16。';
        input.select();
        return;
      }
      input.removeAttribute('aria-invalid');
      const hit = visible.find(s => s.date === date);
      if (!hit) {
        feedback.textContent = date + ' 没有' + scheduleName + '安排，保留当前筛选。';
        input.select();
        return;
      }
      input.value = date;
      week.value = weekStart(date);
      showWeek(hit);
      feedback.textContent = dateText(date) + ' · ' + dateRows.length + ' 场';
      dates.querySelector('[aria-pressed=true]').scrollIntoView({block:'nearest'});
      const region = listing.querySelector('[role=region]');
      region.focus({preventScroll:true});
      showDateField(false);
      region.scrollIntoView({block:'nearest'});
    });
    const focusSession = !calendar && visible.find(s=>s.sessionId===sessionId);
    if (focusSession) week.value=weekStart(focusSession.date);
    if (calendar?.week) {
      if (weeks.includes(calendar.week)) week.value=calendar.week;
      else feedback.textContent = '原周次已无安排，已显示所有周次。';
    }
    showWeek(focusSession, calendar);
    if (focusSession) dates.querySelector('button[aria-pressed=true]')?.scrollIntoView({block:'nearest'});
    else if (role==='ADMIN' && document.activeElement===document.body) {
      find('.sc-head h2').focus({preventScroll:true});
    }
    week.addEventListener('change', () => {
      jump.reset();
      resetJump();
      showWeek();
    });
    if (student) return;
    const editor = find('[data-editor]');
    const errors = find('[data-errors]');
    function displayConflicts(items, scroll = true) {
      if (!items?.length) return;
      errors.innerHTML = `<section class="edu-card"><h3>发现 ${items.length} 处冲突</h3>
        ${table(['本次安排','冲突对象','原因'], items.map(c=>`<tr><td>${esc(c.proposed)}</td><td>${esc(c.other)}</td><td>${esc(c.reasons.join('、'))}</td></tr>`).join(''))}</section>`;
      if (scroll) errors.scrollIntoView({block:'nearest'});
    }
    function handoffSummary(rows) {
      const c=course(rows[0].courseId);
      return `<strong>${title(c)} · ${esc(c.sectionCode)} · ${esc(c.teacher)}</strong>
        <p>${esc(c.term)} · 连续 ${rows.length} 周</p>
        <ol class="weekly-checks" aria-label="教务逐周核对">${rows.map((r,i)=>
          `<li><b>第 ${i+1} 周</b><span>${esc(r.date)} · ${esc(span(r))}</span><span>${esc(room(r.roomId).name)}</span></li>`
        ).join('')}</ol>`;
    }
    function showEditor(s) {
      errors.replaceChildren();
      if (!courses.length || !rooms.length) {
        editor.innerHTML = empty(!courses.length?'请先由教务创建学期开课并指派主讲教师。':'请先在下方登记教室。');
        if(!rooms.length) find('[data-room]').closest('details').open=true;
        return;
      }
      editor.innerHTML = `<form class="edu-form sc-form sc-editor">
        <label><span>教学班</span>
          <select name="courseId" class="input" ${s?'disabled':''}>${courses.map(c=>option(c.courseId,c.term+' · '+c.code+' '+sectionName(c)+' · '+c.teacher+' · '+c.courseId,s?.courseId)).join('')}</select></label>
        <label><span>教室</span>
          <select name="roomId" class="input" required>${rooms.map(r=>option(r.roomId,roomLabel(r),s?.roomId)).join('')}</select></label>
        <label><span>日期</span><input name="date" class="input" type="date" required></label>
        <label><span>开始时间</span><input name="start" class="input" type="time" value="${esc(s?.start.slice(0,5)||'09:00')}" required></label>
        <label><span>结束时间</span><input name="end" class="input" type="time" value="${esc(s?.end.slice(0,5)||'10:30')}" required></label>
        ${s || exam ? '' : '<label><span>连续周数</span><input type="number" name="weeks" min="1" max="52" value="1" required class="input"></label>'}
        <section class="slot-finder">
          <header><button type="button" class="btn ghost" data-find-slots>${glyph('calendar-days')}查找可用时段</button>
            <span>同日提前或推后 3 小时内，每 15 分钟比较一次，保持时长${s||exam?'':'和连续周次'}。原教室当周没有常规空档时，按分钟补查。</span></header>
          <div data-slots aria-live="polite"></div>
        </section>
        <div role="status" tabindex="-1" data-approval></div>
        <div data-handoff></div>
        <div data-online></div>
        <div class="edu-toolbar">
          <button type="submit" class="btn primary">${s?'仅调整本次':'保存安排'}</button>
          <button type="button" class="btn ghost" data-dismiss>取消</button></div>
      </form>`;
      const form=editor.querySelector('form');
      const fields=form.elements;
      const setDate = () => {
        const c = course(fields.courseId.value);
        fields.date.min=c.startsOn;
        fields.date.max=c.endsOn;
        fields.date.value = s?.date || (today<c.startsOn || today>c.endsOn ? c.startsOn : today);
      };
      setDate();
      fields.courseId.addEventListener('change',setDate);
      const choices = form.querySelector('[data-slots]');
      const finder = form.querySelector('[data-find-slots]');
      const submit = form.querySelector('[type=submit]');
      const approval = form.querySelector('[data-approval]');
      const handoff = form.querySelector('[data-handoff]');
      const online = form.querySelector('[data-online]');
      const readSlot = () => ({courseId:fields.courseId.value,roomId:fields.roomId.value,date:fields.date.value,
        start:fields.start.value,end:fields.end.value});
      function clearHandoff() {
        handoff.replaceChildren();
        online.replaceChildren();
      }
      function offerOnline(rows, origin) {
        const first=rows[0];
        if (rows.some(r=>r.roomId!==first.roomId)) return;
        const previous=online.querySelector('textarea')?.value || '';
        online.innerHTML='<strong>站内送审</strong><p>同一教室的连续安排可以一次提交。教务将看到你的姓名、理由和每周明细，批准后才写入课表。</p>'+
          '<label>申请理由<textarea class="input" rows="2" maxlength="500" aria-required="true" placeholder="说明为什么需要这组安排"></textarea></label>'+
          '<div class="edu-toolbar"><button class="btn primary" type="button">提交教务审批</button><span role="status"></span></div>';
        const reason=online.querySelector('textarea');
        reason.value=previous;
        const send=online.querySelector('button');
        const status=online.querySelector('[role=status]');
        reason.oninput=()=>{
          if (reason.value.trim() && reason.hasAttribute('aria-invalid')) {
            reason.removeAttribute('aria-invalid');
            status.textContent='';
          }
        };
        send.onclick=()=>run(async()=>{
          if (!reason.value.trim()) {
            reason.setAttribute('aria-invalid','true');
            status.textContent='请填写申请理由。';
            reason.focus();
            return;
          }
          const weeklyStarts=rows.map(({start})=>Number(start.slice(0,2))*60+Number(start.slice(3,5)));
          const request={kind:'EXTRA',courseId:first.courseId,slot:first,weeklyStarts,
            expectedRevision:origin.revision,expectedCode:course(first.courseId).code,reason:reason.value.trim()};
          const controls=Array.from(form.elements).filter(el=>!el.disabled);
          controls.forEach(el=>el.disabled=true);
          status.textContent='正在核对学校时间…';
          online.setAttribute('aria-busy','true');
          let receipt;
          try {
            const problem=await checkSchoolStart(api,first);
            if (!live() || !send.isConnected) return;
            if (problem) {
              controls.forEach(el=>el.disabled=false);
              status.textContent=problem;
              send.focus();
              return;
            }
            status.textContent='正在提交…';
            receipt=await api('POST','/api/academic/requests',request);
          } catch (error) {
            if (!live() || !send.isConnected) return;
            controls.forEach(el=>el.disabled=false);
            status.textContent=error.message || '未确认提交结果，请先查看教务申请记录。';
            if (error.body?.conflicts) displayConflicts(error.body.conflicts);
            return;
          } finally {
            online.removeAttribute('aria-busy');
          }
          if (!live() || !send.isConnected) return;
          controls.forEach(el=>el.disabled=false);
          if (receipt?.status!=='OFFICE' || typeof receipt.id!=='string' || !receipt.id.trim()) {
            status.textContent='提交结果待核实。请先查看教务申请，勿重复提交。';
            send.disabled=true;
            const link=document.createElement('a');
            link.href='#/campus/requests?view=inbox';
            link.textContent='在新窗口查看全部申请';
            link.target='_blank';
            link.rel='noopener';
            online.append(link);
            link.focus();
            return;
          }
          handoff.innerHTML=handoffSummary(rows);
          approval.replaceChildren();
          online.innerHTML='<p role="status">已提交教务审批，审核通过前不会写入课表。无需再复制清单。</p>'+
            '<a class="btn ghost" href="#/campus/requests?view=inbox">查看申请或撤回</a>';
          const link=online.querySelector('a');
          if (receipt?.id) link.href+='&requestId='+encodeURIComponent(receipt.id);
          link.focus();
          form.querySelectorAll('[name], [data-find-slots], [data-slots] button').forEach(el=>el.disabled=true);
        });
      }
      function showApproval(required) {
        clearHandoff();
        submit.disabled=!!required && !exam && role==='TEACHER';
        const multiple = Number(fields.weeks?.value || 1)>1;
        // A change on blur can fire between pointerdown and click on this button.
        if (submit.disabled && multiple && approval.querySelector('button')) return;
        approval.replaceChildren();
        if (!submit.disabled) return;
        const slot=readSlot();
        const message = document.createElement('span');
        message.textContent = '本学期需教务审批。'+(multiple
          ? '多周课表请交教务统一安排。同一教室可站内送审，换教室时请复制清单。'
          : '所选时段尚未保存。可在新标签页填写申请，当前草稿已保留。');
        approval.append(message);
        if (multiple) {
          const generate=document.createElement('button');
          generate.type='button';
          generate.className='btn ghost';
          generate.textContent='生成教务清单';
          generate.onclick=()=>{if (form.reportValidity()) run(()=>prepareHandoff(generate));};
          approval.append(generate);
          return;
        }
        if (!upcoming(slot) || (s && !upcoming(s))) {
          message.textContent = '本学期需教务审批。原课次或所选时间已开始，请联系教务办理。';
          return;
        }
        const link=document.createElement('a');
        const query=new URLSearchParams({view:'apply',schedule:s?'MOVE':'EXTRA',...slot});
        if (s) {
          query.set('sessionId',s.sessionId);
          query.set('version',s.version);
        }
        link.className='btn ghost';
        link.textContent=s?'填写调课申请':'填写补课申请';
        link.target='_blank';
        link.rel='noopener';
        link.href='#/campus/requests?'+query;
        link.addEventListener('click', event=>{
          if (upcoming(slot) && (!s || upcoming(s))) return;
          event.preventDefault();
          showApproval(true);
          focusApproval();
        });
        approval.append(link);
      }
      // A live update can be visible over the last rows when tabbing through a long plan.
      form.addEventListener('focusin',event=>{
        if (event.target.matches('button:focus-visible,a:focus-visible')
            && event.target.closest('[data-approval],[data-handoff],[data-online]')) {
          event.target.scrollIntoView({block:'center',behavior:'instant'});
        } else if (event.target.matches('[name]:focus-visible:not(:active), [data-online] textarea:focus-visible:not(:active)')) {
          // Reserve space above the bottom navigation for a possible live notice.
          const body=mount.closest('.body');
          const bounds=body.getBoundingClientRect();
          const rect=event.target.getBoundingClientRect();
          const bottom=Math.min(bounds.bottom,window.innerHeight)-Math.min(150,bounds.height/4);
          const top=Math.max(bounds.top,0)+12;
          if (rect.bottom>bottom || rect.top<top) {
            body.scrollBy({top:rect.bottom>bottom?rect.bottom-bottom:rect.top-top,behavior:'instant'});
          }
        }
      });
      function focusApproval() {
        const target = approval.querySelector('a,button') || approval;
        target.focus({preventScroll:true});
        target.scrollIntoView({block:'center',behavior:'instant'});
      }
      function ensureSuggestedRoom({roomId,roomName,capacity}) {
        // A room registered after this page loaded may already be in the server's recommendations.
        if (!roomId) return false;
        if (!room(roomId)) {
          if (!roomName || !Number.isInteger(capacity) || capacity < 1) return false;
          const added = {roomId,name:roomName,capacity};
          roomMap.set(roomId,added);
          rooms.push(added);
          const list = find('[data-room-list]');
          list.insertAdjacentHTML('beforeend',tag(esc(roomLabel(added))));
          list.closest('details').querySelector('summary').textContent = `登记教室 · 现有 ${rooms.length} 间`;
        }
        if (![...fields.roomId.options].some(o=>o.value===roomId)) {
          fields.roomId.add(new Option(roomLabel(room(roomId)),roomId));
        }
        return true;
      }
      function fill(source) {
        fields.roomId.value=source.roomId;
        fields.start.value=source.start.slice(0,5);
        fields.end.value=source.end.slice(0,5);
      }
      let revision = 0;
      let splitRows = null;
      async function prepareHandoff(trigger) {
        handoff.replaceChildren();
        const oldSend=online.querySelector('button');
        if (oldSend) oldSend.disabled=true;
        errors.replaceChildren();
        const slot = readSlot();
        const rows = splitRows || weeklyRows(slot,Number(fields.weeks.value));
        const origin = {courseId:slot.courseId,revision:course(slot.courseId).revision};
        const requestedRevision=revision;
        const check = await call('POST','/sessions',{kind:'CLASS',rows,preview:true,handoff:origin});
        if (!live() || !trigger.isConnected || requestedRevision!==revision) return;
        const keepFocus=document.activeElement===trigger;
        const required=!!check.approvalRows?.length;
        if (!required) showApproval(false);
        if (check.conflicts.length) {
          handoff.textContent=required
            ? '当前时段仍有冲突。请重新查找时段，采用可行方案后再生成清单。'
            : '已无需审批，但当前时段仍有冲突。请重新查找时段。';
          displayConflicts(check.conflicts,keepFocus);
          return;
        }
        if (!required) {
          toast('审批规则已变化，请重新核对后保存。');
          if (keepFocus) submit.focus();
          return;
        }
        const draft={format:'folio.schedule.1',...origin,weeks:rows.length,
          slots:rows.map(({date,start,end,roomId})=>({date,start,end,roomId}))};
        handoff.innerHTML=handoffSummary(rows)+`
          <p>还未提交或保存。${rows.every(r=>r.roomId===rows[0].roomId)
            ? '可在下方填写理由直接送审，或复制原文交教务批量导入。请选择一种方式。'
            : '各周教室不同，暂不支持站内送审。请复制清单交教务核对导入。'}</p>
          <label>教务清单原文<textarea class="input" rows="3" readonly></textarea></label>
          <div class="edu-toolbar"><button type="button" class="btn ghost">复制清单</button><span role="status"></span></div>`;
        const output=handoff.querySelector('textarea');
        output.value=JSON.stringify(draft);
        const copy=handoff.querySelector('button');
        const feedback=handoff.querySelector('[role=status]');
        copy.onclick=async()=>{
          try {
            await navigator.clipboard.writeText(output.value);
            feedback.textContent='已复制清单，请交给教务核对。';
          } catch {
            if (document.activeElement!==copy) {
              feedback.textContent='自动复制未成功，请手动复制清单原文。';
              return;
            }
            output.focus({preventScroll:true});
            output.scrollIntoView({block:'center',behavior:'instant'});
            output.select();
            feedback.textContent='已选中原文，请使用系统复制命令。';
          }
        };
        offerOnline(rows,origin);
        if (keepFocus) {
          copy.focus({preventScroll:true});
          copy.scrollIntoView({block:'center',behavior:'instant'});
        }
      }
      let splitWarning = '';
      function setSplit(rows) {
        splitRows = rows;
        // One set of inputs cannot represent mixed weeks. Lock it until the scope changes or is undone.
        form.querySelectorAll('[name], [data-find-slots]').forEach(field=>field.disabled=!!rows);
      }
      function invalidate() {
        revision++;
        splitWarning = '';
        if (splitRows) setSplit(null);
        choices.replaceChildren();
        errors.replaceChildren();
      }
      function edit(event) {
        if (online.contains(event.target)) return;
        invalidate();
        showApproval(event.target!==fields.courseId && submit.disabled);
      }
      form.addEventListener('input',edit);
      form.addEventListener('change',edit);
      function previewRows(rows, changed, offsets) {
        return `<div class="slot-conflict" role="alert">${esc(splitWarning)}</div>
          <ol class="weekly-checks" aria-label="保存前逐周核对">${rows.map((row,i)=>
          `<li class="${changed.has(i+1)?'changed':''}"><b>第 ${i+1} 周 · ${changed.has(i+1)?'调整':'保留'}</b>
            <span>${esc(row.date)} · ${esc(span(row))}</span><span>${esc(room(row.roomId).name)}</span>
            ${offsets && changed.has(i+1)?`<small>${esc(shiftText(offsets[i].shiftMinutes))}</small>`:''}</li>`
        ).join('')}</ol>`;
      }
      function undoableSummary(message, original, adopted) {
        invalidate();
        choices.innerHTML=`<div class="slot-summary"><span>${message}</span>
          <button type="button" class="btn ghost" data-undo>撤销回填</button></div>
          ${adopted ? `<div class="slot-plot" aria-hidden="true">${comparison(original,[adopted],esc,true)}</div>` : ''}`;
        const undo = choices.querySelector('[data-undo]');
        showApproval(submit.disabled);
        undo.onclick=()=>run(async()=>{
          invalidate();
          fill(original);
          showApproval(submit.disabled);
          finder.focus();
          await suggest();
        });
        return undo;
      }
      function offerWeekScope(original, plan) {
        const {weeks, conflictWeeks} = plan;
        if (plan.roomTooSmall || !conflictWeeks.length || conflictWeeks.length >= weeks) return;
        const adopted = readSlot();
        const changed = new Set(conflictWeeks);
        if (plan.approvalRequired && !changed.has(1) && !upcoming(original)) return;
        const rows = weeklyRows(original,weeks).map((row,i)=>changed.has(i+1) ? {...adopted,date:row.date} : row);
        const switches = rows.slice(1).filter((row,i)=>row.start!==rows[i].start).length;
        const extra = weeks-changed.size;
        const offset = Math.abs(minutes(adopted.start)-minutes(original.start));
        const cost = switches && offset && adopted.roomId===original.roomId
          ? `<p data-week-cost>与仅调整冲突周相比，全部周一起调整可少换时 ${switches} 次，但会多调整 ${extra} 周，共多移 ${offset*extra} 分钟。</p>` : '';
        const summary = choices.querySelector('.slot-summary span');
        const fullText = [...summary.childNodes];
        choices.insertAdjacentHTML('beforeend', `
          ${cost}<div class="slot-switch week-scope" role="group" aria-label="采用范围">
            <button type="button" aria-pressed="true">全部 ${weeks} 周</button>
            <button type="button" aria-pressed="false">仅调整冲突周</button>
          </div>
          <div data-week-preview></div>`);
        const preview = choices.querySelector('[data-week-preview]');
        const buttons = choices.querySelectorAll('.week-scope button');
        buttons.forEach((button,index)=>button.onclick=()=>{
          if (busy || !live() || !form.isConnected || button.getAttribute('aria-pressed')==='true') return;
          const split = index === 1;
          fill(split ? rows[0] : adopted);
          setSplit(split ? rows : null);
          clearHandoff();
          buttons.forEach(b=>b.setAttribute('aria-pressed',String(b===button)));
          errors.replaceChildren();
          if (split) summary.textContent = `调整 ${changed.size} 周，另 ${weeks-changed.size} 周保留原安排。请核对以下 ${weeks} 场。`;
          else summary.replaceChildren(...fullText);
          preview.innerHTML = split ? previewRows(rows,changed) : '';
        });
      }
      function planDetail(solution) {
        const moved = solution.slots.filter(s=>s.shiftMinutes).length;
        return `保留 ${solution.slots.length-moved} 周，调整 ${moved} 周 · 共调整 ${solution.totalShift} 分钟`;
      }
      function compareWeeks(nearest, stable, date) {
        if (!stable) return '';
        const extra = stable.slots.filter(s=>s.shiftMinutes).length - nearest.slots.filter(s=>s.shiftMinutes).length;
        const minutes = stable.totalShift - nearest.totalShift;
        const differences = stable.slots.map((after,i)=>{
          const before = nearest.slots[i];
          if (before.start===after.start) return '';
          return `<li><b>第 ${i+1} 周 · ${esc(shifted(date,7*i))}</b>${before.shiftMinutes?'':'<small>原本无冲突</small>'}
            <span>就近　${esc(span(before))}</span><span>少换时　${esc(span(after))}</span></li>`;
        }).join('');
        return `<details class="week-compare">
          <summary>少换时 ${nearest.switches-stable.switches} 次 · ${extra?`多调整 ${extra} 周`:'调整周数不变'} · ${minutes?`多移 ${minutes} 分钟`:'总分钟数不变'}</summary>
          <p>${planDetail(stable)}。单周最多调整 ${stable.maxShift} 分钟，相邻周换时 ${stable.switches} 次。以下只列出与就近方案不同的周次。</p>
          <ol class="weekly-checks" aria-label="与就近方案不同的周次">${differences}</ol>
          <button type="button" class="btn ghost" data-stable>采用少换时方案</button>
        </details>`;
      }
      function offerFlexiblePlan(solution, slot, plan, snapshot) {
        const picker = choices.querySelector('[data-picker]');
        if (solution.blockedWeeks.length) {
          const dates = solution.blockedWeeks.map(i=>`第 ${i} 周（${shifted(slot.date,7*(i-1))}）`);
          picker.insertAdjacentHTML('beforebegin',`<div data-flex class="unavailable">
            原教室在${esc(dates.join('、'))}的查找范围内没有可用时段。请尝试其他教室或调整查找时间。</div>`);
          return;
        }
        const {slots,maxShift,switches} = solution;
        // Do not offer a duplicate when the existing single-time picker can make the same plan.
        const shifts = new Set(slots.filter(s=>s.shiftMinutes).map(s=>s.shiftMinutes));
        const adjustedByPicker = !plan.approvalRequired || upcoming(slot) || plan.conflictWeeks.includes(1);
        if (shifts.size===1 && adjustedByPicker && plan.sameRoom.some(s=>shifts.has(s.shiftMinutes))) return;
        const stable = switches ? window.WeeklyPlanner?.alternative?.(plan,slot) : null;
        const extra = slots.flatMap((s,i)=>s.shiftMinutes%15 ? [`第 ${i+1} 周 ${span(s)}`] : []);
        // Keep the proposed action ahead of the expandable conflict details in
        // both reading and Tab order. The original weekly checks stay operable.
        const originalWeeks = choices.querySelector(':scope > .weekly-checks');
        (originalWeeks || picker).insertAdjacentHTML('beforebegin',`<div data-flex>
          <div class="slot-summary"><div><strong>原教室分周安排 · ${esc(room(slot.roomId).name)}</strong>
            <span>${planDetail(solution)}</span></div><button type="button" class="btn primary" data-nearest>采用分周方案</button></div>
          ${extra.length ? `<p>按分钟补查到的空档为${esc(extra.join('、'))}。采用后请逐周核对。</p>` : ''}
          <p>各周优先使用最近的常规空档，距离相同时尽量保持相邻周同一时间。单周最多调整 ${maxShift} 分钟，相邻周换时 ${switches} 次。</p>
          ${compareWeeks(solution,stable,slot.date)}
        </div>`);
        function adopt(selected, label) {
          if (busy || snapshot!==revision || !live() || !form.isConnected) return;
          const {slots} = selected;
          const changed = new Set(slots.flatMap((s,i)=>s.shiftMinutes?[i+1]:[]));
          const rows = weeklyRows(slot,plan.weeks).map((row,i)=>({...row,start:slots[i].start,end:slots[i].end}));
          if (plan.approvalRequired && !upcoming(rows[0])) {
            toast('首周时段已开始，请重新查找。',true);
            return;
          }
          const undo = undoableSummary(`<b>${label}</b> · ${planDetail(selected)}。原时段 ${esc(span(slot))}，已回填，请逐周核对。`,slot);
          fill(rows[0]);
          setSplit(rows);
          choices.insertAdjacentHTML('beforeend',`<div data-week-preview>${previewRows(rows,changed,slots)}</div>`);
          undo.focus();
        }
        choices.querySelector('[data-nearest]').onclick=()=>adopt(solution,'分周安排');
        if (stable) choices.querySelector('[data-stable]').onclick=()=>adopt(stable,'少换时方案');
      }
      async function suggest(reason = '') {
        const snapshot = ++revision;
        const slot = readSlot();
        const weeks = Number(fields.weeks?.value || 1);
        errors.replaceChildren();
        const warning = reason ? `<p class="slot-conflict">${esc(reason)}</p>` : '';
        choices.innerHTML = warning + '<p>正在核对课表、考场和学生名单…</p>';
        let plan;
        try {
          plan = await call('POST','/suggestions',{slot,weeks,kind:exam?'EXAM':'CLASS',sessionId:s?.sessionId,version:s?.version});
        } catch (error) {
          if (live() && snapshot===revision) choices.innerHTML = warning + `<p class="slot-conflict">${esc(error.message || '查询失败，请重试')}</p>`;
          return;
        }
        if (!live() || snapshot!==revision || !form.isConnected) return;
        updateClock(plan);
        showApproval(plan.approvalRequired);
        const scope = weeks===1 ? slot.date : `${slot.date} 至 ${plan.lastDate} · 连续 ${weeks} 周`;
        const elapsed = plan.approvalRequired && !upcoming(slot);
        const conflict = plan.conflictWeeks.length ? `原安排在第 ${plan.conflictWeeks.join('、')} 周有冲突。` : '';
        const solution = (weeks>1 || plan.minuteFallback?.length) && plan.weeks===weeks
          ? window.WeeklyPlanner?.solve(plan,slot) : null;
        const single = weeks===1 && solution?.slots?.[0];
        const status = plan.availableStarts ? `${plan.availableStarts} 个可行起点 · ${submit.disabled?'需教务审批':'采用后仍需保存'}`
          : single ? '原教室有可用空档，请核对后回填。'
          : solution?.slots ? '没有共同的常规时段，可在原教室分周安排。'
          : plan.suitableRooms ? '没有共同空档，请更改日期、时间或周数后重试。' : '没有足够座位，请先登记更大的教室。';
        const strip = weeks < 2 ? '' : `<ol class="weekly-checks" aria-label="原安排逐周核对">${
          Array.from({length:weeks},(_,i)=>{
            const busy = plan.conflictWeeks.includes(i+1);
            const past = i===0 && elapsed;
            const day = shifted(slot.date,i*7).slice(5);
            if (!busy || past) return `<li${past?' class="clash"':''}><b>第 ${i+1} 周</b><span>${day} · ${past?'已开始':'无冲突'}</span></li>`;
            const proposal = plan.spread?.[0] || solution?.slots?.[i];
            const originalRoom = room(slot.roomId).name;
            const alternative = proposal ? `可改为 ${esc(span(proposal))} · ${esc(proposal.roomName || originalRoom)}` : '请调整教室或时间后重新查找。';
            return `<li class="clash"><details><summary>第 ${i+1} 周<br>${day} · 冲突</summary>
              <div>原安排 ${esc(span(slot))} · ${esc(originalRoom)}</div><div>${alternative}</div></details></li>`;
          }).join('')}</ol>`;
        const timing = elapsed ? '<p class="slot-conflict">首周原时段已开始，请改用学校当前时间之后的起点。</p>' : '';
        choices.innerHTML = warning + timing + `<div class="slot-summary"><span>${esc(scope)} · ${plan.enrolled} 人</span>
          <b>${status}</b></div>${!reason && conflict?`<p class="slot-conflict">${esc(conflict)}</p>`:''}${strip}<div data-picker></div><div data-windows></div>`;
        if (weeks>1 && !window.WeeklyPlanner) {
          choices.insertAdjacentHTML('afterbegin','<p role="status">分周工具未加载，仍可查找共同空档。请刷新页面重试。</p>');
        }
        const apply = item=>{
          if (busy || snapshot!==revision || !live() || !form.isConnected) return;
          if (plan.approvalRequired && !upcoming({...slot,start:item.start})) {
            toast('首周时段已开始，请重新查找。',true);
            return;
          }
          if (!ensureSuggestedRoom(item)) {
            toast('教室信息不完整，已保留原安排。请重新查找可用时段。',true);
            return;
          }
          fill(item);
          undoableSummary(`原安排 ${esc(span(slot))} · ${esc(room(slot.roomId).name)}<br>已回填 <b>${esc(span(item))}</b> · ${esc(item.roomName)}，${submit.disabled?'尚未送审。':'请核对后保存。'}`,slot,item);
          offerWeekScope(slot, plan);
          (choices.querySelector('.week-scope [aria-pressed=true]') || approval.querySelector('a')
            || (submit.disabled ? choices.querySelector('[data-undo]') : submit)).focus();
          // Focus can scroll a long timetable. Measure the final tracks after it settles.
          const tracks = choices.querySelectorAll('.slot-track');
          tracks[1].classList.add('is-active');
          moveSlot(tracks[0],tracks[1]);
        };
        if (single) {
          const original = room(slot.roomId);
          choices.querySelector('[data-picker]').insertAdjacentHTML('beforebegin',`<div class="slot-summary" data-flex>
            <span>按分钟补查 · ${esc(original.name)} · ${esc(span(single))}</span>
            <button type="button" class="btn primary" data-precise>回填此空档</button></div>`);
          choices.querySelector('[data-precise]').onclick=()=>apply({...single, roomId:slot.roomId, roomName:original.name});
        } else if (solution && weeks>1) offerFlexiblePlan(solution,slot,plan,snapshot);
        if (plan.availableStarts) slotPicker(choices.querySelector('[data-picker]'),plan,slot,esc,apply);
        roomTimeline(choices.querySelector('[data-windows]'),plan,slot,room(slot.roomId),esc,apply);
        choices.scrollIntoView({block:'nearest'});
      }
      finder.onclick=()=>{if (form.reportValidity()) run(()=>suggest());};
      form.addEventListener('submit',e=>{
        e.preventDefault();
        if (submit.disabled) return;
        run(async()=>{
          if (!splitRows) invalidate();
          const slot = readSlot();
          const weeks = Number(fields.weeks?.value||1);
          const inputs = [...form.elements].filter(el=>!el.disabled);
          inputs.forEach(el=>el.disabled=true);
          try {
            if (s) {
              await call('PUT','/sessions/'+encodeURIComponent(s.sessionId), {slot,version:s.version});
              done('本次安排已更新');
            } else {
              const rows=splitRows || weeklyRows(slot,weeks);
              await call('POST','/sessions',{kind:exam?'EXAM':'CLASS',rows});
              done('已保存 '+rows.length+' 场安排');
            }
          } catch (error) {
            if (live() && error.body?.error==='APPROVAL_REQUIRED') {
              showApproval(true);
              focusApproval();
              return;
            }
            if (!live() || !error.body?.conflicts?.length) throw error;
            const conflicts = error.body.conflicts;
            const first = conflicts[0];
            const date = shifted(slot.date, (first.row - 1) * 7);
            const when = weeks > 1 ? `第 ${first.row} 周（${date}）` : date + ' ';
            const more = conflicts.length > 1 ? `，另有 ${conflicts.length - 1} 处冲突` : '';
            const conflictRoom = room(splitRows?.[first.row-1]?.roomId || slot.roomId);
            const message = when + (conflictRoom ? conflictRoom.name+' · ' : '') + first.reasons.join('、') + more + '。本次未保存。';
            if (splitRows) {
              const warning = choices.querySelector('.slot-conflict');
              splitWarning = message + '撤销回填可重新查找。';
              warning.textContent = splitWarning;
              warning.scrollIntoView({block:'center',behavior:'instant'});
            } else await suggest(message);
            displayConflicts(conflicts, false);
          } finally {
            inputs.forEach(el=>el.disabled=el===submit && approval.hasChildNodes());
            if (splitRows && splitWarning && form.isConnected && live()) {
              choices.querySelector('[data-undo]').focus({preventScroll:true});
            }
          }
        });
      });
      editor.scrollIntoView({block:'nearest'});
    }
    mount.addEventListener('click', e=>{
      if (busy) return;
      const move = e.target.closest('[data-move]');
      if (move) showEditor(visible.find(s=>s.sessionId===move.dataset.move));
      else if(e.target.closest('[data-new]')) showEditor();
      else if(e.target.closest('[data-dismiss]')) {editor.replaceChildren();errors.replaceChildren();}
    });
    find('[data-room]').addEventListener('submit',e=>{
      e.preventDefault();
      const fields=e.target.elements;
      run(async()=>{
        await call('POST','/rooms',{name:fields.namedItem('name').value,capacity:Number(fields.capacity.value)});
        done('教室已登记');
      });
    });
    const batch = find('[data-batch]');
    const save = batch.querySelector('[value=save]');
    const description = find('[data-preview]');
    let checkedText = null;
    function parseHandoff(text) {
      if (exam) throw new Error('教务清单仅用于上课安排，请切换到课表。');
      if (text.length>60000) throw new Error('清单过长，请重新生成。');
      let draft;
      try { draft=JSON.parse(text); }
      catch { throw new Error('清单格式不完整，请重新复制全部原文。'); }
      const {format,courseId,revision,weeks,slots}=draft;
      if (format!=='folio.schedule.1' || !Number.isInteger(weeks) || weeks<2 || weeks>52
          || !Array.isArray(slots) || slots.length!==weeks || !Number.isInteger(revision)) {
        throw new Error('清单格式或周数不正确，请重新生成。');
      }
      if (course(courseId)?.revision!==revision) throw new Error('教学班已变化或不可用，请刷新并重新核对清单。');
      const rows=slots.map((item,i)=>{
        const {date,start,end,roomId}=item || {};
        if (!room(roomId) || typeof date!=='string' || !/^\d{4}-\d{2}-\d{2}$/.test(date)
            || ![start,end].every(t=>typeof t==='string' && /^\d{2}:\d{2}$/.test(t))) {
          throw new Error('请核对清单第 '+(i+1)+' 周的日期、时间或教室。');
        }
        return {courseId,date,start,end,roomId};
      });
      return {rows,handoff:{courseId,revision}};
    }
    batch.elements.lines.addEventListener('input',()=>{
      checkedText=null;
      save.disabled=true;
      description.replaceChildren();
      errors.replaceChildren();
    });
    batch.addEventListener('submit',e=>{
      e.preventDefault();
      run(async()=>{
        const preview=e.submitter?.value!=='save';
        const raw=batch.elements.lines.value;
        if (!preview && checkedText!==raw) return;
        checkedText=null;
        save.disabled=true;
        description.replaceChildren();
        let draft;
        if (raw.trimStart().startsWith('{')) {
          try { draft=parseHandoff(raw); }
          catch (error) {
            description.textContent=error.message;
            batch.elements.lines.focus();
            return;
          }
        }
        const rows=draft?.rows || raw.trim().split(/\r?\n/).map((line,i)=>{
          const fields=line.split(/[\t,，]/).map(s=>s.trim());
          const [courseId,date,start,end,name]=fields;
          const target=rooms.find(r=>r.name===name);
          if(fields.length!==5 || !course(courseId) || !target || !/^\d{4}-\d{2}-\d{2}$/.test(date)
             || !/^\d{2}:\d{2}$/.test(start) || !/^\d{2}:\d{2}$/.test(end)) {
            throw new Error('请核对第 '+(i+1)+' 行的开课编号、日期、时间和教室名称');
          }
          return {courseId,roomId:target.roomId,date,start,end};
        });
        errors.replaceChildren();
        let result;
        if (!preview) batch.elements.lines.readOnly=true;
        try {
          result=await call('POST','/sessions',{kind:exam?'EXAM':'CLASS',rows,preview,handoff:draft?.handoff});
        } catch (error) {
          if (!live() || (preview && raw!==batch.elements.lines.value)) return;
          if (error.body?.error==='APPROVAL_REQUIRED' && raw===batch.elements.lines.value) {
            description.textContent='学期规则已变更，需教务审批。整批未保存，请重新检查并交教务办理。';
            return;
          }
          if (draft && raw===batch.elements.lines.value) description.textContent=error.message;
          throw error;
        } finally {
          if (!preview) batch.elements.lines.readOnly=false;
        }
        if (!live()) return;
        if(!preview) return done('已导入 '+result.saved.length+' 场安排');
        if(raw!==batch.elements.lines.value) return;
        const reviewing=document.activeElement===e.submitter;
        if(result.approvalRows?.length) {
          description.textContent='第 '+result.approvalRows.join('、')+' 行需教务审批。整批未保存。请交教务统一排课，或在教务申请中办理单次补课。';
          if (result.conflicts.length) displayConflicts(result.conflicts,reviewing);
        } else if(result.conflicts.length) {
          description.textContent='请修正后重新检查。';
          displayConflicts(result.conflicts,reviewing);
        } else {
          description.textContent='已核对 '+rows.length+' 场，未发现冲突。';
          if (draft) description.insertAdjacentHTML('beforeend',`<div class="handoff-check">${handoffSummary(rows)}
            <p>清单未认证来源，请与授课教师核对后再确认导入。</p></div>`);
          checkedText=raw;
          save.disabled=false;
          if (draft && reviewing) {
            description.focus({preventScroll:true});
            const tall=description.offsetHeight>window.innerHeight-180;
            description.scrollIntoView({block:tall?'start':'center',behavior:'instant'});
          }
        }
      });
    });
  }

  return {render, rememberCalendar};
})();

