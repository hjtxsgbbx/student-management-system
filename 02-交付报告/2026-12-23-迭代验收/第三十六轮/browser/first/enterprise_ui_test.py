"""Folio enterprise UI acceptance tests.

These tests intentionally run against a fresh application instance supplied by
local_test_server.test_server rather than an existing demo service. The backend
enterprise endpoints are owned by the parent implementation; until they land,
run this file only as part of the integrated backend verification.
"""
import mimetypes
import os
from pathlib import Path
from urllib.parse import unquote, urlsplit

import pytest
from playwright.sync_api import expect, sync_playwright

from local_test_server import JAR, test_server as isolated_server

TEACHER = ("teacher01", "123456")
STUDENT = ("s2026010101", "123456")


@pytest.fixture(scope="module")
def base_url():
    if not Path(JAR).exists():
        pytest.skip(f"enterprise UI tests require an integrated jar: {JAR}")
    with isolated_server(verification_fixture=os.environ.get("SPRING_PROFILES_ACTIVE") != "mysql") as base:
        yield base


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            channel=os.environ.get("SMS_BROWSER_CHANNEL", "msedge")
        )
        yield browser
        browser.close()


@pytest.fixture()
def page(browser, base_url):
    context = browser.new_context(viewport={"width": 1440, "height": 900})
    page = context.new_page()
    page.set_default_timeout(10_000)
    page.goto(base_url + "/#/login")
    yield page
    context.close()


def login(page, account):
    page.fill("#loginName", account[0])
    page.fill("#password", account[1])
    with page.expect_response(lambda response: response.url.endswith("/api/me")):
        page.click("#login-btn")
    expect(page.locator(".rail")).to_be_visible()


def test_security_route_is_available_to_both_roles(page, base_url):
    login(page, TEACHER)
    with page.expect_response(lambda response: response.url.endswith("/api/auth/sessions")):
        page.get_by_role("link", name="账号与安全").click()
    expect(page).to_have_url(base_url + "/#/account/security")
    expect(page.get_by_role("heading", name="账号与安全")).to_be_visible()
    expect(page.locator("#session-list")).to_have_attribute("data-state", "ready")
    expect(page.locator("#security-password-form")).to_be_visible()

    page.get_by_role("button", name="退出登录").click()
    login(page, STUDENT)
    page.get_by_role("link", name="账号与安全").click()
    expect(page).to_have_url(base_url + "/#/account/security")
    expect(page.get_by_role("heading", name="账号与安全")).to_be_visible()


def test_cookie_and_single_use_recovery_work_end_to_end(browser):
    # This case changes an account's password. Always use a private, disposable H2 database.
    with isolated_server(verification_fixture=True) as base:
        context = browser.new_context(viewport={"width": 390, "height": 844})
        page = context.new_page()
        page.set_default_timeout(10_000)
        try:
            page.goto(base + "/#/login")
            page.evaluate("localStorage.setItem('sms.token', 'obsolete')")
            page.reload()
            with page.expect_response("**/api/auth/login") as result:
                login(page, ("admin01", "123456"))
            assert "token" not in result.value.json()
            cookie = next(c for c in context.cookies() if c["name"] == "sms-session")
            assert cookie["httpOnly"] and cookie["sameSite"] == "Strict"
            assert page.evaluate("localStorage.getItem('sms.token')") is None
            assert page.evaluate("!('Authorization' in Store.headers())")
            proof = page.evaluate("Store.csrf")
            assert proof and proof != cookie["value"]
            page.goto(base + "/#/account/security")
            expect(page.locator("#recovery-code-form")).to_be_visible()
            page.reload()
            expect(page.locator("#session-list")).to_have_attribute("data-state", "ready")
            assert page.evaluate("Store.csrf") == proof
            page.fill("#recovery-password", "wrong")
            page.click("#recovery-code-form button[type=submit]")
            expect(page.locator("#recovery-status")).to_contain_text("当前口令不正确")
            page.fill("#recovery-password", "123456")
            page.click("#recovery-code-form button[type=submit]")
            code = page.locator("#recovery-output code").inner_text()
            assert len(code.replace("-", "")) == 32
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            storage = page.evaluate("JSON.stringify([localStorage, sessionStorage, document.cookie])")
            assert not any(secret in storage for secret in (cookie["value"], proof, code))
            page.click("#recovery-output button")
            expect(page.locator("#recovery-output")).to_be_empty()
            page.evaluate("document.querySelector('[data-logout]').click()")
            expect(page.locator("#login-form")).to_be_visible()
            assert not any(c["name"] == "sms-session" for c in context.cookies())
            replacement = "  新的口令验证 🌿 2027  "
            for first in (True, False):
                page.click('a[href="#/recover"]')
                page.fill("#recover-login", "admin01")
                page.fill("#recover-code", code)
                page.fill("#recover-new", replacement)
                page.fill("#recover-confirm", replacement)
                page.click("#recover-form button")
                if first:
                    expect(page.locator("#login-err")).to_contain_text("口令已重设")
                else:
                    expect(page.locator("#recover-error")).to_contain_text("恢复码无效")
            page.click('a[href="#/login"]')
            login(page, ("admin01", replacement))
            expect(page).to_have_url(base + "/#/campus/home")
        finally:
            context.close()


def test_password_form_uses_code_point_policy_and_keeps_password_values(page):
    login(page, STUDENT)
    page.get_by_role("link", name="账号与安全").click()
    expect(page.locator("#security-password-form")).to_be_visible()

    current = page.locator("#security-current-password")
    new = page.locator("#security-new-password")
    confirm = page.locator("#security-confirm-password")
    expect(current).to_have_attribute("autocomplete", "current-password")
    expect(new).to_have_attribute("autocomplete", "new-password")
    expect(confirm).to_have_attribute("autocomplete", "new-password")

    current.fill("123456")
    new.fill("短密码")
    confirm.fill("短密码")
    page.get_by_role("button", name="更新口令").click()
    expect(page.locator("#security-password-error")).to_contain_text("15")
    expect(new).to_have_value("短密码")

    unicode_password = "  新口令🌿" + ("x" * 9)
    current.fill(unicode_password)
    new.fill(unicode_password)
    confirm.fill(unicode_password)
    page.get_by_role("button", name="更新口令").click()
    expect(page.locator("#security-password-error")).to_contain_text("不能与当前口令相同")
    expect(current).to_have_value(unicode_password)


def test_teacher_audit_filters_wait_for_result_events_and_paginate(page, base_url):
    login(page, TEACHER)
    with page.expect_response(lambda response: response.url.endswith("/api/teacher/courses")):
        page.get_by_role("link", name="教学历史").click()
    expect(page).to_have_url(base_url + "/#/teacher/audit")
    expect(page.get_by_role("heading", name="教学历史")).to_be_visible()
    expect(page.locator("#audit-results")).to_have_attribute("data-state", "ready")

    page.select_option("#audit-course", "")
    page.select_option("#audit-action", "SCORE_CHANGED")
    page.get_by_role("searchbox", name="搜索教学历史").fill("张")
    with page.expect_response(lambda response: "/api/teacher/audit" in response.url):
        page.get_by_role("button", name="应用筛选").click()
    expect(page.locator("#audit-results")).to_have_attribute("data-state", "ready")

    reset = page.get_by_role("button", name="重置筛选")
    reset.click()
    expect(page.locator("#audit-action")).to_have_value("")
    expect(page.get_by_role("searchbox", name="搜索教学历史")).to_have_value("")

    next_button = page.get_by_role("button", name="下一页")
    if next_button.is_enabled():
        with page.expect_response(lambda response: "/api/teacher/audit" in response.url):
            next_button.click()
        expect(page.locator("#audit-results")).to_have_attribute("data-state", "ready")


def test_sessions_keep_current_visible_and_revoke_from_the_last_page(page):
    login(page, STUDENT)
    items = [
        dict(sessionId=f"test-{i}", current=i == 6, lastSeenAt="2026-06-10T13:00:00Z")
        for i in range(8)
    ]
    removed = []

    def remove(route):
        removed.append(route.request.url.rsplit("/", 1)[1])
        items[:] = [s for s in items if s["sessionId"] not in removed]
        route.fulfill(json={"revoked": True, "current": False})

    page.route("**/api/auth/sessions", lambda route: route.fulfill(json={
        "items": items, "idleTimeoutMinutes": 60, "absoluteTimeoutMinutes": 480}))
    page.route("**/api/auth/sessions/*", remove)
    page.get_by_role("link", name="账号与安全").click()
    records = page.locator(".session-record")
    expect(records).to_have_count(4)
    expect(records.first).to_have_class("session-record is-current")
    expect(records.first.locator(".session-times")).not_to_be_visible()
    records.first.locator("summary").press("Enter")
    expect(records.first.locator(".session-times")).to_contain_text("空闲到期")
    page.set_viewport_size({"width": 320, "height": 760})
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    next_page = page.get_by_role("button", name="下一页")
    next_page.click()
    next_page.click()
    expect(records).to_have_count(2)
    expect(records.first).to_contain_text("当前会话")
    expect(records.last).to_contain_text("其他会话 7")
    records.last.locator("[data-revoke-session]").click()
    page.click('.decision-dialog [value=accept]')
    expect(page.locator("#session-count")).to_have_text("其他会话 6 个")
    assert removed == ["test-7"]
    expect(page.locator(".session-pages")).to_contain_text("第 2 / 2 页")
    expect(records.first).to_contain_text("当前会话")
    expect(next_page).to_be_disabled()


def test_revoke_requires_confirmation_and_current_revocation_returns_to_login(page, base_url):
    login(page, STUDENT)
    with page.expect_response(lambda response: response.url.endswith("/api/auth/sessions")):
        page.get_by_role("link", name="账号与安全").click()
    expect(page.locator("#session-list")).to_have_attribute("data-state", "ready")
    revoke = page.locator("[data-revoke-session]").first
    expect(revoke).to_be_visible()

    revoke.click()
    page.click('.decision-dialog [value=cancel]')
    expect(page.locator("#session-list")).to_have_attribute("data-state", "ready")

    current_revoke = page.locator("[data-revoke-session][data-current='true']")
    expect(current_revoke).to_have_count(1)
    with page.expect_response(lambda response: "/api/auth/sessions/" in response.url):
        current_revoke.click()
        page.click('.decision-dialog [value=accept]')
    expect(page).to_have_url(base_url + "/#/login")
    expect(page.get_by_role("alert")).to_contain_text("会话")



# Client checks load local assets through browser interception; no HTTP server,
# JVM, build or container is started, and every API stays inside the test context.
@pytest.fixture(scope="module")
def static_base_url():
    return "http://folio.test"


@pytest.fixture()
def client_page(browser, static_base_url):
    static = (Path(__file__).resolve().parents[1] / "src/main/resources/static").resolve()
    context = browser.new_context(viewport={"width": 1440, "height": 900})
    context.set_default_timeout(5_000)
    errors = []
    context.on("page", lambda page: page.on("pageerror", lambda error: errors.append(str(error))))

    def local_asset(route):
        url = urlsplit(route.request.url)
        asset = (static / (unquote(url.path).lstrip("/") or "index.html")).resolve()
        if url.netloc != urlsplit(static_base_url).netloc or not asset.is_relative_to(static) or not asset.is_file():
            route.fulfill(status=404, body="Unexpected test asset")
            return
        route.fulfill(path=str(asset), content_type=mimetypes.guess_type(str(asset))[0] or "application/octet-stream")

    context.route("**/*", local_asset)
    context.route("**/api/**", lambda route: route.fulfill(
        status=404, json={"error": "NOT_FOUND", "message": "Unexpected test API"}
    ))
    page = context.new_page()
    try:
        yield page
        assert not errors, errors
    finally:
        context.close()


def auth_options(**overrides):
    return dict(demoMode=True, selfRegistrationEnabled=True,
                minPasswordLength=15, maxPasswordLength=128, **overrides)


def mock_identity(page, role="TEACHER"):
    me = {
        "userId": "teacher-a" if role == "TEACHER" else "student-b",
        "role": role, "name": "教师甲" if role == "TEACHER" else "学生乙",
        "navigation": ([{"key": "courses", "label": "我的课程", "to": "/teacher/courses"},
                        {"key": "directory", "label": "班级与学生目录", "to": "/teacher/classes"}]
                       if role == "TEACHER" else
                       [{"key": "today", "label": "今日", "to": "/student/today"},
                        {"key": "courses", "label": "课程", "to": "/student/courses"},
                        {"key": "grades", "label": "成绩", "to": "/student/grades"},
                        {"key": "campus", "label": "服务", "to": "/campus/home"}]),
    }
    page.route("**/api/auth/login", lambda route: route.fulfill(
        json={"user": me,
              "redirectTo": "/teacher/dashboard" if role == "TEACHER" else "/student/grades"}))
    page.route("**/api/me", lambda route: route.fulfill(json=me, headers={"X-CSRF-Token": role + "-proof"}))
    page.route("**/api/campus/overview", lambda route: route.fulfill(json={"courses": [], "sessions": [], "notices": []}))
    page.route("**/api/campus/notices?size=1", lambda route: route.fulfill(json={"notices": [], "unread": 0}))
    page.route("**/api/teacher/gradebook", lambda route: route.fulfill(json={"groups": []}))
    page.route("**/api/auth/logout", lambda route: route.fulfill(json={"loggedOut": True}))
    page.route("**/api/auth/sessions", lambda route: route.fulfill(json={
        "items": [], "idleTimeoutMinutes": 30, "absoluteTimeoutMinutes": 480}))
    return me


@pytest.mark.parametrize("mode", ["production", "unavailable", "malformed", "unauthorized"])
def test_client_auth_options_fail_closed(client_page, static_base_url, mode):
    page = client_page
    def options(route):
        if mode == "production":
            route.fulfill(json={**auth_options(), "demoMode": False,
                                "selfRegistrationEnabled": False})
        elif mode == "unavailable":
            route.fulfill(status=503, json={"message": "Temporarily unavailable"})
        elif mode == "unauthorized":
            route.fulfill(status=401, json={"message": "No public options"})
        else:
            route.fulfill(json={"demoMode": "true", "selfRegistrationEnabled": True})
    page.route("**/api/auth/options", options)
    with page.expect_response(lambda response: response.url.endswith("/api/auth/options")):
        page.goto(static_base_url + "/#/login")
    expect(page.locator(".demo-roles")).not_to_be_visible()
    expect(page.locator('a[href="#/register"]')).not_to_be_visible()
    with page.expect_response(lambda response: response.url.endswith("/api/auth/options")):
        page.evaluate("location.hash = '#/register'")
    expect(page.locator("#register-form")).not_to_be_visible()
    expect(page.locator(".auth-inner")).to_contain_text("注册")


def test_client_registration_uses_server_code_point_limits(client_page, static_base_url):
    page = client_page
    page.route("**/api/auth/options", lambda route: route.fulfill(json=auth_options()))
    submissions = []
    page.route("**/api/auth/register", lambda route: (
        submissions.append(route.request.post_data_json),
        route.fulfill(status=400, json={"error": "NOT_IN_ROSTER", "message": "不在名册中"})
    ))
    page.goto(static_base_url + "/#/register")
    page.fill("#reg-sno", "20260001")
    page.fill("#reg-name", "学生甲")
    for password in ["x" * 14, "x" * 129, "🌿" * 14]:
        page.fill("#reg-pwd", password)
        page.fill("#reg-pwd2", password)
        page.click("#reg-btn")
        expect(page.locator("#reg-err")).to_contain_text("15")
    assert submissions == []
    for password in ["  🌿" + "x" * 12, "🌿" * 128]:
        page.fill("#reg-pwd", password)
        page.fill("#reg-pwd2", password)
        with page.expect_response(lambda response: response.url.endswith("/api/auth/register")):
            page.click("#reg-btn")
        expect(page.locator("#reg-err")).to_contain_text("不在名册")
        assert submissions[-1]["password"] == password


def test_client_navigation_preserves_business_contract_and_security_links(client_page, static_base_url):
    page = client_page
    me = mock_identity(page)
    page.route("**/api/auth/options", lambda route: route.fulfill(json=auth_options()))
    page.goto(static_base_url + "/#/login")
    login(page, TEACHER)
    assert page.evaluate("Store.me.navigation") == me["navigation"]
    assert page.locator(".rail [data-nav]").count() == 3
    expect(page.get_by_role("link", name="教学历史")).to_be_visible()
    page.get_by_role("link", name="账号与安全").click()
    expect(page.locator("#session-list")).to_have_attribute("data-state", "ready")
    expect(page.get_by_role("link", name="账号与安全")).to_have_attribute("aria-current", "page")
    page.evaluate("""() => {
        ws.courseId = 'private'; ws.data = {private:true}; ws.draft = {s:97};
        dir.classes = [{name:'private'}]; dir.q = 'private';
        stuCache = {me:{name:'private'}};
        const dialog = document.createElement('dialog'); app.append(dialog); dialog.showModal();
        resetClientSession(); go('#/login');
    }""")
    expect(page.locator("#login-form")).to_be_visible()
    assert page.evaluate("({token:Store.token, me:Store.me, ws:ws.data, draft:ws.draft, classes:dir.classes, q:dir.q, student:stuCache})") == {
        "token": None, "me": None, "ws": None, "draft": {}, "classes": [], "q": "", "student": None}
    expect(page.locator("dialog")).to_have_count(0)


def finish_deferred(page, index=0, payload=None, status=200):
    page.evaluate("""({index, payload, status}) => window.__deferred[index](
        new Response(JSON.stringify(payload), {status,
          headers:{'Content-Type':'application/json'}}))""",
        {"index": index, "payload": payload or {}, "status": status})
    # Flush response delivery and any queued render microtasks without sleeps.
    page.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")


def defer_fetch(page, fragment):
    page.evaluate("""fragment => {
        window.__nativeFetch = window.fetch;
        window.__deferred = [];
        window.__requests = [];
        window.fetch = (url, options) => {
          if (!String(url).includes(fragment)) return window.__nativeFetch(url, options);
          window.__requests.push([options.method, options.headers['X-CSRF-Token']]);
          return new Promise(resolve => window.__deferred.push(resolve));
        };
    }""", fragment)


@pytest.mark.parametrize("public_route", ["login", "register"])
@pytest.mark.parametrize("role", ["TEACHER", "STUDENT"])
def test_client_other_tab_login_preserves_shared_session(client_page, static_base_url, public_route, role):
    waiting = client_page
    signing_in = waiting.context.new_page()
    for tab in (waiting, signing_in):
        mock_identity(tab, role)
        tab.route("**/api/auth/options", lambda route: route.fulfill(json=auth_options()))
        if role == "STUDENT":
            tab.route("**/api/student/me", lambda route: route.fulfill(json={
                "studentId": "student-b", "name": "学生乙", "sno": "20260001", "classId": "class-b", "className": "测试班"}))
            tab.route("**/api/student/courses", lambda route: route.fulfill(json={"items": [], "total": 0, "passLine": 60}))
    waiting.goto(static_base_url + "/#/" + public_route)
    expect(waiting.locator("#login-form" if public_route == "login" else "#register-form")).to_be_visible()
    waiting.evaluate("""() => {
        window.__sessionEvents = [];
        sessionEvents.addEventListener('message', event => window.__sessionEvents.push(event.data));
    }""")
    signing_in.goto(static_base_url + "/#/login")
    account = TEACHER if role == "TEACHER" else STUDENT
    signing_in.fill("#loginName", account[0])
    signing_in.fill("#password", account[1])
    with signing_in.expect_response(lambda response: response.url.endswith("/api/auth/login")):
        signing_in.click("#login-btn")
    waiting.wait_for_function("window.__sessionEvents.includes('opened')")
    assert waiting.evaluate("window.__sessionEvents") == ["opened"]
    destination = "/#/teacher/dashboard" if role == "TEACHER" else "/#/student/grades"
    for tab in (waiting, signing_in):
        expect(tab).to_have_url(static_base_url + destination)
        if role == "STUDENT":
            expect(tab.locator(".results-list .study-kicker")).to_contain_text("20260001")
            expect(tab.locator(".results-list")).to_contain_text("还没有加入任何课程")
        expect(tab.locator(".userbar")).to_contain_text("教师甲" if role == "TEACHER" else "学生乙")
        assert tab.evaluate("Store.csrf") == role + "-proof"
        assert tab.evaluate("localStorage.getItem('sms.token')") is None
    signing_in.get_by_role("button", name="退出登录").click()
    for tab in (waiting, signing_in):
        expect(tab.locator("#login-form")).to_be_visible()
        assert tab.evaluate("Store.token") is None


@pytest.mark.parametrize("status", [200, 401, 503])
def test_client_logout_finishes_after_navigation(client_page, static_base_url, status):
    page = client_page
    mock_identity(page)
    page.goto(static_base_url + "/#/login")
    login(page, TEACHER)
    defer_fetch(page, "/api/auth/logout")
    page.get_by_role("button", name="退出登录").click()
    page.wait_for_function("window.__deferred.length === 1")
    page.get_by_role("link", name="账号与安全").click()
    expect(page.locator("#session-list")).to_have_attribute("data-state", "ready")
    finish_deferred(page, payload={"loggedOut": True}, status=status)
    expect(page.locator("#login-form")).to_be_visible()
    if status == 503:
        retry = page.get_by_role("button", name="重试退出")
        expect(retry).to_be_visible()
        page.fill("#loginName", "new-user")
        page.click("#login-btn")
        expect(page.locator("#login-err")).to_contain_text("口令不能为空")
        expect(retry).to_be_visible()
        retry.click()
        page.wait_for_function("window.__deferred.length === 2")
        assert page.evaluate("window.__requests") == [["POST", "TEACHER-proof"]] * 2
        expect(retry).to_be_disabled()
        expect(page.locator("#login-btn")).to_be_disabled()
        expect(page.locator("#loginName")).not_to_be_editable()
        expect(page.locator("#password")).not_to_be_editable()
        finish_deferred(page, index=1, payload={"loggedOut": True})
        expect(retry).to_have_count(0)
    assert page.evaluate("Store.token") is None
    assert page.evaluate("Store.me") is None


@pytest.mark.parametrize("status", [200, 401])
def test_client_old_logout_cannot_clear_later_login(client_page, static_base_url, status):
    page = client_page
    mock_identity(page)
    page.goto(static_base_url + "/#/login")
    login(page, TEACHER)
    defer_fetch(page, "/api/auth/logout")
    page.get_by_role("button", name="退出登录").click()
    page.wait_for_function("window.__deferred.length === 1")
    page.evaluate("go('#/login')")
    expect(page.locator("#login-form")).to_be_visible()
    mock_identity(page, "STUDENT")
    page.route("**/api/student/me", lambda route: route.fulfill(json={
        "studentId": "student-b", "name": "学生乙", "sno": "20260001", "classId": "class-b", "className": "测试班"}))
    page.route("**/api/student/courses", lambda route: route.fulfill(json={"items": [], "total": 0, "passLine": 60}))
    login(page, STUDENT)
    finish_deferred(page, payload={"loggedOut": True}, status=status)
    expect(page).to_have_url(static_base_url + "/#/student/grades")
    expect(page.locator(".userbar")).to_contain_text("学生乙")
    assert page.evaluate("Store.csrf") == "STUDENT-proof"


@pytest.mark.parametrize("status", [200, 401, 503])
def test_client_old_course_response_cannot_replace_new_route(client_page, static_base_url, status):
    page = client_page
    mock_identity(page)
    page.goto(static_base_url + "/#/login")
    login(page, TEACHER)
    defer_fetch(page, "/api/teacher/courses")
    page.get_by_role("button", name="我的课程", exact=True).click()
    page.wait_for_function("window.__deferred.length === 1")
    page.get_by_role("link", name="账号与安全").click()
    expect(page.locator("#session-list")).to_have_attribute("data-state", "ready")
    finish_deferred(page, payload={"items": [], "message": "旧页面响应"}, status=status)
    expect(page).to_have_url(static_base_url + "/#/account/security")
    expect(page.get_by_role("heading", name="账号与安全", exact=True)).to_be_visible()
    assert page.evaluate("Store.csrf") == "TEACHER-proof"


@pytest.mark.parametrize("status", [200, 401])
def test_client_old_login_response_cannot_overwrite_next_login(client_page, static_base_url, status):
    page = client_page
    mock_identity(page)
    page.goto(static_base_url + "/#/login")
    defer_fetch(page, "/api/auth/login")
    page.fill("#loginName", "old-user")
    page.fill("#password", "old-password")
    page.click("#login-btn")
    page.wait_for_function("window.__deferred.length === 1")
    page.evaluate("go('#/login')")
    page.fill("#loginName", "teacher01")
    page.fill("#password", "123456")
    page.click("#login-btn")
    page.wait_for_function("window.__deferred.length === 2")
    finish_deferred(page, index=1, payload={"user": {"role": "TEACHER"}})
    expect(page).to_have_url(static_base_url + "/#/teacher/dashboard")
    finish_deferred(page, index=0, payload={"user": {"role": "STUDENT"}}, status=status)
    assert page.evaluate("Store.csrf") == "TEACHER-proof"
    expect(page.locator(".userbar")).to_contain_text("教师甲")


def test_client_late_auth_options_cannot_open_new_registration(client_page, static_base_url):
    page = client_page
    mock_identity(page)
    page.goto(static_base_url + "/#/login")
    defer_fetch(page, "/api/auth/options")
    page.evaluate("go('#/login')")
    page.wait_for_function("window.__deferred.length === 1")
    login(page, TEACHER)
    finish_deferred(page, payload=auth_options())
    expect(page).to_have_url(static_base_url + "/#/teacher/dashboard")
    expect(page.locator(".demo-roles")).to_have_count(0)
    assert page.evaluate("Store.csrf") == "TEACHER-proof"


@pytest.mark.parametrize("status", [200, 401])
def test_client_old_security_response_cannot_expire_new_account(client_page, static_base_url, status):
    page = client_page
    mock_identity(page)
    page.goto(static_base_url + "/#/login")
    login(page, TEACHER)
    defer_fetch(page, "/api/auth/sessions")
    page.get_by_role("link", name="账号与安全").click()
    page.wait_for_function("window.__deferred.length === 1")
    page.get_by_role("button", name="退出登录").click()
    expect(page.locator("#login-form")).to_be_visible()
    me = mock_identity(page, "STUDENT")
    page.route("**/api/student/me", lambda route: route.fulfill(json={
        "studentId": "student-b", "name": "学生乙", "sno": "20260001", "classId": "class-b", "className": "测试班"}))
    page.route("**/api/student/courses", lambda route: route.fulfill(json={"items": [], "total": 0, "passLine": 60}))
    login(page, STUDENT)
    expect(page).to_have_url(static_base_url + "/#/student/grades")
    finish_deferred(page, payload={"items": []}, status=status)
    expect(page).to_have_url(static_base_url + "/#/student/grades")
    expect(page.locator(".userbar")).to_contain_text("学生乙")
    expect(page.get_by_role("link", name="教学历史")).to_have_count(0)
    assert page.evaluate("Store.csrf") == "STUDENT-proof"
    assert page.evaluate("Store.me.navigation") == me["navigation"]


def test_client_audit_routes_filters_and_error_retry(client_page, static_base_url):
    page = client_page
    mock_identity(page)
    page.route("**/api/teacher/courses", lambda route: route.fulfill(json={"items": [
        {"courseId": "crs_01", "code": "C001", "name": "测试课程"}]}))
    calls = []
    def audit(route):
        calls.append(route.request.url)
        route.fulfill(json={"items": [], "total": 0, "page": 1, "pageSize": 20})
    page.route("**/api/teacher/audit?*", audit)
    page.goto(static_base_url + "/#/login")
    login(page, TEACHER)
    page.evaluate("go('#/teacher/audit?courseId=crs_01')")
    expect(page.locator("#audit-results")).to_have_attribute("data-state", "ready")
    expect(page.locator("#audit-course")).to_have_value("crs_01")
    assert "courseId=crs_01" in calls[-1]
    page.select_option("#audit-action", "SCORE_CHANGED")
    page.fill("#audit-search", "张")
    page.get_by_role("button", name="应用筛选").click()
    expect(page.locator("#audit-results")).to_have_attribute("data-state", "ready")
    assert "action=SCORE_CHANGED" in calls[-1]
    assert "q=%E5%BC%A0" in calls[-1]
    page.route("**/api/teacher/audit?*", lambda route: route.fulfill(
        status=503, json={"message": "服务暂时不可用"}))
    page.get_by_role("button", name="应用筛选").click()
    expect(page.locator("#audit-results")).to_have_attribute("data-state", "error")
    page.route("**/api/teacher/audit?*", audit)
    page.locator("#retry-audit").click()
    expect(page.locator("#audit-results")).to_have_attribute("data-state", "ready")


def test_client_password_preserves_unicode_and_spaces_and_reauthenticates(client_page, static_base_url):
    page = client_page
    mock_identity(page)
    submitted = []
    page.route("**/api/auth/password", lambda route: (
        submitted.append(route.request.post_data_json),
        route.fulfill(json={"changed": True, "reauthenticate": True})
    ))
    page.goto(static_base_url + "/#/login")
    login(page, TEACHER)
    page.get_by_role("link", name="账号与安全").click()
    page.fill("#security-current-password", "  old password  ")
    for password in ["🌿" * 14, "x" * 129]:
        page.fill("#security-new-password", password)
        page.fill("#security-confirm-password", password)
        page.click("#security-password-submit")
        expect(page.locator("#security-password-error")).to_contain_text("15")
    assert submitted == []
    password = "  🌿" + "x" * 12 + " "
    page.fill("#security-new-password", password)
    page.fill("#security-confirm-password", password)
    page.click("#security-password-submit")
    expect(page).to_have_url(static_base_url + "/#/login")
    expect(page.locator("#login-err")).to_contain_text("口令已更新")
    assert submitted == [{"currentPassword": "  old password  ", "newPassword": password}]
    assert page.evaluate("Store.token") is None
    expect(page.locator("#password")).to_have_value("")
