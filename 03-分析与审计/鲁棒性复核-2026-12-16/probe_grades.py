"""Recheck grade integrity on disposable MySQL only. Run from backend with --jar."""
import argparse
import json
import sys
from hashlib import sha256
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend" / "tools"))
from local_test_server import test_server
from verify_mysql import IMAGE, Sandbox, api, check_jar, check_schema, require
from verify_upgrade import previous_release


def exercise(db, database, base):
    def query(sql):
        return db.sql(database, sql).stdout.strip()

    def login(name):
        status, answer = api(base, "POST", "/api/auth/login",
                             body={"loginName": name, "password": "123456"})
        require(status == 200, f"Fixture login failed, HTTP {status}")
        return answer["token"]

    teacher = login("teacher01")
    student = login("s2026010101")

    def call(method, path, body=None, expected=200, token=teacher):
        status, data = api(base, method, "/api/" + path, body=body, token=token)
        require(status == expected, f"{path} returned {status}, expected {expected}")
        return data

    normal = "teacher/courses/crs_01/scoresheets/grp_01a"
    control = call("POST", normal + "/confirm?version=6", expected=409)
    require(control["error"] == "INCOMPLETE_SHEET", "Control did not detect a missing score")
    require(call("GET", normal)["status"] == "DRAFT", "Control committed unexpectedly")
    print("control: missing score for a student with profile -> 409 INCOMPLETE_SHEET, DRAFT")

    # The fifth membership was present before V7 and has no student profile.
    sheet = "teacher/courses/crs_02/scoresheets/grp_02a"
    old = call("GET", sheet)
    require(old["status"] == "DRAFT" and old["version"] == 2, "Unexpected teaching data")
    call("PUT", sheet, {"version": 2, "scores": [{"studentId": "stu_0101", "score": 80}]})
    shown = call("GET", sheet)
    counts = query("""SELECT COUNT(*),COUNT(st.student_id),COUNT(g.score)
        FROM course_member m LEFT JOIN student st ON st.student_id=m.student_id
        LEFT JOIN score g ON g.student_id=m.student_id AND g.scoresheet_id='sh_02a'
        WHERE m.course_id='crs_02' AND m.group_id='grp_02a'""")
    require(counts == "5\t4\t4", "Failed to construct the orphan fixture")

    def state():
        return query("""SELECT status,version,
            (SELECT COUNT(*) FROM grade_audit_event WHERE scoresheet_id='sh_02a' AND action='SHEET_PUBLISHED'),
            (SELECT COUNT(*) FROM campus_notice WHERE event_key='published-sh_02a')
            FROM scoresheet WHERE scoresheet_id='sh_02a'""").split("\t")

    before = state()
    require(before == ["DRAFT", "3", "0", "0"], "Unexpected publication baseline")
    code, _ = api(base, "POST", "/api/" + sheet + "/confirm?version=3", token=teacher)
    after = state()
    published = call("GET", "results/records", token=student)["grades"]
    visible = any(g["sheetId"] == "sh_02a" and g["score"] == 80 for g in published)
    print(json.dumps(dict(members_profiles_scores=counts.split("\t"), shown=shown["classTotal"],
                          recorded=shown["classRecorded"], confirm_http=code,
                          before=before, after=after, student_sees_result=visible)))
    safe = code == 409 and before == after and not visible
    if not safe:
        require(code == 200 and after == ["CONFIRMED", "4", "1", "4"] and visible,
                "Unexpected publication outcome, inspect before classifying")
        call("POST", sheet + "/confirm?version=3", expected=409)
        require(state() == after, "Retry changed the published result")
        print("FAIL: incomplete roster was published. Retry returned 409 with unchanged state.")
        query("""INSERT INTO student(student_id,sno,name,class_id,created_at)
                 VALUES('absent_profile','2099000001','restored','cls_01',NOW())""")
        restored = call("GET", sheet)
        require(restored["locked"] and restored["classTotal"] == 5
                and restored["classRecorded"] == 4, "Restored roster differs")
        rejected = call("PUT", sheet, {"version": 4, "scores": [
            {"studentId": "absent_profile", "score": 72}]}, expected=409)
        require(rejected["error"] == "SHEET_LOCKED" and state() == after,
                "Unexpected behavior after restoring the missing profile")
        print("after profile restored: 4/5 recorded, locked=true, regular save -> 409 SHEET_LOCKED")

    # Missing properties are different from explicit clearing in the regular grade editor.
    call("PUT", normal, {"version": 6, "scores": [{"studentId": "stu_0102"}]}, expected=400)
    require(call("GET", normal)["version"] == 6, "Regular draft version changed")
    print("control: omitted total score -> 400, version=6")
    weights = "results/weights/sh_01a"
    rows = [{"studentId": f"stu_010{i}", "examState": "REGULAR",
             "practice": 70 + i, "routine": 80 + i, "exam": 90 + i} for i in range(1, 5)]
    scheme = {"practice": 30, "routine": 20, "exam": 50}
    call("PUT", weights, {"version": 6, "weights": scheme, "rows": rows})

    def parts():
        return query("""SELECT sh.version,COUNT(rc.practice_score),COUNT(rc.routine_score),
            COUNT(rc.exam_score),COUNT(s.score)
            FROM scoresheet sh JOIN result_component rc ON rc.scoresheet_id=sh.scoresheet_id
            JOIN score s ON s.scoresheet_id=sh.scoresheet_id AND s.student_id=rc.student_id
            WHERE sh.scoresheet_id='sh_01a' GROUP BY sh.version""").split("\t")

    full = parts()
    require(full == ["7", "4", "4", "4", "4"], "Full component draft not saved")
    call("PUT", weights, {"version": 7, "weights": scheme, "rows": rows[:-1]}, expected=409)
    require(parts() == full, "Missing student changed the component draft")
    print("control: omitted student -> 409, all components unchanged")
    incomplete = [{k: v for k, v in row.items() if k != "exam"} for row in rows]
    code, _ = api(base, "PUT", "/api/" + weights, token=teacher,
                  body={"version": 7, "weights": scheme, "rows": incomplete})
    result = parts()
    events = query("""SELECT COUNT(*) FROM grade_audit_event WHERE scoresheet_id='sh_01a'
        AND from_version=7 AND to_version=8 AND before_score IS NOT NULL AND after_score IS NULL""")
    print(json.dumps(dict(omitted_exam_http=code, full=full, after_omission=result, cleared_totals_audit=events)))
    guarded = code in (400, 409) and result == full and events == "0"
    if not guarded:
        require(code == 200 and result == ["8", "4", "4", "0", "0"] and events == "4",
                "Unexpected component outcome, inspect before classifying")
        failure = call("POST", normal + "/confirm?version=8", expected=409)
        require(failure["error"] == "INCOMPLETE_COMPONENTS", "Missing components reached publication")
        print("RISK: omitted exam fields cleared saved marks. Publication rejected with 409.")
    return safe, guarded


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--jar", type=Path, required=True)
    jar = parser.parse_args().jar.resolve(strict=True)
    check_jar(jar)
    print("Jar SHA-256", sha256(jar.read_bytes()).hexdigest())
    with Sandbox(IMAGE, False).open() as db:
        database = db.create_database("grade_integrity")
        previous_release(db, database, jar)
        db.sql(database, """INSERT INTO course_member(course_id, student_id, group_id,
                         joined_class_id, joined_class_name, joined_at)
                         VALUES('crs_02','absent_profile','grp_02a','cls_01','fixture',NOW())""")
        with test_server("--spring.profiles.active=prod", jar=jar, env=db.app_env(database)) as base:
            check_schema(db, database)
            print("V4 fixture -> V7, prod profile, disposable MySQL")
            safe, guarded = exercise(db, database, base)
    print(f"roster_guard={safe} component_omission_guard={guarded}")
    return 0 if safe and guarded else 1


if __name__ == "__main__":
    sys.exit(main())
