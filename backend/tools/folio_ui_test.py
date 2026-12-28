"""UI regressions. Run with pytest against a packaged JAR and disposable H2 databases."""
import base64
import os
import re

import pytest
from playwright.sync_api import expect

from e2e_test import hold_request
from enterprise_ui_test import STUDENT, TEACHER, browser, login  # noqa: F401
from local_test_server import fixture_args, server_env, test_server as isolated_server

SHEET = "/#/teacher/courses/crs_01?group=grp_01a"
WRITE = "**/api/teacher/courses/crs_01/scoresheets/grp_01a"


@pytest.fixture(scope="module")
def core():
    with isolated_server(*fixture_args(), "--app.core-teaching=true",
                         env=server_env(os.environ, True)) as base:
        yield base


@pytest.fixture(scope="module")
def extended():
    with isolated_server(*fixture_args(), "--app.core-teaching=false",
                         env=server_env(os.environ, True)) as base:
        yield base


@pytest.fixture()
def tab(browser):
    context = browser.new_context(locale="zh-CN", reduced_motion="reduce")
    page = context.new_page()
    page.set_default_timeout(10000)
    try:
        yield page
    finally:
        page.context.close()


def test_read_back_without_second_write(tab, core):
    tab.goto(core + "/#/login")
    login(tab, TEACHER)
    tab.goto(core + SHEET)
    first = tab.locator(".score-input").first
    writes = []
    tab.on("request", lambda request: writes.append(request) if request.method == "PUT" else None)
    first.fill("82.5")
    tab.route(WRITE, lambda r: r.abort("internetdisconnected"), times=1)
    tab.click("#ws-save")
    expect(tab.locator("#check-draft")).to_be_visible()
    expect(tab.locator("#draft-indicator .ink-seal")).to_have_count(0)
    expect(first).to_have_value("82.5")
    tab.route("**/scoresheets/grp_01a?*", lambda r: r.abort(), times=1)
    tab.click("#check-draft")
    expect(tab.locator("#ws-msg")).to_contain_text("未能核对")
    first.press("Control+s")
    expect(tab.locator("#ws-msg")).to_contain_text("尚未保存")
    expect(first).to_have_value("82.5")
    assert len(writes) == 1

    def lose_ack(route):
        result = route.fetch()
        assert result.ok
        route.abort("internetdisconnected")

    tab.route(WRITE, lose_ack, times=1)
    tab.click("#ws-save")
    tab.click("#check-draft")
    expect(tab.locator("#draft-indicator")).to_have_text("已暂存")
    expect(first).to_have_value("82.5")
    assert len(writes) == 2
    tab.reload()
    expect(first).to_have_value("82.5")


def test_keyboard_during_reconciliation(tab, core):
    tab.goto(core + "/#/login")
    login(tab, TEACHER)
    tab.goto(core + SHEET)
    first = tab.locator(".score-input").first
    check = tab.locator("#check-draft")
    tab.route(WRITE, lambda route: route.abort("internetdisconnected"))
    first.fill("79.7")
    first.press("Control+s")
    expect(check).to_be_focused()
    first.fill("101")
    first.press("Control+s")
    expect(first).to_be_focused()
    expect(check).to_be_visible()
    first.fill("79.7")
    expect(tab.locator("#ws-msg")).not_to_contain_text("101")
    expect(tab.locator(".score-problem")).to_have_count(0)
    check.press("Enter")
    expect(tab.locator("#ws-msg")).to_contain_text("尚未保存")
    expect(tab.locator("#ws-save")).to_be_focused()
    tab.keyboard.press("Control+s")
    expect(check).to_be_focused()
    expect(first).to_have_value("79.7")


def test_undo_after_uncertain_save_keeps_current_intent(tab, core):
    tab.goto(core + "/#/login")
    login(tab, TEACHER)
    tab.goto(core + SHEET)
    target = tab.locator(".score-input").nth(1)
    original = target.input_value()

    def lose_ack(route):
        assert route.fetch().ok
        route.abort("internetdisconnected")

    tab.route(WRITE, lose_ack, times=1)
    target.fill("89.6")
    tab.click("#ws-save")
    expect(tab.locator("#check-draft")).to_be_visible()
    target.fill(original)
    expect(tab.locator("#draft-indicator")).not_to_have_text("已暂存")
    tab.click("#ws-confirm")
    expect(tab.locator(".publish-dialog")).to_have_count(0)
    tab.click("#check-draft")
    expect(tab.locator(".score-conflict")).to_contain_text("89.6")
    expect(target).to_have_value(original)
    expect(tab.locator("#keep-mine")).to_be_enabled()


def test_peer_writes_during_disconnect(tab, core):
    tab.goto(core + "/#/login")
    login(tab, TEACHER)
    tab.goto(core + SHEET)
    peer = tab.context.new_page()
    peer.goto(core + SHEET)
    first = tab.locator(".score-input").first
    first.fill("73.5")
    tab.route(WRITE, lambda r: r.abort(), times=1)
    tab.click("#ws-save")
    expect(tab.locator("#check-draft")).to_be_visible()
    peer.locator(".score-input").first.fill("69.5")
    with peer.expect_response(WRITE) as saved:
        peer.click("#ws-save")
    assert saved.value.ok
    tab.click("#check-draft")
    expect(tab.locator(".score-conflict")).to_contain_text("69.5")
    expect(first).to_have_value("73.5")
    peer.reload()
    expect(peer.locator(".score-input").first).to_have_value("69.5")


@pytest.mark.parametrize("width,height,lines", [(320, 700, 4), (390, 844, 4)])
def test_small_gradebook_and_progress(tab, core, width, height, lines):
    tab.set_viewport_size({"width": width, "height": height})
    tab.goto(core + "/#/login")
    login(tab, TEACHER)
    tab.get_by_text("查看各班录入进度", exact=True).click()
    if tab.locator('#board-filter-toggle').is_visible() and tab.locator('#board-search').is_hidden():
        tab.click('#board-filter-toggle')
    tab.fill("#board-search", "JavaWeb")
    tab.fill("#board-search", "")
    expect(tab).to_have_url(core + "/#/teacher/dashboard?view=progress")
    tab.reload()
    tab.wait_for_selector('#board-search', state='attached')
    if tab.locator('#board-search').is_hidden():
        tab.click('#board-filter-toggle')
    expect(tab.locator("#board-search")).to_be_visible()
    tab.goto(core + SHEET)
    fields = tab.locator(".score-input")
    expect(fields.nth(lines - 1)).to_be_in_viewport(ratio=1)
    assert fields.nth(lines - 1).evaluate("""el => {
        const b = el.getBoundingClientRect();
        return el === document.elementFromPoint(b.x + b.width / 2, b.bottom - 1);
    }""")
    for invalid in ("101", "-1", "78.25"):
        fields.first.fill(invalid)
        fields.first.press("Enter")
        expect(fields.first).to_be_focused()
        expect(fields.first).to_have_attribute("aria-invalid", "true")
        expect(tab.locator("[data-tally=invalid] strong")).to_have_text("1")
        expect(tab.locator(".score-problem")).to_be_visible()
    fields.first.fill("0")
    fields.first.press("Enter")
    expect(fields.nth(1)).to_be_focused()
    if tab.locator("#sheet-filters").is_visible():
        tab.locator("#sheet-filters").click()
    tab.fill("#score-search", "李")
    count = tab.locator("#score-result")
    expect(count).to_be_visible()
    expect(count).to_contain_text("1/4")
    expect(tab.locator("#revert-page")).to_be_visible()
    assert count.bounding_box()["x"] + count.bounding_box()["width"] <= tab.locator("#revert-page").bounding_box()["x"]


def test_classroom_grade_title_contrast_on_small_phone(tab, core):
    """Measure large text against the painted landscape, including canvas layers."""
    tab.set_viewport_size({"width": 320, "height": 568})
    tab.goto(core + "/#/login")
    # This single-page classroom view has no visible navigation rail on phones.
    tab.locator("#fill-student").click()
    tab.locator("#login-btn").click()
    heading = tab.locator(".core-reader .study-title h1")
    expect(heading).to_have_text("我的成绩 · 基础教学")
    expect(tab.locator(".student-courses")).to_be_visible()
    expect(tab.locator(".rail")).to_be_hidden()
    expect(tab.locator("html")).to_have_attribute("data-light", "day")
    expect(tab.locator(".study-title .river-art")).to_be_visible()
    tab.evaluate("document.fonts.ready")
    assert heading.evaluate("h => parseFloat(getComputedStyle(h).fontSize) >= 24")
    # Black and white paints distinguish solid strokes from antialiased edges.
    # A transparent paint gives the underlying color at those same coordinates.
    frames = []
    for paint in (None, "black", "white", "transparent"):
        style = None if not paint else (
            ".study-title h1, .study-title h1 * {"
            f"-webkit-text-fill-color: {paint} !important; text-shadow:none !important;}}"
        )
        pixels = heading.screenshot(animations="disabled", style=style)
        frames.append(base64.b64encode(pixels).decode("ascii"))
    decoder = tab.context.new_page()
    try:
        result = decoder.evaluate("""async frames => {
            const [normal, dark, light, paper] = await Promise.all(frames.map(async data => {
                const img = new Image();
                img.src = 'data:image/png;base64,' + data;
                await img.decode();
                const canvas = document.createElement('canvas');
                canvas.width = img.naturalWidth;
                canvas.height = img.naturalHeight;
                const ctx = canvas.getContext('2d');
                ctx.drawImage(img, 0, 0);
                return ctx.getImageData(0, 0, canvas.width, canvas.height);
            }));
            const linear = value => {
                const s = value / 255;
                return s <= .04045 ? s / 12.92 : ((s + .055) / 1.055) ** 2.4;
            };
            const luminance = (frame, i) => .2126 * linear(frame.data[i])
                + .7152 * linear(frame.data[i+1]) + .0722 * linear(frame.data[i+2]);
            if ([dark, light, paper].some(f => f.width !== normal.width || f.height !== normal.height))
                throw Error('Title moved between paints');
            let count = 0, minimum = 21;
            for (let i = 0; i < normal.data.length; i += 4) {
                if ([0, 1, 2].some(c => light.data[i+c] - dark.data[i+c] < 245)) continue;
                const text = luminance(normal, i) + .05;
                const backdrop = luminance(paper, i) + .05;
                minimum = Math.min(minimum, Math.max(text / backdrop, backdrop / text));
                count++;
            }
            return {count, minimum};
        }""", frames)
    finally:
        decoder.close()
    assert result["count"] >= 30 and result["minimum"] >= 3, result


def test_basic_reader_does_not_require_office_scripts(tab, core):
    scripts = []
    tab.on("request", lambda r: scripts.append(r.url.split("/")[-1].split("?")[0])
           if r.resource_type == "script" else None)
    tab.route("**/office-filters.js*", lambda route: route.abort())
    tab.goto(core + "/#/login")
    login(tab, STUDENT)
    expect(tab.locator(".student-courses")).to_be_visible()
    assert {"office-filters.js", "campus.js", "growth.js", "score-editor.js"}.isdisjoint(scripts)
    tab.click("[data-logout]")
    expect(tab.locator("#loginName")).to_be_visible()


def test_login_only_loads_needed_features_and_recovers(tab, extended):
    tab.goto(extended + "/#/login")
    for name in ("student-catalog", "staff", "score-editor", "weekly-planner", "gradebook",
                 "chapters", "course-art", "volumes", "daybook"):
        assert not tab.locator(f'script[src^="{name}.js"]').count()
    for name in ("teaching-polish", "chapters", "library", "ink", "enterprise"):
        assert not tab.locator(f'link[href^="{name}.css"]').count()
    tab.route("**/student-catalog.js*", lambda route: route.abort(), times=1)
    tab.route("**/ink.css*", lambda route: route.abort(), times=1)
    with tab.expect_event('requestfailed', predicate=lambda req: '/ink.css' in req.url):
        tab.fill("#loginName", STUDENT[0])
    expect(tab.locator('link[href^="enterprise.css"]')).to_have_count(1)
    tab.fill("#password", STUDENT[1])
    tab.click("#login-btn")
    tab.click("#retry-workspace")
    expect(tab.locator("#student-course-search")).to_be_visible()
    expect(tab.locator('link[href^="ink.css"]')).to_have_count(1)
    expect(tab.locator('link[href^="enterprise.css"]')).to_have_count(1)
    assert tab.locator('script[src^="student-catalog.js"]').count() == 1
    assert not tab.locator('script[src^="score-editor.js"]').count()
    assert not tab.locator('script[src^="staff.js"]').count()


@pytest.mark.parametrize("account", [TEACHER, STUDENT], ids=["staff", "reader"])
def test_course_art_can_finish_after_its_consumers(tab, extended, account):
    errors, pending = [], []
    tab.on("pageerror", lambda error: errors.append(str(error)))
    tab.route("**/course-art.js*", lambda route: pending.append(route))
    tab.goto(extended + "/#/login")
    tab.fill("#loginName", account[0])
    tab.fill("#password", account[1])
    with tab.expect_request("**/course-art.js*"):
        tab.click("#login-btn")
    tab.wait_for_function("typeof Volumes !== 'undefined'")
    if account == TEACHER:
        tab.wait_for_function("typeof CoverPicker !== 'undefined'")
    assert len(pending) == 1
    pending.pop().continue_()
    expect(tab.locator(".rail")).to_be_visible()
    if account == STUDENT:
        tab.goto(extended + "/#/student/courses")
        tab.locator("#open-volume").click()
        expect(tab.locator(".book-reader")).to_be_visible()
        tab.keyboard.press("Escape")
        expect(tab.locator(".book-reader")).to_have_count(0)
    else:
        tab.goto(extended + "/#/teacher/courses")
        expect(tab.locator(".course-card header .etch").first).to_be_visible()
    assert not errors


def test_lazy_calendar_retry_and_deep_link(tab, extended):
    tab.goto(extended + "/#/login")
    assert not tab.evaluate("!!window.ScheduleUI")
    login(tab, STUDENT)
    tab.route("**/schedule.js*", lambda route: route.abort(), times=1)
    tab.goto(extended + "/#/campus/timetable")
    tab.click("#edu-retry")
    expect(tab.locator(".edu-table-wrap").first).to_be_visible()
    tab.reload()
    expect(tab.locator(".edu-table-wrap").first).to_be_visible()
    assert tab.locator('script[src^="schedule.js"]').count() == 1


def test_grade_services_do_not_obscure_search(tab, extended):
    tab.set_viewport_size({"width": 320, "height": 680})
    tab.goto(extended + "/#/login")
    login(tab, STUDENT)
    menu = tab.locator(".grade-actions details")
    personal = tab.get_by_role("link", name="个人成绩单", exact=True)
    expect(personal).to_be_in_viewport()
    assert not menu.evaluate("el => el.open")
    menu.locator("summary").click()
    expect(menu.locator("a")).to_have_count(5)
    expect(personal).to_be_in_viewport()
    expect(menu.get_by_role("link", name="学期成绩单")).to_be_in_viewport()
    for _ in range(6):
        tab.keyboard.press("Tab")
    search = tab.locator("#student-course-search")
    expect(search).to_be_focused()
    assert search.evaluate("""e => {
        const b = e.getBoundingClientRect();
        return document.elementFromPoint(b.x+b.width/2, b.y+b.height/2) === e;
    }""")
    menu.locator("summary").focus()
    if not menu.evaluate("el => el.open"):
        tab.keyboard.press("Enter")
    tab.keyboard.press("Escape")
    assert not menu.evaluate("el => el.open")
    menu.locator("summary").press("Enter")
    review = menu.locator('a[href="#/campus/reviews"]')
    review.press("Enter")
    expect(tab.locator('[data-area="reviews"]')).to_be_visible()
    tab.go_back()
    expect(review).to_be_focused()
    expect(review).to_be_in_viewport()


def test_timetable_does_not_wait_for_weekly_optimizer(tab, extended):
    tab.goto(extended + "/#/login")
    login(tab, TEACHER)
    held = []
    tab.route("**/weekly-planner.js*", lambda route: held.append(route))
    try:
        tab.goto(extended + "/#/campus/timetable")
        expect(tab.locator('[data-area="timetable"] .edu-table-wrap:visible').first).to_be_visible()
        assert held and not tab.evaluate("!!window.WeeklyPlanner")
    finally:
        for route in held:
            route.abort()


def test_office_layout(tab, extended):
    tab.set_viewport_size({"width": 1440, "height": 900})
    tab.goto(extended + "/#/login")
    login(tab, ("admin01", "123456"))
    tasks = tab.locator(".office-tasks")
    expect(tasks).to_be_in_viewport()
    assert tasks.bounding_box()["x"] > tab.locator(".allocation").bounding_box()["x"]
    for width in (768, 820):
        tab.set_viewport_size({"width": width, "height": 1024})
        for area in ("terms", "handoff", "timetable", "exams"):
            tab.goto(extended + "/#/campus/" + area)
            table = tab.locator(f'[data-area="{area}"] .edu-table-wrap:visible .stackable').last
            expect(table).to_be_visible()
            assert table.evaluate("t => t.parentElement.scrollWidth <= t.parentElement.clientWidth + 1")

@pytest.fixture()
def phone(browser):
    context = browser.new_context(locale="zh-CN", is_mobile=True, has_touch=True,
                                  viewport={"width": 390, "height": 844}, reduced_motion="reduce")
    try:
        yield context.new_page()
    finally:
        context.close()


@pytest.mark.parametrize("account,route,selector", [
    (TEACHER, "teacher/courses", ".course-card .course-open"),
    (STUDENT, "campus/timetable", ".sc-view [data-list] td:nth-child(3) a"),
    (STUDENT, "campus/enroll", ".sc-catalog tr[data-course] td:last-child button"),
])
def test_first_course_action_clear_of_phone_navigation(phone, extended, account, route, selector):
    phone.set_viewport_size({"width": 320, "height": 568})
    phone.goto(extended + "/#/login")
    login(phone, account)
    phone.goto(extended + "/#/" + route)
    action = phone.locator(selector).first
    expect(action).to_be_visible()
    # Measure before any operation that could scroll the target into view.
    phone.evaluate("document.fonts.ready")
    rect = action.evaluate("""el => {
        const box = el.getBoundingClientRect();
        const rail = document.querySelector('.rail').getBoundingClientRect();
        const hit = document.elementFromPoint(box.x+box.width/2, box.y+box.height/2);
        return {top:box.top, bottom:box.bottom, height:box.height, width:box.width,
                limit:Math.min(innerHeight, rail.top), reachable:el.contains(hit),
                overflow:document.documentElement.scrollWidth-innerWidth};
    }""")
    assert 0 <= rect["top"] < rect["bottom"] <= rect["limit"], rect
    assert rect["reachable"] and min(rect["width"], rect["height"]) >= 44, rect
    assert rect["overflow"] <= 0, rect


def test_phone_course_picker_and_search_survive_resize(phone, extended):
    phone.goto(extended + "/#/login")
    login(phone, TEACHER)
    phone.goto(extended + "/#/teacher/courses")
    phone.fill("#catalog-search", "前端")
    picker = phone.get_by_role("button", name="课程速查")
    picker.focus()
    for width in (1280, 320, 791, 390):
        phone.set_viewport_size({"width": width, "height": 844})
        host = ".scholar-tools" if width <= 790 else ".staff-actions"
        expect(phone.locator(host + " .context-trigger")).to_be_focused()
    picker.tap()
    expect(phone.locator("#app-sidebar")).to_be_visible()
    phone.keyboard.press("Escape")
    expect(picker).to_be_focused()
    expect(phone.locator("#catalog-search")).to_have_value("前端")
    expect(phone.locator(".course-card")).to_have_count(1)
    phone.locator('[data-catalog-view="list"]').tap()
    expect(phone.locator(".course-list")).to_be_visible()


def test_phone_timetable_date_lookup_returns_to_agenda(phone, extended):
    phone.set_viewport_size({"width": 320, "height": 568})
    phone.goto(extended + "/#/login")
    login(phone, STUDENT)
    phone.goto(extended + "/#/campus/timetable")
    day = phone.locator(".sc-dates > button[data-date]").first
    expect(day).to_be_visible()
    date = day.get_attribute("data-date")
    trigger = phone.locator(".sc-date-toggle")
    field = phone.get_by_role("textbox", name="查找日期")
    expect(field).to_be_hidden()
    trigger.tap()
    expect(field).to_be_focused()
    field.fill("20261332")
    field.press("Enter")
    expect(phone.locator("#sc-jump-feedback")).not_to_be_empty()
    field.press("Escape")
    expect(trigger).to_be_focused()
    expect(field).to_be_hidden()
    trigger.tap()
    field.fill(date.replace("-", ""))
    field.press("Enter")
    expect(day).to_have_attribute("aria-pressed", "true")
    expect(phone.locator('.sc-view [data-list] [role="region"]')).to_be_focused()
    expect(field).to_be_hidden()
    phone.locator('.sc-dates [data-date=""]').tap()
    expect(day).to_have_attribute("aria-pressed", "false")
    phone.locator('.sc-view [data-list] a').first.tap()
    expect(phone.locator('#lessons')).to_be_visible()


@pytest.mark.parametrize("width,height", [(320, 568), (390, 844)])
def test_result_totals_toggle_without_losing_search_or_requesting_grades(phone, extended, width, height):
    phone.set_viewport_size({"width": width, "height": height})
    phone.goto(extended + "/#/login")
    login(phone, STUDENT)
    phone.goto(extended + "/#/student/grades")
    rows = phone.locator(".student-courses tbody tr:visible")
    expect(rows).to_have_count(4)
    requested = []
    phone.on("request", lambda r: requested.append(r.url) if "/api/student/courses" in r.url else None)
    search = phone.locator("#student-course-search")
    search.fill("PY-301")
    failed = phone.locator('[data-result-filter="FAILED"]')
    expect(failed).to_have_text("未通过 2")
    for target in phone.locator("[data-result-filter]").all():
        rect = target.bounding_box()
        assert min(rect["height"], rect["width"]) >= 44, rect
        assert target.evaluate("""e=>{
            const r=e.getBoundingClientRect();
            return e.contains(document.elementFromPoint(r.x+r.width/2, r.y+r.height/2));
        }""")
    failed.tap()
    expect(failed).to_have_attribute("aria-pressed", "true")
    expect(failed).to_be_focused()
    expect(phone.locator("#student-status")).to_have_value("FAILED")
    expect(search).to_have_value("PY-301")
    expect(rows).to_have_count(1)
    expect(rows.first.locator(".result-number")).to_have_text("0.0")
    expect(failed).to_have_text("未通过 2")
    phone.set_viewport_size({"width": 844, "height": 390})
    expect(failed).to_be_focused()
    failed.press("Enter")
    expect(failed).to_have_attribute("aria-pressed", "false")
    expect(phone.locator("#student-status")).to_have_value("ALL")
    expect(search).to_have_value("PY-301")
    phone.set_viewport_size({"width": width, "height": height})
    search.fill("")
    expect(rows).to_have_count(4)
    hidden = phone.locator('[data-result-filter="UNPUBLISHED"]')
    hidden.tap()
    expect(hidden).to_have_attribute("aria-pressed", "true")
    expect(rows).to_have_count(2)
    expect(rows.locator(".result-number")).to_have_text(["—", "—"])
    expect(rows.locator(".chip")).to_have_text(["未公布", "未公布"])
    expect(phone.locator("#student-match-count")).to_have_text("2 / 4 门")
    assert requested == []
    failed.press("Enter")
    expect(rows).to_have_count(2)
    row = rows.filter(has_text="PY-301")
    row.locator(".row-link").tap()
    expect(phone.locator("#detail-score")).to_have_text("0.0")
    phone.locator("#student-course-detail .back-link").tap()
    expect(phone.locator("#student-status")).to_have_value("FAILED")
    expect(failed).to_have_attribute("aria-pressed", "true")
    expect(row.locator(".row-link")).to_be_focused()
    expect(rows).to_have_count(2)


def test_course_jacket_actions_share_a_row_without_covering_the_title(phone, extended):
    phone.set_viewport_size({"width": 320, "height": 568})
    phone.goto(extended + "/#/login")
    login(phone, STUDENT)
    phone.goto(extended + "/#/student/courses")
    first = phone.locator(".student-courses tr[data-order]").first
    book = phone.locator("#open-volume")
    enroll = phone.locator('.study-links a[href="#/campus/enroll"]')
    expect(first.locator("b")).to_have_text("JavaWeb 应用开发")
    for width in (320, 360, 390, 568, 700):
        phone.set_viewport_size({"width": width, "height": 720})
        phone.evaluate("document.fonts.ready")
        assert first.locator("b").evaluate("""el=>{
            const range=document.createRange();
            range.selectNodeContents(el);
            return new Set([...range.getClientRects()].map(r=>Math.round(r.top))).size===1;
        }"""), width
        a,b = book.bounding_box(), enroll.bounding_box()
        assert abs(a["y"]-b["y"]) < 3 and a["x"]+a["width"] <= b["x"], (width,a,b)
        assert min(a["height"],b["height"]) >= 44
        assert phone.evaluate("document.documentElement.scrollWidth<=innerWidth")
    phone.set_viewport_size({"width": 320, "height": 568})
    search = phone.locator("#student-course-search")
    search.fill("无匹配名称")
    expect(phone.locator(".bookstage")).to_be_hidden()
    expect(enroll).to_be_visible()
    search.fill("DB-201")
    expect(phone.locator(".book-caption strong")).to_have_text("数据库应用")
    enroll.tap()
    expect(phone.locator(".sc-catalog")).to_be_visible()


@pytest.mark.parametrize("width,height", [(320, 568), (390, 844)])
def test_course_result_and_feedback_share_the_first_screen(phone, extended, width, height):
    phone.set_viewport_size({"width": width, "height": height})
    phone.goto(extended + "/#/login")
    login(phone, STUDENT)
    phone.locator('.rail a[href="#/student/courses"]').tap()
    rows = phone.locator(".student-courses tbody tr")
    rows.filter(has_text="DB-201").locator(".row-link").tap()
    detail = phone.locator("#student-course-detail")
    expect(detail.locator("#detail-score")).to_have_text("42.0")
    expect(detail.locator(".grade-ticket")).to_contain_text("未通过")
    expect(detail.locator(".feedback-copy p")).to_contain_text("主键")
    # Check a rendered line, including clipping by the fixed bottom navigation.
    metrics = detail.evaluate("""el => {
        const score = el.querySelector('#detail-score').getBoundingClientRect();
        const feedback = el.querySelector('.feedback-copy p');
        const range = document.createRange();
        range.selectNodeContents(feedback);
        const firstLine = range.getClientRects()[0];
        const boundary = Math.min(innerHeight, document.querySelector('.rail').getBoundingClientRect().top);
        return {scoreTop: score.top, firstLineBottom: firstLine.bottom, boundary,
                overflow: document.documentElement.scrollWidth - innerWidth};
    }""")
    assert metrics["scoreTop"] > 0 and metrics["overflow"] <= 0, metrics
    assert metrics["firstLineBottom"] <= metrics["boundary"], metrics
    refresh = phone.locator("#refresh-detail")
    target = refresh.bounding_box()
    assert min(target["width"], target["height"]) >= 44
    with phone.expect_response("**/api/student/courses") as request:
        refresh.tap()
    assert request.value.ok
    expect(detail.locator(".feedback-copy p")).to_contain_text("主键")
    detail.locator(".back-link").tap()
    rows.filter(has_text="JAVA2026A").locator(".row-link").tap()
    expect(detail.locator(".grade-ticket")).to_contain_text("等待教师公布")
    expect(detail.locator("#detail-score")).to_have_count(0)
    expect(detail.locator(".feedback-sheet")).to_contain_text("草稿反馈不会显示")


def test_short_phone_opens_alerts_in_selected_term(phone, extended):
    phone.set_viewport_size({"width": 320, "height": 568})
    phone.goto(extended + "/#/login")
    login(phone, ("admin01", "123456"))
    tasks = phone.locator(".office-tasks")
    expect(tasks.locator("header b")).to_have_text("0")
    first = tasks.locator(".edu-jump").first
    expect(first).to_contain_text("待处理异常")
    assert first.evaluate("""el => {
        const b=el.getBoundingClientRect(), bar=document.querySelector('.rail').getBoundingClientRect();
        return b.height >= 44 && b.bottom <= bar.top &&
            el.contains(document.elementFromPoint(b.left+b.width/2,b.top+b.height/2));
    }""")
    term = phone.locator("[data-office-term]")
    term.select_option("term_autumn")
    alert = tasks.locator('a[href*="alerts?termId=term_autumn"]')
    alert.tap()
    expect(phone.locator('[data-area="alerts"]')).to_be_visible()
    expect(term).to_have_value("term_autumn")
    phone.go_back()
    expect(tasks).to_be_visible()
    expect(term).to_have_value("term_autumn")


def test_report_shortcuts_follow_phone_rotation_and_return_to_same_link(phone, extended):
    phone.goto(extended + "/#/login")
    login(phone, STUDENT)
    phone.goto(extended + "/#/student/grades")
    menu = phone.locator(".grade-actions details")
    summary = menu.locator("summary")
    report = phone.get_by_role("link", name="个人成绩单", exact=True)
    expect(summary).to_have_text("成绩服务")
    expect(report).to_be_in_viewport()
    report.focus()
    for width, height in ((844, 390), (320, 568)):
        phone.set_viewport_size({"width": width, "height": height})
        expect(menu.locator("a")).to_have_count(4 if width > 700 else 5)
        assert not menu.evaluate("el => el.open")
        expect(phone.locator("#report-use")).to_have_count(1)
        expect(report).to_be_focused()
        expect(report).to_be_in_viewport()
    report.tap()
    back = phone.get_by_role("link", name="返回我的成绩")
    expect(back).to_be_visible()
    back.tap()
    expect(report).to_be_focused()
    expect(report).to_be_in_viewport()
    summary.tap()
    term = menu.get_by_role("link", name="学期成绩单", exact=True)
    term.focus()
    for width, height in ((844, 390), (320, 568)):
        phone.set_viewport_size({"width": width, "height": height})
        expect(phone.locator('[aria-describedby="term-use"]')).to_be_focused()
        expect(phone.locator('[aria-describedby="term-use"]')).to_be_in_viewport()
    term.press("Escape")
    expect(summary).to_be_focused()
    expect(term).to_be_hidden()
    expect(report).to_be_visible()


def test_growth_both_return_points_and_service_index(phone, extended):
    phone.set_viewport_size({"width": 320, "height": 568})
    phone.goto(extended + "/#/login")
    login(phone, STUDENT)
    phone.goto(extended + "/#/student/grades")
    phone.locator('.grade-actions summary').tap()
    shortcut = phone.locator('.grade-actions a[href="#/student/growth"]')
    expect(shortcut).to_be_in_viewport(ratio=1)
    for target in (shortcut, phone.locator('.growth-entry')):
        target.tap()
        back = phone.locator('#growth .back-link')
        expect(back).to_be_visible()
        assert back.bounding_box()['height'] >= 44
        back.tap()
        expect(target).to_be_focused()
        expect(target).to_be_in_viewport()
    phone.goto(extended + "/#/campus/home")
    phone.locator('.service-index a[href="#/student/growth"]').tap()
    expect(phone.locator('#growth')).to_be_visible()


def test_day_and_book_motion_respect_user_preferences(phone, extended):
    phone.emulate_media(reduced_motion='no-preference')
    phone.goto(extended + "/#/login")
    login(phone, STUDENT)
    phone.goto(extended + "/#/student/today")
    days = phone.locator('button[data-day]')
    expect(days).to_have_count(7)
    phone.evaluate("""() => {
        window.folioCues=[];
        const animate=Element.prototype.animate;
        Element.prototype.animate=function(frames,options) {
          const player=animate.call(this,frames,options);
          if (['folio-date','folio-ridge','folio-book-return'].includes(player.id)) {
            window.folioCues.push(player.id);
            player.pause();
          }
          return player;
        };
    }""")
    days.nth(1).tap()
    days.nth(1).press('ArrowRight')
    expect(days.nth(2)).to_have_attribute('aria-pressed', 'true')
    expect(phone.locator('.ink-day:visible')).to_have_count(1)
    assert phone.evaluate("folioCues.filter(id=>id==='folio-date').length") == 2
    phone.emulate_media(reduced_motion='reduce')
    phone.wait_for_function("!document.getAnimations().some(a=>folioCues.includes(a.id))")
    days.nth(3).tap()
    assert phone.evaluate("folioCues.filter(id=>id==='folio-date').length") == 2
    phone.emulate_media(reduced_motion='no-preference')
    phone.evaluate("FolioAtmosphere.setMotion('paused')")
    days.nth(4).tap()
    assert phone.evaluate("folioCues.filter(id=>id==='folio-date').length") == 2
    phone.evaluate("FolioAtmosphere.setMotion('auto')")
    phone.goto(extended + "/#/student/courses")
    phone.locator('#open-volume').tap()
    phone.locator('.book-reader .next').tap()
    expect(phone.locator('.book-reader .turn span')).to_contain_text('2')
    phone.keyboard.press('Escape')
    expect(phone.locator('#featured-book .volume-cover')).to_be_focused()
    assert phone.evaluate("folioCues.includes('folio-book-return')")


def test_feedback_waits_for_visibility_without_replaying_or_moving_focus(phone, extended):
    phone.emulate_media(reduced_motion="no-preference")
    phone.goto(extended + "/#/login")
    phone.locator("#loginName").focus()
    phone.evaluate("""() => {
        const box = document.createElement('div');
        box.id = 'preview-scroller';
        box.style.cssText = 'position:fixed;top:60px;left:8px;width:120px;height:80px;overflow:auto';
        box.innerHTML = '<div style="height:280px"></div><p>获批后</p>';
        document.body.append(box);
        const target = box.querySelector('p');
        window.played = [];
        const native = target.animate.bind(target);
        target.animate = (...args) => {
          const player = native(...args);
          window.played.push(player.id);
          return player;
        };
        window.queueFeedback = () => Ink.whenVisible(target, [{opacity:.4},{opacity:1}], 240, 'version');
        window.queueFeedback();
    }""")
    scroller = phone.locator("#preview-scroller")
    def scroll(to):
        scroller.evaluate("""async (box,to) => {
          box.scrollTop=to;
          for (let i=0;i<3;i++) await new Promise(requestAnimationFrame);
        }""", to)
    scroll(0)
    assert phone.evaluate("played.length") == 0
    scroll(500)
    phone.wait_for_function("played.length===1")
    scroll(0)
    scroll(500)
    assert phone.evaluate("played") == ["folio-version"]
    expect(phone.locator("#loginName")).to_be_focused()
    scroll(0)
    phone.evaluate("queueFeedback()")
    phone.evaluate("FolioAtmosphere.setMotion('paused')")
    phone.evaluate("FolioAtmosphere.setMotion('auto')")
    scroll(500)
    assert phone.evaluate("played.length") == 1
    expect(scroller).to_contain_text("获批后")


def test_draft_seal_requires_a_verified_receipt(phone, extended):
    phone.emulate_media(reduced_motion='no-preference')
    phone.goto(extended + "/#/login")
    login(phone, TEACHER)
    phone.goto(extended + SHEET)
    field = phone.locator('.score-input').first
    seal = phone.locator('#draft-indicator .ink-seal')
    expect(field).to_be_visible()
    expect(seal).to_have_count(0)
    field.fill('71')
    phone.locator('#ws-save').tap()
    expect(seal).to_be_visible()
    expect(phone.locator('#draft-indicator')).to_have_text('已暂存')
    expect(phone.locator('#toast-host .toast')).to_have_count(0)
    field.fill('72')
    assert phone.locator('#draft-indicator').get_attribute('aria-label') is None
    expect(seal).to_have_count(0)
    expect(phone.locator('#draft-indicator')).to_contain_text('未暂存')


def test_touch_course_filters_preserve_query_and_restore_order(phone, extended):
    phone.goto(extended + "/#/login")
    login(phone, STUDENT)
    phone.goto(extended + "/#/student/courses")
    rows = phone.locator(".student-courses tr[data-order]:visible")
    expect(rows).to_have_count(4)
    rail = phone.locator(".rail").bounding_box()
    last = rows.last.bounding_box()
    assert last["y"] + last["height"] <= rail["y"]
    toggle = phone.locator("#study-toggle")
    expect(toggle).to_have_attribute("aria-expanded", "false")
    toggle.tap()
    phone.select_option("#student-course-sort", "score")
    expect(rows.first).to_contain_text("数据库应用")
    phone.select_option("#student-status", "PUBLISHED")
    expect(rows).to_have_count(2)
    toggle.tap()
    expect(phone.locator(".study-applied")).to_contain_text("已公布")
    phone.fill("#student-course-search", "DB-201")
    phone.tap(".study-applied button")
    expect(toggle).to_be_focused()
    expect(phone.locator("#student-course-search")).to_have_value("DB-201")
    expect(rows).to_have_count(1)
    phone.fill("#student-course-search", "")
    expect(rows.first).to_contain_text("JavaWeb")
    phone.set_viewport_size({"width": 1024, "height": 768})
    expect(phone.locator("#student-course-sort")).to_be_visible()
    expect(toggle).to_be_hidden()
    sort = phone.locator("#student-course-sort")
    sort.focus()
    phone.set_viewport_size({"width": 390, "height": 844})
    expect(sort).to_be_focused()
    expect(toggle).to_have_attribute("aria-expanded", "true")


def test_touch_score_keeps_focus_above_footer(phone, extended):
    phone.goto(extended + "/#/login")
    login(phone, TEACHER)
    phone.goto(extended + SHEET)
    last = phone.locator(".score-input").last
    last.tap()
    expect(last).to_have_attribute("enterkeyhint", "done")
    phone.set_viewport_size({"width": 390, "height": 340})
    phone.wait_for_function("""() => {
        const input = document.activeElement;
        const box = input.getBoundingClientRect();
        return input.matches('.score-input') &&
            box.bottom <= document.querySelector('.footbar').getBoundingClientRect().top &&
            document.elementFromPoint(box.left + 10, box.bottom - 1) === input;
    }""", timeout=5000)
    last.fill("101")
    last.press("Enter")
    expect(last).to_be_focused()
    expect(last).to_have_attribute("aria-invalid", "true")
    last.fill("75.5")
    last.press("Enter")
    expect(last).not_to_be_focused()
    expect(phone.locator("#ws-save")).to_be_enabled()


@pytest.mark.parametrize("width,height", [(568, 320), (740, 360), (844, 390)])
def test_landscape_keypad_and_actions_fit(phone, extended, width, height):
    phone.goto(extended + "/#/login")
    login(phone, TEACHER)
    phone.goto(extended + SHEET)
    phone.set_viewport_size({"width": width, "height": height})
    entry = phone.locator(".staff-actions #focus-entry")
    expect(entry).to_be_in_viewport(ratio=1)
    for target in (entry, phone.locator("#ws-save"), phone.locator(".score-input").first,
                   phone.locator("#next-unfilled")):
        assert target.bounding_box()["height"] >= 44
    entry.tap()
    dialog = phone.locator(".rapid-panel")
    expect(dialog).to_be_visible()
    assert dialog.evaluate("el => el.scrollHeight <= el.clientHeight + 1 && el.scrollWidth <= el.clientWidth + 1")
    for key in ("8", "6", ".", "5"):
        dialog.locator(f'[data-digit="{key}"]').tap()
    phone.tap("#rapid-next")
    phone.tap("#rapid-prev")
    expect(phone.locator("#rapid-value")).to_have_value("86.5")
    phone.tap("#rapid-apply")
    expect(phone.locator(".score-input").first).to_have_value("86.5")
    expect(phone.locator("#draft-indicator")).to_contain_text("未暂存")
    phone.tap("#jump-scores")
    expect(phone.locator("#score-table")).to_be_focused()
    expect(phone.locator(".score-input").first).to_be_in_viewport(ratio=1)


@pytest.mark.parametrize("width,height", [(320, 310), (390, 340)])
def test_mobile_course_search_stays_visible_after_ime_commit(phone, extended, width, height):
    phone.goto(extended + "/#/login")
    login(phone, STUDENT)
    phone.goto(extended + "/#/student/courses")
    search = phone.locator("#student-course-search")
    search.tap()
    phone.set_viewport_size({"width": width, "height": height})
    # Commit the entire phrase at once so per-key browser scrolling cannot mask the issue.
    phone.keyboard.insert_text("线性代数")
    expect(phone.locator("#student-search-empty")).to_be_visible()
    for empty in (True, False):
        if empty:
            expect(phone.locator("#student-search-empty h4")).to_be_in_viewport(ratio=1)
        else:
            search.fill("")
            expect(phone.locator(".bookstage")).to_be_visible()
        expect(search).to_be_focused()
        phone.wait_for_function("""() => {
            const field = document.querySelector('#student-course-search');
            const box = field.getBoundingClientRect();
            const view = field.closest('.body').getBoundingClientRect();
            return box.top >= view.top && box.bottom <= view.bottom &&
                document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2) === field;
        }""", timeout=3000)


def test_student_header_across_phone_breakpoints(phone, extended):
    phone.goto(extended + "/#/login")
    login(phone, STUDENT)
    header = phone.locator(".scholar-head")
    for width in (320, 360, 390, 397, 400, 410, 414, 430, 450, 451):
        phone.set_viewport_size({"width": width, "height": 844})
        assert header.evaluate("""el => {
            const page = document.documentElement;
            return page.scrollWidth <= innerWidth && el.scrollWidth <= el.clientWidth + 1 &&
                [...el.querySelectorAll('.scholar-tools > :is(button,a)')].every(button => {
                    const box = button.getBoundingClientRect();
                    return box.width >= 44 && box.height >= 44 && box.right <= innerWidth;
                });
        }"""), width


@pytest.mark.parametrize("account,count", [(STUDENT, 4), (TEACHER, 5), (("admin01", "123456"), 5)])
def test_mobile_rail_boat_keeps_targets_across_breakpoints(phone, extended, account, count):
    phone.goto(extended + "/#/login")
    login(phone, account)
    links = phone.locator(".rail > :is(a,button)")
    expect(links).to_have_count(count)
    boat = phone.locator(".rail .rail-boat")
    for width, height in [(320, 568), (568, 320), (844, 390), (390, 844)]:
        phone.set_viewport_size({"width": width, "height": height})
        if width > 790:
            expect(boat).to_be_hidden()
            continue
        expect(boat).to_be_visible()
        assert phone.locator(".rail").evaluate("""rail => {
            const boat = rail.querySelector('.rail-boat');
            const box = boat.getBoundingClientRect();
            const selected = rail.querySelector('[aria-current=page]').getBoundingClientRect();
            return Math.abs(box.x + box.width/2 - selected.x - selected.width/2) < 1 &&
                box.bottom <= selected.bottom + 1 && !boat.getAnimations({subtree:true}).length &&
                [...rail.querySelectorAll(':scope > :is(a,button)')].every(link => {
                    const rect = link.getBoundingClientRect();
                    return rect.width >= 44 && rect.height >= 44 &&
                        link.contains(document.elementFromPoint(rect.x+rect.width/2,rect.bottom-4));
                });
        }"""), (width, height)


def _freeze_crossings(phone):
    # Pause at creation so the test never races the actual frame rate.
    phone.evaluate("""() => {
        const animate = Element.prototype.animate;
        window.crossings = [];
        Element.prototype.animate = function(frames, options) {
            const player = animate.call(this, frames, options);
            if (options?.id === 'rail-crossing') {
                player.pause();
                player.currentTime = 110;
                crossings.push(player);
            }
            return player;
        };
    }""")


def test_mobile_rail_survives_loading_shell_replacement(phone, extended):
    phone.emulate_media(reduced_motion="no-preference")
    phone.goto(extended + "/#/login")
    login(phone, TEACHER)
    _freeze_crossings(phone)
    held = hold_request(phone, phone.locator('.rail [data-nav="#/teacher/courses"]').tap)
    phone.evaluate("window.loadingRail = document.querySelector('.rail')")
    held.fulfill(response=held.fetch())
    expect(phone.locator(".course-card").first).to_be_visible()
    assert phone.locator(".rail-boat").evaluate("""boat => !loadingRail.isConnected &&
        crossings.length === 1 && boat.getAnimations().includes(crossings[0]) &&
        crossings[0].currentTime === 110""")
    phone.evaluate("FolioAtmosphere.setMotion('paused')")
    expect(phone.locator(".rail [aria-current]")).to_have_attribute("data-nav", "#/teacher/courses")
    assert phone.locator(".rail-boat").evaluate("boat => !boat.getAnimations({subtree:true}).length")


def test_mobile_rail_interrupts_in_flight_and_respects_motion_preference(phone, extended):
    phone.emulate_media(reduced_motion="no-preference")
    phone.goto(extended + "/#/login")
    login(phone, STUDENT)
    _freeze_crossings(phone)
    phone.tap('.rail a[href="#/student/today"]')
    phone.wait_for_function("crossings.length === 1")
    before = phone.locator(".rail-boat").bounding_box()
    phone.tap('.rail a[href="#/student/courses"]')
    expect(phone.locator(".student-courses")).to_be_visible()
    assert phone.evaluate("crossings.length") == 2
    start = phone.evaluate("""() => {
        const flight = crossings[1];
        flight.currentTime = 0;
        return document.querySelector('.rail-boat').getBoundingClientRect().x;
    }""")
    assert abs(start - before["x"]) < 1
    phone.emulate_media(reduced_motion="reduce")
    phone.wait_for_function("document.querySelector('.rail-boat').getAnimations({subtree:true}).length === 0")
    phone.tap('.rail a[href="#/student/grades"]')
    expect(phone.locator(".rail [aria-current]")).to_have_text("成绩")
    expect(phone.locator(".rail-boat")).to_be_visible()
    assert phone.locator(".rail-boat").evaluate("""boat => {
        const {x,width} = boat.getBoundingClientRect();
        const target = document.querySelector('.rail [aria-current]').getBoundingClientRect();
        return Math.abs(x + width/2 - target.x - target.width/2) < 1 &&
            !boat.getAnimations({subtree:true}).length;
    }""")
    assert phone.evaluate("crossings.length") == 2


def test_mobile_roster_separates_actions_and_keeps_search(phone, extended):
    phone.goto(extended + "/#/login")
    login(phone, ("admin01", "123456"))
    phone.goto(extended + "/#/campus/roster")
    phone.fill("#stu-search", "张伟")
    expect(phone.locator("#student-count")).to_contain_text("匹配 1 条")
    row = phone.locator(".directory-table tr").filter(has_text="张伟").locator(".student-row-actions")
    for width in (390, 568, 600, 601, 640, 740, 790, 791, 844, 960):
        phone.set_viewport_size({"width": width, "height": 844 if width == 390 else 390})
        transfer = row.locator("[data-transfer-student]").bounding_box()
        delete = row.locator("[data-del-student]").bounding_box()
        for action in (transfer, delete):
            assert min(action["height"], action["width"]) >= 44, width
        assert delete["x"] - transfer["x"] - transfer["width"] >= 8, width
        assert phone.locator("#stu-search").bounding_box()["height"] >= 44, width
        assert row.evaluate("el => el.closest('table').getBoundingClientRect().right <= innerWidth + 1"), width
    phone.set_viewport_size({"width": 390, "height": 844})
    phone.tap("#add-student")
    expect(phone.locator("#stu-sno")).to_have_attribute("inputmode", "numeric")
    phone.tap("#stu-cancel")
    expect(phone.locator("#stu-search")).to_have_value("张伟")


def test_rotation_restores_unobstructed_rapid_entry_trigger(phone, extended):
    phone.goto(extended + "/#/login")
    login(phone, TEACHER)
    phone.goto(extended + SHEET)
    phone.tap("#focus-entry")
    phone.keyboard.press("Escape")
    expect(phone.locator("#focus-entry")).to_be_focused()
    phone.tap("#focus-entry")
    phone.set_viewport_size({"width": 800, "height": 560})
    entry = phone.locator(".score-review #focus-entry")
    expect(entry).to_be_attached()
    phone.tap("#rapid-cancel")
    expect(entry).to_be_focused()
    phone.wait_for_function("""() => {
        const button = document.querySelector('#focus-entry');
        const box = button.getBoundingClientRect();
        return box.bottom <= document.querySelector('.footbar').getBoundingClientRect().top &&
            button.contains(document.elementFromPoint(box.x + box.width/2, box.y + box.height/2));
    }""", timeout=3000)


@pytest.mark.parametrize("tab", ["courses", "grades"])
def test_filtered_search_recovery_after_rotation(phone, extended, tab):
    phone.goto(extended + "/#/login")
    login(phone, STUDENT)
    phone.goto(extended + "/#/student/" + tab)
    phone.set_viewport_size({"width": 320, "height": 568})
    phone.tap("#study-toggle")
    phone.select_option("#student-term", label="2026 秋季学期")
    phone.select_option("#student-course-sort", "score")
    phone.select_option("#student-status", "PUBLISHED")
    expect(phone.locator(".student-courses tr[data-order]")).to_have_count(2)
    phone.tap("#study-toggle")
    search = phone.locator("#student-course-search")
    search.tap()
    phone.set_viewport_size({"width": 320, "height": 310})
    phone.keyboard.insert_text("测试中文课程")
    for width, height in [(320, 310), (740, 360)]:
        phone.set_viewport_size({"width": width, "height": height})
        expect(search).to_be_focused()
        for target in (search, phone.locator("#student-search-empty h4"), phone.locator("#student-clear-search")):
            expect(target).to_be_in_viewport(ratio=1)
        phone.wait_for_function("""() => {
            const btn = document.querySelector('#student-clear-search');
            const box = btn.getBoundingClientRect();
            return box.bottom <= btn.closest('.body').getBoundingClientRect().bottom &&
                btn.contains(document.elementFromPoint(box.left + 10, box.bottom - 1));
        }""", timeout=3000)
    phone.tap("#student-clear-search")
    expect(search).to_have_value("")
    expect(phone.locator("#student-status")).to_have_value("PUBLISHED")
    expect(phone.locator("#student-course-sort")).to_have_value("score")
    term = phone.locator("#student-term")
    expect(term).to_have_value("2026 秋季学期")
    rows = phone.locator(".student-courses tr[data-order]:visible")
    expect(rows).to_have_count(1)
    expect(rows).to_contain_text(["数据库应用"])
    phone.set_viewport_size({"width": 568, "height": 320})
    expect(search).to_be_in_viewport(ratio=1)
    expect(rows.first).to_be_in_viewport(ratio=1)
    phone.set_viewport_size({"width": 740, "height": 360})
    phone.select_option("#student-status", "UNPUBLISHED")
    expect(rows).to_have_count(2)
    term.select_option(label="未归入学期")
    expect(phone.locator("#student-clear-search")).to_have_text("清除学期")
    phone.tap("#student-clear-search")
    expect(term).to_have_value("")
    expect(rows).to_have_count(2)
    expect(phone.locator("#student-status")).to_have_value("UNPUBLISHED")

def test_roster_stays_in_reach_across_height_and_width_breakpoints(phone, extended):
    phone.goto(extended + "/#/login")
    login(phone, TEACHER)
    phone.goto(extended + SHEET)
    fields = phone.locator(".score-input")
    expect(fields).to_have_count(4)
    for width, height, minimum in [
        (412, 685, 4), (412, 686, 4), (412, 700, 4), (540, 640, 3),
        (601, 568, 2), (768, 568, 2), (791, 568, 2), (960, 640, 3),
        (390, 819, 4), (390, 820, 4), (390, 821, 4),
    ]:
        phone.set_viewport_size({"width": width, "height": height})
        expect(phone.locator("#focus-entry")).to_be_visible()
        assert fields.evaluate_all("""(fields, count) => {
            const footer = document.querySelector('.footbar').getBoundingClientRect();
            return fields.slice(0, count).every(el => {
                const r = el.getBoundingClientRect();
                return r.height >= 44 && r.bottom <= footer.top &&
                    [r.top+2, r.bottom-2].every(y => document.elementFromPoint(r.x+r.width/2,y)===el);
            });
        }""", minimum), (width, height)
    phone.tap("#sheet-filters")
    phone.fill("#score-search", "李静")
    phone.set_viewport_size({"width": 412, "height": 686})
    expect(phone.locator("#score-search")).to_be_focused()
    expect(phone.locator(".score-input:visible")).to_have_count(1)


def test_phone_bulk_add_from_class_picker_keeps_roster_and_link(phone):
    # This case changes membership. Keep the shared four-person class untouched.
    with isolated_server(verification_fixture=True) as base:
        url = base + "/#/teacher/courses/crs_01?group=grp_01b"
        phone.goto(base + "/#/login")
        login(phone, TEACHER)
        phone.goto(url)
        picker = phone.locator(".context-trigger")
        expect(phone.locator(".scholar-tools .context-trigger")).to_be_visible()
        expect(phone.locator("#bulk-top")).to_be_hidden()
        picker.tap()
        phone.tap("#bulk-btn")
        phone.select_option("#b-class", "cls_02")
        phone.tap("#b-preview-btn")
        expect(phone.locator("#b-run")).to_be_enabled()
        with phone.expect_response("**/crs_01/members") as refresh:
            phone.tap("#b-run")
        assert refresh.value.ok
        expect(phone.locator("#group-select")).to_have_value("grp_01b")
        expect(phone.locator(".score-input")).to_have_count(10)
        expect(phone).to_have_url(url)
        phone.reload()
        expect(phone.locator(".score-input")).to_have_count(10)
        picker.focus()
        phone.set_viewport_size({"width": 844, "height": 390})
        expect(phone.locator(".staff-actions .context-trigger")).to_be_focused()
        expect(phone.locator("#bulk-top")).to_be_visible()
        phone.set_viewport_size({"width": 320, "height": 568})
        expect(phone.locator(".scholar-tools .context-trigger")).to_be_focused()
        expect(phone.locator(".sheet-version")).to_have_count(1)


def test_small_phone_first_score_and_search(phone, extended):
    phone.set_viewport_size({"width": 320, "height": 568})
    phone.goto(extended + "/#/login")
    login(phone, TEACHER)
    phone.goto(extended + SHEET)
    first = phone.locator(".score-input").first
    expect(first).to_be_in_viewport(ratio=1)
    assert first.evaluate("""el => {
        const box = el.getBoundingClientRect();
        return box.bottom <= document.querySelector('.footbar').getBoundingClientRect().top;
    }""")
    toggle = phone.locator("#sheet-filters")
    expect(toggle).to_have_attribute("aria-expanded", "false")
    toggle.tap()
    phone.fill("#score-search", "李静")
    expect(phone.locator(".score-input:visible")).to_have_count(1)
    toggle.tap()
    expect(toggle).to_contain_text("已筛选 1 人")
    expect(phone.locator("#score-search")).to_be_hidden()
    phone.set_viewport_size({"width": 390, "height": 844})
    field = phone.locator("#score-search")
    expect(field).to_have_value("李静")
    expect(field).to_be_hidden()
    toggle.tap()
    field.focus()
    phone.set_viewport_size({"width": 320, "height": 340})
    expect(field).to_be_focused()
    expect(toggle).to_have_attribute("aria-expanded", "true")


@pytest.mark.parametrize("account", [STUDENT, TEACHER, ("admin01", "123456")])
def test_personal_menu_preserves_controls_and_focus_on_rotation(phone, extended, account):
    phone.goto(extended + "/#/login")
    login(phone, account)
    trigger = phone.locator("#personal-tools")
    panel = phone.locator("#account-options")
    expect(trigger).to_have_accessible_name(re.compile("个人菜单$"))
    expect(panel).to_be_hidden()
    trigger.press("Enter")
    expect(panel).to_be_visible()
    buttons = panel.locator("a,button")
    expect(buttons).to_have_count(4)
    assert buttons.evaluate_all("""els => els.every(el => {
        const r=el.getBoundingClientRect();
        return r.height>=44 && r.width>=44 && r.right<=innerWidth && r.bottom<=innerHeight;
    })""")
    panel.locator(".shan-switch").tap()
    expect(phone.locator("html")).to_have_attribute("data-light", "night")
    phone.keyboard.press("Escape")
    expect(panel).to_be_hidden()
    expect(trigger).to_be_focused()
    trigger.tap()
    panel.locator(".display-preferences").tap()
    expect(phone.locator(".display-dialog")).to_be_visible()
    phone.keyboard.press("Escape")
    expect(trigger).to_be_focused()
    trigger.tap()
    phone.touchscreen.tap(20, 16)
    expect(panel).to_be_hidden()
    trigger.tap()
    panel.locator(".userbar").focus()
    phone.set_viewport_size({"width": 1024, "height": 740})
    expect(trigger).to_have_count(0)
    expect(phone.locator(".scholar-tools > .userbar")).to_be_focused()
    expect(phone.locator(".scholar-tools > [data-logout]")).to_be_visible()
    phone.set_viewport_size({"width": 320, "height": 568})
    expect(trigger).to_be_focused()
    trigger.tap()
    panel.locator(".userbar").tap()
    expect(phone.locator(".shell")).to_have_attribute("data-route", "#/account/security")
    trigger.tap()
    panel.locator("[data-logout]").tap()
    expect(phone.locator("#loginName")).to_be_visible()

@pytest.mark.parametrize("status,action", [
    ("PUBLISHED", "#student-clear-search"),
    ("PASSED", "#clear-filter"),
])
def test_phone_search_recovery_with_filters_open(phone, extended, status, action):
    phone.set_viewport_size({"width": 320, "height": 568})
    phone.goto(extended + "/#/login")
    login(phone, STUDENT)
    phone.goto(extended + "/#/student/courses")
    phone.tap("#study-toggle")
    phone.select_option("#student-term", label="2026 秋季学期")
    phone.select_option("#student-status", status)
    expect(phone.locator("#student-match-count")).to_have_text(
        "0 / 4 门" if status == "PASSED" else "1 / 4 门"
    )
    expect(phone.locator("#student-status")).to_be_visible()
    expect(phone.locator("#student-course-sort")).to_be_in_viewport(ratio=1)
    search = phone.locator("#student-course-search")
    search.tap()
    phone.set_viewport_size({"width": 320, "height": 310})
    phone.keyboard.insert_text("线性代数")
    expect(search).to_be_focused()
    expect(phone.locator("#study-toggle")).to_have_attribute("aria-expanded", "false")
    button = phone.locator(action)
    expect(button).to_be_in_viewport(ratio=1)
    phone.wait_for_function("""selector => {
        const action = document.querySelector(selector);
        const box = action.getBoundingClientRect();
        const body = action.closest('.body').getBoundingClientRect();
        const field = document.querySelector('#student-course-search').getBoundingClientRect();
        return field.top >= body.top && box.height >= 44 && box.bottom <= body.bottom &&
            action.contains(document.elementFromPoint(box.left + 10, box.bottom - 1));
    }""", arg=action, timeout=3000)
    button.tap()
    if status == "PASSED":
        expect(phone.locator("#student-status")).to_have_value("ALL")
        expect(search).to_have_value("线性代数")
    else:
        expect(search).to_have_value("")
        expect(phone.locator("#student-status")).to_have_value(status)


@pytest.mark.parametrize("user,route,toggle,control", [
    (STUDENT, "/#/student/courses", "#study-toggle", "#student-status"),
    (TEACHER, SHEET, "#sheet-filters", "#score-search"),
])
def test_rotation_transfers_focus_from_hidden_button(phone, extended, user, route, toggle, control):
    phone.set_viewport_size({"width": 320, "height": 568})
    phone.goto(extended + "/#/login")
    login(phone, user)
    phone.goto(extended + route)
    phone.focus(toggle)
    expect(phone.locator(toggle)).to_be_focused()
    phone.set_viewport_size({"width": 740, "height": 360})
    expect(phone.locator(toggle)).to_be_hidden()
    field = phone.locator(control)
    expect(field).to_be_focused()
    expect(field).to_be_in_viewport(ratio=1)
    phone.wait_for_function("""() => {
        const el = document.activeElement;
        const r = el.getBoundingClientRect();
        return el.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2));
    }""", timeout=3000)

@pytest.mark.parametrize("tab", ["grades", "courses"])
def test_clear_empty_status_in_landscape_resets_filters_only(phone, extended, tab):
    phone.set_viewport_size({"width": 320, "height": 568})
    phone.goto(extended + "/#/login")
    login(phone, STUDENT)
    phone.goto(extended + "/#/student/" + tab)
    phone.tap("#study-toggle")
    phone.select_option("#student-term", label="2026 秋季学期")
    phone.select_option("#student-course-sort", "score")
    status = phone.locator("#student-status")
    status.select_option("PASSED")
    expect(phone.locator("#clear-filter")).to_be_visible()
    field = phone.locator("#student-course-search")
    field.tap()
    phone.set_viewport_size({"width": 320, "height": 310})
    phone.keyboard.insert_text("线性代数")
    phone.set_viewport_size({"width": 740, "height": 360})
    phone.tap("#clear-filter")
    expect(status).to_have_value("ALL")
    expect(status).to_be_focused()
    expect(phone.locator("#student-term")).to_have_value("")
    expect(phone.locator("#student-course-sort")).to_have_value("original")
    expect(field).to_have_value("线性代数")
    phone.set_viewport_size({"width": 320, "height": 568})
    phone.tap("#student-clear-search")
    expect(phone.locator("#student-match-count")).to_have_text("4 / 4 门")

def test_touch_landscape_course_targets_and_empty_hint(phone, extended):
    phone.goto(extended + "/#/login")
    login(phone, STUDENT)
    phone.goto(extended + "/#/student/courses")
    phone.set_viewport_size({"width": 844, "height": 390})
    for selector in ("#refresh-grades", "#student-status", ".student-courses .row-link"):
        box = phone.locator(selector).first.bounding_box()
        assert min(box["width"], box["height"]) >= 44
    phone.fill("#student-course-search", "无此课程")
    expect(phone.locator("#student-search-empty")).to_be_visible()
    expect(phone.locator(".reading-desk .study-hint")).to_be_hidden()
    phone.tap("#student-clear-search")
    expect(phone.locator(".reading-desk .study-hint")).to_be_visible()

@pytest.mark.parametrize("refresh", ["before", "during", "after"])
def test_transfer_dialog_and_return_focus_after_rotation(phone, extended, refresh):
    phone.set_viewport_size({"width": 320, "height": 568})
    phone.goto(extended + "/#/login")
    login(phone, ("admin01", "123456"))
    phone.goto(extended + "/#/campus/roster")
    trigger = phone.locator('[aria-label="为张伟转班"]')
    expect(trigger).to_be_visible()
    held = hold_request(phone, lambda: phone.fill("#stu-search", "张伟"),
                        "**/api/classes/*/students?*")

    def finish_search():
        held.continue_()
        expect(phone.locator("#student-count")).to_contain_text("匹配 1 条")

    if refresh == "before":
        finish_search()
    trigger.tap()
    target = phone.locator("#directory-transfer-class")
    expect(target).to_be_focused()
    if refresh == "during":
        finish_search()
    phone.set_viewport_size({"width": 568, "height": 320})
    expect(target).to_be_in_viewport(ratio=1)
    expect(phone.locator("#directory-transfer-cancel")).to_be_in_viewport(ratio=1)
    phone.keyboard.press("Escape")
    expect(trigger).to_be_focused()
    if refresh == "after":
        finish_search()
        expect(trigger).to_be_focused()
    expect(trigger).to_be_in_viewport(ratio=1)
    expect(phone.locator("#stu-search")).to_have_value("张伟")
    phone.wait_for_function("""() => {
        const el = document.activeElement;
        const r = el.getBoundingClientRect();
        return el.matches('[data-transfer-student]') &&
            r.bottom <= el.closest('.body').getBoundingClientRect().bottom &&
            el.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2));
    }""", timeout=3000)


@pytest.mark.parametrize("fault", [
    "wrong-mark", "changed-number", "repeated-row", "lost-row", "untouched-mark", "shrunk-list",
])
def test_save_checks_the_returned_students_and_marks(tab, extended, fault):
    """A successful PUT and matching version alone cannot verify a draft."""
    tab.goto(extended + "/#/login")
    login(tab, TEACHER)
    tab.goto(extended + SHEET)
    field = tab.locator(".score-input").first
    expect(field).to_be_visible()
    mark = "0" if field.input_value() not in ("0", "0.0") else "74.5"
    sid = field.get_attribute("data-student")
    writes, received = [], []
    tab.on("request", lambda request: writes.append(request) if request.method == "PUT" else None)

    def alter_read(route):
        response = route.fetch()
        data = response.json()
        row = next(r for r in data["scores"] if r["studentId"] == sid)
        received.append((data["version"], row["score"]))
        if fault == "wrong-mark":
            row["score"] = None
        elif fault == "changed-number":
            row["sno"] += "9"
        elif fault == "repeated-row":
            data["scores"][-1] = row
        elif fault == "untouched-mark":
            other = data["scores"][-1]
            other["score"] = 33 if other["score"] != 33 else 34
        elif fault == "shrunk-list":
            data["scores"].pop()
            data["total"] -= 1
            data["classTotal"] -= 1
        else:
            data["scores"].remove(row)
        route.fulfill(response=response, json=data)

    field.fill(mark)
    tab.route("**/scoresheets/grp_01a?*", alter_read, times=1)
    tab.click("#ws-save")
    expect(tab.locator("#ws-save")).not_to_have_text("暂存中…")
    assert len(received) == 1 and received[0][1] == float(mark)
    assert len(writes) == 1
    expect(tab.locator("#draft-indicator")).to_have_text("待核对", timeout=3000)
    expect(field).to_have_value(mark)
    expect(tab.locator("#draft-indicator .ink-seal")).to_have_count(0)
    expect(tab.locator("#check-draft")).to_be_focused()
    tab.keyboard.press("Control+s")
    expect(tab.locator("#draft-indicator")).to_have_text("已暂存")
    assert len(writes) == 1
    tab.reload()
    expect(field).to_have_value(mark)



def test_verified_save_after_filter_and_second_bad_read(tab, extended):
    """A mark can leave the active filter, including a legitimate zero."""
    tab.goto(extended + "/#/login")
    login(tab, TEACHER)
    tab.goto(extended + SHEET.replace("grp_01a", "grp_01b"))
    field = tab.locator('.score-input[data-student="stu_0201"]')
    expect(field).to_have_value("")
    tab.select_option("#score-filter", "missing")
    tab.click("#search-class")
    expect(tab.locator("#clear-class")).to_contain_text("1 人")
    writes, reads = [], []

    def record(req):
        if "/scoresheets/grp_01b" in req.url:
            (writes if req.method == "PUT" else reads).append(req.url)

    tab.on("request", record)
    field.fill("0")
    tab.click("#ws-save")
    expect(tab.locator("#clear-class")).to_contain_text("0 人")
    expect(tab.locator("#draft-indicator")).to_have_text("已暂存")
    assert len(writes) == 1 and any("pageSize=100" in url for url in reads)
    tab.click("#clear-class")
    expect(field).to_have_value("0")

    # Clearing zero is an explicit null. Corrupt the initial and recovery
    # displays while leaving the full-class verification read untouched.
    responses = []

    def bad_display(route):
        response = route.fetch()
        data = response.json()
        row = next(r for r in data["scores"] if r["studentId"] == "stu_0201")
        responses.append(row["score"])
        if len(responses) == 1:
            row["score"] = 0
        else:
            data["scores"] = []
        route.fulfill(response=response, json=data)

    tab.route("**/scoresheets/grp_01b?page=1&pageSize=50", bad_display, times=2)
    field.fill("")
    tab.click("#ws-save")
    check = tab.locator("#check-draft")
    expect(check).to_be_visible()
    check.click()
    expect(tab.locator("#ws-msg")).to_contain_text("未能核对")
    expect(field).to_have_value("")
    expect(tab.locator("#draft-indicator")).to_have_text("待核对")
    assert responses == [None, None]
    check.click()
    expect(tab.locator("#draft-indicator")).to_have_text("已暂存")
    assert len(writes) == 2
    tab.reload()
    expect(field).to_have_value("")



@pytest.mark.parametrize("fault", ["wrong-mark", "other-id", "read-error", "stale-ack", "lost-ack"])
@pytest.mark.parametrize("mode", ["extended", "core"])
def test_paste_verifies_before_success_and_rechecks_without_writing(tab, request, mode, fault):
    """Real PUT, one synthetic fault, then a read-only retry and a clean reload."""
    base = request.getfixturevalue(mode)
    tab.set_viewport_size({"width": 390, "height": 844})
    tab.goto(base + "/#/login")
    login(tab, TEACHER)
    tab.goto(base + SHEET)
    field = tab.locator('.score-input[data-student="stu_0101"]')
    expect(field).to_be_visible()
    target = "74.5" if field.input_value() == "0" else "0"
    tab.get_by_role("button", name="粘贴录分", exact=True).click()
    pasted = "2026010101\t" + target
    tab.fill("#paste-data", pasted)
    tab.click("#paste-review")
    expect(tab.locator("#paste-save")).to_be_enabled()
    writes, injected = [], []
    tab.on("request", lambda req: writes.append(req) if req.method == "PUT" else None)
    tab.evaluate("""() => {
        window.pasteNotices = [];
        const host = document.querySelector('#toast-host');
        new MutationObserver(() => window.pasteNotices.push(host.innerText))
            .observe(host,{childList:true,subtree:true,characterData:true});
    }""")

    def alter(route):
        response = route.fetch()
        assert response.ok
        data = response.json()
        injected.append(fault)
        if fault == "lost-ack":
            route.abort("internetdisconnected")
        elif fault == "read-error":
            route.fulfill(status=503, json={"message": "模拟读取中断"})
        else:
            if fault == "wrong-mark":
                row = next(r for r in data["scores"] if r["studentId"] == "stu_0101")
                assert row["score"] == float(target)
                row["score"] = None
            elif fault == "other-id":
                other = next(r for r in data["scores"] if r["studentId"] != "stu_0101")
                other["studentId"] = "not-on-the-roster"
            else:
                data["version"] += 1
            route.fulfill(response=response, json=data)

    tab.route(WRITE if fault.endswith("ack") else WRITE + "?*", alter, times=1)
    tab.click("#paste-save")
    expect(tab.locator("#paste-preview")).to_contain_text("核对", timeout=4000)
    expect(tab.locator("#paste-check")).to_be_enabled(timeout=4000)
    expect(tab.locator("#paste-save")).to_be_disabled()
    expect(tab.locator("#paste-data")).to_have_value(pasted)
    assert injected == [fault] and len(writes) == 1
    assert not any("已暂存" in t for t in tab.evaluate("window.pasteNotices"))
    tab.click("#paste-check")
    expect(tab.locator("#paste-data")).to_have_count(0)
    expect(field).to_have_value(target)
    assert len(writes) == 1
    tab.reload()
    expect(field).to_have_value(target)


def test_filtered_receipt_rejects_a_replaced_unedited_student(tab, extended):
    tab.goto(extended + "/#/login")
    login(tab, TEACHER)
    tab.goto(extended + SHEET)
    tab.fill("#score-search", "20260101")
    tab.click("#search-class")
    expect(tab.locator("#clear-class")).to_be_visible()
    field = tab.locator('.score-input[data-student="stu_0101"]')
    target = "83" if field.input_value() != "83" else "0"
    writes = []
    tab.on("request", lambda req: writes.append(req) if req.method == "PUT" else None)

    def replace(route):
        response = route.fetch()
        data = response.json()
        next(row for row in data["scores"] if row["studentId"] != "stu_0101")["studentId"] = "wrong-id"
        route.fulfill(response=response, json=data)

    tab.route(WRITE + "?*", replace, times=1)
    field.fill(target)
    tab.click("#ws-save")
    expect(tab.locator("#check-draft")).to_be_visible(timeout=4000)
    expect(field).to_have_value(target)
    tab.click("#check-draft")
    expect(tab.locator("#draft-indicator")).to_have_text("已暂存")
    assert len(writes) == 1
    tab.reload()
    expect(field).to_have_value(target)


@pytest.mark.parametrize("mode", ["extended", "core"])
@pytest.mark.parametrize("omitted", ["one", "all"])
def test_shortened_filtered_receipt_preserves_input_until_read_back(tab, request, mode, omitted):
    base = request.getfixturevalue(mode)
    tab.goto(base + "/#/login")
    login(tab, TEACHER)
    tab.goto(base + SHEET)
    tab.fill("#score-search", "20260101")
    tab.click("#search-class")
    expect(tab.locator("#clear-class")).to_contain_text("4 人")
    inputs = tab.locator(".score-input")
    expect(inputs).to_have_count(4)
    field = tab.locator('.score-input[data-student="stu_0101"]')
    target = "86.5" if field.input_value() != "86.5" else "0"
    writes, truncated = [], []
    tab.on("request", lambda req: writes.append(req) if req.method == "PUT" else None)

    def shorten(route):
        response = route.fetch()
        data = response.json()
        if "q=" in route.request.url and writes and len(truncated) < 2:
            assert data["classTotal"] == data["total"] == 4
            data["scores"] = data["scores"][:-1] if omitted == "one" else []
            data["total"] = len(data["scores"])
            truncated.append(data["total"])
        route.fulfill(response=response, json=data)

    tab.route(WRITE + "?*", shorten)
    field.fill(target)
    tab.click("#ws-save")
    check = tab.locator("#check-draft")
    expect(check).to_be_visible()
    check.click()
    expect(tab.locator("#ws-msg")).to_contain_text("未能核对")
    expect(tab.locator("#draft-indicator")).to_have_text("待核对")
    expect(inputs).to_have_count(4)
    expect(field).to_have_value(target)
    check.click()
    expect(tab.locator("#draft-indicator")).to_have_text("已暂存")
    assert len(writes) == 1 and truncated == ([3, 3] if omitted == "one" else [0, 0])
    tab.reload()
    expect(inputs).to_have_count(4)
    expect(field).to_have_value(target)


def test_short_phone_complete_third_course_and_status(phone, extended):
    phone.set_viewport_size({"width": 320, "height": 568})
    phone.goto(extended + "/#/login")
    login(phone, STUDENT)
    phone.goto(extended + "/#/student/courses")
    row = phone.locator(".student-courses tbody tr").filter(has_text="DB-201")
    expect(row.locator(".chip")).to_have_text("未通过")
    assert row.evaluate("""el => {
        const stop = document.querySelector('.rail').getBoundingClientRect().top;
        return el.getBoundingClientRect().bottom <= stop &&
            el.querySelector('.row-link').getBoundingClientRect().height >= 44;
    }""")


def test_classroom_locked_sheet_offers_no_change_action(tab, core):
    tab.goto(core + "/#/login")
    login(tab, TEACHER)
    tab.goto(core + "/#/teacher/courses/crs_03?group=grp_03a")
    expect(tab.locator(".published-notice")).to_contain_text("永久只读")
    expect(tab.locator(".published-actions a")).to_have_count(0)
    expect(tab.locator(".published-actions [data-note]").first).to_be_attached()


@pytest.mark.parametrize("width,height", [(320, 568), (390, 844)])
def test_first_published_mark_is_above_navigation(phone, extended, width, height):
    phone.set_viewport_size({"width": width, "height": height})
    phone.goto(extended + "/#/login")
    login(phone, STUDENT)
    mark = phone.locator(".student-courses .result-number").filter(has_text="42.0")
    if width == 320:
        zero = phone.locator(".student-courses .result-number").filter(has_text="0.0")
        expect(zero).to_have_count(1)
        assert zero.evaluate("""e => e.parentElement.getBoundingClientRect().bottom <=
            document.querySelector('.rail').getBoundingClientRect().top""")
    expect(mark).to_be_visible()
    assert mark.evaluate("""e => {
        const box = e.getBoundingClientRect();
        return box.top >= 0 && box.bottom < document.querySelector('.rail').getBoundingClientRect().top
            && e.parentElement.contains(document.elementFromPoint(box.left+box.width/2, box.top+box.height/2));
    }""")


@pytest.mark.parametrize('core_mode', [False, True])
def test_combined_search_keeps_zero_after_neighbor_leaves(tab, core_mode):
    """When 59.9 becomes 60 the other failing student must still be shown."""
    with isolated_server(*fixture_args(), f"--app.core-teaching={str(core_mode).lower()}",
                         env=server_env(os.environ, True)) as base:
        tab.goto(base + "/#/login")
        login(tab, TEACHER)
        tab.goto(base + SHEET)
        tab.fill("#score-search", "20260101")
        tab.select_option("#score-filter", "failed")
        tab.click("#search-class")
        expect(tab.locator("#clear-class")).to_contain_text("2 人")
        field = tab.locator('.score-input[data-student="stu_0103"]')
        zero = tab.locator('.score-input[data-student="stu_0102"]')
        expect(field).to_have_value("59.9")
        expect(zero).to_have_value("0")
        writes, lost = [], []
        tab.on("request", lambda r: writes.append(r) if r.method == "PUT" else None)

        def lose_zero(route):
            response = route.fetch()
            body = response.json()
            if writes and "filter=failed" in route.request.url and len(lost) < 2:
                assert body["total"] == 1 and body["scores"][0]["studentId"] == "stu_0102"
                lost.append(body["scores"][0]["score"])
                body.update(total=0, scores=[])
            route.fulfill(response=response, json=body)

        tab.route(WRITE + "?*", lose_zero)
        field.fill("60")
        tab.click("#ws-save")
        retry = tab.locator("#check-draft")
        expect(retry).to_be_visible()
        retry.click()
        expect(tab.locator("#ws-msg")).to_contain_text("未能核对")
        expect(field).to_have_value("60")
        expect(tab.locator("#draft-indicator")).to_have_text("待核对")
        retry.click()
        expect(tab.locator("#clear-class")).to_contain_text("1 人")
        expect(zero).to_have_value("0")
        expect(field).to_have_count(0)
        assert len(writes) == 1 and lost == [0, 0]
        tab.reload()
        expect(field).to_have_value("60")
        expect(zero).to_have_value("0")


def test_schedule_notice_moves_off_grade_inputs(phone, extended):
    phone.set_viewport_size({"width": 320, "height": 568})
    phone.goto(extended + "/#/login")
    login(phone, TEACHER)
    phone.evaluate("""() => {
        toast('课表或授课范围已更新，请核对最新安排。', false, true, 'calendar');
        location.hash = '#/teacher/courses/crs_01?group=grp_01a';
    }""")
    expect(phone.locator('.sheet-calendar')).to_contain_text("授课范围已更新")
    expect(phone.locator('#toast-host [data-notice-kind=calendar]')).to_have_count(0)
    last = phone.locator('.score-input').last
    last.tap()
    expect(last).to_be_focused()
    assert last.evaluate("""input => {
        const r = input.getBoundingClientRect();
        return document.elementFromPoint(r.x+r.width/2,r.y+r.height/2) === input;
    }""")


def test_short_phone_keeps_four_marks_above_save_bar(phone, extended):
    phone.set_viewport_size({"width": 320, "height": 568})
    phone.goto(extended + "/#/login")
    login(phone, TEACHER)
    phone.goto(extended + SHEET)
    fields = phone.locator(".score-input")
    expect(fields).to_have_count(4)
    for i in range(4):
        number = phone.locator('tr[data-row] td.mono').nth(i)
        expect(number).to_be_in_viewport(ratio=1)
        expect(fields.nth(i)).to_have_accessible_name(re.compile(re.escape(number.inner_text())))
    assert fields.evaluate_all("""fields => {
        const bar = document.querySelector('.footbar').getBoundingClientRect();
        return fields.every(field => {
            const b = field.getBoundingClientRect();
            return b.height >= 44 && b.bottom <= bar.top &&
                document.elementFromPoint(b.left+b.width/2, b.top+b.height/2) === field;
        });
    }""")
