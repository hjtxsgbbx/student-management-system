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

  const minutes = text => Number(text.slice(0,2))*60 + Number(text.slice(3,5));
  const shiftText = diff => diff ? `${diff>0?'推后':'提前'} ${Math.abs(diff)} 分钟` : '时间不变';

  function comparison(slot, items, esc) {
    const all = [slot, ...items];
    const low = Math.min(...all.map(s=>minutes(s.start)));
    const high = Math.max(...all.map(s=>minutes(s.end)));
    const percent = amount => (amount * 100 / (high-low)).toFixed(3) + '%';
    const width = percent(minutes(slot.end)-minutes(slot.start));
    return all.map((item,i)=>`<div class="slot-track">
        <span>${i ? '方案 ' + i : '原安排'}</span>
        <div><i style="left:${percent(minutes(item.start)-low)};width:${width}"></i></div>
        <span>${esc(span(item))}</span>
      </div>`).join('');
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
    const free = windows.filter(w=>!w.conflictWeeks.length).length;
    host.innerHTML = `<details data-timeline>
      <summary>原教室全部时段 · ${esc(original.name)} · ${free} / ${windows.length} 可用</summary>
      <p>选择起点查看整段时间和冲突日期。每格相隔 15 分钟，保留原时长。</p>
      <div class="room-grid" role="group" aria-label="原教室可选起点">${windows.map(w=>{
        const n = w.conflictWeeks.length;
        const time = w.start.slice(0,5);
        const status = n===0?'可用':n===1?`第 ${w.conflictWeeks[0]} 周冲突`:`共 ${n} 周冲突`;
        return `<button type="button" data-start="${esc(time)}" class="${n?'blocked':''}">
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
      message.textContent = span(w)+' · '+(dates.length ? dates.join('、')+' 有冲突' :
        plan.weeks===1?'当日可用':`连续 ${plan.weeks} 周均可用`);
      adopt.disabled = dates.length>0;
      adopt.onclick = dates.length ? null : ()=>apply({...w,roomId:slot.roomId,roomName:original.name});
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
        chart.innerHTML = `<p>${plan.roomTooSmall?'原教室座位不足。':'原教室没有连续可用的空档。'}请切换其他策略查看可替代的教室。</p>`;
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
      function highlight(i) {
        tracks.forEach((t,k)=>t.classList.toggle('is-active', k===i+1));
        options.forEach((b,k)=>b.classList.toggle('is-active', k===i));
      }
      options.forEach((b,i)=>{
        b.onpointerenter = b.onfocus = ()=>highlight(i);
        b.onclick = ()=>apply(items[i]);
      });
      highlight(0);
    }
    tabs.forEach(b=>b.onclick=()=>show(b.dataset.mode));
    show('spread');
  }

  async function render(ctx, previousOffering) {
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
    const courseMap = new Map(courses.map(c=>[c.courseId,c]));
    const roomMap = new Map(rooms?.map(r=>[r.roomId,r]));
    const course = id => courseMap.get(id);
    const room = id => roomMap.get(id);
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
      mount.innerHTML = `<section class="edu-card">
        <div class="sc-head"><h2>${student?'可选教学班':'开课与候补'} ${tag(esc(total)+' 个教学班')}</h2>${pager}</div>
        <form class="edu-form" data-catalog>
          <label><span>学期</span><select class="input" name="termId"><option value="">全部学期</option>
            ${terms.map(t=>option(t.termId,t.title,query.get('termId'))).join('')}</select></label>
          <label><span>关键词</span><input class="input" type="search" name="q" maxlength="100"
            placeholder="科目代码、名称、教师、班号或开课编号" value="${esc(query.get('q')||'')}"></label>
          <div class="edu-toolbar"><button class="btn primary" type="submit">查询</button>
            <button class="btn ghost" data-reset type="button">重置</button></div>
        </form>
        <p>同一学期同一科目只能选一个教学班。名额受课程容量和最小教室座位数限制。选课期内有空位时按候补顺序递补。如遇时间冲突、班级失效或成绩已确认，系统会通知本人并顺延。</p>
        ${student ? '<p>选课预览按目标学期计算周次，开学所在周为第 1 周，每周一开始。提交时会重新核对课表、名额和候补顺序。换平行班无需先退课，成功后才会让出原班名额。</p>' : ''}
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
          const affected = data.previews[courseId].affectedLeaves;
          confirmAction(btn, 'replace',
            `从 ${sectionLabel(source)} 换到 ${sectionLabel(course(courseId))}。成功后将撤销原班未点名课次的请假（当前 ${affected} 条）。换班失败会保留原班名额和请假，不会新增候补。`,
            '确认换班', '保留原班');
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
          try {
            const result = await call(['withdraw','cancel'].includes(action) ? 'DELETE' : 'POST', path+id+suffix);
            if (!live()) return;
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
          await refreshCourse(courseId);
        });
      });
      return;
    }

    async function refreshCourse(courseId) {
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
    }
    function sectionLabel(c) {
      return c.teacher+' · 班号 '+c.sectionCode+'（'+c.courseId+'）';
    }
    function confirmAction(btn, action, message, confirm, cancel) {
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
      toolbar.querySelector('[data-enroll]').focus();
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
      const limit = Math.min(c.capacity,c.roomLimit ?? c.capacity);
      const ended = c.endsOn < today;
      const early = c.addOpensOn && today < c.addOpensOn;
      const canAdd = !ended && !early && today<=c.addClosesOn;
      const canDrop = !ended && !early && today<=c.dropClosesOn;
      const remaining = Math.max(0, limit - c.enrolled);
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
      return `<tr data-course="${esc(c.courseId)}"><td id="sc-course-${index}"><b>${title(c)}</b> ${c.joined ? tag('已选') : ''}
        <small>${esc(c.term+' · '+c.teacher+' · '+c.credits+' 学分')}</small>
        <small>班号 ${esc(c.sectionCode)} · 开课编号 ${esc(c.courseId)}</small>
        ${source ? `<small>已选平行班 · ${esc(sectionLabel(source))}</small>` : ''}
        <small>选课截止 ${esc(c.addClosesOn)} · 退课截止 ${esc(c.dropClosesOn)}</small>
        ${c.blockedReason&&!c.joined ? `<small class="sc-warn">递补未成功，${esc(c.blockedReason)}。${canAdd&&!source?'请核对后重新申请，满员时会重新排到队尾。':''}</small>`:''}</td>
        <td id="sc-times-${index}">${times}${conflictPreview(preview,c.sessionCount)}
          ${preview?.blockedReason?`<small class="sc-warn">${esc(preview.blockedReason)}</small>`:''}</td>
        <td>${esc(c.enrolled+' / '+limit)}${Ink.gauge(c.enrolled,limit)}<small>${esc(seats)}</small></td>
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
        <div data-roster aria-live="polite"></div></section>`;
      const select = find('select');
      const area = find('[data-roster]');
      let request = 0;
      async function loadRoster() {
        const current = ++request;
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
      function drawRoster({students,changes,rollTaken,cancelledLeaves}) {
        const totals = Object.keys(labels).map(mark=>tag(labels[mark]+' '+students.filter(s=>s.mark===mark).length)).join('');
        const pending = students.filter(s=>s.leaveStatus==='PENDING').length;
        if (!student) {
          const selected = visible[select.selectedIndex];
          selected.pending = pending;
          select.selectedOptions[0].textContent = lessonLabel(selected);
        }
        area.innerHTML = `${student ? '' : `<div class="edu-toolbar sc-summary">${totals}${pending ? tag('请假待审 '+pending) : ''}</div>
          <p>${rollTaken?'名单已按本课次留存，后续选退课不改变本次考勤。':'第一次点名时保存本课次名单。未点名的学生不会记为缺勤。'}</p>`}
          ${students.length ? table(['学生','出勤状态','请假','操作'], students.map(attendanceRow).join('')) : empty('本课次没有考勤名单')}
          ${cancelledLeaves.length ? `<details class="sc-archive">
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
          select.disabled = true;
          try {
            const result = await call('POST','/attendance/'+encodeURIComponent(session.sessionId),
              {studentId:form.dataset.student, version:Number(form.dataset.version), sessionVersion:session.version,
                action:isMark?'MARK':value, mark:isMark?value:null, reason:form.elements.reason?.value});
            if (live()) {
              drawRoster(result);
              toast(value==='LEAVE'?'请假申请已提交':'考勤已更新');
            }
          } finally {select.disabled=false;}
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
    mount.innerHTML = `<section class="edu-card">
      <div class="sc-head"><h2>${exam?'考试安排':'课次一览'}</h2>
        <div class="edu-toolbar">
          <select aria-label="按周筛选" class="input" data-week><option value="">所有周次</option>${weeks.map(w=>option(w,w+' 至 '+shifted(w,6))).join('')}</select>
          ${student?'':'<button type="button" class="btn primary" data-new>新增安排</button>'}
        </div>
      </div>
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
        <div class="edu-toolbar">${rooms.map(r=>tag(esc(r.name+' · '+r.capacity+' 座'))).join('')}</div>
      </details>
      <details class="edu-card"><summary>批量导入${scheduleName}安排</summary>
        <p>每行按开课编号、日期、开始时间、结束时间、教室名称排列，使用制表符或逗号分隔。最多 100 行。</p>
        <form data-batch class="edu-form">
          <label><span>粘贴表格内容</span>
            <textarea class="input" required rows="5" aria-label="批量安排" placeholder="${esc([courses[0]?.courseId||'开课编号',courses[0]?.startsOn||today,'09:00','10:30',rooms[0]?.name||'教室名称'].join(','))}" name="lines"></textarea>
          </label>
          <div class="edu-toolbar"><button type="submit" value="preview" class="btn ghost">检查冲突</button>
            <button type="submit" value="save" class="btn primary" disabled>确认导入</button></div>
          <div role="status" data-preview></div>
        </form>
        <details><summary>查看开课编号</summary>
          ${table(['开课编号','课程','学期','教师'],courses.map(c=>`<tr><td>${esc(c.courseId)}</td><td>${title(c)}<small>班号 ${esc(c.sectionCode)}</small></td><td>${esc(c.term)}</td><td>${esc(c.teacher)}</td></tr>`).join(''))}</details>
      </details>
    </div>`}
    <div class="sc-warn" role="alert" data-errors></div>`;
    const dates = find('.sc-dates');
    const listing = find('[data-list]');
    let weekRows, dateRows;
    function showWeek(focus = null) {
      const week = find('[data-week]').value;
      weekRows = visible.filter(s=>!week || weekStart(s.date)===week);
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
      dates.scrollTop = 0;
      list(focus?.date || '', focus);
    }
    function list(date, focus) {
      dates.querySelectorAll('button').forEach(button => button.setAttribute('aria-pressed', String(button.dataset.date === date)));
      dateRows = date ? weekRows.filter(s=>s.date===date) : weekRows;
      showPage(1, focus ? dateRows.indexOf(focus) : -1);
    }
    function showPage(page, index) {
      const {start, end, controls} = CampusLists.pageWindow(dateRows.length, page, index);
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
            ${exam?'':`<a href="#/campus/attendance?session=${encodeURIComponent(s.sessionId)}">${s.pending?'请假待审 '+esc(s.pending):'考勤'}</a>`}</div></td>`}</tr>`;
      }).join('')) : empty(student?'本周次暂无'+scheduleName+'安排':'暂无'+scheduleName+'安排，可新增单次安排或批量导入');
    }
    listing.onclick = event => {
      const button = event.target.closest('[data-list-page]');
      if (!button || button.disabled) return;
      showPage(Number(button.dataset.listPage));
      listing.querySelector('[data-list-page]:enabled')?.focus({preventScroll:true});
    };
    dates.onclick = event => {
      const button = event.target.closest('[data-date]');
      if (!button || button.getAttribute('aria-pressed')==='true') return;
      list(button.dataset.date);
      button.scrollIntoView({block:'nearest', inline:'nearest'});
    };
    const focusSession = visible.find(s=>s.sessionId===sessionId);
    if (focusSession) find('[data-week]').value=weekStart(focusSession.date);
    showWeek(focusSession);
    if (focusSession) dates.querySelector('button[aria-pressed=true]')?.scrollIntoView({block:'nearest'});
    find('[data-week]').addEventListener('change', () => showWeek());
    if (student) return;
    const editor = find('[data-editor]');
    const errors = find('[data-errors]');
    function displayConflicts(items, scroll = true) {
      if (!items?.length) return;
      errors.innerHTML = `<section class="edu-card"><h3>发现 ${items.length} 处冲突</h3>
        ${table(['本次安排','冲突对象','原因'], items.map(c=>`<tr><td>${esc(c.proposed)}</td><td>${esc(c.other)}</td><td>${esc(c.reasons.join('、'))}</td></tr>`).join(''))}</section>`;
      if (scroll) errors.scrollIntoView({block:'nearest'});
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
          <select name="roomId" class="input">${rooms.map(r=>option(r.roomId,r.name+' · '+r.capacity+' 座',s?.roomId)).join('')}</select></label>
        <label><span>日期</span><input name="date" class="input" type="date" required></label>
        <label><span>开始时间</span><input name="start" class="input" type="time" value="${esc(s?.start.slice(0,5)||'09:00')}" required></label>
        <label><span>结束时间</span><input name="end" class="input" type="time" value="${esc(s?.end.slice(0,5)||'10:30')}" required></label>
        ${s || exam ? '' : '<label><span>连续周数</span><input type="number" name="weeks" min="1" max="52" value="1" required class="input"></label>'}
        <section class="slot-finder">
          <header><button type="button" class="btn ghost" data-find-slots>${glyph('calendar-days')}查找可用时段</button>
            <span>同日提前或推后 3 小时内，每 15 分钟比较一次，保持时长${s||exam?'':'和连续周次'}。</span></header>
          <div data-slots aria-live="polite"></div>
        </section>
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
      const readSlot = () => ({courseId:fields.courseId.value,roomId:fields.roomId.value,date:fields.date.value,
        start:fields.start.value,end:fields.end.value});
      let revision = 0;
      function invalidate() {
        revision++;
        choices.replaceChildren();
        errors.replaceChildren();
      }
      form.addEventListener('input',invalidate);
      form.addEventListener('change',invalidate);
      async function suggest(reason = '') {
        const snapshot = ++revision;
        const slot = readSlot();
        const weeks = Number(fields.weeks?.value || 1);
        errors.replaceChildren();
        const warning = reason ? `<p class="slot-conflict">${esc(reason)}</p>` : '';
        choices.innerHTML = warning + '<p>正在核对课表、考场和学生名单…</p>';
        let plan;
        try {
          plan = await call('POST','/suggestions',{slot,weeks,sessionId:s?.sessionId,version:s?.version});
        } catch (error) {
          if (live() && snapshot===revision) choices.innerHTML = warning + `<p class="slot-conflict">${esc(error.message || '查询失败，请重试')}</p>`;
          return;
        }
        if (!live() || snapshot!==revision || !form.isConnected) return;
        const scope = weeks===1 ? slot.date : `${slot.date} 至 ${plan.lastDate} · 连续 ${weeks} 周`;
        const conflict = plan.conflictWeeks.length ? `原安排在第 ${plan.conflictWeeks.join('、')} 周有冲突。` : '';
        const status = plan.availableStarts ? `${plan.availableStarts} 个可行起点 · 采用后仍需保存`
          : plan.suitableRooms ? '没有共同空档，请更改日期、时间或周数后重试。' : '没有足够座位，请先登记更大的教室。';
        const strip = weeks < 2 ? '' : `<ol class="weekly-checks" aria-label="原安排逐周核对">${
          Array.from({length:weeks},(_,i)=>{
            const busy = plan.conflictWeeks.includes(i+1);
            return `<li${busy?' class="clash"':''}><b>第 ${i+1} 周</b><span>${shifted(slot.date,i*7).slice(5)} · ${busy?'冲突':'无冲突'}</span></li>`;
          }).join('')}</ol>`;
        choices.innerHTML = warning + `<div class="slot-summary"><span>${esc(scope)} · ${plan.enrolled} 人</span>
          <b>${status}</b></div>${!reason && conflict?`<p class="slot-conflict">${esc(conflict)}</p>`:''}${strip}<div data-picker></div><div data-windows></div>`;
        const apply = item=>{
          if (busy || snapshot!==revision || !live() || !form.isConnected) return;
          const fill = source=>{
            fields.roomId.value=source.roomId;
            fields.start.value=source.start.slice(0,5);
            fields.end.value=source.end.slice(0,5);
          };
          fill(item);
          invalidate();
          choices.innerHTML=`<div class="slot-summary"><span>已回填 <b>${esc(span(item))}</b> · ${esc(item.roomName)}，请核对后保存。</span>
            <button type="button" class="btn ghost" data-undo>撤销回填</button></div>`;
          choices.querySelector('[data-undo]').onclick=()=>run(async()=>{
            fill(slot);
            finder.focus();
            await suggest();
          });
          form.querySelector('[type=submit]').focus();
        };
        if (plan.availableStarts) slotPicker(choices.querySelector('[data-picker]'),plan,slot,esc,apply);
        roomTimeline(choices.querySelector('[data-windows]'),plan,slot,room(slot.roomId),esc,apply);
        choices.scrollIntoView({block:'nearest'});
      }
      finder.onclick=()=>{if (form.reportValidity()) run(()=>suggest());};
      form.addEventListener('submit',e=>{
        e.preventDefault();
        run(async()=>{
          invalidate();
          const slot = readSlot();
          const weeks = Number(fields.weeks?.value||1);
          const inputs = [...form.elements].filter(el=>!el.disabled);
          inputs.forEach(el=>el.disabled=true);
          try {
            if (s) {
              await call('PUT','/sessions/'+encodeURIComponent(s.sessionId), {slot,version:s.version});
              done('本次安排已更新');
            } else {
              const rows=Array.from({length:weeks},(_,index)=>({...slot,date:shifted(slot.date,7*index)}));
              await call('POST','/sessions',{kind:exam?'EXAM':'CLASS',rows});
              done('已保存 '+rows.length+' 场安排');
            }
          } catch (error) {
            if (!live() || !error.body?.conflicts?.length) throw error;
            const conflicts = error.body.conflicts;
            const first = conflicts[0];
            const date = shifted(slot.date, (first.row - 1) * 7);
            const when = weeks > 1 ? `第 ${first.row} 周（${date}）` : date + ' ';
            const more = conflicts.length > 1 ? `，另有 ${conflicts.length - 1} 处冲突` : '';
            await suggest(when + first.reasons.join('、') + more + '。本次未保存。');
            displayConflicts(conflicts, false);
          } finally {
            inputs.forEach(el=>el.disabled=false);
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
    batch.elements.lines.addEventListener('input',()=>{
      save.disabled=true;
      description.replaceChildren();
      errors.replaceChildren();
    });
    batch.addEventListener('submit',e=>{
      e.preventDefault();
      run(async()=>{
        const preview=e.submitter?.value!=='save';
        const raw=batch.elements.lines.value;
        const rows=raw.trim().split(/\r?\n/).map((line,i)=>{
          const fields=line.split(/[\t,，]/).map(s=>s.trim());
          const [courseId,date,start,end,name]=fields;
          const target=rooms.find(r=>r.name===name);
          if(fields.length!==5 || !course(courseId) || !target || !/^\d{4}-\d{2}-\d{2}$/.test(date)
             || !/^\d{2}:\d{2}$/.test(start) || !/^\d{2}:\d{2}$/.test(end)) {
            throw new Error('请核对第 '+(i+1)+' 行的开课编号、日期、时间和教室名称');
          }
          return {courseId,roomId:target.roomId,date,start,end};
        });
        save.disabled=true;
        errors.replaceChildren();
        const result=await call('POST','/sessions',{kind:exam?'EXAM':'CLASS',rows,preview});
        if (!live()) return;
        if(!preview) return done('已导入 '+result.saved.length+' 场安排');
        if(raw!==batch.elements.lines.value) return;
        if(result.conflicts.length) {
          description.textContent='请修正后重新检查。';
          displayConflicts(result.conflicts);
        } else {
          description.textContent='已核对 '+rows.length+' 场，未发现冲突。';
          save.disabled=false;
        }
      });
    });
  }

  return {render};
})();

