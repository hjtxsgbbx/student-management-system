"""Capture only status codes, allowlisted UI evidence and counts from the local fixture."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path("tools").resolve()))
from local_test_server import FIXTURE, assert_runtime_fixture_free, test_server
from playwright.sync_api import sync_playwright

OUT = Path(__file__).resolve().parent
PACKAGE = "f3b298fa8dff7dab45386e862c15c90745b4a7a83791b150dd950795e91e6cbd"
FIXTURE_SHA = "077c9cbbb50b955ff35a53e11c7984a8236797f29d756623b3992cb2a6d09880"
LOGIN = "/api/auth/login"
ME = "/api/me"
API = {LOGIN, ME, "/api/auth/options", "/api/teacher/gradebook", "/api/campus/overview", "/api/live"}
NOTICE = "登录已过期，请重新登录"

WATCH = """() => {
    const business = '.shell,.rail,#queue,.course-card,#student-list,.score-table,.student-courses,table,dialog';
    const counts = {businessMounts:0, readingMounts:0, hashChanges:0};
    const observe = new MutationObserver(changes => {
        for (const change of changes) for (const node of change.addedNodes) {
            if (node.nodeType !== 1) continue;
            if (node.matches(business) || node.querySelector(business)) counts.businessMounts++;
            const loading = '.auth-sub[role=status]';
            if (node.matches(loading) || node.querySelector(loading)) counts.readingMounts++;
        }
    });
    observe.observe(document.body, {childList:true,subtree:true});
    const changed = () => counts.hashChanges++;
    addEventListener('hashchange', changed);
    window.finishWatch = () => {
        observe.disconnect();
        removeEventListener('hashchange', changed);
        const alert = document.querySelector('#login-err');
        const rect = alert?.getBoundingClientRect();
        return {...counts, businessRemaining:document.querySelectorAll(business).length,
            alertInViewport:!!rect && rect.width>0 && rect.height>0 && rect.top>=0 &&
                rect.bottom<=innerHeight && rect.left>=0 && rect.right<=innerWidth,
            overflow:document.documentElement.scrollWidth-innerWidth};
    };
}"""


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def location(page):
    route = urlsplit(page.url).fragment
    return route if route in ("/login", "/teacher/dashboard") else "other"


def exercise(browser, base, width, height, result):
    page = browser.new_page(viewport={"width": width, "height": height},
                            reduced_motion="reduce", service_workers="block")
    page.set_default_timeout(12000)
    phase = "start"
    result.update(width=width, height=height, events=[], simulated=0, blocked=0, pageErrors=0)

    def event(request, status=None):
        path = urlsplit(request.url).path
        if path.startswith("/api/"):
            item = [phase, request.method, path if path in API else "other"]
            result["events"].append(item + ([] if status is None else [status]))

    def route(handler):
        request = handler.request
        if not request.url.startswith(base + "/"):
            result["blocked"] += 1
            return handler.abort()
        if (phase == "first" and request.method == "GET" and urlsplit(request.url).path == ME
                and result["simulated"] == 0 and ["first", "POST", LOGIN, 200] in result["events"]):
            result["simulated"] += 1
            return handler.fulfill(status=401, body="")
        return handler.continue_()

    def page_error(_):
        result["pageErrors"] += 1

    try:
        page.route("**/*", route)
        page.on("request", event)
        page.on("response", lambda response: event(response.request, response.status))
        page.on("pageerror", page_error)
        page.goto(base + "/#/login")
        page.click("#fill-teacher")
        result["start"] = location(page)
        page.evaluate(WATCH)
        phase = "first"
        page.click("#login-btn")
        page.locator("#login-err[role=alert]").wait_for()
        page.locator("#fill-teacher").wait_for()
        page.evaluate("document.fonts.ready")
        page.wait_for_timeout(500)
        notice = page.locator("#login-err")
        returned = result["returned"] = dict(
            page.evaluate("window.finishWatch()"), route=location(page),
            form=page.locator("#login-form").is_visible(),
            ready=page.locator("#login-btn").is_enabled(),
            message=NOTICE if notice.inner_text().strip() == NOTICE else "other")
        if returned["message"] == NOTICE and returned["businessRemaining"] == 0:
            path = OUT / f"notice-{width}.png"
            notice.screenshot(path=path, animations="disabled")
            returned["imageSha256"] = digest(path)
        phase = "retry"
        page.click("#fill-teacher")
        page.click("#login-btn")
        page.locator("#queue li").first.wait_for()
        result["recovered"] = dict(route=location(page), groups=page.locator("#queue li").count(),
                                   rail=page.locator(".rail").is_visible(),
                                   formRemaining=page.locator("#login-form,#login-err").count())
    except Exception as exc:
        result["failure"] = [phase, type(exc).__name__]
    finally:
        page.close()


def main(source):
    if any(OUT.glob("notice-*.png")) or (OUT / "results.json").exists():
        raise FileExistsError("Copy run.py and verify.py into an empty output directory")
    assert_runtime_fixture_free(source)
    if digest(source) != PACKAGE or digest(FIXTURE) != FIXTURE_SHA:
        raise ValueError("Unexpected package or teaching fixture")
    data = dict(jar=PACKAGE, fixture=FIXTURE_SHA, cases=[])
    with TemporaryDirectory(dir=OUT) as tmp:
        os.environ["TMP"] = os.environ["TEMP"] = tmp
        jar = Path(tmp) / "app.jar"
        shutil.copyfile(source, jar)
        if digest(jar) != PACKAGE:
            raise ValueError("Copy mismatch")
        with test_server(jar=jar, verification_fixture=True) as base, sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", headless=True)
            data["edge"] = browser.version
            for width, height in [(1440, 900), (320, 800)]:
                result = {}
                data["cases"].append(result)
                exercise(browser, base, width, height, result)
                print(width, result.get("failure", "captured"), flush=True)
            browser.close()
    data["sourceUnchanged"] = digest(source) == PACKAGE and digest(FIXTURE) == FIXTURE_SHA
    with (OUT / "results.json").open("x", encoding="utf8") as output:
        json.dump(data, output, ensure_ascii=False, indent=2)
        output.write("\n")
    return int(any("failure" in case for case in data["cases"]))


if __name__ == "__main__":
    default = "target/assessment/r16release/student-management-system-1.0.0.jar"
    sys.exit(main(Path(sys.argv[1] if len(sys.argv) > 1 else default).resolve()))
