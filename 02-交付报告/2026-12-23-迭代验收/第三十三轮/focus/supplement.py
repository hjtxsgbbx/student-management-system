"""Exercise late and incomplete responses on the same student route, using a new H2 instance."""
from datetime import datetime, timezone
import importlib.metadata
import json
from pathlib import Path
from shutil import copyfile
import sys
from tempfile import TemporaryDirectory
import traceback

sys.dont_write_bytecode = True
from collect import (ACTIVE, COURSES, HERE, ME, ROWS, STUDENT, Visit, digest, expect, fail,
                     server, sync_playwright)

INVALID = {ME: "个人资料不完整，请重试。", COURSES: "课程数据不完整，请重试。"}


def late(visit, destination):
    page, held = visit.page, []
    # Record the application's own pending count. Do not replace its fetch or session code.
    monitor = page.evaluate_handle("""() => {
        const state = {pending:null};
        const listen = event => { state.pending = event.detail.pending; };
        document.addEventListener("folio:requests", listen);
        state.stop = () => document.removeEventListener("folio:requests", listen);
        return state;
    }""")
    # Keep routing installed until release. If both rules expire together, Edge
    # can resume the held GET while Playwright disables request interception.
    def hold_first(route):
        if not held:
            held.append(route)
        else:
            route.continue_()

    page.route("**" + ME, hold_first)
    page.route("**" + COURSES, fail, times=1)
    with page.expect_request("**" + ME) as started, page.expect_response("**" + COURSES):
        page.locator("#refresh-grades").click()
    error = visit.error(COURSES)
    old = started.value
    assert old.method == "GET" and len(held) == 1 and held[0].request is old
    key = visit.enter()
    with page.expect_response("**" + ME) as fresh:
        page.keyboard.press("Enter")
    retry = visit.success()
    assert fresh.value.request is not old
    page.wait_for_function("s => s.pending === 1", arg=monitor)
    before = monitor.evaluate("s => s.pending")
    title = page.locator(".study-title h1").element_handle()
    table = page.locator(".student-courses").element_handle()
    original = page.locator(ROWS).all_inner_texts()
    # A 401 from the successful retry or a cancelled first request must not qualify.
    with page.expect_response(lambda res: res.request is old) as received, \
            page.expect_request_finished(lambda req: req is old) as finished:
        held[0].fulfill(status=401, json={"message": "迟到的身份响应"})
    response = received.value
    assert response.status == 401 and response.finished() is None
    page.unroute("**" + ME, hold_first)
    page.wait_for_function("s => s.pending === 0", arg=monitor)
    after = monitor.evaluate("s => { s.stop(); return s.pending; }")
    monitor.dispose()
    # Read the authenticated profile separately from the two catalog requests.
    session = page.evaluate("""async () => {
        const res = await fetch('/api/me', {credentials:'same-origin', headers:{'X-SMS-Client':'browser'}});
        return {status:res.status, student:res.ok && (await res.json()).role === 'STUDENT'};
    }""")
    outcome = visit.stage()
    outcome.update(
        heldRequest=held[0].request is old, differentRetry=fresh.value.request is not old,
        responseMatches=response.request is old, finished=finished.value is old,
        receivedBody=response.json() == {"message": "迟到的身份响应"},
        pending=[before, after], session=session,
        logoutVisible=page.locator("[data-logout]").is_visible(),
        loginVisible=page.locator("#login-btn").is_visible(),
        focus=page.evaluate(ACTIVE),
        sameFocus=title.evaluate("el => el.isConnected && document.activeElement === el"),
        sameTable=table.evaluate("el => el.isConnected && el === document.querySelector('.student-courses')"),
        sameRows=original == page.locator(ROWS).all_inner_texts(),
        rows=page.locator(ROWS).count(),
        errors=page.locator(".study-error,#retry-stu").count(),
    )
    return dict(destination=destination, error=error, key=key, retry=retry, late=outcome)


def incomplete(visit, destination, path, status):
    page = visit.page

    def substitute(route):
        if status == 204:
            route.fulfill(status=204)
        else:
            route.fulfill(status=200, content_type="application/json", body="{}")

    page.route("**" + path, substitute, times=1)
    with page.expect_response("**" + ME) as identity, page.expect_response("**" + COURSES) as courses:
        page.locator("#refresh-grades").click()
    response = (identity if path == ME else courses).value
    assert response.status == status and response.finished() is None
    if status == 200:
        assert response.json() == {}
    error = visit.error(path)
    alert = page.locator("#student-load-error")
    expect(alert).to_have_text(INVALID[path])
    error["message"] = alert.inner_text().strip() == INVALID[path]
    if (path, status) in ((ME, 204), (COURSES, 200)):
        visit.shot(f"{destination}-{path.split('/')[-1]}-{status}")
    key = visit.enter()
    page.keyboard.press("Enter")
    return dict(destination=destination, fault=path, status=status, emptyObject=status == 200,
                error=error, key=key, retry=visit.success())


def exercise(browser, base, folder, width):
    visit = Visit(browser, base, width, folder, True)
    delayed, malformed = [], []
    page = visit.page
    for destination in ("grades", "courses"):
        if destination == "courses":
            page.locator('.rail a[href="#/student/courses"]').click()
            expect(page.locator(".reading-desk .student-courses tbody tr:visible")).to_have_count(4)
            courses = visit.stage()
        delayed.append(late(visit, destination))
        for path in (ME, COURSES):
            for status in (204, 200):
                malformed.append(incomplete(visit, destination, path, status))
    page.close()
    print("Captured supplemental tests", width, len(delayed), len(malformed), flush=True)
    return dict(width=width, landing=visit.landing, courses=courses, delayed=delayed,
                incomplete=malformed, errors=len(visit.errors), photos=visit.photos)


def main(jar, target):
    build = json.loads((HERE.parent / "rebuild.json").read_text("utf8"))["jarSha256"]
    assert digest(jar) == build and not target.exists()
    server.assert_runtime_fixture_free(jar)
    fixture = digest(server.FIXTURE)
    with TemporaryDirectory(dir=target.parent) as temp:
        folder = Path(temp) / "observation"
        folder.mkdir()
        local = Path(temp) / "app.jar"
        copyfile(jar, local)
        assert digest(local) == build
        with server.test_server(jar=local, verification_fixture=True) as base, sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge")
            data = dict(version="extra", jar=build, script=digest(Path(__file__)),
                        collector=digest(HERE / "collect.py"), fixture=fixture,
                        browser=browser.version, db="H2", engine="msedge", utc=datetime.now(timezone.utc).isoformat(),
                        playwright=importlib.metadata.version("playwright"),
                        visits=[exercise(browser, base, folder, w) for w in (320, 1280)])
            browser.close()
        assert digest(jar) == build and digest(server.FIXTURE) == fixture
        raw = json.dumps(data, ensure_ascii=False, indent=2)
        assert all(value not in raw for value in [*STUDENT, "Authorization", "127.0.0.1"])
        (folder / "evidence.json").write_text(raw + "\n", encoding="utf8", newline="\n")
        folder.rename(target)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 3:
        raise SystemExit("Supply JAR NEW_DIRECTORY without -O")
    try:
        main(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
    except Exception as exc:
        print(type(exc).__name__, [(Path(f.filename).name, f.name, f.lineno)
                                   for f in traceback.extract_tb(exc.__traceback__)
                                   if Path(f.filename).resolve().parent == HERE])
        sys.exit(1)

