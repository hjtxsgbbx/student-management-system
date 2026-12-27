
const fs=require('node:fs');
const vm=require('node:vm');
const {execFileSync}=require('node:child_process');
const assert=require('node:assert/strict');
const manifests=JSON.parse(execFileSync('python',['-X','utf8','-c',String.raw`
import zipfile, pathlib,hashlib,json
root=pathlib.Path("backend")
out={}
for release in ["r10release","r11brelease"]:
    jar=next((root/'target'/'assessment'/release).glob("*.jar"))
    with zipfile.ZipFile(jar) as z:
        out[release]={"sha":hashlib.sha256(jar.read_bytes()).hexdigest()}
        for file in ["weekly-planner.js","academic.js","schedule.js"]:
            content=z.read("BOOT-INF/classes/static/"+file)
            if release=="r11brelease":
                assert content==(root/'src'/'main'/'resources'/'static'/file).read_bytes()
            out[release][file]=content.decode('utf-8')
print(json.dumps(out))
`], {encoding:'utf8',maxBuffer:1000000}));
const cut=(src,a,b)=>{const x=src.indexOf(a),y=src.indexOf(b,x+1);assert(x>=0&&y>x,a+" .. "+b);return src.slice(x,y)};
const run=(code,env={})=>vm.runInNewContext(code,env);
const hhmm=t=>String(Math.floor(t/60)).padStart(2,'0')+':'+String(t%60).padStart(2,'0');
const dt=(idx=0)=>new Date(Date.UTC(2032,11,31+idx*7)).toISOString().slice(0,10);
const s=(time,week=0,duration=60)=>({date:dt(week),start:hhmm(time),end:hhmm(time+duration),roomId:'R',courseId:'C'});
const mint=s=>Number(s.slice(0,2))*60+Number(s.slice(3,5));
const pl=(t=600,time='10:00:00',weeks=3,busy=()=>[],today=dt(),duration=60)=>{
  let roomTimeline=[];
  for(let x=t-180;x<=t+180;x+=15) if(x>=0&&x+duration<1440)roomTimeline.push({start:hhmm(x),end:hhmm(x+duration),conflictWeeks:busy(x)});
  return {roomTimeline,today,localTime:time,approvalRequired:true,suitableRooms:2,roomTooSmall:false,weeks,lastDate:dt(weeks-1),conflictWeeks:busy(t),sameRoom:[{shiftMinutes:15}]}
};
function testFirst(bundle,final) {
 const window={};run(bundle['weekly-planner.js'],{window});
 const solve=window.WeeklyPlanner.solve;
 const plan=pl(),slot=s(600);
 const result=solve(plan,slot);
 const starts=res=>res&&Array.from(res.slots||[],v=>v.start);
 const out={emptyRoomAtStart:starts(result),emptyRoomBefore:starts(solve(pl(600,'09:59:59'),slot)),emptyRoomAfter:starts(solve(pl(600,'10:15:00'),slot)),conflictOnlyLater:starts(solve(pl(600,'10:00:59',3,x=>x===600?[2]:[]),slot))};
 if(!final){assert.equal(result,null);return out}
 assert.deepEqual(out.emptyRoomAtStart,['10:15','10:00','10:00']);
 assert.equal(out.emptyRoomBefore,null);
 assert.deepEqual(out.emptyRoomAfter,['10:30','10:00','10:00']);
 assert.deepEqual(out.conflictOnlyLater,['10:15','10:15','10:00']);
 assert.equal(solve({...plan,approvalRequired:false},slot),null);
 assert.deepEqual(Array.from(solve({...plan,today:'2033-01-01'},slot).blockedWeeks),[1]);
 assert.deepEqual(Array.from(solve(pl(1365,'22:45:00'),s(1365)).blockedWeeks),[1]);
 const src=bundle['schedule.js'];
 const adopt={},msg={},host={querySelectorAll:()=>[],querySelector:q=>q==='[data-adopt]'?adopt:msg};
 run(cut(src,'const span =','const table =')+cut(src,'function roomTimeline','function slotPicker')+'roomTimeline(host,plan,slot,{name:"R"},String,()=>{})',{plan,slot,host});
 assert(adopt.disabled&&adopt.onclick===null&&msg.textContent.includes('已开始'));
 const logs=[],btn={},picker={insertAdjacentHTML:(_,html)=>logs.push(html)},choices={querySelector:q=>q==='[data-picker]'?picker:btn,insertAdjacentHTML:(_,html)=>logs.push(html)};
 let elapsed=0,adopted,notice;
 const env={plan,slot,solution:result,choices,performance:{now:()=>elapsed},data:plan,today:dt(),room:()=>({name:'R'}),esc:String,busy:false,revision:1,live:()=>true,form:{isConnected:true},toast:x=>notice=x,undoableSummary:()=>({focus(){}}),fill(){},setSplit:rs=>adopted=rs,previewRows:(rs,ch)=>Array.from(ch).join(',')};
 run(cut(src,'const shifted =','const table =')+cut(src,'const weeklyRows =','function comparison')+cut(src,'let schoolTime, sampledAt;','const courseMap')+cut(src,'function offerFlexiblePlan','async function suggest')+'offerFlexiblePlan(solution,slot,plan,1)',env);
 assert(logs[0].includes('保留 2 周，调整 1 周'));
 btn.onclick();assert.deepEqual(Array.from(adopted,r=>r.start),out.emptyRoomAtStart);assert.equal(logs[1],'<div data-week-preview>1</div>');
 elapsed=900000;adopted=null;btn.onclick();assert(!adopted&&notice.includes('已开始'));
 return {...out,timelineAtStart:msg.textContent,sameRoomDuplicatesHandled:true,delayedAdoption:notice};
}
async function send(bundle,firstDate,firstStart,sampled,offset,board,serverReject=false) {
 const src=bundle['schedule.js'],calls=[],status={},button={isConnected:true},textarea={},form={elements:[button,textarea],querySelectorAll:()=>[]};
 const link={focus(){}},online={querySelector:q=>({'textarea':textarea,'button':button,'[role=status]':status,'a':link})[q],setAttribute(){},removeAttribute(){}};
 let timer=0;
 const env={online,form,handoff:{},approval:{replaceChildren(){}},handoffSummary:()=>'',run:f=>f(),today:sampled.today,data:sampled,performance:{now:()=>timer},course:()=>({code:'code'}),live:()=>true,call:async(m,p)=>{calls.push(m+' '+p);return board},api:async(m,p,b)=>{calls.push(m+' '+p);if(serverReject)throw Error('server expired');return {status:'OFFICE',id:'1'}},rows:[{...s(firstStart),date:firstDate},s(600,1)]};
 run(cut(src,'let schoolTime, sampledAt;','const courseMap')+cut(src,'function offerOnline','function showApproval')+'offerOnline(rows,{revision:2})',env);
 textarea.value='reason';timer=offset;await button.onclick();
 return {calls,message:status.textContent,reason:textarea.value,editable:!textarea.disabled};
}
async function testSend(bundle,final) {
 const before={today:dt(),localTime:'23:59:50'},after={today:'2033-01-01',localTime:'00:00:10'};
 const same=await send(bundle,dt(),600,{today:dt(),localTime:'09:59:59'},0,{today:dt(),localTime:'10:00:00'});
 const midnight=await send(bundle,after.today,0,before,20000,after);
 const frozen=await send(bundle,after.today,0,before,0,after,true);
 const eligible=await send(bundle,after.today,1,before,20000,after);
 if(final) {
  for(const o of [same,midnight])assert(o.calls.length===1&&o.calls[0].startsWith('GET')&&o.message.includes('已开始')&&o.reason==='reason'&&o.editable);
  assert.equal(eligible.calls.length,2);
  assert.equal(frozen.calls[0],'POST /api/academic/requests');
 }
 return {same,midnight,frozen,eligible:eligible.calls};
}
async function testMerge(bundle,final,mode){
 const code=bundle['academic.js'];
 const begin=final?'const minutes=t=>':'async function revisedWeeks';
 const revise=run(cut(code,begin,'async function render')+'revisedWeeks;', {});
 const mins=Array.from({length:13},(_,i)=>480+15*i),rows=mins.map((t,i)=>s(t,i));
 const calls=[],previews=[];
 const busy=x=>mins.flatMap((m,i)=>Math.abs(x-m)<60?[i+1]:[]);
 const api=async (method,path,body)=>{
   assert.equal(path,'/api/schedule/suggestions');
   const t=mint(body.slot.start);calls.push(t);
   const p=pl(t,'07:59:00',rows.length,busy);
   if(mode==='overlap'&&t===660)p.roomTimeline.find(r=>r.start==='09:00').conflictWeeks.push(1);
   if(mode==='missing'&&t===660)p.roomTimeline.pop();
   if(mode==='midnight'&&t===660){p.today='2033-01-01';p.localTime='00:00:01'}
   return p;
 };
 const preview=async rs=>{previews.push(Array.from(rs,t=>t.start));if(previews.length===1)return mins.map((_,i)=>({row:i+1}));return mode==='rebook'?[{row:9}]:[];};
 let error,accepted;
 try {accepted=await revise(rows,preview,api)} catch(e){error=e}
 if(mode==='clean')assert.deepEqual(Array.from(accepted,r=>mint(r.start)),mins.map(m=>m+60));
 if(final){
   assert.deepEqual(calls,[480,660]);
   if(mode==='overlap'||mode==='missing'||mode==='rebook'){assert(error?.message.includes('空档已变化'));assert.equal(previews.length,mode==='rebook'?2:1)}
   if(mode==='midnight')assert.deepEqual(Array.from(error.blocked),[0]);
 }
 return {queries:calls.length,previews:previews.length,result:error?error.message:'candidate',starts:accepted&&Array.from(accepted,r=>r.start)};
}
(async()=>{
const evidence={};
for(const [release,bundle] of Object.entries(manifests)){
 const final=release==='r11brelease';
 const merged={};
 for(const mode of ['clean','overlap','missing','rebook','midnight'])merged[mode]=await testMerge(bundle,final,mode);
 evidence[release]={sha:bundle.sha,first:testFirst(bundle,final),send:await testSend(bundle,final),merged};
}
console.log(JSON.stringify(evidence,null,2));
})().catch(e=>{console.error(e);process.exitCode=1});

