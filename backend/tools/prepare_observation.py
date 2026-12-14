"""Prepare paired tasks in a new loopback H2 JVM. No existing URL or database is accepted."""
import argparse
import os
from pathlib import Path

from local_test_server import assert_runtime_fixture_free, fixture_args, server_env, test_server
from verify_routes import Audit


def grade_case(audit, teacher, sample, cohort, gap):
    call = audit.call
    course = call("POST", "/teacher/courses", teacher,
                  {"code": "TRIAL-" + sample, "name": "录分观察 " + sample}, 201)["courseId"]
    group = call("POST", "/classes", teacher, {"name": "观察班 " + sample}, 201)["classId"]
    students = [{"sno": f"2099{cohort:02d}{i:04d}", "name": f"观察学生{i}"} for i in range(1, 122)]
    for part in (students[:100], students[100:]):
        created = call("POST", "/student-accounts/import", teacher,
                       {"students": part, "classId": group, "dryRun": False}, 201)
        assert len(created["accounts"]) == len(part)
    path = "/teacher/courses/" + course
    call("POST", path + "/members:bulk", teacher, {"classId": group, "dryRun": False})
    members = call("GET", path + "/members", teacher)
    assert members["memberTotal"] == len(students)
    path += "/scoresheets/" + members["groups"][0]["groupId"]
    first = call("GET", path + "?pageSize=100", teacher)
    second = call("GET", path + "?page=2&pageSize=100", teacher)
    ordered = first["scores"] + second["scores"]
    assert len(ordered) == 121
    scores = [{"studentId": row["studentId"], "score": 65 + i % 33}
              for i, row in enumerate(ordered, 1) if i != gap]
    saved = call("PUT", path, teacher, {"scores": scores, "version": first["version"]})
    call("POST", path + "/confirm?version=" + str(saved["version"]), teacher, expected=409)
    pages = [call("GET", f"{path}?page={i}&pageSize=50", teacher) for i in (1, 2, 3)]
    assert all(not page["locked"] and page["version"] == saved["version"] for page in pages)
    missing = [s["sno"] for page in pages for s in page["scores"] if s["score"] is None]
    assert missing == [students[gap - 1]["sno"]]
    print(f"样本 {sample} · 录分观察 {sample} · 121 人、唯一空分位于第 3 页，公布已被拒绝。")


def schedule_case(audit, teacher, sample, start, end):
    slot = dict(courseId="crs_01", roomId="rm_a", date="2026-12-07", start=start, end=end)
    if sample == "Y":
        audit.call("POST", "/schedule/sessions", teacher,
                   {"kind": "CLASS", "rows": [dict(slot, date="2026-12-14")]})
    plan = audit.call("POST", "/schedule/suggestions", teacher, {"slot": slot, "weeks": 2})
    assert plan["conflictWeeks"] == [2]
    assert [c["shiftMinutes"] for c in plan["sameRoom"]] == [90, -90, 105]
    print(f"样本 {sample} · 2026-12-07 起连续两周 · {start} 至 {end} · 仅第 2 周冲突。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jar", type=Path, required=True)
    parser.add_argument("--serve", action="store_true", help="keep the verified fixture open until Enter")
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("Observation setup requires Python assertions enabled")
    jar = args.jar.resolve(strict=True)
    assert_runtime_fixture_free(jar)
    with test_server(*fixture_args(), "--management.endpoints.web.exposure.include=health,mappings",
                     env=server_env(os.environ, True), jar=jar) as base:
        audit = Audit(base)
        teacher = audit.login("teacher01")
        grade_case(audit, teacher, "X", 71, 120)
        grade_case(audit, teacher, "Y", 72, 118)
        schedule_case(audit, teacher, "X", "09:00", "10:30")
        schedule_case(audit, teacher, "Y", "15:00", "16:30")
        if args.serve:
            print("请仅在本机浏览器访问", base, "并使用教学账号 teacher01。请勿输入真实信息。")
            input("按回车结束并销毁本轮临时库。")


if __name__ == "__main__":
    main()
