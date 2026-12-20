/* Compare submitted text only. Keep unchanged characters aligned even across CJK and emoji. */
const Revisions = (() => {
  const segmenter=typeof Intl.Segmenter==='function'?new Intl.Segmenter('zh',{granularity:'grapheme'}):null;
  const split=s=>segmenter?Array.from(segmenter.segment(s),x=>x.segment):Array.from(s);

  function difference(before,after) {
    const a=split(before), b=split(after);
    let start=0, end=0;
    while (start<a.length && start<b.length && a[start]===b[start]) start++;
    while (end<a.length-start && end<b.length-start && a.at(-1-end)===b.at(-1-end)) end++;
    const rows=a.length-start-end, columns=b.length-start-end;
    // One byte per decision and a single row of lengths. Each submission is capped at 4000 characters.
    const path=new Uint8Array(rows*columns), lengths=new Uint16Array(columns+1);
    for (let i=0;i<rows;i++) {
      let diagonal=0;
      for (let j=0;j<columns;j++) {
        const top=lengths[j+1];
        if (a[start+i]===b[start+j]) lengths[j+1]=diagonal+1;
        else if (top>=lengths[j]) path[i*columns+j]=1;
        else { lengths[j+1]=lengths[j]; path[i*columns+j]=2; }
        diagonal=top;
      }
    }
    const removed=new Set(), inserted=new Set();
    let i=rows, j=columns;
    while (i || j) {
      const step=!i?2:!j?1:path[(i-1)*columns+j-1];
      if (step===1) removed.add(start+--i);
      else if (step===2) inserted.add(start+--j);
      else { i--; j--; }
    }
    function paint(chars,changed,tag) {
      let html='', marked=false;
      chars.forEach((ch,index)=>{
        if (changed.has(index)!==marked) {
          html+=marked?`</${tag}>`:`<${tag}>`;
          marked=!marked;
        }
        html+=esc(ch);
      });
      return marked?html+`</${tag}>`:html;
    }
    return {before:paint(a,removed,'del'),after:paint(b,inserted,'ins'),removed:removed.size,inserted:inserted.size};
  }

  function controls() {
    return `<div class="ls-history"><button type="button" class="btn ghost" data-do="compare" aria-expanded="false">对比修订</button>
      <div class="ls-compare" hidden></div></div>`;
  }

  function show(button,history) {
    if (history.length<2) throw new Error('缺少可对比的已提交稿件，请刷新核对。');
    const box=button.nextElementSibling;
    button.textContent='收起对比';
    button.setAttribute('aria-expanded','true');
    box.hidden=false;
    const options=history.map((w,i)=>`<option value="${i}">第 ${w.turn} 稿</option>`);
    box.innerHTML=`<div class="edu-toolbar">
      <label>原稿<select class="input" data-before>${options.slice(1).join('')}</select></label>
      <label>修订稿<select class="input" data-after>${options.slice(0,-1).join('')}</select></label></div>
      <div class="ls-changes" aria-live="polite"></div>`;
    const before=box.querySelector('[data-before]'), after=box.querySelector('[data-after]');
    const output=box.querySelector('.ls-changes');
    function draw() {
      const older=history[Number(before.value)], newer=history[Number(after.value)];
      for (const opt of before.options) opt.disabled=Number(opt.value)<=Number(after.value);
      for (const opt of after.options) opt.disabled=Number(opt.value)>=Number(before.value);
      const diff=difference(older.text,newer.text);
      const side=(w,body)=>`<div><b>第 ${w.turn} 稿</b><p class="ls-copy">${body}</p>
        ${w.feedback?`<p class="ls-feedback">教师批注　<span class="ls-copy">${esc(w.feedback)}</span></p>`:''}</div>`;
      const count=diff.removed+diff.inserted?`删去 ${diff.removed} 字，新增 ${diff.inserted} 字`:'两稿正文相同';
      output.innerHTML=`<p class="muted">${count}</p><div class="ls-drafts">${side(older,diff.before)}${side(newer,diff.after)}</div>`;
    }
    before.onchange=after.onchange=draw;
    draw();
  }

  function close(button) {
    if (button.getAttribute('aria-expanded')!=='true') return false;
    button.nextElementSibling.replaceChildren();
    button.nextElementSibling.hidden=true;
    button.textContent='对比修订';
    button.setAttribute('aria-expanded','false');
    return true;
  }

  return {controls,show,close};
})();
