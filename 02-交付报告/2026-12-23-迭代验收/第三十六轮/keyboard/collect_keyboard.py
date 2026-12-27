"""Collect R36 observations against a fresh, loopback-only verification server."""
from contextlib import nullcontext
from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256
from importlib.metadata import version
import json
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import traceback
from zipfile import ZipFile

sys.dont_write_bytecode = True
sys.modules["_wmi"] = None
HERE = Path(__file__).resolve().parent
BACKEND = next(root / "backend" for root in HERE.parents
               if (root / "backend/tools/local_test_server.py").is_file())
WORK = BACKEND / "target/score-main/r36keyboard"
JAR = BACKEND / "target/assessment/r36final/student-management-system-1.0.0.jar"
for key in list(os.environ):
    if key.upper() not in {"SYSTEMROOT", "WINDIR", "COMSPEC", "PATH", "PATHEXT", "TEMP", "TMP",
                           "USERPROFILE", "LOCALAPPDATA", "JAVA_HOME", "SYSTEMDRIVE", "PROGRAMDATA",
                           "APPDATA", "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMW6432"}:
        del os.environ[key]
sys.path.insert(0, str(BACKEND / "tools"))
import local_test_server as server
from enterprise_ui_test import STUDENT, login
from playwright.sync_api import expect, sync_playwright

COURSES = "/api/student/courses"
ME = "/api/student/me"
BAD_DATE = "2026-09-31T15:42:00+08:00"
OUTAGE = dict(code=503, error="SERVICE_UNAVAILABLE",
              message="服务暂时不可用，请稍后刷新。如果刚刚提交了操作，请先核对结果，避免重复提交。")
RETRY = {"today": "retry-letter", "detail": "retry-detail", "report": "retry-report"}
ROWS = ".student-courses tbody tr:visible"

PROBE = """() => {
  const p = window.__r36keys = {pending:null, prints:0, keys:[]};
  window.print = () => {p.prints++};
  p.focus = () => {
    const el = document.activeElement;
    if (el.id) return '#' + el.id;
    if (el.matches('a.skip-link')) return 'skip-link';
    if (el.matches('.rail a')) return 'rail:' + el.hash.split('/').pop();
    if (el.matches('button[data-day]')) return 'calendar-day';
    if (el.matches('a')) return 'link:' + (el.hash.split('/')[2] || 'other');
    return el.tagName;
  };
  document.addEventListener('folio:requests', e => p.pending = e.detail.pending);
  document.addEventListener('keydown', e => {
    if (['Tab','Enter'].includes(e.key)) p.keys.push([e.key,p.focus(),e.isTrusted]);
  }, true);
}"""
STATE = """() => ({
    focus:__r36keys.focus(), pending:__r36keys.pending, prints:__r36keys.prints,
    layout:[innerWidth,document.documentElement.scrollWidth],
    skeleton:document.querySelectorAll('.sk-row').length,
    retry:document.querySelectorAll('button[id^=retry-]').length,
    days:document.querySelectorAll('[data-day]').length,
    scores:document.querySelectorAll('#revealed .score,#detail-score,.score-num').length,
    articles:document.querySelectorAll('#student-course-detail').length,
    reports:document.querySelectorAll('#transcript').length,
    envelopes:document.querySelectorAll('#marksNote').length,
    printButton:document.querySelectorAll('#print-report').length,
    connectionFailure:document.body.innerText.includes('连接失败')
})"""


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


class Visit:
    def __init__(self, browser, base, width):
        self.width, self.base, self.errors, self.calls = width, base, [], []
        self.url = base + COURSES
        self.p = p = browser.new_page(viewport={"width":width, "height":920},
                                      reduced_motion="reduce", locale="zh-CN")
        p.add_init_script("(" + PROBE + ")()")
        p.set_default_timeout(12000)
        p.on("pageerror", lambda e: self.errors.append(e.name))
        p.on("request", lambda r: self.calls.append(r.method) if r.url == self.url else None)
        p.goto(base + "/#/login")
        with p.expect_response(base + "/api/me") as actor, p.expect_response(base + ME) as me, \
                p.expect_response(self.url) as full:
            login(p, STUDENT)
        assert actor.value.status == me.value.status == full.value.status == 200
        self.profile, self.full = me.value.json(), full.value.json()
        user = actor.value.json()
        assert user["role"] == "STUDENT" and user["userId"] == self.profile["studentId"]
        assert self.full["total"] == len(self.full["items"]) == 4
        self.ids = {item["courseId"]:item["code"] for item in self.full["items"]}
        self.invalid = deepcopy(self.full)
        db = next(c for c in self.invalid["items"] if c["code"] == "DB-201")
        assert db["publishedAt"] and db["publishedAt"] != BAD_DATE
        db["publishedAt"] = BAD_DATE

    def idle(self):
        self.p.wait_for_function("() => __r36keys.pending === 0")
        self.p.evaluate("() => new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(()=>done())))")

    def fault(self, view, case):
        p = self.p
        if case == "date":
            p.route(self.url, lambda r: r.fulfill(status=200, json=self.invalid), times=1)
        elif case == "503":
            p.route(self.url, lambda r: r.fulfill(status=503, json=OUTAGE), times=1)
        else:
            assert case == "disconnect"
            p.route(self.url, lambda r: r.abort("internetdisconnected"), times=1)
        event = (p.expect_event("requestfailed", predicate=lambda r: r.url == self.url)
                 if case == "disconnect" else p.expect_response(self.url))
        with event as observed:
            if view == "report":
                p.locator('.study-links a[href="#/student/report"]').click()
            elif view == "detail":
                p.locator(ROWS).filter(has_text="DB-201").locator(".row-link").click()
            else:
                p.locator('.rail a[href="#/student/today"]').click()
        actual = observed.value
        if case == "disconnect":
            assert actual.response() is None
            return dict(http=None, failure=actual.failure)
        body = actual.json()
        if case == "503":
            assert body == OUTAGE
            return dict(http=actual.status, body=body)
        assert body == self.invalid
        db = next(c for c in body["items"] if c["code"] == "DB-201")
        return dict(http=actual.status, code=db["code"], publishedAt=db["publishedAt"], total=body["total"])

    def tab_until(self, button):
        p = self.p
        p.evaluate("__r36keys.keys=[]")
        path = []
        for _ in range(60):
            p.keyboard.press("Tab")
            path.append(p.evaluate("__r36keys.focus()"))
            if button.evaluate("e=>document.activeElement===e"):
                return path
        raise AssertionError("retry unreachable")

    def recover(self, view, retry):
        p = self.p
        current = p.url
        profile = p.expect_response(self.base + ME) if view != "today" else nullcontext()
        with p.expect_response(self.url) as courses, profile as me:
            p.keyboard.press("Enter")
        response = courses.value
        assert response.json() == self.full and p.url == current
        selector = {"today":"#marksNote", "report":"#transcript", "detail":"#detail-score"}[view]
        expect(p.locator(selector)).to_be_visible()
        expect(retry).to_have_count(0)
        self.idle()
        result = p.evaluate(STATE)
        result.update(http=response.status, sameCoursePayload=True,
                      keys=p.evaluate("__r36keys.keys"), courseRequests=self.calls[:])
        p.keyboard.press("Tab")
        result["nextTab"] = p.evaluate("__r36keys.focus()")
        if view == "today":
            envelope = p.locator("#marksNote")
            result["sealed"] = envelope.get_attribute("aria-expanded") == "false"
            if result["nextTab"] == "#marksNote":
                p.keyboard.press("Enter")
                result["reveal"] = "Enter"
            else:
                envelope.click()
                result["reveal"] = "click"
            expect(p.locator("#revealed .score")).to_be_visible()
            course_id = p.locator('#revealedNote a[href^="#/student/courses/"]').evaluate("a=>a.hash.split('/').pop()")
            result.update(code=self.ids[course_id], score=p.locator("#revealed .score").inner_text())
        else:
            assert me.value.json() == self.profile
            text = p.locator("#transcript header p" if view == "report" else ".grade-ticket footer").inner_text()
            result.update(profileHttp=me.value.status, sameProfile=True,
                          nameMatches=self.profile["name"] in text, snoMatches=self.profile["sno"] in text)
            if view == "report":
                result["rows"] = p.locator("#transcript tbody tr:visible").evaluate_all(
                    "rs=>rs.map(r=>['small','.score-num','td:nth-child(3)'].map(q=>r.querySelector(q).innerText.trim()))")
            else:
                assert self.ids[p.url.split("/")[-1]] == "DB-201"
                result.update(code=p.locator(".detail-facts dd").first.inner_text(),
                              score=p.locator("#detail-score").inner_text())
        return result

    def journey(self, view, case):
        print(self.width, view, case, flush=True)
        p = self.p
        if not p.url.endswith("#/student/grades"):
            p.locator('.rail a[href="#/student/grades"]').click()
        expect(p.locator(ROWS)).to_have_count(4)
        self.idle()
        self.calls.clear()
        fault = self.fault(view, case)
        retry = p.locator("#" + RETRY[view])
        expect(retry).to_be_visible()
        expect(retry).to_be_enabled()
        self.idle()
        box = retry.locator("..")
        warning = box.locator("p")
        error = p.evaluate(STATE)
        error.update(heading=box.locator("h4").inner_text(), alert=warning.inner_text(),
                     role=warning.get_attribute("role"), codes=warning.locator(".err-code:visible").all_inner_texts(),
                     button=retry.inner_text(), fullText=box.inner_text(), courseRequests=self.calls[:])
        tabs = self.tab_until(retry)
        error["focusVisible"] = retry.evaluate("e=>e.matches(':focus-visible')")
        recovery = self.recover(view, retry)
        print(error["focus"], len(tabs), recovery["focus"], recovery["nextTab"], flush=True)
        return dict(view=view, case=case, fault=fault, error=error, tabs=tabs, recovery=recovery)

    def run(self):
        cases = [self.journey(v, c) for v in RETRY for c in ("date", "503", "disconnect")]
        self.p.close()
        payload = dict(width=self.width, accountMatches=True, cases=cases, errors=self.errors,
                       baseline=[[c["code"],c["score"],c["statusLabel"]] for c in self.full["items"]])
        assert all(s not in json.dumps(payload, ensure_ascii=False) for s in self.profile.values() if s)
        return payload


def collect(jar, target):
    if target.exists():
        raise FileExistsError("Choose an unused JSON filename")
    WORK.mkdir(parents=True, exist_ok=True)
    server.assert_runtime_fixture_free(jar)
    files = [jar, server.FIXTURE, Path(__file__)]
    hashes = [digest(path) for path in files]
    with TemporaryDirectory(dir=WORK) as temp:
        local = Path(temp) / "test.jar"
        shutil.copyfile(jar, local)
        assert hashes[0] == digest(local)
        with server.test_server(jar=local, verification_fixture=True) as base, sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge")
            context = browser.new_context()
            with ZipFile(local) as archive:
                for name in ("index.html", "app.js", "api.js", "enterprise.js", "daybook.js",
                             "student-catalog.js", "gradebook.js", "learning.js"):
                    reply = context.request.get(base + "/" + name)
                    assert reply.status == 200 and reply.body() == archive.read("BOOT-INF/classes/static/" + name)
            context.close()
            result = dict(utc=datetime.now(timezone.utc).isoformat(), engine="msedge", browser=browser.version,
                          playwright=version("playwright"), db="H2:mem", jar=hashes[0], fixture=hashes[1],
                          script=hashes[2], endpoint=COURSES,
                          visits=[Visit(browser, base, w).run() for w in (320, 1280)])
            browser.close()
    assert hashes == [digest(path) for path in files]
    raw = json.dumps(result, ensure_ascii=False, indent=2)
    assert all(s not in raw for s in [*STUDENT, "Authorization", "127.0.0.1", "Bearer ", "Cookie", "csrf"])
    with target.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(raw + "\n")


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) > 3:
        raise SystemExit("Use python -B -X utf8 collect_keyboard.py [NEW_JSON [JAR]] without -O")
    try:
        collect(Path(sys.argv[2]).resolve() if len(sys.argv) == 3 else JAR,
                Path(sys.argv[1]).resolve() if len(sys.argv) >= 2 else WORK / "rerun.json")
    except Exception as exc:
        print(type(exc).__name__, [(f.name, f.lineno) for f in traceback.extract_tb(exc.__traceback__)
                                   if Path(f.filename).resolve() == Path(__file__).resolve()])
        sys.exit(1)
