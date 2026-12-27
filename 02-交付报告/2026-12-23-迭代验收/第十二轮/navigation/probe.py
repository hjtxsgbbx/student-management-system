"""Run from backend with python -B -X utf8 target/score-main/nav12/probe.py."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
import sys
import tempfile
import time
import traceback
from unittest.mock import patch
from urllib.parse import urlsplit

sys.dont_write_bytecode = True
sys.modules["_wmi"] = None
ROOT = Path(__file__).resolve().parent
BACKEND = ROOT.parents[2]
os.chdir(BACKEND)
sys.path.insert(0, str(BACKEND / "tools"))
from local_test_server import FIXTURE, assert_runtime_fixture_free, test_server
from playwright.sync_api import Browser, Page, expect, sync_playwright

R11 = BACKEND.parent / "02-交付报告/2026-12-23-迭代验收/第十一轮"
SCRIPT = R11 / "keys9.py"
JAR = BACKEND / "target/assessment/r11brelease/student-management-system-1.0.0.jar"
BOOK = "/api/teacher/gradebook"
OVERVIEW = "/api/campus/overview"
TABLE = "#/campus/timetable"
BOARD = "#/teacher/dashboard"
PREVIOUS = json.loads((R11 / "keys-first/keys9.json").read_text(encoding="utf8"))
KEYS = runpy.run_path(str(SCRIPT))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf8")


def route(url):
    fragment = urlsplit(url).fragment
    return "#" + fragment if fragment else ""


class Trace:
    """Observe page events and pause the response only after Edge sees the JVM's status."""

    def __init__(self, page, folder, target=BOOK, hold=True):
        self.page = page
        self.folder = folder
        self.target = target
        self.hold = hold
        self.paused = None
        self.events = []
        self.start = time.monotonic_ns()
        self.map = {}
        self.log("start", target=target, hold=hold, edge=page.context.browser.version)
        page.on("pageerror", lambda error: self.log("pageerror", message=str(error)))
        page.on("framenavigated", lambda frame: self.log("nav", to=route(frame.url)))
        page.on("console", self.console)
        page.on("requestfailed", lambda req: self.log("failed", path=urlsplit(req.url).path,
                                                       method=req.method, error=req.failure))
        page.add_init_script("""() => {}""")
        page.add_init_script("""
            for (const name of ['folio:route-start', 'folio:requests', 'pagehide', 'hashchange']) {
                const host = name.startsWith('folio:') ? document : window;
                host.addEventListener(name, event => console.debug('NAV12 ' + JSON.stringify({
                    type: name, hash: location.hash, now: performance.now(), origin: performance.timeOrigin,
                    pending: event.detail?.pending
                })), true)
            }
        """)
        self.cdp = page.context.new_cdp_session(page)
        for kind in ("requestWillBeSent", "responseReceived", "loadingFailed", "loadingFinished"):
            self.cdp.on("Network." + kind, lambda data, kind=kind: self.net(kind, data))
        self.cdp.send("Network.enable")
        if hold:
            self.cdp.on("Fetch.requestPaused", self.on_pause)
            self.cdp.send("Fetch.enable", {"patterns": [
                {"urlPattern": "*" + target, "requestStage": "Response"}
            ]})

    def log(self, event, **data):
        item = dict(t_ms=round((time.monotonic_ns() - self.start) / 1e6, 2), event=event,
                    current=route(self.page.url), **data)
        self.events.append(item)
        with (self.folder / "trace.jsonl").open("a", encoding="utf8") as f:
            print(json.dumps(item, ensure_ascii=False), file=f)

    def console(self, msg):
        if msg.text.startswith("NAV12 "):
            obj = json.loads(msg.text[6:])
            self.log(obj.pop("type"), **obj)

    def net(self, kind, data):
        rid = data["requestId"]
        if kind == "requestWillBeSent":
            req = data["request"]
            path = urlsplit(req["url"]).path
            if not path.startswith("/api/"):
                return
            self.map[rid] = dict(path=path, method=req["method"])
        if rid not in self.map:
            return
        more = {}
        if kind == "requestWillBeSent":
            more.update(initiator=[
                [urlsplit(item["url"]).path, item["functionName"], item["lineNumber"] + 1]
                for item in data["initiator"].get("stack", {}).get("callFrames", [])[:7]
            ])
        if kind == "responseReceived":
            more.update(status=data["response"]["status"])
        if kind == "loadingFailed":
            more.update(canceled=data.get("canceled"), reason=data["errorText"])
        self.log(kind, rid=rid, cdpTime=data["timestamp"], **self.map[rid], **more)

    def on_pause(self, event):
        # Retain only protocol IDs, verb, path and status. Never log request headers.
        if self.paused is not None:
            self.cdp.send("Fetch.continueRequest", {"requestId": event["requestId"]})
            return
        self.paused = event["requestId"]
        self.log("upstreamPaused", rid=event.get("networkId"), method=event["request"]["method"],
                 path=urlsplit(event["request"]["url"]).path, status=event.get("responseStatusCode"))

    def deliver(self, mode="ok"):
        assert self.paused
        self.log("deliver", mode=mode)
        args = {"requestId": self.paused}
        if mode == "http503":
            body = json.dumps({"error": "UNAVAILABLE", "message": "上游服务不可用（测试注入）"})
            self.cdp.send("Fetch.fulfillRequest", {
                **args, "responseCode": 503, "responseHeaders": [{"name": "Content-Type", "value": "application/json"}],
                "body": base64.b64encode(body.encode()).decode()
            })
        elif mode == "disconnect":
            self.cdp.send("Fetch.failRequest", {**args, "errorReason": "ConnectionReset"})
        else:
            self.cdp.send("Fetch.continueRequest", args)

    def checkpoint(self, name):
        self.log(name, **self.page.evaluate("""() => ({
            board: !!document.querySelector('#grade-board'),
            table: !!document.querySelector('[data-area=timetable] .sc-view'),
            busy: document.querySelector('#board-data')?.ariaBusy,
            updated: document.querySelector('#board-updated')?.innerText,
            notice: document.querySelector('#board-notice')?.innerText,
            error: document.querySelector('#board-notice')?.dataset.error,
            badToasts: [...document.querySelectorAll('.toast.bad')].map(t=>t.innerText),
            role: Store.me?.role,
            pending: Enterprise.hasPending()
        })"""))
        self.page.screenshot(path=self.folder / (name + ".png"))
        return self.events[-1]


def load_teacher(page, base):
    page.set_default_timeout(15000)
    page.goto(base + "/#/login")
    KEYS["tab_to"](page, page.locator("#loginName"))
    page.keyboard.type("teacher01")
    page.keyboard.press("Tab")
    expect(page.locator("#password")).to_be_focused()
    page.keyboard.type("123456")
    with page.expect_response("**/api/me"):
        page.keyboard.press("Enter")
    expect(page.locator(".rail")).to_be_visible()


def ready(page):
    expect(page.locator("#board-updated")).to_contain_text("更新于")
    page.wait_for_function("() => !Enterprise.hasPending()")
    expect(page.locator("#board-notice[data-error]")).to_have_count(0)


def snapshot(page, base):
    # Measure business state independently of the DOM. The observer stores hashes and counts only.
    data = {}
    for path, key in ((BOOK, "groups"), ("/api/schedule", "sessions"), ("/api/academic?page=1", "requests")):
        res = page.request.get(base + path, headers=page.evaluate("Store.headers()"))
        assert res.ok, (path, res.status)
        rows = res.json()[key]
        data[key] = {"count": len(rows), "sha256": hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()}
    return data


def control(browser, base, folder, case, target=BOOK):
    folder.mkdir()
    page = browser.new_page(viewport=KEYS["VIEW"], locale="zh-CN", timezone_id="Asia/Shanghai")
    trace = Trace(page, folder, target)
    try:
        load_teacher(page, base)
        trace.log("railVisible")
        for _ in range(100):
            if trace.paused:
                break
            page.wait_for_timeout(40)
        assert trace.paused and any(e.get("status") == 200 for e in trace.events if e["event"] == "upstreamPaused")
        assert route(page.url) == BOARD
        before = snapshot(page, base)
        trace.log("snapshotBefore", state=before)
        page.wait_for_timeout(400)
        held = trace.checkpoint("held")
        assert held["board"] and held["pending"] and not held.get("error")
        if case in ("http503", "disconnect", "timeout"):
            if case != "timeout":
                trace.deliver(case)
            node = page.locator("#board-notice[data-error=true]")
            expect(node).to_contain_text({"http503": "上游服务不可用", "disconnect": "网络连接中断",
                                          "timeout": "请求超时"}[case], timeout=20000)
            failure = trace.checkpoint("error")
            assert not failure["pending"] and route(page.url) == BOARD
            page.locator("#board-refresh").click()
            ready(page)
            trace.checkpoint("recovered")
        elif case == "wait":
            trace.deliver()
            ready(page)
            trace.checkpoint("loaded")
        elif case != "switch":
            raise ValueError(case)
        trace.log("visit")
        KEYS["visit"](page, base, "timetable")
        page.wait_for_function("() => !Enterprise.hasPending()")
        expect(KEYS["button"](page, "新增安排")).to_be_visible()
        dest = trace.checkpoint("timetable")
        assert route(page.url) == TABLE and dest["table"] and not dest["board"] and dest["role"] == "TEACHER"
        assert not dest["badToasts"]
        after = snapshot(page, base)
        trace.log("snapshotAfter", state=after)
        assert before == after
        failures = [(e["path"], e["error"]) for e in trace.events if e["event"] == "failed"]
        expected = {
            "switch": [(target, "net::ERR_ABORTED")], "timeout": [(target, "net::ERR_ABORTED")],
            "disconnect": [(target, "net::ERR_CONNECTION_RESET")], "wait": [], "http503": []
        }
        assert failures == expected[case], failures
        assert not any(e["event"] == "pageerror" for e in trace.events)
        trace.log("verified", failures=failures)
    except Exception:
        trace.log("exception", details=traceback.format_exc()[-1800:])
        raise
    finally:
        page.context.close()


def controls(folder, jar, cases):
    expect.set_options(timeout=12000)
    with tempfile.TemporaryDirectory(dir=folder) as tmp, sync_playwright() as pw:
        copy = shutil.copyfile(jar, Path(tmp) / jar.name)
        assert digest(copy) == digest(jar)
        with test_server(verification_fixture=True, jar=copy) as base:
            browser = pw.chromium.launch(channel="msedge", headless=True)
            try:
                for name in cases:
                    print(name, flush=True)
                    case, _, target = name.partition("-")
                    control(browser, base, folder / name, case, OVERVIEW if target == "overview" else BOOK)
            finally:
                browser.close()


def full(folder, jar, script, mode):
    """Execute the unedited script and its own verdict with teacher-page event listeners."""
    expected = digest(jar)
    original = Browser.new_page
    trace = None

    def observed(browser, **kw):
        nonlocal trace
        page = original(browser, **kw)
        if len(browser.contexts) == 2:
            trace = Trace(page, folder, hold=mode == "held")
        return page

    argv = [str(script), "--jar", str(jar), "--out", str(folder / "flow"), "--sha256", expected]
    try:
        with patch.object(Browser, "new_page", observed), patch.object(sys, "argv", argv):
            runpy.run_path(str(script), run_name="__main__")
    except AssertionError:
        if mode != "held":
            raise
        print("Original assertion failed under injected delay. Checking the exact failure below.")
    rec = json.loads((folder / "flow/keys9.json").read_text(encoding="utf8"))
    assert rec["scriptSha256"] == digest(script)
    assert rec["jarSha256"] == expected and len(rec["steps"]) == 22 and not rec["issues"]
    assert rec["teacherReadback"] and rec["linkReadback"] and rec["draftRestored"] and rec["existingIntact"]
    assert rec["saved"] == KEYS["FINAL"] and [r["status"] for r in rec["posts"]].count(409) == 2
    if mode == "held":
        assert not rec["passed"] and rec["errors"] == [[BOOK, "net::ERR_ABORTED"]], rec["errors"]
        assert any(e["event"] == "upstreamPaused" and e["status"] == 200 for e in trace.events)
    else:
        assert rec["passed"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["controls", "natural", "held"])
    parser.add_argument("--name")
    parser.add_argument("--jar", type=Path, default=JAR)
    parser.add_argument("--script", type=Path, default=SCRIPT)
    parser.add_argument("--cases", nargs="+", choices=["switch", "wait", "http503", "disconnect", "timeout",
                                                       "switch-overview", "wait-overview"],
                        default=["switch", "wait", "http503", "disconnect", "timeout", "switch-overview", "wait-overview"])
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("Run Python without -O")
    assert digest(SCRIPT) == PREVIOUS["scriptSha256"]
    assert digest(JAR) == PREVIOUS["jarSha256"]
    assert digest(FIXTURE) == PREVIOUS["fixtureSha256"]
    assert_runtime_fixture_free(args.jar)
    folder = (ROOT / (args.name or args.mode)).resolve()
    assert folder.parent == ROOT
    folder.mkdir()
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        os.environ["TEMP"] = os.environ["TMP"] = tmp
        write(folder / "inputs.json", dict(jar=str(args.jar.name), jarSha256=digest(args.jar),
             script=args.script.name, scriptSha256=digest(args.script), probeSha256=digest(Path(__file__)),
             fixtureSha256=digest(FIXTURE), mode=args.mode, helpers={
                 s: digest(BACKEND / "tools" / s) for s in PREVIOUS["helpers"]
             }))
        if args.mode == "controls":
            controls(folder, args.jar, args.cases)
        else:
            full(folder, args.jar, args.script, args.mode)
    print("Verified", args.mode)


if __name__ == "__main__":
    main()
