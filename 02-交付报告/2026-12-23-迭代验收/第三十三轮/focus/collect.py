"""Keyboard recovery in Edge against the requested JAR and an isolated H2 fixture."""
from datetime import datetime, timezone
from hashlib import sha256
import importlib.metadata
import json
import os
from pathlib import Path
from shutil import copyfile
import sys
from tempfile import TemporaryDirectory
import traceback
from urllib.parse import urlsplit

sys.dont_write_bytecode = True
for key in list(os.environ):
    if key.upper() not in {"SYSTEMROOT", "WINDIR", "COMSPEC", "PATH", "PATHEXT", "TEMP", "TMP",
                           "USERPROFILE", "LOCALAPPDATA", "JAVA_HOME", "SYSTEMDRIVE", "PROGRAMDATA",
                           "APPDATA", "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMW6432"}:
        del os.environ[key]
sys.path.insert(0, str(Path("tools").resolve()))
from enterprise_ui_test import STUDENT, login
import local_test_server as server
from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
MARKER = "重试前样本"
ME, COURSES = "/api/student/me", "/api/student/courses"
FAULTS = {ME: "身份暂不可用，请稍后重试。", COURSES: "课程暂不可用，请稍后重试。"}
ROWS = ".student-courses tbody tr:visible"
RETRY = "#retry-stu"
NAV = '.rail a[href="#/student/today"]'
ACTIVE = """() => {
    const el = document.activeElement;
    for (const [label, selector] of Object.entries({
      error: '.study-error h1', result: '.study-title h1', retry: '#retry-stu',
      skip: '.skip-link', today: '.rail a[href="#/student/today"]',
      rail: '.rail a', body: 'body', main: 'main'
    })) if (el.matches(selector)) return label;
    return 'other';
}"""


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def mark(intercept):
    original = intercept.fetch()
    assert original.status == 200
    data = original.json()
    data["items"][0]["name"] = MARKER
    intercept.fulfill(response=original, json=data)


def fail(intercept):
    path = urlsplit(intercept.request.url).path
    intercept.fulfill(status=503, json={"message": FAULTS[path]})


def tab_to(page, target):
    path = []
    for _ in range(20):
        page.keyboard.press("Tab")
        path.append(page.evaluate(ACTIVE))
        if path[-1] == target:
            return path
    raise ValueError("Keyboard destination unreachable")


class Visit:
    def __init__(self, browser, base, width, folder, fixed):
        self.page = page = browser.new_page(viewport={"width": width, "height": 920}, locale="zh-CN")
        page.set_default_timeout(15000)
        self.width, self.folder, self.fixed = width, folder, fixed
        self.sent, self.responses, self.errors, self.photos = [], [], [], {}
        page.on("pageerror", lambda _: self.errors.append(1))
        page.goto(base + "/#/login")
        page.on("request", self.request)
        page.on("response", self.response)
        with page.expect_response("**/api/me") as profile:
            login(page, STUDENT)
        assert profile.value.status == 200 and profile.value.json()["role"] == "STUDENT"
        expect(page.locator(ROWS)).to_have_count(4)
        self.items = next(r.json()["items"] for path, r in self.responses if path == COURSES)
        self.landing = self.stage()

    def request(self, req):
        path = urlsplit(req.url).path
        if req.method == "GET" and path in FAULTS:
            self.sent.append(path)

    def response(self, res):
        path = urlsplit(res.url).path
        if res.request.method == "GET" and path in FAULTS:
            self.responses.append((path, res))

    def stage(self):
        view = self.page.evaluate("""() => ({
            route:location.hash.slice(1), width:innerWidth, scrollWidth:document.documentElement.scrollWidth,
            active:document.querySelector('.rail [aria-current=page]')?.getAttribute('href')?.slice(1)
        })""")
        result = dict(view=view, sent=sorted(self.sent),
                      received=sorted([path, res.status] for path, res in self.responses),
                      stale=self.page.locator(ROWS).filter(has_text=MARKER).count())
        self.sent.clear()
        self.responses.clear()
        return result

    def shot(self, name):
        target = self.folder / f"{self.width}-{name}.png"
        masks = [self.page.locator(".userbar:visible"), self.page.locator(".study-kicker:visible")]
        self.page.screenshot(path=target, animations="disabled", mask=masks, mask_color="#d5d5d5")
        self.photos[name] = digest(target)

    def error(self, fault):
        page = self.page
        retry = page.locator(RETRY)
        expect(retry).to_be_visible()
        expect(retry).to_be_enabled()
        expect(retry).to_have_accessible_name("重试")
        header = page.locator(".study-error h1" if self.fixed else ".empty h4")
        expect(header).to_be_visible()
        alert = page.locator("#student-load-error")
        if self.fixed:
            expect(alert).to_be_visible()
            expect(retry).to_have_accessible_description(alert.inner_text().strip().replace("\n", " "))
        result = self.stage()
        result.update(
            focus=page.evaluate(ACTIVE), title=header.inner_text(), tabIndex=header.get_attribute("tabindex"),
            h1=page.get_by_role("heading", level=1).count(),
            alerts=page.get_by_role("alert").and_(alert).count(),
            message=FAULTS[fault] in page.locator(".body-inner").inner_text(),
            description=retry.get_attribute("aria-describedby"),
            rows=page.locator(ROWS).count(),
            button=retry.evaluate("""el => {
                const {x,y,right,bottom,width,height}=el.getBoundingClientRect();
                return {width,height,inView:x>=0 && y>=0 && right<=innerWidth && bottom<=innerHeight};
            }"""),
        )
        return result

    def success(self):
        page = self.page
        rows = page.locator(ROWS)
        expect(rows).to_have_count(4)
        header = page.locator(".study-title h1")
        expect(header).to_be_visible()
        identity = next(r.json() for path, r in self.responses if path == ME)
        items = next(r.json()["items"] for path, r in self.responses if path == COURSES)
        assert items == self.items
        heading = page.locator(".study-kicker").inner_text()
        observed = []
        for item in items:
            row = rows.filter(has_text=item["code"])
            expect(row.locator("b")).to_have_text(item["name"])
            score = row.locator(".result-number").inner_text().strip()
            status = row.locator(".chip").inner_text().strip()
            assert score == ("—" if item["score"] is None else f'{item["score"]:.1f}')
            assert status == item["statusLabel"]
            observed.append([item["code"], score, status])
        result = self.stage()
        grades = result["view"]["route"] == "/student/grades"
        result.update(
            focus=page.evaluate(ACTIVE), title=header.inner_text(), rows=observed,
            titleVisible=header.evaluate("""el => {
                const b = el.getBoundingClientRect();
                const top = document.querySelector('.scholar-head').getBoundingClientRect().bottom;
                return b.top>=top && b.bottom<=innerHeight && b.left>=0 && b.right<=innerWidth;
            }"""),
            identity=all(identity[k] and identity[k] in heading for k in ("name", "className", "sno")) if grades else None,
            remaining=page.locator("#student-load-error,#retry-stu,.study-error").count(),
        )
        return result

    def enter(self):
        tabs = tab_to(self.page, "retry")
        retry = self.page.locator(RETRY)
        expect(retry).to_be_focused()
        return dict(tabs=tabs, visible=retry.evaluate("el => el.matches(':focus-visible')"))

    def case(self, destination, fault):
        page = self.page
        page.route("**"+COURSES, mark, times=1)
        page.locator("#refresh-grades").click()
        expect(page.locator(ROWS).filter(has_text=MARKER)).to_have_count(1)
        result = dict(destination=destination, fault=fault, marked=self.stage())
        page.route("**"+fault, fail, times=1)
        with page.expect_response("**"+ME), page.expect_response("**"+COURSES):
            page.locator(f'.rail a[href="#/student/{destination}"]').click()
        result["error"] = self.error(fault)
        self.shot(f"{destination}-{fault.split('/')[-1]}-error")
        result["key"] = self.enter()
        if fault == COURSES and self.fixed:
            self.shot(destination+"-tab")
        page.keyboard.press("Enter")
        result["retry"] = self.success()
        if fault == COURSES and self.fixed:
            self.shot(destination+"-result")
        return result

    def pause(self, failure):
        # Hold one real browser request while the user tabs to a navigation link.
        page, held = self.page, []
        page.route("**"+ME, lambda route: held.append(route), times=1)
        key = self.enter()
        with page.expect_response("**"+COURSES):
            page.keyboard.press("Enter")
        expect(page.locator(".sk-row").first).to_be_visible()
        navigation = tab_to(page, "today")
        expect(page.locator(NAV)).to_be_focused()
        assert len(held) == 1
        with page.expect_response("**"+ME):
            if failure:
                fail(held[0])
            else:
                held[0].continue_()
        outcome = self.error(ME) if failure else self.success()
        return dict(key=key, navigation=navigation, outcome=outcome)

    def repeated(self, destination):
        page = self.page
        page.route("**"+ME, fail, times=1)
        with page.expect_response("**"+COURSES):
            page.locator("#refresh-grades").click()
        first = self.error(ME)
        page.route("**"+COURSES, fail, times=1)
        key = self.enter()
        with page.expect_response("**"+ME):
            page.keyboard.press("Enter")
        again = self.error(COURSES)
        return dict(destination=destination, first=first, key=key, again=again,
                    delayedError=self.pause(True), delayedSuccess=self.pause(False))

    def collect(self):
        cases, repeated = [], []
        for fault in FAULTS:
            for destination in ("courses", "grades"):
                cases.append(self.case(destination, fault))
                if self.fixed and fault == COURSES:
                    repeated.append(self.repeated(destination))
        self.page.close()
        print("Captured", self.width, len(cases), len(repeated), flush=True)
        return dict(width=self.width, landing=self.landing, cases=cases, repeated=repeated,
                    errors=len(self.errors), photos=self.photos)


def main(version, jar, target):
    assert version in ("before", "after") and not target.exists()
    source = HERE.parents[1] / "第三十二轮" if version == "before" else HERE.parent
    build = json.loads((source / "rebuild.json").read_text("utf8"))["jarSha256"]
    assert digest(jar) == build
    server.assert_runtime_fixture_free(jar)
    fixture = digest(server.FIXTURE)
    with TemporaryDirectory(dir=target.parent) as temp:
        folder = Path(temp) / "observation"
        folder.mkdir()
        # local_test_server writes its ephemeral log next to the JAR.
        local = Path(temp) / "app.jar"
        copyfile(jar, local)
        assert digest(local) == build
        with server.test_server(jar=local, verification_fixture=True) as base, sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge")
            data = dict(version=version, jar=build, script=digest(Path(__file__)), fixture=fixture,
                        browser=browser.version, db="H2", engine="msedge", utc=datetime.now(timezone.utc).isoformat(),
                        playwright=importlib.metadata.version("playwright"),
                        visits=[Visit(browser, base, w, folder, version == "after").collect() for w in (320, 1280)])
            browser.close()
        assert digest(jar) == build and digest(server.FIXTURE) == fixture
        raw = json.dumps(data, ensure_ascii=False, indent=2)
        assert all(value not in raw for value in [*STUDENT, "Authorization", "127.0.0.1"])
        (folder / "evidence.json").write_text(raw+"\n", encoding="utf8", newline="\n")
        folder.rename(target)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 4:
        raise SystemExit("Supply before|after JAR NEW_DIRECTORY without -O")
    try:
        main(sys.argv[1], Path(sys.argv[2]).resolve(), Path(sys.argv[3]).resolve())
    except Exception as exc:
        print(type(exc).__name__, [(f.name, f.lineno) for f in traceback.extract_tb(exc.__traceback__)
                                   if Path(f.filename).resolve() == Path(__file__).resolve()])
        sys.exit(1)

