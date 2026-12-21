"""Real browser -> authenticated API -> database directory workflows."""
import os
from urllib.parse import urlsplit
from uuid import uuid4

import pytest
from playwright.sync_api import expect
from e2e_test import BASE, TEACHER, browser, hold_request, login, page  # noqa: F401


@pytest.fixture(scope="module", autouse=True)
def isolated_directory_target():
    """Fail before login unless a caller explicitly owns this loopback instance.

    Standalone runs must set SMS_BASE_URL and the matching SMS_ISOLATED_BASE_URL
    to a freshly started disposable server; both acceptance runners supply them.
    """
    base = os.environ.get("SMS_BASE_URL")
    if not base or base != os.environ.get("SMS_ISOLATED_BASE_URL") or base != BASE:
        pytest.fail("Directory writes require explicit matching SMS_BASE_URL and SMS_ISOLATED_BASE_URL")
    try:
        target = urlsplit(base)
        port = target.port
        valid = (target.scheme == "http" and target.hostname in {"127.0.0.1", "localhost", "::1"}
                 and port is not None and port > 0 and port != 18179
                 and not target.username and not target.password
                 and target.path in {"", "/"} and not target.query and not target.fragment)
    except ValueError:
        valid = False
    if not valid:
        pytest.fail("Directory writes require an isolated loopback origin; shared port 18179 is forbidden")


def request(page, method, path, data=None):
    return page.request.fetch(BASE + path, method=method, data=data,
                              headers=page.evaluate("Store.headers()"))


def test_import_preview_create_credentials_and_transfer(page):
    page.add_init_script("Object.defineProperty(window, 'navigation', {value: undefined})")
    login(page, TEACHER)
    response = request(page, "POST", "/api/classes", {"name":"批量流程-" + uuid4().hex[:8]})
    assert response.status == 201
    target = response.json()
    sno = "ux" + uuid4().hex[:12]
    page.goto(BASE + "/#/teacher/classes")
    page.get_by_role("button", name="批量导入", exact=True).click()
    dialog = page.get_by_role("dialog", name="批量导入学生", exact=True)
    dialog.locator("#directory-import-text").fill("学号,姓名\n" + sno + ",批量同学")
    dialog.locator("#directory-import-preview").click()
    expect(dialog.locator("#directory-import-confirm")).to_be_enabled()
    dialog.locator("#directory-import-confirm").click()
    expect(dialog.locator("#directory-import-results")).to_have_attribute("data-state", "created")
    expect(dialog).to_contain_text(sno)
    expect(dialog.locator("#directory-import-confirm")).to_be_disabled()
    page.evaluate("""() => {
      window.traversals = [];
      window.addEventListener('hashchange', () => traversals.push(location.hash));
      history.back();
    }""")
    page.wait_for_function("traversals.length >= 2")
    assert page.evaluate("traversals.slice(0,2)") == ["#/teacher/dashboard", "#/teacher/classes"]
    expect(dialog.locator(".dt-secret")).to_be_visible()
    with page.expect_download() as download:
        dialog.locator("#directory-import-download").click()
    exported = download.value.path().read_text(encoding="utf-8-sig")
    assert sno in exported and "初始口令" in exported
    # The native close event can run a frame after the dialog disappears.
    # A fast typist must not reach a stale input which the refresh will discard.
    dialog.locator("#directory-import-cancel").evaluate("""button => {
        const previous = document.querySelector('#stu-search');
        button.addEventListener('click', () => {
            window.staleSearchAvailable = previous.isConnected && !previous.disabled && !previous.closest('[inert]');
        }, {once:true});
    }""")
    dialog.locator("#directory-import-cancel").click()
    expect(dialog).to_have_count(0)
    assert page.evaluate("window.staleSearchAvailable") is False
    search = page.locator("#stu-search")
    search.fill(sno)
    search.press("Enter")
    row = page.locator(".directory-table tbody tr").filter(has_text=sno)
    expect(row).to_be_visible()
    expect(search).to_have_value(sno)
    row.get_by_role("button", name="为批量同学转班").click()
    transfer = page.get_by_role("dialog", name="转班", exact=True)
    expect(transfer).to_contain_text("不会改变已公布成绩")
    transfer.locator("#directory-transfer-class").select_option(target["classId"])
    held = hold_request(page, transfer.locator("#directory-transfer-confirm").click, "**/api/students/*/class")
    page.evaluate("traversals.length = 0; history.back()")
    page.wait_for_function("traversals.length >= 2")
    expect(page).to_have_url(BASE + "/#/teacher/classes")
    expect(transfer.locator("#directory-transfer-confirm")).to_be_disabled()
    held.continue_()
    expect(transfer).to_have_count(0)
    page.locator('[data-class="' + target["classId"] + '"]').click()
    expect(page.locator(".directory-table")).to_contain_text(sno)
    expect(page.locator(".directory-table")).to_contain_text("批量同学")


def test_student_search_keeps_new_input_while_previous_query_finishes(page):
    login(page, TEACHER)
    page.goto(BASE + "/#/teacher/classes")
    search = page.locator("#stu-search")
    search.fill("2026010101")
    pending = hold_request(page, lambda: search.press("Enter"), "**/students?q=2026010101&*")
    # Return the previous real response just as a second query enters its debounce window.
    earlier = pending.fetch()
    with page.expect_response("**/students?q=2026010102&*") as latest:
        search.fill("2026010102")
        pending.fulfill(response=earlier)
    assert latest.value.status == 200
    expect(page.locator(".directory-table tbody tr")).to_have_count(1)
    expect(page.locator(".directory-table")).to_contain_text("2026010102")
    expect(search).to_have_value("2026010102")


def test_delete_class_rejection_does_not_discard_pending_search(page):
    login(page, TEACHER)
    page.goto(BASE + "/#/teacher/classes")
    search = page.locator("#stu-search")
    path = "**/students?q=2026010101&*"
    search.fill("2026010101")
    pending = hold_request(page, lambda: search.press("Enter"), path)
    page.click("#del-class")
    deletion = hold_request(page, page.locator("#dc-ok").click, "**/api/classes/*")
    assert deletion.request.method == "DELETE"
    expect(page.locator("#dc-cancel")).to_be_disabled()
    expect(page.locator("#dc-ok")).to_be_disabled()
    page.keyboard.press("Escape")
    page.mouse.click(4, 4)
    expect(page.locator("#dc-ok")).to_be_visible()
    deletion.continue_()
    expect(page.locator(".class-details")).to_contain_text("删除会被拒绝")
    pending.continue_()
    expect(page.locator(".directory-table tbody tr")).to_have_count(1)
    expect(page.locator(".directory-table")).to_contain_text("2026010101")
    expect(search).to_have_value("2026010101")
    expect(page.locator(".class-details")).to_contain_text("删除会被拒绝")


def test_single_account_completion_cannot_create_again_or_lose_credentials_to_preview(page):
    # Exercise traversal fallback in browsers without the Navigation API.
    page.add_init_script("Object.defineProperty(window, 'navigation', {value: undefined})")
    login(page, TEACHER)
    previous = page.url
    page.goto(BASE + "/#/teacher/classes")
    page.click("#add-student")
    sno = "qa" + uuid4().hex[:12]
    page.fill("#stu-sno", sno)
    page.fill("#stu-name", "建档测试甲")
    # Hold the dry run, but let the real write reach the isolated server.
    page.evaluate("""() => {
      const original = window.fetch;
      window.writes = [];
      window.fetch = (url, options) => {
        if (url === '/api/student-accounts') {
          const body = JSON.parse(options.body);
          if (body.dryRun) return new Promise(resolve => {
            window.releasePreview = () => resolve(Response.json({preview:{loginName:'obsolete'}}));
          });
          window.writes.push(body.sno);
        }
        return original(url, options);
      };
    }""")
    page.click("#stu-preview")
    pending = hold_request(page, page.locator("#stu-create").click, "**/api/student-accounts")
    result = pending.fetch()
    page.evaluate("""() => {
      window.traversals = [];
      window.addEventListener('hashchange', () => traversals.push(location.hash));
      // Deliver the receipt while the previous hash is still active. Allow
      // the real traversal only after the client starts waiting for it.
      const go = history.go.bind(history);
      history.go = delta => { window.restoreDelta = delta; };
      const wait = waitForProtectedRoute;
      waitForProtectedRoute = view => {
        const ready = wait(view);
        window.receiptHash = location.hash;
        history.go = go;
        waitForProtectedRoute = wait;
        setTimeout(() => go(window.restoreDelta), 1800);
        return ready;
      };
      history.back();
    }""")
    page.wait_for_function("window.restoreDelta === 1")
    expect(page).to_have_url(previous)
    with page.expect_response("**/api/student-accounts") as response:
        pending.fulfill(response=result)
    data = response.value.json()
    try:
        expect(page.locator("#stu-result")).to_contain_text("创建成功")
        assert page.evaluate("window.receiptHash") == "#/teacher/dashboard"
        assert page.evaluate("traversals.slice(0,2)") == ["#/teacher/dashboard", "#/teacher/classes"]
        expect(page).to_have_url(BASE + "/#/teacher/classes")
        page.evaluate("releasePreview()")
        expect(page.locator(".request-progress")).to_be_hidden()
        expect(page.locator("#stu-result")).to_contain_text(data["account"]["initialPassword"])
        expect(page.locator("#stu-sno")).not_to_be_editable()
        expect(page.locator("#stu-name")).not_to_be_editable()
        expect(page.locator("#stu-preview")).to_be_disabled()
        expect(page.locator("#stu-create")).to_be_disabled()
        page.get_by_role("button", name="完成", exact=True).click()
        expect(page.locator("#stu-search")).to_be_visible()
        assert page.evaluate("writes") == [sno]
        expect(page.locator("body")).not_to_contain_text(data["account"]["initialPassword"])
        page.fill("#stu-search", sno)
        expect(page.locator(".directory-table")).to_contain_text("建档测试甲")
        page.go_back()
        expect(page).to_have_url(previous)
    finally:
        assert request(page, "DELETE", "/api/students/" + data["studentId"]).ok


@pytest.mark.parametrize("button, method", [("#new-class-side", "POST"), ("#rename-class", "PATCH")])
def test_class_name_ime_and_repeated_enter_cannot_resubmit(page, button, method):
    login(page, TEACHER)
    page.goto(BASE + "/#/teacher/classes")
    page.click(button)
    name = page.locator("#cls-name")
    name.fill("输入法选词测试")
    calls = name.evaluate("""input => {
      const calls = [], original = window.fetch;
      window.fetch = (url, options) => {
        if (!url.startsWith('/api/classes')) return original(url, options);
        calls.push(options.method);
        return Promise.resolve(Response.json({error:'NAME_TAKEN', message:'班级已存在'}, {status:409}));
      };
      const enter = init => input.dispatchEvent(new KeyboardEvent('keydown',
        {key:'Enter', bubbles:true, cancelable:true, ...init}));
      enter({isComposing:true});
      enter({repeat:true});
      const before = calls.length;
      enter({});
      enter({});
      return {before, calls};
    }""")
    assert calls == {"before": 0, "calls": [method]}
    expect(page.locator("#cls-err")).to_contain_text("已存在")
    expect(name).to_be_editable()
    expect(page.locator("#cls-ok")).to_be_enabled()


def test_invalid_import_never_posts_commit_and_preserves_source(page):
    login(page, TEACHER)
    page.goto(BASE + "/#/teacher/classes")
    page.get_by_role("button", name="批量导入", exact=True).click()
    dialog = page.get_by_role("dialog", name="批量导入学生", exact=True)
    source = "学号,姓名\n2026010101,重复学生"
    dialog.locator("#directory-import-text").fill(source)
    dialog.locator("#directory-import-preview").click()
    expect(dialog.locator("#directory-import-results")).to_contain_text("已存在")
    expect(dialog.locator("#directory-import-confirm")).to_be_disabled()
    expect(dialog.locator("#directory-import-text")).to_have_value(source)
    dialog.locator("#directory-import-cancel").click()


def test_mobile_directory_actions_and_transfer_dialog_fit(page):
    page.set_viewport_size({"width":320,"height":780})
    login(page, TEACHER)
    page.goto(BASE + "/#/teacher/classes")
    expect(page.locator("#import-students")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.get_by_role("button", name="为张伟转班").click()
    expect(page.get_by_role("dialog", name="转班", exact=True)).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.keyboard.press("Escape")
    expect(page.get_by_role("dialog")).to_have_count(0)
