"""Headless T32, 4 fresh teaching JVMs used sequentially. Run from backend.
python -B -X utf8 compare.py --jar target/assessment/final/student-management-system-1.0.0.jar --out NEW_DIR
"""
import argparse
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from time import perf_counter_ns
from urllib.parse import urlsplit

sys.modules["_wmi"] = None
sys.path.insert(0, str(Path("tools").resolve()))
from playwright.sync_api import expect, sync_playwright
from local_test_server import FIXTURE, test_server, assert_runtime_fixture_free
from schedule_ui_test import login, visit, button
from weekly_trial import ROOM, scenario, compare, prepare, parse_draft, slots, require, package_digest


ORDER = [("X", "manual"), ("Y", "weekly"), ("X", "weekly"), ("Y", "manual")]


def stamp(start):
    return round((perf_counter_ns() - start) / 1_000_000, 3)


def manual_plan(rows, blocks, path):
    """Only the task statement and blocked intervals are inputs, never a suggested plan."""
    def minute(text):
        h, m = text.split(":")
        return int(h) * 60 + int(m)

    def clock(value):
        return "%02d:%02d" % divmod(value, 60)

    with path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        for row in rows:
            start = minute(row["start"])
            length = minute(row["end"]) - start
            busy = [b for b in blocks if b["date"] == row["date"]]
            # Search nearest first (push forward first for ties); reject overlaps.
            candidates = [start] + [start + sign * d for d in range(15, 181, 15) for sign in (1, -1)]
            picked = next(t for t in candidates if all(
                t >= minute(b["end"]) or t + length <= minute(b["start"]) for b in busy))
            writer.writerow([row["courseId"], row["date"], clock(picked), clock(picked + length), ROOM])
    return path.read_text(encoding="utf-8").rstrip("\n")


def exercise(browser, base, report, out):
    def enter(user, zone):
        page = browser.new_page(viewport={"width": 1390, "height": 1000}, timezone_id=zone)
        page.set_default_timeout(25_000)
        page.goto(base + "/#/login")
        login(page, (user, "123456"))
        return page

    teacher = enter("teacher01", "America/Los_Angeles")

    def call(method, route, body=None):
        r = teacher.request.fetch(base + "/api" + route, method=method, data=body,
                                  headers=teacher.evaluate("Store.headers()"))
        require(r.ok, f"fixture {method} {route} {r.status}")
        return r.json()

    sample, method = report["sample"], report["method"]
    rows, blocks, expected = scenario(sample)
    baseline, _ = prepare(call, sample)
    student = enter("s2026010101", "Asia/Shanghai")
    report.update(inputRows=rows, inputBlocks=blocks, baselineCount=len(baseline),
                  expected=expected, actions=[], http=[], ms={}, skippedDefaults=[])
    trace, timeline = report["http"], report["ms"]
    inflight = {}
    phase = "enter"

    def sent(req):
        path = urlsplit(req.url).path
        if path != "/api/schedule" and not path.startswith("/api/schedule/"):
            return
        record = dict(phase=phase, method=req.method, path=path, status=None)
        if path == "/api/schedule/sessions" and req.method == "POST":
            body = req.post_data_json
            record.update(preview=bool(body.get("preview")), rows=slots(body["rows"]))
        trace.append(record)
        inflight[req] = record

    def received(response):
        if response.request in inflight:
            inflight[response.request]["status"] = response.status

    teacher.on("request", sent)
    teacher.on("response", received)

    def action(label, operation, *args):
        item = dict(phase=phase, label=label, completed=False)
        report["actions"].append(item)
        operation(*args)
        item["completed"] = True

    report["stage"] = phase
    start = perf_counter_ns()
    action("打开教师课表", visit, teacher, base, "timetable")
    timeline["open"] = stamp(start)
    phase = report["stage"] = "draft"
    begin_draft = perf_counter_ns()
    if method == "manual":
        text = manual_plan(rows, blocks, out / (sample + "-manual.csv"))
        proposed = parse_draft(text)
        report["writtenCsvFields"] = sum(len(row) for row in csv.reader(text.splitlines()))
        report["csvCharacters"] = len(text)
        require(proposed == expected, "manual first draft was incorrect")
        timeline["draft"] = stamp(begin_draft)
        phase = report["stage"] = "preview"
        preview = perf_counter_ns()
        summary = teacher.locator("summary").filter(has_text="批量导入上课安排")
        action("展开批量导入", summary.click)
        batch = teacher.locator("[data-batch]")
        action("整段填入初稿", batch.locator("textarea").fill, text)
        with teacher.expect_response("**/api/schedule/sessions") as checked:
            action("检查冲突", button(batch, "检查冲突").click)
        require(checked.value.ok and not checked.value.json()["conflicts"]
                and not checked.value.json()["saved"], "batch preview failed")
        submit = button(batch, "确认导入")
        expect(submit).to_be_enabled()
    else:
        action("新增安排", button(teacher, "新增安排").click)
        editor = teacher.locator(".sc-editor")
        for key, value in {**rows[0], "weeks": "3"}.items():
            field = editor.locator(f'[name="{key}"]')
            if field.input_value() == value:
                report["skippedDefaults"].append(key)
            else:
                setter = field.select_option if key in ("courseId", "roomId") else field.fill
                action("设置 " + key, setter, value)
            expect(field).to_have_value(value)
        timeline["draft"] = stamp(begin_draft)
        phase = report["stage"] = "preview"
        preview = perf_counter_ns()
        with teacher.expect_response("**/api/schedule/suggestions") as plan:
            action("查找可用时段", button(editor, "查找可用时段").click)
        require(plan.value.ok and plan.value.json()["availableStarts"] == 0
                and plan.value.json()["conflictWeeks"] == [1, 2], "unexpected weekly search")
        action("采用分周方案", button(editor, "采用分周方案").click)
        lines = editor.locator("[data-week-preview] li")
        expect(lines).to_have_count(3)
        for i, row in enumerate(expected):
            expect(lines.nth(i)).to_contain_text(row["date"])
            expect(lines.nth(i)).to_contain_text(row["start"] + "–" + row["end"])
            expect(lines.nth(i)).to_contain_text(ROOM)
        submit = button(editor, "保存安排")
        expect(submit).to_be_enabled()

    timeline["preview"] = stamp(preview)
    phase = report["stage"] = "save"
    saving = perf_counter_ns()
    with teacher.expect_response("**/api/schedule/sessions") as saved:
        action("确认导入" if method == "manual" else "保存安排", submit.click)
    require(saved.value.ok and len(saved.value.json()["saved"]) == 3, "expected exactly three saved sessions")
    timeline["save"] = stamp(saving)
    timeline["openThroughSave"] = stamp(start)
    report["actionsThroughSave"] = len(report["actions"])
    posts = [r for r in trace if r["method"] == "POST"]
    expected_posts = ["/api/schedule/" + ("sessions" if method == "manual" else "suggestions"),
                      "/api/schedule/sessions"]
    require([r["path"] for r in posts] == expected_posts and all(r["status"] == 200 for r in posts),
            "unexpected schedule submission trace")
    require([r["preview"] for r in posts if "preview" in r] ==
            ([True, False] if method == "manual" else [False]), "unexpected save count")
    require(all(r["rows"] == expected for r in posts if "rows" in r), "submitted rows differ from key")
    report["postCountThroughSave"] = len(posts)
    phase = report["stage"] = "readback"
    reading = perf_counter_ns()
    expect(teacher.locator(f'[data-date="{rows[-1]["date"]}"]')).to_be_visible()
    result = compare(baseline, call("GET", "/schedule")["sessions"], expected)
    report.update(originalIntact=result["originalIntact"], savedRows=slots(result["added"]))
    require(result["savedCorrect"], "baseline changed or saved slots incorrect")
    for name, page in (("teacher", teacher), ("student", student)):
        if page is student:
            action("打开学生课表", visit, page, base, "timetable")
        action(name + " 刷新", page.reload)
        checked_days = []
        for row in expected:
            day = row["date"]
            action(name + " 核对 " + day, page.locator(f'[data-date="{day}"]').click)
            line = page.locator("[data-list] tr").filter(has_text=day).filter(has_text="JavaWeb 应用开发")
            expect(line).to_contain_text(row["start"] + "–" + row["end"])
            expect(line).to_contain_text(ROOM)
            checked_days.append(day)
        report[name + "Checked"] = checked_days
    timeline["readback"] = stamp(reading)
    timeline["openThroughReadback"] = stamp(start)
    report["actionsThroughReadback"] = len(report["actions"])
    report["stage"] = "verified"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jar", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    jar = args.jar.resolve(strict=True)
    assert_runtime_fixture_free(jar)
    digest = package_digest(jar)
    out = args.out.resolve()
    out.mkdir(exist_ok=False, parents=True)
    attempts = [dict(sample=sample, method=method, stage="pending", passed=False) for sample, method in ORDER]
    data = dict(study="synthetic-script", humanAttempts=0, createdUtc=datetime.now(timezone.utc).isoformat(),
                planned=len(ORDER), jarSha256=digest, fixtureSha256=package_digest(FIXTURE),
                toolSha256=package_digest(Path(__file__)), attempts=attempts,
                notes=["四轮使用同一个 JAR，逐轮创建和关闭独立 H2 实例。每题同条件，两条路径顺序对调。",
                       "教师打开课表到保存响应，另计师生刷新读回。登录、预置及 JVM 启动不计。",
                       "draft 为脚本生成并落盘第一稿后读回核对，或打开编辑器填写非默认值。没有人的思考或键入时间。",
                       "一次 click、整段 fill、select_option、导航或刷新各记一项。脚本初稿写入文件的 15 个字段单列，未作为按钮点击。未使用系统剪贴板。",
                       "http 仅跟踪教师浏览器页面的课表请求。排除测试布置、脚本直查、其他页面和学生请求。",
                       "记录真实墙钟毫秒。单轮受本地负载和启动顺序影响，不能推算真人节时或全校效果。"])

    def write():
        data.update(passed=sum(r["passed"] for r in attempts),
                    failed=sum(r["stage"] != "pending" and not r["passed"] for r in attempts),
                    notStarted=sum(r["stage"] == "pending" for r in attempts))
        (out / "comparison.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    write()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge", headless=True)
        data["browser"] = browser.version
        expect.set_options(timeout=15_000)
        for item in attempts:
            item["stage"] = "setup"
            write()
            print(item["sample"], item["method"], flush=True)
            try:
                require(package_digest(jar) == digest, "JAR changed")
                with test_server(verification_fixture=True, jar=jar) as base:
                    require(base.startswith("http://127.0.0.1:"), "not a private fixture")
                    exercise(browser, base, item, out)
                require(package_digest(jar) == digest, "JAR changed during exercise")
                item["passed"] = True
            except Exception as exc:
                item["error"] = type(exc).__name__
                # Only store local verification errors or the exception type, not browser or server logs.
                if isinstance(exc, ValueError):
                    item["detail"] = str(exc)[:120]
                print("failed", item["stage"], item["error"], item.get("detail", ""), flush=True)
                import traceback
                print([(Path(s.filename).name, s.lineno) for s in traceback.extract_tb(exc.__traceback__)][:5],
                      flush=True)
            finally:
                for context in list(browser.contexts):
                    context.close()
                write()
        browser.close()
    require(data["passed"] == len(ORDER), "one or more comparisons failed")
    for sample in ("X", "Y"):
        first, second = [r for r in attempts if r["sample"] == sample]
        require(first["savedRows"] == second["savedRows"], "different final schedules")
    print("PASS 4/4 headless exercises, 0 human attempts")


if __name__ == "__main__":
    main()
