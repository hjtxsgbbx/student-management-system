"""从 backend 运行 python -B -X utf8 <脚本目录>/keys9.py --jar JAR --out NEW_DIR [--sha256 HASH]。

隔离的教学样本，Edge 320×820。键盘送审、驳回、抢占后重提及审批。
"""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import sys
import tempfile
from urllib.parse import parse_qs, urlsplit

sys.modules["_wmi"] = None
sys.dont_write_bytecode = True
TOOLS = Path("tools").resolve(strict=True)
sys.path.insert(0, str(TOOLS))

from local_test_server import FIXTURE, assert_runtime_fixture_free, test_server
from page_evidence import package_digest
from playwright.sync_api import expect, sync_playwright
from schedule_ui_test import button, visit
from weekly_trial import ROOM, compare, slots


VIEW = dict(width=320, height=820)
COURSE = "JavaWeb 应用开发"
REASON = "三周实验室分时开放，请按每周可用时段补课"
NOTE = "已核对三周实验室开放时间，同意补课"
REJECT = "第三周 09:00 已有安排，请保留前两周，调整第三周。"
AMENDED = "按驳回意见保留前两周，第三周已重新核对。"
DAYS = ["2027-01-12", "2027-01-19", "2027-01-26"]


def row(week, start, end, course="crs_01"):
    return dict(courseId=course, roomId="rm_a", date=DAYS[week - 1], start=start, end=end)


BLOCKS = [row(1, "06:00", "10:30", "crs_02"), row(2, "09:00", "13:30", "crs_02")]
LATE = [row(3, "09:00", "10:30", "crs_02"), row(3, "07:30", "09:00", "crs_02")]
INITIAL = [row(1, "10:30", "12:00"), row(2, "07:30", "09:00"), row(3, "09:00", "10:30")]
FIRST = INITIAL[:2] + [row(3, "07:30", "09:00")]
FINAL = INITIAL[:2] + [row(3, "10:30", "12:00")]
ZONE = "[data-retry-weekly]"
TRIGGER = ZONE + " button"
HEADING = ZONE + " h3"
MEMO = ZONE + " textarea"
SUBMIT = ZONE + " [type=submit]"
STATUS = ZONE + " [role=status]"
LINK = ZONE + " a"
MESSAGE = ".ac-message"
REVIEW = {
    "note": ".ac-request [name=note]",
    "reject": ".ac-request [value=REJECT]",
    "approve": ".ac-request [value=APPROVE]",
}
PREVIEW = {f"week{i}": f"[data-retry-preview] li:nth-child({i})" for i in (1, 2, 3)}
WEEKS = {f"week{i}": f"[data-weekly-request] li:nth-child({i})" for i in (1, 2, 3)}
PANEL = {**PREVIEW, "heading": HEADING, "memo": MEMO, "submit": SUBMIT, "cancel": ZONE + " form [type=button]"}
ALL_REQUESTS = '.ac-content a[href="#/campus/requests?view=inbox"]'
TARGET_MIN = 24
INPUTS = {"copy": "[data-handoff] button", "reason": "[data-online] textarea", "send": "[data-online] button"}


# Read-only inspection. Measure toasts separately because they allow pointer events through.
MEASURE = """selectors => {
    const body = document.querySelector('.body'), bb = body.getBoundingClientRect()
    const left = Math.max(0, bb.left + body.clientLeft), top = Math.max(0, bb.top + body.clientTop)
    const right = Math.min(innerWidth, bb.left + body.clientLeft + body.clientWidth)
    const bottom = Math.min(innerHeight, bb.top + body.clientTop + body.clientHeight)
    const box = el => {
        const {x,y,width,height,right,bottom} = el.getBoundingClientRect()
        return {x,y,width,height,right,bottom}
    }
    const notices = [...document.querySelectorAll('#toast-host .toast')].map(el =>
        ({...box(el),text:el.textContent,opacity:getComputedStyle(el).opacity}))
    const targets = {}
    for (const [name, selector] of Object.entries(selectors)) {
        const el = document.querySelector(selector)
        if (!el) throw new Error('no match: ' + selector)
        const r = box(el), style = getComputedStyle(el)
        const ring = Math.max(0, parseFloat(style.outlineWidth)+parseFloat(style.outlineOffset))
        const inside = pad => r.x-pad >= left && r.y-pad >= top && r.right+pad <= right && r.bottom+pad <= bottom
        const overlap = pad => notices.reduce((area,n) => area +
            Math.max(0, Math.min(r.right+pad,n.right)-Math.max(r.x-pad,n.x)) *
            Math.max(0, Math.min(r.bottom+pad,n.bottom)-Math.max(r.y-pad,n.y)),0)
        const p = [.1,.5,.9]
        const hits = p.every(x => p.every(y => el.contains(document.elementFromPoint(r.x+x*r.width,r.y+y*r.height))))
        const fits = el.scrollWidth <= el.clientWidth+1 && el.scrollHeight <= el.clientHeight+1
        const text = el.tagName==='SELECT' ? el.selectedOptions[0].text :
            el.tagName==='TEXTAREA' ? el.value.length + ' chars' : (el.value && el.tagName==='INPUT' ? el.value : el.innerText)
        const interactive = el.matches('button, a[href], input:not([type=hidden]), select, textarea, [role=button], [role=link]')
        targets[name] = {...r, text, interactive, tag:el.tagName, focused:el===document.activeElement, focusVisible:el.matches(':focus-visible'),
            outline:style.outline, outlineOffset:style.outlineOffset, controlInBody:inside(0), outlineInBody:inside(ring),
            toastOverlapPx2:overlap(0), toastWithOutlinePx2:overlap(ring), nineHits:hits,
            contentFits:fits, available:inside(0) && hits && !overlap(0), scrollHeight:el.scrollHeight, clientHeight:el.clientHeight}
    }
    return {viewport:[innerWidth,innerHeight], area:{left,top,right,bottom,scrollTop:body.scrollTop},
        horizontalOverflow:Math.max(document.documentElement.scrollWidth-innerWidth,body.scrollWidth-body.clientWidth),
        notices,targets}
}"""


def tab_to(page, target):
    for count in range(100):
        if target.evaluate("el => el === document.activeElement"):
            return count
        page.keyboard.press("Tab")
    raise AssertionError(f"100 Tab 后未到达 {target}")


def select(page, control, value):
    expect(control).to_be_focused()
    if control.input_value() == value:
        return "默认值"
    index = control.evaluate("(e,v)=>[...e.options].findIndex(o=>o.value===v)", value)
    assert index >= 0
    keys = ["Space", "Home"] + ["ArrowDown"] * index + ["Enter"]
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
    tree = {n["nodeId"]: n for n in nodes}

    def text(n):
        if n["role"]["value"] == "StaticText":
            return n["name"]["value"]
        return " ".join(filter(None, (text(tree[i]) for i in n.get("childIds", []) if i in tree)))

    items = []
    for n in nodes:
        if n["ignored"]:
            continue
        role = n["role"]["value"]
        name = n.get("name", {}).get("value", "")
        props = {
            p["name"]: p["value"].get("value")
            for p in n.get("properties", [])
            if p["name"] in ("focused", "live", "required")
        }
        if role in ("status", "alert") and text(n):
            items.append(dict(role=role, text=text(n)[:150], **props))
        elif name in ("逐周安排", "重新送审的逐周安排") and role == "list":
            items.append(dict(role=role, name=name, text=text(n)))
        elif props.get("focused") and role != "RootWebArea":
            items.append(dict(role=role, name=name, **props))
    return items


def run(browser, base, out, folder):
    def capture(page, name, keys, focus, selectors, required=()):
        # Measure immediately, before a live notification can expire or further keyboard input can move the form.
        if page is teacher and "requestId=" in page.url:
            selectors = {**selectors, "allRequests": ALL_REQUESTS}
        if page is office:
            selectors = {**selectors, "refresh": ".ac-refresh"}
            if "source" not in selectors and name in ("18-approve-note", "19-approve", "20-approved"):
                selectors["source"] = "a[data-retry-source]"
        rec = page.evaluate(MEASURE, selectors)
        active = page.evaluate(
            "() => document.activeElement.tagName + '.' + document.activeElement.className"
        )
        rec.update(shot=name + ".png", keys=keys, expected=focus, active=active, ax=ax(page))
        out["steps"].append(rec)
        page.screenshot(path=folder / rec["shot"])
        assert rec["viewport"] == [320, 820] and rec["horizontalOverflow"] <= 0, name
        target = rec["targets"][focus]
        errors = []
        for key, control in rec["targets"].items():
            if not control["interactive"]:
                assert key in {*WEEKS, "heading", "alert", "message", "error"}, (name, key, control["tag"])
                continue
            width, height = control["width"], control["height"]
            if min(width, height) < TARGET_MIN:
                errors.append(f"{key} target {width:.2f}×{height:.2f} below {TARGET_MIN}×{TARGET_MIN} CSS px")
            if key in ("memo", "submit", "cancel") and control["toastOverlapPx2"]:
                errors.append(f"{key} covered by notice ({control['toastOverlapPx2']:.1f} CSS px²)")
        if not target["focused"]:
            errors.append("focus lost")
        if not target["focusVisible"]:
            errors.append("no :focus-visible")
        if not target["outlineInBody"] or target["toastWithOutlinePx2"]:
            errors.append("focus outline clipped or overlapped")
        if not any(n.get("focused") for n in rec["ax"]):
            errors.append("no AX focus")
        for key in (focus, *required):
            if not rec["targets"][key]["available"]:
                errors.append(key + " outside client area or obscured")
        print(name, active, target["text"][:35], errors or "OK", flush=True)
        rec["issues"] = errors
        if errors:
            out["issues"].append([name, errors])
        return rec

    def login(user):
        page = browser.new_page(viewport=VIEW, locale="zh-CN", timezone_id="Asia/Shanghai")
        page.set_default_timeout(15000)
        page.on("pageerror", lambda exc: out["errors"].append(str(exc)))

        def failed(req):
            path = urlsplit(req.url).path
            # Reload closes this page's long-lived event stream.
            if (req.method, path, req.failure) == ("GET", "/api/live", "net::ERR_ABORTED"):
                out.setdefault("closedStreams", []).append([user, path, req.failure])
            else:
                out["errors"].append([path, req.failure])

        page.on("requestfailed", failed)

        def response(resp):
            path = urlsplit(resp.url).path
            if resp.request.method == "POST" and path.startswith(("/api/academic", "/api/schedule")):
                out["posts"].append(
                    dict(role=user, path=path, status=resp.status, payload=resp.request.post_data_json)
                )
            if resp.status >= 400 and resp.status != 409:
                out["errors"].append([path, resp.status])

        page.on("response", response)
        page.goto(base + "/#/login")
        tab_to(page, page.locator("#loginName"))
        page.keyboard.type(user)
        page.keyboard.press("Tab")
        expect(page.locator("#password")).to_be_focused()
        page.keyboard.type("123456")
        with page.expect_response("**/api/me"):
            page.keyboard.press("Enter")
        expect(page.locator(".rail")).to_be_visible()
        return page

    office = login("admin01")

    def api(method="GET", path="schedule", data=None, page=office):
        resp = page.request.fetch(
            base + "/api/" + path, method=method, data=data, headers=page.evaluate("Store.headers()")
        )
        assert resp.ok, (resp.status, path)
        return resp.json()

    def insert(rows, baseline):
        api("POST", "schedule/sessions", dict(kind="CLASS", rows=rows))
        after = api()["sessions"]
        assert compare(baseline, after, rows)["savedCorrect"]
        return after

    def inbox(stage, expected, page=office):
        result = api(path="academic?page=1", page=page)
        records = result["requests"]
        assert len(expected) == len(records) == result["page"]["total"]
        for rid, (state, reason, note, rows) in expected.items():
            (r,) = [rec for rec in records if rec["request_id"] == rid]
            assert (r["status"], r["reason"], r.get("decision")) == (state, reason, note)
            assert r["actor_id"] == "t_01" and r["actor_role"] == "TEACHER" and r["course_id"] == "crs_01"
            assert slots([dict(s, courseId="crs_01") for s in r["weeklySlots"]]) == rows
        assert api()["sessions"] == baseline, stage
        out["checks"].append(dict(stage=stage, count=len(baseline), records=records))
        return records

    def verify_visible(page, state, reason, expected, note=None):
        card = page.locator(".ac-request")
        for word in [COURSE, "李明", state, reason] + ([note] if note else []):
            expect(card).to_contain_text(word)
        verify_plan(card.locator("[data-weekly-request] li"), expected)

    def verify_plan(lines, expected):
        expect(lines).to_have_count(3)
        for i, slot in enumerate(expected):
            for word in (f"第 {i + 1} 周", slot["date"], slot["start"] + "–" + slot["end"], ROOM):
                expect(lines.nth(i)).to_contain_text(word)

    def enter_post(page, path, status):
        with page.expect_response("**/api/academic/requests" + path) as result:
            page.keyboard.press("Enter")
        response = result.value
        assert response.status == status, (response.status, response.text()[:160])
        return response.request.post_data_json, response.json()

    def decide(rid, action, note, status, outcome=None):
        body, response = enter_post(office, "/" + rid + "/decision", status)
        assert body == dict(action=action, version=1, note=note)
        if status == 409:
            assert [c["row"] for c in response["conflicts"]] == [3]
            out["blockedApproval"] = response
        else:
            assert response["status"] == outcome
        expect(office.locator(MESSAGE)).to_be_focused()

    initial = api()["sessions"]
    assert not any(s["date"] in DAYS for s in initial)
    baseline = insert(BLOCKS, initial)
    api(
        "PUT",
        "academic/policies",
        dict(
            termId="term_autumn",
            classId="",
            version=0,
            creditLimit=None,
            allowConflict=False,
            requireApproval=True,
        ),
    )
    inbox("empty", {})
    teacher = login("teacher01")
    visit(teacher, base, "timetable")
    press = teacher.keyboard.press
    editor = teacher.locator(".sc-editor")
    entry = tab_to(teacher, button(teacher, "新增安排"))
    press("Enter")

    def field(name):
        return editor.locator(f"[name={name}]")

    first_tab = tab_to(teacher, field("courseId"))
    course = select(teacher, field("courseId"), "crs_01")
    press("Tab")
    room = select(teacher, field("roomId"), "rm_a")
    press("Tab")
    expect(field("date")).to_be_focused()
    teacher.keyboard.type("20270112")
    expect(field("date")).to_have_value(DAYS[0])
    expect(field("start")).to_have_value("09:00")
    expect(field("end")).to_have_value("10:30")
    n = tab_to(teacher, field("weeks"))
    press("Control+a")
    press("3")
    out["prepareKeys"] = (
        f"课表 Tab×{entry} Enter Tab×{first_tab} {course} Tab {room} Tab 20270112 Tab×{n} Ctrl+A 3"
    )
    for label in ("查找可用时段", "采用分周方案", "生成教务清单"):
        if label == "生成教务清单":
            expect(button(editor, "撤销回填")).to_be_focused()
        expect(button(editor, label)).to_be_visible()
        press("Tab")
        expect(button(editor, label)).to_be_focused()
        press("Enter")
    expect(button(editor, "复制清单")).to_be_focused()
    press("Tab")
    expect(teacher.locator(INPUTS["reason"])).to_be_focused()
    teacher.keyboard.insert_text(REASON)
    press("Tab")
    capture(teacher, "01-submit", "Tab Enter × 3 → Tab insert_text Tab", "send", INPUTS)
    body, sent = enter_post(teacher, "", 200)
    assert sent["status"] == "OFFICE" and body["weeklyStarts"] == [630, 450, 540] and not body.get("retryOf")
    rid = sent["id"]
    expect(teacher.locator("[data-online] a")).to_be_focused()
    capture(teacher, "02-receipt", "Enter", "link", {"link": "[data-online] a"})
    pending = {rid: ("OFFICE", REASON, None, INITIAL)}
    inbox("pending", pending)

    office.bring_to_front()
    office.goto(base + "/#/campus/requests?view=inbox")
    verify_visible(office, "待教务审核", REASON, INITIAL)
    note = office.locator(REVIEW["note"])
    tabs = tab_to(office, note)
    office.keyboard.insert_text(NOTE)
    capture(office, "03-note", f"教务审核页 Tab × {tabs} → insert_text", "note", {**WEEKS, **REVIEW})
    office.keyboard.press("Tab")
    expect(office.locator(REVIEW["reject"])).to_be_focused()
    office.keyboard.press("Tab")
    capture(office, "04-approve", "Tab Tab", "approve", {**WEEKS, **REVIEW})
    baseline = insert([LATE[0]], baseline)
    decide(rid, "APPROVE", NOTE, 409)
    alert = office.locator(".ac-message[role=alert]")
    expect(alert).to_contain_text(DAYS[2])
    expect(note).to_have_value(NOTE)
    capture(office, "05-approval-blocked", "Enter", "alert", {"alert": MESSAGE, **REVIEW})
    inbox("approval-conflict", pending)
    n = tab_to(office, note)
    office.keyboard.press("Control+a")
    office.keyboard.insert_text(REJECT)
    expect(note).to_have_value(REJECT)
    capture(office, "06-reject-note", f"Tab × {n} Ctrl+A insert_text", "note", {**WEEKS, **REVIEW})
    office.keyboard.press("Tab")
    capture(office, "07-reject", "Tab", "reject", {**WEEKS, **REVIEW})
    decide(rid, "REJECT", REJECT, 200, "REJECTED")
    verify_visible(office, "已驳回", REASON, INITIAL, REJECT)
    capture(office, "08-rejected", "Enter", "message", {"message": MESSAGE, **WEEKS})
    rejected = {rid: ("REJECTED", REASON, REJECT, INITIAL)}
    inbox("rejected", rejected)
    teacher.bring_to_front()
    expect(teacher.locator("[data-online] a")).to_be_focused()
    press("Enter")
    verify_visible(teacher, "已驳回", REASON, INITIAL, REJECT)
    assert rid in teacher.url
    trigger = button(teacher, "核对后重提")
    n = tab_to(teacher, trigger)
    capture(teacher, "09-check", f"教师回执 Enter → Tab × {n}", "check", {"check": TRIGGER, **WEEKS})

    def recheck(again):
        prefix = 14 if again else 10
        rows = FINAL if again else FIRST
        expect(trigger).to_be_focused()
        press("Enter")
        heading = teacher.locator(HEADING)
        expect(heading).to_be_focused()
        verify_plan(teacher.locator("[data-retry-preview] li"), rows)
        expect(teacher.locator("[data-retry-preview] li").last).to_contain_text("09:00–10:30")
        capture(teacher, f"{prefix}-preview", "Enter", "heading", PANEL, (*PREVIEW, "memo", "submit", "cancel"))
        press("Tab")
        memo = teacher.locator(MEMO)
        expect(memo).to_be_focused()
        expect(memo).to_have_value(AMENDED if again else REASON)
        if not again:
            press("Control+a")
            teacher.keyboard.insert_text(AMENDED)
        expect(memo).to_have_value(AMENDED)
        capture(teacher, f"{prefix + 1}-reason", "Tab" if again else "Tab Ctrl+A insert_text", "memo", PANEL)
        press("Tab")
        expect(button(teacher, "确认重新送审")).to_be_focused()
        capture(teacher, f"{prefix + 2}-submit", "Tab", "submit", PANEL)
        inbox("preview-" + str(prefix), rejected)
        if not again:
            return
        out["draftRestored"] = True

    recheck(False)
    baseline = insert([LATE[1]], baseline)
    body, conflict = enter_post(teacher, "", 409)
    assert body["weeklyStarts"] == [630, 450, 450] and body["reason"] == AMENDED
    if body.get("retryOf") != rid:
        out["issues"].append(["13-retry-blocked", ["missing retryOf"]])
    out["blockedRetry"] = conflict
    assert [c["row"] for c in conflict["conflicts"]] == [3]
    expect(teacher.locator(ZONE)).to_contain_text("空档已变化")
    rec = capture(
        teacher, "13-retry-blocked", "Enter", "check", {"check": TRIGGER, "error": STATUS}, ("error",)
    )
    inbox("retry-conflict", rejected)
    if not rec["targets"]["check"]["focused"]:
        # Record the original failure, continue measuring via Tab and fail at end.
        count = tab_to(teacher, trigger)
        capture(teacher, "13b-recover", f"补救 Tab × {count}", "check", {"check": TRIGGER, "error": STATUS})
    recheck(True)
    body, new = enter_post(teacher, "", 200)
    assert body["reason"] == AMENDED and body["weeklyStarts"] == [630, 450, 630]
    new_id = new["id"]
    assert new_id != rid and new["status"] == "OFFICE"
    if body.get("retryOf") != rid:
        out["issues"].append(["17-resubmitted", ["missing retryOf"]])
    expect(teacher.locator(LINK)).to_be_focused()
    capture(teacher, "17-resubmitted", "Enter", "link", {"link": LINK, "message": STATUS}, ("message",))
    press("Enter")
    verify_visible(teacher, "待教务审核", AMENDED, FINAL)
    assert new_id in teacher.url
    current = {**rejected, new_id: ("OFFICE", AMENDED, None, FINAL)}
    inbox("resubmitted", current)
    office.bring_to_front()
    tabs = tab_to(office, office.locator(".ac-refresh"))
    office.keyboard.press("Enter")
    card = office.locator(".ac-request").filter(has_text=AMENDED)
    expect(card).to_contain_text("待教务审核")
    verify_plan(card.locator("[data-weekly-request] li"), FINAL)
    n = tab_to(office, note)
    office.keyboard.insert_text(NOTE)
    capture(office, "18-approve-note", f"教务 Tab × {tabs} Enter → Tab × {n} insert_text", "note", REVIEW)
    office.keyboard.press("Tab")
    expect(office.locator(REVIEW["reject"])).to_be_focused()
    office.keyboard.press("Tab")
    capture(office, "19-approve", "Tab Tab", "approve", REVIEW)
    decide(new_id, "APPROVE", NOTE, 200, "APPROVED")
    expect(card).to_contain_text("已通过")
    expect(card).to_contain_text(NOTE)
    capture(office, "20-approved", "Enter", "message", {"message": MESSAGE})
    after = api()["sessions"]
    delta = compare(baseline, after, FINAL)
    assert delta["savedCorrect"]
    out.update(saved=slots(delta["added"]), existingIntact=delta["originalIntact"])
    baseline = after
    approved = {**rejected, new_id: ("APPROVED", AMENDED, NOTE, FINAL)}
    for page, role in ((office, "office"), (teacher, "teacher")):
        records = inbox(role + "-approved", approved, page)
        (original,) = [r for r in records if r["request_id"] == rid]
        (revised,) = [r for r in records if r["request_id"] == new_id]
        if revised.get("retryOf") != rid or original.get("retryOf"):
            out["issues"].append([role + "-approved", ["wrong or missing lineage"]])
    teacher.bring_to_front()
    teacher.reload()
    verify_visible(teacher, "已通过", AMENDED, FINAL, NOTE)
    source = teacher.locator("a[data-retry-source]")
    if source.count():
        expect(source).to_have_text("查看原申请")
        fragment = urlsplit(source.get_attribute("href")).fragment
        assert parse_qs(fragment.partition("?")[2]).get("requestId") == [rid]
        n = tab_to(teacher, source)
        capture(
            teacher,
            "21-origin",
            f"教师重载回执 → Tab × {n}",
            "source",
            {"source": "a[data-retry-source]", **WEEKS},
        )
        press("Enter")
        verify_visible(teacher, "已驳回", REASON, INITIAL, REJECT)
        assert rid in teacher.url
        n = tab_to(teacher, trigger)
        capture(teacher, "22-original", f"Enter → Tab × {n}", "check", {"check": TRIGGER, **WEEKS})
        out["linkReadback"] = True
    else:
        out["issues"].append(["21-origin", ["no parent link"]])
    assert [p["status"] for p in out["posts"]] == [200, 200, 200, 409, 200] + [200] * 3 + [409] + [200] * 5
    out.update(rejected=rid, approved=new_id, teacherReadback=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jar", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--sha256", type=str.lower)
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("请启用 Python 断言")
    jar = args.jar.resolve(strict=True)
    digest = package_digest(jar)
    if args.sha256:
        assert digest == args.sha256, "wrong JAR"
    assert_runtime_fixture_free(jar)
    folder = args.out.resolve()
    folder.mkdir(parents=True, exist_ok=False)
    out = dict(
        scope="320×820 CSS px，Edge headless，zh-CN。自动化脚本，无真人、实体手机、软键盘或读屏软件。",
        method="教学隔离 H2，角色分开登录。直达课表及审核路由。按键使用原生 Tab、Enter 等和 insert_text。未主动调用 focus、滚动或修改样式。脚本直接请求用于预置、抢占和状态核验。记录焦点控件在 .body 客户区内、九点命中、浮层遮挡和 AX 焦点。仅在不符合预期时尝试 Tab 补救，此时测试仍失败。",
        targetPolicy="逐帧测量指定交互控件，宽和高均不得小于 24 CSS 像素。标题、消息和逐周文字单列。预览时另核对未聚焦的理由、确认与取消是否可见。未人为等待通知消失。",
        minTargetCssPx=TARGET_MIN,
        jarSha256=digest,
        fixtureSha256=package_digest(FIXTURE),
        scriptSha256=package_digest(Path(__file__)),
        helpers={
            name: package_digest(TOOLS / name)
            for name in ("weekly_trial.py", "page_evidence.py", "local_test_server.py", "schedule_ui_test.py")
        },
        humanAttempts=0,
        checkedUTC=datetime.now(timezone.utc).isoformat(),
        steps=[],
        posts=[],
        checks=[],
        errors=[],
        issues=[],
        passed=False,
        blocks=BLOCKS,
        late=LATE,
        initial=INITIAL,
        first=FIRST,
        final=FINAL,
    )
    expect.set_options(timeout=12000)
    with tempfile.TemporaryDirectory(dir=folder) as tmp, sync_playwright() as pw:
        copy = shutil.copyfile(jar, Path(tmp) / jar.name)
        assert package_digest(copy) == digest
        with test_server(verification_fixture=True, jar=copy) as base:
            browser = pw.chromium.launch(channel="msedge", headless=True)
            out["edge"] = browser.version
            try:
                run(browser, base, out, folder)
                assert package_digest(jar) == package_digest(copy) == digest
                controls = [c for step in out["steps"] for c in step["targets"].values() if c["interactive"]]
                out["measuredTargetInstances"] = len(controls)
                out["minObservedCssPx"] = {key: min(c[key] for c in controls) for key in ("width", "height")}
                assert {"查看全部申请", "查看原申请"} <= {c["text"].strip() for c in controls}
                assert not out["issues"] and not out["errors"], (out["issues"], out["errors"])
                assert min(out["minObservedCssPx"].values()) >= TARGET_MIN
                assert len(out["steps"]) == 22 and out["linkReadback"] and out["draftRestored"]
                out["passed"] = True
                print(
                    "PASS 22 keyboard frames, 2 controlled conflicts, 3 saved sessions, original receipt retained"
                )
            except Exception as exc:
                out["aborted"] = str(exc)[:500]
                for i, ctx in enumerate(browser.contexts):
                    ctx.pages[0].screenshot(path=folder / f"failure{i}.png")
                raise
            finally:
                browser.close()
                (folder / "keys9.json").write_text(
                    json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
                )


if __name__ == "__main__":
    main()
