"""Prepare paired tasks in a new loopback H2 JVM. No existing URL or database is accepted."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
from uuid import uuid4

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
    review = call("POST", path + "/members:bulk", teacher, {"classId": group, "dryRun": True})
    call("POST", path + "/members:bulk", teacher, {"classId": group, "dryRun": False, "preview": review["preview"]})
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
    return slot


def trial_sample(audit, teacher, slot):
    """Use the batch validator as an independent check of each original-room candidate."""
    def clock(t):
        return f"{t // 60:02d}:{t % 60:02d}"

    plan = audit.call("POST", "/schedule/suggestions", teacher, {"slot": slot, "weeks": 2})
    start = int(slot["start"][:2]) * 60
    grid = {}
    for offset in range(-180, 181, 15):
        row = dict(slot, start=clock(start + offset), end=clock(start + offset + 90))
        result = audit.call("POST", "/schedule/sessions", teacher, {
            "kind": "CLASS", "rows": [row, dict(row, date="2026-12-14")], "preview": True})
        assert not result["saved"]
        grid[row["start"]] = sorted({clash["row"] for clash in result["conflicts"]})
    assert [(w["start"][:5], w["conflictWeeks"]) for w in plan["roomTimeline"]] == list(grid.items())
    shifts = sorted(range(-180, 181, 15), key=lambda t: (abs(t), -t))
    nearest = [clock(start + t) for t in shifts if not grid[clock(start + t)]][:3]
    assert [item["start"][:5] for item in plan["sameRoom"]] == nearest
    assert len(nearest) == 3 and grid[slot["start"]] == [2]
    return {"start": slot["start"], "end": slot["end"], "grid": grid, "expected": nearest}


def write_trial(output, digest, samples, *, field=False):
    folder = Path(__file__).resolve().parent
    try:
        version = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=folder,
                                          stderr=subprocess.DEVNULL, text=True).strip()
        if subprocess.check_output(["git", "status", "--porcelain", "--", "../src/main",
                                    "../src/test/resources/verification", "prepare_observation.py",
                                    "trial.html", "local_test_server.py", "verify_routes.py"], cwd=folder):
            version += "（本地有修改）"
    except (OSError, subprocess.CalledProcessError):
        version = "无 Git 信息"
    data = {"samples": samples, "sha": digest, "checkout": version, "sheetId": uuid4().hex,
            "field": field}
    template = (folder / "trial.html").read_text(encoding="utf-8")
    encoded = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
    output.parent.mkdir(parents=True, exist_ok=True)
    # A second run may claim the path while the JVM is still preparing the samples.
    with output.open("x", encoding="utf-8") as handle:
        handle.write(template.replace("<!--TRIAL_DATA-->", encoded))
    print("50 个起点逐周预检与时段建议一致。用浏览器打开", output.resolve())
    print("现场表，仅用于本次教学库。请在结束前导出。" if field else
          "演练表，不计入现场结果。现场试用请加 --serve，使用新生成的表。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jar", type=Path, required=True)
    parser.add_argument("--serve", action="store_true", help="keep the verified fixture open until Enter")
    parser.add_argument("--trial-html", type=Path, help="新建排课演练表，加 --serve 生成现场表，不覆盖原表")
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("Observation setup requires Python assertions enabled")
    jar = args.jar.resolve(strict=True)
    if args.trial_html and (args.trial_html.suffix.lower() != ".html"
                            or args.trial_html.resolve() in (jar, Path(__file__).with_name("trial.html").resolve())):
        parser.error("请指定单独的 .html 输出文件")
    collision = f"路径已存在，原表需留作复核。请为 --trial-html 指定新文件名。当前路径为 {args.trial_html}"
    if args.trial_html and args.trial_html.exists():
        parser.error(collision)
    assert_runtime_fixture_free(jar)
    digest = sha256(jar.read_bytes()).hexdigest()
    with test_server(*fixture_args(), "--management.endpoints.web.exposure.include=health,mappings",
                     env=server_env(os.environ, True), jar=jar) as base:
        audit = Audit(base)
        teacher = audit.login("teacher01")
        if not args.trial_html:
            grade_case(audit, teacher, "X", 71, 120)
            grade_case(audit, teacher, "Y", 72, 118)
        x = schedule_case(audit, teacher, "X", "09:00", "10:30")
        y = schedule_case(audit, teacher, "Y", "15:00", "16:30")
        if args.trial_html:
            before = audit.call("GET", "/schedule", teacher)["sessions"]
            samples = {"X": trial_sample(audit, teacher, x), "Y": trial_sample(audit, teacher, y)}
            assert before == audit.call("GET", "/schedule", teacher)["sessions"]
            if sha256(jar.read_bytes()).hexdigest() != digest:
                raise RuntimeError("试用期间构建包发生变化，请重新生成记录表")
            try:
                write_trial(args.trial_html, digest, samples, field=args.serve)
            except FileExistsError:
                parser.error(collision)
        if args.serve:
            print("请仅在本机浏览器访问", base, "并使用教学账号 teacher01。请勿输入真实信息。")
            input("按回车结束并销毁本轮临时库。")


if __name__ == "__main__":
    main()
