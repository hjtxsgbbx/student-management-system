"""From backend, run python PATH/verify_handoff_mobile.py --jar JAR --out NEW_DIR."""
import argparse
import json
import sys
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path("tools").resolve()))

from local_test_server import assert_runtime_fixture_free, test_server  # noqa: E402
from page_evidence import package_digest  # noqa: E402
from playwright.sync_api import expect, sync_playwright  # noqa: E402
from schedule_ui_test import button, visit  # noqa: E402

VIEW = dict(width=320, height=820)
NOTICE = "课表或授课范围已更新，请核对最新安排。"
SOURCE = "清单未认证来源，请与授课教师核对后再确认导入。"
ROOM = "明德楼 302"


def seed(api):
    term = api("POST", "campus/terms", dict(
        title="三周交接验证", start="2097-01-01", end="2097-12-31"))["termId"]

    def course(code, name):
        return api("POST", "campus/offerings", dict(
            termId=term, code=code, name=name, teacherId="t_01", credits=2, capacity=12))["courseId"]

    target = course("HO-01", "分周交接课")
    other = course("HO-02", "交接占用课")
    api("PUT", "academic/policies", dict(termId=term, classId="", version=0, creditLimit=None,
                                         allowConflict=False, requireApproval=True))

    def slot(course_id, day, start, end):
        return dict(courseId=course_id, roomId="rm_a", date="2097-10-" + day, start=start, end=end)

    opening = next(c for c in api("GET", "schedule")["courses"] if c["courseId"] == target)
    occupied = [slot(other, "04", "06:00", "10:30"), slot(other, "11", "09:00", "13:30")]
    rows = [slot(target, "04", "10:30", "12:00"), slot(target, "11", "07:30", "09:00"),
            slot(target, "18", "09:00", "10:30")]
    return opening, rows, occupied


def tab_to(page, target):
    for count in range(100):
        if target.evaluate("el => el === document.activeElement"):
            return count
        page.keyboard.press("Tab")
    raise AssertionError(f"100 Tab 后未到达 {target}")


def select(page, field, value):
    expect(field).to_be_focused()
    index = field.evaluate("(el,v) => Array.from(el.options).findIndex(o => o.value === v)", value)
    assert index >= 0
    page.keyboard.press("Home")
    for _ in range(index):
        page.keyboard.press("ArrowDown")
    expect(field).to_have_value(value)
    return f"Home → ArrowDown × {index}" if index else "Home"


def submit(page, payload):
    with page.expect_response("**/api/schedule/sessions") as response:
        page.keyboard.press("Enter")
    assert response.value.ok and response.value.request.post_data_json == payload
    return response.value.json()


def ax_tree(page):
    """Keep exposed focus, status and weekly list subtrees. Omit unrelated records."""
    session = page.context.new_cdp_session(page)
    try:
        raw = session.send("Accessibility.getFullAXTree")["nodes"]
    finally:
        session.detach()
    nodes = {node["nodeId"]: node for node in raw}

    def compact(node):
        props = {p["name"]: p["value"].get("value") for p in node.get("properties", [])
                 if p["name"] in ("focused", "disabled", "readonly", "live", "atomic", "multiline")}
        info = dict(role=node.get("role", {}).get("value"), name=node.get("name", {}).get("value", ""),
                    **props)
        children = [compact(nodes[key]) for key in node.get("childIds", []) if key in nodes]
        if children:
            info["children"] = children
        return info

    exposed = [node for node in raw if not node["ignored"]]
    return [compact(n) for n in exposed if n["role"]["value"] != "RootWebArea" and (
        n["role"]["value"] in ("status", "Date", "InputTime") or
        n["name"]["value"] in ("保存前逐周核对", "教务逐周核对", "批量安排", "教务清单原文", "确认导入") or
        any(p["name"] == "focused" and p["value"]["value"] for p in n.get("properties", [])))]


def ax_text(node):
    if node["role"] == "StaticText":
        return node["name"]
    return " ".join(ax_text(c) for c in node.get("children", []))


def check_tree(tree, focus, rows, teacher=None):
    assert any(n.get("focused") and n["name"] == focus for n in tree), tree
    listing, = [n for n in tree if n["role"] == "list" and n["name"] == "教务逐周核对"]
    items = [ax_text(c) for c in listing["children"] if c["role"] == "listitem"]
    assert len(items) == len(rows) == 3
    for i, (text, row) in enumerate(zip(items, rows), 1):
        for required in (f"第 {i} 周", row["date"], row["start"] + "–" + row["end"], ROOM):
            assert required in text, (text, required)
    if teacher:
        status, = [n for n in tree if n["role"] == "status" and SOURCE in ax_text(n)]
        assert status["live"] == "polite" and teacher in ax_text(status) and "分周交接课" in ax_text(status)
        if not focus:
            assert status["focused"]
    else:
        assert any(n.get("readonly") and n["name"] == "教务清单原文" for n in tree)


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
        targets[name] = {...r, text, focused:el===document.activeElement, focusVisible:el.matches(':focus-visible'),
            outline:style.outline, outlineOffset:style.outlineOffset, controlInBody:inside(0), outlineInBody:inside(ring),
            toastOverlapPx2:overlap(0), toastWithOutlinePx2:overlap(ring), nineHits:hits,
            contentFits:fits, available:inside(0) && hits && !overlap(0), scrollHeight:el.scrollHeight, clientHeight:el.clientHeight}
    }
    return {viewport:[innerWidth,innerHeight], area:{left,top,right,bottom,scrollTop:body.scrollTop},
        horizontalOverflow:Math.max(document.documentElement.scrollWidth-innerWidth,body.scrollWidth-body.clientWidth),
        notices,targets}
}"""


def snapshot(page, report, out, name, keys, selectors, focus, ax=False):
    assert page.viewport_size == VIEW
    metrics = page.evaluate(MEASURE, selectors)
    shot = name + ".png"
    page.screenshot(path=out / shot)
    record = dict(keys=keys, focus=focus, screenshot=shot, **metrics)
    report["steps"].append(record)
    target = metrics["targets"][focus]
    print(name, focus, target["y"], target["bottom"], target["toastOverlapPx2"], flush=True)
    assert metrics["viewport"] == [320, 820] and not metrics["horizontalOverflow"]
    assert target["focused"] and target["focusVisible"], target
    if ax:
        tree = ax_tree(page)
        record["axTree"] = name + ".ax.json"
        write_json(out / record["axTree"], tree)
        return tree


def require_available(report, names=None):
    targets = report["steps"][-1]["targets"]
    for name in (names or targets):
        item = targets[name]
        assert item["available"], (name, item)
        if not name.endswith("框"):
            assert item["contentFits"], (name, item)


def weekly(prefix):
    tags = {"课程教师": prefix + " > strong", "学期周数": prefix + " > p:first-of-type"}
    for week in range(1, 4):
        item = f"{prefix} .weekly-checks li:nth-child({week})"
        tags.update({f"第{week}周": item, f"日期时间{week}": item + " span:first-of-type",
                     f"教室{week}": item + " span:last-of-type"})
    return tags


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def verify(browser, base, out, report):
    errors, posts = [], []

    def signed_in(user):
        page = browser.new_page(viewport=VIEW, locale="zh-CN")
        page.set_default_timeout(10000)
        page.on("pageerror", lambda exc: errors.append(str(exc)))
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

    office = signed_in("admin01")

    def api(method, path, data=None):
        response = office.request.fetch(base + "/api/" + path, method=method, data=data,
                                        headers=office.evaluate("Store.headers()"))
        assert response.ok, (path, response.status)
        return response.json()

    opening, rows, occupied = seed(api)
    origin = dict(courseId=opening["courseId"], revision=opening["revision"])
    preview = dict(kind="CLASS", rows=rows, preview=True, handoff=origin)
    teacher = signed_in("teacher01")
    visit(teacher, base, "timetable")
    tabs = tab_to(teacher, button(teacher, "新增安排"))
    press = teacher.keyboard.press
    press("Enter")
    editor = teacher.locator(".sc-editor")
    fields = {n: f".sc-editor [name={n}]" for n in ("courseId", "roomId", "date", "start", "end", "weeks")}
    course_tabs = tab_to(teacher, teacher.locator(fields["courseId"]))
    course_keys = select(teacher, teacher.locator(fields["courseId"]), origin["courseId"])
    press("Tab")
    room_keys = select(teacher, teacher.locator(fields["roomId"]), "rm_a")
    press("Tab")
    expect(teacher.locator(fields["date"])).to_be_focused()
    teacher.keyboard.type("20971004")
    expect(teacher.locator(fields["date"])).to_have_value(rows[0]["date"])
    teacher.wait_for_timeout(500)
    snapshot(teacher, report, out, "01-date",
             f"Tab × {tabs} → Enter → Tab × {course_tabs} → {course_keys} → Tab → {room_keys} → Tab → 20971004",
             fields, "date", ax=True)
    require_available(report, ["roomId", "date", "start", "end"])
    n = tab_to(teacher, teacher.locator(fields["start"]))
    m = tab_to(teacher, teacher.locator(fields["end"]))
    expect(teacher.locator(fields["end"])).to_have_value("10:30")

    # Always use the real long-poll message. A different course taught by this teacher becomes busy.
    reserved = api("POST", "schedule/sessions", dict(kind="CLASS", rows=occupied))
    assert len(reserved["saved"]) == 2
    notice = teacher.locator("#toast-host .toast")
    expect(notice).to_have_text(NOTICE, timeout=15000)
    teacher.wait_for_timeout(280)
    snapshot(teacher, report, out, "02-end-notice", f"Tab × {n} → Tab × {m} → 其他班占用两场",
             fields, "end", ax=True)
    live = report["steps"][-1]
    assert live["notices"][0]["text"] == NOTICE
    end = live["targets"]["end"]
    assert end["available"] and end["toastWithOutlinePx2"] == 0 and end["outlineInBody"], end
    report["endDuringNotice"] = dict(overlapArea=end["toastOverlapPx2"],
                                     fieldArea=end["width"]*end["height"], available=end["available"])
    expect(notice).to_have_count(0, timeout=6000)
    snapshot(teacher, report, out, "03-end", "提示按原计时自然消失，未移动焦点", fields, "end")
    require_available(report, ["roomId", "date", "start", "end"])
    baseline = api("GET", "schedule")["sessions"]

    def track(request):
        if request.method == "POST" and request.url == base + "/api/schedule/sessions":
            posts.append(request.post_data_json)

    for page in (office, teacher):
        page.on("request", track)
    n = tab_to(teacher, teacher.locator(fields["weeks"]))
    press("Control+a")
    press("3")
    teacher.wait_for_timeout(300)
    snapshot(teacher, report, out, "04-weeks", f"Tab × {n} → Ctrl+A → 3", fields, "weeks")
    assert report["steps"][-1]["targets"]["weeks"]["outlineInBody"]
    press("Tab")
    expect(button(editor, "查找可用时段")).to_be_focused()
    press("Enter")
    apply = button(editor, "采用分周方案")
    expect(apply).to_be_visible()
    press("Tab")
    expect(apply).to_be_focused()
    press("Enter")
    expect(button(editor, "撤销回填")).to_be_focused()
    expect(button(editor, "保存安排")).to_be_disabled()
    teacher.wait_for_timeout(350)
    plan = {"撤销回填": "[data-undo]"}
    for i in range(1, 4):
        plan[f"第{i}周"] = f"[data-week-preview] li:nth-child({i})"
    snapshot(teacher, report, out, "05-plan", "Tab → Enter → Tab → Enter", plan, "撤销回填", ax=True)
    require_available(report)
    press("Tab")
    snapshot(teacher, report, out, "06-generate", "Tab", {"生成教务清单": "[data-approval] button"}, "生成教务清单")
    require_available(report)
    response = submit(teacher, preview)
    assert not response["saved"] and response["approvalRows"] == [1, 2, 3]
    expect(button(editor, "复制清单")).to_be_focused()
    handoff = weekly("[data-handoff]")
    handoff.update({"交接说明": "[data-handoff] > p:last-of-type", "原文框": "[data-handoff] textarea",
                    "复制清单": "[data-handoff] button"})
    snapshot(teacher, report, out, "07-copy", "Enter", handoff, "复制清单")
    require_available(report, ["复制清单", "原文框"])
    for _ in range(8):
        press("ArrowUp")
    teacher.wait_for_timeout(450)
    tree = snapshot(teacher, report, out, "08-teacher-review", "ArrowUp × 8", handoff, "复制清单", ax=True)
    check_tree(tree, "复制清单", rows)
    require_available(report)
    press("Shift+Tab")
    press("Control+a")
    field = editor.get_by_role("textbox", name="教务清单原文")
    expect(field).to_be_focused()
    raw = field.evaluate("e => e.value.slice(e.selectionStart,e.selectionEnd)")
    assert raw == field.input_value()
    slots = [{k: v for k, v in row.items() if k != "courseId"} for row in rows]
    assert json.loads(raw) == dict(format="folio.schedule.1", **origin, weeks=3, slots=slots)
    tree = snapshot(teacher, report, out, "09-selected", "Shift+Tab → Ctrl+A", handoff, "原文框", ax=True)
    check_tree(tree, "教务清单原文", rows)
    require_available(report, ["原文框"])
    assert posts == [preview] and api("GET", "schedule")["sessions"] == baseline
    report.update(selectedCharacters=len(raw), teacherUnchanged=True)

    office.bring_to_front()
    visit(office, base, "timetable")
    n = tab_to(office, office.locator("summary").filter(has_text="批量导入上课安排"))
    press = office.keyboard.press
    press("Enter")
    press("Tab")
    form = office.locator("[data-batch]")
    field = form.get_by_role("textbox", name="批量安排")
    expect(field).to_be_focused()
    office.keyboard.insert_text(raw)
    expect(field).to_have_value(raw)
    confirm = button(form, "确认导入")
    expect(confirm).to_be_disabled()
    controls = {"批量安排框": "[data-batch] textarea", "检查冲突": "[data-batch] [value=preview]",
                "确认导入": "[data-batch] [value=save]"}
    office.wait_for_timeout(450)
    snapshot(office, report, out, "10-office-input", f"Tab × {n} → Enter → Tab → 插入选中的原文",
             controls, "批量安排框", ax=True)
    require_available(report, ["批量安排框"])
    press("Tab")
    snapshot(office, report, out, "11-check", "Tab", controls, "检查冲突")
    require_available(report, ["检查冲突"])
    check = submit(office, preview)
    assert not check["saved"] and not check["conflicts"]
    expect(confirm).to_be_enabled()
    expect(form.locator("[data-preview]")).to_be_focused()
    targets = {**controls, "逐周预览": "[data-preview]", **weekly(".handoff-check"),
               "来源提醒": ".handoff-check > p:last-of-type"}
    office.wait_for_timeout(350)
    for name, key, focus in (("12-review", "", "逐周预览"),
                             ("13-page-down", "PageDown", "逐周预览"), ("14-confirm", "Tab", "确认导入")):
        if key:
            press(key)
            office.wait_for_timeout(400)
        tree = snapshot(office, report, out, name, key or "Enter", targets, focus, ax=True)
        check_tree(tree, "" if focus == "逐周预览" else focus, rows, opening["teacher"])
        measured = report["steps"][-1]["targets"]
        assert measured["来源提醒"]["text"] == SOURCE
        require_available(report, [k for k in targets if k not in ("批量安排框", "检查冲突")])
    assert posts == [preview, preview] and api("GET", "schedule")["sessions"] == baseline
    report["beforeConfirmUnchanged"] = True
    save = dict(preview, preview=False)
    result = submit(office, save)
    expect(office.locator("#toast-host")).to_contain_text("已导入 3 场安排")
    office.screenshot(path=out / "15-imported.png")
    assert posts == [preview, preview, save]
    after = api("GET", "schedule")["sessions"]
    created = sorted((s for s in after if s["courseId"] == origin["courseId"]), key=lambda s: s["date"])
    assert len(after) == len(baseline)+3 and len(created) == 3
    assert [s for s in after if s["courseId"] != origin["courseId"]] == baseline
    assert len(result["saved"]) == 3 and set(result["saved"]) == {s["sessionId"] for s in created}
    for actual, expected in zip(created, rows):
        assert actual["kind"] == "CLASS"
        assert all((actual[k][:5] if k in ("start", "end") else actual[k]) == v for k, v in expected.items())
    assert not errors, errors
    report["sessionPostsPreviewFlags"] = [p["preview"] for p in posts]
    report["confirmed"] = dict(key="Enter", feedback="已导入 3 场安排", screenshot="15-imported.png",
                               readBack=slots, pageErrors=errors)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jar", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if not __debug__:
        parser.error("请去掉 -O，保留断言。")
    jar = args.jar.resolve(strict=True)
    assert_runtime_fixture_free(jar)
    digest = package_digest(jar)
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    report = dict(
        jarSHA256=digest, playwright=version("playwright"), steps=[],
        scope="Edge 无头模式，zh-CN，教师和教务均从登录起为 320×820 CSS 像素。Playwright 自动按键，CDP 可访问性树摘录。未使用真人或读屏软件。",
        navigation="登录后打开课表路由。通过 Tab、Enter 等键操作原控件，未调整页面样式、焦点或滚动位置。浏览器和应用自行响应按键。",
        transfer="教师在复制按钮按 Shift+Tab、Ctrl+A，读取选中的原文，再用 keyboard.insert_text 输入教务批量安排。未使用系统剪贴板。",
        fixture="同一隔离 H2 内，教师聚焦结束时间时，教务测试夹具为另一课程安排两场占用。保留应用实时通知和自然消退时间。",
        measurement="逐帧记录 .body 客户区与 DOM 矩形。available 要求边界完整落在客户区、九点命中、与提示零重叠。另记焦点框与文本框内部滚动。")
    with TemporaryDirectory(dir=out) as tmp, sync_playwright() as pw:
        staged = copyfile(jar, Path(tmp) / jar.name)
        assert package_digest(staged) == digest
        with test_server(verification_fixture=True, jar=staged) as base:
            browser = pw.chromium.launch(channel="msedge")
            try:
                report["edge"] = browser.version
                verify(browser, base, out, report)
            except Exception:
                write_json(out / "partial.json", report)
                raise
            finally:
                browser.close()
    assert package_digest(jar) == digest
    report.update(checkedUTC=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                  result="导入与读回完成。按键和可见性详情见各步记录。")
    write_json(out / "mobile.json", report)
    print(report["result"], digest, out)


if __name__ == "__main__":
    main()
