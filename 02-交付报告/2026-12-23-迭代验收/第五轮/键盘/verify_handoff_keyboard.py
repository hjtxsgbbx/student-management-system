"""Run from backend with --jar PATH --out NEW_DIRECTORY. Only uses a fresh H2 fixture."""
import argparse
import json
import sys
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path

# Resolve the test helpers from the backend working directory, even for an archived script.
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path("tools").resolve()))

from local_test_server import assert_runtime_fixture_free, test_server  # noqa: E402
from page_evidence import package_digest  # noqa: E402
from playwright.sync_api import expect, sync_playwright  # noqa: E402
from schedule_ui_test import button, login, visit  # noqa: E402

NOTICE = "课表或授课范围已更新，请核对最新安排。"
DISCLAIMER = "清单未认证来源，请与授课教师核对后再确认导入。"


def seed(api):
    term = api("POST", "campus/terms", dict(
        title="三周交接验证", start="2097-01-01", end="2097-12-31"))["termId"]

    def course(code, name):
        return api("POST", "campus/offerings", dict(
            termId=term, code=code, name=name, teacherId="t_01", credits=2, capacity=12))["courseId"]

    target = course("HO-01", "分周交接课")
    other = course("HO-02", "交接占用课")

    def slot(course_id, day, start, end):
        return dict(courseId=course_id, roomId="rm_a", date="2097-10-" + day, start=start, end=end)

    api("POST", "schedule/sessions", dict(kind="CLASS", rows=[
        slot(other, "04", "06:00", "10:30"), slot(other, "11", "09:00", "13:30")]))
    api("PUT", "academic/policies", dict(termId=term, classId="", version=0, creditLimit=None,
                                        allowConflict=False, requireApproval=True))
    schedule = api("GET", "schedule")
    opening = next(c for c in schedule["courses"] if c["courseId"] == target)
    rows = [slot(target, "04", "10:30", "12:00"), slot(target, "11", "07:30", "09:00"),
            slot(target, "18", "09:00", "10:30")]
    return opening, rows, schedule["sessions"]


def ax_snapshot(page, focus_name, status_text, rows=(), teacher=None):
    """Read the engine's accessibility tree, retaining only evidence for this interaction."""
    session = page.context.new_cdp_session(page)
    try:
        raw = session.send("Accessibility.getFullAXTree")["nodes"]
    finally:
        session.detach()
    index = {n["nodeId"]: n for n in raw}

    def role(node):
        return node.get("role", {}).get("value")

    def name(node):
        return node.get("name", {}).get("value", "")

    def prop(node, key):
        return next((p["value"].get("value") for p in node.get("properties", [])
                     if p["name"] == key), None)

    def descendants(node):
        for child in node.get("childIds", []):
            yield index[child]
            yield from descendants(index[child])

    def text(node):
        return " ".join(name(n) for n in descendants(node) if role(n) == "StaticText" and not n["ignored"])

    exposed = [n for n in raw if not n["ignored"]]
    status, = [n for n in exposed if role(n) == "status" and status_text in text(n)]
    assert prop(status, "live") == "polite", status
    focused, = [n for n in exposed if prop(n, "focused") and role(n) in ("button", "textbox", "status")]
    if focus_name is None:
        assert focused == status, focused
    else:
        assert name(focused) == focus_name, name(focused)
    snapshot = dict(focused=dict(role=role(focused), name=name(focused)),
                    feedback=dict(role=role(status), live=prop(status, "live"), text=text(status)))
    if not rows:
        return snapshot
    listing, = [n for n in exposed if role(n) == "list" and name(n) == "教务逐周核对"]
    items = [text(n) for n in descendants(listing) if role(n) == "listitem" and not n["ignored"]]
    assert len(items) == len(rows) == 3, items
    for i, (item, row) in enumerate(zip(items, rows), 1):
        for expected in (f"第 {i} 周", row["date"], row["start"] + "–" + row["end"], "明德楼 302"):
            assert expected in item, (item, expected)
    snapshot.update(listName=name(listing), listItems=items)
    if teacher:
        assert "分周交接课" in text(status) and teacher in text(status)
        assert DISCLAIMER in text(status)
    else:
        assert prop(focused, "readonly") is True
        snapshot["focused"]["readonly"] = True
    return snapshot


def inject_notice(page):
    # Exercise the real toast, stylesheet and timer. Use foreground mode to refresh the display
    # before each key without waiting for the application's background queue.
    page.evaluate("message => toast(message, false, false)", NOTICE)
    notice = page.locator("#toast-host .toast")
    expect(notice).to_have_text(NOTICE)
    expect(notice).to_be_visible()


def record_focus(page, control, report, control_name, keys, screenshot=None, with_notice=False):
    expect(control).to_be_focused()
    expect(control).to_be_in_viewport(ratio=1)
    metrics = control.evaluate("""el => {
        const r = el.getBoundingClientRect(), style = getComputedStyle(el)
        // Pointer events are disabled on the toast. Measure intersections with its actual box.
        const notice = document.querySelector('#toast-host .toast')
        const box = notice?.getBoundingClientRect()
        const body = el.closest('.body')
        const top = Math.max(0,body.getBoundingClientRect().top + body.clientTop)
        const bottom = Math.min(innerHeight,body.getBoundingClientRect().top + body.clientTop + body.clientHeight)
        const ring = Math.max(0,parseFloat(style.outlineWidth)+parseFloat(style.outlineOffset))
        function overlap(pad) {
            if (!box) return null
            const w = Math.min(r.right+pad,box.right)-Math.max(r.left-pad,box.left)
            const h = Math.min(r.bottom+pad,box.bottom)-Math.max(r.top-pad,box.top)
            return Math.max(0,w)*Math.max(0,h)
        }
        return {x:r.x, y:r.y, width:r.width, height:r.height, focusVisible:el.matches(':focus-visible'),
            outline:[style.outlineWidth, style.outlineStyle, style.outlineColor].join(" "),
            centerHit:el.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2)),
            offsetFromViewportCenterY:r.y+r.height/2-innerHeight/2,
            scrollArea:{top,bottom,offsetFromCenterY:r.y+r.height/2-(top+bottom)/2},
            notice:notice && {text:notice.textContent,x:box.x,y:box.y,width:box.width,height:box.height,
                overlapArea:overlap(0),overlapIncludingOutline:overlap(ring)},
            noPageOverflow:document.documentElement.scrollWidth <= innerWidth}
    }""")
    entry = dict(keys=keys, focus=control_name, viewport=page.viewport_size, metrics=metrics)
    report["steps"].append(entry)
    if screenshot:
        page.screenshot(path=screenshot, animations="disabled")
        entry["screenshot"] = screenshot.name
    assert metrics["centerHit"] and metrics["focusVisible"] and metrics["noPageOverflow"], entry
    assert metrics["width"] >= 24 and metrics["height"] >= 24, entry
    if with_notice:
        notice = metrics["notice"]
        area = metrics["scrollArea"]
        assert area["top"] <= metrics["y"] and metrics["y"] + metrics["height"] <= area["bottom"], entry
        assert notice and notice["text"] == NOTICE, entry
        assert notice["width"] > 0 and notice["height"] > 0, notice
        assert notice["overlapArea"] == notice["overlapIncludingOutline"] == 0, entry
        expect(page.locator("#toast-host .toast")).to_be_in_viewport(ratio=1, timeout=750)
    return metrics


def preview_geometry(form):
    """Measure the rendered content without scrolling, re-focusing or resizing."""
    review = form.locator("[data-preview]")
    expect(review).to_have_attribute("tabindex", "-1")
    assert review.evaluate("""el => Boolean(el.compareDocumentPosition(
        el.closest('form').querySelector('button[value=save]')) & Node.DOCUMENT_POSITION_FOLLOWING)""")
    weeks = review.get_by_role("list", name="教务逐周核对").get_by_role("listitem")
    expect(weeks).to_have_count(3)
    targets = [("整段预览", review), *((f"第 {i+1} 周", weeks.nth(i)) for i in range(3)),
               ("来源提醒", review.get_by_text(DISCLAIMER, exact=True))]
    boxes = {}
    for label, item in targets:
        expect(item).to_be_in_viewport(ratio=1)
        boxes[label] = item.evaluate("""el => {
            const r = el.getBoundingClientRect()
            const p = [0.1,0.5,0.9]
            return {x:r.x,y:r.y,width:r.width,height:r.height,
                allNinePointsHit:p.every(x=>p.every(y=>el.contains(
                    document.elementFromPoint(r.x+x*r.width,r.y+y*r.height)))),
                fits:el.scrollWidth<=el.clientWidth+1 && el.scrollHeight<=el.clientHeight+1}
        }""")
        assert boxes[label]["allNinePointsHit"] and boxes[label]["fits"], boxes
    return boxes


def submit(page, expected):
    with page.expect_response("**/api/schedule/sessions") as response:
        page.keyboard.press("Enter")
    assert response.value.ok and response.value.request.post_data_json == expected
    return response.value.json()


def verify(browser, base, out, report):
    errors = []

    def signed_in(account):
        page = browser.new_page(viewport=dict(width=1366, height=870), reduced_motion="reduce")
        page.set_default_timeout(10000)
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.goto(base + "/#/login")
        login(page, (account, "123456"))
        return page

    office = signed_in("admin01")
    teacher = signed_in("teacher01")

    def api(method, path, data=None):
        reply = office.request.fetch(base + "/api/" + path, method=method, data=data,
                                     headers=office.evaluate("Store.headers()"))
        assert reply.ok, (path, reply.status)
        return reply.json()

    opening, rows, baseline = seed(api)
    origin = dict(courseId=opening["courseId"], revision=opening["revision"])
    preview = dict(kind="CLASS", rows=rows, preview=True, handoff=origin)
    posts = []

    def track_sessions(request):
        if request.method == "POST" and request.url == base + "/api/schedule/sessions":
            posts.append(request.post_data_json)

    teacher.on("request", track_sessions)
    office.on("request", track_sessions)
    visit(teacher, base, "timetable")
    button(teacher, "新增安排").click()
    editor = teacher.locator(".sc-editor")
    editor.locator("[name=courseId]").select_option(origin["courseId"])
    editor.locator("[name=roomId]").select_option("rm_a")
    editor.locator("[name=date]").fill(rows[0]["date"])
    teacher.set_viewport_size(dict(width=320, height=820))
    weeks = editor.locator("[name=weeks]")
    weeks.fill("3")
    expect(weeks).to_be_focused()
    teacher.keyboard.press("Tab")
    record_focus(teacher, button(editor, "查找可用时段"), report, "查找可用时段", "Tab")
    teacher.keyboard.press("Enter")
    apply = button(editor, "采用分周方案")
    expect(apply).to_be_visible()
    teacher.keyboard.press("Tab")
    record_focus(teacher, apply, report, "采用分周方案", "Enter → Tab")
    teacher.keyboard.press("Enter")
    record_focus(teacher, button(editor, "撤销回填"), report, "撤销回填", "Enter")
    expect(button(editor, "保存安排")).to_be_disabled()
    inject_notice(teacher)
    teacher.keyboard.press("Tab")
    generate = button(editor, "生成教务清单")
    centered = record_focus(teacher, generate, report, "生成教务清单", "Tab", out / "01-generate.png", with_notice=True)
    assert abs(centered["scrollArea"]["offsetFromCenterY"]) <= 2, centered
    inject_notice(teacher)
    result = submit(teacher, preview)
    assert not result["saved"] and result["approvalRows"] == [1, 2, 3]
    record_focus(teacher, button(editor, "复制清单"), report, "复制清单", "Enter", out / "02-copy.png", with_notice=True)
    # Simulate denial on this page only. Do not read or alter the operating system clipboard.
    teacher.evaluate("""() => {
        Object.defineProperty(navigator, 'clipboard', { configurable:true,
            value:{writeText:async () => { throw new DOMException('denied', 'NotAllowedError') }}})
    }""")
    inject_notice(teacher)
    teacher.keyboard.press("Enter")
    handoff = editor.locator("[data-handoff]")
    expect(handoff.get_by_role("status")).to_contain_text("已选中原文")
    output = handoff.get_by_role("textbox", name="教务清单原文")
    record_focus(teacher, output, report, "教务清单原文", "Enter", out / "03-selected.png", with_notice=True)
    raw = output.evaluate("e => e.value.slice(e.selectionStart,e.selectionEnd)")
    assert raw == output.input_value()
    slots = [{k: v for k, v in r.items() if k != "courseId"} for r in rows]
    assert json.loads(raw) == dict(format="folio.schedule.1", **origin, weeks=3, slots=slots)
    assert api("GET", "schedule")["sessions"] == baseline
    report.update(selectedCharacters=len(raw), teacherUnchanged=True,
                  teacherAX=ax_snapshot(teacher, "教务清单原文", "已选中原文", rows))

    office.bring_to_front()
    visit(office, base, "timetable")
    summary = office.locator("summary").filter(has_text="批量导入上课安排")
    summary.focus()
    expect(summary).to_be_focused()
    office.keyboard.press("Enter")
    office.keyboard.press("Tab")
    form = office.locator("[data-batch]")
    field = form.get_by_role("textbox", name="批量安排")
    check = button(form, "检查冲突")
    confirm = button(form, "确认导入")
    record_focus(office, field, report, "批量安排", "Enter → Tab")
    office.keyboard.insert_text(raw)
    expect(field).to_have_value(raw)
    expect(confirm).to_be_disabled()
    office.keyboard.press("Control+End")
    office.keyboard.press("Backspace")
    expect(field).to_have_value(raw[:-1])
    office.keyboard.press("Tab")
    expect(check).to_be_focused()
    office.keyboard.press("Enter")
    expect(form.get_by_role("status")).to_contain_text("清单格式不完整")
    expect(confirm).to_be_disabled()
    record_focus(office, field, report, "批量安排", "输入原文 → Ctrl+End → Backspace → Tab → Enter", out / "04-incomplete.png")
    report["invalidAX"] = ax_snapshot(office, "批量安排", "清单格式不完整")
    assert posts == [preview] and api("GET", "schedule")["sessions"] == baseline
    report["invalidUnchanged"] = True
    office.keyboard.press("Control+a")
    office.keyboard.insert_text(raw)
    expect(field).to_have_value(raw)
    expect(form.locator("[data-preview]")).to_be_empty()
    expect(confirm).to_be_disabled()
    office.keyboard.press("Tab")
    expect(check).to_be_focused()
    checked = submit(office, preview)
    assert not checked["saved"] and not checked["conflicts"]
    expect(confirm).to_be_enabled()
    review = form.locator("[data-preview]")
    record_focus(office, review, report, "逐周预览", "Ctrl+A → 输入原文 → Tab → Enter", out / "05-review.png")
    report["previewBeforeTab"] = preview_geometry(form)
    report["previewAX"] = ax_snapshot(office, None, "已核对 3 场", rows, opening["teacher"])
    office.keyboard.press("Tab")
    record_focus(office, confirm, report, "确认导入", "Tab", out / "06-confirm.png")
    report["officeAX"] = ax_snapshot(office, "确认导入", "已核对 3 场", rows, opening["teacher"])
    report["previewAfterTab"] = preview_geometry(form)
    assert posts == [preview, preview] and api("GET", "schedule")["sessions"] == baseline
    report["beforeConfirmUnchanged"] = True
    save = dict(preview, preview=False)
    result = submit(office, save)
    assert posts == [preview, preview, save]
    report["sessionPostsPreviewFlags"] = [p["preview"] for p in posts]
    assert len(set(result["saved"])) == 3
    expect(office.locator("#toast-host")).to_contain_text("已导入 3 场安排")
    after = api("GET", "schedule")["sessions"]
    created = sorted((s for s in after if s["courseId"] == origin["courseId"]), key=lambda s: s["date"])
    assert len(after) == len(baseline) + 3 and len(created) == 3
    assert [s for s in after if s["courseId"] != origin["courseId"]] == baseline
    assert set(result["saved"]) == {s["sessionId"] for s in created}
    for actual, expected in zip(created, rows):
        assert actual["kind"] == "CLASS"
        assert all((actual[k][:5] if k in ("start", "end") else actual[k]) == v for k, v in expected.items())
    assert not errors, errors
    report["confirmed"] = dict(key="Enter", feedback="已导入 3 场安排", readBack=slots, pageErrors=errors)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jar", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if not __debug__:
        parser.error("请启用断言，去掉 -O。")
    jar = args.jar.resolve(strict=True)
    assert_runtime_fixture_free(jar)
    digest = package_digest(jar)
    out = args.out
    out.mkdir(exist_ok=False, parents=True)
    report = dict(
        jarSHA256=digest, playwright=version("playwright"), steps=[],
        scope="Edge 无头浏览器，Playwright 自动按键，CDP 可访问性树。无真人参与，未运行读屏软件。",
        transfer="仅教师页面模拟写入剪贴板被拒，教务用 keyboard.insert_text 插入教师选中的文本。未读写系统剪贴板。",
        notification="教师三次按键前主动调用本地页面自带的 toast 函数，复用更新提示原文。未等待真实推送。",
        preview="教务检查成功后，脚本未滚动页面或设置焦点。记录预览与确认按钮间的一次 Tab 切换。",
    )
    with test_server(verification_fixture=True, jar=jar) as base, sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge")
        try:
            report["edge"] = browser.version
            verify(browser, base, out, report)
        except Exception:
            report["result"] = "FAIL"
            (out / "partial.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            raise
        finally:
            browser.close()
    assert package_digest(jar) == digest
    report.update(checkedUTC=datetime.now(timezone.utc).isoformat(timespec="seconds"), result="PASS")
    (out / "keyboard.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("PASS", digest, out)


if __name__ == "__main__":
    main()
