"""Verify student identity history, import latency and admissions on an isolated MySQL."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter, sleep
from urllib import request
from xml.etree import ElementTree
from zipfile import ZipFile

from local_test_server import BACKEND, test_server
from verify_mysql import IMAGE, Sandbox, api, check_jar, require

AUDIT = BACKEND / "sql/audit_waitlist_identity.sql"
IMPORT = "/api/student-accounts/import"
ENROLL = "/api/schedule/enroll/history_join"


def seed(db, database):
    seed_sql = (BACKEND / "sql/02-data.sql").read_text(encoding="utf-8")
    db.sql(database, seed_sql.replace("INSERT INTO id_seq", "REPLACE INTO id_seq"))
    db.sql(database, """
        INSERT INTO campus_term VALUES ('past','历史','2013-01-01','2015-12-31'),
                                       ('current','建档测试','2020-01-01','2099-12-31');
        INSERT INTO course(course_id,code,name,owner_teacher_id,created_at) VALUES
            ('history_join','JOIN20','建档期间选课','t_01',NOW()),
            ('history_old','OLD20','历史候补','t_02',NOW());
        INSERT INTO campus_offering(course_id,term_id,subject_code,credits,capacity) VALUES
            ('history_join','current','JOIN20',2,10), ('history_old','past','OLD20',2,10);

        CREATE TEMPORARY TABLE seq(n INT PRIMARY KEY);
        INSERT INTO seq WITH RECURSIVE x(n) AS
            (SELECT 1 UNION ALL SELECT n+1 FROM x WHERE n<500) SELECT n FROM x;
        CREATE TEMPORARY TABLE former(id VARCHAR(32) PRIMARY KEY);
        INSERT INTO former SELECT CONCAT('historical_',n) FROM seq WHERE n<=200;
        INSERT INTO campus_session(session_id,course_id,room_id,kind,session_date,starts_at,ends_at,roll_taken)
            SELECT CONCAT('archive_',n),'history_old','rm_a','CLASS',DATE_ADD('2013-01-01',INTERVAL n DAY),
                   '08:00','09:00',1 FROM seq;
        INSERT INTO campus_attendance(session_id,student_id,mark)
            SELECT CONCAT('archive_',n),id,'PRESENT' FROM seq CROSS JOIN former;
        INSERT INTO score(scoresheet_id,student_id,score,updated_at)
            SELECT CONCAT('legacy_sheet_',n),id,75,'2015-08-31' FROM seq CROSS JOIN former;

        -- Four independent ID collisions in both the derived and the sequential namespace.
        INSERT INTO score VALUES ('legacy_sheet_1','stu_9801',0,NOW()),('legacy_sheet_2','stu_0001',65,NOW());
        INSERT INTO campus_attendance(session_id,student_id,mark) VALUES ('archive_1','stu_9802','ABSENT');
        INSERT INTO campus_notice(notice_id,recipient,recipient_role,summary,tab_name,event_key,sent_at)
            VALUES ('old_notice','stu_9803','STUDENT','历史通知','home','legacy',NOW());
        INSERT INTO student(student_id,sno,name,class_id,created_at) VALUES
            ('same','old-1','同秒样本','cls_02','2014-02-01 08:00:01'),
            ('older','old-2','早于建档','cls_02','2014-02-01 08:00:02'),
            ('ordinary','old-3','正常样本','cls_02','2014-02-01 08:00:00'),
            ('after','old-4','界外样本','cls_02','2015-01-01 08:00:00');
        INSERT INTO campus_waitlist(course_id,student_id,queued_at,blocked_reason) VALUES
            ('history_old','stu_9800','2014-02-01 08:00:01','身份待核验'),
            ('history_old','same','2014-02-01 08:00:01',NULL),
            ('history_old','older','2014-02-01 08:00:01',NULL),
            ('history_old','ordinary','2014-02-01 08:00:01',NULL),
            ('history_old','after','2015-01-01 08:00:00',NULL);
        ANALYZE TABLE score,campus_attendance;
    """, timeout=120)


def audit_tickets(db, database):
    sql = AUDIT.read_text(encoding="utf-8")
    expected = [("stu_9800", "1", "MISSING_PROFILE"), ("same", "0", "SAME_SECOND"),
                ("older", "0", "BEFORE_PROFILE")]
    for cutoff, rows in [("'2014-02-01 08:00:01'", expected),
                         ("NULL", expected + [("after", "0", "SAME_SECOND")])]:
        result = db.sql(database, f"SET @sms_upgrade_cutoff={cutoff};\n"
                        "START TRANSACTION READ ONLY;\n" + sql + "\nCOMMIT;").stdout.splitlines()
        flags = [tuple(row.split("\t")[i] for i in (2, 5, 6)) for row in result]
        require(flags == rows, "Incorrect legacy ticket selection")
    return db.sql(database, "SELECT * FROM campus_waitlist ORDER BY ticket").stdout


def plan(db, database, jar):
    with ZipFile(jar) as archive:
        mapper = ElementTree.fromstring(archive.read("BOOT-INF/classes/mapper/StudentMapper.xml"))
    statement = mapper.find("select[@id='hasStudentHistory']")
    require(statement is not None and len(statement) == 0, "Unexpected student history mapper")
    sql = statement.text.replace("#{studentId}", "'stu_9899'")
    require(db.sql(database, sql).stdout.strip() == "0", "Plan probe ID must be unused")
    return db.sql(database, "EXPLAIN ANALYZE " + sql).stdout.strip().replace("\\n", "\n")


def login(base, user):
    status, data = api(base, "POST", "/api/auth/login", body={"loginName": user, "password": "123456"})
    require(status == 200, "Fixture login failed")
    return data["token"]


def submit(base, path, token, body, expected):
    # A large import and the student blocked behind it may both exceed the normal smoke-test timeout.
    req = request.Request(base + path, data=json.dumps(body).encode(),
                          headers={"Content-Type": "application/json", "Authorization": "Bearer " + token})
    start = perf_counter()
    with request.urlopen(req, timeout=120) as response:
        require(response.status == expected, f"Unexpected HTTP status for {path}")
        data = json.load(response)
    return (perf_counter() - start) * 1000, data


def lock_sample(db, database):
    return db.sql(database, """
        SELECT LOCK_MODE,LOCK_STATUS FROM performance_schema.data_locks
        WHERE OBJECT_SCHEMA=DATABASE() AND OBJECT_NAME='campus_mutex' AND LOCK_TYPE='RECORD';
    """).stdout


def admission_sql(db, database):
    row = db.sql(database, """
        SELECT COALESCE(SUM(COUNT_STAR),0),COALESCE(SUM(SUM_TIMER_WAIT),0)
        FROM performance_schema.events_statements_summary_by_digest
        WHERE SCHEMA_NAME=DATABASE() AND DIGEST_TEXT LIKE 'SELECT %campus_mutex%FOR SHARE%';
    """).stdout.split()
    return int(row[0]), int(row[1]) / 1e9


def benchmark(db, database, base):
    admin = login(base, "admin01")
    warm, pupil = login(base, "s2026010102"), login(base, "s2026010101")
    idle, result = submit(base, ENROLL, warm, {}, 200)
    require(result["status"] == "ENROLLED", "Idle enrollment failed")
    body = {"classId": "cls_01", "students": [
        {"sno": f"20269800{i:02d}", "name": f"建档样本{i:02d}"} for i in range(100)
    ]}
    _, preview = submit(base, IMPORT, admin, dict(body, dryRun=True), 200)
    require(preview["valid"] and preview["total"] == 100 and "accounts" not in preview, "Invalid preview")
    start_count, start_ms = admission_sql(db, database)
    with ThreadPoolExecutor(max_workers=2) as pool:
        creating = pool.submit(submit, base, IMPORT, admin, body, 201)
        while "X,REC_NOT_GAP\tGRANTED" not in lock_sample(db, database):
            require(not creating.done(), "Did not observe import lock")
            sleep(0.025)
        enrolling = pool.submit(submit, base, ENROLL, pupil, {}, 200)
        while "S,REC_NOT_GAP\tWAITING" not in lock_sample(db, database):
            require(not enrolling.done(), "Did not observe a waiting admission")
            sleep(0.025)
        imported, payload = creating.result()
        admission, result = enrolling.result()
    end_count, end_ms = admission_sql(db, database)
    require(end_count == start_count + 1, "Cannot isolate the admission's shared-lock query")
    require(result["status"] == "ENROLLED", "Concurrent enrollment failed")
    ids = {a["studentId"] for a in payload["accounts"]}
    reserved = {"stu_9800", "stu_9801", "stu_9802", "stu_9803", "stu_0001"}
    require(payload["total"] == len(ids) == 100 and ids.isdisjoint(reserved), "Historical student ID reused")
    require({f"stu_98{i:02d}" for i in range(4, 100)}.issubset(ids), "Uncontested ID changed")
    require({f"stu_000{i}" for i in range(2, 6)}.issubset(ids), "Unexpected fallback IDs")
    require(len({a["initialPassword"] for a in payload["accounts"]}) == 100,
            "Initial passwords were not independently generated")
    counts = db.sql(database, """
        SELECT COUNT(*), COUNT(DISTINCT login_name), COUNT(DISTINCT password),
               SUM(password LIKE '$argon2id$%') FROM student WHERE sno LIKE '20269800%';
        SELECT GROUP_CONCAT(student_id ORDER BY student_id) FROM course_member WHERE course_id='history_join';
        SELECT COUNT(*) FROM student WHERE student_id IN ('stu_9800','stu_9801','stu_9802','stu_9803','stu_0001');
        SELECT COUNT(*) FROM score WHERE scoresheet_id LIKE 'legacy%';
        SELECT COUNT(*) FROM campus_attendance WHERE session_id LIKE 'archive%';
        SELECT COUNT(*) FROM campus_notice WHERE notice_id='old_notice' AND recipient='stu_9803';
        SELECT COUNT(*) FROM score WHERE (student_id='stu_9801' AND score=0)
                                      OR (student_id='stu_0001' AND score=65);
        SELECT COUNT(*) FROM campus_attendance WHERE student_id='stu_9802' AND mark='ABSENT';
    """).stdout.splitlines()
    require(counts == ["100\t100\t100\t100", "stu_0101,stu_0102", "0", "100002", "100001", "1", "2", "1"],
            "Imported directory, historical rows or concurrent enrollment inconsistent")
    return idle, imported, admission, end_ms - start_ms


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jar", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    jar = args.jar.resolve(strict=True)
    check_jar(jar)
    digest = sha256(jar.read_bytes()).hexdigest()
    with Sandbox(IMAGE, False).open() as db:
        database = db.create_database("history")
        with test_server("--spring.profiles.active=prod", "--spring.flyway.target=7",
                         env=db.app_env(database), jar=jar) as base:
            seed(db, database)
            before = audit_tickets(db, database)
            explain = plan(db, database, jar)
            print(explain, flush=True)
            metrics = benchmark(db, database, base)
            print(metrics, flush=True)
            require(before == audit_tickets(db, database), "History tickets changed during import")
    require(sha256(jar.read_bytes()).hexdigest() == digest, "JAR changed during verification")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    idle, imported, admission, shared = metrics
    args.output.write_text(
        f"# 100 人建档实测\n\n{datetime.now().astimezone().isoformat(timespec='seconds')} · `{IMAGE}`\n\n"
        f"JAR SHA-256 `{digest}`\n\n"
        "| 无导入选课 ms | 导入 ms | 同期选课 ms | 共享锁查询总耗时 ms |\n"
        f"|---:|---:|---:|---:|\n| {idle:.2f} | {imported:.2f} | {admission:.2f} | {shared:.2f} |\n\n"
        "已观察到共享锁排队。100 个新账号未复用历史编号，5 张原票不变。"
        "截止时间内 1 张同秒票，去掉截止时间后 2 张。\n\n"
        f"## hasStudentHistory 执行计划\n\n```text\n{explain}\n```\n", encoding="utf-8")


if __name__ == "__main__":
    main()
