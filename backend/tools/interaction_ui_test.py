"""Interaction and transport resilience checks against an isolated test JVM."""
import re
from uuid import uuid4

import pytest
from playwright.sync_api import expect
from e2e_test import BASE, STUDENT, TEACHER, browser as browser, hold_request as _hold_request, login, page as page, route_steps


def _login_for_network_probe(page):
    """Finish both dashboard reads before replacing fetch or taking the page offline."""
    login(page, TEACHER)
    expect(page.locator("#board-updated")).not_to_be_empty()
    expect(page.locator(".request-progress[hidden]")).to_have_count(1)


def test_read_timeout_is_bounded_and_actionable(page):
    _login_for_network_probe(page)
    result = page.evaluate("""async () => {
      const original = window.fetch;
      window.fetch = (_, options) => new Promise((resolve, reject) => {
        options.signal.addEventListener('abort', () => reject(new DOMException('aborted', 'AbortError')));
      });
      try {
        return await Promise.race([
          Enterprise.request(Enterprise.scope(), 'GET', '/api/probe', undefined, false, 35)
            .catch(e => ({error:e.error, message:e.message})),
          new Promise(resolve => setTimeout(() => resolve({error:'UNBOUNDED'}), 350))
        ]);
      } finally { window.fetch = original; }
    }""")
    assert result["error"] == "REQUEST_TIMEOUT"
    assert "超时" in result["message"]


def test_write_timeout_warns_about_unknown_result_without_retry(page):
    _login_for_network_probe(page)
    result = page.evaluate("""async () => {
      const original = window.fetch; let attempts = 0;
      window.fetch = (_, options) => { attempts++; return new Promise((resolve, reject) => {
        options.signal.addEventListener('abort', () => reject(new DOMException('aborted', 'AbortError')));
      }); };
      try {
        const error = await Promise.race([
          Enterprise.request(Enterprise.scope(), 'POST', '/api/probe', {}, false, 35)
            .catch(e => ({code:e.error, uncertain:e.body?.uncertain, message:e.message})),
          new Promise(resolve => setTimeout(() => resolve({code:'UNBOUNDED'}), 350))
        ]);
        return {...error, attempts};
      } finally { window.fetch = original; }
    }""")
    assert result["code"] == "REQUEST_TIMEOUT"
    assert result["uncertain"] is True
    assert "核对" in result["message"]
    assert result["attempts"] == 1


def test_offline_request_is_actionable_and_session_survives(page):
    _login_for_network_probe(page)
    token = page.evaluate("Store.token")
    page.context.set_offline(True)
    result = page.evaluate("""() => Enterprise.request(Enterprise.scope(), 'GET', '/api/classes')
      .catch(e => ({error:e.error, message:e.message}))""")
    assert result["error"] == "NETWORK_ERROR"
    assert "网络" in result["message"]
    assert page.evaluate("Store.token") == token
    page.context.set_offline(False)


def test_command_palette_keyboard_and_restore_focus(page):
    login(page, TEACHER)
    trigger = page.get_by_role("button", name="快捷跳转")
    trigger.click()
    dialog = page.get_by_role("dialog", name="快捷跳转")
    expect(dialog.locator("input")).to_be_focused()
    dialog.locator("input").fill("教学历史")
    dialog.locator("input").press("Enter")
    expect(page).to_have_url(BASE + "/#/teacher/audit")
    page.keyboard.press("Control+k")
    expect(page.get_by_role("dialog", name="快捷跳转")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.get_by_role("dialog", name="快捷跳转")).to_have_count(0)


def test_keyboard_jump_between_hash_update_and_mount(page):
    login(page, TEACHER)
    page.evaluate("""() => {
        location.hash = '#/teacher/audit';
        window.dispatchEvent(new KeyboardEvent('keydown', {key:'k', ctrlKey:true, cancelable:true}));
    }""")
    expect(page.locator('#audit-results')).to_have_count(1)
    dialog = page.get_by_role("dialog", name="快捷跳转")
    expect(dialog.locator("input")).to_be_focused()
    page.keyboard.press('Escape')
    expect(dialog).to_have_count(0)
    trigger = page.get_by_role("button", name="快捷跳转")
    trigger.focus()
    page.keyboard.press('Control+k')
    expect(dialog).to_be_visible()
    page.keyboard.press('Escape')
    expect(trigger).to_be_focused()


def test_student_palette_excludes_teacher_routes(page):
    login(page, STUDENT)
    page.get_by_role("button", name="快捷跳转").click()
    dialog = page.get_by_role("dialog", name="快捷跳转")
    expect(dialog).not_to_contain_text("班级目录")
    expect(dialog).not_to_contain_text("教学历史")
    expect(dialog).to_contain_text("成绩单")


@pytest.mark.parametrize("platform, shortcut, key", [
    ("Win32", "Ctrl+K", "Control+k"), ("MacIntel", "⌘K", "Meta+k"),
])
def test_service_search_platform_hint_and_layout(page, platform, shortcut, key):
    page.add_init_script("Object.defineProperty(navigator, 'platform', {value:'" + platform + "'})")
    login(page, STUDENT)
    page.goto(BASE + "/#/campus/home")
    button = page.locator(".svc-search")
    expect(button.locator("kbd")).to_have_text(shortcut)
    expect(page.locator(".quick-jump")).to_have_attribute("title", f"快捷跳转（{shortcut}）")
    page.keyboard.press(key)
    expect(page.locator("#command-query")).to_be_focused()
    page.keyboard.press("Escape")
    for width in (1280, 375, 320, 390, 700, 701, 790, 791):
        page.set_viewport_size({"width": width, "height": 812})
        expect(button).to_be_visible()
        if width <= 700:
            expect(button.locator("kbd")).to_be_hidden()
            assert button.bounding_box()["height"] >= 44
        else:
            expect(button.locator("kbd")).to_be_visible()
        assert button.evaluate("""button => {
          const box = button.getBoundingClientRect();
          const art = button.parentElement.querySelector('.river-art').getBoundingClientRect();
          const center = document.elementFromPoint(box.x + box.width/2, box.y + box.height/2);
          return art.width > 0 && art.height > 0 && box.right <= art.left && art.right <= innerWidth
              && box.left >= 0 && button.contains(center);
        }""")
        button.click()
        expect(page.locator("#command-query")).to_be_focused()
        page.keyboard.press("Escape")


@pytest.mark.parametrize("account, commands", [
    (STUDENT, [("个人成绩单", "student/report"), ("学期成长档案", "student/growth")]),
    (("admin01", "123456"), [("排课中心", "campus/timetable"), ("成绩审批", "campus/reviews")]),
])
def test_command_palette_uses_full_navigation_names(page, account, commands):
    login(page, account)
    # Reopening in the same task must not leave duplicate IDs until the native close event.
    assert page.evaluate("""() => {
      const key = () => document.dispatchEvent(new KeyboardEvent('keydown', {key:'k', ctrlKey:true, bubbles:true}));
      key();
      document.querySelector('#command-cancel').click();
      key();
      const count = document.querySelectorAll('#command-query').length;
      document.querySelector('dialog[open] #command-cancel').click();
      return count;
    }""") == 1
    for name, path in commands:
        page.keyboard.press("Control+k")
        query = page.locator("#command-query")
        query.fill(name)
        expect(page.locator(".command-option strong").first).to_have_text(name)
        query.press("Enter")
        expect(page).to_have_url(BASE + "/#/" + path)
        expect(page.locator(".shell")).to_have_attribute("data-route", "#/" + path)


def test_empty_catalog_hides_read_command_until_filters_are_cleared(page):
    login(page, STUDENT)
    page.goto(BASE + "/#/student/courses")
    # Both screens use this input ID. The URL can change before the grades DOM is replaced.
    search = page.locator('[data-page="student-courses"] #student-course-search')
    missing = "不可能命中的课程" + uuid4().hex
    search.fill(missing)
    expect(search).to_have_value(missing)
    expect(page.locator("#student-search-empty")).to_be_visible()
    expect(page.locator("#open-volume")).to_be_disabled()
    page.keyboard.press("Control+k")
    query = page.locator("#command-query")
    query.fill("翻阅成绩")
    expect(page.locator(".command-empty")).to_be_visible()
    query.press("Enter")
    expect(query).to_be_focused()
    page.keyboard.press("Escape")
    page.click("#student-clear-search")
    expect(page.locator("#open-volume")).to_be_enabled()
    page.keyboard.press("Control+k")
    query.fill("翻阅成绩")
    query.press("Enter")
    expect(page.locator(".book-reader")).to_be_visible()


def test_palette_tracks_current_dashboard_and_grade_actions(page):
    page.route("**/api/teacher/gradebook", lambda route: route.fulfill(json={"groups": [{
        "courseId": "crs_01", "groupId": "grp_01a", "courseName": "录分课程", "className": "测试班",
        "members": 1, "recorded": 1, "status": "DRAFT"
    }]}))
    login(page, TEACHER)
    expect(page.locator("#resume-sheet")).to_have_text("去确认")
    page.keyboard.press("Control+k")
    query = page.locator("#command-query")
    query.fill("去确认")
    expect(page.locator(".command-option strong")).to_have_text("去确认")
    query.press("Enter")
    expect(page).to_have_url(BASE + "/#/teacher/courses/crs_01?group=grp_01a")
    page.goto(BASE + "/#/teacher/courses/crs_01?group=grp_01b")
    expect(page.locator("#next-unfilled")).to_be_enabled()
    page.keyboard.press("Control+k")
    query.fill("定位漏分")
    expect(page.locator(".command-option strong")).to_have_text("定位漏分")
    query.press("Enter")
    expect(page.locator(".score-input:focus")).to_have_value("")


@pytest.mark.parametrize("late_courses", [False, True])
def test_palette_does_not_follow_another_class_after_board_refresh(page, late_courses):
    first = {"courseId": "crs_01", "groupId": "grp_01a", "courseName": "录分课程",
             "className": "甲班", "members": 2, "recorded": 2, "status": "DRAFT"}
    path = "**/api/teacher/gradebook"
    initial = route_steps(page, path)
    initial.append(lambda route: route.fulfill(json={"groups": [first]}))
    login(page, TEACHER)
    expect(page.locator("#resume-sheet")).to_have_text("去确认")
    assert not initial
    held = _hold_request(page, page.locator("#board-refresh").click, path)
    if late_courses:
        courses = _hold_request(page, lambda: page.keyboard.press("Control+k"))
    else:
        page.keyboard.press("Control+k")
        expect(page.locator("#command-load")).to_contain_text("页面与课程")
    query = page.locator("#command-query")
    query.fill("去确认")
    expect(page.locator(".command-option strong")).to_have_text("去确认")
    replacement = {**first, "groupId": "grp_01b", "className": "乙班", "recorded": 2 if late_courses else 1}
    held.fulfill(json={"groups": [replacement]})
    expect(page.locator("#resume-sheet")).to_have_attribute("href", re.compile("grp_01b"))
    expect(page.locator("#resume-sheet")).to_have_text("去确认" if late_courses else "继续录分")
    if late_courses:
        courses.continue_()
        expect(page.locator("#command-load")).to_contain_text("页面与课程")
    query.press("Enter")
    expect(page.locator("#command-load")).to_contain_text("请重新选择")
    expect(query).to_be_focused()
    expect(page.locator(".command-option")).to_have_count(1 if late_courses else 0)


def test_directory_search_response_keeps_new_student_dialog_and_focus(page):
    login(page, TEACHER)
    page.goto(BASE + "/#/teacher/classes")
    search = page.locator("#stu-search")
    expect(search).to_be_visible()
    page.locator("#main-content").focus()
    page.keyboard.press("/")
    expect(search).to_be_focused()

    def finish_composition():
        search.evaluate("""input => {
          input.value = '2026010101';
          input.dispatchEvent(new InputEvent('input', {isComposing:true, bubbles:true}));
          input.dispatchEvent(new CompositionEvent('compositionend', {bubbles:true}));
        }""")

    pending = _hold_request(page, finish_composition, "**/students?q=2026010101&*")
    page.click("#add-student")
    page.fill("#stu-sno", "9000001")
    page.fill("#stu-name", "尚未提交")
    pending.fallback()
    expect(page.locator(".directory-table tbody tr")).to_have_count(1)
    expect(page.locator("#stu-name")).to_be_focused()
    expect(page.locator("#stu-name")).to_have_value("尚未提交")
    expect(page.locator("#stu-sno")).to_have_value("9000001")
    page.keyboard.press("Escape")
    expect(search).to_have_value("2026010101")
    page.keyboard.press("Control+k")
    page.fill("#command-query", "搜索当前列表")
    page.keyboard.press("Enter")
    expect(search).to_be_focused()


def test_preview_after_student_edit_cannot_restore_stale_data(page):
    login(page, TEACHER)
    page.goto(BASE + "/#/teacher/classes")
    page.click("#add-student")
    page.fill("#stu-sno", "9000001")
    page.fill("#stu-name", "预览测试")
    preview = _hold_request(page, page.locator("#stu-preview").click, "**/api/student-accounts")
    page.fill("#stu-sno", "9000002")
    preview.fulfill(json={"preview": {"loginName": "old-login"}})
    expect(page.locator(".request-progress")).to_be_hidden()
    expect(page.locator("#stu-result")).to_be_empty()
    expect(page.locator("#stu-preview")).to_be_enabled()
    page.click("#stu-preview")
    expect(page.locator("#stu-result")).to_contain_text("s9000002")
    page.fill("#stu-name", "已修改")
    expect(page.locator("#stu-result")).to_be_empty()


def test_motion_preference_and_small_viewport(page):
    page.emulate_media(reduced_motion="reduce")
    page.set_viewport_size({"width":320,"height":780})
    login(page, TEACHER)
    page.get_by_role("button", name="快捷跳转").click()
    expect(page.get_by_role("dialog", name="快捷跳转")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert page.locator(".command-panel").evaluate("el => getComputedStyle(el).animationName") == "none"


@pytest.mark.parametrize("account", [TEACHER, STUDENT])
def test_navigation_tracks_pointer_without_moving_link_targets(page, account):
    page.emulate_media(reduced_motion="no-preference")
    login(page, account)
    links = page.locator(".scholar-head .rail > :is(button,a)")
    second = links.nth(1)
    expect(second).to_be_visible()
    bounds = second.bounding_box()
    selected = page.locator(".rail [aria-current=page]").inner_text()
    second.hover()
    page.wait_for_function("""() => {
        const link = document.querySelector('.rail > :nth-child(2)');
        const label = link.querySelector('span');
        const rail = link.closest('.rail');
        const marker = getComputedStyle(rail,'::before');
        const x = rail.getBoundingClientRect().left + new DOMMatrix(marker.transform).m41;
        return rail.dataset.tracking === 'hover' && new DOMMatrix(getComputedStyle(label).transform).a > 1.06
            && Math.abs(x - link.getBoundingClientRect().left) < 1;
    }""")
    assert second.bounding_box() == bounds
    expect(page.locator(".rail [aria-current=page]")).to_have_text(selected, use_inner_text=True)
    # Sample the glide itself. Checking only the final position misses overshoot.
    page.locator(".rail").evaluate("""rail => {
        window.markerOverflow = new Promise(resolve => rail.addEventListener('pointerleave', () => {
            const start = performance.now();
            let excess = 0;
            function sample() {
                const marker = getComputedStyle(rail, '::before');
                const left = new DOMMatrix(marker.transform).m41;
                const right = left + parseFloat(marker.width);
                excess = Math.max(excess, -left, right - rail.getBoundingClientRect().width);
                if (performance.now() - start < 320) requestAnimationFrame(sample);
                else resolve(excess);
            }
            requestAnimationFrame(sample);
        }, {once:true}));
    }""")
    page.mouse.move(1, 1)
    expect(page.locator(".rail")).to_have_attribute("data-tracking", "rest")
    assert page.evaluate("window.markerOverflow") < 1
    page.keyboard.press("Tab")
    second.focus()
    expect(page.locator(".rail")).to_have_attribute("data-tracking", "focus")
    page.emulate_media(reduced_motion="reduce")
    expect(page.locator(".rail[data-tracking]")).to_have_count(0)
    expect(second.locator("span")).to_have_css("transform", "none")
    second.press("Enter")
    expect(second).to_have_attribute("aria-current", "page")
    expect(page.locator(".rail[data-tracking]")).to_have_count(0)


def test_page_entrance_continues_from_loading_to_real_content(page):
    page.emulate_media(reduced_motion="no-preference")
    login(page, TEACHER)
    expect(page.locator("#resume-sheet")).to_be_visible()
    page.evaluate("""() => {
        const animate = Element.prototype.animate;
        window.entries = [];
        Element.prototype.animate = function(frames, options) {
            const a = animate.call(this, frames, options);
            if (options?.id === 'folio-enter') {
                a.pause();
                a.currentTime = 130;
                entries.push(a);
            }
            return a;
        };
    }""")
    nav = page.locator('.rail [data-nav="#/teacher/courses"]')
    main = page.locator("#main-content")
    held = _hold_request(page, nav.click)
    page.wait_for_function("entries.length === 1")
    assert main.evaluate("el => entries[0].effect.target === el")
    assert page.locator(".scholar-head").evaluate("el => getComputedStyle(el).opacity") == "1"
    assert 0 < float(main.evaluate("el => getComputedStyle(el).opacity")) < 1
    held.fulfill(response=held.fetch())
    expect(page.locator(".course-card").first).to_be_visible()
    assert main.evaluate("el => entries.length === 1 && entries[0].effect.target === el")
    page.keyboard.press("Escape")
    expect(main).to_have_css("opacity", "1")
    expect(main).to_have_css("translate", "none")
    expect(page.locator("html.leaving-page")).to_have_count(0)


def test_navigation_interrupts_loading_without_replaying_on_filters(page):
    page.emulate_media(reduced_motion="no-preference")
    login(page, TEACHER)
    expect(page.locator("#resume-sheet")).to_be_visible()
    held = _hold_request(page, page.locator('.rail [data-nav="#/teacher/courses"]').click)
    # Navigation and the live header must not wait for the outgoing snapshot.
    page.locator('.rail [data-nav="#/teacher/classes"]').click()
    expect(page.locator("#stu-search")).to_be_visible()
    held.abort()
    page.wait_for_function("""() => !document.documentElement.classList.contains('leaving-page')
        && !document.getAnimations().some(a => a.id === 'folio-enter')""")
    page.evaluate("""() => {
        const animate = Element.prototype.animate;
        window.replays = 0;
        Element.prototype.animate = function(frames, options) {
            if (options?.id === 'folio-enter') replays++;
            return animate.call(this, frames, options);
        };
    }""")
    page.goto(BASE + '/#/teacher/classes?q=test')
    page.wait_for_function("document.querySelector('.shell').dataset.route === location.hash")
    page.emulate_media(reduced_motion="reduce")
    page.locator('.rail [data-nav="#/teacher/courses"]').click()
    expect(page.locator(".course-card").first).to_be_visible()
    assert page.evaluate("replays") == 0
    expect(page.locator("html.leaving-page")).to_have_count(0)


def test_webkit_snapshot_guard_keeps_live_navigation_and_theme(page):
    # Stand in for WebKit in the Edge suite. Both paths must work without a snapshot.
    page.add_init_script("""
        const supports = CSS.supports.bind(CSS);
        CSS.supports = (...args) =>
            (args[0] === '-webkit-hyphens' && args[1] === 'none') || supports(...args);
        window.snapshots = 0;
        document.startViewTransition = () => { snapshots++; throw Error("unexpected snapshot"); };
    """)
    page.emulate_media(reduced_motion="no-preference")
    login(page, STUDENT)
    page.locator('.rail a[href="#/student/courses"]').click()
    expect(page.locator('#open-volume')).to_be_visible()
    page.locator('.shan-switch').click()
    expect(page.locator('html')).to_have_attribute('data-light', 'night')
    page.set_viewport_size({'width': 390, 'height': 844})
    page.locator('#open-volume').click()
    expect(page.locator('.book-reader[open]')).to_be_visible()
    assert page.evaluate('snapshots') == 0


def test_entrance_without_snapshots_or_worker_and_when_paused(page):
    page.add_init_script("""
        document.startViewTransition = undefined;
        window.Worker = undefined;
        const animate = Element.prototype.animate;
        window.entries = [];
        Element.prototype.animate = function(frames, options) {
            if (options?.id === 'folio-enter') entries.push(location.hash);
            return animate.call(this, frames, options);
        };
    """)
    page.emulate_media(reduced_motion="no-preference")
    login(page, STUDENT)
    page.locator('.rail a[href="#/campus/home"]').click()
    expect(page.locator('.service-index .river-boat')).to_be_visible()
    assert page.evaluate("entries.filter(h => h === '#/campus/home').length") == 1
    page.evaluate("FolioAtmosphere.setMotion('paused')")
    page.locator('.rail a[href="#/student/courses"]').click()
    expect(page.locator('.reading-desk .river-boat')).to_be_visible()
    assert not page.evaluate("entries.includes('#/student/courses')")
    expect(page.locator("#main-content")).to_have_css("opacity", "1")
    expect(page.locator("#main-content")).to_have_css("translate", "none")


def test_command_pointer_and_keyboard_share_one_highlight(page):
    login(page, TEACHER)
    page.keyboard.press("Control+k")
    query = page.locator("#command-query")
    expect(query).to_be_focused()
    expect(page.locator("#command-load")).to_contain_text("页面与课程")
    row = page.locator(".command-option").nth(2)
    row.hover()
    expect(row).to_have_attribute("aria-selected", "true")
    expect(query).to_have_attribute("aria-activedescendant", row.get_attribute("id"))
    expect(query).to_be_focused()
    query.press("ArrowUp")
    expect(page.locator(".command-option[aria-selected=true]")).to_have_count(1)
    expect(page.locator(".command-option").nth(1)).to_have_attribute("aria-selected", "true")
    query.press("Escape")
    expect(page.locator(".command-panel[open]")).to_have_count(0)


def test_offline_banner_updates_without_refresh(page):
    login(page, TEACHER)
    page.evaluate("window.dispatchEvent(new Event('offline'))")
    expect(page.locator("#connection-banner")).to_contain_text("离线")
    page.evaluate("window.dispatchEvent(new Event('online'))")
    expect(page.locator("#connection-banner")).to_be_hidden()


def test_malformed_course_link_recovers_instead_of_breaking_router(page):
    login(page, TEACHER)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(BASE + "/#/teacher/courses/%ZZ")
    expect(page).to_have_url(BASE + "/#/teacher/courses")
    expect(page.locator("#catalog-search")).to_be_visible()
    assert not errors


def _timeout_during_response_body(page):
    return page.evaluate("""async () => {
      const original = window.fetch, counts = [];
      const listener = e => counts.push(e.detail.pending);
      document.addEventListener('folio:requests', listener);
      window.fetch = (_, options) => Promise.resolve({ok:true, text:() => new Promise((resolve,reject) => {
        options.signal.addEventListener('abort', () => reject(new DOMException('aborted','AbortError')));
      })});
      try {
        const code = await Enterprise.request(Enterprise.scope(), 'GET', '/api/probe', undefined, false, 35)
          .catch(e => e.error);
        return {code, counts};
      } finally { window.fetch = original; document.removeEventListener('folio:requests', listener); }
    }""")


def test_response_body_timeout_and_progress_cleanup(page):
    _login_for_network_probe(page)
    assert _timeout_during_response_body(page) == {"code": "REQUEST_TIMEOUT", "counts": [1, 0]}
    expect(page.locator(".request-progress")).to_be_hidden()


def test_timeout_preserves_pending_dashboard_request(page):
    overview = _hold_request(page, lambda: login(page, TEACHER), "**/api/campus/overview")
    expect(page.locator("#board-updated")).not_to_be_empty()
    assert _timeout_during_response_body(page) == {"code": "REQUEST_TIMEOUT", "counts": [2, 1]}
    progress = page.locator(".request-progress")
    expect(progress).to_be_visible()
    overview.fallback()
    expect(progress).to_be_hidden()


def test_route_abort_remains_obsolete_instead_of_network_error(page):
    _login_for_network_probe(page)
    result = page.evaluate("""async () => {
      const original = window.fetch;
      window.fetch = (_, options) => new Promise((resolve,reject) => {
        options.signal.addEventListener('abort', () => reject(new DOMException('aborted','AbortError')));
      });
      try {
        const request = Enterprise.request(Enterprise.scope(), 'POST', '/api/probe', {}, false, 35)
          .catch(e => ({name:e.name, code:e.error || null}));
        Enterprise.startRoute();
        return await request;
      } finally { window.fetch = original; }
    }""")
    assert result == {"name":"AbortError", "code":None}


def test_command_palette_course_lookup_and_existing_dialog_guard(page):
    login(page, TEACHER)
    page.get_by_role("button", name="快捷跳转").click()
    palette = page.get_by_role("dialog", name="快捷跳转")
    expect(palette.locator("#command-load")).to_contain_text("页面与课程")
    query = palette.locator("input")
    query.fill("JavaWeb")
    expect(palette.locator('[role="option"]')).to_have_count(1)
    query.press("ArrowDown")
    query.press("Enter")
    expect(page).to_have_url(BASE + "/#/teacher/courses/crs_01?view=overview")
    page.goto(BASE + "/#/teacher/courses")
    page.locator("#new-course").click()
    existing = page.get_by_role("dialog")
    expect(existing).to_be_visible()
    page.keyboard.press("Control+k")
    expect(page.get_by_role("dialog")).to_have_count(1)
    expect(page.get_by_role("dialog", name="快捷跳转")).to_have_count(0)


def test_command_palette_reaches_course_beyond_first_30_matches(page):
    login(page, TEACHER)
    panel = _hold_request(page, page.get_by_role("button", name="快捷跳转").click)
    items = [{"name": f"选修专题 {i}", "code": f"TOPIC{i}", "courseId": f"topic_{i}"}
             for i in range(1, 31)]
    items.append({"name": "选修专题 31", "code": "TOPIC31", "courseId": "crs_01"})
    panel.fulfill(json={"items": items})
    query = page.locator("#command-query")
    results = page.locator("#command-results")
    query.fill("选修专题")
    expect(results.get_by_role("option")).to_have_count(30)
    page.get_by_role("button", name="下一页结果").click(timeout=2000)
    expect(query).to_be_focused()
    expect(results.get_by_role("option", selected=True)).to_contain_text("选修专题 31")
    query.press("ArrowUp")
    expect(results.get_by_role("option", selected=True)).to_contain_text("选修专题 30")
    query.press("ArrowDown")
    expect(results.get_by_role("option", selected=True)).to_contain_text("选修专题 31")
    query.fill("不匹配")
    expect(page.locator(".command-empty")).to_be_visible()
    expect(page.get_by_role("button", name="下一页结果")).to_be_hidden()
    page.get_by_role("button", name="清空搜索").click()
    expect(query).to_have_value("")
    expect(query).to_be_focused()
    query.fill("选修专题")
    query.press("ArrowUp")
    query.press("Enter")
    expect(page).to_have_url(BASE + "/#/teacher/courses/crs_01?view=overview")


def test_request_progress_does_not_claim_completion(page):
    login(page, TEACHER)
    # Hold real requests so a late dashboard response cannot reset a synthetic count.
    progress = page.locator(".request-progress")
    listing = _hold_request(page, page.locator('.rail [data-nav="#/teacher/courses"]').click)
    expect(progress).to_be_visible()
    panel = _hold_request(page, page.get_by_role("button", name="快捷跳转").click)
    listing.fallback()
    expect(page.locator("#new-course")).to_be_visible()
    expect(progress).to_be_visible()
    panel.fallback()
    expect(page.locator("#command-load")).to_contain_text("页面与课程")
    expect(progress).to_be_hidden()


def test_course_response_preserves_keyboard_selection(page):
    login(page, TEACHER)
    panel_request = _hold_request(page, page.get_by_role("button", name="快捷跳转").click)
    palette = page.get_by_role("dialog", name="快捷跳转")
    query = palette.locator("input")
    query.press("ArrowDown")
    expect(palette.locator('[aria-selected="true"]')).to_contain_text("我的课程")
    panel_request.fulfill(json={"items":[]})
    expect(palette.locator("#command-load")).to_contain_text("页面与课程")
    expect(palette.locator('[aria-selected="true"]')).to_contain_text("我的课程")
    query.press("Enter")
    expect(page).to_have_url(BASE + "/#/teacher/courses")


def test_page_completion_does_not_destroy_open_command_panel(page):
    login(page, TEACHER)
    page_request = _hold_request(
        page, page.locator('.rail [data-nav="#/teacher/courses"]').click)
    panel_request = _hold_request(page, page.get_by_role("button", name="快捷跳转").click)
    palette = page.get_by_role("dialog", name="快捷跳转")
    palette.locator("input").fill("历史")
    page_request.fulfill(json={"items":[]})
    expect(page.locator("#new-course")).to_be_visible()
    expect(palette).to_be_visible()
    expect(palette.locator("input")).to_have_value("历史")
    expect(palette.locator("input")).to_be_focused()
    expect(palette.locator("#command-load")).to_contain_text("正在读取课程")
    panel_request.fulfill(json={"items":[]})
    expect(palette.locator("#command-load")).to_contain_text("页面与课程")
    expect(palette.locator("input")).to_have_value("历史")
    expect(palette.locator("input")).to_be_focused()
    page.keyboard.press("Escape")
    expect(page.get_by_role("button", name="快捷跳转")).to_be_focused()
