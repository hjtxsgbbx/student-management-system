"""One isolated local H2 reproduction for the site refresh on a teacher's MOVE draft."""
from hashlib import sha256
import json
from pathlib import Path
import sys
from urllib.parse import urlencode

folder = Path(sys.argv[2]).resolve()
folder.mkdir(exist_ok=False,parents=True)
sys.path.insert(0, str(Path("tools").resolve()))
sys.modules["_wmi"] = None
from local_test_server import test_server
from playwright.sync_api import sync_playwright, expect
from enterprise_ui_test import login

jar = Path(sys.argv[1]).resolve(strict=True)
digest = sha256(jar.read_bytes()).hexdigest()
report = {"sha256":digest}
with test_server(verification_fixture=True, jar=jar) as base, sync_playwright() as pw:
    assert base.startswith("http://127.0.0.1:") and not base.endswith(":8080")
    browser = pw.chromium.launch(channel="msedge")
    def user(name):
        page = browser.new_page(viewport={"width":1366, "height":920})
        page.set_default_timeout(15_000)
        page.goto(base + "/#/login")
        login(page, (name, "123456"))
        return page
    admin, teacher = user("admin01"), user("teacher01")
    def api(method, path, body=None):
        r = admin.request.fetch(base + "/api/" + path, method=method, data=body, headers=admin.evaluate("Store.headers()"))
        assert r.ok, (method, path, r.status)
        return r.json()

    term = api("POST", "campus/terms", dict(title="调课草稿核验", start="2098-01-01", end="2098-12-31"))["termId"]
    course = api("POST", "campus/offerings", dict(termId=term, code="TMP-01", name="调课草稿课程",
                                                teacherId="t_01", credits=2, capacity=12))["courseId"]
    a = dict(courseId=course, roomId="rm_a", date="2098-10-09", start="08:00", end="09:00")
    b = dict(a, date="2098-10-11")
    c = dict(a, date="2098-10-13")
    session = api("POST", "schedule/sessions", dict(kind="CLASS",rows=[a]))["saved"][0]
    api("PUT","academic/policies",dict(termId=term, classId="",version=0,creditLimit=None,allowConflict=False,requireApproval=True))
    def read():
        s = next(s for s in api("GET","schedule")["sessions"] if s["sessionId"] == session)
        return dict(date=s["date"], version=s["version"])
    initial = report["original"] = read()
    query = urlencode(dict(view="apply",schedule="MOVE",**c,sessionId=session,version=initial["version"]))
    teacher.goto(base + "/#/campus/requests?" + query)
    form = teacher.locator('[data-desk="apply"] .ac-form')
    select = form.locator("[name=sessionId]")
    expect(select).to_have_value(session)
    expect(form.locator("[name=date]")).to_have_value(c["date"])
    form.locator("[name=reason]").fill("为原课次申请调课")
    status = teacher.locator(".ac-message")
    def state():
        return dict(message=status.inner_text(), retained=select.input_value() == session,
                    selectedLabel=select.locator("option:checked").inner_text() if select.input_value() else "",
                    target=form.locator("[name=date]").input_value(),reasonRetained=form.locator("[name=reason]").input_value()=="为原课次申请调课")
    report["before"] = state()
    api("PUT", "schedule/sessions/"+session, dict(slot=b,version=initial["version"]))
    updated = report["updated"] = read()
    assert updated["date"] == b["date"] and updated["version"] != initial["version"]
    requests = lambda: len(api("GET","academic")["requests"])
    count = report["requestsBefore"] = requests()
    old_form = form.element_handle()
    teacher.locator(".ac-refresh").click()
    old_form.wait_for_element_state("hidden")
    expect(form).to_be_visible()
    expect(status).not_to_have_text("正在读取…")
    updated_state = report["after"] = state()
    button = form.get_by_role("button", name="提交申请", exact=True)
    assert not updated_state["retained"] and updated_state["target"] == c["date"] and updated_state["reasonRetained"]
    expect(select).to_be_focused()
    expect(status).to_have_attribute("role","alert")
    sent_bodies = []
    teacher.on("request",lambda req: sent_bodies.append(req.post_data_json)
               if req.method == "POST" and req.url.endswith("/academic/requests") else None)
    teacher.screenshot(path=folder/"reselect.png",animations="disabled")
    button.click()
    expect(select).to_be_focused()
    report["requestsAfter"] = requests()
    report["unchangedSchedule"] = read() == updated
    report["acceptedWithoutReselection"] = report["requestsAfter"] != count
    assert not sent_bodies and not report["acceptedWithoutReselection"] and report["unchangedSchedule"]
    select.select_option(session)
    expect(select.locator("option:checked")).to_contain_text(b["date"])
    with teacher.expect_response("**/academic/requests") as sent:
        button.click()
    assert sent.value.ok and len(sent_bodies)==1
    payload=sent_bodies[0]
    assert payload["sessionId"] == session and payload["sessionVersion"] == updated["version"]
    assert payload["kind"]=="MOVE" and payload["slot"]["date"] == c["date"]
    after=api("GET","academic")["requests"]
    assert len(after)==count+1 and after[0]["kind"]=="MOVE" and read()==updated
    expect(teacher.locator(".ac-request").filter(has_text="为原课次申请调课")).to_contain_text("待教务审核")
    report["confirmed"] = dict(status=sent.value.status,requests=len(after),postCount=len(sent_bodies),
        version=payload["sessionVersion"],target=payload["slot"]["date"],kind=payload["kind"],pending=True,unchangedSchedule=True)
    browser.close()
result = json.dumps(report, ensure_ascii=False, indent=2)+"\n"
(folder / ("move-" + digest[:12] + ".json")).write_text(result,encoding="utf-8")
print(result)
