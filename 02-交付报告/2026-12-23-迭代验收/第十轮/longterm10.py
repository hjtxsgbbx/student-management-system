"""Run from backend with -B -X utf8, --jar FILE --edition 9|10 --out NEW_DIR.

Observe real Edge retry previews on a private H2 JVM. Only setup writes data.
"""

import argparse
from collections import Counter
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
from statistics import median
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
from weekly_trial import clock, compare, slots


WEEKS = list(range(1, 53))
CASES = [(52, []), (13, []), (52, [2, 23, 52]), (13, [1, 14, 27, 40, 52]), (52, [52])]
COURSE = "crs_01"
ROOM = "rm_a"
SESSIONS = "/api/schedule/sessions"
SUGGEST = "/api/schedule/suggestions"
EXTEND = """UPDATE campus_term SET starts_on=LEAST(starts_on,CURRENT_DATE),
    ends_on=DATEADD('DAY',420,GREATEST(ends_on,CURRENT_DATE))
    WHERE term_id='term_autumn';"""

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


def digest(obj):
    payload = obj.read_bytes() if isinstance(obj, Path) else json.dumps(obj, sort_keys=True).encode()
    return hashlib.sha256(payload).hexdigest()


def row(day, start, end):
    return dict(courseId=COURSE, roomId=ROOM, date=day, start=clock(start), end=clock(end))


def scenario(first, distinct, blocked):
    days = [(first + timedelta(weeks=w - 1)).isoformat() for w in WEEKS]
    starts = [405 + 15 * ((w - 1) % distinct) for w in WEEKS]
    occupied = [(m - 180, m + 240) if w in blocked else (m, m + 60)
                for w, m in enumerate(starts, 1)]
    # All 25 starts fit within a day. Compute the free set by half-open intervals.
    free = [[t for t in range(m - 180, m + 181, 15) if t + 60 <= a or t >= b]
            for m, (a, b) in zip(starts, occupied, strict=True)]
    assert [w for w in WEEKS if not free[w - 1]] == blocked
    # Each feasible week has a symmetric +/-60 min optimum. Adjacent weeks cannot
    # share any nearest start, so lexicographic preference resolves every tie.
    nearest = [[t for t in choices if abs(t - m) == 60] for m, choices in zip(starts, free, strict=True)]
    for m, choices, best in zip(starts, free, nearest, strict=True):
        assert not choices or (min(abs(t - m) for t in choices) == 60 and best == [m - 60, m + 60])
    assert all(set(left).isdisjoint(right) for left, right in zip(nearest, nearest[1:]))
    suffix = "last" if blocked == [52] else "blocked" if blocked else "feasible"
    return dict(name=f"{distinct}-{suffix}",
                dates=days, starts=starts, occupied=occupied, blockedWeeks=blocked,
                nearest=nearest, distinctStarts=distinct, trials=[])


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
    return dict(requests=len(records), sessions=len(sessions), requestSha256=digest(records),
                sessionsSha256=digest(sessions), status={r["request_id"]: r["status"] for r in records})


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
    for i, (distinct, blocked) in enumerate(CASES):
        case = scenario(first + timedelta(days=i), distinct, blocked)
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
    assert report["baseline"]["status"] == {c["parent"]: "REJECTED" for c in report["cases"]}


def peak(events, start):
    # Half-open Resource Timing intervals. End before start if two timestamps coincide.
    points = [(e[k], delta) for e in events if e[start] < e["end"] for k, delta in ((start, 1), ("end", -1))]
    current = maximum = 0
    for _, delta in sorted(points):
        current += delta
        maximum = max(current, maximum)
    return maximum


def verify_http(case, trial, requests, timing, edition):
    starts, days, blocked = case["starts"], case["dates"], case["blockedWeeks"]
    checks, queries = [], []
    resources = [r for r in timing["entries"] if r["path"] in (SESSIONS, SUGGEST)]
    assert len(resources) == len(requests), (len(resources), len(requests))
    trial.update(posts=len(requests), networkMs=round(max(r["end"] for r in resources) - resources[0]["fetch"], 2),
                 otherApi=[r["path"] for r in timing["entries"] if r["path"] not in (SESSIONS, SUGGEST)],
                 requestTrace=[])
    for req, resource in zip(requests, resources, strict=True):
        path = urlsplit(req.url).path
        response = req.response()
        assert response and response.status == 200 and req.method == "POST" and path == resource["path"]
        body, result = req.post_data_json, response.json()
        assert body["kind"] == "CLASS"
        entry = dict(path=path, status=response.status,
                     **{k: round(resource[k], 3) for k in ("fetch", "send", "end")})
        trial["requestTrace"].append(entry)
        if path == SESSIONS:
            assert body["preview"] is True and result["saved"] == [] and result["approvalRows"] == WEEKS
            conflicts = [c["row"] for c in result["conflicts"]]
            assert conflicts == (WEEKS if not checks else [])
            values = starts if not checks else trial["candidateMinutes"]
            assert slots(body["rows"]) == [row(d, m, m + 60) for d, m in zip(days, values, strict=True)]
            entry.update(rows=len(body["rows"]), preview=body["preview"], saved=len(result["saved"]),
                         conflicts=len(conflicts))
            checks.append(entry)
            continue
        assert path == SUGGEST and len(checks) == 1
        slot = body["slot"]
        m = next(t for t in starts if clock(t) == slot["start"][:5])
        assert slots([slot]) == [row(days[0], m, m + 60)]
        assert body["weeks"] == result["weeks"] == 52 and result["lastDate"] == days[-1]
        timeline = result["roomTimeline"]
        for t, period in zip(range(m - 180, m + 181, 15), timeline, strict=True):
            assert period["start"][:5] == clock(t) and period["end"][:5] == clock(t + 60)
            expected = [w for w, (a, b) in enumerate(case["occupied"], 1) if t < b and t + 60 > a]
            assert period["conflictWeeks"] == expected, (m, t)
        entry.update(start=m, checkedWindows=len(timeline))
        queries.append(m)
    expected_starts = starts[:blocked[0]] if blocked and edition == 9 else starts
    assert Counter(queries) == Counter(set(expected_starts)), queries
    assert len(checks) == (1 if blocked else 2)
    suggestions = [r for r in resources if r["path"] == SUGGEST]
    trial.update(suggestions=len(queries), previews=len(checks), peakFetch=peak(suggestions, "fetch"),
                 peakSend=peak(suggestions, "send"))
    assert 1 <= trial["peakFetch"] <= (1 if edition == 9 else 4)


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
    before = snapshot(office)
    assert before == report["baseline"]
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
        timing = timer.evaluate(TIMINGS)
        assert timing["trusted"] and timing["end"] > timing["begin"]
        trial["latencyMs"] = round(timing["end"] - timing["begin"], 2)
        if case["blockedWeeks"]:
            text = zone.inner_text()
            trial.update(message=text, reportedWeeks=[int(n) for n in re.findall(r"第\s*(\d+)\s*周", text)])
            weeks = case["blockedWeeks"][:1] if edition == 9 else case["blockedWeeks"]
            assert trial["reportedWeeks"] == weeks, text
            assert re.findall(r"\d{4}-\d{2}-\d{2}", text) == [case["dates"][w - 1] for w in weeks], text
        else:
            lines = zone.locator("[data-retry-preview] li").all_inner_texts()
            chosen = []
            for i, (line, day) in enumerate(zip(lines, case["dates"], strict=True), 1):
                match = re.search(r"(\d{4}-\d{2}-\d{2}) · (\d\d):(\d\d)–(\d\d:\d\d)", line)
                assert match and match[1] == day and f"第 {i} 周" in line, line
                m = int(match[2]) * 60 + int(match[3])
                assert match[4] == clock(m + 60)
                chosen.append(m)
            trial.update(candidateMinutes=chosen, candidateCount=len(lines))
            assert chosen == [c[0 if edition == 9 else 1] for c in case["nearest"]]
        trial["after"] = snapshot(office)
        assert trial["after"] == before
    finally:
        page.remove_listener("request", observe)
        timer.dispose()
    verify_http(case, trial, seen, timing, edition)
    print(case["name"], index, trial["posts"], trial["peakFetch"], trial["latencyMs"], flush=True)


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
    for case in report["cases"]:
        trials = case["trials"][1:]
        ms = [t["latencyMs"] for t in trials]
        case["summary"] = dict(n=len(ms), medianMs=median(ms), minMs=min(ms), maxMs=max(ms),
                               **{key: sorted({t[key] for t in trials}) for key in
                                  ("posts", "suggestions", "previews", "peakFetch", "peakSend")})
    assert not report["pageErrors"]
    assert snapshot(office) == report["baseline"]


def main():
    if not __debug__:
        raise RuntimeError("Assertions required")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jar", type=Path, required=True)
    parser.add_argument("--edition", type=int, choices=[9, 10], required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--rounds", type=int, default=5)
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("At least one measured round required")
    jar, folder = args.jar.resolve(strict=True), args.out.resolve()
    assert_runtime_fixture_free(jar)
    folder.mkdir(parents=True, exist_ok=False)
    report = dict(edition=args.edition, jarSha256=digest(jar), scriptSha256=digest(Path(__file__)),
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
        (folder / "longterm10.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                                               encoding="utf8")


if __name__ == "__main__":
    main()
