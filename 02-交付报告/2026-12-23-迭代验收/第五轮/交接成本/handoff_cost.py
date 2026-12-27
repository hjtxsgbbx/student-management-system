"""从 backend 执行 python -B -X utf8 脚本路径 --jar 受测包 --out 新目录。"""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
from time import perf_counter_ns
import traceback
from urllib.parse import urlsplit

sys.modules["_wmi"] = None
sys.path.insert(0, str(Path("tools").resolve()))
from playwright.sync_api import expect, sync_playwright
from local_test_server import FIXTURE, assert_runtime_fixture_free, test_server
from schedule_ui_test import button, login, visit
from weekly_trial import ROOM, compare, package_digest, require, slots


COURSE = "JavaWeb 应用开发"
DAYS = ["2027-01-12", "2027-01-19", "2027-01-26"]


def slot(week, start, end, course="crs_01"):
    return dict(courseId=course, roomId="rm_a", date=DAYS[week-1], start=start, end=end)


BLOCKS = [slot(1, "06:00", "10:30", "crs_02"), slot(2, "09:00", "13:30", "crs_02")]
LATE = slot(3, "09:00", "10:30", "crs_02")
INITIAL = [slot(1, "10:30", "12:00"), slot(2, "07:30", "09:00"), slot(3, "09:00", "10:30")]
# 第三周提前和推迟 90 分钟同样近，提前能保持第二周的时间。
REVISED = INITIAL[:2] + [slot(3, "07:30", "09:00")]


def elapsed(start):
    return round((perf_counter_ns() - start) / 1e6, 3)


def run(browser, base, item):
    item.update(stages=[], requests=[], controls=[], transfers=[], readback={}, pageErrors=[])

    def enter(user):
        page = browser.new_page(viewport=dict(width=1366, height=900), timezone_id="Asia/Shanghai")
        page.set_default_timeout(15000)
        page.goto(base + "/#/login")
        login(page, (user, "123456"))
        return page

    teacher, office, student = map(enter, ("teacher01", "admin01", "s2026010101"))

    def control(method="GET", path="schedule", data=None, page=office):
        record = dict(stage=item["stage"], method=method, path=path, status=None,
                      role="student" if page is student else "office")
        item["controls"].append(record)
        start = perf_counter_ns()
        response = page.request.fetch(base + "/api/" + path, method=method, data=data,
                                      headers=page.evaluate("Store.headers()"))
        record.update(status=response.status, ms=elapsed(start))
        require(response.ok, f"control {method} {path} {response.status}")
        return response.json()

    def sessions():
        return control()["sessions"]

    before = sessions()
    require(not any(r["date"] in DAYS for r in before), "fixture dates not clear")
    control("POST", "schedule/sessions", dict(kind="CLASS", rows=BLOCKS))
    control("PUT", "academic/policies", dict(termId="term_autumn", classId="", version=0,
                                           creditLimit=None, allowConflict=False, requireApproval=True))
    setup = control()
    baseline = setup["sessions"]
    require(compare(before, baseline, BLOCKS)["savedCorrect"], "incorrect fixture")
    course = next(c for c in setup["courses"] if c["courseId"] == "crs_01")
    origin = dict(courseId="crs_01", revision=course["revision"])
    require(course["teacher"] == "李明" and course["name"] == COURSE, "fixture course or teacher mismatch")
    joined = next(c for c in control(page=student)["courses"] if c["courseId"] == "crs_01")
    require(joined["joined"], "student is not enrolled")
    item.update(origin=origin, teacher=course["teacher"], studentEnrolled=True, initialCount=len(baseline))

    pending = {}
    start = perf_counter_ns()

    def sent(role, req):
        path = urlsplit(req.url).path
        if path != "/api/schedule" and not path.startswith("/api/schedule/"):
            return
        rec = dict(stage=item["stage"], role=role, method=req.method, path=path, status=None, atMs=elapsed(start))
        if req.method == "POST":
            rec["payload"] = req.post_data_json
        pending[req] = rec, perf_counter_ns()
        item["requests"].append(rec)

    def received(response):
        if response.request in pending:
            rec, t = pending.pop(response.request)
            rec.update(status=response.status, ms=elapsed(t))

    for role, page in (("teacher", teacher), ("office", office), ("student", student)):
        page.on("request", lambda req, r=role: sent(r, req))
        page.on("response", received)
        page.on("pageerror", lambda err, r=role: item["pageErrors"].append([r, item["stage"], err.name]))

    @contextmanager
    def stage(name, role):
        item["stage"] = name
        rec = dict(stage=name, role=role, actions=[], passed=False, atMs=elapsed(start))
        item["stages"].append(rec)
        begin = perf_counter_ns()
        try:
            yield rec
            rec["passed"] = True
        finally:
            rec["ms"] = elapsed(begin)

    def act(label, func, *args):
        rec = dict(action=label, completed=False)
        item["stages"][-1]["actions"].append(rec)
        begin = perf_counter_ns()
        try:
            func(*args)
            rec["completed"] = True
        finally:
            rec["ms"] = elapsed(begin)

    def submit(page, scope, label, rows, preview, status=200):
        with page.expect_response("**/api/schedule/sessions") as reply:
            act(label, button(scope, label).click)
        response = reply.value
        require(response.status == status, f"{label} expected {status}, got {response.status}")
        require(response.request.post_data_json == dict(kind="CLASS", preview=preview, rows=rows, handoff=origin),
                f"{label} payload mismatch")
        result = response.json()
        if preview:
            require(not result["saved"] and not result["conflicts"], f"{label} preview changed rows or collided")
            require(result["approvalRows"] == ([1, 2, 3] if page is teacher else []), "approval rows mismatch")
        return result

    def check_weeks(lines, rows):
        expect(lines).to_have_count(3)
        for i, row in enumerate(rows):
            line = lines.nth(i)
            expect(line).to_be_visible()
            for value in (f"第 {i+1} 周", row["date"], row["start"] + "–" + row["end"], ROOM):
                expect(line).to_contain_text(value)
        return lines.all_inner_texts()

    editor = teacher.locator(".sc-editor")
    batch = office.locator("[data-batch]")
    confirm = button(batch, "确认导入")
    with stage("teacher-setup", "teacher") as rec:
        act("打开课表", visit, teacher, base, "timetable")
        act("新增安排", button(teacher, "新增安排").click)
        rec["defaults"] = []
        for key, value in dict(slot(1, "09:00", "10:30"), weeks="3").items():
            field = editor.locator(f"[name={key}]")
            if field.input_value() == value:
                rec["defaults"].append(key)
            else:
                act("填写 " + key, field.select_option if key in ("courseId", "roomId") else field.fill, value)
            expect(field).to_have_value(value)

    for turn, rows in enumerate([INITIAL, REVISED] if item["lateBooking"] else [INITIAL], 1):
        with stage(f"teacher-plan-{turn}", "teacher") as rec:
            label = "查找可用时段" if turn == 1 else "撤销回填"
            with teacher.expect_response("**/api/schedule/suggestions") as suggestion:
                act(label, button(editor, label).click)
            plan = suggestion.value.json()
            rec["conflictWeeks"] = plan["conflictWeeks"]
            require(suggestion.value.ok and plan["approvalRequired"] and plan["availableStarts"] == 0
                    and rec["conflictWeeks"] == ([1, 2] if turn == 1 else [1, 2, 3]), "wrong availability")
            act("采用分周方案", button(editor, "采用分周方案").click)
            rec["weeks"] = check_weeks(editor.locator("[data-week-preview] li"), rows)
            expect(button(editor, "保存安排")).to_be_disabled()
        with stage(f"teacher-generate-{turn}", "teacher") as rec:
            checked = submit(teacher, editor, "生成教务清单", rows, True)
            rec["approvalRows"] = checked["approvalRows"]
            output = editor.locator("[data-handoff] textarea")
            expect(output).to_be_visible()
            require(output.evaluate("el => el.readOnly"), "editable handoff")
            text = output.input_value()
            draft = json.loads(text)
            require(draft["format"] == "folio.schedule.1" and draft["weeks"] == 3
                    and all(draft[k] == v for k, v in origin.items())
                    and [dict(courseId="crs_01", **s) for s in draft["slots"]] == rows, "wrong draft")
            item["transfers"].append(dict(direction="teacher-office", turn=turn, characters=len(text),
                                          sha256=hashlib.sha256(text.encode()).hexdigest()))
        with stage(f"office-receive-{turn}", "office"):
            if turn == 1:
                act("打开课表", visit, office, base, "timetable")
                act("展开批量导入", office.locator("summary").filter(has_text="批量导入上课安排").click)
            act("整段填入清单", batch.locator("textarea").fill, text)
            expect(batch.locator("textarea")).to_have_value(text)
            expect(confirm).to_be_disabled()
        with stage(f"office-check-{turn}", "office") as rec:
            submit(office, batch, "检查冲突", rows, True)
            preview = batch.locator("[data-preview]")
            expect(confirm).to_be_enabled()
            for value in (COURSE, course["teacher"], "清单未认证来源"):
                expect(preview).to_contain_text(value)
            rec["header"] = preview.locator("strong").inner_text()
            rec["weeks"] = check_weeks(preview.locator('[aria-label="教务逐周核对"] li'), rows)
        with stage(f"check-no-save-{turn}", "fixture"):
            require(sessions() == baseline, "preview changed persisted schedule")
        if turn == 1 and item["lateBooking"]:
            with stage("inject-late-booking", "fixture"):
                control("POST", "schedule/sessions", dict(kind="CLASS", rows=[LATE]))
                occupied = sessions()
                require(compare(baseline, occupied, [LATE])["savedCorrect"], "incorrect late booking")
                baseline = occupied
            with stage("office-rejected", "office") as rec:
                rejected = submit(office, batch, "确认导入", rows, False, 409)
                rec["conflicts"] = rejected["conflicts"]
                require([c["row"] for c in rec["conflicts"]] == [3], "wrong collision row")
                expect(confirm).to_be_disabled()
                expect(batch.locator("textarea")).to_be_editable()
                expect(batch.locator("textarea")).to_have_value(text)
                errors = office.locator("[data-errors]")
                for value in ("第 3 行", DAYS[2], "同一教室", "教师时间冲突"):
                    expect(errors).to_contain_text(value)
                item["transfers"].append(dict(direction="office-teacher", visibleReason=errors.inner_text()))
            with stage("check-atomic-rejection", "fixture"):
                require(sessions() == baseline, "partial save or late booking changed")
                item["rejectionUnchanged"] = True
        else:
            with stage("office-saved", "office") as rec:
                result = submit(office, batch, "确认导入", rows, False)
                rec["savedCount"] = len(result["saved"])
                require(rec["savedCount"] == 3, "wrong saved count")
                expect(office.locator(f'[data-date="{DAYS[2]}"]')).to_be_visible()
                expect(batch.locator("textarea")).to_have_value("")
            item["wallThroughSaveMs"] = elapsed(start)
            with stage("check-persistence", "fixture"):
                delta = compare(baseline, sessions(), rows)
                item.update(savedRows=slots(delta["added"]), originalIntact=delta["originalIntact"])
                require(delta["savedCorrect"] and set(result["saved"]) == {s["sessionId"] for s in delta["added"]},
                        "saved ids, times or original schedule mismatch")

    for role, page in (("teacher", teacher), ("student", student)):
        with stage(role + "-readback", role):
            if page is student:
                act("打开课表", visit, student, base, "timetable")
            act("刷新课表", page.reload)
            item["readback"][role] = []
            for row in item["savedRows"]:
                date = row["date"]
                act("核对 " + date, page.locator(f'[data-date="{date}"]').click)
                line = page.locator("[data-list] tr").filter(has_text=COURSE).filter(has_text=date)
                expect(line).to_have_count(1)
                expect(line).to_contain_text(row["start"] + "–" + row["end"])
                expect(line).to_contain_text(ROOM)
                item["readback"][role].append(line.inner_text())
    item["wallThroughReadbackMs"] = elapsed(start)
    item["stage"] = "trace"
    statuses = [r["status"] for r in item["requests"] if r["method"] == "POST"]
    require(statuses == ([200] * 3 + [409] if item["lateBooking"] else []) + [200] * 4, "unexpected POSTs")
    require(not pending and not item["pageErrors"], "pending request or browser error")
    item["stage"] = "verified"


def summarize(item):
    stages = item.get("stages", [])

    def totals(group):
        keys = {s["stage"] for s in group}
        traffic = [r for r in item.get("requests", []) if r["stage"] in keys]
        return dict(actions=sum(len(s["actions"]) for s in group),
                    ms=round(sum(s["ms"] for s in group), 3),
                    requests=len(traffic), posts=sum(r["method"] == "POST" for r in traffic))

    for s in stages:
        s.update(requestCount=totals([s])["requests"])
    flow = [s for s in stages if s["role"] != "fixture"]
    main = [s for s in flow if not s["stage"].endswith("-readback")]
    item["totals"] = dict(teacher=totals([s for s in main if s["role"] == "teacher"]),
                          office=totals([s for s in main if s["role"] == "office"]),
                          throughSave=totals(main), throughReadback=totals(flow))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jar", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    jar = args.jar.resolve(strict=True)
    assert_runtime_fixture_free(jar)
    digest = package_digest(jar)
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    attempts = [dict(lateBooking=late, passed=False, stage="pending") for late in (False, True)]
    data = dict(study="scripted-handoff", humanAttempts=0, humanCommunicationMs=None,
                createdUtc=datetime.now(timezone.utc).isoformat(), jarSha256=digest,
                toolSha256=package_digest(Path(__file__)), fixtureSha256=package_digest(FIXTURE),
                blocks=BLOCKS, lateBooking=LATE, initial=INITIAL, revised=REVISED, attempts=attempts,
                notes=["固定先无抢占，再抢占，各一台全新的临时 H2 JVM。三角色隔离 Edge 上下文。",
                       "一次导航、刷新、点击、选项选择或整段填写各算一动作。读取及断言、默认值和测试布置不计动作。",
                       "教师只读框原文由脚本内存传给教务。退回由脚本读教务冲突文字后切回原教师页面，未测试真实消息、收发等待或系统剪贴板。",
                       "totals 为页面阶段墙钟毫秒之和，包括自动等待和脚本核对。teacher、office 均截至保存，throughReadback 另含师生重载与核对。",
                       "wallThrough* 从教师打开课表起计，包含途中布置和直查。启动、登录、初始布置均在计时前。无人工操作或沟通耗时数据。",
                       "requests 只记三端页面 /api/schedule 及子路径，归入发起时的阶段，耗时到响应头。直接布置与核验请求另列 controls。",
                       "失败时保留中止阶段及尝试动作，totals 仅为已执行部分。预期 409 由服务拒绝整批，未模拟独立的站内退回功能。"])

    def write():
        data.update(passed=sum(r["passed"] for r in attempts),
                    failed=sum(r["stage"] != "pending" and not r["passed"] for r in attempts))
        (out / "handoff.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    write()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge", headless=True)
        data["edge"] = browser.version
        expect.set_options(timeout=12000)
        for item in attempts:
            item["stage"] = "startup"
            write()
            print("lateBooking", item["lateBooking"], flush=True)
            try:
                require(package_digest(jar) == digest, "JAR changed")
                with test_server(verification_fixture=True, jar=jar) as base:
                    require(base.startswith("http://127.0.0.1:"), "outside isolated JVM")
                    item["stage"] = "setup"
                    run(browser, base, item)
                require(package_digest(jar) == digest, "JAR changed during exercise")
                item["passed"] = True
            except Exception as exc:
                item["error"] = type(exc).__name__
                item["frames"] = [[Path(f.filename).name, f.lineno] for f in traceback.extract_tb(exc.__traceback__)[:6]]
                if isinstance(exc, (ValueError, AssertionError)):
                    item["detail"] = str(exc)[:360]
                print(item["stage"], item["error"], item["frames"], item.get("detail", ""), flush=True)
            finally:
                summarize(item)
                write()
                for context in list(browser.contexts):
                    context.close()
                print(item["totals"], flush=True)
        browser.close()
    require(data["passed"] == len(attempts), "incomplete handoff exercise")
    print("PASS 2/2 scripted handoffs, 0 human attempts")


if __name__ == "__main__":
    main()
