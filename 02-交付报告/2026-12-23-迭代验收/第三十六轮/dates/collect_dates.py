"""Observe Edge against our own H2 instance. Run from backend/ with Python -B."""
from contextlib import ExitStack
from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256
from importlib.metadata import version
import json
import os
from pathlib import Path
from shutil import copyfile
import sys
from tempfile import TemporaryDirectory
import traceback
from urllib.parse import urlsplit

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

COURSES = "/api/student/courses"
PROFILE = "/api/student/me"
CALENDAR = "/api/campus/overview"
TIMES = {"text": "not-a-date", "array": [], "calendar": "2026-09-31T15:42:00+08:00",
         "offset": "2026-09-20T10:15:00+09:00", "utc": "2026-09-20T02:30:00Z", "null": None}
DATES = (*TIMES, "missing", "legacy")
PROFILES = ("wrongId", "conflict", "unassigned")
INIT = """document.addEventListener('folio:requests', e => window.__pending36=e.detail.pending);"""
READ = """() => {
    const all = q => Array.from(document.querySelectorAll(q));
    const visible = q => all(q).filter(n => n.getClientRects().length);
    const texts = q => visible(q).map(n => n.innerText.trim());
    const row = r => ['small','.result-number','.chip'].map(q=>r.querySelector(q).innerText.trim().split(' · ')[0]);
    return {
      hash:location.hash, layout:[innerWidth,document.documentElement.scrollWidth], pending:window.__pending36,
      loaders:all('.sk-row').length, titles:texts('.study-error h1,.study-title h1,.notation h4'),
      errors:texts('#student-load-error[role=alert],.notation .empty p').map(s=>s.split('\\n')[0]),
      retry:visible('#retry-stu,#retry-letter').map(n=>[n.id,n.innerText,n.disabled]),
      tables:all('.student-courses').length, count:texts('#student-match-count'),
      rows:visible('.student-courses tbody tr').map(row), metrics:texts('.study-summary .metric dd'),
      unassigned:texts('.study-kicker span').includes('未分班'), days:visible('[data-day]').length,
      sealed:texts('#sealedNote'), letters:visible('#marksNote').map(n=>n.getAttribute('aria-expanded')),
      hiddenScores:all('#revealed .score').length, visibleScores:texts('#revealed .score'),
      detailLinks:all('#revealedNote a[href^="#/student/courses/"]').length
    };
}"""


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def course_summary(data):
    keys = ("code", "publishStatus", "score", "statusLabel", "publishedAt")
    return dict(total=data["total"], passLine=data["passLine"],
                items=[{k: c[k] for k in keys if k in c} for c in data["items"]])


def profile_summary(data, actor):
    return dict(idPresent=bool(data["studentId"]), idMatches=data["studentId"] == actor["userId"],
                nameMatches=data["name"] == actor["name"], hasNumber=bool(data["sno"]),
                hasClassId=bool(data["classId"]), hasClassName=bool(data["className"]),
                label=data.get("classLabel"))


class Visit:
    def __init__(self, browser, base, width, folder):
        self.base, self.width, self.folder = base, width, folder
        self.photos, self.errors, self.calls = {}, [], []
        self.cancelled_live = 0
        self.page = p = browser.new_page(viewport={"width": width, "height": 920}, locale="zh-CN")
        p.set_default_timeout(15000)
        p.add_init_script(INIT)
        p.on("pageerror", lambda _: self.errors.append("script"))
        p.on("console", lambda m: self.errors.append("console") if m.type == "error" else None)
        p.on("response", self.response)
        p.on("requestfailed", self.failure)
        p.goto(base + "/#/login")
        with p.expect_response(base + "/api/me") as actor, p.expect_response(base + PROFILE) as me, \
                p.expect_response(base + COURSES) as courses:
            login(p, STUDENT)
        self.actor, self.me, self.courses = actor.value.json(), me.value.json(), courses.value.json()
        assert self.actor["role"] == "STUDENT" and self.actor["userId"] == self.me["studentId"]
        self.ids = {c["courseId"]: c["code"] for c in self.courses["items"]}
        assert list(self.ids.values()) == ["JAVA2026A", "WEB-101", "DB-201", "PY-301"]
        self.initial = self.observe("grades", courses.value, me.value, None, False)

    def response(self, response):
        if response.status >= 400:
            self.errors.append(response.status)
        path = urlsplit(response.url).path
        if path in (COURSES, PROFILE, CALENDAR):
            assert response.url == self.base + path
            self.calls.append([response.request.method, path, response.status])

    def failure(self, request):
        if (request.method == "GET" and request.url.startswith(self.base + "/api/live?")
                and request.failure == "net::ERR_ABORTED"):
            self.cancelled_live += 1
        else:
            self.errors.append("request")

    def inject(self, case):
        if case in PROFILES:
            data = deepcopy(self.me)
            if case == "wrongId":
                data["studentId"] = "different-fixture-student"
            elif case == "conflict":
                data.update(classLabel="未分班")
            else:
                data.update(classId=None, className=None, classLabel="未分班")
            return PROFILE, data
        assert case in DATES
        data = deepcopy(self.courses)
        db, py = data["items"][2:]
        if case == "missing":
            del db["publishedAt"]
        elif case == "legacy":
            del db["publishedAt"]
            py["publishedAt"] = None
        else:
            db["publishedAt"] = TIMES[case]
        return COURSES, data

    def observe(self, page, courses, profile, injected, retry):
        p = self.page
        received = courses.json()
        endpoint, payload = injected or (None, None)
        assert received == (payload if endpoint == COURSES else self.courses)
        if profile:
            person = profile.json()
            assert person == (payload if endpoint == PROFILE else self.me)
        if page == "today":
            expect(p.locator("#sail")).to_be_visible()
            p.locator("#marksNote,#retry-letter").wait_for()
        else:
            p.locator(".study-title h1,.study-error h1").wait_for()
        p.wait_for_function("() => window.__pending36 === 0")
        view = p.evaluate(READ)
        calls, self.calls = sorted(self.calls), []
        expected = [COURSES, PROFILE] if profile else ([COURSES] if retry else [COURSES, CALENDAR])
        assert calls == sorted([["GET", url, 200] for url in expected]), calls
        return dict(mock=endpoint, calls=calls, courses=course_summary(received),
                    profile=profile_summary(person, self.actor) if profile else None, view=view)

    def read(self, page, case=None, retry=False):
        p = self.page
        injected = self.inject(case) if case else None
        if injected:
            path, payload = injected
            p.route(self.base + path, lambda route: route.fulfill(status=200, json=payload), times=1)
        with ExitStack() as stack:
            courses = stack.enter_context(p.expect_response(self.base + COURSES))
            profile = None if page == "today" else stack.enter_context(p.expect_response(self.base + PROFILE))
            if retry:
                p.locator("#retry-letter" if page == "today" else "#retry-stu").click()
            elif case:
                p.reload(wait_until="domcontentloaded")
            else:
                p.locator(f'.rail a[href="#/student/{page}"]').click()
        return self.observe(page, courses.value, profile.value if profile else None, injected, retry)

    def reveal(self, state):
        if not state["view"]["letters"]:
            return
        p = self.page
        p.locator("#marksNote").click()
        expect(p.locator("#revealed .score")).to_be_visible()
        link = p.locator('#revealedNote a[href^="#/student/courses/"]')
        expect(link).to_be_visible()
        code = self.ids[link.get_attribute("href").split("/")[-1]]
        state["opened"] = dict(code=code, scores=p.locator("#revealed .score").all_inner_texts(),
                               expanded=p.locator("#marksNote").get_attribute("aria-expanded"),
                               sealedVisible=p.locator("#sealedNote").is_visible())

    def photo(self, page, case, retry=False):
        if (self.width, page, case) not in {(320, "today", "calendar"), (320, "today", "null"),
                                            (1280, "courses", "wrongId")}:
            return
        name = f"{self.width}-{page}-{case}" + ("-retry" if retry else "") + ".png"
        path = self.folder / name
        p = self.page
        if page == "today":
            p.locator(".notation").locator("..").screenshot(path=path, animations="disabled")
        else:
            p.screenshot(path=path, animations="disabled", mask_color="#d5d5d5",
                         mask=[p.locator(".userbar:visible,.study-kicker:visible")])
        self.photos[name] = digest(path)

    def run(self):
        pages = {}
        for page in ("grades", "courses", "today"):
            print(self.width, page, flush=True)
            entry = self.initial if page == "grades" else self.read(page)
            self.reveal(entry)
            tests = {}
            for case in (DATES if page == "today" else DATES + PROFILES):
                attempt = self.read(page, case)
                self.photo(page, case)
                self.reveal(attempt)
                tests[case] = dict(attempt=attempt)
                if attempt["view"]["retry"]:
                    recovery = self.read(page, retry=True)
                    self.photo(page, case, retry=True)
                    self.reveal(recovery)
                    tests[case]["recovery"] = recovery
            pages[page] = dict(entry=entry, tests=tests)
        self.page.close()
        return dict(width=self.width, pages=pages, photos=self.photos, errors=self.errors,
                    cancelledLive=self.cancelled_live)


def main(stage, jar, target):
    assert stage in ("before", "after") and not target.exists()
    server.assert_runtime_fixture_free(jar)
    script = Path(__file__)
    build, fixture, source = digest(jar), digest(server.FIXTURE), digest(script)
    with TemporaryDirectory(dir=target.parent) as tmp:
        os.environ.update(TEMP=tmp, TMP=tmp, TMPDIR=tmp)
        folder = Path(tmp) / "results"
        folder.mkdir()
        local = Path(tmp) / "app.jar"
        copyfile(jar, local)
        assert digest(local) == build
        with server.test_server(jar=local, verification_fixture=True) as base, sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge")
            data = dict(stage=stage, jar=build, fixture=fixture, script=source, db="H2", engine="msedge",
                        browser=browser.version, playwright=version("playwright"),
                        utc=datetime.now(timezone.utc).isoformat(),
                        visits=[Visit(browser, base, w, folder).run() for w in (320, 1280)])
            browser.close()
        assert (build, fixture, source) == (digest(jar), digest(server.FIXTURE), digest(script))
        raw = json.dumps(data, ensure_ascii=False, indent=2)
        assert all(s not in raw for s in [*STUDENT, "Authorization", "Bearer ", "127.0.0.1", "Cookie", "csrf"])
        (folder / "evidence.json").write_text(raw + "\n", encoding="utf8", newline="\n")
        folder.rename(target)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 4:
        raise SystemExit("Run from backend/ without -O. Supply before|after JAR NEW_DIRECTORY")
    try:
        main(sys.argv[1], Path(sys.argv[2]).resolve(), Path(sys.argv[3]).resolve())
    except Exception as exc:
        print(type(exc).__name__, [(f.name, f.lineno) for f in traceback.extract_tb(exc.__traceback__)
                                   if Path(f.filename).resolve() == Path(__file__).resolve()])
        sys.exit(1)
