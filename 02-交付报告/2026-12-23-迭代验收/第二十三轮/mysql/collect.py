"""Run from backend. Four approval / direct scheduling races on a private MySQL."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns, sleep, monotonic

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path("tools").resolve()))
from verify_local_reliability import DB, WindowsRecovery, check_jar, check_server, loopback_port, send, test_server

JAR = "75e65befe0f61a143cf919c2ff8f826281807d01d11e61069ed3b98db3b929db"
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
                audit=rows(db, "campus_log", "event_id,action_name", "event_id"),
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


def race(db, port, auth, task, first):
    origin = perf_counter_ns()

    def attempt(key):
        url, payload = task[key]
        start = perf_counter_ns() - origin
        status, body, _ = send(port, "POST", url, auth[key], payload)
        return dict(startNs=start, endNs=perf_counter_ns()-origin, status=status, body=body)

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
        requests = {}
        for who in ["approve", "teacher"]:
            records = api("/api/academic?page=1", role=who)["requests"]
            requests[who] = sorted([[s[k] for k in ("request_id","status","version","decision")] +
                                    [s.get("retryOf"), s["weeklySlots"]] for s in records])
        return dict(db=raw, visible=visible, applications=requests)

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
        api(SCHEDULE, dict(kind="CLASS", rows=blocks))
        request = dict(origin, weeklyStarts=[540,630,840,900], reason="四周实验课，时间与教室已核对。", retryOf=parent)
        retry = api(REQUEST, request, "teacher")["id"]
        task = dict(approve=(f"{REQUEST}/{retry}/decision", dict(action="APPROVE", version=1, note="已核对时间及教室，同意补课。")),
                    insert=(SCHEDULE, dict(kind="CLASS", rows=[slot(3,"14:00","16:30")])))
        before = observe()
        result = race(db, port, auth, task, "approve" if index % 2 == 0 else "insert")
        after = observe()
        old = {r[0] for r in before["db"]["sessions"]}
        rosters = {}
        for sid, *_ in after["db"]["sessions"]:
            if sid not in old:
                attendance = api("/api/schedule/attendance/"+sid, role="teacher")
                assert attendance["rollTaken"] is False
                rosters[sid] = sorted(p["studentId"] for p in attendance["students"])
        data["cases"].append(dict(days=days, parent=parent, retry=retry, inputs=task, before=before,
                                  concurrent=result, after=after, rosters=rosters))
        print("done", first_day, [r["status"] for r in result["replies"].values()],len(rosters), flush=True)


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
        jar = Path(shutil.copyfile(args.jar, Path(tmp)/"app.jar"))
        assert digest(jar) == JAR
        with test_server("--spring.profiles.active=mysql", "--spring.config.location=classpath:/",
                         env=db.app_env(DB, demo=True), jar=jar) as base:
            run(db, loopback_port(base), data)
        data["afterJvm"] = sql_state(db)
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

