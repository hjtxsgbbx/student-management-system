"""Real browser -> authenticated API -> database directory workflows."""
import os
from urllib.parse import urlsplit
from uuid import uuid4

import pytest
from playwright.sync_api import expect
from e2e_test import BASE, TEACHER, browser, login, page  # noqa: F401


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
                              headers={"Authorization":"Bearer " + page.evaluate("Store.token")})


def test_import_preview_create_credentials_and_transfer(page):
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
    transfer.locator("#directory-transfer-confirm").click()
    expect(transfer).to_have_count(0)
    page.locator('[data-class="' + target["classId"] + '"]').click()
    expect(page.locator(".directory-table")).to_contain_text(sno)
    expect(page.locator(".directory-table")).to_contain_text("批量同学")


def test_student_search_keeps_new_input_while_previous_query_finishes(page):
    login(page, TEACHER)
    page.goto(BASE + "/#/teacher/classes")
    search = page.locator("#stu-search")
    pending = []
    page.route("**/students?q=2026010101&*", lambda route: pending.append(route))
    search.fill("2026010101")
    with page.expect_request("**/students?q=2026010101&*"):
        search.press("Enter")
    # Return the previous real response just as a second query enters its debounce window.
    earlier = pending[0].fetch()
    with page.expect_response("**/students?q=2026010102&*") as latest:
        search.fill("2026010102")
        pending[0].fulfill(response=earlier)
    assert latest.value.status == 200
    expect(page.locator(".directory-table tbody tr")).to_have_count(1)
    expect(page.locator(".directory-table")).to_contain_text("2026010102")
    expect(search).to_have_value("2026010102")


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
