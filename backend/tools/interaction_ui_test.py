"""Interaction and transport resilience checks against an isolated test JVM."""
from uuid import uuid4

from playwright.sync_api import expect
from e2e_test import BASE, STUDENT, TEACHER, browser as browser, login, page as page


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


def test_motion_preference_and_small_viewport(page):
    page.emulate_media(reduced_motion="reduce")
    page.set_viewport_size({"width":320,"height":780})
    login(page, TEACHER)
    page.get_by_role("button", name="快捷跳转").click()
    expect(page.get_by_role("dialog", name="快捷跳转")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert page.locator(".command-panel").evaluate("el => getComputedStyle(el).animationName") == "none"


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


def _hold_request(page, action, pattern="**/api/teacher/courses"):
    """Wait for this action's request and its route callback before releasing it."""
    marker = "__sms_course_held_" + uuid4().hex
    held = None

    def intercept(route):
        nonlocal held
        if held is not None:
            route.fallback()
            return
        held = route
        page.evaluate("key => { window[key] = true; }", marker)

    # Keep interception active while multiple page/panel requests are held.
    page.route(pattern, intercept)
    try:
        with page.expect_request(pattern) as requested:
            action()
        # A request event can precede route dispatch. Wait for the callback receipt.
        page.wait_for_function("key => window[key] === true", arg=marker)
        assert held is not None and held.request == requested.value
        return held
    finally:
        page.evaluate("key => { delete window[key]; }", marker)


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
