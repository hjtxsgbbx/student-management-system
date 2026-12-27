"""从 backend 执行 python -B -X utf8 脚本路径 --jar 受测包 --out 新目录 --sha256 受测包摘要。"""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile
from time import perf_counter_ns
import traceback
from urllib.parse import parse_qs, urlsplit

sys.modules["_wmi"] = None
sys.dont_write_bytecode = True
# 工具和教学样本来自当前 backend 工作目录。
TOOLS = Path("tools").resolve(strict=True)
sys.path.insert(0, str(TOOLS))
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


def run(browser, base, item, out):
    guided = item["mode"] == "guided"
    online = item["mode"] in ("online", "guided")
    prefix = item["mode"] + ("-retry" if item["lateBooking"] else "-normal")
    item.update(screenshots=[], applications=[], audit=[])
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
                      role="student" if page is student else "teacher" if page is teacher else "office")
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

    members_path = "teacher/courses/crs_01/members"
    roster = control(path=members_path, page=teacher)
    ids = sorted(m["studentId"] for m in roster["members"])
    require(len(set(ids)) == len(ids) == 8 and "stu_0101" in ids, "incorrect fixture roster")
    item["memberIds"] = ids
    prior = control(path="academic?page=1")
    require(prior["page"]["total"] == 0, "expected empty inbox")

    def verify_desk(page=office):
        desk = control(path="academic?page=1", page=page)
        records = desk["requests"]
        item["audit"].append(dict(stage=item["stage"], role="teacher" if page is teacher else "office",
                                  records=records))
        require(desk["page"]["total"] == len(records) == len(item["applications"]), "extra or missing request")
        for req in item["applications"]:
            row, = [r for r in records if r["request_id"] == req["id"]]
            linked = guided and req is not item["applications"][0]
            expected_source = item["applications"][0]["id"] if linked else None
            require(row.get("retryOf") == expected_source, "wrong retry source")
            require(row["actor_role"] == "TEACHER" and row["actor_id"] == "t_01" and row["course_id"] == "crs_01"
                    and row["kind"] == "EXTRA" and row["reason"] == req["reason"] and row["status"] == req["status"]
                    and row["version"] == req["version"] and row.get("decision") == req.get("decision")
                    and slots([dict(s, courseId="crs_01") for s in row["weeklySlots"]]) == req["rows"],
                    "wrong status, decision, applicant, revision or weekly details")

    def verify_members():
        current = control(path=members_path, page=teacher)
        require(current == roster, "membership changed")
        item.setdefault("membershipIntactAt", []).append(item["stage"])

    pending = {}
    retry_checks = []
    start = perf_counter_ns()

    def sent(role, req):
        path = urlsplit(req.url).path
        if not any(path == root or path.startswith(root + "/") for root in ("/api/schedule", "/api/academic")):
            return
        rec = dict(stage=item["stage"], role=role, method=req.method, path=path, status=None, atMs=elapsed(start))
        if req.method == "POST":
            rec["payload"] = req.post_data_json
        if urlsplit(req.url).query:
            rec["query"] = urlsplit(req.url).query
        pending[req] = rec, perf_counter_ns()
        item["requests"].append(rec)

    def received(response):
        if response.request in pending:
            rec, t = pending.pop(response.request)
            rec.update(status=response.status, ms=elapsed(t))
            if rec["stage"] == "teacher-recheck" and rec["method"] == "POST":
                retry_checks.append((rec, response))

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

    def capture(name, page, locator):
        with stage("screenshot-" + name, "fixture"):
            filename = prefix + "-" + name + ".png"
            locator.scroll_into_view_if_needed()
            if name == "rejected":
                # 导航后回执可先于课表退场动画出现。等待画面稳定只计入截图阶段。
                page.wait_for_function("""() => !document.documentElement.classList.contains('leaving-page')
                    && !document.getAnimations().some(a => ['folio-enter', 'shan-requests'].includes(a.id)
                        && a.playState === 'running')""")
            page.screenshot(path=out / filename)
            item["screenshots"].append(filename)

    editor = teacher.locator(".sc-editor")
    batch = office.locator("[data-batch]")
    confirm = button(batch, "确认导入")
    def prepare(turn):
        with stage(f"teacher-setup-{turn}", "teacher") as rec:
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

    def decide(label, note, status):
        action = "APPROVE" if label == "通过" else "REJECT"
        with office.expect_response(f"**/api/academic/requests/{req['id']}/decision") as reply:
            act(label, button(card, label).click)
        response = reply.value
        require(response.status == status and response.request.post_data_json == dict(action=action, note=note, version=1),
                f"unexpected {action} request or status {response.status}")
        result = response.json()
        if status == 200:
            state = "APPROVED" if action == "APPROVE" else "REJECTED"
            require(result["status"] == state, "wrong decision")
            req.update(status=state, decision=note, version=2)
        return result

    def prepare_draft(turn, rows):
        if turn == 1 or online:
            prepare(turn)
        with stage(f"teacher-plan-{turn}", "teacher") as rec:
            label = "查找可用时段" if turn == 1 or online else "撤销回填"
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
            rec["generatedSha256"] = hashlib.sha256(text.encode()).hexdigest()
        return text, rec["generatedSha256"]

    def recheck(decision):
        receipt = teacher.url
        panel = teacher.locator("[data-retry-weekly]")
        with stage("teacher-recheck", "teacher") as rec:
            label = "核对后重提"
            act(label, button(decision, label).click)
            expect(panel).to_be_visible()
            preview = panel.locator("[data-retry-preview]")
            rec["weeks"] = check_weeks(preview.locator("li"), REVISED)
            expect(preview.locator("li").nth(2)).to_contain_text("09:00–10:30")
            expect(preview.locator("input,select,textarea,[contenteditable=true]")).to_have_count(0)
            expect(button(panel, "确认重新送审")).to_be_enabled()
            require(teacher.url == receipt, "retry left the original receipt")
            rec["prefilledReason"] = panel.locator("textarea").input_value()
            require(rec["prefilledReason"] == item["applications"][0]["reason"], "old reason not restored")
            rec["checks"] = [r["path"] for r, _ in retry_checks]
            require(rec["checks"] == ["/api/schedule/sessions", "/api/schedule/suggestions",
                                      "/api/schedule/sessions"], "unexpected retry preflight sequence")
            for i, expected in ((0, INITIAL), (2, REVISED)):
                request, response = retry_checks[i]
                body = request["payload"]
                result = response.json()
                request["previewResult"] = result
                require(body["kind"] == "CLASS" and body["preview"] is True and slots(body["rows"]) == expected,
                        "wrong preview payload")
                require(not result["saved"] and [c["row"] for c in result["conflicts"]] == ([3] if i == 0 else [])
                        and result["approvalRows"] == [1, 2, 3], "wrong retry conflicts or approval rows")
        capture("prefilled", teacher, panel)
        with stage("check-retry-preview", "fixture"):
            require(sessions() == baseline, "recheck changed persisted schedule")
            verify_desk()
        return panel

    for turn, rows in enumerate([INITIAL, REVISED] if item["lateBooking"] else [INITIAL], 1):
        retry = guided and turn == 2
        if retry:
            panel = recheck(decision)
        else:
            text, draft_hash = prepare_draft(turn, rows)
            panel = editor.locator("[data-online]")
        if online:
            submit_label = "确认重新送审" if retry else "提交教务审批"
            reason = "三周实验室分时开放，请按每周可用时段补课" if turn == 1 else "第三周已改到七点半，请重新审核三周补课安排"
            with stage(f"teacher-reason-{turn}", "teacher"):
                memo = panel.locator("textarea")
                expect(memo).to_have_value(item["applications"][0]["reason"] if retry else "")
                act("填写申请理由", memo.fill, reason)
            capture(f"submit-{turn}", teacher, panel)
            with stage(f"teacher-submit-{turn}", "teacher") as rec:
                with teacher.expect_response("**/api/academic/requests") as sent_request:
                    act(submit_label, button(panel, submit_label).click)
                response = sent_request.value
                body = response.request.post_data_json
                expected = dict(kind="EXTRA", reason=reason, courseId="crs_01",
                        expectedRevision=origin["revision"], expectedCode=course["code"], slot=rows[0],
                        weeklyStarts=[630, 450, 540 if turn == 1 else 450])
                if retry:
                    expected["retryOf"] = item["applications"][0]["id"]
                require(response.status == 200 and body == expected, "unexpected online proposal")
                req = dict(response.json(), reason=reason, rows=rows, version=1)
                require(req["status"] == "OFFICE", "submitted application not pending")
                item["applications"].append(req)
                expect(panel).to_contain_text("已提交")
                expect(button(panel, submit_label)).to_have_count(0)
                rec["id"] = req["id"]
                if retry:
                    link = panel.get_by_role("link", name="查看新申请", exact=True)
                    expect(link).to_be_visible()
                    rec["newReceipt"] = link.get_attribute("href")
                    query = parse_qs(urlsplit(rec["newReceipt"]).fragment.partition("?")[2])
                    require(query.get("requestId") == [req["id"]], "wrong receipt link")
            if retry:
                capture("sent", teacher, panel)
            with stage(f"office-review-{turn}", "office") as rec:
                if turn == 1:
                    act("打开申请审核", office.goto, base + "/#/campus/requests?view=inbox")
                else:
                    act("刷新申请审核", office.locator(".ac-refresh").click)
                card = office.locator(".ac-request").filter(has_text=reason)
                expect(card).to_have_count(1)
                for value in (COURSE, course["teacher"], "待教务审核", "crs_01"):
                    expect(card).to_contain_text(value)
                rec["header"] = card.locator("header").inner_text()
                rec["weeks"] = check_weeks(card.locator("[data-weekly-request] li"), rows)
                note = "已核对三周实验室开放时间，同意补课"
                act("填写办理意见", card.locator("[name=note]").fill, note)
            capture(f"review-{turn}", office, card)
        else:
            item["transfers"].append(dict(direction="teacher-office", turn=turn, characters=len(text),
                                          sha256=draft_hash))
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
            require(sessions() == baseline, "preview or submission changed persisted schedule")
            verify_desk()
        if turn == 1 and item["lateBooking"]:
            with stage("inject-late-booking", "fixture"):
                control("POST", "schedule/sessions", dict(kind="CLASS", rows=[LATE]))
                occupied = sessions()
                require(compare(baseline, occupied, [LATE])["savedCorrect"], "incorrect late booking")
                baseline = occupied
            if online:
                with stage("office-approval-blocked", "office") as rec:
                    rec["failure"] = decide("通过", note, 409)
                    require([c["row"] for c in rec["failure"]["conflicts"]] == [3], "wrong approval collision row")
                    alert = office.locator(".ac-message[role=alert]")
                    for value in (DAYS[2], "同一教室", "教师时间冲突"):
                        expect(alert).to_contain_text(value)
                    rec["visibleReason"] = alert.inner_text()
                    expect(card).to_contain_text("待教务审核")
                    expect(card.locator("[name=note]")).to_have_value(note)
                    expect(button(card, "驳回")).to_be_enabled()
                capture("blocked", office, alert)
            else:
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
                verify_desk()
                verify_members()
                item["rejectionUnchanged"] = True
            if online:
                with stage("office-reject", "office"):
                    feedback = "第三周 1 月 26 日教室和教师时间冲突，请重新排课。"
                    act("改填驳回意见", card.locator("[name=note]").fill, feedback)
                    decide("驳回", feedback, 200)
                    expect(card).to_contain_text("已驳回")
                    expect(card).to_contain_text(feedback)
                with stage("teacher-read-rejection", "teacher") as rec:
                    act("查看申请或撤回", panel.get_by_role("link", name="查看申请或撤回").click)
                    decision = teacher.locator(".ac-request").filter(has_text=reason)
                    expect(decision).to_contain_text("已驳回")
                    expect(decision).to_contain_text(feedback)
                    rec["visibleReason"] = decision.inner_text()
                if guided:
                    capture("rejected", teacher, decision)
                with stage("check-rejected", "fixture"):
                    verify_desk()
                    require(sessions() == baseline, "rejection wrote sessions")
        else:
            if online:
                with stage("office-approved", "office") as rec:
                    rec["decision"] = decide("通过", note, 200)
                    expect(card).to_contain_text("已通过")
                    expect(card).to_contain_text(note)
                    expect(button(card, "通过")).to_have_count(0)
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
                require(delta["savedCorrect"], "wrong times or original schedule changed")
                if not online:
                    require(set(result["saved"]) == {s["sessionId"] for s in delta["added"]}, "wrong saved ids")
                verify_members()
                verify_desk()
                verify_desk(teacher)
                if online and item["lateBooking"]:
                    old, new = item["applications"]
                    require(old["id"] != new["id"] and old["status"] == "REJECTED" and new["status"] == "APPROVED",
                            "original rejection or new approval was lost")
                    item["rejectedHistoryIntact"] = True
                item["attendance"] = []
                for entry in delta["added"]:
                    roll = control(path="schedule/attendance/" + entry["sessionId"], page=teacher)
                    observed = sorted(m["studentId"] for m in roll["students"])
                    require(observed == ids and not roll["rollTaken"], "wrong attendance roster")
                    item["attendance"].append(dict(date=entry["date"], sessionId=entry["sessionId"], memberIds=observed))

    for role, page in (("teacher", teacher), ("student", student)):
        with stage(role + "-readback", role):
            if page is student or guided:
                act("打开课表", visit, page, base, "timetable")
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
    first = [200] * 3 + [409] + ([200] if online else [])
    require(statuses == (first if item["lateBooking"] else []) + [200] * (5 if guided else 4), "unexpected POSTs")
    require(all(r["status"] == 200 for r in item["requests"] if r["method"] == "GET"), "unexpected GETs")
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
    parser.add_argument("--sha256", required=True, type=str.lower)
    args = parser.parse_args()
    jar = args.jar.resolve(strict=True)
    assert_runtime_fixture_free(jar)
    digest = package_digest(jar)
    require(digest == args.sha256, "wrong package SHA-256")
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    attempts = [dict(mode=mode, lateBooking=late, passed=False, stage="pending")
                for late in (True, False) for mode in ("online", "manual")]
    attempts.append(dict(mode="guided", lateBooking=True, passed=False, stage="pending"))
    data = dict(study="scripted-round7", tools="backend/tools",
                helpers={name: package_digest(TOOLS / name) for name in
                         ("schedule_ui_test.py", "local_test_server.py", "weekly_trial.py")}, humanAttempts=0, humanCommunicationMs=None,
                createdUtc=datetime.now(timezone.utc).isoformat(), jarSha256=digest,
                toolSha256=package_digest(Path(__file__)), fixtureSha256=package_digest(FIXTURE),
                blocks=BLOCKS, lateBooking=LATE, initial=INITIAL, revised=REVISED, attempts=attempts,
                notes=["前四次先抢占再正常，每组站内后清单。第五次站内抢占后从回执重提。每次启动新的临时 H2 JVM，串行执行，一个 Edge，三角色隔离上下文。",
                       "guided 路径保留两次整单预检和中间查询。提交后教师仍在回执页，读回前另计打开课表的动作和请求。",
                       "一次导航、刷新、点击、选项选择或整段填写各算一动作。读取及断言、默认值和测试布置不计动作。",
                       "清单组的教师只读框原文由脚本内存传给教务。该组退回由脚本读教务冲突文字后切回原教师页面，未测试真实消息、收发等待或系统剪贴板。",
                       "totals 为页面阶段墙钟毫秒之和，包括自动等待和脚本核对。teacher、office 均截至保存，throughReadback 另含师生重载与核对。",
                       "wallThrough* 从教师打开课表起计，包含途中布置和直查。启动、登录、初始布置均在计时前。无人工操作或沟通耗时数据。",
                       "requests 只记三端页面 /api/schedule 和 /api/academic 及子路径，归入发起时的阶段，耗时到响应头。直接布置与核验请求另列 controls。",
                       "失败时保留中止阶段及尝试动作，totals 仅为已执行部分。预期 409 由服务拒绝整批，站内组另测待审、驳回、教师读回、重新建单。截图与直查按 fixture 记录，不计入 totals。"])

    def write():
        data.update(passed=sum(r["passed"] for r in attempts),
                    failed=sum(r["stage"] != "pending" and not r["passed"] for r in attempts))
        (out / "comparison.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    write()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge", headless=True)
        data["edge"] = browser.version
        expect.set_options(timeout=12000)
        for item in attempts:
            item["stage"] = "startup"
            write()
            print(item["mode"], "lateBooking", item["lateBooking"], flush=True)
            try:
                require(package_digest(jar) == digest, "JAR changed")
                with tempfile.TemporaryDirectory(dir=out) as tmp:
                    copy = Path(shutil.copyfile(jar, Path(tmp) / jar.name))
                    require(package_digest(copy) == digest, "copy mismatch")
                    with test_server(verification_fixture=True, jar=copy) as base:
                        require(base.startswith("http://127.0.0.1:"), "outside isolated JVM")
                        item["stage"] = "setup"
                        run(browser, base, item, out)
                    require(package_digest(copy) == digest, "copy changed")
                require(package_digest(jar) == digest, "JAR changed during exercise")
                item["passed"] = True
            except Exception as exc:
                item["error"] = type(exc).__name__
                item["frames"] = [[Path(f.filename).name, f.lineno] for f in traceback.extract_tb(exc.__traceback__)[:6]]
                item["detail"] = str(exc)[:700]
                for index, context in enumerate(browser.contexts):
                    for page in context.pages:
                        try:
                            page.screenshot(path=out / f"failure-{item['mode']}-{item['lateBooking']}-{index}.png")
                        except Exception as screenshot_error:
                            item.setdefault("screenshotErrors", []).append(str(screenshot_error)[:130])
                print(item["stage"], item["error"], item["frames"], item.get("detail", ""), flush=True)
            finally:
                summarize(item)
                write()
                for context in list(browser.contexts):
                    context.close()
                print(item["totals"], flush=True)
        browser.close()
    require(data["passed"] == len(attempts), "incomplete handoff exercise")
    print("PASS 5/5 scripted handoffs, 0 human attempts")


if __name__ == "__main__":
    main()


