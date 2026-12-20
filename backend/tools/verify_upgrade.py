"""Upgrade an isolated, populated V4 database, then exercise the running V11 system."""
import argparse
from hashlib import sha256
from pathlib import Path
from time import perf_counter

from local_test_server import BACKEND, test_server
from verify_mysql import IMAGE, Sandbox, check_jar, check_schema, require
from verify_routes import exercise, report


def previous_release(db, database, jar):
    # Migrate only to V4 before preparing the old state. No external DB input.
    with test_server("--spring.profiles.active=prod", "--spring.flyway.target=4",
                     jar=jar, env=db.app_env(database)):
        versions = db.sql(database, "SELECT GROUP_CONCAT(version ORDER BY installed_rank) "
                         "FROM flyway_schema_history WHERE success=1").stdout.strip()
        require(versions == "1,2,3,4", "Failed to establish V4")
    seed = (BACKEND / "sql/02-data.sql").read_text(encoding="utf-8")
    db.sql(database, seed.replace("INSERT INTO id_seq", "REPLACE INTO id_seq"))
    db.sql(database, """
        INSERT INTO campus_session(session_id,course_id,room_id,kind,session_date,starts_at,ends_at,roll_taken)
        VALUES ('prior_leave','crs_01','rm_a','CLASS','2026-09-01','08:00','09:00',0),
               ('prior_roll','crs_01','rm_a','CLASS','2026-09-02','08:00','09:00',1);
        INSERT INTO campus_attendance(session_id,student_id,version,leave_status,leave_reason)
        VALUES ('prior_leave','former',2,'PENDING','old request'),('prior_roll','former',3,'APPROVED','history'),
               ('prior_leave','stu_0101',2,'PENDING','active request');
    """)


def check_archive(db, database):
    live = db.sql(database, "SELECT session_id,student_id,leave_status FROM campus_attendance "
                  "ORDER BY session_id,student_id").stdout.splitlines()
    archive = db.sql(database, "SELECT session_id,student_id,version,leave_reason FROM campus_leave_archive").stdout.strip()
    require(live == ["prior_leave\tstu_0101\tPENDING", "prior_roll\tformer\tAPPROVED"]
            and archive == "prior_leave\tformer\t2\told request", "Migration lost or retained the wrong leave")
    print("PASS V4 -> V11, archived orphan leave, active request and historical roll call preserved")


def large_lists(db, database, audit):
    ids = [f"CHECK-{i:04d}" for i in range(1, 1002)]
    # Use three multi-row writes. Thousands of client round trips through Docker
    # would measure fixture setup instead of catalog queries.
    courses = ",\n".join(f"('{code}','{code}','Course {i}','t_01',NOW())" for i, code in enumerate(ids))
    offerings = ",\n".join(f"('{code}','term_autumn','{code}',2,60)" for code in ids)
    notices = ",\n".join(f"('{code}','TEACHER','t_01','{code}','home','{code}',NOW())" for code in ids)
    db.sql(database, f"""
        START TRANSACTION;
        INSERT INTO course(course_id,code,name,owner_teacher_id,created_at) VALUES {courses};
        INSERT INTO campus_offering(course_id,term_id,subject_code,credits,capacity) VALUES {offerings};
        INSERT INTO campus_notice(notice_id,recipient_role,recipient,summary,tab_name,event_key,sent_at)
        VALUES {notices};
        COMMIT;
    """)
    call, teacher = audit.call, audit.teacher
    start = perf_counter()
    page = call("GET", "/schedule/enroll?q=CHECK-", audit.student)
    elapsed = perf_counter() - start
    require(len(page["courses"]) == 20 and page["total"] == len(ids) and "sessions" not in page,
            "Catalog failed to page the large fixture")
    last = call("GET", "/schedule/enroll?q=CHECK-&page=51", audit.student)
    require([row["code"] for row in last["courses"]] == [ids[-1]], "Final partial catalog page is incorrect")
    unseen = call("GET", "/campus/notices?q=CHECK-&unreadOnly=true", teacher)
    require(unseen["total"] == len(ids) and len(unseen["notices"]) == 25, "Incomplete unread query")
    tail = call("GET", "/campus/notices?q=CHECK-&page=41", teacher)["notices"]
    require(len(tail) == 1, "Expected the final old notice")
    key = tail[0]["notice_id"]
    call("POST", f"/campus/notices/{key}/read", teacher, {})
    matched = call("GET", "/campus/notices?q=" + key, teacher)
    require(matched["total"] == 1 and matched["notices"][0]["seen_at"] and
            matched["unread"] == unseen["unread"] - 1, "Incorrect global unread count")
    print(f"PASS 1001 offerings and notices, first 20 courses in {1000*elapsed:.1f} ms, final pages, read and search")
    return elapsed


def main():
    if not __debug__:
        raise RuntimeError("Run without -O to enable the route assertions")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jar", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    opts = parser.parse_args()
    jar = opts.jar.resolve(strict=True)
    check_jar(jar)
    digest = sha256(jar.read_bytes()).hexdigest()
    with Sandbox(IMAGE, False).open() as db:
        database = db.create_database("upgrade")
        previous_release(db, database, jar)
        with test_server("--spring.profiles.active=prod", jar=jar, env=db.app_env(database)):
            check_schema(db, database)
            check_archive(db, database)
        with test_server("--spring.profiles.active=mysql", "--management.endpoints.web.exposure.include=health,mappings",
                         jar=jar, env=db.app_env(database, demo=True)) as base:
            audit = exercise(base)
            elapsed = large_lists(db, database, audit)
            summary = report(audit, digest, "隔离的 MySQL 8.4 教学库")
            summary += ("\n## 迁移与大列表\n\n"
                        "使用当前 JAR 将空库迁至 V4 并写入合成数据，随后升级至 V11。核对离班申请归档、在读申请和已点名快照。"
                        "再分别新增 1,001 个教学班和 1,001 条通知。"
                        f"首批 20 门课的本机 HTTP 请求用时 {elapsed * 1000:.1f} 毫秒，"
                        "未嵌入课次。验证目录第 51 页、通知第 41 页、旧通知检索和已读后全局未读数。"
                        "此耗时为单次观测，不代表浏览器渲染或学校网络性能。\n")
    require(sha256(jar.read_bytes()).hexdigest() == digest, "JAR changed during verification")
    opts.output.parent.mkdir(parents=True, exist_ok=True)
    opts.output.write_text(summary, encoding="utf-8")


if __name__ == "__main__":
    main()
