"""Measure teaching fixture entry paths in a fresh local browser and JVM."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path("tools").resolve()))
from local_test_server import test_server, assert_runtime_fixture_free, FIXTURE
from playwright.sync_api import sync_playwright

OUT = Path(__file__).resolve().parent
LOGIN = "/api/auth/login"
SHA = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
ACCOUNT = json.loads(Path("src/test/resources/demo/demo-accounts.json").read_text("utf8"))
BOX = """el=>{
 const r=el.getBoundingClientRect();
 const hit=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);
 return {x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),
 first:r.width>0&&r.height>0&&r.left>=-0.5&&r.top>=-0.5&&r.bottom<=innerHeight+1&&
 r.right<=innerWidth+1&&!!hit&&(el.contains(hit)||!!el.closest('tr')&&el.closest('tr').contains(hit))}
}"""


def box(el):
    return el.evaluate(BOX)


def shot(el, name):
    path = OUT / (name + ".png")
    el.screenshot(path=path, animations="disabled", timeout=5000)
    return {"file": path.name, "sha256": SHA(path)}


def form(page, events):
    field = page.locator("#loginName")
    pwd = page.locator("#password")
    button = page.locator("#login-btn")
    alert = page.locator("#login-err")
    checks = []
    for key in ("loginName", "password"):
        if key == "password":
            field.fill(ACCOUNT["teacher"])
        button.click()
        alert.wait_for()
        checks.append(dict(error=alert.inner_text(), focus=page.evaluate("document.activeElement.id"),
                           submissions=events.count(LOGIN)))
    pwd.fill(ACCOUNT["password"] + chr(33))
    with page.expect_response(lambda r: urlsplit(r.url).path == LOGIN) as reply:
        button.click()
    page.wait_for_function("document.querySelector('#login-err').textContent.length>0")
    return dict(empty=checks, status=reply.value.status, error=reply.value.json()["error"],
                message=alert.inner_text(), retained=field.input_value()==ACCOUNT["teacher"],
                cleared=not pwd.input_value(), focus=page.evaluate("document.activeElement.id"),
                submissions=events.count(LOGIN), evidence=shot(alert, "error"))


def click(page, target, ready):
    entry = page.locator('.rail [data-nav="'+target+'"], .rail [href="'+target+'"]')
    start = page.url.split("#")[-1]
    result = dict(start=start, label=entry.inner_text(), before=box(entry))
    entry.click()
    page.locator(ready).first.wait_for()
    return dict(result, clicks=1, end=page.url.split("#")[-1])


def journey(browser, base, width, height, role, data):
    page = browser.new_page(viewport={"width":width,"height":height}, reduced_motion="reduce",
                            service_workers="block")
    page.set_default_timeout(9000)
    events = []
    page.route("**/*", lambda r: r.continue_() if r.request.url.startswith(base+"/") else r.abort())
    page.on("request",lambda r: events.append(urlsplit(r.url).path))
    page.goto(base+"/#/login")
    page.locator("#loginName").wait_for()
    if role == "teacher" and width==1440 and "recovery" not in data:
        data["recovery"] = form(page, events)
    else:
        page.fill("#loginName", ACCOUNT[role])
    page.fill("#password", ACCOUNT["password"])
    events.clear()
    page.evaluate("""()=>document.querySelector('#login-form').addEventListener('submit',()=>{
      window.busySeen=document.querySelector('#login-btn').disabled
    },{once:true})""")
    with page.expect_response(lambda r: urlsplit(r.url).path==LOGIN) as response:
        page.click("#login-btn")
    page.locator("#queue li" if role=="teacher" else "#sealed small").first.wait_for()
    page.evaluate("document.fonts.ready")
    result = dict(width=width, height=height, role=response.value.json()["user"]["role"],
                  busy=page.evaluate("window.busySeen"), landing=page.url.split("#")[-1],
                  requests=[e for e in events if e.startswith("/api/")],
                  overflow=page.evaluate("document.documentElement.scrollWidth-innerWidth"))
    if role=="teacher":
        result["groups"]=page.locator("#queue li").count()
        result["rail"]=shot(page.locator(".rail"),"nav-"+str(width))
        result["courses"]=click(page,"#/teacher/courses",".course-card")
        result["courseCount"]=page.locator(".course-card").count()
        result["return"]=click(page,"#/teacher/dashboard","#queue li")
        result["classes"]=click(page,"#/teacher/classes","#student-list tbody tr")
        result["directoryRows"]=page.locator("#student-list tbody tr").count()
    else:
        text = page.locator("main").inner_text()
        result["reminder"]=box(page.locator("#sealed small"))
        result["reminderText"]=page.locator("#sealed small").inner_text()
        result["landingRows"]=page.locator(".student-courses tbody tr:visible").count()
        result["navItems"]=page.locator(".rail a:visible").all_inner_texts()
        with page.expect_response(lambda r: urlsplit(r.url).path=="/api/student/me") as identity, \
             page.expect_response(lambda r: urlsplit(r.url).path=="/api/student/courses") as courses:
            result["grades"]=click(page,"#/student/grades",".student-courses tbody tr")
        affiliation=identity.value.json()["className"]
        result["landingHasClass"]=affiliation in text
        title=page.locator(".study-kicker")
        result["classMatched"]=affiliation in title.inner_text()
        result["classLocation"]=box(title)
        items=courses.value.json()["items"]
        result["expectedRows"]=len(items)
        rows=page.locator(".student-courses tbody tr")
        result["rows"]=[]
        for row in rows.all():
            status=row.locator(".chip")
            course=next(c for c in items if c["name"]==row.get_attribute("data-name"))
            result["rows"].append(dict(status=status.inner_text(),position=box(status),
                              matched=status.inner_text()==(course.get("statusLabel") or "未公布")))
        result["table"]=shot(page.locator(".student-courses"),"grades-"+str(width))
        for record, row in zip(result["rows"],rows.all()):
            status=row.locator(".chip")
            status.scroll_into_view_if_needed()
            record["reachable"]=box(status)["first"]
    page.close()
    return result


def main(source):
    assert_runtime_fixture_free(source)
    data={"jar":SHA(source),"fixture":SHA(FIXTURE),"cases":[]}
    if "--reuse-form" in sys.argv:
        previous=json.loads((OUT/"results.json").read_text("utf8"))
        assert previous["jar"]==data["jar"] and previous["fixture"]==data["fixture"]
        data["recovery"]=previous["recovery"]
        data["retainedPriorFormEvidence"]=True
    with TemporaryDirectory(dir=OUT.parent) as folder:
        os.environ["TMP"]=os.environ["TEMP"]=folder
        jar=Path(folder)/"application.jar"
        shutil.copyfile(source,jar)
        assert SHA(jar)==data["jar"]
        with test_server(jar=jar,verification_fixture=True) as base,sync_playwright() as pw:
            browser=pw.chromium.launch(channel="msedge",headless=True)
            data["edge"]=browser.version
            for width,height in [(1440,900),(320,800)]:
                for role in ["teacher","student"]:
                    print(width,role,flush=True)
                    data["cases"].append(journey(browser,base,width,height,role,data))
            browser.close()
    assert SHA(source)==data["jar"]
    (OUT/"results.json").write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n","utf8")


if __name__=="__main__":
    main(Path(sys.argv[1] if len(sys.argv)>1 else "target/assessment/r14release/student-management-system-1.0.0.jar").resolve())

