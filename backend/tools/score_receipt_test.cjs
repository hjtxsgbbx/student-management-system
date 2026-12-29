// Run with node --test tools/score_receipt_test.cjs. All reads use in-memory fixtures.
const {readFileSync} = require('node:fs');
const {join} = require('node:path');
const {test} = require('node:test');
const assert = require('node:assert/strict');
const {runInNewContext} = require('node:vm');

const source = readFileSync(join(__dirname,'../src/main/resources/static/score-editor.js'),'utf8');
function row(n,score) {
  return {studentId:'s'+n,name:'姓名'+n,sno:'000'+n,score};
}
function snapshot(scores,version,fields={}) {
  const count=scores.filter(r=>r.score!=null).length;
  const classTotal=fields.classTotal??3;
  return {recorded:count,classRecorded:count+classTotal-scores.length,
    ...(count<scores.length?{firstMissingPage:1}:{}),scoresheetId:'sheet',courseId:'course',groupId:'group',total:scores.length,classTotal:3,
    scores,version,page:1,pageSize:50,locked:false,componentMode:false,...fields};
}
const original=[row(1,null),row(2,81),row(3,0)];
const changed=[row(1,82),row(2,81),row(3,0)];
const view={current:()=>true};
const edits=[{studentId:'s1',score:82}];
for (const coreTeaching of [false,true]) {
  const mode=coreTeaching?'classroom':'extended';
  const ws={};
  const search={query:'000',matchedOf:3};
  const context={Store:{me:{coreTeaching}},ws,matchMedia:()=>({addEventListener(){}})};
  const editor=runInNewContext(source+'\nScoreEditor',context);
  context.Enterprise={request:async (v,method)=>{
    assert.equal(method,'GET');
    return snapshot(changed,7,{pageSize:100});
  }};
  for (const filtered of [false,true]) {
    test(mode+' '+(filtered?'search':'all')+' rejects a newer version even if every row matches',async()=>{
      ws.classFilter=filtered ? {q:'000',filter:'all'} : null;
      const before=snapshot(original,6);
      const meta=filtered?search:{};
      await editor.verifySave(view,before,snapshot(changed,7,meta),7,edits);
      await assert.rejects(editor.verifySave(view,before,snapshot(changed,8,meta),7,edits),/成绩单或分页信息不一致/);
    });
  }
  for (const [name,delta] of [
    ['wrong query with identical matches',{query:'00'}],
    ['query missing',{query:null}],
    ['different denominator',{matchedOf:4}],
    ['denominator missing',{matchedOf:undefined}],
    ['wrong recorded count',{recorded:2}],
    ['wrong class count',{classRecorded:2}],
    ['wrong class and search counts',{recorded:2,classRecorded:2}],
    ['missing class count',{classRecorded:undefined}],
    ['invented gap',{firstMissingPage:1}]
  ]) test(mode+' metadata: '+name,async()=>{
    ws.classFilter={q:'000',filter:'all'};
    const before=snapshot(original,6,search);
    await editor.verifySave(view,before,snapshot(changed,7,search),7,edits);
    await assert.rejects(editor.verifySave(view,before,snapshot(changed,7,{...search,...delta}),7,edits));
  });
  test(mode+' an unfiltered sheet cannot carry a query',async()=>{
    ws.classFilter=null;
    await assert.rejects(editor.verifySave(view,snapshot(original,6),snapshot(changed,7,search),7,edits));
  });
  test(mode+' a missing mark cannot be recorded across pages',async()=>{
    ws.classFilter=null;
    const meta={pageSize:2,total:3,classRecorded:2,recorded:2,firstMissingPage:2};
    const before=snapshot([row(1,90),row(2,81)],6,meta);
    const page=snapshot(changed.slice(0,2),7,meta);
    await editor.verifySave(view,before,page,7,edits);
    await assert.rejects(editor.verifySave(view,before,{...page,recorded:3,classRecorded:3,firstMissingPage:undefined},7,edits));
  });
  for (const full of [true,false]) {
    test(mode+' first missing page contradicts current rows, complete='+full,async()=>{
      ws.classFilter=null;
      // With two records on page one either page is in the numerical range.
      // Only one is possible once we know which two students are visible.
      const meta={pageSize:2,total:3,recorded:2,classRecorded:2,firstMissingPage:full?2:1};
      const second=row(2,full?0:null);
      const before=snapshot([row(1,91),second],6,meta);
      const page=snapshot([row(1,82),second],7,meta);
      await editor.verifySave(view,before,page,7,edits);
      await assert.rejects(editor.verifySave(view,before,{...page,firstMissingPage:full?1:2},7,edits));
    });
  }
  test(mode+' page two cannot claim an earlier gap when the only gap is visible',async()=>{
    ws.classFilter=null;
    const meta={pageSize:2,total:4,classTotal:4,page:2,recorded:3,classRecorded:3,firstMissingPage:2};
    const before=snapshot([row(3,91),row(4,null)],6,meta);
    const page=snapshot([row(3,0),row(4,null)],7,meta);
    const zero=[{studentId:'s3',score:0}];
    await editor.verifySave(view,before,page,7,zero);
    await assert.rejects(editor.verifySave(view,before,{...page,firstMissingPage:1},7,zero));
  });
  async function checkWindow(meta,visible,gaps,mismatches) {
    const scores=visible.map((mark,i)=>row((meta.page-1)*meta.pageSize+i+1,mark?0:null));
    const before=snapshot(scores,6,{...meta,firstMissingPage:[...gaps][0]});
    const edits=[{studentId:scores[0].studentId,score:scores[0].score}];
    const pages=Math.ceil(meta.classTotal/meta.pageSize);
    for (let gap=0;gap<=pages;gap++) {
      const firstMissingPage=gap||null;
      const data=snapshot(scores,7,{...meta,firstMissingPage});
      let accepted=true;
      try {await editor.verifySave(view,before,data,7,edits);}
      catch(error) {
        if(!/漏分页码|全班进度/.test(error.message)) throw error;
        accepted=false;
      }
      if (accepted!==gaps.has(firstMissingPage)) {
        mismatches.push({meta,visible,firstMissingPage,accepted});
      }
    }
    return pages+1;
  }
  for (const filtered of [false,true]) test(mode+' possible first gaps, search='+filtered,async()=>{
    ws.classFilter=filtered?{q:'姓名',filter:'all'}:null;
    // Exhaust all ways to fill the unseen rows. The expected answer is independent
    // of the page-count inequality used by the reader.
    let checked=0;
    const mismatches=[];
    for (let total=2;total<=7;total++) for (let pageSize=1;pageSize<=3;pageSize++) {
      const pages=Math.ceil(total/pageSize);
      for (let page=1;page<=pages;page++) {
        const start=(page-1)*pageSize;
        const end=Math.min(start+pageSize,total);
        const windows=new Map();
        for (let mask=0;mask<2**total;mask++) {
          const marks=Array.from({length:total},(_,i)=>(mask>>i)&1);
          const recorded=marks.reduce((a,b)=>a+b,0);
          const visible=marks.slice(start,end);
          const key=visible.join('')+':'+recorded;
          if (!windows.has(key)) windows.set(key,{visible,recorded,gaps:new Set()});
          const gap=marks.indexOf(0);
          windows.get(key).gaps.add(gap<0?null:Math.floor(gap/pageSize)+1);
        }
        for (const {visible,recorded,gaps} of windows.values()) {
          const meta={total,classTotal:total,pageSize,page,recorded,classRecorded:recorded,
            ...(filtered?{query:'姓名',matchedOf:total}:{})};
          checked+=await checkWindow(meta,visible,gaps,mismatches);
        }
      }
    }
    assert.ok(checked>1000);
    console.log(mode,{filtered,checked,mismatches:mismatches.length});
    assert.deepEqual(mismatches.slice(0,3),[]);
  });
  test(mode+' partially matching pages allow exactly the feasible class gaps',async()=>{
    ws.classFilter={q:'姓名',filter:'all'};
    // Enumerate full classes and all nonempty proper search subsets. Group
    // real outcomes by the observations available to the page reader.
    let checked=0;
    const mismatches=[];
    for (let classTotal=2;classTotal<=5;classTotal++) for (let pageSize=1;pageSize<=3;pageSize++) {
      const windows=new Map();
      for (let mask=0;mask<2**classTotal;mask++) {
        const marks=Array.from({length:classTotal},(_,i)=>(mask>>i)&1);
        const classRecorded=marks.filter(Boolean).length;
        const gap=marks.indexOf(0);
        for (let subset=1;subset<2**classTotal-1;subset++) {
          const matches=marks.filter((_,i)=>(subset>>i)&1);
          const total=matches.length;
          const recorded=matches.filter(Boolean).length;
          for (let start=0;start<total;start+=pageSize) {
            const page=1+start/pageSize;
            const visible=matches.slice(start,start+pageSize);
            const key=[classRecorded,total,recorded,page,visible.join('')].join(':');
            const meta={query:'姓名',matchedOf:classTotal,classTotal,classRecorded,total,recorded,page,pageSize};
            if (!windows.has(key)) windows.set(key,{meta,visible,gaps:new Set()});
            windows.get(key).gaps.add(gap<0?null:Math.floor(gap/pageSize)+1);
          }
        }
      }
      for (const {meta,visible,gaps} of windows.values()) {
        checked+=await checkWindow(meta,visible,gaps,mismatches);
      }
    }
    console.log(mode,'subset',{checked,mismatches:mismatches.length});
    assert.ok(checked>1000);
    assert.deepEqual(mismatches.slice(0,3),[]);
  });
  test(mode+' a filtered window is not a page in class order',async()=>{
    ws.classFilter={q:'0001',filter:'all'};
    const meta={query:'0001',matchedOf:3,firstMissingPage:1,recorded:1,classRecorded:2};
    await editor.verifySave(view,snapshot([row(1,91)],6,meta),snapshot([row(1,82)],7,meta),7,edits);
  });
  test(mode+' exam state and a zero have correct completion semantics',async()=>{
    ws.classFilter=null;
    const absent={...row(2,null),examState:'ABSENT'};
    const fields=coreTeaching?{}:{recorded:3,classRecorded:3,firstMissingPage:undefined};
    const before=snapshot([row(1,91),absent,row(3,0)],6,fields);
    const page=snapshot([row(1,82),absent,row(3,0)],7,fields);
    await editor.verifySave(view,before,page,7,edits);
    const wrong=coreTeaching?3:2;
    await assert.rejects(editor.verifySave(view,before,{...page,recorded:wrong,classRecorded:wrong,firstMissingPage:wrong===3?undefined:1},7,edits));
  });
  const cases=[
    ['intact search',true,changed],
    ['short search',false,changed.slice(0,2)],
    ['page order changed',false,[changed[1],changed[0],changed[2]]],
    ['lost untouched mark',false,[changed[0],row(2,null),changed[2]]],
    ['same count substitute',false,[changed[0],changed[1],row(4,0)]],
    ['invalid exam state',false,[changed[0],{...changed[1],examState:'ABSENT'},changed[2]]],
    ['unknown exam state',false,[changed[0],{...changed[1],examState:'OTHER'},changed[2]]]
  ];
  for (const [name,valid,rows] of cases) test(mode+' '+name,async()=>{
    ws.classFilter={q:'000',filter:'all'};
    const result=editor.verifySave(view,snapshot(original,6),snapshot(rows,7,search),7,edits);
    if (valid) await result;
    else await assert.rejects(result);
  });
  for (const [name,hit,valid] of [
    ['score moves out of missing',[],true],
    ['edited row stays in missing',[changed[0]],false],
    ['another ineligible row appears',[changed[1]],false]
  ]) test(mode+' '+name,async()=>{
    ws.classFilter={q:'',filter:'missing'};
    const result=editor.verifySave(view,snapshot(original.slice(0,1),6),snapshot(hit,7,{matchedOf:3}),7,edits);
    if (valid) await result;
    else await assert.rejects(result);
  });
  test(mode+' paste with incomplete original search page',async()=>{
    ws.classFilter={q:'000',filter:'all'};
    context.requestSheet=async()=>({data:snapshot(changed.slice(0,2),7,search)});
    await assert.rejects(editor.verifyPaste(view,snapshot(original,6),{rows:original,version:6},edits));
  });
  test(mode+' long search truncated after first page',async()=>{
    ws.classFilter={q:'000',filter:'all'};
    await assert.rejects(editor.verifySave(view,snapshot(original,6,{total:4,classTotal:4,pageSize:3}),
      snapshot(changed,7,{total:3,classTotal:4,pageSize:3,query:'000',matchedOf:4}),7,edits));
  });
  for (const filter of ['all','from70']) test(mode+' '+filter+' cannot lose an untouched row',async()=>{
    ws.classFilter={q:'000',filter};
    const prior=snapshot([row(1,74),row(2,81)],6);
    await assert.rejects(editor.verifySave(view,prior,snapshot([row(1,82)],7,search),7,edits));
    await editor.verifySave(view,prior,snapshot([row(1,82),row(2,81)],7,search),7,edits);
  });
  test(mode+' empty response cannot confirm nonempty name search',async()=>{
    ws.classFilter={q:'姓名',filter:'all'};
    await assert.rejects(editor.verifySave(view,snapshot(original,6),snapshot([],7,{query:'姓名',matchedOf:3}),7,edits));
  });
  test(mode+' combined filters verify the identity of a replacement without a second write',async()=>{
    // Updating student 1 to zero moves student 3 onto this page. Both candidates
    // below have the right count, order of retained rows, score and version.
    const state={classFilter:{q:'姓名',filter:'from70'}};
    const prior=snapshot([row(1,75),row(2,81)],6,{query:'姓名',pageSize:2,total:3});
    const roster=[row(1,0),row(2,81),row(3,79)];
    const requestLog=[];
    const ctx={ws:state,Store:{me:{coreTeaching}},matchMedia:()=>({addEventListener(){}})};
    const code=runInNewContext(source+'\nScoreEditor',ctx);
    ctx.Enterprise={request:async(_view,method,url)=>{
      requestLog.push([method,url.includes('q='+encodeURIComponent('姓名'))]);
      return snapshot(roster,7,{pageSize:100,...(url.includes('q=')?{query:'姓名',matchedOf:3}:{})});
    }};
    const verify=id=>code.verifySave(view,prior,
      snapshot([row(2,81),row(id,79)],7,{query:'姓名',pageSize:2,matchedOf:3}),7,[row(1,0)]);
    await verify(3);
    assert.deepEqual(requestLog,[['GET',false],['GET',true]]);
    requestLog.length=0;
    await assert.rejects(verify(4),/学生名单或顺序不一致/);
    assert.deepEqual(requestLog,[['GET',false],['GET',true]]);
  });
  for (const fault of ['changed','replaced']) {
    test(mode+' another student leaves the band without an edit: '+fault,async()=>{
      const state={classFilter:{q:'姓名',filter:'from70'}};
      const prior=snapshot([row(1,75),row(2,81)],6,{query:'姓名',pageSize:2,total:3});
      const roster=[row(1,0),row(fault==='changed'?2:4,0),row(3,79)];
      const reads=[];
      const ctx={ws:state,Store:{me:{coreTeaching}},matchMedia:()=>({addEventListener(){}})};
      const code=runInNewContext(source+'\nScoreEditor',ctx);
      ctx.Enterprise={request:async(_v,method,url)=>{
        reads.push([method,url.includes('q=')]);
        return snapshot(roster,7,{pageSize:100,...(url.includes('q=')?{query:'姓名',matchedOf:3}:{})});
      }};
      const page=snapshot([row(3,79)],7,{query:'姓名',pageSize:2,matchedOf:3});
      await assert.rejects(code.verifySave(view,prior,page,7,[row(1,0)]),/其他成绩有变化/);
      assert.deepEqual(reads,[['GET',false]]);
    });
  }
  for (const fault of ['none','omitted','different','older','bad-search','bad-order']) {
    test(mode+' combined name and band, mark leaves: '+fault,async()=>{
      const state={classFilter:{q:'姓名',filter:'from70'}};
      const before=[row(1,75),row(2,81),row(3,79)];
      const after=[row(1,0),row(2,81),row(3,79)];
      const afterPage=fault==='omitted'?[]:fault==='different'?[after[2]]:[after[1]];
      const ctx={ws:state,Store:{me:{coreTeaching}},matchMedia:()=>({addEventListener(){}})};
      const code=runInNewContext(source+'\nScoreEditor',ctx);
      const reads=[];
      ctx.Enterprise={request:async(_v,method,url)=>{
        assert.equal(method,'GET');
        reads.push(url);
        if(!url.includes('q=')) return snapshot(after,7,{pageSize:100});
        return snapshot(fault==='bad-order'?[after[2],after[1],after[0]]:after,
          fault==='older'?6:7,{pageSize:100,query:fault==='bad-search'?'其他':'姓名',matchedOf:3});
      }};
      const result=code.verifySave(view,snapshot(before.slice(0,2),6,{query:'姓名',pageSize:2,total:3}),
        snapshot(fault==='none'||fault==='older'||fault==='bad-search'||fault==='bad-order'?after.slice(1):afterPage,
          7,{query:'姓名',pageSize:2,matchedOf:3}),7,[row(1,0)]);
      if(fault==='none'){
        await result;
        assert.ok(reads.some(url=>url.includes('q='+encodeURIComponent('姓名'))));
      } else await assert.rejects(result);
    });
  }
}
