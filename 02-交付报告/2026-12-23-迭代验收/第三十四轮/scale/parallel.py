"""Two distinct synthetic office identities on a private, disposable MySQL 8.4 instance."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import runpy
import sys
from tempfile import TemporaryDirectory
from threading import Barrier
from time import perf_counter_ns, sleep
import traceback

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1] / "第三十轮/scale/collect.py"
utils = runpy.run_path(str(BASE))
from collect import DB, REQUEST, WindowsRecovery, check_server, digest, loopback_port, send, shifted, test_server
from local_test_server import assert_runtime_fixture_free

TRACE = """
SELECT THREAD_ID, EVENT_ID, TIMER_START, TIMER_END, TIMER_WAIT, ROWS_EXAMINED,
       ROWS_SENT, MYSQL_ERRNO, SORT_ROWS, HEX(SQL_TEXT)
FROM performance_schema.events_statements_history_long
WHERE SQL_TEXT LIKE 'SELECT r.request_id,r.kind,r.status,r.summary,r.submitted_at%'
ORDER BY TIMER_START
"""
CLEAR = "TRUNCATE TABLE performance_schema.events_statements_history_long"
TERMS = {"full": "java2026a", "few": "20370916", "none": "20370917"}
FIRST = {"full": (1, 2000), "few": (1, 2), "none": (1, 1)}
PAIRS = 50


def setup(port, db):
    db.sql(DB, """INSERT INTO campus_admin(admin_id,login_name,name,password)
               SELECT 'adm_31','review31','测试乙',password FROM campus_admin WHERE admin_id='adm_01'""")
    first, original = utils["seed"](port)

    def login(name):
        status, body, _ = send(port, "POST", "/api/auth/login", body=dict(loginName=name, password="123456"))
        assert status == 200
        return body["token"]

    second = login("review31")
    assert first != second
    actors = []
    for token in (first, second):
        code, me, _ = send(port, "GET", "/api/me", token)
        assert code == 200 and me["role"] == "ADMIN"
        actors.append(me["userId"])
    assert actors == ["adm_01", "adm_31"]
    teacher = login("teacher01")
    # Mixed dates produce 31 hits on one date, none on the next. Synthetic records sort
    # ahead of the original but behind the live approval below, regardless of wall time.
    fill = utils["FILL"].format(digits=utils["DIGITS"], original=original, lo=1, hi=49999)
    fill = fill.replace("teacher_id,proposed_slot,'存档旧格式'",
                        "teacher_id,IF(MOD(n,1600)=0,REPLACE(proposed_slot,'2037-09-14','2037-09-16'),proposed_slot),'存档旧格式'")
    fill = fill.replace("'2099-01-01 10:00:00'", "submitted_at + INTERVAL 1 SECOND")
    db.sql(DB, fill)
    db.sql(DB, "ANALYZE TABLE academic_request")
    sleep(2.1)
    slot = dict(date="2037-09-15", start="09:00", end="10:30", courseId="crs_01", roomId="rm_a")
    payload = dict(courseId="crs_01", kind="EXTRA", expectedRevision=0, expectedCode="JAVA2026A",
                   slot=slot, reason="双账号交错审批验证")
    code, row, _ = send(port, "POST", REQUEST, teacher, payload)
    assert code == 200 and row["status"] == "OFFICE"
    incoming = row["id"]
    assert re.fullmatch("[0-9a-f]{32}", incoming) and incoming != original
    counts = db.sql(DB, """SELECT COUNT(*),COUNT(DISTINCT request_id),COUNT(DISTINCT submitted_at),
                       SUM(proposed_slot LIKE '%2037-09-16%'),SUM(status='APPROVED'),
                       SUM(status='OFFICE'),MAX(IF(status='OFFICE',submitted_at,NULL)) >
                       MAX(IF(status='APPROVED',submitted_at,NULL))
                       FROM academic_request WHERE kind='EXTRA'""").stdout.split()
    assert list(map(int, counts)) == [50001, 50001, 3, 31, 50000, 1, 1]
    return (first, second), original, incoming, list(map(int, counts))


def trace(db):
    result = []
    for row in db.sql(DB, TRACE).stdout.splitlines():
        *metrics, text = row.split()
        sql = bytes.fromhex(text)
        # Performance Schema may truncate SQL_TEXT. Match the known captured
        # statement prefix, then verify actual ordering independently by row ID.
        assert b"academic_request" in sql
        assert sql.startswith(b"SELECT r.request_id,r.kind,r.status,r.summary,r.submitted_at")
        result.append([*map(int, metrics), sha256(sql).hexdigest()])
    return result


def exercise(port, db, pool, accounts, original, incoming, rounds, raw):
    anchor = perf_counter_ns()

    def read(index, mode, page, gate=None):
        path = f"/api/academic?approvedQuery={TERMS[mode]}&page={page}"
        if gate:
            gate.wait(20)
        begin = perf_counter_ns() - anchor
        code, body, request = send(port, "GET", path, accounts[index])
        finish = perf_counter_ns() - anchor
        assert request and code == 200, (mode, page, code)
        ids = []
        for item in body["requests"]:
            rid = item["request_id"]
            assert item["kind"] == "EXTRA" and item["status"] == "APPROVED"
            assert not set(item).intersection(("actor_id", "proposed_slot", "reason", "teacher_note"))
            number = 0 if rid == original else 50000 if rid == incoming else int(rid)
            day = "15" if number == 50000 else "16" if number and number % 1600 == 0 else "14"
            assert item["approvedDates"] == ["2037-09-" + day]
            ids.append(number)
        return dict(actor=index, term=TERMS[mode], requested=page, result=body["page"],
                    start=begin, end=finish, status=code, ids=ids, version=body["resultVersion"],
                    request=sha256(request.encode()).hexdigest())

    def run(mode, i):
        pages = FIRST[mode][::(-1 if i % 2 else 1)]
        db.sql(DB, CLEAR)
        gate = Barrier(2)
        jobs = [pool.submit(read, n, mode, pages[n], gate) for n in range(2)]
        calls = [job.result() for job in jobs]
        return dict(mode=mode, calls=calls, sql=trace(db))

    raw["warmup"] = [run(mode, 0) for mode in TERMS]
    raw["pairs"] = []
    modes = list(TERMS)
    for i in range(rounds):
        for mode in modes[i % 3:] + modes[:i % 3]:
            raw["pairs"].append(run(mode, i))
        if i == 0 or (i + 1) % 5 == 0:
            print("Completed pairs", len(raw["pairs"]), flush=True)

    # The second office approves a pending request after the first reads page 1.
    # Re-query before concatenating any pages from the changed result set.
    def observe(page):
        db.sql(DB, CLEAR)
        result = read(0, "full", page)
        return dict(call=result, sql=trace(db))

    old = observe(1)
    code, approved, request = send(port, "POST", f"{REQUEST}/{incoming}/decision", accounts[1],
                                   dict(action="APPROVE", version=1, note="两人查找中间确认审批"))
    assert code == 200 and approved["status"] == "APPROVED" and request
    raw["change"] = dict(actor=1, status=code, request=sha256(request.encode()).hexdigest(),
                         reads=[old, observe(2), observe(1), observe(2), observe(2001)])
    raw["approved"] = int(db.sql(DB, "SELECT COUNT(*) FROM academic_request "
                                     "WHERE status='APPROVED' AND kind='EXTRA'").stdout.strip())


def main(jar, mysql, output, smoke):
    assert not output.exists()
    sig = digest(jar)
    build = HERE / "pilot-build.json" if output.name == "pilot.json" else HERE.parent / "rebuild.json"
    assert json.loads(build.read_text("utf8"))["jarSha256"] == sig
    assert_runtime_fixture_free(jar)
    data = dict(jar=sig, collector=digest(Path(__file__)), base=digest(BASE),
                start=datetime.now(timezone.utc).isoformat(), sql={}, smoke=smoke)
    with TemporaryDirectory() as folder, WindowsRecovery(mysql).open() as db:
        data["mysql"] = check_server(db)[0]
        assert data["mysql"] == "8.4.11 Win64"
        fixture = Path(folder) / "shifted.sql"
        shifted(fixture)
        for source in (Path("sql/01-schema.sql"), fixture, Path("sql/03-indexes-mysql.sql")):
            data["sql"][source.name] = digest(source)
            db.sql(DB, source.read_text("utf8"))
        db.sql(DB, "UPDATE performance_schema.setup_consumers SET ENABLED='YES' "
                   "WHERE NAME IN ('events_statements_current','events_statements_history_long')")
        info = db.sql(DB, "SELECT INDEX_NAME, IS_VISIBLE, NON_UNIQUE, SEQ_IN_INDEX, EXPRESSION IS NOT NULL "
                      "FROM information_schema.statistics WHERE table_schema=DATABASE() "
                      "AND table_name='academic_request' AND index_name='idx_approval_day'").stdout.split()
        assert info == ["idx_approval_day","YES","1","1","1"]
        data["index"] = info
        with test_server("--spring.profiles.active=mysql", "--spring.config.location=classpath:/",
                         env=db.app_env(DB, demo=True), jar=jar) as base:
            port = loopback_port(base)
            accounts, original, incoming, data["counts"] = setup(port, db)
            with ThreadPoolExecutor(max_workers=2) as pool:
                exercise(port, db, pool, accounts, original, incoming, 1 if smoke else PAIRS, data)
    data["end"] = datetime.now(timezone.utc).isoformat()
    assert digest(jar) == sig and digest(Path(__file__)) == data["collector"]
    content = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    assert not re.search("password|token|authorization|127[.]0[.]0[.]1|admin01|teacher01|review31", content, re.I)
    with output.open("x", encoding="utf8") as f:
        f.write(content + "\n")
    print("Capture complete", flush=True)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) not in (4, 5) or len(sys.argv) == 5 and sys.argv[4] != "--smoke":
        raise SystemExit("parallel.py JAR MYSQL_BIN NEW_OUTPUT [--smoke]")
    try:
        main(*(Path(s).resolve() for s in sys.argv[1:4]), len(sys.argv) == 5)
    except Exception as exc:
        print("STOP", type(exc).__name__, [(f.name, f.lineno) for f in traceback.extract_tb(exc.__traceback__)])
        sys.exit(1)
