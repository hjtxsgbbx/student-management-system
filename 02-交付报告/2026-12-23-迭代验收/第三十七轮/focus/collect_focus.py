"""Observe keyboard recovery in a temporary Edge + loopback JVM session."""
from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path
from shutil import copyfile
import sys
from tempfile import TemporaryDirectory

sys.dont_write_bytecode = True
sys.modules["_wmi"] = None
HERE = Path(__file__).resolve().parent
BACKEND = next(p / "backend" for p in HERE.parents if (p / "backend/tools/local_test_server.py").is_file())
sys.path.insert(0, str(BACKEND / "tools"))
import local_test_server as server
from enterprise_ui_test import STUDENT, login
from playwright.sync_api import expect, sync_playwright

BASELINE = BACKEND / "target/assessment/r36final/student-management-system-1.0.0.jar"
COURSES = "/api/student/courses"
ROWS = ".student-courses tbody tr:visible"
NAV = '.rail a[href="#/student/courses"]'
RETRY = {"today": "#retry-letter", "detail": "#retry-detail", "report": "#retry-report"}
READY = {"today": "#marksNote", "detail": "#detail-score", "report": "#transcript"}
BAD_DATE = "2026-09-31T15:42:00+08:00"
OUTAGE = dict(code=503, error="SERVICE_UNAVAILABLE",
              message="服务暂时不可用，请稍后刷新。如果刚刚提交了操作，请先核对结果，避免重复提交。")
CASES = ("date", "503", "disconnect", "repeat", "move-error", "move-success", "leave-error", "leave-success")

PROBE = """(() => {
  const q = window.__k = {prints:0, pending:null, keys:[], moves:[]};
  window.print = () => q.prints++;
  q.label = e => {
    if (e.id) return '#' + e.id;
    if (e.matches('.skip-link')) return 'skip-link';
    if (e.matches('.rail a')) return 'rail:' + e.hash.split('/').pop();
    if (e.matches('a')) return 'link:' + (e.hash.split('/')[2] || 'other').split('?')[0];
    if (e.matches('[data-day]')) return 'day:' + e.dataset.day;
    if (e.matches('h1,h2,h3,h4')) return (e.closest('article')?.id || 'main') + ' ' + e.tagName;
    return e.tagName;
  };
  q.focus = () => {
    const e = document.activeElement, r = e.getBoundingClientRect(), s = getComputedStyle(e);
    const target = document.elementFromPoint(r.x + r.width/2, r.y + r.height/2);
    return {focus:q.label(e), focusVisible:e.matches(':focus-visible'),
      centerVisible:e !== document.body && e.contains(target) && e.checkVisibility({opacityProperty:true}),
      outline:s.outlineStyle + ' ' + s.outlineWidth, inMain:!!e.closest('main')};
  };
  document.addEventListener('folio:requests', e => q.pending = e.detail.pending);
  document.addEventListener('focusin', e => q.moves.push(q.label(e.target)), true);
  document.addEventListener('keydown', e => q.keys.push([e.key, q.label(e.target), e.isTrusted]), true);

  // Hold just one *consumed* response. Even AbortController cannot discard a
  // body already read, so the obsolete-view check gets exercised on release.
  const read = Response.prototype.text;
  Response.prototype.text = async function(...args) {
    const text = await read.apply(this,args);
    if (q.armed && this.url === location.origin + '/api/student/courses') {
      q.armed=false;
      await new Promise(release => q.release = release);
      q.delivered=true;
    }
    return text;
  };
})()"""


def idle(page):
    page.wait_for_function("() => __k.pending === 0 && !__k.release")
    page.evaluate("() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(() => done())))")


def tabs(page, goal):
    """Stop even when the destination is already focused. Never set focus in JS."""
    path = []
    while not goal.evaluate("e => document.activeElement === e"):
        assert len(path) < 70, "keyboard target unreachable"
        page.keyboard.press("Tab")
        path.append(page.evaluate("__k.label(document.activeElement)"))
    return path


class Visit:
    def __init__(self, browser, base, width):
        self.width, self.url = width, base + COURSES
        self.errors, self.calls = [], []
        self.page = p = browser.new_page(viewport=dict(width=width, height=920),
                                         reduced_motion="reduce", locale="zh-CN")
        p.set_default_timeout(10000)
        p.add_init_script(PROBE)
        p.on("pageerror", lambda e: self.errors.append(e.name))
        p.on("request", lambda r: self.calls.append(r.method) if r.url == self.url else None)
        p.goto(base + "/#/login")
        with p.expect_response(base + "/api/me") as actor, p.expect_response(base + "/api/student/me") as me, \
                p.expect_response(self.url) as grades:
            login(p, STUDENT)
        self.profile, self.data = me.value.json(), grades.value.json()
        assert actor.value.json()["role"] == "STUDENT" and actor.value.json()["userId"] == self.profile["studentId"]
        assert self.data["total"] == len(self.data["items"]) == 4
        self.invalid = deepcopy(self.data)
        db = next(c for c in self.invalid["items"] if c["code"] == "DB-201")
        self.detail = db["courseId"]
        assert db["publishedAt"] and db["publishedAt"] != BAD_DATE
        db["publishedAt"] = BAD_DATE

    def send(self, mode, action, hold=False):
        p = self.page
        if hold:
            p.evaluate("__k.armed=true; __k.delivered=false")
        if mode == "disconnect":
            p.route(self.url, lambda r: r.abort("internetdisconnected"), times=1)
            with p.expect_event("requestfailed", predicate=lambda r: r.url == self.url) as failed:
                action()
            assert failed.value.response() is None and failed.value.failure == "net::ERR_INTERNET_DISCONNECTED"
            return dict(mode=mode, failure=failed.value.failure)
        status, data = {"date": (200, self.invalid), "503": (503, OUTAGE), "success": (200, self.data)}[mode]
        if mode != "success":
            p.route(self.url, lambda r: r.fulfill(status=status, json=data), times=1)
        with p.expect_response(self.url) as event:
            action()
        assert event.value.status == status and event.value.json() == data
        return dict(mode=mode, http=status, payloadMatches=True)

    def delay(self, leave):
        p = self.page
        p.wait_for_function("() => !!__k.release && __k.pending > 0")
        trail = tabs(p, p.locator(NAV))
        if leave:
            p.keyboard.press("Enter")
            expect(p.locator("#student-course-search")).to_be_visible()
            expect(p.locator(ROWS)).to_have_count(4)
            p.wait_for_function("() => __k.pending === 0")
            trail += tabs(p, p.locator("#student-course-search"))
        before = p.evaluate("() => { __k.moves=[]; __k.chosen=document.activeElement; return __k.focus() }")
        assert before["centerVisible"] and before["focusVisible"]
        p.evaluate("__k.release(); __k.release=null")
        p.wait_for_function("() => __k.delivered")
        idle(p)
        return dict(tabs=trail, before=before, after=p.evaluate("__k.focus()"),
                    sameElement=p.evaluate("__k.chosen===document.activeElement"), moves=p.evaluate("__k.moves"))

    def failure(self, view):
        p = self.page
        button = p.locator(RETRY[view])
        expect(button).to_be_visible()
        expect(button).to_be_enabled()
        idle(p)
        assert p.locator("#marksNote,#student-course-detail,#transcript,#print-report,.sk-row").count() == 0
        assert p.locator("[data-day]").count() == (7 if view == "today" else 0)
        warning = button.locator("..").get_by_role("alert")
        expect(warning).to_be_visible()
        state = p.evaluate("__k.focus()")
        state.update(text=button.locator("..").inner_text(), codes=warning.locator(".err-code:visible").all_inner_texts())
        return state

    def retry(self, state, mode, hold=False):
        p = self.page
        state["tabs"] = tabs(p, p.locator(RETRY[self.view]))
        state["tabCount"] = len(state["tabs"])
        state["atRetry"] = p.evaluate("__k.focus()")
        return self.send(mode, lambda: p.keyboard.press("Enter"), hold)

    def recovered(self, view):
        p = self.page
        expect(p.locator(READY[view])).to_be_visible()
        expect(p.locator(RETRY[view])).to_have_count(0)
        idle(p)
        state = p.evaluate("__k.focus()")
        p.keyboard.press("Tab")
        state["nextTab"] = p.evaluate("__k.focus()")
        if view == "today":
            assert p.locator("#marksNote").get_attribute("aria-expanded") == "false"
            assert p.locator("[data-day]").count() == 7
            state["toEnvelope"] = tabs(p, p.locator("#marksNote"))
            p.keyboard.press("Enter")
            expect(p.locator("#revealed .score")).to_be_visible()
            assert p.locator("#revealedNote a").first.get_attribute("href").endswith("/" + self.detail)
            state.update(code="DB-201", score=p.locator("#revealed .score").inner_text(), sealed=True)
        else:
            text = p.locator("#transcript header p" if view == "report" else ".grade-ticket footer").inner_text()
            state["profileMatches"] = self.profile["name"] in text and self.profile["sno"] in text
            if view == "detail":
                state.update(code=p.locator(".detail-facts dd").first.inner_text(),
                             score=p.locator("#detail-score").inner_text())
            else:
                expect(p.locator("#print-report")).to_be_enabled()
                state["rows"] = p.locator("#transcript tbody tr:visible").evaluate_all(
                    "rows => rows.map(r => ['small','.score-num','td:nth-child(3)'].map(q=>r.querySelector(q).innerText.trim()))")
        return state

    def journey(self, view, case):
        self.view = view
        p = self.page
        if not p.url.endswith("#/student/grades"):
            p.locator('.rail a[href="#/student/grades"]').click()
        expect(p.locator(ROWS)).to_have_count(4)
        idle(p)
        self.calls.clear()
        self.errors.clear()
        p.evaluate("__k.keys=[]; __k.prints=0")
        entry = {"today": p.locator('.rail a[href="#/student/today"]'),
                 "detail": p.locator(ROWS).filter(has_text="DB-201").locator(".row-link"),
                 "report": p.locator('.study-links a[href="#/student/report"]')}[view]
        row = dict(width=self.width, view=view, case=case, requests=[], failures=[])
        action = entry.click
        if case == "repeat":
            row["entryTabs"] = tabs(p, entry)
            action = lambda: p.keyboard.press("Enter")
        leave = case.startswith("leave-")
        mode = case if case in ("date", "disconnect") else "503"
        row["requests"].append(self.send(mode, action, case.endswith("-error")))
        route = p.url
        if case.endswith("-error"):
            row["delay"] = self.delay(leave)
        if not (leave and "delay" in row):
            row["failures"].append(self.failure(view))
            if case == "repeat":
                row["requests"].append(self.retry(row["failures"][-1], "disconnect"))
                row["failures"].append(self.failure(view))
            row["requests"].append(self.retry(row["failures"][-1], "success", case.endswith("-success")))
            if case.endswith("-success"):
                row["delay"] = self.delay(leave)
        if leave:
            assert p.url.endswith("#/student/courses") and p.url != route
            expect(p.locator(ROWS)).to_have_count(4)
            assert p.locator("#marksNote,#student-course-detail,#transcript,[id^=retry-]").count() == 0
            row["destination"] = "#/student/courses"
        else:
            row["recovery"] = self.recovered(view)
            assert p.url == route
        row.update(keys=p.evaluate("__k.keys"), errors=self.errors[:], prints=p.evaluate("__k.prints"),
                   requestsSeen=self.calls[:], overflow=p.evaluate("document.documentElement.scrollWidth-innerWidth"))
        print(self.width, view, case, [(e["focus"], e["tabCount"]) for e in row["failures"]],
              row.get("recovery", {}).get("focus"), row.get("delay", {}).get("after", {}).get("focus"), flush=True)
        return row

    def run(self):
        rows = [self.journey(v, c) for v in RETRY for c in CASES]
        self.page.close()
        assert all(str(v) not in json.dumps(rows, ensure_ascii=False) for v in self.profile.values() if v)
        return rows


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def collect(target, jar):
    if target.exists():
        raise FileExistsError("Choose an unused evidence file")
    server.assert_runtime_fixture_free(jar)
    result = dict(utc=datetime.now(timezone.utc).isoformat(), engine="msedge", playwright=version("playwright"),
                  jar=digest(jar), fixture=digest(server.FIXTURE), script=digest(Path(__file__)),
                  db="H2:mem", endpoint=COURSES, badPublishedAt=BAD_DATE)
    with TemporaryDirectory(dir=target.parent) as work:
        local = Path(work) / "test.jar"
        copyfile(jar, local)
        assert digest(local) == result["jar"]
        with server.test_server(jar=local, verification_fixture=True) as base, sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge")
            result.update(browser=browser.version, rows=[r for w in (320, 1280) for r in Visit(browser, base, w).run()])
            browser.close()
    assert digest(jar) == result["jar"] and digest(Path(__file__)) == result["script"]
    raw = json.dumps(result, ensure_ascii=False, indent=2)
    assert all(s not in raw for s in [*STUDENT, "Authorization", "127.0.0.1", "Bearer ", "Cookie", "csrf"])
    with target.open("x", encoding="utf-8", newline="\n") as out:
        out.write(raw + "\n")


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) not in (2, 3):
        raise SystemExit("python -B -X utf8 collect_focus.py NEW_JSON [JAR]")
    collect(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve() if len(sys.argv) == 3 else BASELINE)
