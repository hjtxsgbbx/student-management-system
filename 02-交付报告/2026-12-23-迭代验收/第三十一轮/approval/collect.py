"""Count coalesced browser reads against two frozen builds, each with an isolated H2 fixture.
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
COURSE = "JAVA2026A"
NOTE = "保留意见样例"
DRAFT = "先核对其他年级的安排"
INCOMING = "另一个窗口办理此申请"
SEARCH = "**/api/academic?*approvedQuery=*"
ACCOUNTS = {"a": ("admin01", TEACHER[1]), "b": ("review31", TEACHER[1])}
SEED = """
INSERT INTO campus_admin(admin_id,login_name,name,password)
SELECT 'adm_31','review31','核验乙',password FROM campus_admin WHERE admin_id='adm_01';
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
    assert user["role"]=="ADMIN" and user["userId"]=={"a":"adm_01","b":"adm_31"}[name]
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
    def __init__(self,page,actor,folder):
        self.p,self.folder=page,folder
        self.find=page.locator("[data-find-approved]")
        self.search=page.locator("[data-search-all]")
        self.status=page.locator("[data-approved-count]")
        self.results=page.locator("[data-approved-results]")
        self.items=self.results.locator("article.ac-request")
        self.controls=page.locator("[data-approved-pages]")
        self.input=page.locator("article.ac-request").filter(has_text=NOTE).locator("textarea")
        self.width=page.viewport_size["width"]
        self.press=page.keyboard.press
        self.start=perf_counter_ns()
        self.sent, self.writes, self.queue = [], [], []
        self.held={}
        self.steps, self.views = {}, {}
        self.events=dict(width=self.width,actor=digest(actor),screens={},steps=self.steps,
                         timeline=[],views=self.views,queries=self.sent)
        page.on("request",self.request)
        page.route(SEARCH,lambda route:self.queue.append(route))
        self.input.fill(DRAFT)
        self.find.fill(COURSE)
        expect(self.status).to_have_attribute("role","status")

    def mark(self,action):
        self.events["timeline"].append([action,perf_counter_ns()-self.start])

    def request(self,request):
        url=urlsplit(request.url)
        if url.path=="/api/academic" and "approvedQuery" in parse_qs(url.query):
            self.sent.append([request.method,search_page(request.url)])
        if url.path.startswith("/api/academic") and request.method not in ("GET","HEAD","OPTIONS"):
            self.writes.append(request.method)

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

    def frames(self):
        self.p.evaluate("()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve(true))))")

    def send(self,name,target,n,keys=("Enter",)):
        """Issue real user actions. Keep every response pending until deliver(), even on the old build."""
        assert not self.queue and name not in self.steps
        control={"search":self.search,"input":self.find,"next":button(self.controls,"下一页"),
                 "back":button(self.controls,"上一页"),"previousRow":self.items.first.locator("[data-prev-approved]"),
                 "nextRow":self.items.last.locator("[data-next-approved]")}[target]
        count=len(self.sent)
        self.mark("act:"+name)
        for key in keys:
            if key=="click":
                control.click()
            else:
                control.press(key)
            expect(self.search).to_have_attribute("aria-busy","true")
        self.frames()
        assert self.sent[count:]==[["GET",n]]*len(self.queue)
        reads=[]
        self.steps[name]=dict(control=target,page=n,actions=list(keys),reads=reads)
        self.held[name]=[]
        for route in self.queue:
            source=route.fetch(max_redirects=0)
            assert source.status==200 and search_page(source.url)==n
            data=source.json()
            assert data["page"]==dict(page=n,total=len(self.order),size=25)
            ids=[x["request_id"] for x in data["requests"]]
            assert ids==segment(self.order,n) and re.fullmatch("[0-9a-f]{64}",data["resultVersion"])
            reads.append(dict(http=source.status,request=digest(source.headers["x-request-id"]),
                              total=len(self.order),ids=list(map(digest,ids)),version=data["resultVersion"]))
            self.held[name].append((route,source))
        self.queue.clear()
        self.mark("held:"+name)

    def deliver(self,name,fail=False):
        for (route,source),read in zip(self.held.pop(name),self.steps[name]["reads"],strict=True):
            with self.p.expect_response(lambda r:r.request==route.request) as got:
                if fail:
                    # Only this delivery is replaced. Record the real application response separately.
                    route.fulfill(status=503,json={"message":"模拟暂时不可用"})
                else:
                    route.fulfill(response=source)
            reply=got.value
            assert reply.finished() is None and reply.status==(503 if fail else 200)
            read["delivered"]=reply.status
            if not fail:
                assert reply.json()==source.json()
            self.mark("receive:"+name)
        self.frames()

    def shown(self,name,n,last=False):
        expect(self.search).not_to_have_attribute("aria-busy","true")
        expect(self.items).to_have_count(25)
        ids=self.items.evaluate_all("els=>els.map(e=>e.dataset.approvedApplication)")
        assert ids==segment(self.order,n)
        expect(self.status).to_have_text(f"全部匹配 {len(self.order)} 条 · 第 {n} / 21 页 · Esc 返回申请第 1 页")
        self.focus(button(self.items.last if last else self.items.first,"查创建记录"))
        self.views[name]=dict(page=n,focus="last" if last else "first",status=self.status.inner_text(),
                              ids=list(map(digest,ids)))
        self.mark("shown:"+name)

    def local(self,name,notice=None,query=COURSE,draft=DRAFT,editing=False):
        expect(self.results).to_have_count(0)
        expect(self.search).not_to_have_attribute("aria-busy","true")
        expect(self.find).to_have_value(query)
        expect(self.input).to_have_value(draft)
        if notice:
            expect(self.status).to_contain_text(notice)
        self.focus(self.input if editing else self.find)
        self.views[name]=dict(query=self.find.input_value(),draft=digest(self.input.input_value()),
                              status=self.status.inner_text(),focus="draft" if editing else "input")
        self.mark("local:"+name)

    def first(self,order):
        self.order=order
        self.send("burst","search",1,("click","click","Enter","Enter"))
        self.capture(self.p.locator(".ac-finder"),"pending")
        self.deliver("burst")
        self.shown("initial",1)

    def exercise(self,order):
        self.order=order
        self.send("shift","nextRow",2)
        self.deliver("shift")
        self.local("changed","补课结果已变化")
        self.capture(self.p.locator(".ac-finder"),"changed")

        self.send("fail","search",1,("Enter","Enter"))
        self.deliver("fail",fail=True)
        self.local("failed","查全部失败")
        self.capture(self.p.locator(".ac-finder"),"failed")
        self.send("retry","search",1)
        self.deliver("retry")
        self.shown("retried",1)
        self.send("turn","next",2,("Enter","Enter","Enter"))
        self.deliver("turn")
        self.shown("second",2)
        self.capture(self.items.first,"second")

        # The newer choice is rendered before page 3 arrives.
        self.send("slow","next",3,("Enter","Enter"))
        self.send("reverse","back",1)
        self.deliver("reverse")
        self.shown("reverse",1)
        self.deliver("slow")
        self.shown("settled",1)
        self.capture(self.p.locator(".ac-finder"),"settled")

        # First and final choices ask for page 1. The row link now requires the last record.
        self.send("again","next",2)
        self.deliver("again")
        self.shown("again",2)
        self.send("left","back",1)
        self.send("right","next",3)
        self.send("last","previousRow",1)
        self.deliver("left")
        self.deliver("last")
        self.shown("last",1,True)
        self.deliver("right")
        self.shown("afterLate",1,True)
        self.capture(self.items.last,"last")

        # The same URL is used by a version-bound page turn and a new, unbound query.
        self.send("second","next",2)
        self.deliver("second")
        self.shown("secondAgain",2)
        self.send("bound","back",1)
        self.send("fresh","search",1)
        self.send("keyboard","input",1,("Enter","Enter"))
        self.deliver("bound")
        expect(self.search).to_have_attribute("aria-busy","true")
        self.deliver("fresh")
        self.deliver("keyboard")
        self.shown("fresh",1)

        self.send("closed","search",1)
        self.press("Escape")
        self.local("dismissed","已返回申请第")
        self.send("reopen","search",1)
        self.deliver("closed")
        expect(self.search).to_have_attribute("aria-busy","true")
        self.send("repeat","search",1)
        self.deliver("reopen")
        self.deliver("repeat")
        self.shown("reopened",1)

        self.press("Escape")
        self.send("editing","search",1)
        self.find.fill("20970229")
        self.deliver("editing")
        self.local("edited","日期无效",query="20970229")
        self.find.fill(COURSE)
        self.send("draft","search",1,("Enter","Enter"))
        revised="草稿已修改，等待核实"
        self.input.fill(revised)
        self.deliver("draft")
        self.local("draft",draft=revised,editing=True)
        assert not self.writes and not self.queue and not self.held
        self.events["deskWrites"]=len(self.writes)
        assert len(self.sent)==sum(len(step["reads"]) for step in self.steps.values())
        print(self.width,"actions",sum(len(step["actions"]) for step in self.steps.values()),
              "reads",len(self.sent),flush=True)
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
                d=Desk(p,actor,folder)
                d.first(order)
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
                samples.append(d.exercise(order))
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
