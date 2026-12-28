/* Academic requests use the same view lifetime and session as the rest of the campus. */
window.AcademicUI = (() => {
  'use strict';
  const base = '/api/academic';
  const kinds = {DEFER:'缓考', CREDIT:'学分超限', CONFLICT:'冲突选课', APPEAL:'抽签复核',
    MOVE:'调课', CANCEL:'停课', EXTRA:'补课'};
  const states = {TEACHER:'待教师审核', OFFICE:'待教务审核', APPROVED:'已通过', REJECTED:'已驳回',
    WITHDRAWN:'已撤回', APPLIED:'已预选', WAITING:'候补', ENROLLED:'已录取', INELIGIBLE:'未录取'};
  const shortDate = v => String(v || '').slice(0,10);
  function progressTrail(request) {
    const {status,kind,teacher_at,teacher_note}=request;
    const steps=['已提交'];
    // Only deferral needs a teacher decision. A rejected request stores
    // the final reviewer in reviewed_by, while a withdrawal has no reviewer.
    const teacherRejected=status==='REJECTED' && kind==='DEFER' && request.teacher_id
      && request.reviewed_by===request.teacher_id;
    if (kind==='DEFER') {
      if (status==='TEACHER') steps.push('待教师初审');
      else if (teacherRejected) steps.push('教师驳回');
      else if (teacher_at || teacher_note) steps.push('教师通过');
    }
    if (status==='TEACHER') steps.push('通过后转教务');
    if (status==='OFFICE') steps.push('待教务审批');
    if (status==='APPROVED') steps.push('教务通过');
    if (status==='REJECTED' && !teacherRejected) steps.push('教务驳回');
    if (status==='WITHDRAWN') steps.push('本人撤回');
    const current=status==='TEACHER'?1:steps.length-1;
    return '<ol class="ac-trail" aria-label="办理进度">'+steps.map((label,index)=>
      '<li'+(index===current?' aria-current="step"':'')+(index>current?' class="ac-future"':'')+'>'+label+'</li>'
    ).join('')+'</ol>';
  }
  const button = (caption, attrs='', cls='primary') => '<button class="btn '+cls+'" '+attrs+'>'+caption+'</button>';
  const label = (name,control) => '<label><span>'+name+'</span>'+control+'</label>';
  const field = (name,title,type='text',attrs='required') => label(title,
    '<input class="input" name="'+name+'" type="'+type+'" '+attrs+'>');
  const memo = (name,title) => label(title,'<textarea class="input" rows="2" maxlength="500" required name="'+name+'"></textarea>');
  const card = (title,content) => '<section class="edu-card"><h2>'+title+'</h2>'+content+'</section>';
  const empty = msg => '<p class="ac-empty">'+msg+'</p>';
  // Each route gets a new root. Drafts survive desk updates, never a sign-out or route change.
  const drafts=new WeakMap();
  const retryDrafts=new WeakMap();
  function dirty() {
    const root=document.getElementById('campus-view');
    return !!(drafts.get(root)?.size || retryDrafts.get(root)?.size || root?.querySelector('.ac-form[data-edited]') ||
      root?.querySelector('[data-online] textarea')?.value.trim());
  }
  const busy=()=>!!document.querySelector('#campus-view :is(.ac-desk,[data-online])[aria-busy="true"]');

  const minutes=t=>typeof t==='string' && /^(?:[01]\d|2[0-3]):[0-5]\d(?::00(?:\.0{1,9})?)?$/.test(t)
    ?Number(t.slice(0,2))*60+Number(t.slice(3,5)):NaN;
  const time=m=>String(Math.floor(m/60)).padStart(2,'0')+':'+String(m%60).padStart(2,'0');
  const weekLabel=(rows,i)=>'第 '+(i+1)+' 周（'+rows[i].date+'）';
  const radius=180, step=15;
  function windowMinutes(slot) {
    const start=minutes(slot.start), duration=minutes(slot.end)-start;
    const points=[];
    for (let t=start-radius;t<=start+radius;t+=step) {
      if (t>=0 && t+duration<1440) points.push(t);
    }
    return points;
  }

  // A timeline covers the same room, duration and dates at a fixed 15-minute phase.
  // For each leftmost uncovered minute, choose the original center reaching farthest right.
  function queryCenters(starts) {
    if (starts.length<=4) return starts;
    const ordered=starts.slice().sort((a,b)=>minutes(b.start)-minutes(a.start));
    const uncovered=new Set(starts.flatMap(windowMinutes));
    const selected=[];
    for (const t of [...uncovered].sort((a,b)=>a-b)) {
      if (!uncovered.has(t)) continue;
      const center=ordered.find(slot=>{
        const delta=minutes(slot.start)-t;
        return Math.abs(delta)<=radius && delta%step===0;
      });
      selected.push(center);
      for (const point of windowMinutes(center)) uncovered.delete(point);
    }
    return selected;
  }

  function mergeTimeline(windows, slot, plan, weeks, message='核对时空档已变化，请再次核对。') {
    if (plan.roomTooSmall) throw new Error('原教室容量不足，请回到课表选择更大的教室。');
    const changed=()=>{throw new Error(message);};
    const missing=new Set(windowMinutes(slot));
    const duration=minutes(slot.end)-minutes(slot.start);
    if (!Array.isArray(plan.roomTimeline) || !plan.today || !plan.localTime ||
        (plan.weeks!=null && plan.weeks!==weeks)) changed();
    for (const row of plan.roomTimeline) {
      if (!row || (row.roomId!=null && row.roomId!==slot.roomId)) changed();
      const t=minutes(row.start);
      const conflicts=row.conflictWeeks;
      if (!missing.delete(t) || minutes(row.end)!==t+duration || !Array.isArray(conflicts) ||
          conflicts.some(w=>!Number.isInteger(w) || w<1 || w>weeks) || new Set(conflicts).size!==conflicts.length) changed();
      const previous=windows.get(t);
      if (previous && (conflicts.length!==previous.conflictWeeks.length ||
          conflicts.some(w=>!previous.conflictWeeks.includes(w)))) changed();
      windows.set(t,row);
    }
    if (missing.size) changed();
  }

  function validDay(day) {
    if (typeof day!=='string' || !/^\d{4}-\d{2}-\d{2}$/.test(day)) return false;
    const date=new Date(day+'T00:00:00Z');
    return Number.isFinite(date.getTime()) && date.toISOString().slice(0,10)===day;
  }

  // Shift one symmetric query forward, keeping its original minute phase near midnight.
  function forwardCenter(rows) {
    const first=rows[0], start=minutes(first.start), end=minutes(first.end);
    if (!(end>start) || !first.roomId || rows.length>52 ||
        !rows.every((s,i)=>s.roomId===first.roomId && minutes(s.start)===start && minutes(s.end)===end &&
          validDay(s.date) && Date.parse(s.date)-Date.parse(first.date)===i*7*86400000)) return null;
    const shift=Math.min(radius,Math.floor((1439-end)/step)*step);
    return shift>0?{...first,start:time(start+shift),end:time(end+shift)}:null;
  }

  async function forwardWeeks(original, center, preview, api) {
    const weeks=original.length;
    const plan=await api('POST','/api/schedule/suggestions',{kind:'CLASS',slot:center,weeks});
    const dates=original.map((_,i)=>weekLabel(original,i)).join('、');
    const incomplete=dates+'的原教室空档信息不完整或已变化，请再次核对。';
    if (plan?.roomTooSmall) throw new Error(dates+'原教室容量不足，请回到课表选择更大的教室。');
    if (plan?.approvalRequired!==true) throw new Error('审批规则已变化，请回课表重新核对。');
    if (!plan || plan.weeks!==weeks || plan.lastDate!==original[weeks-1].date ||
        plan.roomTooSmall!==false || !Number.isInteger(plan.suitableRooms) || plan.suitableRooms<1 ||
        !validDay(plan.today) || typeof plan.localTime!=='string' ||
        !/^(?:[01]\d|2[0-3]):[0-5]\d(?::[0-5]\d(?:\.\d{1,9})?)?$/.test(plan.localTime)) throw new Error(incomplete);
    const windows=new Map();
    mergeTimeline(windows,center,plan,weeks,incomplete);
    const middle=windows.get(minutes(center.start)).conflictWeeks;
    if (!Array.isArray(plan.conflictWeeks) || plan.conflictWeeks.length!==middle.length ||
        middle.some(w=>!plan.conflictWeeks.includes(w))) throw new Error(incomplete);

    const start=minutes(original[0].start), now=plan.today+'T'+plan.localTime.slice(0,5);
    if (original[0].date+'T'+original[0].start.slice(0,5)<=now) {
      throw new Error(weekLabel(original,0)+'原时段已开始，请从课表选择新日期。');
    }
    const candidates=windowMinutes(center).filter(t=>t>=start && t<=start+2*radius).map(t=>windows.get(t));
    const blocked=[];
    const rows=original.map((slot,i)=>{
      const choice=candidates.find(s=>!s.conflictWeeks.includes(i+1) && slot.date+'T'+s.start.slice(0,5)>now);
      if (!choice) {
        blocked.push(i);
        return slot;
      }
      return {...slot,start:choice.start.slice(0,5),end:choice.end.slice(0,5)};
    });
    if (blocked.length) {
      // Suggestions do not carry the offering revision. Validate it before offering manual edits.
      const stillBlocked=await preview(original);
      if (blocked.some(i=>!stillBlocked.some(c=>c.row===i+1))) {
        throw new Error('核对时空档已变化，请再次核对。');
      }
      const error=new Error(blocked.map(i=>weekLabel(original,i)).join('、')+
        '原教室从原起点往后 6 小时内没有当天可用的空档。可改用「核对后重提」或手动调整，其他周可能提前。');
      error.blocked=blocked;
      throw error;
    }
    const conflicts=await preview(rows);
    if (conflicts.length) {
      const changed=[...new Set(conflicts.map(c=>c.row-1))].map(i=>weekLabel(rows,i));
      throw new Error(changed.join('、')+'空档已变化，请再次核对。');
    }
    return rows;
  }

  // An approved retry has one room, one duration and one row per week.
  async function revisedWeeks(original, preview, api, fixed=new Set()) {
    const conflicts=await preview(original);
    if (!conflicts.length) return original;
    const affected=[...new Set(conflicts.map(c=>c.row-1))].sort((a,b)=>a-b);
    const unresolved=affected.filter(i=>fixed.has(i));
    const label=i=>weekLabel(original,i);
    const conflictNote=unresolved.length?unresolved.map(label).join('、')+'仍有冲突，请另选开始时间。':'';

    const windows=new Map();
    const starts=[...new Map(affected.map(i=>[original[i].start,original[i]])).values()];
    const centers=queryCenters(starts);
    let now='';
    for (let offset=0;offset<centers.length;offset+=4) {
      const batch=centers.slice(offset,offset+4);
      const results=await Promise.allSettled(batch.map(slot=>api('POST','/api/schedule/suggestions',{
        kind:'CLASS',slot:{...slot,date:original[0].date},weeks:original.length
      })));
      const failed=results.find(r=>r.status==='rejected');
      if (failed) throw failed.reason;
      results.forEach(({value:plan},j)=>{
        mergeTimeline(windows,batch[j],plan,original.length);
        const sampled=plan.today+'T'+plan.localTime.slice(0,5);
        if (sampled>now) now=sampled;
      });
    }
    const options=original.map(slot=>[slot]);
    const blocked=[];
    for (const i of affected) {
      const slot=original[i];
      if (fixed.has(i)) continue;
      const choices=windowMinutes(slot).map(t=>windows.get(t)).filter(s=>!s.conflictWeeks.includes(i+1) &&
        slot.date+'T'+s.start.slice(0,5)>now)
        .map(s=>({...slot,start:s.start.slice(0,5),end:s.end.slice(0,5)}));
      if (!choices.length) {
        blocked.push(i);
        continue;
      }
      const distance=s=>Math.abs(minutes(s.start)-minutes(slot.start));
      const nearest=Math.min(...choices.map(distance));
      options[i]=choices.filter(s=>distance(s)===nearest).sort((a,b)=>minutes(b.start)-minutes(a.start));
    }
    if (unresolved.length || blocked.length) {
      const missing=blocked.length?blocked.map(label).join('、')+'原教室没有合适空档。可手动选择前后 3 小时以外的时间。':'';
      const error=new Error(conflictNote+missing);
      error.blocked=blocked;
      throw error;
    }

    // Match WeeklyPlanner and SlotFinder. After distance and switches, prefer later starts.
    const changes=options.map(week=>week.map(()=>0));
    const cost=(i,j,previous)=>changes[i][j]+Number(previous!=null && previous!==options[i][j].start);
    for (let i=options.length-2;i>=0;i--) {
      changes[i]=options[i].map(s=>Math.min(...options[i+1].map((_,j)=>cost(i+1,j,s.start))));
    }
    const rows=[];
    options.forEach((week,i)=>{
      const scores=week.map((_,j)=>cost(i,j,rows[i-1]?.start));
      rows.push(week[scores.indexOf(Math.min(...scores))]);
    });
    if ((await preview(rows)).length) throw new Error('核对时空档已变化，请再次核对。');
    return rows;
  }

  function focusRecord(control) {
    control.focus({preventScroll:true});
    control.scrollIntoView({block:'center',behavior:'instant'});
  }

  // Dates match only approved slots. Course names, room labels and dates can overlap.
  function approvalMatches(approved, query) {
    const raw=query.trim();
    // Count code points before case conversion, just as the archive does.
    if (raw.length>120 && [...raw].length>120) return {matches:[],error:'查询最多可输入 120 个字符'};
    const term=raw.toLowerCase();
    if (!term) return {matches:approved};
    const day=term.replace(/^(\d{4})(\d{2})(\d{2})$/, '$1-$2-$3');
    if (/^\d{4}[-/.]\d{1,2}[-/.]\d{1,2}$/.test(day)) {
      if (!validDay(day) || day.startsWith('0000-')) {
        return {matches:[], error:'日期无效，请输入八位数字或 YYYY-MM-DD'};
      }
      return {matches:approved.filter(entry=>entry.dates.includes(day))};
    }
    const keyword=term.startsWith('#')?term.slice(1).trim():term;
    if (!keyword) return {matches:[],error:'请在 # 后输入课程名或编号'};
    return {matches:approved.filter(entry=>entry.course.some(value=>value.includes(keyword)))};
  }

  function approvalEntry(ctx,item,r,index) {
    const summary=item.querySelector('header strong');
    summary.id='ac-approved-'+index;
    item.dataset.approvedApplication=r.request_id;
    const trace=document.createElement('button');
    trace.type='button';
    trace.className='btn ghost';
    trace.textContent='查创建记录';
    trace.setAttribute('aria-describedby',summary.id);
    trace.onclick=()=>OfficeFilters.creationRecord(ctx,trace,'creationApplication',r.request_id);
    const links=document.createElement('span');
    links.className='ac-approved-links';
    const dates=Array.isArray(r.approvedDates)?r.approvedDates:[];
    if (dates.length) {
      const names=document.createElement('small');
      names.id=summary.id+'-names';
      names.className='ac-course-names';
      names.textContent='申请时课程 '+(r.submittedCourseName || '见原摘要')+
        (r.submittedSubjectCode?'（'+r.submittedSubjectCode+'）':'')+' · 当前课程 '+(r.courseName || '暂无资料')+
        (r.subjectCode?'（'+r.subjectCode+'）':'');
      summary.closest('header').after(names);
      trace.setAttribute('aria-describedby',summary.id+' '+names.id);
    }
    item.append(trace,links);
    const course=[r.courseName,r.submittedCourseName,r.submittedSubjectCode,r.sectionCode,r.subjectCode,r.course_id]
      .filter(value=>typeof value==='string').map(value=>value.toLowerCase());
    return {trace,links,dates,course};
  }

  function linkApprovals(matches,previousPage,nextPage) {
    matches.forEach(({links},index)=>{
      function add(target,direction,title,changePage) {
        if (!target && !changePage) return;
        const move=document.createElement('button');
        move.type='button';
        move.className='btn ghost';
        move.textContent=title;
        move.setAttribute('data-'+direction+'-approved','');
        move.onclick=target?()=>focusRecord(target.trace):changePage;
        links.append(move);
      }
      add(matches[index-1],'prev','上一条补课',previousPage);
      add(matches[index+1],'next','下一条补课',nextPage);
    });
  }

  function approvalFinder(ctx,container,approved,query,originalPage) {
    const {api,active,esc:e}=ctx;
    const local=document.createElement('div');
    local.append(...Array.from(container.children).slice(1));
    const results=document.createElement('section');
    results.setAttribute('data-approved-results','');
    results.setAttribute('aria-label','全部已通过的补课');
    const bar=document.createElement('div');
    bar.className='ac-actions ac-finder';
    bar.innerHTML=button('跳到已通过的补课','type="button" data-jump-approved','ghost')+
      button('返回本页','type="button" data-return-approved hidden','ghost')+
      label('本页已通过的补课','<input type="search" class="input" data-find-approved '+
        'aria-describedby="ac-find-hint ac-find-status" placeholder="课程或上课日期">')+
      button('查全部','type="button" data-search-all aria-describedby="ac-find-hint"')+
      '<span id="ac-find-status" role="status" aria-atomic="true" data-approved-count></span>'+
      '<small id="ac-find-hint">回车定位本页，查全部可跨页找申请时或当前的课程名、编号。'+
      '批准课日可填 20280511 或 2028-05-11。只查文字时在开头加 #，最多 120 个字符。</small>';
    container.append(bar,local);
    const search=bar.querySelector('input');
    const jump=bar.querySelector('[data-jump-approved]');
    const all=bar.querySelector('[data-search-all]');
    const back=bar.querySelector('[data-return-approved]');
    const title=bar.querySelector('label span');
    const count=bar.querySelector('[data-approved-count]');
    search.value=query;
    // Only overlapping choices share reads. Once a choice settles, a new turn must check fresh data.
    const inFlight=new Map();
    let pending=null;
    function endSearch() {
      pending=null;
      inFlight.clear();
      all.removeAttribute('aria-busy');
    }
    function update(message='') {
      endSearch();
      if (results.isConnected) results.replaceWith(local);
      jump.hidden=false;
      back.hidden=true;
      title.textContent='本页已通过的补课';
      const {matches,error}=approvalMatches(approved,search.value);
      search.setAttribute('aria-invalid',String(!!error));
      count.textContent=message || error || (matches.length?'本页匹配 '+matches.length+' 条':'本页没有匹配的已通过补课');
      jump.disabled=!matches.length;
      jump.onclick=matches.length?()=>focusRecord(matches[0].trace):null;
      for (const entry of approved) entry.links.replaceChildren();
      linkApprovals(matches);
    }

    function restore(message) {
      update(message);
      focusRecord(search);
    }
    function readPage(approvedQuery,page,expectedVersion) {
      const key=JSON.stringify([approvedQuery,page,expectedVersion]);
      if (!inFlight.has(key)) {
        const params=new URLSearchParams({approvedQuery,page});
        const request=api('GET',base+'?'+params).finally(()=>{
          // An abandoned read can settle after the same query was reopened.
          if (inFlight.get(key)===request) inFlight.delete(key);
        });
        inFlight.set(key,request);
      }
      return inFlight.get(key);
    }
    function pageControls(current, total, turn) {
      const nav=document.createElement('nav');
      nav.className='ac-actions';
      nav.setAttribute('data-approved-pages','');
      nav.setAttribute('aria-label','补课查询结果翻页');
      const atStart=current===1, atEnd=current===total;
      function move(name, target, disabled) {
        const control=document.createElement('button');
        control.type='button';
        control.className='btn ghost';
        control.textContent=name;
        control.disabled=disabled;
        control.onclick=()=>turn(target);
        nav.append(control);
      }
      move('首页',1,atStart);
      move('上一页',current-1,atStart);
      const position=document.createElement('span');
      position.textContent=current+' / '+total;
      nav.append(position);
      move('下一页',current+1,atEnd);
      move('末页',total,atEnd);
      const picker=document.createElement('form');
      picker.innerHTML=label('页码','<input data-page-jump type="text" class="input" inputmode="numeric" '+
        'autocomplete="off" aria-describedby="ac-page-error ac-find-status">')+
        button('跳转','type="submit"')+'<small id="ac-page-error" role="alert"></small>';
      const field=picker.querySelector('input');
      const error=picker.querySelector('small');
      field.value=String(current);
      field.oninput=()=>{
        if (pending) {
          count.textContent=pending.priorStatus;
          endSearch();
        }
        field.removeAttribute('aria-invalid');
        error.textContent='';
      };
      picker.onsubmit=event=>{
        event.preventDefault();
        if (field.disabled) return;
        const text=field.value.trim(), target=Number(text);
        if (!/^\d+$/.test(text) || !Number.isSafeInteger(target) || target<1 || target>total) {
          error.textContent='请输入 1 到 '+total+' 的整数页码。';
          field.setAttribute('aria-invalid','true');
          field.focus();
          return;
        }
        turn(target);
      };
      nav.append(picker);
      return nav;
    }
    async function findAll(page=1,fromEnd=false,expectedVersion=null) {
      const approvedQuery=search.value.trim();
      const {error}=approvalMatches([],approvedQuery);
      if (error || !approvedQuery) return restore(error || '查全部前，请输入课程名、编号或批准课日');
      const trigger=document.activeElement;
      // Even when sharing a read (A → B → A), the last control determines which row gets focus.
      const intent={priorStatus:pending?.priorStatus ?? count.textContent};
      pending=intent;
      function stillSearching() {
        if (!active() || !bar.isConnected || pending!==intent) return false;
        // A reviewer may have resumed typing a decision or opened a receipt while the lookup was in flight.
        if (document.activeElement===trigger && !bar.closest('[aria-busy=true]')) return true;
        count.textContent=intent.priorStatus;
        return false;
      }
      all.setAttribute('aria-busy','true');
      count.textContent='正在查找全部已通过的补课，按 Esc 返回本页…';
      try {
        const data=await readPage(approvedQuery,page,expectedVersion);
        if (!stillSearching()) return;
        const p=data.page;
        if (!p || !Number.isSafeInteger(p.total) || p.total<0 || p.size!==25 ||
            !Number.isSafeInteger(p.page) || p.page<1 || p.page>Math.max(1,Math.ceil(p.total/p.size)) ||
            !/^[0-9a-f]{64}$/.test(data.resultVersion) || !Array.isArray(data.requests)
            || data.requests.length!==Math.min(p.size,p.total-(p.page-1)*p.size))
          throw new Error();
        if (expectedVersion!==null && data.resultVersion!==expectedVersion)
          return restore('补课结果已变化，已返回本页。请点“查全部”重新查询。');
        if (p.page!==page) throw new Error();
        if (!p.total) return restore('全部申请中没有匹配的已通过补课，已返回本页');
        const rows=data.requests.map((r,index)=>{
          if (r.kind!=='EXTRA' || r.status!=='APPROVED' || !r.request_id || !r.approvedDates?.length) throw new Error();
          const item=document.createElement('article');
          item.className='ac-request';
          item.innerHTML='<header><strong>补课 · '+e(r.summary)+'</strong><span class="edu-tag">已通过</span></header>'+
            '<small id="ac-match-'+index+'">第 '+((p.page-1)*p.size+index+1)+' 条 · 开课编号 '+e(r.course_id)+
            ' · 申请号 '+e(r.request_id)+'</small>'+
            '<p>批准课日　'+e(r.approvedDates.join('、'))+'</p>';
          const entry=approvalEntry(ctx,item,r,index);
          entry.trace.setAttribute('aria-describedby',entry.trace.getAttribute('aria-describedby')+' ac-match-'+index+' ac-find-status');
          return {item,...entry};
        });
        if (approvalMatches(rows,approvedQuery).matches.length!==rows.length) throw new Error();
        const turn=(target,atEnd=false)=>findAll(target,atEnd,data.resultVersion);
        const previous=p.page>1?()=>turn(p.page-1,true):null;
        const next=p.page*p.size<p.total?()=>turn(p.page+1):null;
        linkApprovals(rows,previous,next);
        results.replaceChildren(...rows.map(entry=>entry.item));
        const pages=p.page+' / '+Math.ceil(p.total/p.size);
        if (previous || next) {
          results.prepend(pageControls(p.page,Math.ceil(p.total/p.size),turn));
        }
        if (local.isConnected) local.replaceWith(results);
        jump.hidden=true;
        back.hidden=false;
        title.textContent='全部已通过的补课';
        count.textContent='全部匹配 '+p.total+' 条 · 第 '+pages+' 页 · Esc 返回申请第 '+originalPage+' 页';
        focusRecord(rows[fromEnd?rows.length-1:0].trace);
      } catch {
        if (stillSearching()) restore('查全部失败，已返回本页。请重试。');
      } finally {
        if (pending===intent) endSearch();
      }
    }
    container.closest('.ac-content').addEventListener('input',event=>{
      // Returning focus to the search button must not revive a lookup abandoned to edit a note.
      if (pending && event.target.matches('textarea[name=note]')) {
        count.textContent=pending.priorStatus;
        endSearch();
      }
    });
    all.onclick=()=>findAll();
    back.onclick=()=>restore('已返回申请第 '+originalPage+' 页，回车定位本页');
    container.closest('.ac-content').addEventListener('keydown',event=>{
      if (event.key==='Escape' && !event.isComposing && (pending || results.isConnected)) {
        event.preventDefault();
        back.onclick();
      }
    });
    search.oninput=()=>update();
    search.onkeydown=event=>{
      if (event.key==='Enter' && !event.isComposing) {
        event.preventDefault();
        if (results.isConnected) findAll();
        else if (!pending) jump.click();
      }
    };
    update();
  }

  async function render(ctx, selected, message='', page=1, refresh=false) {
    const {api,root,esc:e,role,user,active}=ctx;
    const admin=role==='ADMIN', teacher=role==='TEACHER', student=role==='STUDENT';
    const params = new URLSearchParams(location.hash.split('?')[1]);
    const tabs = {inbox:student?'办理记录':'申请审核', ...(admin?{policy:'学期规则'}:{apply:'发起申请'}),draw:'预选抽签'};
    const asked = selected || params.get('view');
    const view = Object.hasOwn(tabs,asked)?asked:'inbox';
    const receipt=view==='inbox' && params.get('requestId');
    const data=await api('GET',base+'?page='+page+(receipt?'&requestId='+encodeURIComponent(receipt):''));
    if (!active()) return;
    const notes=drafts.get(root) || new Map();
    drafts.set(root,notes);
    const retries=retryDrafts.get(root) || new Map();
    retryDrafts.set(root,retries);
    const board=data.board || {};
    const courses=board.courses || [];
    const course=id=>courses.find(c=>c.courseId===id);
    const option=(key,text,on=false,disabled=false,snapshot=null)=>'<option value="'+e(String(key))+'"'+
      (snapshot?' data-snapshot="'+e(JSON.stringify(snapshot))+'"':'')+(on?' selected':'')+
      (disabled?' disabled':'')+'>'+e(String(text))+'</option>';
    const select=(key,title,items)=>label(title,'<select name="'+key+'" class="input"'+(key==='classId'?'':' required')+'>'+items+'</select>');
    const placeholder=caption=>option('',caption);
    const today=data.today || shortDate(data.now);
    const localTime=(data.localTime || String(data.now || '').slice(11,19)).slice(0,8);
    const terms=data.terms.map(t=>option(t.term_id,t.title)).join('');
    const courseName=c=>c.code+' · '+c.name+' · '+c.sectionCode+' · '+c.term;

    // Only the logged-in applicant gets the original offering revision on rejected weekly requests.
    function enableWeeklyRetry(item, record) {
      const courseId=record.course_id;
      const opening=course(courseId);
      const zone=document.createElement('section');
      zone.setAttribute('data-retry-weekly','');
      item.append(zone);
      if (!opening || opening.revision!==record.weeklyRevision) {
        zone.textContent='教学班已变更，请回到课表核对最新开课信息。';
        return;
      }
      const original=record.weeklySlots.map(({date,start,end,roomId})=>({courseId,date,start,end,roomId}));
      if (original[0].date<today || (original[0].date===today && original[0].start.slice(0,5)<=localTime.slice(0,5))) {
        zone.textContent='首周时段已开始，请从课表选择新日期。';
        return;
      }
      const handoff={courseId,revision:record.weeklyRevision};
      const center=record.kind==='EXTRA'?forwardCenter(original):null;
      const preview=async rows=>{
        const result=await api('POST','/api/schedule/sessions',{kind:'CLASS',rows,preview:true,handoff});
        if (!Array.isArray(result?.approvalRows) || result.approvalRows.length!==rows.length ||
            result.approvalRows.some((v,i)=>v!==i+1)) throw new Error('审批规则已变化，请回课表重新核对。');
        if (!Array.isArray(result.conflicts) || result.conflicts.some(c=>!Number.isInteger(c?.row) ||
            c.row<1 || c.row>rows.length)) throw new Error('整单核对结果不完整，请再次核对。');
        return result.conflicts;
      };
      const span=s=>s.start+'–'+s.end;
      const minute=text=>Number(text.slice(0,2))*60+Number(text.slice(3,5));
      const id=record.request_id;
      const saved=retries.get(id);
      let reason=saved?.reason ?? record.reason;
      const manual=saved?.manual || new Map();
      function focusHere(element,block='center') {
        element.focus({preventScroll:true});
        element.scrollIntoView({block,behavior:'instant'});
      }
      function uncertain() {
        zone.innerHTML='<p role="alert">提交结果待核实。请先查看全部申请，勿重复提交。</p>'+
          '<a class="btn ghost" target="_blank" rel="noopener" href="#/campus/requests?view=inbox">在新窗口查看全部申请</a>';
        focusHere(zone.querySelector('a'));
      }
      function reset() {
        zone.innerHTML='<div class="ac-actions">'+button('核对后重提','type="button"','ghost')+
          (center?button('只往后找 6 小时','type="button" data-forward','ghost'):'')+'</div>'+
          (center?'<small>只往后找时，冲突周最多延后 6 小时，当天结束。教室和课长不变，确认后才送审。</small>':'')+
          '<span role="status"></span>';
        const trigger=zone.querySelector('button');
        const forward=zone.querySelector('[data-forward]');
        const notice=zone.querySelector('[role=status]');
        notice.id='retry-note-'+id;
        trigger.setAttribute('aria-describedby',notice.id);
        if (forward) {
          const hint=zone.querySelector('small');
          hint.id='retry-forward-'+id;
          forward.setAttribute('aria-describedby',hint.id+' '+notice.id);
          forward.onclick=()=>prepare(forward);
        }
        if (retries.has(id)) notice.textContent=manual.size?'已保留手动输入，请重新核对。':'已保留修改的理由，请重新核对时间。';
        trigger.onclick=()=>prepare(trigger);
        async function prepare(control) {
          await run(()=>check(control===forward));
          if (active() && control.isConnected) focusHere(control);
        }
        async function check(later) {
          zone.querySelector('[data-adjust]')?.remove();
          notice.textContent='正在核对各周空档…';
          try {
            const rows=later?await forwardWeeks(original,center,preview,api):await revisedWeeks(original,preview,api);
            if (!active() || !zone.isConnected) return;
            review(rows,new Set(),later);
          } catch (err) {
            if (!active() || !zone.isConnected) return;
            notice.textContent=err.message;
            if (err.blocked?.length) {
              const edit=document.createElement('button');
              edit.type='button';
              edit.className='btn ghost';
              edit.dataset.adjust='';
              edit.textContent='手动调整时段';
              edit.onclick=()=>manualEditor(err.blocked,later);
              zone.append(edit);
            }
          } finally {
            if (active()) desk.querySelector('.ac-message').textContent='';
          }
        }
      }
      function manualEditor(blocked,fromForward) {
        zone.innerHTML='<h3>手动调整时段</h3><p>日期、教室和时长不变。填写下列周次的新起点，其他周次会一起重新核对。</p>'+
          '<form class="ac-form">'+blocked.map(i=>field('week'+i,'第 '+(i+1)+' 周 · '+e(original[i].date)+
            '（原 '+e(span(original[i]))+'）','time')).join('')+
          '<div class="ac-actions">'+button('核对调整结果','type="submit"')+button('返回','type="button"','ghost')+
          '</div><span role="status" tabindex="-1"></span></form>';
        const form=zone.querySelector('form');
        const status=form.querySelector('[role=status]');
        const input=i=>form.elements.namedItem('week'+i);
        for (const i of blocked) input(i).value=manual.get(i) || '';
        form.oninput=()=>{
          for (const i of blocked) manual.set(i,input(i).value);
          retries.set(id,{reason,manual});
          status.textContent='';
        };
        form.querySelector('[type=button]').onclick=()=>{
          reset();
          focusHere(zone.querySelector(fromForward?'[data-forward]':'button'));
        };
        form.onsubmit=async event=>{
          event.preventDefault();
          const rows=original.slice();
          for (const i of blocked) {
            const slot=original[i], start=input(i).value;
            const end=minute(start)+minute(slot.end)-minute(slot.start);
            if (end>=1440 || slot.date<today || (slot.date===today && start<=localTime.slice(0,5))) {
              status.textContent='第 '+(i+1)+' 周须晚于当前时间，且不能跨日。';
              focusHere(input(i));
              return;
            }
            rows[i]={...slot,start,end:time(end)};
          }
          await run(async()=>{
            status.textContent='正在核对全部周次…';
            try {
              const result=await revisedWeeks(rows,preview,api,new Set(blocked));
              if (!active() || !zone.isConnected) return;
              // The form may have been open across the first start time or midnight.
              const clock=await api('GET',base+'?requestId='+encodeURIComponent(id));
              if (!active() || !zone.isConnected) return;
              const first=result[0];
              if (first.date<clock.today || (first.date===clock.today && first.start.slice(0,5)<=clock.localTime.slice(0,5))) {
                throw new Error('首周时段已开始，请重新核对日期和时间。');
              }
              review(result,new Set(blocked),false,fromForward);
            } catch (err) {
              if (!active() || !zone.isConnected) return;
              if (err.blocked?.length) {
                const all=[...new Set([...blocked,...err.blocked])].sort((a,b)=>a-b);
                manualEditor(all,fromForward);
                const updated=zone.querySelector('[role=status]');
                updated.textContent=err.message;
                focusHere(updated);
              } else status.textContent=err.message;
            } finally {
              if (active()) desk.querySelector('.ac-message').textContent='';
            }
          },form);
          if (active() && status.isConnected) focusHere(status);
        };
        focusHere(input(blocked[0]));
      }
      function review(rows,fixed=new Set(),later=false,fromForward=later) {
        const moved=(s,i)=>minutes(s.start)!==minutes(original[i].start);
        const changed=rows.filter(moved).length;
        const retryButton=()=>zone.querySelector(fromForward?'[data-forward]':'button');
        zone.innerHTML='<h3 tabindex="-1">核对新申请 · '+e(opening.name)+'</h3>'+
          '<p>'+(changed?'调整了 '+changed+' 周，未冲突的周次保持不变。':'原时段可用，时间不变。')+
          (later?'只往后找 6 小时，每周选原教室当天最早可用的时段，课长不变。':
            changed?'自动建议先看偏移，再减少换时。仍相同时优先晚一点。':'')+
          '请对照驳回意见修改理由。确认后生成新申请，原记录保留。</p>'+
          '<ol data-retry-preview aria-label="重新送审的逐周安排">'+rows.map((s,i)=>
            '<li><b>第 '+(i+1)+' 周</b><span>'+e(s.date)+' · '+e(span(s))+'</span><span>'+e(record.weeklySlots[i].roomName)+'</span>'+
            (moved(s,i)?'<small>'+(fixed.has(i)?'手动调整 · ':'')+'原时段 '+e(span(original[i]))+' 已冲突'+
              (later?'，延后 '+(minutes(s.start)-minutes(original[i].start))+' 分钟':'')+'</small>':'')+'</li>'
          ).join('')+'</ol><form class="ac-form">'+memo('reason','申请理由')+
          '<div class="ac-actions">'+button('确认重新送审','type="submit"')+button('取消','type="button"','ghost')+
          (fixed.size?button('修改手动时段','type="button" data-edit-times','ghost'):'')+
          '</div><span role="status"></span></form>';
        const form=zone.querySelector('form'), field=form.elements.reason;
        if (fixed.size) form.querySelector('[data-edit-times]').onclick=()=>{
          reason=field.value;
          manualEditor([...fixed],fromForward);
        };
        const status=form.querySelector('[role=status]');
        // A calendar update may still cover the controls after a second collision.
        form.addEventListener('focusin',event=>{
          if (!event.target.matches(':focus-visible')) return;
          const view=form.closest('.body')?.getBoundingClientRect();
          const target=event.target.getBoundingClientRect();
          if (view && (target.top-4<view.top || target.bottom+4>view.bottom)) {
            event.target.scrollIntoView({block:'center',behavior:'instant'});
          }
          const notice=document.querySelector('#toast-host .toast');
          if (!notice) return;
          const box=form.getBoundingClientRect(), banner=notice.getBoundingClientRect();
          if (box.bottom+4>banner.top && box.top-4<banner.bottom) {
            form.scrollIntoView({block:'center',behavior:'instant'});
          }
        });
        field.value=reason;
        field.oninput=()=>{
          retries.set(id,{reason:field.value,manual});
          if (field.value.trim()) field.setCustomValidity('');
        };
        form.querySelector('[type=button]').onclick=()=>{
          retries.delete(id);
          manual.clear();
          reason=record.reason;
          reset();
          focusHere(retryButton());
        };
        form.onsubmit=event=>{
          event.preventDefault();
          reason=field.value.trim();
          if (!reason) {
            field.setCustomValidity('请填写申请理由。');
            field.reportValidity();
            return;
          }
          run(async()=>{
            status.textContent='正在核对学校时间…';
            try {
              const problem=await checkSchoolStart(api,rows[0]);
              if (!active() || !zone.isConnected) return;
              if (problem) {
                status.textContent=problem;
                status.tabIndex=-1;
                focusHere(status);
                return;
              }
              status.textContent='正在重新送审…';
              const result=await api('POST',base+'/requests',{kind:'EXTRA',reason,courseId,retryOf:id,slot:rows[0],
                weeklyStarts:rows.map(s=>minute(s.start)),expectedRevision:handoff.revision,expectedCode:opening.code});
              if (!active() || !zone.isConnected) return;
              if (result?.status!=='OFFICE' || typeof result.id!=='string' || !result.id.trim() || result.id===id) {
                uncertain();
                return;
              }
              retries.delete(id);
              zone.innerHTML='<p role="status">已提交新申请，待教务审核。原驳回记录已保留。</p>'+
                '<a class="btn ghost" href="#/campus/requests?view=inbox">查看新申请</a>';
              const link=zone.querySelector('a');
              link.href+='&requestId='+encodeURIComponent(result.id);
              focusHere(link);
            } catch (err) {
              if (!active()) return;
              if (err.body?.uncertain || !err.status || err.status>=500) {
                uncertain();
                return;
              }
              if (err.error==='SCHEDULE_CONFLICT' || err.body?.conflicts?.length) {
                reset();
                zone.querySelector('[role=status]').textContent='空档已变化，请再次核对。'+(err.message || '');
                focusHere(retryButton());
              } else {
                status.textContent=err.message || '请先在申请记录中核对结果。';
                status.tabIndex=-1;
                focusHere(status);
              }
            } finally {
              if (active()) desk.querySelector('.ac-message').textContent='';
            }
          },form);
        };
        // A receipt from the preceding page may still be above the submit button.
        // Keep its lifetime and any pending notice, but put the receipt in the reading order.
        const heading=zone.querySelector('h3');
        const receipt=document.querySelector('#toast-host .toast:not(.bad)');
        if (receipt) {
          receipt.className='ac-previous-receipt';
          receipt.setAttribute('role','status');
          receipt.prepend('上次操作 · ');
          heading.after(receipt);
        }
        focusHere(heading,'start');
      }
      reset();
    }

    const recordList = () => {
      const approved=[];
      const queue=[], submitted=[], history=[];
      const rows=data.requests.map((r,index)=>{
        const mine=role===r.actor_role && user.userId===r.actor_id;
        const pending=['OFFICE','TEACHER'].includes(r.status);
        const approve=(admin && r.status==='OFFICE') || (teacher && r.status==='TEACHER' && !mine);
        const saved=notes.get(r.request_id);
        if (saved && (!approve || saved.version!==r.version)) notes.delete(r.request_id);
        const identity=approve ? (r.actor_sno?' · 学号 '+r.actor_sno:' · 编号 '+r.actor_id) : '';
        const opening=r.course_id?' · 开课编号 '+r.course_id:'';
        const actions = approve ? memo('note',r.kind==='APPEAL'?'复核结论及处理说明':'办理意见')+
          '<div class="ac-actions">'+button('驳回','value="REJECT"','ghost')+button('通过','value="APPROVE"')+'</div>' :
          mine && pending ? button('撤回申请','value="WITHDRAW"','ghost') : '';
        const weekly=Array.isArray(r.weeklySlots) && r.weeklySlots.length>1;
        const schedule=weekly?'<ol data-weekly-request aria-label="逐周安排">'+r.weeklySlots.map((s,i)=>
          '<li><b>第 '+(i+1)+' 周</b><span>'+e(s.date)+' · '+e(s.start)+'–'+e(s.end)+'</span><span>'+e(s.roomName)+'</span></li>'
        ).join('')+'</ol>':'';
        const item=document.createElement('article');
        item.className='ac-request';
        item.dataset.requestId=r.request_id;
        item.innerHTML='<header><strong>'+(weekly?'多周安排':kinds[r.kind])+' · '+e(r.summary)+'</strong><span class="edu-tag'+(pending?' warm':'')+'">'+states[r.status]+'</span></header>'+
          '<small>'+e(r.actor_name+identity+opening)+' · '+e(shortDate(r.submitted_at))+'</small>'+
          '<small class="ac-reference">申请号 '+e(r.request_id)+'</small>'+progressTrail(r)+'<p>'+e(r.reason)+'</p>'+schedule+
          (weekly && r.retryOf?'<p><a data-retry-source href="#/campus/requests?view=inbox&amp;requestId='+
            encodeURIComponent(r.retryOf)+'">查看原申请</a></p>':'')+
          (r.evidence?'<p>材料凭据　'+e(r.evidence)+'</p>':'')+
          (r.teacher_note && r.teacher_note!==r.decision?'<p>教师意见　'+e(r.teacher_note)+'</p>':'')+
          (r.decision?'<p>办理结果　'+e(r.decision)+'</p>':'')+
          (actions?'<form>'+actions+'</form>':'');
        const form=item.querySelector('form');
        if (approve) {
          const note=form.elements.note;
          const reference=item.querySelector('.ac-reference');
          reference.id='ac-reference-'+index;
          note.setAttribute('aria-describedby',reference.id);
          note.value=notes.get(r.request_id)?.text || '';
          const markDraft=()=>{reference.textContent='申请号 '+r.request_id+(note.value?' · 意见草稿未提交':'');};
          markDraft();
          note.oninput=()=>{
            markDraft();
            if (note.value) notes.set(r.request_id,{version:r.version,text:note.value});
            else notes.delete(r.request_id);
          };
        }
        if (form) form.onsubmit=event=>{
          event.preventDefault();
          const action=event.submitter?.value;
          if (!action) return;
          send(form,'POST','/requests/'+r.request_id+'/decision',
            {action,version:r.version,note:form.elements.note?.value},'办理结果已保存','inbox',r.request_id);
        };
        if (admin && r.kind==='EXTRA' && r.status==='APPROVED') {
          const entry=approvalEntry(ctx,item,r,index);
          if (!receipt && entry.dates.length) approved.push(entry);
        }
        if (teacher && mine && weekly && r.status==='REJECTED' && Number.isInteger(r.weeklyRevision)) {
          enableWeeklyRetry(item,r);
        }
        if (approve) queue.push(item);
        else if (teacher && mine && (pending || item.querySelector('[data-retry-weekly]'))) submitted.push(item);
        else history.push(item);
        return item;
      });
      const receiptLink=receipt?'<p><a href="#/campus/requests?view=inbox">查看全部申请</a></p>':'';
      const p=data.page;
      if (receipt || student) {
        target.innerHTML=card(receipt?'本次申请':'我的申请',
          receiptLink+(rows.length?'':receipt?'<p>未找到可查看的申请。</p>':'<p>暂无申请记录。</p>'));
        target.firstChild.append(...rows);
      } else {
        const paged=p.total>p.size;
        const pages=Math.ceil(p.total/p.size);
        const scope=paged?'第 '+p.page+' / '+pages+' 页':'全部学期';
        const title=teacher?'待我初审':'待我审批';
        const direction=p.page===1?'下一页':p.page===pages?'上一页':'上一页或下一页';
        const noTasks=paged?'本页暂无'+title+'的申请，请查看'+direction+'。':'暂无'+title+'的申请。';
        target.innerHTML=card((paged?'本页':'')+title+' · '+queue.length,
          '<small>'+scope+(teacher?' · 本人授课的缓考申请':' · 缓考终审、选课与排课申请')+'</small>'+
          (queue.length?'':empty(noTasks)));
        const panel=target.firstChild;
        panel.append(...queue);
        if (teacher) {
          panel.insertAdjacentHTML('beforeend','<h3>我发起的 · '+submitted.length+'</h3>'+
            (submitted.length?'':empty('本页暂无待办或可重新申请的课表变更。')));
          panel.append(...submitted);
        }
        const archive=document.createElement('details');
        archive.setAttribute('data-request-history','');
        archive.innerHTML='<summary>其他申请与历史记录 · 本页 '+history.length+' 条'+(admin?'（含补课检索）':'')+'</summary>';
        archive.open=historyOpen;
        archive.append(...history);
        panel.append(archive);
        if (admin) approvalFinder(ctx,archive,approved,approvedQuery,p.page);
      }
      if (p.total>p.size) {
        const controls=document.createElement('div');
        controls.className='ac-actions';
        controls.innerHTML=button('上一页',p.page===1?'disabled':'','ghost')+'<span>'+p.page+' / '+Math.ceil(p.total/p.size)+'</span>'+
          button('下一页',p.page*p.size>=p.total?'disabled':'','ghost');
        controls.firstChild.onclick=()=>reload(p.page-1);
        controls.lastChild.onclick=()=>reload(p.page+1);
        const emptyPage=target.querySelector('.ac-empty');
        if (emptyPage && !student && !receipt) emptyPage.after(controls);
        else target.firstChild.append(controls);
      }
      if (admin && !receipt && document.activeElement===document.body) {
        if (!selected) desk.querySelector('nav [aria-current=page]').focus({preventScroll:true});
        else if (refresh) focusRecord(desk.querySelector('.ac-refresh'));
        else if (!message) {
          const heading=target.querySelector('h2');
          heading.tabIndex=-1;
          focusRecord(historyOpen?target.querySelector('[data-find-approved]'):heading);
        }
      }
    };

    // Capture edits made while the refresh request was in flight, just before remounting.
    const editor=refresh && view==='apply' && root.querySelector('.ac-form');
    const draft=editor ? new FormData(editor) : null;
    const approvedQuery=root.querySelector('[data-find-approved]')?.value || '';
    const historyOpen=!!root.querySelector('[data-request-history][open]');
    root.innerHTML='<div class="ac-desk" data-desk="'+view+'"><nav aria-label="教务申请分区">'+
      Object.entries(tabs).map(([k,v])=>'<a href="#/campus/requests?view='+k+'"'+(view===k?' aria-current="page"':'')+'>'+v+'</a>').join('')+
      '<button class="btn ghost ac-refresh" type="button">刷新</button></nav><div role="status" class="ac-message">'+e(message)+'</div>'+
      (teacher && view==='inbox'?'<div role="status" data-calendar-change></div>':'')+
      '<div class="ac-content"></div></div>';
    const target=root.querySelector('.ac-content');
    const desk=root.querySelector('.ac-desk');
    moveNoticeInline('calendar',desk.querySelector('[data-calendar-change]'));
    const currentPage=data.page.page;
    root.querySelector('.ac-refresh').onclick=()=>reload(currentPage,true);
    function reload(number,refresh=false) {
      return run(()=>render(ctx,view,refresh?'已刷新':'',number,refresh));
    }
    async function run(task,form,progress) {
      if (!active() || desk.hasAttribute('aria-busy')) return;
      desk.setAttribute('aria-busy','true');
      const status=root.querySelector('.ac-message');
      status.setAttribute('role','status');
      status.textContent=progress || (form?'正在提交…':'正在读取…');
      const controls=[...desk.querySelectorAll('button:enabled, [data-find-approved]:enabled, [data-page-jump]:enabled')];
      if (form) controls.push(...form.querySelectorAll('input:enabled, select:enabled, textarea:enabled'));
      controls.forEach(c=>c.disabled=true);
      try {
        await task();
        return true;
      } catch (err) {
        if (active()) {
          status.textContent=err.message;
          status.setAttribute('role','alert');
          if (form?.closest('.ac-request')?.querySelector('[data-weekly-request]')) {
            // A global toast can outlive this review. Focus the persistent message in this desk.
            status.tabIndex=-1;
            status.focus();
            status.scrollIntoView({block:'center',behavior:'instant'});
          } else ctx.toast(err.message,true);
        }
      } finally {
        desk.removeAttribute('aria-busy');
        controls.forEach(c=>c.disabled=false);
      }
    }
    async function send(form,method,path,body,done,next=view,requestId=null) {
      let created;
      const saved=await run(async ()=>{
        const result=await api(method,base+path,body);
        if (path==='/requests') created=result?.id;
        if (!active()) return;
        if (requestId) notes.delete(requestId);
        delete form.dataset.edited;
        if (next===view) {
          try {
            const weeklyDecision=requestId && form.closest('.ac-request')?.querySelector('[data-weekly-request]');
            await render(ctx,next,done,currentPage);
            if (requestId && active() && result?.status) {
              const item=[...root.querySelectorAll('.ac-request')].find(row=>row.dataset.requestId===requestId);
              const status=root.querySelector('.ac-message');
              const text=states[result.status];
              if (status && text) status.textContent=done+' · '+text;
              // A closed details element can still expose descendant rectangles.
              const archive=item?.closest('[data-request-history]');
              if (archive && !weeklyDecision) archive.open=true;
              const node=item?.querySelector('.ac-trail [aria-current]');
              const feedback=!weeklyDecision && node?.offsetWidth ? node : status;
              if (feedback) {
                feedback.tabIndex=-1;
                feedback.focus({preventScroll:true});
                feedback.scrollIntoView({block:'center',behavior:'instant'});
                Ink.cue(feedback,[{opacity:.35,translate:'0 -4px'},
                  {opacity:1,translate:'0 0'}],270,'approval');
              }
            }
            if (weeklyDecision && active() && !result?.status) {
              const message=root.querySelector('.ac-message');
              if (message) {
                message.tabIndex=-1;
                message.focus();
                message.scrollIntoView({block:'center',behavior:'instant'});
              }
            }
          } catch (err) {
            if (requestId && active()) form.replaceWith(done+'，请刷新查看最新状态。');
            throw err;
          }
        }
      },form);
      if (saved && active() && next!==view) {
        ctx.toast(done);
        ctx.navigate('requests?view='+next+(created?'&requestId='+encodeURIComponent(created):''));
      }
    }

    function policy() {
      target.innerHTML=card('选课与排课规则','<form class="ac-form"><div class="ac-grid">'+select('termId','学期',terms)+
        select('classId','学分限制范围',option('','全学期')+data.classes.map(c=>option(c.class_id,c.name)).join(''))+
        field('creditLimit','学分上限','number','min="0.01" max="999" step="0.01" placeholder="留空不限制或沿用学期规则"')+
        '</div><div class="ac-checks"><label><input type="checkbox" name="allowConflict"> 允许学生申请冲突选课</label>'+
        '<label><input type="checkbox" name="requireApproval"> 教师新增课次、调课需教务批准</label></div>'+
        '<small>班级只覆盖学分上限。已录取学生保留原席位，新增和递补会重新核对资格。</small>'+
        button('保存规则')+'</form>');
      const form=target.querySelector('form'), f=form.elements;
      let revision=0;
      function read() {
        const policy=data.policies.find(p=>p.term_id===f.termId.value && p.cohort===f.classId.value);
        revision=policy?.revision || 0;
        f.creditLimit.value=policy?.credit_limit ?? '';
        f.allowConflict.checked=!!Number(policy?.allow_conflict);
        f.requireApproval.checked=!!Number(policy?.require_approval);
        form.querySelector('.ac-checks').hidden=!!f.classId.value;
      }
      f.classId.onchange=f.termId.onchange=read;
      read();
      form.onsubmit=event=>{
        event.preventDefault();
        send(form,'PUT','/policies',{termId:f.termId.value,classId:f.classId.value,version:revision,
          creditLimit:f.creditLimit.value?Number(f.creditLimit.value):null,allowConflict:f.allowConflict.checked,
          requireApproval:f.requireApproval.checked},'学期规则已保存');
      };
    }

    function apply() {
      const conflict=params.get('conflict');
      const replacing=conflict && params.get('replaceCourseId');
      const options=teacher?['MOVE','CANCEL','EXTRA']:['DEFER','CREDIT','CONFLICT','APPEAL'];
      target.innerHTML=card('填写申请','<form class="ac-form">'+
        select('kind','申请事项',options.map(k=>option(k,kinds[k],k==='CONFLICT' && !!conflict)).join(''))+
        '<div data-fields></div>'+memo('reason','申请理由')+button('提交申请')+'</form>');
      const form=target.querySelector('form'), f=form.elements, fields=form.querySelector('[data-fields]');
      if (editor && editor.hasAttribute('data-edited')) form.dataset.edited='true';
      form.oninput=event=>{
        if (event.target!==f.kind) form.dataset.edited='true';
      };
      const upcoming=kind=>board.sessions.filter(s=>s.kind===kind && !s.rollTaken && !s.hasLeave &&
        (s.date>today || (s.date===today && s.start.slice(0,8)>localTime)));
      const sessionOptions=kind=>placeholder('请选择场次')+upcoming(kind).map(s=>{
        const blocked=f.kind.value==='CANCEL' && s.hasArchivedLeave;
        return option(s.sessionId,courseName(course(s.courseId))+' · '+s.date+' '+s.start.slice(0,5)+
          (blocked?' · 已有请假归档，不能停课':''),false,blocked,[s.courseId,s.version]);
      }).join('');
      function change() {
        const kind=f.kind.value;
        let html='';
        if (kind==='CREDIT') {
          const credits=data.credits.filter(c=>c.limit!=null && data.terms.some(t=>
            t.term_id===c.termId && (!t.ends_on || shortDate(t.ends_on)>=today)));
          html=select('termId','学期',placeholder('请选择设有上限的学期')+credits.map(c=>option(c.termId,
            data.terms.find(t=>t.term_id===c.termId).title+' · 已选 '+c.enrolled+' / 上限 '+Math.max(c.limit,c.approved||0))).join(''))+
            field('amount','申请后的总学分上限','number','required min="0.01" max="999" step="0.01"');
        } else if (kind==='DEFER') {
          html=select('sessionId','待考场次',sessionOptions('EXAM'))+
            field('evidence','材料凭据','text','required maxlength="500" placeholder="填写证明编号或已提交材料的查验说明"')+
            '<small>请在开考前提交。任课教师初审、教务终审后自动回写缓考。请勿填写病历等敏感信息。</small>';
        } else if (kind==='CONFLICT') {
          html=field('courseId','目标开课编号','text','maxlength="32" required value="'+e(conflict || '')+'"'+(replacing?' readonly':''))+
            (replacing?'<div class="ac-comparison"><div>原班 '+e(replacing)+(course(replacing)?' · '+e(courseName(course(replacing))):'')+'</div>'+
              '<div>目标班 '+e(conflict)+(course(conflict)?' · '+e(courseName(course(conflict))):'')+'</div></div>'+
              '<small>审批通过后仍须在选课页确认换班。</small>':
              '<small>仅用于允许例外且确有时间冲突的课程。批准后须在选课截止前返回选课页确认。</small>');
        } else if (kind==='APPEAL') {
          html=select('courseId','本人抽签记录',placeholder('选择已抽签课程')+
            data.lotteries.filter(l=>l.draw_rank).map(l=>option(l.course_id,
              l.subject_code+' · '+l.name+' · 班号 '+l.section_code+' · '+l.title+' · 第 '+l.draw_rank+' 位')).join(''));
        } else {
          html=kind==='EXTRA'?select('courseId','教学班',placeholder('选择教学班')+courses.map(c=>
            option(c.courseId,courseName(c),false,false,[c.revision,c.code])).join('')):
            select('sessionId','原课次',sessionOptions('CLASS'));
          if (kind==='CANCEL' && upcoming('CLASS').some(s=>s.hasArchivedLeave))
            html+='<small>已有请假归档的课次须保留，不能停课，可申请调课。</small>';
          if (kind!=='CANCEL') html+='<div class="ac-grid">'+field('date','新日期','date','min="'+today+'" required')+
            select('roomId','教室',board.rooms.map(r=>option(r.roomId,r.name+' · '+r.capacity+' 席')).join(''))+
            field('start','开始','time')+field('end','结束','time')+'</div>';
          html+='<div class="ac-comparison" aria-live="polite"></div>'+
            '<small>待批期间原课表不变。获批时再次检查课表和考勤，变更后通知在册学生。</small>';
        }
        fields.innerHTML=html;
        compare();
      }
      function compare() {
        const summary=fields.querySelector('.ac-comparison');
        if (!teacher || !summary) return;
        const original=board.sessions.find(s=>s.sessionId===f.sessionId?.value);
        const room=id=>board.rooms.find(r=>r.roomId===id)?.name||'待选教室';
        const lines=[];
        if (original) lines.push('原安排　'+original.date+' '+original.start.slice(0,5)+'–'+original.end.slice(0,5)+' · '+room(original.roomId));
        if (f.kind.value==='CANCEL') {
          if (original) lines.push('获批后　取消该课次');
        } else if (f.date.value || f.start.value || f.end.value) {
          lines.push('新安排　'+(f.date.value||'待填日期')+' '+(f.start.value||'待填')+'–'+(f.end.value||'待填')+' · '+room(f.roomId.value));
        }
        summary.replaceChildren(...lines.map(text=>{
          const line=document.createElement('div');
          line.textContent=text;
          return line;
        }));
      }
      if (teacher) fields.addEventListener('change',compare);
      f.kind.onchange=change;
      if (draft) f.kind.value=draft.get('kind');
      change();
      // A timetable link may outlive both its session and the teacher's assignment.
      // Prefill only from current options. Never carry a reason or submit on navigation.
      if (!draft && !selected && teacher && params.has('schedule')) {
        const kind=params.get('schedule');
        const source=course(params.get('courseId'));
        const item=upcoming('CLASS').find(s=>s.sessionId===params.get('sessionId'));
        const current=source && (kind==='EXTRA' || (kind==='MOVE' && item
          && item.courseId===source.courseId && String(item.version)===params.get('version')));
        const status=root.querySelector('.ac-message');
        if (current && board.rooms.some(r=>r.roomId===params.get('roomId'))) {
          f.kind.value=kind;
          change();
          const key=kind==='MOVE'?'sessionId':'courseId';
          for (const name of [key,'date','roomId','start','end']) f.namedItem(name).value=params.get(name)||'';
          form.dataset.edited='true';
          status.textContent='已从课表带入草稿。请核对教学班、日期和教室，填写理由后提交审批。';
        } else {
          status.setAttribute('role','alert');
          status.textContent='原课次、教学班或教室已不可用，请回课表重新核对。未提交申请。';
        }
      }
      if (draft) {
        // The same ID may now refer to a rescheduled class or a revised offering.
        // Compare the options actually selected when the refresh finished.
        let review;
        for (const [name,value] of draft) {
          const input=f.namedItem(name);
          if (!input) continue;
          input.value=value;
          if (input.tagName!=='SELECT' || !value) continue;
          const previous=editor.elements.namedItem(name).selectedOptions[0];
          const current=input.selectedOptions[0];
          if (!current || current.disabled || current.dataset.snapshot!==previous?.dataset.snapshot) {
            input.value='';
            review ||= input;
          }
        }
        if (review) {
          const status=root.querySelector('.ac-message');
          status.id='ac-review-selection';
          status.setAttribute('role','alert');
          const title=review.labels[0].querySelector('span').textContent;
          status.textContent='已刷新，'+title+'已变更或不可用，请核对后重新选择。其他填写内容已保留。';
          review.setAttribute('aria-describedby',status.id);
          review.focus();
          review.onchange=()=>{
            if (!review.value) return;
            review.removeAttribute('aria-describedby');
            status.setAttribute('role','status');
            status.textContent='已重新选择，请核对申请内容后提交。';
          };
        }
      }
      compare();
      async function reviewConflict(body) {
        body.courseId=body.courseId.trim();
        if (!refresh && body.courseId===conflict && params.has('expectedRevision') && params.get('expectedCode')) {
          body.expectedRevision=Number(params.get('expectedRevision'));
          body.expectedCode=params.get('expectedCode');
          if (replacing) {
            body.replaceCourseId=replacing;
            body.expectedSourceRosterVersion=params.get('expectedSourceRosterVersion');
          }
          return true;
        }
        // A typed ID or a refreshed application has no reviewed offering snapshot.
        let accepted=false;
        const checked=await run(async()=>{
          if (!body.courseId) throw new Error('请填写目标开课编号。');
          const catalog=await api('GET','/api/schedule/enroll?courseId='+encodeURIComponent(body.courseId));
          if (!active()) return;
          const current=catalog.courses.find(c=>c.courseId===body.courseId);
          if (!current || current.joined) throw new Error('未找到可申请的教学班，请返回选课页重新选择。');
          const source=catalog.switchSources?.[current.courseId];
          if (replacing && source?.courseId!==replacing) throw new Error('原班已变化，请返回选课页重新选择。');
          body.expectedRevision=current.revision;
          body.expectedCode=current.code;
          if (source) {
            body.replaceCourseId=source.courseId;
            body.expectedSourceRosterVersion=source.rosterVersion;
          }
          const origin=source?'从 '+source.sectionCode+' 换至 ':'';
          accepted=await confirmAction('确认申请冲突选课？'+origin+courseName(current)+' · '+current.teacher);
        },form,'正在核对教学班…');
        if (checked && !accepted && active()) {
          root.querySelector('.ac-message').textContent='已取消核对，申请尚未提交。';
        }
        return checked && accepted;
      }
      form.onsubmit=async event=>{
        event.preventDefault();
        const body=Object.fromEntries(new FormData(form));
        if (body.kind==='CONFLICT' && !await reviewConflict(body)) return;
        const s=board.sessions.find(s=>s.sessionId===body.sessionId);
        if (s) body.sessionVersion=s.version;
        if (body.amount) body.amount=Number(body.amount);
        if (body.date) {
          const {date,start,end,roomId}=body;
          if (body.kind==='MOVE' && s && date===s.date && roomId===s.roomId
              && start===s.start.slice(0,5) && end===s.end.slice(0,5)) {
            const status=root.querySelector('.ac-message');
            status.setAttribute('role','alert');
            status.textContent='新安排与原课表相同，请修改日期、时间或教室。';
            f.date.focus();
            return;
          }
          if (body.kind==='EXTRA') {
            const selected=course(body.courseId);
            if (!selected) return ctx.toast('请刷新并重新选择教学班。',true);
            body.expectedRevision=selected.revision;
            body.expectedCode=selected.code;
          }
          body.slot={courseId:s?.courseId || body.courseId,date,start,end,roomId};
          for (const k of ['date','start','end','roomId']) delete body[k];
        }
        send(form,'POST','/requests',body,'申请已提交','inbox');
      };
    }

    async function draw() {
      target.innerHTML=(admin?card('开启预选','<div data-start></div>'):'')+
        card('抽签记录','<p>预选先后不影响顺序。抽签时重新核对资格与教室容量，未中签的合格学生按抽签顺序候补。</p>'+
          (data.lotteries.length?'':empty('暂无预选教学班。'))+'<div data-draws></div>');
      const draws=target.querySelector('[data-draws]');
      for (const l of data.lotteries) {
        const item=document.createElement('article');
        item.className='ac-draw';
        const drawn=!!l.drawn_at;
        const upcoming=!drawn && !l.expired && l.add_opens_on && today<shortDate(l.add_opens_on);
        const open=l.can_enter ?? (!drawn && !l.expired && !upcoming && today<=shortDate(l.closes_on));
        const state=l.expired?'学期已结束，未抽签':upcoming?'尚未开放':
          states[l.outcome] || (drawn?'已抽签':open?'预选中':'待抽签');
        const entries=admin?data.draws.filter(d=>d.course_id===l.course_id):[];
        item.innerHTML='<header><strong>'+e(l.subject_code+' · '+l.name)+'</strong><span class="edu-tag">'+state+'</span></header>'+
          '<small>'+e(l.title+' · '+l.section_code)+'　'+(l.add_opens_on?e(shortDate(l.add_opens_on))+' 开放 · ':'')+
          e(shortDate(l.closes_on))+' 截止</small>'+
          '<p>已申请 '+l.applicants+' 人 · 计划 '+l.capacity+' 席'+(l.draw_rank?' · 我的签位 '+l.draw_rank:'')+'</p>'+
          (l.explanation?'<p>'+e(l.explanation)+'</p>':'')+
          (entries.length?'<details><summary>查看签位与录取明细</summary><ol>'+entries.map(d=>
            '<li>'+e(d.sno+' '+d.name)+' · '+states[d.outcome]+(d.explanation?' · '+e(d.explanation):'')+'</li>').join('')+'</ol></details>':'')+
          '<div class="ac-actions"></div>';
        const actions=item.querySelector('.ac-actions');
        if (student && upcoming) {
          actions.innerHTML=button('参加预选','disabled');
        } else if (student && open) {
          const join=l.outcome!=='APPLIED';
          actions.innerHTML=button(join?'参加预选':'撤销预选','',join?'primary':'ghost');
          actions.firstChild.onclick=()=>send(item,'PUT','/lotteries/'+l.course_id+'/entry',{join},join?'已参加预选':'已撤销预选');
        } else if (admin && !drawn && !upcoming && !l.expired) {
          function prompt() {
            actions.innerHTML=button('截止并抽签');
            actions.firstChild.onclick=()=>{
              actions.innerHTML='<small>本班将停止预选并立即分配名额，结果不可重抽。</small>'+button('取消','','ghost')+button('确认抽签');
              actions.querySelector('button').onclick=prompt;
              actions.lastChild.onclick=()=>send(item,'POST','/lotteries/'+l.course_id+'/draw',{closeEarly:open},'已完成抽签并通知学生');
              actions.lastChild.focus();
            };
          }
          prompt();
        } else if (student && l.draw_rank) actions.innerHTML='<a href="#/campus/enroll">查看当前选课及候补状态</a>';
        draws.append(item);
      }
      if (!admin) return;
      const start=target.querySelector('[data-start]');
      const id=params.get('course') || '';
      start.innerHTML='<form data-search class="ac-actions">'+field('q','查找教学班','search','maxlength="100" value="'+e(id)+'"')+
        button('查询','type="submit"','ghost')+'</form><div data-options></div>';
      let sequence=0;
      async function search(q,page=1) {
        const token=++sequence;
        const catalog=await api('GET','/api/schedule/enroll?'+new URLSearchParams({q,page,size:50}));
        if (!active() || !start.isConnected || sequence!==token) return;
        const available=catalog.courses.filter(c=>c.canStartLottery);
        const zone=start.querySelector('[data-options]');
        zone.innerHTML=(available.length?'<form class="ac-form"><div class="ac-grid">'+
          select('courseId','空教学班',placeholder('选择教学班')+available.map(c=>option(c.courseId,courseName(c),id===c.courseId)).join(''))+
          field('closesOn','预选截止日','date','min="'+today+'" required')+'</div>'+button('开启预选')+'</form>':
          empty('本页没有可开启预选的空班，请查询其他教学班。'))+
          (catalog.total>50?'<div class="ac-actions" data-pages>'+button('上一页',page<=1?'disabled':'','ghost')+
            button('下一页',page*50>=catalog.total?'disabled':'','ghost')+'</div>':'');
        const pages=zone.querySelector('[data-pages]');
        if (pages) {
          pages.firstChild.onclick=()=>search(q,page-1);
          pages.lastChild.onclick=()=>search(q,page+1);
        }
        const form=zone.querySelector('form');
        if (!form) return;
        form.onsubmit=event=>{
          event.preventDefault();
          const c=available.find(v=>v.courseId===form.elements.courseId.value);
          send(form,'POST','/lotteries',{courseId:c.courseId,expectedCode:c.code,expectedRevision:c.revision,
            expectedTeacherId:c.teacherId,closesOn:form.elements.closesOn.value},'已开启本班预选');
        };
      }
      start.querySelector('form').onsubmit=event=>{
        event.preventDefault();
        search(event.target.elements.q.value).catch(err=>ctx.toast(err.message,true));
      };
      await search(id);
    }

    if (view==='policy') policy();
    else if (view==='apply') apply();
    else if (view==='draw') await draw();
    else recordList();
  }

  function showChange(container, previous, current) {
    const alert = document.createElement('div');
    alert.className = 'ac-offering-change';
    alert.setAttribute('role', 'alert');
    alert.tabIndex = -1;
    const label = c => c.code + ' · ' + c.name + (c.teacher ? ' · ' + c.teacher : '');
    const next = current ? '当前为“' + label(current) + '”' : '当前列表中已找不到这门课';
    alert.textContent = '开课信息已更新，本次未提交。原选“' + label(previous) + '”，' + next + '。请核对后重新选择。';
    container.prepend(alert);
    alert.focus();
  }

  return {render, showChange, dirty, busy};
})();
