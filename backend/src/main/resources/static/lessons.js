/* One scheduled class, with the same course shell and per-login request scope as the gradebook. */
const Lessons = (() => {
  const enc = encodeURIComponent;
  const selection = '<button type="button"><selectedcontent></selectedcontent></button>';
  const url = (course,session) => '#/lessons/'+enc(course)+(session?'?session='+enc(session):'');
  const dirty = () => !!app.querySelector('#lessons [data-edited]');
  const stateName = {WAITING:'待批改',RETURNED:'请修订',ACCEPTED:'已通过'};
  const text = value => `<span class="ls-copy">${esc(value)}</span>`;
  const btn = (action,label,primary=false) => `<button type="button" data-do="${action}" class="btn ${primary?'primary':'ghost'}">${label}</button>`;
  const date = value => value.slice(0,16).replace('T',' ');
  const when = row => row.date+' '+row.start.slice(0,5)+' · '+row.room;
  const example = {
    goal:'怎样让全班名单上一个人也不少？',prerequisite:'知道怎样用学号找到同一个人。',
    catchUp:'',example:'学生表里有三人。阿禾选了速写和素描，许宁选了素描，林山还没选课。把学生表放在左边，选课记录放在右边。',
    questions:[
      {prompt:'想查出全班学生各自的选课情况，该用哪种连接？',a:'只列出能匹配的记录（INNER JOIN）',b:'保留左边的全部学生（LEFT JOIN）',answer:'B',
       explanation:'只取匹配的记录，虽然有三行，却只有两个人。阿禾占了两行，林山被漏掉了。用左连接会得到第四行，林山的课程列是 NULL。'},
      {prompt:'这次要列出所有课程，连没人选的版画课也要显示。用 LEFT JOIN 时，哪张表放左边？',a:'课程表',b:'选课记录表',answer:'A',
       explanation:'选课记录里没有版画课。把课程表放在左边，没人选的课才会保留下来。'}
    ]
  };

  function field(name,label,max,value='',rows=0) {
    return `<label>${label}${rows
      ? `<textarea class="input" name="${name}" rows="${rows}" maxlength="${max}">${esc(value)}</textarea>`
      : `<input class="input" name="${name}" maxlength="${max}" value="${esc(value)}">`}</label>`;
  }

  function readMaterial(form) {
    const values=new FormData(form);
    const read=name=>values.get(name).trim();
    const questions=[1,2].map(n=>Object.fromEntries(
      ['prompt','a','b','answer','explanation'].map(k=>[k,read(k+n)])));
    return {goal:read('goal'),prerequisite:read('prerequisite'),catchUp:read('catchUp'),example:read('example'),
      assignment:read('assignment'),rubric:read('rubric'),dueDays:read('dueDays')?Number(read('dueDays')):null,questions};
  }

  function editor(doc={},canRestore=false) {
    const question=(q={},n)=>`<fieldset class="ls-fields"><legend>${n===1?'课前自测':'换一个情境'}</legend>
      ${field('prompt'+n,'问题',500,q.prompt,2)}
      <div class="ls-pair">${field('a'+n,'选项 A',240,q.a)}${field('b'+n,'选项 B',240,q.b)}</div>
      <label>正确选项<select class="input" name="answer${n}"><option value="">请选择</option>
        <option ${q.answer==='A'?'selected':''}>A</option><option ${q.answer==='B'?'selected':''}>B</option></select></label>
      ${field('explanation'+n,'作答后显示的解析',800,q.explanation,3)}
      </fieldset>`;
    return `<form id="lesson-editor" class="edu-card ls-fields">
      <div class="edu-toolbar"><h2>准备本课</h2>${btn('example','填入示例')}
        ${canRestore?btn('restore','载入上次发布版'):''}</div>
      ${field('goal','本节课希望学生做到什么',120,doc.goal)}
      ${field('prerequisite','课前需要的基础（选填）',400,doc.prerequisite,2)}
      ${field('catchUp','补选、换班或请假后要补什么（选填）',400,doc.catchUp,2)}
      ${field('example','例子或阅读材料',3000,doc.example,5)}
      ${question(doc.questions?.[0],1)}${question(doc.questions?.[1],2)}
      <details ${doc.assignment?'open':''}><summary>课后文字作业（选填）</summary><div class="ls-fields">
        ${field('assignment','作业要求',1000,doc.assignment,3)}${field('rubric','评价标准',600,doc.rubric,2)}
        <label>建议在课后几天内提交<input class="input" type="number" min="0" max="365" step="1" name="dueDays"
          placeholder="0 表示当天，可留空" value="${esc(doc.dueDays??'')}"></label>
        <small>调课后随上课日期顺延或提前。超过建议日期仍可交。</small></div></details>
      <p class="muted">草稿只有任课教师可见。学生开始学习后，原题、选项、答案和作业要求会锁定，解析仍可更新。</p>
      <div class="edu-toolbar">${btn('save','保存草稿')}${btn('publish','发布本课',true)}</div>
    </form>`;
  }

  function planHtml(page,n) {
    const plan=page.followUps.find(p=>p.question===n);
    const q=plan?.challenge;
    return `<details data-plan="${n}"><summary>第 ${n} 题 · ${q?'已设置回访':'添加回访题（选填）'}</summary>
      <div class="ls-fields"><p class="muted">回应后，折角的同学会收到一道新题。有人作答后，题目与开放时间锁定。</p>
        ${field('nextPrompt'+n,'回访问题',500,q?.prompt,2)}
        <div class="ls-pair">${field('nextA'+n,'选项 A',240,q?.a)}${field('nextB'+n,'选项 B',240,q?.b)}</div>
        <label>正确选项<select class="input" name="nextAnswer${n}"><option value="">请选择</option>
          <option ${q?.answer==='A'?'selected':''}>A</option><option ${q?.answer==='B'?'selected':''}>B</option></select></label>
        ${field('nextExplanation'+n,'作答后显示的回访解析',800,q?.explanation,3)}
        <label>几天后开放（0 表示立即）<input class="input" name="nextDays${n}" type="number" value="${plan?.days??2}"
          min="0" max="30" step="1" required></label>
        ${plan?.opensAt?`<small>开放时间　${date(plan.opensAt)}</small>`:''}
      </div></details>`;
  }

  function readPlans(form) {
    const values=new FormData(form);
    return [1,2].map(n=>{
      const read=k=>values.get('next'+k+n).trim();
      const challenge={prompt:read('Prompt'),a:read('A'),b:read('B'),answer:read('Answer'),explanation:read('Explanation')};
      const days=read('Days');
      if (!days || !form.elements['nextDays'+n].validity.valid) throw new Error('回访开放天数应为 0 至 30 的整数。');
      return {question:n,days:Number(days),challenge:Object.values(challenge).some(Boolean)?challenge:null};
    });
  }

  function overview(page) {
    const count=n=>n==null?'样本较少':n+' 人';
    return `<section class="edu-card ls-fields" id="lesson-summary">
      <h2>课前反馈</h2>${page.live?`<strong>${esc(page.live.goal)}</strong>
      ${page.summary.map((q,i)=>`<div class="ls-block"><h3>${i+1}. ${esc(page.live.questions[i].prompt)}</h3>
        <p>已作答 <b>${q.answered} / ${q.members}</b>　未作答 ${q.members-q.answered} 人</p>
        <p>首次答错　${count(q.missed)}　·　希望讲解　${count(q.folded)}</p>
        <details><summary>查看课堂例子与解析</summary><p>${text(page.live.example)}</p>
          <p>${text(page.live.questions[i].explanation)}</p></details></div>`).join('')}
        <small>只统计当前在班同学。首次答错与折角可能重合，未作答不算答错。人数过少时隐藏细分。</small>`
        :'<p class="muted">发布后，在这里看大家希望再听哪一步。</p>'}
      ${page.published?`<form id="lesson-reply" class="ls-fields">
        ${field('reply','回应全班（清空后发布可撤回回应）',600,page.reply,3)}
        ${planHtml(page,1)}${planHtml(page,2)}
        <div class="edu-toolbar">${btn('reply','发布回应',true)}${btn('withdraw','撤回本课')}</div>
      </form>`:''}
    </section>`;
  }

  function inboxHtml(data,visible,notes) {
    const pages=Math.ceil(data.total/10);
    return `<div class="edu-toolbar"><h2>作业批改</h2><span>待批改 ${data.waiting} · 共 ${data.total} 份</span></div>
      ${data.items.map(w=>`<form data-review="${esc(w.workId)}" class="ls-block ls-fields">
        <b>${esc(w.name)} · ${esc(w.sno)}　第 ${w.turn} 稿</b>
        <small>${date(w.submittedAt)}　${stateName[w.decision]}</small>
        <p>${text(w.text)}</p>
        ${w.turn>1?Revisions.controls():''}
        ${w.decision==='WAITING' && visible?`${field('feedback','给这位同学的反馈',1000,notes.get(w.workId),3)}
          <div class="edu-toolbar">${btn('return','退回修订')}${btn('accept','通过',true)}</div>`
          :w.feedback?`<p>反馈　${text(w.feedback)}</p>`:''}
      </form>`).join('')||'<p class="muted">暂无正式提交，学生草稿只有本人可见。</p>'}
      ${pages>1?`<div class="edu-toolbar">${data.page>1?btn('prev','上一页'):''}${data.page} / ${pages}${data.page<pages?btn('next','下一页'):''}</div>`:''}`;
  }

  function resultMark(correct) {
    return correct ? `<svg class="ls-stamp" viewBox="0 0 60 60" aria-hidden="true">
      <circle cx="30" cy="30" r="24" pathLength="1"/><path pathLength="1" d="M17 30Q23 32 26 40Q35 23 49 14"/>
    </svg>` : '';
  }

  function revisitHtml(t,i) {
    if (t.smoothedAt) return `<div class="ls-feedback ls-smooth" role="status">
      <svg viewBox="0 0 36 30" width="34" height="28" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true">
        <path d="M4 3h27v23H4zM10 11h12m-12 5h8"/><path class="ls-corner" d="M17 26L31 12H17Z" fill="var(--card)"/>
        <path class="ls-check" d="m20 19 4 4 9-11"/></svg>
      折角已抚平 · ${date(t.smoothedAt)}</div>`;
    if (!t.opensAt) return '';
    if (!t.challenge) return `<p class="muted">老师留了一道新题，${date(t.opensAt)} 开放回访。</p>`;
    const q=t.challenge;
    return `<div class="ls-block ls-fields ls-revisit"><h3>折角回访 · 第 ${i+1} 题</h3>
      <p>${text(q.prompt)}</p>
      ${t.solvedAt?'':['A','B'].map(key=>`<button type="button" class="btn ghost ls-option"
        data-revisit="${key}" aria-pressed="${t.last===key}"><b>${key}</b><span>${esc(key==='A'?q.a:q.b)}</span></button>`).join('')}
      ${t.tries?`<div class="ls-feedback ${t.solvedAt?'ls-correct':'ls-retry'}" role="status">
        ${resultMark(t.solvedAt)}<b>${t.solvedAt?'答对了':'再试一次'} · 第 ${t.tries} 次选 ${t.last}</b>
        <p>${text(q.explanation)}</p></div>`:''}
      ${t.solvedAt?'<button class="btn primary" type="button" data-smooth>抚平折角</button>':''}</div>`;
  }

  function questionHtml(page,i) {
    const q=page.material.questions[i], a=page.answers[i], t=page.reflections[i];
    const option=key=>`<button type="button" class="btn ghost ls-option" data-choice="${key}" aria-pressed="${a.last===key}">
        <b>${key}</b><span>${esc(key==='A'?q.a:q.b)}</span></button>`;
    const correct=a.tries && q.answer===a.last;
    return `<span class="ls-fold" aria-hidden="true"></span>
      <div class="edu-toolbar"><h3>${i?'换一个情境':'先试一题'}</h3>
      ${t.smoothedAt?'':`<button class="btn text" data-fold aria-pressed="${a.folded}" type="button">${a.folded?'已折角 · 取消':'折个角，想听讲解'}</button>`}</div>
      ${a.folded && !t.smoothedAt && page.reply?'<p class="ls-margin-note">老师已回应，见页边笔记</p>':''}
      <p>${text(q.prompt)}</p>${option('A')}${option('B')}
      ${a.tries?`<div class="ls-feedback ${correct?'ls-correct':'ls-retry'}" role="status">
        ${resultMark(correct)}<b>${correct?'答对了':'再试一次'}　·　首次选 ${a.first}，本次选 ${a.last}</b>
        <p>${text(q.explanation)}</p></div>`:''}
      ${a.folded||t.smoothedAt?revisitHtml(t,i):''}`;
  }

  function workHtml(page,due) {
    const doc=page.material, current=page.work[0];
    return `<h2>课后作业</h2><p>${text(doc.assignment)}</p>
      <p>评价标准　${text(doc.rubric)}</p>
      ${due?`<p class="muted">建议 ${esc(due)} 前完成，当天及之后仍可提交。</p>`:''}
      ${!current||current.decision==='RETURNED'?`<form class="ls-fields" id="lesson-submit">
        ${field('work',current?'修订作业':'我的作业',4000,page.assignmentDraft,5)}
        <small>暂存仅自己可见。提交后老师可看到姓名、学号和正文。</small>
        <div class="edu-toolbar">${btn('draft-work','暂存作业')}${btn('submit','提交作业',true)}</div></form>`:''}
      ${page.work.length>1?Revisions.controls():''}
      ${page.work.map(w=>`<div class="ls-block" data-turn="${w.turn}"><strong>第 ${w.turn} 稿 · ${stateName[w.decision]}</strong>
        <small>　${date(w.submittedAt)} 已收</small><p>${text(w.text)}</p>
        ${w.feedback?`<p class="ls-feedback">老师的反馈　${text(w.feedback)}</p>`:''}</div>`).join('')}`;
  }

  function studentView(index,row,page) {
    const doc=page.material;
    const seen=index.classes.slice(0,index.classes.indexOf(row)).reverse();
    const previous=seen.find(c=>c.leave || (c.folded && c.replied));
    const entry=index.entry==='SWITCHED'?'已换到这个教学班，以下是新班老师的要求。'
      :index.entry==='PROMOTED'?'候补成功，欢迎入班。':'';
    const late=index.priorClasses>0?`入班前已有 ${index.priorClasses} 次排课。`:'';
    const recovery=entry || late || row.leave || previous?.leave;
    const guide=doc.catchUp || (recovery?'老师还没说明是否需要补交，请向任课老师确认。':'');
    return `<div class="ls-columns ls-reader">
      <div class="ls-stack ls-questions" id="lesson-questions" tabindex="-1">
        ${[0,1].map(i=>`<section class="edu-card ls-fields" data-question="${i+1}">${questionHtml(page,i)}</section>`).join('')}
        <p class="muted">自测不计入成绩。折角可以取消，老师看到的是全班汇总。</p>
      </div>
      <aside class="ls-fields ls-notes" id="lesson-material" tabindex="-1"><h2>页边笔记</h2>
        ${entry||late?`<p>${entry}${late}</p>`:''}
        ${row.leave?'<p>这节课已批准请假，材料可以随时回看。</p>':''}
        ${doc.prerequisite?`<p><b>课前基础</b>　${text(doc.prerequisite)}</p>`:''}
        ${guide?`<p><b>补学说明</b>　${text(guide)}</p>`:''}
        ${previous?`<a href="${url(index.courseId,previous.sessionId)}">${previous.leave?'回看请假那一课':'看看老师对上次折角的回应'} · ${esc(previous.title)}</a>`:''}
        <div class="ls-block"><h3>课堂材料</h3><p>${text(doc.example)}</p></div>
        ${page.reply?`<div class="ls-feedback"><b>老师回应</b><p>${text(page.reply)}</p></div>`:''}
      </aside>
      ${doc.assignment?`<section class="edu-card ls-fields" id="lesson-work" tabindex="-1">${workHtml(page,row.due)}</section>`
        :`<aside class="edu-card ls-fields"><h2>学习记录</h2><div id="lesson-record">${record(page)}</div></aside>`}
    </div>`;
  }

  function record(page) {
    return page.answers.map((a,i)=>`<p>${i?'换情境练习':'自测题'}　${a.tries?'已尝试 '+a.tries+' 次':'还没尝试'}${a.folded?' · 已折角':''}</p>`).join('');
  }

  function teacherView(index,row,page) {
    const sources=index.classes.filter(s=>s.sessionId!==row.sessionId && (s.published || s.draft || s.title));
    return `<div class="ls-columns"><div class="ls-stack">
        ${sources.length?`<div class="edu-toolbar"><select id="lesson-source" class="input" aria-label="选择要复用的课次">${selection}
            ${sources.map(s=>`<option value="${esc(s.sessionId)}">${esc(when(s))} ${esc(s.title||'草稿')}</option>`).join('')}
          </select>${btn('reuse','复用内容')}</div>`:''}
        <div id="lesson-prep">${editor(page.draft||page.live||{},!!page.live)}</div>
      </div><div class="ls-stack"><div id="lesson-info">${overview(page)}</div>
        <section class="edu-card ls-fields" id="lesson-inbox" hidden></section>
      </div></div>`;
  }

  async function render(courseId,requested) {
    const teacher=Store.me.role==='TEACHER';
    const back=teacher?'#/teacher/courses/'+enc(courseId)+'?view=overview':'#/student/courses/'+enc(courseId);
    // A manual refresh goes through the router's unsaved-work prompt before reaching here.
    const sameLesson=app.querySelector('.shell')?.dataset.route===location.hash;
    const initialQuery=sameLesson ? app.querySelector('#lesson-query')?.value : undefined;
    const initialSource=sameLesson ? app.querySelector('#lesson-source')?.value : undefined;
    app.innerHTML=shell({activeKey:'courses',topTitle:'课次学习',
      body:`<div class="sr-only" id="lesson-announcer" role="status" aria-atomic="true"></div><div id="lessons" class="edu ls-stack">${skeletonRows(3)}</div>`});
    bindShell();
    const root=app.querySelector('#lessons'), view=Enterprise.scope(root);
    const find=selector=>root.querySelector(selector);
    const call=(method,path,body)=>Enterprise.request(view,method,'/api/lessons/'+path,body);
    const backLink=`<a class="back-link" href="${back}">${glyph('chevron-left')}${teacher?'返回课程总览':'课程成绩与反馈'}</a>`;
    let index,row,page,inbox,busy=false,inboxRequest=0;
    // Only keep unsent reviews inside this lesson. Submission order can change after each decision.
    const notes=new Map();
    const path=()=>enc(row.sessionId);

    let receiptBox, activeButton;
    function status(message,error=false,anchor) {
      const box=receiptBox;
      if (!box || !view.current()) return;
      const source=anchor || activeButton;
      if (message && source?.isConnected) {
        const controls=source.closest('.edu-toolbar,.ls-history') || source;
        controls.after(box);
      } else if (!box.isConnected || !message) find('#lesson-live').after(box);
      box.className=error?'notice warn':'';
      box.textContent=message;
      app.querySelector('#lesson-announcer').textContent=message;
      if (message) box.scrollIntoView({block:'nearest'});
    }

    function updateOptions(query='') {
      const list=index.classes.filter(s=>s===row || (when(s)+' '+s.title).toLowerCase().includes(query.trim().toLowerCase()));
      find('#lesson-select').innerHTML=selection+list.map(s=>{
        const label=teacher ? [s.published?'已发布':'未发布',s.draft?'有草稿':'']
          : [s.tried?`已尝试 ${s.tried}/2`:'',s.folded?'已折角':'',s.replied?'有回应':'',stateName[s.work]||'',s.due&&!s.work?'建议 '+s.due+' 提交':''];
        const topic=s.title ? `<span class="ls-option-goal"> · ${esc(s.title)}</span>` : '';
        const details=label.filter(Boolean).map(value=>' · '+esc(value)).join('');
        return `<option value="${esc(s.sessionId)}" ${s===row?'selected':''}>${esc(when(s))}${topic}${details}</option>`;
      }).join('');
    }

    function lessonHeading(position) {
      const goal=teacher ? page.live?.goal||page.draft?.goal : page.material.goal;
      const title=goal||index.name;
      // Keep the introductory phrase on its own line for short question titles.
      const split=title.indexOf('，')+1;
      const heading=split && split<=9 && title.length<=22 && title.length-split>=4
        ? esc(title.slice(0,split))+'<br>'+esc(title.slice(split)) : esc(title);
      return `<p>${goal?`<b>${esc(index.name)}</b>`:''}<span>第 ${String(position+1).padStart(2,'0')} 课</span></p>
        <h1 class="${title.length>28?'long':''}">${heading}</h1>`;
    }

    function shortcuts() {
      const targets=teacher ? [['prep','备课'],['info','全班回应'],...(page.live?.assignment?[['inbox',inbox?.waiting?'待批改 '+inbox.waiting:'作业批改']]:[])]
        : [['questions','自测'],['material','课堂材料'],...(page.material.assignment?[['work','课后作业']]:[])];
      return targets.map(([key,label])=>`<button class="ls-jump" type="button" data-panel="${key}">${label}</button>`).join('');
    }

    function mount(receipt='',automatic=false) {
      // Live updates rebuild the controls after focus leaves them. Keep selections by session ID.
      const query=find('#lesson-query')?.value ?? initialQuery ?? '';
      const previousSource=find('#lesson-source')?.value ?? initialSource;
      const position=index.classes.indexOf(row);
      const adjacent=(delta,label)=> {
        const to=index.classes[position+delta];
        if (!to) return `<span aria-disabled="true">${label}</span>`;
        return `<a href="${url(courseId,to.sessionId)}">${label}</a>`;
      };
      const versions=teacher?`<span id="lesson-visibility" class="chip">${page.published?'已发布':'未发布'}${page.draft?' · 有草稿':''}</span>`:'';
      root.innerHTML=`<div class="ls-links">${backLink}${teacher?versions:'<a href="#/student/growth">学期成长档案</a>'}<a href="#/campus/timetable?session=${path()}">查看课表</a></div>
        <header class="ls-panorama${teacher?' ls-compact':''}">
          <div class="ls-landscape" aria-hidden="true"></div>
          <div class="ls-title">${lessonHeading(position)}</div>
        </header>
        <div class="edu-toolbar ls-switcher">
          ${index.classes.length>1?`<nav aria-label="相邻课次">${adjacent(-1,'上一课')}${adjacent(1,'下一课')}</nav>`:''}
          ${index.classes.length>3?'<input type="search" class="input" aria-label="搜索课次" id="lesson-query" placeholder="按日期、教室或目标筛选">':''}
          <select id="lesson-select" aria-label="选择课次" class="input"></select>
          ${btn('refresh','刷新')}</div>
        <nav class="ls-jumps" aria-label="本课内容">${shortcuts()}</nav>
        <div id="lesson-live" role="status"></div>
        <div id="lesson-status">${esc(receipt)}</div>
        ${teacher?teacherView(index,row,page):studentView(index,row,page)}`;
      const search=find('#lesson-query'), source=find('#lesson-source');
      receiptBox=find('#lesson-status');
      if (search) {
        search.value=query;
        search.oninput=e=>updateOptions(e.target.value);
      }
      updateOptions(search?.value);
      if (source && previousSource!==undefined) {
        source.value=previousSource;
        if (!source.value) {
          const prompt=new Option('原课次已不可复用，请重新选择','',true,true);
          prompt.disabled=true;
          source.add(prompt,0);
        }
      }
      River.lesson(root,position,index.classes.length,delta=>{
        if (view.current() && !busy) go(url(index.courseId,index.classes[position+delta].sessionId));
      },!automatic);
      const select=find('#lesson-select');
      select.onchange=()=>{
        const next=select.value;
        select.value=row.sessionId;
        go(url(index.courseId,next));
      };
      root.onsubmit=e=>e.preventDefault();
      root.oninput=e=>{
        const form=e.target.form;
        if (!form) return;
        if (form.contains(receiptBox) && !receiptBox.classList.contains('warn')) {
          receiptBox.textContent='有改动，尚未保存';
        }
        const id=form.dataset.review;
        if (!id) {
          form.dataset.edited='true';
          return;
        }
        if (e.target.name!=='feedback') return;
        if (e.target.value) notes.set(id,e.target.value);
        else notes.delete(id);
        find('#lesson-inbox').toggleAttribute('data-edited',notes.size>0);
      };
      root.onclick=interact;
    }

    function drawInbox() {
      const host=find('#lesson-inbox');
      host.hidden=!page.live?.assignment;
      host.toggleAttribute('data-edited',notes.size>0);
      if (!host.hidden) {
        host.innerHTML=inboxHtml(inbox,page.published,notes);
        const jump=find('[data-panel="inbox"]');
        if (jump) jump.textContent=inbox.waiting?'待批改 '+inbox.waiting:'作业批改';
      }
    }

    async function loadInbox(n) {
      const ticket=++inboxRequest;
      try {
        const result=await call('GET',path()+'/work?page='+n);
        if (ticket!==inboxRequest) return;
        inbox=result;
        drawInbox();
      } catch (error) {
        if (ticket===inboxRequest) throw error;
      }
    }

    function syncRow() {
      if (teacher) {
        row.title=page.live?.goal||page.draft?.goal||'';
        row.published=page.published;
        row.draft=!!page.draft;
        find('.ls-title').innerHTML=lessonHeading(index.classes.indexOf(row));
        find('.ls-jumps').innerHTML=shortcuts();
        find('#lesson-visibility').textContent=(page.published?'已发布':'未发布')+(page.draft?' · 有草稿':'');
      } else {
        row.tried=page.answers.filter(a=>a.tries>0).length;
        row.folded=page.answers.some(a=>a.folded);
        row.work=page.work[0]?.decision;
      }
      updateOptions(find('#lesson-query')?.value);
    }

    let loaded=false, syncing=false, waiting=0, applied=0, timed=false, wake, retry, change=0;
    // A write repaints only the edited panel. A gap means other devices changed a different panel.
    function appliedWrite(stamp) {
      if (stamp===applied+1) applied=stamp;
      else if (stamp>applied) waiting=Math.max(waiting,stamp);
    }
    function waitUntilDue() {
      clearTimeout(wake);
      if (teacher || !page) return;
      const next=page.reflections.filter(t=>t.opensAt && !t.challenge)
        .map(t=>Date.parse(t.opensAt)-Date.parse(page.serverTime)).sort((a,b)=>a-b)[0];
      if (next!=null) wake=setTimeout(()=>{timed=true; sync();},Math.min(Math.max(500,next+200),2147483000));
    }
    function defer(reason) {
      const note=find('#lesson-live');
      if (note && reason) note.textContent=reason;
      clearTimeout(retry);
      retry=setTimeout(sync,reason?2500:500);
    }
    function editing() {
      return busy || dirty() || document.querySelector('dialog[open]') ||
        find('input:focus,textarea:focus,select:focus');
    }
    async function sync() {
      if (!view.current() || !loaded || syncing || (!timed && !waiting)) return;
      if (!timed && page && applied>=waiting) {
        waiting=0;
        const note=find('#lesson-live');
        if (note) note.textContent='';
        return;
      }
      if (editing()) return defer(dirty()?'有新的学习记录。当前输入已保留，保存或放弃编辑后再同步。':'');
      syncing=true;
      const observed=waiting, generation=change;
      try {
        if (!await start(true)) return defer('');
        if (observed===waiting && applied>=observed) waiting=0;
        if (generation===change) timed=false;
      } catch(error) {
        if (!view.current()) return;
        if ([403,404].includes(error.status) && !editing()) return go(location.hash);
        return defer('同步暂时中断，将自动重试。');
      } finally {
        syncing=false;
      }
      if (waiting || timed) defer('');
    }
    root.addEventListener('folio:lesson-update',e=>{
      waiting=Math.max(waiting,e.detail.stamp);
      if (e.detail.calendar) { timed=true; change++; }
      sync();
    });
    document.addEventListener('folio:route-start',()=>{clearTimeout(wake);clearTimeout(retry);},{once:true});

    async function start(automatic=false) {
      const before=page, generation=change;
      const get=path=>Enterprise.request({...view,background:automatic},'GET','/api/lessons/'+path);
      try {
        const latest=await get('course/'+enc(courseId));
        const classes=latest.classes;
        const chosen=requested ? classes.find(s=>s.sessionId===requested)
          : classes.find(s=>s.date>latest.today || (s.date===latest.today && s.end>latest.now)) || classes.at(-1);
        const next=chosen?await get(enc(chosen.sessionId)):null;
        // Background refreshes are atomic. A failed or superseded inbox must not blank a working page.
        const freshInbox=automatic && teacher && next?.live?.assignment
          ?await get(enc(chosen.sessionId)+'/work?page='+(inbox?.page||1)):null;
        if (automatic && (generation!==change || before!==page || editing())) return false;
        if (chosen && next.sessionVersion!==chosen.version) throw new Error('课次刚刚调整，请刷新核对。');
        // A classmate's activity can redraw the summary immediately after a local save.
        // Keep the receipt for this version without repeating the toast or carrying errors forward.
        const receipt=automatic && row?.sessionId===chosen?.sessionId &&
          before?.revision===next?.revision && before?.sessionVersion===next?.sessionVersion &&
          before?.progressVersion===next?.progressVersion ? find('#lesson-status:not(.warn)')?.textContent : '';
        index=latest;
        row=chosen;
        page=next;
        waitUntilDue();
        if (!row) {
          const message=teacher?'没有这次排课，请先在课表安排上课时间。':'本课次暂无已发布的学习内容。';
          root.innerHTML=`${backLink}<section class="edu-card ls-fields"><h1 class="lesson-empty-title">${esc(index.name)}</h1>
            <p>${message}</p><div class="edu-toolbar"><a href="#/campus/timetable">查看课表</a>
            ${classes.length?`<a href="${url(courseId)}">查看其他课次</a>`:''}${btn('refresh','刷新')}</div></section>`;
          root.onclick=interact;
          applied=latest.stamp;
          return true;
        }
        const scroll=window.scrollY;
        mount(receipt,automatic);
        if (automatic && !teacher && page.reply && page.reply!==before?.reply) {
          for (const note of root.querySelectorAll('.ls-margin-note')) {
            Ink.whenVisible(note,[{clipPath:'inset(0 100% 0 0)'},{clipPath:'inset(0 0% 0 0)'}],280,'annotation');
          }
        }
        if (freshInbox) { ++inboxRequest; inbox=freshInbox; drawInbox(); }
        else if (teacher && page.live?.assignment) await loadInbox(1);
        applied=latest.stamp;
        if (automatic && view.current()) window.scrollTo({top:scroll,behavior:'instant'});
        return true;
      } catch(error) {
        if (!view.current()) return;
        if (automatic) throw error;
        if (find('#lesson-status')) return status('读取作业失败。'+error.message,true);
        root.innerHTML=backLink+errorState(error,'retry-lessons');
        find('#retry-lessons').onclick=()=>render(courseId,requested);
      }
    }

    async function interact(event) {
      const button=event.target.closest('button');
      if (!button || button.closest('select') || busy || !view.current()) return;
      const action=button.dataset.do, form=button.closest('form');
      if (!action && !button.matches('[data-panel],[data-choice],[data-smooth],[data-revisit],[data-fold]')) return;
      if (button.dataset.panel) {
        const panel=find('#lesson-'+button.dataset.panel);
        if (!panel || panel.hidden) return;
        panel.tabIndex=-1;
        panel.focus({preventScroll:true});
        panel.scrollIntoView({block:'start'});
        return;
      }
      if (action==='refresh') return go(location.hash);
      busy=true;
      activeButton=button;
      change++;
      const focus=button;
      try {
        if (action==='reuse' && !find('#lesson-source').value) return status('请先选择要复用的课次。',true);
        if (['example','reuse','restore'].includes(action) && find('#lesson-editor').hasAttribute('data-edited')
            && !await confirmAction('替换尚未保存的备课内容？')) return;
        if (['publish','withdraw'].includes(action) && find('#lesson-reply[data-edited]')) {
          return status('请先发布正在编辑的回应。',true);
        }
        if (action==='withdraw') {
          const warning=notes.size?'未提交的作业反馈将被清除。':'';
          if (!await confirmAction(warning+'撤回后学生暂时不能访问本课，历史作答和作业会保留。确认撤回？')) return;
        }
        if (!view.current()) return;
        root.setAttribute('aria-busy','true');
        root.inert=true;
        status('');
        if (action==='compare') {
          if (!Revisions.close(button)) {
            const versions=teacher?await call('GET',path()+'/work/'+enc(form.dataset.review)):page.work;
            Revisions.show(button,versions);
          }
        } else if (teacher) await teach(action,form);
        else await learn(button,action);
      } catch(error) {
        if (!view.current()) return;
        status(error.message||'操作没有完成，请重新核对。',true);
      } finally {
        busy=false;
        activeButton=null;
        root.inert=false;
        root.removeAttribute('aria-busy');
        if (view.current()) {
          if (focus.isConnected) focus.focus({preventScroll:true});
          else if (receiptBox?.isConnected && receiptBox.textContent) {
            receiptBox.tabIndex=-1;
            receiptBox.focus({preventScroll:true});
          }
        }
        if (waiting || timed) sync();
      }
    }

    async function teach(action,form) {
      const stamp={revision:page.revision,sessionVersion:page.sessionVersion};
      if (['example','reuse','restore'].includes(action)) {
        let source=action==='restore'?page.live:example;
        if (action==='reuse') {
          const copy=await call('GET',enc(find('#lesson-source').value));
          source=copy.live||copy.draft;
          if (!source) throw new Error('来源课次已变化，请刷新后再试。');
        }
        find('#lesson-prep').innerHTML=editor(source,!!page.live);
        find('#lesson-editor').dataset.edited='true';
        return status(action==='restore'?'已载入上次发布版，核对后可重新发布。':'内容已填入，请核对补学要求后保存。',false,find('#lesson-editor h2'));
      }
      if (action==='prev'||action==='next') return loadInbox(inbox.page+(action==='next'?1:-1));
      if (action==='accept'||action==='return') {
        const feedback=form.elements.feedback.value.trim();
        if (!feedback) throw new Error('请填写给这位学生的反馈。');
        inbox=await call('PUT',path()+'/work/'+enc(form.dataset.review)+'?page='+inbox.page,
          {...stamp,feedback,decision:action==='accept'?'ACCEPTED':'RETURNED'});
        appliedWrite(inbox.stamp);
        notes.delete(form.dataset.review);
        drawInbox();
        const updated=[...root.querySelectorAll('[data-review]')].find(el=>el.dataset.review===form.dataset.review);
        status('批改已保存 · '+(action==='accept'?'已通过':'已退回修订'),false,
          updated?.querySelector('b') || find('#lesson-inbox h2'));
        Ink.seal(receiptBox);
        return;
      }
      const op={save:'DRAFT',publish:'PUBLISH',reply:'REPLY',withdraw:'WITHDRAW'}[action];
      if (!op) return;
      const payload={...stamp,action:op};
      if (action==='save'||action==='publish') {
        if (!form.checkValidity()) throw new Error('请检查建议提交天数，应为 0 至 365 的整数。');
        payload.material=readMaterial(form);
      }
      if (action==='reply') {
        payload.reply=form.elements.reply.value.trim();
        payload.followUps=readPlans(form);
        if (!payload.reply && payload.followUps.some(p=>p.challenge) && !page.reply) throw new Error('请先填写给全班的回应。');
      }
      page=await call('PUT',path(),payload);
      appliedWrite(page.stamp);
      if (form) delete form.dataset.edited;
      syncRow();
      if (action!=='save') find('#lesson-info').innerHTML=overview(page);
      if (['publish','withdraw'].includes(action)) {
        ++inboxRequest;
        if (action==='publish') find('#lesson-prep').innerHTML=editor(page.live,true);
        if (action==='withdraw') notes.clear();
        const host=find('#lesson-inbox');
        host.hidden=true;
        host.toggleAttribute('data-edited',notes.size>0);
        if (page.live?.assignment) {
          try { await loadInbox(1); }
          catch(error) {
            return status('本课状态已更新，作业列表读取失败。请刷新核对。',true);
          }
        }
      }
      const anchor=find('[data-do="'+action+'"]') || find('#lesson-summary h2');
      status({save:'草稿已保存',publish:'本课已发布',reply:page.reply?'回应已发布':'已撤回回应',withdraw:'已撤回，记录保留'}[action],false,anchor);
      if (action==='save' && page.draft) Ink.seal(receiptBox);
    }

    async function learn(button,action) {
      const box=button.closest('[data-question]');
      const payload={revision:page.revision,sessionVersion:page.sessionVersion,
        rosterVersion:page.rosterVersion,progressVersion:page.progressVersion};
      if (box) {
        payload.question=Number(box.dataset.question);
        if (button.hasAttribute('data-smooth') || button.hasAttribute('data-revisit')) {
          payload.action=button.hasAttribute('data-smooth')?'SMOOTH':'REVISIT';
          payload.choice=button.dataset.revisit;
          payload.followVersion=page.reflections[payload.question-1].version;
        } else if (button.hasAttribute('data-fold')) {
          payload.action='FOLD';
          payload.folded=!page.answers[payload.question-1].folded;
        } else {
          payload.action='ANSWER';
          payload.choice=button.dataset.choice;
        }
      } else {
        if (!['draft-work','submit'].includes(action)) return;
        payload.action=action==='submit'?'SUBMIT':'SAVE_WORK';
        payload.text=find('[name=work]').value;
      }
      page=await call('PUT',path()+'/study',payload);
      appliedWrite(page.stamp);
      waitUntilDue();
      syncRow();
      if (box) {
        box.innerHTML=questionHtml(page,payload.question-1);
        River.responded(root,box,payload.action,page.answers[payload.question-1].folded);
        if (find('#lesson-record')) find('#lesson-record').innerHTML=record(page);
        const target=payload.action==='REVISIT'?'[data-smooth],[data-revisit="'+payload.choice+'"]'
          :payload.action==='SMOOTH'?'.ls-smooth':payload.choice?'[data-choice="'+payload.choice+'"]':'[data-fold]';
        const next=box.querySelector(target);
        root.inert=false;
        if (payload.action==='SMOOTH' && next) {
          next.tabIndex=-1;
          if (document.documentElement.dataset.motion==='auto' && !matchMedia('(prefers-reduced-motion: reduce)').matches) next.classList.add('ls-unfold');
        }
        next?.focus({preventScroll:true});
        if (payload.action==='FOLD') status(payload.folded?'已折角，老师可查看汇总':'已取消折角',false,next);
        else (payload.action==='REVISIT'?box.querySelector('.ls-revisit .ls-feedback'):box.querySelector('.ls-feedback'))
          ?.scrollIntoView({block:'nearest'});
      } else {
        if (action==='submit') {
          find('#lesson-work').innerHTML=workHtml(page,row.due);
          status('作业已提交，已生成回执',false,find('#lesson-work [data-turn] strong'));
        } else {
          delete button.form.dataset.edited;
          status('作业已暂存，仅自己可见',false,button);
        }
      }
    }

    await start();
    loaded=true;
    sync();
  }

  return {url,render,dirty};
})();
