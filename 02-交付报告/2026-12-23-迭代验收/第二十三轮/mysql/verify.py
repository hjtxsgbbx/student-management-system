"""Offline validation of interleaved MySQL writes. Python 3.10+."""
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
    equal(case["inputs"], dict(
        approve=["/api/academic/requests/" + case["retry"] + "/decision", dict(action="APPROVE", version=1, note=NOTE)],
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
    assert db["attendance"] == db["audit"] == db["rosterEvents"] == []
    for course, ids in ((CLASS, STUDENTS), (OTHER, STUDENTS[:4])):
        equal([sid for cid, sid in db["members"] if cid == course], ids)
    visible = []
    for sid, cid, day, start, end, room, kind, version, taken in db["sessions"]:
        assert start.endswith(".000000") and end.endswith(".000000")
        equal([version, taken], [1, 0])
        visible.append([sid, cid, day, start[:8], end[:8], room, kind, 1, False])
    equal(state["visible"], {role: visible for role in ("approve", "teacher", "student")})
    applications = []
    for key, status, version, note, raw, reviewed, decided, pending in db["requests"]:
        proposal = parse(raw)
        slots = [dict(roomName="明德楼 302", roomId="rm_a", start=clock(t), end=clock(t+90),
                      date=(date.fromisoformat(proposal["firstDate"]) + timedelta(weeks=i)).isoformat())
                 for i, t in enumerate(proposal["weeklyStarts"])]
        applications.append([key, status, version, note, proposal.get("retryOf"), slots])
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


def check_change(case, approval, previous):
    before, after = case["before"]["db"], case["after"]["db"]
    equal(before["members"], after["members"])
    check_views(case["before"])
    check_views(case["after"])
    parent, child = generated(case["parent"]), generated(case["retry"])
    assert parent != child
    days = case["days"]
    blocks = [(1,630,990), (2,540,630), (2,720,990), (3,360,840), (4,360,900)]
    if previous:
        fixed = previous["sessions"]
        equal(previous["members"], before["members"])
    else:
        fixed = [[sid, cid, day, t+":00.000000", u+":00.000000", room, kind, 1, 0]
                 for sid, cid, day, t, u, room, kind in [
                     ("class_01", CLASS, "2037-12-14", "09:00", "10:30", "rm_a", "CLASS"),
                     ("class_02", OTHER, "2037-12-15", "14:00", "15:30", "rm_b", "CLASS"),
                     ("exam_01", CLASS, "2038-01-08", "09:00", "11:00", "rm_a", "EXAM")]]
    compare_slots(appended(fixed, before["sessions"]), [(OTHER,days[i-1],t,u) for i,t,u in blocks])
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
    compare_slots(changed, expected)
    equal(case["rosters"], {row[0]: STUDENTS if approval else STUDENTS[:4] for row in changed})
    requests = {r[0]:r for r in before["requests"]}
    if approval:
        requests[child] = [child, "APPROVED", 2, NOTE, prepared[child][4], True, True, False]
    equal(after["requests"], sorted(requests.values()))
    extra = appended(before["notices"], after["notices"])
    notices = [["decision-"+child+"-1", "TEACHER", TEACHER]] + [
        ["schedule-"+child, "STUDENT", sid] for sid in STUDENTS]
    equal(sorted(r[1:] for r in extra), sorted(notices) if approval else [])


def verify(data):
    assert data["collector"] == sha256((HERE/"collect.py").read_bytes()).hexdigest()
    assert data["jarSha256"] == "75e65befe0f61a143cf919c2ff8f826281807d01d11e61069ed3b98db3b929db"
    assert data["fixtureSha256"] == "b06f13f79cc093cb0a81699c0f7e8a9fd4a133685703db421732bdbfd5f9e9e2"
    assert datetime.fromisoformat(data["startedUtc"]) < datetime.fromisoformat(data["finishedUtc"])
    assert data["mysql"] == "8.4.11 Win64" and data["separateOfficeSessions"] is True
    equal(data["humanAttempts"], 0)
    previous = {}
    for index, (first_day, case) in enumerate(zip(DAYS, data["cases"], strict=True)):
        equal(case["days"], [(date.fromisoformat(first_day)+timedelta(weeks=i)).isoformat() for i in range(4)])
        approval, overlap = check_attempts(case, index)
        check_change(case, approval, previous)
        previous = case["after"]["db"]
        print(first_day, "approve" if approval else "insert", round(overlap, 1), "ms", len(case["rosters"]), "added")
    equal(previous, data["afterJvm"])
    print("PASS 4 MySQL races, 8 blocked writers, 4 conflicts, 10 sessions, 18 notices, no partial saves")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Remove -O")
    source = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE/"result.json"
    verify(parse(source.read_text("utf8")))

