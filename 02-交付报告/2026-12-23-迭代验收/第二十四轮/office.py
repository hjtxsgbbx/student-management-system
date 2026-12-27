"""Run from backend with Python 3.12, Playwright and Edge, using an isolated fixture."""
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

sys.path.insert(0,'tools')
from playwright.sync_api import sync_playwright, expect
from enterprise_ui_test import login
from local_test_server import fixture_args, test_server, server_env, assert_runtime_fixture_free
from verify_routes import Audit

if len(sys.argv) != 3 or not __debug__:
    raise SystemExit("Run without -O from backend: python -B -X utf8 office.py APP_JAR NEW_JSON")
jar = Path(sys.argv[1]).resolve(strict=True)
output = Path(sys.argv[2])
if output.exists():
    raise FileExistsError(output)
output.parent.mkdir(parents=True, exist_ok=True)
before = sha256(jar.read_bytes()).hexdigest()
assert_runtime_fixture_free(jar)
with test_server(*fixture_args(), "--management.endpoints.web.exposure.include=health,mappings",
                 env=server_env(os.environ,True),jar=jar) as base:
    audit=Audit(base)
    token=audit.login("teacher01")
    office=audit.login("admin01")
    def api(method, path, body):
        return audit.call(method, "/"+path, office, body)
    term = api("POST", "campus/terms", dict(title="三周在线审批", start="2028-01-01", end="2028-12-31"))["termId"]

    def offer(code, name):
        return api("POST", "campus/offerings", dict(termId=term, code=code, name=name,
                   teacherId="t_01", credits=2, capacity=12))["courseId"]

    course = offer("ON-01", "分周在线审批课")
    other = offer("ON-02", "在线审批占用课")
    days = ["2028-10-04", "2028-10-11", "2028-10-18"]
    direct=api("POST", "schedule/sessions", dict(kind="CLASS", rows=[
        dict(courseId=other, roomId="rm_a", date=days[0], start="06:00", end="10:30"),
        dict(courseId=other, roomId="rm_a", date=days[1], start="09:00", end="13:30")]))["saved"]
    api("PUT", "academic/policies", dict(termId=term, classId="", version=0, creditLimit=None,
                                        allowConflict=False, requireApproval=True))
    opening=next(c for c in audit.call("GET","/schedule",token)["courses"] if c["courseId"]==course)
    original=dict(courseId=course, roomId="rm_a", date="2028-11-01", start="10:30", end="12:00")
    item=audit.call("POST","/academic/requests",token,dict(kind="EXTRA",courseId=course,slot=original,
        weeklyStarts=[630,450,540],expectedRevision=opening["revision"],expectedCode=opening["code"],
        reason="实验室分时开放，申请分三周补课"))
    api("POST","academic/requests/"+item["id"]+"/decision",
        dict(action="APPROVE",version=1,note="核对审批后操作记录"))
    saved = [s["sessionId"] for s in audit.call("GET", "/schedule", token)["sessions"] if s["courseId"] == course]
    assert len(saved)==3 and len(direct)==2
    checks=[]
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel="msedge")
        page=browser.new_page(viewport={"width":1280,"height":960})
        page.set_default_timeout(20000)
        errors=[]
        page.on("pageerror",lambda error: errors.append(type(error).__name__))
        page.goto(base+"/#/login")
        login(page,("admin01","123456"))
        page.goto(base+"/#/campus/alerts")
        field=page.locator('[data-history] input[name=q]')
        table=page.locator("[data-records]")
        expect(field).to_be_visible()
        for width,action,query,ids in [(1280,"直接排课",direct[-1],direct),
                                        (1280,"批准补课",item["id"],saved),
                                        (375,"批准补课",saved[1],saved),
                                        (320,"直接排课",direct[0],direct)]:
            page.set_viewport_size({"width":width,"height":900})
            field.fill(query)
            with page.expect_response(lambda r:"/api/campus/history?" in r.url and query in r.url) as search:
                field.press("Enter")
            response=search.value
            assert response.ok
            rows=response.json()["rows"]
            assert len(rows)==1 and rows[0]["action_name"]==action
            row=rows[0]
            expect(table).to_contain_text(action)
            expect(table).to_contain_text(query)
            expect(table.locator("tbody tr")).to_have_count(1)
            expect(table).to_contain_text(row["event_id"])
            expect(table).to_contain_text(row["actor"])
            for session in ids:
                expect(table).to_contain_text(session)
            assert all(s in row["details"] for s in ids)
            assert page.evaluate("document.documentElement.scrollWidth") <= width
            checks.append(dict(width=width,query=query,status=response.status,count=len(rows),
                               action=action,actor=row["actor"],sessions=ids,request=row["event_id"],
                               details=row["details"],bodyWidth=page.evaluate("document.documentElement.scrollWidth")))
        assert not errors
        report=dict(utc=datetime.now(timezone.utc).isoformat(timespec="seconds"),jar=sha256(jar.read_bytes()).hexdigest(),
                    script=sha256(Path(__file__).read_bytes()).hexdigest(),browser=browser.version,
                    engine="msedge",store="H2",humanAttempts=0,pageErrors=errors,application=item["id"],queries=checks)
        browser.close()
assert before == report["jar"] == sha256(jar.read_bytes()).hexdigest()
with output.open("x",encoding="utf8") as stream:
    json.dump(report,stream,indent=2,ensure_ascii=False)
print("PASS office audit, 4 searches in Edge")
