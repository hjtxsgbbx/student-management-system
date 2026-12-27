"""Run from backend/ with python -B. Only inject GET /api/student/courses."""
from contextlib import ExitStack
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
from zipfile import ZipFile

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

LOGIN, ACTOR = "/api/auth/login", "/api/me"
PROFILE, COURSES = "/api/student/me", "/api/student/courses"
CALENDAR = "/api/campus/overview"
RETRIES = {"grades": "retry-stu", "courses": "retry-stu", "today": "retry-letter",
           "detail": "retry-detail", "report": "retry-report"}
READY = {"grades": ".study-title", "courses": ".study-title", "today": "#marksNote,.notation > .noteexplain",
         "detail": "#student-course-detail,#detail-back", "report": "#transcript"}
CASES = ("swap", "foreignOwner", "noOwner", "arrayOwner", "paddedOwner", "foreignEmpty", "ownEmpty")
INIT = """(() => {
  const tracker = window.__owners = {calls:0, pending:null, seen:false};
  document.addEventListener('folio:requests', e => tracker.pending = e.detail.pending);
  window.print = () => { tracker.calls++; };
  const selector = '.student-courses,.study-summary,#featured-book,#student-course-detail,' +
                   '#transcript,#marksNote,#print-report,#detail-back,#choose-course,.notation > .noteexplain';
  new MutationObserver(events => {
    if (tracker.seen) return;
    for (const event of events) for (const n of event.addedNodes)
      if (n.nodeType === 1 && (n.matches(selector) || n.querySelector(selector))) tracker.seen=true;
  }).observe(document, {subtree:true, childList:true});
})();"""
READ = """() => {
  const all = q => Array.from(document.querySelectorAll(q));
  const texts = q => all(q).filter(n=>n.getClientRects().length).map(n=>n.innerText.trim());
  const rows = table => all(table+' tbody tr').filter(r=>r.getClientRects().length).map(r=>
      ['small','.result-number,.score-num','.chip,td:nth-child(3):not(:has(.chip))'].map(q=>
        r.querySelector(q).innerText.trim().split(' · ')[0]));
  return {
    pending:__owners.pending, seen:__owners.seen, layout:[innerWidth,document.documentElement.scrollWidth],
    skeleton:all('.sk-row').length, tables:all('.student-courses').length,
    results:rows('.student-courses'), papers:all('#transcript').length, printed:rows('#transcript'),
    printButton:all('#print-report').length, reportsEmpty:texts('.folio-blank'),
    articles:all('#student-course-detail').length, detail:texts('#detail-score'),
    code:texts('.detail-facts div:first-child dd'), courseMissing:texts('#detail-back').length,
    enrollmentEmpty:texts('#choose-course').length, days:texts('[data-day]').length,
    noteEmpty:texts('.notation > .noteexplain:not(#sealedNote)'), letters:all('#marksNote').length,
    revealed:texts('#revealed .score'), paperLinks:all('#revealedNote a[href^="#/student/courses/"]').length,
    marksInDom:all('.result-number,.score-num,#detail-score,#revealed .score').length,
    unrelatedError:document.querySelector('#main-content').innerText.includes('连接失败')
  };
}"""


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def describe(data, me, other):
    if "studentId" not in data:
        owner = "absent"
    elif data["studentId"] == me:
        owner = "self"
    elif data["studentId"] == other:
        owner = "other"
    elif data["studentId"] == [me]:
        owner = "array-self"
    elif data["studentId"] == me + " ":
        owner = "padded-self"
    else:
        raise ValueError("Unexpected owner")
    assert set(data) - {"studentId"} == {"total", "passLine", "items"}
    assert data["total"] == len(data["items"]) and data["passLine"] == 60
    return dict(owner=owner, total=data["total"], passLine=data["passLine"],
                items=[[i["code"], i["score"], i["statusLabel"]] for i in data["items"]])


class Visit:
    def __init__(self, browser, base, width, alias, folder):
        self.base, self.width, self.alias, self.folder = base, width, alias, folder
        self.errors, self.calls, self.photos = [], [], {}
        self.aborted_live = 0
        self.page = p = browser.new_page(viewport={"width":width, "height":920}, locale="zh-CN",
                                         reduced_motion="reduce", service_workers="block")
        p.set_default_timeout(15000)
        p.on("pageerror", lambda _: self.errors.append("script"))
        p.on("console", lambda m: self.errors.append("console") if m.type == "error" else None)
        p.on("response", self.response)
        p.on("requestfailed", self.failure)
        p.add_init_script(INIT)
        p.goto(base + "/#/login")
        account = STUDENT if alias == "A" else (STUDENT[0][:-1] + "5", STUDENT[1])
        with p.expect_response(base + LOGIN) as auth, p.expect_response(base + ACTOR) as actor, \
                p.expect_response(base + PROFILE) as profile, p.expect_response(base + COURSES) as courses:
            login(p, account)
        self.profile = profile.value.json()
        self.uid = self.profile["studentId"]
        assert self.uid and auth.value.json()["user"]["userId"] == self.uid
        self.check_actor(actor.value.json())
        assert self.profile["sno"] == account[0][1:]
        self.original = courses.value.body()
        self.full = json.loads(self.original)
        self.db = next(i for i in self.full["items"] if i["code"] == "DB-201")
        assert self.db["score"] == {"A":42, "B":90.5}[alias]
        self.routes = {key: "#/student/" + key for key in RETRIES}
        self.routes["detail"] = "#/student/courses/" + self.db["courseId"]
        self.initial = self.observe("grades", "login", courses.value, None, 0, None)

    def check_actor(self, actor):
        assert actor["role"] == "STUDENT" and actor["userId"] == self.uid
        assert actor["name"] == self.profile["name"]

    def response(self, response):
        path = urlsplit(response.url).path
        if path in (LOGIN, ACTOR, PROFILE, COURSES, CALENDAR):
            if response.url != self.base + path:
                self.errors.append("unexpected-query")
            self.calls.append([response.request.method, path, response.status])
        if response.status >= 400:
            self.errors.append(response.status)

    def failure(self, request):
        if (request.url.startswith(self.base + "/api/live?") and request.method == "GET"
                and request.failure == "net::ERR_ABORTED"):
            self.aborted_live += 1
        else:
            self.errors.append("request")

    def payload(self, case):
        if case == "swap":
            return self.peer.original
        data = self.full.copy()
        if case == "foreignOwner":
            data["studentId"] = self.peer.uid
        elif case == "noOwner":
            data.pop("studentId", None)
        elif case == "arrayOwner":
            data["studentId"] = [self.uid]
        elif case == "paddedOwner":
            data["studentId"] = self.uid + " "
        else:
            assert case in ("foreignEmpty", "ownEmpty")
            data.update(items=[], total=0, studentId=self.uid if case == "ownEmpty" else self.peer.uid)
        return json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf8")

    def record(self, view, action, courses, supplied, case):
        p = self.page
        assert p.url == self.base + "/" + self.routes["grades" if view == "quick" else view]
        assert p.evaluate("() => Store.me.userId") == self.uid
        assert courses.status == 200 and courses.request.method == "GET"
        raw = courses.body()
        data = json.loads(raw)
        if supplied is None:
            assert data == self.full
        else:
            assert raw == supplied
        calls, self.calls = sorted(self.calls), []
        paths = [COURSES]
        if action == "login":
            paths.append(LOGIN)
        if action in ("login", "reload"):
            paths.append(ACTOR)
        if view not in ("today", "quick"):
            paths.append(PROFILE)
        elif view == "today" and action != "retry":
            paths.append(CALENDAR)
        assert calls == sorted([["POST" if path == LOGIN else "GET", path, 200] for path in paths])
        source = ("server" if not case else "replay-" + self.peer.alias if case == "swap" else "synthetic")
        return dict(action=action, source=source, calls=calls, sameActor=True,
                    profileMatches=True if PROFILE in paths else None, bodySHA256=sha256(raw).hexdigest(),
                    courses=describe(data, self.uid, self.peer.uid if case else None))

    def observe(self, view, action, courses, supplied, prior, case):
        p = self.page
        retry = p.locator("#" + RETRIES[view])
        p.locator(READY[view] + ",#" + RETRIES[view]).first.wait_for()
        if view == "today":
            expect(p.locator("#sail")).to_be_visible()
        p.wait_for_function("() => __owners.pending === 0")
        p.evaluate("() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(() => done())))")
        record = self.record(view, action, courses, supplied, case)
        if p.locator("#marksNote").is_visible():
            expect(p.locator("#marksNote")).to_have_attribute("aria-expanded", "false")
            p.locator("#marksNote").click()
            expect(p.locator("#revealed .score")).to_be_visible()
            expect(p.locator('#revealedNote a[href^="#/student/courses/"]')).to_have_attribute(
                "href", self.routes["detail"])
        button = p.locator("#print-report")
        if button.is_visible() and button.is_enabled():
            button.click()
        ui = p.evaluate(READ)
        ui.update(printCalls=p.evaluate("__owners.calls") - prior, retry="", warning="", printMediaRows=0)
        if retry.is_visible() and retry.is_enabled():
            ui.update(retry=retry.inner_text().strip(),
                      warning=retry.locator("..").locator("p").inner_text().strip())
        identity = "".join(p.locator(".study-kicker,#transcript header p,.grade-ticket footer").all_inner_texts())
        ui.update(nameShown=self.profile["name"] in identity, snoShown=self.profile["sno"] in identity)
        if view == "report":
            p.emulate_media(media="print")
            ui["printMediaRows"] = p.locator("#transcript tbody tr:visible").count()
            p.emulate_media(media="screen")
        return dict(record, ui=ui)

    def quick(self, action, case=None):
        p = self.page
        prior = p.evaluate("__owners.calls")
        supplied = self.payload(case) if case else None
        if case:
            p.route(self.base + COURSES, lambda route: route.fulfill(
                status=200, content_type="application/json", body=supplied), times=1)
        with p.expect_response(self.base + COURSES) as courses:
            p.keyboard.press("Control+k")
        query = p.locator("#command-query")
        expect(query).to_be_focused()
        expect(p.locator("#command-load")).not_to_contain_text("正在读取课程")
        p.wait_for_function("() => __owners.pending === 0")
        status = p.locator("#command-load").inner_text().strip()
        matches = {}
        for term in ("DB-201", "JAVA2026A", "PY-301", "WEB-101"):
            query.fill(term)
            rows = p.locator("#command-results [role=option] span")
            matches[term] = rows.all_inner_texts()
            if not matches[term]:
                expect(p.locator(".command-empty")).to_be_visible()
                query.press("Enter")
                expect(query).to_be_focused()
        if self.width == 1280 and self.alias == "B" and (case == "swap" or action == "reopen-swap"):
            name = "1280-quick-swap" + ("-restored" if not case else "") + ".png"
            path = self.folder / name
            p.locator(".command-panel .modal").screenshot(path=path, animations="disabled")
            self.photos[name] = digest(path)
        query.fill("账号与安全")
        navigation = p.locator("#command-results [role=option] strong").all_inner_texts()
        query.press("Escape")
        expect(query).not_to_be_visible()
        record = self.record("quick", action, courses.value, supplied, case)
        ui = dict(status=status, matches=matches, navigation=navigation, pending=p.evaluate("__owners.pending"),
                  printCalls=p.evaluate("__owners.calls") - prior)
        return dict(record, ui=ui)

    def read(self, view, action, case=None):
        p = self.page
        supplied = self.payload(case) if case else None
        prior = p.evaluate("__owners.calls") if action != "reload" else 0
        if case:
            p.route(self.base + COURSES, lambda route: route.fulfill(
                status=200, content_type="application/json", body=supplied), times=1)
        with ExitStack() as events:
            courses = events.enter_context(p.expect_response(self.base + COURSES))
            if view != "today":
                profile = events.enter_context(p.expect_response(self.base + PROFILE))
            if action == "reload":
                actor = events.enter_context(p.expect_response(self.base + ACTOR))
                p.reload(wait_until="domcontentloaded")
            elif action == "retry":
                p.locator("#" + RETRIES[view]).click()
            else:
                assert action == "open" and case is None
                p.goto(self.base + "/" + self.routes[view])
        if view != "today":
            assert profile.value.json() == self.profile
        if action == "reload":
            self.check_actor(actor.value.json())
        return self.observe(view, action, courses.value, supplied, prior, case)

    def photo(self, view, case, restored=False):
        if case != "swap" or self.alias != "A" or (self.width, view) not in ((320, "report"), (1280, "today")):
            return
        name = f"{self.width}-{view}-swap" + ("-restored" if restored else "") + ".png"
        path = self.folder / name
        target = "#report-host" if view == "report" else ".notation"
        mask = self.page.locator("#transcript header p,#transcript tbody td:last-child")
        self.page.locator(target).screenshot(path=path, animations="disabled", mask=[mask], mask_color="#d5d5d5")
        self.photos[name] = digest(path)

    def run(self, peer):
        self.peer = peer
        assert self.uid != peer.uid and self.db["courseId"] == peer.db["courseId"]
        assert self.profile["classId"] == peer.profile["classId"]
        pages = {}
        self.page.bring_to_front()
        print(self.width, self.alias, "quick", flush=True)
        pages["quick"] = dict(control=self.quick("open"), tests={})
        for case in CASES:
            row = dict(attempt=self.quick("open", case))
            if case != "ownEmpty":
                row["recovery"] = self.quick("reopen-" + case)
            pages["quick"]["tests"][case] = row
        for view in RETRIES:
            print(self.width, self.alias, view, flush=True)
            control = self.initial if view == "grades" else self.read(view, "open")
            tests = {}
            for case in CASES:
                attempt = self.read(view, "reload", case)
                self.photo(view, case)
                tests[case] = dict(attempt=attempt)
                if case != "ownEmpty":
                    method = "retry" if attempt["ui"]["retry"] else "reload"
                    tests[case]["recovery"] = self.read(view, method)
                    self.photo(view, case, restored=True)
            pages[view] = dict(control=control, tests=tests)
        self.page.context.close()
        result = dict(width=self.width, actor=self.alias, pages=pages, errors=self.errors,
                      photos=self.photos, cancelledLive=self.aborted_live)
        raw = json.dumps(result, ensure_ascii=False)
        assert all(s not in raw for s in (self.uid, self.profile["sno"], self.profile["name"]))
        return result


def main(stage, jar, target):
    assert Path.cwd() == server.BACKEND and stage in ("before", "after")
    assert not target.exists() and target.parent.is_dir()
    server.assert_runtime_fixture_free(jar)
    files = [jar, server.FIXTURE, Path(__file__)]
    build, fixture, script = map(digest, files)
    with TemporaryDirectory(dir=target.parent) as temp:
        os.environ.update(TEMP=temp, TMP=temp, TMPDIR=temp)
        local, folder = Path(temp) / "app.jar", Path(temp) / "results"
        folder.mkdir()
        copyfile(jar, local)
        assert digest(local) == build
        with server.test_server(jar=local, verification_fixture=True) as base, sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge")
            context = browser.new_context()
            with ZipFile(local) as archive:
                for asset in ("index.html", "api.js", "app.js", "student-catalog.js", "learning.js",
                              "gradebook.js", "daybook.js", "interactions.js"):
                    response = context.request.get(base + "/" + asset)
                    assert response.status == 200 and response.body() == archive.read("BOOT-INF/classes/static/" + asset)
            context.close()
            visits = []
            for width in (320, 1280):
                a, b = [Visit(browser, base, width, key, folder) for key in ("A", "B")]
                visits.extend([a.run(b), b.run(a)])
            data = dict(stage=stage, jar=build, fixture=fixture, script=script, db="H2", engine="msedge",
                        browser=browser.version, playwright=version("playwright"),
                        utc=datetime.now(timezone.utc).isoformat(), visits=visits)
            browser.close()
        assert list(map(digest, files)) == [build, fixture, script]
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
