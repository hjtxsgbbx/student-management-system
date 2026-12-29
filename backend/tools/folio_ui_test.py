"""UI regressions. Run with pytest against a packaged JAR and disposable H2 databases."""
import base64
import os
import re

import pytest
from playwright.sync_api import expect

from e2e_test import hold_request, route_steps
from enterprise_ui_test import STUDENT, TEACHER, browser, login  # noqa: F401
from local_test_server import fixture_args, server_env, test_server as isolated_server

SHEET = "/#/teacher/courses/crs_01?group=grp_01a"
WRITE = "**/api/teacher/courses/crs_01/scoresheets/grp_01a"


@pytest.fixture(scope="module")
def service_group():
    """Reuse only the current mode. Switching databases closes the old JVM first."""
    from contextlib import ExitStack

    with ExitStack() as active:
        mode = address = None

        def acquire(requested):
            nonlocal mode, address
            if requested is not None and mode == requested:
                return address
            mode = address = None
            active.close()
            if requested is None:
                return isolated_server
            address = active.enter_context(isolated_server(
                *fixture_args(), f"--app.core-teaching={requested}", env=server_env(os.environ, True)))
            mode = requested
            return address

        yield acquire


@pytest.fixture()
def core(service_group):
    return service_group("true")


@pytest.fixture()
def extended(service_group):
    return service_group("false")


@pytest.fixture()
def exclusive(service_group):
    # Tests that mutate the seeded class need their own short-lived database.
    return service_group(None)


def test_mode_change_closes_previous_server_before_the_next_start(monkeypatch):
    from contextlib import contextmanager
    from contextlib import closing

    events = []

    @contextmanager
    def fake(*args, **kwargs):
        name = args[-1].split("=")[-1]
        events.append(("start", name))
        try:
            yield name
        finally:
            events.append(("stop", name))

    monkeypatch.setitem(globals(), "isolated_server", fake)
    with closing(service_group.__wrapped__()) as lifecycle:
        get = next(lifecycle)
        assert get("true") == get("true") == "true"
        assert get("false") == "false"
        with pytest.raises(RuntimeError, match="interrupted"):
            with get(None)("dedicated"):
                raise RuntimeError("interrupted")
        assert get("false") == "false"
    assert events == [(event, mode) for mode in ("true", "false", "dedicated", "false")
                      for event in ("start", "stop")]


@pytest.fixture()
def tab(browser):
    context = browser.new_context(locale="zh-CN", reduced_motion="reduce")
    try:
        page = context.new_page()
        page.set_default_timeout(10000)
        yield page
    finally:
        context.close()


@pytest.mark.parametrize("where", ["new_page", "set_default_timeout"])
def test_tab_releases_browser_context_if_setup_fails(where):
    from unittest.mock import Mock

    fake = Mock()
    ctx = fake.new_context.return_value
    failing = ctx.new_page if where == "new_page" else ctx.new_page.return_value.set_default_timeout
    original = RuntimeError("setup failed")
    failing.side_effect = original
    with pytest.raises(RuntimeError) as caught:
        next(tab.__wrapped__(fake))
    assert caught.value is original
    ctx.close.assert_called_once_with()


@pytest.mark.parametrize("account,path,expected,other", [
    (TEACHER, "/teacher/dashboard", ".core-home", "/student/grades"),
    (STUDENT, "/student/grades", ".core-reader .student-courses", "/teacher/dashboard"),
])
def test_classroom_entry_uses_server_path_and_survives_reload(tab, core, account, path, expected, other):
    errors = []
    tab.on("pageerror", lambda err: errors.append(str(err)))
    tab.on("response", lambda res: errors.append(res.url) if res.status >= 400
           and res.request.resource_type in ("stylesheet", "image", "script", "document") else None)
    tab.set_viewport_size({"width": 320, "height": 568})
    tab.goto(core + "/#/login")
    # Classroom students have no visible navigation rail on small screens.
    tab.fill("#loginName", account[0])
    tab.fill("#password", account[1])
    with tab.expect_response("**/api/auth/login") as signed_in:
        tab.click("#login-btn")
    assert signed_in.value.json()["redirectTo"] == path
    expect(tab).to_have_url(core + path, timeout=2500)
    expect(tab.locator(expected)).to_be_visible()
    assert tab.reload().ok
    expect(tab.locator(expected)).to_be_visible()
    expect(tab).to_have_url(core + path)
    if account == TEACHER:
        tab.locator('.core-entries a[href="#/teacher/courses"]').click()
        expect(tab).to_have_url(core + "/#/teacher/courses")
        expect(tab.locator(".course-card .course-open").first).to_be_visible()
        tab.go_back()
        expect(tab).to_have_url(core + path)
        expect(tab.locator(expected)).to_be_visible()
        tab.go_forward()
        expect(tab).to_have_url(core + "/#/teacher/courses")
        expect(tab.locator(".course-card .course-open").first).to_be_visible()
        tab.go_back()
        expect(tab).to_have_url(core + path)
        expect(tab.locator(expected)).to_be_visible()
    # A clean bookmark must never decide the user's role.
    requests = []
    tab.on("request", lambda r: requests.append(r.url) if "/api/" + other.split("/")[1] + "/" in r.url else None)
    assert tab.goto(core + other).ok
    expect(tab).to_have_url(core + path)
    expect(tab.locator(expected)).to_be_visible()
    assert not requests and not errors
    tab.goto(core + "/#" + path)
    expect(tab.locator(expected)).to_be_visible()
    expect(tab).to_have_url(core + path)
    tab.context.clear_cookies()
    tab.reload()
    expect(tab).to_have_url(core + "/#/login")
    expect(tab.locator("#loginName")).to_be_visible()
    expect(tab.locator(".shell")).to_have_count(0)
    assert not errors


def test_read_back_without_second_write(tab, core):
    tab.goto(core + "/#/login")
    login(tab, TEACHER)
    tab.goto(core + SHEET)
    first = tab.locator(".score-input").first
    writes = []
    tab.on("request", lambda request: writes.append(request) if request.method == "PUT" else None)
    first.fill("82.5")
    # Keep both interceptors in place while the app handles consecutive failures.
    put_steps = route_steps(tab, WRITE)
    get_steps = route_steps(tab, WRITE + "?*")
    put_steps.append(lambda r: r.abort("internetdisconnected"))
    tab.click("#ws-save")
    expect(tab.locator("#check-draft")).to_be_visible()
    assert not put_steps and len(writes) == 1
    expect(tab.locator("#draft-indicator .ink-seal")).to_have_count(0)
    expect(first).to_have_value("82.5")
    get_steps.append(lambda r: r.abort())
    tab.click("#check-draft")
    expect(tab.locator("#ws-msg")).to_contain_text("未能核对")
    assert not get_steps
    first.press("Control+s")
    expect(tab.locator("#ws-msg")).to_contain_text("尚未保存")
    expect(first).to_have_value("82.5")
    assert len(writes) == 1

    def lose_ack(route):
        result = route.fetch()
        assert result.ok
        route.abort("internetdisconnected")

    put_steps.append(lose_ack)
    tab.click("#ws-save")
    tab.click("#check-draft")
    expect(tab.locator("#draft-indicator")).to_have_text("已暂存")
    expect(first).to_have_value("82.5")
    assert not put_steps and len(writes) == 2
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
    # The student's number itself ends in 101. Check marks and identity separately.
    expect(tab.locator("#ws-msg")).not_to_contain_text(re.compile(r"(?<![0-9])101(?![0-9])"))
    expect(tab.locator(".pending-receipt li span")).to_contain_text("2026010101")
    expect(tab.locator(".pending-receipt li strong")).to_have_text("79.7 分")
    expect(first).not_to_have_attribute("aria-invalid", "true")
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
    expect(tab.locator("#ws-confirm")).to_be_hidden()
    expect(tab.locator("#ws-save")).to_be_hidden()
    # Guard even a direct event sent by a stale shortcut on the hidden control.
    tab.locator("#ws-confirm").dispatch_event("click")
    expect(tab.locator(".publish-dialog")).to_have_count(0)
    expect(tab.locator("#check-draft")).to_be_focused()
    tab.click("#check-draft")
    expect(tab.locator(".score-conflict")).to_contain_text("89.6")
    expect(target).to_have_value(original)
    expect(tab.locator("#keep-mine")).to_be_enabled()


def test_peer_writes_during_disconnect(tab, core):
    tab.set_viewport_size({"width": 320, "height": 568})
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
    expect(tab.locator("#ws-confirm")).to_be_hidden()
    expect(tab.locator("#ws-save")).to_have_accessible_name("核对差异")
    assert tab.locator(".score-conflict [data-overlap] small").first.evaluate(
        "node => parseFloat(getComputedStyle(node).fontSize) >= 12 && node.scrollWidth <= node.clientWidth + 1")
    tab.click("#ws-save")
    expect(tab.locator("#conflict-title")).to_be_in_viewport(ratio=1)
    expect(first).to_have_value("73.5")
    peer.reload()
    expect(peer.locator(".score-input").first).to_have_value("69.5")


@pytest.mark.parametrize("width,height,lines", [(320, 700, 4), (390, 844, 4)])
def test_small_gradebook_and_progress(tab, core, width, height, lines):
    tab.set_viewport_size({"width": width, "height": height})
    tab.goto(core + "/#/login")
    login(tab, TEACHER)
    def open_search():
        search = tab.locator("#board-search")
        expect(search).to_be_attached()
        if search.is_hidden():
            toggle = tab.locator("#board-filter-toggle")
            expect(toggle).to_be_visible()
            toggle.click()
            expect(toggle).to_have_attribute("aria-expanded", "true")
        expect(search).to_be_visible()
        return search

    tab.get_by_text("查看各班录入进度", exact=True).click()
    search = open_search()
    search.fill("JavaWeb")
    expect(search).to_have_value("JavaWeb")
    search.fill("")
    expect(tab).to_have_url(core + "/#/teacher/dashboard?view=progress")
    tab.reload()
    expect(open_search()).to_have_value("")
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


def _requested_asset(tab, filename):
    # A data-feature marker alone is not a loaded stylesheet or script.
    tag, attr = ('link[rel="stylesheet"]', 'href') if filename.endswith('.css') else ('script', 'src')
    return tab.locator(', '.join(
        f'{tag}[{attr}="{prefix}{filename}"], {tag}[{attr}^="{prefix}{filename}?"]'
        for prefix in ('/', '')
    ))


def test_login_only_loads_needed_features_and_recovers(tab, extended):
    tab.goto(extended + "/#/login")
    for name in ("student-catalog", "staff", "score-editor", "weekly-planner", "gradebook",
                 "chapters", "course-art", "volumes", "daybook"):
        assert not _requested_asset(tab, f'{name}.js').count()
    for name in ("teaching-polish", "chapters", "library", "ink", "enterprise"):
        assert not _requested_asset(tab, f'{name}.css').count()
    tab.route("**/student-catalog.js*", lambda route: route.abort(), times=1)
    tab.route("**/ink.css*", lambda route: route.abort(), times=1)
    with tab.expect_event('requestfailed', predicate=lambda req: '/ink.css' in req.url):
        tab.fill("#loginName", STUDENT[0])
    expect(_requested_asset(tab, 'enterprise.css')).to_have_count(1)
    tab.fill("#password", STUDENT[1])
    tab.click("#login-btn")
    tab.click("#retry-workspace")
    expect(tab.locator("#student-course-search")).to_be_visible()
    expect(_requested_asset(tab, 'ink.css')).to_have_count(1)
    expect(_requested_asset(tab, 'enterprise.css')).to_have_count(1)
    assert _requested_asset(tab, 'student-catalog.js').count() == 1
    assert not _requested_asset(tab, 'score-editor.js').count()
    assert not _requested_asset(tab, 'staff.js').count()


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
    assert _requested_asset(tab, 'schedule.js').count() == 1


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
    guide = phone.locator(".mean-guide")
    guide.locator("summary").press("Enter")
    expect(guide.locator(".mean-equation")).to_be_visible()
    search.focus()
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
    expect(guide.locator(".mean-equation")).to_be_visible()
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
    expect(guide.locator(".mean-equation")).to_be_visible()
    phone.locator('.metric-link[href="#/student/grades"]').tap()
    expect(search).to_have_value("")
    expect(rows).to_have_count(4)
    expect(phone.locator(".study-title h1")).to_be_focused()
    expect(guide.locator(".mean-equation")).to_be_visible()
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


def test_empty_status_keeps_enrollment_in_the_course_header(phone, extended, tmp_path):
    phone.set_viewport_size({"width": 320, "height": 568})
    phone.goto(extended + "/#/login")
    login(phone, STUDENT)
    phone.goto(extended + "/#/student/courses")
    phone.tap("#study-toggle")
    phone.select_option("#student-status", "PASSED")
    expect(phone.locator("#clear-filter")).to_be_visible()
    expect(phone.locator(".bookstage")).to_have_count(0)
    link = phone.locator('.study-links a[href="#/campus/enroll"]')
    link.focus()
    for width in (320, 390, 940, 320):
        phone.set_viewport_size({"width": width, "height": 740})
        phone.wait_for_function("""mobile => !!document.querySelector(
            '.study-title .study-links a[href="#/campus/enroll"]') === mobile""", arg=width <= 700)
        expect(link).to_be_focused()
        if width <= 700:
            title = phone.locator(".study-title h1").bounding_box()
            count = phone.locator("#student-match-count").bounding_box()
            assert title["y"] + title["height"] <= count["y"] + 1
            assert abs(title["x"] - count["x"]) < 1
            assert link.bounding_box()["height"] >= 44
            assert link.evaluate("""el=>{
                const r=el.getBoundingClientRect();
                return el.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));
            }""")
            phone.screenshot(path=tmp_path / f"status-empty-{width}.png")
    phone.tap("#clear-filter")
    expect(phone.locator(".bookstage")).to_be_visible()
    expect(phone.locator(".study-title .study-links a")).to_be_visible()
    link.tap()
    expect(phone).to_have_url(extended + "/#/campus/enroll")


def test_enrollment_stays_with_course_header_and_reading_with_the_book(phone, extended, tmp_path):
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
        detail = first.locator(".row-link")
        a, b, c = book.bounding_box(), enroll.bounding_box(), detail.bounding_box()
        assert b["y"]+b["height"] <= phone.locator("#student-course-search").bounding_box()["y"]
        assert min(a["height"], b["height"], c["height"]) >= 44
        assert abs(a["y"]-c["y"]) < 3 and a["x"]+a["width"] <= c["x"], (width, a, c)
        assert enroll.evaluate("el => !!el.closest('.study-title')")
        for action in (book, enroll, detail):
            assert action.evaluate("""el => {
                const b=el.getBoundingClientRect();
                return el.contains(document.elementFromPoint(b.left+b.width/2,b.top+b.height/2));
            }""")
        if width in (320, 390):
            phone.screenshot(path=tmp_path / f"catalog-{width}.png")
        assert phone.evaluate("document.documentElement.scrollWidth<=innerWidth")
    phone.set_viewport_size({"width": 320, "height": 568})
    search = phone.locator("#student-course-search")
    search.fill("无匹配名称")
    expect(phone.locator(".bookstage")).to_be_hidden()
    expect(enroll).to_be_visible()
    search.fill("DB-201")
    expect(phone.locator(".book-caption strong")).to_have_text("数据库应用")
    enroll.focus()
    for width in (1024, 390):
        phone.set_viewport_size({"width": width, "height": 760})
        assert enroll.evaluate("(el, compact) => !!el.closest('.study-title') === compact", width < 701)
        expect(enroll).to_be_focused()
    phone.screenshot(path=tmp_path / "catalog-one.png")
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


def test_desktop_home_shows_all_approval_actions_and_keeps_term(tab, extended):
    tab.set_viewport_size({"width": 1366, "height": 768})
    tab.goto(extended + "/#/login")
    login(tab, ("admin01", "123456"))
    tasks = tab.locator(".office-tasks .edu-jump")
    expect(tasks).to_have_count(4)
    for width, height in [(1366, 768), (1280, 720), (1440, 900)]:
        tab.set_viewport_size({"width": width, "height": height})
        assert tab.locator("[data-office-term]").evaluate("""s => {
            const title=document.createRange();
            title.selectNodeContents(s.parentElement.firstChild);
            return title.getClientRects().length===1;
        }""")
        assert tasks.evaluate_all("""links => links.every(link => {
            const r=link.getBoundingClientRect();
            return r.top >= 0 && r.bottom <= innerHeight && r.height>=44 &&
                link.contains(document.elementFromPoint(r.left+r.width/2,r.bottom-5));
        })"""), (width, height)
    term = tab.locator("[data-office-term]")
    term.select_option("term_autumn")
    scoped = tab.locator('.office-tasks a[href*="alerts?termId=term_autumn"]')
    expect(scoped).to_be_in_viewport(ratio=1)
    scoped.click()
    expect(tab.locator('[data-area="alerts"]')).to_be_visible()
    expect(term).to_have_value("term_autumn")
    tab.go_back()
    expect(tasks).to_have_count(4)
    expect(term).to_have_value("term_autumn")


def test_short_phone_opens_alerts_in_selected_term(phone, extended):
    phone.set_viewport_size({"width": 320, "height": 568})
    phone.goto(extended + "/#/login")
    login(phone, ("admin01", "123456"))
    tasks = phone.locator(".office-tasks")
    expect(tasks.locator("header")).to_contain_text("成绩与考次暂无待审")
    expect(tasks.locator("a[data-pending]")).to_have_count(0)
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


def test_class_name_is_readable_before_switch_and_after_cancel(phone, extended):
    names = {"grp_01a": "二〇二六级计算机应用技术与软件开发实验方向一班",
             "grp_01b": "二〇二六级计算机应用技术与软件开发实验方向二班"}

    def rename(route):
        reply = route.fetch()
        roster = reply.json()
        for group in roster["groups"]:
            if group["groupId"] in names:
                group["className"] = names[group["groupId"]]
        route.fulfill(response=reply, json=roster)

    phone.goto(extended + "/#/login")
    login(phone, TEACHER)
    phone.route("**/api/teacher/courses/crs_01/members", rename)
    phone.goto(extended + SHEET)
    field = phone.locator(".score-input").first
    picker = phone.get_by_role("combobox", name="班级分组")
    label = phone.locator(".sheet-group-name")

    def check(group):
        expect(picker).to_have_value(group)
        expect(label).to_have_text(names[group])
        expect(label).to_be_visible()
        assert label.evaluate("""el => {
            const select = document.querySelector('#group-select');
            const box = select.getBoundingClientRect();
            const text = document.createRange();
            text.selectNodeContents(el);
            return text.getClientRects().length >= 1 && box.height >= 44 &&
                [...text.getClientRects()].every(r => r.left >= box.left-1 && r.right <= box.right+1 &&
                    r.top >= box.top-1 && r.bottom <= box.bottom+1) &&
                document.elementFromPoint(box.x + box.width/2, box.y + box.height/2) === select &&
                document.documentElement.scrollWidth <= innerWidth+1;
        }""")

    for width, height in [(320, 568), (390, 844)]:
        phone.set_viewport_size({"width": width, "height": height})
        check("grp_01a")
    field.fill("62.5")
    picker.select_option("grp_01b")
    phone.locator('.decision-dialog [value="cancel"]').tap()
    check("grp_01a")
    expect(field).to_have_value("62.5")
    picker.select_option("grp_01b")
    phone.locator('.decision-dialog [value="accept"]').tap()
    check("grp_01b")
    phone.set_viewport_size({"width": 1024, "height": 640})
    expect(label).to_be_hidden()
    expect(picker).to_have_css("opacity", "1")
    expect(picker).to_have_value("grp_01b")
    phone.set_viewport_size({"width": 320, "height": 568})
    check("grp_01b")


def test_phone_bulk_add_from_class_picker_keeps_roster_and_link(exclusive, phone):
    # This case changes membership. Keep the shared four-person class untouched.
    with exclusive(verification_fixture=True) as base:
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
    expect(phone.locator("#next-unfilled span")).to_be_visible()
    expect(phone.locator(".page-intro .draft-audience")).to_be_visible()
    expect(phone.locator(".page-intro .draft-audience")).to_contain_text("学生不可见")
    _touch_target(phone.locator("#next-unfilled"))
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
    rows = phone.locator(".student-courses tbody tr[data-ink-key]:visible")
    expect(rows).to_have_count(4)
    identities = "items => items.map(item => item.dataset.inkKey)"
    initial = rows.evaluate_all(identities)
    assert len(set(initial)) == 4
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
    expect(field).to_have_value("")
    expect(rows).to_have_count(4)
    assert rows.evaluate_all(identities) == initial
    # A plain grade list reports its total. The book index always shows the visible count and total.
    expect(phone.locator("#student-match-count")).to_have_text("4 门" if tab == "grades" else "4 / 4 门")
    if tab == "grades":
        expect(phone.locator(".study-summary .summary-scope")).to_be_hidden()
        expect(phone.locator(".study-summary .metric dd").last).to_have_text("21.0")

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


@pytest.mark.parametrize('core_mode', [False, True], ids=['extended', 'classroom'])
@pytest.mark.parametrize('height,contents,lower_ids,changed,readback', [
    pytest.param(568, '学号,成绩\n2026010101,0\n2026010102,0\n2026010103,59.8\n2026010104,0',
                 ['2026010103', '2026010104'],
                 [{'studentId': 'stu_0101', 'score': 0},
                  {'studentId': 'stu_0103', 'score': 59.8},
                  {'studentId': 'stu_0104', 'score': 0}],
                 ['0', '0', '59.8', '0'], id='four-with-header'),
    pytest.param(844, '2026010101\t81', [],
                 [{'studentId': 'stu_0101', 'score': 81}],
                 ['81', '0', '59.9', '60'], id='one-without-header'),
])
def test_preview_zero_and_decreases_survive_an_independent_teacher_session(
        exclusive, tab, browser, core_mode, height, contents, lower_ids, changed, readback):
    """Use an untouched H2 class. Verify a real save from a separately signed-in window."""
    with exclusive(*fixture_args(), f"--app.core-teaching={str(core_mode).lower()}",
                         env=server_env(os.environ, True)) as base:
        tab.set_viewport_size({"width": 320, "height": height})
        tab.goto(base + "/#/login")
        login(tab, TEACHER)
        tab.goto(base + SHEET)
        tab.get_by_role("button", name="粘贴录分", exact=True).click()
        writes = []
        tab.on("request", lambda req: writes.append(req.post_data_json)
               if req.method == "PUT" and "/scoresheets/" in req.url else None)
        tab.fill("#paste-data", contents)
        tab.click("#paste-review")
        expect(tab.locator("#paste-save")).to_be_enabled()
        if lower_ids:
            expect(tab.locator(".paste-summary")).to_contain_text("其中 2 人降分")
        else:
            expect(tab.locator(".paste-summary .paste-lower")).to_have_count(0)
        expect(tab.locator("#paste-changes tr:has(.paste-lower) .mono")).to_have_text(lower_ids)
        assert tab.locator(".paste-dialog").evaluate("el => el.scrollWidth <= el.clientWidth")
        assert tab.locator("#paste-sno").evaluate("el => el.scrollWidth <= el.clientWidth")
        expect(tab.locator("#paste-save")).to_be_in_viewport(ratio=1)
        assert not writes
        with tab.expect_response(lambda r: r.request.method == "PUT" and "/scoresheets/" in r.url) as saved:
            tab.click("#paste-save")
        assert saved.value.ok and saved.value.json()["version"] == writes[0]["version"] + 1
        expect(tab.locator("#paste-data")).to_have_count(0)
        assert len(writes) == 1
        if core_mode:
            # A classroom draft carries the full sheet and identifies intentional edits.
            assert writes[0]["editedStudentIds"] == [row["studentId"] for row in changed]
            assert writes[0]["scores"] == [
                {"studentId": f"stu_010{index}", "score": float(score)}
                for index, score in enumerate(readback, start=1)
            ]
        else:
            assert "editedStudentIds" not in writes[0]
            assert writes[0]["scores"] == changed
        with browser.new_context(locale="zh-CN", reduced_motion="reduce") as other:
            reader = other.new_page()
            reader.goto(base + "/#/login")
            login(reader, TEACHER)
            reader.goto(base + SHEET)
            for index, expected in enumerate(readback, start=1):
                field = reader.locator(f'.score-input[data-student="stu_010{index}"]')
                expect(field).to_have_value(expected)
        assert len(writes) == 1


@pytest.mark.parametrize("core_mode", [False, True])
def test_conflict_retry_requires_a_complete_and_ordered_roster(exclusive, tab, core_mode, tmp_path):
    """After a 409, an edited mark alone cannot certify a filtered page."""
    # Both windows edit seeded marks. Do not carry them into other tests.
    with exclusive(*fixture_args(), f"--app.core-teaching={str(core_mode).lower()}",
                         env=server_env(os.environ, True)) as base:
        _check_conflict_receipt(tab, base, tmp_path, filtered=True)
        _check_conflict_receipt(tab, base, tmp_path, filtered=False)


def _check_conflict_receipt(tab, base, tmp_path, *, filtered):
    if filtered:
        tab.goto(base + "/#/login")
        login(tab, TEACHER)
        tab.goto(base + SHEET)
        tab.fill("#score-search", "20260101")
        tab.click("#search-class")
        expect(tab.locator("#clear-class")).to_contain_text("4 人")
    else:
        tab.reload()
        expect(tab.locator("#clear-class")).to_have_count(0)
    mark = '.score-input[data-student="stu_0101"]'
    neighbor = '.score-input[data-student="stu_0102"]'
    field = tab.locator(mark)
    mine = "82" if field.input_value() != "82" else "81"
    field.fill(mine)
    writes, altered = [], []

    def record(req):
        if req.method == "PUT":
            writes.append(req)

    tab.on("request", record)

    def alter_receipt(route):
        response = route.fetch()
        data = response.json()
        assert data["total"] == 4 and ("q=" in route.request.url) == filtered
        if filtered:
            kept = [r for r in data["scores"] if r["studentId"] != "stu_0102"]
            assert len(kept) == 3
            data.update(total=len(kept), recorded=sum(r["score"] is not None for r in kept), scores=kept)
        else:
            rows = data["scores"]
            rows[2], rows[3] = rows[3], rows[2]
        altered.append(data["version"])
        route.fulfill(response=response, json=data)

    peer = tab.context.new_page()
    try:
        peer.goto(base + SHEET)
        other = peer.locator(neighbor)
        expect(other).to_be_visible()
        theirs = "35" if other.input_value() != "35" else "0"
        other.fill(theirs)
        with peer.expect_response(lambda r: r.request.method == "PUT") as saved:
            peer.click("#ws-save")
        assert saved.value.ok
        expect(peer.locator("#draft-indicator")).to_have_text("已暂存")
        tab.bring_to_front()
        with tab.expect_response(lambda r: r.request.method == "PUT") as stale:
            tab.click("#ws-save")
        assert stale.value.status == 409 and stale.value.json()["error"] == "STALE_VERSION"
        expect(tab.locator("#conflict-title")).to_be_visible()
        tab.route(WRITE + "?*", alter_receipt, times=1)
        with tab.expect_response(lambda r: r.request.method == "PUT") as retried:
            tab.click("#keep-mine")
        assert retried.value.ok
        check = tab.locator("#check-draft")
        expect(check).to_be_visible(timeout=4500)
        receipt = tab.locator(".pending-receipt")
        expect(receipt).to_contain_text("2026010101")
        expect(receipt.locator("strong")).to_have_text(mine + " 分")
        expect(tab.locator(".record-state").filter(has_text="待核对")).to_have_count(1)
        expect(field).to_have_value(mine)
        expect(tab.locator("#draft-indicator")).to_have_text("待核对")
        tab.screenshot(path=tmp_path / ("conflict-read.png" if filtered else "conflict-order.png"))
        check.click()
        expect(tab.locator("#draft-indicator")).to_have_text("已暂存")
        expect(receipt).to_have_count(0)
        if filtered:
            expect(tab.locator("#clear-class")).to_contain_text("4 人")
        assert tab.locator(".score-input").evaluate_all("nodes => nodes.map(n => n.dataset.student)") == [
            "stu_0101", "stu_0102", "stu_0103", "stu_0104"]
        expect(field).to_have_value(mine)
        expect(tab.locator(neighbor)).to_have_value(theirs)
        peer.reload()
        expect(peer.locator(mark)).to_have_value(mine)
        expect(peer.locator(neighbor)).to_have_value(theirs)
        assert altered == [retried.value.json()["version"]] and len(writes) == 2
    finally:
        tab.remove_listener("request", record)
        peer.close()


def _only_check(phone):
    action = phone.locator(".foot-actions button:visible")
    expect(action).to_have_count(1)
    expect(action).to_have_accessible_name("联网核对")
    expect(action).to_have_attribute("aria-describedby", "check-reason check-help")
    _touch_target(action)
    expect(phone.locator("#ws-save")).to_be_hidden()
    expect(phone.locator("#ws-confirm")).to_be_hidden()
    expect(phone.locator(".publish-dialog")).to_have_count(0)


@pytest.mark.parametrize("changed_again", [False, True], ids=["accepted", "revised"])
def test_recheck_after_accepting_server_zero(tab, core, tmp_path, changed_again):
    """A lost GET must not turn a deliberately discarded mark back into a proposal."""
    tab.set_viewport_size(dict(width=320, height=568))
    tab.goto(core + "/#/login")
    login(tab, TEACHER)
    headers = tab.evaluate("Store.headers()")

    def api(path, **data):
        reply = tab.request.fetch(core + "/api/" + path, headers=headers,
                                  method="POST" if data else "GET", data=data or None)
        assert reply.ok, (path, reply.status)
        return reply.json()

    tag = "2" if changed_again else "1"
    cls = api("classes", name="核对保留零分" + tag)["classId"]
    course = "teacher/courses/" + api("teacher/courses", name="回读核对", code="ACK-" + tag)["courseId"]
    ids = [api("student-accounts", name="李明", sno="2026122901" + tag + str(i),
               classId=cls)["studentId"] for i in (1, 2)]
    for student in ids:
        api(course + "/members", studentId=student)
    sheet = course + "/scoresheets/" + api(course + "/members")["groups"][0]["groupId"]
    url = core + "/#/" + course + "?group=" + sheet.split("/")[-1]
    peer = tab.context.new_page()
    sent = []

    def on_request(r):
        if r.method == "PUT" and r.url.endswith(sheet):
            sent.append(r.post_data_json)

    try:
        for page, scores in [(tab, ["72", "89"]), (peer, ["0", "83"])]:
            page.goto(url)
            for student, score in zip(ids, scores):
                page.locator(f'.score-input[data-student="{student}"]').fill(score)
        peer.click("#ws-save")
        expect(peer.locator("#draft-indicator")).to_have_text("已暂存")
        tab.bring_to_front()
        tab.click("#ws-save")
        choice = tab.locator(f'[data-use-server="{ids[0]}"]')
        choice.check()
        tab.click("#keep-mine")
        dialog = tab.locator(".decision-dialog")
        expect(dialog).to_contain_text("保留 0")
        tab.screenshot(path=tmp_path / "decision.png")
        tab.route("**/" + sheet + "?*", lambda route: route.fulfill(
            status=503, json={"message": "暂存后首次查询中断"}), times=1)
        tab.on("request", on_request)
        with tab.expect_response(lambda r: r.request.method == "PUT") as write:
            dialog.locator("[value=accept]").click()
        assert write.value.ok and len(sent) == 1
        assert sent[0]["editedStudentIds"] == [ids[1]]
        expect(tab.locator("#check-draft")).to_be_visible()
        first = tab.locator(f'.score-input[data-student="{ids[0]}"]')
        if changed_again:
            # Return to the original empty value. That still differs from the chosen zero.
            first.fill("")
        tab.click("#check-draft")
        expect(tab.locator("#check-draft")).to_have_count(0)
        tab.screenshot(path=tmp_path / "verified.png")
        if changed_again:
            expect(tab.locator("#conflict-title")).to_be_visible()
            expect(first).to_have_value("")
            expect(choice).not_to_be_checked()
            help_text = tab.locator("#conflict-help")
            expect(help_text).to_contain_text("暂存 2 项，其中 1 项有差异")
            choice.check()
            expect(help_text).to_contain_text("暂存 1 项，其中 0 项有差异")
            choice.uncheck()
            tab.click("#keep-mine")
            expect(dialog).to_contain_text("暂存 2 项，其中 1 项有差异")
            dialog.locator("[value=cancel]").click()
            assert len(sent) == 1
        else:
            expect(tab.locator("#draft-indicator")).to_have_text("已暂存", timeout=2000)
            expect(first).to_have_value("0")
            expect(tab.locator("#conflict-title")).to_have_count(0)
        assert len(sent) == 1
        assert [r["score"] for r in api(sheet)["scores"]] == [0, 89]
    finally:
        tab.remove_listener("request", on_request)
        peer.close()


def test_only_matching_sheet_metadata_can_release_the_draft(tab, extended, tmp_path):
    """Identical student rows and marks do not prove the response came from this search."""
    tab.goto(extended + "/#/login")
    login(tab, TEACHER)
    tab.goto(extended + SHEET)
    tab.fill("#score-search", "20260101")
    tab.click("#search-class")
    expect(tab.locator("#clear-class")).to_contain_text("4 人")
    field = tab.locator('.score-input[data-student="stu_0104"]')
    mark = "62" if field.input_value() != "62" else "63"
    field.fill(mark)
    writes, faults = [], []
    tab.on("request", lambda req: writes.append(req) if req.method == "PUT" else None)

    def mismatch(route):
        response = route.fetch()
        body = response.json()
        if "q=20260101" in route.request.url:
            assert body["classTotal"] == body["total"] == body["matchedOf"] == 4
            if not faults:
                body["query"] = "202601"
                faults.append("query")
            else:
                body["matchedOf"] += 1
                faults.append("matchedOf")
        else:
            assert body["classRecorded"] == 3
            body["classRecorded"] = 4
            faults.append("classRecorded")
        route.fulfill(response=response, json=body)

    tab.route(WRITE + "?*", mismatch)
    tab.click("#ws-save")
    check = tab.locator("#check-draft")
    expect(check).to_be_focused()
    expect(field).to_have_value(mark)
    assert faults == ["query"]
    check.press("Enter")
    expect(tab.locator("#ws-msg")).to_contain_text("未能核对")
    expect(check).to_be_focused()
    assert faults == ["query", "classRecorded"]
    tab.unroute(WRITE + "?*", mismatch)
    # Allow the unfiltered roster, change only the search denominator on the next page.
    tab.route("**/scoresheets/grp_01a?*q=20260101*", mismatch, times=1)
    with tab.expect_response("**/scoresheets/grp_01a?*q=20260101*"):
        check.press("Enter")
    expect(check).to_be_focused()
    expect(tab.locator("#draft-indicator")).to_have_text("待核对")
    assert faults == ["query", "classRecorded", "matchedOf"]
    tab.screenshot(path=tmp_path / "bad-summary.png")
    check.press("Enter")
    expect(tab.locator("#draft-indicator")).to_have_text("已暂存")
    expect(tab.locator("#class-progress")).to_have_text("3 / 4")
    expect(tab.locator("#clear-class")).to_contain_text("4 人")
    expect(tab.locator("#next-unfilled")).to_be_enabled()
    expect(tab.locator("#ws-confirm")).to_be_visible()
    expect(field).to_have_value(mark)
    tab.reload()
    expect(field).to_have_value(mark)
    assert len(writes) == 1


def test_pending_receipt_identifies_each_sent_mark_on_phone(phone, extended, tmp_path):
    """Keep the submitted values readable across a later edit, even with a narrow viewport."""
    phone.set_viewport_size({"width": 320, "height": 568})
    phone.goto(extended + "/#/login")
    login(phone, TEACHER)
    phone.goto(extended + SHEET.replace("grp_01a", "grp_01b"))
    first, second = (phone.locator(f'.score-input[data-student="stu_020{i}"]') for i in (1, 2))
    expect(first).to_be_visible()
    first.fill("0" if first.input_value() != "0" else "70")
    second.fill("" if second.input_value() else "0")
    sent = [first.input_value(), second.input_value()]
    writes = []
    phone.on("request", lambda r: writes.append(r) if r.method == "PUT" else None)
    phone.route("**/scoresheets/grp_01b?*", lambda route: route.fulfill(
        status=503, json={"error": "TEMPORARY", "message": "稍后再试"}), times=1)
    phone.tap("#ws-save")
    retry = phone.locator("#check-draft")
    expect(retry).to_be_focused()
    _only_check(phone)
    expect(phone.locator(".check-reference .error-reference")).to_be_hidden()
    phone.locator(".check-reference summary").tap()
    expect(phone.locator(".check-reference .error-reference")).to_contain_text("TEMPORARY")
    phone.locator(".check-reference summary").tap()
    receipt = phone.locator(".pending-receipt")
    expect(receipt.locator("summary")).to_have_text("查看本次提交的 2 人")
    receipt.locator("summary").tap()
    lines = receipt.locator("li")
    expect(lines).to_have_count(2)
    for i, value in enumerate(sent):
        expect(lines.nth(i)).to_contain_text(f"202601020{i + 1}")
        expect(lines.nth(i).locator("strong")).to_have_text(value + " 分" if value else "清空成绩")
    pending = phone.locator(".record-state").filter(has_text="待核对")
    expect(pending).to_have_count(2)
    retry.scroll_into_view_if_needed()
    _touch_target(retry)
    assert receipt.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    phone.screenshot(path=tmp_path / "pending-phone.png")
    phone.set_viewport_size({"width": 568, "height": 320})
    _only_check(phone)
    phone.wait_for_function("""() => {
        const r=document.querySelector('.pending-receipt ul').getBoundingClientRect();
        return r.top >= 45 && r.bottom <= document.querySelector('.footbar').getBoundingClientRect().top;
    }""", timeout=3000)
    phone.screenshot(path=tmp_path / "pending-landscape.png")
    phone.set_viewport_size({"width": 320, "height": 568})
    first.fill("67")
    expect(lines.first.locator("strong")).to_have_text(sent[0] + " 分")
    first.fill(sent[0])
    retry.tap()
    expect(receipt).to_have_count(0)
    expect(pending).to_have_count(0)
    expect(phone.locator("#draft-indicator")).to_have_text("已暂存")
    expect(phone.locator("#ws-confirm")).to_be_visible()
    expect(phone.locator("#ws-save")).to_be_visible()
    expect(retry).to_have_count(0)
    phone.reload()
    expect(first).to_have_value(sent[0])
    expect(second).to_have_value(sent[1])
    assert len(writes) == 1


@pytest.mark.parametrize("basic", [True, False], ids=["classroom", "extended"])
def test_filtered_mark_crosses_pages_without_a_second_write(tab, browser, exclusive, tmp_path, basic):
    with exclusive(*fixture_args(), f"--app.core-teaching={str(basic).lower()}", env=server_env(os.environ, True)) as base:
        _filtered_cross_page(tab, browser, base, tmp_path, basic)


def _filtered_cross_page(tab, browser, core, tmp_path, basic):
    """A second matching student replaces the edited one. Fail only the first class read-back."""
    import json
    from urllib.parse import parse_qs, urlsplit

    tab.goto(core + "/#/login")
    login(tab, TEACHER)
    headers = tab.evaluate("Store.headers()")

    def api(path, verb="GET", **payload):
        response = tab.request.fetch(core + "/api/" + path, headers=headers, method=verb, data=payload or None)
        assert response.ok, (path, response.status)
        return response.json()

    prefix = "20261229810"
    cls = api("classes", "POST", name="跨页筛选班")["classId"]
    course = "teacher/courses/" + api("teacher/courses", "POST", name="跨页录分", code="BAND-32")["courseId"]
    students = []
    for i, name in enumerate(("林平", "陆鸣", "林平"), 1):
        uid = api("student-accounts", "POST", name=name, sno=prefix + str(i), classId=cls)["studentId"]
        api(course + "/members", "POST", studentId=uid)
        students.append(uid)
    group = api(course + "/members")["groups"][0]["groupId"]
    sheet = course + "/scoresheets/" + group
    seed = [{"studentId": uid, "score": mark} for uid, mark in zip(students, (59.9, 0, 59.9), strict=True)]
    version = api(sheet, "PUT", version=api(sheet)["version"], scores=seed)["version"]
    writes, history, restored = [], [], []
    browsing = False

    def read_page(route):
        # Use a two-student display page. Full roster reads retain their native page size.
        url = route.request.url.replace("pageSize=50", "pageSize=2")
        response = route.fetch(url=url)
        assert response.ok and route.request.method == "GET"
        data = response.json()
        query = parse_qs(urlsplit(url).query)
        view = "page" if data["pageSize"] == 2 else "search" if query.get("q") else "all"
        if writes:
            assert data["version"] == version + 1
            before = data["version"]
            if view == "all" and not any(item["view"] == "all" for item in history):
                data["version"] = version
            log = restored if browsing else history
            log.append(dict(view=view, actual=before, shown=data["version"],
                            students=[r["studentId"] for r in data["scores"]]))
        route.fulfill(response=response, json=data)

    tab.route("**/" + sheet + "?*", read_page)
    tab.on("request", lambda r: writes.append(r.post_data_json) if r.method == "PUT" and r.url.endswith(sheet) else None)
    tab.goto(core + "/#/" + course + "?group=" + group)
    fields = tab.locator(".score-input")
    expect(fields).to_have_count(2)
    tab.fill("#score-search", prefix)
    tab.select_option("#score-filter", "failed")
    tab.click("#search-class")
    expect(tab.locator("#clear-class")).to_contain_text("3 人")
    pagination = tab.locator(".sheet-pages")
    expect(pagination).to_be_visible()
    expect(pagination).to_contain_text("第 1 / 2 页")
    expect(tab.locator("#tally-scope")).to_have_text("本页已录")
    expect(fields.first).to_have_attribute("data-student", students[0])
    expect(fields.last).to_have_attribute("data-student", students[1])
    expect(fields.first).to_have_value("59.9")
    expect(fields.last).to_have_value("0")
    fields.first.fill("60")
    tab.click("#ws-save")
    retry = tab.locator("#check-draft")
    expect(retry).to_be_focused()
    expect(tab.locator("#draft-indicator")).to_have_text("待核对")
    expect(fields.first).to_have_value("60")
    expect(fields.last).to_have_value("0")
    expect(tab.locator("#class-progress")).to_have_text("待核对")
    expect(tab.locator("#clear-class")).to_have_text("清除全班筛选")
    expect(tab.locator("#score-result")).to_have_text("当前显示 1 人")
    expect(tab.locator("#tally-scope")).to_have_text("原页已录")
    expect(tab.locator("#score-summary")).to_contain_text("原页已录 2 / 2")
    expect(pagination).to_be_hidden()
    expect(tab.get_by_role("button", name="下一页", exact=True)).to_have_count(0)
    expect(tab.locator(".score-input:visible")).to_have_count(1)
    assert len(writes) == 1
    if basic:
        assert writes[0]["editedStudentIds"] == students[:1]
        assert [r["score"] for r in writes[0]["scores"]] == [60, 0, 59.9]
    else:
        assert writes[0]["scores"] == [{"studentId": students[0], "score": 60}]
    assert [r["view"] for r in history] == ["page", "all"] and history[0]["students"] == students[1:]
    tab.screenshot(path=tmp_path / "unconfirmed.png")
    toggle = tab.locator("#toggle-analysis")
    expect(toggle).to_have_accessible_name("原页分析")
    toggle.click()
    chart = tab.locator("#sheet-analysis")
    expect(chart).to_be_visible()
    expect(chart).to_have_accessible_name("原页分析")
    expect(chart.locator("#analysis-basis")).to_have_text("待核对，按原页输入统计，含筛选隐藏的 1 人")
    expect(chart.locator("#sheet-average")).to_have_text("30.0")
    expect(chart.locator("#sheet-rate")).to_have_text("50.0%")
    expect(chart.locator(".score-bins b")).to_have_text(["1", "1", "0", "0"])
    tab.screenshot(path=tmp_path / "analysis-before.png")
    retry.focus()
    retry.press("Enter")
    expect(tab.locator("#draft-indicator")).to_have_text("已暂存")
    expect(tab.locator("#clear-class")).to_contain_text("2 人")
    expect(tab.locator("#class-progress")).to_have_text("3 / 3")
    expect(tab.locator(".score-input:visible")).to_have_count(2)
    expect(fields.first).to_have_attribute("data-student", students[1])
    expect(fields.last).to_have_attribute("data-student", students[2])
    expect(fields.first).to_have_value("0")
    expect(fields.last).to_have_value("59.9")
    expect(pagination).to_have_count(0)
    expect(tab.locator("#tally-scope")).to_have_text("本页已录")
    expect(toggle).to_have_accessible_name("本页分析")
    expect(chart).to_be_visible()
    expect(chart).to_have_accessible_name("本页分析")
    expect(chart.locator("#analysis-basis")).to_be_hidden()
    expect(chart.locator("#sheet-average")).to_have_text("30.0")
    expect(chart.locator("#sheet-rate")).to_have_text("0.0%")
    expect(chart.locator(".score-bins b")).to_have_text(["2", "0", "0", "0"])
    tab.screenshot(path=tmp_path / "analysis-after.png")
    toggle.click()
    tab.screenshot(path=tmp_path / "replaced.png")
    # Reset the filter, then prove the original multi-page roster can still be browsed.
    browsing = True
    tab.click("#clear-class")
    expect(pagination).to_be_visible()
    expect(pagination).to_contain_text("第 1 / 2 页")
    expect(fields.first).to_have_attribute("data-student", students[0])
    expect(fields.first).to_have_value("60")
    pagination.get_by_role("button", name="下一页").click()
    expect(pagination).to_contain_text("第 2 / 2 页")
    expect(fields).to_have_count(1)
    expect(fields.first).to_have_attribute("data-student", students[2])
    expect(fields.first).to_have_value("59.9")
    tab.screenshot(path=tmp_path / "next.png")
    pagination.get_by_role("button", name="上一页").click()
    expect(pagination).to_contain_text("第 1 / 2 页")
    expect(fields.last).to_have_attribute("data-student", students[1])
    expect(fields.last).to_have_value("0")
    assert [r["students"] for r in restored] == [students[:2], students[2:], students[:2]]
    with browser.new_context(locale="zh-CN", reduced_motion="reduce") as peer:
        page = peer.new_page()
        page.goto(core + "/#/login")
        login(page, TEACHER)
        page.goto(core + "/#/" + course + "?group=" + group)
        marks = page.locator(".score-input")
        expect(marks).to_have_count(3)
        for i, mark in enumerate(["60", "0", "59.9"]):
            expect(marks.nth(i)).to_have_attribute("data-student", students[i])
            expect(marks.nth(i)).to_have_value(mark)
        page.screenshot(path=tmp_path / "peer.png")
    stored = api(sheet)
    assert len(writes) == 1 and stored["version"] == version + 1
    assert [r["studentId"] for r in stored["scores"]] == students
    assert [r["score"] for r in stored["scores"]] == [60, 0, 59.9]
    assert [r["view"] for r in history[2:]].count("all") == 1
    assert all(r["shown"] == version + 1 for r in history[2:])
    (tmp_path / "replay.json").write_text(json.dumps(dict(
        classroom=basic, students=students, before=version, after=stored["version"], writes=writes,
        reads=history, restored=restored, scores=[r["score"] for r in stored["scores"]]), indent=2), encoding="utf8")


@pytest.mark.parametrize("basic", [True, False], ids=["classroom", "extended"])
def test_roster_version_change_during_page_two_keeps_the_pending_draft(tab, exclusive, tmp_path, basic):
    """Commit another teacher session's change between two real pages of a 101-person read."""
    with exclusive(*fixture_args(), f"--app.core-teaching={str(basic).lower()}", env=server_env(os.environ, True)) as base:
        with tab.context.browser.new_context() as other, tab.context.browser.new_context() as verification:
            _race_roster_read(tab, base, tmp_path, basic, other.request, verification.request)


def _race_roster_read(tab, base, tmp_path, basic, other, verification):
    import json
    from urllib.parse import parse_qs, urlsplit

    tab.goto(base + "/#/login")
    expect(tab.locator("#loginName")).to_be_visible(timeout=25000)
    login(tab, TEACHER)
    primary = (tab.request, tab.evaluate("Store.headers()"))

    def api(path, method="GET", auth=primary, **payload):
        client, headers = auth
        resp = client.fetch(base + "/api/" + path, headers=headers, method=method, data=payload or None)
        assert resp.ok, (path, resp.status)
        return resp.json()

    def new_session(client):
        # These API clients use separate cookie jars from the teacher's active browser.
        result = api("auth/login", "POST", (client, {}), loginName=TEACHER[0], password=TEACHER[1])
        return client, {"Authorization": "Bearer " + result["token"]}

    peer = new_session(other)
    cohort = api("classes", "POST", name="整班回查班")["classId"]
    course = "teacher/courses/" + api("teacher/courses", "POST", name="整班回查", code="SHEET-101")["courseId"]
    prefix = "209912290"
    roster = [dict(sno=prefix + f"{n:03}", name="林平" if n in (1, 101) else f"示例学生{n}") for n in range(1, 102)]
    for batch in (roster[:100], roster[100:]):
        created = api("student-accounts/import", "POST", students=batch, classId=cohort, dryRun=False)
        assert len(created["accounts"]) == len(batch)
    members = course + "/members:bulk"
    preview = api(members, "POST", classId=cohort, dryRun=True)["preview"]
    assert api(members, "POST", classId=cohort, dryRun=False, preview=preview)["added"] == 101
    group = api(course + "/members")["groups"][0]["groupId"]
    sheet = course + "/scoresheets/" + group

    def read_all(auth):
        data = [api(sheet + f"?page={i}&pageSize=100", auth=auth) for i in (1, 2)]
        assert data[0]["version"] == data[1]["version"] and [len(d["scores"]) for d in data] == [100, 1]
        return data[0]["version"], data[0]["scores"] + data[1]["scores"]

    first, original = read_all(primary)
    assert [r["sno"] for r in original] == [r["sno"] for r in roster]
    ids = [r["studentId"] for r in original]
    seed = [dict(studentId=uid, score=59.9 if i in (0, 100) else 0 if i == 1 else 75)
            for i, uid in enumerate(ids)]
    version = api(sheet, "PUT", version=first, scores=seed)["version"]
    writes, peer_writes, reads = [], [], []

    def read_at_boundary(route):
        query = parse_qs(urlsplit(route.request.url).query)
        page = int(query["page"][0])
        full = query.get("pageSize") == ["100"] and not query.get("q")
        if writes and full and page == 2 and not peer_writes:
            assert reads[-1]["page"] == 1 and reads[-1]["version"] == version + 1
            # Change the other, same-name student's mark through a separate login.
            changed = [dict(row) for row in seed]
            changed[0]["score"], changed[-1]["score"] = 60, 55
            payload = dict(version=version + 1, scores=changed if basic else changed[-1:])
            if basic:
                payload["editedStudentIds"] = ids[-1:]
            saved = api(sheet, "PUT", peer, **payload)
            peer_writes.append(dict(student=ids[-1], score=55, version=saved["version"]))
        response = route.fetch()
        assert response.ok
        data = response.json()
        if writes and full:
            reads.append(dict(page=page, version=data["version"], ids=[s["studentId"] for s in data["scores"]]))
        route.fulfill(response=response)

    tab.route("**/" + sheet + "?*", read_at_boundary)
    tab.on("request", lambda r: writes.append(r.post_data_json) if r.method == "PUT" and r.url.endswith(sheet) else None)
    tab.goto(base + "/#/" + course + "?group=" + group)
    tab.fill("#score-search", prefix)
    tab.select_option("#score-filter", "failed")
    tab.click("#search-class")
    expect(tab.locator("#clear-class")).to_contain_text("3 人")
    inputs = tab.locator(".score-input")
    expect(inputs).to_have_count(3)
    expect(inputs.first).to_have_attribute("data-student", ids[0])
    expect(inputs.last).to_have_attribute("data-student", ids[-1])
    inputs.first.fill("60")
    tab.click("#ws-save")
    retry = tab.locator("#check-draft")
    expect(retry).to_be_focused(timeout=12000)
    assert len(writes) == len(peer_writes) == 1
    assert [r["version"] for r in reads] == [version + 1, version + 2]
    expect(tab.locator("#class-progress")).to_have_text("待核对")
    expect(tab.locator("#draft-indicator")).to_have_text("待核对")
    expect(inputs.first).to_have_value("60")
    expect(inputs.last).to_have_value("59.9")
    expect(tab.locator(".pending-receipt")).to_contain_text(roster[0]["sno"])
    tab.screenshot(path=tmp_path / "mixed.png")
    tab.locator("#toggle-analysis").click()
    expect(tab.locator("#analysis-title")).to_have_text("原页分析")
    expect(tab.locator("#sheet-average")).to_have_text("40.0")
    expect(tab.locator("#analysis-basis")).to_contain_text("含筛选隐藏的 1 人")
    tab.screenshot(path=tmp_path / "original.png")
    retry.focus()
    retry.press("Enter")
    expect(tab.locator("#draft-indicator")).to_have_text("已暂存", timeout=12000)
    expect(tab.locator("#class-progress")).to_have_text("101 / 101")
    expect(tab.locator("#analysis-title")).to_have_text("本页分析")
    expect(tab.locator("#sheet-average")).to_have_text("27.5")
    expect(tab.locator("#analysis-basis")).to_be_hidden()
    expect(inputs).to_have_count(2)
    for i, (uid, value) in enumerate([(ids[1], "0"), (ids[-1], "55")]):
        expect(inputs.nth(i)).to_have_attribute("data-student", uid)
        expect(inputs.nth(i)).to_have_value(value)
    tab.screenshot(path=tmp_path / "verified.png")
    after, stored = read_all(new_session(verification))
    assert len(writes) == 1 and after == version + 2
    assert [r["page"] for r in reads] == [1, 2, 1, 2]
    assert [r["version"] for r in reads[2:]] == [after, after]
    assert [r["studentId"] for r in stored] == ids
    scores = [r["score"] for r in stored]
    assert scores == [60, 0] + [75] * 98 + [55]
    (tmp_path / "roster.json").write_text(json.dumps(dict(
        classroom=basic, students=ids, before=version, after=after, primary=writes,
        peer=peer_writes, pages=reads, stored=scores), indent=2), encoding="utf8")


def test_filtered_save_and_retry_protect_a_zero_that_left_the_band(tab, extended, tmp_path):
    """A consistent but incorrect display and full read must not confirm a second edit."""
    tab.goto(extended + "/#/login")
    login(tab, TEACHER)
    tab.goto(extended + SHEET)
    tab.fill("#score-search", "20260101")
    tab.select_option("#score-filter", "failed")
    tab.click("#search-class")
    expect(tab.locator("#clear-class")).to_contain_text("2 人")
    field = tab.locator('.score-input[data-student="stu_0103"]')
    zero = tab.locator('.score-input[data-student="stu_0102"]')
    expect(field).to_have_value("59.9")
    expect(zero).to_have_value("0")
    writes, full_reads = [], []
    tab.on("request", lambda r: writes.append(r) if r.method == "PUT" else None)

    def substitute(route):
        response = route.fetch()
        body = response.json()
        if writes:
            if "filter=failed" in route.request.url:
                assert body["total"] == 1 and body["scores"][0]["studentId"] == "stu_0102"
                body.update(total=0, recorded=0, scores=[])
            else:
                row = next(r for r in body["scores"] if r["studentId"] == "stu_0102")
                if "q=" not in route.request.url:
                    full_reads.append(row["score"])
                row["score"] = 70
        route.fulfill(response=response, json=body)

    tab.route(WRITE + "?*", substitute)
    field.fill("60")
    tab.click("#ws-save")
    retry = tab.locator("#check-draft")
    expect(retry).to_be_visible()
    retry.click()
    expect(tab.locator("#ws-msg")).to_contain_text("未能核对", timeout=2500)
    expect(tab.locator("#draft-indicator")).to_have_text("待核对")
    expect(field).to_have_value("60")
    expect(zero).to_have_value("0")
    assert full_reads == [0, 0]
    receipt = tab.locator(".pending-receipt")
    expect(receipt).to_contain_text("王强 · 2026010103")
    expect(receipt.locator("strong")).to_have_text("60 分")
    tab.screenshot(path=tmp_path / "band-check.png")
    tab.unroute(WRITE + "?*", substitute)
    retry.click()
    expect(tab.locator("#clear-class")).to_contain_text("1 人")
    expect(tab.locator("#draft-indicator")).to_have_text("已暂存")
    expect(zero).to_have_value("0")
    tab.reload()
    expect(field).to_have_value("60")
    expect(zero).to_have_value("0")
    assert len(writes) == 1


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
def test_combined_search_keeps_zero_after_neighbor_leaves(exclusive, tab, core_mode):
    """When 59.9 becomes 60 the other failing student must still be shown."""
    with exclusive(*fixture_args(), f"--app.core-teaching={str(core_mode).lower()}",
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


def test_enlarged_first_mark_and_final_error_on_short_phone(phone, extended):
    from phone_readability import GROW
    phone.set_viewport_size({"width": 320, "height": 568})
    phone.goto(extended + "/#/login")
    login(phone, TEACHER)
    phone.goto(extended + SHEET)
    fields = phone.locator(".score-input")
    expect(fields).to_have_count(4)
    phone.evaluate("document.fonts.ready")
    phone.evaluate(GROW, 1.5)
    assert phone.locator('tr[data-row] td.mono').first.evaluate("""el => {
        const range=document.createRange();
        range.selectNodeContents(el);
        return range.getClientRects().length===1 && el.scrollWidth<=el.clientWidth+1;
    }""")
    assert fields.first.evaluate("""field => {
        const r=field.closest('tr').getBoundingClientRect(), input=field.getBoundingClientRect();
        return r.top>=0 && r.bottom<=document.querySelector('.footbar').getBoundingClientRect().top &&
            document.elementFromPoint(input.x+input.width/2,input.y+input.height/2)===field;
    }""")
    fields.last.tap()
    fields.last.fill("101")
    expect(fields.last).to_have_attribute("aria-invalid", "true")
    expect(fields.last).to_be_in_viewport(ratio=1)
    expect(phone.locator(".score-problem").last).to_be_in_viewport(ratio=1)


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


@pytest.mark.parametrize('width,height', [(320, 568), (390, 844)])
def test_today_shows_the_next_event_once_without_losing_time_or_room(phone, extended, width, height):
    phone.set_viewport_size({"width": width, "height": height})
    phone.clock.set_fixed_time("2026-12-14T08:00:00")
    phone.goto(extended + "/#/login")
    login(phone, STUDENT)
    sessions = [
        dict(session_id="talk-1", course_id="crs_01", course_name="分布式系统",
             session_date="2026-12-15", starts_at="09:00", ends_at="11:00",
             kind="EXAM", room="明德楼 302"),
        dict(session_id="talk-2", course_id="crs_01", course_name="分布式系统",
             session_date="2026-12-16", starts_at="13:00", ends_at="14:00",
             kind="CLASS", room="A106"),
    ]
    phone.route('**/api/campus/overview', lambda r: r.fulfill(json={'unread': 0, 'sessions': sessions}))
    phone.goto(extended + "/#/student/today")
    lead = phone.locator('.daybook .next-session')
    expect(lead).to_have_attribute('href', '#/campus/exams?session=talk-1')
    for text in ('分布式系统', '12/15', '09:00', '11:00', '明德楼 302'):
        expect(lead).to_contain_text(text)
    following = phone.locator('.daybook .agenda-row')
    expect(following).to_have_count(1)
    expect(following).to_contain_text('A106')
    expect(following).not_to_contain_text('明德楼 302')
    following.tap()
    expect(phone.locator('.daybook .lead')).to_contain_text('A106')
    expect(phone.locator('[data-day][aria-pressed=true]')).to_be_focused()
    phone.locator('[data-day]').first.tap()
    expect(lead).to_be_visible()
    expect(following).to_have_count(1)
    assert phone.evaluate('document.documentElement.scrollWidth<=innerWidth')


@pytest.mark.parametrize("search", [False, True], ids=["whole", "matching-class"])
def test_first_missing_page_does_not_point_to_a_complete_page(tab, core, tmp_path, search):
    """Use a two-row API page to expose the page boundary with just three synthetic students."""
    tab.goto(core + "/#/login")
    login(tab, TEACHER)
    headers = tab.evaluate("Store.headers()")

    def api(path, **data):
        response = tab.request.fetch(core + "/api/" + path, headers=headers,
                                     method="POST" if data else "GET", data=data or None)
        assert response.ok, (path, response.status)
        return response.json()

    suffix = "S" if search else "A"
    prefix = "20261228931" if search else "20261228930"
    cls = api("classes", name="跨页核对班" + suffix)["classId"]
    course = "teacher/courses/" + api("teacher/courses", name="分页成绩核对" + suffix,
                                      code="PAGE-CHECK-" + suffix)["courseId"]
    ids = [api("student-accounts", name=f"学生{i}", sno=f"{prefix}{i}", classId=cls)["studentId"]
           for i in (1, 2, 3)]
    for student in ids:
        api(course + "/members", studentId=student)
    group = api(course + "/members")["groups"][0]["groupId"]
    sheet = course + "/scoresheets/" + group
    sent, changed = [], []

    def fix_size(route):
        response = route.fetch(url=route.request.url.replace("pageSize=50", "pageSize=2"))
        body = response.json()
        assert body["pageSize"] == 2 and body["total"] == 3
        if sent and not changed:
            assert body.get("query") == (prefix if search else None)
            assert body["classTotal"] == body["total"]
            assert body["page"] == 1 and body["firstMissingPage"] == 2
            assert [row["score"] for row in body["scores"]] == [82, 0]
            changed.append(body["version"])
            body["firstMissingPage"] = 1
        route.fulfill(response=response, json=body)

    tab.route("**/" + sheet + "?*pageSize=50*", fix_size)
    tab.on("request", lambda r: sent.append(r) if r.method == "PUT" and r.url.endswith(sheet) else None)
    tab.goto(core + "/#/" + course + "?group=" + group)
    fields = tab.locator(".score-input")
    expect(fields).to_have_count(2)
    if search:
        tab.fill("#score-search", prefix)
        tab.click("#search-class")
        expect(tab.locator("#clear-class")).to_contain_text("3 人")
    fields.first.fill("82")
    fields.last.fill("0")
    tab.click("#ws-save")
    expect(tab.locator("#check-draft")).to_be_focused()
    expect(tab.locator("#ws-confirm")).to_be_hidden()
    expect(fields.first).to_have_value("82")
    expect(fields.last).to_have_value("0")
    tab.screenshot(path=tmp_path / "wrong-page.png")
    tab.click("#check-draft")
    expect(tab.locator("#draft-indicator")).to_have_text("已暂存")
    expect(tab.locator("#class-progress")).to_have_text("2 / 3")
    tab.click("#next-unfilled")
    expect(fields).to_have_count(1)
    expect(fields.first).to_have_attribute("data-student", ids[2])
    expect(fields.first).to_be_focused()
    expect(fields.first).to_have_value("")
    tab.screenshot(path=tmp_path / "correct-page.png")
    actual = api(sheet + "?pageSize=2")
    assert actual["firstMissingPage"] == 2 and [r["score"] for r in actual["scores"]] == [82, 0]
    assert len(sent) == 1 and changed == [actual["version"]]


def test_course_reader_turns_and_keeps_the_correct_return_target(phone, extended, tmp_path):
    """Compare two quick turns under normal and reduced motion on the same shelf."""
    import json

    phone.goto(extended + "/#/login")
    login(phone, STUDENT)
    phone.goto(extended + "/#/student/courses")
    rows = phone.locator(".student-courses [data-choose]")
    expect(rows).to_have_count(4)
    trigger = phone.locator("#open-volume")
    reads, errors, samples = [], [], []
    phone.on("request", lambda req: reads.append(req.method) if "/api/student/courses" in req.url else None)
    phone.on("pageerror", lambda error: errors.append(str(error)))
    for media, policy in [("no-preference", "auto"), ("reduce", "paused")]:
        phone.emulate_media(reduced_motion=media)
        phone.wait_for_function("m=>document.documentElement.dataset.motion===m", arg=policy, timeout=4000)
        if media == "reduce":
            rows.first.tap()
        expect(trigger).to_have_accessible_name("查看公布说明")
        trigger.tap()
        reader = phone.locator(".book-reader[open]")
        right = reader.locator(".spread > .leaf.right")
        expect(right.locator(".pending")).to_have_text("未公布")
        expect(right.locator("p")).to_contain_text("教师公布后")
        expect(right.locator(".points")).to_have_count(0)
        phone.wait_for_function("""()=>!document.querySelector('.book-reader .spread').getAnimations(
            {subtree:true}).some(a=>a.playState==='running'&&Number.isFinite(a.effect.getComputedTiming().endTime))""",
                                timeout=4500)
        phone.screenshot(path=tmp_path / ("reader-" + policy + ".png"))
        # Two actual button activations, the second just after a rendered frame.
        # Include an explicit deadline in case the page never reaches its final course.
        data = reader.evaluate("""async el => {
            const started=performance.now(), next=el.querySelector('.next');
            const frames=[];
            const sample=()=>{
                const leaf=el.querySelector('.spread .swipe');
                frames.push({t:Math.round(performance.now()-started),
                    turning:!!leaf,
                    x:leaf?Math.round(leaf.getBoundingClientRect().left):null,
                    title:el.querySelector('.current-course').textContent,
                    inert:leaf?.inert??null});
            };
            const frame=()=>new Promise(done=>requestAnimationFrame(done));
            next.click(); sample(); await frame(); await frame(); sample();
            next.click(); sample();
            do {
                await frame(); sample();
            } while (performance.now()-started<440);
            return {frames, policy:document.documentElement.dataset.motion,
                    remaining:el.querySelectorAll('.swipe,.flip').length};
        }""")
        samples.append(data)
        (tmp_path / "turns.json").write_text(json.dumps(
            {"samples": samples, "reads": reads, "errors": errors}, ensure_ascii=False, indent=2), encoding="utf-8")
        active = [v for v in data["frames"] if v["turning"]]
        assert data["policy"] == policy and data["remaining"] == 0
        if media == "reduce":
            assert not active
        else:
            assert len({v["x"] for v in active}) >= 2 and all(v["inert"] for v in active)
        expect(right.locator("h2")).to_have_text("数据库应用")
        expect(right.locator(".points")).to_contain_text("42.0")
        expect(reader.locator("[aria-live]")).to_contain_text("第 3 门")
        phone.screenshot(path=tmp_path / ("settled-" + policy + ".png"))
        phone.keyboard.press("Escape")
        expect(reader).to_have_count(0)
        expect(phone.locator("#featured-book .volume-cover")).to_be_focused()
        expect(trigger).to_have_accessible_name("翻阅成绩")
        expect(rows.nth(2)).to_have_attribute("aria-pressed", "true")
        assert not reads and not errors


def test_course_shelf_aligns_results_with_the_active_volume(phone, extended, tmp_path):
    import json
    from mobile_trial import at_rest

    phone.set_viewport_size(dict(width=320, height=568))
    phone.goto(extended + "/#/login")
    login(phone, STUDENT)
    phone.goto(extended + "/#/student/courses")
    choices = phone.locator(".student-courses [data-choose]")
    expect(choices).to_have_count(4)
    reads, samples = [], []
    phone.on("request", lambda r: reads.append(r.url) if "/api/student/courses" in r.url else None)
    for width, height in ((320, 568), (375, 812), (390, 844), (700, 900)):
        phone.set_viewport_size(dict(width=width, height=height))
        for position in (0, 2, 3):
            active = choices.nth(position)
            if active.get_attribute("aria-pressed") != "true":
                active.tap()
            expect(active).to_have_attribute("aria-pressed", "true")
            at_rest(phone)
            metrics = phone.locator(".reading-desk .student-courses").evaluate("""el => {
                const rows = [...el.querySelectorAll('tbody tr:not([hidden])')];
                const rail = document.querySelector('.rail').getBoundingClientRect().top;
                const col = selector => rows.map(row => row.querySelector(selector).getBoundingClientRect().right);
                const text = rows.map(row => row.querySelector('[data-choose] b').getBoundingClientRect().left);
                const spread = values => Math.max(...values)-Math.min(...values);
                const scroll = document.querySelector('.body').scrollTop;
                const bottom = rows.at(-1).getBoundingClientRect().bottom + scroll;
                return {scoreDrift:spread(col('td.result-number')), statusDrift:spread(col('td:nth-child(3)')),
                        titleDrift:spread(text), rail, bottom, scroll,
                        overflow:document.documentElement.scrollWidth-innerWidth};
            }""")
            samples.append(dict(width=width, position=position, **metrics))
            if width in (320, 390):
                phone.screenshot(path=tmp_path / f"shelf-{width}-{position}.png")
    (tmp_path / "columns.json").write_text(json.dumps(samples, indent=2), encoding="utf8")
    assert not reads
    for sample in samples:
        assert max(sample[k] for k in ("scoreDrift", "statusDrift", "titleDrift")) <= 1, sample
        assert sample["overflow"] <= 0
        assert sample["bottom"] <= sample["rail"] + 1, sample


def test_course_shelf_keeps_actions_and_identity_at_large_text(phone, extended, tmp_path):
    import json
    from mobile_trial import at_rest
    from phone_readability import GROW

    def same_name(route):
        reply = route.fetch()
        data = reply.json()
        for i, course in enumerate(data["items"]):
            course.update(name="数据库应用与跨学期实训", termTitle="2026 秋季学期", code=f"DATA-2026-X0{i}")
        route.fulfill(response=reply, json=data)

    phone.set_viewport_size(dict(width=320, height=568))
    phone.goto(extended + "/#/login")
    login(phone, STUDENT)
    phone.route("**/api/student/courses*", same_name)
    phone.goto(extended + "/#/student/courses")
    choices = phone.locator(".student-courses [data-choose]")
    expect(choices).to_have_count(4)
    phone.evaluate(GROW, 1.5)
    states = []
    choices.first.focus()
    for width, height, index in [(320,568,1), (390,844,2), (320,568,3)]:
        phone.set_viewport_size(dict(width=width, height=height))
        phone.keyboard.press("ArrowDown")
        choice = choices.nth(index)
        expect(choice).to_be_focused()
        expect(choice).to_have_attribute("aria-pressed", "true")
        code = f"DATA-2026-X0{index}"
        expect(choice).to_have_accessible_name(re.compile(code))
        row = phone.locator("tr:has([data-choose][aria-pressed=true])")
        expect(row.locator(".row-link")).to_have_accessible_name(re.compile(code))
        expect(row.locator(".volume-cover")).to_have_accessible_name(re.compile(code))
        at_rest(phone)
        state = row.evaluate("""row => {
            const body = row.closest('.body').getBoundingClientRect();
            const top = Math.max(body.top,document.querySelector('.scholar-head').getBoundingClientRect().bottom);
            const end = document.querySelector('.rail').getBoundingClientRect().top;
            const bounds = row.getBoundingClientRect();
            const targets = [...row.querySelectorAll('button,a')].map(el => {
                const r = el.getBoundingClientRect();
                return {width:r.width,height:r.height,overflow:el.scrollWidth-el.clientWidth,
                    hit:el.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2))};
            });
            return {top,end,start:bounds.top,bottom:bounds.bottom,targets,
                    overflow:document.documentElement.scrollWidth-innerWidth};
        }""")
        states.append(dict(index=index, width=width, **state))
        phone.screenshot(path=tmp_path / f"large-{index}.png")
    (tmp_path / "identity.json").write_text(json.dumps(states, indent=2), encoding="utf8")
    for state in states:
        assert state["overflow"] <= 0
        assert state["start"] >= state["top"]-1 and state["bottom"] <= state["end"]+1, state
        assert len(state["targets"]) == 4
        for item in state["targets"]:
            assert item["overflow"] <= 1 and item["hit"] and min(item["width"], item["height"]) >= 44, item


def test_active_volume_and_row_share_one_visible_course_title(phone, extended):
    phone.goto(extended + "/#/login")
    login(phone, STUDENT)
    phone.goto(extended + "/#/student/courses")
    choices = phone.locator('.student-courses [data-choose]')
    expect(choices).to_have_count(4)
    enrollment = phone.locator('.study-links a[href="#/campus/enroll"]')
    active = phone.locator('.student-courses tr:has([data-choose][aria-pressed=true])')
    for index, width in [(0, 320), (2, 390), (3, 568), (1, 700)]:
        phone.set_viewport_size({"width": width, "height": 760})
        if index:
            choices.nth(index).tap()
        expect(choices.nth(index)).to_have_attribute('aria-pressed', 'true')
        name = choices.nth(index).locator('b').inner_text()
        text = phone.locator('.reading-desk').inner_text()
        assert text.count(name) == 1, (name, text)
        expect(active.locator('#featured-book .volume-cover')).to_be_visible()
        expect(active.locator('#open-volume')).to_be_visible()
        label = "查看公布说明" if index < 2 else "翻阅成绩"
        expect(active.locator('#open-volume')).to_have_accessible_name(label, timeout=1500)
        expect(active.locator('.cover-thumb')).to_be_hidden()
        expect(phone.locator('.student-courses .cover-thumb:visible')).to_have_count(3)
        motif = active.locator('#featured-book .frontispiece').get_attribute('data-motif')
        expect(active.locator('.cover-mini')).to_have_attribute('data-motif', motif)
        expect(enrollment).to_be_visible()
        assert active.evaluate("""row => [...row.querySelectorAll('button, a')].every(el=>{
            const r=el.getBoundingClientRect(), hit=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);
            return r.height>=43.9 && r.width>=43.9 && el.contains(hit);
        })""")
        assert phone.evaluate('document.documentElement.scrollWidth<=innerWidth')
    phone.locator('#open-volume').focus()
    phone.set_viewport_size({'width': 1024, 'height': 800})
    expect(phone.locator('.reading-desk > .bookstage')).to_be_visible()
    expect(phone.locator('#open-volume')).to_be_focused()
    phone.set_viewport_size({'width': 390, 'height': 844})
    expect(active.locator('#open-volume')).to_be_focused()
    phone.locator('#student-course-search').fill('无匹配课程')
    expect(phone.locator('.bookstage')).to_be_hidden()
    expect(enrollment).to_be_visible()
    phone.locator('#student-course-search').fill('DB-201')
    expect(active.locator('#open-volume')).to_be_visible()
    expect(active.locator('[data-choose] b')).to_have_text('数据库应用')
    expect(phone.locator('.volume-cover')).to_have_count(1)


@pytest.mark.parametrize('width,height', [(320, 568), (568, 320)])
def test_short_screens_leave_the_primary_student_controls_above_navigation(phone, extended, width, height):
    phone.set_viewport_size({"width": width, "height": height})
    phone.clock.set_fixed_time("2026-12-14T08:00:00")
    phone.goto(extended + "/#/login")
    login(phone, STUDENT)
    phone.goto(extended + "/#/student/courses")
    expect(phone.locator('.student-courses [data-choose]')).to_have_count(4)
    phone.evaluate('document.fonts.ready')

    def reachable(selector):
        control = phone.locator(selector)
        expect(control).to_be_visible()
        assert control.evaluate("""el => {
            const r = el.getBoundingClientRect();
            const stop = document.querySelector('.rail').getBoundingClientRect().top;
            return r.top >= 0 && r.bottom <= stop && r.left >= 0 && r.right <= innerWidth &&
                r.width >= 44 && r.height >= 44 &&
                el.contains(document.elementFromPoint(r.x + r.width/2, r.y + r.height/2));
        }"""), selector

    for action in ('#open-volume', '.study-links a', '#featured-book button'):
        reachable(action)
    if width == 320:
        reachable('.student-courses tr:last-child .row-link')
    events = [dict(session_id="only", course_id="crs_01", course_name="JavaWeb 应用开发",
                   session_date="2026-12-15", starts_at="09:00", ends_at="11:00",
                   kind="EXAM", room="明德楼 302")]
    phone.route('**/api/campus/overview', lambda r: r.fulfill(json={'unread': 0, 'sessions': events}))
    phone.goto(extended + '/#/student/today')
    expect(phone.locator('.next-session')).to_contain_text('明德楼 302')
    expect(phone.locator('.upcoming')).to_be_hidden()
    reachable('.next-session')
    reachable('.heroactions .primary')
    expect(phone.locator('#marksNote')).to_be_visible()
    if width == 568:
        reachable('[data-jump-letter]')
        phone.locator('[data-jump-letter]').tap()
        expect(phone.locator('#marksNote')).to_be_focused()
        expect(phone.locator('#marksNote')).to_have_attribute('aria-expanded', 'false')
        reachable('#marksNote')
        phone.keyboard.press('Enter')
        expect(phone.locator('#revealed')).to_be_visible()
        shortcut = phone.locator('[data-jump-letter]')
        expect(shortcut).to_be_hidden()
        phone.locator('#marksNote').tap()
        expect(shortcut).to_be_visible()
        shortcut.tap()
        expect(phone.locator('#marksNote')).to_be_focused()
        expect(phone.locator('#revealed')).to_be_hidden()
        phone.keyboard.press('Enter')
        expect(shortcut).to_be_hidden()
        phone.set_viewport_size({'width': 320, 'height': 568})
        expect(phone.locator('[data-jump-letter]')).to_be_hidden()
        expect(phone.locator('#marksNote')).to_have_attribute('aria-expanded', 'true')
    if width == 320:
        expect(phone.locator('[data-jump-letter]')).to_be_hidden()
        reachable('#marksNote')
        phone.locator('#marksNote').tap()
        expect(phone.locator('#marksNote')).to_have_attribute('aria-expanded', 'true')
        expect(phone.locator('#revealed')).to_be_visible()


@pytest.mark.parametrize("width,height", [(320, 568), (390, 844)])
def test_teacher_toolbar_spacing_at_large_text(phone, extended, width, height):
    from phone_readability import GROW
    from mobile_trial import at_rest
    phone.set_viewport_size({"width": width, "height": height})
    phone.goto(extended + "/#/login")
    login(phone, TEACHER)
    phone.goto(extended + SHEET)
    expect(phone.locator('.score-input')).to_have_count(4)
    at_rest(phone)
    phone.evaluate(GROW, 1.5)
    at_rest(phone)
    expect(phone.locator('#toggle-analysis')).to_have_accessible_name('本页分析')
    expect(phone.locator('#paste-scores')).to_have_accessible_name('粘贴录分')
    assert phone.evaluate("""() => {
        const buttons = ['sheet-filters','toggle-analysis','paste-scores'].map(id=>document.getElementById(id));
        const bounds = buttons.map(el=>el.getBoundingClientRect());
        return bounds.every((r,i)=>{
            const prior=bounds[i-1];
            const gap=!prior || r.left-prior.right >= 8 || r.top-prior.bottom>=5;
            const hit=buttons[i].contains(document.elementFromPoint(r.left+r.width/2,r.top+r.height/2));
            return gap && hit && r.width>=44 && r.height>=44 && r.right<=innerWidth && r.left>=0;
        }) && document.documentElement.scrollWidth<=innerWidth;
    }""")
    phone.locator('#toggle-analysis').tap()
    expect(phone.locator('#sheet-analysis')).to_be_visible()
    expect(phone.locator('dialog.paste-dialog')).not_to_be_visible()
    phone.locator('#toggle-analysis').tap()
    phone.locator('#paste-scores').tap()
    expect(phone.locator('dialog.paste-dialog')).to_be_visible()
    phone.keyboard.press('Escape')
    expect(phone.locator('#paste-scores')).to_be_focused()


def test_classroom_mixed_marks_remain_a_draft_then_publish_with_real_marks(phone, core):
    phone.set_viewport_size({"width": 320, "height": 568})
    phone.goto(core + "/#/login")
    login(phone, TEACHER)
    sheet = core + "/#/teacher/courses/crs_02?group=grp_02a"
    weights = core + "/#/campus/weights?sheet=sh_02a"
    writes = []
    phone.on("request", lambda r: writes.append(r.url) if r.method == "POST" and "/confirm?" in r.url else None)
    phone.goto(weights)
    form = phone.locator(".rs-draft")
    rows = form.locator("tbody tr")
    expect(rows).to_have_count(4)
    form.locator(".edu-toolbar [name=practice]").fill("40")
    form.locator(".edu-toolbar [name=exam]").fill("60")
    for i in range(4):
        rows.nth(i).locator("[name=exam]").fill("")
    for i, state in [(1, "ABSENT"), (2, "DEFERRED")]:
        rows.nth(i).locator("[name=examState]").select_option(state)
    rows.nth(3).locator("[name=practice]").fill("0")
    rows.nth(3).locator("[name=exam]").fill("0")

    def save_draft():
        with phone.expect_response(lambda r: r.request.method == "PUT" and "/weights/sh_02a" in r.url) as saved:
            form.get_by_role("button", name="暂存全班分项").click()
        assert saved.value.ok
        expect(form.locator("[data-publish]")).to_be_visible()
        expect(form).not_to_have_attribute("inert", "")

    save_draft()
    phone.reload()
    expect(form.locator("[data-publish]")).to_be_disabled()
    expect(rows.nth(1).locator("output")).to_contain_text("缺考")
    expect(rows.nth(2).locator("output")).to_contain_text("缓考")
    phone.goto(sheet)
    expect(phone.locator('#class-progress')).to_have_text("1 / 4")
    phone.locator('#sheet-filters').click()
    phone.locator('#score-filter').select_option('missing')
    expect(phone.locator('#score-table tr[data-row]:visible')).to_have_count(3)
    phone.locator('#search-class').click()
    expect(phone.locator('#score-table tr[data-row]')).to_have_count(3)
    expect(phone.locator('#class-progress')).to_have_text("1 / 4")
    phone.goto(weights)
    rows.nth(0).locator("[name=practice]").fill("80")
    rows.nth(0).locator("[name=exam]").fill("90")
    save_draft()
    phone.reload()
    expect(form.locator("[data-publish]")).to_be_disabled()
    form.locator('[data-first-issue]').click()
    expect(rows.nth(1).locator('[name=examState]')).to_be_focused()
    assert not writes
    for i in (1, 2):
        rows.nth(i).locator("[name=examState]").select_option("REGULAR")
        rows.nth(i).locator("[name=practice]").fill("80")
        rows.nth(i).locator("[name=exam]").fill("90")
    save_draft()
    expect(form.locator("[data-publish]")).to_be_enabled()
    form.locator("[data-publish]").click()
    phone.locator(".decision-dialog [value=accept]").click()
    expect(form).to_have_count(0)
    assert len(writes)==1
    phone.goto(sheet)
    expect(phone.locator('.published-notice')).to_contain_text('永久只读')
    expect(phone.locator('#class-progress')).to_have_text('4 / 4')
    expect(phone.locator('#score-table .score-box').last).to_have_text('0')


def test_core_deferral_hold_survives_toolbar_edits(phone, core):
    """Inject only the hold notice. The full two-approval API path is in CoreTeachingTest."""
    phone.set_viewport_size({"width": 320, "height": 568})
    phone.goto(core + "/#/login")
    login(phone, TEACHER)
    explanation = "本班有已批准缓考。请保留草稿，联系教务在扩展模式办理。"

    def held(route):
        response = route.fetch()
        data = response.json()
        assert response.ok and data["status"] == "DRAFT"
        route.fulfill(response=response, json={**data, "publicationHold": explanation})

    phone.route(WRITE + "**", held)
    phone.goto(core + SHEET)
    note = phone.locator("#publication-hold")
    expect(note).to_have_text(explanation)
    expect(note).to_be_in_viewport()
    expect(phone.locator("#ws-confirm")).to_be_disabled()
    phone.locator(".score-input").last.fill("89")
    expect(phone.locator("#ws-save")).to_be_enabled()
    expect(phone.locator("#ws-confirm")).to_be_disabled()
    expect(note).to_be_visible()
    assert phone.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_long_grade_explanation_remains_readable(phone, extended, tmp_path):
    from mobile_trial import at_rest
    from phone_readability import GROW

    phone.set_viewport_size({"width": 320, "height": 568})
    phone.goto(extended + "/#/login")
    login(phone, STUDENT)

    def twenty(route):
        response = route.fetch()
        data = response.json()
        assert data["total"] == 4
        items = data["items"]
        data["items"] = [dict(items[i % 4], courseId=f"long-{i:02}",
                              name="数据结构与算法设计综合实践课程（跨学院联合选修）",
                              code=f"COURSENAME-{i:02}") for i in range(20)]
        data["total"] = 20
        route.fulfill(response=response, json=data)

    phone.goto(extended + "/#/student/grades")
    expect(phone.locator("#student-match-count")).to_have_text("4 门")
    phone.route("**/api/student/courses", twenty)
    with phone.expect_response("**/api/student/courses") as changed:
        phone.reload()
    assert changed.value.json()["total"] == 20
    expect(phone.locator("#student-match-count")).to_have_text("20 门")
    course_links = phone.locator(".student-courses a.row-link")
    labels = course_links.evaluate_all("links=>links.map(a=>a.getAttribute('aria-label'))")
    assert len(set(labels)) == len(labels) == 20
    for i, label in enumerate(labels):
        assert f"COURSENAME-{i:02}" in label
    search = phone.locator("#student-course-search")
    search.fill("COURSENAME-19")
    published = phone.locator('.metric-link[href$="status=PUBLISHED"]')
    published.tap()
    expect(search).to_have_value("COURSENAME-19")
    expect(phone.locator(".student-courses tr:visible a.row-link")).to_have_accessible_name(labels[19])
    expect(phone.locator("#student-status")).to_have_value("PUBLISHED")
    phone.get_by_role("link", name="查看全部在读课程，共 20 门", exact=True).press("Enter")
    expect(search).to_have_value("")
    expect(phone.locator("#student-status")).to_have_value("ALL")
    expect(phone.locator("#student-match-count")).to_have_text("20 门")
    expect(phone.locator(".study-title h1")).to_be_focused()
    search.fill("COURSENAME-19")
    detail = phone.locator(".mean-guide")
    summary = detail.locator("summary")
    summary.press("Enter")
    expect(detail.locator(".mean-equation")).to_have_text("210.0 ÷ 10 = 21.0 分")
    expect(detail.locator(".mean-parts dt")).to_have_count(20)
    phone.evaluate(GROW, 1.5)
    for w, h in [(320, 568), (568, 320), (390, 844)]:
        phone.set_viewport_size({"width": w, "height": h})
        at_rest(phone)
        assert detail.evaluate("""guide=>[...guide.querySelectorAll('dt,dd,small,summary,dl')].every(
            el=>el.scrollWidth <= el.clientWidth + 1)""")
        # Check the actual center, not just DOM presence under a fixed bar.
        for entry in detail.locator(".mean-parts > div").all():
            assert entry.evaluate("""el=>{
                el.scrollIntoView({block:'center',behavior:'instant'});
                const {left,top,width,height}=el.getBoundingClientRect();
                return el.contains(document.elementFromPoint(left+width/2,top+height/2));
            }""")
        phone.screenshot(path=tmp_path / f"last-{w}.png")
        summary.evaluate("el=>el.scrollIntoView({block:'center',behavior:'instant'})")
        expect(summary).to_be_focused()
        _touch_target(summary)
    summary.press("Space")
    expect(detail.locator(".mean-equation")).to_be_hidden()
    expect(search).to_have_value("COURSENAME-19")


@pytest.mark.parametrize("width,height", [(320, 568), (390, 844), (568, 320)])
def test_grade_summary_distinguishes_all_from_filtered_marks(phone, extended, width, height, tmp_path):
    phone.set_viewport_size({"width": width, "height": height})
    phone.goto(extended + "/#/login")
    login(phone, STUDENT)
    phone.goto(extended + "/#/student/grades")
    expect(phone.locator(".student-courses tbody tr:visible")).to_have_count(4)
    counter = phone.locator("#student-match-count")
    expect(counter).to_have_text("4 门")
    requested = []
    phone.on("request", lambda r: requested.append(r.url) if "/api/student/courses" in r.url else None)
    for query, mark in [("DB-201", "42.0"), ("PY-301", "0.0")]:
        phone.fill("#student-course-search", query)
        expect(counter).to_have_text("1 / 4 门")
        expect(phone.locator(".student-courses tbody tr:visible .result-number")).to_have_text(mark)
        summary = phone.locator(".study-summary")
        expect(summary).to_have_accessible_name("全部课程统计")
        expect(summary.locator(".summary-scope")).to_be_visible()
        expect(summary.locator(".summary-scope")).to_contain_text("全部课程")
        expect(summary.locator(".metric dd").last).to_have_text("21.0")
        guide = summary.locator(".mean-guide")
        expect(guide.locator("summary")).to_contain_text("2 门计入，含 1 门零分")
        if query == "DB-201":
            guide.locator("summary").press("Enter")
        expect(guide.locator(".mean-equation")).to_be_visible()
        expect(guide.locator(".mean-equation")).to_have_text("42.0 ÷ 2 = 21.0 分")
        counted = guide.locator('dl[aria-label="计入均分的课程"]')
        excluded = guide.locator('dl[aria-label="未计入均分的课程"]')
        expect(counted.locator("dd")).to_have_text(["42.0 分", "0.0 分"])
        expect(counted.locator("dt").first).to_contain_text("DB-201")
        expect(counted.locator("dt").last).to_contain_text("PY-301")
        expect(excluded.locator("dd")).to_have_text(["未公布", "未公布"])
        assert guide.evaluate("""el => [...el.querySelectorAll('dt,dd,dl')].every(
            x => x.scrollWidth <= x.clientWidth + 1)""")
        if query == "PY-301":
            guide.locator(".mean-equation").scroll_into_view_if_needed()
            phone.screenshot(path=tmp_path / f"mean-{width}.png")
            guide.locator("summary").press("Space")
            expect(guide.locator(".mean-equation")).to_be_hidden()
        assert phone.evaluate("document.documentElement.scrollWidth <= innerWidth")
    phone.fill("#student-course-search", "")
    expect(counter).to_have_text("4 门")
    expect(phone.locator(".study-summary .summary-scope")).not_to_be_visible()
    assert not requested
    metrics = phone.locator(".study-summary .metric")
    boxes = metrics.evaluate_all("""els=>els.map(el=>{
        const r=el.getBoundingClientRect();
        return [r.top, r.height, el.clientWidth, el.scrollWidth];
    })""")
    assert len(boxes) == 3 and all(height >= 44 and actual <= size+1 for _, height, size, actual in boxes)
    assert max(row[0] for row in boxes) - min(row[0] for row in boxes) <= 1, boxes
    phone.locator('.metric-link[href$="status=PUBLISHED"]').tap()
    expect(phone.locator("#student-status")).to_have_value("PUBLISHED")
    expect(phone.locator(".student-courses tr[data-order]")).to_have_count(2)
    phone.locator('.metric-link[aria-current]').tap()
    expect(phone.locator("#student-status")).to_have_value("ALL")
    expect(phone.locator(".student-courses tr[data-order]")).to_have_count(4)
    assert not requested


def test_mean_explains_missing_exam_states_and_rounding_on_core_page(tab, core, tmp_path):
    _reader_login(tab, core)
    guide = tab.locator(".mean-guide")
    guide.locator("summary").click()
    expect(guide.locator(".mean-equation")).to_have_text("42.0 ÷ 2 = 21.0 分")
    tab.screenshot(path=tmp_path / "core-mean.png")
    # The display layer must not leak a mark for an excluded item.
    cases = tab.evaluate("""() => {
        const rows=[
            {name:'同名课', code:'A-1', publishStatus:'PUBLISHED',score:0},
            {name:'同名课', code:'A-2', publishStatus:'PUBLISHED',score:74.1},
            {name:'<b>待公布</b>',code:'B',publishStatus:'UNPUBLISHED',score:98.2},
            {name:'实践',publishStatus:'PUBLISHED',examState:'ABSENT',score:null},
            {name:'写作',publishStatus:'PUBLISHED',examState:'DEFERRED',score:null}
        ];
        const el=document.createElement('section');
        el.innerHTML=Gradebook.studentStrip(rows,'ALL');
        return [
            el.querySelector('.mean-equation').textContent,
            [...el.querySelectorAll('.mean-parts dd')].map(e=>e.textContent),
            [...el.querySelectorAll('.mean-parts dt small')].map(e=>e.textContent),
            !!el.querySelector('.mean-parts dt b'),el.textContent.includes('98.2')
        ];
    }""")
    assert cases == ["74.1 ÷ 2 ≈ 37.1 分", ["0.0 分", "74.1 分", "未公布", "缺考", "缓考"],
                     ["A-1", "A-2", "B"], False, False]
    # Exercise the same renderer off the live DOM with synthetic state combinations.
    report = tab.evaluate("""() => {
        const mix = [{publishStatus:'UNPUBLISHED',score:null},
            ...['DEFERRED','ABSENT'].map(examState=>({publishStatus:'PUBLISHED',score:null,examState}))];
        return [[],[0],[0,80.1,80.2]].map(marks=>{
            const rows=mix.concat(marks.map(score=>({publishStatus:'PUBLISHED',score})));
            const el=document.createElement('section');
            el.innerHTML=Gradebook.studentStrip(rows,'ALL');
            return [el.querySelector('.metric:last-child dd').textContent,
                el.querySelector('.mean-equation')?.textContent??null,
                el.querySelector('.mean-guide summary span').textContent];
        });
    }""")
    assert report == [["—", None, "暂无可计分课程"], ["0.0", "0.0 ÷ 1 = 0.0 分", "1 门计入，含 1 门零分"],
                      ["53.4", "160.3 ÷ 3 ≈ 53.4 分", "3 门计入，含 1 门零分"]]


def test_login_failure_includes_reference_without_echoing_unsafe_header(phone, extended):
    phone.set_viewport_size({"width": 320, "height": 568})
    phone.goto(extended + "/#/login")
    replies = route_steps(phone, "**/api/auth/login")
    phone.fill("#loginName", TEACHER[0])
    phone.fill("#password", TEACHER[1])
    for header in ("a3" * 16, "private:teacher-secret"):
        replies.append(lambda route: route.fulfill(status=503, headers={"X-Request-ID": header},
                                                  json={"message": "服务暂时繁忙"}))
        phone.tap("#login-btn")
        error = phone.locator("#login-err")
        expect(error).to_contain_text("服务暂时繁忙")
        if header.startswith("a3"):
            expect(error).to_contain_text(header)
        else:
            expect(error).to_contain_text("HTTP 503")
            expect(error).not_to_contain_text("teacher-secret")
        assert phone.evaluate("document.documentElement.scrollWidth <= innerWidth")
    login(phone, TEACHER)
    expect(phone.locator("#login-btn")).to_have_count(0)


def test_bad_student_course_data_shows_reason_and_recovers(phone, extended):
    phone.set_viewport_size({"width": 320, "height": 568})
    phone.goto(extended + "/#/login")
    login(phone, STUDENT)
    phone.goto(extended + "/#/student/grades")
    expect(phone.locator(".student-courses")).to_be_visible()
    fault = route_steps(phone, "**/api/student/courses")
    fault.append(lambda route: route.fulfill(status=200, json={"items": "not a roster"}))
    phone.reload()
    error = phone.locator("#student-load-error")
    expect(error).to_contain_text("INVALID_COURSE_DATA")
    fault.append(lambda route: route.abort("internetdisconnected"))
    phone.tap("#retry-stu")
    expect(error).to_contain_text("NETWORK_ERROR")
    reason = "成绩暂时不可用"
    request_id = "8e" * 16
    fault.append(lambda route: route.fulfill(status=503, headers={"X-Request-ID": request_id},
                                             json={"message": reason}))
    phone.tap("#retry-stu")
    expect(error).to_contain_text(reason)
    expect(error).to_contain_text(request_id)
    expect(error).to_contain_text("HTTP 503")
    expect(phone.get_by_role("button", name="重试", exact=True)).to_have_accessible_description(reason)
    assert phone.evaluate("document.documentElement.scrollWidth <= innerWidth")
    phone.tap("#retry-stu")
    expect(phone.locator(".student-courses tbody tr:visible")).to_have_count(4)
    expect(error).to_have_count(0)


@pytest.mark.parametrize("outcome", ["rejected", "unknown"])
def test_draft_problem_reference_and_no_automatic_repeat(tab, extended, outcome):
    tab.set_viewport_size({"width": 320, "height": 568})
    tab.goto(extended + "/#/login")
    login(tab, TEACHER)
    tab.goto(extended + SHEET)
    first = tab.locator(".score-input").first
    expect(first).to_be_visible()
    first.fill("84.5")
    sent = []
    ticket = "db" * 16
    writes = route_steps(tab, WRITE)
    tab.on("request", lambda r: sent.append(r.url) if r.method == "PUT" else None)
    code = 409 if outcome == "rejected" else 503
    writes.append(lambda r: r.fulfill(status=code, headers={"X-Request-ID": ticket},
                                      json={"message": "教务系统忙", "error": "RECORD_BUSY"}))
    tab.click("#ws-save")
    message = tab.locator("#ws-msg")
    if outcome == "rejected":
        expect(message).to_contain_text("RECORD_BUSY")
        expect(tab.locator("#check-draft")).not_to_be_visible()
    else:
        expect(tab.locator("#check-draft")).to_be_visible()
        expect(message).to_contain_text("RECORD_BUSY")
    expect(message).to_contain_text(ticket)
    expect(first).to_have_value("84.5")
    if outcome != "rejected":
        tab.click("#check-draft")
        expect(message).to_contain_text("服务器尚未保存")
        expect(message).not_to_contain_text(ticket)
        expect(first).to_have_value("84.5")
    assert len(sent) == 1 and not writes
    assert tab.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_draft_newer_receipt_only_requires_recheck(exclusive, tab):
    """Change only the read-back version after a real save. A second page sees the one write."""
    with exclusive(*fixture_args(), "--app.core-teaching=false",
                         env=server_env(os.environ, True)) as base:
        tab.set_viewport_size({"width": 320, "height": 568})
        tab.goto(base + "/#/login")
        login(tab, TEACHER)
        tab.goto(base + SHEET)
        first = tab.locator(".score-input").first
        first.fill("84.5")
        sent, original = [], []
        tab.on("request", lambda r: sent.append(r.url) if r.method == "PUT" else None)

        def newer(route):
            response = route.fetch()
            assert response.ok
            data = response.json()
            original.append((data["version"], data["scores"][0]["score"]))
            route.fulfill(response=response, json={**data, "version": data["version"] + 1})

        tab.route(WRITE + "?*", newer, times=1)
        with tab.expect_response(lambda r: r.request.method == "PUT" and "/scoresheets/" in r.url) as saved:
            tab.click("#ws-save")
        assert saved.value.ok
        expect(tab.locator("#ws-msg")).to_contain_text("RECEIPT_MISMATCH")
        assert original == [(saved.value.json()["version"], 84.5)]
        expect(first).to_have_value("84.5")
        assert len(sent) == 1
        tab.click("#check-draft")
        expect(tab.locator("#draft-indicator")).to_have_text("已暂存")
        expect(first).to_have_value("84.5")
        peer = tab.context.new_page()
        peer.goto(base + SHEET)
        expect(peer.locator(".score-input").first).to_have_value("84.5")
        assert len(sent) == 1


@pytest.mark.parametrize("width,height", [(320, 568), (390, 844)])
def test_same_name_conflict_keeps_keyboard_choice_clear_of_headers(phone, core, width, height):
    from mobile_trial import at_rest
    from phone_readability import GROW

    phone.set_viewport_size(dict(width=width, height=height))
    phone.goto(core + "/#/login")
    login(phone, TEACHER)
    headers = phone.evaluate("Store.headers()")

    def api(path, **data):
        response = phone.request.fetch(core + "/api/" + path, headers=headers,
                                       method="POST" if data else "GET", data=data or None)
        assert response.ok, (response.status, path)
        return response.json()

    # A separate course avoids depending on scores left by earlier tests.
    name = "阿依古丽·阿卜杜拉"
    cls = api("classes", name=f"同名冲突核对班{width}")["classId"]
    course = "teacher/courses/" + api("teacher/courses", name="计算机课程实践",
                                      code=f"CHOICE-{width}")["courseId"]
    numbers = [f"20261228{width}{n}" for n in (1, 2)]
    ids = [api("student-accounts", name=name, sno=n, classId=cls)["studentId"] for n in numbers]
    for student in ids:
        api(course + "/members", studentId=student)
    group = api(course + "/members")["groups"][0]["groupId"]
    sheet = course + "/scoresheets/" + group
    peer = phone.context.new_page()

    def field(page, key):
        return page.locator(f'.score-input[data-student="{key}"]')

    def save(page, action):
        with page.expect_response(lambda r: r.request.method == "PUT" and r.url.endswith(sheet)) as reply:
            action.tap()
        return reply.value

    for page, marks in [(phone, ["72", "89"]), (peer, ["0", "83"])]:
        page.goto(core + "/#/" + course + "?group=" + group)
        for key, mark in zip(ids, marks):
            field(page, key).fill(mark)
    writes = []
    phone.on("request", lambda r: writes.append(r.url) if r.method == "PUT" else None)
    assert save(peer, peer.locator("#ws-save")).ok
    phone.bring_to_front()
    stale = save(phone, phone.locator("#ws-save"))
    assert stale.status == 409 and stale.json()["error"] == "STALE_VERSION"
    boxes = [phone.locator(f'[data-use-server="{student}"]') for student in ids]
    for box, number in zip(boxes, numbers):
        assert box.evaluate("""e => {
            const rect = e.closest('label').getBoundingClientRect();
            return rect.width >= 44 && rect.height >= 44 && e.getBoundingClientRect().width >= 20;
        }""")
        expect(box).to_have_accessible_name(re.compile(name + "（" + number + "）"))
    at_rest(phone)
    phone.evaluate(GROW, 1.5)
    for available in (height, 380):
        phone.set_viewport_size(dict(width=width, height=available))
        at_rest(phone)
        boxes[0].focus()
        for i in range(9):
            at_rest(phone)
            if i < len(boxes):
                expect(boxes[i]).to_be_focused()
            state = phone.evaluate("""() => {
                const e = document.activeElement, row = e.closest('tr');
                const region = row?.closest('.conflict-rows')?.getBoundingClientRect();
                const header = row?.closest('table').tHead.getBoundingClientRect();
                const top = document.querySelector('.topbar')?.getBoundingClientRect().bottom;
                const bottom = document.querySelector('.footbar')?.getBoundingClientRect().top;
                const start = Math.max(0, top || 0, region?.top || 0, header?.bottom || 0);
                const end = Math.min(innerHeight, bottom || Infinity, region?.bottom || Infinity);
                const r = (row || e).getBoundingClientRect(), t = e.getBoundingClientRect();
                const hit = document.elementFromPoint(t.x + t.width/2, t.y + t.height/2);
                return {id: e.id || e.dataset.useServer, start, end, top: r.top, bottom: r.bottom,
                        clear: r.top >= start-1 && r.bottom <= end+1 && e.contains(hit)};
            }""")
            assert state["clear"], (width, available, state)
            if state["id"] == "refresh-scores":
                break
            phone.keyboard.press("Tab")
        expect(phone.locator("#refresh-scores")).to_be_focused()

    phone.set_viewport_size(dict(width=width, height=height))
    boxes[0].check()
    phone.locator("#keep-mine").tap()
    dialog = phone.locator(".decision-dialog")
    for number in numbers:
        expect(dialog).to_contain_text(number)
    dialog.locator("[value=cancel]").tap()
    expect(boxes[0]).to_be_checked()
    assert len(writes) == 1
    phone.locator("#keep-mine").tap()
    done = save(phone, dialog.locator("[value=accept]"))
    assert done.ok and done.request.post_data_json["editedStudentIds"] == [ids[1]]
    expect(phone.locator("#draft-indicator")).to_have_text("已暂存")
    peer.reload()
    for key, value in zip(ids, ["0", "89"]):
        expect(field(peer, key)).to_have_value(value)
    assert len(writes) == 2


@pytest.mark.parametrize("width,height", [(320, 568), (480, 320), (568, 320), (844, 390)])
def test_enlarged_calendar_ring_and_next_lesson_shortcuts(phone, extended, width, height):
    from mobile_trial import at_rest
    from phone_readability import GROW

    phone.set_viewport_size({"width": width, "height": height})
    phone.clock.set_fixed_time("2026-12-14T08:00:00")
    phone.goto(extended + "/#/login")
    login(phone, STUDENT)
    event = dict(session_id="single", course_id="crs_01", course_name="JavaWeb 应用开发",
                 session_date="2026-12-15", starts_at="09:00", ends_at="11:00",
                 kind="EXAM", room="明德楼 302")
    phone.route("**/api/campus/overview", lambda r: r.fulfill(json={"unread": 0, "sessions": [event]}))
    phone.goto(extended + "/#/student/today")
    expect(phone.locator(".next-session")).to_contain_text("明德楼 302")
    expect(phone.locator("#marksNote")).to_be_visible()
    at_rest(phone)
    phone.evaluate(GROW, 1.5)
    at_rest(phone)
    assert phone.evaluate("document.documentElement.scrollWidth <= innerWidth")
    days = phone.locator(".days [data-day]")
    expect(days).to_have_count(7)
    assert days.evaluate_all("""buttons => buttons.every(b => {
        const r=b.getBoundingClientRect();
        return r.width>=43.99 && r.height>=44;
    })""")

    def surrounds_digits():
        at_rest(phone)
        return phone.locator('.days [aria-pressed=true] b').evaluate("""b => {
            const ring = b.querySelector('.ink-day')?.getBoundingClientRect();
            const digit = b.getBoundingClientRect();
            return !!ring && ring.width >= digit.width+8 && ring.height >= digit.height+8;
        }""")

    assert surrounds_digits()
    for selector in [".next-session", ".heroactions .primary", ".heroactions a.lightbtn"]:
        assert phone.locator(selector).evaluate("""el => {
            const r=el.getBoundingClientRect(), nav=document.querySelector('.rail').getBoundingClientRect();
            const bottom=nav.top>innerHeight/2 ? nav.top : innerHeight;
            return r.top>=0 && r.bottom<=bottom && r.height>=44 &&
                   el.contains(document.elementFromPoint(r.x+r.width/2, r.y+r.height/2));
        }"""), (width, selector)
    if width == 320:
        days.nth(2).tap()
        expect(days.nth(2)).to_have_attribute("aria-pressed", "true")
        assert surrounds_digits()
    else:
        jump = phone.locator("[data-jump-letter]")
        expect(jump).to_be_in_viewport(ratio=1)
        jump.tap()
        letter = phone.locator("#marksNote")
        expect(letter).to_be_focused()
        expect(letter).to_have_attribute("aria-expanded", "false")
        expect(letter).to_be_in_viewport(ratio=1)


def test_staff_desktop_first_group_opens_without_search_or_scroll(tab, extended):
    from mobile_trial import at_rest

    tab.set_viewport_size({"width": 1280, "height": 720})
    tab.goto(extended + "/#/login")
    login(tab, TEACHER)
    resume = tab.locator("#resume-sheet")
    first = tab.locator("#queue a[data-entry]").first
    expect(tab.locator("#board-lesson")).to_be_visible()
    expect(first).to_be_visible()
    for width, height in [(1280, 720), (1366, 768), (1440, 900), (1920, 1080)]:
        tab.set_viewport_size(dict(width=width, height=height))
        at_rest(tab)
        assert tab.locator(".body").evaluate("el => el.scrollTop") == 0
        for item in (resume, first, tab.locator(".board-timetable")):
            visible = item.evaluate("""el => {
                const r=el.getBoundingClientRect();
                return {
                    bottom:r.bottom, height:r.height,
                    ready:r.top>=0 && r.bottom<=innerHeight && r.height>=44 &&
                    [0.25,0.7].every(p=>el.contains(document.elementFromPoint(r.x+p*r.width,r.bottom-6)))
                };
            }""")
            assert visible["ready"], (width, height, visible)
    tab.set_viewport_size({"width": 1280, "height": 720})
    course = first.get_attribute("href")
    assert course.startswith("#/teacher/courses/") and "group=" in course
    first.click()
    expect(tab).to_have_url(extended + "/" + course)
    expect(tab.locator(".score-input").first).to_be_visible()
    tab.go_back()
    expect(first).to_have_attribute("href", course)


def test_office_agenda_reaches_seven_days_above_navigation(phone, extended, tmp_path):
    from mobile_trial import at_rest

    phone.set_default_navigation_timeout(18000)
    phone.goto(extended + "/#/login")
    login(phone, ("admin01", "123456"))
    days = phone.locator(".agenda-days button")
    expect(days).to_have_count(7)
    reset = phone.locator(".agenda-reset")
    for width, height in [(390, 844), (320, 568), (568, 320), (300, 640)]:
        phone.set_viewport_size(dict(width=width, height=height))
        phone.evaluate("document.querySelector('.shell .body').scrollTop=0")
        at_rest(phone)
        assert phone.evaluate("document.documentElement.scrollWidth<=innerWidth")
        bounds = phone.locator(".edu[data-area=home], #campus-view, .agenda, .agenda-days").evaluate_all(
            "nodes => nodes.map(el => [el.clientWidth, el.scrollWidth])"
        )
        assert len(bounds) == 4 and all(w > 0 and x <= w + 1 for w, x in bounds), (width, bounds)
        day_rows = days.evaluate_all("days => new Set(days.map(d => d.offsetTop)).size")
        assert day_rows == (2 if width < 308 else 1)
        if width == 390:
            phone.screenshot(path=tmp_path / "agenda-first.png")
            _touch_target(days.last)
        reset.focus()
        phone.keyboard.press("Tab")
        expect(days.first).to_be_focused()
        for i in range(7):
            phone.keyboard.press("Home" if i == 0 else "ArrowRight")
            button = days.nth(i)
            expect(button).to_be_focused()
            expect(button).to_have_attribute("aria-pressed", "true")
            _touch_target(button)
            if i == 6:
                phone.screenshot(path=tmp_path / f"agenda-{width}.png")
        phone.keyboard.press("ArrowRight")
        expect(days.first).to_be_focused()
        for i in (6, 0):
            button = days.nth(i)
            _touch_target(button)
            rect = button.bounding_box()
            x = rect["x"]+2 if i == 0 else rect["x"]+rect["width"]-2
            phone.touchscreen.tap(x,rect["y"]+rect["height"]/2)
            expect(button).to_have_attribute("aria-pressed", "true")
            expect(phone.locator(".agenda-days [aria-pressed=true]")).to_have_count(1)
        reset.click()
        expect(reset).to_have_attribute("aria-pressed", "true")


def test_staff_phone_shortcut_does_not_repeat_first_exception_queue(phone, extended):
    from mobile_trial import at_rest

    phone.goto(extended + "/#/login")
    login(phone, ("admin01", "123456"))
    tasks = phone.locator(".office-tasks .edu-jump")
    expect(tasks).to_have_count(4)
    expect(tasks.first).to_contain_text("待处理异常")
    expect(phone.locator(".office-tasks header")).to_contain_text("成绩与考次暂无待审")
    expect(phone.locator(".office-tasks header")).not_to_contain_text("0 项")
    for width, height in [(320, 568), (390, 844), (568, 320)]:
        phone.set_viewport_size(dict(width=width, height=height))
        at_rest(phone)
        alerts = phone.locator('.edu-metrics a[href*="/alerts"]:visible, .office-tasks a[href*="/alerts"]:visible')
        expect(alerts).to_have_count(1, timeout=1800)
        assert alerts.evaluate("""el => {
            const r=el.getBoundingClientRect(), bar=document.querySelector('.rail').getBoundingClientRect();
            return r.height>=44 && r.bottom<=bar.top &&
                   el.contains(document.elementFromPoint(r.left+r.width/2, r.top+r.height/2));
        }""")
        if height == 320:
            expect(phone.locator(".edu-metrics a:visible")).to_have_count(4)
            expect(alerts.locator("strong")).to_have_text("2")
            expect(phone.locator(".office-tasks .edu-jump:visible")).to_have_count(3)
        else:
            expect(phone.locator(".edu-metrics a:visible")).to_have_count(3)
            expect(phone.locator(".office-tasks .edu-jump:visible")).to_have_count(4)
            expect(alerts).to_contain_text("2 项需核查")
        assert phone.locator(".edu-metrics a:visible").evaluate_all("""xs => xs.every(a => {
            const b=a.getBoundingClientRect();
            return b.height>=44 && b.width>=44 && b.left>=0 && b.right<=innerWidth;
        })""")
    phone.set_viewport_size(dict(width=390, height=844))
    term = phone.locator("[data-office-term]")
    term.select_option("term_autumn")
    scoped = phone.locator('.office-tasks a[href*="alerts?termId=term_autumn"]')
    scoped.tap()
    expect(phone.locator('[data-area="alerts"]')).to_be_visible()
    expect(term).to_have_value("term_autumn")
    phone.go_back()
    expect(term).to_have_value("term_autumn")
    expect(tasks).to_have_count(4)
    phone.set_viewport_size(dict(width=1366, height=768))
    expect(phone.locator('.edu-metrics a[href*="alerts?termId=term_autumn"]')).to_be_visible()

    phone.set_viewport_size(dict(width=568, height=320))
    short = phone.locator('.edu-metrics a[href*="alerts?termId=term_autumn"]')
    short.tap()
    expect(phone.locator('[data-area="alerts"]')).to_be_visible()
    expect(term).to_have_value("term_autumn")


def test_short_daybook_keeps_both_published_letters_reachable(phone, extended, tmp_path):
    import json
    from mobile_trial import at_rest

    phone.set_viewport_size(dict(width=320, height=568))
    phone.goto(extended + "/#/login")
    login(phone, STUDENT)
    phone.goto(extended + "/#/student/today")
    letters = phone.locator(".notation [data-letter]")
    expect(letters).to_have_count(2)
    expect(phone.locator(".next-session")).to_be_visible()
    at_rest(phone)
    phone.screenshot(path=tmp_path / "both-320.png")
    layout = letters.evaluate_all("""items => ({
        bottoms: items.map(el => el.getBoundingClientRect().bottom),
        rail: document.querySelector('.rail').getBoundingClientRect().top,
        scroll: document.querySelector('.body').scrollTop
    })""")
    (tmp_path / "letters.json").write_text(json.dumps(layout), encoding="utf8")
    assert layout["scroll"] == 0
    for button in letters.all():
        _touch_target(button)
        expect(button).to_have_attribute("aria-expanded", "false")
    second = letters.nth(1)
    second.tap()
    expect(second).to_contain_text("0.0", use_inner_text=True)
    at_rest(phone)
    _touch_target(second)
    for action in phone.locator(".letter-links a:visible").all():
        _touch_target(action)
    phone.screenshot(path=tmp_path / "open-320.png")
    second.press("Escape")
    expect(second).to_be_focused()
    _touch_target(second)


def test_teaching_summary_focuses_on_the_next_group_without_hiding_context(phone, extended, tmp_path):
    import json
    from mobile_trial import at_rest
    from phone_readability import GROW

    phone.set_viewport_size(dict(width=390, height=844))
    phone.goto(extended + "/#/login")
    login(phone, TEACHER)
    groups = phone.locator("#queue a[data-entry]")
    expect(groups).to_have_count(5)
    expect(phone.locator("#board-lesson")).to_be_visible()
    reads = []
    phone.on("request", lambda r: reads.append(r.url) if "/api/teacher/gradebook" in r.url else None)
    snapshot = {}
    for width, height in ((1366, 850), (1366, 768), (1024, 768), (320, 568), (390, 844)):
        phone.set_viewport_size(dict(width=width, height=height))
        at_rest(phone)
        expect(phone.locator("#board-stats")).to_contain_text("12 / 15")
        assert phone.evaluate("document.documentElement.scrollWidth <= innerWidth")
        snapshot[f"{width}x{height}"] = groups.evaluate_all("""links => {
            const rail = document.querySelector('.rail').getBoundingClientRect();
            const end = rail.top > innerHeight / 2 ? rail.top : innerHeight;
            const bounds = links.map(link => {
                const r = link.getBoundingClientRect();
                const hit = link.contains(document.elementFromPoint(r.left + r.width / 2, r.bottom - 3));
                return {top:r.top, bottom:r.bottom, available:hit && r.top >= 0 && r.bottom <= end};
            });
            return {end, bounds, visible:bounds.filter(b=>b.available).length};
        }""")
        phone.screenshot(path=tmp_path / f"board-{width}-{height}.png")
    quick = phone.locator("#board-missing")
    filters = phone.locator("#board-filter-toggle")
    status = phone.locator("#board-status")
    direct = quick.is_visible()
    phone.evaluate("""() => {
        window.filterActions = [];
        for (const type of ['click','change']) document.addEventListener(type, e => {
            const id = e.target.closest('button,select')?.id;
            if (type === 'click' && ['board-filter-toggle','board-missing'].includes(id) ||
                type === 'change' && id === 'board-status' && !document.querySelector('#board-missing')?.offsetWidth)
                window.filterActions.push(id);
        }, true);
    }""")
    if direct:
        _touch_target(quick)
        quick.tap()
    else:
        filters.tap()
        status.select_option("missing")
    expect(groups).to_have_count(3)
    expect(status).to_have_value("missing")
    expect(phone).to_have_url(re.compile("status=missing"))
    at_rest(phone)
    phone.screenshot(path=tmp_path / "filtered.png")
    actions = phone.evaluate("window.filterActions")
    result = dict(views=snapshot, direct=direct, commands=len(actions), actions=actions, reads=len(reads))
    (tmp_path / "board.json").write_text(json.dumps(result, indent=2), encoding="utf8")
    assert snapshot["1366x850"]["visible"] >= 3, result
    assert snapshot["1366x768"]["visible"] >= 2, result
    assert snapshot["320x568"]["visible"] >= 1 and snapshot["390x844"]["visible"] >= 2
    assert direct and actions == ["board-missing"]
    expect(quick).to_have_attribute("aria-pressed", "true")
    expect(quick).to_have_accessible_name(re.compile("待补录"))
    phone.set_viewport_size(dict(width=320, height=568))
    at_rest(phone)
    _touch_target(quick)
    quick.press("Enter")
    expect(quick).to_be_focused()
    expect(groups).to_have_count(5)
    expect(status).to_have_value("all")
    filters.tap()
    status.select_option("published")
    expect(groups).to_have_count(1)
    expect(phone.locator("#resume-sheet")).to_have_count(0)
    expect(quick).to_have_attribute("aria-pressed", "false")
    phone.locator("#board-search").fill("DB-201")
    filters.press("Enter")
    quick.press("Enter")
    expect(groups).to_have_count(0)
    expect(phone.locator("#board-search")).to_have_value("DB-201")
    quick.press("Enter")
    expect(groups).to_have_count(1)
    expect(status).to_have_value("all")
    phone.evaluate(GROW, 1.5)
    at_rest(phone)
    phone.screenshot(path=tmp_path / "enlarged.png")
    assert phone.evaluate("document.documentElement.scrollWidth <= innerWidth")
    sizes = phone.locator(".board-toolbar").evaluate("""bar =>
        [...bar.querySelectorAll('button')].filter(b=>b.offsetWidth).map(b=>({
            id:b.id, scroll:b.scrollWidth, box:b.clientWidth, height:b.getBoundingClientRect().height
        }))""")
    (tmp_path / "tools.json").write_text(json.dumps(sizes), encoding="utf8")
    for button in sizes:
        assert button["scroll"] <= button["box"] + 1 and button["height"] >= 44, sizes
    assert not reads


def test_teacher_first_group_fits_a_short_phone(phone, extended):
    from mobile_trial import at_rest

    phone.set_viewport_size(dict(width=320, height=568))
    phone.goto(extended + "/#/login")
    login(phone, TEACHER)
    first = phone.locator("#queue a[data-entry]").first
    expect(first).to_be_visible()
    expect(phone.locator("#board-lesson")).to_be_visible()
    for width, height in [(320, 568), (390, 844)]:
        phone.set_viewport_size(dict(width=width, height=height))
        at_rest(phone)
        assert phone.locator(".body").evaluate("el => el.scrollTop") == 0
        for link in (first, phone.locator("#board-lesson"), phone.locator("#resume-sheet")):
            state = link.evaluate("""el => {
                const r=el.getBoundingClientRect(), end=document.querySelector(".rail").getBoundingClientRect().top;
                return {bottom:r.bottom, end, ready:r.height>=44 && r.top>=0 && r.bottom<=end &&
                    el.contains(document.elementFromPoint(r.left+r.width/2,r.bottom-6))};
            }""")
            assert state["ready"], (width, state)
    phone.set_viewport_size(dict(width=320, height=568))
    first.tap()
    expect(phone.locator(".score-input").first).to_be_visible()
    phone.go_back()
    expect(first).to_be_visible()


@pytest.mark.parametrize("account", [TEACHER, ("admin01", "123456")], ids=["teacher", "office"])
def test_staff_zoomed_rail_separates_labels_and_keeps_boat_centered(phone, extended, account, tmp_path):
    import json
    from mobile_trial import at_rest
    from phone_readability import GROW

    phone.set_viewport_size({"width": 320, "height": 568})
    phone.goto(extended + "/#/login")
    login(phone, account)
    boat = phone.locator(".rail .rail-boat")
    expect(boat).to_be_visible()
    if account != TEACHER:
        # The rail appears while the overview is still loading.
        expect(phone.locator(".edu-metrics > a:visible")).to_have_count(3)
    phone.evaluate(GROW, 1.5)
    observations = []
    for width, height in [(320, 568), (390, 844), (568, 320), (320, 568)]:
        phone.set_viewport_size(dict(width=width, height=height))
        at_rest(phone)
        report = phone.locator(".rail").evaluate("""rail => {
            const items = Array.from(rail.querySelectorAll(':scope > :is(a,button)'));
            const visible = el => el.getBoundingClientRect();
            const active = visible(rail.querySelector('[aria-current=page]'));
            const boat = visible(rail.querySelector('.rail-boat'));
            return {
                offset: Math.abs(boat.x+boat.width/2-active.x-active.width/2),
                labels: items.map(item => {
                    const text=[...item.querySelectorAll('span,small')].find(el=>el.getClientRects().length);
                    const range=document.createRange();
                    range.selectNodeContents(text);
                    const label=range.getBoundingClientRect(), box=visible(item);
                    return {name:text.innerText, left:label.left, right:label.right,
                        within:label.left>=box.left-0.5 && label.right<=box.right+0.5 &&
                            label.top>=box.top-1 && label.bottom<=box.bottom,
                        hit:box.width>=44 && box.height>=44 &&
                            item.contains(document.elementFromPoint(box.left+box.width/2,box.bottom-4))};
                })
            };
        }""")
        labels = report["labels"]
        assert len(labels) == 5 and all(item["hit"] and item["within"] for item in labels), (width, report)
        gaps = [round(b["left"] - a["right"], 2) for a, b in zip(labels, labels[1:])]
        observations.append(dict(width=width, gaps=gaps, **report))
        if width == 320 and len(observations) == 1:
            phone.screenshot(path=tmp_path / "large.png")
            if account != TEACHER:
                metrics = phone.locator(".edu-metrics > a:visible").evaluate_all("""links => links.map(link => {
                    const title = link.querySelector('span'), number = link.querySelector('strong');
                    const label = title.getBoundingClientRect(), value = number.getBoundingClientRect();
                    const box = link.getBoundingClientRect();
                    const hit = document.elementFromPoint(box.left + box.width/2, box.top + box.height/2);
                    return {name:title.innerText, text:number.innerText, labelBottom:label.bottom,
                        top:value.top, height:box.height, width:box.width, hit:link.contains(hit),
                        fits:link.scrollWidth<=link.clientWidth+1 && value.bottom<=box.bottom+1};
                })""")
                (tmp_path / "metrics.json").write_text(json.dumps(metrics, ensure_ascii=False), encoding="utf8")
                assert [m["name"] for m in metrics] == ["教师", "在册学生", "开课记录"], metrics
                assert all(m["labelBottom"] <= m["top"] + .5 and m["fits"] and m["hit"] and
                           min(m["width"], m["height"]) >= 44 for m in metrics), metrics
                assert max(m["top"] for m in metrics) - min(m["top"] for m in metrics) < .5, metrics
        assert report["offset"] < 1, (width, report)
    (tmp_path / "spacing.json").write_text(json.dumps(observations, ensure_ascii=False), encoding="utf8")
    assert min(gap for entry in observations for gap in entry["gaps"]) >= 9, observations
    if account != TEACHER:
        reviews = phone.locator('.rail a[href="#/campus/reviews"]')
        expect(reviews).to_have_accessible_name("成绩审批")
        expect(reviews.locator("small")).to_be_visible()
        expect(reviews.locator("small")).to_have_text("成绩审批")
        reviews.tap()
        expect(reviews).to_have_attribute("aria-current", "page")
        at_rest(phone)
        phone.screenshot(path=tmp_path / "selected.png")
        assert reviews.evaluate("""el => {
            const b=document.querySelector('.rail-boat').getBoundingClientRect(), r=el.getBoundingClientRect();
            return Math.abs(b.x+b.width/2-r.x-r.width/2)<1;
        }""")

def test_grade_filter_marks_the_result_without_moving_the_link(phone, extended, tmp_path):
    """Sample from the filtering event, including the first frame and quick edits."""
    import json
    from mobile_trial import at_rest

    phone.set_viewport_size(dict(width=320, height=568))
    phone.goto(extended + "/#/login")
    login(phone, STUDENT)
    phone.goto(extended + "/#/student/grades")
    expect(phone.locator(".student-courses tbody tr:visible")).to_have_count(4)
    field = phone.locator("#student-course-search")
    field.focus()
    reads = []
    phone.on("request", lambda r: reads.append(r.method) if "/api/student/courses" in r.url else None)
    samples = []
    for preference, policy, code in [("no-preference", "auto", "DB-201"), ("reduce", "paused", "PY-301")]:
        phone.emulate_media(reduced_motion=preference)
        phone.wait_for_function("m => document.documentElement.dataset.motion===m", arg=policy)
        at_rest(phone)
        sample = field.evaluate("""(input, code) => new Promise(done => {
            const table = document.querySelector('table.student-courses');
            const effects = () => table.getAnimations({subtree:true}).filter(a => a.id === 'folio-filter');
            for (const value of [code, '', code]) {
                input.value = value;
                input.dispatchEvent(new Event('input', {bubbles:true}));
            }
            const row = table.querySelector('tbody tr:not([hidden])');
            const link = row.querySelector('a.row-link');
            const result = {code, policy:document.documentElement.dataset.motion,
                count:table.querySelectorAll('tbody tr:not([hidden])').length,
                title:link.querySelector('b').textContent, score:row.querySelector('.result-number').innerText,
                effects:effects().length, frames:[]};
            const start = performance.now();
            function sample() {
                const box = link.getBoundingClientRect(), style = getComputedStyle(row);
                const hit = document.elementFromPoint(box.left+box.width/2, box.top+box.height/2);
                const number = row.querySelector('.result-number'), mark = number.getBoundingClientRect();
                result.frames.push({at:performance.now()-start,top:box.top, opacity:+style.opacity,
                    course:row.dataset.inkKey, route:link.hash, score:number.innerText,
                    x:mark.x, y:mark.y, ink:+getComputedStyle(number).opacity,
                    shift:style.translate, shadow:style.boxShadow, hit:link.contains(hit),
                    focus:document.activeElement===input});
                if (performance.now()-start < 360) return requestAnimationFrame(sample);
                result.pending = effects().length;
                done(result);
            }
            sample();
        })""", code)
        samples.append(sample)
        phone.screenshot(path=tmp_path / f"{policy}.png")
        field.fill("")
    (tmp_path / "typing.json").write_text(json.dumps(dict(samples=samples, requests=reads),
                                                        ensure_ascii=False), encoding="utf8")
    assert not reads
    for sample, (mark, count) in zip(samples, [("42.0", 1), ("0.0", 0)]):
        code, identity, name = ("DB-201", "crs_03", "数据库应用") if count else ("PY-301", "crs_05", "Python 程序设计（提高）")
        assert sample["count"] == 1 and sample["score"] == mark and sample["code"] == code
        assert sample["title"] == name
        frames = sample["frames"]
        assert all(f["course"] == identity and f["route"] == "#/student/courses/" + identity and
                   f["score"] == mark and f["ink"] == 1 for f in frames), frames[:1]
        for key in ("x", "y"):
            assert max(f[key] for f in frames) - min(f[key] for f in frames) < .5
        assert len(frames) >= 2 and all(f["focus"] and f["hit"] and f["opacity"] == 1 for f in frames)
        assert max(f["top"] for f in frames) - min(f["top"] for f in frames) < .5
        assert sample["effects"] == count and sample["pending"] == 0
        assert (frames[0]["shadow"] != frames[-1]["shadow"]) == bool(count)
    expect(phone.locator(".student-courses tbody tr:visible")).to_have_count(4)



def _enlarge_with_shortcut(page, shortcut, factor):
    """Apply the same text scaling to an action that appears only after reflow."""
    from mobile_trial import at_rest
    from phone_readability import GROW

    at_rest(page)
    visible = shortcut.is_visible()
    size = "el => parseFloat(getComputedStyle(el).fontSize)"
    if visible:
        normal = shortcut.evaluate(size)
    page.evaluate(GROW, factor)
    expect(shortcut).to_be_visible()
    if not visible:
        normal = shortcut.evaluate(size)
        shortcut.evaluate("(el, px) => el.style.setProperty('font-size', px+'px', 'important')",
                          normal * factor)
    at_rest(page)
    assert shortcut.evaluate(size) == pytest.approx(normal * factor, abs=.1)
    assert shortcut.evaluate("""el => {
        const rect = el.getBoundingClientRect();
        const label = document.createRange();
        label.selectNodeContents(el.lastChild);
        const text = label.getBoundingClientRect();
        return text.left >= rect.left && text.right <= rect.right+.5 &&
            text.top >= rect.top && text.bottom <= rect.bottom+.5;
    }""")


def _touch_target(control):
    """Check before a Playwright tap can auto-scroll past the bottom navigation."""
    expect(control).to_be_visible()
    assert control.evaluate("""el => {
        const r = el.getBoundingClientRect();
        const rail = document.querySelector('.rail').getBoundingClientRect();
        return r.width >= 44 && r.height >= 44 && r.top >= 0 && r.bottom <= rail.top + .1 &&
            r.left >= 0 && r.right <= innerWidth && el.scrollWidth <= el.clientWidth + 1 &&
            el.contains(document.elementFromPoint(r.x+r.width/2, r.y+r.height/2));
    }""")


@pytest.mark.parametrize("width,height,zoom", [(320, 568, 1.5), (568, 320, 1), (390, 844, 1)])
def test_teacher_first_group_is_reachable_from_welcome(phone, extended, tmp_path, width, height, zoom):
    from mobile_trial import at_rest

    phone.set_viewport_size(dict(width=width, height=height))
    phone.goto(extended + "/#/login")
    login(phone, TEACHER)
    first = phone.locator("#queue a[data-entry]").first
    expect(first).to_be_visible()
    expect(phone.locator("#board-lesson")).to_be_visible()
    at_rest(phone)
    jump = phone.locator("#queue-shortcut")
    if zoom > 1:
        _enlarge_with_shortcut(phone, jump, zoom)
    phone.screenshot(path=tmp_path / f"teacher-{width}.png")
    assert phone.evaluate('document.documentElement.scrollWidth <= innerWidth')
    if width == 390:
        expect(jump).to_be_hidden()
    else:
        _touch_target(jump)
        _touch_target(phone.locator("#resume-sheet"))
        _touch_target(phone.locator(".board-timetable"))
        expect(phone.locator(".board-timetable")).to_have_accessible_name("查看课表")
        assert phone.evaluate("""() => {
            const links = ['#resume-sheet','.board-timetable','#queue-shortcut'].map(s => document.querySelector(s));
            return links.every((el,i) => {
                const r=el.getBoundingClientRect(), y=r.top+r.height/2;
                return (!i || r.left-links[i-1].getBoundingClientRect().right>=9.5) &&
                    [r.left+3,r.right-3].every(x => el.contains(document.elementFromPoint(x,y)));
            });
        }""")
        jump.tap()
        expect(phone.locator("#queue-section")).to_be_focused()
        phone.screenshot(path=tmp_path / f"teacher-{width}-jump.png")
    _touch_target(first)
    target = first.get_attribute("href")
    first.tap()
    expect(phone).to_have_url(extended + "/" + target)
    expect(phone.locator(".score-input").first).to_be_visible()


def test_large_date_keeps_weekday_whole_and_mark_sealed(phone, extended, tmp_path):
    from mobile_trial import at_rest

    phone.clock.set_fixed_time("2026-12-14T08:00:00")
    phone.set_viewport_size(dict(width=320, height=568))
    phone.goto(extended + "/#/login")
    login(phone, STUDENT)
    events = [dict(session_id="next", course_id="crs_01", course_name="JavaWeb 应用开发",
                   session_date="2026-12-15", starts_at="09:00", ends_at="11:00",
                   kind="EXAM", room="明德楼 302")]
    phone.route("**/api/campus/overview", lambda r: r.fulfill(json={"unread": 0, "sessions": events}))
    phone.goto(extended + "/#/student/today")
    expect(phone.locator(".next-session")).to_contain_text("明德楼 302")
    letter = phone.locator("#marksNote")
    jump = phone.locator("[data-jump-letter]")
    expect(letter).to_be_visible()
    at_rest(phone)
    expect(jump).to_be_hidden()
    _touch_target(letter)
    _enlarge_with_shortcut(phone, jump, 1.5)
    phone.screenshot(path=tmp_path / "student-320.png")
    _touch_target(jump)
    for selector in (".day-date", ".day-period"):
        assert phone.locator(selector).evaluate("""el =>
            el.getClientRects().length === 1 && el.getBoundingClientRect().right <=
                document.querySelector('[data-jump-letter]').getBoundingClientRect().left""")
    assert phone.evaluate("document.documentElement.scrollWidth <= innerWidth")
    jump.tap()
    expect(letter).to_be_focused()
    expect(letter).to_have_attribute("aria-expanded", "false")
    expect(phone.locator("#revealed")).to_be_hidden()
    _touch_target(letter)
    phone.screenshot(path=tmp_path / "student-320-jump.png")
    assert phone.locator("#sealedNote").evaluate("""el => {
        const range = document.createRange();
        range.selectNodeContents(el);
        return range.getClientRects().length === 1;
    }""")
    phone.keyboard.press("Enter")
    expect(phone.locator("#revealed")).to_be_visible()
    expect(letter).to_have_attribute("aria-expanded", "true")


def test_wide_stats_stay_beside_courses_during_search_and_resize(tab, extended, tmp_path):
    import json

    tab.goto(extended + "/#/login")
    login(tab, STUDENT)
    tab.goto(extended + "/#/student/grades")
    rows = tab.locator(".student-courses tbody tr:visible")
    expect(rows).to_have_count(4)
    results = []
    for width in (1366, 1080, 1024, 1280):
        tab.set_viewport_size(dict(width=width, height=768))
        if width == 1280:
            tab.fill("#student-course-search", "PY-301")
            expect(rows).to_have_count(1)
            expect(rows.locator(".result-number")).to_have_text("0.0")
            expect(tab.locator(".summary-scope")).to_be_visible()
        expect(tab.locator("#student-match-count")).to_have_text("1 / 4 门" if width == 1280 else "4 门")
        header = tab.locator(".report-heading").evaluate("""line => {
            const h = line.querySelector("h1").getBoundingClientRect();
            const n = line.querySelector("#student-match-count");
            const r = n.getBoundingClientRect();
            return {width:innerWidth, gap:r.left-h.right, offset:Math.abs(r.y+r.height/2-h.y-h.height/2),
                    text:n.innerText, visible:r.height>0 && r.right<=innerWidth && r.left>=0};
        }""")
        assert header["visible"] and 8 <= header["gap"] <= 20 and header["offset"] < 1, header
        results.append(header)
        tab.screenshot(path=tmp_path / f"grades-{width}.png")
        assert tab.evaluate("document.documentElement.scrollWidth <= innerWidth")
        if width >= 1080:
            stats = tab.locator(".study-summary")
            expect(stats.locator(".metric dd").last).to_have_text("21.0")
            assert stats.evaluate("""el => {
                const summary = el.getBoundingClientRect();
                const courses = document.querySelector('.student-courses').getBoundingClientRect();
                return courses.right < summary.left && summary.right <= innerWidth &&
                    summary.top <= courses.top && el.scrollWidth <= el.clientWidth + 1;
            }""")
    (tmp_path / "heading.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf8")


def _open_reader_account(page):
    if page.locator("#personal-tools").is_visible():
        page.locator("#personal-tools").click()
    page.get_by_role("button", name="账号与安全", exact=True).click()
    dialog = page.get_by_role("dialog", name="账号与安全")
    expect(dialog).to_be_visible()
    return dialog


def _reader_login(page, base):
    # Core students use the actual classroom URL without a mobile navigation rail.
    page.goto(base + "/#/login")
    page.fill("#loginName", STUDENT[0])
    page.fill("#password", STUDENT[1])
    page.click("#login-btn")
    expect(page).to_have_url(base + "/student/grades")
    expect(page.locator(".core-reader .student-courses tbody tr")).to_have_count(4)


def test_classroom_account_keeps_one_grade_view_and_discards_private_fields(phone, core, tmp_path):
    phone.set_default_navigation_timeout(16000)
    phone.set_viewport_size(dict(width=320, height=568))
    loads = []
    phone.on("request", lambda r: loads.append(r.url) if "/api/student/" in r.url else None)
    _reader_login(phone, core)
    search = phone.locator("#student-course-search")
    search.fill("DB-201")
    expect(phone.locator(".student-courses tbody tr:visible")).to_have_count(1)
    search.evaluate("el => window.originalSearch = el")
    before = phone.evaluate("history.length")
    dialog = _open_reader_account(phone)
    expect(dialog.locator("#session-list")).to_have_attribute("data-state", "ready")
    expect(phone).to_have_url(core + "/student/grades")
    expect(dialog.locator("[data-close-account]")).to_be_focused()
    for panel in ("sessions", "password", "recovery"):
        button = dialog.locator(f'[aria-controls="account-{panel}"]')
        button.tap()
        expect(button).to_have_attribute("aria-pressed", "true")
        expect(dialog.locator(f"#account-{panel}")).to_be_visible()
        expect(dialog.locator("section:visible")).to_have_count(1)
        assert dialog.evaluate("""el => [el, ...el.querySelectorAll('section:not([hidden]), .account-body')]
            .every(x => x.scrollWidth <= x.clientWidth+1)""")
        assert dialog.locator("section:visible .enterprise-panel-head h2").evaluate("""el =>
            el.getBoundingClientRect().left >= el.closest('dialog').getBoundingClientRect().left + 12""")
        phone.screenshot(path=tmp_path / f"reader-{panel}.png")
        if panel == "password":
            dialog.locator("#security-current-password").fill("unsaved")
            dialog.locator("#security-password-submit").click()
            expect(dialog.locator("#security-password-error")).not_to_be_empty()
    dialog.locator("#recovery-password").fill(STUDENT[1])
    dialog.locator("#recovery-code-form [type=submit]").click()
    expect(dialog.locator("#recovery-output code")).to_be_visible()
    phone.keyboard.press("Escape")
    expect(dialog).to_have_count(0)
    expect(phone.locator("#personal-tools")).to_be_focused()
    expect(search).to_have_value("DB-201")
    assert search.evaluate("el => el === window.originalSearch")
    assert phone.evaluate("history.length") == before
    reopened = _open_reader_account(phone)
    expect(reopened.locator("#security-current-password")).to_have_value("")
    expect(reopened.locator("#recovery-output")).to_be_empty()
    phone.set_viewport_size(dict(width=1280, height=760))
    expect(reopened.locator("#session-list")).to_have_attribute("data-state", "ready")
    phone.screenshot(path=tmp_path / "reader-desktop.png")
    reopened.locator("[data-close-account]").click()
    expect(phone.locator(".scholar-tools > .userbar")).to_be_focused()
    assert loads == [core + "/api/student/courses?includeProfile=true"]


def test_classroom_old_account_bookmark_and_session_retry(tab, core, tmp_path):
    _reader_login(tab, core)
    tab.set_viewport_size({"width": 320, "height": 568})
    request_id = "a01f" * 8
    tab.route("**/api/auth/sessions", lambda r: r.fulfill(
        status=503, headers={"X-Request-ID": request_id},
        json={"error": "TEMPORARY", "message": "稍后再试"}), times=1)
    tab.goto(core + "/#/account/security")
    dialog = tab.get_by_role("dialog", name="账号与安全")
    expect(dialog).to_be_visible()
    expect(tab).to_have_url(core + "/student/grades")
    expect(tab.locator(".core-reader .student-courses tbody tr")).to_have_count(4)
    sessions = dialog.locator("#session-list")
    expect(sessions).to_have_attribute("data-state", "error")
    for text in ("稍后再试", "TEMPORARY", "请求号 " + request_id):
        expect(sessions).to_contain_text(text)
    expect(dialog).not_to_contain_text("正在读取")
    assert sessions.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    tab.screenshot(path=tmp_path / "reader-retry.png")
    dialog.locator("#retry-sessions").press("Enter")
    expect(sessions).to_have_attribute("data-state", "ready")
    expect(dialog.locator("#session-policy")).to_contain_text("空闲时限 120 分钟")
    expect(dialog.locator("#refresh-sessions")).to_be_focused()
    tab.set_viewport_size({"width": 568, "height": 320})
    expect(tab.locator("#personal-tools")).to_be_attached()
    tab.screenshot(path=tmp_path / "reader-landscape.png")
    for name, selector in (("password", "#security-password-submit"),
                           ("recovery", "#recovery-code-form [type=submit]")):
        dialog.locator(f'[aria-controls="account-{name}"]').click()
        submit = dialog.locator(selector)
        submit.focus()
        expect(submit).to_be_focused()
        expect(submit).to_be_in_viewport(ratio=.99)
        expect(dialog.locator("[data-close-account]")).to_be_in_viewport(ratio=.99)
        assert dialog.evaluate("""el => {
            const body=el.querySelector('.account-body');
            return body.scrollWidth <= body.clientWidth+1 && body.scrollTop>0;
        }""")
        tab.screenshot(path=tmp_path / f"landscape-{name}.png")
    dialog.locator("[data-close-account]").click()
    expect(tab.locator("#personal-tools")).to_be_focused()
    assert tab.reload().ok
    expect(tab.locator(".student-courses tbody tr")).to_have_count(4)
    expect(dialog).to_have_count(0)


def test_password_write_distinguishes_service_from_field_failure(tab, core, tmp_path):
    tab.set_default_navigation_timeout(18000)
    tab.set_viewport_size(dict(width=320, height=568))
    _reader_login(tab, core)
    dialog = _open_reader_account(tab)
    expect(dialog.locator("#session-list")).to_have_attribute("data-state", "ready")
    dialog.locator('[aria-controls="account-password"]').click()
    form = dialog.locator("#security-password-form")
    current = form.locator("#security-current-password")
    new = form.locator("#security-new-password")
    confirm = form.locator("#security-confirm-password")
    message = form.locator("#security-password-error")
    submit = form.locator("#security-password-submit")
    proposed = "demo-only-unsubmitted"
    current.fill("invalid-fixture")
    new.fill(proposed)
    confirm.fill(proposed)
    path = "**/api/auth/password"
    # Only the deliberately incorrect current value reaches the temporary server.
    with tab.expect_response(path) as first:
        submit.click()
    assert first.value.status == 403 and first.value.json()["error"] == "CURRENT_PASSWORD_INVALID"
    expect(current).to_be_focused()
    expect(current).to_have_attribute("aria-invalid", "true")
    expect(message).to_contain_text("当前口令不正确")
    fake_id = "ae02"*8
    tab.route(path, lambda r: r.fulfill(status=503, headers={"X-Request-ID":fake_id},
        json={"error":"TEMPORARY", "message":"服务暂不可用"}), times=1)
    submit.click()
    expect(message).to_contain_text(fake_id)
    expect(message).to_contain_text("TEMPORARY")
    expect(message).to_be_focused()
    expect(form.locator('[aria-invalid=true]')).to_have_count(0)
    expect(new).to_have_value(proposed)
    expect(message).to_be_in_viewport(ratio=.99)
    tab.screenshot(path=tmp_path / "password-service.png")
    tab.route(path, lambda r: r.fulfill(status=400, json={"error":"VALIDATION_FAILED",
        "message":"新口令无效", "fieldErrors":[{"field":"newPassword"}]}), times=1)
    submit.click()
    expect(new).to_be_focused()
    expect(new).to_have_attribute("aria-invalid", "true")
    expect(form.locator('[aria-invalid=true]')).to_have_count(1)
    # Let the application's own timeout and abort handler fire on a held mock write.
    tab.clock.install()
    tab.evaluate("""() => {
      const original=window.fetch;
      window.testWrites=0;
      window.fetch=(url,options)=>{
        if(url!=='/api/auth/password') return original(url,options);
        window.testWrites++;
        return new Promise((_,fail)=>options.signal.addEventListener('abort',()=>fail(options.signal.reason)));
      };
    }""")
    submit.click()
    expect(submit).to_be_disabled()
    tab.clock.fast_forward(16000)
    expect(message).to_contain_text("REQUEST_TIMEOUT")
    expect(message).to_contain_text("刷新核对")
    expect(form.locator('[aria-invalid=true]')).to_have_count(0)
    expect(new).to_have_value(proposed)
    expect(confirm).to_have_value(proposed)
    expect(submit).to_be_enabled()
    assert tab.evaluate("window.testWrites") == 1


def test_failed_session_writes_expose_request_and_do_not_repeat(tab, core, tmp_path):
    tab.set_default_navigation_timeout(18000)
    tab.set_viewport_size(dict(width=568, height=320))
    _reader_login(tab, core)
    reads, writes = [], []
    token = "bafe"*8

    def sessions(route):
        reads.append(route.request.method)
        route.fulfill(json={"items":[{"sessionId":"me","current":True},
                                    {"sessionId":"elsewhere","current":False}],
                            "idleTimeoutMinutes":120,"absoluteTimeoutMinutes":720})

    def unavailable(route):
        writes.append(route.request.method)
        route.fulfill(status=503, headers={"X-Request-ID":token},
                      json={"error":"UNAVAILABLE","message":"稍后再试"})

    tab.route("**/api/auth/sessions", sessions)
    tab.route("**/api/auth/sessions/*", unavailable)
    dialog = _open_reader_account(tab)
    status = dialog.locator("#session-message")
    for i, (selector,method) in enumerate([("[data-revoke-session][data-current=false]", "DELETE"),
                                            ("#revoke-others", "POST")],1):
        expect(dialog.locator("#session-list")).to_have_attribute("data-state","ready")
        dialog.locator(selector).press("Enter")
        tab.locator(".decision-dialog [value=accept]").press("Enter")
        expect(status).to_be_focused()
        expect(status).to_contain_text("UNAVAILABLE")
        expect(status).to_contain_text(token)
        expect(status).to_be_in_viewport(ratio=.99)
        assert status.evaluate("el=>el.scrollWidth<=el.clientWidth+1")
        tab.screenshot(path=tmp_path / f"revoke-{method}.png")
        assert len(writes)==i and writes[-1]==method
        dialog.locator("#refresh-sessions").press("Enter")
        expect(status).to_be_empty()
        expect(dialog.locator("#refresh-sessions")).to_be_focused()
        assert reads == ["GET"]*(i+1)
    assert writes == ["DELETE","POST"]


def test_invalid_session_list_offers_only_read_retry(tab, extended):
    tab.goto(extended + "/#/login")
    login(tab, STUDENT)
    tab.goto(extended + "/#/account/security")
    sessions = tab.locator("#session-list")
    field = tab.locator("#security-current-password")
    expect(sessions).to_have_attribute("data-state", "ready")
    writes = []
    tab.on("request", lambda r: writes.append(r) if r.method in {"POST", "DELETE"} else None)
    me = {"sessionId": "mine", "current": True}
    cases = [[me, {"current": False}], [me, dict(me, current=False)],
             [me, {"sessionId": "another", "current": "false"}],
             [dict(me, current=False)], [me, dict(me, sessionId="another")],
             [me, {"sessionId": " ", "current": False}], [me, None]]
    trigger = tab.locator("#refresh-sessions")
    for items in cases:
        pending = hold_request(tab, lambda button=trigger: button.press("Enter"), "**/api/auth/sessions")
        field.fill("temporary")
        field.evaluate("el=>el.setSelectionRange(1,5)")
        pending.fulfill(json={"items": items})
        expect(sessions).to_have_attribute("data-state", "error")
        expect(sessions.locator("[data-revoke-session]")).to_have_count(0)
        expect(field).to_be_focused()
        assert field.evaluate("el=>[el.selectionStart,el.selectionEnd]") == [1, 5]
        trigger = tab.locator("#retry-sessions")
    trigger.press("Enter")
    expect(sessions).to_have_attribute("data-state", "ready")
    expect(sessions.locator('[data-current="true"]')).to_have_count(1)
    expect(field).to_have_value("temporary")
    assert not writes


def test_delayed_session_read_respects_password_focus(tab, extended):
    tab.set_default_navigation_timeout(18000)
    tab.goto(extended + "/#/login")
    login(tab, STUDENT)
    tab.goto(extended + "/#/account/security")
    sessions = tab.locator("#session-list")
    refresh = tab.locator("#refresh-sessions")
    field = tab.locator("#security-current-password")
    expect(sessions).to_have_attribute("data-state", "ready")
    result = []
    for index, ok in enumerate((True, False, True)):
        trigger = tab.locator("#retry-sessions") if index == 2 else refresh
        held = hold_request(tab, lambda button=trigger: button.press("Enter"), "**/api/auth/sessions")
        expect(sessions).to_have_attribute("data-state", "loading")
        field.fill("temporary")
        field.evaluate("el=>el.setSelectionRange(2,5)")
        expect(field).to_be_focused()
        if ok:
            held.fulfill(response=held.fetch())
        else:
            held.fulfill(status=503, json={"error": "TEMPORARY", "message": "稍后再试"})
        expect(sessions).to_have_attribute("data-state", "ready" if ok else "error")
        expect(sessions).to_have_attribute("aria-busy", "false")
        result.append(field.evaluate("""el=>[document.activeElement.id,el.selectionStart,el.selectionEnd]"""))
        expect(field).to_have_value("temporary")
    assert result == [["security-current-password", 2, 5]] * 3, result


def test_reader_session_error_large_type_targets(tab, core, tmp_path):
    tab.set_default_navigation_timeout(18000)
    tab.set_viewport_size(dict(width=320, height=568))
    _reader_login(tab, core)
    token = "ab13" * 8
    tab.route("**/api/auth/sessions", lambda route: route.fulfill(
        status=503, headers={"X-Request-ID": token},
        json={"message": "稍后再试", "error": "TEMPORARY"}), times=1)
    dialog = _open_reader_account(tab)
    retry = dialog.locator("#retry-sessions")
    expect(retry).to_be_visible()
    expect(dialog.locator(".error-reference")).to_contain_text(token)

    def magnify(scope):
        # The dialog is outside <main>. Enlarge visible text once per element,
        # including the reference the server just supplied.
        return scope.evaluate("""base => {
            const nodes = [...base.querySelectorAll('*')].filter(el =>
              el instanceof HTMLElement && el.offsetWidth && !el.hasAttribute('data-scaled-test') &&
              [...el.childNodes].some(n=>n.nodeType===3 && n.textContent.trim()));
            const sizes=nodes.map(el=>parseFloat(getComputedStyle(el).fontSize));
            nodes.forEach((el,i)=>{
              el.style.setProperty('font-size',sizes[i]*1.5+'px','important');
              el.setAttribute('data-scaled-test','');
            });
            return nodes.length;
        }""")

    def hit(control):
        control.focus()
        expect(control).to_be_focused()
        expect(control).to_be_in_viewport(ratio=.99)
        assert control.evaluate("""el=>{
            const r=el.getBoundingClientRect();
            return r.width>=44 && r.height>=44 &&
                el.contains(document.elementFromPoint(r.left+r.width/2,r.top+r.height/2));
        }""")
        assert dialog.evaluate("""el=>[el,el.querySelector('.account-body')].every(e=>
            e.scrollWidth<=e.clientWidth+1)""")

    assert magnify(dialog) >= 8
    for width, height in [(320,568),(568,320)]:
        tab.set_viewport_size(dict(width=width, height=height))
        hit(dialog.locator("[data-close-account]"))
        assert dialog.locator(".account-choices button").evaluate_all("""buttons =>
            buttons.length===3 && buttons.every(button=>{
                const range=document.createRange();
                range.selectNodeContents(button);
                const lines=range.getClientRects(), bounds=button.getBoundingClientRect();
                return lines.length===1 && lines[0].left>=bounds.left && lines[0].right<=bounds.right+.5;
            })""")
        hit(retry)
        tab.screenshot(path=tmp_path / f"large-retry-{width}.png")
    tab.route("**/api/auth/sessions", lambda r: r.fulfill(json={
        "items": [{"sessionId": "current", "current": True}, {"sessionId": "other", "current": False}],
        "idleTimeoutMinutes": 120, "absoluteTimeoutMinutes": 720}), times=1)
    retry.press("Enter")
    expect(dialog.locator("#refresh-sessions")).to_be_focused()
    assert magnify(dialog)>0
    for width, height in [(568,320),(320,568)]:
        tab.set_viewport_size(dict(width=width, height=height))
        hit(dialog.locator("#revoke-others"))
        tab.screenshot(path=tmp_path / f"large-revoke-{width}.png")
        hit(dialog.locator("[data-close-account]"))
    tab.keyboard.press("Escape")
    expect(dialog).to_have_count(0)


def test_session_keyboard_revoke_and_reread_returns_focus(tab, core, tmp_path):
    # Synthetic session replies keep this keyboard test independent of other logins.
    _reader_login(tab, core)
    search = tab.locator("#student-course-search")
    search.fill("DB-201")
    writes = []
    reads = []

    def sessions(route):
        reads.append(route.request.method)
        if len(reads) == 3:
            route.fulfill(status=503, json={"message": "会话暂不可用"})
            return
        items = [{"sessionId": "active", "current": True}]
        if len(writes) < 2:
            items.append({"sessionId": f"other-{len(writes)}", "current": False})
        route.fulfill(json={"idleTimeoutMinutes": 120, "absoluteTimeoutMinutes": 720, "items": items})

    def revoke(route):
        writes.append(route.request.method)
        route.fulfill(json={"revokedCount": 1})

    tab.route("**/api/auth/sessions", sessions)
    tab.route("**/api/auth/sessions/revoke-others", revoke)
    dialog = _open_reader_account(tab)
    for focus in ("#refresh-sessions", "#retry-sessions"):
        dialog.locator("#revoke-others").press("Enter")
        tab.locator(".decision-dialog [value=accept]").press("Enter")
        expect(dialog.locator(focus)).to_be_focused()
        expect(dialog.locator(focus)).to_be_enabled()
        if focus == "#refresh-sessions":
            tab.keyboard.press("Tab")
            expect(dialog.locator("summary").first).to_be_focused()
    tab.screenshot(path=tmp_path / "revoke-retry.png")
    tab.keyboard.press("Enter")
    expect(dialog.locator("#refresh-sessions")).to_be_focused()
    expect(dialog.locator("#revoke-others")).to_be_disabled()
    assert writes == ["POST", "POST"] and reads == ["GET"] * 4
    tab.keyboard.press("Escape")
    expect(dialog).to_have_count(0)
    expect(search).to_have_value("DB-201")
    expect(tab.locator(".student-courses tbody tr:visible")).to_have_count(1)


def test_classroom_progress_matches_missing_absent_deferred_and_zero(exclusive, tab, tmp_path):
    # This fixture changes teaching data and must not share the module database.
    with exclusive(*fixture_args(), "--app.core-teaching=true",
                         env=server_env(os.environ, True)) as base:
        tab.goto(base + "/#/login")
        login(tab, TEACHER)
        headers = tab.evaluate("Store.headers()")
        weights = {"version": 2, "weights": {"practice": 40, "routine": 0, "exam": 60}, "rows": [
            {"studentId": "stu_0101", "examState": "REGULAR", "practice": 80, "exam": None},
            {"studentId": "stu_0102", "examState": "ABSENT"},
            {"studentId": "stu_0103", "examState": "DEFERRED"},
            {"studentId": "stu_0104", "examState": "REGULAR", "practice": 0, "exam": 0},
        ]}
        saved = tab.request.put(base + "/api/results/weights/sh_02a", headers=headers, data=weights)
        assert saved.ok, saved.status
        stats = saved.json()["courseStats"]
        assert stats["notRecorded"] == 3 and stats["failed"] == 1
        with tab.expect_response("**/api/teacher/gradebook") as response:
            tab.get_by_text("查看各班录入进度", exact=True).click()
        group = next(r for r in response.value.json()["groups"] if r.get("groupId") == "grp_02a")
        assert group["recorded"] == group["below60"] == 1 and group["members"] == 4
        tab.select_option("#board-course", "crs_02")
        expect(tab.locator("#queue .board-progress-copy b")).to_have_text("1 / 4")
        expect(tab.locator("#board-sample")).to_contain_text("有效成绩 1 人次")
        expect(tab.locator("#board-workflow")).to_contain_text("待补录 3 项")
        caption = tab.locator(".board-caption:has(#board-sample)")
        expect(caption).to_contain_text("0 分计入成绩")
        expect(caption).to_contain_text("空分、缺考和缓考均待补录")
        caption.scroll_into_view_if_needed()
        tab.screenshot(path=tmp_path / "progress-core.png")


def test_today_in_class_keeps_the_letter_private_and_lesson_actions_usable(phone, extended, tmp_path):
    phone.set_viewport_size({"width": 320, "height": 568})
    phone.clock.set_fixed_time("2026-12-14T08:00:00")
    phone.goto(extended + "/#/login")
    login(phone, STUDENT)
    events = [dict(session_id="active-lesson", course_id="crs_01",
                   course_name="面向对象分析与设计及企业级应用综合实践",
                   session_date="2026-12-14", starts_at="08:00", ends_at="10:00",
                   kind="LESSON", room="明德楼 302")]
    phone.route("**/api/campus/overview", lambda r: r.fulfill(json={"unread": 0, "sessions": events}))
    phone.goto(extended + "/#/student/today")
    letter = phone.locator("#marksNote")
    expect(letter).to_be_visible()
    expect(phone.locator(".lead h1")).to_have_text(events[0]["course_name"])
    expect(phone.locator(".heroactions .primary")).to_have_text("翻开课程")
    leave = phone.get_by_role("link", name="申请请假", exact=True)
    expect(leave).to_have_attribute("href", "#/campus/attendance?session=active-lesson")
    jump = phone.locator("[data-jump-letter]")
    _enlarge_with_shortcut(phone, jump, 1.5)
    phone.screenshot(path=tmp_path / "today-in-class.png")
    _touch_target(jump)
    _touch_target(leave)
    _touch_target(phone.locator(".heroactions .primary"))
    assert phone.locator(".when time").evaluate("""el => {
        const range = document.createRange();
        range.selectNodeContents(el);
        return range.getClientRects().length === 1;
    }""")
    assert phone.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert phone.locator(".day-period").evaluate("""el => el.getBoundingClientRect().right <=
        document.querySelector('[data-jump-letter]').getBoundingClientRect().left""")
    jump.tap()
    expect(letter).to_be_focused()
    expect(letter).to_have_attribute("aria-expanded", "false")
    expect(phone.locator("#revealed")).to_be_hidden()
    _touch_target(letter)
    phone.screenshot(path=tmp_path / "today-in-class-jump.png")
    letter.tap()
    expect(phone.locator("#revealed")).to_be_visible()
    expect(leave).to_be_attached()
    expect(phone.locator(".heroactions .primary")).to_be_enabled()


def _extra_reads(urls):
    return len(urls) - len(set(urls))


def test_published_letters_keep_other_marks_private(phone, extended, tmp_path):
    import json
    from time import perf_counter
    from mobile_trial import at_rest

    phone.set_viewport_size(dict(width=390, height=844))
    phone.goto(extended + "/#/login")
    login(phone, STUDENT)
    phone.goto(extended + "/#/student/today")
    note = phone.locator(".daybook .notation")
    first = phone.locator("#marksNote")
    expect(first).to_be_visible()
    at_rest(phone)
    expect(note).not_to_contain_text("42.0", use_inner_text=True)
    reads = []
    phone.on("request", lambda r: reads.append(r.url) if "/api/student/courses" in r.url else None)
    target = note.get_by_role("button").filter(has_text="PY-301")
    phone.screenshot(path=tmp_path / "sealed.png")
    direct = target.count() == 1
    # Observe actual trusted clicks, including an accidental second activation.
    phone.evaluate("""() => {
        window.lookupClicks = [];
        document.addEventListener('click', e => {
            if (e.isTrusted) window.lookupClicks.push(e.target.closest('button,a')?.id || 'other');
        }, true);
    }""")
    start = perf_counter()
    if direct:
        _touch_target(target)
        target.tap()
        expect(target).to_contain_text("0.0", use_inner_text=True)
    else:
        phone.locator('.daybook a[href="#/student/grades"]').tap()
        row = phone.locator(".student-courses tbody tr:visible").filter(has_text="PY-301")
        expect(row).to_contain_text("0.0", use_inner_text=True)
    elapsed = round((perf_counter() - start) * 1000)
    at_rest(phone)
    phone.screenshot(path=tmp_path / "python.png")
    # Count other visible results by course, even if a number spans multiple nodes.
    exposed = r"""() => {
        const selector = '.grade-letter,.student-courses tbody tr';
        const rows = [...document.querySelectorAll(selector)];
        const note = document.querySelector('.daybook .notation');
        const labels = new Set(['数据库应用','DB-201','JavaWeb 应用开发','JAVA2026A',
                                'Web 前端基础','WEB-101','2026 秋季学期']);
        function visibleResult(container, outside=false) {
            const walker = document.createTreeWalker(container, NodeFilter.SHOW_TEXT);
            const range = document.createRange();
            let text = '';
            while (walker.nextNode()) {
                const node = walker.currentNode;
                const parent = node.parentElement;
                if (outside && parent.closest(selector)) continue;
                if (parent.matches('.scoretext > strong,.scoretext > small,[data-choose] b,[data-choose] small')
                        && labels.has(node.data.trim())) continue;
                if (getComputedStyle(parent).visibility !== 'visible') continue;
                range.selectNodeContents(node);
                if (range.getClientRects().length) text += node.data;
            }
            return /[0-9]|缺考|缓考|通过|及格|未考/.test(text);
        }
        const extras = rows.filter(row => {
            const code = row.querySelector('.scoretext > small, [data-choose] small');
            return code?.textContent.trim() !== 'PY-301' && visibleResult(row);
        });
        return extras.length + Number(Boolean(note && visibleResult(note,true)));
    }"""
    unrelated = phone.evaluate(exposed)
    actions = phone.evaluate("window.lookupClicks")
    (tmp_path / "lookup.json").write_text(json.dumps(dict(
        direct=direct, taps=len(actions), actions=actions, read_requests=len(reads), scripted_ms=elapsed,
        retries=_extra_reads(reads), other_marks_visible=unrelated, target="PY-301", score="0.0",
    )), encoding="utf8")
    assert unrelated == 0 and direct and actions == [target.get_attribute("id")]
    assert not reads
    # Negative controls after the observation window. Do not submit test marks.
    assert _extra_reads(["courses", "courses", "courses"]) == 2
    first.evaluate("""e => {
        const decoy = document.createElement('span');
        decoy.className = 'score';
        decoy.id = 'decoy';
        decoy.innerHTML = '<span>8</span><span>7.5</span>';
        e.append(decoy);
    }""")
    assert phone.evaluate(exposed) == 1
    decoy = phone.locator("#decoy")
    decoy.evaluate("el => { el.removeAttribute('class'); el.textContent = '87.5'; }")
    assert phone.evaluate(exposed) == 1
    decoy.evaluate("el => { el.innerHTML = '<span>缓</span><span>考</span>'; }")
    assert phone.evaluate(exposed) == 1
    decoy.evaluate("""el => {
        el.closest('[data-letter]').querySelector('.scoretext').append(el);
        el.textContent = '87.5';
    }""")
    assert phone.evaluate(exposed) == 1
    decoy.evaluate("""el => {
        el.closest('.notation').append(el);
        el.setAttribute('role','status');
        el.textContent = '缓考';
    }""")
    assert phone.evaluate(exposed) == 1
    decoy.evaluate("el => { el.hidden = true; }")
    assert phone.evaluate(exposed) == 0
    decoy.evaluate("el=>el.remove()")
    assert phone.evaluate(exposed) == 0
    expect(note.get_by_role("button")).to_have_count(2)
    expect(target).to_have_attribute("aria-expanded", "true")
    expect(first).to_have_attribute("aria-expanded", "false")
    links = note.locator("a:visible")
    expect(links).to_have_count(2)
    review = links.filter(has_text="申请复核")
    review.focus()
    phone.keyboard.press("Escape")
    expect(target).to_be_focused()
    expect(links).to_have_count(0)
    target.press("Enter")
    first.tap()
    expect(target).to_have_attribute("aria-expanded", "false")
    expect(first).to_contain_text("42.0", use_inner_text=True)
    expect(target).not_to_contain_text("0.0", use_inner_text=True)
    target.tap()
    expect(first).to_have_attribute("aria-expanded", "false")
    assert phone.evaluate("window.lookupClicks.length") > len(actions)
    phone.evaluate("""() => {
        Object.defineProperty(document,'hidden',{value:true, configurable:true});
        document.dispatchEvent(new Event('visibilitychange'));
        delete document.hidden;
    }""")
    expect(target).to_have_attribute("aria-expanded", "false")
    target.tap()
    phone.evaluate("window.dispatchEvent(new Event('pagehide'))")
    expect(links).to_have_count(0)
    assert not reads


def test_letter_order_and_identity_are_stable(phone, extended, tmp_path):
    from mobile_trial import at_rest
    from phone_readability import GROW

    def publications(route):
        body = route.fetch().json()
        original = next(c for c in body["items"] if c["code"] == "DB-201")
        items = []
        for idx, stamp in enumerate([None, "2026-12-05T00:00:00Z", "2026-12-06T03:00:00+08:00",
                                     "2026-12-05T19:00:00Z", "2026-12-06T00:00:00Z"]):
            items.append(dict(original, code=f"DB-{idx}", courseId=f"id{idx}", publishedAt=stamp,
                              name="数据库应用与可视化数据工程实训"))
        items[2].update(score=None, passStatus=None, examState="ABSENT", feedback=None, statusLabel="缺考")
        items[4].update(score=100, passStatus="PASSED", statusLabel="已通过")
        route.fulfill(json=dict(body, items=items, total=len(items)))

    phone.set_viewport_size(dict(width=320, height=568))
    phone.goto(extended + "/#/login")
    login(phone, STUDENT)
    phone.route("**/api/student/courses", publications)
    phone.goto(extended + "/#/student/today")
    buttons = phone.locator(".notation").get_by_role("button")
    expect(buttons).to_have_count(3, timeout=3000)
    for i, code in enumerate(["DB-4", "DB-2", "DB-3"]):
        expect(buttons.nth(i)).to_have_accessible_name(re.compile(code))
        expect(buttons.nth(i)).not_to_have_accessible_name(re.compile("100|缺考|通过|42"))
    phone.evaluate(GROW, 1.5)
    at_rest(phone)
    first = buttons.first
    first.scroll_into_view_if_needed()
    first.press("Enter")
    expect(first).to_contain_text("100", use_inner_text=True)
    expect(first).to_have_accessible_name(re.compile("DB-4"))
    at_rest(phone)
    phone.screenshot(path=tmp_path / "long-100.png")
    assert phone.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert first.evaluate("b => b.scrollWidth <= b.clientWidth + 1")
    second = buttons.nth(1)
    second.press("Enter")
    expect(first).to_have_attribute("aria-expanded", "false")
    expect(second).to_contain_text("缺考", use_inner_text=True)
    expect(phone.locator(".notation a:visible").filter(has_text="补考与重修")).to_have_attribute(
        "href", "#/campus/attempts?course=id2")
    expect(phone.locator(".notation a:visible").filter(has_text="课程详情")).to_have_attribute(
        "href", re.compile("id2"))
    assert second.evaluate("b => b.scrollWidth <= b.clientWidth + 1")
    phone.screenshot(path=tmp_path / "long-absent.png")
    second.press("Escape")
    expect(second).to_be_focused()
    expect(second).not_to_have_accessible_name(re.compile("缺考"))


def test_office_summary_separates_pending_from_other_alerts(phone, extended, tmp_path):
    from urllib.parse import parse_qs, urlsplit

    phone.set_viewport_size(dict(width=320, height=568))
    phone.goto(extended + "/#/login")

    def mixed(route):
        params = parse_qs(urlsplit(route.request.url).query)
        if "category" in params:
            route.continue_()
            return
        data = route.fetch().json()
        data.update(pending=2, alertTotal=5, alertCounts=dict(full=1, setup=1, pending=2, missing=1))
        route.fulfill(json=data)

    phone.route("**/api/campus/overview*", mixed)
    login(phone, ("admin01", "123456"))
    term = phone.locator("[data-office-term]")
    term.select_option("term_autumn")
    summary = phone.locator(".office-tasks")
    queue = summary.locator("a[data-pending]")
    expect(queue).to_have_count(1, timeout=2200)
    expect(queue).to_contain_text("待审 2 项")
    expect(summary.locator(".edu-jump").first).to_contain_text("5 项需核查")
    expect(summary.locator(".edu-jump").first).to_contain_text("含待审")
    _touch_target(queue)
    assert summary.evaluate("el => el.scrollWidth <= el.clientWidth")
    phone.screenshot(path=tmp_path / "mixed.png")
    queue.tap()
    expect(phone.locator('[data-kind="pending"]')).to_have_attribute("aria-pressed", "true")
    expect(term).to_have_value("term_autumn")
    phone.go_back()
    expect(queue).to_have_count(1)
    expect(term).to_have_value("term_autumn")


def test_live_agenda_reads_a_changed_room_and_the_new_fourth_session(phone, browser, exclusive, tmp_path):
    """Real writes from two sessions. Only the failed refresh is intercepted."""
    from datetime import date, timedelta
    import json

    with exclusive(*fixture_args(), "--app.core-teaching=false", env=server_env(os.environ, True)) as server:
        phone.set_viewport_size(dict(width=320, height=568))
        phone.goto(server + "/#/login")
        login(phone, ("admin01", "123456"))
        headers = phone.evaluate("Store.headers()")
        steps = []

        def send(method, path, payload=None):
            reply = phone.request.fetch(server + "/api/" + path, method=method, data=payload, headers=headers)
            assert reply.ok, (method, path, reply.status, reply.text()[:200])
            steps.append(dict(method=method, path=path, status=reply.status))
            return reply.json()

        today = date.fromisoformat(send("GET", "campus/overview")["today"])
        term = send("POST", "campus/terms", dict(title="日程核对学期", start=str(today),
                                               end=str(today + timedelta(days=21))))
        course = send("POST", "campus/offerings", dict(term, code="SCH-026", name="课程调度实训",
                                                        teacherId="t_01", credits=2, capacity=10))
        rooms = [send("POST", "schedule/rooms", dict(name=label, capacity=32))["roomId"]
                 for label in ("北楼 101", "南楼 202")]
        slots = [dict(courseId=course["courseId"], roomId=rooms[0], date=str(today + timedelta(days=i)),
                      start="07:00", end="07:30") for i in range(5)]
        path = "schedule/sessions"
        ids = send("POST", path, dict(kind="CLASS", rows=slots))["saved"]
        assert len(ids) == 5
        phone.goto(server + "/#/campus/home?termId=" + term["termId"])
        rows = phone.locator(".agenda-list .edu-event")
        days = phone.locator(".agenda-days button")
        reset = phone.locator(".agenda-reset")
        refresh = phone.get_by_role("button", name="刷新 " + str(today) + " 的日程")
        expect(rows).to_have_count(4)
        expect(rows.first).to_have_attribute("href", "#/campus/timetable?session=" + ids[0])
        days.first.tap()
        expect(rows).to_have_count(1)
        expect(rows.first).to_contain_text("北楼 101")
        moved = dict(slots[0], roomId=rooms[1])
        changed = send("PUT", path + "/" + ids[0], dict(version=1, slot=moved))
        assert changed["saved"] == [ids[0]]
        expect(refresh).to_have_count(1, timeout=1800)
        _touch_target(refresh)
        refresh.tap()
        expect(rows.first).to_contain_text("南楼 202")
        expect(days.first).to_have_accessible_name(re.compile("1 场"))
        reset.tap()
        expect(rows.first).to_contain_text("南楼 202")
        phone.screenshot(path=tmp_path / "room.png")
        days.first.tap()
        expect(rows).to_have_count(1)
        changed = send("PUT", path + "/" + ids[0],
                       dict(version=2, slot=dict(moved, date=str(today + timedelta(days=9)))))
        assert changed["saved"] == [ids[0]]
        refresh.press("Enter")
        expect(days.first).to_have_accessible_name(re.compile("0 场"))
        expect(days.first).to_be_focused()
        expect(rows).to_have_count(0)
        reset.tap()
        expect(rows).to_have_count(4)
        visible = rows.evaluate_all("xs => xs.map(el => el.hash.split('session=')[1])")
        assert visible == ids[1:]
        replay = send("GET", "campus/overview?termId=" + term["termId"])
        assert [row["session_id"] for row in replay["sessions"]] == visible
        phone.screenshot(path=tmp_path / "substitute.png")
        (tmp_path / "agenda.json").write_text(json.dumps(dict(
            steps=steps, created=ids, roomChanged=ids[0], movedByDays=9, recent=visible,
        ), indent=2), encoding="utf8")

        # Cache a second day's address and a zero count before another session reschedules both.
        days.nth(1).tap()
        expect(rows.first).to_contain_text("北楼 101")
        days.nth(2).tap()
        expect(rows.first).to_have_attribute("href", "#/campus/timetable?session=" + ids[2])
        peer = browser.new_context(locale="zh-CN", reduced_motion="reduce")
        try:
            editor = peer.new_page()
            editor.goto(server + "/#/login")
            login(editor, ("admin01", "123456"))
            auth = editor.evaluate("Store.headers()")
            # Store.token is only a per-window sequence. Compare the isolated test sessions in memory.
            distinct = len({cookie["value"] for context in (phone.context, peer)
                            for cookie in context.cookies(server + "/api/me")
                            if cookie["name"] == "sms-session" and cookie["httpOnly"]}) == 2
            assert distinct
            for session, version, slot in [(ids[1], 1, dict(slots[1], roomId=rooms[1])), (ids[0], 3, moved)]:
                update = peer.request.put(server + "/api/" + path + "/" + session,
                                          data=dict(version=version, slot=slot), headers=auth)
                assert update.ok and update.json()["saved"] == [session]
        finally:
            peer.close()
        from urllib.parse import parse_qs, urlsplit
        from mobile_trial import at_rest

        observed, responses = [], []

        def response_info(response):
            url = urlsplit(response.url)
            if url.path == "/api/campus/overview":
                query = parse_qs(url.query)
                responses.append(dict(day=query.get("day", [None])[0], status=response.status,
                                      scoped=query.get("termId") == [term["termId"]]))

        phone.on("response", response_info)
        phone.on("request", lambda r: observed.append(r.method) if "/api/campus/overview" in r.url else None)
        phone.route("**/api/campus/overview*",
                    lambda route: route.fulfill(status=503, json={"message": "日程暂不可用"}), times=1)
        phone.locator(".agenda-refresh").tap()
        expect(phone.locator(".agenda-error")).to_be_visible()
        days.nth(1).tap()
        expect(rows).to_have_count(1)
        expect(rows.first).to_have_attribute("href", "#/campus/timetable?session=" + ids[1])
        phone.screenshot(path=tmp_path / "other-day.png")
        assert "南楼 202" in rows.inner_text(), (rows.inner_text(), observed)
        days.first.tap()
        expect(rows).to_have_count(1)
        expect(days.first).to_have_accessible_name(re.compile("1 场"))
        expect(rows.first).to_contain_text("南楼 202")
        expect(rows.first).to_have_attribute("href", "#/campus/timetable?session=" + ids[0])
        phone.screenshot(path=tmp_path / "restored-day.png")
        reset.tap()
        expect(rows).to_have_count(4)
        current = rows.evaluate_all("xs => xs.map(el => el.hash.split('session=')[1])")
        assert current == ids[:4]
        replay = send("GET", "campus/overview?termId=" + term["termId"])
        assert [row["session_id"] for row in replay["sessions"]] == current
        assert [row["room"] for row in replay["sessions"][:2]] == ["南楼 202", "南楼 202"]
        assert observed == ["GET"] * 4
        expect(reset).to_have_text("近期 4 场")
        assert [r["day"] for r in responses] == [str(today + timedelta(days=i)) for i in (2, 1, 0)] + [None]
        assert [r["status"] for r in responses] == [503, 200, 200, 200] and all(r["scoped"] for r in responses)
        phone.screenshot(path=tmp_path / "returned.png")
        rows.first.focus()
        for index in range(1, 4):
            phone.keyboard.press("Tab")
            expect(rows.nth(index)).to_be_focused()
        at_rest(phone)
        last = rows.last.evaluate("""row => {
            const b=row.getBoundingClientRect(), header=document.querySelector('.scholar-head');
            const rail=document.querySelector('.rail').getBoundingClientRect();
            const hit=y=>row.contains(document.elementFromPoint(b.x+b.width/2,y));
            return {height:b.height, top:b.top, bottom:b.bottom, rail:rail.top,
                header:header.getBoundingClientRect().bottom, hit:hit(b.top+3) && hit(b.bottom-3),
                focused:document.activeElement===row, overflow:row.parentElement.scrollHeight-row.parentElement.clientHeight};
        }""")
        phone.screenshot(path=tmp_path / "last.png")
        (tmp_path / "day-reads.json").write_text(json.dumps(dict(
            today=str(today), responses=responses, last=last), indent=2), encoding="utf8")
        assert last["header"] <= last["top"] and last["bottom"] <= last["rail"] and last["height"] >= 44, last
        assert last["hit"] and last["focused"] and last["overflow"] <= 1, last
        (tmp_path / "other-session.json").write_text(json.dumps(dict(
            peerWrites=[ids[1], ids[0]], afterFailure=current, calls=observed,
            rooms=[row["room"] for row in replay["sessions"]]
        ), ensure_ascii=False, indent=2), encoding="utf8")



def test_empty_office_day_can_discover_a_new_session(phone, extended, tmp_path):
    from urllib.parse import parse_qs, urlsplit
    from mobile_trial import at_rest

    day = "2030-02-21"
    calls = []
    phone.set_viewport_size(dict(width=320, height=568))
    phone.goto(extended + "/#/login")

    recent_calls = []
    event_data = dict(session_id="new-session", session_date=day, course_name="新开课",
                      starts_at="09:00:00", ends_at="09:00:30", room="文津楼 205", kind="CLASS")
    future = [dict(event_data, session_id=f"later-{i}", course_name=f"后续课程{i}",
                   session_date=f"2030-02-{22+i}") for i in range(4)]

    def schedule(route):
        selected = parse_qs(urlsplit(route.request.url).query).get("day")
        if not selected:
            recent_calls.append(route.request.method)
            data = route.fetch().json()
            entries = ([event_data] if len(calls) >= 2 else []) + future
            data.update(today=day, days=[dict(session_date=e["session_date"], events=1) for e in entries],
                        sessions=entries[:4])
            route.fulfill(json=data)
            return
        if selected != [day]:
            assert selected == ["2030-02-22"]
            route.fulfill(json=dict(_sample_overview([event_data, *future]), sessions=[future[0]]))
            return
        calls.append((route.request.method, selected))
        if len(calls) == 1:
            route.fulfill(status=503, json={"message": "请稍后重试"})
        else:
            route.fulfill(json=dict(today=day, sessions=[event_data], days=[
                dict(session_date=item["session_date"], events=1) for item in [event_data, *future]
            ]))

    phone.route("**/api/campus/overview*", schedule)
    login(phone, ("admin01", "123456"))
    days = phone.locator(".agenda-days button")
    body = phone.locator(".agenda-list")
    days.first.tap()
    expect(days.first).to_have_accessible_name(re.compile("0 场"))
    expect(body).to_contain_text("没有课程或考试")
    refresh = body.get_by_role("button", name=re.compile("刷新 " + day))
    at_rest(phone)
    phone.screenshot(path=tmp_path / "empty.png")
    assert not calls
    _touch_target(refresh)
    refresh.tap()
    retry = body.get_by_role("button", name=re.compile("重试 " + day))
    retry.press("Enter")
    expect(days.first).to_be_focused()
    expect(days.first).to_have_accessible_name(re.compile("1 场"))
    event = body.locator(".edu-event")
    expect(event).to_contain_text("新开课")
    expect(event).to_have_attribute("href", "#/campus/timetable?session=new-session")
    days.nth(1).tap()
    expect(event).to_contain_text("后续课程0")
    days.first.tap()
    expect(event).to_be_visible()
    at_rest(phone)
    phone.screenshot(path=tmp_path / "new.png")
    assert calls == [("GET", [day])] * 2
    reset = phone.locator(".agenda-reset")
    reset.tap()
    expect(event).to_have_count(4)
    expect(event.first).to_contain_text("新开课")
    expect(event.first).to_contain_text("09:00–09:00:30")
    assert event.first.evaluate("e => e.scrollWidth <= e.clientWidth")
    expect(event.last).to_contain_text("后续课程2")
    at_rest(phone)
    phone.screenshot(path=tmp_path / "recent.png")
    reset.tap()
    expect(event.first).to_contain_text("新开课")
    assert recent_calls == ["GET", "GET"]


def test_recent_agenda_replaces_a_cancelled_class_and_ignores_late_overview(phone, extended, tmp_path):
    from urllib.parse import parse_qs, urlsplit
    from mobile_trial import at_rest

    entries = [dict(session_date=f"2030-02-{21+i}", session_id=f"slot{i}", course_name=f"课程{i}",
                    starts_at="09:00", ends_at="10:00", room="文津楼 205", kind="CLASS") for i in range(5)]

    def snapshot(items):
        return dict(today=entries[0]["session_date"], sessions=items[:4],
                    days=[dict(session_date=item["session_date"], events=1) for item in items])

    requests, held = [], []

    def agenda(route):
        selected = parse_qs(urlsplit(route.request.url).query).get("day")
        if selected:
            assert selected == [entries[0]["session_date"]]
            route.fulfill(json=dict(snapshot(entries[1:]), sessions=[]))
            return
        requests.append(route.request.method)
        if len(requests) == 1:
            data = route.fetch().json()
            data.update(snapshot(entries))
            route.fulfill(json=data)
        elif len(requests) == 2:
            held.append(route)
        elif len(requests) == 3:
            # A stale first row contradicts the fresh daily counts.
            route.fulfill(json=dict(snapshot(entries[1:]), sessions=entries[:4]))
        else:
            route.fulfill(json=snapshot(entries[1:]))

    phone.set_viewport_size(dict(width=320, height=568))
    phone.goto(extended + "/#/login")
    phone.route("**/api/campus/overview*", agenda)
    login(phone, ("admin01", "123456"))
    days = phone.locator(".agenda-days button")
    reset = phone.locator(".agenda-reset")
    body = phone.locator(".agenda-list")
    rows = body.locator(".edu-event")
    expect(rows.first).to_contain_text("课程0")
    days.first.tap()
    expect(body).to_contain_text("没有课程或考试")
    try:
        with phone.expect_request("**/api/campus/overview*"):
            reset.tap()
        expect(body).to_contain_text("正在读取")
        days.last.tap()
        expect(days.last).to_have_attribute("aria-pressed", "true")
        assert len(held) == 1
        with phone.expect_response("**/api/campus/overview*"):
            held[0].fulfill(json=snapshot(entries))
        held.clear()
        at_rest(phone)
        expect(body).to_contain_text("02-27")
        expect(rows).to_have_count(0)
    finally:
        for route in held:
            route.abort()
    reset.tap()
    retry = body.get_by_role("button", name="重试最近四场")
    expect(retry).to_be_visible()
    expect(rows).to_have_count(0)
    retry.press("Enter")
    expect(reset).to_be_focused()
    expect(rows).to_have_count(4)
    expect(rows).to_contain_text([f"课程{i}" for i in range(1, 5)])
    expect(rows.last).to_have_attribute("href", "#/campus/timetable?session=slot4")
    assert requests == ["GET"] * 4
    phone.screenshot(path=tmp_path / "replaced.png")


def _sample_day(index, room="文津楼 205"):
    return dict(session_id=f"course-{index}", session_date=f"2030-02-{21+index}",
                course_name=f"网络原理{index}", room=room, kind="CLASS", starts_at="09:00", ends_at="10:00")


def _sample_overview(entries, today="2030-02-21"):
    return dict(today=today, sessions=entries[:4],
                days=[dict(session_date=row["session_date"], events=1) for row in entries])


def _open_agenda(phone, extended, response):
    from urllib.parse import parse_qs, urlsplit

    calls = []

    def reply(route):
        assert route.request.method == "GET"
        selected = parse_qs(urlsplit(route.request.url).query).get("day", [None])[0]
        calls.append(selected)
        data = route.fetch().json() if len(calls) == 1 else {}
        data.update(response(selected, len(calls)))
        route.fulfill(json=data)

    phone.set_viewport_size(dict(width=320, height=568))
    phone.goto(extended + "/#/login")
    phone.route("**/api/campus/overview*", reply)
    login(phone, ("admin01", "123456"))
    return calls, phone.locator(".agenda-days button"), phone.locator(".agenda-list .edu-event")


def test_recent_agenda_shows_the_actual_number_without_trapping_scroll(phone, extended, tmp_path):
    import json
    from mobile_trial import at_rest
    from phone_readability import GROW

    counts = [0, 1, 2, 4, 1]
    long_name = "网络原理与应用综合实训" * 4

    def reply(selected, n):
        assert selected is None
        rows = [_sample_day(i) for i in range(counts[n-1])]
        if n == len(counts):
            rows[0]["course_name"] = long_name
        return _sample_overview(rows)

    calls, _, rows = _open_agenda(phone, extended, reply)
    reset = phone.locator(".agenda-reset")
    refresh = phone.locator(".agenda-refresh")
    report = []
    for i, count in enumerate(counts):
        if i:
            refresh.tap()
        expect(rows).to_have_count(count)
        expect(reset).to_have_text(f"近期 {count} 场")
        expect(reset).to_have_attribute("aria-pressed", "true")
        if count == 0:
            expect(phone.locator(".agenda-list")).to_contain_text("没有课程或考试")
        if i == len(counts)-1:
            title = rows.first.locator(":scope > span").first
            expect(title).to_contain_text(long_name)
            font = "el => parseFloat(getComputedStyle(el).fontSize)"
            before = title.evaluate(font)
            phone.evaluate(GROW, 1.5)
        reset.evaluate("el => el.scrollIntoView({block:'center'})")
        at_rest(phone)
        info = phone.locator(".agenda").evaluate("""section => {
            const reset=section.querySelector('.agenda-reset'), list=section.querySelector('.agenda-list');
            const button=reset.getBoundingClientRect(), refresh=section.querySelector('.agenda-refresh').getBoundingClientRect();
            const title=section.querySelector('h2').getBoundingClientRect();
            const overlap=r=>r.left<button.right && r.right>button.left && r.bottom>button.top && r.top<button.bottom;
            return {count:list.querySelectorAll('.edu-event').length, text:reset.innerText, height:button.height,
                hit:reset.contains(document.elementFromPoint(button.x+button.width/2,button.y+button.height/2)),
                fits:section.scrollWidth <= section.clientWidth+1 && !overlap(title) && !overlap(refresh),
                overflow:list.scrollHeight-list.clientHeight};
        }""")
        if i == len(counts)-1:
            info.update(title=title.evaluate("el => el.firstChild.textContent"),
                        initialFont=before, enlargedFont=title.evaluate(font))
            assert info["title"] == long_name and before > 0
            assert info["enlargedFont"] == pytest.approx(before * 1.5, abs=.1)
        report.append(info)
        phone.screenshot(path=tmp_path / f"recent-{i}.png")
        assert info["fits"] and info["hit"] and info["height"] >= 44 and info["overflow"] <= 1, info
    assert calls == [None] * len(counts)
    (tmp_path / "counts.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")


@pytest.mark.parametrize("target", ["recent", "day"])
def test_office_refresh_failure_cannot_restore_an_old_room(phone, extended, tmp_path, target):
    failed_at = 2 if target == "recent" else 3
    day = _sample_day(0)["session_date"]

    def reply(selected, n):
        if n == failed_at:
            # A count without a row must fail validation, even when a cache exists.
            return dict(_sample_overview([_sample_day(0)]), sessions=[])
        data = _sample_overview([_sample_day(0, "新教室 502" if n > failed_at else "旧教室 101")])
        if selected and selected != day:
            data["sessions"] = []
        return data

    calls, days, rows = _open_agenda(phone, extended, reply)
    reset = phone.locator(".agenda-reset")
    if target == "day":
        days.first.tap()
    expect(rows).to_contain_text("旧教室 101")
    phone.locator(".agenda-refresh").tap()
    expect(phone.locator(".agenda-error")).to_be_visible()
    expect(rows).to_have_count(0)
    phone.screenshot(path=tmp_path / "error.png")
    if target == "day":
        days.last.tap()
        expect(phone.locator(".agenda-list")).to_contain_text("没有课程或考试")
        days.first.tap()
    else:
        reset.tap()
    expect(rows).to_have_count(1)
    phone.screenshot(path=tmp_path / "again.png")
    assert "新教室 502" in rows.inner_text(), (rows.inner_text(), calls)
    assert calls == ([None, day, day, _sample_day(6)["session_date"], day] if target == "day" else [None, None, None])
    if target == "day":
        reset.tap()
        expect(rows).to_contain_text("新教室 502")
        assert calls[-1] is None


def test_failed_overview_does_not_reuse_a_previously_empty_date(phone, extended, tmp_path):
    new = _sample_day(1, "教研楼 502")

    def reply(selected, n):
        if n == 1:
            return _sample_overview([])
        if n == 2:
            return dict(_sample_overview([new]), sessions=[])
        return _sample_overview([new] if selected else [new, _sample_day(3, "南苑 301")])

    calls, days, rows = _open_agenda(phone, extended, reply)
    expect(days.nth(1)).to_have_accessible_name(re.compile("0 场"))
    phone.get_by_role("button", name="刷新最近四场").tap()
    expect(phone.locator(".agenda-error")).to_be_visible()
    days.nth(1).tap()
    expect(phone.locator(".agenda-list")).not_to_contain_text("正在读取")
    phone.screenshot(path=tmp_path / "previously-empty.png")
    expect(rows).to_contain_text("教研楼 502", timeout=1800)
    expect(days.nth(1)).to_have_accessible_name(re.compile("1 场"))
    assert calls == [None, None, new["session_date"]]
    phone.locator(".agenda-reset").tap()
    expect(rows).to_have_count(2)
    expect(rows).to_contain_text(["教研楼 502", "南苑 301"])
    assert calls == [None, None, new["session_date"], None]


def test_office_recovers_invalid_initial_agenda_in_place(phone, extended, tmp_path):
    items = [_sample_day(0), _sample_day(1)]
    working = _sample_overview(items)
    replies = [dict(working, sessions=[items[0], items[0]]), dict(working, sessions=[]),
               dict(working, today="2030-02-30"), dict(working, days=None),
               dict(working, days=working["days"] * 2), dict(working, sessions=[None]), working]
    calls, days, rows = _open_agenda(phone, extended, lambda _, n: replies[n-1])
    reset = phone.locator(".agenda-reset")
    reset.scroll_into_view_if_needed()
    phone.screenshot(path=tmp_path / "first.png")
    retry = phone.get_by_role("button", name="重试最近四场")
    for _ in replies[:-1]:
        expect(retry).to_be_visible(timeout=2000)
        expect(rows).to_have_count(0)
        expect(days).to_have_count(0)
        expect(phone.locator(".office-tasks")).to_be_visible()
        _touch_target(retry)
        retry.press("Enter")
    expect(days).to_have_count(7)
    expect(rows).to_contain_text(["网络原理0", "网络原理1"])
    expect(reset).to_be_focused()
    assert calls == [None] * len(replies)
    phone.screenshot(path=tmp_path / "recovered.png")


def test_office_rolls_to_the_new_week_without_moving_the_selection(phone, extended, tmp_path):
    items = [_sample_day(0), _sample_day(1), _sample_day(2)]

    def reply(selected, n):
        if n == 1:
            return _sample_overview(items)
        if n == 2:
            return dict(_sample_overview(items[1:], "2030-02-22"), sessions=[items[1]])
        return dict(_sample_overview(items[2:], "2030-02-23"), sessions=[] if selected else items[2:])

    calls, days, rows = _open_agenda(phone, extended, reply)
    target = days.nth(1)
    target.focus()
    target.press("Enter")
    expect(days.first).to_have_accessible_name("2030-02-22，今天，1 场", timeout=2400)
    expect(days.first).to_be_focused()
    expect(days.first).to_have_attribute("aria-pressed", "true")
    expect(days.last).to_have_accessible_name(re.compile("2030-02-28"))
    expect(phone.locator(".edu-hero")).to_contain_text("2月22日")
    expect(rows).to_contain_text("网络原理1")
    phone.screenshot(path=tmp_path / "same-date.png")
    phone.get_by_role("button", name="刷新 2030-02-22 的日程").press("Enter")
    expect(phone.locator(".agenda-reset")).to_be_focused()
    expect(rows).to_contain_text("网络原理2")
    expect(days.first).to_have_accessible_name("2030-02-23，今天，1 场")
    expect(days.last).to_have_accessible_name(re.compile("2030-03-01"))
    assert calls == [None, "2030-02-22", "2030-02-22", None]
    phone.screenshot(path=tmp_path / "next-month.png")


def test_office_refreshes_other_rooms_even_when_counts_match(phone, extended, tmp_path):
    def reply(selected, n):
        today, other = _sample_day(0), _sample_day(1, "新教学楼 801" if n >= 4 else "原教室")
        data = _sample_overview([today, other])
        if selected:
            data["sessions"] = [item for item in data["sessions"] if item["session_date"] == selected]
        return data

    calls, days, rows = _open_agenda(phone, extended, reply)
    days.nth(1).tap()
    expect(rows).to_contain_text("原教室")
    days.first.tap()
    expect(rows).to_have_count(1)
    expect(rows).to_contain_text("网络原理0")
    phone.get_by_role("button", name="刷新 2030-02-21 的日程").tap()
    expect(rows).to_contain_text("网络原理0")
    days.nth(1).tap()
    expect(rows).to_contain_text("新教学楼 801", timeout=2200)
    phone.locator(".agenda-reset").tap()
    expect(rows.last).to_contain_text("新教学楼 801")
    refresh = phone.get_by_role("button", name="刷新最近四场")
    _touch_target(refresh)
    refresh.press("Enter")
    expect(rows.last).to_contain_text("新教学楼 801")
    assert calls == [None, "2030-02-22", "2030-02-21", "2030-02-21", "2030-02-22", None, None]
    phone.screenshot(path=tmp_path / "new-room.png")


def test_growth_link_and_summary_clear_the_rail(phone, extended, tmp_path):
    import json
    from mobile_trial import at_rest

    phone.set_viewport_size(dict(width=390, height=844))
    phone.goto(extended + "/#/login")
    login(phone, STUDENT)
    phone.goto(extended + "/#/student/grades")
    expect(phone.locator(".student-courses tbody tr:visible")).to_have_count(4)
    at_rest(phone)
    sizes = phone.locator(".growth-entry").evaluate("""el=>{
        const r=el.getBoundingClientRect();
        const rail=document.querySelector(".rail").getBoundingClientRect().top;
        return {rail, bottom:r.bottom, height:r.height, top:r.top,
                hit:el.contains(document.elementFromPoint(r.left+r.width/2,r.bottom-2)),
                scroll:document.querySelector(".shell .body").scrollTop};
    }""")
    (tmp_path / "bounds.json").write_text(json.dumps(sizes), encoding="utf8")
    phone.screenshot(path=tmp_path / "summary.png")
    assert sizes["scroll"] == 0 and sizes["height"] >= 44
    assert sizes["hit"] and sizes["bottom"] <= sizes["rail"], sizes
    phone.locator(".growth-entry").tap()
    expect(phone).to_have_url(re.compile("#/student/growth"))


def test_office_rejects_invalid_day_before_caching(phone, extended, tmp_path):
    from urllib.parse import parse_qs, urlsplit

    day = "2030-02-21"
    event = dict(session_id="one", session_date=day, course_name="数据结构", room="文津楼 205",
                 starts_at="09:00:00", ends_at="10:00:00", kind="CLASS")
    counts = [dict(session_date=day, events=1)]
    bad = [{"sessions": [event], "days": counts * 2},
           {"sessions": [event], "days": counts + [dict(session_date="2030-02-30", events=1)]},
           {"sessions": [dict(event, session_id="late", starts_at="11:00", ends_at="12:00"), event],
            "days": [dict(session_date=day, events=2)]},
           {}, {"sessions": {}}, {"sessions": [None]}, {"sessions": [dict(event, session_date="2030-02-22")]},
           {"sessions": [dict(event, starts_at="09:00", ends_at="09:00:00")]},
           {"sessions": [dict(event, starts_at=["09:00"])]},
           {"sessions": [dict(event, ends_at="08:00")]}, {"sessions": [event, event]},
           {"sessions": [dict(event, kind="unknown")]}, {"sessions": [], "days": [dict(session_date=day, events=1)]}]
    calls = []
    errors = []
    phone.on("pageerror", lambda error: errors.append(str(error)))
    phone.set_viewport_size(dict(width=320, height=568))
    phone.goto(extended + "/#/login")

    def agenda(route):
        selected = parse_qs(urlsplit(route.request.url).query).get("day")
        if not selected:
            data = route.fetch().json()
            data.update(today=day, days=counts, sessions=[event])
            route.fulfill(json=data)
            return
        calls.append((route.request.method, selected))
        if len(calls) <= len(bad):
            route.fulfill(json={**_sample_overview([event]), "sessions": None, **bad[len(calls)-1]})
        else:
            later = dict(event, session_id="two", starts_at="13:00", ends_at="14:00", kind="EXAM")
            route.fulfill(json=dict(today=day, sessions=[event, later], days=[dict(session_date=day, events=2)]))

    phone.route("**/api/campus/overview*", agenda)
    login(phone, ("admin01", "123456"))
    days = phone.locator(".agenda-days button")
    days.first.tap()
    body = phone.locator(".agenda-list")
    retry = body.get_by_role("button", name=re.compile(day))
    for i in range(len(bad)):
        expect(retry).to_be_visible(timeout=2200)
        expect(body.locator(".edu-event")).to_have_count(0)
        expect(days.first).to_have_attribute("aria-pressed", "true")
        if not i:
            phone.screenshot(path=tmp_path / "bad-day.png")
        retry.press("Enter")
    expect(body).to_contain_text("数据结构")
    expect(days.first).to_be_focused()
    days.nth(1).tap()
    days.first.tap()
    expect(body.locator(".edu-event")).to_have_count(2)
    expect(days.first).to_have_accessible_name(re.compile("2 场"))
    expect(body.locator(".edu-event").last).to_have_attribute("href", "#/campus/exams?session=two")
    assert not errors
    assert calls == [("GET", [day])] * (len(bad)+1)
    phone.screenshot(path=tmp_path / "valid-day.png")


def test_office_retries_the_selected_day_without_losing_a_later_choice(phone, extended, tmp_path):
    from urllib.parse import parse_qs, urlsplit
    from mobile_trial import at_rest

    dates = ["2030-02-21", "2030-02-22"]
    calls, held = [], []
    phone.set_viewport_size(dict(width=320, height=568))
    phone.goto(extended + "/#/login")

    def agenda(route):
        request = route.request
        assert request.method == "GET"
        selected = parse_qs(urlsplit(request.url).query).get("day", [None])[0]
        if not selected:
            response = route.fetch()
            data = response.json()
            data.update(_sample_overview([_sample_day(0), _sample_day(1)]))
            route.fulfill(response=response, json=data)
            return
        calls.append(selected)
        assert selected in dates
        n = calls.count(selected)
        if n == 1:
            route.fulfill(status=503, json={"message": "读取日程暂时中断"})
        elif selected == dates[1]:
            held.append(route)
        else:
            event = dict(session_id="office-test", session_date=selected, course_name="数据结构",
                         starts_at="09:00", ends_at="10:00", room="文津楼 205" if n == 2 else "南苑 301", kind="CLASS")
            route.fulfill(json=dict(_sample_overview([event, _sample_day(1)]), sessions=[event]))

    phone.route("**/api/campus/overview*", agenda)
    login(phone, ("admin01", "123456"))
    days = phone.locator(".agenda-days button")
    expect(days).to_have_count(7)
    body = phone.locator(".agenda-list")
    retry = body.get_by_role("button", name=re.compile("重试"))
    days.first.tap()
    expect(body).to_contain_text("暂时中断")
    at_rest(phone)
    phone.screenshot(path=tmp_path / "day-error.png")
    expect(retry).to_have_count(1, timeout=1800)
    assert retry.evaluate("""el => {
        const box=el.getBoundingClientRect();
        return box.height>=44 && box.bottom<=document.querySelector('.rail').getBoundingClientRect().top
            && el.contains(document.elementFromPoint(box.x+box.width/2,box.y+box.height/2));
    }""")
    retry.press("Enter")
    expect(body).to_contain_text("文津楼 205")
    expect(body).to_contain_text("数据结构")
    expect(days.first).to_be_focused()
    expect(days.first).to_have_attribute("aria-pressed", "true")
    assert calls == [dates[0], dates[0]]
    phone.screenshot(path=tmp_path / "day-recovered.png")
    days.nth(1).tap()
    expect(retry).to_be_visible()
    try:
        with phone.expect_request(lambda r: f"day={dates[1]}" in r.url):
            retry.tap()
        expect(body).to_contain_text("正在读取")
        expect(retry).to_have_count(0)
        days.first.tap()
        expect(body).to_contain_text("数据结构")
        expect(body).to_contain_text("南苑 301")
        assert len(held) == 1
        with phone.expect_response(lambda r: f"day={dates[1]}" in r.url):
            held[0].fulfill(status=503, json={"message": "过期的失败"})
        held.clear()
        at_rest(phone)
        expect(days.first).to_have_attribute("aria-pressed", "true")
        expect(body).to_contain_text("数据结构")
        expect(body).to_contain_text("南苑 301")
        expect(retry).to_have_count(0)
        assert calls == [dates[0], dates[0], dates[1], dates[1], dates[0]]
        phone.screenshot(path=tmp_path / "after-late-response.png")
    finally:
        for route in held:
            route.abort()


def test_comparison_default_follows_width_until_the_student_chooses(phone, extended, tmp_path):
    import json
    from mobile_trial import at_rest

    phone.set_viewport_size(dict(width=1366, height=850))
    phone.goto(extended + "/#/login")
    login(phone, STUDENT)
    phone.goto(extended + "/#/student/grades")
    chart = phone.locator(".course-compare")
    heading = chart.locator("summary")
    expect(heading).to_be_visible()
    reads = []
    phone.on("request", lambda r: reads.append(r.method) if "/api/student/courses" in r.url else None)
    samples = []
    for width, height in [(1366, 850), (390, 844), (320, 568), (1079, 850), (1080, 850), (390, 844)]:
        phone.set_viewport_size(dict(width=width, height=height))
        at_rest(phone)
        samples.append(dict(width=width, expanded=chart.evaluate("el=>el.open")))
        if width == 390:
            phone.screenshot(path=tmp_path / "narrow.png")
    (tmp_path / "widths.json").write_text(json.dumps(samples, indent=2), encoding="utf8")
    assert all(row["expanded"] == (row["width"] >= 1080) for row in samples)
    phone.set_viewport_size(dict(width=1080, height=850))
    link = chart.locator(".score-strips a").last
    link.focus()
    phone.set_viewport_size(dict(width=390, height=844))
    at_rest(phone)
    expect(link).to_be_focused()
    expect(link).to_be_visible()
    phone.keyboard.press("Tab")
    expect(phone.locator(".growth-entry")).to_be_focused()
    expect(chart.locator(".score-strips")).to_be_hidden()
    _touch_target(phone.locator(".growth-entry"))
    heading.press("Enter")
    expect(chart.locator(".score-strips")).to_be_visible()
    phone.set_viewport_size(dict(width=1366, height=850))
    expect(heading).to_be_focused()
    heading.press("Space")
    for width in (390, 1366):
        phone.set_viewport_size(dict(width=width, height=844))
        at_rest(phone)
        expect(chart.locator(".score-strips")).to_be_hidden()
    phone.locator('[data-result-filter="FAILED"]').click()
    expect(phone.locator(".student-courses tbody tr:visible")).to_have_count(2)
    expect(chart.locator(".score-strips")).to_be_hidden()
    assert not reads


def test_comparison_shows_the_right_course_and_score_on_small_screens(phone, extended, tmp_path):
    import json
    from mobile_trial import at_rest
    from phone_readability import GROW

    phone.set_viewport_size(dict(width=320, height=568))
    phone.goto(extended + "/#/login")
    def same_title(route):
        response = route.fetch()
        data = response.json()
        for course in data["items"]:
            if course["publishStatus"] == "PUBLISHED":
                course.update(name="数据库应用与跨学期实训", termTitle="秋季学期")
        route.fulfill(response=response, json=data)

    phone.route("**/api/student/courses*", same_title)
    login(phone, STUDENT)
    phone.goto(extended + "/#/student/grades")
    expect(phone.locator(".student-courses tbody tr").filter(has_text="数据库应用与跨学期实训")).to_have_count(2)
    chart = phone.locator(".course-compare")
    heading = chart.locator("summary")
    heading.press("Enter")
    rows = chart.locator(".score-strips a")
    expect(rows).to_have_count(2)
    at_rest(phone)
    evidence = rows.evaluate_all("""links => links.map(el => {
        const r=el.getBoundingClientRect();
        return {text:el.innerText, name:el.getAttribute('aria-label'), href:el.hash, height:r.height,
                hit:el.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2)),
                rail:document.querySelector('.rail').getBoundingClientRect().top, bottom:r.bottom};
    })""")
    (tmp_path / "same-title.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf8")
    phone.screenshot(path=tmp_path / "compare.png")
    for row, code, score in zip(evidence, ["DB-201", "PY-301"], ["42.0", "0.0"], strict=True):
        assert all(value in row["text"] and value in row["name"] for value in (code, score, "秋季学期"))
        assert row["height"] >= 44 and row["hit"] and row["bottom"] <= row["rail"] + 1, row
    for link, course, value in [(rows.first, "crs_03", "42.0"), (rows.last, "crs_05", "0.0")]:
        _touch_target(link)
        expect(link).to_have_attribute("href", "#/student/courses/" + course)
        link.tap()
        expect(phone).to_have_url(extended + "/#/student/courses/" + course)
        expect(phone.locator("#detail-score")).to_have_text(value)
        phone.screenshot(path=tmp_path / f"{course}.png")
        phone.go_back()
        expect(link).to_be_focused()
        at_rest(phone)
    at_rest(phone)
    _touch_target(rows.last)
    phone.screenshot(path=tmp_path / "return.png")
    phone.evaluate(GROW, 1.5)
    for width, height in [(320, 568), (568, 320), (390, 844)]:
        phone.set_viewport_size(dict(width=width, height=height))
        at_rest(phone)
        expect(rows.last).to_be_focused()
        assert rows.evaluate_all("""links => links.every(link =>
            [link, ...link.querySelectorAll('span,strong,small')].every(node =>
                node.scrollWidth <= node.clientWidth + 1))""")
        assert phone.evaluate("document.documentElement.scrollWidth <= innerWidth")
    phone.screenshot(path=tmp_path / "large.png")


def test_mobile_grade_ledger_shows_the_current_scope(phone, extended, tmp_path):
    from mobile_trial import at_rest
    from phone_readability import GROW

    phone.set_viewport_size(dict(width=390, height=844))
    phone.goto(extended + "/#/login")
    login(phone, STUDENT)
    phone.goto(extended + "/#/student/grades")
    rows = phone.locator(".student-courses tbody tr:visible")
    expect(rows).to_have_count(4)
    current = phone.locator("#result-mean")
    overall = phone.locator(".study-summary .metric dd").last
    search = phone.locator("#student-course-search")
    requests = []
    phone.on("request", lambda r: requests.append(r.method) if "/api/student/courses" in r.url else None)
    at_rest(phone)
    phone.screenshot(path=tmp_path / "all.png")
    expect(current).to_be_hidden()
    expect(overall).to_have_text("21.0")
    search.fill("PY-301")
    expect(rows).to_have_count(1)
    at_rest(phone)
    phone.screenshot(path=tmp_path / "one.png")
    expect(current).to_contain_text("筛选均分 0.0", timeout=1800)
    expect(current).to_contain_text("1 门计入")
    expect(overall).to_have_text("21.0")
    search.fill("DB-201")
    expect(current).to_contain_text("筛选均分 42.0")
    search.fill("WEB-101")
    expect(current).to_have_text("当前结果暂无已公布的分数")
    search.fill("NOT-FOUND-XYZ")
    expect(current).to_be_hidden()
    search.fill("")
    expect(current).to_be_hidden()
    phone.set_viewport_size(dict(width=320, height=568))
    failed = phone.locator('[data-result-filter="FAILED"]')
    failed.tap()
    expect(current).to_contain_text("筛选均分 21.0")
    expect(current).to_contain_text("2 门计入")
    expect(failed).to_be_focused()
    expect(rows).to_have_count(2)
    at_rest(phone)
    phone.screenshot(path=tmp_path / "two.png")
    phone.evaluate(GROW, 1.5)
    at_rest(phone)
    assert current.evaluate("""el => el.scrollWidth <= el.clientWidth + 1 &&
        document.documentElement.scrollWidth <= innerWidth+1""")
    phone.locator('.metric-link[href="#/student/grades"]').tap()
    expect(current).to_be_hidden()
    expect(rows).to_have_count(4)
    expect(overall).to_have_text("21.0")
    assert not requests


def test_agenda_shows_the_chosen_result_above_the_rail(phone, extended, tmp_path):
    from mobile_trial import at_rest

    phone.goto(extended + "/#/login")
    login(phone, ("admin01", "123456"))
    days = phone.locator(".agenda-days button")
    result = phone.locator(".agenda-list > :is(p, a)").first
    reset = phone.locator(".agenda-reset")
    expect(days).to_have_count(7)
    problems = []

    def inspect(target, name):
        rect = target.evaluate("""el=>{
            const rect=el.getBoundingClientRect();
            const top=document.querySelector('.scholar-head').getBoundingClientRect().bottom;
            const bottom=document.querySelector('.rail').getBoundingClientRect().top;
            return [rect.top,rect.bottom,top,bottom];
        }""")
        y, end, top, bottom = rect
        if y < top - 1 or end > bottom + 1:
            problems.append((width, name, rect))

    for width, height in [(390, 844), (320, 568), (568, 320)]:
        phone.set_viewport_size(dict(width=width, height=height))
        phone.evaluate("document.querySelector('.shell .body').scrollTop=0")
        at_rest(phone)
        phone.screenshot(path=tmp_path / f"office-{width}.png")
        if width == 390:
            inspect(result, "initial event")
        if width == 320:
            inspect(phone.locator(".office-tasks a:visible").last, "last task")
        days.first.tap()
        expect(days.first).to_have_attribute("aria-pressed", "true")
        expect(result).to_be_visible()
        at_rest(phone)
        inspect(days.first, "chosen day")
        inspect(result, "after tap")
        phone.screenshot(path=tmp_path / f"today-{width}.png")
        days.first.press("End")
        expect(days.last).to_be_focused()
        expect(days.last).to_have_attribute("aria-pressed", "true")
        expect(result).to_be_visible()
        at_rest(phone)
        inspect(days.last, "last day")
        inspect(result, "last result")
        reset.tap()
        expect(reset).to_have_attribute("aria-pressed", "true")
        expect(result).to_be_visible()
        at_rest(phone)
        inspect(result, "after reset")
    assert not problems, problems


def test_grade_filters_and_course_details_expose_their_actions(phone, extended, tmp_path):
    from mobile_trial import at_rest

    phone.set_viewport_size(dict(width=320, height=568))
    phone.goto(extended + "/#/login")
    login(phone, STUDENT)
    phone.goto(extended + "/#/student/grades")
    rows = phone.locator(".student-courses tbody tr:visible")
    expect(rows).to_have_count(4)
    row = rows.filter(has_text="PY-301")
    course_link = row.locator("a.row-link")
    failed = phone.locator('[data-result-filter="FAILED"]')
    reads = []
    phone.on("request", lambda r: reads.append(r.url) if "/api/student/courses" in r.url else None)
    for width, height in [(320, 568), (390, 844)]:
        phone.set_viewport_size(dict(width=width, height=height))
        at_rest(phone)
        _touch_target(failed)
        phone.screenshot(path=tmp_path / f"grades-{width}.png")
    failed.press("Enter")
    expect(failed).to_be_focused()
    expect(failed).to_have_attribute("aria-pressed", "true")
    expect(rows).to_have_count(2)
    search = phone.locator("#student-course-search")
    search.fill("PY-301")
    search.press("Enter")
    expect(rows).to_have_count(1)
    expect(row.locator(".result-number")).to_have_text("0.0")
    at_rest(phone)
    phone.screenshot(path=tmp_path / "selected.png")
    assert not reads
    bounds = row.locator(".chip").bounding_box()
    phone.touchscreen.tap(bounds["x"]+bounds["width"]/2, bounds["y"]+bounds["height"]/2)
    expect(phone.locator("#detail-score")).to_have_text("0.0", timeout=2500)
    phone.locator("#student-course-detail .back-link").tap()
    expect(course_link).to_be_focused()
    expect(search).to_have_value("PY-301")
    expect(failed).to_have_attribute("aria-pressed", "true")
    expect(rows).to_have_count(1)
    phone.screenshot(path=tmp_path / "back.png")
