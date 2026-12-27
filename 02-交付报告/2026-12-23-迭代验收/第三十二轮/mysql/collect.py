"""Run from backend. Four races and two late failures on a private, disposable MySQL."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns, sleep, monotonic

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path("tools").resolve()))
from verify_local_reliability import DB, WindowsRecovery, check_jar, check_server, loopback_port, send, test_server

from verify_live_restore import definition_digest, snapshot
from verify_mysql import BUSINESS_TABLES

JAR = "be7736ee9de53eb011ea84a3d5cdb9ab36d4deb38715669b599b2f8e6591ac33"
FIXTURE = "b06f13f79cc093cb0a81699c0f7e8a9fd4a133685703db421732bdbfd5f9e9e2"
REQUEST = "/api/academic/requests"
SCHEDULE = "/api/schedule/sessions"
DATES = ["2037-09-14", "2037-10-12", "2037-11-09", "2038-01-04"]


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def shifted(path):
    # Same date translation as the earlier browser experiment, applied only to fixture bytes.
    raw = Path("sql/02-data.sql").read_bytes()
    delta = date(2038, 1, 4) - date(2027, 1, 4)
    for value in ("2026-09-01", "2027-01-31", "2026-12-14", "2026-12-15", "2027-01-08"):
        raw = raw.replace(f"'{value}'".encode(), f"'{date.fromisoformat(value)+delta}'".encode())
    path.write_bytes(raw.replace("2026 秋季学期".encode(), "2037 秋季学期".encode()))
    assert digest(path) == FIXTURE


def rows(db, table, fields, order):
    sql = f"SELECT HEX(JSON_ARRAY({fields})) FROM {table} ORDER BY {order}"
    return [json.loads(bytes.fromhex(row)) for row in db.sql(DB, sql).stdout.splitlines()]


def sql_state(db):
    return dict(sessions=rows(db, "campus_session",
                    "session_id,course_id,session_date,starts_at,ends_at,room_id,kind,version,roll_taken", "session_id"),
                requests=rows(db, "academic_request", "request_id,status,version,decision,proposed_slot,"
                    "reviewed_by IS NOT NULL,decided_at IS NOT NULL,open_key IS NOT NULL", "request_id"),
                members=rows(db, "course_member", "course_id,student_id", "course_id,student_id"),
                notices=rows(db, "campus_notice", "notice_id,event_key,recipient_role,recipient", "notice_id"),
                refs=rows(db, "schedule_log_ref", "event_id,ref_kind,ref_id", "event_id,ref_kind,ref_id"),
                audit=rows(db, "campus_log", "event_id,actor,action_name,details,created_at", "event_id"),
                rosterEvents=rows(db, "roster_event", "event_id,event_type", "event_id"),
                attendance=rows(db, "campus_attendance", "session_id,student_id,version", "session_id,student_id"))


def locks(db, count):
    end = monotonic() + 5
    while monotonic() < end:
        data = rows(db, "performance_schema.data_locks l JOIN performance_schema.threads t "
                    "ON l.THREAD_ID=t.THREAD_ID WHERE OBJECT_SCHEMA=DATABASE() AND OBJECT_NAME='campus_mutex' "
                    "AND INDEX_NAME='PRIMARY' AND LOCK_TYPE='RECORD'",
                    "t.PROCESSLIST_ID,t.PROCESSLIST_USER,LOCK_STATUS,LOCK_MODE,LOCK_DATA", "t.PROCESSLIST_ID")
        if len(data) == 1 + count and sum(row[2] == "WAITING" for row in data) == count:
            return data
        sleep(.025)
    raise TimeoutError(f"mutex waiters expected {count}, observed {len(data)} lock records")


def submit(port, token, task):
    path, payload = task
    status, body, request = send(port, "POST", path, token, payload)
    assert isinstance(request, str) and re.fullmatch(r"[0-9a-f]{32}", request)
    return dict(requestId=request, status=status, body=body)


def rollback_checks(db, port, auth, task, observe, baseline):
    # A trigger in the empty disposable instance aborts only after observing
    # the writes of the current transaction. Confirm the marker independently
    # using the server's statement instrumentation, not just an HTTP 500.
    db.sql(DB, "UPDATE performance_schema.setup_consumers SET ENABLED='YES' "
               "WHERE NAME IN ('events_statements_current','events_statements_history_long')")
    tests = {
        "insert": ("AFTER INSERT ON schedule_log_ref", """
            IF (SELECT COUNT(*) FROM campus_session) = 9 AND NEW.ref_kind = 'S' THEN
                SET marker = CONCAT('r24-insert-', NEW.event_id);
                SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = marker;
            END IF;"""),
        "approve": ("BEFORE INSERT ON campus_notice", """
            IF NEW.event_key LIKE 'decision-%' AND (SELECT COUNT(*) FROM campus_session) = 12
              AND (SELECT COUNT(*) FROM academic_request WHERE status='APPROVED') = 1
              AND (SELECT COUNT(*) FROM campus_log WHERE action_name='批准补课') = 1
              AND (SELECT COUNT(*) FROM schedule_log_ref WHERE ref_kind='A') = 1
              AND (SELECT COUNT(*) FROM campus_notice WHERE event_key LIKE 'schedule-%') = 8 THEN
                SET marker = CONCAT('r24-approve-', (SELECT event_id FROM campus_log WHERE action_name='批准补课'));
                SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = marker;
            END IF;""")
    }
    failures = {}
    for key, (hook, body) in tests.items():
        db.sql(DB, f"""DELIMITER //
            CREATE TRIGGER r24_guard {hook} FOR EACH ROW
            BEGIN
                DECLARE marker VARCHAR(100);
                {body}
            END//
            DELIMITER ;
        """)
        try:
            reply = submit(port, auth[key], task[key])
            assert reply["status"] == 500, (key, reply["status"])
            marker = f"r24-{key}-{reply['requestId']}"
            trace = rows(db, "performance_schema.events_statements_history_long "
                         f"WHERE MESSAGE_TEXT='{marker}' AND MYSQL_ERRNO=1644",
                         "RETURNED_SQLSTATE, MYSQL_ERRNO, MESSAGE_TEXT", "EVENT_ID")
            assert trace and all(row == ["45000", 1644, marker] for row in trace), key
        finally:
            db.sql(DB, "DROP TRIGGER r24_guard")
        actual = observe()
        assert actual == baseline, key
        failures[key] = dict(reply=reply, hook=hook, signal=trace[0], readback=actual)
        print("rollback", key, "verified", flush=True)
    return failures


def race(db, port, auth, task, first):
    origin = perf_counter_ns()

    def attempt(key):
        start = perf_counter_ns() - origin
        reply = submit(port, auth[key], task[key])
        return dict(startNs=start, endNs=perf_counter_ns()-origin, **reply)

    # Keep both HTTP calls live while an independent third transaction holds the row.
    command = [str(db.bin/"mysql.exe"), "--no-defaults", "--no-login-paths", "--protocol=TCP",
               "-h127.0.0.1", f"-P{db.port}", "-uroot", "-NB", DB]
    order = [first, "approve" if first == "insert" else "insert"]
    observations, jobs = [], {}
    with ThreadPoolExecutor(2) as pool, subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            env=db.docker_env, creationflags=subprocess.CREATE_NO_WINDOW) as holder:
        try:
            holder.stdin.write(b"START TRANSACTION; SELECT id FROM campus_mutex WHERE id=1 FOR UPDATE;\n")
            holder.stdin.flush()
            observations.append(locks(db, 0))
            for key in order:
                jobs[key] = pool.submit(attempt, key)
                observations.append(locks(db, len(jobs)))
            assert not any(f.done() for f in jobs.values())
        finally:
            release = perf_counter_ns() - origin
            holder.stdin.close()
            holder.wait(timeout=12)
        assert holder.returncode == 0
        replies = {k:f.result() for k, f in jobs.items()}
    return dict(order=order, observedLocks=observations, releasedNs=release, replies=replies)


def run(db, port, data):
    auth = {}
    for role, name in [("approve","admin01"), ("insert","admin01"), ("teacher","teacher01"), ("student","s2026010101")]:
        code, body, _ = send(port, "POST", "/api/auth/login", body=dict(loginName=name, password="123456"))
        assert code == 200
        auth[role] = body["token"]
    assert len(set(auth.values())) == 4
    data["separateOfficeSessions"] = True

    def api(path, payload=None, role="approve", method=None):
        status, body, _ = send(port, method or ("POST" if payload is not None else "GET"), path, auth[role], payload)
        if status != 200:
            raise RuntimeError(f"{path} {status} {body.get('error')}")
        return body

    def observe():
        raw = sql_state(db)
        visible = {}
        for who in ["approve", "teacher", "student"]:
            board = api("/api/schedule", role=who)["sessions"]
            visible[who] = sorted([[s[k] for k in ("sessionId","courseId","date","start","end","roomId","kind",
                                                "version","rollTaken")] for s in board])
        requests, search = {}, {}
        keys = ("approvedDates", "courseName", "subjectCode", "sectionCode",
                "course_name", "subject_code", "section_code", "submittedCourseName", "submittedSubjectCode")
        for who in ["approve", "teacher"]:
            records = api("/api/academic?page=1", role=who)["requests"]
            search[who] = {r["request_id"]: {k: r[k] for k in keys if k in r} for r in records}
            requests[who] = sorted([[s[k] for k in ("request_id","status","version","decision")] +
                                    [s.get("retryOf"), s["weeklySlots"]] for s in records])
        query = "/api/academic?approvedQuery=java2026a&page=1"
        result = api(query)
        denied = {}
        for who in ("teacher", "student"):
            status, error, _ = send(port, "GET", query, auth[who])
            assert "requests" not in error and "page" not in error
            denied[who] = status
        assert all(not set(item).intersection({"reason","actor_id","proposed_slot","parent_slot","parent_id","teacher_note"})
                   for item in result["requests"])
        found = [[item["request_id"],{k:item[k] for k in keys if k in item}] for item in result["requests"]]
        cross = dict(denied=denied, version=result["resultVersion"], page=result["page"], hits=found)
        return dict(db=raw, visible=visible, applications=requests, search=search, cross=cross)

    api("/api/academic/policies", dict(termId="term_autumn", classId="", version=0, allowConflict=False,
         requireApproval=True, creditLimit=None), method="PUT")
    for index, first_day in enumerate(DATES):
        print("start", first_day, flush=True)
        days = [(date.fromisoformat(first_day) + timedelta(weeks=i)).isoformat() for i in range(4)]

        def slot(week, start, end, course="crs_02"):
            return dict(date=days[week-1], start=start, end=end, courseId=course, roomId="rm_a")

        origin = dict(courseId="crs_01", kind="EXTRA", expectedRevision=0, expectedCode="JAVA2026A",
                      slot=slot(1, "09:00", "10:30", "crs_01"))
        parent = api(REQUEST, dict(origin, weeklyStarts=[540]*4, reason="四周实验课，请核对教室"), "teacher")["id"]
        api(f"{REQUEST}/{parent}/decision", dict(action="REJECT", version=1, note="后三周上午有冲突，请重新核对。"))
        blocks = [slot(2,"09:00","10:30"), slot(3,"06:00","14:00"), slot(4,"06:00","15:00"),
                  slot(1,"10:30","16:30"), slot(2,"12:00","16:30")]
        setup = submit(port, auth["insert"], (SCHEDULE, dict(kind="CLASS", rows=blocks)))
        assert setup["status"] == 200 and len(setup["body"]["saved"]) == 5
        request = dict(origin, weeklyStarts=[540,630,840,900], reason="四周实验课，时间与教室已核对。", retryOf=parent)
        retry = api(REQUEST, request, "teacher")["id"]
        alias = retry.upper() if index == 0 else retry
        if index == 0:
            assert alias != retry
        task = dict(approve=(f"{REQUEST}/{alias}/decision", dict(action="APPROVE", version=1, note="已核对时间及教室，同意补课。")),
                    insert=(SCHEDULE, dict(kind="CLASS", rows=[slot(3,"14:00","16:30")])))
        before = observe()
        if index == 0:
            data["rollbacks"] = rollback_checks(db, port, auth, task, observe, before)
        result = race(db, port, auth, task, "approve" if index % 2 == 0 else "insert")
        after = observe()
        old = {r[0] for r in before["db"]["sessions"]}
        rosters = {}
        for sid, *_ in after["db"]["sessions"]:
            if sid not in old:
                attendance = api("/api/schedule/attendance/"+sid, role="teacher")
                assert attendance["rollTaken"] is False
                rosters[sid] = sorted(p["studentId"] for p in attendance["students"])
        probes = {}
        for key, value in {"retry": retry, "approve": result["replies"]["approve"]["requestId"],
                           "insert": result["replies"]["insert"]["requestId"]}.items():
            path = f"/api/campus/history?kind=log&q={value}"
            history = api(path)
            probes[key] = dict(path=path, total=history["total"], rows=[
                [row[col] for col in ("event_id", "actor", "action_name", "details")] for row in history["rows"]])
        exact = {}
        for label, value in [("creationSession", v) for v in rosters] + [
                ("creationSession", retry), ("creationSession", "class_01"),
                ("creationApplication", retry), ("creationApplication", parent),
                ("creationApplication", min(rosters))]:
            key = label + ":" + value
            exact[key] = api("/api/campus/history?kind=" + label + "&q=" + value)
        data["cases"].append(dict(exact=exact, days=days, parent=parent, retry=retry, inputs=task, before=before, setup=setup,
                                  concurrent=result, after=after, rosters=rosters, searches=probes))
        print("done", first_day, [r["status"] for r in result["replies"].values()],len(rosters), flush=True)


def manifest(db, dump, state):
    tables = set(db.sql(DB, "SHOW TABLES").stdout.split())
    assert tables == BUSINESS_TABLES or tables == BUSINESS_TABLES | {"flyway_schema_history"}
    inserts = sorted(line for line in dump.splitlines() if line.startswith("INSERT INTO "))
    sql = " UNION ALL ".join(f"SELECT '{name}', COUNT(*) FROM `{name}`" for name in sorted(tables))
    counts = {name: int(count) for name, count in
              (line.split("\t") for line in db.sql(DB, sql).stdout.splitlines())}
    assert set(counts) == tables
    dumped = Counter(line.split("`")[1] for line in inserts)
    assert Counter(counts) == dumped and sum(counts.values()) == len(inserts)
    assert not db.sql(DB, "SHOW TRIGGERS").stdout.strip()
    return dict(rowCounts=counts, rowsSha256=sha256("\n".join(inserts).encode()).hexdigest(),
                schemaSha256=definition_digest(dump, tables),
                stateSha256=sha256(json.dumps(state, sort_keys=True).encode()).hexdigest())


def recover(source, mysql_bin, data):
    # No SQL, authentication rows or connection addresses go into the report.
    backup = snapshot(source, DB)
    original = manifest(source, backup, data["afterJvm"])
    with WindowsRecovery(mysql_bin).open() as target:
        version, _ = check_server(target)
        assert version == data["mysql"] and source.port != target.port
        assert source.datadir.resolve() != target.datadir.resolve()
        instances = [sha256(db.sql(DB, "SELECT @@server_uuid").stdout.strip().encode()).hexdigest()
                     for db in (source, target)]
        assert instances[0] != instances[1]
        start = perf_counter_ns()
        target.sql(DB, backup)
        elapsed = perf_counter_ns() - start
        restored = sql_state(target)
        assert data["afterJvm"] == restored
        recovered = manifest(target, snapshot(target, DB), restored)
        assert original == recovered
        return dict(mysql=version, serverIdSha256=instances, importNs=elapsed,
                    source=original, restored=recovered)


def main(args):
    assert digest(args.jar) == JAR and not args.out.exists()
    check_jar(args.jar)
    data = dict(startedUtc=datetime.now(timezone.utc).isoformat(), jarSha256=JAR, fixtureSha256=FIXTURE,
                collector=digest(Path(__file__)), humanAttempts=0, cases=[])
    with TemporaryDirectory() as tmp, WindowsRecovery(args.mysql_bin).open() as db:
        data["mysql"], _ = check_server(db)
        assert data["mysql"] == "8.4.11 Win64"
        shift = Path(tmp)/"shifted.sql"
        shifted(shift)
        for script in (Path("sql/01-schema.sql"), shift, Path("sql/03-indexes-mysql.sql")):
            db.sql(DB, script.read_text("utf8"))
        data["detailsLimit"] = int(db.sql(DB, "SELECT CHARACTER_MAXIMUM_LENGTH FROM information_schema.columns "
                                            "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='campus_log' "
                                            "AND COLUMN_NAME='details'").stdout)
        assert data["detailsLimit"] == 4096
        jar = Path(shutil.copyfile(args.jar, Path(tmp)/"app.jar"))
        assert digest(jar) == JAR
        with test_server("--spring.profiles.active=mysql", "--spring.config.location=classpath:/",
                         env=db.app_env(DB, demo=True), jar=jar) as base:
            run(db, loopback_port(base), data)
        data["afterJvm"] = sql_state(db)
        data["recovery"] = recover(db, args.mysql_bin, data)
        assert digest(jar) == digest(args.jar) == JAR
    data["finishedUtc"] = datetime.now(timezone.utc).isoformat()
    raw = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)
    assert not any(s in raw.lower() for s in ('"token"', 'authorization', 'admin01', 'teacher01', '123456"'))
    with args.out.open("x", encoding="utf8") as out:
        out.write(raw+"\n")
    print("Capture complete. Run verify.py to determine the verdict.")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Remove -O")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mysql-bin", type=Path, default=Path("target/mysql-8.4.11-winx64/bin"))
    parser.add_argument("--jar", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    main(parser.parse_args())
