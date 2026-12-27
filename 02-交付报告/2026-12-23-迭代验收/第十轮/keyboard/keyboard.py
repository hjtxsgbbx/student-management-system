"""From backend run python -B -X utf8 keyboard.py <jar> <folder containing mobile6.py and online_cost6.py> <sha256>."""
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import sys
import tempfile
from urllib.parse import urlsplit

sys.modules["_wmi"] = None
sys.dont_write_bytecode = True
OUT = Path(__file__).resolve().parent
BACKEND = Path.cwd()
JAR = Path(sys.argv[1]).resolve(strict=True)
sys.path[:0] = [str(BACKEND / "tools"), str(Path(sys.argv[2]).resolve())]
from mobile6 import MEASURE, VIEW, tab_to, write_json
from online_cost6 import INITIAL, BLOCKS, COURSE, ROOM
LOCKED = sys.argv[3]
from local_test_server import test_server, assert_runtime_fixture_free, FIXTURE
from page_evidence import package_digest
from playwright.sync_api import expect, sync_playwright
from schedule_ui_test import button, visit
from weekly_trial import compare, slots

REASON = "三周实验室分时开放，请按每周可用时段补课"
NOTE = "已核对三周实验室开放时间，同意补课"
out = dict(scope="320×820 CSS px，Edge headless，zh-CN。自动化脚本，未使用真人、实体手机、软键盘或读屏软件。",
           method="路由直达课表与审核页，角色分开登录。Tab/Enter 等原生按键与 insert_text。未主动调用 focus、滚动或调整样式。可见须在 .body 客户区内、九点命中且无浮层重叠。元素坐标为 CSS px。AX 摘自浏览器可访问性树。",
           jarSha256=package_digest(JAR),fixtureSha256=package_digest(FIXTURE),scriptSha256=package_digest(Path(__file__)),
           humanAttempts=0,checkedUTC=datetime.now(timezone.utc).isoformat(),steps=[],posts=[],errors=[])
week = lambda key: {f"week{i}":f"{key} li:nth-child({i})" for i in range(1,4)}
handoff = week("[data-handoff] ol")
inputs = {"copy":"[data-handoff] button","reason":"[data-online] textarea","send":"[data-online] button"}
request = {"header":".ac-request header","actor":".ac-request small","reason":".ac-request > p",**week("[data-weekly-request]")}
review = {**request,"note":".ac-request [name=note]","reject":".ac-request [value=REJECT]","approve":".ac-request [value=APPROVE]"}


def select(page, control, value):
    expect(control).to_be_focused()
    if control.input_value()==value:
        return "默认值"
    index = control.evaluate("(e,v)=>[...e.options].findIndex(o=>o.value===v)",value)
    assert index>=0
    keys=["Space","Home"]+["ArrowDown"]*index+["Enter"]
    for key in keys:
        page.keyboard.press(key)
        page.wait_for_timeout(160)
    expect(control).to_have_value(value)
    return " ".join(keys)


def ax(page):
    session = page.context.new_cdp_session(page)
    try:
        nodes = session.send("Accessibility.getFullAXTree")["nodes"]
    finally:
        session.detach()
    tree = {n["nodeId"]:n for n in nodes}
    def text(n):
        if n["role"]["value"] == "StaticText":
            return n["name"]["value"]
        return " ".join(filter(None,(text(tree[i]) for i in n.get("childIds",[]) if i in tree)))
    items = []
    for n in nodes:
        if n["ignored"]:
            continue
        role = n["role"]["value"]
        name = n.get("name",{}).get("value","")
        props = {p["name"]: p["value"].get("value") for p in n.get("properties",[]) if p["name"] in ("focused","live","required")}
        if role in ("status","alert") and text(n):
            items.append(dict(role=role,text=text(n)[:150],**props))
        elif name=="逐周安排" and role=="list":
            items.append(dict(role=role,name=name,text=text(n)))
        elif props.get("focused") and role!="RootWebArea":
            items.append(dict(role=role,name=name,**props))
    return items


def capture(page, name, keys, selectors):
    page.wait_for_timeout(400)
    rec = page.evaluate(MEASURE,selectors)
    assert rec["viewport"]==[320,820]
    rec["focus"] = page.evaluate("() => document.activeElement.tagName + '.' +document.activeElement.className")
    rec.update(shot=name+".png",keys=keys,ax=ax(page))
    rec["horizontalOverflow"] = max(0,rec["horizontalOverflow"])
    for item in rec["targets"].values():
        for key in ("right","scrollHeight","clientHeight","outlineOffset","toastWithOutlinePx2"):
            item.pop(key)
        if not item["focused"]:
            item.pop("outline")
    page.screenshot(path=OUT/rec["shot"])
    out["steps"].append(rec)
    print(name,rec["focus"],rec["horizontalOverflow"],[key for key,item in rec["targets"].items() if item["available"]],flush=True)
    return rec

def check_details(page):
    card = page.locator(".ac-request")
    for word in (COURSE, "李明", "待教务审核", REASON):
        expect(card).to_contain_text(word)
    lines=card.locator("[data-weekly-request] li")
    expect(lines).to_have_count(3)
    for i,row in enumerate(INITIAL):
        for word in [f"第 {i+1} 周",row["date"],row["start"]+"–"+row["end"],ROOM]:
            expect(lines.nth(i)).to_contain_text(word)


def run(browser,base):
    def login(user):
        page = browser.new_page(viewport=VIEW,locale="zh-CN",timezone_id="Asia/Shanghai")
        page.set_default_timeout(15000)
        page.on("pageerror",lambda exc:out["errors"].append(str(exc)))
        page.on("console",lambda msg:out["errors"].append(msg.text[:120]) if msg.type=="error" else None)
        def response(resp):
            path=urlsplit(resp.url).path
            if resp.status>=400:
                out["errors"].append([path,resp.status])
            if resp.request.method=="POST" and path.startswith(("/api/academic","/api/schedule")):
                out["posts"].append([user,path,resp.status])
        page.on("response",response)
        page.goto(base+"/#/login")
        tab_to(page,page.locator("#loginName"))
        page.keyboard.type(user)
        page.keyboard.press("Tab")
        expect(page.locator("#password")).to_be_focused()
        page.keyboard.type("123456")
        with page.expect_response("**/api/me"):
            page.keyboard.press("Enter")
        expect(page.locator(".rail")).to_be_visible()
        return page

    office = login("admin01")
    def api(method="GET",path="schedule",data=None):
        resp = office.request.fetch(base+"/api/"+path, method=method,data=data,headers=office.evaluate("Store.headers()"))
        assert resp.ok, (resp.status,path)
        return resp.json()
    original=api()["sessions"]
    api("POST","schedule/sessions",dict(kind="CLASS",rows=BLOCKS))
    api("PUT","academic/policies",dict(termId="term_autumn",classId="",version=0,creditLimit=None,allowConflict=False,requireApproval=True))
    baseline = api()["sessions"]
    assert compare(original,baseline,BLOCKS)["savedCorrect"]
    teacher=login("teacher01")
    visit(teacher,base,"timetable")
    press=teacher.keyboard.press
    editor=teacher.locator(".sc-editor")
    entry=tab_to(teacher,button(teacher,"新增安排"))
    press("Enter")
    def field(name):
        return editor.locator(f"[name={name}]")
    initial=tab_to(teacher,field("courseId"))
    course=select(teacher,field("courseId"),"crs_01")
    press("Tab")
    room=select(teacher,field("roomId"),"rm_a")
    press("Tab")
    expect(field("date")).to_be_focused()
    teacher.keyboard.type("20270112")
    expect(field("date")).to_have_value(INITIAL[0]["date"])
    expect(field("start")).to_have_value("09:00")
    expect(field("end")).to_have_value("10:30")
    n=tab_to(teacher,field("weeks"))
    press("Control+a")
    press("3")
    out["prepareKeys"] = f"课表 Tab×{entry} Enter Tab×{initial} {course} Tab {room} Tab 20270112 Tab×{n} Ctrl+A 3"
    for label in ("查找可用时段","采用分周方案","生成教务清单"):
        if label=="生成教务清单":
            expect(button(editor,"撤销回填")).to_be_focused()
        expect(button(editor,label)).to_be_visible()
        press("Tab")
        expect(button(editor,label)).to_be_focused()
        press("Enter")
    expect(button(editor,"复制清单")).to_be_focused()
    capture(teacher,"01-generated","Tab Enter × 3",{**handoff,**inputs})
    press("Tab")
    expect(teacher.locator(inputs["reason"])).to_be_focused()
    press("Tab")
    expect(teacher.locator(inputs["send"])).to_be_focused()
    press("Enter")
    status="[data-online] [role=status]"
    expect(teacher.locator(status)).to_contain_text("请填写申请理由")
    capture(teacher,"02-required","Tab Tab Enter",{**inputs,"error":status})
    assert not [p for p in out["posts"] if p[1]=="/api/academic/requests"]
    out["emptyReasonPosts"]=0
    expect(teacher.locator(inputs["reason"])).to_be_focused()
    teacher.keyboard.insert_text(REASON)
    expect(teacher.locator(status)).to_have_text("")
    capture(teacher,"03-reason","insert_text",{**inputs,"status":status})
    press("Tab")
    expect(teacher.locator(inputs["send"])).to_be_focused()
    capture(teacher,"04-send","Tab",{**inputs,"status":status})
    with teacher.expect_response("**/api/academic/requests") as sent:
        press("Enter")
    assert sent.value.ok and sent.value.json()["status"]=="OFFICE"
    assert sent.value.request.post_data_json["weeklyStarts"]==[630,450,540]
    rid=sent.value.json()["id"]
    expect(teacher.locator("[data-online] a")).to_be_focused()
    capture(teacher,"05-receipt","Enter",{**handoff,"receipt":status,"link":"[data-online] a"})
    press("Enter")
    check_details(teacher)
    assert rid in teacher.url
    capture(teacher,"06-tracking","Enter",{**request,"withdraw":".ac-request [value=WITHDRAW]"})
    office.bring_to_front()
    office.goto(base+"/#/campus/requests?view=inbox")
    check_details(office)
    capture(office,"07-inbox","打开教务审核路由",review)
    press=office.keyboard.press
    tabs=tab_to(office,office.locator(review["note"]))
    office.keyboard.insert_text(NOTE)
    capture(office,"08-review",f"Tab × {tabs} → insert_text",review)
    press("Tab")
    expect(office.locator(review["reject"])).to_be_focused()
    capture(office,"09-reject","Tab",review)
    press("Tab")
    expect(office.locator(review["approve"])).to_be_focused()
    rec=capture(office,"10-confirm","Tab",review)
    for i in range(1,12):
        if all(rec["targets"][key]["available"] for key in request):
            break
        press("ArrowUp")
        office.wait_for_timeout(230)
        rec=office.evaluate(MEASURE,review)
    if i!=1 or not all(rec["targets"][key]["available"] for key in request):
        capture(office,"11-scroll","ArrowUp 手动滚动",review)
    if not rec["targets"]["approve"]["available"]:
        press("Shift+Tab")
        press("Tab")
        capture(office,"12-refocus","Shift+Tab Tab",review)
    assert api()["sessions"]==baseline
    out["beforeApprovalUnchanged"]=True
    expect(office.locator(review["approve"])).to_be_focused()
    with office.expect_response("**/api/academic/requests/*/decision") as result:
        press("Enter")
    assert result.value.ok and result.value.json()["status"]=="APPROVED"
    expect(office.locator(".ac-request")).to_contain_text("已通过")
    expect(office.locator(".ac-request")).to_contain_text(NOTE)
    expect(office.locator(".ac-message")).to_be_focused()
    capture(office,"13-approved","Enter",{**request,"result":".ac-request > p:last-child","status":".ac-message"})
    delta=compare(baseline,api()["sessions"],INITIAL)
    assert delta["savedCorrect"]
    out.update(saved=slots(delta["added"]),existingIntact=delta["originalIntact"])
    teacher.bring_to_front()
    teacher.reload()
    expect(teacher.locator(".ac-request")).to_contain_text("已通过")
    expect(teacher.locator(".ac-request")).to_contain_text(NOTE)
    capture(teacher,"14-readback","重新加载教师回执",{**request,"result":".ac-request > p:last-child"})
    out["teacherReadback"]=True


if __name__=="__main__":
    assert __debug__ and out["jarSha256"]==LOCKED
    assert_runtime_fixture_free(JAR)
    expect.set_options(timeout=12000)
    with tempfile.TemporaryDirectory(dir=OUT) as tmp, sync_playwright() as pw:
        copy=shutil.copyfile(JAR,Path(tmp)/JAR.name)
        assert package_digest(copy)==LOCKED
        with test_server(verification_fixture=True,jar=copy) as base:
            browser=pw.chromium.launch(channel="msedge",headless=True)
            out["edge"]=browser.version
            try:
                run(browser,base)
                assert package_digest(JAR)==LOCKED
            except Exception as exc:
                out["aborted"]=str(exc)[:400]
                for i,ctx in enumerate(browser.contexts):
                    ctx.pages[0].screenshot(path=OUT/f"failure{i}.png")
                raise
            finally:
                browser.close()
                write_json(OUT/"keyboard.json",out)

