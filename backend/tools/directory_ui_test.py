"""Directory import/transfer client checks; optional live checks use SMS_BASE_URL.

Local checks intercept assets and API traffic inside a fresh browser context.
They do not start a server, build a jar, or change the shared test runner.
Live checks are opt-in with SMS_DIRECTORY_LIVE_TESTS=1 and SMS_BASE_URL.
Run: python -m pytest tools/directory_ui_test.py -v -p no:cacheprovider
"""
import mimetypes
import os
from pathlib import Path
from urllib.parse import unquote, urlsplit

import pytest
from playwright.sync_api import expect

from e2e_test import browser  # noqa: F401

STATIC = Path(__file__).resolve().parents[1] / "src/main/resources/static"
ORIGIN = "http://folio-directory.test"
CURRENT = {"classId": "cls-a", "name": "软件 01 班"}
STUDENT = {"studentId": "stu/01", "sno": "00001", "name": "学生甲"}
HARNESS = """<!doctype html><html lang="zh-CN"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="stylesheet" href="app.css"><link rel="stylesheet" href="directory-tools.css">
</head><body><div id="app"><main><button id="opener">目录操作</button></main></div>
<div id="toast-host" role="status"></div><script src="api.js"></script>
<script src="workspace.js"></script><script src="enterprise.js"></script>
<script src="directory-fixture.js"></script><script src="directory-tools.js"></script></body></html>"""
SETUP = """
const app = document.getElementById('app');
const dir = {classId:'cls-a', classes:[
  {classId:'cls-a',name:'软件 01 班'}, {classId:'cls-b',name:'软件 02 班'}]};
Store.setToken('directory-test-token');
api = (method, path, body) => Enterprise.request(Enterprise.scope(app.firstElementChild), method, path, body);
window.refreshes = 0;
window.refreshedWithDialog = false;
function renderDirectory() {
  window.refreshedWithDialog = Boolean(app.querySelector('dialog'));
  window.refreshes += 1;
  app.replaceChildren(document.createElement('main'));
}
"""


@pytest.fixture()
def client_page(browser):
    context = browser.new_context(viewport={"width": 1440, "height": 900}, accept_downloads=True)
    context.set_default_timeout(5_000)
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))

    def asset(route):
        parsed = urlsplit(route.request.url)
        path = unquote(parsed.path).lstrip("/")
        if not path:
            route.fulfill(body=HARNESS, content_type="text/html")
        elif path == "directory-fixture.js":
            route.fulfill(body=SETUP, content_type="text/javascript")
        else:
            target = (STATIC / path).resolve()
            if target.is_relative_to(STATIC.resolve()) and target.is_file():
                route.fulfill(path=str(target), content_type=mimetypes.guess_type(str(target))[0] or "application/octet-stream")
            else:
                route.fulfill(status=404, body="Unexpected asset")

    context.route("**/*", asset)
    context.route("**/api/**", lambda route: route.fulfill(status=404, json={"message": "Unexpected API"}))
    page.goto(ORIGIN + "/#/teacher/classes")
    try:
        yield page
        assert not errors, errors
    finally:
        context.close()


def open_import(page):
    assert page.evaluate("typeof DirectoryTools === 'object'"), "DirectoryTools global is required"
    page.locator("#opener").focus()
    page.evaluate("current => DirectoryTools.openImport(current)", CURRENT)
    expect(page.get_by_role("dialog", name="批量导入学生", exact=True)).to_be_visible()


def open_transfer(page):
    assert page.evaluate("typeof DirectoryTools === 'object'"), "DirectoryTools global is required"
    page.evaluate("([student, current]) => DirectoryTools.openTransfer(student, current)", [STUDENT, CURRENT])
    expect(page.get_by_role("dialog", name="转班", exact=True)).to_be_visible()


def preview_result(body, valid=True, issues=None):
    return {"dryRun": True, "valid": valid, "total": len(body["students"]),
            "students": [{"row": index + 1, **student} for index, student in enumerate(body["students"])],
            "issues": issues or []}


def mock_import(page, valid=True, issues=None):
    calls = []

    def respond(route):
        body = route.request.post_data_json
        calls.append(body)
        if body["dryRun"]:
            route.fulfill(json=preview_result(body, valid, issues))
        else:
            route.fulfill(status=201, json={"total": len(body["students"]), "accounts": [
                {"studentId": "new-" + str(index), **student, "classId": body["classId"],
                 "className": CURRENT["name"], "loginName": "s" + student["sno"],
                 "initialPassword": "=secret-" + str(index)}
                for index, student in enumerate(body["students"])]})

    page.route("**/api/student-accounts/import", respond)
    return calls


@pytest.mark.parametrize("text,students", [
    ('\ufeff学号,姓名\r\n00001,"陈,同学"\r\n00002,"李""同学"\r\n00003,"王\r\n同学"\r\n',
     [{"sno": "00001", "name": "陈,同学"}, {"sno": "00002", "name": '李"同学'}, {"sno": "00003", "name": "王\n同学"}]),
    ("学号\t姓名\r\n00123\t学生甲\r\n\r\n00456\t学生乙", [{"sno": "00123", "name": "学生甲"}, {"sno": "00456", "name": "学生乙"}]),
    ("00123,学生甲", [{"sno": "00123", "name": "学生甲"}]),
], ids=["quoted-bom-crlf", "tsv", "headerless"])
def test_import_preserves_identifiers_and_parses_quoted_records(client_page, text, students):
    page = client_page
    calls = mock_import(page)
    open_import(page)
    page.fill("#directory-import-text", text)
    page.click("#directory-import-preview")
    expect(page.locator("#directory-import-confirm")).to_be_enabled()
    assert calls == [{"classId": "cls-a", "students": students, "dryRun": True}]
    expect(page.locator("#directory-import-results")).to_contain_text(CURRENT["name"])
    page.click("#directory-import-cancel")
    expect(page.locator("#opener")).to_be_focused()
    assert page.evaluate("refreshes") == 0


@pytest.mark.parametrize("text,error", [
    ('001,"未闭合', "引号"),
    ('001,"甲"尾巴', "引号"),
    ("001,甲,其它", "两列"),
    ("姓名,学号\n甲,001", "学号"),
    ("\n".join(f"{index:05},姓名" for index in range(101)), "100"),
    ("0" * (256 * 1024 + 1), "256"),
    ("0," + "名" * 90_000, "256"),
], ids=["unclosed-quote", "trailing-quote", "extra-column", "reversed-header", "too-many-rows", "large-ascii", "large-utf8"])
def test_invalid_or_large_input_never_reaches_api(client_page, text, error):
    page = client_page
    calls = mock_import(page)
    open_import(page)
    page.fill("#directory-import-text", text)
    preview = page.locator("#directory-import-preview")
    if preview.is_enabled():
        preview.click()
    expect(page.locator("#directory-import-message")).to_contain_text(error)
    expect(page.locator("#directory-import-confirm")).to_be_disabled()
    assert calls == []


def test_server_issues_block_the_entire_batch(client_page):
    page = client_page
    calls = mock_import(page, valid=False, issues=[{"row": 2, "field": "sno", "message": "学号已存在"}])
    open_import(page)
    page.fill("#directory-import-text", "001,甲\n002,乙")
    page.click("#directory-import-preview")
    expect(page.locator("#directory-import-results")).to_contain_text("学号已存在")
    expect(page.locator("#directory-import-confirm")).to_be_disabled()
    assert len(calls) == 1


def test_edit_invalidates_a_completed_and_an_inflight_preview(client_page):
    page = client_page
    calls = mock_import(page)
    open_import(page)
    page.fill("#directory-import-text", "001,甲")
    page.click("#directory-import-preview")
    expect(page.locator("#directory-import-confirm")).to_be_enabled()
    page.fill("#directory-import-text", "002,乙")
    expect(page.locator("#directory-import-confirm")).to_be_disabled()
    page.unroute("**/api/student-accounts/import")
    pending = []
    page.route("**/api/student-accounts/import", lambda route: pending.append(route))
    with page.expect_request("**/api/student-accounts/import"):
        page.click("#directory-import-preview")
    page.fill("#directory-import-text", "003,丙")
    assert pending
    pending[0].fulfill(json=preview_result(pending[0].request.post_data_json))
    page.wait_for_timeout(100)
    expect(page.locator("#directory-import-confirm")).to_be_disabled()
    expect(page.locator("#directory-import-results")).not_to_contain_text("002")
    assert len(calls) == 1


def test_file_change_discards_preview_and_rejects_wrong_size_encoding(client_page):
    page = client_page
    mock_import(page)
    open_import(page)
    upload = page.locator("#directory-import-file")
    upload.set_input_files({"name": "名册.csv", "mimeType": "text/csv", "buffer": "\ufeff学号,姓名\r\n00007,甲".encode("utf-8")})
    expect(page.locator("#directory-import-text")).to_have_value("学号,姓名\n00007,甲")
    page.click("#directory-import-preview")
    expect(page.locator("#directory-import-confirm")).to_be_enabled()
    upload.set_input_files({"name": "wrong.txt", "mimeType": "text/plain", "buffer": b"001,A"})
    expect(page.locator("#directory-import-confirm")).to_be_disabled()
    expect(page.locator("#directory-import-message")).to_contain_text(".csv")
    upload.set_input_files({"name": "large.csv", "mimeType": "text/csv", "buffer": b"x" * (256 * 1024 + 1)})
    expect(page.locator("#directory-import-message")).to_contain_text("256")
    upload.set_input_files({"name": "broken.csv", "mimeType": "text/csv", "buffer": b"001,\xff\xff"})
    expect(page.locator("#directory-import-message")).to_contain_text("UTF-8")


def test_explicit_commit_locks_cancel_and_exports_credentials_safely(client_page):
    page = client_page
    calls = mock_import(page)
    open_import(page)
    with page.expect_download() as template:
        page.click("#directory-import-template")
    assert Path(template.value.path()).read_bytes().startswith(b"\xef\xbb\xbf")
    page.fill("#directory-import-text", "00001,=危险姓名")
    page.click("#directory-import-preview")
    expect(page.locator("#directory-import-confirm")).to_be_enabled()
    assert len(calls) == 1
    page.unroute("**/api/student-accounts/import")
    pending = []
    page.route("**/api/student-accounts/import", lambda route: pending.append(route))
    with page.expect_request("**/api/student-accounts/import"):
        page.click("#directory-import-confirm")
    expect(page.locator("#directory-import-text")).to_be_disabled()
    expect(page.locator("#directory-import-cancel")).to_be_disabled()
    page.keyboard.press("Escape")
    expect(page.get_by_role("dialog")).to_be_visible()
    submitted = pending[0].request.post_data_json
    assert submitted == {**calls[0], "dryRun": False}
    pending[0].fulfill(status=201, json={"total": 1, "accounts": [
        {"studentId": "new-1", "sno": "00001", "name": "=危险姓名", "classId": "cls-a", "className": CURRENT["name"],
         "loginName": "+danger", "initialPassword": "@secret"}]})
    expect(page.locator("#directory-import-results")).to_contain_text("@secret")
    expect(page.locator("#directory-import-confirm")).to_be_disabled()
    assert page.evaluate("refreshes") == 0
    with page.expect_download() as download:
        page.click("#directory-import-download")
    csv = Path(download.value.path()).read_text(encoding="utf-8-sig")
    assert "'=危险姓名" in csv and "'+danger" in csv and "'@secret" in csv
    assert "secret" not in page.url
    assert "secret" not in page.evaluate("JSON.stringify(localStorage)")
    page.click("#directory-import-cancel")
    expect(page.get_by_role("dialog")).to_have_count(0)
    page.wait_for_function("refreshes === 1")
    assert page.evaluate("refreshes") == 1
    assert not page.evaluate("refreshedWithDialog")
    assert page.locator("body").filter(has_text="@secret").count() == 0


def test_failed_commit_keeps_text_but_requires_a_new_preview(client_page):
    page = client_page
    mock_import(page)
    open_import(page)
    page.fill("#directory-import-text", "001,甲")
    page.click("#directory-import-preview")
    expect(page.locator("#directory-import-confirm")).to_be_enabled()
    page.route("**/api/student-accounts/import", lambda route: route.fulfill(status=409, json={"message": "学号冲突"}))
    page.click("#directory-import-confirm")
    expect(page.locator("#directory-import-message")).to_contain_text("核对")
    expect(page.locator("#directory-import-text")).to_have_value("001,甲")
    expect(page.locator("#directory-import-cancel")).to_be_enabled()
    expect(page.locator("#directory-import-confirm")).to_be_disabled()


def test_route_change_drops_late_creation_without_refresh_or_credentials(client_page):
    page = client_page
    mock_import(page)
    open_import(page)
    page.fill("#directory-import-text", "001,甲")
    page.click("#directory-import-preview")
    expect(page.locator("#directory-import-confirm")).to_be_enabled()
    pending = []
    page.route("**/api/student-accounts/import", lambda route: pending.append(route))
    with page.expect_request("**/api/student-accounts/import"):
        page.click("#directory-import-confirm")
    page.evaluate("Enterprise.startRoute(); location.hash = '#/teacher/courses'")
    pending[0].fulfill(status=201, json={"total": 1, "accounts": [{"loginName": "late", "initialPassword": "late-secret"}]})
    expect(page.get_by_role("dialog")).to_have_count(0)
    expect(page.locator("body")).not_to_contain_text("late-secret")
    assert page.evaluate("refreshes") == 0


def test_transfer_uses_expected_class_and_keeps_conflict_selection(client_page):
    page = client_page
    calls = []
    page.route("**/api/students/*/class", lambda route: (
        calls.append((route.request.method, route.request.url, route.request.post_data_json)),
        route.fulfill(status=409, json={"message": "当前班级已改变"})))
    open_transfer(page)
    expect(page.get_by_role("dialog")).to_contain_text("历史课程")
    expect(page.get_by_role("dialog")).to_contain_text("已公布成绩")
    expect(page.locator("#directory-transfer-confirm")).to_be_disabled()
    assert page.locator('#directory-transfer-class option[value="cls-a"]').count() == 0
    page.select_option("#directory-transfer-class", "cls-b")
    page.click("#directory-transfer-confirm")
    expect(page.locator("#directory-transfer-message")).to_contain_text("刷新")
    expect(page.locator("#directory-transfer-class")).to_have_value("cls-b")
    expect(page.locator("#directory-transfer-cancel")).to_be_enabled()
    expect(page.locator("#directory-transfer-confirm")).to_be_disabled()
    assert calls[0][0] == "PATCH" and "stu%2F01/class" in calls[0][1]
    assert calls[0][2] == {"classId": "cls-b", "expectedClassId": "cls-a"}


def test_transfer_success_closes_and_refreshes_once(client_page):
    page = client_page
    page.route("**/api/students/*/class", lambda route: route.fulfill(json={"studentId": STUDENT["studentId"], "classId": "cls-b"}))
    open_transfer(page)
    page.select_option("#directory-transfer-class", "cls-b")
    page.click("#directory-transfer-confirm")
    expect(page.get_by_role("dialog")).to_have_count(0)
    expect(page.locator("#toast-host")).to_contain_text("转")
    page.wait_for_function("refreshes === 1")
    assert page.evaluate("refreshes") == 1
    assert not page.evaluate("refreshedWithDialog")


def test_transfer_without_other_classes_is_disabled(client_page):
    page = client_page
    page.evaluate("dir.classes = [dir.classes[0]]")
    open_transfer(page)
    expect(page.locator("#directory-transfer-class")).to_be_disabled()
    expect(page.locator("#directory-transfer-confirm")).to_be_disabled()
    expect(page.get_by_role("dialog")).to_contain_text("其他班级")


@pytest.mark.parametrize("width", [320, 390])
def test_import_and_transfer_fit_mobile_viewports(client_page, width):
    page = client_page
    page.set_viewport_size({"width": width, "height": 780})
    mock_import(page)
    open_import(page)
    page.fill("#directory-import-text", "\n".join(f"{index:05},学生姓名" for index in range(100)))
    page.click("#directory-import-preview")
    expect(page.locator("#directory-import-confirm")).to_be_enabled()
    assert page.get_by_role("dialog").evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    page.click("#directory-import-cancel")
    open_transfer(page)
    assert page.get_by_role("dialog").evaluate("el => el.scrollWidth <= el.clientWidth + 1")


def test_stale_preview_401_cannot_expire_the_current_editor(client_page):
    page = client_page
    pending = []
    page.route("**/api/student-accounts/import", lambda route: pending.append(route))
    open_import(page)
    page.fill("#directory-import-text", "001,甲")
    with page.expect_request("**/api/student-accounts/import"):
        page.click("#directory-import-preview")
    page.fill("#directory-import-text", "002,乙")
    pending[0].fulfill(status=401, json={"message": "迟到的未授权结果"})
    page.wait_for_timeout(80)
    expect(page.get_by_role("dialog")).to_be_visible()
    assert page.evaluate("Store.token") == "directory-test-token"
    expect(page.locator("#directory-import-text")).to_have_value("002,乙")
    expect(page.locator("#directory-import-confirm")).to_be_disabled()


def test_commit_timeout_preserves_input_and_never_retries(client_page):
    page = client_page
    mock_import(page)
    open_import(page)
    page.fill("#directory-import-text", "001,甲")
    page.click("#directory-import-preview")
    expect(page.locator("#directory-import-confirm")).to_be_enabled()
    page.clock.install()
    pending = []
    page.route("**/api/student-accounts/import", lambda route: pending.append(route))
    with page.expect_request("**/api/student-accounts/import"):
        page.click("#directory-import-confirm")
    page.clock.run_for(15_010)
    expect(page.locator("#directory-import-cancel")).to_be_disabled()
    expect(page.locator("#directory-import-message")).to_contain_text("正在创建")
    page.clock.run_for(15_000)
    expect(page.locator("#directory-import-message")).to_contain_text("可能已完成")
    expect(page.locator("#directory-import-text")).to_have_value("001,甲")
    expect(page.locator("#directory-import-cancel")).to_be_enabled()
    expect(page.locator("#directory-import-confirm")).to_be_disabled()
    assert len(pending) == 1
    pending[0].fulfill(status=201, json={"total": 1, "accounts": [
        {"studentId": "late", "sno": "001", "name": "甲", "classId": "cls-a", "className": CURRENT["name"],
         "loginName": "late-login", "initialPassword": "late-secret"}]})
    page.clock.run_for(100)
    expect(page.locator("#directory-import-results")).not_to_contain_text("late-secret")
    assert page.evaluate("refreshes") == 0


def test_bad_success_payload_never_reenables_account_creation(client_page):
    page = client_page
    mock_import(page)
    open_import(page)
    page.fill("#directory-import-text", "001,甲")
    page.click("#directory-import-preview")
    expect(page.locator("#directory-import-confirm")).to_be_enabled()
    page.route("**/api/student-accounts/import", lambda route: route.fulfill(status=201, json={"total": 1, "accounts": []}))
    page.click("#directory-import-confirm")
    expect(page.locator("#directory-import-message")).to_contain_text("勿重复创建")
    expect(page.locator("#directory-import-confirm")).to_be_disabled()
    expect(page.locator("#directory-import-preview")).to_be_disabled()
    expect(page.locator("#directory-import-cancel")).to_be_enabled()
    page.click("#directory-import-cancel")
    page.wait_for_function("refreshes === 1")


def test_file_read_loses_ownership_when_the_user_edits(client_page):
    page = client_page
    page.evaluate("""() => {
      window.originalBuffer = File.prototype.arrayBuffer;
      File.prototype.arrayBuffer = function() {
        return new Promise(resolve => { window.finishFile = () => originalBuffer.call(this).then(resolve); });
      };
    }""")
    open_import(page)
    page.locator("#directory-import-file").set_input_files({
        "name": "slow.csv", "mimeType": "text/csv", "buffer": "001,文件姓名".encode("utf-8")})
    expect(page.locator("#directory-import-preview")).to_be_disabled()
    page.fill("#directory-import-text", "002,手动姓名")
    page.evaluate("finishFile()")
    page.wait_for_timeout(80)
    expect(page.locator("#directory-import-text")).to_have_value("002,手动姓名")
    expect(page.locator("#directory-import-confirm")).to_be_disabled()
    expect(page.locator("#directory-import-preview")).to_be_enabled()


def test_same_route_repaint_preserves_created_credentials(client_page):
    page = client_page
    mock_import(page)
    open_import(page)
    page.fill("#directory-import-text", "001,甲")
    page.click("#directory-import-preview")
    expect(page.locator("#directory-import-confirm")).to_be_enabled()
    page.click("#directory-import-confirm")
    expect(page.locator("#directory-import-results")).to_contain_text("=secret-0")
    page.evaluate("app.firstElementChild.replaceWith(document.createElement('main'))")
    expect(page.get_by_role("dialog")).to_be_visible()
    expect(page.locator("#directory-import-results")).to_contain_text("=secret-0")
    page.click("#directory-import-cancel")
    page.wait_for_function("refreshes === 1")
    expect(page.locator("body")).not_to_contain_text("=secret-0")


def test_failed_transfer_keeps_selection_and_remains_cancellable(client_page):
    page = client_page
    page.route("**/api/students/*/class", lambda route: route.fulfill(status=503, json={"message": "服务暂不可用"}))
    open_transfer(page)
    page.select_option("#directory-transfer-class", "cls-b")
    page.click("#directory-transfer-confirm")
    expect(page.locator("#directory-transfer-message")).to_contain_text("核对")
    expect(page.locator("#directory-transfer-class")).to_have_value("cls-b")
    expect(page.locator("#directory-transfer-cancel")).to_be_enabled()
    page.click("#directory-transfer-cancel")
    expect(page.get_by_role("dialog")).to_have_count(0)
    assert page.evaluate("refreshes") == 0


def test_html_in_preview_and_class_labels_is_rendered_as_text(client_page):
    page = client_page
    mock_import(page)
    page.evaluate("current => DirectoryTools.openImport(current)", {**CURRENT, "name": '<img src=x onerror="window.badMarkup=true">'})
    text = '001,"<img src=x onerror=""window.badMarkup=true"">"'
    page.fill("#directory-import-text", text)
    page.click("#directory-import-preview")
    expect(page.locator("#directory-import-confirm")).to_be_enabled()
    assert page.locator("dialog img").count() == 0
    assert page.evaluate("window.badMarkup !== true")
    expect(page.locator("#directory-import-results")).to_contain_text("<img src=x")


def test_live_built_directory_hooks_with_preview_only(browser):
    """Main agent can supply an already-built, isolated server. No live writes."""
    base = os.environ.get("SMS_BASE_URL")
    if os.environ.get("SMS_DIRECTORY_LIVE_TESTS") != "1" or not base:
        pytest.skip("Live checks require opt-in SMS_DIRECTORY_LIVE_TESTS=1 and SMS_BASE_URL")
    if urlsplit(base).port == 18179:
        pytest.skip("18179 is the shared read-only baseline; use an isolated built server")
    import uuid
    context = browser.new_context()
    page = context.new_page()
    page.set_default_timeout(10_000)
    try:
        page.goto(base.rstrip("/") + "/#/login")
        page.fill("#loginName", os.environ.get("SMS_DIRECTORY_TEACHER", "teacher01"))
        page.fill("#password", os.environ.get("SMS_DIRECTORY_PASSWORD", "123456"))
        page.click("#login-btn")
        expect(page.locator(".rail")).to_be_visible()
        page.goto(base.rstrip("/") + "/#/teacher/classes")
        page.click("#import-students")
        page.fill("#directory-import-text", "DT" + uuid.uuid4().hex[:10] + ",目录预览验收")
        page.click("#directory-import-preview")
        expect(page.locator("#directory-import-confirm")).to_be_enabled()
        page.click("#directory-import-cancel")
        page.locator("[data-transfer-student]").first.click()
        expect(page.locator("#directory-transfer-class")).to_be_visible()
        page.click("#directory-transfer-cancel")
    finally:
        context.close()


def test_same_route_repaint_preserves_pending_import_and_one_time_credentials(client_page):
    page = client_page
    mock_import(page)
    open_import(page)
    page.fill("#directory-import-text", "001,甲")
    page.click("#directory-import-preview")
    expect(page.locator("#directory-import-confirm")).to_be_enabled()
    pending = []
    page.route("**/api/student-accounts/import", lambda route: pending.append(route))
    page.click("#directory-import-confirm")
    expect(page.locator("#directory-import-confirm")).to_have_text("正在创建…")
    page.evaluate("app.firstElementChild.replaceWith(document.createElement('main'))")
    expect(page.get_by_role("dialog")).to_be_visible()
    expect(page.locator("#directory-import-confirm")).to_have_text("正在创建…")
    from time import monotonic
    deadline = monotonic() + 3
    while not pending and monotonic() < deadline:
        page.wait_for_timeout(10)
    assert len(pending) == 1
    pending[0].fulfill(status=201, json={"total": 1, "accounts": [
        {"studentId": "new-1", "sno": "001", "name": "甲", "classId": "cls-a", "className": CURRENT["name"],
         "loginName": "s001", "initialPassword": "one-time-secret"}]})
    expect(page.locator("#directory-import-results")).to_contain_text("one-time-secret")
    page.click("#directory-import-cancel")
    page.wait_for_function("refreshes === 1")


def test_truncated_success_body_locks_import_and_refreshes_on_close(client_page):
    page = client_page
    mock_import(page)
    open_import(page)
    page.fill("#directory-import-text", "001,甲")
    page.click("#directory-import-preview")
    expect(page.locator("#directory-import-confirm")).to_be_enabled()
    page.route("**/api/student-accounts/import", lambda route: route.fulfill(
        status=201, body="{truncated", content_type="application/json"))
    page.click("#directory-import-confirm")
    expect(page.locator("#directory-import-message")).to_contain_text("勿重复创建")
    expect(page.locator("#directory-import-results")).to_have_attribute("data-state", "incomplete")
    expect(page.locator("#directory-import-preview")).to_be_disabled()
    expect(page.locator("#directory-import-text")).to_be_disabled()
    expect(page.locator("#directory-import-confirm")).to_be_disabled()
    expect(page.locator("#directory-import-cancel")).to_be_enabled()
    page.click("#directory-import-cancel")
    page.wait_for_function("refreshes === 1")
