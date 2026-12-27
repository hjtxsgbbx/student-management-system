"""Offline validation of interleaved MySQL writes, linked audit events and two forced rollbacks."""
from datetime import date, datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
DAYS = ("2037-09-14", "2037-10-12", "2037-11-09", "2038-01-04")
CLASS = "crs_01"
OTHER = "crs_02"
TEACHER = "t_01"
NOTE = "已核对时间及教室，同意补课。"
REJECT = "后三周上午有冲突，请重新核对。"
REASONS = ["教师时间冲突", "同一教室重复安排", "4 名学生时间冲突"]
STUDENTS = [f"stu_0{group}0{i}" for group in (1, 2) for i in range(1, 5)]
STARTS = [540, 630, 840, 900]


def equal(actual, expected):
    assert json.dumps(actual, sort_keys=True, allow_nan=False) == json.dumps(expected, sort_keys=True, allow_nan=False)


def unique(pairs):
    result = dict(pairs)
    assert len(result) == len(pairs)
    return result


def parse(raw):
    def invalid(number):
        raise ValueError(number)

    return json.loads(raw, object_pairs_hook=unique, parse_constant=invalid)


def generated(value):
    assert re.fullmatch("[0-9a-f]{32}", value)
    return value


def clock(t):
    return f"{t // 60:02d}:{t % 60:02d}"


def check_attempts(case, index):
    race = case["concurrent"]
    order = ["approve", "insert"] if index % 2 == 0 else ["insert", "approve"]
    equal(race["order"], order)
    first, second = order
    replies = race["replies"]
    assert set(replies) == set(order)
    release = race["releasedNs"]
    start, end = ([replies[k][name] for k in order] for name in ["startNs", "endNs"])
    assert all(type(t) is int for t in start + end + [release])
    assert 0 < start[0] < start[1] < release < min(end)
    held, one, two = race["observedLocks"]
    assert (len(held), len(one), len(two)) == (1, 2, 3)
    host = held[0][0]
    for records in (held, one, two):
        ids = {item[0] for item in records}
        assert len(ids) == len(records) and host in ids and all(type(n) is int and n > 0 for n in ids)
        for row in records:
            state = ["root", "GRANTED"] if row[0] == host else ["sms_test", "WAITING"]
            equal(row[1:], state + ["X,REC_NOT_GAP", "1"])
    assert all(row in two for row in one)
    day = case["days"][2]
    extra = dict(courseId=OTHER, date=day, start="14:00", end="16:30", roomId="rm_a")
    alias = case["retry"].upper() if index == 0 else case["retry"]
    if index == 0:
        assert alias != case["retry"]
    equal(case["inputs"], dict(
        approve=["/api/academic/requests/" + alias + "/decision", dict(action="APPROVE", version=1, note=NOTE)],
        insert=["/api/schedule/sessions", dict(kind="CLASS", rows=[extra])]))
    approval = first == "approve"
    equal(replies[first]["status"], 200)
    equal(replies[second]["status"], 409)
    row, proposed, finish, other, reserved = (
        (1, "WEB-101", "16:30", "JAVA2026A", "15:30") if approval else
        (3, "JAVA2026A", "15:30", "WEB-101", "16:30"))
    label = f"第 {row} 行 {proposed} {day} 14:00–{finish} 明德楼 302"
    conflict = f"{other} 明德楼 302 上课 {day} 14:00–{reserved}"
    equal(replies[second]["body"], dict(error="SCHEDULE_CONFLICT", code=409,
          message=f"{label} 与 {conflict} " + "、".join(REASONS),
          conflicts=[dict(row=row, proposed=label, other=conflict, reasons=REASONS)]))
    if approval:
        equal(replies[first]["body"], {"status": "APPROVED"})
    else:
        sid, = case["rosters"]
        equal(replies[first]["body"], dict(saved=[sid], conflicts=[], approvalRows=[]))
    return approval, (min(end) - max(start)) / 1e6


def check_views(state):
    db = state["db"]
    refs = []
    for event, _, action, details, _ in db["audit"]:
        parts = details.split(" | ")
        refs.extend([event, "S", sid] for sid in parts[3].removeprefix("课次=").split(","))
        if action == "批准补课":
            refs.append([event, "A", parts[1].removeprefix("申请号=")])
    equal(db["refs"], sorted(refs))
    assert db["attendance"] == db["rosterEvents"] == []
    for course, ids in ((CLASS, STUDENTS), (OTHER, STUDENTS[:4])):
        equal([sid for cid, sid in db["members"] if cid == course], ids)
    visible = []
    for sid, cid, day, start, end, room, kind, version, taken in db["sessions"]:
        assert start.endswith(".000000") and end.endswith(".000000")
        equal([version, taken], [1, 0])
        visible.append([sid, cid, day, start[:8], end[:8], room, kind, 1, False])
    equal(state["visible"], {role: visible for role in ("approve", "teacher", "student")})
    applications = []
    search = {"approve": {}, "teacher": {}}
    for key, status, version, note, raw, reviewed, decided, pending in db["requests"]:
        proposal = parse(raw)
        slots = [dict(roomName="明德楼 302", roomId="rm_a", start=clock(t), end=clock(t+90),
                      date=(date.fromisoformat(proposal["firstDate"]) + timedelta(weeks=i)).isoformat())
                 for i, t in enumerate(proposal["weeklyStarts"])]
        applications.append([key, status, version, note, proposal.get("retryOf"), slots])
        search["teacher"][key] = {}
        search["approve"][key] = (dict(approvedDates=[slot["date"] for slot in slots],
                                        courseName="JavaWeb 应用开发", subjectCode="JAVA2026A", sectionCode="JAVA2026A",
                                        submittedCourseName="JavaWeb 应用开发", submittedSubjectCode="JAVA2026A")
                                  if status == "APPROVED" else {})
    equal(state["search"], search)
    cross = state["cross"]
    hits = {rid: fields for rid, fields in search["approve"].items() if fields}
    equal(cross["denied"], dict(teacher=403, student=403))
    equal(cross["page"], dict(page=1, size=25, total=len(hits)))
    equal(unique(cross["hits"]), hits)
    assert re.fullmatch("[a-f0-9]{64}", cross["version"])
    equal(state["applications"], {role: applications for role in ("approve", "teacher")})


def appended(old, new):
    previous = unique([(row[0], row) for row in old])
    current = unique([(row[0], row) for row in new])
    for key, row in previous.items():
        equal(current[key], row)
    return [row for key, row in current.items() if key not in previous]


def compare_slots(added, expected):
    actual = []
    for sid, cid, day, start, end, room, kind, version, taken in added:
        generated(sid)
        equal([room, kind, version, taken], ["rm_a", "CLASS", 1, 0])
        actual.append((cid, day, start, end))
    equal(sorted(actual), sorted((cid, day, clock(t)+":00.000000", clock(u)+":00.000000")
                                 for cid, day, t, u in expected))
    # The SQL snapshot is sorted by session ID. Restore the submission order
    # using the independently supplied dates and times before comparing IDs.
    mapping = unique(list(zip(actual, (row[0] for row in added), strict=True)))
    return [mapping[cid, day, clock(t)+":00.000000", clock(u)+":00.000000"]
            for cid, day, t, u in expected]


def one_audit(older, newer, request_id, application, session_ids):
    event, = appended(older, newer)
    action = "批准补课" if application else "直接排课"
    details = (f"请求号={request_id} | 申请号={application or '-'} | 类型=CLASS | "
               f"课次={','.join(session_ids)}")
    equal(event[:4], [request_id, "ADMIN · adm_01", action, details])
    assert len(event) == 5 and isinstance(event[4], str) and len(event[4]) >= 19
    datetime.fromisoformat(event[4])


def check_rollbacks(rollbacks, baseline):
    hooks = {"insert": "AFTER INSERT ON schedule_log_ref", "approve": "BEFORE INSERT ON campus_notice"}
    assert set(rollbacks) == set(hooks)
    for key, hook in hooks.items():
        failure = rollbacks[key]
        request_id = generated(failure["reply"]["requestId"])
        equal(failure["hook"], hook)
        equal(failure["signal"], ["45000", 1644, f"r24-{key}-{request_id}"])
        equal(failure["reply"], dict(requestId=request_id, status=500, body=dict(
            code=500, error="INTERNAL_ERROR", message="服务器内部错误")))
        equal(failure["readback"], baseline)
        yield request_id


def check_change(case, approval, previous):
    before, after = case["before"]["db"], case["after"]["db"]
    equal(before["members"], after["members"])
    check_views(case["before"])
    check_views(case["after"])
    left, right = case["before"]["cross"], case["after"]["cross"]
    assert (left["version"] != right["version"]) == approval
    if not approval:
        equal(left, right)
    parent, child = generated(case["parent"]), generated(case["retry"])
    assert parent != child
    days = case["days"]
    blocks = [(2,540,630), (3,360,840), (4,360,900), (1,630,990), (2,720,990)]
    if previous:
        fixed = previous["sessions"]
        equal(previous["members"], before["members"])
    else:
        fixed = [[sid, cid, day, t+":00.000000", u+":00.000000", room, kind, 1, 0]
                 for sid, cid, day, t, u, room, kind in [
                     ("class_01", CLASS, "2037-12-14", "09:00", "10:30", "rm_a", "CLASS"),
                     ("class_02", OTHER, "2037-12-15", "14:00", "15:30", "rm_b", "CLASS"),
                     ("exam_01", CLASS, "2038-01-08", "09:00", "11:00", "rm_a", "EXAM")]]
    prepared_ids = compare_slots(appended(fixed, before["sessions"]), [(OTHER,days[i-1],t,u) for i,t,u in blocks])
    setup = case["setup"]
    equal(setup["status"], 200)
    equal(setup["body"], dict(saved=prepared_ids, conflicts=[], approvalRows=[]))
    one_audit(previous.get("audit", []), before["audit"], generated(setup["requestId"]), None, prepared_ids)
    prepared = unique([(r[0], r) for r in appended(previous.get("requests", []), before["requests"])])
    assert set(prepared) == {parent, child}
    for key in [parent, child]:
        old = key == parent
        row = prepared[key]
        equal(row[1:4], ["REJECTED", 2, REJECT] if old else ["OFFICE", 1, None])
        equal(row[5:], [old, old, not old])
        proposal = dict(firstDate=days[0], roomId="rm_a", duration=90, weeklyStarts=[540]*4 if old else STARTS)
        if not old:
            proposal["retryOf"] = parent
        equal(parse(row[4]), proposal)
    original = appended(previous.get("notices", []), before["notices"])
    equal(sorted(r[1:] for r in original), sorted([
        ["apply-"+parent, "ADMIN", "adm_01"], ["decision-"+parent+"-1", "TEACHER", TEACHER],
        ["apply-"+child, "ADMIN", "adm_01"]]))
    changed = appended(before["sessions"], after["sessions"])
    expected = [(CLASS, day, t, t+90) for day, t in zip(days, STARTS, strict=True)] if approval else [
        (OTHER, days[2], 840, 990)]
    saved = compare_slots(changed, expected)
    winner = case["concurrent"]["replies"]["approve" if approval else "insert"]
    one_audit(before["audit"], after["audit"], winner["requestId"], child if approval else None, saved)
    # Search by the canonical application ID and by each response's request ID.
    # The log query is substring-based. Comparing its entire result to the SQL
    # event independently enforces the exact spelling of every stored ID.
    audit = next(event[:4] for event in after["audit"] if event[0] == winner["requestId"])
    probes = {}
    for key in ("approve", "insert", "retry"):
        query = child if key == "retry" else case["concurrent"]["replies"][key]["requestId"]
        match = approval if key == "retry" else query == winner["requestId"]
        probes[key] = dict(path="/api/campus/history?kind=log&q=" + query,
                           total=int(match), rows=[audit] if match else [])
    equal(case["searches"], probes)
    hit = dict(requestId=winner["requestId"], actor="ADMIN · adm_01", sessionIds=saved,
               action="批准补课" if approval else "直接排课", sessionType="CLASS")
    if approval:
        hit["applicationId"] = child
    keys = {"creationSession:" + sid: True for sid in saved}
    keys.update({"creationSession:" + child: False, "creationSession:class_01": False,
                 "creationApplication:" + child: approval, "creationApplication:" + parent: False,
                 "creationApplication:" + min(saved): False})
    assert set(keys) == set(case["exact"])
    for key, present in keys.items():
        rows = case["exact"][key]["rows"]
        if not present:
            equal(rows, [])
            continue
        row, = rows
        record = dict(row)
        created = datetime.fromisoformat(record.pop("createdAt"))
        # This archive was captured on a school clock at UTC+08:00.
        assert created.utcoffset() == timedelta(hours=8)
        assert created.replace(tzinfo=None) == datetime.fromisoformat(appended(before["audit"], after["audit"])[0][-1])
        if record.get("applicationId") is None:
            record.pop("applicationId", None)
        equal(record, hit)
    equal(case["rosters"], {row[0]: STUDENTS if approval else STUDENTS[:4] for row in changed})
    requests = {r[0]:r for r in before["requests"]}
    if approval:
        requests[child] = [child, "APPROVED", 2, NOTE, prepared[child][4], True, True, False]
    equal(after["requests"], sorted(requests.values()))
    extra = appended(before["notices"], after["notices"])
    notices = [["decision-"+child+"-1", "TEACHER", TEACHER]] + [
        ["schedule-"+child, "STUDENT", sid] for sid in STUDENTS]
    equal(sorted(r[1:] for r in extra), sorted(notices) if approval else [])


def check_recovery(record, data):
    equal(record["mysql"], data["mysql"])
    first, second = record["serverIdSha256"]
    assert first != second and all(re.fullmatch("[0-9a-f]{64}", v) for v in [first, second])
    assert type(record["importNs"]) is int and record["importNs"] > 0
    source = record["source"]
    equal(source, record["restored"])
    assert all(re.fullmatch("[0-9a-f]{64}", source[k]) for k in ("schemaSha256", "rowsSha256"))
    state = data["afterJvm"]
    equal(source["stateSha256"], sha256(json.dumps(state, sort_keys=True).encode()).hexdigest())
    counts = source["rowCounts"]
    assert all(type(x) is int and x >= 0 for x in counts.values())
    tables = set("""academic_entry academic_lottery academic_policy academic_request account_recovery auth_attempt
auth_session campus_admin campus_attendance campus_attendance_change campus_hold campus_leave_archive
schedule_log_ref campus_log campus_mutex campus_notice campus_offering campus_program campus_room campus_session
campus_term campus_transfer campus_waitlist course course_group course_member grade_audit_event
grade_feedback id_seq learning_signal lesson_followup lesson_page lesson_reflection lesson_study
lesson_work result_change result_component result_required result_review result_scheme
result_transcript roster_event school_class score scoresheet student teacher""".split())
    assert set(counts) == tables
    for key, table in dict(sessions="campus_session", requests="academic_request", members="course_member",
                           audit="campus_log", refs="schedule_log_ref", notices="campus_notice", rosterEvents="roster_event",
                           attendance="campus_attendance").items():
        equal(counts[table], len(state[key]))
    print("RESTORED", len(counts), "tables,", sum(counts.values()), "rows, import",
          round(record["importNs"] / 1e6, 1), "ms")


def verify(data):
    assert data["collector"] == sha256((HERE/"collect.py").read_bytes()).hexdigest()
    assert data["jarSha256"] == "6a929f1edda173882f1e6c8337b3ddaa9f79a53058c124e8c304ac273839d9ae"
    assert data["fixtureSha256"] == "b06f13f79cc093cb0a81699c0f7e8a9fd4a133685703db421732bdbfd5f9e9e2"
    assert datetime.fromisoformat(data["startedUtc"]) < datetime.fromisoformat(data["finishedUtc"])
    assert data["mysql"] == "8.4.11 Win64" and data["separateOfficeSessions"] is True
    equal(data["humanAttempts"], 0)
    equal(data["detailsLimit"], 4096)
    rejected = list(check_rollbacks(data["rollbacks"], data["cases"][0]["before"]))
    successful = []
    previous = {}
    for index, (first_day, case) in enumerate(zip(DAYS, data["cases"], strict=True)):
        equal(case["days"], [(date.fromisoformat(first_day)+timedelta(weeks=i)).isoformat() for i in range(4)])
        approval, overlap = check_attempts(case, index)
        check_change(case, approval, previous)
        replies = case["concurrent"]["replies"]
        winner, loser = case["concurrent"]["order"]
        successful.extend([case["setup"]["requestId"], generated(replies[winner]["requestId"])])
        rejected.append(generated(replies[loser]["requestId"]))
        previous = case["after"]["db"]
        print(first_day, "approve" if approval else "insert", round(overlap, 1), "ms", len(case["rosters"]), "added")
    equal(previous, data["afterJvm"])
    check_recovery(data["recovery"], data)
    assert len(set(successful + rejected)) == len(successful) + len(rejected) == 14
    equal(sorted(event[0] for event in previous["audit"]), sorted(successful))
    print("PASS 4 setup logs, 4 race winner logs, 4 conflicts, 2 rollbacks, 10 race sessions, 18 notices")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Remove -O")
    source = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE/"result.json"
    verify(parse(source.read_text("utf8")))
