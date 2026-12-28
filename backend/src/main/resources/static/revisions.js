/* Compare submitted text only. Keep unchanged characters aligned even across CJK and emoji. */
const Revisions = (() => {
  const segmenter=typeof Intl.Segmenter==='function'?new Intl.Segmenter('zh',{granularity:'grapheme'}):null;
  const split=s=>segmenter?Array.from(segmenter.segment(s),x=>x.segment):Array.from(s);

  async function difference(before,after,valid) {
    const a=split(before), b=split(after);
    let start=0, end=0;
    while (start<a.length && start<b.length && a[start]===b[start]) start++;
    while (end<a.length-start && end<b.length-start && a.at(-1-end)===b.at(-1-end)) end++;
    const rows=a.length-start-end, columns=b.length-start-end;
    // One byte per decision and a single row of lengths. Each submission is capped at 4000 characters.
    const path=new Uint8Array(rows*columns), lengths=new Uint16Array(columns+1);
    let sliceStart=performance.now();
    for (let i=0;i<rows;i++) {
      if (valid && i%32===0 && performance.now()-sliceStart>6) {
        // A normal task lets input, timers and paints run even if the browser
        // prioritizes scheduler continuations over the rest of the page.
        await new Promise(resolve=>setTimeout(resolve,0));
        if (!valid()) return null;
        sliceStart=performance.now();
      }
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
    // Pair deletions and insertions between adjacent unchanged graphemes.
    const edits=[];
    for (let x=0,y=0; x<a.length || y<b.length;) {
      const left=x, right=y;
      while (removed.has(x)) x++;
      while (inserted.has(y)) y++;
      if (left!==x || right!==y) edits.push({del:[left,x],ins:[right,y]});
      x++; y++;
    }
    return {a,b,edits,removed:removed.size,inserted:inserted.size};
  }

  // The same static asset can compute a long comparison without access to the DOM.
  if (typeof document==='undefined') {
    self.onmessage=async ({data})=>self.postMessage(await difference(data.before,data.after));
    return;
  }
  const script=document.currentScript?.src;
  const pending=new WeakMap();
  async function compare(box,before,after,valid) {
    if (script && window.Worker && before.length*after.length>500000) {
      const result=await new Promise(resolve=>{
        let worker;
        try { worker=new Worker(script); }
        catch { resolve(null); return; }
        const done=value=>{
          worker.terminate();
          pending.delete(box);
          resolve(value);
        };
        pending.set(box,()=>done(null));
        worker.onmessage=e=>done(e.data);
        worker.onerror=()=>done(null);
        worker.postMessage({before,after});
      });
      if (result || !valid()) return result;
    }
    return difference(before,after,valid);
  }

  function paint(chars,change,tag,excerpt) {
    if (!change) return esc(chars.join(''));
    const [left,right]=change[tag];
    const start=excerpt?Math.max(0,left-32):0;
    const end=excerpt?Math.min(chars.length,right+32):chars.length;
    const copy=(from,to)=>esc(chars.slice(from,to).join(''));
    return (start?'…':'')+copy(start,left)+`<${tag} data-current-change>`+
      (copy(left,right)||'<span aria-label="此处无文字">∅</span>')+
      `</${tag}>`+copy(right,end)+(end<chars.length?'…':'');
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
      <div class="ls-diff-controls">
        <label><input type="checkbox" data-excerpt>只看修改处</label>
        <button type="button" class="btn ghost" data-delta="-1">上一处</button>
        <button type="button" class="btn ghost" data-delta="1">下一处</button>
      </div>
      <p class="muted" role="status"></p><div class="ls-changes"></div>`;
    const before=box.querySelector('[data-before]'), after=box.querySelector('[data-after]');
    const output=box.querySelector('.ls-changes');
    const controls=box.querySelector('.ls-diff-controls'), excerpt=controls.querySelector('input');
    let current=0, anchor, generation=0;
    async function draw() {
      const ticket=++generation;
      const valid=()=>ticket===generation && output.isConnected;
      pending.get(box)?.();
      const older=history[Number(before.value)], newer=history[Number(after.value)];
      for (const opt of before.options) opt.disabled=Number(opt.value)<=Number(after.value);
      for (const opt of after.options) opt.disabled=Number(opt.value)>=Number(before.value);
      const status=box.querySelector('[role=status]');
      status.textContent='正在核对两稿…';
      controls.inert=true;
      output.setAttribute('aria-busy','true');
      output.replaceChildren();
      const diff=await compare(box,older.text,newer.text,valid);
      if (!valid() || !diff) return;
      controls.inert=false;
      output.removeAttribute('aria-busy');
      const side=(w,body)=>`<div><b>第 ${w.turn} 稿</b><p class="ls-copy">${body}</p>
        ${w.feedback?`<p class="ls-feedback">教师批注　<span class="ls-copy">${esc(w.feedback)}</span></p>`:''}</div>`;
      const count=diff.removed+diff.inserted?`删去 ${diff.removed} 字，新增 ${diff.inserted} 字`:'两稿正文相同';
      const total=diff.edits.length;
      controls.hidden=!total;
      // Keep the passage on the unchanged side, even if earlier edits shifted the count.
      current=0;
      const shared=anchor?.older===older?'del':anchor?.newer===newer?'ins':null;
      if (shared && total) {
        const distance=edit=>Math.abs(edit[shared][0]-anchor[shared]);
        for (let i=1;i<total;i++) {
          if (distance(diff.edits[i])<distance(diff.edits[current])) current=i;
        }
      }
      function select(index,scroll=false) {
        current=index;
        const edit=diff.edits[current];
        if (edit) anchor={older,newer,del:edit.del[0],ins:edit.ins[0]};
        const kind=!edit?'':edit.del[0]===edit.del[1]?'新增':edit.ins[0]===edit.ins[1]?'删去':'替换';
        status.textContent=count+(edit?` · 第 ${current+1}/${total} 处（${kind}）`:'');
        const show=tag=>paint(tag==='del'?diff.a:diff.b,edit,tag,excerpt.checked);
        output.innerHTML=`<div class="ls-drafts">${side(older,show('del'))}${side(newer,show('ins'))}</div>`;
        if (scroll) for (const mark of output.querySelectorAll('[data-current-change]')) {
          const pane=mark.parentElement;
          const rect=mark.getBoundingClientRect();
          pane.scrollTop=rect.top-pane.getBoundingClientRect().top-pane.clientHeight/3;
          // A whole-draft replacement can be many screens taller than its pane.
          const anchor=rect.height>pane.clientHeight ? pane : mark;
          const style=getComputedStyle(mark);
          Ink.whenVisible(mark,[{backgroundColor:'transparent',borderColor:'transparent'},
            {backgroundColor:style.backgroundColor,borderColor:style.borderInlineStartColor}],260,'revision',anchor);
        }
      }
      for (const step of controls.querySelectorAll('button')) {
        step.disabled=total<2;
        step.onclick=()=>select((current+Number(step.dataset.delta)+total)%total,true);
      }
      excerpt.onchange=()=>select(current,true);
      select(current,true);
    }
    before.onchange=after.onchange=draw;
    draw();
  }

  function close(button) {
    if (button.getAttribute('aria-expanded')!=='true') return false;
    pending.get(button.nextElementSibling)?.();
    button.nextElementSibling.replaceChildren();
    button.nextElementSibling.hidden=true;
    button.textContent='对比修订';
    button.setAttribute('aria-expanded','false');
    return true;
  }

  return {controls,show,close};
})();
