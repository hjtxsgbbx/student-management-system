"""Seed a disposable H2 instance and read its actual timetable before opening Edge."""
from dataclasses import dataclass
from datetime import date, timedelta
from hashlib import sha256

from enterprise_ui_test import TEACHER

ADMIN = ("admin01", TEACHER[1])
NAME = "分周实验"
TARGET = "2097-05-11"
DECOY = "2097-12-24"
INVALID = "2097-02-29"
COURSE = f"{NAME} {DECOY} {INVALID}"
ROOM = f"明德楼 302 {TARGET}"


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
    approved: list[str] | None

    def evidence(self):
        return dict(code=self.code, course=digest(self.course), dates=self.dates, approvedDates=self.approved,
                    application=digest(self.app), approval=digest(self.request),
                    timetable=list(map(digest, self.scheduled)))


def arrange(client, base, legacy):
    def send(path, data=None, token="", method="POST"):
        headers = {"Authorization": "Bearer " + token} if token else {}
        response = client.fetch(base + "/api/" + path, method=method, headers=headers, data=data)
        assert response.status == 200
        return response.json(), response.headers["x-request-id"]

    def login(account):
        return send("auth/login", dict(loginName=account[0], password=account[1]))[0]["token"]

    admin, teacher = login(ADMIN), login(TEACHER)
    term = send("campus/terms", dict(title="审批回查实测", start="2097-01-01", end="2097-12-31"), admin)[0]["termId"]
    courses = {}
    for code in ("LOOK-28A", "LOOK-28B"):
        courses[code] = send("campus/offerings", dict(termId=term, code=code, name=COURSE,
                             teacherId="t_01", credits=2, capacity=12), admin)[0]["courseId"]
    send("academic/policies", dict(termId=term, classId="", version=0, creditLimit=None,
                                  allowConflict=False, requireApproval=True), admin, "PUT")
    board = send("schedule", token=teacher, method="GET")[0]
    openings = {c["courseId"]: c for c in board["courses"]}

    def submit(label, first, action="APPROVE", single=False):
        code = "LOOK-28B" if single else "LOOK-28A"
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
        _, request = send("academic/requests/" + result["id"] + "/decision",
                          dict(action=action, version=1, note="实测复核"), admin)
        dates = [(date.fromisoformat(first) + timedelta(weeks=i)).isoformat() for i in range(weeks)]
        return Case(label, code, course, dates, result["id"], request, [], None)

    march = submit("三月跨页", "2097-03-02")
    for i in range(1, 22):
        submit(f"驳回样例{i}", f"2097-01-{i:02d}", "REJECT")
    april = submit("四月单周", "2097-04-06", single=True)
    may = submit("五月第二条", "2097-05-04")
    june = submit("六月首条", "2097-06-01")
    submit("待审草稿", "2097-08-05", None)

    for idx, expected, count in ((1, [june, may, april], 25), (2, [march], 1)):
        report = send("academic?page=" + str(idx), token=admin, method="GET")[0]
        assert len(report["requests"]) == count
        rows = [r for r in report["requests"] if r["status"] == "APPROVED"]
        if idx == 1:
            assert report["requests"][0]["status"] == "OFFICE"
            assert sum(r["status"] == "REJECTED" for r in report["requests"]) == 21
        assert all("approvedDates" not in r for r in report["requests"] if r["status"] != "APPROVED")
        for row, case in zip(rows, expected, strict=True):
            assert row["request_id"] == case.app and row["course_id"] == case.course and row["kind"] == "EXTRA"
            assert COURSE in row["summary"] and (ROOM in row["summary"]) == (case is not april)
            if len(case.dates) > 1:
                assert [s["date"] for s in row["weeklySlots"]] == case.dates
            if legacy:
                assert "approvedDates" not in row
            else:
                case.approved = row["approvedDates"]
                assert case.approved == case.dates
                assert row["courseName"] == COURSE and case.code in (row.get("subjectCode"), row.get("sectionCode"))
    assert TARGET == may.dates[1]
    cases = june, may, april, march
    board = send("schedule", token=admin, method="GET")[0]
    slots = [s for s in board["sessions"] if s["courseId"] in courses.values()]
    per_day = {(s["courseId"], s["date"]): s["sessionId"] for s in slots}
    assert len(per_day) == len(slots) == len(set(per_day.values())) == 10
    for case in cases:
        case.scheduled = [per_day[case.course, day] for day in case.dates]
    return cases
