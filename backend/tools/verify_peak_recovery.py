"""Exercise contention and a logical restore with synthetic data in a new MySQL sandbox."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from hashlib import sha256
from math import ceil
from pathlib import Path
from statistics import median
from threading import Event
from time import perf_counter

from local_test_server import test_server
from verify_enrollment_load import SIZE, SEATS, seed
from verify_mysql import BUSINESS_TABLES, IMAGE, Sandbox, api, check_jar, require


WORKERS = 24
REPEATS = 5
MODES = ("热门单课", "三门独立课", "三门课与改分审批")


def request(base, method, path, token=None, body=None):
    code, result = api(base, method, "/api/" + path, token=token, body=body)
    require(code == 200, f"{method} {path.split('/')[0]} returned {code}")
    return result


def login(base, name):
    return request(base, "POST", "auth/login", body={"loginName": name, "password": "123456"})["token"]


def sample_waits(db, database, stop):
    # These are snapshots, not the number of affected requests or time spent waiting.
    count = 0
    hits = [0, 0, 0]
    maxima = [0, 0, 0]
    while not stop.is_set():
        waiting = db.sql(database, """
            SELECT COUNT(DISTINCT IF(d.OBJECT_NAME='campus_mutex', w.REQUESTING_ENGINE_TRANSACTION_ID, NULL)),
                   COUNT(DISTINCT IF(d.OBJECT_NAME='course', w.REQUESTING_ENGINE_TRANSACTION_ID, NULL)),
                   COUNT(DISTINCT IF(d.OBJECT_NAME='student', w.REQUESTING_ENGINE_TRANSACTION_ID, NULL))
            FROM performance_schema.data_lock_waits w
            JOIN performance_schema.data_locks d ON d.ENGINE=w.ENGINE
                AND d.ENGINE_LOCK_ID=w.REQUESTING_ENGINE_LOCK_ID
            WHERE d.OBJECT_SCHEMA=DATABASE() AND d.OBJECT_NAME IN ('campus_mutex','course','student')
        """).stdout.split()
        require(len(waiting) == len(hits), "Missing lock sample")
        count += 1
        for i, transactions in enumerate(map(int, waiting)):
            hits[i] += transactions > 0
            maxima[i] = max(maxima[i], transactions)
        stop.wait(0.2)
    return count, hits, maxima


def roster(db, database, course):
    rows = db.sql(database, f"""
        SELECT 'member',student_id FROM course_member WHERE course_id='{course}';
        SELECT 'queue',student_id FROM campus_waitlist WHERE course_id='{course}' ORDER BY ticket;
    """).stdout.splitlines()
    return ({r.split()[1] for r in rows if r.startswith("member")},
            [r.split()[1] for r in rows if r.startswith("queue")])


def approve(base, admin, change):
    path = "results/changes/" + change
    preview = request(base, "GET", path + "/impact", admin)
    outcome = request(base, "POST", path + "/decision", admin,
                      {"approve": True, "decision": "核对测试数据", "preview": preview})
    require(outcome["status"] == "APPROVED", "Approval did not take effect")


def measure(db, database, base, tokens, index, mode, teacher, admin):
    courses = [f"peak{index}c{i}" for i in range(1 if mode == 0 else 3)]
    capacity = SEATS // len(courses)
    db.sql(database, "\n".join(f"""
        INSERT INTO course(course_id,code,name,owner_teacher_id,created_at)
        VALUES ('{key}','{key}','并发验收','t_01',CURRENT_TIMESTAMP);
        INSERT INTO campus_offering(course_id,term_id,subject_code,credits,capacity) VALUES ('{key}','bench','{key}',2,{capacity});
    """ for key in courses))
    tickets = [(student, courses[i % len(courses)]) for i, student in enumerate(tokens)]
    if mode == 2:
        version = int(db.sql(database, "SELECT version FROM scoresheet WHERE scoresheet_id='sh_03a'").stdout)
        change = request(base, "POST", "results/changes", teacher, {
            "sheetId": "sh_03a", "studentId": "stu_0101", "version": version,
            "kind": "CORRECTION", "score": 60 + index, "reason": "隔离测试分数更正"
        })["id"]

    def enroll(student, course):
        start = perf_counter()
        response = request(base, "POST", "schedule/enroll/" + course, tokens[student])
        elapsed = 1000 * (perf_counter() - start)
        require(response["status"] in ("ENROLLED", "WAITING"), "Unexpected enrollment outcome")
        return student, course, response["status"], elapsed

    stop = Event()
    with ThreadPoolExecutor(max_workers=2) as background, ThreadPoolExecutor(max_workers=WORKERS) as pool:
        samples = background.submit(sample_waits, db, database, stop)
        try:
            start = perf_counter()
            requests = [pool.submit(enroll, *pair) for pair in tickets]
            if mode == 2:
                approval = background.submit(approve, base, admin, change)
            answers = [task.result() for task in requests]
            duration = perf_counter() - start
            if mode == 2:
                approval.result()
        finally:
            stop.set()
        count, hits, maxima = samples.result()

    if mode == 2:
        proof = db.sql(database, f"""
            SELECT version FROM scoresheet WHERE scoresheet_id='sh_03a';
            SELECT score FROM score WHERE scoresheet_id='sh_03a' AND student_id='stu_0101';
            SELECT COUNT(*) FROM grade_audit_event WHERE request_id='{change}';
        """).stdout.splitlines()
        require(int(proof[0]) == version + 1 and float(proof[1]) == 60 + index and proof[2] == "1",
                "Mixed workload lost or duplicated a grade change")
    for course in courses:
        members, queue = roster(db, database, course)
        admitted = {s for s, c, state, _ in answers if c == course and state == "ENROLLED"}
        waiting = {s for s, c, state, _ in answers if c == course and state == "WAITING"}
        require(len(members) == capacity and members == admitted and len(queue) == SIZE // len(courses) - capacity
                and set(queue) == waiting and not members.intersection(queue), "Admission/waitlist mismatch")
        first = min(members)
        left = request(base, "DELETE", "schedule/enroll/" + course, tokens[first])
        require(left["status"] == "WITHDRAWN" and roster(db, database, course) ==
                ((members - {first}) | {queue[0]}, queue[1:]), "Promotion order or membership changed")
    times = sorted(a[-1] for a in answers)
    return SIZE / duration, times[ceil(.95 * SIZE) - 1], hits, count, maxima


def dump_options(*, with_position=False):
    flags = ["--single-transaction", "--skip-comments", "--no-tablespaces", "--hex-blob",
             "--set-gtid-purged=OFF", "--order-by-primary", "--skip-extended-insert"]
    if with_position:
        flags.append("--source-data=2")
    return flags


def dump(db, database, *, with_position=False):
    # Never accept a URI, credentials, an existing DB or a dump file from the command line.
    flags = dump_options(with_position=with_position)
    return db.call(["docker", "exec", "-e", "MYSQL_PWD", db.cid, "mysqldump", "-uroot",
                    *flags, database], env=db.docker_env).stdout


def seed_academic(base, admin):
    student = login(base, "s2026010101")
    term = request(base, "POST", "campus/terms", admin,
                   dict(title="恢复核验", start="2020-01-01", end="2099-12-31"))["termId"]
    course = request(base, "POST", "campus/offerings", admin, dict(
        termId=term, teacherId="t_01", code="REST-1", name="学业记录恢复", credits=2, capacity=1))["courseId"]
    request(base, "PUT", "academic/policies", admin, dict(termId=term, version=0, creditLimit=2))
    application = request(base, "POST", "academic/requests", student, dict(
        termId=term, kind="CREDIT", amount=4, reason="恢复核验"))["id"]
    request(base, "POST", f"academic/requests/{application}/decision", admin,
            dict(version=1, action="APPROVE", note="已核对"))
    request(base, "POST", "academic/lotteries", admin, dict(courseId=course, expectedCode="REST-1",
            expectedRevision=0, expectedTeacherId="t_01", closesOn="2099-12-01"))
    request(base, "PUT", f"academic/lotteries/{course}/entry", student, dict(join=True))
    request(base, "POST", f"academic/lotteries/{course}/draw", admin, dict(closeEarly=True))


def rows_digest(sql):
    rows = sorted(line for line in sql.splitlines() if line.startswith("INSERT INTO "))
    populated = Counter(row.split('`')[1] for row in rows)
    for table in ("course_member", "campus_waitlist", "score", "scoresheet", "result_transcript",
                  "result_change", "grade_audit_event", "academic_policy", "academic_request",
                  "academic_lottery", "academic_entry", "roster_event"):
        require(populated[table] > 0, "Missing recovery fixture for " + table)
    return len(rows), sha256("\n".join(rows).encode()).hexdigest()


def restore(db, source, jar, latest_score):
    # The source JVM has stopped. Keep the dump in memory; never overwrite a user database.
    began = perf_counter()
    backup = dump(db, source)
    with Sandbox(IMAGE, False).open() as replica:
        require(replica.cid != db.cid and replica.address() != db.address(), "Restore must use another MySQL instance")
        return check_recovery(replica, backup, jar, latest_score, began)


def check_recovery(db, backup, jar, latest_score, began):
    expected = rows_digest(backup)
    digest = sha256(backup.encode()).hexdigest()
    target = db.create_database("restore")
    start = perf_counter()
    db.sql(target, "SET autocommit=0;\n" + backup + "\nCOMMIT;", timeout=240)
    elapsed = perf_counter() - start
    tables = set(db.sql(target, "SHOW TABLES;").stdout.split())
    recovered = dump(db, target)
    require(tables == BUSINESS_TABLES and rows_digest(recovered) == expected,
            "Restored tables or row content differ")
    # mysqldump emits table DDL in a stable order when comments are disabled.
    def definitions(sql):
        return [row for row in sql.splitlines() if not row.startswith("INSERT INTO ")]
    require(definitions(backup) == definitions(recovered), "Restored table definitions differ")
    with test_server("--spring.profiles.active=mysql", env=db.app_env(target, demo=True), jar=jar) as base:
        student = login(base, "s2026010101")
        desk = request(base, "GET", "academic", student)
        require(any(t["limit"] == 2 and t["approved"] == 4 and t["enrolled"] == 2 for t in desk["credits"])
                and any(l["subject_code"] == "REST-1" and l["draw_rank"] == 1 and l["outcome"] == "ENROLLED"
                        for l in desk["lotteries"]), "Academic policy, approval, draw rank or seat lost in recovery")
        transcript = request(base, "GET", "results/transcript", student)
        current = [c["score"] for term in transcript["terms"] for c in term["courses"]
                   if c["subjectCode"] == "DB-201"]
        original = request(base, "GET", "results/transcript/term_autumn/1", student)
        require(current == [latest_score] and original["courses"][0]["score"] == 42,
                "Restored current grade or original transcript cannot be read")
    return (f"独立 MySQL 容器恢复校验通过。从备份、启动目标实例到重启应用及业务回查共 {perf_counter()-began:.2f} 秒。新空库导入耗时 {elapsed:.2f} 秒。{len(tables)} 张表的定义和 {expected[0]} 行数据一致，"
            f"重启后学生回查 DB-201 的旧版 42 分和当前 {latest_score} 分。\n\n"
            f"- 内存备份 SHA-256 为 `{digest}`\n- 行内容 SHA-256 为 `{expected[1]}`")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jar", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    opts = parser.parse_args()
    jar = opts.jar.resolve(strict=True)
    check_jar(jar)
    digest = sha256(jar.read_bytes()).hexdigest()
    lines = ["# 混合选课压力与恢复演练", "", f"{datetime.now(timezone.utc).isoformat(timespec='seconds')} · {IMAGE}",
             f"被测 JAR SHA-256 为 {digest}", "",
             f"每轮 {SIZE} 个合成账号、并发上限 {WORKERS}、总容量 {SEATS}。预热后按轮次轮换三种场景，"
             "每门课退一人并按票序核对递补。混合场景同时预览和批准一笔更正，核对分数、版本与审计。", "",
             "三类锁分别对应 `campus_mutex`、`course`、`student`。各列记录有等待的采样次数 / 总采样次数，"
             "括号内为同一时刻观测到的最多等待事务数。", "",
             "| 轮次 | 场景 | 选课请求/秒 | P95 毫秒 | 校园锁 | 课程锁 | 学生锁 |",
             "|---:|---|---:|---:|---:|---:|---:|"]
    results = [[] for _ in MODES]
    with Sandbox(IMAGE, False).open() as db:
        database = db.create_database("peak")
        seed(db, database)
        with test_server("--spring.profiles.active=mysql", env=db.app_env(database, demo=True), jar=jar) as base:
            teacher, admin = login(base, "teacher01"), login(base, "admin01")
            tokens = {f"bench{i}": login(base, f"s209901{i:04d}") for i in range(SIZE)}
            measure(db, database, base, tokens, 0, 0, teacher, admin)
            for i in range(REPEATS * len(MODES)):
                group, pos = divmod(i, len(MODES))
                mode = (pos + group) % len(MODES)
                if mode == 2:
                    latest_score = 61 + i
                record = measure(db, database, base, tokens, i + 1, mode, teacher, admin)
                results[mode].append(record)
                rps, p95, hits, count, maxima = record
                locks = " | ".join(f"{h}/{count} ({m})" for h, m in zip(hits, maxima))
                line = f"| {group+1} | {MODES[mode]} | {rps:.1f} | {p95:.1f} | {locks} |"
                print(line, flush=True)
                lines.append(line)
            seed_academic(base, admin)
        lines.append("")
        for name, records in zip(MODES, results):
            lines.append(f"- {name}的轮次中位数为 {median(r[0] for r in records):.1f} 请求/秒，"
                         f"各轮 P95 的中位数为 {median(r[1] for r in records):.1f} 毫秒。")
        lines.extend(["", restore(db, database, jar, latest_score), "",
                      "恢复后另核对了学分上限、超限批复、签位和实际录取。限本机隔离教学库。每次选课从线程开始请求到响应读完计时。登录、建课、退课、回查不计入吞吐。"
                      "采样间隔为查询耗时加 200 毫秒，可能漏掉短等待，无法据此推算锁造成的延迟。"
                      "任一非预期响应、超录、递补错误或还原差异均中止，不生成通过报告。"])
    require(sha256(jar.read_bytes()).hexdigest() == digest, "JAR changed during verification")
    opts.output.parent.mkdir(parents=True, exist_ok=True)
    opts.output.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(lines[-3])


if __name__ == "__main__":
    main()
