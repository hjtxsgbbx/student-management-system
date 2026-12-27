"""Synthetic setup and expected results. No lookup request is sent here."""
from dataclasses import dataclass
from datetime import date, timedelta

from enterprise_ui_test import TEACHER

ADMIN = ("admin01", TEACHER[1])
APPROVAL = "分三周补课"
DIRECT = "教学实践"
EXAM = "期末考核"
EXTRA = "分周实验"
LEGACY = "JavaWeb 应用开发"
DATES = [(date(2097, 2, 1) + timedelta(days=n)).isoformat() for n in range(100)]
DAYS = ["2097-10-04", "2097-10-11", "2097-10-18"]


@dataclass(frozen=True)
class Case:
    key: str
    section: str
    course: str
    day: str
    sessions: tuple
    index: int
    request: str
    application: str = ""


def arrange(client, base):
    def send(path, body=None, token="", method="POST"):
        headers = {"Authorization": "Bearer " + token} if token else {}
        response = client.fetch(base + "/api/" + path, method=method, headers=headers, data=body)
        assert response.status == 200
        return response.json(), response.headers["x-request-id"]

    def sign_in(account):
        user, _ = send("auth/login", dict(loginName=account[0], password=account[1]))
        return user["token"]

    staff = sign_in(ADMIN)
    teacher = sign_in(TEACHER)
    term = send("campus/terms", dict(title="教学排课实测", start="2097-01-01", end="2097-12-31"), staff)[0]["termId"]

    def offering(code, name):
        data = dict(termId=term, code=code, name=name, teacherId="t_01", credits=2, capacity=12)
        return send("campus/offerings", data, staff)[0]["courseId"]

    def slot(course, day):
        return dict(courseId=course, roomId="rm_a", date=day, start="10:30", end="12:00")

    course = offering("TR-01", DIRECT)
    exam = offering("TR-02", EXAM)
    extra = offering("TR-03", EXTRA)
    direct, batch_id = send("schedule/sessions", dict(kind="CLASS", rows=[slot(course, d) for d in DATES]), staff)
    exam_day = "2097-09-23"
    finals, exam_id = send("schedule/sessions", dict(kind="EXAM", rows=[slot(exam, exam_day)]), staff)
    send("academic/policies", dict(termId=term, classId="", version=0, creditLimit=None,
                                   allowConflict=False, requireApproval=True), staff, "PUT")
    board, _ = send("schedule", token=teacher, method="GET")
    opening = next(c for c in board["courses"] if c["courseId"] == extra)
    application = dict(kind="EXTRA", courseId=extra, slot=slot(extra, DAYS[0]), weeklyStarts=[630, 450, 540],
                       expectedRevision=opening["revision"], expectedCode=opening["code"], reason=APPROVAL)
    submitted, _ = send("academic/requests", application, teacher)
    app_id = submitted["id"]
    _, decision_id = send("academic/requests/" + app_id + "/decision",
                          dict(action="APPROVE", version=1, note="已核对三周安排"), staff)
    board, _ = send("schedule", token=staff, method="GET")
    live = {(s["courseId"], s["date"]): s["sessionId"] for s in board["sessions"]}
    batch = tuple(live[course, d] for d in DATES)
    extras = tuple(live[extra, d] for d in DAYS)
    assert list(batch) == direct["saved"] and len(set(batch)) == 100
    assert finals["saved"] == [live[exam, exam_day]] and len(set(extras)) == 3
    return [
        Case("last", "timetable", DIRECT, DATES[-1], batch, 100, batch_id),
        Case("extra", "timetable", EXTRA, DAYS[1], extras, 2, decision_id, app_id),
        Case("legacy", "timetable", LEGACY, "2026-12-14", (live["crs_01", "2026-12-14"],), 1, ""),
        Case("exam", "exams", EXAM, exam_day, tuple(finals["saved"]), 1, exam_id),
        Case("approval", "requests", EXTRA, DAYS[0], extras, 0, decision_id, app_id),
    ]
