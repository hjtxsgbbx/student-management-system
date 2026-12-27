"""Build two pages of synthetic approval history on an isolated H2 server."""
from dataclasses import dataclass
from datetime import date, timedelta
from enterprise_ui_test import TEACHER

ADMIN = ("admin01", TEACHER[1])
NAME = "分周实验"
TARGET = "2097-05-11"


@dataclass(frozen=True)
class Case:
    label: str
    dates: list
    app: str
    request: str


def arrange(client, base):
    def send(path, data=None, token="", method="POST"):
        headers = {"Authorization": "Bearer " + token} if token else {}
        response = client.fetch(base + "/api/" + path, method=method, headers=headers, data=data)
        assert response.status == 200, (method, path.split("/")[0], response.status)
        return response.json(), response.headers["x-request-id"]

    def login(account):
        return send("auth/login", dict(loginName=account[0], password=account[1]))[0]["token"]

    staff, teacher = login(ADMIN), login(TEACHER)
    term = send("campus/terms", dict(title="审批回查实测", start="2097-01-01", end="2097-12-31"), staff)[0]["termId"]
    course = send("campus/offerings", dict(termId=term, code="LOOK-27", name=NAME,
                  teacherId="t_01", credits=2, capacity=12), staff)[0]["courseId"]
    send("academic/policies", dict(termId=term, classId="", version=0, creditLimit=None,
                                  allowConflict=False, requireApproval=True), staff, "PUT")
    board = send("schedule", token=teacher, method="GET")[0]
    opening = next(c for c in board["courses"] if c["courseId"] == course)

    def submit(label, first, action):
        slot = dict(courseId=course, roomId="rm_a", date=first, start="10:30", end="12:00")
        app = dict(kind="EXTRA", courseId=course, slot=slot, expectedRevision=opening["revision"],
                   expectedCode=opening["code"], reason=label)
        if action == "APPROVE":
            app.update(weeklyStarts=[630, 450, 540])
        result = send("academic/requests", app, teacher)[0]
        if action is None:
            return
        _, request = send("academic/requests/" + result["id"] + "/decision",
                          dict(action=action, version=1, note="实测复核"), staff)
        dates = [(date.fromisoformat(first)+timedelta(weeks=i)).isoformat() for i in range(3)]
        return Case(label, dates, result["id"], request)

    third = submit("三月跨页样例", "2097-03-02", "APPROVE")
    for i in range(1, 23):
        submit(f"驳回样例{i}", f"2097-01-{i:02d}", "REJECT")
    second = submit("五月第二条样例", "2097-05-04", "APPROVE")
    first = submit("六月首条样例", "2097-06-01", "APPROVE")
    submit("待审意见草稿样例", "2097-08-05", None)
    for idx, expected, count in ((1, [first, second], 25), (2, [third], 1)):
        report = send("academic?page=" + str(idx), token=staff, method="GET")[0]
        assert len(report["requests"]) == count
        approved = [r for r in report["requests"] if r["status"] == "APPROVED"]
        assert [r["request_id"] for r in approved] == [c.app for c in expected]
        assert [[slot["date"] for slot in r["weeklySlots"]] for r in approved] == [c.dates for c in expected]
    assert TARGET == second.dates[1]
    return first, second, third
