"""Time the actual approvedQuery endpoint. Requires a private, new WindowsRecovery instance."""
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns
import traceback
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
for name in tuple(os.environ):
    if name.upper() not in {"SYSTEMROOT","WINDIR","PATH","PATHEXT","TEMP","TMP","COMSPEC","JAVA_HOME",
                            "SYSTEMDRIVE","USERPROFILE","LOCALAPPDATA","APPDATA","PROGRAMDATA"}:
        del os.environ[name]
sys.path.insert(0, str(Path("tools").resolve()))
sys.path.insert(1, str(HERE.parents[1]/"第二十九轮/mysql"))
from collect import DB, REQUEST, digest, shifted, check_server, loopback_port, send, test_server, WindowsRecovery
from local_test_server import assert_runtime_fixture_free

BASELINE = "bb7ae47cb43280e0ee86238da184101a8df402c298590b8c13a8d607b8bcc14e"
WARM, SAMPLES = 2, 20
DIGITS = " UNION ALL ".join(f"SELECT {n} d" for n in range(10))
FILL = """
INSERT INTO academic_request(request_id,kind,actor_id,actor_role,actor_name,term_id,course_id,
   teacher_id,proposed_slot,summary,reason,status,version,submitted_at)
WITH digit AS ({digits}), seq AS (
   SELECT 1+a.d+10*b.d+100*c.d+1000*d.d+10000*e.d n
   FROM digit a CROSS JOIN digit b CROSS JOIN digit c CROSS JOIN digit d CROSS JOIN digit e)
SELECT LPAD(n,32,'0'),kind,actor_id,actor_role,actor_name,term_id,course_id,
       teacher_id,proposed_slot,'存档旧格式','旧理由',status,version,'2099-01-01 10:00:00'
FROM academic_request CROSS JOIN seq WHERE request_id='{original}' AND n BETWEEN {lo} AND {hi}
"""
TRACE = """
SELECT HEX(SQL_TEXT), TIMER_WAIT, ROWS_EXAMINED, ROWS_SENT, MYSQL_ERRNO, SORT_ROWS
FROM performance_schema.events_statements_history_long
WHERE SQL_TEXT LIKE 'SELECT r.request_id,r.kind,r.status,r.summary,r.submitted_at%'
ORDER BY TIMER_START
"""


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def seed(port):
    tokens = []
    for name in ("admin01", "teacher01"):
        status, body, _ = send(port,"POST","/api/auth/login",body=dict(loginName=name,password="123456"))
        assert status == 200
        tokens.append(body["token"])
    office, teacher = tokens

    def call(path, payload, token=office, method="POST"):
        status, body, _ = send(port, method, path, token, payload)
        assert status == 200
        return body

    call("/api/academic/policies",dict(termId="term_autumn",classId="",version=0,allowConflict=False,
         requireApproval=True,creditLimit=None),method="PUT")
    slot = dict(date="2037-09-14",start="09:00",end="10:30",courseId="crs_01",roomId="rm_a")
    payload = dict(courseId="crs_01",kind="EXTRA",expectedRevision=0,expectedCode="JAVA2026A",
                   slot=slot,reason="核验单周补课在跨批查询后的排序")
    original = call(REQUEST,payload,teacher)["id"]
    assert re.fullmatch("[a-f0-9]{32}",original)
    call(f"{REQUEST}/{original}/decision",dict(action="APPROVE",version=1,note="核对课日无冲突"))
    return office, original


def sample(db, port, auth, original, size, page, baseline):
    path = f"/api/academic?approvedQuery=java2026a&page={page}"
    db.sql(DB, "TRUNCATE TABLE performance_schema.events_statements_history_long")
    start = perf_counter_ns()
    with closing(HTTPConnection("127.0.0.1",port,timeout=180)) as client:
        client.request("GET",path,headers={"Authorization":"Bearer "+auth})
        with client.getresponse() as response:
            content = response.read()
            elapsed = perf_counter_ns()-start
            assert response.status == 200, response.status
    data = json.loads(content)
    assert data["page"] == dict(page=page,total=size,size=25)
    version = data.get("resultVersion")
    assert version is None if baseline else re.fullmatch("[a-f0-9]{64}",version)
    ids = []
    for row in data["requests"]:
        assert row["approvedDates"] == ["2037-09-14"] and row["courseName"]=="春季研讨"
        assert not set(row).intersection(("reason","proposed_slot","actor_id","evidence","teacher_note"))
        rid = row["request_id"]
        assert rid == original or re.fullmatch("[0-9]{32}",rid)
        ids.append(0 if rid==original else int(rid))
    high = size-1-(page-1)*25
    assert ids == list(range(high,high-25,-1))
    observations = []
    for line in db.sql(DB,TRACE).stdout.splitlines():
        text, ps, examined, sent, error, sorted_rows = line.split()
        sql = bytes.fromhex(text).decode()
        assert error=="0" and "academic_request" in sql
        observations.append([sha256(sql.encode()).hexdigest(),int(ps),int(examined),int(sent),int(sorted_rows)])
    assert observations and sum(row[3] for row in observations)==size
    return dict(path=path, ids=ids, status=response.status, version=version, ns=elapsed, select=observations)


def main(jar, mysql, output):
    assert not output.exists()
    signature = digest(jar)
    baseline = signature==BASELINE
    if not baseline:
        assert signature == json.loads((HERE.parent/"rebuild.json").read_text("utf8"))["jarSha256"]
    assert_runtime_fixture_free(jar)
    with ZipFile(jar) as z:
        for p in Path("src/main/resources/db/migration").glob("V*.sql"):
            assert z.read("BOOT-INF/classes/db/migration/"+p.name)==p.read_bytes()
    data = dict(jar=signature, collector=digest(Path(__file__)), started=now(), warm=WARM, samples=SAMPLES,
                groups=[], sql={})
    with TemporaryDirectory() as folder, WindowsRecovery(mysql).open() as db:
        data["mysql"] = check_server(db)[0]
        assert data["mysql"]=="8.4.11 Win64"
        seed_file = Path(folder)/"shifted.sql"
        shifted(seed_file)
        for p in (Path("sql/01-schema.sql"),seed_file,Path("sql/03-indexes-mysql.sql")):
            data["sql"][p.name] = digest(p)
            db.sql(DB,p.read_text("utf8"))
        db.sql(DB,"UPDATE performance_schema.setup_consumers SET ENABLED='YES' "
                  "WHERE NAME IN ('events_statements_current','events_statements_history_long')")
        with test_server("--spring.profiles.active=mysql","--spring.config.location=classpath:/",
                         env=db.app_env(DB,demo=True),jar=jar) as base:
            port=loopback_port(base)
            office, original=seed(port)
            db.sql(DB, "UPDATE course SET name='春季研讨' WHERE course_id='crs_01'")
            lo = 1
            for size in (1000,50000):
                db.sql(DB,FILL.format(original=original,digits=DIGITS,lo=lo,hi=size-1))
                lo = size
                db.sql(DB,"ANALYZE TABLE academic_request")
                counts=db.sql(DB,"SELECT COUNT(*),COUNT(DISTINCT request_id),COUNT(DISTINCT submitted_at) "
                                 "FROM academic_request WHERE kind='EXTRA' AND status='APPROVED'").stdout.split()
                assert list(map(int,counts))==[size,size,2]
                group=dict(size=size, warmups=[], attempts=[])
                for i in range(WARM+SAMPLES):
                    page=1 if i%2==0 else size//25
                    row=sample(db,port,office,original,size,page,baseline)
                    target=group["warmups"] if i<WARM else group["attempts"]
                    target.append(row)
                    print(size,i+1,"reads",len(row["select"]),"ms",round(row["ns"]/1e6,1),flush=True)
                data["groups"].append(group)
    data["finished"]=now()
    assert digest(jar)==signature and digest(Path(__file__))==data["collector"]
    raw=json.dumps(data,ensure_ascii=False,separators=(",",":"))
    assert not re.search("password|token|authorization|127[.]0[.]0[.]1|admin01|teacher01",raw,re.I)
    with output.open("x",encoding="utf8") as stream:
        stream.write(raw+"\n")
    print("Capture complete",flush=True)


if __name__=="__main__":
    if not __debug__ or len(sys.argv)!=4:
        raise SystemExit("Use Python 3.12 without -O: collect.py JAR MYSQL_BIN OUTPUT")
    try:
        main(*(Path(s).resolve() for s in sys.argv[1:]))
    except Exception as exc:
        lines=[(f.name,f.lineno) for f in traceback.extract_tb(exc.__traceback__) if f.filename==__file__]
        raise SystemExit(f"Stopped {type(exc).__name__} at {lines}") from None
