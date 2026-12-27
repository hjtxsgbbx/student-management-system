"""Run from backend with -B -X utf8, --jar FILE --edition 10|13 --out NEW_DIR.

Observe real Edge retry previews on a private H2 JVM. Only setup writes data.
"""

import argparse
import gzip
from datetime import date, datetime, timedelta, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit

sys.dont_write_bytecode = True
sys.modules["_wmi"] = None
TOOLS = Path("tools").resolve(strict=True)
sys.path.insert(0, str(TOOLS))
from local_test_server import FIXTURE, assert_runtime_fixture_free, fixture_args, server_env, test_server
from playwright.sync_api import expect, sync_playwright
from schedule_ui_test import button, login
from weekly_trial import compare
from verify_long13 import CASES, COURSE, EXTEND, ROOM, digest, row, scenario, verify_trial


# Capture browser-monotonic times without replacing fetch, timers, responses or business functions.
WATCH = """button => {
    const desk=button.closest('.ac-desk'), sample={};
    button.addEventListener('click', event => {
        sample.trusted=event.isTrusted;
        sample.begin=performance.now();
        const obs=new MutationObserver(() => {
            if (desk.hasAttribute('aria-busy')) return;
            sample.end=performance.now();
            obs.disconnect();
        });
        obs.observe(desk,{attributes:true,attributeFilter:['aria-busy']});
    },{once:true,capture:true});
    return sample;
}"""
TIMINGS = """s => {
    const entries=performance.getEntriesByType('resource')
        .filter(r=>r.startTime>=s.begin && r.startTime<=s.end && new URL(r.name).pathname.startsWith('/api/'))
        .map(r=>({path:new URL(r.name).pathname,fetch:r.startTime-s.begin,
            send:r.requestStart-s.begin,end:r.responseEnd-s.begin}));
    return {...s,entries};
}"""


def api(page, path, data=None, method=None):
    response = page.request.fetch(page.url.split("/#")[0] + "/api/" + path, data=data,
                                  method=method or ("POST" if data else "GET"),
                                  headers=page.evaluate("Store.headers()"))
    assert response.ok, (path, response.status, response.text()[:250])
    return response.json()


def snapshot(office):
    desk = api(office, "academic")
    records, sessions = desk["requests"], api(office, "schedule")["sessions"]
    assert len(records) == desk["page"]["total"]
    return dict(requests=records, total=desk["page"]["total"], sessions=sessions)


def setup(teacher, office, report):
    desk = api(office, "academic")
    schedule = api(office, "schedule")
    first = max(date.fromisoformat(desk["today"]) + timedelta(days=14),
                max(date.fromisoformat(s["date"]) for s in schedule["sessions"]) + timedelta(days=7))
    report.update(today=desk["today"], terms=desk["terms"], beforeSetup=snapshot(office))
    api(office, "academic/policies", dict(termId="term_autumn", classId="", version=0, creditLimit=None,
                                         allowConflict=False, requireApproval=True), "PUT")
    course = next(c for c in api(teacher, "schedule")["courses"] if c["courseId"] == COURSE)
    old = schedule["sessions"]
    for i, name in enumerate(CASES):
        case = scenario(first + timedelta(days=i), name)
        case["trials"] = []
        report["cases"].append(case)
        starts, dates = case["starts"], case["dates"]
        initial = row(dates[0], starts[0], starts[0] + 60)
        parent = api(teacher, "academic/requests",
                     dict(kind="EXTRA", reason="长学期核对 " + case["name"], courseId=COURSE, slot=initial,
                          weeklyStarts=starts, expectedRevision=course["revision"], expectedCode=course["code"]))
        assert parent["status"] == "OFFICE"
        case["parent"] = parent["id"]
        blockers = [row(day, a, b) for day, (a, b) in zip(dates, case["occupied"], strict=True)]
        api(office, "schedule/sessions", dict(kind="CLASS", rows=blockers))
        api(office, f"academic/requests/{parent['id']}/decision",
            dict(action="REJECT", version=1, note="逐周核对全部冲突"))
        after = api(office, "schedule")["sessions"]
        assert compare(old, after, blockers)["savedCorrect"]
        old = after
    report["baseline"] = snapshot(office)
    assert {r["request_id"]: r["status"] for r in report["baseline"]["requests"]} == {
        c["parent"]: "REJECTED" for c in report["cases"]
    }


def exchange(request):
    response = request.response()
    assert response, request.url
    return dict(method=request.method, path=urlsplit(request.url).path, status=response.status,
                body=request.post_data_json, result=response.json())


def measure(page, office, base, case, report, index):
    edition = report["edition"]
    page.goto(base + "/#/campus/requests?view=inbox&requestId=" + case["parent"])
    page.reload(wait_until="domcontentloaded")
    zone = page.locator("[data-retry-weekly]")
    trigger = button(zone, "核对后重提")
    expect(trigger).to_be_visible()
    expect(page.locator("[data-weekly-request] li")).to_have_count(52)
    trial = dict(index=index, warmup=index == 0, url=page.url.split("#")[-1])
    case["trials"].append(trial)
    trial["before"] = snapshot(office)
    assert trial["before"] == report["baseline"]
    seen = []

    def observe(request):
        if request.method not in ("GET", "HEAD") and "/api/" in request.url:
            seen.append(request)

    timer = trigger.evaluate_handle(WATCH)
    page.on("request", observe)
    try:
        trigger.press("Enter")
        if case["blockedWeeks"]:
            expect(zone).to_contain_text("没有合适空档")
            expect(zone.locator("form,[data-retry-preview]")).to_have_count(0)
        else:
            expect(button(zone, "确认重新送审")).to_be_enabled()
            expect(zone.locator("[data-retry-preview] li")).to_have_count(52)
        trial["timing"] = timer.evaluate(TIMINGS)
        if case["blockedWeeks"]:
            trial["message"] = zone.inner_text()
        else:
            trial["lines"] = zone.locator("[data-retry-preview] li").all_inner_texts()
        trial["after"] = snapshot(office)
    finally:
        page.remove_listener("request", observe)
        timer.dispose()
    trial["http"] = [exchange(req) for req in seen]
    stats = verify_trial(case, trial, edition, report["baseline"])
    print(case["name"], index, stats["posts"], stats["peakFetch"], stats["latencyMs"], flush=True)


def run(browser, base, report):
    def sign_in(account):
        page = browser.new_page(viewport=dict(width=1280, height=920), locale="zh-CN", timezone_id="Asia/Shanghai")
        page.on("pageerror", lambda exc: report["pageErrors"].append(str(exc)))
        page.goto(base + "/#/login")
        login(page, (account, "123456"))
        return page

    teacher, office = sign_in("teacher01"), sign_in("admin01")
    setup(teacher, office, report)
    teacher.bring_to_front()
    for i in range(report["rounds"] + 1):
        for case in report["cases"]:
            measure(teacher, office, base, case, report, i)
    assert not report["pageErrors"]
    report["final"] = snapshot(office)
    assert report["final"] == report["baseline"]


def main():
    if not __debug__:
        raise RuntimeError("Assertions required")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jar", type=Path, required=True)
    parser.add_argument("--edition", type=int, choices=[10, 13], required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--rounds", type=int, default=5)
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("At least one measured round required")
    jar, folder = args.jar.resolve(strict=True), args.out.resolve()
    assert_runtime_fixture_free(jar)
    folder.mkdir(parents=True, exist_ok=False)
    java = subprocess.check_output(["java", "-version"], stderr=subprocess.STDOUT, env=server_env(os.environ, True))
    assert b'version "17.' in java and sys.version_info[:2] == (3, 12)
    report = dict(command=sys.argv, java=java.decode("utf8", "replace"), edition=args.edition,
                  jarSha256=digest(jar), scriptSha256=digest(Path(__file__)),
                  verifierSha256=digest(Path(__file__).with_name("verify_long13.py")),
                  fixtureSha256=digest(FIXTURE), termExtensionSql=EXTEND,
                  helpers={name: digest(TOOLS / name) for name in
                           ("local_test_server.py", "schedule_ui_test.py", "weekly_trial.py")},
                  utc=datetime.now(timezone.utc).isoformat(), python=sys.version, course=COURSE, room=ROOM,
                  mode="Loopback H2. Teacher preview only. Admin HTTP setup/readback. No interception.",
                  timing="Edge performance.now, trusted click to desk no longer busy. Excludes warmup index 0.",
                  trace="Resource Timing startTime/requestStart/responseEnd (fetch/send/end), ms from click.",
                  humanAttempts=0, rounds=args.rounds, cases=[], pageErrors=[], passed=False)
    expect.set_options(timeout=30000)
    try:
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            copy = Path(shutil.copyfile(jar, Path(tmp) / jar.name))
            assert digest(copy) == report["jarSha256"]
            extra = Path(tmp) / "long-term.sql"
            extra.write_text(EXTEND, encoding="utf8")
            args_h2 = [a + "," + extra.as_uri() if a.startswith("--spring.sql.init.data-locations=")
                       else a for a in fixture_args()]
            # Keep JVM and browser temporary files in the disposable run directory.
            os.environ.update(TEMP=tmp, TMP=tmp, TMPDIR=tmp)
            env = server_env(os.environ, True)
            with test_server(*args_h2, env=env, jar=copy) as base, sync_playwright() as pw:
                browser = pw.chromium.launch(channel="msedge", headless=True)
                report["edge"] = browser.version
                try:
                    run(browser, base, report)
                finally:
                    browser.close()
            assert digest(jar) == digest(copy) == report["jarSha256"]
            assert digest(FIXTURE) == report["fixtureSha256"]
        report["passed"] = True
    except Exception as exc:
        report["aborted"] = repr(exc)[:800]
        raise
    finally:
        with gzip.open(folder / "raw.json.gz", "wt", encoding="utf8", newline="\n") as out:
            json.dump(report, out, ensure_ascii=False, separators=(",", ":"))


if __name__ == "__main__":
    main()
