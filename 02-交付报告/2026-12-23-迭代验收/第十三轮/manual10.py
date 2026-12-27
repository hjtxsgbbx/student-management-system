"""Isolated H2 and Edge. Only synthetic accounts, no response overrides."""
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

def time_of(m):
    return f"{m//60:02d}:{m%60:02d}"


def row(day, start, end, course="crs_01"):
    return dict(courseId=course, roomId="rm_a", date=day, start=time_of(start), end=time_of(end))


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

    days=["2027-01-04","2027-01-11","2027-01-18","2027-01-25"]
    original=[row(d,540,630) for d in days]
    parent=api(teacher,"academic/requests",dict(kind="EXTRA", reason="四周实验课，请核对教室",
        courseId="crs_01",slot=original[0],weeklyStarts=[540]*4,
        expectedRevision=course["revision"],expectedCode=course["code"]))["id"]
    decide(parent,"REJECT")
    # One fixed week, one automatic adjustment, and two manual corrections.
    blockers=[row(days[1],540,630,"crs_02"),row(days[2],360,840,"crs_02"),row(days[3],360,900,"crs_02")]
    api(office,"schedule/sessions",dict(kind="CLASS",rows=blockers))
    baseline=api(office,"schedule")["sessions"]
    before=desk()
    teacher.set_viewport_size(dict(width=320,height=820))
    teacher.goto(base+"/#/campus/requests?view=inbox&requestId="+parent)
    zone=teacher.locator("[data-retry-weekly]")
    trigger=button(zone,"核对后重提")
    submit=button(zone,"确认重新送审")
    trigger.press("Enter")
    expect(zone).to_contain_text("第 3 周（2027-01-18）")
    expect(zone).to_contain_text("第 4 周（2027-01-25）")
    expect(trigger).to_be_focused()
    def snapshot(name):
        assert teacher.evaluate("document.documentElement.scrollWidth<=innerWidth")
        zone.screenshot(path=out/(name+".png"))
        report["stages"][name]=zone.inner_text()
    snapshot("blocked")
    button(zone,"手动调整时段").press("Enter")
    fields=zone.locator("input[type=time]")
    check=button(zone,"核对调整结果")
    expect(fields).to_have_count(2)
    expect(fields.first).to_be_focused()
    fields.last.fill("15:00")
    for value, message, stage in [("23:30","不能跨日","overnight"),("13:30","仍有冲突","clash")]:
        fields.first.fill(value)
        check.press("Enter")
        expect(zone).to_contain_text(message)
        expect(fields.last).to_have_value("15:00")
        expect(submit).to_have_count(0)
        snapshot(stage)
        assert desk()==before and api(office,"schedule")["sessions"]==baseline
    fields.first.fill("14:00")
    check.press("Enter")
    preview=zone.locator("[data-retry-preview] li")
    expect(preview).to_have_count(4)
    amended="教室已重新核对，第三周和第四周改到下午"
    zone.locator("textarea").fill(amended)
    button(zone,"修改手动时段").press("Enter")
    expect(fields.first).to_have_value("14:00")
    expect(fields.last).to_have_value("15:00")
    snapshot("editor")
    check.press("Enter")
    expect(zone.locator("textarea")).to_have_value(amended)
    minutes=[540,630,840,900]
    proposed=[row(day,t,t+90) for day,t in zip(days,minutes,strict=True)]
    for li,slot in zip(preview.all(),proposed,strict=True):
        expect(li).to_contain_text(slot["date"]+" · "+slot["start"]+"–"+slot["end"])
    assert desk()==before and api(office,"schedule")["sessions"]==baseline
    snapshot("preview")
    teacher.set_viewport_size(dict(width=1280,height=960))
    snapshot("wide")
    with teacher.expect_response("**/api/academic/requests") as request:
        submit.press("Enter")
    response=request.value
    assert response.ok
    submitted=response.request.post_data_json
    assert submitted["weeklyStarts"]==minutes and submitted["reason"]==amended and submitted["retryOf"]==parent
    rid=response.json()["id"]
    assert baseline==api(office,"schedule")["sessions"] and desk()=={**before,rid:"OFFICE"}
    expect(zone).to_contain_text("已提交新申请")
    snapshot("receipt")
    decide(rid,"APPROVE")
    assert desk()=={**before,rid:"APPROVED"}
    assert compare(baseline,api(office,"schedule")["sessions"],proposed)["savedCorrect"]
    for role,page in (("teacher",teacher),("student",student)):
        result=slots(s for s in api(page,"schedule")["sessions"] if s["courseId"]=="crs_01" and s["date"] in days)
        assert result==proposed
        report["readback"][role]=result
    assert not report["pageErrors"]
    report.update(original=original,blockers=blockers,before=before,parent=parent,child=rid,
                  submitted=submitted,after=desk(),unchangedBeforeApproval=True)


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
                  stages={},readback={},pageErrors=[],passed=False)
    try:
        with test_server(verification_fixture=True,jar=jar) as base, sync_playwright() as pw:
            browser=pw.chromium.launch(channel="msedge",headless=True)
            report["edge"]=browser.version
            expect.set_options(timeout=15000)
            try:
                verify(browser,base,args.out,report)
            finally:
                browser.close()
        assert report["jarSha256"]==package_digest(jar)
        report["passed"]=True
        print("PASS: both dates, errors, draft, consent, linked receipt, approval and readback")
    finally:
        (args.out/"manual.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    return int(not report["passed"])


if __name__=="__main__":
    raise SystemExit(main())
