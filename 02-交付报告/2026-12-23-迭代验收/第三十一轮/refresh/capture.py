"""Exercise one read across a completed refresh, then an edit followed by keyboard focus return."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import traceback
from urllib.parse import urlsplit

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "approval"))
from collect import (
    COURSE, DRAFT, INCOMING, Desk, button, digest, enter, expect, fixture, prepare, segment,
    server, sha, sync_playwright,
)

INITIAL = "253731a8ac6cf426affe5ecf10bd4f2452863cd42c43b4751ecb1a370ace90da"
UPDATED = "核实时间后再确认教室"


class Review(Desk):
    def busy(self):
        return self.search.get_attribute("aria-busy") == "true"

    def begin(self, old):
        self.order = old
        self.send("first", "search", 1)
        self.deliver("first")
        self.shown("initial", 1)

    def refresh(self):
        self.p.bring_to_front()
        self.send("older", "next", 2)
        self.send("refresh", "search", 1)
        self.deliver("refresh")
        self.shown("refreshed", 1)
        self.events["busyAfterRefresh"] = self.busy()
        assert not self.events["busyAfterRefresh"]

    def recheck(self, order, initial):
        self.p.bring_to_front()
        old = self.order
        self.order = order
        self.send("recheck", "next", 2)
        assert len(self.steps["recheck"]["reads"]) == (0 if initial else 1)
        self.deliver("older")
        self.events["busyAfterOlder"] = self.busy()
        assert self.events["busyAfterOlder"] != initial
        if initial:
            self.order = old
            self.shown("stale", 2)
            self.order = order
            self.capture(self.p.locator(".ac-finder"), "outcome")
            self.press("Escape")
            self.local("dismissed", "已返回申请第")
            self.deliver("recheck")
        else:
            ids = self.items.evaluate_all("els=>els.map(e=>e.dataset.approvedApplication)")
            assert ids == segment(old, 1)
            self.events["visibleWhileWaiting"] = list(map(digest, ids))
            self.mark("waiting:recheck")
            self.deliver("recheck")
            self.local("changed", "补课结果已变化")
            self.capture(self.p.locator(".ac-finder"), "outcome")
        self.send("restart", "search", 1)
        self.deliver("restart")
        self.shown("restarted", 1)
        self.send("second", "next", 2)
        self.deliver("second")
        self.shown("second", 2)
        self.capture(self.items.first, "second")
        self.press("Escape")
        self.local("beforeEdit", "已返回申请第")

    def note(self, name, control):
        focus = self.input if control == "draft" else self.search
        self.focus(focus)
        expect(self.results).to_have_count(0)
        expect(self.input).to_have_value(UPDATED)
        expect(self.find).to_have_value(COURSE)
        self.views[name] = dict(focus=control, draft=digest(self.input.input_value()),
                                query=self.find.input_value(), status=self.status.inner_text(), busy=self.busy())
        self.mark("local:" + name)

    def edit(self, initial):
        self.send("lookup", "search", 1, ("click",))
        self.input.fill(UPDATED)
        self.input.scroll_into_view_if_needed()
        self.note("typed", "draft")
        self.capture(self.input, "draft")
        for turns in range(1, 12):
            self.press("Shift+Tab")
            if self.search.evaluate("e=>e===document.activeElement"):
                break
        self.events["shiftTabs"] = turns
        self.note("returned", "search")
        assert self.busy() == initial
        self.deliver("lookup")
        if initial:
            self.shown("displaced", 1)
            self.capture(self.items.first, "focus")
            self.press("Escape")
            self.local("restored", "已返回申请第", draft=UPDATED)
        else:
            self.note("preserved", "search")
            self.capture(self.p.locator(".ac-finder"), "focus")
        # An explicit new lookup is allowed, and must send a separate request.
        self.send("explicit", "search", 1)
        self.deliver("explicit")
        self.shown("explicit", 1)
        self.press("Escape")
        self.local("final", "已返回申请第", draft=UPDATED)
        assert not self.held and not self.writes and not self.queue
        self.events["deskWrites"] = len(self.writes)
        assert len(self.sent) == sum(len(step["reads"]) for step in self.steps.values())
        return self.events


def exercise(browser, url, folder, api, initial, errors):
    original, incoming, finish = prepare(api, url)
    order = [original] + [f"{n:032d}" for n in range(501, 0, -1)]
    desks = []
    for width in (320, 1280):
        page, actor = enter(browser, url, "a", width, errors)
        desk = Review(page, actor, folder)
        desk.begin(order)
        desks.append(desk)
    # Complete all logins before holding a browser request. The app's normal timeout still applies.
    b, operator = enter(browser, url, "b", 1280, errors)
    row = b.locator("article.ac-request").filter(has_text=INCOMING)
    row.locator("textarea").fill("已核对，允许补课")
    endpoint = "/api/academic/requests/" + incoming + "/decision"
    for desk in desks:
        desk.refresh()
    b.bring_to_front()
    for desk in desks:
        desk.mark("B:submit")
    with b.expect_response(lambda r: urlsplit(r.url).path == endpoint) as approved:
        button(row, "通过").click()
    reply = approved.value
    assert reply.status == 200 and reply.request.method == "POST" and reply.json()["status"] == "APPROVED"
    outcome = finish(operator)
    for desk in desks:
        desk.mark("B:readback")
    outcome.update(http=reply.status, request=digest(reply.headers["x-request-id"]))
    for desk in desks:
        desk.recheck([incoming, *order], initial)
    samples = []
    for desk in desks:
        desk.p.bring_to_front()
        samples.append(desk.edit(initial))
        print(desk.width, "reads", len(desk.sent), "return keys", desk.events["shiftTabs"], flush=True)
    return outcome, samples


def run(jar, output):
    signature = sha(jar)
    server.assert_runtime_fixture_free(jar)
    assert not output.exists()
    output.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory() as tmp:
        temp = Path(tmp)
        folder = temp / "evidence"
        folder.mkdir()
        copied = Path(shutil.copyfile(jar, temp / "app.jar"))
        seed = server.FIXTURE
        server.FIXTURE = fixture(temp)
        errors = []
        with server.test_server(jar=copied, verification_fixture=True) as url, sync_playwright() as pw:
            api = pw.request.new_context()
            browser = pw.chromium.launch(channel="msedge")
            outcome, samples = exercise(browser, url, folder, api, signature == INITIAL, errors)
            api.dispose()
            data = dict(jar=signature, script=sha(HERE / "capture.py"), shared=sha(HERE.parent / "approval/collect.py"),
                        fixture=sha(seed), seed=sha(server.FIXTURE), engine="msedge", browser=browser.version,
                        store="H2", outcome=outcome, samples=samples, pageErrors=len(errors),
                        utc=datetime.now(timezone.utc).isoformat(timespec="seconds"))
            browser.close()
        assert signature == sha(copied) == sha(jar) and not errors
        (folder / "evidence.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", "utf8")
        shutil.copytree(folder, output)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 3:
        raise SystemExit("Run from backend with Python 3.12 -B -X utf8 capture.py JAR NEW_OUTPUT")
    for key in list(os.environ):
        if key.upper() not in {"PATH", "PATHEXT", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "TEMP", "TMP", "COMSPEC",
                               "USERPROFILE", "LOCALAPPDATA", "APPDATA", "JAVA_HOME", "PROGRAMDATA", "PROGRAMFILES",
                               "PROGRAMFILES(X86)", "PROGRAMW6432", "HOMEDRIVE", "HOMEPATH"}:
            del os.environ[key]
    try:
        run(*(Path(n).resolve() for n in sys.argv[1:]))
    except Exception as exc:
        frames = [f"{item.name}@{item.lineno}" for item in traceback.extract_tb(exc.__traceback__)
                  if Path(item.filename).resolve().parent in (HERE, HERE.parent / "approval")]
        raise SystemExit(f"Capture failed {type(exc).__name__}, {' '.join(frames)}") from None
    print("PASS", flush=True)
