"""Check grade publication and draft integrity on a disposable, upgraded MySQL database."""
import argparse
from pathlib import Path

from local_test_server import BACKEND, test_server
from verify_mysql import IMAGE, Sandbox, api, check_jar, check_schema, require
from verify_upgrade import previous_release


ROSTERS = (BACKEND / "sql/check_grade_rosters.sql").read_text(encoding="utf-8")


def exercise(db, database, base):
    def query(statement):
        return db.sql(database, statement).stdout.strip()

    def login(name):
        status, result = api(base, "POST", "/api/auth/login", body={"loginName": name, "password": "123456"})
        require(status == 200, f"Fixture login failed, HTTP {status}")
        return result["token"]

    teacher, student = login("teacher01"), login("s2026010101")

    def call(method, path, body=None, expected=200, token=teacher):
        status, result = api(base, method, "/api/" + path, token=token, body=body)
        require(status == expected, f"{path} returned {status}, expected {expected}")
        return result

    def publication():
        return query("""SELECT status,version,
            (SELECT COUNT(*) FROM grade_audit_event WHERE scoresheet_id='sh_02a' AND action='SHEET_PUBLISHED'),
            (SELECT COUNT(*) FROM campus_notice WHERE event_key='published-sh_02a')
            FROM scoresheet WHERE scoresheet_id='sh_02a'""").split("\t")

    def visible():
        grades = call("GET", "results/records", token=student)["grades"]
        return [g["score"] for g in grades if g["sheetId"] == "sh_02a"]

    sheet = "teacher/courses/crs_02/scoresheets/grp_02a"
    call("PUT", sheet, {"version": 2, "scores": [{"studentId": "stu_0101", "score": 80}]})
    shown = call("GET", sheet)
    require(shown["classRecorded"] == 4 and shown["classTotal"] == 5 and shown["rosterIssue"],
            "Incomplete roster appears complete")
    before = publication()
    require(before == ["DRAFT", "3", "0", "0"], "Unexpected publication baseline")
    denied = call("POST", sheet + "/confirm?version=3", expected=409)
    require(denied["error"] == "ROSTER_INCOMPLETE" and publication() == before and not visible(),
            "An incomplete roster changed publication state or became visible")
    query("""INSERT INTO student(student_id,sno,name,class_id,created_at)
             VALUES('absent_profile','2099000001','restored','cls_01',NOW())""")
    require(not query(ROSTERS), "Unexpected roster defects after repair")
    denied = call("POST", sheet + "/confirm?version=3", expected=409)
    require(denied["error"] == "INCOMPLETE_SHEET" and publication() == before,
            "Repairing a profile should not waive a missing score")
    call("PUT", sheet, {"version": 3, "scores": [{"studentId": "absent_profile", "score": 72}]})
    call("POST", sheet + "/confirm?version=4")
    call("POST", sheet + "/confirm?version=4", expected=409)
    require(publication() == ["CONFIRMED", "5", "1", "5"] and visible() == [80],
            "Repaired sheet did not publish exactly once")
    print("PASS missing profile, restored profile without score, complete roster, duplicate confirmation")

    first = "teacher/courses/crs_01/scoresheets/grp_01a"
    query("UPDATE course_member SET group_id='missing_group' WHERE course_id='crs_01' AND student_id='stu_0101'")
    require(query(ROSTERS) == "sh_01a\tcrs_01\tgrp_01a\tDRAFT\t4\t3\t1",
            "Snapshot audit missed the orphaned member or detached grade")
    draft = call("GET", first)
    require(draft["classTotal"] == 4 and draft["classRecorded"] == 3 and draft["rosterIssue"],
            "Invalid group made the class appear complete")
    for method, path in (("POST", first + "/confirm?version=6"),
                         ("DELETE", "teacher/courses/crs_01/members/stu_0101")):
        denied = call(method, path, expected=409)
        require(denied["error"] == "ROSTER_INCOMPLETE" and call("GET", first) == draft,
                "A broken group allowed publication or member removal")
    require(query("""SELECT COUNT(*) FROM grade_audit_event WHERE scoresheet_id='sh_01a'
                     AND action='SHEET_PUBLISHED'""") == "0" and
            query("SELECT COUNT(*) FROM campus_notice WHERE event_key='published-sh_01a'") == "0",
            "Invalid group produced an audit event or publication notice")
    query("UPDATE course_member SET group_id='grp_01a' WHERE course_id='crs_01' AND student_id='stu_0101'")
    require(not query(ROSTERS), "Restored membership did not reconcile")
    require(call("POST", first + "/confirm?version=6", expected=409)["error"] == "INCOMPLETE_SHEET",
            "Restoring the group waived a missing grade")
    print("PASS orphaned group, removal denied, no publication side effects, restored missing score")

    other = "teacher/courses/crs_01/scoresheets/grp_01b"
    query("UPDATE course_member SET student_id=CONCAT('old_',student_id) WHERE group_id='grp_01b'")
    for expected_size in (4, 0):
        draft = call("GET", other)
        require(draft["classTotal"] == expected_size and not draft["scores"], "Unexpected roster size")
        denied = call("POST", other + "/confirm?version=3", expected=409)
        require(denied["error"] == "ROSTER_INCOMPLETE" and call("GET", other) == draft,
                "Unresolvable or empty roster was accepted")
        if expected_size:
            query("DELETE FROM course_member WHERE group_id='grp_01b'")
    print("PASS entirely missing profiles and empty roster")

    weights = "results/weights/sh_01a"
    rows = [{"studentId": f"stu_010{i}", "examState": "REGULAR",
             "practice": 70 + i, "routine": 80 + i, "exam": 90 + i} for i in range(1, 5)]
    scheme = {"practice": 30, "routine": 20, "exam": 50}
    call("PUT", weights, {"version": 6, "weights": scheme, "rows": rows})

    def marks():
        return query("""SELECT sh.version,rc.student_id,rc.practice_score,rc.routine_score,rc.exam_score,s.score,
            (SELECT COUNT(*) FROM grade_audit_event WHERE scoresheet_id='sh_01a')
            FROM scoresheet sh JOIN result_component rc ON rc.scoresheet_id=sh.scoresheet_id
            JOIN score s ON s.scoresheet_id=sh.scoresheet_id AND s.student_id=rc.student_id
            WHERE sh.scoresheet_id='sh_01a' ORDER BY rc.student_id""")

    saved = marks()
    require(len(saved.splitlines()) == 4 and "NULL" not in saved, "Incomplete saved draft")
    query("UPDATE course_member SET course_id='crs_04' WHERE group_id='grp_01a' AND student_id='stu_0104'")
    require("sh_01a\tcrs_01\tgrp_01a\tDRAFT\t4\t3\t1" in query(ROSTERS).splitlines(),
            "Misassigned member did not appear in the roster check")
    visible = {r["studentId"] for r in call("GET", "results/weights") if r["sheetId"] == "sh_01a"}
    changed = [dict(row, exam=82) for row in rows if row["studentId"] in visible]
    require(len(changed) == 3, "Unexpected number of selectable members")
    denied = call("PUT", weights, {"version": 7, "weights": scheme, "rows": changed}, expected=409)
    require(denied["error"] == "ROSTER_INCOMPLETE" and marks() == saved,
            "Saving visible rows changed the draft or deleted the hidden component")
    query("UPDATE course_member SET course_id='crs_01' WHERE group_id='grp_01a' AND student_id='stu_0104'")
    require(marks() == saved, "Repair did not preserve all saved marks")
    print("PASS cross-course component loss prevented, original marks and revision intact")
    for row in rows:
        del row["exam"]
    error = call("PUT", weights, {"version": 7, "weights": scheme, "rows": rows}, expected=400)
    require(error["fieldErrors"][0]["field"] == "exam" and marks() == saved,
            "Omission changed marks, version or audit history")
    call("PUT", weights, {"version": 7, "weights": scheme, "rows": [dict(row, exam=None) for row in rows]})
    require(marks().count("NULL") == 8, "Explicit null did not clear exam marks and totals")
    print("PASS omitted exam column rejected atomically, explicit clear accepted")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jar", type=Path, required=True)
    jar = parser.parse_args().jar.resolve(strict=True)
    check_jar(jar)
    with Sandbox(IMAGE, False).open() as db:
        database = db.create_database("grade_integrity")
        previous_release(db, database, jar)
        require(not db.sql(database, ROSTERS).stdout.strip(), "Initial roster check failed")
        db.sql(database, """INSERT INTO course_member(course_id,student_id,group_id,
                         joined_class_id,joined_class_name,joined_at)
                         VALUES('crs_02','absent_profile','grp_02a','cls_01','fixture',NOW())""")
        issue = "sh_02a\tcrs_02\tgrp_02a\tDRAFT\t5\t4\t0"
        require(db.sql(database, ROSTERS).stdout.strip() == issue, "V4 check missed absent profile")
        with test_server("--spring.profiles.active=prod", jar=jar, env=db.app_env(database)) as base:
            check_schema(db, database)
            require(db.sql(database, ROSTERS).stdout.strip() == issue, "Upgrade changed roster defects")
            exercise(db, database, base)


if __name__ == "__main__":
    main()
