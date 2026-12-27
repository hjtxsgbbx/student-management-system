"""Build isolated fixtures over the HTTP API. Keep the pre-cancellation timetable."""
from dataclasses import dataclass
from datetime import date, timedelta
from hashlib import sha256
from urllib.parse import urlencode

from enterprise_ui_test import STUDENT, TEACHER

ADMIN = ("admin01", TEACHER[1])
TARGET = "2097-05-11"
ROOM = f"明德楼 302 {TARGET}"
INVALID = "2097-02-29"
SAME = "分周实验"
OLD = "2097-12-24"
NEW = "春季研讨"
NAMES = {"LOOK-29A": f"{SAME} {INVALID}", "LOOK-29B": f"{SAME} {INVALID}", "LOOK-29C": OLD}
FIELDS = {"approvedDates", "courseName", "submittedCourseName", "subjectCode", "sectionCode", "submittedSubjectCode"}


def digest(value):
    return sha256(value.encode("utf-8")).hexdigest()


@dataclass
class Case:
    label: str
    code: str
    course: str
    dates: list[str]
    app: str
    request: str
    scheduled: list[str]
    row: dict | None = None

    def check(self, row, legacy, *, search=False):
        assert row["request_id"] == self.app and row["course_id"] == self.course
        assert row["kind"] == "EXTRA" and row["status"] == "APPROVED"
        assert row["approvedDates"] == self.dates
        assert row["subjectCode"] == row["sectionCode"] == self.code
        old = NAMES[self.code]
        assert old in row["summary"] and row["courseName"] == (NEW if old == OLD else old)
        assert row.get("submittedCourseName") == (None if legacy else old)
        assert (ROOM in row["summary"]) == (len(self.dates) > 1)
        assert row.get("submittedSubjectCode") == (None if legacy else self.code)
        if search:
            assert not {"reason", "actor_id", "actor_name", "proposed_slot", "decision", "weeklySlots"}.intersection(row)
            return
        assert row["reason"] == self.label
        if len(self.dates) > 1:
            assert [s["date"] for s in row["weeklySlots"]] == self.dates

    def evidence(self):
        return dict(code=self.code, course=digest(self.course), submitted=NAMES[self.code],
                    current=self.row["courseName"], submittedField=self.row.get("submittedCourseName"),
                    approvedDates=self.row["approvedDates"], application=digest(self.app),
                    approval=digest(self.request), timetable=list(map(digest, self.scheduled)))


def arrange(client, base, legacy):
    def send(path, data=None, token="", method="POST", expect=200):
        headers = {"Authorization": "Bearer " + token} if token else {}
        response = client.fetch(base + "/api/" + path, method=method, headers=headers, data=data)
        assert response.status == expect
        if expect != 200:
            assert "requests" not in response.json() and "rows" not in response.json()
            return response.status
        return response.json(), response.headers["x-request-id"]

    def login(account):
        return send("auth/login", dict(loginName=account[0], password=account[1]))[0]["token"]

    admin, teacher, student = map(login, (ADMIN, TEACHER, STUDENT))
    term = send("campus/terms", dict(title="审批回查实测", start="2097-01-01", end="2097-12-31"), admin)[0]["termId"]
    courses = {}
    for code, name in NAMES.items():
        courses[code] = send("campus/offerings", dict(termId=term, code=code, name=name,
                             teacherId="t_01", credits=2, capacity=12), admin)[0]["courseId"]
    send("academic/policies", dict(termId=term, classId="", version=0, creditLimit=None,
                                  allowConflict=False, requireApproval=True), admin, "PUT")
    board = send("schedule", token=teacher, method="GET")[0]
    openings = {c["courseId"]: c for c in board["courses"]}

    def decide(app, action):
        return send("academic/requests/" + app + "/decision", dict(action=action, version=1, note="实测复核"), admin)[1]

    def submit(label, first, code="LOOK-29A", action="APPROVE", *, single=False):
        course = courses[code]
        slot = dict(courseId=course, roomId="rm_b" if single else "rm_a", date=first, start="10:30", end="12:00")
        app = dict(kind="EXTRA", courseId=course, slot=slot, expectedRevision=openings[course]["revision"],
                   expectedCode=code, reason=label)
        weeks = 3 if action == "APPROVE" and not single else 1
        if weeks > 1:
            app.update(weeklyStarts=[630, 450, 540])
        result = send("academic/requests", app, teacher)[0]
        if action is None:
            return
        request = decide(result["id"], action)
        dates = [(date.fromisoformat(first) + timedelta(weeks=i)).isoformat() for i in range(weeks)]
        return Case(label, code, course, dates, result["id"], request, [])

    march = submit("三月跨页", "2097-03-02")
    for i in range(1, 21):
        submit(f"驳回样例{i}", f"2097-01-{i:02d}", action="REJECT")
    april = submit("四月单周", "2097-04-06", "LOOK-29C", single=True)
    may = submit("五月第二条", "2097-05-04")
    june = submit("六月首条", "2097-06-01", "LOOK-29B")
    submit("待审草稿", "2097-08-05", action=None)
    cases = june, may, april, march

    def timetable():
        board = send("schedule", token=admin, method="GET")[0]
        return [s for s in board["sessions"] if s["courseId"] in courses.values()]

    slots = timetable()
    per_day = {(s["courseId"], s["date"]): s["sessionId"] for s in slots}
    assert len(per_day) == len(slots) == len(set(per_day.values())) == 10
    for case in cases:
        case.scheduled = [per_day[case.course, day] for day in case.dates]

    # An empty offering can only be renamed after all its sessions have been cancelled.
    course = april.course
    assert openings[course]["enrolled"] == 0 and openings[course]["name"] == OLD
    edit = dict(expectedTeacherId="t_01", name=NEW, code=april.code, revision=openings[course]["revision"])
    refused = send("campus/offerings/" + course, edit, admin, "PUT", 409)
    [lesson] = [s for s in slots if s["courseId"] == course]
    cancel = send("academic/requests", dict(kind="CANCEL", sessionId=lesson["sessionId"],
                  sessionVersion=lesson["version"], reason="单周课停课"), teacher)[0]["id"]
    decided = decide(cancel, "APPROVE")
    remaining = timetable()
    assert len(remaining) == 9
    assert {s["sessionId"] for s in remaining} == set(per_day.values()) - set(april.scheduled)
    renamed, edited = send("campus/offerings/" + course, edit, admin, "PUT")
    assert renamed["revision"] == edit["revision"] + 1
    change = dict(before=refused, cancellation=digest(cancel), approval=digest(decided), edit=digest(edited),
                  removed=digest(lesson["sessionId"]), revision=[edit["revision"], renamed["revision"]],
                  remaining=sorted(digest(s["sessionId"]) for s in remaining))

    for idx, expected, count in ((1, [june, may, april], 25), (2, [march], 1)):
        report = send("academic?page=" + str(idx), token=admin, method="GET")[0]
        assert len(report["requests"]) == count and report["page"]["total"] == 26
        rows = []
        for r in report["requests"]:
            if r["status"] == "APPROVED" and r["kind"] == "EXTRA":
                rows.append(r)
            else:
                assert not FIELDS.intersection(r)
        if idx == 1:
            assert report["requests"][0]["status"] == "OFFICE"
            assert sum(r["status"] == "REJECTED" for r in report["requests"]) == 20
            assert [r["request_id"] for r in report["requests"] if r["kind"] == "CANCEL"
                    and r["status"] == "APPROVED"] == [cancel]
        for row, case in zip(rows, expected, strict=True):
            case.check(row, legacy)
            case.row = row

    checks = {}
    for who, token in (("teacher", teacher), ("student", student)):
        report = send("academic?page=2", token=token, method="GET")[0]
        assert [r["request_id"] for r in report["requests"]] == ([march.app] if who == "teacher" else [])
        assert all(not FIELDS.intersection(r) for r in report["requests"])
        checks[who + "Page2"] = len(report["requests"])
        checks[who + "History"] = send("campus/history?kind=creationApplication&q=" + march.app,
                                      token=token, method="GET", expect=403)
        if not legacy:
            checks[who + "Search"] = send("academic?approvedQuery=" + march.dates[1], token=token, method="GET", expect=403)
    if not legacy:
        for label, term in (("empty", ""), ("hash", "#"), ("invalid", INVALID), ("digits", "20970229"),
                            ("long", "a" * 121), ("mixed", TARGET)):
            query = dict(approvedQuery=term)
            if label == "mixed":
                query.update(requestId=march.app)
            checks[label] = send("academic?" + urlencode(query), token=admin, method="GET", expect=400)

    def extend_results():
        # Added only after both viewport checks to leave the original 26 applications untouched.
        nonlocal admin, teacher
        admin, teacher = login(ADMIN), login(TEACHER)
        extra = [submit(f"九月{i:02d}", f"2097-09-{i:02d}", single=True) for i in range(1, 24)]
        extra.reverse()
        first = send("academic?page=1", token=admin, method="GET")[0]
        assert first["page"]["total"] == 49 and len(first["requests"]) == 25
        schedule = timetable()
        assert len(schedule) == 32
        for case, row in zip(extra, first["requests"][1:24], strict=True):
            case.check(row, False)
            case.row = row
            case.scheduled = [s["sessionId"] for s in schedule if s["courseId"] == case.course
                              and s["date"] in case.dates]
            assert len(case.scheduled) == 1
        return extra

    return cases, change, checks, extend_results
