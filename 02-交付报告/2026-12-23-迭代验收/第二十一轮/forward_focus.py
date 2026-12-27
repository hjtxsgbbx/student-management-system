"""Exercise the real retry controls with a stub API, including failed version checks."""
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
import hashlib
import json
import argparse

if not __debug__:
    raise SystemExit("Run without -O")

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("script", type=Path)
parser.add_argument("--channel", choices=("msedge", "chromium"), default="msedge")
args = parser.parse_args()
js = args.script.resolve(strict=True)
with sync_playwright() as pw:
    browser = pw.chromium.launch(channel=args.channel, headless=True)
    page = browser.new_page(viewport={"width": 320, "height": 800})
    page.set_content('<main id="campus-view"></main>')
    page.add_style_tag(path=js.with_name("academic.css"))
    page.add_script_tag(path=js.with_name("api.js"))
    page.add_script_tag(path=js)
    page.evaluate("""async () => {
      window.moveNoticeInline=()=>{};
      const root=document.querySelector('main');
      const data={
        today:'2096-01-01',localTime:'10:05',terms:[],page:{page:1,size:25,total:1},
        board:{courses:[{courseId:'c',name:'Example',revision:6,code:'test'}]},
        requests:[{request_id:'old',actor_id:'t',actor_role:'TEACHER',kind:'EXTRA',status:'REJECTED',
          course_id:'c',weeklyRevision:6,reason:'Example',
          weeklySlots:['2096-02-29','2096-03-07'].map(date=>({date,start:'09:07',end:'10:07',roomId:'r',roomName:'Room'}))}]
      };
      window.test={mode:'stale',calls:[]};
      const time=m=>String(Math.floor(m/60)).padStart(2,'0')+':'+String(m%60).padStart(2,'0');
      const api=async (method,path,body)=>{
        test.calls.push({method,path,body});
        const mode=test.mode;
        if(path.endsWith('suggestions')){
          const weeks=i=>mode==='available'?(i<6?[1]:[]):[1,2];
          return {approvalRequired:true,roomTooSmall:false,suitableRooms:1,weeks:2,
            lastDate:'2096-03-07',today:data.today,localTime:data.localTime,conflictWeeks:weeks(12),
            roomTimeline:Array.from({length:25},(_,i)=>({start:time(547+15*i),end:time(607+15*i),conflictWeeks:weeks(i)}))};
        }
        if(path.endsWith('sessions')){
          if(mode==='stale')throw new ApiError(409,{error:'HANDOFF_STALE',message:'stale revision'});
          const conflicts=mode==='partial'?[{row:2}]:mode==='blocked'?[{row:1},{row:2}]:[];
          return {approvalRows:mode==='policy'?[]:[1,2],conflicts};
        }
        if(path.endsWith('clock'))return {today:mode==='expired'?'2096-02-29':data.today,localTime:'10:37:01'};
        if(path.endsWith('requests'))return {};
        return data;
      };
      await AcademicUI.render({api,root,esc,role:'TEACHER',user:{userId:'t'},active:()=>true});
    }""")
    zone = page.locator("[data-retry-weekly]")
    forward = zone.locator("[data-forward]")
    manual = zone.locator("[data-adjust]")
    submit = zone.locator("[type=submit]")

    def mode(value):
        page.evaluate("m=>{test.mode=m}", value)

    def calls(path):
        return page.evaluate("s=>test.calls.filter(c=>c.path.endsWith(s))", path)

    for value, message in [("stale", "stale revision"), ("partial", "空档已变化"), ("policy", "审批规则已变化")]:
        mode(value)
        forward.press("Enter")
        expect(zone).to_contain_text(message)
        expect(manual).to_have_count(0)
        expect(zone.locator("[data-retry-preview]")).to_have_count(0)
        expect(submit).to_have_count(0)
        expect(forward).to_be_focused()
    mode("blocked")
    forward.press("Enter")
    expect(manual).to_be_visible()
    expect(forward).to_be_focused()
    assert len(calls("/sessions")) == len(calls("/suggestions")) == 4
    for call in calls("/sessions"):
        body = call["body"]
        assert call["method"] == "POST" and body["preview"] is True
        assert body["handoff"] == {"courseId": "c", "revision": 6}
        assert body["rows"] == [dict(courseId="c", date=day, roomId="r", start="09:07", end="10:07")
                                for day in ("2096-02-29", "2096-03-07")]
    manual.press("Enter")
    times = zone.locator("input[type=time]")
    expect(times).to_have_count(2)
    expect(times.first).to_be_focused()
    zone.get_by_role("button", name="返回").press("Enter")
    expect(forward).to_be_focused()
    forward.press("Enter")
    manual.press("Enter")
    times.first.fill("16:07")
    times.last.fill("17:07")
    mode("manual")
    submit.press("Enter")
    expect(zone.locator("h3")).to_be_focused()
    zone.locator("[data-edit-times]").press("Enter")
    expect(times.first).to_have_value("16:07")
    expect(times.last).to_have_value("17:07")
    zone.get_by_role("button", name="返回").press("Enter")
    expect(forward).to_be_focused()
    mode("available")
    forward.press("Enter")
    expect(zone.locator("h3")).to_be_focused()
    zone.get_by_role("button", name="取消").press("Enter")
    expect(forward).to_be_focused()
    forward.press("Enter")
    mode("expired")
    submit.press("Enter")
    expect(zone.locator("form [role=status]")).to_contain_text("首周时段已开始")
    assert calls("/requests") == []
    mode("available")
    zone.locator("form").evaluate("f=>{f.requestSubmit(); f.requestSubmit()}")
    expect(zone.get_by_role("alert")).to_contain_text("提交结果待核实")
    expect(zone.get_by_role("link", name="在新窗口查看全部申请", exact=True)).to_be_focused()
    expect(zone.locator("button")).to_have_count(0)
    writes = calls("/requests")
    assert len(writes) == 1
    body = writes[0]["body"]
    assert body["weeklyStarts"] == [637, 547] and body["expectedRevision"] == 6 and body["retryOf"] == "old"
    print(json.dumps(dict(sha256=hashlib.sha256(js.read_bytes()).hexdigest(), channel=args.channel, version=browser.version,
                          stale=True, partial=True, policy=True, manualBack=True, editBack=True, cancel=True,
                          expired=True, doubleSubmitWrites=len(writes), uncertain=True, simulatedApi=True)))
    browser.close()
