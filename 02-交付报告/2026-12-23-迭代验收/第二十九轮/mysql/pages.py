"""Run from backend. Isolated MySQL only. Record a single real approval and 501 tied archive rows."""
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns

sys.dont_write_bytecode = True
from hashlib import sha256

JAR = "bb7ae47cb43280e0ee86238da184101a8df402c298590b8c13a8d607b8bcc14e"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


HERE = Path(__file__).resolve().parent
FIELDS = {"approvedDates", "courseName", "subjectCode", "sectionCode", "submittedCourseName", "submittedSubjectCode"}
SEARCH = "/api/academic?approvedQuery="
FILL = """
INSERT INTO academic_request(request_id,kind,actor_id,actor_role,actor_name,term_id,course_id,
    teacher_id,proposed_slot,summary,reason,status,version,submitted_at)
WITH RECURSIVE seq(n) AS (SELECT 1 UNION ALL SELECT n+1 FROM seq WHERE n<501)
SELECT LPAD(n,32,'0'),kind,actor_id,actor_role,actor_name,term_id,course_id,
       teacher_id,proposed_slot,'存档旧格式','旧理由',status,version,'2099-01-01 10:00:00'
FROM academic_request CROSS JOIN seq WHERE request_id='{original}'
"""


def run(db, port):
    from collect import DB, REQUEST, send
    auth = {}
    for role, login in (("office","admin01"), ("teacher","teacher01"), ("student","s2026010101")):
        status, body, _ = send(port, "POST", "/api/auth/login", body=dict(loginName=login, password="123456"))
        assert status == 200
        auth[role] = body["token"]

    def call(path, payload=None, role="office", method=None):
        status, body, _ = send(port, method or ("POST" if payload else "GET"), path, auth[role], payload)
        assert status == 200, (status, body.get("error"))
        return body

    call("/api/academic/policies", dict(termId="term_autumn", classId="", version=0, allowConflict=False,
         requireApproval=True, creditLimit=None), method="PUT")
    slot = dict(date="2037-09-14", start="09:00", end="10:30", courseId="crs_01", roomId="rm_a")
    payload = dict(courseId="crs_01", kind="EXTRA", expectedRevision=0, expectedCode="JAVA2026A",
                   slot=slot, reason="核验单周补课在跨批查询后的排序")
    original = call(REQUEST, payload, "teacher")["id"]
    assert re.fullmatch("[a-f0-9]{32}", original)
    call(f"{REQUEST}/{original}/decision", dict(action="APPROVE", version=1, note="核对课日无冲突"))
    db.sql(DB, "UPDATE course SET name='春季研讨' WHERE course_id='crs_01'")
    desk = {}
    for role in ("office","teacher"):
        item, = [r for r in call("/api/academic?page=1", role=role)["requests"] if r["request_id"]==original]
        desk[role] = {k:item[k] for k in sorted(FIELDS) if k in item}
    db.sql(DB, FILL.format(original=original))
    tied = db.sql(DB, "SELECT COUNT(*),COUNT(DISTINCT submitted_at) FROM academic_request "
                      "WHERE submitted_at='2099-01-01 10:00:00'").stdout.split()
    statuses = {}
    for role in ("teacher","student"):
        code, body, _ = send(port,"GET",SEARCH+"JAVA2026A&page=2",auth[role])
        assert "requests" not in body and "page" not in body
        statuses[role] = code
    assert send(port,"GET",SEARCH+"20370229",auth["office"])[0] == 400
    rows = []
    for page in range(1,22):
        t = perf_counter_ns()
        match = call(SEARCH+"java2026a&page="+str(page))
        elapsed = perf_counter_ns()-t
        ids = []
        for row in match["requests"]:
            assert not (set(row) & {"reason","amount","evidence","teacher_note","proposed_slot","actor_id"})
            assert row["approvedDates"] == ["2037-09-14"] and row["courseName"] == "春季研讨"
            rid = row["request_id"]
            assert rid==original or re.fullmatch("[0-9]{32}",rid)
            ids.append("original" if rid==original else int(rid))
        rows.append(dict(page=match["page"],ids=ids,ns=elapsed))
    by_name = call(SEARCH+"JavaWeb")["requests"]
    assert [item["request_id"] for item in by_name] == [original]
    assert call(SEARCH+"20370914")["page"]["total"] == 502
    return dict(tied=list(map(int,tied)),desk=desk,denied=statuses,rows=rows,oldNameMatches=len(by_name),
                dateTotal=502,invalidDate=400)


def check(data):
    assert data["jar"] == JAR and data["script"] == digest(Path(__file__))
    assert data["mysql"] == "8.4.11 Win64" and data["tied"] == [501,1]
    assert data["denied"] == {"teacher":403,"student":403}
    assert data["desk"]["teacher"] == {}
    assert data["desk"]["office"] == dict(courseName="春季研讨",submittedCourseName="JavaWeb 应用开发",
        approvedDates=["2037-09-14"],sectionCode="JAVA2026A",subjectCode="JAVA2026A",submittedSubjectCode="JAVA2026A")
    assert data["oldNameMatches"] == 1 and data["dateTotal"] == 502 and data["invalidDate"] == 400
    assert len(data["rows"]) == 21
    for i, row in enumerate(data["rows"], 1):
        assert row["page"] == dict(page=i,size=25,total=502)
        assert type(row["ns"]) is int and row["ns"]>0
        assert len(row["ids"]) == (25 if i<=20 else 2)
    assert [n for row in data["rows"] for n in row["ids"]] == list(range(501,0,-1))+["original"]
    print("PASS 501 tied copies, 1 original, 21 pages, role restrictions and renamed course")


def main(jar, mysql, output):
    from collect import DB, WindowsRecovery, check_jar, check_server, loopback_port, shifted, test_server
    assert not output.exists() and digest(jar) == JAR
    check_jar(jar)
    with TemporaryDirectory() as temp, WindowsRecovery(mysql).open() as db:
        version = check_server(db)[0]
        seed = Path(temp)/"seed.sql"
        shifted(seed)
        for script in (Path("sql/01-schema.sql"),seed,Path("sql/03-indexes-mysql.sql")):
            db.sql(DB,script.read_text("utf8"))
        with test_server("--spring.profiles.active=mysql","--spring.config.location=classpath:/",
                         env=db.app_env(DB,demo=True),jar=jar) as url:
            result = run(db,loopback_port(url))
        result.update(mysql=version,script=digest(Path(__file__)),jar=digest(jar))
    check(result)
    with output.open("x",encoding="utf8") as stream:
        json.dump(result,stream,ensure_ascii=False,indent=2)


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Remove -O")
    if len(sys.argv)==1:
        check(json.loads((HERE/"pages.json").read_text("utf8")))
    elif len(sys.argv)==4:
        main(*(Path(s).resolve() for s in sys.argv[1:]))
    else:
        raise SystemExit("Run without arguments or supply JAR MYSQL_BIN OUTPUT")
