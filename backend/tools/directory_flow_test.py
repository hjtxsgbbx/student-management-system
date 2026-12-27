"""Real browser -> authenticated API -> database directory workflows."""
import os
from urllib.parse import parse_qs, urlsplit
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


def test_renaming_a_deleted_class_notice_and_automatic_refresh(page, browser):
    login(page, TEACHER)
    created = request(page, "POST", "/api/classes", {"name": "待撤销班-" + uuid4().hex[:8]})
    assert created.status == 201
    class_id = created.json()["classId"]
    path = "/api/classes/" + class_id
    page.goto(BASE + "/#/teacher/classes")
    old_row = page.locator(f'[data-class="{class_id}"]')
    old_row.click()
    page.click("#rename-class")
    page.fill("#cls-name", "修改班名-" + uuid4().hex[:8])

    other = browser.new_page()
    try:
        login(other, ("teacher02", TEACHER[1]))
        assert request(other, "DELETE", path).status == 200
    finally:
        other.close()

    with page.expect_response(lambda r: r.request.method == "GET" and r.url == BASE + "/api/classes") as refreshed:
        with page.expect_response(lambda r: r.request.method == "PATCH" and r.url == BASE + path) as renamed:
            page.click("#cls-ok")
        assert renamed.value.status == 404
        assert renamed.value.json()["error"] == "NOT_FOUND"
        expect(page.locator("#toast-host .toast.bad")).to_have_text("该班级已被删除")
    assert refreshed.value.status == 200
    assert all(row["classId"] != class_id for row in refreshed.value.json()["items"])
    expect(page.locator("#cls-name")).to_have_count(0)
    expect(old_row).to_have_count(0)
    expect(page.locator("[data-class]").first).to_be_visible()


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


def hold_student_search(page, search):
    # Keep the automatic search from racing Enter, even on a busy browser.
    expect(search).to_be_editable()
    page.clock.install(time="2026-01-01T00:00:00Z")
    page.clock.pause_at("2026-01-01T00:01:00Z")

    def submit():
        search.fill("2026010101")
        search.press("Enter")

    return hold_request(page, submit, "**/students?q=2026010101&*")


def test_student_search_keeps_new_input_while_previous_query_finishes(page):
    login(page, TEACHER)
    page.goto(BASE + "/#/teacher/classes")
    search = page.locator("#stu-search")
    pending = hold_student_search(page, search)
    rows = page.locator(".directory-table tbody tr")
    original_count = rows.count()
    assert original_count > 1
    earlier = pending.fetch()
    assert earlier.status == 200
    # Finish the old request while the new input is still waiting for debounce.
    search.fill("2026010102")
    pending.fulfill(response=earlier)
    expect(page.locator(".request-progress")).to_be_hidden()
    expect(search).to_have_value("2026010102")
    expect(rows).to_have_count(original_count)
    with page.expect_response("**/students?q=2026010102&*") as latest:
        page.clock.resume()
    assert latest.value.status == 200
    expect(rows).to_have_count(1)
    expect(page.locator(".directory-table")).to_contain_text("2026010102")
    expect(search).to_have_value("2026010102")


def test_delete_class_rejection_does_not_discard_pending_search(page):
    login(page, TEACHER)
    page.goto(BASE + "/#/teacher/classes")
    search = page.locator("#stu-search")
    pending = hold_student_search(page, search)
    page.clock.resume()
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


def test_literal_search_matches_the_same_students_in_counts_and_rows(page, browser):
    login(page, TEACHER)
    created = request(page, "POST", "/api/classes", {"name": "字面检索-" + uuid4().hex[:8]})
    assert created.status == 201
    cid = created.json()["classId"]
    path = "/api/classes/" + cid
    prefix = "T" + uuid4().hex[:6]
    other = browser.new_page()
    ids = []
    try:
        for suffix, name in (("_01", "张甲"), ("B01", "王!乙"), ("C02", "李%丙")):
            saved = request(page, "POST", "/api/student-accounts",
                            dict(name=name, sno=prefix + suffix, classId=cid, dryRun=False))
            assert saved.status == 201
            ids.append(saved.json()["studentId"])
        login(other, ("teacher02", TEACHER[1]))
        other.goto(BASE + "/#/teacher/classes")
        other.locator(f'[data-class="{cid}"]').click()
        table = other.locator(".directory-table tbody")
        expect(table).to_contain_text(prefix + "C02")
        for query, suffix in ((prefix + "_", "_01"), (prefix + "%01", None),
                              ("王!", "B01"), ("%", "C02"), (prefix + "B", "B01")):
            def match(response):
                url = urlsplit(response.url)
                return url.path == path + "/students" and parse_qs(url.query).get("q") == [query]

            search = other.locator("#stu-search")
            with other.expect_response(match) as reply:
                search.fill(query)
                search.press("Enter")
            assert reply.value.status == 200
            data = reply.value.json()
            assert data["query"] == query and data["matchedOf"] == 3
            expected = [prefix + suffix] if suffix else []
            assert data["total"] == len(expected)
            assert [student["sno"] for student in data["items"]] == expected
            expect(search).to_have_value(query)
            if expected:
                expect(table.locator("tr")).to_have_count(1)
                expect(table).to_contain_text(expected[0])
            else:
                expect(table.locator("tr")).to_have_count(0)
    finally:
        other.close()
        for sid in ids:
            assert request(page, "DELETE", "/api/students/" + sid).ok
        assert request(page, "DELETE", path).ok


def test_single_account_corrects_invalid_input_before_other_teacher_reads_it(page, browser):
    login(page, TEACHER)
    page.goto(BASE + "/#/teacher/classes")
    page.click("#new-class-side")
    page.fill("#cls-name", "\u200b")
    with page.expect_response("**/api/classes") as response:
        page.click("#cls-ok")
    assert response.value.status == 409
    expect(page.locator("#cls-err")).to_contain_text("不能为空")
    expect(page.locator("#cls-name")).to_be_focused()
    page.fill("#cls-name", "建档边界-" + uuid4().hex[:8])
    with page.expect_response("**/api/classes") as response:
        page.click("#cls-ok")
    assert response.value.status == 201
    class_id = response.value.json()["classId"]
    path = "/api/classes/" + class_id
    student_id = None
    other = browser.new_page()
    try:
        login(other, ("teacher02", TEACHER[1]))
        page.locator(f'[data-class="{class_id}"]').click()
        page.click("#add-student")
        sno = str(uuid4().int)[:32]
        name = "陈" * 64

        def submit(button, status):
            with page.expect_response("**/api/student-accounts") as result:
                page.click(button)
            assert result.value.status == status
            return result.value.json()

        page.fill("#stu-name", name)
        page.fill("#stu-sno", sno)
        submit("#stu-preview", 200)
        expect(page.locator("#stu-result")).to_contain_text(sno)
        for field, bad_value, reason in (("name", name + "甲", "64"), ("sno", sno + "1", "32"),
                                         ("name", "\u200b", "不能为空"), ("sno", "\u2060", "不能为空")):
            control = page.locator("#stu-" + field)
            error = page.locator("#" + field + "-err")
            control.fill(bad_value)
            expect(page.locator("#stu-result")).to_be_empty()
            for button in ("#stu-preview", "#stu-create"):
                assert submit(button, 400)["fieldErrors"][0]["field"] == field
                expect(error).to_contain_text(reason)
                expect(control).to_have_value(bad_value)
                expect(control).to_have_attribute("aria-invalid", "true")
                expect(control).to_have_attribute("aria-describedby", field + "-err")
                expect(control).to_be_focused()
                assert request(other, "GET", path + "/students").json()["total"] == 0
            control.fill(name if field == "name" else sno)
            expect(error).to_be_hidden()
            expect(control).not_to_have_attribute("aria-invalid", "true")
        submit("#stu-preview", 200)
        student_id = submit("#stu-create", 201)["studentId"]
        expect(page.locator("#stu-result")).to_contain_text("创建成功")
        page.click("#stu-cancel")
        data = request(other, "GET", path + "/students").json()
        assert data["total"] == 1
        assert data["items"][0]["name"] == name and data["items"][0]["sno"] == sno
    finally:
        other.close()
        if student_id:
            assert request(page, "DELETE", "/api/students/" + student_id).ok
        assert request(page, "DELETE", path).ok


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
    name.fill("　")
    page.click("#cls-ok")
    expect(page.locator("#cls-err")).to_have_text("班级名称不能为空")
    expect(name).to_be_focused()
    expect(name).to_have_attribute("aria-invalid", "true")
    expect(name).to_have_attribute("aria-describedby", "cls-err")
    name.fill("输入法选词测试")
    expect(page.locator("#cls-err")).to_be_hidden()
    expect(name).not_to_have_attribute("aria-invalid", "true")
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
    expect(name).to_be_focused()
    expect(name).to_have_attribute("aria-invalid", "true")
    expect(name).to_have_attribute("aria-describedby", "cls-err")
    expect(name).to_be_editable()
    expect(page.locator("#cls-ok")).to_be_enabled()


@pytest.mark.parametrize("button, method", [("#new-class-side", "POST"), ("#rename-class", "PATCH")])
def test_class_name_length_blocks_writes_until_corrected(page, button, method):
    login(page, TEACHER)
    suffix = uuid4().hex[:8]
    class_id = None
    if method == "PATCH":
        created = request(page, "POST", "/api/classes", {"name": "待改名-" + suffix})
        assert created.status == 201
        class_id = created.json()["classId"]

    try:
        page.goto(BASE + "/#/teacher/classes")
        if class_id:
            page.locator(f'[data-class="{class_id}"]').click()
        page.click(button)
        name = page.locator("#cls-name")
        error = page.locator("#cls-err")
        save = page.locator("#cls-ok")
        writes = []

        def track_write(req):
            if req.url.startswith(BASE + "/api/classes") and req.method in {"POST", "PATCH"}:
                writes.append(req)

        page.on("request", track_write)
        # Both names occupy 101 UTF-16 units, even though the second has 100 code points.
        for value, submit in [("班" * 101, save.click), ("班" * 99 + "🎓", lambda: name.press("Enter"))]:
            name.fill(value)
            submit()
            expect(error).to_be_visible()
            expect(error).to_have_text("班级名称过长，最多 100 个长度单位（常用汉字占 1，表情通常占 2）")
            expect(name).to_have_value(value)
            expect(name).to_be_focused()
            expect(name).to_be_editable()
            expect(name).to_have_attribute("aria-invalid", "true")
            expect(name).to_have_attribute("aria-describedby", "cls-err")
            expect(save).to_be_enabled()
            assert not writes

        valid = "班" * 90 + "🎓" + suffix
        name.fill("\x1f\ufeff\u3000" + valid + "\u00a0 \x01")
        expect(error).to_be_hidden()
        expect(name).not_to_have_attribute("aria-invalid", "true")
        path = "/api/classes" + ("/" + class_id if class_id else "")
        with page.expect_response(lambda r: r.request.method == method and r.url == BASE + path) as saved:
            save.click()
        assert saved.value.status == (201 if method == "POST" else 200)
        result = saved.value.json()
        if method == "POST":
            class_id = result["classId"]
        assert result["classId"] == class_id and result["name"] == valid
        expect(name).to_have_count(0)
        expect(page.locator(f'[data-class="{class_id}"].active .grow')).to_have_text(valid)
        items = request(page, "GET", "/api/classes").json()["items"]
        assert [item["name"] for item in items if item["classId"] == class_id] == [valid]
        assert [req.method for req in writes] == [method]
        assert writes[0].post_data_json == {"name": valid}
    finally:
        if class_id:
            assert request(page, "DELETE", "/api/classes/" + class_id).ok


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
