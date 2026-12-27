"""Observe only loopback teaching data. Replace one response per case in Edge."""
from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256
from importlib.metadata import version as package_version
import json
import os
from pathlib import Path
from shutil import copyfile
import sys
from tempfile import TemporaryDirectory
import traceback

sys.dont_write_bytecode = True
sys.modules["_wmi"] = None
for key in list(os.environ):
    if key.upper() not in {"SYSTEMROOT", "WINDIR", "COMSPEC", "PATH", "PATHEXT", "TEMP", "TMP",
                           "USERPROFILE", "LOCALAPPDATA", "JAVA_HOME", "SYSTEMDRIVE", "PROGRAMDATA",
                           "APPDATA", "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMW6432"}:
        del os.environ[key]
sys.path.insert(0, str(Path("tools").resolve()))
from enterprise_ui_test import STUDENT, login
import local_test_server as server
from playwright.sync_api import expect, sync_playwright

COURSES, IDENTITY = "/api/student/courses", "/api/student/me"
DANGER = ("emptySubset", "passedSubset", "missingTotal", "missingPassLine", "filterOnly", "matchedOnly")
CONTROLS = ("empty", "full91")
TRACE = """(() => {
    const name = el => {
        if (el.matches('.study-error h1')) return 'error';
        if (el.matches('.study-title h1')) return 'title';
        if (el.matches('#retry-stu,#refresh-grades')) return el.id;
        return el.tagName.toLowerCase();
    };
    const log = window.__subset35 = {pending:null, focus:()=>name(document.activeElement), events:[]};
    document.addEventListener('focusin', e => log.events.push(name(e.target)), true);
    document.addEventListener('folio:requests', e => log.pending=e.detail.pending);
})();"""
OBSERVE = """() => {
    const trace=window.__subset35, all=q=>[...document.querySelectorAll(q)];
    const texts=q=>all(q).map(n=>n.textContent.trim());
    const one=q=>document.querySelector(q)?.textContent.trim() ?? null;
    const shown=n=>n.getClientRects().length>0;
    return {
        route:location.hash, width:innerWidth, scrollWidth:document.documentElement.scrollWidth,
        pending:trace.pending, loading:all('.sk-row').length,
        title:one('.study-error h1,.study-title h1'), focus:trace.focus(), events:trace.events.splice(0),
        alerts:texts('#student-load-error[role=alert]'), retries:all('#retry-stu').filter(shown).length,
        count:one('#student-match-count'), tables:all('.student-courses').length,
        empty:document.querySelector('.study-index')?.innerText.includes('还没有加入任何课程') ?? false,
        enroll:all('#choose-course').filter(shown).length,
        filter:document.querySelector('#student-status')?.value ?? null,
        choices:texts('#student-status option'), breakdown:texts('.study-breakdown span'),
        metrics:texts('.study-summary .metric dd'), search:document.querySelector('#student-course-search')?.value ?? null,
        rows:all('.student-courses tbody tr').filter(shown).map(r=>['small','.result-number','.chip']
            .map(q=>r.querySelector(q).innerText.trim().split(' · ')[0]))
    };
}"""


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def redact(data):
    assert set(data) <= {"total", "items", "passLine", "filter", "matchedOf"}
    keys = ("code", "score", "publishStatus", "passStatus", "statusLabel", "serverDraftScoreHidden")
    return dict(data, items=[{k: i[k] for k in keys if k in i} for i in data["items"]])


def sample(real, case):
    data = deepcopy(real)
    if case in ("emptySubset", "empty"):
        data.update(items=[], total=0)
        if case == "emptySubset":
            data.update(filter="ABSENT", matchedOf=4)
    elif case in ("passedSubset", "full91"):
        db = data["items"][2]
        assert db["code"] == "DB-201"
        db.update(score=91, passStatus="PASSED", statusLabel="已通过")
        if case == "passedSubset":
            data.update(items=[db], total=1, filter="PASSED", matchedOf=4)
    elif case == "missingTotal":
        del data["total"]
    elif case == "missingPassLine":
        del data["passLine"]
    elif case == "filterOnly":
        data.update(filter="FAILED")
    else:
        assert case == "matchedOnly"
        data.update(matchedOf=4)
    return data


class Visit:
    def __init__(self, browser, base, width, folder):
        self.base, self.width, self.folder = base, width, folder
        self.page = p = browser.new_page(viewport={"width": width, "height": 920}, locale="zh-CN")
        self.photos, self.faults, self.calls = {}, [], []
        self.aborted_live, self.reloads = 0, 0
        p.set_default_timeout(12000)
        p.add_init_script(TRACE)
        p.on("pageerror", lambda _: self.faults.append("script"))
        p.on("console", lambda msg: self.faults.append("console") if msg.type == "error" else None)
        p.on("requestfailed", self.failed)
        p.on("response", self.response)
        p.goto(base + "/#/login")
        with p.expect_response(base + COURSES) as initial, p.expect_response(base + "/api/me") as actor:
            login(p, STUDENT)
        assert actor.value.status == 200 and actor.value.json()["role"] == "STUDENT"
        self.real = initial.value.json()
        assert self.real["total"] == len(self.real["items"]) == 4 and self.real["passLine"] == 60
        expect(p.locator(".student-courses tbody tr:visible")).to_have_count(4)
        self.start = self.observe(self.real, initial.value)
        self.start["view"]["events"].clear()  # Exclude login form focus.

    def failed(self, request):
        if (request.method == "GET" and request.url.startswith(self.base + "/api/live?")
                and request.failure == "net::ERR_ABORTED"):
            self.aborted_live += 1
        else:
            self.faults.append("request")

    def response(self, response):
        if response.status >= 400:
            self.faults.append(response.status)
        for path in (COURSES, IDENTITY):
            if response.url.startswith(self.base + path):
                assert response.url == self.base + path
                self.calls.append([response.request.method, path, response.status])

    def observe(self, expected, received):
        received_data = received.json()
        assert received_data == expected
        self.page.locator(".study-title h1, .study-error h1").wait_for()
        self.page.wait_for_function("() => window.__subset35.pending === 0")
        view = self.page.evaluate(OBSERVE)
        calls, self.calls = sorted(self.calls), []
        assert calls == [["GET", COURSES, 200], ["GET", IDENTITY, 200]]
        return dict(calls=calls, response=redact(received_data), view=view)

    def read(self, method, payload=None):
        p = self.page
        url = self.base + COURSES
        if payload is not None:
            p.route(url, lambda r: r.fulfill(status=200, json=payload), times=1)
        with p.expect_response(url) as received, p.expect_response(self.base + IDENTITY) as person:
            if method == "retry":
                p.keyboard.press("Enter")
            elif method == "refresh":
                p.locator("#refresh-grades").click()
            else:
                assert method == "load"
                self.reloads += 1
                p.reload(wait_until="domcontentloaded")
        assert person.value.status == 200
        return self.observe(self.real if payload is None else payload, received.value)

    def shot(self, key):
        name = f"{self.width}-{key}.png"
        path = self.folder / name
        masks = [self.page.locator(s) for s in (".userbar:visible", ".study-kicker:visible")]
        self.page.screenshot(path=path, mask=masks, mask_color="#d5d5d5", animations="disabled")
        self.photos[name] = digest(path)

    def scenario(self, route, case, method):
        p = self.page
        print(self.width, route, case, method, flush=True)
        record = {}
        if method == "refresh":
            record["prior"] = self.read("load")
        result = record["attempt"] = self.read(method, sample(self.real, case))
        photo = method == "load" and (
            (self.width == 320 and route == "grades" and case in ("emptySubset", "empty")) or
            (self.width == 1280 and route == "courses" and case == "passedSubset") or
            (self.width == 1280 and route == "grades" and case == "passedSubset"))
        if photo:
            self.shot(route + "-" + case)
        if result["view"]["alerts"]:
            retry = p.locator("#retry-stu")
            expect(retry).to_have_accessible_name("重试")
            expect(retry).to_have_accessible_description(result["view"]["alerts"][0])
            p.keyboard.press("Tab")
            expect(retry).to_be_focused()
            record["tab"] = p.evaluate("() => window.__subset35.focus()")
            record["recovery"] = self.read("retry")
            if photo and (self.width == 320 or route == "courses"):
                self.shot(route + "-recovered")
        return record

    def collect(self):
        groups = {}
        for key in ("grades", "courses"):
            if key == "courses":
                with self.page.expect_response(self.base + COURSES) as entered:
                    self.page.locator('.rail a[href="#/student/courses"]').click()
                groups[key] = {"entry": self.observe(self.real, entered.value)}
            else:
                groups[key] = {"entry": self.start}
            groups[key]["load"] = {case: self.scenario(key, case, "load") for case in DANGER + CONTROLS}
            groups[key]["refresh"] = {case: self.scenario(key, case, "refresh") for case in DANGER[:2]}
            groups[key]["final"] = self.read("load")
        self.page.close()
        return dict(width=self.width, routes=groups, photos=self.photos, faults=self.faults,
                    reloads=self.reloads, abortedLive=self.aborted_live)


def main(stage, jar, target):
    assert stage in {"before", "after"} and not target.exists()
    server.assert_runtime_fixture_free(jar)
    build = digest(jar)
    fixture = digest(server.FIXTURE)
    script = sha256(Path(__file__).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    with TemporaryDirectory(dir=target.parent) as tmp:
        folder = Path(tmp) / "run"
        folder.mkdir()
        local = Path(tmp) / "app.jar"
        copyfile(jar, local)
        assert digest(local) == build
        with server.test_server(jar=local, verification_fixture=True) as base, sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge")
            data = dict(stage=stage, jar=build, script=script, fixture=fixture, browser=browser.version,
                        engine="msedge", db="H2", utc=datetime.now(timezone.utc).isoformat(),
                        playwright=package_version("playwright"),
                        visits=[Visit(browser, base, w, folder).collect() for w in (320, 1280)])
            browser.close()
        assert digest(jar) == build and digest(server.FIXTURE) == fixture
        raw = json.dumps(data, ensure_ascii=False, indent=2)
        assert all(s not in raw for s in [*STUDENT, "Authorization", "127.0.0.1", "Bearer "])
        (folder / "evidence.json").write_text(raw + "\n", encoding="utf8", newline="\n")
        folder.rename(target)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 4:
        raise SystemExit("From backend/ supply before|after JAR NEW_DIRECTORY without -O")
    try:
        main(sys.argv[1], Path(sys.argv[2]).resolve(), Path(sys.argv[3]).resolve())
    except Exception as exc:
        print(type(exc).__name__, [(f.name, f.lineno) for f in traceback.extract_tb(exc.__traceback__)
                                   if Path(f.filename).resolve() == Path(__file__).resolve()])
        sys.exit(1)
