"""Local, fixed-size enrollment benchmark. Only runs on a new loopback MySQL container."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
from math import ceil
from pathlib import Path
from statistics import median
from time import perf_counter

from local_test_server import BACKEND, test_server
from verify_mysql import IMAGE, Sandbox, api, check_jar, require


SIZE = 120
SEATS = 30


def seed(db, database, size=SIZE):
    for filename in ("01-schema.sql", "02-data.sql", "03-indexes-mysql.sql"):
        db.sql(database, (BACKEND / "sql" / filename).read_text(encoding="utf-8"))
    inserts = ["INSERT INTO campus_term VALUES ('bench','选课验收','2020-01-01','2099-12-31');"]
    inserts.append("START TRANSACTION;")
    for i in range(size):
        inserts.append(f"""
            INSERT INTO student(student_id,sno,name,class_id,login_name,password,created_at)
            SELECT 'bench{i}','209901{i:04d}','合成学生{i}','cls_01','s209901{i:04d}',password,CURRENT_TIMESTAMP
            FROM student WHERE student_id='stu_0101';
        """)
    inserts.append("COMMIT;")
    db.sql(database, "\n".join(inserts))


def measure(db, database, base, tokens, workers):
    size = len(tokens)
    course = f"bench{workers}x{size}"
    db.sql(database, f"""
        INSERT INTO course(course_id,code,name,owner_teacher_id,created_at)
        VALUES ('{course}','{course}','并发选课验收','t_01',CURRENT_TIMESTAMP);
        INSERT INTO campus_offering(course_id,term_id,subject_code,credits,capacity) VALUES ('{course}','bench','{course}',2,{SEATS});
    """)
    endpoint = "/api/schedule/enroll/" + course

    def enroll(student):
        start = perf_counter()
        code, response = api(base, "POST", endpoint, token=tokens[student])
        duration = 1000 * (perf_counter() - start)
        require(code == 200 and response["status"] in ("ENROLLED", "WAITING"), f"Enrollment HTTP {code}")
        return student, response["status"], duration

    with ThreadPoolExecutor(max_workers=workers) as pool:
        start = perf_counter()
        answers = list(pool.map(enroll, tokens))
        elapsed = perf_counter() - start

    def enrolled():
        return set(db.sql(database, f"SELECT student_id FROM course_member WHERE course_id='{course}'").stdout.splitlines())

    def waiting():
        return db.sql(database, f"""
            SELECT student_id FROM campus_waitlist WHERE course_id='{course}' ORDER BY ticket
        """).stdout.splitlines()

    members = {s for s, status, _ in answers if status == "ENROLLED"}
    queue = waiting()
    require(len(members) == SEATS and members == enrolled(), "Unexpected seats or roster mismatch")
    require(len(queue) == size - SEATS and set(queue) == tokens.keys() - members, "Queue mismatch")
    leaver = min(members)
    code, response = api(base, "DELETE", endpoint, token=tokens[leaver])
    require(code == 200 and response["status"] == "WITHDRAWN", "Could not release a seat")
    require(enrolled() == (members - {leaver}) | {queue[0]} and waiting() == queue[1:], "Broken FIFO promotion")
    times = sorted(ms for _, _, ms in answers)
    p95 = times[ceil(.95 * len(times)) - 1]
    return f"| {workers} | {len(answers)} | {len(members)} | {len(queue)} | {size / elapsed:.1f} | {median(times):.1f} | {p95:.1f} | {max(times):.1f} | 通过 |"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jar", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--large-cohorts", action="store_true",
                        help="Run 500, 1,000 and 3,000 students, with at most 24 in-flight enrollments")
    args = parser.parse_args()
    rounds = [(n, 24) for n in (500, 1000, 3000)] if args.large_cohorts else [(SIZE, n) for n in (1, 8, 24)]
    population = max(size for size, _ in rounds)
    jar = args.jar.resolve(strict=True)
    check_jar(jar)
    digest = hashlib.sha256(jar.read_bytes()).hexdigest()
    lines = [
        "# 选课并发实测", "",
        f"运行时间 {datetime.now(timezone.utc).isoformat(timespec='seconds')}，数据库 {IMAGE}。",
        f"被测 JAR SHA-256 为 {digest}。", "",
        f"本机临时数据库，共 {population} 个独立合成学生账号。每轮使用一个新教学班，容量 {SEATS} 人。"
        "每位学生发一次选课请求。回查实际名单和候补队列，退出一名正式成员，再核对首位递补和剩余顺序。",
        "",
        "| 客户端并发上限 | 请求 | 录取 | 候补 | 请求/秒 | 中位数 ms | P95 ms | 最慢 ms | 退课与递补 |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    with Sandbox(IMAGE, False).open() as db:
        database = db.create_database("load")
        seed(db, database, population)
        with test_server("--spring.profiles.active=mysql", env=db.app_env(database, demo=True), jar=jar) as base:
            def login(i):
                code, row = api(base, "POST", "/api/auth/login",
                                body={"loginName": f"s209901{i:04d}", "password": "123456"})
                require(code == 200 and row["user"]["userId"] == f"bench{i}", "Fixture login failed")
                return f"bench{i}", row["token"]

            tokens = {}
            with ThreadPoolExecutor(max_workers=4 if args.large_cohorts else 1) as pool:
                for size, workers in rounds:
                    for student, token in pool.map(login, range(len(tokens), size)):
                        tokens[student] = token
                        if len(tokens) % 250 == 0:
                            print(f"预登录完成 {len(tokens)}/{population}", flush=True)
                    line = measure(db, database, base, tokens, workers)
                    print(line, flush=True)
                    lines.append(line)
    require(hashlib.sha256(jar.read_bytes()).hexdigest() == digest, "JAR changed during measurement")
    lines.extend(["", "客户端按线程池上限连续发起请求，耗时从单次请求开始到响应读完。"
                  "吞吐计入整批请求，登录、数据库回查和退课在计时区间外。每档一次，结果受预热与本机负载影响。"
                  "本测试验证名额与递补顺序。账号数表示整轮参与人数，同时在途的请求数受并发上限约束，未测公网延迟。"])
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
