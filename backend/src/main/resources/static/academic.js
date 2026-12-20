/* Academic requests use the same view lifetime and session as the rest of the campus. */
const AcademicUI = (() => {
  'use strict';
  const base = '/api/academic';
  const kinds = {DEFER:'缓考', CREDIT:'学分超限', CONFLICT:'冲突选课', APPEAL:'抽签复核',
    MOVE:'调课', CANCEL:'停课', EXTRA:'补课'};
  const states = {TEACHER:'待教师审核', OFFICE:'待教务审核', APPROVED:'已通过', REJECTED:'已驳回',
    WITHDRAWN:'已撤回', APPLIED:'已预选', WAITING:'候补', ENROLLED:'已录取', INELIGIBLE:'未录取'};
  const shortDate = v => String(v || '').slice(0,10);
  const button = (caption, attrs='', cls='primary') => '<button class="btn '+cls+'" '+attrs+'>'+caption+'</button>';
  const label = (name,control) => '<label><span>'+name+'</span>'+control+'</label>';
  const field = (name,title,type='text',attrs='required') => label(title,
    '<input class="input" name="'+name+'" type="'+type+'" '+attrs+'>');
  const memo = (name,title) => label(title,'<textarea class="input" rows="2" maxlength="500" required name="'+name+'"></textarea>');
  const card = (title,content) => '<section class="edu-card"><h2>'+title+'</h2>'+content+'</section>';
  const empty = msg => '<p class="ac-empty">'+msg+'</p>';

  async function render(ctx, selected, message='', page=1, refresh=false) {
    const {api,root,esc:e,role,user,active}=ctx;
    const admin=role==='ADMIN', teacher=role==='TEACHER', student=role==='STUDENT';
    const params = new URLSearchParams(location.hash.split('?')[1]);
    const tabs = {inbox:student?'办理记录':'申请审核', ...(admin?{policy:'学期规则'}:{apply:'发起申请'}),draw:'预选抽签'};
    const asked = selected || params.get('view');
    const view = Object.hasOwn(tabs,asked)?asked:'inbox';
    const data=await api('GET',base+'?page='+page);
    if (!active()) return;
    const board=data.board || {};
    const courses=board.courses || [];
    const course=id=>courses.find(c=>c.courseId===id);
    const option=(key,text,on=false)=>'<option value="'+e(String(key))+'"'+(on?' selected':'')+'>'+e(String(text))+'</option>';
    const select=(key,title,items)=>label(title,'<select name="'+key+'" class="input"'+(key==='classId'?'':' required')+'>'+items+'</select>');
    const placeholder=caption=>option('',caption);
    const today=shortDate(data.now);
    const terms=data.terms.map(t=>option(t.term_id,t.title)).join('');
    const courseName=c=>c.code+' · '+c.name+' · '+c.sectionCode+' · '+c.term;

    const recordList = () => {
      const rows=data.requests.map(r=>{
        const mine=role===r.actor_role && user.userId===r.actor_id;
        const pending=['OFFICE','TEACHER'].includes(r.status);
        const approve=(admin && r.status==='OFFICE') || (teacher && r.status==='TEACHER' && !mine);
        const actions = approve ? memo('note',r.kind==='APPEAL'?'复核结论及处理说明':'办理意见')+
          '<div class="ac-actions">'+button('驳回','value="REJECT"','ghost')+button('通过','value="APPROVE"')+'</div>' :
          mine && pending ? button('撤回申请','value="WITHDRAW"','ghost') : '';
        const item=document.createElement('article');
        item.className='ac-request';
        item.innerHTML='<header><strong>'+kinds[r.kind]+' · '+e(r.summary)+'</strong><span class="edu-tag'+(pending?' warm':'')+'">'+states[r.status]+'</span></header>'+
          '<small>'+e(r.actor_name)+' · '+e(shortDate(r.submitted_at))+'</small><p>'+e(r.reason)+'</p>'+
          (r.evidence?'<p>材料凭据　'+e(r.evidence)+'</p>':'')+
          (r.teacher_note?'<p>教师意见　'+e(r.teacher_note)+'</p>':'')+
          (r.decision?'<p>办理结果　'+e(r.decision)+'</p>':'')+
          (actions?'<form>'+actions+'</form>':'');
        const form=item.querySelector('form');
        if (form) form.onsubmit=event=>{
          event.preventDefault();
          const action=event.submitter?.value;
          if (!action) return;
          send(form,'POST','/requests/'+r.request_id+'/decision',
            {action,version:r.version,note:form.elements.note?.value},'办理结果已保存','inbox');
        };
        return item;
      });
      target.innerHTML=card(student?'我的申请':'申请与办理记录',rows.length?'':'<p>暂无申请记录。</p>');
      target.firstChild.append(...rows);
      const p=data.page;
      if (p.total>p.size) {
        const controls=document.createElement('div');
        controls.className='ac-actions';
        controls.innerHTML=button('上一页',p.page===1?'disabled':'','ghost')+'<span>'+p.page+' / '+Math.ceil(p.total/p.size)+'</span>'+
          button('下一页',p.page*p.size>=p.total?'disabled':'','ghost');
        controls.firstChild.onclick=()=>render(ctx,'inbox','',p.page-1);
        controls.lastChild.onclick=()=>render(ctx,'inbox','',p.page+1);
        target.firstChild.append(controls);
      }
    };

    // Capture edits made while the refresh request was in flight, just before remounting.
    const editor=refresh && view==='apply' && root.querySelector('.ac-form');
    const draft=editor ? new FormData(editor) : null;
    root.innerHTML='<div class="ac-desk" data-desk="'+view+'"><nav aria-label="教务申请分区">'+
      Object.entries(tabs).map(([k,v])=>'<a href="#/campus/requests?view='+k+'"'+(view===k?' aria-current="page"':'')+'>'+v+'</a>').join('')+
      '<button class="btn ghost ac-refresh" type="button">刷新</button></nav><div role="status" class="ac-message">'+e(message)+'</div><div class="ac-content"></div></div>';
    const target=root.querySelector('.ac-content');
    let busy=false;
    root.querySelector('.ac-refresh').onclick=()=>{
      if (busy) return;
      busy=true;
      render(ctx,view,'已刷新',page,true).catch(err=>{
        if (active()) ctx.toast(err.message,true);
      }).finally(()=>{busy=false;});
    };
    async function send(form,method,path,body,done,next=view) {
      if (busy || !active()) return;
      busy=true;
      const status=root.querySelector('.ac-message');
      status.textContent='正在提交…';
      const buttons=[...form.querySelectorAll('button')];
      buttons.forEach(b=>b.disabled=true);
      try {
        await api(method,base+path,body);
        if (!active()) return;
        if (next!==view) {
          ctx.toast(done);
          ctx.navigate('requests?view='+next);
        } else {
          await render(ctx,next,done);
        }
      } catch (err) {
        if (active()) {
          status.textContent=err.message;
          status.setAttribute('role','alert');
          ctx.toast(err.message,true);
        }
      } finally {
        busy=false;
        buttons.forEach(b=>b.disabled=false);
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
      const options=teacher?['MOVE','CANCEL','EXTRA']:['DEFER','CREDIT','CONFLICT','APPEAL'];
      target.innerHTML=card('填写申请','<form class="ac-form">'+
        select('kind','申请事项',options.map(k=>option(k,kinds[k],k==='CONFLICT' && !!conflict)).join(''))+
        '<div data-fields></div>'+memo('reason','申请理由')+button('提交申请')+'</form>');
      const form=target.querySelector('form'), f=form.elements, fields=form.querySelector('[data-fields]');
      const upcoming=kind=>board.sessions.filter(s=>s.kind===kind && s.date>=today && !s.rollTaken && !s.hasLeave);
      const sessionOptions=kind=>placeholder('请选择场次')+upcoming(kind).map(s=>option(s.sessionId,
        courseName(course(s.courseId))+' · '+s.date+' '+s.start.slice(0,5))).join('');
      function change() {
        const kind=f.kind.value;
        let html='';
        if (kind==='CREDIT') {
          const credits=data.credits.filter(c=>c.limit!=null);
          html=select('termId','学期',placeholder('请选择设有上限的学期')+credits.map(c=>option(c.termId,
            data.terms.find(t=>t.term_id===c.termId).title+' · 已选 '+c.enrolled+' / 上限 '+Math.max(c.limit,c.approved||0))).join(''))+
            field('amount','申请后的总学分上限','number','required min="0.01" max="999" step="0.01"');
        } else if (kind==='DEFER') {
          html=select('sessionId','待考场次',sessionOptions('EXAM'))+
            field('evidence','材料凭据','text','required maxlength="500" placeholder="填写证明编号或已提交材料的查验说明"')+
            '<small>请在开考前提交。任课教师初审、教务终审后自动回写缓考。请勿填写病历等敏感信息。</small>';
        } else if (kind==='CONFLICT') {
          html=field('courseId','目标开课编号','text','maxlength="32" required value="'+e(conflict || '')+'"')+
            '<small>仅用于允许例外且确有时间冲突的课程。批准后须在选课截止前返回选课页确认。</small>';
        } else if (kind==='APPEAL') {
          html=select('courseId','本人抽签记录',placeholder('选择已抽签课程')+
            data.lotteries.filter(l=>l.draw_rank).map(l=>option(l.course_id,l.subject_code+' · '+l.name+' · 第 '+l.draw_rank+' 位')).join(''));
        } else {
          html=kind==='EXTRA'?select('courseId','教学班',placeholder('选择教学班')+courses.map(c=>option(c.courseId,courseName(c))).join('')):
            select('sessionId','原课次',sessionOptions('CLASS'));
          if (kind!=='CANCEL') html+='<div class="ac-grid">'+field('date','新日期','date','min="'+today+'" required')+
            select('roomId','教室',board.rooms.map(r=>option(r.roomId,r.name+' · '+r.capacity+' 席')).join(''))+
            field('start','开始','time')+field('end','结束','time')+'</div>';
          html+='<small>获批时再次检查课表和考勤。办理完成后，系统会通知在册学生。</small>';
        }
        fields.innerHTML=html;
      }
      f.kind.onchange=change;
      if (draft) f.kind.value=draft.get('kind');
      change();
      if (draft) {
        for (const [name,value] of draft) {
          const input=f.namedItem(name);
          if (!input) continue;
          input.value=value;
          if (input.tagName==='SELECT' && input.value!==value) {
            root.querySelector('.ac-message').textContent='已刷新，原选项已不可用，请重新选择。';
          }
        }
      }
      form.onsubmit=event=>{
        event.preventDefault();
        const body=Object.fromEntries(new FormData(form));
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
        const drawn=!!l.drawn_at, open=!drawn && today<=shortDate(l.closes_on);
        const state=states[l.outcome] || (drawn?'已抽签':open?'预选中':'待抽签');
        const entries=admin?data.draws.filter(d=>d.course_id===l.course_id):[];
        item.innerHTML='<header><strong>'+e(l.subject_code+' · '+l.name)+'</strong><span class="edu-tag">'+state+'</span></header>'+
          '<small>'+e(l.title+' · '+l.section_code)+'　'+e(shortDate(l.closes_on))+' 截止</small>'+
          '<p>已申请 '+l.applicants+' 人 · 计划 '+l.capacity+' 席'+(l.draw_rank?' · 我的签位 '+l.draw_rank:'')+'</p>'+
          (l.explanation?'<p>'+e(l.explanation)+'</p>':'')+
          (entries.length?'<details><summary>查看签位与录取明细</summary><ol>'+entries.map(d=>
            '<li>'+e(d.sno+' '+d.name)+' · '+states[d.outcome]+(d.explanation?' · '+e(d.explanation):'')+'</li>').join('')+'</ol></details>':'')+
          '<div class="ac-actions"></div>';
        const actions=item.querySelector('.ac-actions');
        if (student && open) {
          const join=l.outcome!=='APPLIED';
          actions.innerHTML=button(join?'参加预选':'撤销预选','',join?'primary':'ghost');
          actions.firstChild.onclick=()=>send(item,'PUT','/lotteries/'+l.course_id+'/entry',{join},join?'已参加预选':'已撤销预选');
        } else if (admin && !drawn) {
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
        const available=catalog.courses.filter(c=>!c.enrolled && !c.waiting && c.addClosesOn>=today &&
          !data.lotteries.some(l=>l.course_id===c.courseId));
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

  return {render, showChange};
})();
