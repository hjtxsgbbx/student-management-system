/* Campus routes share the same login, request lifetime and keyboard navigation as the gradebook. */
const CampusUI = (() => {
  const titles = {
    home:'教务概览', staff:'教师管理', terms:'学期与开课', handoff:'授课交接',
    directory:'学籍与专业', alerts:'异常与记录', notices:'站内通知', timetable:'课程表',
    exams:'考试安排', attendance:'考勤与请假', enroll:'选课与候补', weights:'分项成绩',
    reviews:'成绩复核', attempts:'补考与重修', transcript:'学期成绩单'
  };
  const roles = {
    ADMIN:['home','staff','terms','handoff','directory','alerts','timetable','exams','enroll','attendance','reviews','attempts','transcript','notices'],
    TEACHER:['home','timetable','attendance','weights','reviews','attempts','exams','enroll','alerts','notices'],
    STUDENT:['home','timetable','enroll','attendance','exams','weights','reviews','attempts','transcript','notices']
  };
  const icons = {
    home:'layout-dashboard',staff:'users-round',terms:'book-open',handoff:'users-round',
    directory:'graduation-cap',alerts:'clipboard-list',notices:'file-text',timetable:'calendar-days',
    exams:'notebook-pen',attendance:'users-round',enroll:'book-open',weights:'chart-no-axes-column-increasing',
    reviews:'file-check-2',attempts:'refresh-cw',transcript:'file-text'
  };
  const title = (tab, role) => role==='ADMIN' && tab==='transcript' ? '培养清单' :
    tab==='home' && role!=='ADMIN' ? '校园服务' : tab==='alerts' && role!=='ADMIN' ? '名单异常' : titles[tab];
  const commands = role => (roles[role]||[]).map(k=>({label:title(k,role),to:'#/campus/'+k,icon:icons[k],hint:'校园服务'}));
  const link = active => `<a href="#/campus/home" class="campus-nav" aria-label="校园服务">${glyph('calendar-days')}<span>校园<span class="edu-wide">服务</span></span></a>`;
  const day = value => String(value || '').slice(0,10);
  const time = value => String(value || '').slice(0,5);
  const stamp = value => esc(String(value || '').slice(0,16).replace('T',' '));
  const blank = msg => `<div class="edu-empty"><span class="quiet-water" aria-hidden="true"></span>${esc(msg)}</div>`;
  const card = (heading,html) => `<section class="edu-card"><h2>${esc(heading)}</h2>${html}</section>`;
  const badge = (text,warm=false) => `<span class="edu-tag${warm?' warm':''}">${esc(text)}</span>`;
  const field = (label,name,attr='maxlength="64"') => `<label><span>${esc(label)}</span><input class="input" name="${name}" ${attr} required></label>`;
  const options = (items,value,label) => items.map(x=>`<option value="${esc(x[value])}">${esc(label(x))}</option>`).join('');
  const pick = (label,name,items,placeholder='请选择') => `<label><span>${esc(label)}</span><select class="input" name="${name}" required><option value="">${placeholder}</option>${items}</select></label>`;
  const form = (action,fields,label,hint='') => `<form class="edu-form" data-office="${action}">${fields}${hint?`<p class="edu-hint">${hint}</p>`:''}
    <p class="edu-error" role="alert"></p><button class="btn primary" type="submit">${label}</button></form>`;
  const table = (heads,rows,msg='暂无记录') => !rows.length ? blank(msg) : `<div class="edu-table-wrap" role="region" aria-label="${esc(heads[0])}列表" tabindex="0"><table>
    <thead><tr>${heads.map(x=>`<th scope="col">${esc(x)}</th>`).join('')}</tr></thead>
    <tbody>${rows.map(r=>`<tr>${r.map(x=>`<td>${x}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
  const navigate = tab => go('#/campus/'+tab);
  const jump = (tab,text,sub) => `<a class="edu-jump" href="#/campus/${tab}">${glyph(icons[tab])}<span><b>${esc(text)}</b>${sub?`<small>${esc(sub)}</small>`:''}</span></a>`;
  const schedule = ['attendance','timetable','exams','enroll'];
  const results = ['reviews','attempts','weights','transcript'];

  // The shell is replaced on every tab change. Remember only this login's
  // menu position, independently of the scroll position of the main page.
  const menuPositions = new WeakMap();
  function bindMenuPosition(user) {
    const side = app.querySelector('#app-sidebar');
    const current = side.querySelector('.edu-side-link[aria-current]');
    const remember = () => {
      if (side.clientHeight) menuPositions.set(user, side.scrollTop);
    };
    function restore() {
      if (!side.clientHeight) return;
      side.scrollTop = menuPositions.get(user) || 0;
      // A deep link or keyboard shortcut may select an item outside the menu.
      const top = side.getBoundingClientRect().top + side.clientTop;
      const bottom = top + side.clientHeight;
      const item = current.getBoundingClientRect();
      if (item.top < top) side.scrollTop -= top - item.top;
      else if (item.bottom > bottom) side.scrollTop += item.bottom - bottom;
      if (compactShell.matches) current.focus({preventScroll:true});
    }
    side.addEventListener('scroll', remember, {passive:true});
    side.addEventListener('click', remember);
    app.querySelector('.side-toggle').addEventListener('click', restore);
    restore();
  }

  async function render(tab) {
    const user = Store.me, role = user.role, admin=role==='ADMIN', tabs=roles[role];
    if (!tabs?.includes(tab)) { navigate('home'); return; }
    const nav = tabs.map(k=>`<a href="#/campus/${k}" class="edu-side-link" ${k===tab?'aria-current="page"':''}>${glyph(icons[k])}${title(k,role)}</a>`).join('');
    const chooser = `<label class="edu-chooser">${glyph('layout-dashboard')}<select aria-label="切换校园功能" class="input">${tabs.map(k=>`<option value="${k}" ${k===tab?'selected':''}>${title(k,role)}</option>`).join('')}</select></label>`;
    app.innerHTML = shell({activeKey:'campus',topTitle:title(tab,role),sideTitle:admin?'教务中心':'校园服务',
      sideHtml:`<nav class="edu-side" aria-label="校园功能">${nav}</nav>`,
      mobileNav:`<div class="edu-path">${chooser}</div>`,
      body:`<div class="edu" data-area="${tab}">
        ${tab==='home'?'':pageIntro(admin?'教务中心':'校园服务',title(tab,role))}
        <div id="campus-view"><div class="edu-empty" role="status">正在读取${title(tab,role)}…</div></div></div>`});
    bindShell();
    if (role!=='STUDENT') {
      bindMenuPosition(user);
      app.querySelector('.edu-chooser select').onchange = e=>navigate(e.target.value);
    }
    const root = app.querySelector('#campus-view');
    const view = Enterprise.scope(root);
    const active = () => view.current();
    const reload = () => { if(active()) return render(tab); };
    const ctx={root,tab,role,user,active,reload,navigate,api:(...args)=>Enterprise.request(view,...args),esc,toast};
    try {
      if (role==='STUDENT' && tab==='home') {
        root.innerHTML=Daybook.services();
        root.querySelector('.svc-search').onclick=()=>app.querySelector('.quick-jump').click();
        Daybook.restore('home');
        return;
      }
      if (schedule.includes(tab)) {
        await ScheduleUI.render(ctx);
        return active() ? root : null;
      }
      if (results.includes(tab)) {
        const sheet = new URLSearchParams(location.hash.split('?')[1] || '').get('sheet');
        await ResultsUI.render(ctx, sheet);
        return active() ? root : null;
      }
      const data = await ctx.api('GET','/api/campus/'+(['directory','notices'].includes(tab)?tab:'overview'));
      if (!active()) return;
      if (role==='STUDENT') Daybook.updateInbox(data);
      if (admin && ['home','terms','handoff'].includes(tab)) applyRoomLimits(data);
      root.innerHTML=officePage(ctx,data);
      bindOffice(ctx,data);
    } catch (error) {
      if (!active()) return;
      root.innerHTML=blank(error.message || '暂时无法读取，请重试')+'<button class="btn" id="edu-retry">重新加载</button>';
      root.querySelector('#edu-retry').onclick=reload;
    }
  }

  function issues(data) {
    const today = nowText().slice(0,10);
    return data.courses.flatMap(c=>{
      const out=[];
      if (!c.teacher_name) out.push(['待分配教师',c,'handoff']);
      if (!c.term_id) out.push(['未归入学期',c,'terms']);
      if (c.drafts>0 && c.ends_on && day(c.ends_on)<today) out.push(['学期已结束，成绩未公布',c,'handoff']);
      return out;
    });
  }

  function noticeList(d,role,limit=150) {
    return d.notices.slice(0,limit).map(n=>`<button type="button" class="edu-notice" data-notice="${esc(n.notice_id)}" data-to="${roles[role].includes(n.tab_name)?n.tab_name:'home'}">
      <i class="letter${n.seen_at?' opened':''}" aria-hidden="true"></i>${badge(n.seen_at?'已读':'未读',!n.seen_at)}<span>${esc(n.summary)}<small>${stamp(n.sent_at)}</small></span></button>`).join('') || blank('没有新通知。课程安排和处理结果会出现在这里。');
  }

  const noticeRows = (d,role) => d.notices.length ? noticeList(d,role)
    : '<p role="status" id="notice-empty">没有符合条件的通知</p>';
  const studentPage = d => '<div id="student-rows">'+studentRows(d.students)+'</div>';

  function bindAgenda(root, sessions) {
    const today = nowText().slice(0,10);
    const upcoming = sessions.filter(s=>day(s.session_date)>=today);
    const strip = root.querySelector('.agenda-days');
    const body = root.querySelector('.agenda-list');
    const reset = root.querySelector('.agenda-reset');
    const days = Array.from({length:7}, (_,i) => {
      const date = new Date(today+'T12:00:00Z');
      date.setUTCDate(date.getUTCDate()+i);
      const key = date.toISOString().slice(0,10);
      const rows = upcoming.filter(s=>day(s.session_date)===key);
      return {key,rows,label:i ? '周'+'日一二三四五六'[date.getUTCDay()] : '今天'};
    });
    const peak = Math.max(1,...days.map(d=>d.rows.length));
    strip.innerHTML = days.map(({key,rows,label})=>`<button type="button" aria-label="${key}，${rows.length} 场">
      <span>${label}</span><b>${key.slice(-2)}</b>
      <i aria-hidden="true"><i style="width:${100*rows.length/peak}%"></i></i>
    </button>`).join('');
    let selected = -1;
    const buttons = [...strip.children];
    function show(index) {
      selected = index;
      const date = days[index];
      const rows = date ? date.rows : upcoming.slice(0,4);
      reset.setAttribute('aria-pressed',String(!date));
      buttons.forEach((b,i)=>b.setAttribute('aria-pressed',String(i===index)));
      const summary = date ? `${date.key.slice(5)} · ${rows.length} 场安排` : `近期 ${rows.length} 场`;
      body.innerHTML = `<span class="sr-only">${summary}</span>` + (rows.map(s=>`<a href="#/campus/${s.kind==='EXAM'?'exams':'timetable'}" class="edu-event">
        <time>${esc(day(s.session_date).slice(5))}<small>${esc(time(s.starts_at))}</small></time>
        <span>${esc(s.course_name)}<small>${esc(s.room)} · ${esc(time(s.starts_at))}–${esc(time(s.ends_at))}</small></span>
        ${badge(s.kind==='EXAM'?'考试':'上课',s.kind==='EXAM')}</a>`).join('') ||
        `<p>${date ? date.key.slice(5)+' 当天没有课程或考试' : '暂无日程，可从课程表查看其他日期。'}</p>`);
    }
    buttons.forEach((button,i)=>button.onclick=()=>show(selected===i?-1:i));
    reset.onclick = () => show(-1);
    show(-1);
  }

  function overview({role,user},d) {
    const admin=role==='ADMIN', teacher=role==='TEACHER';
    const unread=d.unread ?? d.notices.filter(n=>!n.seen_at).length;
    const today=nowText().slice(0,10);
    const term=d.terms.find(t=>day(t.starts_on)<=today && day(t.ends_on)>=today);
    const exceptions=(d.exceptions||[]).length+(admin?issues(d).length:0);
    const metrics = admin ? [['教师','staff',d.staff.length],['在册学生','directory',d.students],['开课记录','terms',d.courses.length],['待处理异常','alerts',exceptions]] :
      [['我的课程','enroll',d.courses.length],['课表安排','timetable',d.sessions.filter(x=>x.kind==='CLASS').length],['考试','exams',d.sessions.filter(x=>x.kind==='EXAM').length],['未读通知','notices',unread]];
    const picks = admin ? [['reviews','成绩审批',d.pending+' 项申请待审'],['terms','安排开课','新学期与课程目录'],['handoff','授课交接','查看教师和班级安排'],['notices','站内通知',unread+' 条未读']] :
      teacher ? [['weights','分项录分','权重与成绩确认'],['reviews','复核与更正','回复学生和申请更正'],['alerts','名单异常',exceptions+' 项需核查'],['attendance','课堂点名','处理请假与补签']] :
      [['enroll','选课中心','名额与候补进度'],['reviews','申请复核','查看回复与进度'],['transcript','学期成绩单','学分、绩点与培养进度'],['attendance','申请请假','考勤与处理结果']];
    return `<div class="shan-overview"><section class="edu-hero"><span>${esc(term?.title || '校园服务')}　/　${admin?'教务中心':teacher?'教师服务':'学生服务'}</span>
      <h1>${admin?'教务概览':'你好，'+esc(user.name)}</h1><a href="#/campus/${admin?'terms':'timetable'}">${glyph(admin?'plus':'calendar-days')}${admin?'开设课程':'查看课表'}</a></section>
      <div class="edu-metrics">${metrics.map(([name,k,n])=>`<a href="#/campus/${k}">${glyph(icons[k])}<span>${name}</span><strong>${n}</strong></a>`).join('')}</div>
      </div>
      <div class="edu-grid">${card('常用操作','<div class="edu-picks">'+picks.map(p=>jump(...p)).join('')+'</div>')}
      <section class="edu-card agenda">
        <header><h2>近期日程</h2><button type="button" class="agenda-reset">最近四场</button></header>
        <div class="agenda-days" role="group" aria-label="未来七天，按日期查看安排"></div>
        <div class="agenda-list" aria-live="polite"></div>
      </section></div>
      ${card('全部服务',`<div class="edu-all">${roles[role].slice(1).map(k=>jump(k,title(k,role))).join('')}</div>`)}
      ${d.notices.length?card('最近通知',noticeList(d,role,4)):''}`;
  }

  const identityFields = () => field('课程代码','code','maxlength="20" pattern="[A-Z0-9\\-]{2,20}" placeholder="如 DB-201"')+
    field('课程名称','name','maxlength="100"');
  const windowFields = (c={}) => [
    ['选课开放日','addOpensOn',c.add_opens_on],['选课截止日','addClosesOn',c.add_closes_on],
    ['退课截止日','dropClosesOn',c.drop_closes_on]
  ].map(([label,key,value])=>`<label><span>${label}</span><input class="input" type="date" name="${key}"
    min="1900-01-01" max="${esc(day(c.ends_on)||'2200-12-31')}" value="${esc(day(value))}"></label>`).join('');
  const windowHelp = '开放日留空即刻开放，截止日留空默认到学期末。起止日期都含当天。';
  const windowInput = input => ({addOpensOn:input.addOpensOn||null,addClosesOn:input.addClosesOn||null,
    dropClosesOn:input.dropClosesOn||null});

  const seatLimit = (capacity,room) => room ? Math.min(capacity,room.room_capacity) : capacity;
  function applyRoomLimits({courses,sessions}) {
    // Both classes and exams constrain admissions, even when they use different rooms.
    const smallest=new Map();
    for (const session of sessions) {
      const current=smallest.get(session.course_id);
      if (!current || session.room_capacity<current.room_capacity) smallest.set(session.course_id,session);
    }
    for (const c of courses) {
      c.smallestRoom=smallest.get(c.course_id);
      c.seats=seatLimit(c.capacity,c.smallestRoom);
    }
  }

  const capacityField = (value=40) => field('选课容量','capacity',
    `type="number" min="1" max="5000" step="1" value="${esc(value)}"`);

  function bindCapacity(edit,c,today) {
    const input=edit.elements.capacity, preview=edit.querySelector('#capacity-preview');
    const room=c.smallestRoom;
    input.min=Math.max(1,c.members);
    input.readOnly=day(c.ends_on)<day(today);
    input.setAttribute('aria-describedby',preview.id);
    function update() {
      const capacity=input.valueAsNumber;
      preview.className=input.validity.valid?'edu-hint':'edu-error';
      if (!input.validity.valid) {
        preview.textContent=capacity<c.members && c.members>0 ?
          `已有 ${c.members} 人在册，选课容量不能低于 ${c.members} 人。` : '请输入 1 至 5000 之间的整数。';
        return;
      }
      const seats=seatLimit(capacity,room);
      let message=`实际名额 ${seats} 人，已选 ${c.members} 人。`;
      if (seats<capacity) message+=`${room.kind==='EXAM'?'考场':'上课教室'}「${room.room}」只有 ${seats} 个座位。`;
      if (input.readOnly) message+='学期已结束，不能调整选课容量。';
      else if (seats>c.seats) message+='选课开放期间，新增名额将按候补票号依次递补。';
      preview.textContent=message;
    }
    input.oninput=update;
    update();
  }

  function officePage(ctx,d) {
    const {tab,role}=ctx;
    if (tab==='home') return overview(ctx,d);
    if (tab==='notices') {
      return card('站内通知 · '+d.unread+' 条未读',`<form id="edu-search" class="collection-tools">
        <label class="input-wrap">${ICON.search}<input class="input" type="search" name="query" maxlength="100" placeholder="搜索通知" aria-label="搜索通知"></label>
        <button type="submit" class="btn">查找</button>
        <button type="button" class="btn ghost" id="only-unread" aria-pressed="false">只看未读</button>
      </form><div id="list-content">${noticeRows(d,role)}${CampusLists.pager(d)}</div>`);
    }
    if (tab==='directory') return directoryPage(d);
    if (tab==='alerts') {
      const isAdmin=role==='ADMIN';
      const exceptions=table(['课程','班级','学生','任课教师','处理方式'],d.exceptions.map(r=>[
        esc(r.course_name),esc(r.class_name),esc(r.student_name)+' · '+esc(r.sno),esc(r.owner_name),
        isAdmin?'待任课教师提交补录':'<a href="#/campus/reviews">申请补录</a>']),'已公布班级没有未处理的空分记录。');
      const alerts=issues(d);
      return card('公布后缺分 · '+d.exceptions.length,exceptions)+(isAdmin?
        card('开课异常 · '+alerts.length,table(['原因','课程','任课教师','处理'],alerts.map(([why,c,k])=>[
          badge(why,true),esc(c.name),esc(c.teacher_name||'尚未指派'),`<a href="#/campus/${k}">${k==='terms'?'归入学期':'查看授课'}</a>`]),'暂未发现开课异常。'))+
        card('教务操作记录',table(['操作时间','操作人','事项','详情'],d.log.map(r=>[stamp(r.created_at),esc(r.actor),esc(r.action_name),esc(r.details)]))):'');
    }
    const teachers=options(d.staff.filter(t=>!t.disabled_at),'teacher_id',t=>t.name+' · '+t.login_name);
    const roster = table(['教师','所属院系','课程数','账号状态','操作'],d.staff.map(t=>[
      `<b>${esc(t.name)}</b><small>${esc(t.login_name)}</small>`,esc(t.department),t.assigned_count,
      badge(t.disabled_at?'已停用':'使用中',!!t.disabled_at),
      t.assigned_count>0?'<a href="#/campus/handoff">先交接</a>':`<button class="btn" type="button" data-state="${esc(t.teacher_id)}">${t.disabled_at?'启用':'停用'}</button>`]));
    if (tab==='staff') return card('新建教师账号',form('staff',
        field('姓名','name')+field('登录名','login','pattern="[A-Za-z][A-Za-z0-9._\\-]{2,39}" placeholder="以字母开头，3 至 40 位"')+field('所属院系','department'),
        '建立账号','初始口令仅在创建成功后显示一次。停用前需先交接全部课程。'))+card('教师名册',roster);
    const list = table(['课程','课程代码','学期','任课教师','选课人数','学分',...(tab==='terms'?['选课与退课']:[])],d.courses.map(c=>[
      `<b>${esc(c.name)}</b>`,esc(c.subject_code||c.code),esc(c.term_title||'未归档'),esc(c.teacher_name),
      c.members+' / '+esc(c.seats||'—')+Ink.gauge(c.members,c.seats)+
        (c.seats<c.capacity?`<small>设定容量 ${esc(c.capacity)} 人</small>`:''),esc(c.credits??'—'),
      ...(tab==='terms'?[c.term_id?`选课 ${esc(day(c.add_opens_on)||'立即')} 至 ${esc(day(c.add_closes_on||c.ends_on))}
        <small>退课至 ${esc(day(c.drop_closes_on||c.ends_on))}</small>
        <button type="button" class="btn" data-edit-offering="${esc(c.course_id)}">修改开课</button>`:'待归档']:[])]));
    if (tab==='handoff') return card('交接授课任务',form('handoff',
      pick('原课程与教师','courseId',options(d.courses,'course_id',c=>[c.name,c.term_title||c.code,c.teacher_name].join(' · ')))+
      pick('接任教师','to',teachers),'确认交接','接任教师将获得本门课程的操作权限。原教师不再有权修改，历史操作人保持原样。'))+card('授课安排',list);
    const modes = `<label><span>办理方式</span><select name="mode" class="input">
      <option value="new">新开课程</option><option value="repeat">沿用课程或开平行班</option><option value="archive">旧课归入学期</option></select></label>`;
    return card('开课安排',form('offering',modes+pick('参考课程','ref','')+
      pick('学期','termId',options(d.terms,'term_id',t=>t.title))+pick('授课教师','teacherId',teachers)+
      identityFields()+
      field('学分','credits','type="number" step=".1" min=".1" max="999.9" value="3"')+
      capacityField()+
      windowFields()+'<div class="course-preview" aria-hidden="true"></div>',
      '确认开课','同学期同代码可分教师开平行班，名称和学分须一致。沿用课程只复制基本资料，归档旧课保留原成员和成绩。'+windowHelp))+
      card('新建学期',form('term',field('学期名称','title','maxlength="60" placeholder="如 2027 春季学期"')+
        field('开始日期','start','type="date"')+field('结束日期','end','type="date"'),'添加学期'))+
      card('学期日历',table(['名称','开始','结束'],d.terms.map(t=>[esc(t.title),day(t.starts_on),day(t.ends_on)])))+
      card('课程目录','<div id="offering-editor"></div>'+list);
  }

  const studentRows = list => table(['学号','姓名','当前班级','操作'],list.map(s=>[
    esc(s.sno),esc(s.name),esc(s.class_name||'暂未分班'),s.class_id?`<button type="button" class="btn" data-transfer="${esc(s.student_id)}">转班</button>`:'—']),'没找到匹配的学生。');

  function directoryPage(d) {
    const classes=options(d.classes,'class_id',c=>c.name);
    return card('班级归属',form('program',pick('行政班','classId',classes)+field('院系','faculty','maxlength="80"')+
      field('专业','major','maxlength="80"')+field('入学年','year','type="number" min="1900" max="2200"'),'保存归属'))+
      card('专业与年级',table(['班级','院系','专业','入学年','人数'],d.classes.map(c=>[esc(c.name),esc(c.faculty||'—'),esc(c.major||'—'),esc(c.entry_year||'—'),c.members])))+
      card('在册学生',`<form class="edu-toolbar" id="edu-search"><input type="search" class="input" name="query" maxlength="100" placeholder="学号、姓名或班级" aria-label="查找学生"><button class="btn">查找</button></form>
        <div id="list-content">${studentPage(d)}${CampusLists.pager(d)}</div>
        <div id="transfer-box"></div>`)+
      card('转班记录',table(['生效日','学生','原班级','新班级','原因','经办人'],d.changes.map(x=>[
        day(x.effective_on),esc(x.student_name||'已离校'),esc(x.old_class),esc(x.new_class),esc(x.reason),esc(x.actor)])));
  }

  function bindOffice(ctx,d) {
    const {root,active,api,reload}=ctx;
    if (ctx.tab==='home') {
      bindAgenda(root,d.sessions);
      if (ctx.role==='ADMIN') Insights.capacity(root,d.courses.map(c=>({...c,capacity:c.seats})));
    }
    if (ctx.tab!=='home') {
      const headings = [...root.querySelectorAll(':scope > .edu-card > h2')];
      if (headings.length > 1) {
        const index = document.createElement('nav');
        index.className = 'section-index-links';
        index.setAttribute('aria-label','页内导航');
        headings.forEach(heading => {
          heading.tabIndex = -1;
          const button = document.createElement('button');
          button.type = 'button';
          button.textContent = heading.textContent.split(' · ')[0];
          button.setAttribute('aria-label', '定位到' + button.textContent);
          button.onclick = () => {
            heading.focus({preventScroll:true});
            heading.closest('.edu-card').scrollIntoView({block:'start'});
          };
          index.append(button);
        });
        root.prepend(index);
      }
    }
    if (ctx.tab==='notices') CampusLists.bind(ctx,d,result=>noticeRows(result,ctx.role));
    if (ctx.tab==='directory') CampusLists.bind(ctx,d,result=>studentPage(result));
    const base='/api/campus';
    const offering=root.querySelector('[data-office="offering"]');
    if (offering) {
      const fields=offering.elements;
      const preview=CoverPicker.attach(offering.querySelector('.course-preview'),fields.namedItem('name'),fields.code);
      offering.coverSelection=preview;
      function setMode() {
        const mode=fields.mode.value;
        fields.ref.disabled=mode==='new';
        fields.ref.parentElement.hidden=mode==='new';
        fields.ref.innerHTML='<option value="">请选择</option>'+options(d.courses.filter(c=>mode==='archive'?!c.term_id:c.term_id),'course_id',
          c=>[c.subject_code||c.code,c.name,c.term_title,c.teacher_name].filter(Boolean).join(' · '));
        for (const key of ['code','name','teacherId']) {
          fields[key].disabled=mode==='archive';
          fields[key].value='';
        }
        for (const key of ['addOpensOn','addClosesOn','dropClosesOn']) fields[key].value='';
        preview.reset();
      }
      fields.mode.onchange=setMode;
      fields.termId.onchange=()=>{
        const term=d.terms.find(t=>t.term_id===fields.termId.value);
        for (const key of ['addOpensOn','addClosesOn','dropClosesOn'])
          fields[key].max=day(term?.ends_on)||'2200-12-31';
      };
      fields.ref.onchange=()=>{
        const course=d.courses.find(c=>c.course_id===fields.ref.value);
        if (!course) return;
        fields.code.value=course.subject_code||course.code;
        fields.namedItem('name').value=course.name;
        fields.teacherId.value=course.owner_teacher_id;
        fields.credits.value=course.credits??3;
        fields.capacity.value=course.capacity??Math.max(course.members,40);
        preview.reset(course.cover_key);
      };
      setMode();
      const editor=root.querySelector('#offering-editor');
      root.querySelectorAll('[data-edit-offering]').forEach(button=>button.onclick=()=>{
        const c=d.courses.find(row=>row.course_id===button.dataset.editOffering);
        const locked=c.members>0||c.drafts>0;
        editor.innerHTML=`<h3>${esc(c.term_title)} · ${esc(c.name)} · ${esc(c.teacher_name)}</h3>`+
          form('edit-offering',identityFields()+capacityField(c.capacity)+'<p id="capacity-preview" role="status"></p>'+
            windowFields(c)+'<button type="button" class="btn ghost">取消</button>',
            '保存修改','已有教学记录或列入培养清单的课程须保留原名称和代码。'+windowHelp);
        const edit=editor.querySelector('form');
        edit.dataset.course=c.course_id;
        edit.elements.code.value=c.code;
        edit.elements.namedItem('name').value=c.name;
        edit.elements.code.readOnly=edit.elements.namedItem('name').readOnly=locked;
        bindCapacity(edit,c,d.today);
        edit.querySelector('button[type=button]').onclick=()=>{editor.replaceChildren();button.focus();};
        editor.scrollIntoView({block:'start'});
        (locked?edit.elements.capacity:edit.elements.code).focus({preventScroll:true});
      });
    }
    const program=root.querySelector('[data-office="program"]');
    if (program) program.elements.classId.onchange=()=>{
      const item=d.classes.find(c=>c.class_id===program.elements.classId.value);
      program.elements.faculty.value=item?.faculty||'';
      program.elements.major.value=item?.major||'';
      program.elements.year.value=item?.entry_year||'';
    };
    root.onclick=async e=>{
      const btn=e.target.closest('button');
      if(!btn || btn.disabled || !active()) return;
      const {notice,state,transfer}=btn.dataset;
      if(transfer) {
        const s=d.students.find(x=>x.student_id===transfer), box=root.querySelector('#transfer-box');
        box.innerHTML=`<h3>${esc(s.name)} · ${esc(s.class_name)}</h3>`+form('transfer',
          pick('转入班级','classId',options(d.classes.filter(x=>x.class_id!==s.class_id),'class_id',c=>c.name))+
          field('转班原因','reason','maxlength="240"'),'确认转班','即日生效，已加入课程的历史班级保持不变。');
        box.dataset.student=transfer;
        box.querySelector('select').focus();
        return;
      }
      if(!notice && !state) return;
      btn.disabled=true;
      try {
        if(notice) {
          await api('POST',base+'/notices/'+encodeURIComponent(notice)+'/read',{});
          if (active()) {
            const item=d.notices.find(n=>n.notice_id===notice);
            if (item && !item.seen_at) {
              item.seen_at=nowText();
              d.unread=Math.max(0,d.unread-1);
            }
            if (ctx.role==='STUDENT') Daybook.updateInbox(d);
            navigate(btn.dataset.to);
          }
        } else {
          const person=d.staff.find(t=>t.teacher_id===state);
          const enabled=!!person.disabled_at;
          if (!enabled && !await confirmAction('停用 '+person.name+' 的账号并撤销其现有登录？')) return;
          await api('PUT',base+'/teachers/'+encodeURIComponent(state)+'/state',{enabled});
          if(active()) await reload();
        }
      } catch(err){if(active()) toast(err.message,true);}
      finally {btn.disabled=false;}
    };
    root.onsubmit=async e=>{
      const form=e.target, task=form.dataset.office;
      if(!task || !active()) return;
      e.preventDefault();
      const btn=form.querySelector('button[type=submit]'), err=form.querySelector('.edu-error');
      if(btn.disabled) return;
      const input=Object.fromEntries(new FormData(form));
      const post=(route,body)=>api('POST',base+route,body);
      err.textContent='';
      btn.disabled=true;
      try {
        switch(task) {
          case 'staff': {
            const account=await post('/teachers',input);
            if (!active()) return;
            const receipt=document.createElement('dialog');
            receipt.className='edu-receipt';
            receipt.innerHTML=`<h2>教师账号已创建</h2><p>登录名　${esc(account.loginName)}</p>
              <p>初始口令仅显示一次，请安全交付。</p><code>${esc(account.initialPassword)}</code>
              <button class="btn primary" type="button">完成</button>`;
            root.append(receipt);
            receipt.querySelector('button').onclick=()=>receipt.close();
            receipt.onclose=()=>{receipt.remove();if(active()) reload();};
            receipt.showModal();
            return;
          }
          case 'term': await post('/terms',input); break;
          case 'offering': {
            const f=form.elements;
            const body={...windowInput(input),code:f.code.value,name:f.namedItem('name').value,termId:input.termId,
              teacherId:f.teacherId.value,capacity:Number(input.capacity),credits:Number(input.credits)};
            if(input.mode==='archive') body.existingId=input.ref;
            else body.coverKey=offering.coverSelection.key();
            await post('/offerings',body); break;
          }
          case 'edit-offering': {
            const c=d.courses.find(row=>row.course_id===form.dataset.course);
            await api('PUT',base+'/offerings/'+encodeURIComponent(c.course_id),{...windowInput(input),
              code:input.code,name:input.name,capacity:Number(input.capacity),
              expectedTeacherId:c.owner_teacher_id,revision:c.revision});
            break;
          }
          case 'program': await api('PUT',base+'/programs/'+encodeURIComponent(input.classId),
              {faculty:input.faculty,major:input.major,year:Number(input.year)}); break;
          case 'transfer': {
            const s=d.students.find(x=>x.student_id===form.parentElement.dataset.student);
            await post('/students/'+encodeURIComponent(s.student_id)+'/transfer',{...input,expectedClassId:s.class_id}); break;
          }
          case 'handoff': {
            const c=d.courses.find(x=>x.course_id===input.courseId);
            const teacher=d.staff.find(x=>x.teacher_id===input.to);
            if (!await confirmAction('将《'+c.name+'》从 '+c.teacher_name+' 交接给 '+teacher.name+'？')) return;
            await post('/courses/'+encodeURIComponent(c.course_id)+'/handoff',{from:c.owner_teacher_id,to:input.to});break;
          }
          default:return;
        }
        if(active()) {toast('已保存');await reload();}
      } catch(error) {
        if(active()) err.textContent=error.body?.fieldErrors?.[0]?.reason||error.message||'操作失败，请刷新核对。';
      } finally {btn.disabled=false;}
    };
  }
  return {render,link,commands};
})();
