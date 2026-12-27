"""Use from backend with a verified local JAR and an empty output directory."""
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import traceback

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path("tools").resolve()))
for key in tuple(os.environ):
    if key.upper() not in {"SYSTEMROOT", "WINDIR", "COMSPEC", "PATH", "PATHEXT", "TEMP", "TMP",
                            "USERPROFILE", "LOCALAPPDATA", "JAVA_HOME", "SYSTEMDRIVE", "PROGRAMDATA",
                            "APPDATA", "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMW6432"}:
        del os.environ[key]
from playwright.sync_api import sync_playwright, expect
import local_test_server as server
from verify_local_reliability import send, loopback_port
from e2e_test import TEACHER

JAR = "bb7ae47cb43280e0ee86238da184101a8df402c298590b8c13a8d607b8bcc14e"
URL = "/api/teacher/courses/crs_01/scoresheets/grp_01a"
IDS = [f"stu_010{i}" for i in range(1, 5)] + [f"extra{i}" for i in range(10, 57)]
EXTRA = """
INSERT INTO student(student_id,sno,name,class_id,created_at)
SELECT CONCAT('extra',x), CONCAT('20990000',x), CONCAT('样本',x), 'cls_01', CURRENT_TIMESTAMP
FROM SYSTEM_RANGE(10,56);
INSERT INTO course_member(course_id,student_id,group_id,joined_class_id,joined_class_name,joined_at)
SELECT 'crs_01', student_id, 'grp_01a','cls_01','2026计算机应用1班',CURRENT_TIMESTAMP
FROM student WHERE student_id LIKE 'extra%';
INSERT INTO score(scoresheet_id,student_id,score,updated_at)
SELECT 'sh_01a',student_id,CASE WHEN student_id='extra56' THEN 99.5 ELSE 72 END,CURRENT_TIMESTAMP
FROM student WHERE student_id LIKE 'extra%';
"""


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def scores(items):
    assert [row["studentId"] for row in items] == IDS[:len(items)]
    return [row["score"] for row in items]


def open_sheet(page, base):
    page.set_default_timeout(20000)
    page.goto(base+"/#/login")
    page.fill("#loginName",TEACHER[0])
    page.fill("#password",TEACHER[1])
    page.click("#login-btn")
    expect(page.locator(".rail")).to_be_visible()
    with page.expect_response(lambda r: URL+"?" in r.url) as info:
        page.goto(base+"/#/teacher/courses/crs_01?group=grp_01a")
    body = info.value.json()
    expect(page.locator("input[data-student]")).to_have_count(50)
    return dict(version=body["version"], page=body["page"], size=body["pageSize"],
                total=body["classTotal"], values=scores(body["scores"]))


def field(page, i):
    return page.locator(f'input[data-student="{IDS[i]}"]')


def put(page, button):
    page.bring_to_front()
    with page.expect_response(lambda r:r.url.endswith(URL) and r.request.method=="PUT") as response:
        page.click("#"+button)
    res = response.value
    payload = res.request.post_data_json
    body = res.json()
    row, = payload["scores"]
    event = dict(status=res.status, v=payload["version"], row=IDS.index(row["studentId"])+1, value=row["score"])
    if res.ok:
        expect(page.locator("#draft-indicator")).to_have_text("已暂存")
        return dict(event, current=body["version"], changed=body["savedDraftCount"])
    expect(page.locator("#preview-latest")).to_have_text("查看最新值")
    expect(page.locator("#keep-mine")).to_have_text("保留我填的")
    return dict(event, current=body["currentVersion"], error=body["error"], rejected=body["rejectedWrite"],
                received=body["yourVersion"], latest=scores(body["latestValues"]), draft=field(page,0).input_value())


def preview(page, requests):
    page.bring_to_front()
    start=len(requests)
    page.click("#preview-latest")
    panel=page.locator("#latest-snapshot")
    expect(panel).to_be_visible()
    title=panel.locator("#snapshot-version").inner_text()
    cells=panel.locator("tbody tr td:last-child").all_text_contents()
    return dict(label=title, values=cells, editable=panel.locator("input,textarea,select,[contenteditable=true]").count(),
                requests=requests[start:], draft=field(page,0).input_value())


def exercise(browser, base):
    port=loopback_port(base)
    code, session, _ = send(port, "POST", "/api/auth/login", body=dict(loginName=TEACHER[0],password=TEACHER[1]))
    assert code==200
    token=session["token"]

    def read():
        status, body, _ = send(port, "GET", URL+"?pageSize=100", token)
        assert status==200 and body["status"]=="DRAFT"
        return dict(version=body["version"], values=scores(body["scores"]), recorded=body["classRecorded"])

    a,b = (browser.new_page(viewport={"width":1440,"height":960}) for _ in range(2))
    data=dict(start=read(), first=open_sheet(a, base), second=open_sheet(b, base))
    print("Both windows open",flush=True)
    watched=[]
    b.on("request", lambda req: watched.append(req.method) if URL in req.url else None)
    field(a,1).fill("97")
    field(b,0).fill("79.5")
    data["a1"]=put(a,"ws-save")
    data["b1"]=put(b,"ws-save")
    data["afterFirstRejection"]=read()
    print("First conflict observed",flush=True)
    field(a,1).fill("76")
    data["a2"]=put(a,"ws-save")
    data["beforeView"]=read()
    data["view1"]=preview(b, watched)
    data["b2"]=put(b,"keep-mine")
    data["view2"]=preview(b, watched)
    data["b3"]=put(b,"keep-mine")
    expect(field(b,1)).to_have_value("76")
    data["afterRetry"]=read()
    print("Retry complete",flush=True)
    inputs=[dict(studentId=IDS[0],score=66),dict(studentId=IDS[1],score=101)]
    status, body, _ = send(port,"PUT",URL,token,dict(version=data["afterRetry"]["version"], scores=inputs))
    err, = body["fieldErrors"]
    data["illegal"]=dict(submitted=[e["score"] for e in inputs], status=status, error=body["error"],
                         partial=body["partialSave"], row=err["row"], identified=err.get("studentId")==IDS[1])
    data["afterIllegal"]=read()
    a.reload()
    expect(field(a,0)).to_have_value("79.5")
    expect(field(a,1)).to_have_value("76")
    data["reloaded"]=[field(a,i).input_value() for i in (0,1)]
    a.click('[data-sheet-page="2"]')
    expect(field(a,50)).to_have_value("99.5")
    data["page2"]=field(a,50).input_value()
    return data


def collect(jar, output):
    assert digest(jar)==JAR and not output.exists()
    server.assert_runtime_fixture_free(jar)
    with TemporaryDirectory() as temp:
        addition=Path(temp)/"extra.sql"
        addition.write_text(EXTRA,encoding="utf8")
        args=[s+","+addition.as_uri() if s.startswith("--spring.sql.init.data-locations=") else s
              for s in server.fixture_args()]
        with server.test_server(*args,jar=jar,env=server.server_env(os.environ, True)) as base, sync_playwright() as p:
            browser=p.chromium.launch(channel="msedge")
            data=exercise(browser,base)
            data.update(browser=browser.version,utc=datetime.now(timezone.utc).isoformat(timespec="seconds"))
            browser.close()
    assert digest(jar)==JAR
    data.update(jar=JAR,fixture=digest(server.FIXTURE), script=digest(Path(__file__)))
    with output.open("x",encoding="utf8") as f:
        json.dump(data,f,ensure_ascii=False,indent=2)


if __name__=="__main__":
    if not __debug__ or len(sys.argv)!=3:
        raise SystemExit("Use python -B -X utf8 collect.py JAR NEW_RESULT_FILE")
    try:
        collect(*(Path(s).resolve() for s in sys.argv[1:]))
    except Exception as error:
        frames=[f"{f.name}@{f.lineno}" for f in traceback.extract_tb(error.__traceback__) if Path(f.filename).parent.resolve()==HERE]
        raise SystemExit(f"{type(error).__name__}: {' / '.join(frames)}") from None
    print("Capture complete")
