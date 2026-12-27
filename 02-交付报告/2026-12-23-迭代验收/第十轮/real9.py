"""From backend run python -B -X utf8 PATH/real9.py --jar APP.jar --out NEW_DIR.

Use a new H2 instance and independent Edge contexts. Four disjoint sets of dates
in the teaching fixture. No HTTP interception, response substitution or clock override.
"""
import argparse
import json
from datetime import date, datetime, timedelta, timezone
from itertools import product
from math import prod
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

sys.modules["_wmi"] = None
sys.path.insert(0, str(Path("tools").resolve()))
from local_test_server import assert_runtime_fixture_free, test_server
from playwright.sync_api import expect, sync_playwright
from schedule_ui_test import button, login
from weekly_trial import compare, package_digest, slots

CASES = [
    # name, January start day, minutes per class, requested starts, occupied ranges, no-solution week
    ("morning", 4, 60, [540, 600, 660, 615], {1:(510,600), 2:(600,660), 4:(615,660)}, None),
    ("afternoon", 5, 105, [825, 795, 825, 720], {1:(825,930), 2:(825,885), 3:(825,930)}, None),
    ("blocked-2", 6, 45, [540, 570, 585, 600], {1:(540,585), 2:(390,795)}, 2),
    ("blocked-4", 7, 75, [750, 765, 795, 825], {1:(750,810), 3:(810,855), 4:(645,1080)}, 4),
]


def time_of(m):
    return f"{m//60:02d}:{m%60:02d}"


def row(day, start, end, course="crs_01"):
    return dict(courseId=course, roomId="rm_a", date=day, start=time_of(start), end=time_of(end))


def enumerate_series(starts, duration, occupied):
    # Derive the entire feasible domain from the injected bookings, not the API response.
    domain = []
    for i, start in enumerate(starts, 1):
        if i not in occupied:
            domain.append([start])
            continue
        left, right = occupied[i]
        assert start < right and start+duration > left
        domain.append([m for m in range(start-180, start+181, 15)
                       if m >= 0 and m+duration < 1440 and (m+duration <= left or m >= right)])
    def score(values):
        return (sum(abs(a-b) for a,b in zip(starts, values, strict=True)),
                sum(a != b for a,b in zip(values, values[1:])), values)
    best = min((score(candidate) for candidate in product(*domain)), default=None)
    return dict(domain=domain, combinations=prod(map(len, domain)), optimum=best)


def verify(browser, base, out, report):
    def sign_in(user):
        page = browser.new_page(viewport=dict(width=1280, height=920), timezone_id="Asia/Shanghai")
        page.on("pageerror", lambda exc: report["pageErrors"].append(str(exc)))
        page.goto(base+"/#/login")
        login(page, (user, "123456"))
        return page

    teacher, office, student = map(sign_in, ("teacher01", "admin01", "s2026010101"))

    def api(page, path, data=None, method=None):
        response = page.request.fetch(base+"/api/"+path, data=data,
            method=method or ("GET" if data is None else "POST"), headers=page.evaluate("Store.headers()"))
        assert response.ok, (path, response.status, response.text()[:160])
        return response.json()

    def desk():
        view = api(office, "academic")
        current = {r["request_id"]:r["status"] for r in view["requests"]}
        assert len(current) == view["page"]["total"]
        return current

    def decide(rid, action):
        api(office, f"academic/requests/{rid}/decision",
            dict(action=action, version=1, note="重新核对被占的周次" if action=="REJECT" else "已核对四周时间"))

    api(office, "academic/policies", dict(termId="term_autumn", classId="", version=0,
        creditLimit=None, allowConflict=False, requireApproval=True), "PUT")
    course = next(c for c in api(teacher,"schedule")["courses"] if c["courseId"]=="crs_01")
    assert next(c for c in api(student,"schedule")["courses"] if c["courseId"]=="crs_01")["joined"]

    responses = []
    teacher.on("response", lambda r: responses.append(r) if r.request.method=="POST" and
               "/api/" in r.url else None)
    for name, start_day, duration, starts, occupied, impossible in CASES:
        days = [(date(2027,1,start_day)+timedelta(weeks=w)).isoformat() for w in range(4)]
        expected = enumerate_series(starts, duration, occupied)
        assert [i for i,d in enumerate(expected["domain"],1) if not d] == ([impossible] if impossible else [])
        item = dict(name=name, dates=days, minutes=duration, starts=starts, occupied=occupied,
                    enumeration=expected, failedWeek=impossible, issues=[])
        report["cases"].append(item)
        old = api(office,"schedule")["sessions"]
        assert not any(s["date"] in days for s in old)
        original = [row(d,m,m+duration) for d,m in zip(days,starts,strict=True)]
        parent = api(teacher,"academic/requests",dict(kind="EXTRA", reason="申请四周实验课 "+name,
            courseId="crs_01", slot=original[0], weeklyStarts=starts,
            expectedRevision=course["revision"], expectedCode=course["code"]))["id"]
        blockers = [row(days[i-1],a,b,"crs_02") for i,(a,b) in occupied.items()]
        api(office,"schedule/sessions",dict(kind="CLASS", rows=blockers))
        decide(parent,"REJECT")
        baseline = api(office,"schedule")["sessions"]
        assert compare(old,baseline,blockers)["savedCorrect"]
        before = desk()
        assert before[parent]=="REJECTED"
        item.update(parent=parent, before=before, blockers=blockers)
        teacher.set_viewport_size(dict(width=320,height=820) if impossible else dict(width=1280,height=920))
        teacher.goto(base+"/#/campus/requests?view=inbox&requestId="+parent)
        zone = teacher.locator("[data-retry-weekly]")
        prepare = button(zone,"核对后重提")
        expect(prepare).to_be_visible()
        responses.clear()
        prepare.press("Enter")
        submit = button(zone,"确认重新送审")
        if impossible:
            expect(zone).to_contain_text("没有合适空档")
            expect(submit).to_have_count(0)
            message = zone.locator("[role=status]").inner_text()
            item["message"] = message
            if not re.search(rf"第\s*{impossible}\s*周", message):
                item["issues"].append("missing week number")
            if days[impossible-1] not in message:
                item["issues"].append("missing date "+days[impossible-1])
        else:
            expect(submit).to_be_enabled()
            selected = list(expected["optimum"][2])
            proposed = [row(day,m,m+duration) for day,m in zip(days,selected,strict=True)]
            preview = zone.locator("[data-retry-preview] li")
            expect(preview).to_have_count(4)
            item["preview"] = preview.all_inner_texts()
            for text, slot in zip(item["preview"], proposed, strict=True):
                assert slot["date"] in text and slot["start"]+"–"+slot["end"] in text
        assert teacher.evaluate("document.documentElement.scrollWidth<=innerWidth")
        teacher.screenshot(path=out/(name+".png"))
        events = [dict(path=urlsplit(r.url).path, status=r.status, body=r.request.post_data_json,
                       result=r.json()) for r in responses]
        item["pagePostsBeforeSubmit"] = events
        assert all(e["status"]==200 and e["path"] in ("/api/schedule/sessions","/api/schedule/suggestions")
                   for e in events)
        checks = [e for e in events if e["path"].endswith("/sessions")]
        assert len(checks)==(1 if impossible else 2)
        assert all(c["body"]["preview"] and not c["result"]["saved"] for c in checks)
        assert slots(checks[0]["body"]["rows"]) == original
        assert {c["row"] for c in checks[0]["result"]["conflicts"]} == set(occupied)
        plans = [e for e in events if e["path"].endswith("/suggestions")]
        by_start = {e["body"]["slot"]["start"]: e["result"]["roomTimeline"] for e in plans}
        assert len(by_start) == len(plans) and plans
        for i in occupied:
            if impossible and i > impossible:
                continue
            timeline = by_start[time_of(starts[i-1])]
            assert len(timeline)==25
            free = sorted(t["start"][:5] for t in timeline if i not in t["conflictWeeks"])
            assert free == list(map(time_of,expected["domain"][i-1]))
        item.update(afterPreview=desk(), unchanged=baseline==api(office,"schedule")["sessions"])
        assert item["afterPreview"]==before and item["unchanged"]
        if not impossible:
            assert slots(checks[1]["body"]["rows"])==proposed and not checks[1]["result"]["conflicts"]
            zone.locator("textarea").fill("核对无误，重新提交 "+name)
            with teacher.expect_response("**/api/academic/requests") as request:
                submit.press("Enter")
            response = request.value
            assert response.ok
            submitted = response.request.post_data_json
            assert submitted["weeklyStarts"]==selected and submitted["retryOf"]==parent
            rid=response.json()["id"]
            assert baseline==api(office,"schedule")["sessions"] and desk()=={**before,rid:"OFFICE"}
            decide(rid,"APPROVE")
            item.update(submitted=submitted, newId=rid, afterApproval=desk(), receipts={}, readback={})
            assert item["afterApproval"]=={**before,rid:"APPROVED"}
            for role, page in (("teacher",teacher), ("admin",office)):
                receipt, = api(page,"academic?requestId="+rid)["requests"]
                assert receipt["retryOf"]==parent and receipt["status"]=="APPROVED"
                assert slots([dict(s,courseId="crs_01") for s in receipt["weeklySlots"]])==proposed
                item["receipts"][role] = receipt
            assert compare(baseline,api(office,"schedule")["sessions"],proposed)["savedCorrect"]
            for role, page in (("teacher",teacher), ("student",student)):
                readback = slots(s for s in api(page,"schedule")["sessions"]
                                 if s["courseId"]=="crs_01" and s["date"] in days)
                assert readback==proposed
                item["readback"][role] = readback
        print(name, expected["combinations"], expected["optimum"], item["issues"], flush=True)
    assert not report["pageErrors"]


def main():
    if not __debug__:
        raise RuntimeError("Assertions required")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jar", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    jar = args.jar.resolve(strict=True)
    assert_runtime_fixture_free(jar)
    args.out.mkdir(parents=True, exist_ok=False)
    report = dict(jarSha256=package_digest(jar),scriptSha256=package_digest(Path(__file__)),
                  utc=datetime.now(timezone.utc).isoformat(timespec="seconds"), humanAttempts=0,
                  scope="One new H2 instance. Edge teacher preview and resubmit. HTTP setup, approval and readback.",
                  cases=[],pageErrors=[],passed=False)
    try:
        with test_server(verification_fixture=True,jar=jar) as base, sync_playwright() as pw:
            browser=pw.chromium.launch(channel="msedge",headless=True)
            report["edge"]=browser.version
            expect.set_options(timeout=15000)
            try:
                verify(browser,base,args.out,report)
            finally:
                browser.close()
        assert len(report["cases"])==len(CASES) and report["jarSha256"]==package_digest(jar)
        report["passed"]=not any(c["issues"] for c in report["cases"])
    finally:
        (args.out/"real9.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    return int(not report["passed"])


if __name__=="__main__":
    raise SystemExit(main())
