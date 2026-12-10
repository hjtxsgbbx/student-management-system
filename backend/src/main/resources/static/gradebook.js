/* 期末成绩册：看板与报告使用真实会话数据，不依赖 CDN。 */
const Gradebook = (() => {
  const bands = [['below60', '低于 60'], ['from60', '60 至 69.9'], ['from70', '70 至 84.9'], ['from85', '85 至 100']];
  const groupLink = r => '#/teacher/courses/' + encodeURIComponent(r.courseId) + (r.groupId ? '?group=' + encodeURIComponent(r.groupId) : '');
  const total = (rows, key) => rows.reduce((n, row) => n + Number(row[key]), 0);
  const ratio = (n, d) => d ? Math.round(n * 100 / d) + '%' : '—';
  const uniqueCourses = rows => [...new Map(rows.map(r => [r.courseId, r.courseName]))];
  const fmt = n => Number(n).toFixed(1);
  const sectionTitle = (index,title) => `<div class="section-title"><span class="section-index" aria-hidden="true">${index}</span><h2>${title}</h2></div>`;
  const stat = (icon,label,value,detail) => `<div class="metric"><dt>${glyph(icon)}${label}</dt><dd>${value}</dd><small>${detail}</small></div>`;
  const completion = (label, value, detail, amount, size, id = '') => {
    const percent = size ? Math.round(amount*100/size) : 0;
    return `<div class="metric featured"><div><dt>${glyph('list-checks')}${label}</dt><dd${id ? ` id="${id}"` : ''}>${value}</dd><small>${detail}</small></div><div class="meter" style="--progress:${percent}%" aria-label="${size ? percent+'%' : '暂无数据'}"><span aria-hidden="true">${size ? percent+'%' : '—'}</span></div></div>`;
  };
  const rank = r => !r.groupId ? 3 : r.status === 'CONFIRMED' ? 2 : r.recorded < r.members ? 0 : 1;

  function distribution(sample, mode) {
    const denom = total(sample,'recorded');
    if (!denom) return `<div class="folio-blank">${glyph('chart-no-axes-column-increasing')}<p>${mode === 'published' ? '暂无已公布分数' : '暂无已录入分数'}</p></div>`;
    return `<div class="chart-numbers"><div><span>平均分</span><strong>${fmt(total(sample,'points') / denom)}</strong></div><div><span>及格率</span><strong>${ratio(denom-total(sample,'below60'),denom)}</strong></div></div>
      <table class="band-table"><caption class="sr-only">${denom} 项有效分数，各分数段的人次和占比</caption><thead><tr><th scope="col">分数段</th><th scope="col">占比</th><th scope="col" class="num">人次</th></tr></thead><tbody>${bands.map(([key,label],i) => {
      const n = total(sample,key), share = ratio(n,denom);
      return `<tr><th scope="row">${label}</th><td><div class="bar-value"><span class="bar-track" aria-hidden="true"><i class="bar-fill band-${i}" style="width:${share}"></i></span><span>${share}</span></div></td><td class="num" id="band-${key}">${n}</td></tr>`;
    }).join('')}</tbody></table><p class="chart-total">${glyph('rows-3')}有效分数 <b>${denom}</b> 项</p>`;
  }

  async function board() {
    const me = Store.me, token = Store.token, hash = location.hash;
    app.innerHTML = shell({activeKey:'dashboard', sideTitle:'本页目录', sideHtml:`<button class="side-row" data-jump="board-stats">${glyph('layout-dashboard')}数据概览</button><button class="side-row" data-jump="queue-section">${glyph('clipboard-list')}班级进度</button><button class="side-row" data-jump="chart-section">${glyph('chart-no-axes-column-increasing')}成绩分布</button>`, topTitle:'我的看板', topMeta:me.department,
      body:`<div id="grade-board" class="folio"><div class="intro-line">${pageIntro('教学概览','欢迎回来，'+me.name)}<div id="board-scope"></div></div><div id="board-data" aria-busy="true">${skeletonRows(3)}</div></div>`});
    bindShell();
    const root = document.getElementById('board-data');
    const current = () => root.isConnected && location.hash === hash && Store.token === token;
    const jumpers = app.querySelectorAll('[data-jump]');
    jumpers.forEach(b => { b.disabled=true; });
    let rows;
    try { rows = (await api('GET','/api/teacher/gradebook')).groups; }
    catch (err) { if (current()) {root.removeAttribute('aria-busy'); root.innerHTML=errorState(err,'retry-board'); root.querySelector('button').onclick=board;} return; }
    if (!current()) return;
    root.removeAttribute('aria-busy');
    if (!rows.length) {
      root.innerHTML=emptyState({title:'还没有任教课程',desc:'创建第一门课程后，这里会出现班级录入进度。',action:'进入我的课程',actionId:'board-start'});
      root.querySelector('button').onclick=() => go('#/teacher/courses'); return;
    }
    const courses=uniqueCourses(rows), scope=document.getElementById('board-scope');
    scope.innerHTML=`<label class="scope-label" for="board-course">课程范围</label><select class="input" id="board-course"><option value="">全部课程（${courses.length}）</option>${courses.map(([id,name])=>`<option value="${esc(id)}">${esc(name)}</option>`).join('')}</select>`;
    root.innerHTML=`<dl class="folio-stats" id="board-stats" tabindex="-1"></dl><div class="folio-columns">
      <section id="queue-section" tabindex="-1"><div class="section-head">${sectionTitle('01','班级进度')}<div id="board-resume"></div></div><div id="queue"></div></section>
      <section id="chart-section" tabindex="-1"><div class="section-head">${sectionTitle('02','成绩分布')}</div><div class="mode-switch" role="group" aria-label="成绩统计口径"><button aria-pressed="true" data-mode="all">含草稿</button><button aria-pressed="false" data-mode="published">仅已公布</button></div><div id="distribution"></div></section></div><span id="board-result" class="sr-only" role="status"></span>`;
    let mode='all';
    function paint() {
      const id=scope.querySelector('select').value, selected=rows.filter(r=>!id || r.courseId===id), groups=selected.filter(r=>r.groupId);
      const count=total(selected,'members'), recorded=total(selected,'recorded'), published=groups.filter(r=>r.status==='CONFIRMED');
      root.querySelector('#board-stats').innerHTML=completion('成绩录入进度',`${recorded} / ${count}`,`已录入 / 选课人次`,recorded,count,'metric-recorded')+stat('book-open','任教课程',uniqueCourses(selected).length,`${groups.length} 个班级分组`)+stat('file-check-2','已公布成绩单',`${published.length} / ${groups.length}`,`另有 ${groups.length-published.length} 份草稿`);
      const ordered=[...selected].sort((a,b)=>rank(a)-rank(b) || (b.members-b.recorded)-(a.members-a.recorded) || a.courseId.localeCompare(b.courseId));
      const next=ordered.find(r=>rank(r)<2);
      root.querySelector('#board-resume').innerHTML=next ? `<a class="action-link" id="resume-sheet" href="${esc(groupLink(next))}">${rank(next)===0?'继续录分':'去确认'}${glyph('arrow-right')}</a>` : '';
      root.querySelector('#queue').innerHTML=`<ul class="folio-queue">${ordered.map(r=>{
        const k=rank(r), labels=['待补录','待确认','已公布','待建分组'];
        return `<li><a href="${esc(groupLink(r))}"><span class="course-tile ${badgeClass(r.courseId)}">${glyph('book-open')}</span><span class="queue-name"><strong>${esc(r.courseName)}</strong><small>${esc(r.groupId ? r.className : '尚无成员')}</small></span>${r.groupId ? `<span class="queue-count">${r.recorded}/${r.members}<i style="--progress:${r.members ? r.recorded/r.members*100 : 0}%"></i></span>` : ''}<span class="state-tag state-${k}">${labels[k]}</span>${glyph('chevron-right')}</a></li>`;
      }).join('')}</ul>`;
      paintChart(mode==='published'?published:groups);
      root.querySelector('#board-result').textContent=`${uniqueCourses(selected).length} 门课程，已录 ${recorded} 项，${groups.length} 个分组。`;
    }
    function paintChart(sample) {
      root.querySelector('#distribution').innerHTML=distribution(sample,mode);
      root.querySelectorAll('[data-mode]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.mode===mode)));
    }
    scope.querySelector('select').onchange=paint;
    root.querySelectorAll('[data-mode]').forEach(b=>b.onclick=()=>{mode=b.dataset.mode; const id=scope.querySelector('select').value; paintChart(rows.filter(r=>r.groupId && (!id||r.courseId===id) && (mode==='all'||r.status==='CONFIRMED')));});
    jumpers.forEach(b=>{b.disabled=false;b.onclick=()=>{if(app.querySelector('.side-open')) app.querySelector('.close-side').click();const target=document.getElementById(b.dataset.jump); target.focus({preventScroll:true});target.scrollIntoView({block:'nearest'});};});
    paint();
  }

  function studentStrip(items) {
    const pub=items.filter(c=>c.publishStatus==='PUBLISHED' && c.score!=null);
    return `<section class="student-strip">${pageIntro('学业概览','我的课程与成绩')}<dl class="folio-stats">${completion('已公布课程',`${pub.length} / ${items.length}`,`待公布 ${items.length-pub.length} 门`,pub.length,items.length)}${stat('book-open','在读课程',items.length,'已加入的课程')}${stat('chart-no-axes-column-increasing','已公布均分',pub.length?fmt(total(pub,'score')/pub.length):'—','按课程等权计算')}</dl></section>`;
  }

  async function transcript() {
    const token = Store.token, hash = location.hash;
    app.innerHTML = shell({activeKey:'grades',sideTitle:'学生工作区',sideHtml:'<button class="side-row" data-nav="#/student/grades">我的课程与成绩</button><div class="side-row active">个人成绩单</div>',topTitle:'个人成绩单',topIcon:ICON.grades,
      body:`<div id="report-host" aria-busy="true">${skeletonRows(3)}</div>`});
    bindShell();
    const host = document.getElementById('report-host');
    const current = () => host.isConnected && location.hash === hash && token === Store.token;
    try {
      const [me, data] = await Promise.all([api('GET','/api/student/me'), api('GET','/api/student/courses')]);
      if (!current()) return;
      const pub = data.items.filter(c => c.publishStatus === 'PUBLISHED' && c.score != null);
      host.removeAttribute('aria-busy');
      host.innerHTML = `<div class="report-actions"><a href="#/student/grades">‹ 返回我的课程</a>${pub.length ? '<button class="btn" id="print-report">打印成绩单</button>' : ''}</div><article id="transcript" class="transcript"><header><span class="folio-kicker">学生学业记录</span><h1>个人成绩单</h1><p>${esc(me.name)} <span>／</span> ${esc(me.sno)} <span>／</span> ${esc(me.className || '未分班')}</p></header>${pub.length ? `<table><caption>已公布课程 · ${pub.length} 门</caption><thead><tr><th scope="col">课程 / 代码</th><th scope="col">分数</th><th scope="col">结果</th><th scope="col">教师评语</th></tr></thead><tbody>${pub.map(c => `<tr><th scope="row">${esc(c.name)}<small>${esc(c.code)}</small></th><td class="score-num">${fmt(c.score)}</td><td>${esc(c.statusLabel)}</td><td>${esc(c.feedback || '暂无评语')}</td></tr>`).join('')}</tbody></table>` : '<p class="folio-blank">尚无已公布成绩</p>'}<footer><span>仅列入本人已公布成绩</span><span>生成于 ${esc(nowText())}</span></footer></article>`;
      const print = host.querySelector('#print-report'); if (print) print.onclick = () => window.print();
    } catch (e) { if (current()) { host.removeAttribute('aria-busy'); host.innerHTML = errorState(e,'retry-report'); host.querySelector('button').onclick = transcript; } }
  }

  async function exportSheet(btn, course, group) {
    btn.disabled = true;
    try {
      const blob = await api('GET', `/api/teacher/courses/${encodeURIComponent(course)}/scoresheets/${encodeURIComponent(group)}/export`, undefined, true);
      if (!btn.isConnected) return;
      const url = URL.createObjectURL(blob), a = document.createElement('a');
      a.href=url; a.download=`成绩-${course}-${group}.csv`; document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 10000);
    } catch (e) { if (btn.isConnected) toast('未能导出：' + e.message,true); }
    finally { btn.disabled=false; }
  }

  function noteEditor(row, course, group, refresh) {
    const d = document.createElement('dialog'); d.className='note-dialog'; d.setAttribute('aria-labelledby','note-title');
    d.innerHTML=`<form><span class="folio-kicker">已公布成绩 · ${esc(row.sno)}</span><h2 id="note-title">${esc(row.name)}的评语</h2><label for="note-text">给学生的评语</label><textarea id="note-text" required maxlength="240" rows="5">${esc(row.feedback || '')}</textarea><p class="note-hint">仅该学生可见；修改评语不改变分数。</p><p id="note-error" role="alert"></p><div class="actions"><button type="button" class="btn ghost" data-close>取消</button><button class="btn" type="submit">保存评语</button></div></form>`;
    app.append(d); d.addEventListener('close', () => d.remove(), {once:true}); d.querySelector('[data-close]').onclick=() => d.close();
    const form=d.querySelector('form'), save=form.querySelector('[type=submit]'), text=form.querySelector('textarea');
    const error = d.querySelector('#note-error'), sheetUrl = `/api/teacher/courses/${encodeURIComponent(course)}/scoresheets/${encodeURIComponent(group)}`;
    const reload = document.createElement('button');
    reload.type = 'button'; reload.className = 'btn ghost'; reload.textContent = '查看最新评语'; reload.hidden = true;
    error.after(reload);
    let version = row.feedbackVersion;
    reload.onclick = async () => {
      reload.disabled = true;
      try {
        const sheet = await api('GET', sheetUrl + '?q=' + encodeURIComponent(row.sno));
        const latest = sheet.scores.find(s => s.studentId === row.studentId);
        if (!latest) throw new Error('找不到这名学生的成绩，请重新打开成绩单。');
        version = latest.feedbackVersion;
        error.textContent = `最新评语：${latest.feedback || '暂无评语'}。你的输入仍在上方，请核对后保存。`;
        reload.hidden = true; save.disabled = false; text.focus();
      } catch (e) { error.textContent = e.message; }
      finally { reload.disabled = false; }
    };
    form.onsubmit=async ev => { ev.preventDefault(); if(save.disabled) return; save.disabled=true;
      try { await api('PUT',sheetUrl + '/feedback/' + encodeURIComponent(row.studentId),{note:text.value, version});
        if(d.isConnected){ d.close(); toast('评语已保存'); await refresh(); }
      } catch(e) { if (d.isConnected) { error.textContent=e.message; save.disabled = e.error === 'STALE_FEEDBACK'; reload.hidden = !save.disabled; } }
    }; d.showModal(); text.focus();
  }
  return {board,studentStrip,transcript,exportSheet,noteEditor,distribution};
})();
