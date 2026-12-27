"""Run from backend. Single new Windows MySQL, one JVM, five synthetic learners."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from time import monotonic, sleep
from urllib.parse import urlencode

sys.path.insert(0, str(Path("tools").resolve()))
from local_test_server import test_server
from verify_enrollment_load import seed, verify_history
from verify_live_restore import WindowsRecovery
from verify_local_reliability import DB, check_server, enroll, login, loopback_port, send
from verify_mysql import check_jar, require
from verify_peak_recovery import roster


COURSE_A = "d04a"
COURSE_B = "d04b"
ENDPOINT = "/api/schedule/enroll"


def lock_counts(db):
    row = db.sql(DB, """
        SELECT COUNT(IF(LOCK_STATUS='GRANTED',1,NULL)), COUNT(IF(LOCK_STATUS='WAITING',1,NULL))
        FROM performance_schema.data_locks WHERE OBJECT_SCHEMA=DATABASE()
        AND OBJECT_NAME='course' AND INDEX_NAME='PRIMARY' AND LOCK_DATA LIKE '%d04a%';
    """).stdout.strip()
    return tuple(map(int, row.split()))


def wait_for(db, expected):
    limit = monotonic() + 5
    while monotonic() < limit:
        if lock_counts(db) == expected:
            return
        sleep(0.05)
    raise TimeoutError("Expected course lock was not observed")


@contextmanager
def hold_course_a(db):
    # A private client holds an uncommitted lock on an otherwise idle, disposable course.
    cmd = [str(db.bin / "mysql.exe"), "--no-defaults", "--no-login-paths", "--protocol=TCP",
           "-h127.0.0.1", f"-P{db.port}", "-uroot", "-NB", DB]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                          env=db.docker_env, creationflags=subprocess.CREATE_NO_WINDOW) as client:
        try:
            client.stdin.write(b"START TRANSACTION; SELECT course_id FROM course WHERE course_id='d04a' FOR UPDATE;\n")
            client.stdin.flush()
            wait_for(db, (1, 0))
            yield
        finally:
            client.stdin.close()
            try:
                client.wait(timeout=6)
            finally:
                if client.poll() is None:
                    client.terminate()
                    client.wait(timeout=6)


def queue_snapshot(db):
    lines = db.sql(DB, """
        SELECT ticket,student_id FROM campus_waitlist WHERE course_id='d04a' ORDER BY ticket
    """).stdout.splitlines()
    return [(int(t), student) for t, student in (line.split() for line in lines)]


def measure(db, port, note):
    students, tokens = zip(*(login(port, i) for i in range(5)), strict=True)
    require(len(set(students)) == len(set(tokens)) == 5, "Incomplete fixtures")
    enrollments = {}
    with ThreadPoolExecutor(2) as pool:
        with hold_course_a(db):
            note("course_A_row_lock_granted", held=1)
            start = monotonic()
            blocked = pool.submit(enroll, port, ENDPOINT + "/" + COURSE_A, tokens[0])
            wait_for(db, (1, 1))
            note("course_A_waiting", waiting=1)
            independent = pool.submit(enroll, port, ENDPOINT + "/" + COURSE_B, tokens[1])
            answer_b = independent.result(timeout=6)
            require(answer_b.status == "ENROLLED", "Independent enrollment failed")
            require(roster(db, DB, COURSE_B) == ({students[1]}, []), "Missing committed B member")
            require(roster(db, DB, COURSE_A) == (set(), []), "A committed prematurely")
            require(lock_counts(db) == (1, 1) and not blocked.done(), "A no longer waiting")
            note("course_B_committed", membersB=1, membersA=0, heldA=1, waitingA=1, httpB=200)
        answer_a = blocked.result(timeout=6)
        require(answer_a.status == "ENROLLED" and roster(db, DB, COURSE_A) == ({students[0]}, []),
                "A did not resume")
        enrollments[students[0]] = answer_a.request_id
        note("course_A_resumed", membersA=1, httpA=200, elapsedWithInjectedWaitMs=round(1000*(monotonic()-start), 1))

    for i in (2, 3, 4):
        response = enroll(port, ENDPOINT + "/" + COURSE_A, tokens[i])
        require(response.status == "WAITING", "Expected queue")
        enrollments[students[i]] = response.request_id
    before = queue_snapshot(db)
    queue = [s for _, s in before]
    require(queue == list(students[2:]) and len({n for n,_ in before}) == 3, "Unexpected FIFO order")
    require(roster(db, DB, COURSE_A) == ({students[0]}, queue), "Unexpected pre-withdrawal state")
    note("course_A_full", capacity=1, members=1, tickets=[n for n, _ in before], head=before[0][0])
    code, catalog, _ = send(port, "GET", ENDPOINT + "?q=" + COURSE_A, tokens[0])
    require(code == 200 and catalog["courses"][0]["courseId"] == COURSE_A, "Catalog mismatch")
    version = urlencode({"expectedRosterVersion": catalog["courses"][0]["rosterVersion"]})
    code, result, request_id = send(port, "DELETE", f"{ENDPOINT}/{COURSE_A}?{version}", tokens[0])
    require(code == 200 and result["status"] == "WITHDRAWN" and request_id, "Withdrawal failed")
    after = queue_snapshot(db)
    require(after == before[1:], "Remaining tickets or order changed")
    require(roster(db, DB, COURSE_A) == ({before[0][1]}, queue[1:]), "Promoted wrong student")
    require(roster(db, DB, COURSE_B) == ({students[1]}, []), "B roster changed")
    note("course_A_promoted", withdrawalHTTP=code, promotedTicket=before[0][0],
         remainingTickets=[n for n, _ in after], membersA=1, membersB=1)
    verify_history(db, DB, COURSE_A, {students[0]}, queue, students[0])
    admissions = db.sql(DB, """
        SELECT student_id,request_id FROM roster_event WHERE course_id='d04a' ORDER BY event_id;
    """).stdout.splitlines()
    trace = [line.split() for line in admissions]
    require(len(trace) == 6 and dict(trace[:-2]) == enrollments and
            trace[-2:] == [[students[0], request_id], [queue[0], request_id]], "A history mismatch")
    events_b = db.sql(DB, """
        SELECT student_id,request_id,event_type FROM roster_event WHERE course_id='d04b';
    """).stdout.splitlines()
    require(events_b == ["\t".join((students[1], answer_b.request_id, "JOINED"))], "B history mismatch")
    note("history_verified", eventsA=6, eventsB=1, withdrawalAndPromotionShareRequest=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jar", type=Path, required=True)
    parser.add_argument("--mysql-bin", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True, help="Fresh JSON report path")
    args = parser.parse_args()
    jar = args.jar.resolve(strict=True)
    digest = sha256(jar.read_bytes()).hexdigest()
    evidence = dict(jarSha256=digest, toolSha256=sha256(Path(__file__).read_bytes()).hexdigest(),
                    passed=False, events=[])

    def note(stage, **facts):
        evidence["events"].append(dict(utc=datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                                       event=stage, **facts))
        print(stage, flush=True)

    with args.out.open("x", encoding="utf8") as output:
        try:
            check_jar(jar)
            with WindowsRecovery(args.mysql_bin).open() as db:
                version, _ = check_server(db)
                note("private_empty_schema", engine=version)
                seed(db, DB, size=5)
                db.sql(DB, """
                    INSERT INTO course(course_id,code,name,owner_teacher_id,created_at)
                    VALUES ('d04a','d04a','D04甲','t_01',CURRENT_TIMESTAMP),
                           ('d04b','d04b','D04乙','t_01',CURRENT_TIMESTAMP);
                    INSERT INTO campus_offering(course_id,term_id,subject_code,credits,capacity)
                    VALUES ('d04a','bench','d04a',2,1),('d04b','bench','d04b',2,1);
                """)
                with test_server("--spring.profiles.active=mysql", "--spring.config.location=classpath:/",
                                 env=db.app_env(DB, demo=True), jar=jar) as base:
                    note("local_fixture", courses=2, students=5, workerLimit=2)
                    measure(db, loopback_port(base), note)
            require(sha256(jar.read_bytes()).hexdigest() == digest, "JAR changed")
            note("temporary_services_stopped")
            evidence["passed"] = True
        except Exception as exc:
            # Never export exception text, credentials, server output, SQL rows or request IDs.
            note("failed", kind=type(exc).__name__)
            frame = exc.__traceback__
            while frame:
                print(Path(frame.tb_frame.f_code.co_filename).name, frame.tb_lineno)
                frame = frame.tb_next
        finally:
            json.dump(evidence, output, ensure_ascii=False, indent=2)
            output.write("\n")
    return 0 if evidence["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
