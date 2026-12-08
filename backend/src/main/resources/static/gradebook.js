/* 期末成绩册：看板与报告使用真实会话数据，不依赖 CDN。 */
const Gradebook = (() => {
  const bands = [['below60', '低于 60'], ['from60', '60 至 69.9'], ['from70', '70 至 84.9'], ['from85', '85 至 100']];
  const groupLink = r => '#/teacher/courses/' + encodeURIComponent(r.courseId) + (r.groupId ? '?group=' + encodeURIComponent(r.groupId) : '');
  const total = (rows, key) => rows.reduce((n, row) => n + Number(row[key]), 0);
  const ratio = (n, d) => d ? Math.round(n * 100 / d) + '%' : '—';
  const uniqueCourses = rows => [...new Map(rows.map(r => [r.courseId, r.courseName]))];
  const sectionTitle = (index, title) => `<div class="folio-title"><span class="folio-index" aria-hidden="true">${index}</span><h2>${title}</h2></div>`;
  const stat = (label, value, detail, id = '') => `<div><dt>${label}</dt><dd${id ? ` id="${id}"` : ''}>${value}</dd><small>${detail}</small></div>`;
  const fmt = n => Number(n).toFixed(1);

  async function board() {
    const me = Store.me, token = Store.token, hash = location.hash;
    const nav = me.navigation || [];
    app.innerHTML = shell({ activeKey: 'dashboard', sideTitle: '教学工作区',
      sideHtml: `<div class="side-row active">教学概览</div><h2>教务管理</h2>${nav.map(n => `<button class="side-row" data-nav="#${esc(n.to)}"><span class="grow">${esc(n.label)}</span></button>`).join('')}`,
      topTitle: '我的看板', topMeta: me.department, topIcon: ICON.dashboard,
      body: `<div id="grade-board" class="folio"><header class="folio-mast"><div><span class="folio-kicker">教学工作区</span><h1>教学概览</h1><p>欢迎回来，${esc(me.name)}</p></div><span class="folio-stamp">教师工作台</span></header><div id="board-data" aria-live="polite" aria-busy="true">${skeletonRows(3)}</div></div>` });
    bindShell();
    const root = document.getElementById('board-data');
    const current = () => root.isConnected && location.hash === hash && Store.token === token;
    let rows;
    try { rows = (await api('GET', '/api/teacher/gradebook')).groups; }
    catch (err) { if (current()) { root.removeAttribute('aria-busy'); root.innerHTML = errorState(err, 'retry-board'); root.querySelector('button').onclick = board; } return; }
    if (!current()) return;
    root.removeAttribute('aria-busy');
    if (!rows.length) {
      root.innerHTML = emptyState({title:'还没有任教课程',desc:'创建第一门课程后，这里会出现录入进度和分组成绩。',action:'进入我的课程',actionId:'board-start'});
      root.querySelector('button').onclick = () => go('#/teacher/courses'); return;
    }
    const courses = uniqueCourses(rows);
    root.innerHTML = `<div class="folio-tools"><label for="board-course">课程范围</label><select class="input" id="board-course"><option value="">全部课程（${courses.length}）</option>${courses.map(([id,name]) => `<option value="${esc(id)}">${esc(name)}</option>`).join('')}</select></div>
      <dl id="board-stats" class="folio-stats"></dl><div class="folio-columns"><section>${sectionTitle('01','成绩分布')}<div class="mode-switch" role="group" aria-label="成绩统计口径"><button aria-pressed="true" data-mode="all">含草稿</button><button aria-pressed="false" data-mode="published">仅已公布</button></div><div id="distribution"></div></section>
      <section>${sectionTitle('02','班级进度')}<div id="queue"></div></section></div>`;
    let mode = 'all';
    function paint() {
      const id = root.querySelector('#board-course').value;
      const selected = rows.filter(r => !id || r.courseId === id);
      const groups = selected.filter(r => r.groupId);
      const count = total(selected,'members'), recorded = total(selected,'recorded');
      const published = groups.filter(r => r.status === 'CONFIRMED');
      root.querySelector('#board-stats').innerHTML = stat('任教课程', uniqueCourses(selected).length, `${groups.length} 个班级分组`) + stat('已录 / 选课人次', `${recorded} / ${count}`, `尚缺 ${count-recorded} 项`, 'metric-recorded') + stat('已公布成绩单', `${published.length} / ${groups.length}`, '按班级最终确认');
      const sample = mode === 'published' ? published : groups;
      const denom = total(sample,'recorded');
      root.querySelector('#distribution').innerHTML = denom ? `<p class="chart-caption">${denom} 项有效分数 · 均分 <b>${fmt(total(sample,'points') / denom)}</b> · 及格率 <b>${ratio(denom-total(sample,'below60'),denom)}</b></p><table class="band-table"><caption class="sr-only">各分数段的人次和占比</caption><thead><tr><th>分数段</th><th>占比</th><th class="num">人次</th></tr></thead><tbody>${bands.map(([key,label],i) => {
        const n = total(sample,key); return `<tr><th scope="row">${label}</th><td><div class="bar-value"><i class="bar-track" aria-hidden="true"><i class="bar-fill band-${i}" style="width:${ratio(n,denom)}"></i></i><span>${ratio(n,denom)}</span></div></td><td class="num" id="band-${key}">${n}</td></tr>`;
      }).join('')}</tbody></table>` : `<p class="folio-blank">${mode === 'published' ? '暂无已公布分数' : '暂无已录入分数'}</p>`;
      const ordered = [...selected].sort((a,b) => rank(a)-rank(b) || (b.members-b.recorded)-(a.members-a.recorded) || a.courseId.localeCompare(b.courseId));
      root.querySelector('#queue').innerHTML = `<ul class="folio-queue">${ordered.map(r => {
        const labels = ['待补录','待确认','已公布','待建分组']; const k = rank(r);
        const detail = !r.groupId ? '尚无成员' : `${r.className} · ${r.recorded}/${r.members} 已录`;
        return `<li><a href="${esc(groupLink(r))}"><span><strong>${esc(r.courseName)}</strong><small>${esc(detail)}</small></span><span class="state-tag state-${k}">${labels[k]}</span><span aria-hidden="true">›</span></a></li>`;
      }).join('')}</ul>`;
      root.querySelectorAll('[data-mode]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.mode === mode)));
    }
    function rank(r) { return !r.groupId ? 3 : r.status === 'CONFIRMED' ? 2 : r.recorded < r.members ? 0 : 1; }
    root.querySelector('#board-course').onchange = paint;
    root.querySelectorAll('[data-mode]').forEach(b => b.onclick = () => { mode = b.dataset.mode; paint(); });
    paint();
  }

  function studentStrip(items) {
    const pub = items.filter(c => c.publishStatus === 'PUBLISHED' && c.score != null);
    return `<section class="folio student-strip"><div><span class="folio-kicker">学生工作区</span><h1>学业概览</h1></div><dl class="folio-stats">${stat('在读课程',items.length,'已加入的课程')}${stat('已公布',pub.length,`待公布 ${items.length-pub.length} 门`)}${stat('已公布均分',pub.length ? fmt(total(pub,'score')/pub.length) : '—','按课程等权计算')}</dl></section>`;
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
  return {board,studentStrip,transcript,exportSheet,noteEditor};
})();
