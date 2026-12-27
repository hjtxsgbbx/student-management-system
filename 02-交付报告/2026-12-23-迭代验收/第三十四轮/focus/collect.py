"""Capture student navigation and result rendering in Edge on one temporary H2 instance."""
from copy import deepcopy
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

HERE = Path(__file__).resolve().parent
PATH = "**/api/student/courses"
ROWS = ".student-courses tbody tr:visible"
LINK = ".reading-desk .row-link:visible"
SEARCH = "#student-course-search"
# Capture transient focus too, including changes before the final DOM is inspected.
TRACE = """() => {
    const label = el => {
        if (el.matches('.row-link')) return 'row';
        if (el.matches('.rail a')) return el.hash.split('/').pop();
        if (el.matches('.study-title h1')) return 'title';
        if (el.matches('.study-error h1')) return 'error';
        if (el.matches('.skip-link')) return 'skip';
        return el.id || el.tagName.toLowerCase();
    };
    const trace = {events: [], pending:null, active:()=>label(document.activeElement)};
    document.addEventListener('focusin', e => trace.events.push(label(e.target)), true);
    document.addEventListener('folio:requests', e => trace.pending=e.detail.pending);
    return trace;
}"""
VIEW = """trace => ({
    route:location.hash.slice(10),
    focus:trace.active(), events:trace.events.splice(0),
    search:document.querySelector('#student-course-search')?.value ?? null,
    loading:!!document.querySelector('.sk-row'), pending:trace.pending,
    width:innerWidth, scrollWidth:document.documentElement.scrollWidth,
    rows:[...document.querySelectorAll('.student-courses tbody tr')].filter(r=>r.getClientRects().length)
        .map(r=>['small','.result-number','.chip'].map((s,i)=>r.querySelector(s).innerText.trim().split(' · ')[0]))
})"""
BOX = """h => {
    const s=getComputedStyle(h), box=h.getBoundingClientRect();
    return {top:box.top,bottom:box.bottom,outline:parseFloat(s.outlineWidth),offset:parseFloat(s.outlineOffset),
        above:h.parentElement.querySelector('.study-kicker').getBoundingClientRect().bottom,
        below:h.parentElement.querySelector('.study-breakdown').getBoundingClientRect().top,
        visible:h.matches(':focus-visible') && s.outlineStyle!=='none'};
}"""


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def sample(data, case):
    payload = deepcopy(data)
    java, web, db, py = payload["items"]
    assert [item["code"] for item in payload["items"]] == ["JAVA2026A", "WEB-101", "DB-201", "PY-301"]
    if case == "examStates":
        for item, state, label in ((web, "ABSENT", "缺考"), (db, "DEFERRED", "缓考")):
            for key in ("serverDraftScoreHidden", "feedback"):
                item.pop(key, None)
            item.update(publishStatus="PUBLISHED", examState=state, score=None, passStatus=None, statusLabel=label)
    elif case == "duplicateId":
        db["courseId"] = py["courseId"]
    elif case == "unpublishedScore":
        web["score"] = 91
    else:
        db.update(score=91, passStatus="PASSED", statusLabel="已通过")
        if case == "missingLabel":
            del db["statusLabel"]
        elif case == "over100":
            db["score"] = 101
        elif case == "passConflict":
            db.update(passStatus="FAILED", statusLabel="未通过")
        elif case == "examConflict":
            db["examState"] = "ABSENT"
        else:
            assert case == "published91"
    return payload


def sanitized(data, original):
    # IDs are replaced with stable row numbers so a duplicate remains detectable.
    ids = [i["courseId"] for i in original["items"]]
    keys = ("code", "publishStatus", "score", "passStatus", "statusLabel", "examState", "serverDraftScoreHidden")
    return [dict(id=ids.index(i["courseId"]), **{k: i[k] for k in keys if k in i}) for i in data["items"]]


class Visit:
    def __init__(self, browser, base, width, folder):
        self.photos, self.folder, self.width = {}, folder, width
        self.errors, self.failures = [], []
        self.page = p = browser.new_page(viewport={"width": width, "height": 920}, locale="zh-CN")
        p.set_default_timeout(12000)
        p.on("pageerror", lambda _: self.errors.append(1))
        p.on("requestfailed", lambda req: self.failures.append(req))
        p.goto(base + "/#/login")
        with p.expect_response(PATH) as courses, p.expect_response("**/api/me") as profile:
            login(p, STUDENT)
        assert profile.value.status == 200 and profile.value.json()["role"] == "STUDENT"
        assert courses.value.status == 200
        self.data = courses.value.json()
        expect(p.locator(ROWS)).to_have_count(4)
        self.trace = p.evaluate_handle(TRACE)

    def shot(self, name):
        filename = f"{self.width}-{name}.png"
        path = self.folder / filename
        mask = [self.page.locator(k) for k in (".userbar:visible", ".study-kicker:visible")]
        self.page.screenshot(path=path, animations="disabled", mask=mask, mask_color="#d5d5d5")
        self.photos[filename] = digest(path)

    def view(self, count=0):
        self.page.wait_for_function("n => n.pending === null || n.pending === " + str(count), arg=self.trace)
        return self.trace.evaluate(VIEW)

    def nav(self, key):
        self.page.locator(f'.rail a[href="#/student/{key}"]').click()
        expect(self.page.locator(".study-title h1")).to_have_text("我的成绩" if key == "grades" else "我的课程")

    def refresh(self, data=None, *, retry=False, unavailable=False):
        p = self.page
        if unavailable:
            p.route(PATH, lambda r: r.fulfill(status=503, json={"message": "课程暂不可用，请重试。"}), times=1)
        elif data is not None:
            p.route(PATH, lambda r: r.fulfill(status=200, json=data), times=1)
        with p.expect_response(PATH) as received, p.expect_response("**/api/student/me") as identity:
            if retry:
                p.keyboard.press("Enter")
            else:
                p.locator("#refresh-grades").click()
        result = received.value
        assert result.request.method == "GET" and identity.value.request.method == "GET"
        assert result.status == (503 if unavailable else 200) and identity.value.status == 200
        if not unavailable:
            assert result.json() == (self.data if data is None else data)
        p.locator(".study-error h1, .study-title h1").wait_for()
        return self.view()

    def retry(self):
        p = self.page
        retry = p.locator("#retry-stu")
        expect(retry).to_have_accessible_name("重试")
        message = p.get_by_role("alert").and_(p.locator("#student-load-error")).inner_text()
        expect(retry).to_have_accessible_description(message)
        p.keyboard.press("Tab")
        expect(retry).to_be_focused()
        return dict(message=message, tab=self.trace.evaluate("s => s.active()"), recovery=self.refresh(retry=True))

    def result_tests(self):
        p = self.page
        result = dict(input=sanitized(self.data, self.data), real=self.view(), failure=self.refresh(unavailable=True))
        result.update(self.retry())
        title = p.locator(".study-title h1")
        expect(title).to_be_focused()
        result["box"] = title.evaluate(BOX)
        if self.width == 320:
            self.shot("clearance")
        for dest in ("grades", "courses"):
            if dest == "courses":
                self.nav(dest)
                self.view()
            cases = result[dest] = {}
            for case in ("published91", "examStates", "missingLabel", "over100", "duplicateId",
                         "unpublishedScore", "passConflict", "examConflict"):
                data = sample(self.data, case)
                observed = self.refresh(data)
                cases[case] = record = dict(input=sanitized(data, self.data), observed=observed,
                                            tables=p.locator(".student-courses").count(),
                                            alerts=p.locator("#student-load-error").count())
                if dest == "grades" and case == "missingLabel" and self.width == 320:
                    self.shot("missing")
                if record["alerts"]:
                    record.update(self.retry())
        assert self.refresh()["rows"] == result["real"]["rows"]
        print("Results", self.width, flush=True)
        return result

    def navigation(self, mode):
        p, held = self.page, []
        item = p.locator(LINK)
        search = p.locator(SEARCH)
        search.fill("DB-201")
        expect(item).to_have_count(1)
        original = item.get_attribute("href")
        item.press("Enter")
        expect(p.locator("#detail-score")).to_have_text("42.0")
        assert p.url.endswith(original)
        record = dict(detail=p.locator("#detail-score").inner_text())
        self.view()
        if mode == "normal":
            p.go_back()
            expect(item).to_be_focused()
            record["back"] = self.view()
        if mode in ("tab", "leave"):
            def hold_first(r):
                if held:
                    r.continue_()
                else:
                    held.append(r)

            p.route(PATH, hold_first)
            with p.expect_request(PATH) as first:
                p.go_back()
            expect(p.locator(".sk-row").first).to_be_visible()
            p.wait_for_function("s => s.pending === 1", arg=self.trace)
            assert len(held) == 1 and held[0].request is first.value
            record["waiting"] = self.view(1)
            if mode == "tab":
                keys = record["tabs"] = []
                for _ in range(26):
                    p.keyboard.press("Tab")
                    keys.append(self.trace.evaluate("s => s.active()"))
                    if keys[-1] == "today":
                        break
                record["beforeRelease"] = self.view(1)
                with p.expect_response(lambda r: r.request is first.value) as delayed:
                    held[0].continue_()
                assert delayed.value.status == 200 and delayed.value.json() == self.data
                record["held"] = delayed.value.status
                expect(item).to_have_count(1)
                record["back"] = self.view()
            else:
                self.nav("grades")
                record["beforeRelease"] = self.view()
                held[0].continue_()
                p.wait_for_timeout(300)
                record["held"] = "cancelled" if first.value in self.failures else "released"
            p.unroute(PATH, hold_first)
        if mode != "leave":
            self.nav("grades")
        record["grades"] = self.view()
        self.nav("courses")
        expect(search).to_have_value("DB-201")
        expect(item).to_have_count(1)
        assert item.get_attribute("href") == original
        p.wait_for_timeout(500)
        record["later"] = self.view()
        record["later_row_focus"] = item.evaluate("el => el===document.activeElement")
        if (mode, self.width) in (("tab", 320), ("leave", 1280)):
            self.shot(mode)
        print(self.width, mode, "later_row_focus", record["later_row_focus"], flush=True)
        return record

    def collect(self):
        results = self.result_tests()
        paths = {mode: self.navigation(mode) for mode in ("normal", "tab", "leave", "direct")}
        self.page.close()
        return dict(width=self.width, results=results, paths=paths, photos=self.photos, errors=len(self.errors))


def main(version, jar, target):
    assert version in ("before", "after") and not target.exists()
    server.assert_runtime_fixture_free(jar)
    build, fixture = digest(jar), digest(server.FIXTURE)
    with TemporaryDirectory(dir=target.parent) as temp:
        folder = Path(temp) / "observation"
        folder.mkdir()
        local = Path(temp) / "app.jar"
        copyfile(jar, local)
        assert digest(local) == build
        with server.test_server(jar=local, verification_fixture=True) as base, sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge")
            data = dict(version=version, jar=build, script=digest(Path(__file__)), fixture=fixture,
                        browser=browser.version, db="H2", engine="msedge", utc=datetime.now(timezone.utc).isoformat(),
                        playwright=importlib.metadata.version("playwright"),
                        visits=[Visit(browser, base, w, folder).collect() for w in (320, 1280)])
            browser.close()
        assert digest(jar) == build and digest(server.FIXTURE) == fixture
        raw = json.dumps(data, ensure_ascii=False, indent=2)
        assert all(s not in raw for s in [*STUDENT, "Authorization", "127.0.0.1", "Bearer "])
        (folder / "evidence.json").write_text(raw + "\n", encoding="utf8", newline="\n")
        folder.rename(target)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 4:
        raise SystemExit("Supply before|after JAR NEW_DIRECTORY without -O, from backend/")
    try:
        main(sys.argv[1], Path(sys.argv[2]).resolve(), Path(sys.argv[3]).resolve())
    except Exception as exc:
        print(type(exc).__name__, [(f.name, f.lineno) for f in traceback.extract_tb(exc.__traceback__)
                                   if Path(f.filename).resolve() == Path(__file__).resolve()])
        sys.exit(1)
