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
  return {scoresheetId:'sheet',courseId:'course',groupId:'group',total:scores.length,classTotal:3,
    scores,version,page:1,pageSize:50,locked:false,componentMode:false,...fields};
}
const original=[row(1,null),row(2,81),row(3,0)];
const changed=[row(1,82),row(2,81),row(3,0)];
const view={current:()=>true};
const edits=[{studentId:'s1',score:82}];
for (const coreTeaching of [false,true]) {
  const mode=coreTeaching?'classroom':'extended';
  const ws={};
  const context={Store:{me:{coreTeaching}},ws,matchMedia:()=>({addEventListener(){}})};
  const editor=runInNewContext(source+'\nScoreEditor',context);
  context.Enterprise={request:async (v,method)=>{
    assert.equal(method,'GET');
    return snapshot(changed,7,{pageSize:100});
  }};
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
    const result=editor.verifySave(view,snapshot(original,6),snapshot(rows,7),7,edits);
    if (valid) await result;
    else await assert.rejects(result);
  });
  for (const [name,hit,valid] of [
    ['score moves out of missing',[],true],
    ['edited row stays in missing',[changed[0]],false],
    ['another ineligible row appears',[changed[1]],false]
  ]) test(mode+' '+name,async()=>{
    ws.classFilter={q:'',filter:'missing'};
    const result=editor.verifySave(view,snapshot(original.slice(0,1),6),snapshot(hit,7),7,edits);
    if (valid) await result;
    else await assert.rejects(result);
  });
  test(mode+' paste with incomplete original search page',async()=>{
    ws.classFilter={q:'000',filter:'all'};
    context.requestSheet=async()=>({data:snapshot(changed.slice(0,2),7)});
    await assert.rejects(editor.verifyPaste(view,snapshot(original,6),{rows:original,version:6},edits));
  });
  test(mode+' long search truncated after first page',async()=>{
    ws.classFilter={q:'000',filter:'all'};
    await assert.rejects(editor.verifySave(view,snapshot(original,6,{total:4,classTotal:4,pageSize:3}),
      snapshot(changed,7,{total:3,classTotal:4,pageSize:3}),7,edits));
  });
  for (const filter of ['all','from70']) test(mode+' '+filter+' cannot lose an untouched row',async()=>{
    ws.classFilter={q:'000',filter};
    const prior=snapshot([row(1,74),row(2,81)],6);
    await assert.rejects(editor.verifySave(view,prior,snapshot([row(1,82)],7),7,edits));
    await editor.verifySave(view,prior,snapshot([row(1,82),row(2,81)],7),7,edits);
  });
  test(mode+' empty response cannot confirm nonempty name search',async()=>{
    ws.classFilter={q:'姓名',filter:'all'};
    await assert.rejects(editor.verifySave(view,snapshot(original,6),snapshot([],7),7,edits));
  });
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
