/* Charts use only the current role's existing response and never persist records. */
const Insights = (() => {
  const percentage = (part, whole) => whole ? Math.min(100, 100 * part / whole) : 0;

  // A small gap separates the sectors. Keep the numeric legend keyboard accessible.
  function breakdown(host, rows, bands, link) {
    const entries = bands.map(([key,label]) => ({
      key, label, count:rows.reduce((sum, row) => sum + row[key], 0)
    }));
    // Absences and deferrals count towards completion but have no numeric band.
    const total = entries.reduce((sum, entry) => sum + entry.count, 0);
    if (!total) return;
    let offset = 0;
    const arcs = entries.map(({count}, i) => {
      const share = percentage(count,total);
      const length = share === 100 ? share : Math.max(.05,share - Math.min(1.4,share/4));
      const arc = count ? `<circle class="arc band-${i}" data-sector="${i}" cx="62" cy="62" r="51" pathLength="100"
        stroke-dasharray="${length} 100" stroke-dashoffset="-${offset}"/>` : '';
      offset += share;
      return arc;
    });
    const table = host.querySelector('.band-table');
    const graph = document.createElement('div');
    graph.className = 'band-visual';
    graph.innerHTML = `<div class="plot-ring" aria-hidden="true">
        <svg viewBox="0 0 124 124"><circle cx="62" cy="62" r="51" class="track"/>${arcs.join('')}</svg>
        <div><b>${total}</b><span>有效分数</span></div>
      </div>`;
    table.before(graph);
    graph.append(table);
    const list = document.createElement('div');
    list.className = 'band-inspect';
    list.hidden = true;
    host.append(list);
    let chosen = -1;
    const buttons = entries.map(({label,count},i) => {
      const cell = table.tBodies[0].rows[i].cells[0];
      cell.innerHTML = `<button class="band-choice band-${i}" type="button" aria-pressed="false"
        aria-label="${label} 分，${count} 人次，查看涉及班级">${label}</button>`;
      return cell.firstElementChild;
    });
    function highlight(i) {
      graph.querySelector('.plot-ring b').textContent = i < 0 ? total : entries[i].count;
      graph.querySelector('.plot-ring span').textContent = i < 0 ? '有效分数' : entries[i].label + ' 分';
      graph.querySelectorAll('[data-sector]').forEach(arc => {
        arc.classList.toggle('muted-sector', i >= 0 && Number(arc.dataset.sector) !== i);
      });
    }
    function toggle(i) {
      chosen = chosen === i ? -1 : i;
      highlight(chosen);
      buttons.forEach((b,index) => b.setAttribute('aria-pressed',String(index === chosen)));
      list.hidden = chosen < 0;
      if (list.hidden) { list.replaceChildren(); return; }
      const {key,label} = entries[i];
      const groups = rows.filter(row => row[key] > 0).sort((a,b) => b[key]-a[key]);
      list.innerHTML = `<div><strong>${label} 分</strong><span>${groups.length} 个班级</span></div>` +
        groups.map(row => `<a href="${esc(link(row))}"><span>${esc(row.courseName)}<small>${esc(row.className)}</small></span>
          <strong>${row[key]} 人次</strong></a>`).join('');
      list.scrollIntoView({block:'nearest'});
    }
    buttons.forEach((button,i) => {
      const row = button.closest('tr');
      const arc = graph.querySelector(`[data-sector="${i}"]`);
      // Scrolling the class list into view can move a different row under the pointer.
      // Keep the chart and class breakdown on the same band until it is deselected.
      button.onfocus = () => { if (chosen < 0) highlight(i); };
      button.onblur = () => highlight(chosen);
      for (const node of [row,arc].filter(Boolean)) {
        node.onclick = () => toggle(i);
        node.onpointerenter = e => { if (chosen < 0 && e.pointerType==='mouse') highlight(i); };
        node.onpointerleave = () => highlight(chosen);
      }
    });
    host.querySelector('.chart-total').insertAdjacentHTML('beforeend', '<span>点选分数段查看班级</span>');
  }

  function student(courses) {
    const graded=courses.filter(c=>c.publishStatus==='PUBLISHED' && !c.examState && Number.isFinite(c.score));
    if (!graded.length) return '';
    const passed=graded.filter(c=>c.score>=60).length;
    function strip(c) {
      const context=c.code+' · '+(c.termTitle || '未归入学期');
      const mark=c.score.toFixed(1);
      const outcome=c.score<60 ? '未通过' : '已通过';
      return `<a href="#/student/courses/${encodeURIComponent(c.courseId)}"
        aria-label="${esc(c.name)}，${esc(context)}，${mark} 分，${outcome}，查看成绩">
        <span class="compare-name">${esc(c.name)}</span><small>${esc(context)}</small>
        <strong>${mark}</strong>
        <i class="strip ${c.score<60?'below':''}" aria-hidden="true">
          <i style="width:${percentage(c.score,100)}%"></i>
        </i>
      </a>`;
    }
    return `<details class="course-compare">
      <summary>${glyph('chart-no-axes-column-increasing')}单科对比<span>通过 ${passed} / ${graded.length} 门</span></summary>
      <div class="score-strips">${graded.map(strip).join('')}</div>
      <small>虚线为 60 分及格线 · 仅含已公布的有效成绩</small></details>`;
  }

  function capacity(host, courses) {
    if (!courses.length) return;
    const panel = document.createElement('section');
    panel.className = 'edu-card allocation';
    panel.innerHTML = `<header><h2>课程容量</h2><div role="group" aria-label="课程比较方式">
      <button type="button" aria-pressed="true">占用率</button><button type="button" aria-pressed="false">选课人数</button></div></header>
      <div class="capacity-rows"></div>`;
    (host.querySelector(':scope > .office-filters') || host.querySelector('.shan-overview')).after(panel);
    const options = panel.querySelectorAll('button');
    const peak = courses.reduce((max,c)=>Math.max(max,c.members),1);
    const ratio = c=>c.capacity > 0 ? c.members/c.capacity : -1;
    const display = bySize => {
      options.forEach((b,i)=>b.setAttribute('aria-pressed', String(i===Number(bySize))));
      const value = bySize ? c=>c.members : ratio;
      panel.querySelector('.capacity-rows').innerHTML = [...courses].sort((a,b)=>value(b)-value(a)).map(c=>{
        const fill = bySize ? percentage(c.members,peak) : percentage(c.members,c.capacity);
        const rate = ratio(c);
        const desc = bySize ? c.members + ' 人' : rate<0 ? '未设置' : (rate*100).toFixed(1)+'%';
        return `<details><summary><span>${esc(c.name)}<small>${esc(c.term_title || '未归档')} · ${esc(c.teacher_name || '未指派')}${c.section_code ? ' · 班号 '+esc(c.section_code) : ''}</small></span>
          <i class="strip ${rate>=1?'below':''}"><i style="width:${fill}%"></i></i>
          <strong>${desc}</strong></summary>
          <p>${esc(c.subject_code||c.code)} · 已选 ${esc(c.members)} 人 · ${rate<0?'未设置容量':`容量 ${esc(c.capacity)} 人 · ${c.members>c.capacity?'超出 '+(c.members-c.capacity):'剩余 '+(c.capacity-c.members)} 人`}</p></details>`;
      }).join('');
    };
    options.forEach((button,i)=>button.onclick=()=>display(Boolean(i)));
    display(false);
  }
  return {breakdown,student,capacity};
})();
