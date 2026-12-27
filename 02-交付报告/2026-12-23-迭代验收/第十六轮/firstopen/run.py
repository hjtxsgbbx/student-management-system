"""Run from backend with a new output folder and the verified release JAR."""
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
from importlib.metadata import version
import json
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from urllib.parse import urlsplit
from zipfile import ZipFile

from playwright.sync_api import sync_playwright, expect, TimeoutError as BrowserTimeout

sys.path.insert(0, str(Path("tools").resolve()))
import board_studio_ui_test as fixture
from local_test_server import test_server, assert_runtime_fixture_free, FIXTURE

JAR = "f3b298fa8dff7dab45386e862c15c90745b4a7a83791b150dd950795e91e6cbd"
LIMIT = 2500
API = {"/api/me": "identity", "/api/teacher/gradebook": "grades", "/api/campus/overview": "schedule"}
READY = '#board-data:not([aria-busy="true"]) #metric-recorded'
CLOCK = perf_counter_ns()


def us():
    return (perf_counter_ns() - CLOCK) // 1000


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def extract(jar, dest):
    prefix = "BOOT-INF/classes/static/"
    with ZipFile(jar) as z:
        for entry in z.namelist():
            if entry.startswith(prefix) and not entry.endswith("/"):
                path = (dest / entry[len(prefix):]).resolve()
                if not path.is_relative_to(dest):
                    raise ValueError("invalid asset name")
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(z.read(entry))
    fixture.STATIC = dest


@contextmanager
def simulated(browser):
    instance = fixture.board_page.__wrapped__(browser)
    page = next(instance)
    page.board_data["groups"] = []
    try:
        yield page
        next(instance, None)  # run the fixture's own postconditions
    finally:
        instance.close()


def observe(page, origin, row):
    mocked = row["mode"] == "mock"
    row.update(errors=0, external=0, requests=0, failed=0, api=[], responses=[])
    responses = {}

    def requested(request):
        row["requests"] += 1
        if not request.url.startswith(origin + "/"):
            row["external"] += 1
        path = urlsplit(request.url).path
        if path.startswith("/api/"):
            row["api"].append([API.get(path, "other"), request.method, us()])

    def received(response):
        path = urlsplit(response.url).path
        if response.status >= 400:
            row["failed"] += 1
        if path in API:
            name = API[path]
            row["responses"].append([name, response.status, us()])
            responses[name] = response

    page.on("request", requested)
    page.on("response", received)
    page.on("pageerror", lambda _: row.update(errors=row["errors"] + 1))
    page.on("requestfailed", lambda _: row.update(failed=row["failed"] + 1))
    page.set_default_timeout(LIMIT)
    row["stage"] = "goto"
    row["start"] = us()
    try:
        doc = page.goto(origin + "/#/teacher/dashboard", wait_until="load", timeout=LIMIT)
    except BrowserTimeout:
        row["timeout"] = us()
        return
    row["load"] = us()
    row["document"] = doc.status
    row["stage"] = "visible"
    page.locator(READY).wait_for(state="visible")
    row["visible"] = us()
    row["stage"] = "content"
    row["dashboard"] = page.url == origin + "/#/teacher/dashboard"
    row["progressOK"] = page.locator("#metric-recorded").inner_text().strip() == ("0 / 0" if mocked else "12 / 15")
    row["queue"] = page.locator("#queue a").count()
    row["resources"] = page.evaluate("""() => {
      const r = performance.getEntriesByType('resource').filter(e => ['script','link'].includes(e.initiatorType));
      return [r.length, r.filter(e => e.transferSize > 0).length]
    }""")
    for path, name in API.items():
        if name not in responses:
            page.wait_for_event("response", predicate=lambda r: r.url == origin + path)
    row["teacher"] = responses["identity"].json().get("role") == "TEACHER"
    row["groups"] = len(responses["grades"].json()["groups"])
    row["schedule"] = isinstance(responses["schedule"].json()["sessions"], list)
    if mocked:
        row["stage"] = "refresh"
        expect(page.get_by_text("还没有任教课程", exact=True)).to_be_visible()
        expect(page.locator("#board-export")).to_be_disabled()
        page.board_data["groups"] = [dict(fixture.ROWS[4])]
        page.locator("#board-refresh").click()
        expect(page.locator("#metric-recorded")).to_have_text("1 / 1")
        expect(page.locator("#distribution")).to_contain_text("0.0")
        row["refreshed"] = True
    row["stage"] = "finished"


def capture(browser, base, out, report, mode, pair, phase, context=None):
    row = dict(mode=mode, pair=pair, phase=phase, stage="page")
    report["rows"].append(row)
    mock = mode == "mock"
    if mock:
        before = fixture.static_asset.cache_info()
    try:
        with simulated(browser) if mock else context.new_page() as page:
            observe(page, base, row)
    except Exception as exc:
        row["error"] = type(exc).__name__
    if mock:
        after = fixture.static_asset.cache_info()
        row["cache"] = [before.currsize, after.misses-before.misses, after.hits-before.hits]
    row["end"] = us()
    temp = out / "partial.json"
    temp.write_text(json.dumps(report, indent=2) + "\n", encoding="utf8")
    temp.replace(out / "results.json")
    print(mode, pair, phase, row["stage"], row.get("error", ""), flush=True)


def main():
    source = Path(sys.argv[2]).resolve()
    if digest(source) != JAR:
        raise SystemExit("Unexpected release SHA256")
    out = Path(sys.argv[1]).resolve()
    out.mkdir(parents=True, exist_ok=False)
    report = dict(utc=datetime.now(timezone.utc).isoformat(), jar=JAR, run=digest(Path(__file__)),
                  fixture=digest(Path(fixture.__file__)), server=digest(Path("tools/local_test_server.py")),
                  sql=digest(FIXTURE), python=sys.version.split()[0], playwright=version("playwright"),
                  pytest=version("pytest"), channel="chromium", timeoutMs=LIMIT, rows=[])
    with TemporaryDirectory(dir=out) as scratch:
        os.environ.update(TEMP=scratch, TMP=scratch, TMPDIR=scratch)
        jar = Path(scratch) / source.name
        shutil.copyfile(source, jar)
        if digest(jar) != JAR:
            raise SystemExit("Release copy changed")
        assert_runtime_fixture_free(jar)
        extract(jar, Path(scratch) / "static")
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chromium", headless=True)
            report["browser"] = browser.version
            for pair in range(1, 4):
                fixture.static_asset.cache_clear()
                for phase in ["first", "repeat"]:
                    capture(browser, fixture.ORIGIN, out, report, "mock", pair, phase)
            account = json.loads(Path("src/test/resources/demo/demo-accounts.json").read_text("utf8"))
            with test_server(jar=jar, verification_fixture=True) as base:
                for pair in range(1, 4):
                    with browser.new_context(viewport={"width": 1440, "height": 1000},
                                             reduced_motion="reduce") as context:
                        login = context.request.post(base + "/api/auth/login", max_redirects=0,
                            headers={"X-SMS-Client": "browser"},
                            data={"loginName": account["teacher"], "password": account["password"]})
                        if login.status != 200:
                            raise SystemExit("Teaching login failed")
                        login.dispose()
                        for phase in ["first", "repeat"]:
                            capture(browser, base, out, report, "live", pair, phase, context)
            browser.close()
    if any(r["stage"] != "finished" or "error" in r for r in report["rows"]):
        raise SystemExit("Incomplete page(s) retained")


if __name__ == "__main__":
    main()
