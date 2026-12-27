"""From backend/ on Windows. Use only the private, disposable WindowsRecovery server."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns

sys.dont_write_bytecode = True
for key in list(os.environ):
    if key.upper() not in {"SYSTEMROOT", "WINDIR", "COMSPEC", "PATH", "PATHEXT", "TEMP", "TMP",
                           "USERPROFILE", "LOCALAPPDATA", "JAVA_HOME", "SYSTEMDRIVE", "PROGRAMDATA"}:
        del os.environ[key]
sys.path.insert(0, str(Path("tools").resolve()))
from verify_local_reliability import DB, WindowsRecovery, check_jar, check_server, loopback_port, send, test_server
from verify_peak_recovery import login

JAR = "da6b16a6d3211c572801bb798a9dc6a82df7f4e2805c3a1d1aed53e8c8430380"
SQL = ("SELECT h.* FROM campus_log h WHERE h.action_name IN ('直接排课','批准补课') "
       "AND LOCATE('{q}',h.details)>0 ORDER BY h.created_at DESC,h.event_id DESC")
WARM, SAMPLES = 3, 24
DIGITS = " UNION ALL ".join(f"SELECT {i} d" for i in range(10))
FILL = """
INSERT INTO campus_log (event_id,actor,action_name,details,created_at)
WITH digit AS ({digits}),
numbers AS (SELECT a.d+10*b.d+100*c.d+1000*d.d+10000*e.d+1 n
            FROM digit a CROSS JOIN digit b CROSS JOIN digit c CROSS JOIN digit d CROSS JOIN digit e)
SELECT eid,
       IF(MOD(n,5) IN (1,2),'TEACHER · 测试教师','ADMIN · 测试教务'),
       CASE WHEN MOD(n,5)=0 THEN '更新课程' WHEN MOD(n,5)<3 THEN '直接排课' ELSE '批准补课' END,
       IF(MOD(n,5)=0,CONCAT('测试课程 ', n),
          CONCAT('请求号=',eid,' | 申请号=',IF(MOD(n,5)<3,'-',LEFT(SHA2(CONCAT('app-',n),256),32)),
                 ' | 类型=',IF(MOD(n,5)=1,'EXAM','CLASS'),' | 课次=',
                 LEFT(SHA2(CONCAT('s1-',n),256),32),',',LEFT(SHA2(CONCAT('s2-',n),256),32),',',
                 LEFT(SHA2(CONCAT('s3-',n),256),32))),
       TIMESTAMPADD(MINUTE,n,'2026-09-01 08:00:00')
FROM (SELECT n,LEFT(SHA2(CONCAT('event-',n),256),32) eid FROM numbers WHERE n>{lo} AND n<={hi}) src
"""
TRACE = """
SELECT HEX(SQL_TEXT),TIMER_WAIT,ROWS_EXAMINED,ROWS_SENT,MYSQL_ERRNO
FROM performance_schema.events_statements_history_long
WHERE SQL_TEXT LIKE 'SELECT h.* FROM campus_log h WHERE h.action_name IN (%'
ORDER BY TIMER_START
"""


def stamp():
    return datetime.now(timezone.utc).isoformat()


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def ident(label):
    return sha256(label.encode()).hexdigest()[:32]


def collect(db, port, auth, lo, hi):
    def sql(stmt):
        return db.sql(DB, stmt).stdout.strip()

    print(f"Loading {hi} rows", flush=True)
    sql(FILL.format(digits=DIGITS, lo=lo, hi=hi))
    sql("ANALYZE TABLE campus_log")
    counts = sql("SELECT COUNT(*), SUM(action_name='直接排课'), SUM(action_name='批准补课'), "
                 "COUNT(DISTINCT event_id) FROM campus_log")
    counts = list(map(int, counts.split()))
    assert counts == [hi, hi*2//5, hi*2//5, hi]
    groups = []
    for kind, prefix, idx in [("creationSession","s3",hi//2+2), ("creationApplication","app",hi//2+3)]:
        for hit in (True, False):
            q = ident(f"{prefix}-{idx if hit else 70000+idx}")
            path = f"/api/campus/history?kind={kind}&q={q}"
            groups.append(dict(path=path, query=SQL.format(q=q), httpNs=[], statuses=[], matches=[],
                               dbPs=[], examined=[], sent=[], event=ident(f"event-{idx}") if hit else None))
    sql("TRUNCATE TABLE performance_schema.events_statements_history_long")
    for i in range(WARM+SAMPLES):
        for j in range(len(groups)):
            group = groups[(i+j) % len(groups)]
            start = perf_counter_ns()
            status, result, _ = send(port, "GET", group["path"], auth)
            elapsed = perf_counter_ns()-start
            assert status == 200
            target = group["event"]
            assert [row["requestId"] for row in result["rows"]] == ([target] if target else [])
            if target:
                row = result["rows"][0]
                q = group["path"].split("&q=")[1]
                assert q in row["sessionIds"] if "creationSession" in group["path"] else q == row["applicationId"]
            if i >= WARM:
                group["httpNs"].append(elapsed)
                group["statuses"].append(status)
                group["matches"].append(len(result["rows"]))
    observed = sql(TRACE).splitlines()
    print(f"HTTP OK, {len(observed)} traced reads", flush=True)
    assert len(observed) == len(groups)*(WARM+SAMPLES)
    for index, line in enumerate(observed):
        i, j = divmod(index, len(groups))
        group = groups[(i+j) % len(groups)]
        encoded, ps, examined, sent, error = line.split("\t")
        actual = bytes.fromhex(encoded).decode()
        assert actual == group["query"] and error == "0"
        if i >= WARM:
            group["dbPs"].append(int(ps))
            group["examined"].append(int(examined))
            group["sent"].append(int(sent))
    for group in groups:
        group["plan"] = sql("EXPLAIN ANALYZE "+group["query"]).replace("\\n","\n").rstrip()
        assert "Table scan on h" in group["plan"] and f"rows={hi} loops=1" in group["plan"]
    print(f"Plans OK at {hi}", flush=True)
    return dict(counts=counts, groups=groups)


def main(args):
    assert digest(args.jar) == JAR and not args.out.exists()
    check_jar(args.jar)
    scripts = [Path("sql")/name for name in ("01-schema.sql", "02-data.sql", "03-indexes-mysql.sql")]
    data = dict(started=stamp(), jarSha256=JAR, collectorSha256=digest(Path(__file__)), warm=WARM,
                samples=SAMPLES, scriptSha256={p.name:digest(p) for p in scripts}, sets=[])
    print("Starting private MySQL", flush=True)
    with TemporaryDirectory() as tmp, WindowsRecovery(args.mysql_bin).open() as db:
        data["mysql"], _ = check_server(db)
        assert data["mysql"] == "8.4.11 Win64"
        for path in scripts:
            db.sql(DB, path.read_text("utf8"))
        jar = Path(shutil.copyfile(args.jar, Path(tmp)/"app.jar"))
        assert digest(jar) == JAR
        print("Starting JVM", flush=True)
        with test_server("--spring.profiles.active=mysql", "--spring.config.location=classpath:/",
                         env=db.app_env(DB, demo=True), jar=jar) as base:
            port = loopback_port(base)
            auth = login(base,"admin01")
            assert int(db.sql(DB,"SELECT COUNT(*) FROM campus_log").stdout) == 0
            db.sql(DB, "UPDATE performance_schema.setup_consumers SET ENABLED='YES' "
                       "WHERE NAME IN ('events_statements_current','events_statements_history_long')")
            data["sets"].append(collect(db, port, auth, 0, 1000))
            data["sets"].append(collect(db, port, auth, 1000, 50000))
        assert digest(jar) == digest(args.jar) == JAR
    data["finished"] = stamp()
    body = json.dumps(data, ensure_ascii=False, separators=(',',':'), allow_nan=False)
    assert not re.search("token|password|authorization|admin01|teacher01|127[.]0[.]0[.]1",body,re.I)
    with args.out.open("x",encoding="utf8") as out:
        out.write(body+"\n")
    print("Capture complete",flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Remove -O")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mysql-bin",type=Path,default=Path("target/mysql-8.4.11-winx64/bin"))
    parser.add_argument("--jar",type=Path,default=Path("target/assessment/r27final/student-management-system-1.0.0.jar"))
    parser.add_argument("--out", type=Path, required=True)
    try:
        main(parser.parse_args())
    except Exception as error:
        import traceback
        lines = [frame.lineno for frame in traceback.extract_tb(error.__traceback__) if frame.filename == __file__]
        raise SystemExit(f"Collection aborted ({type(error).__name__}, collector lines {lines})") from None
