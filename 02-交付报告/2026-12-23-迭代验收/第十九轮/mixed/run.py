"""Collect R19 mixed enrollment samples on a fresh loopback MySQL instance."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import sys
from threading import Barrier
from time import perf_counter_ns
from urllib.parse import urlencode

sys.dont_write_bytecode = True
from verify import DEFAULT, JAR, SEATS, SIZE, WAVES, WIDTH, check, require, summarize

BACKEND = Path(__file__).resolve().parents[4] / "backend"
sys.path.insert(0, str(BACKEND / "tools"))
from verify_local_reliability import (DB, WindowsRecovery, check_jar, check_server, enroll,
                                      login, loopback_port, roster, seed, send, test_server)

COURSE = "mixed17"
API = "/api/schedule/enroll"


def catalog(port, token):
    code, body, _ = send(port, "GET", API + "?q=" + COURSE, token)
    course, = body["courses"]
    require(code == 200 and course["courseId"] == COURSE, "catalog")
    values = [course[k] for k in ("capacity", "enrolled", "waiting")]
    require(all(type(n) is int for n in values), "catalog fields")
    return values


def collect(db, port, data):
    teacher = db.sql(DB, "SELECT teacher_id FROM teacher ORDER BY teacher_id LIMIT 1").stdout.strip()
    db.sql(DB, f"""
        INSERT INTO course(course_id,code,name,owner_teacher_id,created_at)
        SELECT '{COURSE}','{COURSE}','混合选课验收',teacher_id,CURRENT_TIMESTAMP
        FROM teacher ORDER BY teacher_id LIMIT 1;
        INSERT INTO campus_offering(course_id,term_id,subject_code,credits,capacity)
        VALUES ('{COURSE}','bench','{COURSE}',2,{SEATS});
    """)
    url = API + "/" + COURSE + "?" + urlencode(dict(expectedRevision=0, expectedCode=COURSE,
                        expectedTeacherId=teacher, expectedRosterVersion=0))
    with ThreadPoolExecutor(4) as pool:
        users = list(pool.map(lambda i: login(port, i), range(SIZE + WIDTH)))
    require(len({t for _, t in users}) == len(users), "sessions")
    data["initial"] = catalog(port, users[-1][1])
    receipts = {}
    origin = perf_counter_ns()

    def attempt(kind, user, wave, gate):
        student, token = user
        sample = dict(kind=kind, wave=wave, status="ERROR")
        answer = None
        gate.wait(timeout=30)
        sample["startNs"] = perf_counter_ns() - origin
        try:
            if kind == "read":
                sample["counts"] = catalog(port, token)
                sample["status"] = "OK"
            else:
                answer = enroll(port, url, token)
                sample["status"] = answer.status
        except Exception:
            sample["status"] = "ERROR"
        sample["endNs"] = perf_counter_ns() - origin
        return sample, student, answer

    with ThreadPoolExecutor(2*WIDTH) as pool:
        for wave in range(1, WAVES+1):
            gate = Barrier(2*WIDTH)
            tasks = []
            for i in range(WIDTH):
                tasks.append(pool.submit(attempt, "write", users[(wave-1)*WIDTH+i], wave, gate))
                tasks.append(pool.submit(attempt, "read", users[SIZE+i], wave, gate))
            for task in tasks:
                sample, student, answer = task.result()
                data["samples"].append(sample)
                if answer:
                    receipts[student] = answer
    data["samples"].sort(key=lambda r: r["startNs"])
    data["summary"] = summarize(data["samples"])
    data["final"] = catalog(port, users[-1][1])
    members, queued = roster(db, DB, COURSE)
    lines = db.sql(DB, f"""SELECT student_id,event_type,request_id,actor_role,actor_id
                    FROM roster_event WHERE course_id='{COURSE}' ORDER BY event_id""").stdout.splitlines()
    events = [line.split("\t") for line in lines]
    matches = (members == {s for s, a in receipts.items() if a.status == "ENROLLED"}
               and set(queued) == {s for s, a in receipts.items() if a.status == "WAITING"})
    history = (len({row[2] for row in events}) == SIZE
               and {row[0]: row[2] for row in events} == {s: a.request_id for s, a in receipts.items()}
               and all(row[3:] == ["STUDENT", row[0]] for row in events)
               and [row[1] for row in events] == ["JOINED"] * SEATS + ["QUEUED"] * (SIZE - SEATS)
               and {row[0] for row in events if row[1] == "JOINED"} == members
               and [row[0] for row in events if row[1] == "QUEUED"] == queued)
    data["db"] = dict(members=len(members), queued=len(queued), events=len(events),
                      rosterMatches=matches, eventsMatch=history)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mysql-bin", type=Path, required=True)
    parser.add_argument("--jar", type=Path, default=BACKEND / "target/assessment/r19release/student-management-system-1.0.0.jar")
    parser.add_argument("--samples", type=Path, default=DEFAULT)
    args = parser.parse_args()
    if args.samples.suffix.lower() != ".json" or args.samples.exists() or args.samples.is_symlink():
        parser.error("Choose a new JSON file")
    data = dict(startedUtc=datetime.now(timezone.utc).isoformat(), samples=[], finished=False)
    with args.samples.open("x", encoding="utf-8") as out:
        try:
            jar = args.jar.resolve(strict=True)
            data["jarSha256"] = sha256(jar.read_bytes()).hexdigest()
            require(data["jarSha256"] == JAR, "jar")
            check_jar(jar)
            with WindowsRecovery(args.mysql_bin).open() as db:
                data["mysql"], _ = check_server(db)
                seed(db, DB, SIZE + WIDTH)
                with test_server("--spring.profiles.active=mysql", "--spring.config.location=classpath:/",
                                 env=db.app_env(DB, demo=True), jar=jar) as base:
                    collect(db, loopback_port(base), data)
            require(sha256(jar.read_bytes()).hexdigest() == JAR, "jar changed")
            data["finished"] = True
            print(json.dumps(check(data), indent=2))
        except Exception as exc:
            print("FAIL", type(exc).__name__)
            return 1
        finally:
            json.dump(data, out, indent=2, allow_nan=False)
            out.write("\n")
    print("PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
