"""Observe a loopback teaching instance in Edge. Run from backend/ without -O."""
from contextlib import nullcontext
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

ME, COURSES = "/api/student/me", "/api/student/courses"
ROWS = ".student-courses tbody tr:visible"
INVALID = ("noContent", "object", "noName", "emptySno", "noClass", "foreignId", "classConflict")
RETRY = {"report": "#retry-report", "detail": "#retry-detail", "today": "#retry-letter"}
INIT = """(() => {
  const stats = window.__probe36 = {prints:0, pending:null};
  document.addEventListener('folio:requests', e => { stats.pending=e.detail.pending; });
  window.print = () => { stats.prints++; };
})();"""


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def sample(real, case):
    if case == "noContent":
        return None
    if case == "object":
        return {}
    profile = real.copy()
    if case == "noName":
        del profile["name"]
    elif case == "emptySno":
        profile["sno"] = ""
    elif case == "noClass":
        profile.update(classId=None, className=None)
    elif case == "foreignId":
        profile["studentId"] = "stu_9999"
        assert profile["studentId"] != real["studentId"]
    elif case == "classConflict":
        profile["classLabel"] = "未分班"
    elif case == "unassigned":
        profile.update(classId=None, className=None, classLabel="未分班")
    else:
        assert case in ("normal", "subset")
    return profile


def describe(profile, real):
    """Preserve the six fields' presence and relationships, never their values."""
    if profile is None:
        return "noContent"
    def state(k):
        if k not in profile:
            return "absent"
        if profile[k] is None:
            return "null"
        if not profile[k]:
            return "empty"
        if k == "classLabel" and profile[k] == "未分班":
            return "unassigned"
        return "same" if profile[k] == real.get(k) else "different"
    return {k: state(k) for k in ("studentId", "name", "sno", "classId", "className", "classLabel")}


class Visit:
    def __init__(self, browser, base, width, output):
        self.width, self.output = width, output
        self.me_url, self.course_url = base + ME, base + COURSES
        self.errors, self.faults, self.photos = [], [], {}
        self.page = p = browser.new_page(viewport={"width": width, "height": 920},
                                         locale="zh-CN", reduced_motion="reduce")
        p.set_default_timeout(15000)
        p.add_init_script(INIT)
        p.on("pageerror", lambda e: self.errors.append(e.name))
        p.on("console", lambda msg: self.faults.append("console") if msg.type == "error" else None)
        p.on("response", lambda r: self.faults.append(r.status) if r.status >= 400 else None)
        p.on("requestfailed", lambda r: self.faults.append("request") if r.url in
             (self.me_url, self.course_url) else None)
        p.goto(base + "/#/login")
        with p.expect_response(base + "/api/me") as who, p.expect_response(self.me_url) as me, \
                p.expect_response(self.course_url) as full:
            login(p, STUDENT)
        assert who.value.status == me.value.status == full.value.status == 200
        user = who.value.json()
        self.real, self.full = me.value.json(), full.value.json()
        assert user["role"] == "STUDENT" and user["userId"] == self.real["studentId"]
        assert all(isinstance(self.real[k], str) and self.real[k].strip()
                   for k in ("studentId", "name", "sno", "classId", "className"))
        assert "classLabel" not in self.real
        self.grades()
        filtered = p.request.get(self.course_url + "?status=FAILED", headers={"X-SMS-Client": "browser"})
        assert filtered.status == 200
        self.subset = filtered.json()
        assert self.subset == dict(filter="FAILED", total=2, matchedOf=4, passLine=60,
                                   items=[i for i in self.full["items"] if i["passStatus"] == "FAILED"])
        self.ids = {i["courseId"]: i["code"] for i in self.full["items"]}
        assert self.full["total"] == len(self.ids) == 4 and self.full["passLine"] == 60
        assert not self.errors

    def idle(self):
        self.page.wait_for_function("() => __probe36.pending === 0")
        self.page.evaluate("() => new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(()=>done())))")

    def grades(self):
        p = self.page
        if not p.url.endswith("#/student/grades"):
            p.locator('.rail a[href="#/student/grades"]').click()
        expect(p.locator(ROWS)).to_have_count(4)
        self.idle()

    def photo(self, key, selector):
        name = f"{self.width}-{key}.png"
        path = self.output / name
        mask = self.page.locator(".userbar,.study-kicker,#transcript header p,#transcript tbody td:last-child")
        self.page.locator(selector).screenshot(path=path, animations="disabled", mask=[mask], mask_color="#d5d5d5")
        self.photos[name] = digest(path)

    def open(self, view, retry):
        p = self.page
        if retry:
            p.locator(RETRY[view]).click()
        elif view == "report":
            p.locator('.study-links a[href="#/student/report"]').click()
        elif view == "detail":
            p.locator(ROWS).filter(has_text="DB-201").locator(".row-link").click()
        else:
            p.locator('.rail a[href="#/student/today"]').click()

    def read(self, view, case, retry=False):
        if not retry:
            self.grades()
        p = self.page
        expected = sample(self.real, case)
        requested = view != "today"
        if case == "subset":
            p.route(self.course_url, lambda route: route.fulfill(status=200, json=self.subset), times=1)
        elif case != "normal":
            reply = {"status": 204} if expected is None else {"status": 200, "json": expected}
            p.route(self.me_url, lambda route: route.fulfill(**reply), times=1)
        calls = p.evaluate("__probe36.prints")
        with p.expect_response(self.course_url) as courses, \
                (p.expect_response(self.me_url) if requested else nullcontext()) as profile:
            self.open(view, retry)
        received = courses.value
        assert received.request.method == "GET" and received.status == 200
        data = received.json()
        assert data == (self.subset if case == "subset" else self.full)
        record = {"courses": {"http": received.status, "total": data["total"],
                              "filter": data.get("filter"), "matchedOf": data.get("matchedOf")}}
        if requested:
            response = profile.value
            assert response.request.method == "GET" and response.status == (204 if expected is None else 200)
            current = None if response.status == 204 else response.json()
            assert current == expected
            record["profile"] = dict(http=response.status, fields=describe(current, self.real))
        self.idle()
        if view == "today":
            expect(p.locator("#sail")).to_be_visible()
            if p.locator("#marksNote").is_visible():
                p.locator("#marksNote").click()
                expect(p.locator("#revealed .score")).to_be_visible()
        action = p.locator("#print-report")
        if action.is_visible() and action.is_enabled():
            action.click()
        button = p.locator(RETRY[view])
        visible = button.is_visible() and button.is_enabled()
        warning = button.locator("..").locator("p").inner_text().strip() if visible else ""
        text = p.locator("#main-content").inner_text()
        record.update(retry=button.inner_text() if visible else "", warning=warning,
                      networkFailure="连接失败" in text, pageErrors=self.errors[:],
                      pending=p.evaluate("__probe36.pending"), skeleton=p.locator(".sk-row").count(),
                      layout=p.evaluate("[innerWidth, document.documentElement.scrollWidth]"),
                      printButton=action.count(), printCalls=p.evaluate("__probe36.prints") - calls,
                      papers=p.locator("#transcript").count(), articles=p.locator("#student-course-detail").count(),
                      scores=p.locator(".score-num,#detail-score,#revealed .score").all_inner_texts(),
                      visibleScores=p.locator(".score-num:visible,#detail-score:visible,#revealed .score:visible").count())
        self.errors.clear()
        if view == "report":
            record["rows"] = p.locator("#transcript tbody tr").evaluate_all(
                "rs=>rs.map(r=>['small','.score-num','td:nth-child(3)'].map(q=>r.querySelector(q).innerText.trim()))")
            header = p.locator("#transcript header p").all_inner_texts()
            identity = header[0] if header else ""
            label = identity.split("／")[-1].strip()
            p.emulate_media(media="print")
            record["printRows"] = p.locator("#transcript tbody tr:visible").count()
            p.emulate_media(media="screen")
        elif view == "detail":
            assert self.ids[p.url.split("/")[-1]] == "DB-201"
            record["missing"] = p.locator("#detail-back").count()
            record["codes"] = p.locator(".detail-facts div:first-child dd").all_inner_texts()
            identity = "".join(p.locator(".grade-ticket footer").all_inner_texts())
            label = "".join(p.locator(".detail-facts div:nth-child(2) dd").all_inner_texts()).strip()
        else:
            links = p.locator('#revealedNote a[href^="#/student/courses/"]').evaluate_all(
                "as=>as.map(a=>a.hash.split('/').pop())")
            record.update(days=p.locator("[data-day]").count(), reminders=p.locator("#marksNote").count(),
                          links=[self.ids[key] for key in links],
                          empty=p.locator(".notation > .noteexplain:not(#sealedNote)").count())
        if requested:
            record.update(nameShown=self.real["name"] in identity, snoShown=self.real["sno"] in identity,
                          affiliation=("assigned" if label == self.real["className"] else
                                       "unassigned" if label == "未分班" else "other" if label else "absent"))
        return record

    def run(self):
        control = {view: self.read(view, "normal") for view in RETRY}
        results = []
        for view in RETRY:
            for case in (("subset",) if view == "today" else (*INVALID, "unassigned", "subset")):
                print(self.width, view, case, flush=True)
                attempt = self.read(view, case)
                row = dict(view=view, case=case, attempt=attempt)
                if self.width == 320 and view == "report" and case == "object":
                    self.photo("object", "#report-host")
                if self.width == 1280 and view == "today":
                    self.photo("subset", ".notation")
                if case != "unassigned":
                    retry = bool(attempt["retry"])
                    row["method"] = "retry" if retry else "reopen"
                    row["recovery"] = self.read(view, "normal", retry=retry)
                    if self.width == 320 and view == "report" and case == "object":
                        self.photo("recovered", "#report-host")
                results.append(row)
        self.page.close()
        assert not self.errors
        payload = dict(width=self.width, accountMatches=True, controls=control, observations=results,
                       full=[[i["code"], i["score"]] for i in self.full["items"]],
                       subset=[i["code"] for i in self.subset["items"]], photos=self.photos, faults=self.faults)
        assert not any(value in json.dumps(payload, ensure_ascii=False) for value in self.real.values() if value)
        return payload


def main(stage, jar, target):
    assert stage in ("before", "after") and not target.exists() and target.parent.is_dir()
    assert Path.cwd().resolve() == server.BACKEND
    server.assert_runtime_fixture_free(jar)
    build, fixture, script = digest(jar), digest(server.FIXTURE), digest(Path(__file__))
    with TemporaryDirectory(dir=target.parent) as temp:
        folder = Path(temp) / "output"
        folder.mkdir()
        local = Path(temp) / "test.jar"
        copyfile(jar, local)
        assert digest(local) == build
        with server.test_server(jar=local, verification_fixture=True) as base, sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge")
            context = browser.new_context()
            with ZipFile(local) as archive:
                for asset in ("index.html", "api.js", "app.js", "student-catalog.js", "learning.js",
                              "gradebook.js", "daybook.js"):
                    response = context.request.get(base + "/" + asset)
                    assert response.status == 200 and response.body() == archive.read("BOOT-INF/classes/static/" + asset)
            context.close()
            data = dict(stage=stage, jar=build, fixture=fixture, script=script, browser=browser.version,
                        engine="msedge", db="H2", utc=datetime.now(timezone.utc).isoformat(),
                        playwright=version("playwright"),
                        visits=[Visit(browser, base, w, folder).run() for w in (320, 1280)])
            browser.close()
        assert (build, fixture, script) == (digest(jar), digest(server.FIXTURE), digest(Path(__file__)))
        raw = json.dumps(data, ensure_ascii=False, indent=2)
        assert all(s not in raw for s in [*STUDENT, "Authorization", "127.0.0.1", "Bearer ", "Cookie", "csrf"])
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
