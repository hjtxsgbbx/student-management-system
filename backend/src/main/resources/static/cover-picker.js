/* One picker for new courses, term offerings and existing teacher-owned courses.
   Unsaved previews are local. A saved choice always travels with the course. */
const CoverPicker = (() => {
  'use strict';
  let labels;
  const courseLabels = () => labels ??= new Map(CourseArt.choices.map(({id,label})=>[id,label]));
  const basic = ['atlas','brocade','lattice','cosmos'];
  const titleOf = key => key.split('.').slice(1).map(id=>courseLabels().get(id)).join(' · ');
  const allowed = id => courseLabels().has(id) && !CourseArt.neutral(id);
  const primary = key => key.split('.')[1];

  function paint(host, course, motion=true) {
    const art=CourseArt.jacketArt(course);
    host.style.setProperty('--cloth',art.color);
    host.innerHTML=art.print;
    host.appendChild(document.createElement('small')).textContent=course.code || '山河学卷';
    host.appendChild(document.createElement('strong')).textContent=course.name || '课程封面预览';
    if (course.name && motion && host.animate && !document.hidden &&
        document.documentElement.dataset.motion==='auto' && !matchMedia('(prefers-reduced-motion: reduce)').matches) {
      CourseArt.animate(host.querySelector('.etch'), (el,frames,start,end,easing)=>
        el.animate(frames,{duration:(end-start)*620,delay:start*620,easing,fill:'backwards'}));
    }
  }

  // A high score is still only a suggestion. Low-confidence names keep the
  // title-seeded pattern. Never supersede a keyword hit or an explicit choice.
  async function suggest(view,name) {
    const keys=CourseArt.matches(name);
    const local=CourseArt.automatic(name);
    const result={key:local,related:keys,source:keys.length?'课名匹配':'专属纹样'};
    if (keys.length || !name || Array.from(name.trim()).length>100) return result;
    try {
      const data=await Enterprise.request(view,'POST','/api/course-covers/suggest',{name},false,3000);
      if (!data?.available || !Array.isArray(data.matches)) return result;
      const hits=data.matches.filter(m=>allowed(m?.motif) && Number.isFinite(m.score) && m.score>=-1 && m.score<=1);
      result.related=hits.filter(m=>m.score>=.46).map(m=>m.motif);
      if (hits.length>=2 && hits[0].score>=.60 && hits[0].score-hits[1].score>=.08) {
        result.key='v1.'+hits[0].motif;
        result.source='语义推荐';
      }
    } catch (error) {
      if (view.current()) result.source='本地纹样';
    }
    return result;
  }

  function open(course, onChoose, editing=false) {
    const mask=document.createElement('dialog');
    mask.className='modal-mask cover-dialog';
    mask.innerHTML=`<div class="modal">
      <div class="cover-heading"><h3>选择课程封面</h3><button type="button" class="btn text" data-auto>按课名推荐</button></div>
      <div class="course-preview" aria-hidden="true"></div>
      <div class="cover-tools"><span role="status"></span>
        <button type="button" class="btn ghost" data-combine aria-pressed="false">叠加图案</button>
        <button type="button" class="btn text" data-replay>重播</button></div>
      <div class="cover-options" role="group" aria-label="可选图案"></div>
      <p role="alert" class="err"></p>
      <div class="actions"><button type="button" class="btn ghost" id="cover-cancel">取消</button>
        <button type="button" class="btn primary" data-save>${editing?'保存封面':'使用封面'}</button></div></div>`;
    mountModal(mask);
    const view=Enterprise.scope(mask);
    const get=selector=>mask.querySelector(selector);
    const preview=get('.course-preview'), panel=get('.cover-options'), combine=get('[data-combine]');
    const save=get('[data-save]'), cancel=get('#cover-cancel'), alert=get('[role=alert]');
    let key=course.coverKey || 'v1.'+CourseArt.describe(course).motif;
    let recommendation=CourseArt.automatic(course.name), related=CourseArt.matches(course.name);
    let overlay=false, useAutomatic=false, busy=false, conflict=false;
    const buttons=new Map();
    for(const {id,label} of CourseArt.choices){
      const btn=document.createElement('button');
      const art=CourseArt.jacketArt({...course,coverKey:'v1.'+id});
      btn.type='button';
      btn.dataset.design=id;
      btn.style.setProperty('--cloth',art.color);
      btn.innerHTML=art.print;
      btn.appendChild(document.createElement('span')).textContent=label;
      buttons.set(id,btn);
      panel.append(btn);
    }
    function orderChoices() {
      const order=new Set([primary(key),...key.split('.').slice(2),...related,...basic,...buttons.keys()]);
      for(const id of order) panel.append(buttons.get(id));
    }
    function refresh() {
      paint(preview,{...course,coverKey:key});
      const main=primary(key), secondary=key.split('.')[2];
      get('[role=status]').textContent=(overlay?'选择副图 · ':'')+titleOf(key);
      combine.disabled=CourseArt.neutral(main);
      combine.textContent=overlay?'取消叠加':secondary?'移除副图':'叠加图案';
      combine.setAttribute('aria-pressed',String(overlay||!!secondary));
      for(const [id,btn] of buttons){
        btn.disabled=overlay && (id===main || CourseArt.neutral(id));
        btn.setAttribute('aria-pressed',String(id===main || id===secondary));
      }
    }
    orderChoices();
    refresh();
    suggest(view,course.name).then(info=>{
      if(!view.current() || busy) return;
      recommendation=info.key;
      related=info.related;
      if(useAutomatic){ key=recommendation; refresh(); }
      if(!panel.contains(document.activeElement) && !panel.scrollTop && !overlay) orderChoices();
    });
    get('[data-auto]').onclick=()=>{
      useAutomatic=true; overlay=false; key=recommendation; orderChoices(); panel.scrollTop=0; refresh();
    };
    combine.onclick=()=>{
      useAutomatic=false;
      if(key.split('.').length===3) key='v1.'+primary(key);
      else overlay=!overlay;
      refresh();
    };
    panel.onclick=e=>{
      const btn=e.target.closest('[data-design]');
      if(!btn || btn.disabled) return;
      useAutomatic=false;
      key=(overlay?key+'.':'v1.')+btn.dataset.design;
      overlay=false;
      refresh();
    };
    get('[data-replay]').onclick=refresh;
    cancel.onclick=()=>{ if(!busy) mask.close(); };
    save.onclick=async()=>{
      if(busy || !view.current())return;
      if(conflict){mask.close();renderCourses();return;}
      busy=true; alert.textContent='';
      mask.querySelector('.modal').inert=true;
      try {
        if(editing){
          const saved=await Enterprise.request(view,'PUT','/api/teacher/courses/'+encodeURIComponent(course.courseId)+'/cover',
            {coverKey:key,coverRevision:course.coverRevision});
          if(!view.current())return;
          if(saved?.coverKey!==key || saved.coverRevision!==course.coverRevision+1)throw new Error('未能确认封面，请重新加载课程');
          course.coverKey=saved.coverKey;course.coverRevision=saved.coverRevision;
        }
        mask.close();
        onChoose(key);
      } catch(error) {
        if(!view.current())return;
        conflict=error.status===409;
        alert.textContent=error.message||'保存失败，请重试';
        if(conflict)save.textContent='重新加载课程';
      } finally {
        busy=false;
        mask.querySelector('.modal').inert=false;
      }
    };
  }

  function attach(host,nameField,codeField) {
    const view=Enterprise.scope(host);
    const tools=document.createElement('div');
    tools.className='cover-tools';
    tools.innerHTML=`<span role="status"></span><button type="button" class="btn text" data-choose>${glyph('layers')}换封面</button>`;
    host.after(tools);
    const choose=tools.querySelector('button');
    let timer,version=0,drawnName,key;
    function show(name,selected,source) {
      drawnName=name;
      key=selected;
      tools.querySelector('span').textContent=name?source+' · '+titleOf(key):'输入课名自动配图';
      choose.disabled=!name;
      paint(host,{name,code:codeField.value.trim(),coverKey:key});
    }
    function reset(savedKey) {
      clearTimeout(timer);
      const revision=++version, name=nameField.value.trim();
      tools.hidden=host.hidden=nameField.disabled;
      if(host.hidden || !view.current()) return;
      if(savedKey){show(name,savedKey,'沿用上期');return;}
      const local=CourseArt.automatic(name);
      show(name,local,CourseArt.neutral(primary(local))?'专属纹样':'课名匹配');
      if(name && CourseArt.neutral(primary(local))) {
        timer=setTimeout(async()=>{
          if(!view.current() || version!==revision)return;
          const info=await suggest(view,name);
          if(view.current() && revision===version && name===nameField.value.trim() && info.key!==key) {
            show(name,info.key,info.source);
          }
        },210);
      }
    }
    choose.onclick=()=>{
      clearTimeout(timer);version++;
      const name=nameField.value.trim();
      if(!name)return;
      open({name,code:codeField.value.trim(),coverKey:drawnName===name?key:CourseArt.automatic(name)},
        selected=>{if(view.current() && name===nameField.value.trim())show(name,selected,'已选择');});
    };
    nameField.addEventListener('input',event=>{
      clearTimeout(timer);version++;
      if(!event.isComposing)timer=setTimeout(()=>reset(),130);
    });
    nameField.addEventListener('compositionend',()=>reset());
    codeField.addEventListener('input',()=>{host.querySelector('small').textContent=codeField.value.trim()||'山河学卷';});
    reset();
    return {reset,key(){
      clearTimeout(timer); version++;
      const name=nameField.value.trim();
      if(name!==drawnName)show(name,CourseArt.automatic(name),'课名配图');
      return key;
    }};
  }
  return {attach,edit:(course,done)=>open(course,done,true)};
})();
