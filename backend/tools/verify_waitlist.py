"""Compare fixed-order enrollments at three capacities in a disposable MySQL database."""
import argparse
import time
from dataclasses import dataclass, field
from datetime import datetime
from hashlib import sha256
from pathlib import Path

from local_test_server import BACKEND, test_server
from verify_mysql import IMAGE, Sandbox, api, check_jar


CAPACITIES = {"fifo1": 1, "fifo3": 3, "fifo5": 5}
# Deliberately different from student ID order and fixture insertion order.
ORDER = ("S04", "S01", "S07", "S02", "S08", "S05", "S03", "S06")


@dataclass
class Roster:
    members: list[str] = field(default_factory=list)
    queue: list[tuple[int, str]] = field(default_factory=list)


class Mismatch(RuntimeError):
    """Only include synthetic identifiers and selected, non-sensitive fields."""


def compare(label, expected, actual):
    if expected != actual:
        raise Mismatch(f"{label}，预期 {expected}，实际 {actual}")


def seed(db, database):
    for filename in ("01-schema.sql", "02-data.sql", "03-indexes-mysql.sql"):
        db.sql(database, (BACKEND / "sql" / filename).read_text(encoding="utf-8"))
    sql = ["INSERT INTO campus_term VALUES ('fifo','候补容量对照','2020-01-01','2099-12-31');"]
    for student in sorted(ORDER):
        sql.append(f"""
            INSERT INTO student(student_id,sno,name,class_id,login_name,password,created_at)
            SELECT '{student}','20990100{student[1:]}','合成学生{student}','cls_01',
                   's20990100{student[1:]}',password,CURRENT_TIMESTAMP
            FROM student WHERE student_id='stu_0101';
        """)
    for course, capacity in CAPACITIES.items():
        sql.append(f"""
            INSERT INTO course(course_id,code,name,owner_teacher_id,created_at)
            VALUES ('{course}','{course}','候补对照{capacity}','t_01',CURRENT_TIMESTAMP);
            INSERT INTO campus_offering(course_id,term_id,subject_code,credits,capacity)
            VALUES ('{course}','fifo','{course}',2,{capacity});
        """)
    db.sql(database, "\n".join(sql))


def snapshot(db, database):
    rows = db.sql(database, """
        SELECT 'member',course_id,student_id FROM course_member
        WHERE course_id IN (SELECT course_id FROM campus_offering WHERE term_id='fifo')
        ORDER BY student_id;
        SELECT 'ticket' AS record_type,course_id,w.ticket,student_id FROM campus_waitlist w
        WHERE course_id IN (SELECT course_id FROM campus_offering WHERE term_id='fifo')
        ORDER BY w.ticket;
        SELECT 'notice',recipient,event_key,notice_id,recipient_role,tab_name FROM campus_notice
        WHERE event_key NOT LIKE 'due-%';
    """).stdout.splitlines()
    actual = {course: Roster() for course in CAPACITIES}
    notices = []
    for line in rows:
        kind, key, *fields = line.split("\t")
        if kind == "member":
            actual[key].members.append(fields[0])
        elif kind == "ticket":
            actual[key].queue.append((int(fields[0]), fields[1]))
        else:
            event, notice_id, role, tab = fields
            compare(f"{key} 通知对象与入口", ("STUDENT", "enroll"), (role, tab))
            notices.append((key, event, notice_id))
    return actual, notices


def check_database(expected, actual, promotions, notices):
    # Lists retain duplicate rows. Only membership is unordered.
    for course, roster in expected.items():
        compare(f"{course} 在册", sorted(roster.members), sorted(actual[course].members))
        compare(f"{course} 候补票号和顺序", roster.queue, actual[course].queue)
    due = sorted((student, f"wait-ok-{ticket}") for ticket, student in promotions)
    compare("累计递补通知", due, sorted((student, event) for student, event, _ in notices))


def check_student(student, expected, notices, courses, inbox):
    compare(f"{student} 教学班", sorted(expected), sorted(c["courseId"] for c in courses))
    for row in courses:
        course = row["courseId"]
        roster = expected[course]
        position = next((i for i, (_, s) in enumerate(roster.queue, 1) if s == student), None)
        compare(f"{course} {student} 容量、在册人数、候补人数、选中、位置、受阻原因",
                (CAPACITIES[course], len(roster.members), len(roster.queue),
                 student in roster.members, position, None),
                (row["capacity"], row["enrolled"], row["waiting"],
                 row["joined"], row["position"], row["blockedReason"]))
    ids = sorted(nid for recipient, _, nid in notices if recipient == student)
    compare(f"{student} 通知总数与未读数", (len(ids), len(ids)), (inbox["total"], inbox["unread"]))
    compare(f"{student} 通知与数据库逐条一致", True,
            ids == sorted(n["notice_id"] for n in inbox["notices"]))
    for item in inbox["notices"]:
        compare(f"{student} 递补通知内容", True,
                item["tab_name"] == "enroll" and "候补" in item["summary"] and "正式" in item["summary"])


def request(base, method, path, token=None, body=None):
    code, response = api(base, method, "/api/" + path, token=token, body=body)
    compare(f"{method} {path} HTTP", 200, code)
    return response


def fmt(items):
    return "、".join(items) or "—"


def tickets(queue):
    return fmt(f"{ticket}·{student}" for ticket, student in queue)


def verify(db, database, base, lines):
    tokens = {s: request(base, "POST", "auth/login",
                         body={"loginName": f"s20990100{s[1:]}", "password": "123456"})["token"]
              for s in ORDER}
    expected = {course: Roster() for course in CAPACITIES}
    promotions = []

    def check(actual, notices):
        check_database(expected, actual, promotions, notices)
        for student, token in tokens.items():
            catalog = request(base, "GET", "schedule/enroll?termId=fifo", token)
            inbox = request(base, "GET", "campus/notices", token)
            check_student(student, expected, notices, catalog["courses"], inbox)

    last_ticket = 0
    for course, capacity in CAPACITIES.items():
        endpoint = "schedule/enroll/" + course
        roster = expected[course]
        lines.extend(["", f"## {course} · 容量 {capacity} 人", "",
                      f"预期直接录取 {fmt(ORDER[:capacity])}，其余 {len(ORDER) - capacity} 人"
                      f"依次递补，顺序为 {fmt(ORDER[capacity:])}。", ""])
        for index, student in enumerate(ORDER):
            answer = request(base, "POST", endpoint, tokens[student])
            compare(f"{course} {student} 申请", "ENROLLED" if index < capacity else "WAITING", answer["status"])
            actual, notices = snapshot(db, database)
            if index < capacity:
                roster.members.append(student)
            else:
                # Learn only the new numeric ID. Earlier tickets must never change.
                queue = actual[course].queue
                compare(f"{course} {student} 候补人数", len(roster.queue) + 1, len(queue))
                ticket = queue[-1][0]
                if ticket <= last_ticket:
                    raise Mismatch(f"{course} {student} 新票号 {ticket} 未超过前一张 {last_ticket}")
                roster.queue.append((ticket, student))
                last_ticket = ticket
            check(actual, notices)

        lines.extend([f"实测在册 {fmt(actual[course].members)}。首轮候补为 {tickets(actual[course].queue)}。",
                      "", "| 退课者 | 预期票号·学生 | 实际递补 | 实际在册 | 剩余候补 | 新通知收件人 |",
                      "|---|---|---|---|---|---|"])
        for leaver in ORDER[:len(ORDER) - capacity]:
            before = actual[course].members
            old_ids = {nid for _, _, nid in notices}
            answer = request(base, "DELETE", endpoint, tokens[leaver])
            compare(f"{course} {leaver} 退课", "WITHDRAWN", answer["status"])
            ticket, head = roster.queue.pop(0)
            roster.members.remove(leaver)
            roster.members.append(head)
            promotions.append((ticket, head))
            actual, notices = snapshot(db, database)
            after = actual[course]
            admitted = [s for s in after.members if s not in before]
            recipients = [s for s, _, nid in notices if nid not in old_ids]
            lines.append(f"| {leaver} | {ticket}·{head} | {fmt(admitted)} | {fmt(after.members)} | "
                         f"{tickets(after.queue)} | {fmt(recipients)} |")
            compare(f"{course} {leaver} 退课后新通知", [head], recipients)
            check(actual, notices)
        print(f"PASS {course}: {capacity} seats, {len(ORDER) - capacity} FIFO promotions", flush=True)
    return len(promotions)


def check_reopening(before, remaining, previous, notices):
    compare("开放后其余三张票的编号、顺序、人员和阻塞状态", before[1:], remaining)
    _, ticket, head, _ = before[0]
    additions = [item for item in notices if item not in previous]
    compare("仅允许队首一条新通知", [(head, f"wait-ok-{ticket}")], [(s, event) for s, event, _ in additions])
    compare("既有通知保持不变", sorted(previous + additions), sorted(notices))


def verify_reopening(db, database, primary, secondary, lines):
    """Advance only the isolated fixture's dates, without calling a promotion endpoint."""
    token = request(primary, "POST", "auth/login", body={"loginName": "s2099010004", "password": "123456"})["token"]
    today = request(secondary, "GET", "schedule/enroll", token)["today"]
    # Both scheduled jobs are active before seats and tickets become visible.
    _, previous = snapshot(db, database)
    read = """
        SELECT course_id,ticket,student_id,blocked_reason FROM campus_waitlist
        WHERE course_id IN ('opens','past','later') ORDER BY ticket;
    """

    def tickets_from(result):
        return [(course, int(ticket), student, reason) for course, ticket, student, reason in
                (line.split("\t") for line in result.stdout.splitlines())]

    before = tickets_from(db.sql(database, """
        START TRANSACTION;
        INSERT INTO campus_term VALUES ('recheck','重新开放','2020-01-01','2099-12-31');
        INSERT INTO course(course_id,code,name,owner_teacher_id,created_at) VALUES
            ('opens','OPENS','到期开放','t_01',CURRENT_TIMESTAMP),
            ('past','PAST','已截止','t_01',CURRENT_TIMESTAMP),
            ('later','LATER','未开放','t_01',CURRENT_TIMESTAMP);
        INSERT INTO campus_offering(course_id,term_id,subject_code,credits,capacity,add_opens_on,add_closes_on) VALUES
            ('opens','recheck','OPENS',2,1,'2099-12-01','2099-12-31'),
            ('past','recheck','PAST',2,1,'2020-01-01','2020-01-02'),
            ('later','recheck','LATER',2,1,'2099-12-01','2099-12-31');
        INSERT INTO campus_waitlist(course_id,student_id,queued_at) VALUES
            ('opens','S04',CURRENT_TIMESTAMP),('opens','S01',CURRENT_TIMESTAMP),
            ('past','S04',CURRENT_TIMESTAMP),('later','S04',CURRENT_TIMESTAMP);
    """ + read + "COMMIT;"))
    compare("初始候补", [("opens", "S04", "NULL"), ("opens", "S01", "NULL"),
                      ("past", "S04", "NULL"), ("later", "S04", "NULL")],
            [(course, student, reason) for course, _, student, reason in before])
    members = "SELECT course_id,student_id FROM course_member WHERE course_id IN ('opens','past','later')"
    time.sleep(1.2)
    compare("开放前没有转正", [], db.sql(database, members).stdout.splitlines())
    compare("开放前票号保持不变", before, tickets_from(db.sql(database, read)))
    compare("开放前没有多余通知", sorted(previous), sorted(snapshot(db, database)[1]))
    ticket = before[0][1]
    db.sql(database, f"UPDATE campus_offering SET add_opens_on='{today}' WHERE course_id='opens'")
    deadline = time.monotonic() + 18
    while time.monotonic() < deadline:
        if db.sql(database, "SELECT student_id FROM course_member WHERE course_id='opens'").stdout.strip() == "S04":
            break
        time.sleep(.25)
    else:
        raise Mismatch("未按期自动递补")
    time.sleep(1.2)
    compare("仅有队首转正", ["opens\tS04"], db.sql(database, members).stdout.splitlines())
    check_reopening(before, tickets_from(db.sql(database, read)), previous, snapshot(db, database)[1])
    for base in (primary, secondary):
        courses = request(base, "GET", "schedule/enroll?termId=recheck", token)["courses"]
        compare("两节点回查各班的在册和候补状态",
                {"opens": (True, 1, 1), "past": (False, 0, 1), "later": (False, 0, 1)},
                {c["courseId"]: (c["joined"], c["enrolled"], c["waiting"]) for c in courses})
    lines.extend(["", "## 开放日自动递补（T06）", "",
                  f"同机两个独立 JVM 共享本次 MySQL，检查间隔缩至 500 毫秒。将一门课的开放日从未来改为 {today}，"
                  "直接调整隔离库日期以模拟跨日，未发起选课、调额、退课或手动递补请求。",
                  f"在唯一空位上，票号 {ticket} 的 S04 自动入班，S01 仍候补。两端名单一致，递补通知恰好一条。"
                  "其余三张票的编号、顺序和阻塞状态不变。另两门未开放和已截止的课在册人数均为零。",
                  "本次验证两实例在线时的最终结果，未强制两个调度器同时取票。"
                  "同步竞争另由 H2 的 WaitlistRecheckTest 验证。未模拟真实跨午夜或跨机时钟偏差。"])
    print("PASS two JVMs sharing MySQL: one admission, one notice, two closed windows unchanged", flush=True)
    verify_reminders(db, database, primary, secondary, today, lines)


def verify_reminders(db, database, primary, secondary, today, lines):
    """Both schedulers see the same exam, queue, and subsequent cancellation."""
    token = request(primary, "POST", "auth/login", body={"loginName": "s2099010001", "password": "123456"})["token"]
    db.sql(database, f"""
        START TRANSACTION;
        UPDATE campus_offering SET add_closes_on=DATE_ADD('{today}',INTERVAL 1 DAY) WHERE course_id='opens';
        INSERT INTO campus_room VALUES ('fifo_exam_room','候补测试考场',10);
        INSERT INTO campus_session(session_id,course_id,room_id,kind,session_date,starts_at,ends_at)
        VALUES ('fifo_exam','opens','fifo_exam_room','EXAM',DATE_ADD('{today}',INTERVAL 1 DAY),'10:00','11:00');
        COMMIT;
    """)
    read = """
        SELECT recipient,event_key,seen_at IS NOT NULL FROM campus_notice
        WHERE event_key IN ('due-add-opens','due-exam-fifo_exam') ORDER BY recipient;
    """

    def messages():
        return db.sql(database, read).stdout.splitlines()

    deadline = time.monotonic() + 18
    while time.monotonic() < deadline and len(messages()) < 2:
        time.sleep(.25)
    compare("仅候补者获截止提醒，仅在册者获考试提醒",
            ["S01\tdue-add-opens\t0", "S04\tdue-exam-fifo_exam\t0"], messages())
    db.sql(database, "UPDATE campus_notice SET seen_at=NOW() WHERE event_key IN ('due-add-opens','due-exam-fifo_exam')")
    time.sleep(1.2)
    compare("多轮扫描不重发已读提醒", ["S01\tdue-add-opens\t1", "S04\tdue-exam-fifo_exam\t1"], messages())
    request(secondary, "DELETE", "schedule/waitlist/opens", token)
    time.sleep(1.2)
    compare("取消候补不影响在册者的已读考试提醒", ["S04\tdue-exam-fifo_exam\t1"], messages())
    lines.extend(["", "## 双实例站内提醒（T14）", "",
                  "把上一步教学班的选课截止和考试设在次日。S01 仅收到一条选课截止提醒，S04 仅收到一条考试提醒。"
                  "标为已读后跨轮扫描，未重复发送。用第一节点签发的会话在第二节点取消候补，"
                  "S01 的截止提醒消失，S04 的考试提醒保留已读。测试轮询间隔为 500 毫秒，未强制两节点同一时刻执行。"])
    print("PASS two JVMs: deadline, exam, read state and cancellation", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jar", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    jar = args.jar.resolve(strict=True)
    if args.output.suffix.lower() != ".md" or args.output.resolve() == jar:
        parser.error("--output must be a Markdown report, separate from the JAR")
    digest = sha256(jar.read_bytes()).hexdigest()
    lines = [
        "# 候补容量对照（T03）", "",
        f"运行时间 {datetime.now().astimezone().isoformat(timespec='seconds')}，镜像 `{IMAGE}`。",
        f"被测 JAR 的 SHA-256 为 `{digest}`。", "",
        "同一组 8 名合成学生分别申请三个教学班。三个班课程代码不同，均在选退课期内，无课表冲突。",
        f"固定申请顺序为 {' → '.join(ORDER)}。每次由最早加入且仍在册的一人退课，直到该班候补清空。", "",
        "每次申请和退课后都读取三个班的数据库名单，并用 8 个账号逐一核对选课状态、候补位置和收件箱。"
        "在册按编号显示，候补按票号升序显示。实际递补者取自退课前后名单的差集。"
        "通知按票号匹配收件人和事件，再核对站内消息编号。破折号表示空名单。", "",
        "三档对照只验证顺序请求下的递补规则，未测试并发抢位、资格受阻或动态调额。双节点验证另外使用独立的三个班。",
    ]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    try:
        check_jar(jar)
        with Sandbox(IMAGE, False).open() as db:
            database = db.create_database("waitlist")
            seed(db, database)

            def node():
                return test_server("--spring.profiles.active=mysql", "--app.enrollment.waitlist-interval-millis=500",
                                   "--app.reminders.interval-millis=500",
                                   env=db.app_env(database, demo=True), jar=jar)

            with node() as base:
                count = verify(db, database, base, lines)
                with node() as secondary:
                    verify_reopening(db, database, base, secondary, lines)
        compare("核验期间 JAR 未变化", digest, sha256(jar.read_bytes()).hexdigest())
        result = (f"**通过。** {len(ORDER) * len(CAPACITIES)} 次申请，{count} 次退课。"
                  f"全部按票号递补，{count} 条通知逐一匹配。未发现超录、重复在册、重复候补或重复通知。")
    except Exception as error:
        reason = str(error) if isinstance(error, Mismatch) else f"{type(error).__name__}，详见本次运行日志"
        result = f"**未通过。** {reason}。下文保留截至中断时的记录。"
        raise
    finally:
        lines[2:2] = [result, ""]
        lines.extend(["", "## 复现", "", "在 `backend/` 目录准备同版本 JAR、JDK 17、Python 3.10+ 和本机 Docker。"
                      "脚本新建临时 MySQL 容器，使用随机回环端口，结束时清理。", "", "```shell",
                      "python -X utf8 tools/verify_waitlist.py --jar target/verification/student-management-system-1.0.0.jar "
                      "--output target/verification/waitlist.md", "```", ""])
        args.output.write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    main()
