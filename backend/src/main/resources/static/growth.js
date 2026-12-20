/* A personal record built only from active enrollment, published lessons and submitted work. */
const Growth = (() => {
  const when=t=>t?t.slice(5,16).replace('T',' '):'此前';
  const copy=s=>`<span class="ls-copy">${esc(s)}</span>`;
  const actionLabel={WAITING:'待批改',RETURNED:'请修订',ACCEPTED:'已通过'};

  function events(entry,now) {
    const rows=[];
    const push=(time,title,body='')=>rows.push({time,title,body});
    for (const q of entry.questions) {
      const name='第 '+q.number+' 题';
      if (q.tries) {
        push(q.firstAt,`${name} · 首次选 ${q.first}，${q.initiallyCorrect?'答对了':'答错了'}`,q.prompt);
        if (q.tries>1) push(q.lastAt,`${name} · 第 ${q.tries} 次选 ${q.last}，${q.correct?'答对了':'可以再试一次'}`);
      }
      if (q.folded || q.foldedAt) push(q.foldedAt,`${name} · 折角，想听讲解`,q.tries?'':q.prompt);
      if (q.solvedAt) push(q.solvedAt,`${name} · 第 ${q.revisits} 次答对回访题`);
      if (q.smoothedAt) push(q.smoothedAt,`${name} · 抚平折角`);
      else if (q.opensAt && q.folded && !q.solvedAt) {
        const waiting=Date.parse(q.opensAt)>now;
        push(q.opensAt,`${name} · ${waiting?'回访将开放':q.revisits?'回访还可以再试':'可以回访了'}`);
      }
    }
    if (entry.reply) push(entry.questions.find(q=>q.repliedAt)?.repliedAt,'老师回应',entry.reply);
    for (const w of entry.work) {
      push(w.submittedAt,`提交第 ${w.turn} 稿`+(w.decision==='WAITING'?' · 待批改':''));
      if (w.reviewedAt) push(w.reviewedAt,`第 ${w.turn} 稿 · ${actionLabel[w.decision]}`,w.feedback);
    }
    rows.sort((a,b)=>(Date.parse(a.time)||0)-(Date.parse(b.time)||0));
    return rows.map(r=>`<li><time>${when(r.time)}</time><div><b>${esc(r.title)}</b>
      ${r.body?`<p>${copy(r.body)}</p>`:''}</div></li>`).join('');
  }

  function story(e,now) {
    return `<article class="edu-card"><div class="edu-toolbar"><small>${esc(e.course)} · ${esc(e.date)}</small>
      <a href="${Lessons.url(e.courseId,e.sessionId)}">回看这节课</a></div>
      <h2>${esc(e.title)}</h2><ol>${events(e,now)}</ol></article>`;
  }

  async function render(term,background=false) {
    app.innerHTML=shell({activeKey:'grades',topTitle:'学期成长档案',
      body:`<section class="edu" id="growth">${skeletonRows(3)}</section>`});
    bindShell();
    const root=app.querySelector('#growth'), view=Enterprise.scope(root);
    const back=`<a class="back-link" href="${esc(Daybook.state().gradesRoute || '#/student/grades')}">${glyph('chevron-left')}返回我的成绩</a>`;
    try {
      const query=term==null?'':'?term='+encodeURIComponent(term);
      const data=await Enterprise.request({...view,background},'GET','/api/lessons/growth/archive'+query);
      const entries=data.entries, now=Date.parse(data.serverTime);
      const options=data.terms.map(t=>`<option value="${esc(t.id)}" ${t.id===data.term?'selected':''}>${esc(t.title)}</option>`);
      if (options.length && !data.terms.some(t=>t.id===data.term)) {
        options.unshift('<option disabled selected>所选学期已无记录</option>');
      }
      const questions=entries.flatMap(e=>e.questions);
      const due=entries.filter(e=>e.questions.some(q=>q.folded && q.opensAt && !q.smoothedAt && Date.parse(q.opensAt)<=now));
      const next=questions.map(q=>Date.parse(q.opensAt)).filter(t=>t>now).sort((a,b)=>a-b)[0];
      root.innerHTML=`${back}<header class="growth-title">
        <div class="ls-landscape" aria-hidden="true"></div>
        <div class="edu-toolbar"><h1>学期成长档案</h1>
        ${options.length?`<select class="input" aria-label="选择学期">${options.join('')}</select>`:''}</div></header>
        <p class="muted">只记录你在当前教学班已发布课次中的学习过程，不计入成绩。</p>
        ${entries.length?`<div class="edu-toolbar"><b>学过 ${entries.length} 课 · 抚平 ${questions.filter(q=>q.smoothedAt).length} 个折角 · 修订 ${entries.reduce((n,e)=>n+Math.max(0,e.work.length-1),0)} 稿</b>
          ${due.length?`<a href="${Lessons.url(due[0].courseId,due[0].sessionId)}">去回访 · ${due.length} 节课</a>`:''}</div>
          ${entries.map(e=>story(e,now)).join('')}`:
          `<div class="edu-card"><h2>还没有学习记录</h2><p>做一次自测、折个角，或提交一份作业，都可以从这里回看。</p>
            <a href="#/campus/timetable">去课表找一节课</a></div>`}`;
      River.mount(root.querySelector('.ls-landscape'), 2, !background);
      const select=root.querySelector('select');
      if (select) select.onchange=()=>go('#/student/growth?term='+encodeURIComponent(select.value));
      if (next) {
        const timer=setTimeout(()=>{if(view.current()) render(term,true);},Math.min(next-now+300,2147483000));
        document.addEventListener('folio:route-start',()=>clearTimeout(timer),{once:true});
      }
    } catch (error) {
      if (!view.current()) return;
      root.innerHTML=back+errorState(error,'retry-growth');
      root.querySelector('#retry-growth').onclick=()=>render(term);
    }
  }
  return {render};
})();
