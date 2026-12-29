"""Exercise the packaged Spring routes over loopback on a disposable teaching database."""
import argparse
from datetime import datetime, timezone
import hashlib
from itertools import combinations, product
import json
import os
from pathlib import Path
import re
from urllib import parse
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from local_test_server import assert_runtime_fixture_free, fixture_args, server_env, test_server


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def discover(mappings):
    routes = {}
    identities = {}
    for context in mappings["contexts"].values():
        for servlet in context["mappings"]["dispatcherServlets"].values():
            for item in servlet:
                details = item.get("details", {})
                handler = details.get("handlerMethod", {})
                name = handler.get("className", "")
                if not name.startswith("com.example.sms."):
                    continue
                mapping = details["requestMappingConditions"]
                if not mapping["methods"] or not mapping["patterns"]:
                    raise ValueError(f"Unbounded controller mapping in {name}")
                for pattern in mapping["patterns"]:
                    for method in mapping["methods"]:
                        key = method, pattern
                        identity = name, handler["name"], handler.get("descriptor")
                        if key in identities and identities[key] != identity:
                            raise ValueError(f"Different handlers share {method} {pattern}")
                        identities[key] = identity
                        routes[key] = name.rsplit(".", 1)[1] + "#" + handler["name"]
    if not routes:
        raise ValueError("No application routes found")
    return routes


class Audit:
    def __init__(self, base):
        self.base = base
        self.http = build_opener(ProxyHandler({}), NoRedirect())
        with self.http.open(base + "/actuator/mappings", timeout=30) as response:
            self.routes = discover(json.load(response))
        self.passed = {}
        self.pending = {}
        self.scenario = ""

    def run(self, name, scenario):
        self.scenario = name
        self.pending = {}
        scenario(self)
        # Only credit calls after all business assertions, including read-backs, succeed.
        self.passed.update(self.pending)
        print(f"{name} 通过，累计 {len(self.passed)}/{len(self.routes)}")

    def call(self, method, path, token=None, body=None, expected=200):
        path = "/api" + path
        url = path.split("?")[0]
        matches = [(m, p) for m, p in self.routes if m == method and re.fullmatch(
            "[^/]+".join(map(re.escape, re.split(r"\{[^}]+\}", p))), url)]
        if len(matches) != 1:
            raise ValueError(f"Ambiguous or missing mapping in {self.scenario}: {matches}")
        key = matches[0]
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = "Bearer " + token
        data = None if body is None else json.dumps(body).encode()
        req = Request(self.base + path, data=data, headers=headers, method=method)
        try:
            response = self.http.open(req, timeout=40)
        except HTTPError as error:
            response = error
        with response:
            if response.status != expected:
                raise AssertionError(f"{self.scenario} {method} {key[1]} HTTP {response.status}, expected {expected}")
            if expected >= 400:
                error = json.load(response)
                if (not isinstance(error, dict) or error.get("code") != expected
                        or not error.get("error") or "data" in error):
                    raise AssertionError(f"Invalid rejection on {method} {key[1]}")
                return error
            if response.headers.get_content_type() == "text/csv":
                result = response.read().decode("utf-8-sig")
            else:
                result = json.load(response)
            if not result or isinstance(result, dict) and result.get("error"):
                raise AssertionError(f"Invalid result on {method} {key[1]}")
            self.pending[key] = (response.status, self.scenario)
            return result

    def login(self, name, password="123456"):
        return self.call("POST", "/auth/login", body={"loginName": name, "password": password})["token"]


def identity(a):
    call = a.call
    assert call("GET", "/auth/options")["selfRegistrationEnabled"]
    password, replacement = "abc123456789XYZ", "new-student-test-27"
    account = call("POST", "/auth/register", body={"name": "龚悦", "sno": "2026010408", "password": password})
    assert account["user"]["role"] == "STUDENT"
    token = account["token"]
    name = account["user"]["loginName"]
    other = a.login(name, password)
    sessions = call("GET", "/auth/sessions", token)["items"]
    old = next(row["sessionId"] for row in sessions if not row["current"])
    assert call("DELETE", "/auth/sessions/" + old, token)["revoked"]
    call("GET", "/me", other, expected=401)
    a.login(name, password)
    assert call("POST", "/auth/sessions/revoke-others", token)["revokedCount"] == 1
    assert call("PUT", "/auth/password", token, {"currentPassword": password, "newPassword": replacement})["changed"]
    call("GET", "/me", token, expected=401)
    active = a.login(name, replacement)
    assert call("GET", "/me", active)["role"] == "STUDENT"
    receipt = call("POST", "/auth/recovery-code", active, {"currentPassword": replacement})
    new_password = "self-recovery-301-ABC"
    assert call("POST", "/auth/recover", body={"loginName": name, "code": receipt["code"],
                                              "newPassword": new_password})["changed"]
    call("GET", "/me", active, expected=401)
    active = a.login(name, new_password)
    assert call("POST", "/auth/logout", active)["loggedOut"]
    call("GET", "/me", active, expected=401)


def directory(a):
    call, teacher, admin = a.call, a.teacher, a.admin
    staff = call("POST", "/campus/teachers", admin, {"login": "demoOffice", "name": "验收教师", "department": "教研室"})
    assert not call("PUT", "/campus/teachers/" + staff["teacherId"] + "/state", admin, {"enabled": False})["enabled"]
    assert any(t["teacher_id"] == staff["teacherId"] and t["disabled_at"]
               for t in call("GET", "/campus/overview", admin)["staff"])
    group = call("POST", "/classes", teacher, {"name": "验收班"}, 201)["classId"]
    path = "/classes/" + group
    call("PATCH", path, teacher, {"name": "应用验收班"})
    assert any(c["classId"] == group and c["name"] == "应用验收班" for c in call("GET", "/classes", teacher)["items"])
    assert call("PUT", "/campus/programs/" + group, admin,
                {"faculty": "信息学院", "major": "应用开发", "year": 2026})["saved"]
    sid = call("POST", "/student-accounts", teacher,
               {"name": "单人验收", "sno": "2026999901", "classId": group}, 201)["studentId"]
    batch = call("POST", "/student-accounts/import", teacher, {
        "classId": "cls_01", "students": [{"sno": "2026999902", "name": "批量验收"}], "dryRun": False}, 201)
    assert batch["accounts"][0]["sno"] == "2026999902"
    assert call("GET", path + "/students", teacher)["total"] == 1
    call("PATCH", "/students/" + sid + "/class", teacher, {"expectedClassId": group, "classId": "cls_01"})
    assert call("GET", path + "/students", teacher)["total"] == 0
    call("POST", "/campus/students/" + sid + "/transfer", admin,
         {"classId": "cls_02", "expectedClassId": "cls_01", "reason": "核对转班记录"})
    assert any(s["student_id"] == sid and s["class_id"] == "cls_02"
               for s in call("GET", "/campus/directory", admin)["students"])
    history = call("GET", "/campus/history?kind=transfers", admin)
    assert any(row["student_id"] == sid and row["reason"] == "核对转班记录" for row in history["rows"])
    call("GET", "/campus/history", teacher, expected=403)
    call("DELETE", path, teacher, expected=409)
    params = parse.urlencode({"faculty": "信息学院", "major": "应用开发", "year": 2026})
    assert call("DELETE", "/campus/programs/" + group + "?" + params, admin)["removed"]
    assert call("DELETE", path, teacher)["deleted"]
    assert all(c["classId"] != group for c in call("GET", "/classes", teacher)["items"])
    assert call("DELETE", "/students/" + batch["accounts"][0]["studentId"], teacher)["deleted"]


def office_tasks(a):
    call, teacher, admin = a.call, a.teacher, a.admin
    draft = {"rows": [{"code": "LAB-101", "name": "实验一"}, {"code": "LAB-102", "name": "实验二"}]}
    path = "/teacher/courses/batch"
    assert call("POST", path + "/preview", teacher, draft)["errorCount"] == 0
    created = call("POST", path, teacher, draft)["courseIds"]
    assert len(set(created)) == 2
    assert set(created) <= {c["courseId"] for c in call("GET", "/teacher/courses", teacher)["items"]}

    path = "/campus/offerings/batch"
    term = call("POST", "/campus/terms", admin, {"title": "复制验收学期", "start": "2031-01-01", "end": "2031-12-31"})
    sources = call("GET", path + "/sources?termId=term_autumn", admin)["items"]
    ref = next(c for c in sources if c["courseId"] == "crs_03")
    body = {**term, "teacherId": "t_02", "rows": [{"sourceId": ref["courseId"], "revision": ref["revision"]}]}
    assert call("POST", path + "/preview", admin, body)["errorCount"] == 0
    copied = call("POST", path, admin, body)["courseIds"]
    assert len(copied) == 1 and copied[0] != ref["courseId"]
    overview = call("GET", "/campus/overview?termId=" + term["termId"], admin)
    assert overview["total"] == 1 and overview["courses"][0]["course_id"] == copied[0]
    assert overview["courses"][0]["members"] == 0 and overview["courses"][0]["drafts"] == 0

    issue = {"targetRole": "STUDENT", "targetId": "stu_0101", "identifier": "2026010101",
             "identityVerified": True, "currentPassword": "123456"}
    call("POST", "/auth/assisted-recovery", teacher, issue, 403)
    receipt = call("POST", "/auth/assisted-recovery", admin, issue)
    password = "isolated-recovery-2026"
    assert call("POST", "/auth/recover", body={"loginName": "s2026010101", "code": receipt["code"],
                                               "newPassword": password})["changed"]
    call("GET", "/me", a.student, expected=401)
    a.student = a.login("s2026010101", password)
    assert call("GET", "/me", a.student)["role"] == "STUDENT"


def courses(a):
    call, teacher = a.call, a.teacher
    matches = call("POST", "/course-covers/suggest", teacher, {"name": "拉坯与施釉"})["matches"]
    assert matches[0]["motif"] == "clay"
    path = "/teacher/courses"
    course = call("POST", path, teacher, {"code": "TEST-101", "name": "陶艺"}, 201)
    url = path + "/" + course["courseId"]
    call("PUT", url, teacher, {"code": "TEST-102", "name": "陶艺进阶",
                               "expectedCode": "TEST-101", "expectedName": "陶艺"})
    assert any(c["courseId"] == course["courseId"] and c["code"] == "TEST-102"
               for c in call("GET", path, teacher)["items"])
    cover = call("PUT", url + "/cover", teacher, {"coverKey": "v1.tea.music", "coverRevision": 0})
    assert cover["coverRevision"] == 1
    assert any(c["courseId"] == course["courseId"] and c["coverKey"] == "v1.tea.music"
               for c in call("GET", path, teacher)["items"])
    assert call("DELETE", url, teacher)["deleted"]
    assert all(c["courseId"] != course["courseId"] for c in call("GET", path, teacher)["items"])
    members = path + "/crs_04/members"
    sid = "stu_0101"
    assert call("POST", members, teacher, {"studentId": sid})["studentId"] == sid
    assert call("DELETE", members + "/" + sid, teacher)["removed"]
    preview = call("POST", members + ":bulk", teacher, {"classId": "cls_02", "dryRun": True})
    assert preview["toAdd"] > 0 and call("GET", members, teacher)["memberTotal"] == 0
    added = call("POST", members + "/bulk", teacher, {"classId": "cls_02", "dryRun": False, "preview": preview["preview"]})
    assert added["added"] == preview["toAdd"] == call("GET", members, teacher)["memberTotal"]


def results(a):
    call, teacher, student, admin = a.call, a.teacher, a.student, a.admin
    assert call("GET", "/student/me", student)["sno"] == "2026010101"
    path = "/results/transcript/term_autumn"
    assert call("POST", path, student, {})["revision"] == 1
    proposal = {"sheetId": "sh_03a", "version": 5}
    review = call("POST", "/results/reviews", student, dict(proposal, question="请核对实验成绩"))["id"]
    assert call("POST", "/results/reviews/" + review + "/reply", teacher,
                {"reply": "已核对实验成绩"})["status"] == "REPLIED"
    assert any(r["id"] == review and r["reply"] == "已核对实验成绩"
               for r in call("GET", "/results/records", student)["reviews"])
    change = call("POST", "/results/changes", teacher, dict(
        proposal, studentId="stu_0101", kind="CORRECTION", score=82, reason="实验分漏计"))["id"]
    impact = "/results/changes/" + change + "/impact"
    call("GET", impact, teacher, expected=403)
    call("GET", impact, student, expected=403)
    preview = call("GET", impact, admin)
    assert preview["version"] == 5 and preview["changeId"] == change
    assert preview["before"]["earned"] == 0 and preview["after"]["earned"] == 3
    assert preview["before"]["score"] == 42 and preview["after"]["score"] == 82
    assert call("GET", "/results/transcript", student)["progress"]["earned"] == 0
    assert call("POST", "/results/changes/" + change + "/decision", admin,
                {"approve": True, "decision": "已复查原始记录", "preview": preview})["status"] == "APPROVED"
    call("GET", impact, admin, expected=409)
    assert call("GET", path + "/1", student)["courses"][0]["score"] == 42
    assert call("GET", path + "/2", student)["courses"][0]["score"] == 82
    assert call("GET", "/results/transcript", student)["progress"]["earned"] == 3
    inbox = call("GET", "/campus/notices?unreadOnly=true&size=1", student)
    assert inbox["unread"] == inbox["total"] > 0 and len(inbox["notices"]) == 1
    notes = inbox["notices"]
    nid = notes[0]["notice_id"]
    assert call("POST", "/campus/notices/" + nid + "/read", student)["read"]
    assert any(n["notice_id"] == nid and n["seen_at"] for n in call("GET", "/campus/overview", student)["notices"])


def grades(a):
    call, teacher, student = a.call, a.teacher, a.student
    sheet = "/teacher/courses/crs_01/scoresheets/grp_01a"
    row = {"studentId": "stu_0101", "score": 85}
    version = call("GET", sheet, teacher)["version"]
    saved = call("PUT", sheet, teacher, {"version": version, "scores": [row]})
    assert saved["version"] == version + 1
    items = call("GET", "/student/courses", student)["items"]
    assert next(c for c in items if c["courseId"] == "crs_01")["score"] is None
    missing = call("POST", sheet + "/confirm", teacher, expected=400)
    assert missing["error"] == "VALIDATION_FAILED" and missing["fieldErrors"][0]["field"] == "version"
    stale = call("POST", sheet + "/confirm?version=" + str(version), teacher, expected=409)
    assert stale["error"] == "STALE_VERSION"
    assert (stale["yourVersion"], stale["currentVersion"]) == (version, saved["version"])
    draft = call("GET", sheet, teacher)
    assert not draft["locked"] and draft["version"] == saved["version"]
    assert next(c for c in call("GET", "/student/courses", student)["items"]
                if c["courseId"] == "crs_01")["score"] is None
    assert call("POST", sheet + "/confirm?version=" + str(saved["version"]), teacher)["locked"]
    call("PUT", sheet + "/feedback/stu_0101", teacher, {"version": 0, "note": "实验记录完整"})
    items = call("GET", "/student/courses", student)["items"]
    entry = next(c for c in items if c["courseId"] == "crs_01")
    assert entry["score"] == 85 and entry["feedback"] == "实验记录完整"
    assert call("GET", "/teacher/audit?action=FEEDBACK_CHANGED", teacher)["total"] >= 1
    weights = {"version": 2, "weights": {"practice": 40, "routine": 0, "exam": 60}, "rows": [
        {"studentId": "stu_0101", "examState": "REGULAR", "practice": 80, "exam": 90},
        {"studentId": "stu_0102", "examState": "ABSENT"},
        {"studentId": "stu_0103", "examState": "DEFERRED"},
        {"studentId": "stu_0104", "examState": "REGULAR", "practice": 0, "exam": 0}]}
    assert call("PUT", "/results/weights/sh_02a", teacher, weights)["version"] == 3
    sheet = "/teacher/courses/crs_02/scoresheets/grp_02a"
    assert call("POST", sheet + "/confirm?version=3", teacher)["locked"]
    rows = call("GET", sheet, teacher)["scores"]
    assert [r["score"] for r in rows] == [86, None, None, 0]
    assert [r.get("examState") for r in rows] == [None, "ABSENT", "DEFERRED", None]
    assert any(g["sheetId"] == "sh_02a" and g["score"] == 86 for g in call("GET", "/results/weights", student))
    group = next(g for g in call("GET", "/teacher/gradebook", teacher)["groups"] if g["groupId"] == "grp_02a")
    assert group["recorded"] == 4 and group["below60"] == 1 and group["points"] == 86
    csv = call("GET", sheet + "/export", teacher)
    assert len(csv.splitlines()) == 5 and ",,缺考" in csv and ",,缓考" in csv
    deferred = a.login("s2026010103")
    original = call("GET", "/results/transcript", deferred)
    change = call("POST", "/results/changes", teacher, dict(
        sheetId="sh_02a", studentId="stu_0103", version=4, kind="MAKEUP", score=76, reason="等待核对"))
    path = "/results/changes/" + change["id"]
    preview = call("GET", path + "/impact", a.admin)
    assert preview["before"]["status"] == "DEFERRED" and preview["after"]["earned"] == 3
    result = call("POST", path + "/decision", a.admin, {"approve": False, "decision": "依据不全"})
    assert result["status"] == "REJECTED"
    call("GET", path + "/impact", a.admin, expected=409)
    assert call("GET", "/results/transcript", deferred) == original
    assert call("GET", sheet, teacher)["version"] == 4
    assert call("GET", sheet + "/export", teacher) == csv


def enrollment(a):
    call, teacher, student, admin = a.call, a.teacher, a.student, a.admin
    term = call("POST", "/campus/terms", admin,
                {"title": "验收学期", "start": "2020-01-01", "end": "2099-12-31"})
    course = call("POST", "/campus/offerings", admin, dict(
        term, code="EV-001", name="课程验收", teacherId="t_01", credits=2, capacity=1))["courseId"]
    edit = {"code": "EV-001", "name": "课程验收", "expectedTeacherId": "t_01", "revision": 0,
            "addOpensOn": "2020-01-01", "addClosesOn": "2099-06-01", "dropClosesOn": "2099-06-15"}
    assert call("PUT", "/campus/offerings/" + course, admin, edit)["revision"] == 1
    path = "/results/curriculum"
    assert call("POST", path, admin, {"classId": "cls_01", "courseId": course, "expectedRevision": 1, "expectedCode": "EV-001"})["assigned"]
    assert any(r["code"] == "EV-001" for r in call("GET", path, admin)["required"])
    assert call("POST", path + "/remove", admin, {"classId": "cls_01", "code": "EV-001"})["removed"]
    assert all(r["code"] != "EV-001" for r in call("GET", path, admin)["required"])
    other = a.login("s2026010102")
    enroll, wait = "/schedule/enroll/" + course, "/schedule/waitlist/" + course
    call("POST", enroll, student, expected=409)
    enroll += "?expectedRevision=1&expectedTeacherId=t_01&expectedCode=EV-001"
    assert call("POST", enroll, student)["status"] == "ENROLLED"
    assert call("POST", enroll, other)["status"] == "WAITING"
    assert call("POST", wait, teacher)["status"] == "CHECKED"
    assert call("DELETE", wait, other)["status"] == "CANCELLED"
    assert call("POST", enroll, other)["status"] == "WAITING"
    slot = {"courseId": course, "date": "2030-10-10", "roomId": "rm_a", "start": "08:00", "end": "09:00"}
    lesson = call("POST", "/schedule/sessions", teacher, {"kind": "CLASS", "rows": [slot]})["saved"][0]
    attendance = "/schedule/attendance/" + lesson
    roster = call("POST", attendance, student, {"action": "LEAVE", "version": 1, "sessionVersion": 1,
                                                "reason": "off site", "studentId": "stu_0101"})
    assert roster["students"][0]["leaveStatus"] == "PENDING"
    assert call("DELETE", enroll, student)["status"] == "WITHDRAWN"
    members = call("GET", attendance, teacher)["students"]
    assert [line["studentId"] for line in members] == ["stu_0102"] and not members[0].get("leaveStatus")
    assert call("PUT", "/schedule/sessions/" + lesson, teacher, {
        "slot": dict(slot, date="2030-10-11"), "version": 1})["saved"] == [lesson]
    call("GET", attendance, student, expected=403)
    promoted = next(c for c in call("GET", "/schedule/enroll", other)["courses"] if c["courseId"] == course)
    assert promoted["joined"] and promoted["enrolled"] == 1 and promoted["waiting"] == 0
    assert call("POST", "/campus/courses/" + course + "/handoff", admin, {"from": "t_01", "to": "t_02"})["changed"]
    assert any(c["courseId"] == course for c in call("GET", "/teacher/courses", a.login("teacher02"))["items"])
    # A switch must not give away the original seat if a stale catalog showed a vacancy.
    parallel = call("POST", "/campus/offerings", admin, dict(
        term, code="EV-001", name="课程验收", teacherId="t_01", credits=2, capacity=1))["courseId"]
    target = "/schedule/enroll/" + parallel
    change = target + "?replaceCourseId=" + course + "&expectedSourceTeacherId=t_02&expectedTargetTeacherId=t_01"
    assert call("POST", target, student)["status"] == "ENROLLED"
    waiting, tail = a.login("s2026010104"), a.login("s2026010103")
    enroll = "/schedule/enroll/" + course + "?expectedRevision=2&expectedTeacherId=t_02&expectedCode=EV-001"
    assert call("POST", enroll, waiting)["status"] == "WAITING"
    assert call("POST", enroll, tail)["status"] == "WAITING"

    def catalog(user):
        rows = call("GET", "/schedule/enroll?q=EV-001", user)["courses"]
        return {c["courseId"]: c for c in rows}

    def enrolled(user):
        return {key for key, c in catalog(user).items() if c["joined"]}

    call("POST", change, other, expected=409)
    assert enrolled(other) == {course} and not enrolled(waiting)
    assert catalog(other)[parallel]["position"] is None
    assert [catalog(p)[course]["position"] for p in (waiting, tail)] == [1, 2]
    adjust = dict(edit, capacity=2)
    assert call("PUT", "/campus/offerings/" + parallel, admin, adjust)["revision"] == 1
    call("PUT", "/campus/offerings/" + parallel, admin, dict(adjust, capacity=3), 409)
    assert catalog(other)[parallel]["capacity"] == 2
    call("POST", change, other, expected=409)
    now = catalog(other)
    change += ("&expectedTeacherId=t_01&expectedCode=EV-001&expectedRevision=1"
               "&expectedRosterVersion=" + now[parallel]["rosterVersion"]
               + "&expectedSourceRosterVersion=" + now[course]["rosterVersion"])
    assert call("POST", change, other)["status"] == "SWITCHED"
    assert enrolled(other) == enrolled(student) == {parallel} and enrolled(waiting) == {course}
    assert not enrolled(tail) and catalog(tail)[course]["position"] == 1


def compare_slots(a, slot):
    """Independent oracle for the fixture with one blocked period on the second Monday."""
    def clock(value):
        return f"{value // 60:02d}:{value % 60:02d}"

    improved = 0
    checked = 0
    for start, duration in product([0, 420, 510, 540, 645, 1230], [30, 60, 90, 120, 180]):
        query = dict(slot, start=clock(start), end=clock(start + duration))
        plan = a.call("POST", "/schedule/suggestions", a.teacher, {"slot": query, "weeks": 2})
        # Compare sets of actual minutes, independent of the intersection and scoring code in Java.
        busy = set(range(540, 630))
        valid = {}
        for shift in sorted(range(-180, 181, 15), key=lambda n: (abs(n), -n)):
            if start + shift < 0 or start + shift + duration >= 1440:
                continue
            occupied = set(range(start + shift, start + shift + duration))
            if occupied.isdisjoint(busy):
                valid[shift] = occupied
        nearest = list(valid)[:3]

        def cost(selection):
            minutes = set().union(*(valid[s] for s in selection))
            return -len(minutes), sum(abs(s) for s in selection)

        assert plan["availableStarts"] == len(valid)
        # The full original-room timeline includes the rejected starts and their actual weeks.
        offsets = [n for n in range(-180, 181, 15) if 0 <= start + n and start + n + duration < 1440]
        assert [(row["start"][:5], row["end"][:5], row["conflictWeeks"]) for row in plan["roomTimeline"]] == [
            (clock(start + n), clock(start + n + duration), [] if n in valid else [2]) for n in offsets
        ]
        assert plan["conflictWeeks"] == ([] if 0 in valid else [2])
        assert plan["choices"] == plan["sameRoom"]
        assert [c["shiftMinutes"] for c in plan["choices"]] == nearest
        spread = [c["shiftMinutes"] for c in plan["spread"]]
        assert len(set(spread)) == len(spread) == len(nearest)
        for item in plan["spread"]:
            when = start + item["shiftMinutes"]
            assert item["roomId"] == slot["roomId"] and item["start"][:5] == clock(when)
            assert item["end"][:5] == clock(when + duration)
        if len(nearest) < 3:
            assert spread == nearest
        else:
            assert spread[0] == nearest[0]
            optimum = min(cost([nearest[0], *pair]) for pair in combinations(list(valid)[1:], 2))
            assert cost(spread) == optimum, (start, duration, spread)
            improved += optimum[0] < cost(nearest)[0]
        checked += 1
    return checked, improved


def timetable(a):
    call, teacher, student = a.call, a.teacher, a.student
    room = call("POST", "/schedule/rooms", teacher, {"name": "验收教室", "capacity": 48})
    slot = {"courseId": "crs_01", "roomId": room["roomId"], "date": "2026-12-07", "start": "09:00", "end": "10:30"}
    path = "/schedule/sessions"
    call("POST", path, teacher, {"kind": "CLASS", "rows": [slot, dict(slot, date="2026-12-14")]}, 409)
    # Compare the search with independent, write-free validations using the original batch endpoint.
    # Here all conflicts involve the teacher, so switching rooms cannot make an earlier time legal.
    def clock(minutes):
        return f"{minutes // 60:02d}:{minutes % 60:02d}"

    alternatives = []
    offsets = sorted(range(-180, 181, 15), key=lambda n: (abs(n), -n))
    for shift in offsets:
        candidate = dict(slot, start=clock(540 + shift), end=clock(630 + shift))
        preview = call("POST", path, teacher, {"kind": "CLASS", "preview": True,
                       "rows": [candidate, dict(candidate, date="2026-12-14")]})
        assert not preview["saved"]
        if not preview["conflicts"]:
            alternatives.append(shift)
    assert alternatives[:3] == [90, -90, 105]
    plan = call("POST", "/schedule/suggestions", teacher, {"slot": slot, "weeks": 2})
    assert plan["conflictWeeks"] == [2] and plan["availableStarts"] == len(alternatives)
    assert [c["shiftMinutes"] for c in plan["spread"]] == [90, -90, 180]
    choices = plan["choices"]
    assert choices == plan["sameRoom"]
    assert [c["shiftMinutes"] for c in choices] == alternatives[:3]
    a.previews = offsets.index(alternatives[2]) + 1
    a.cases, a.improved = compare_slots(a, slot)
    chosen = dict(slot, **{key: choices[0][key] for key in ("roomId", "start", "end")})
    assert chosen["roomId"] == room["roomId"]
    ids = call("POST", path, teacher, {"kind": "CLASS", "rows": [chosen, dict(chosen, date="2026-12-14")]})["saved"]
    assert len(ids) == 2
    call("PUT", path + "/" + ids[0], teacher, {"version": 1, "slot": dict(chosen, date="2026-12-08")})
    clock = call("GET", "/schedule/clock", teacher)
    assert set(clock) == {"today", "localTime"} and len(clock["today"]) == 10 and ":" in clock["localTime"]
    rows = call("GET", "/schedule", student)["sessions"]
    assert {r["date"] for r in rows if r["sessionId"] in ids} == {"2026-12-08", "2026-12-14"}
    exact = call("GET", "/schedule/enroll?courseId=crs_01", student)
    assert exact["total"] == 1 and [row["courseId"] for row in exact["courses"]] == ["crs_01"]
    wrong_case = call("GET", "/schedule/enroll?courseId=CRS_01", student)
    assert wrong_case["total"] == 0 and not wrong_case["courses"] and not wrong_case["previews"]
    details = call("GET", "/schedule/enroll/crs_01/sessions", student)
    assert {r["date"] for r in details if r["roomName"] == room["name"] and r["kind"] == "CLASS"} == {
        "2026-12-08", "2026-12-14"}
    roster = "/schedule/attendance/" + ids[1]
    call("POST", roster, teacher, {"studentId": "stu_0101", "version": 1, "sessionVersion": 1,
                                   "action": "MARK", "mark": "PRESENT"})
    mine = call("GET", roster, student)["students"]
    assert len(mine) == 1 and mine[0]["mark"] == "PRESENT"


def report(audit, jar_hash, database="临时 H2 教学库"):
    missing = audit.routes.keys() - audit.passed.keys()
    if missing:
        raise AssertionError(f"No successful scenario for {sorted(missing)}")
    lines = [
        "# Java 接口实测",
        "",
        f"- 验证脚本 SHA-256 为 {hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}",
        f"- 被测 JAR SHA-256 为 {jar_hash}",
        f"- 验证时间 {datetime.now(timezone.utc).isoformat(timespec='seconds')}",
        f"- 通过 **{len(audit.passed)} / {len(audit.routes)}** 项。每行对应上述同一构建。",
        f"- 连续两周样例逐一预检了 25 个候选。按相同顺序，第 {audit.previews} 次预检找到第三个可用时间，"
        "一次建议请求按少调时间返回相同的前三项。只比较该样例的请求次数。",
        "- 另核对原教室全部起点的起止时间与冲突周。目标班满员时换班失败，原班名额保留。"
        "教务扩容并拒绝过期提交后，换班成功，原班按序递补。逐个账号重新读取名册。",
        f"- 错开时段实测 {audit.cases} 组，均保留最近可行项且与逐分钟枚举的最佳覆盖及调整量一致。"
        f"其中 {audit.improved} 组比仅按距离排序覆盖更多不同分钟。以上为同一课表下不同起点与时长的教学样例。",
        "- 缺版本和持有旧版本的公布请求分别核对版本字段、业务码与当前版本，拒绝后仍为原草稿，学生重查仍不可见。",
        "- 缓考学生的补考申请被驳回后，学生成绩单、历史版本、学习进度、教师成绩册版本和导出内容均保持原样。",
        "",
        f"在独立 JVM 和{database}上，按 Spring 运行时的应用控制器映射枚举 HTTP 方法和路径。"
        "别名分别验证，同一接口重复调用只计一次。每行列出最后一次成功调用所在的流程。"
        "必须同时通过响应校验和本流程的业务断言。拒绝请求用来验证保护条件，不计为成功。"
        "该比例仅代表接口覆盖，无法替代网页操作、并发、性能或生产验收。",
        "",
        "| 方法 | 路径 | Java 处理方法 | HTTP | 通过的流程 |",
        "|---|---|---|---|---|",
    ]
    for (method, path), handler in sorted(audit.routes.items(), key=lambda pair: pair[0][::-1]):
        status, scenario = audit.passed[method, path]
        lines.append(f"| {method} | {path} | {handler} | {status} | {scenario} |")
    return "\n".join(lines) + "\n"


def academic(a):
    call, admin, student = a.call, a.admin, a.student
    term = call("POST", "/campus/terms", admin,
                {"title": "抽签与学分", "start": "2020-01-01", "end": "2099-12-31"})
    course = call("POST", "/campus/offerings", admin, dict(
        term, code="AC-01", name="艺术通识", teacherId="t_01", credits=2, capacity=1))["courseId"]
    base = "/academic"
    assert call("PUT", base+"/policies", admin, dict(term, creditLimit=2, version=0))["version"] == 1
    req = call("POST", base+"/requests", student,
               dict(term, kind="CREDIT", amount=4, reason="双学位选修"))["id"]
    review = base + "/requests/" + req + "/decision"
    decision = {"action": "APPROVE", "version": 1, "note": "已核对"}
    assert call("POST", review, admin, decision)["status"] == "APPROVED"
    call("POST", review, admin, decision, 409)
    assert any(s["approved"] == 4 for s in call("GET", base, student)["credits"])
    assert call("POST", base+"/lotteries", admin, dict(courseId=course, expectedCode="AC-01",
                expectedTeacherId="t_01", expectedRevision=0, closesOn="2099-01-01"))["status"] == "OPEN"
    lottery = base + "/lotteries/" + course
    other = a.login("s2026010102")
    for u in [student, other]:
        assert call("PUT", lottery+"/entry", u, {"join": True})["status"] == "APPLIED"
    draw = call("POST", lottery+"/draw", admin, {"closeEarly": True})
    assert draw == {"applicants": 2, "admitted": 1, "waiting": 1}
    rows = [l for u in (student, other) for l in call("GET", base, u)["lotteries"] if l["course_id"] == course]
    assert {(r["draw_rank"], r["outcome"]) for r in rows} == {(1, "ENROLLED"), (2, "WAITING")}


def lessons(a):
    call, teacher, student = a.call, a.teacher, a.student
    path = '/lessons/class_01'
    baseline = call('GET', '/live', student)
    material = dict(goal='写出左连接的结果', example='三位学生中有一位没有选课。', prerequisite='表与外键',
                    catchUp='入班前的练习可选做', assignment='写出判断过程', rubric='明确应保留哪张表', dueDays=5,
                    questions=[dict(prompt='学生表在左，如何保留所有学生？', a='内连接', b='左连接',
                                    answer='B', explanation='保留左表的所有学生。'),
                               dict(prompt='保留无人选的课程，谁在左？', a='课程表', b='选课表',
                                    answer='A', explanation='课程表应完整保留。')])
    edit = dict(revision=0, sessionVersion=1, material=material)
    assert call('PUT', path, teacher, dict(edit, action='DRAFT'))['revision'] == 1
    call('GET', path, student, expected=404)
    edit['revision'] = 1
    published = call('PUT', path, teacher, dict(edit, action='PUBLISH'))
    assert published['published'] and published['revision'] == 2
    index = call('GET', '/lessons/course/crs_01', student)
    assert any(row['sessionId'] == 'class_01' and row['published'] for row in index['classes'])
    first = call('GET', path, student)
    assert all(not q.get('answer') and not q.get('explanation') for q in first['material']['questions'])
    keys = ('revision', 'sessionVersion', 'rosterVersion', 'progressVersion')

    def respond(state, action, **data):
        return call('PUT', path + '/study', student, dict({k: state[k] for k in keys}, action=action, **data))

    wrong = respond(first, 'ANSWER', question=1, choice='A')
    assert wrong['material']['questions'][0]['answer'] == 'B'
    assert not wrong['material']['questions'][1].get('answer')
    flagged = respond(wrong, 'FOLD', question=1, folded=True)
    fixed = respond(flagged, 'ANSWER', question=1, choice='B')
    assert fixed['answers'][0] == dict(first='A', last='B', folded=True, tries=2)
    receipt = respond(fixed, 'SUBMIT', text='要完整保留学生表。')
    work = call('GET', path + '/work', teacher)
    assert work['waiting'] == 1 and work['items'][0]['workId'] == receipt['work'][0]['workId']
    review = dict(revision=2, sessionVersion=1, decision='RETURNED', feedback='再写一遍无人选课的例子')
    call('PUT', path + '/work/' + receipt['work'][0]['workId'], teacher, review)
    revised = respond(call('GET', path, student), 'SUBMIT', text='没有选课的学生保留，课程列为空。')
    assert revised['work'][0]['turn'] == 2 and revised['work'][1]['feedback'] == review['feedback']
    history = call('GET', path + '/work/' + revised['work'][0]['workId'], teacher)
    assert [w['turn'] for w in history] == [2, 1] and history[1]['feedback'] == review['feedback']
    check = dict(prompt='没借过书的读者也得在名单里，哪张表放左边？', a='读者表', b='借阅记录表',
                 answer='A', explanation='从全部读者出发。')
    reply = dict(action='REPLY', reply='下节课开头讲左连接', revision=2, sessionVersion=1,
                 followUps=[dict(question=1, days=0, challenge=check)])
    call('PUT', path, teacher, reply)
    ready = call('GET', path, student)
    assert ready['reply'] == reply['reply'] and not ready['reflections'][0]['challenge'].get('answer')
    version = ready['reflections'][0]['version']
    solved = respond(ready, 'REVISIT', question=1, followVersion=version, choice='A')
    smooth = respond(solved, 'SMOOTH', question=1, followVersion=version)
    assert not smooth['answers'][0]['folded'] and smooth['reflections'][0]['smoothedAt']
    entries = call('GET', '/lessons/growth/archive', student)['entries']
    saved = next(x for x in entries if x['sessionId'] == 'class_01')
    assert saved['questions'][0]['smoothedAt'] and len(saved['work']) == 2
    assert call('GET', '/live', student)['lessons'] > baseline['lessons']


def exercise(base):
    audit = Audit(base)
    audit.teacher = audit.login("teacher01")
    audit.admin = audit.login("admin01")
    audit.student = audit.login("s2026010101")
    audit.run("按课次发布、折角、讲解和作业修订", lessons)
    audit.run("注册、会话撤销与改密", identity)
    audit.run("教师停用、建班与转班", directory)
    audit.run("课程封面与成员增删", courses)
    audit.run("复核、更正与历史成绩单", results)
    audit.run("草稿、公布、分项与导出", grades)
    audit.run("开课、培养要求、递补与交接", enrollment)
    audit.run("跨周排课、调课与点名", timetable)
    audit.run("批量开课、跨学期复制与教务协助恢复", office_tasks)
    audit.run("学分审批与热门课预选抽签", academic)
    return audit


def main():
    if not __debug__:
        raise RuntimeError("Verification requires Python assertions enabled")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jar", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--mapping-output", type=Path,
                        help="Write discovered application mappings for offline comparison")
    args = parser.parse_args()
    if args.mapping_output and args.output.resolve() == args.mapping_output.resolve():
        parser.error("The report and mapping paths must differ")
    jar = args.jar.resolve(strict=True)
    assert_runtime_fixture_free(jar)
    digest = hashlib.sha256(jar.read_bytes()).hexdigest()
    env = server_env(os.environ, True)
    with test_server(*fixture_args(), "--management.endpoints.web.exposure.include=health,mappings",
                     jar=jar, env=env) as base:
        audit = exercise(base)
    if hashlib.sha256(jar.read_bytes()).hexdigest() != digest:
        raise RuntimeError("Build changed during verification")
    summary = report(audit, digest)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(summary, encoding="utf-8")
    if args.mapping_output:
        mappings = {
            "jar": digest,
            "script": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "routes": [[method, path, audit.routes[method, path]]
                       for method, path in sorted(audit.routes)],
        }
        args.mapping_output.parent.mkdir(parents=True, exist_ok=True)
        with args.mapping_output.open("x", encoding="utf-8") as out:
            json.dump(mappings, out, indent=2)
            out.write("\n")


if __name__ == "__main__":
    main()
