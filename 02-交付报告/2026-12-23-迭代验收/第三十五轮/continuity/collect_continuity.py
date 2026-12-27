"""Run against a private H2 fixture. Only sanitized observations are written."""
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

sys.dont_write_bytecode = True
sys.modules["_wmi"] = None
HERE = Path(__file__).resolve().parent
BACKEND = HERE.parents[3] / "backend"
WORK = BACKEND / "target/score-main/late35"
for key in list(os.environ):
    if key.upper() not in {"SYSTEMROOT", "WINDIR", "COMSPEC", "PATH", "PATHEXT", "TEMP", "TMP",
                           "USERPROFILE", "LOCALAPPDATA", "JAVA_HOME", "SYSTEMDRIVE", "PROGRAMDATA",
                           "APPDATA", "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMW6432"}:
        del os.environ[key]
sys.path.insert(0, str(BACKEND / "tools"))
from enterprise_ui_test import STUDENT, login
import local_test_server as server
from playwright.sync_api import expect, sync_playwright

COURSES = "/api/student/courses"
SEARCH = "#student-course-search"
ROWS = ".student-courses tbody tr:visible"
RETRY = {"report": "report", "included": "detail", "excluded": "detail", "today": "letter"}
TARGET = {"included": "DB-201", "excluded": "JAVA2026A"}
ERROR = "课程数据不完整或存在冲突，请重试。"

# The one armed fetch always uses the real transport. Observe the application's own
# response.text() call and the request boundary's final pending-count notification.
PROBE = """(() => {
  const p = window.__late35 = {pending:null, prints:0, armed:false, events:[], focus:[]};
  window.print = () => { p.prints++; };
  const page = () => location.hash.split('/').pop();
  const log = (name, extra={}) => p.events.push({name, page:page(), ...extra});
  const label = n => n.id || (n.matches('.rail a') ? n.hash.split('/').pop() : n.tagName);
  p.active = () => label(document.activeElement);
  document.addEventListener('focusin', e => { if(p.watching) p.focus.push(label(e.target)); },true);
  document.addEventListener('folio:requests', e => {
    p.pending = e.detail.pending;
    if (p.read) { p.read=false; log('settled',{pending:p.pending}); }
  });
  const fetch0 = window.fetch.bind(window);
  window.fetch = async (path, init) => {
    if (!p.armed || path !== '/api/student/courses' || init?.method !== 'GET') return fetch0(path,init);
    p.armed=false;
    const {signal,...options} = init;
    log('start',{aborted:signal.aborted});
    signal.addEventListener('abort',()=>log('abort'),{once:true});
    const response = await fetch0(path, options);
    log('headers',{status:response.status});
    const read = response.text.bind(response);
    response.text = async () => {
      const text = await read();
      log('body',{rows:JSON.parse(text).items.map(x=>[x.code,x.score])});
      p.read=true;
      return text;
    };
    return response;
  };
  p.watch = () => {
    log('release');
    p.watching=true;
    p.focus=[];
    p.original=document.activeElement;
    p.node=document.querySelector('.study-index,.sk-row');
    p.edits=0;
    p.observer=new MutationObserver(changes=>{p.edits+=changes.length;});
    p.observer.observe(document.querySelector('.body-inner'),{childList:true,subtree:true,characterData:true});
  };
  p.stop = () => {
    p.observer.disconnect();
    p.watching=false;
    return {events:p.events, focus:p.focus, sameFocus:p.original===document.activeElement,
            sameNode:p.node.isConnected, edits:p.edits};
  };
})();"""
SNAP = """() => ({
    page:location.hash.split('/').pop(), active:document.querySelector('.rail a[aria-current]').hash.split('/').pop(),
    title:document.querySelector('.study-title h1')?.textContent ?? null,
    focus:__late35.active(), pending:__late35.pending, loading:!!document.querySelector('.sk-row'),
    search:document.querySelector('#student-course-search')?.value ?? null,
    errors:document.querySelectorAll('.study-error').length,
    rows:[...document.querySelectorAll('.student-courses tbody tr')].filter(r=>r.getClientRects().length)
        .map(r=>['small','.result-number','.chip'].map(q=>r.querySelector(q).innerText.trim().split(' · ')[0]))
})"""


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def redact(data):
    keys = ("code", "score", "statusLabel", "publishStatus", "passStatus", "publishedAt")
    return dict({k: data[k] for k in ("filter", "matchedOf", "total", "passLine") if k in data},
                items=[{k: row.get(k) for k in keys} for row in data["items"]])


class Visit:
    def __init__(self, browser, base, width, folder):
        self.width, self.folder, self.photos, self.errors = width, folder, {}, []
        self.url = base + COURSES
        self.page = p = browser.new_page(viewport={"width": width, "height": 920}, locale="zh-CN")
        p.set_default_timeout(20000)
        p.add_init_script(PROBE)
        p.on("pageerror", lambda _: self.errors.append("page"))
        p.on("requestfailed", lambda req: self.errors.append("courses") if req.url == self.url else None)
        p.goto(base + "/#/login")
        with p.expect_response(self.url) as full, p.expect_response(base + "/api/me") as identity:
            login(p, STUDENT)
        assert identity.value.status == 200 and identity.value.json()["role"] == "STUDENT"
        assert full.value.status == 200 and full.value.request.method == "GET"
        self.full = full.value.json()
        expect(p.locator(ROWS)).to_have_count(4)
        self.idle()
        filtered = p.request.get(self.url + "?status=FAILED", headers={"X-SMS-Client": "browser"})
        assert filtered.status == 200
        self.subset = filtered.json()
        assert self.subset["items"] == [i for i in self.full["items"] if i["passStatus"] == "FAILED"]
        self.ids = {i["courseId"]: i["code"] for i in self.full["items"]}

    def idle(self, count=0):
        self.page.wait_for_function("n=>__late35.pending===n", arg=count)

    def shot(self, name, selector):
        photo = f"{self.width}-{name}.png"
        path = self.folder / photo
        self.page.locator(selector).screenshot(path=path, animations="disabled",
            mask=[self.page.locator(".userbar:visible,.study-kicker:visible")], mask_color="#d5d5d5")
        self.photos[photo] = digest(path)

    def nav(self, dest):
        self.page.locator(f'.rail a[href="#/student/{dest}"]').click()

    def grade(self):
        p = self.page
        if not p.url.endswith("#/student/grades"):
            self.nav("grades")
        expect(p.locator(ROWS)).to_have_count(4)
        self.idle()

    def open(self, case, stage):
        p = self.page
        if case == "command":
            p.keyboard.press("Control+k")
        elif stage == "recovery":
            p.locator("#retry-" + RETRY[case]).click()
        elif case == "today":
            self.nav("today")
        elif case == "report":
            p.locator('.study-links a[href="#/student/report"]').click()
        else:
            p.locator(ROWS).filter(has_text=TARGET[case]).locator(".row-link").click()

    def result(self, case, stage):
        p = self.page
        bad = stage == "blocked"
        if bad:
            p.route(self.url, lambda route: route.fulfill(status=200, json=self.subset), times=1)
        with p.expect_response(self.url) as observed:
            self.open(case, stage)
        response = observed.value
        data = response.json()
        assert data == (self.subset if bad else self.full)
        assert response.status == 200 and response.request.method == "GET" and response.url == self.url
        record = dict(status=response.status, method=response.request.method,
                      endpoint=COURSES, payload="subset" if bad else "full")
        if case == "command":
            load = p.locator("#command-load")
            expect(load).to_contain_text(ERROR if bad else "页面与课程")
            record["message"] = load.inner_text()
            query = p.locator("#command-query")
            options = p.locator("#command-results [role=option]")
            query.fill("我的成绩")
            record["navigation"] = options.locator("strong").all_inner_texts()
            counts = record["search"] = {}
            for code in self.ids.values():
                query.fill(code)
                counts[code] = options.locator("span").all_inner_texts()
            if bad and self.width == 1280:
                self.shot("command", ".command-panel .modal")
            p.keyboard.press("Escape")
            expect(query).not_to_be_visible()
        else:
            retry = p.locator("#retry-" + RETRY[case])
            if bad:
                expect(retry).to_be_visible()
                record["retry"] = retry.inner_text()
                record["message"] = retry.locator("..").locator("p").inner_text().splitlines()[0]
                if case == "report" and self.width == 320:
                    self.shot("report", ".shell")
            if case == "report":
                before = p.evaluate("__late35.prints")
                if not bad:
                    p.locator("#print-report").click()
                record.update(printCalls=p.evaluate("__late35.prints") - before,
                              printButton=p.locator("#print-report").count(), papers=p.locator("#transcript").count(),
                              rows=p.locator("#transcript tbody tr").evaluate_all(
                                  "rs=>rs.map(r=>['small','.score-num','td:nth-child(3)'].map(q=>r.querySelector(q).innerText))"))
            elif case in TARGET:
                if not bad:
                    expect(p.locator("#student-course-detail")).to_be_visible()
                record.update(target=self.ids[p.url.split("/")[-1]],
                              articles=p.locator("#student-course-detail").count(),
                              missing=p.locator("#detail-back").count(),
                              code=p.locator(".detail-facts dd:first-of-type").first.all_inner_texts(),
                              score=p.locator("#detail-score").all_inner_texts(),
                              unpublished=p.locator(".grade-ticket.unpublished").count())
            else:
                expect(p.locator("#sail")).to_be_visible()
                if not bad:
                    p.locator("#marksNote").click()
                    expect(p.locator("#revealed .score")).to_be_visible()
                links = p.locator('#revealedNote a[href^="#/student/courses/"]').evaluate_all(
                    "as=>as.map(a=>a.hash.split('/').pop())")
                record.update(days=p.locator("[data-day]").count(), reminders=p.locator("#marksNote").count(),
                              links=[self.ids[k] for k in links], scores=p.locator("#revealed .score").all_inner_texts(),
                              empty=p.locator(".notation > .noteexplain:not(#sealedNote)").count())
            record["retryCount"] = retry.count()
        self.idle()
        record["layout"] = p.evaluate("[innerWidth,document.documentElement.scrollWidth]")
        return record

    def journey(self, case):
        print(self.width, case, flush=True)
        self.grade()
        control = self.result(case, "control")
        self.grade()
        blocked = self.result(case, "blocked")
        recovery = self.result(case, "recovery")
        assert control == recovery
        return dict(control=control, blocked=blocked, recovery=recovery)


    def delayed(self, origin, order):
        print(self.width, origin, order, flush=True)
        p = self.page
        dest = "grades" if origin == "courses" else "courses"
        if not p.url.endswith("#/student/" + origin):
            self.nav(origin)
        search = p.locator(SEARCH)
        search.fill("DB-201")
        expect(p.locator(ROWS)).to_have_count(1)
        self.idle()
        held = []

        def pause(route):
            held.append(route)

        def release(index):
            req = held[index].request
            assert req.method == "GET" and req.url == self.url
            with p.expect_response(lambda resp: resp.request is req) as sent:
                held[index].continue_()
            assert sent.value.status == 200 and sent.value.json() == self.full
            return sent.value.status

        p.route(self.url, pause)
        p.evaluate("() => {__late35.events=[]; __late35.armed=true;}")
        with p.expect_request(self.url) as first:
            p.locator("#refresh-grades").click()
        expect(p.locator(".sk-row").first).to_be_visible()
        self.idle(1)
        assert len(held) == 1 and held[0].request is first.value
        waiting = p.evaluate(SNAP)
        with p.expect_request(self.url) as second:
            self.nav(dest)
        self.idle(1)
        assert len(held) == 2 and held[1].request is second.value
        assert first.value is not second.value
        if order == "newFirst":
            new_status = release(1)
            search.fill("PY-301")
            expect(p.locator(ROWS)).to_have_count(1)
            self.idle()
        else:
            p.locator('.rail a[href="#/student/today"]').focus()
        before = p.evaluate(SNAP)
        p.evaluate("__late35.watch()")
        old_status = release(0)
        p.wait_for_function("()=>__late35.events.at(-1)?.name==='settled'")
        p.wait_for_timeout(350)
        trace = p.evaluate("__late35.stop()")
        after = p.evaluate(SNAP)
        if order == "oldFirst":
            new_status = release(1)
            expect(search).to_be_visible()
            self.idle()
        elif self.width == 320 and dest == "grades":
            self.shot("late-grades", ".shell")
        final = p.evaluate(SNAP)
        p.unroute(self.url, pause)
        return dict(origin=origin, destination=dest, order=order, oldHTTP=old_status, newHTTP=new_status,
                    waiting=waiting, before=before, trace=trace, after=after, final=final)

    def run(self):
        journeys = {case: self.journey(case) for case in [*RETRY, "command"]}
        late = [self.delayed(origin, order) for origin in ("grades", "courses")
                for order in ("newFirst", "oldFirst")]
        self.page.close()
        return dict(width=self.width, full=redact(self.full), subset=redact(self.subset), journeys=journeys,
                    late=late, photos=self.photos, errors=self.errors)


def main(jar, target):
    assert not target.exists()
    WORK.mkdir(exist_ok=True, parents=True)
    server.assert_runtime_fixture_free(jar)
    build, fixture, script = digest(jar), digest(server.FIXTURE), digest(Path(__file__))
    with TemporaryDirectory(dir=WORK) as td:
        folder = Path(td) / "observations"
        folder.mkdir()
        local = Path(td) / "test.jar"
        shutil.copyfile(jar, local)
        assert digest(local) == build
        with server.test_server(jar=local, verification_fixture=True) as base, sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge")
            data = dict(jar=build, fixture=fixture, script=script, engine="msedge", browser=browser.version,
                        playwright=version("playwright"), utc=datetime.now(timezone.utc).isoformat(), db="H2",
                        visits=[Visit(browser, base, width, folder).run() for width in (320, 1280)])
            browser.close()
        assert (build, fixture, script) == (digest(jar), digest(server.FIXTURE), digest(Path(__file__)))
        raw = json.dumps(data, ensure_ascii=False, indent=2)
        assert all(s not in raw for s in [*STUDENT, "Authorization", "127.0.0.1", "Bearer ", "Cookie", "csrf"])
        (folder / "evidence.json").write_text(raw + "\n", encoding="utf8", newline="\n")
        folder.rename(target)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 3:
        raise SystemExit("Use python -B -X utf8 collect_continuity.py JAR NEW_DIRECTORY without -O")
    try:
        main(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
    except Exception as exc:
        print(type(exc).__name__, [(f.name, f.lineno) for f in traceback.extract_tb(exc.__traceback__)
                                   if Path(f.filename).resolve() == Path(__file__).resolve()])
        sys.exit(1)
