"""Reproduce a changing set of approved applications in two separate admin sessions.
Run from backend, with a new H2 teaching database. No connection to a running service.
"""
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns, sleep
import traceback
from urllib.parse import parse_qs, urlsplit

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path.cwd() / "tools"))
from enterprise_ui_test import login, TEACHER
import local_test_server as server
from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
OLD = "bb7ae47cb43280e0ee86238da184101a8df402c298590b8c13a8d607b8bcc14e"
COURSE = "JAVA2026A"
NOTE = "保留意见样例"
DRAFT = "先核对其他年级的安排"
INCOMING = "另一个窗口办理此申请"
SEARCH = "**/api/academic?*approvedQuery=*"
ACCOUNTS = {"a": ("admin01", TEACHER[1]), "b": ("review30", TEACHER[1])}
SEED = """
INSERT INTO campus_admin(admin_id,login_name,name,password)
SELECT 'adm_30','review30','核验乙',password FROM campus_admin WHERE admin_id='adm_01';
INSERT INTO academic_request(request_id,kind,actor_id,actor_role,actor_name,term_id,course_id,teacher_id,
       proposed_slot,summary,reason,status,version,submitted_at)
SELECT LPAD(CAST(x AS VARCHAR),32,'0'),'EXTRA','t_01','TEACHER','归档样例','term_autumn','crs_01','t_01',
       '{"courseId":"crs_01","date":"2026-11-06","start":"09:00","end":"10:30","roomId":"rm_a"}',
       CONCAT('归档补课 ', x),'仅作排序样例','APPROVED',2,'2026-09-02 08:00:00'
FROM SYSTEM_RANGE(1,501);
"""


def digest(value):
    return sha256(value.encode()).hexdigest()


def sha(file):
    return sha256(file.read_bytes()).hexdigest()


def fixture(folder):
    text = server.FIXTURE.read_text("utf8")
    assert text.count("'2027-01-31'")==1
    file = folder/"sample.sql"
    file.write_text(text.replace("'2027-01-31'","'2037-12-31'") + "\n" + SEED, "utf8", newline="\n")
    return file


def prepare(api, url):
    def send(path, data=None, token=None, method="POST"):
        headers = {"Authorization":"Bearer "+token} if token else {}
        response = api.fetch(url+"/api/"+path, method=method, headers=headers, data=data)
        assert response.ok, response.status
        return response.json()

    def auth(account):
        return send("auth/login",dict(loginName=account[0],password=account[1]))["token"]

    a = auth(ACCOUNTS["a"])
    t = auth(TEACHER)
    send("academic/policies",dict(termId="term_autumn",classId="",version=0,allowConflict=False,
         requireApproval=True,creditLimit=None),a,"PUT")

    def apply(day, reason):
        slot = dict(courseId="crs_01", roomId="rm_a", date="2037-09-"+day, start="09:00", end="10:30")
        payload = dict(kind="EXTRA",courseId="crs_01",slot=slot,expectedRevision=0,expectedCode=COURSE,reason=reason)
        row = send("academic/requests",payload,t)
        assert row["status"] == "OFFICE"
        return row["id"]

    original = apply("14","已批准样例")
    approved = send("academic/requests/"+original+"/decision",dict(action="APPROVE",version=1,note="核对无误"),a)
    assert approved["status"]=="APPROVED"
    # Separate submission timestamps even with second precision.
    sleep(1.1)
    incoming = apply("15",INCOMING)
    other = apply("16",NOTE)
    assert len({original,incoming,other})==3

    def read(key):
        [record] = send("academic?requestId="+key, token=a, method="GET")["requests"]
        assert record["request_id"]==key
        return record

    base, late = read(original),read(incoming)
    assert base["submitted_at"] < late["submitted_at"] and late["status"]=="OFFICE"
    assert base["status"]=="APPROVED" and read(other)["status"]=="OFFICE"

    def finish(actor):
        actual = read(incoming)
        assert actual["reviewed_by"]==actor and actual["status"]=="APPROVED"
        assert read(other)["status"]=="OFFICE"
        return dict(after=actual["status"],by=digest(actor),draftStatus="OFFICE",
                    day=actual["approvedDates"],original=digest(original),incoming=digest(incoming))

    return original, incoming, finish


def button(locator, name):
    return locator.get_by_role("button",name=name,exact=True)


def enter(browser, base, name, width, errors):
    page = browser.new_page(viewport=dict(width=width,height=900),locale="zh-CN")
    page.set_default_timeout(12000)
    page.on("pageerror",lambda _: errors.append("page"))
    page.goto(base+"/#/login")
    with page.expect_response(lambda r:r.url.endswith("/api/me")) as who:
        login(page,ACCOUNTS[name])
    user = who.value.json()
    assert user["role"]=="ADMIN" and user["userId"]=={"a":"adm_01","b":"adm_30"}[name]
    button(page,"全部教务").click()
    page.locator("dialog[open] #staff-services").get_by_role("link",name="教务申请",exact=True).click()
    expect(page.locator("article.ac-request")).to_have_count(25)
    return page, user["userId"]


def search_page(url):
    parsed = urlsplit(url)
    args = parse_qs(parsed.query)
    if parsed.path == "/api/academic" and args.get("approvedQuery")==[COURSE]:
        return int(args["page"][0])
    return None


def segment(order,number):
    return order[(number-1)*25:number*25]


class Desk:
    def __init__(self,page,actor,legacy,folder):
        self.p,self.legacy,self.folder=page,legacy,folder
        self.find=page.locator("[data-find-approved]")
        self.search=page.locator("[data-search-all]")
        self.status=page.locator("[data-approved-count]")
        self.results=page.locator("[data-approved-results]")
        self.items=self.results.locator("article.ac-request")
        self.controls=page.locator("[data-approved-pages]")
        self.input=page.locator("article.ac-request").filter(has_text=NOTE).locator("textarea")
        self.width=page.viewport_size["width"]
        self.press=page.keyboard.press
        self.queries=[]
        self.posts=[]
        self.start=perf_counter_ns()
        self.events=dict(width=self.width,actor=digest(actor),queries=self.queries,screens={},views=[],timeline=[])
        page.on("request",self.request)
        page.on("response",self.arrived)
        self.input.fill(DRAFT)
        self.find.fill(COURSE)
        expect(self.status).to_have_attribute("role","status")

    def mark(self,action):
        self.events["timeline"].append([action,perf_counter_ns()-self.start])

    def arrived(self,response):
        n=search_page(response.url)
        if n:
            self.mark(f"receive:{n}")

    def request(self,request):
        n=search_page(request.url)
        if n:
            assert request.method=="GET"
            self.mark(f"send:{n}")
            self.queries.append(n)
        if request.method=="POST" and urlsplit(request.url).path.startswith("/api/academic"):
            self.posts.append("post")

    def capture(self,area,label):
        file=self.folder/f"{self.width}-{label}.png"
        area.screenshot(path=file,animations="disabled",
                        mask=[area.locator("small[id^=ac-match]")],mask_color="#71818C")
        self.events["screens"][file.name]=sha(file)

    def focus(self,control):
        expect(control).to_be_focused()
        expect(control).to_be_in_viewport()
        assert control.evaluate("""e=>{
            const r=e.getBoundingClientRect();
            return e.matches(':focus-visible') && r.width>=24 && r.height>=24 &&
               document.documentElement.scrollWidth<=innerWidth && getComputedStyle(e).outlineStyle!=='none'
        }""")

    def response(self,reply,order,n):
        assert reply.status==200 and search_page(reply.url)==n
        body=reply.json()
        assert body["page"]==dict(page=n,total=len(order),size=25)
        ids=[x["request_id"] for x in body["requests"]]
        assert ids==segment(order,n)
        ver=body.get("resultVersion")
        assert ver is None if self.legacy else re.fullmatch("[0-9a-f]{64}",ver)
        return dict(page=n,total=len(order),ids=list(map(digest,ids)),version=ver,http=reply.status)

    def state(self,order,n,action):
        expected=segment(order,n)
        expect(self.items).to_have_count(25)
        ids=self.items.evaluate_all("els=>els.map(e=>e.dataset.approvedApplication)")
        assert ids==expected
        expect(self.status).to_have_text(f"全部匹配 {len(order)} 条 · 第 {n} / 21 页 · Esc 返回申请第 1 页")
        self.mark("shown:"+action)
        self.events["views"].append(dict(action=action,status=self.status.inner_text(),
                                        page=n,ids=list(map(digest,ids))))

    def draft(self):
        expect(self.results).not_to_be_visible()
        self.focus(self.find)
        expect(self.find).to_have_value(COURSE)
        expect(self.input).to_have_value(DRAFT)

    def first(self,order,action):
        self.press("Tab")
        expect(self.search).to_be_focused()
        with self.p.expect_response(lambda r: search_page(r.url)==1) as got:
            self.press("Enter")
        self.events[action]=self.response(got.value,order,1)
        self.focus(button(self.items.first,"查创建记录"))
        self.state(order,1,action)

    def shifted(self,order):
        self.items.last.locator("[data-next-approved]").focus()
        with self.p.expect_response(lambda r:search_page(r.url)==2) as got:
            self.press("Enter")
        result=self.events["shifted"]=self.response(got.value,order,2)
        assert result["ids"][0]==self.events["first"]["ids"][-1]
        if self.legacy:
            self.focus(button(self.items.first,"查创建记录"))
            self.state(order,2,"repeat")
            self.capture(self.items.first,"repeated")
            self.press("Escape")
        else:
            expect(self.status).to_contain_text("补课结果已变化")
            self.mark("changed")
            self.events["notice"]=self.status.inner_text()
            self.capture(self.p.locator(".ac-finder"),"changed")
        self.draft()
        self.events["draftAfterChange"]=True
        self.first(order,"restart")
        button(self.controls,"下一页").focus()
        with self.p.expect_response(lambda r:search_page(r.url)==2) as got:
            self.press("Enter")
        self.events["stable"]=self.response(got.value,order,2)
        self.focus(button(self.items.first,"查创建记录"))
        self.state(order,2,"stable")
        self.capture(self.items.first,"stable")

    def reverse(self,order):
        prev=button(self.controls,"上一页")
        nxt=button(self.controls,"下一页")
        held=[]
        def wait(route):
            assert search_page(route.request.url)==3
            held.append((route,route.fetch()))
        self.p.route(SEARCH,wait,times=1)
        nxt.focus()
        self.press("Enter")
        expect(self.search).to_have_attribute("aria-busy","true")
        for _ in range(200):
            if held:break
            self.p.wait_for_timeout(50)
        route,source=held.pop()
        self.events["delayed"]=self.response(source,order,3)
        self.mark("held:3")
        self.press("Shift+Tab")
        expect(prev).to_be_focused()
        self.mark("selectPrevious")
        if self.legacy:
            self.press("Enter")
            assert self.queries[-1]==3
        else:
            with self.p.expect_response(lambda r:search_page(r.url)==1) as first:
                self.press("Enter")
            self.events["reverse"]=self.response(first.value,order,1)
            self.focus(button(self.items.first,"查创建记录"))
            self.state(order,1,"reversed")
        with self.p.expect_response(lambda r:search_page(r.url)==3) as late:
            self.mark("release:3")
            route.fulfill(response=source)
        assert self.events["delayed"]==self.response(late.value,order,3)
        expect(self.search).not_to_have_attribute("aria-busy","true")
        self.p.evaluate("()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve(true))))")
        self.state(order,2 if self.legacy else 1,"settled")
        self.focus(prev if self.legacy else button(self.items.first,"查创建记录"))
        self.events["focus"]="previous" if self.legacy else "firstRecord"
        self.capture(self.p.locator(".ac-finder"),"settled")
        self.press("Escape")
        self.draft()
        self.events["draftAfterReverse"]=True
        assert not self.posts
        self.events["deskWrites"]=len(self.posts)
        return self.events


def run(jar,output):
    signature=sha(jar)
    server.assert_runtime_fixture_free(jar)
    assert not output.exists()
    output.parent.mkdir(exist_ok=True,parents=True)
    with TemporaryDirectory() as tmp:
        temp=Path(tmp)
        folder=temp/"evidence"
        folder.mkdir()
        copied=Path(shutil.copyfile(jar,temp/"app.jar"))
        seed=server.FIXTURE
        server.FIXTURE=fixture(temp)
        errors=[]
        print("Starting isolated H2",flush=True)
        with server.test_server(jar=copied,verification_fixture=True) as url, sync_playwright() as pw:
            api=pw.request.new_context()
            original, incoming, finish=prepare(api,url)
            print("502 approved and two pending",flush=True)
            browser=pw.chromium.launch(channel="msedge")
            order=[original]+[f"{n:032d}" for n in range(501,0,-1)]
            desks=[]
            for width in (320,1280):
                p,actor=enter(browser,url,"a",width,errors)
                d=Desk(p,actor,signature==OLD,folder)
                d.first(order,"first")
                d.capture(d.items.last,"boundary")
                desks.append(d)
                print("Before insertion",width,flush=True)
            b,operator=enter(browser,url,"b",1280,errors)
            row=b.locator("article.ac-request").filter(has_text=INCOMING)
            row.locator("textarea").fill("已核对，允许补课")
            endpoint="/api/academic/requests/"+incoming+"/decision"
            for d in desks:
                d.mark("B:submit")
            with b.expect_response(lambda r:urlsplit(r.url).path==endpoint) as approved:
                button(row,"通过").click()
            reply=approved.value
            assert reply.status==200 and reply.request.method=="POST" and reply.json()["status"]=="APPROVED"
            outcome=finish(operator)
            for d in desks:
                d.mark("B:readback")
            outcome.update(http=reply.status,request=digest(reply.headers["x-request-id"]))
            print("Second admin approved",flush=True)
            order.insert(0,incoming)
            samples=[]
            for d in desks:
                d.p.bring_to_front()
                d.shifted(order)
                samples.append(d.reverse(order))
                print("Reversed",d.width,flush=True)
            api.dispose()
            data=dict(jar=signature,script=sha(HERE/"collect.py"),fixture=sha(seed),seed=sha(server.FIXTURE),
                      engine="msedge",browser=browser.version,store="H2",outcome=outcome,samples=samples,
                      utc=datetime.now(timezone.utc).isoformat(timespec="seconds"),pageErrors=len(errors))
            browser.close()
        assert signature==sha(copied)==sha(jar) and not errors
        (folder/"evidence.json").write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n","utf8")
        shutil.copytree(folder,output)


if __name__=="__main__":
    if not __debug__ or len(sys.argv)!=3:
        raise SystemExit("Run from backend with Python 3.12 -B -X utf8 collect.py JAR NEW_OUTPUT")
    for key in list(os.environ):
        if key.upper() not in {"PATH","PATHEXT","SYSTEMROOT","SYSTEMDRIVE","WINDIR","TEMP","TMP","COMSPEC",
                               "USERPROFILE","LOCALAPPDATA","APPDATA","JAVA_HOME","PROGRAMDATA","PROGRAMFILES",
                               "PROGRAMFILES(X86)","PROGRAMW6432","HOMEDRIVE","HOMEPATH"}:
            del os.environ[key]
    try:
        run(*(Path(n).resolve() for n in sys.argv[1:]))
    except Exception as exc:
        frames=[f"{item.name}@{item.lineno}" for item in traceback.extract_tb(exc.__traceback__)
                if Path(item.filename).resolve().parent==HERE]
        raise SystemExit(f"Capture failed {type(exc).__name__}, {' '.join(frames)}") from None
    print("PASS",flush=True)
