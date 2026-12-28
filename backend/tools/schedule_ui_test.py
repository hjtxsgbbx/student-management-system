"""Run with SMS_TEST_JAR set to a freshly packaged jar and pytest tools/schedule_ui_test.py.

All writes target a new JVM on its own loopback port with a temporary fixture (H2 or disposable MySQL).
"""
from contextlib import ExitStack

import pytest
from playwright.sync_api import expect

from e2e_test import browser  # noqa: F401
from e2e_test import route_steps
from enterprise_ui_test import login
from campus_test_server import campus_engine, campus_server  # noqa: F401


@pytest.fixture(scope="module")
def schedule_base(campus_engine):
    with campus_server(campus_engine) as base:
        yield base


@pytest.fixture
def signed_in(browser, schedule_base):
    errors = []
    with ExitStack() as stack:
        def create(user):
            context = browser.new_context(viewport={"width": 1366, "height": 870})
            stack.callback(context.close)
            page = context.new_page()
            page.set_default_timeout(10_000)
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(schedule_base + "/#/login")
            login(page, (user, "123456"))
            return page

        yield create
        assert not errors, errors


def visit(page, base, tab):
    page.goto(f"{base}/#/campus/{tab}")
    expect(page.locator(f'.edu[data-area="{tab}"] .sc-view')).to_be_visible()


def button(scope, name):
    return scope.get_by_role("button", name=name, exact=True)


def test_teacher_schedules_two_weeks_and_moves_only_one(signed_in, schedule_base):
    page = signed_in("teacher01")
    visit(page, schedule_base, "timetable")
    page.locator("summary").filter(has_text="登记教室").click()
    form = page.locator("[data-room]")
    form.locator("[name=name]").fill("图文实训室")
    form.locator("[name=capacity]").fill("48")
    with page.expect_response("**/api/schedule/rooms") as result:
        button(form, "登记教室").click()
    assert result.value.ok
    room_id = result.value.json()["roomId"]
    button(page, "新增安排").click()
    editor = page.locator(".sc-editor")
    editor.locator("[name=courseId]").select_option("crs_01")
    editor.locator("[name=roomId]").select_option(room_id)
    editor.locator("[name=date]").fill("2026-11-16")
    editor.locator("[name=weeks]").fill("2")
    button(editor, "保存安排").click()
    listing = page.locator("[data-list]")
    expect(listing).to_contain_text("2026-11-23")
    first = listing.get_by_role("row").filter(has_text="2026-11-16")
    expect(page.locator('[data-date="2026-11-23"] .time-band i')).to_have_count(1)
    page.locator('[data-date="2026-11-23"]').click()
    expect(page.locator('.sc-dates svg.ink-day:visible')).to_have_count(1)
    expect(first).to_have_count(0)
    expect(listing).to_contain_text("2026-11-23")
    page.locator('[data-week]').select_option("2026-11-16")
    expect(listing).not_to_contain_text("2026-11-23")
    page.locator('[data-week]').select_option("")
    expect(page.locator('.sc-dates [data-date=""]')).to_have_attribute("aria-pressed", "true")
    expect(first).to_contain_text("图文实训室")
    button(first, "调课").click()
    editor.locator("[name=date]").fill("2026-11-17")
    button(editor, "仅调整本次").click()
    expect(listing).to_contain_text("2026-11-17")
    expect(listing).to_contain_text("2026-11-23")
    expect(first).to_have_count(0)


def test_leave_roll_call_and_correction_preserve_private_records(signed_in, schedule_base):
    student = signed_in("s2026010101")
    teacher = signed_in("teacher01")
    visit(student, schedule_base, "attendance")
    student.locator(".sc-select select").select_option("class_01")
    mine = student.locator("[data-roster]")
    mine.locator("summary").filter(has_text="申请请假").click()
    mine.locator("input[name=reason]").fill("参加技能竞赛")
    button(mine, "提交").click()
    expect(mine).to_contain_text("待审批")
    visit(teacher, schedule_base, "attendance")
    teacher.locator(".sc-select select").select_option("class_01")
    roster = teacher.locator("[data-roster]")
    applicant = roster.get_by_role("row").filter(has_text="张伟")
    expect(applicant).to_contain_text("参加技能竞赛")
    button(applicant, "批准").click()
    expect(applicant).to_contain_text("已准假")
    other = roster.get_by_role("row").filter(has_text="李静").first
    expect(other).to_contain_text("未点名")
    form = other.locator("form")
    student_id = form.get_attribute("data-student")
    version = int(form.get_attribute("data-version"))
    with teacher.expect_response(lambda r: r.url.endswith("/attendance/class_01")
                                 and r.request.method == "POST", timeout=10000) as mark:
        button(other, "缺勤").click()
    response = mark.value
    payload = response.request.post_data_json
    assert (payload["studentId"], payload["version"], payload["mark"]) == (student_id, version, "ABSENT")
    assert response.status == 200, (response.status, response.json().get("error"))
    state, = [line for line in response.json()["students"] if line["studentId"] == student_id]
    assert (state["mark"], state["version"]) == ("ABSENT", version + 1)
    expect(form).to_have_attribute("data-version", str(version + 1))
    expect(other.locator('.sc-roll-check')).to_be_visible()
    other.locator("summary").filter(has_text="补签").click()
    other.locator("input[name=reason]").fill("核对签到册")
    button(other, "提交").click()
    expect(roster).to_contain_text("核对签到册")
    student.reload()
    student.locator(".sc-select select").select_option("class_01")
    expect(mine).to_contain_text("已准假")
    expect(mine).not_to_contain_text("李静")
    expect(mine).not_to_contain_text("核对签到册")


def test_roll_call_preserves_unsent_reasons_and_isolates_stale_corrections(browser):
    # Use a fresh lesson for both teacher sessions. The other cases have already changed the seed roster.
    with campus_server(None) as base, ExitStack() as stack:
        def open_roll(user):
            context = browser.new_context(viewport={"width": 1366, "height": 870})
            stack.callback(context.close)
            page = context.new_page()
            page.set_default_timeout(10000)
            page.goto(base + "/#/login")
            login(page, (user, "123456"))
            visit(page, base, "attendance")
            page.locator(".sc-select select").select_option("class_01")
            expect(page.locator('[data-roster] form').first).to_be_visible()
            return page

        def row(tab, index):
            return tab.locator(f'[data-roster] form[data-student="stu_010{index}"]')

        def write(tab, student, action, status=200):
            with tab.expect_response(lambda r: r.url.endswith("/attendance/class_01")
                                     and r.request.method == "POST") as saved:
                button(row(tab, student), action).click()
            assert saved.value.status == status
            return saved.value

        teacher = open_roll("teacher01")
        first = row(teacher, 1)
        reason = first.locator("input[name=reason]")
        note = "手写签到册第 3 页 <需核实>"
        write(teacher, 1, "缺勤")
        first.locator("summary").filter(has_text="补签").click()
        reason.fill(note)
        draft_input = reason.element_handle()
        expect(teacher.locator(".sc-draft-note")).to_contain_text("1 份理由未提交")
        unrelated = write(teacher, 2, "缺勤")
        assert note not in unrelated.request.post_data
        expect(row(teacher, 2).locator("summary")).to_have_text("补签")
        expect(reason).to_have_value(note)
        expect(reason).to_be_visible()
        assert draft_input.evaluate("field => field.isConnected"), "Another mark replaced the pending editor"

        # Switching lessons must not attach an unsent draft to another roll call.
        selector = teacher.locator(".sc-select select")
        selector.select_option("class_02")
        expect(button(first, "出勤")).to_be_visible()
        expect(teacher.locator('[data-roster]')).not_to_contain_text(note)
        expect(reason).to_have_count(0)
        selector.select_option("class_01")
        expect(reason).to_have_value(note)
        write(teacher, 1, "提交")
        expect(teacher.locator("[data-roster]")).to_contain_text(note)
        expect(first.locator("summary")).to_have_text("更正为缺勤")
        expect(reason).to_have_value("")

        # A competing correction changes the meaning of the button. Never move draft text to that action.
        second = row(teacher, 2)
        second.locator("summary").click()
        second.locator("input").fill("草稿 <b>保留</b>")
        other = open_roll("teacher01")
        row(other, 2).locator("summary").click()
        row(other, 2).locator("input").fill("核验扫描件")
        write(other, 2, "提交")
        stale = write(teacher, 2, "提交", 409)
        assert stale.json()["error"] == "STALE_ATTENDANCE"
        expect(second.locator("summary")).to_have_text("更正为缺勤")
        expect(second.locator("input")).to_have_value("")
        retained = teacher.locator("[data-held-reason]")
        expect(retained).to_contain_text("草稿 <b>保留</b>")
        expect(retained.locator("b")).to_have_count(0)
        expect(teacher.locator("[data-roster]")).to_contain_text("核验扫描件")
        button(retained, "放弃这份草稿").click()
        expect(retained).to_have_count(0)
        other.reload()
        other.locator(".sc-select select").select_option("class_01")
        expect(other.locator("[data-roster]")).to_contain_text("核验扫描件")
        expect(other.locator("[data-roster]")).not_to_contain_text("草稿")
        student = open_roll("s2026010101")
        expect(student.locator("[data-roster]")).to_contain_text(note)
        expect(student.locator("[data-roster]")).not_to_contain_text("核验扫描件")


def test_attendance_pending_mark_locks_other_edits_and_recovers_on_error(browser):
    with campus_server(None) as base, browser.new_context(viewport={"width":320, "height":720}) as context:
        page = context.new_page()
        page.set_default_timeout(10000)
        page.goto(base + "/#/login")
        login(page, ("teacher01", "123456"))
        visit(page, base, "attendance")
        select = page.locator(".sc-select select")
        select.select_option("class_01")
        roster = page.locator("[data-roster]")
        first = roster.locator('form[data-student="stu_0101"]')
        second = roster.locator('form[data-student="stu_0102"]')
        button(first, "缺勤").click()
        first.locator("summary").filter(has_text="补签").click()
        first.locator("input").fill("核验学生活动证明")
        endpoint = base + "/api/schedule/attendance/class_01"
        during = []

        def interrupt_save(route):
            # Inspect the live DOM inside the interception, before failing this single POST.
            try:
                during.append((select.is_disabled(), first.locator("input").is_disabled(),
                               button(second, "缺勤").is_disabled(),
                               page.locator("[data-attendance-status]").all_text_contents()))
            finally:
                route.abort("failed")

        page.route(endpoint, interrupt_save, times=1)
        with page.expect_event("requestfailed", predicate=lambda r: r.url == endpoint and r.method == "POST"):
            button(first, "提交").click()
        assert len(during) == 1
        assert during[0][:3] == (True, True, True)
        assert len(during[0][3]) == 1 and "正在保存" in during[0][3][0]
        expect(select).to_be_enabled()
        expect(first.locator("input")).to_be_enabled()
        expect(first.locator("input")).to_have_value("核验学生活动证明")
        expect(button(second,"缺勤")).to_be_enabled()
        expect(page.locator("[data-attendance-status]")).to_contain_text("核对")
        with page.expect_response(endpoint) as saved:
            button(first, "提交").click()
        assert saved.value.status == 200
        expect(roster).to_contain_text("核验学生活动证明")
        expect(first.locator("summary")).to_have_text("更正为缺勤")
        expect(page.locator("[data-attendance-status]")).not_to_contain_text("正在保存")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")


def test_admin_import_preflight_rechecks_and_commits(signed_in, schedule_base):
    admin = signed_in("admin01")
    visit(admin, schedule_base, "exams")
    admin.locator("summary").filter(has_text="批量导入考试安排").click()
    batch = admin.locator("[data-batch]")
    raw = batch.locator("textarea")
    raw.fill("crs_02,2027-01-08,09:30,10:00,明德楼 302")
    button(batch, "检查冲突").click()
    expect(admin.locator("[data-errors]")).to_contain_text("同一教室")
    expect(admin.locator("[data-errors]")).to_contain_text("名学生时间冲突")
    submit = button(batch, "确认导入")
    expect(submit).to_be_disabled()
    raw.fill("crs_02\t2027-01-10\t09:00\t10:30\t知行楼 201")
    button(batch, "检查冲突").click()
    expect(submit).to_be_enabled()
    raw.fill("crs_02\t2027-01-10\t09:00\t11:00\t知行楼 201")
    expect(submit).to_be_disabled()
    button(batch, "检查冲突").click()
    submit.click()
    expect(admin.locator("[data-list]")).to_contain_text("2027-01-10")
    pupil = signed_in("s2026010101")
    visit(pupil, schedule_base, "exams")
    expect(pupil.locator("[data-list]")).to_contain_text("2027-01-10")
    expect(pupil.locator("[data-move]")).to_have_count(0)


def test_students_wait_for_one_place_and_receive_it_on_withdrawal(signed_in, schedule_base):
    admin = signed_in("admin01")

    def seed(endpoint, data):
        result = admin.request.post(schedule_base + "/api/campus/" + endpoint, data=data,
                                    headers=admin.evaluate("Store.headers()"))
        assert result.ok, result.status
        return result.json()

    term = seed("terms", {"title": "选课验收学期", "start": "2020-01-01", "end": "2099-12-31"})
    course = seed("offerings", {"termId": term["termId"], "code": "UX-2026", "name": "影像工作坊",
                                "credits": 2, "capacity": 1, "teacherId": "t_01"})
    first = signed_in("s2026010101")
    second = signed_in("s2026010102")
    row = f'tr[data-course="{course["courseId"]}"]'
    visit(first, schedule_base, "enroll")
    button(first.locator(row), "选课").click()
    expect(button(first.locator(row), "退课")).to_be_visible()
    expect(first.locator(row)).to_be_focused()
    visit(second, schedule_base, "enroll")
    expect(second.locator(row)).to_contain_text("预计候补第 1 位")
    button(second.locator(row), "申请候补").click()
    expect(second.locator(row)).to_contain_text("我的位置 · 第 1 位")
    expect(second.locator(row)).to_be_focused()
    expect(second.locator(".updated-seats")).to_have_count(1)
    button(first.locator(row), "退课").click()
    button(first.locator(row), "确认退课").click()
    expect(button(first.locator(row), "申请候补")).to_be_visible()
    second.reload()
    expect(button(second.locator(row), "退课")).to_be_visible()
    second.set_viewport_size({"width": 360, "height": 780})
    for tab in ("timetable", "attendance", "exams", "enroll"):
        visit(second, schedule_base, tab)
        assert second.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert second.locator(".sc-view").evaluate("el => el.scrollWidth <= el.clientWidth + 1")


def test_mobile_enrollment_identity_and_seats_precede_rules(signed_in, schedule_base):
    page = signed_in("s2026010101")
    page.set_viewport_size({"width": 320, "height": 568})
    visit(page, schedule_base, "enroll")
    first = page.locator("tr[data-course]").first
    status = first.locator(".sc-seat-status")
    expect(status).to_be_visible()
    for element in (first.locator("b").first, status):
        sample = element.evaluate("""el => {
            const r = el.getBoundingClientRect();
            const hit = document.elementFromPoint(r.x+r.width/2, r.bottom-2);
            return {text:el.innerText, hit:hit?.tagName+'.'+hit?.className, rect:r.toJSON(),
                    lines:el.getClientRects().length,
                    ok:r.top >= 0 && r.bottom <= innerHeight && el.contains(hit)};
        }""")
        assert sample['ok'], sample
    page.locator(".sc-rules summary").press("Enter")
    expect(page.locator(".sc-rules p").first).to_be_visible()


def test_conflict_in_second_week_to_student_timetable(signed_in):
    teacher = signed_in("teacher01")
    teacher.locator(".campus-nav:visible").first.click()
    teacher.locator('.service-toggle').click()
    teacher.locator('.edu-side-link[href="#/campus/timetable"]').click()
    button(teacher, "新增安排").click()
    editor = teacher.locator(".sc-editor")
    editor.locator("[name=courseId]").select_option("crs_01")
    editor.locator("[name=roomId]").select_option("rm_a")
    editor.locator("[name=date]").fill("2026-12-07")
    editor.locator("[name=weeks]").fill("2")
    with teacher.expect_response("**/api/schedule/sessions") as response:
        button(editor, "保存安排").click()
    assert response.value.status == 409
    choices = editor.locator("[data-slot]")
    expect(choices).to_have_count(3)
    expect(teacher.locator("[data-errors]")).to_contain_text("同一教室")
    expect(editor.locator(".slot-conflict")).to_contain_text("第 2 周（2026-12-14）")
    expect(editor.locator(".slot-conflict")).to_contain_text("本次未保存")
    expect(editor.locator(".weekly-checks li")).to_have_count(2)
    expect(editor.locator(".weekly-checks .clash")).to_have_count(1)
    expect(editor.locator(".weekly-checks .clash")).to_contain_text("第 2 周")
    expect(choices.first).to_contain_text("10:30–12:00")
    expect(editor.locator("[data-slots]")).to_contain_text("连续 2 周")
    expect(choices.last).to_contain_text("12:00–13:30")
    expect(editor.locator(".slot-coverage")).to_contain_text("互不重叠")
    button(editor, "少调时间").click()
    expect(choices.last).to_contain_text("10:45–12:15")
    expect(editor.locator(".slot-coverage")).to_contain_text("75 分钟")
    button(editor, "原教室").click()
    expect(editor.locator(".slot-options")).not_to_contain_text("换教室")
    timeline = editor.locator("[data-timeline]")
    timeline.locator("summary").click()
    expect(timeline.locator("[data-start]")).to_have_count(25)
    expect(timeline.locator('[data-start="09:15"]')).to_contain_text("第 2 周冲突", timeout=2000)
    timeline.locator('[data-start="09:15"]').click()
    expect(timeline.locator("[role=status]")).to_contain_text("第 2 周（2026-12-14）")
    expect(timeline.locator("[data-adopt]")).to_be_disabled()
    expect(editor.locator("[name=start]")).to_have_value("09:00")
    timeline.locator('[data-start="11:15"]').click()
    expect(timeline.locator("[role=status]")).to_contain_text("连续 2 周均可用")
    timeline.locator("[data-adopt]").press("Enter")
    expect(editor.locator("[name=start]")).to_have_value("11:15")
    expect(editor.locator("[name=end]")).to_have_value("12:45")
    button(editor, "撤销回填").click()
    expect(choices).to_have_count(3)
    timeline.locator("summary").click()
    button(editor, "错开时段").click()
    expect(editor.locator("[name=start]")).to_have_value("09:00")
    choices.last.focus()
    expect(editor.locator(".slot-track.is-active")).to_contain_text("12:00")
    choices.last.press("Enter")
    expect(editor.locator("[name=start]")).to_have_value("12:00")
    button(editor, "撤销回填").click()
    expect(editor.locator("[name=start]")).to_have_value("09:00")
    expect(choices).to_have_count(3)
    timeline.locator("summary").click()
    expect(timeline.locator(".room-grid")).to_be_visible()
    for width in (390, 320):
        teacher.set_viewport_size({"width": width, "height": 800})
        assert teacher.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert editor.locator(".slot-finder").evaluate("el => el.scrollWidth <= el.clientWidth + 1")
        assert timeline.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
        button(editor, "少调时间").click()
        expect(editor.locator(".slot-coverage")).to_contain_text("75 分钟")
        button(editor, "错开时段").click()
    editor.locator("[name=weeks]").fill("1")
    expect(choices).to_have_count(0)
    button(editor, "查找可用时段").click()
    expect(choices.first).to_contain_text("时间不变")
    editor.locator("[name=weeks]").fill("2")
    button(editor, "查找可用时段").click()
    expect(choices.first).to_contain_text("10:30–12:00")
    choices.first.click()
    expect(editor.locator("[name=start]")).to_have_value("10:30")
    expect(editor.locator(".slot-plot")).to_be_in_viewport(ratio=1)
    expect(teacher.locator("[data-list]")).not_to_contain_text("2026-12-07")
    button(editor, "保存安排").click()
    expect(teacher.locator("[data-list]")).to_contain_text("2026-12-07")
    teacher.reload()
    pupil = signed_in("s2026010101")
    pupil.locator(".campus-nav:visible").first.click()
    pupil.locator('.edu-side-link[href="#/campus/timetable"]').click()
    for page in (teacher, pupil):
        saved = page.locator("[data-list] tr").filter(has_text="10:30–12:00")
        expect(saved).to_have_count(2)
        for day in ("2026-12-07", "2026-12-14"):
            expect(saved.filter(has_text=day)).to_contain_text("明德楼 302")
    expect(pupil.locator("[data-new], [data-move]")).to_have_count(0)


def test_filtered_catalog_lazy_times_and_leave_archive(signed_in, schedule_base):
    admin = signed_in("admin01")

    def seed(path, data):
        result = admin.request.post(schedule_base + "/api/" + path, data=data,
                                    headers=admin.evaluate("Store.headers()"))
        assert result.ok, result.status
        return result.json()

    term = seed("campus/terms", {"title": "选课窗口验收", "start": "2020-01-01", "end": "2099-12-31"})
    common = {"termId": term["termId"], "credits": 2, "capacity": 5, "teacherId": "t_01"}
    future = seed("campus/offerings", dict(common, code="LAB-01", name="材料实训", addOpensOn="2098-01-01"))
    seed("academic/lotteries", dict(courseId=future["courseId"], expectedCode="LAB-01",
                                   expectedRevision=0, expectedTeacherId="t_01", closesOn="2098-01-05"))
    course = seed("campus/offerings", dict(common, code="LAB-02", name="遥感实训"))["courseId"]
    lesson = seed("schedule/sessions", {"kind": "CLASS", "rows": [
        {"courseId": course, "date": "2030-06-19", "start": "09:00", "end": "10:00", "roomId": "rm_a"}
    ]})["saved"][0]

    student = signed_in("s2026010103")
    catalog = schedule_base + "/#/campus/enroll?size=1"
    student.goto(catalog)
    form = student.locator("[data-catalog]")
    form.locator("[name=termId]").select_option(term["termId"])
    expect(student.locator("tr[data-course]")).to_contain_text("2098-01-01 开放")
    expect(student.locator("[data-enroll=join]")).to_have_count(0)
    student.get_by_role("link", name="预选与抽签", exact=True).click()
    draw = student.locator(".ac-draw").filter(has_text="材料实训")
    expect(draw).to_contain_text("2098-01-01 开放")
    expect(draw).to_contain_text("尚未开放")
    expect(button(draw, "参加预选")).to_be_disabled()
    student.go_back()
    expect(form.locator("[name=termId]")).to_have_value(term["termId"])
    button(student, "下一页").click()
    row = student.locator(f'tr[data-course="{course}"]')
    expect(row).to_be_visible()
    button(student, "上一页").click()
    expect(row).to_have_count(0)
    form.locator("[name=q]").fill("lab-02")
    button(form, "查询").click()
    expect(row).to_be_visible()
    expect(row).not_to_contain_text("2030-06-19")
    with student.expect_response(f"**/api/schedule/enroll/{course}/sessions") as result:
        row.locator("summary").click()
    assert result.value.ok
    expect(row).to_contain_text("2030-06-19")
    button(row, "选课").click()
    expect(button(row, "退课")).to_be_visible()
    expect(form.locator("[name=q]")).to_have_value("lab-02")

    student.goto(schedule_base + "/#/campus/attendance?session=" + lesson)
    mine = student.locator("[data-roster]")
    mine.locator("summary").filter(has_text="申请请假").click()
    mine.locator("input[name=reason]").fill("校外调研")
    button(mine, "提交").click()
    expect(mine).to_contain_text("待审批")
    student.goto(catalog + "&q=LAB-02")
    button(row, "退课").click()
    button(row, "确认退课").click()
    expect(button(row, "选课")).to_be_visible()

    teacher = signed_in("teacher01")
    teacher.goto(schedule_base + "/#/campus/attendance?session=" + lesson)
    archive = teacher.locator(".sc-archive")
    expect(archive).to_be_visible()
    expect(teacher.locator("[data-roster] form[data-student]")).to_have_count(0)
    archive.locator("summary").click()
    expect(archive).to_contain_text("校外调研")
    teacher.goto(schedule_base + "/#/campus/requests?view=apply")
    teacher.locator("[name=kind]").select_option("CANCEL")
    option = teacher.locator(f'[name=sessionId] option[value="{lesson}"]')
    # Playwright 1.58 can retarget disabled checks inside a label to its select.
    expect(option).to_have_js_property("disabled", True)
    expect(option).to_contain_text("请假归档")
    teacher.locator("[name=kind]").select_option("MOVE")
    expect(option).to_have_js_property("disabled", False)
    teacher.locator("[name=sessionId]").select_option(lesson)
    expect(teacher.locator("[name=sessionId]")).to_have_value(lesson)
    teacher.goto(schedule_base + "/#/campus/timetable?session=" + lesson)
    button(teacher.locator(".decision-dialog[open]"), "确认").click()
    teacher.locator(f'[data-move="{lesson}"]').click()
    editor = teacher.locator(".sc-editor")
    editor.locator("[name=date]").fill("2030-06-20")
    button(editor, "仅调整本次").click()
    expect(teacher.locator("[data-list]")).to_contain_text("2030-06-20")


def test_switch_sections_from_filtered_target_retains_original_seat_on_race(signed_in, schedule_base):
    admin = signed_in("admin01")

    def seed(endpoint, data):
        result = admin.request.post(schedule_base + "/api/campus/" + endpoint, data=data,
                                    headers=admin.evaluate("Store.headers()"))
        assert result.ok, result.status
        return result.json()

    term = seed("terms", {"title": "平行班换班验收", "start": "2020-01-01", "end": "2099-12-31"})
    common = {"termId": term["termId"], "code": "SWAP-1", "name": "植物图鉴", "credits": 2, "capacity": 1}
    source = seed("offerings", dict(common, teacherId="t_01"))["courseId"]
    target = seed("offerings", dict(common, teacherId="t_02"))["courseId"]
    student = signed_in("s2026010101")
    rival = signed_in("s2026010102")
    catalog = schedule_base + "/#/campus/enroll?size=1&q="
    original = student.locator(f'tr[data-course="{source}"]')
    row = student.locator(f'tr[data-course="{target}"]')
    competing = rival.locator(f'tr[data-course="{target}"]')
    student.goto(catalog + source)
    button(original, "选课").click()
    expect(button(original, "退课")).to_be_visible()
    student.goto(catalog + target)
    expect(row).to_contain_text(source)
    expect(row).to_contain_text("换班失败保留原席，不会新增候补")
    expect(original).to_have_count(0)
    button(row, "换到此班").click()
    expect(row).to_contain_text("未点名课次的请假")
    button(row, "保留原班").click()
    button(row, "换到此班").click()
    rival.goto(catalog + target)
    button(competing, "选课").click()
    expect(button(competing, "退课")).to_be_visible()
    with student.expect_response(lambda r: r.request.method == "POST" and
                                 f"/api/schedule/enroll/{target}?" in r.url and
                                 f"replaceCourseId={source}" in r.url and "expectedRevision=" in r.url) as response:
        button(row, "确认换班").click()
    assert response.value.status == 409
    expect(student.locator("#toast-host")).to_contain_text("原班")
    expect(row).to_contain_text("已满额")
    expect(button(row, "申请候补")).to_have_count(0)
    student.goto(catalog + source)
    expect(button(original, "退课")).to_be_visible()
    button(competing, "退课").click()
    button(competing, "确认退课").click()
    expect(button(competing, "选课")).to_be_visible()
    student.goto(catalog + target)
    student.set_viewport_size({"width": 360, "height": 780})
    button(row, "换到此班").press("Enter")
    expect(button(row, "确认换班")).to_be_focused()
    expect(row.locator(".sc-switch")).to_contain_text("原班")
    expect(row.locator(".sc-switch")).to_contain_text("目标班")
    expect(row.locator(".sc-switch")).to_contain_text("余")
    assert student.locator(".sc-view").evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    button(row, "确认换班").press("Enter")
    expect(button(row, "退课")).to_be_visible()
    expect(row.locator("[data-joined]")).to_contain_text("已选")
    expect(row).to_be_focused()
    student.goto(catalog + source)
    expect(original).to_contain_text(target)
    expect(button(original, "退课")).to_have_count(0)


def test_revised_lottery_course_accepts_versioned_conflict_request(signed_in, schedule_base):
    admin, student = signed_in("admin01"), signed_in("s2026010103")

    def api(page, method, path, **data):
        response = page.request.fetch(schedule_base + "/api/" + path, method=method, data=data or None,
                                      headers=page.evaluate("Store.headers()"))
        assert response.ok, (path, response.status, response.text())
        return response.json()

    term = api(admin, "POST", "campus/terms", title="抽签冲突验收", start="2020-01-01", end="2099-12-31")
    api(admin, "PUT", "academic/policies", **term, version=0, allowConflict=True)
    for code, teacher, room in (("LOT-A", "t_01", "rm_a"), ("LOT-B", "t_02", "rm_b")):
        course = api(admin, "POST", "campus/offerings", **term, code=code, name="绘画" + code,
                     teacherId=teacher, credits=2, capacity=10)["courseId"]
        if code == "LOT-B":
            api(admin, "PUT", "campus/offerings/" + course, revision=0, expectedTeacherId=teacher,
                code=code, name="绘画选修")
        slot = dict(courseId=course, date="2036-04-09", start="10:00", end="11:00", roomId=room)
        api(admin, "POST", "schedule/sessions", kind="CLASS", rows=[slot])
        if code == "LOT-A":
            original = course
            api(student, "POST", "schedule/enroll/" + course)
    api(admin, "POST", "academic/lotteries", courseId=course, expectedTeacherId="t_02",
        expectedCode="LOT-B", expectedRevision=1, closesOn="2098-01-05")
    student.goto(schedule_base + "/#/campus/enroll?q=" + course)
    row = student.locator(f'tr[data-course="{course}"]')
    expect(row.get_by_role("link", name="预选与抽签")).to_be_visible()
    row.get_by_role("link", name="申请冲突选课").click()
    student.locator(".ac-form [name=reason]").fill("预选时段冲突")
    with student.expect_response("**/api/academic/requests") as sent:
        button(student.locator(".ac-form"), "提交申请").click()
    assert sent.value.ok and sent.value.request.post_data_json["expectedRevision"] == 1
    expect(student.locator(".ac-request").filter(has_text="预选时段冲突")).to_contain_text("开课编号 " + course)
    api(admin, "POST", "academic/requests/" + sent.value.json()["id"] + "/decision",
        action="APPROVE", version=1, note="已核对课表")
    api(student, "PUT", "academic/lotteries/" + course + "/entry", join=True)

    manual = signed_in("s2026010104")
    api(manual, "POST", "schedule/enroll/" + original)
    manual.goto(schedule_base + "/#/campus/requests?view=apply")
    form = manual.locator(".ac-form")
    form.locator("[name=kind]").select_option("CONFLICT")
    form.locator("[name=courseId]").fill(course)
    form.locator("[name=reason]").fill("手填开课编号")
    button(form, "提交申请").click()
    decision = manual.locator(".decision-dialog")
    expect(decision).to_contain_text("绘画选修")
    button(decision, "取消").click()
    expect(manual.locator(".ac-message")).to_contain_text("申请尚未提交")
    expect(form.locator("[name=reason]")).to_have_value("手填开课编号")
    button(form, "提交申请").click()
    expect(decision).to_contain_text("绘画选修")
    with manual.expect_response("**/api/academic/requests") as sent:
        button(decision, "确认").click()
    assert sent.value.ok and sent.value.request.post_data_json["expectedRevision"] == 1


def test_conflict_waiver_from_parallel_section_keeps_source_until_switch(signed_in, schedule_base):
    admin, student = signed_in("admin01"), signed_in("s2026010102")

    def api(page, method, path, data=None):
        response = page.request.fetch(schedule_base + "/api/" + path, method=method, data=data,
                                      headers=page.evaluate("Store.headers()"))
        assert response.ok, (path, response.status)
        return response.json()

    term = api(admin, "POST", "campus/terms", dict(title="冲突换班验收", start="2020-01-01", end="2099-12-31"))
    api(admin, "PUT", "academic/policies", dict(term, version=0, allowConflict=True, creditLimit=4))

    def create(code, name, teacher):
        return api(admin, "POST", "campus/offerings",
                   dict(term, code=code, name=name, teacherId=teacher, credits=2, capacity=10))["courseId"]

    source = create("WAIVE-1", "颜色基础", "t_01")
    target = create("WAIVE-1", "颜色基础", "t_02")
    other = create("WAIVE-2", "构成基础", "t_01")
    for course, room in ((target, "rm_b"), (other, "rm_a")):
        slot = dict(courseId=course, date="2035-04-11", start="10:00", end="11:00", roomId=room)
        api(admin, "POST", "schedule/sessions", dict(kind="CLASS", rows=[slot]))
    for course in (source, other):
        api(student, "POST", "schedule/enroll/" + course)

    url = schedule_base + "/#/campus/enroll?q=" + target
    student.goto(url)
    row = student.locator(f'tr[data-course="{target}"]')
    row.get_by_role("link", name="申请冲突选课").click()
    form = student.locator(".ac-form")
    expect(form.locator("[name=courseId]")).to_have_value(target)
    expect(form).to_contain_text(source)
    form.locator("[name=reason]").fill("实训课换班冲突")
    with student.expect_response("**/api/academic/requests") as sent:
        button(form, "提交申请").click()
    assert sent.value.ok
    proposal = sent.value.request.post_data_json
    assert proposal["expectedRevision"] == 0 and proposal["expectedCode"] == "WAIVE-1"
    assert proposal["replaceCourseId"] == source and proposal["expectedSourceRosterVersion"]
    expect(student.locator(".ac-request").filter(has_text="实训课换班冲突")).to_contain_text("待教务审核")
    api(admin, "POST", "academic/requests/" + sent.value.json()["id"] + "/decision",
        dict(action="APPROVE", version=1, note="已核对课表"))
    student.goto(url)
    expect(row).to_contain_text(source)
    button(row, "换到此班").click()
    button(row, "确认换班").click()
    expect(button(row, "退课")).to_be_visible()
    assert not api(student, "GET", "schedule/enroll?q=" + source)["courses"][0]["joined"]


def test_paged_inbox_distinguishes_empty_page_from_no_pending_reviews(signed_in, schedule_base):
    admin = signed_in("admin01")
    admin.set_viewport_size({"width": 320, "height": 568})

    def desk(route):
        page = int(route.request.url.split("page=")[-1])
        records = [dict(request_id=str(i), version=1, status="TEACHER" if i < 26 else "OFFICE",
                        kind="DEFER", actor_role="STUDENT", actor_id="student-"+str(i),
                        actor_name="学生", actor_sno=str(2026000000+i), summary="缓考",
                        submitted_at="2026-12-01", reason="待核实")
                   for i in (range(1, 26) if page == 1 else [26])]
        route.fulfill(json=dict(terms=[], requests=records, page=dict(page=page, size=25, total=26)))

    admin.route("**/api/academic?page=*", desk)
    admin.goto(schedule_base + "/#/campus/requests?view=inbox")
    panel = admin.locator(".ac-content")
    expect(panel.locator("h2").first).to_have_text("本页待我审批 · 0")
    expect(panel.locator(".ac-empty")).to_contain_text("下一页")
    expect(button(panel, "下一页")).to_be_in_viewport(ratio=1)
    button(panel, "下一页").click()
    expect(panel.locator("h2").first).to_have_text("本页待我审批 · 1")
    expect(panel.locator('[data-request-id="26"] [name=note]')).to_be_visible()
    expect(panel.locator('[data-request-id="26"]')).to_contain_text("学号 2026000026")
    button(panel, "上一页").click()
    expect(panel.locator(".ac-empty")).to_contain_text("下一页")


def test_review_notes_survive_slow_decision_refresh_and_paging(signed_in, schedule_base):
    admin = signed_in("admin01")

    def application(key, sno):
        return dict(request_id=key, version=1, status="OFFICE", kind="CREDIT", actor_role="STUDENT",
                    actor_id="student-" + key, actor_name="同名学生", actor_sno=sno, summary="学分上限",
                    submitted_at="2026-12-01", reason="补修")

    first = application("a", "2026010101")
    second = application("b", "2026010102")

    def desk(route):
        page = int(route.request.url.split("page=")[-1])
        records = [first, second] if page == 1 else [application("c", "2026010103")]
        route.fulfill(json=dict(terms=[], requests=records, page=dict(page=page, size=2, total=3)))

    pending = []
    decision = "**/api/academic/requests/a/decision"
    admin.route("**/api/academic?page=*", desk)
    admin.route(decision, lambda route: pending.append(route))
    admin.goto(schedule_base + "/#/campus/requests?view=inbox")
    rows = admin.locator(".ac-request")
    a = rows.filter(has_text="学号 2026010101")
    b = rows.filter(has_text="学号 2026010102")
    note = b.locator("[name=note]")
    a.locator("[name=note]").fill("已核对第一份")
    note.fill("第二份待补充")
    button(admin, "下一页").click()
    expect(rows).to_have_count(1)
    expect(rows).to_contain_text("2026010103")
    assert admin.evaluate("AcademicUI.dirty()")
    button(admin, "上一页").click()
    expect(note).to_have_value("第二份待补充")
    expect(a.locator("[name=note]")).to_have_value("已核对第一份")
    with admin.expect_request(decision) as sent:
        button(a, "通过").click()
    assert sent.value.method == "POST"
    assert sent.value.post_data_json == {"action": "APPROVE", "version": 1, "note": "已核对第一份"}
    expect(button(b, "驳回")).to_be_disabled()
    expect(button(admin, "刷新")).to_be_disabled()
    assert admin.evaluate("AcademicUI.busy()")
    note.fill("等待期间补充的意见")
    first.update(status="APPROVED", version=2, decision=sent.value.post_data_json["note"])
    pending[0].fulfill(json=dict(status="APPROVED"))
    expect(rows.filter(has_text="已通过")).to_contain_text("已核对第一份")
    # The archive uses the request ID and omits the pending student's number.
    decision_step = admin.locator('[data-request-history][open] [data-request-id="a"] .ac-trail [aria-current]')
    expect(decision_step).to_have_text("教务通过")
    expect(decision_step).to_be_focused()
    expect(decision_step).to_be_in_viewport(ratio=1)
    expect(button(b, "驳回")).to_be_enabled()
    expect(note).to_have_value("等待期间补充的意见")
    assert admin.evaluate("AcademicUI.dirty() && !AcademicUI.busy()")
    button(admin, "刷新").click()
    expect(admin.locator(".ac-message")).to_have_text("已刷新")
    expect(note).to_have_value("等待期间补充的意见")
    second.update(version=2)
    button(admin, "刷新").click()
    expect(note).to_have_value("")
    assert not admin.evaluate("AcademicUI.dirty()")


def test_student_preview_updates_when_schedule_changes_before_submit(signed_in, schedule_base):
    admin = signed_in("admin01")

    def seed(path, data):
        result = admin.request.post(schedule_base + "/api/" + path, data=data,
                                    headers=admin.evaluate("Store.headers()"))
        assert result.ok, result.status
        return result.json()

    term = seed("campus/terms", {"title": "选课预览验收", "start": "2026-09-01", "end": "2099-12-31"})
    course = seed("campus/offerings", {"termId": term["termId"], "code": "PREVIEW-11", "name": "陶艺",
                                       "credits": 2, "capacity": 5, "teacherId": "t_02"})["courseId"]
    student = signed_in("s2026010101")
    student.goto(schedule_base + "/#/campus/enroll?q=" + course)
    row = student.locator(f'tr[data-course="{course}"]')
    expect(row).to_contain_text("班号")
    expect(button(row, "选课")).to_be_visible()
    seed("schedule/sessions", {"kind": "CLASS", "rows": [
        {"courseId": course, "date": date, "start": "09:15", "end": "10:00", "roomId": "rm_b"}
        for date in ("2026-12-14", "2027-01-08")
    ]})
    with student.expect_response(lambda r: r.request.method == "POST" and
                                 f"/api/schedule/enroll/{course}?" in r.url and "expectedRevision=" in r.url) as response:
        button(row, "选课").press("Enter")
    assert response.value.status == 409
    expect(row).to_contain_text("第 16、19 周冲突")
    expect(row).to_contain_text("2026-12-14 周一 09:15–10:00")
    expect(row).to_be_focused()
    expect(button(row, "选课")).to_have_count(0)
    student.set_viewport_size({"width": 360, "height": 780})
    row.locator("summary").filter(has_text="另有 1 处冲突").press("Enter")
    expect(row.get_by_text("2027-01-08 周五 09:15–10:00", exact=False)).to_be_visible()
    expect(row).to_contain_text("JavaWeb 应用开发的考试重叠")
    assert student.locator(".sc-view").evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    button(row, "重新核对").press("Enter")
    expect(row).to_be_focused()
    expect(row).to_contain_text("第 16、19 周冲突")


def reserve_mornings(page, base, *dates):
    response = page.request.post(base + "/api/schedule/sessions", headers=page.evaluate("Store.headers()"),
                                 data={"kind": "CLASS", "rows": [
                                     {"courseId": "crs_02", "roomId": "rm_a", "date": date,
                                      "start": "09:00", "end": "10:30"} for date in dates]})
    assert response.ok, response.text()


def weekly_editor(page, base, start, weeks):
    visit(page, base, "timetable")
    button(page, "新增安排").click()
    editor = page.locator(".sc-editor")
    editor.locator("[name=courseId]").select_option("crs_01")
    editor.locator("[name=roomId]").select_option("rm_a")
    editor.locator("[name=date]").fill(start)
    editor.locator("[name=weeks]").fill(str(weeks))
    button(editor, "查找可用时段").click()
    expect(editor.locator("[data-slot]").first).to_be_visible()
    return editor


def prepare_opposite_weeks(teacher, base, dates):
    rows = [{"courseId": "crs_02", "roomId": "rm_a", "date": date, "start": start, "end": end}
            for date, (start, end) in zip(dates, [("06:00", "10:30"), ("09:00", "13:30")])]
    result = teacher.request.post(base + "/api/schedule/sessions", headers=teacher.evaluate("Store.headers()"),
                                  data={"kind": "CLASS", "rows": rows})
    assert result.ok, result.text()


def open_flexible_editor(teacher, base, date, weeks=3):
    visit(teacher, base, "timetable")
    button(teacher, "新增安排").click()
    editor = teacher.locator(".sc-editor")
    editor.locator("[name=courseId]").select_option("crs_01")
    editor.locator("[name=roomId]").select_option("rm_a")
    editor.locator("[name=date]").fill(date)
    editor.locator("[name=weeks]").fill(str(weeks))
    with teacher.expect_response("**/api/schedule/suggestions") as result:
        button(editor, "查找可用时段").click()
    assert result.value.ok
    return editor, result.value.json()


def test_missing_weekly_script_preserves_shared_suggestions(signed_in, schedule_base):
    teacher = signed_in("teacher01")
    teacher.route("**/weekly-planner.js*", lambda route: route.abort())
    teacher.reload()
    expect(teacher.locator(".rail")).to_be_visible()
    editor = weekly_editor(teacher, schedule_base, "2026-11-06", 2)
    assert teacher.evaluate("typeof window.ScheduleUI === 'object' && !window.WeeklyPlanner")
    expect(editor.locator("[data-slots]")).to_contain_text("分周工具未加载")
    expect(editor.locator("[data-timeline]")).to_be_visible()
    editor.locator("[data-slot]").first.click()
    expect(button(editor, "保存安排")).to_be_focused()


def test_minute_start_rechecks_a_late_one_minute_overlap(signed_in, schedule_base):
    teacher = signed_in("teacher01")
    admin = signed_in("admin01")
    day = "2026-11-01"

    def reserve(intervals):
        rows = [dict(courseId="crs_02", roomId="rm_a", date=day, start=start, end=end)
                for start, end in intervals]
        response = admin.request.post(schedule_base + "/api/schedule/sessions", headers=admin.evaluate("Store.headers()"),
                                      data={"kind": "CLASS", "rows": rows})
        assert response.ok, response.text()

    reserve([("05:00", "10:02"), ("11:32", "17:00")])
    editor, plan = open_flexible_editor(teacher, schedule_base, day, 1)
    assert len(plan["minuteFallback"]) == 1
    button(editor, "回填此空档").click()
    expect(editor.locator("[name=start]")).to_have_value("10:02")
    expect(editor.locator("[name=end]")).to_have_value("11:32")
    reserve([("11:31", "11:32")])
    with teacher.expect_response("**/api/schedule/sessions") as saved:
        button(editor, "保存安排").click()
    assert saved.value.status == 409
    expect(editor.locator("[data-slots]")).to_contain_text("本次未保存")
    expect(button(editor, "回填此空档")).to_have_count(0)
    schedule = admin.request.get(schedule_base + "/api/schedule", headers=admin.evaluate("Store.headers()"))
    assert schedule.ok and not any(s["courseId"] == "crs_01" and s["date"] == day for s in schedule.json()["sessions"])


def test_minute_fallback_requires_confirmation_and_preserves_teacher_and_student_times(signed_in, schedule_base):
    teacher = signed_in("teacher01")
    # This module shares a timetable. The Oct 27 two-week check needs Nov 3 to stay free.
    dates = ["2026-11-02", "2026-11-09"]
    times = [("10:02", "11:32"), ("10:03", "11:33")]
    rows = [dict(courseId="crs_02", roomId="rm_a", date=day, start=start, end=end)
            for day, (a, b) in zip(dates, times) for start, end in (("05:00", a), (b, "17:00"))]
    headers = teacher.evaluate("Store.headers()")
    result = teacher.request.post(schedule_base + "/api/schedule/sessions", headers=headers,
                                  data={"kind": "CLASS", "rows": rows})
    assert result.ok, result.text()
    editor, plan = open_flexible_editor(teacher, schedule_base, dates[0], 2)
    assert plan["availableStarts"] == 0
    expect(editor.locator("[data-flex]")).to_contain_text("按分钟")
    teacher.set_viewport_size({"width": 320, "height": 820})
    assert editor.locator(".slot-finder").evaluate("e => e.scrollWidth <= e.clientWidth + 1")
    button(editor, "采用分周方案").click()
    for i, pair in enumerate(times):
        expect(editor.locator("[data-week-preview] li").nth(i)).to_contain_text("–".join(pair))
    before = teacher.request.get(schedule_base + "/api/schedule", headers=headers)
    assert before.ok and not any(s["courseId"] == "crs_01" and s["date"] in dates for s in before.json()["sessions"])
    button(editor, "撤销回填").click()
    expect(editor.locator("[name=start]")).to_have_value("09:00")
    button(editor, "采用分周方案").click()
    with teacher.expect_response("**/api/schedule/sessions") as saved:
        button(editor, "保存安排").click()
    assert saved.value.ok and len(saved.value.json()["saved"]) == 2
    expect(editor).to_have_count(0)
    teacher.set_viewport_size({"width": 1366, "height": 870})
    teacher.reload()
    student = signed_in("s2026010101")
    visit(student, schedule_base, "timetable")
    for page in (teacher, student):
        for day, pair in zip(dates, times):
            page.locator(f'[data-date="{day}"]').click()
            row = page.locator("[data-list] tr").filter(has_text="JavaWeb 应用开发")
            expect(row).to_have_count(1)
            expect(row).to_contain_text("–".join(pair))
            expect(row).to_contain_text("明德楼 302")


def test_weekly_plan_no_common_start_and_student_readback(signed_in, schedule_base):
    teacher = signed_in("teacher01")
    dates = ["2026-11-05", "2026-11-12", "2026-11-19"]
    prepare_opposite_weeks(teacher, schedule_base, dates)
    editor, plan = open_flexible_editor(teacher, schedule_base, dates[0])
    assert plan["availableStarts"] == 0 and plan["conflictWeeks"] == [1, 2]
    adopt = button(editor, "采用分周方案")
    expect(adopt).to_be_visible()
    expect(editor.locator("[data-flex]")).to_contain_text("共调整 180 分钟")
    teacher.set_viewport_size({"width": 320, "height": 820})
    assert editor.locator(".slot-finder").evaluate("e => e.scrollWidth <= e.clientWidth + 1")
    assert adopt.evaluate("e => e.offsetHeight >= 24 && e.offsetWidth >= 24")
    button(editor, "查找可用时段").focus()
    teacher.keyboard.press("Tab")
    expect(adopt).to_be_focused()
    assert adopt.evaluate("""e => {
        const r = e.getBoundingClientRect();
        return e.contains(document.elementFromPoint(r.x+r.width/2, r.y+r.height/2));
    }""")
    teacher.keyboard.press("Enter")
    expect(button(editor, "撤销回填")).to_be_focused()
    expect(editor.locator("[name=date]")).to_be_disabled()
    preview = editor.get_by_role("list", name="保存前逐周核对")
    times = ["10:30–12:00", "07:30–09:00", "09:00–10:30"]
    for i, (date, time) in enumerate(zip(dates, times)):
        row = preview.locator("li").nth(i)
        expect(row).to_contain_text(date)
        expect(row).to_contain_text(time)
        expect(row).to_contain_text("保留" if i == 2 else "调整")
    assert teacher.evaluate("document.documentElement.scrollWidth <= innerWidth")
    teacher.keyboard.press("Enter")
    expect(adopt).to_be_visible()
    expect(editor.locator("[name=start]")).to_have_value("09:00")
    expect(editor.locator("[name=date]")).to_be_enabled()
    original = editor.get_by_role("list", name="原安排逐周核对")
    expect(original.locator("li")).to_have_count(3)
    conflicts = original.locator(".clash summary")
    expect(conflicts).to_have_count(2)
    for i in range(2):
        toggle = conflicts.nth(i)
        toggle.focus()
        expect(toggle).to_be_focused()
        teacher.keyboard.press("Enter")
        details = original.locator("details[open]")
        expect(details).to_have_count(1)
        expect(details).to_contain_text("原安排 09:00–10:30")
        expect(details).to_contain_text("可改为 " + times[i])
        teacher.keyboard.press("Enter")
        expect(details).to_have_count(0)
    adopt.click()
    teacher.keyboard.press("Tab")
    expect(button(editor, "保存安排")).to_be_focused()
    with teacher.expect_response("**/api/schedule/sessions") as saved:
        teacher.keyboard.press("Enter")
    assert saved.value.ok and len(saved.value.json()["saved"]) == 3
    expect(editor).to_have_count(0)
    teacher.reload()
    student = signed_in("s2026010101")
    visit(student, schedule_base, "timetable")
    for page in (teacher, student):
        for date, time in zip(dates, times):
            page.locator(f'[data-date="{date}"]').click()
            rows = page.locator("[data-list] tr").filter(has_text="JavaWeb 应用开发")
            expect(rows).to_have_count(1)
            expect(rows).to_contain_text(time)
            expect(rows).to_contain_text("明德楼 302")


def test_weekly_plan_tradeoff_undo_save_and_readback(signed_in, schedule_base):
    teacher = signed_in("teacher01")
    dates = ["2026-11-07", "2026-11-14", "2026-11-21"]
    prepare_opposite_weeks(teacher, schedule_base, dates)
    editor, plan = open_flexible_editor(teacher, schedule_base, dates[0])
    assert plan["availableStarts"] == 0 and plan["conflictWeeks"] == [1, 2]
    teacher.set_viewport_size({"width": 320, "height": 568})
    offer = editor.locator("[data-flex] details")
    expect(offer).to_contain_text("少换时 1 次")
    expect(offer).to_contain_text("多调整 1 周")
    expect(offer).to_contain_text("多移 90 分钟")
    button(editor, "采用分周方案").focus()
    teacher.keyboard.press("Tab")
    expect(offer.locator("summary")).to_be_focused()
    teacher.keyboard.press("Enter")
    diff = offer.get_by_role("list", name="与就近方案不同的周次")
    expect(diff.locator("li")).to_have_count(1)
    for detail in (dates[2], "原本无冲突", "09:00–10:30", "07:30–09:00"):
        expect(diff).to_contain_text(detail)
    assert editor.locator(".slot-finder").evaluate("e => e.scrollWidth <= e.clientWidth + 1")
    teacher.keyboard.press("Tab")
    adopt = button(offer, "采用少换时方案")
    expect(adopt).to_be_focused()
    teacher.keyboard.press("Enter")
    expect(button(editor, "撤销回填")).to_be_focused()
    expect(editor.locator(".slot-summary")).to_contain_text("共调整 270 分钟")
    button(editor, "撤销回填").click()
    expect(editor.locator("[name=start]")).to_have_value("09:00")
    expect(editor.locator("[name=date]")).to_be_enabled()
    offer.locator("summary").click()
    adopt.click()
    preview = editor.get_by_role("list", name="保存前逐周核对")
    expect(preview.locator(".changed")).to_have_count(3)
    expect(preview.locator("li").last).to_contain_text("07:30–09:00")
    with teacher.expect_response("**/api/schedule/sessions") as saved:
        button(editor, "保存安排").click()
    assert saved.value.ok and len(saved.value.json()["saved"]) == 3
    expect(editor).to_have_count(0)
    teacher.reload()
    student = signed_in("s2026010101")
    visit(student, schedule_base, "timetable")
    for page in (teacher, student):
        for day, time in zip(dates, ("10:30–12:00", "07:30–09:00", "07:30–09:00"), strict=True):
            page.locator(f'[data-date="{day}"]').click()
            row = page.locator("[data-list] tr").filter(has_text="JavaWeb 应用开发")
            expect(row).to_have_count(1)
            expect(row).to_contain_text(time)
            expect(row).to_contain_text("明德楼 302")


def test_weekly_plan_late_conflict_is_atomic_and_explains_blocked_week(signed_in, schedule_base):
    teacher = signed_in("teacher01")
    admin = signed_in("admin01")
    dates = ["2026-11-04", "2026-11-11", "2026-11-18"]
    prepare_opposite_weeks(teacher, schedule_base, dates)
    editor, plan = open_flexible_editor(teacher, schedule_base, dates[0])
    assert plan["availableStarts"] == 0
    adopt = button(editor, "采用分周方案")
    adopt.click()
    teacher.set_viewport_size({"width": 320, "height": 800})
    result = admin.request.post(schedule_base + "/api/schedule/sessions", headers=admin.evaluate("Store.headers()"),
                                data={"kind": "CLASS", "rows": [{"courseId": "crs_02", "roomId": "rm_a",
                                      "date": dates[2], "start": "06:00", "end": "13:30"}]})
    assert result.ok
    with teacher.expect_response("**/api/schedule/sessions") as saved:
        button(editor, "保存安排").click()
    assert saved.value.status == 409
    expect(editor.get_by_role("alert")).to_contain_text("第 3 周")
    expect(button(editor, "撤销回填")).to_be_focused()
    expect(button(editor, "撤销回填")).to_be_in_viewport(ratio=1)
    expect(editor.get_by_role("alert")).to_be_in_viewport(ratio=1)
    expect(editor.locator("[data-week-preview] li")).to_have_count(3)
    result = admin.request.get(schedule_base + "/api/schedule", headers=admin.evaluate("Store.headers()"))
    assert result.ok and not any(row["courseId"] == "crs_01" and row["date"] in dates
                                 for row in result.json()["sessions"])
    button(editor, "撤销回填").click()
    expect(editor.locator("[data-flex]")).to_contain_text("第 3 周（2026-11-18）")
    expect(adopt).to_have_count(0)
    editor.locator("[name=weeks]").fill("2")
    expect(editor.locator("[data-flex]")).to_have_count(0)


def test_conflict_weeks_preserve_unaffected_sessions(signed_in, schedule_base):
    teacher = signed_in("teacher01")
    reserve_mornings(teacher, schedule_base, "2027-01-04")
    dates = ["2026-12-28", "2027-01-04", "2027-01-11"]
    editor = weekly_editor(teacher, schedule_base, dates[0], 3)
    expect(editor.locator(".weekly-checks .clash")).to_have_count(1)
    editor.locator("[data-slot]").first.press("Enter")
    split = button(editor, "仅调整冲突周")
    comparison = editor.locator("[data-week-cost]")
    expect(comparison).to_contain_text("少换时 2 次")
    expect(comparison).to_contain_text("多调整 2 周")
    expect(comparison).to_contain_text("多移 180 分钟")
    expect(button(editor, "全部 3 周")).to_be_focused()
    expect(split).to_have_attribute("aria-pressed", "false")
    teacher.keyboard.press("Tab")
    expect(split).to_be_focused()
    teacher.keyboard.press("Enter")
    expect(split).to_be_focused()
    expect(split).to_have_attribute("aria-pressed", "true")
    expect(editor.locator("[name=start]")).to_have_value("09:00")
    preview = editor.get_by_role("list", name="保存前逐周核对")
    times = ["09:00–10:30", "10:30–12:00", "09:00–10:30"]
    for i, (date, time) in enumerate(zip(dates, times)):
        row = preview.locator("li").nth(i)
        expect(row).to_contain_text(date)
        expect(row).to_contain_text(time)
        expect(row).to_contain_text("调整" if i == 1 else "保留")
        expect(row).to_contain_text("明德楼 302")
    for width in (390, 320):
        teacher.set_viewport_size({"width": width, "height": 800})
        assert teacher.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert editor.locator(".slot-finder").evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    with teacher.expect_response("**/api/schedule/sessions") as saved:
        button(editor, "保存安排").press("Enter")
    assert saved.value.ok
    rows = saved.value.request.post_data_json["rows"]
    assert [r["date"] for r in rows] == dates
    assert [r["start"] + "–" + r["end"] for r in rows] == times
    expect(editor).to_have_count(0)
    teacher.reload()
    student = signed_in("s2026010101")
    visit(student, schedule_base, "timetable")
    for page in (teacher, student):
        for date, time in zip(dates, times):
            page.locator(f'[data-date="{date}"]').click()
            rows = page.locator("[data-list] tr").filter(has_text="JavaWeb 应用开发")
            expect(rows).to_have_count(1)
            expect(rows).to_contain_text(time)


def test_conflict_weeks_recheck_on_race(signed_in, schedule_base):
    teacher = signed_in("teacher01")
    admin = signed_in("admin01")
    reserve_mornings(admin, schedule_base, "2026-09-17", "2026-10-01")
    editor = weekly_editor(teacher, schedule_base, "2026-09-10", 4)
    timeline = editor.locator("[data-timeline]")
    timeline.locator("summary").click()
    timeline.locator('[data-start="11:15"]').click()
    timeline.locator("[data-adopt]").click()
    button(editor, "仅调整冲突周").click()
    teacher.set_viewport_size({"width": 320, "height": 800})
    reserve_mornings(admin, schedule_base, "2026-09-24")
    with teacher.expect_response("**/api/schedule/sessions") as failed:
        button(editor, "保存安排").click()
    assert failed.value.status == 409
    rows = failed.value.request.post_data_json["rows"]
    assert [r["start"] for r in rows] == ["09:00", "11:15", "09:00", "11:15"]
    expect(editor.locator(".slot-conflict")).to_contain_text("第 3 周（2026-09-24）")
    expect(button(editor, "撤销回填")).to_be_focused()
    expect(button(editor, "撤销回填")).to_be_in_viewport(ratio=1)
    expect(editor.get_by_role("alert")).to_be_in_viewport(ratio=1)
    button(editor, "全部 4 周").click()
    button(editor, "仅调整冲突周").click()
    expect(editor.locator(".slot-conflict")).to_contain_text("第 3 周（2026-09-24）")
    expect(editor.locator(".slot-conflict")).to_contain_text("未保存")
    expect(editor.get_by_role("list", name="保存前逐周核对").locator("li")).to_have_count(4)
    result = admin.request.get(schedule_base + "/api/schedule", headers=admin.evaluate("Store.headers()"))
    assert result.ok
    assert not any(s["courseId"] == "crs_01" and s["date"] in {r["date"] for r in rows}
                   for s in result.json()["sessions"])
    button(editor, "撤销回填").press("Enter")
    expect(editor.locator("[name=start]")).to_have_value("09:00")
    expect(editor.locator("[name=end]")).to_have_value("10:30")
    expect(editor.locator(".weekly-checks .clash")).to_have_count(3)


def test_conflict_weeks_scope_guards(signed_in, schedule_base):
    teacher = signed_in("teacher01")
    reserve_mornings(teacher, schedule_base, "2026-10-13", "2026-10-20")
    response = teacher.request.post(schedule_base + "/api/schedule/rooms", headers=teacher.evaluate("Store.headers()"),
                                    data={"name": "小组讨论室", "capacity": 1})
    assert response.ok
    editor = weekly_editor(teacher, schedule_base, "2026-10-06", 2)
    first = editor.locator("[data-slot]").first
    first.click()
    split = button(editor, "仅调整冲突周")
    split.click()
    expect(editor.locator("[name=weeks]")).to_be_disabled()
    button(editor, "全部 2 周").click()
    expect(editor.locator("[name=weeks]")).to_be_enabled()
    expect(editor.locator("[name=start]")).to_have_value("10:30")
    expect(editor.get_by_role("list", name="保存前逐周核对")).to_have_count(0)
    small_room = response.json()["roomId"]
    checks = editor.get_by_role("list", name="原安排逐周核对")
    for date, room, clashes in (("2026-10-13", "rm_a", 2), ("2026-10-27", "rm_a", 0),
                                ("2026-10-06", small_room, 1)):
        # Adopting a suggestion changes the time fields for the next search.
        editor.locator("[name=start]").fill("09:00")
        expect(split).to_have_count(0)
        editor.locator("[name=end]").fill("10:30")
        editor.locator("[name=date]").fill(date)
        editor.locator("[name=roomId]").select_option(room)
        button(editor, "查找可用时段").click()
        expect(checks.locator("li")).to_have_count(2)
        expect(checks.locator(".clash")).to_have_count(clashes)
        if room == small_room:
            expect(checks.locator(".clash")).to_contain_text("第 2 周")
            button(editor, "原教室").click()
            expect(editor.locator(".slot-comparison")).to_contain_text("原教室座位不足")
            button(editor, "错开时段").click()
            expect(first).to_contain_text("换教室")
        first.click()
        expect(button(editor, "撤销回填")).to_be_visible()
        expect(split).to_have_count(0)
        expect(button(editor, "保存安排")).to_be_focused()
    for date, start, end in (("2027-01-31", "09:00", "10:30"), ("2026-10-06", "23:00", "00:30")):
        editor.locator("[name=date]").fill(date)
        editor.locator("[name=start]").fill(start)
        editor.locator("[name=end]").fill(end)
        with teacher.expect_response("**/api/schedule/suggestions") as invalid:
            button(editor, "查找可用时段").click()
        assert invalid.value.status == 400
        expect(editor.locator(".slot-conflict")).to_be_visible()
        expect(first).to_have_count(0)
        expect(split).to_have_count(0)


def test_conflict_weeks_adopt_room_added_after_editor_opened(signed_in, schedule_base):
    teacher = signed_in("teacher01")
    admin = signed_in("admin01")

    def create(path, data):
        result = admin.request.post(schedule_base + "/api/" + path, data=data, headers=admin.evaluate("Store.headers()"))
        assert result.ok, result.text()
        return result.json()

    # A different teacher with no shared students blocks the room alone in week two.
    other = create("campus/offerings", {"termId": "term_autumn", "code": "ROOM-21", "name": "设计基础",
                                        "credits": 2, "capacity": 8, "teacherId": "t_02"})
    create("schedule/sessions", {"kind": "CLASS", "rows": [
        {"courseId": other["courseId"], "date": "2026-09-23", "start": "09:00", "end": "10:30", "roomId": "rm_a"}
    ]})
    editor = weekly_editor(teacher, schedule_base, "2026-09-16", 2)
    name = "东楼 <A> & 101"
    new_room = create("schedule/rooms", {"name": name, "capacity": 8})["roomId"]
    room = editor.locator("[name=roomId]")
    added = room.locator(f'option[value="{new_room}"]')
    expect(added).to_have_count(0)
    button(editor, "查找可用时段").click()
    first = editor.locator("[data-slot]").first
    expect(first).to_contain_text(name)
    first.click()
    expect(room).to_have_value(new_room)
    button(editor, "仅调整冲突周").click()
    preview = editor.get_by_role("list", name="保存前逐周核对").locator("li")
    expect(preview.first).to_contain_text("明德楼 302")
    expect(preview.last).to_contain_text(name)
    button(editor, "撤销回填").click()
    expect(room).to_have_value("rm_a")
    first.click()
    expect(added).to_have_count(1)
    button(editor, "仅调整冲突周").click()
    with teacher.expect_response("**/api/schedule/sessions") as saved:
        button(editor, "保存安排").click()
    assert saved.value.ok
    rows = saved.value.request.post_data_json["rows"]
    assert [r["roomId"] for r in rows] == ["rm_a", new_room]
    assert [r["start"] for r in rows] == ["09:00", "09:00"]
    expect(editor).to_have_count(0)
    teacher.reload()
    teacher.locator('[data-date="2026-09-23"]').click()
    expect(teacher.locator("[data-list] tr").filter(has_text="JavaWeb 应用开发")).to_contain_text(name)


def test_approval_required_before_import_and_after_policy_change(signed_in, schedule_base):
    admin = signed_in("admin01")
    teacher = signed_in("teacher01")

    def api(method, path, body=None):
        response = admin.request.fetch(schedule_base + "/api/" + path, method=method, data=body,
                                       headers=admin.evaluate("Store.headers()"))
        assert response.ok, (path, response.status, response.text()[:150])
        return response.json()

    term = api("POST", "campus/terms", dict(title="审批切换验证", start="2020-01-01", end="2099-12-31"))["termId"]
    course = api("POST", "campus/offerings", dict(termId=term, code="PW-01", name="排课政策课",
                                                  teacherId="t_01", credits=2, capacity=12))["courseId"]
    visit(teacher, schedule_base, "timetable")
    button(teacher, "新增安排").click()
    editor = teacher.locator(".sc-editor")
    editor.locator("[name=courseId]").select_option(course)
    editor.locator("[name=roomId]").select_option("rm_a")
    editor.locator("[name=date]").fill("2098-10-09")
    finder = button(editor, "查找可用时段")
    finder.click()
    expect(editor.locator("[data-slot]").first).to_be_visible()
    save = button(editor, "保存安排")
    expect(save).to_be_enabled()
    api("PUT", "academic/policies", dict(termId=term, classId="", version=0, creditLimit=None,
                                        allowConflict=False, requireApproval=True))
    teacher.set_viewport_size({"width": 320, "height": 820})
    with teacher.expect_response("**/api/schedule/sessions") as rejected:
        save.press("Enter")
    assert rejected.value.status == 409
    approval = editor.locator("[data-approval]")
    expect(approval).to_contain_text("需教务审批")
    handoff = approval.get_by_role("link", name="填写补课申请")
    expect(handoff).to_be_focused()
    expect(handoff).to_be_in_viewport(ratio=1)
    box = handoff.bounding_box()
    assert box["width"] >= 24 and box["height"] >= 24
    assert handoff.evaluate("""link => {
        const rect = link.getBoundingClientRect();
        return link.contains(document.elementFromPoint(rect.x+rect.width/2, rect.y+rect.height/2))
            && document.documentElement.scrollWidth <= window.innerWidth;
    }""")
    assert "填写补课申请" in approval.aria_snapshot()
    expect(save).to_be_disabled()
    expect(editor.locator("[name=date]")).to_have_value("2098-10-09")
    editor.locator("[name=date]").fill(api("GET", "schedule")["today"])
    editor.locator("[name=start]").fill("00:00")
    editor.locator("[name=end]").fill("01:30")
    expect(approval).to_contain_text("已开始")
    expect(handoff).to_have_count(0)
    editor.locator("[name=date]").fill("2098-10-09")
    editor.locator("[name=start]").fill("09:00")
    editor.locator("[name=end]").fill("10:30")
    with teacher.expect_response("**/api/schedule/suggestions") as planned:
        finder.press("Enter")
    assert planned.value.request.post_data_json["kind"] == "CLASS"
    assert planned.value.json()["approvalRequired"]
    expect(approval).to_contain_text("需教务审批")
    expect(editor.locator("[data-slot]").first).to_be_visible()
    editor.locator("[data-slot]").first.click()
    expect(save).to_be_disabled()
    with teacher.expect_popup() as opened:
        handoff.press("Enter")
    teacher.set_viewport_size({"width": 1366, "height": 870})
    form_page = opened.value
    form = form_page.locator('[data-desk="apply"] .ac-form')
    for name, value in {"kind": "EXTRA", "courseId": course, "date": "2098-10-09",
                        "roomId": "rm_a", "start": "09:00", "end": "10:30"}.items():
        expect(form.locator(f"[name={name}]")).to_have_value(value)
    expect(form.locator("[name=reason]")).to_have_value("")
    assert not any(r["courseId"] == course for r in api("GET", "schedule")["sessions"])
    expect(editor.locator("[name=date]")).to_have_value("2098-10-09")
    button(editor, "取消").click()
    teacher.locator("summary").filter(has_text="批量导入上课安排").click()
    batch = teacher.locator("[data-batch]")
    source = f"crs_01,2026-11-27,09:00,10:30,明德楼 302\n{course},2098-10-09,09:00,10:30,明德楼 302"
    batch.locator("textarea").fill(source)
    button(batch, "检查冲突").click()
    expect(batch.locator("[data-preview]")).to_contain_text("第 2 行")
    expect(button(batch, "确认导入")).to_be_disabled()
    expect(batch.locator("textarea")).to_have_value(source)
    assert not any(s["courseId"] == course or s["date"] == "2026-11-27" for s in api("GET", "schedule")["sessions"])
    batch.locator("textarea").fill(source.splitlines()[0])
    expect(batch.locator("[data-preview]")).to_have_text("")
    button(batch, "检查冲突").click()
    expect(button(batch, "确认导入")).to_be_enabled()

    form.locator("[name=reason]").fill("排课审批实测")
    with form_page.expect_response("**/academic/requests") as submitted:
        button(form, "提交申请").click()
    assert submitted.value.ok
    expect(form_page.locator(".ac-request").filter(has_text="排课审批实测")).to_contain_text("待教务审核")
    form_page.close()
    assert not any(r["courseId"] == course for r in api("GET", "schedule")["sessions"])
    admin.goto(schedule_base + "/#/campus/requests?view=inbox")
    request = admin.locator(".ac-request").filter(has_text="排课审批实测")
    request.locator("[name=note]").fill("已核对课表")
    button(request, "通过").click()
    expect(request).to_contain_text("已通过")
    created = [s for s in api("GET", "schedule")["sessions"] if s["courseId"] == course]
    assert len(created) == 1 and created[0]["date"] == "2098-10-09"
    teacher.reload()
    teacher.locator('[data-date="2098-10-09"]').click()
    button(teacher.locator("[data-list] tr").filter(has_text="排课政策课"), "调课").click()
    editor.locator("[name=date]").fill("2098-10-10")
    finder.click()
    expect(button(editor, "仅调整本次")).to_be_disabled()
    with teacher.expect_popup() as moved:
        approval.get_by_role("link", name="填写调课申请").click()
    move = moved.value.locator('[data-desk="apply"] .ac-form')
    expect(move.locator("[name=kind]")).to_have_value("MOVE")
    expect(move.locator("[name=sessionId]")).to_have_value(created[0]["sessionId"])
    expect(move.locator("[name=date]")).to_have_value("2098-10-10")
    moved.value.close()
    assert created == [s for s in api("GET", "schedule")["sessions"] if s["courseId"] == course]


def test_office_rechecks_teacher_weekly_handoff(signed_in, schedule_base):
    import json

    admin = signed_in("admin01")
    teacher = signed_in("teacher01")

    def api(method, path, body=None):
        reply = admin.request.fetch(schedule_base + "/api/" + path, method=method, data=body,
                                    headers=admin.evaluate("Store.headers()"))
        assert reply.ok, (path, reply.status)
        return reply.json()

    term = api("POST", "campus/terms", dict(title="三周交接验证", start="2097-01-01", end="2097-12-31"))["termId"]

    def offer(code, name):
        return api("POST", "campus/offerings", dict(termId=term, code=code, name=name,
                   teacherId="t_01", credits=2, capacity=12))["courseId"]

    course = offer("HO-01", "分周交接课")
    other = offer("HO-02", "交接占用课")
    days = ["2097-10-04", "2097-10-11", "2097-10-18"]
    times = [("10:30", "12:00"), ("07:30", "09:00"), ("09:00", "10:30")]

    def slot(course_id, day, start, end):
        return dict(courseId=course_id, roomId="rm_a", date=day, start=start, end=end)

    rows = [slot(course, day, *time) for day, time in zip(days, times)]
    api("POST", "schedule/sessions", dict(kind="CLASS", rows=[
        slot(other, days[0], "06:00", "10:30"), slot(other, days[1], "09:00", "13:30")]))
    api("PUT", "academic/policies", dict(termId=term, classId="", version=0, creditLimit=None,
                                        allowConflict=False, requireApproval=True))
    baseline = api("GET", "schedule")["sessions"]
    visit(teacher, schedule_base, "timetable")
    button(teacher, "新增安排").click()
    editor = teacher.locator(".sc-editor")
    for name, value in (("courseId", course), ("roomId", "rm_a")):
        editor.locator(f"[name={name}]").select_option(value)
    editor.locator("[name=date]").fill(days[0])
    editor.locator("[name=weeks]").fill("3")
    button(editor, "查找可用时段").click()
    button(editor, "采用分周方案").click()
    expect(button(editor, "保存安排")).to_be_disabled()
    teacher.set_viewport_size({"width": 320, "height": 820})
    generate = button(editor, "生成教务清单")
    expect(generate).to_be_enabled()
    assert generate.evaluate("el => el.offsetWidth >= 24 && el.offsetHeight >= 24")
    with teacher.expect_response("**/api/schedule/sessions") as checked:
        generate.press("Enter")
    assert checked.value.ok
    current = next(c for c in api("GET", "schedule")["courses"] if c["courseId"] == course)
    origin = dict(courseId=course, revision=current["revision"])
    assert checked.value.request.post_data_json == dict(kind="CLASS", preview=True, rows=rows, handoff=origin)
    assert checked.value.json()["approvalRows"] == [1, 2, 3]
    assert not checked.value.json()["saved"]
    output = editor.locator("[data-handoff] textarea")
    expect(output).to_be_visible()
    assert output.evaluate("el => el.readOnly && document.documentElement.scrollWidth <= innerWidth")
    raw = output.input_value()
    draft = json.loads(raw)
    assert draft["format"] == "folio.schedule.1" and draft["weeks"] == 3
    assert draft["courseId"] == course and draft["revision"] == current["revision"]
    assert [dict(courseId=course, **row) for row in draft["slots"]] == rows

    # Scroll up from the generated draft. Pointer focus must not move the button mid-click.
    generate.evaluate("""el => {
        el.scrollIntoView({block: 'start', behavior: 'instant'});
        const body = el.closest('.body');
        body.scrollBy({top: -body.clientHeight / 4, behavior: 'instant'});
    }""")
    expect(generate).to_be_in_viewport(ratio=1)
    point = generate.evaluate("""el => {
        const rect = el.getBoundingClientRect();
        const x = rect.x + rect.width / 2, y = rect.y + rect.height / 2;
        return el.contains(document.elementFromPoint(x, y)) ? [x, y] : null;
    }""")
    assert point is not None
    with teacher.expect_response("**/api/schedule/sessions") as clicked:
        teacher.mouse.click(*point)
    assert clicked.value.ok and clicked.value.request.post_data_json == checked.value.request.post_data_json
    assert clicked.value.json()["approvalRows"] == [1, 2, 3] and not clicked.value.json()["saved"]
    expect(output).to_have_value(raw)

    teacher.evaluate("""() => Object.defineProperty(navigator, 'clipboard', {
        configurable: true, value: {writeText: async text => { window.copiedDraft = text; }}
    }) && true""")
    copy = button(editor, "复制清单")
    copy.click()
    expect(editor.locator("[data-handoff] [role=status]")).to_contain_text("已复制清单")
    assert teacher.evaluate("window.copiedDraft") == raw
    teacher.evaluate("() => { navigator.clipboard.writeText = async () => { throw new Error('denied'); }; }")
    copy.click()
    expect(editor.locator("[data-handoff] [role=status]")).to_contain_text("已选中原文")
    expect(output).to_be_focused()
    assert output.evaluate("e => e.value.slice(e.selectionStart, e.selectionEnd)") == raw
    button(editor, "撤销回填").click()
    expect(output).not_to_be_visible()
    expect(button(editor, "采用分周方案")).to_be_visible()
    button(editor, "取消").click()

    def open_batch(page):
        page.locator("summary").filter(has_text="批量导入上课安排").click()
        form = page.locator("[data-batch]")
        form.locator("textarea").fill(raw)
        return form

    teacher_batch = open_batch(teacher)
    button(teacher_batch, "检查冲突").click()
    expect(button(teacher_batch, "确认导入")).to_be_disabled()
    expect(teacher.locator("[data-preview], [data-errors], #toast-host").filter(has_text="教务").first).to_be_visible()
    assert api("GET", "schedule")["sessions"] == baseline

    visit(admin, schedule_base, "timetable")
    batch = open_batch(admin)
    check = button(batch, "检查冲突")
    confirm = button(batch, "确认导入")
    preview = batch.locator("[data-preview]")
    lines = batch.locator("textarea")

    def refocus_before_reply(route):
        response = route.fetch()
        lines.focus()
        expect(lines).to_be_focused()
        route.fulfill(response=response)

    admin.route("**/api/schedule/sessions", refocus_before_reply, times=1)
    with admin.expect_response("**/api/schedule/sessions") as delayed:
        check.click()
    assert delayed.value.ok and delayed.value.request.post_data_json["preview"]
    expect(confirm).to_be_enabled()
    expect(preview).to_contain_text("分周交接课")
    expect(lines).to_be_focused()

    with admin.expect_response("**/api/schedule/sessions") as ready:
        check.click()
    assert ready.value.ok and ready.value.request.post_data_json == dict(kind="CLASS", preview=True, rows=rows, handoff=origin)
    expect(confirm).to_be_enabled()
    expect(preview).to_have_attribute("tabindex", "-1")
    expect(batch.locator('[value="preview"] ~ [data-preview] ~ [value="save"]')).to_have_count(1)
    expect(preview).to_be_focused()
    expect(preview).to_contain_text("分周交接课")
    expect(preview).to_contain_text(current["teacher"])
    weeks = preview.locator('[aria-label="教务逐周核对"] li')
    expect(weeks).to_have_count(3)
    for i, row in enumerate(rows):
        expect(weeks.nth(i)).to_be_in_viewport(ratio=1)
        for text in (f"第 {i+1} 周", row["date"], row["start"] + "–" + row["end"], "明德楼 302"):
            expect(weeks.nth(i)).to_contain_text(text)
    expect(preview.get_by_text("清单未认证来源，请与授课教师核对后再确认导入。")).to_be_in_viewport(ratio=1)
    admin.keyboard.press("Tab")
    expect(confirm).to_be_focused()
    batch.locator("textarea").fill(raw.rstrip()[:-1])
    expect(confirm).to_be_disabled()
    check.click()
    expect(preview).to_contain_text("清单格式不完整")
    expect(batch.locator("textarea")).to_be_focused()
    expect(confirm).to_be_disabled()
    assert api("GET", "schedule")["sessions"] == baseline

    # A competing booking lands after a clean preview, before the office confirms.
    batch.locator("textarea").fill(raw)
    check.click()
    expect(confirm).to_be_enabled()
    collision = slot(other, days[2], "09:00", "10:30")
    sid = api("POST", "schedule/sessions", dict(kind="CLASS", rows=[collision]))["saved"][0]
    occupied = api("GET", "schedule")["sessions"]
    admin.evaluate("""() => {
        const input = document.querySelector('[data-batch] textarea');
        new MutationObserver(() => { if (input.readOnly) window.lockedDraft = input.value; })
            .observe(input, {attributes: true, attributeFilter: ['readonly']});
    }""")
    with admin.expect_response("**/api/schedule/sessions") as rejected:
        confirm.click()
    assert rejected.value.status == 409 and rejected.value.json()["conflicts"][0]["row"] == 3
    assert admin.evaluate("window.lockedDraft") == raw
    expect(batch.locator("textarea")).to_be_editable()
    expect(confirm).to_be_disabled()
    expect(admin.locator("[data-errors]")).to_contain_text("同一教室")
    assert api("GET", "schedule")["sessions"] == occupied
    version = next(s["version"] for s in occupied if s["sessionId"] == sid)
    api("PUT", "schedule/sessions/" + sid, dict(slot=dict(collision, date="2097-10-19"), version=version))
    check.click()
    expect(confirm).to_be_enabled()
    with admin.expect_response("**/api/schedule/sessions") as saved:
        confirm.click()
    assert saved.value.ok and len(saved.value.json()["saved"]) == 3
    assert saved.value.request.post_data_json["rows"] == rows
    assert saved.value.request.post_data_json["handoff"] == origin
    teacher.set_viewport_size({"width": 1366, "height": 870})
    teacher.reload()
    for day, (start, end) in zip(days, times):
        teacher.locator(f'[data-date="{day}"]').click()
        match = teacher.locator("[data-list] tr").filter(has_text="分周交接课")
        expect(match).to_have_count(1)
        expect(match).to_contain_text(start + "–" + end)
        expect(match).to_contain_text("明德楼 302")


def test_weekly_office_online_request(signed_in, schedule_base):
    admin = signed_in("admin01")
    teacher = signed_in("teacher01")

    def api(method, path, body=None):
        reply = admin.request.fetch(schedule_base + "/api/" + path, method=method, data=body,
                                    headers=admin.evaluate("Store.headers()"))
        assert reply.ok, (path, reply.status, reply.text()[:150])
        return reply.json()

    term = api("POST", "campus/terms", dict(title="三周在线审批", start="2096-01-01", end="2096-12-31"))["termId"]

    def offer(code, name):
        return api("POST", "campus/offerings", dict(termId=term, code=code, name=name,
                   teacherId="t_01", credits=2, capacity=12))["courseId"]

    course = offer("ON-01", "分周在线审批课 2096-12-24")
    other = offer("ON-02", "在线审批占用课")
    days = ["2096-10-04", "2096-10-11", "2096-10-18"]
    times = [("10:30", "12:00"), ("07:30", "09:00"), ("09:00", "10:30")]
    rows = [dict(courseId=course, roomId="rm_a", date=day, start=start, end=end)
            for day, (start, end) in zip(days, times)]
    api("POST", "schedule/sessions", dict(kind="CLASS", rows=[
        dict(rows[0], courseId=other, start="06:00", end="10:30"),
        dict(rows[1], courseId=other, start="09:00", end="13:30")]))
    api("PUT", "academic/policies", dict(termId=term, classId="", version=0, creditLimit=None,
                                        allowConflict=False, requireApproval=True))
    baseline = api("GET", "schedule")
    opening = next(c for c in baseline["courses"] if c["courseId"] == course)
    visit(teacher, schedule_base, "timetable")
    button(teacher, "新增安排").press("Enter")
    editor = teacher.locator(".sc-editor")
    editor.locator("[name=courseId]").select_option(course)
    editor.locator("[name=roomId]").select_option("rm_a")
    editor.locator("[name=date]").fill(days[0])
    editor.locator("[name=weeks]").fill("3")
    button(editor, "查找可用时段").press("Enter")
    button(editor, "采用分周方案").press("Enter")
    expect(button(editor, "保存安排")).to_be_disabled()
    online = editor.locator("[data-online]")
    expect(online).not_to_be_visible()
    with teacher.expect_response("**/api/schedule/sessions") as checked:
        button(editor, "生成教务清单").press("Enter")
    assert checked.value.ok and checked.value.request.post_data_json["rows"] == rows
    assert checked.value.json()["approvalRows"] == [1, 2, 3] and not checked.value.json()["saved"]

    reason = "三周实验室分时开放，请按每周可用时段补课"
    memo = online.locator("textarea")
    expect(memo).to_be_editable()
    expect(memo).to_have_value("")
    expect(memo).to_have_attribute("aria-required", "true")
    send = button(online, "提交教务审批")
    send.press("Enter")
    expect(online.get_by_role("status")).to_contain_text("请填写申请理由")
    expect(memo).to_be_focused()
    memo.fill(reason)
    expect(online.get_by_role("status")).to_have_text("")
    expect(memo).not_to_have_attribute("aria-invalid", "true")
    with teacher.expect_response("**/api/schedule/sessions") as repeated:
        button(editor, "生成教务清单").press("Enter")
    assert repeated.value.ok
    expect(send).to_be_enabled()
    expect(memo).to_have_value(reason)
    memo.focus()
    teacher.keyboard.press("Tab")
    expect(send).to_be_focused()

    # The server accepted the request, but the browser has not received the receipt yet.
    def navigate_during_write(route):
        reply = route.fetch()
        expect(online).to_have_attribute("aria-busy", "true")
        old_hash = teacher.evaluate("location.hash")
        teacher.evaluate("() => { location.hash = '#/campus/requests?view=inbox'; }")
        expect(teacher.locator("#toast-host")).to_contain_text("正在提交并核对结果")
        assert teacher.evaluate("location.hash") == old_hash
        route.fulfill(response=reply)

    teacher.route("**/api/academic/requests", navigate_during_write, times=1)
    with teacher.expect_response("**/api/academic/requests") as submitted:
        teacher.keyboard.press("Enter")
    assert submitted.value.ok, submitted.value.text()
    body = submitted.value.request.post_data_json
    assert body["kind"] == "EXTRA" and body["reason"] == reason
    assert body["slot"] == rows[0] and body["weeklyStarts"] == [630, 450, 540]
    assert body["expectedRevision"] == opening["revision"] and body["expectedCode"] == opening["code"]
    result = submitted.value.json()
    assert result["status"] == "OFFICE"
    expect(online).to_contain_text("已提交")
    expect(send).to_have_count(0)
    assert api("GET", "schedule")["sessions"] == baseline["sessions"]
    receipt = online.get_by_role("link", name="查看申请或撤回")
    with teacher.expect_response("**/api/academic?*requestId=" + result["id"]) as located:
        receipt.click()
    assert located.value.ok
    assert [r["request_id"] for r in located.value.json()["requests"]] == [result["id"]]
    own = teacher.locator(".ac-request")
    expect(own).to_have_count(1)
    expect(own).to_contain_text(reason)
    expect(own).to_contain_text("待教务审核")
    expect(button(own, "撤回申请")).to_be_enabled()

    admin.goto(schedule_base + "/#/campus/requests?view=inbox")
    request = admin.locator(".ac-request").filter(has_text=reason)

    def check_record(status):
        expect(request).to_have_count(1)
        for text in (status, opening["teacher"], "分周在线审批课"):
            expect(request).to_contain_text(text)
        weeks = request.locator("[data-weekly-request] li")
        expect(weeks).to_have_count(3)
        for i, row in enumerate(rows):
            for text in (f"第 {i+1} 周", row["date"], row["start"] + "–" + row["end"], "明德楼 302"):
                expect(weeks.nth(i)).to_contain_text(text)

    check_record("待教务审核")
    note = "已核对三周实验室开放时间，同意补课"
    request.locator("[name=note]").fill(note)
    with admin.expect_response(f"**/api/academic/requests/{result['id']}/decision") as decided:
        button(request, "通过").press("Enter")
    assert decided.value.ok and decided.value.json()["status"] == "APPROVED"
    expect(request).to_contain_text("已通过")
    expect(admin.locator(".ac-message")).to_be_focused()
    teacher.reload()
    expect(own).to_have_count(1)
    expect(own).to_contain_text(note)
    expect(own).to_contain_text("已通过")
    expect(button(own, "撤回申请")).to_have_count(0)
    # A missing shortcut resource must not make the saved approval disappear.
    teacher.route("**/interactions.js*", lambda route: route.abort(), times=1)
    teacher.reload()
    expect(teacher.get_by_text("快捷导航未加载", exact=False)).to_be_visible()
    expect(own).to_have_count(1)
    expect(own).to_contain_text(note)
    expect(own).to_contain_text("已通过")
    teacher.reload()
    expect(own).to_contain_text(note)
    expect(teacher.get_by_text("快捷导航未加载", exact=False)).to_have_count(0)
    visit(teacher, schedule_base, "timetable")
    for row in rows:
        teacher.locator(f'[data-date="{row["date"]}"]').click()
        lesson = teacher.locator("[data-list] tr").filter(has_text="分周在线审批课")
        expect(lesson).to_have_count(1)
        expect(lesson).to_contain_text(row["start"] + "–" + row["end"])
        expect(lesson).to_contain_text("明德楼 302")
    sessions = api("GET", "schedule")["sessions"]
    assert [s for s in sessions if s["courseId"] != course] == baseline["sessions"]
    assert [(s["date"], s["start"][:5], s["end"][:5], s["roomId"], s["kind"])
            for s in sessions if s["courseId"] == course] == [
                (day, start, end, "rm_a", "CLASS") for day, (start, end) in zip(days, times)]
    admin.reload()
    check_record("已通过")
    expect(request).to_contain_text(note)
    expect(button(request, "通过")).to_have_count(0)

    # A date in the course name is not an approved lesson date.
    finder = admin.locator("[data-find-approved]")
    jump = admin.locator("[data-jump-approved]")
    if not finder.is_visible():
        admin.locator('[data-request-history] > summary').click()
    trace = button(request, "查创建记录")
    limit = "𠮷" * 120
    finder.fill(limit + "甲")
    expect(finder).to_have_value(limit + "甲")
    expect(finder).to_have_attribute("aria-invalid", "true")
    expect(admin.locator("[data-approved-count]")).to_contain_text("120")
    finder.fill(limit)
    expect(finder).to_have_value(limit)
    expect(finder).to_have_attribute("aria-invalid", "false")
    for query in ("2096-12-24", "20961224", "明德楼 302", "2097-02-29"):
        finder.fill(query)
        expect(jump).to_be_disabled()
        finder.press("Enter")
        expect(finder).to_be_focused()
    expect(admin.locator("[data-approved-count]")).to_contain_text("日期无效")
    for query in ("#2096-12-24", "on-01", days[1], days[1].replace("-", "")):
        finder.fill(query)
        expect(jump).to_be_enabled()
        finder.press("Enter")
        expect(trace).to_be_focused()
    with admin.expect_response("**/api/campus/history?*") as history:
        trace.press("Enter")
    [record] = history.value.json()["rows"]
    assert record["applicationId"] == result["id"]
    assert record["sessionIds"] == [s["sessionId"] for s in sessions if s["courseId"] == course]
    expect(admin.locator("dialog[data-creation-record][open]")).to_contain_text(result["id"])
    admin.keyboard.press("Escape")
    expect(trace).to_be_focused()

    # Searching the whole archive must not submit, lose or relabel a pending review.
    waiting = teacher.request.post(schedule_base + "/api/academic/requests", headers=teacher.evaluate("Store.headers()"),
                                   data=dict(kind="EXTRA", slot=dict(rows[0], date="2096-10-25"),
                                             reason="保留跨页查找时的办理意见"))
    assert waiting.ok
    admin.reload()
    draft = admin.locator(".ac-request").filter(has_text="保留跨页查找时的办理意见").locator("[name=note]")
    draft.fill("待进一步核实时间")
    if not finder.is_visible():
        admin.locator('[data-request-history] > summary').click()
    all_pages = admin.locator("[data-search-all]")
    status = admin.locator("[data-approved-count]")
    finder.fill("20961224")
    finder.press("Tab")
    expect(all_pages).to_be_focused()
    admin.keyboard.press("Enter")
    expect(status).to_contain_text("全部申请中没有匹配")
    expect(finder).to_be_focused()
    finder.fill("#2096-12-24")
    admin.route("**/api/academic?approvedQuery=*", lambda route: route.abort(), times=1)
    all_pages.press("Enter")
    expect(status).to_contain_text("查全部失败")
    expect(finder).to_be_focused()
    expect(draft).to_have_value("待进一步核实时间")

    def continue_review(route):
        response = route.fetch()
        draft.fill("已核实实验时间，待确认教室")
        route.fulfill(response=response)

    def change_query(route):
        response = route.fetch()
        finder.fill("20970229")
        route.fulfill(response=response)

    for action, focused in ((continue_review, draft), (change_query, finder)):
        admin.route("**/api/academic?approvedQuery=*", action, times=1)
        with admin.expect_response("**/api/academic?approvedQuery=*"):
            all_pages.press("Enter")
        expect(all_pages).not_to_have_attribute("aria-busy", "true")
        expect(focused).to_be_focused()
        expect(admin.locator("[data-approved-results]")).to_have_count(0)
    expect(status).to_contain_text("日期无效")
    for padding in ("\u00a0", "\u202f", "\ufeff"):
        finder.fill("#"+padding+"2096-12-24")
        expect(status).to_contain_text("本页匹配 1 条")
        with admin.expect_response("**/api/academic?approvedQuery=*") as matched:
            all_pages.press("Enter")
        assert [row["request_id"] for row in matched.value.json()["requests"]] == [result["id"]]
        expect(status).to_contain_text("全部匹配 1 条")
        admin.keyboard.press("Escape")
        expect(finder).to_be_focused()
    finder.fill("#2096-12-24")
    with admin.expect_response("**/api/academic?approvedQuery=*") as found:
        all_pages.press("Enter")
    assert [row["request_id"] for row in found.value.json()["requests"]] == [result["id"]]
    hit = admin.locator("[data-approved-results] .ac-request")
    expect(hit).to_have_attribute("data-approved-application", result["id"])
    expect(hit).to_contain_text("申请时课程 分周在线审批课")
    expect(hit).to_contain_text("当前课程 分周在线审批课")
    expect(hit).to_contain_text("、".join(days))
    expect(button(hit, "查创建记录")).to_be_focused()
    with admin.expect_response("**/api/campus/history?*") as opened:
        admin.keyboard.press("Enter")
    assert opened.value.json()["rows"] == [record]
    admin.keyboard.press("Escape")
    expect(button(hit, "查创建记录")).to_be_focused()
    admin.keyboard.press("Escape")
    expect(finder).to_be_focused()
    expect(finder).to_have_value("#2096-12-24")
    expect(draft).to_have_value("已核实实验时间，待确认教室")

    # Replay the verified request as 51 records to control the order of two page responses.
    payload = found.value.json()
    assert len(payload["resultVersion"]) == 64
    pattern = "**/api/academic?approvedQuery=*"

    def response(number, revision="a"):
        records = [dict(payload["requests"][0], request_id=f"{n:032d}")
                   for n in range((number-1)*25+1, min(number*25, 51)+1)]
        return dict(requests=records, page=dict(page=number, total=51, size=25), resultVersion=revision*64)

    controls = admin.locator("[data-approved-pages]")
    forward, back = button(controls, "下一页"), button(controls, "上一页")

    held, sent = [], []
    paused = {3}
    revision = "a"

    def deliver(route):
        number = int(route.request.url.rsplit("&page=", 1)[-1])
        sent.append(number)
        if number in paused:
            held.append((number, route, revision))
        else:
            route.fulfill(json=response(number, revision))

    def release(number):
        page_number, route, snapshot = held.pop(0)
        assert page_number == number
        with admin.expect_response(pattern + f"&page={number}") as delivered:
            route.fulfill(json=response(number, snapshot))
        delivered.value.finished()

    def show(control, number):
        control.press("Enter")
        expect(status).to_contain_text(f"第 {number} / 3 页")
        expect(button(hit.first, "查创建记录")).to_be_focused()

    admin.route(pattern, deliver)
    show(all_pages, 1)
    show(forward, 2)
    with admin.expect_request(pattern + "&page=3"):
        forward.press("Enter")
    forward.press("Enter")
    forward.click()
    expect(all_pages).to_have_attribute("aria-busy", "true")
    show(back, 1)
    release(3)
    assert sent == [1, 2, 3, 1] and not held
    expect(status).to_contain_text("第 1 / 3 页")
    expect(button(hit.first, "查创建记录")).to_be_focused()

    # Page 1 → 3 → 1 reuses one read of page 1. The row link targets the last record.
    show(forward, 2)
    paused.add(1)
    with admin.expect_request(pattern + "&page=1"):
        back.click()
    with admin.expect_request(pattern + "&page=3"):
        forward.press("Enter")
    hit.first.locator("[data-prev-approved]").press("Enter")
    release(1)
    expect(status).to_contain_text("第 1 / 3 页")
    expect(button(hit.last, "查创建记录")).to_be_focused()
    release(3)
    assert sent[4:] == [2, 1, 3] and not held
    expect(button(hit.last, "查创建记录")).to_be_focused()

    # Back checks the current version. A fresh search for page 1 must be independent.
    show(forward, 2)
    with admin.expect_request(pattern + "&page=1"):
        back.press("Enter")
    with admin.expect_request(pattern + "&page=1"):
        all_pages.click()
    finder.press("Enter")
    release(1)
    expect(all_pages).to_have_attribute("aria-busy", "true")
    release(1)
    expect(button(hit.first, "查创建记录")).to_be_focused()
    assert sent[7:] == [2, 1, 1] and not held

    # An abandoned read must neither supply nor evict its replacement.
    with admin.expect_request(pattern + "&page=1"):
        all_pages.click()
    admin.keyboard.press("Escape")
    expect(finder).to_be_focused()
    with admin.expect_request(pattern + "&page=1"):
        all_pages.press("Enter")
    release(1)
    all_pages.click()
    expect(all_pages).to_have_attribute("aria-busy", "true")
    assert sent[10:] == [1, 1] and len(held) == 1
    _, failed, _ = held.pop()
    failed.abort()
    expect(status).to_contain_text("查全部失败")
    expect(finder).to_be_focused()
    paused.clear()
    show(all_pages, 1)
    assert sent[10:] == [1, 1, 1] and not held

    # A completed refresh ends sharing, even when it returned the same version.
    paused.add(2)
    with admin.expect_request(pattern + "&page=2"):
        forward.press("Enter")
    show(all_pages, 1)
    expect(all_pages).not_to_have_attribute("aria-busy", "true")
    # Even a rename that keeps the count unchanged requires an explicit restart.
    revision = "b"
    with admin.expect_request(pattern + "&page=2"):
        hit.last.locator("[data-next-approved]").press("Enter")
    assert sent[13:] == [2, 1, 2]
    release(2)
    expect(all_pages).to_have_attribute("aria-busy", "true")
    release(2)
    expect(status).to_contain_text("补课结果已变化")
    expect(hit).to_have_count(0)
    expect(finder).to_be_focused()
    expect(finder).to_have_value("#2096-12-24")
    expect(draft).to_have_value("已核实实验时间，待确认教室")

    # Returning to the trigger after editing a decision cannot revive an abandoned search.
    previous_status = status.inner_text()
    paused.add(1)
    with admin.expect_request(pattern + "&page=1"):
        all_pages.click()
    draft.fill("回到按钮也保留这条意见")
    expect(draft).to_be_focused()
    expect(all_pages).not_to_have_attribute("aria-busy", "true")
    expect(status).to_have_text(previous_status)
    all_pages.focus()
    release(1)
    expect(hit).to_have_count(0)
    expect(status).to_have_text(previous_status)
    expect(all_pages).to_be_focused()
    expect(draft).to_have_value("回到按钮也保留这条意见")
    assert sent[16:] == [1] and not held
    admin.unroute(pattern, deliver)
    assert teacher.request.post(schedule_base + "/api/academic/requests/" + waiting.json()["id"] + "/decision",
                                headers=teacher.evaluate("Store.headers()"), data=dict(action="WITHDRAW", version=1)).ok


def test_rejected_weeks_retry_rechecks_and_preserves_reason(signed_in, schedule_base):
    teacher, admin = signed_in("teacher01"), signed_in("admin01")

    def api(page, method, path, body=None):
        reply = page.request.fetch(schedule_base + "/api/" + path, method=method, data=body,
                                   headers=page.evaluate("Store.headers()"))
        assert reply.ok, (path, reply.status, reply.text()[:180])
        return reply.json()

    term = api(admin, "POST", "campus/terms", dict(
        title="驳回重提测试", start="2095-01-01", end="2095-12-31"))["termId"]
    courses = [api(admin, "POST", "campus/offerings", dict(
        termId=term, code=code, name=code, teacherId="t_01", credits=2, capacity=12))["courseId"]
        for code in ("RETRY-1", "RETRY-2")]
    opening = next(c for c in api(teacher, "GET", "schedule")["courses"] if c["courseId"] == courses[0])
    api(admin, "PUT", "academic/policies", dict(termId=term, classId="", version=0,
        creditLimit=None, allowConflict=False, requireApproval=True))
    first = dict(courseId=courses[0], roomId="rm_a", date="2095-09-03", start="10:30", end="12:00")
    reason = "申请三周实验课"
    old = api(teacher, "POST", "academic/requests", dict(kind="EXTRA", slot=first, courseId=courses[0],
        weeklyStarts=[630, 450, 540], expectedRevision=opening["revision"], expectedCode=opening["code"], reason=reason))
    api(admin, "POST", f"academic/requests/{old['id']}/decision",
        dict(action="REJECT", version=1, note="第三周需调整"))

    def book(start, end):
        row = dict(first, courseId=courses[1], date="2095-09-17", start=start, end=end)
        api(admin, "POST", "schedule/sessions", dict(kind="CLASS", rows=[row]))

    book("09:00", "10:30")
    # A calendar update can be queued behind the previous page's write receipt.
    teacher.evaluate("""rid => {
        toast('已保存', false);
        toast('课表已更新', false, true, 'calendar');
        location.hash = '#/campus/requests?view=inbox&requestId=' + rid;
    }""", old["id"])
    expect(teacher.locator("[data-calendar-change]")).to_contain_text("课表")
    expect(teacher.locator("#toast-host .toast")).to_have_text("已保存")
    zone = teacher.locator("[data-retry-weekly]")
    prepare = button(zone, "核对后重提")
    prepare.press("Enter")
    weeks = zone.locator("[data-retry-preview] li")
    expect(weeks).to_have_count(3)
    expect(teacher.locator("#toast-host .toast")).to_have_count(0)
    for line, text in zip(weeks.all(), ("10:30–12:00", "07:30–09:00", "07:30–09:00")):
        expect(line).to_contain_text(text)
    field = zone.locator("textarea")
    expect(field).to_have_value(reason)
    amended = "三周安排已重新核对"
    field.fill(amended)

    # A new booking wins the race between preview and submit.
    book("07:30", "09:00")
    retry = button(zone, "确认重新送审")
    with teacher.expect_response("**/api/academic/requests") as failed:
        retry.press("Enter")
    assert failed.value.status == 409
    expect(zone).to_contain_text("空档已变化")
    expect(prepare).to_be_focused()
    teacher.locator(".ac-refresh").click()
    expect(zone).to_contain_text("已保留修改的理由")
    prepare.press("Enter")
    expect(field).to_have_value(amended)
    expect(weeks.nth(2)).to_contain_text("10:30–12:00")

    # A rejected request without replacement slots must still give keyboard users the error.
    replies = route_steps(teacher, "**/api/academic/requests")
    replies.append(lambda route: route.fulfill(
        status=409, json={"error": "ALREADY_APPLIED", "message": "已有待审核的申请"}))
    retry.press("Enter")
    warning = zone.locator("form [role=status]")
    expect(warning).to_be_focused()
    expect(warning).to_contain_text("已有待审核的申请")
    expect(field).to_have_value(amended)

    # The server did write. An empty response must never render a success or a bogus receipt.
    def lose_reply(route):
        accepted = route.fetch()
        assert accepted.ok
        route.fulfill(status=200, content_type="application/json", body="{}")

    assert not replies
    replies.append(lose_reply)
    retry.press("Enter")
    expect(zone).to_contain_text("提交结果待核实")
    assert not replies
    expect(zone).not_to_contain_text("已提交新申请")
    expect(zone.get_by_role("link")).to_have_attribute("href", "#/campus/requests?view=inbox")
    records = [r for r in api(teacher, "GET", "academic")["requests"] if r["course_id"] == courses[0]]
    assert len(records) == 2
    assert {(r["status"], r["reason"]) for r in records} == {("REJECTED", reason), ("OFFICE", amended)}
    new = next(r for r in records if r["status"] == "OFFICE")
    assert new["retryOf"] == old["id"]
    with teacher.expect_popup() as popup:
        zone.get_by_role("link").press("Enter")
    desk = popup.value
    expect(desk.locator(".ac-request").filter(has_text=amended)).to_have_count(1)
    source = desk.locator(".ac-request").filter(has_text=amended).get_by_role("link", name="查看原申请")
    expect(source).to_have_attribute("href", "#/campus/requests?view=inbox&requestId=" + old["id"])
    def check_link_size(link):
        expect(link).to_be_visible()
        size = link.bounding_box()
        assert size and min(size["width"], size["height"]) >= 24
    check_link_size(source)
    source.press("Enter")
    expect(desk.locator(".ac-request")).to_have_count(1)
    check_link_size(desk.get_by_role("link", name="查看全部申请"))
    expect(desk.locator(".ac-request")).to_contain_text("第三周需调整")
    desk.close()
    assert not [s for s in api(admin, "GET", "schedule")["sessions"] if s["courseId"] == courses[0]]


def test_retry_all_unavailable_dates_and_manual_recheck(signed_in, schedule_base):
    teacher, admin = signed_in("teacher01"), signed_in("admin01")

    def api(page, method, path, body=None):
        res = page.request.fetch(schedule_base + "/api/" + path, method=method, data=body,
                                 headers=page.evaluate("Store.headers()"))
        assert res.ok, (path, res.status, res.text()[:150])
        return res.json()

    term = api(admin, "POST", "campus/terms", dict(
        title="多周重提测试", start="2096-01-01", end="2096-12-31"))["termId"]
    courses = [api(admin, "POST", "campus/offerings", dict(
        termId=term, code=code, name=code, teacherId="t_01", credits=2, capacity=12))["courseId"]
        for code in ("RET-3", "RET-4")]
    opening = next(c for c in api(teacher, "GET", "schedule")["courses"] if c["courseId"] == courses[0])
    api(admin, "PUT", "academic/policies", dict(termId=term, classId="", version=0,
        creditLimit=None, allowConflict=False, requireApproval=True))
    first = dict(courseId=courses[0], roomId="rm_a", date="2096-09-03", start="09:00", end="10:30")
    old = api(teacher, "POST", "academic/requests", dict(kind="EXTRA", slot=first, courseId=courses[0],
        weeklyStarts=[540]*3, expectedRevision=opening["revision"], expectedCode=opening["code"], reason="三周实验课"))
    api(admin, "POST", f"academic/requests/{old['id']}/decision",
        dict(action="REJECT", version=1, note="请调整时间"))

    def book(day, start, end):
        row = dict(first, courseId=courses[1], date=f"2096-09-{day:02}", start=start, end=end)
        api(admin, "POST", "schedule/sessions", dict(kind="CLASS", rows=[row]))

    book(10, "09:00", "10:30")
    teacher.set_viewport_size(dict(width=320, height=820))
    teacher.goto(schedule_base + "/#/campus/requests?view=inbox&requestId=" + old["id"])
    zone = teacher.locator("[data-retry-weekly]")
    prepare = button(zone, "核对后重提")
    prepare.press("Enter")
    weeks = zone.locator("[data-retry-preview] li")
    expect(weeks.nth(1)).to_contain_text("10:30–12:00", timeout=3500)
    button(zone, "取消").press("Enter")
    book(3, "06:00", "14:00")
    book(17, "05:00", "15:00")
    prepare.press("Enter")
    expect(zone).to_contain_text("第 1 周（2096-09-03）")
    expect(zone).to_contain_text("第 3 周（2096-09-17）")
    expect(weeks).to_have_count(0)
    expect(prepare).to_be_focused()
    button(zone, "手动调整时段").press("Enter")
    times = zone.locator("input[type=time]")
    expect(times).to_have_count(2)
    expect(times.first).to_be_focused()
    check = button(zone, "核对调整结果")
    times.first.fill("23:00")
    times.last.fill("15:00")
    check.press("Enter")
    expect(zone).to_contain_text("不能跨日")
    times.first.fill("13:45")
    check.press("Enter")
    expect(zone).to_contain_text("仍有冲突")
    expect(times.last).to_have_value("15:00")
    expect(weeks).to_have_count(0)
    assert teacher.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not [r for r in api(teacher, "GET", "academic")["requests"] if r.get("retryOf") == old["id"]]
    times.first.fill("14:00")
    check.press("Enter")
    expect(weeks).to_have_count(3)
    for line, text in zip(weeks.all(), ["14:00–15:30", "10:30–12:00", "15:00–16:30"], strict=True):
        expect(line).to_contain_text(text)
    expect(zone.locator("textarea")).to_have_value("三周实验课")
    zone.locator("textarea").fill("调整后的三周实验课")
    button(zone, "修改手动时段").press("Enter")
    expect(times.first).to_have_value("14:00")
    expect(times.last).to_have_value("15:00")
    check.press("Enter")
    expect(zone.locator("textarea")).to_have_value("调整后的三周实验课")
    button(zone, "确认重新送审").press("Enter")
    expect(zone).to_contain_text("已提交新申请")
    child, = [r for r in api(teacher, "GET", "academic")["requests"] if r.get("retryOf") == old["id"]]
    assert child["status"] == "OFFICE" and child["reason"] == "调整后的三周实验课"
    assert [x["start"][:5] for x in child["weeklySlots"]] == ["14:00", "10:30", "15:00"]
    assert not [s for s in api(admin, "GET", "schedule")["sessions"] if s["courseId"] == courses[0]]


def test_weekly_approval_observes_school_clock(signed_in, schedule_base):
    admin = signed_in("admin01")
    teacher = signed_in("teacher01")

    def api(method, path, body=None):
        reply = admin.request.fetch(schedule_base + "/api/" + path, method=method, data=body,
                                    headers=admin.evaluate("Store.headers()"))
        assert reply.ok, (path, reply.status, reply.text()[:150])
        return reply.json()

    term = api("POST", "campus/terms", dict(title="学校时间核验", start="2020-01-01", end="2092-12-31"))["termId"]

    def offer(code, name):
        return api("POST", "campus/offerings", dict(termId=term, code=code, name=name,
                   teacherId="t_01", credits=2, capacity=12))["courseId"]

    course = offer("TI-01", "分周在线审批课")
    other = offer("TI-02", "在线审批占用课")
    days = ["2092-10-04", "2092-10-11", "2092-10-18"]
    api("POST", "schedule/sessions", dict(kind="CLASS", rows=[
        dict(courseId=other, roomId="rm_a", date=days[0], start="10:00", end="11:15"),
        dict(courseId=other, roomId="rm_a", date=days[1], start="09:45", end="11:00")]))
    api("PUT", "academic/policies", dict(termId=term, classId="", version=0, creditLimit=None,
                                        allowConflict=False, requireApproval=True))
    slot = dict(courseId=course, roomId="rm_a", date="2020-06-10", start="10:00", end="11:00")
    old = teacher.request.post(schedule_base + "/api/schedule/suggestions",
                               data=dict(kind="CLASS", slot=slot, weeks=3),
                               headers=teacher.evaluate("Store.headers()"))
    assert old.ok and old.json()["approvalRequired"] and not old.json()["availableStarts"]
    assert old.json()["roomTimeline"] and not old.json()["sameRoom"]
    assert api("POST", "schedule/suggestions", dict(kind="CLASS", slot=slot, weeks=3))["availableStarts"]
    visit(teacher, schedule_base, "timetable")
    clock = "09:30:00"
    writes = []

    def set_clock(route):
        response = route.fetch()
        payload = response.json()
        payload.update(today=days[0], localTime=clock)
        route.fulfill(response=response, json=payload)

    teacher.route("**/api/schedule/suggestions", set_clock)
    teacher.route("**/api/schedule/clock", set_clock)
    teacher.on("request", lambda req: writes.append(req.url) if req.method == "POST"
               and req.url.endswith("/api/academic/requests") else None)
    button(teacher, "新增安排").click()
    editor = teacher.locator(".sc-editor")
    editor.locator("[name=courseId]").select_option(course)
    editor.locator("[name=roomId]").select_option("rm_a")
    for name, value in dict(date=days[0], weeks="3", start="10:00", end="11:00").items():
        editor.locator(f"[name={name}]").fill(value)
    button(editor, "查找可用时段").click()
    expect(editor.locator("[data-start='09:00']")).to_contain_text("已开始")
    button(editor, "采用分周方案").click()
    with teacher.expect_response("**/api/schedule/sessions") as checked:
        button(editor, "生成教务清单").click()
    body = checked.value.request.post_data_json
    assert body["preview"] and [row["start"] for row in body["rows"]] == ["11:15", "11:00", "10:00"]
    memo = editor.locator("[data-online] textarea")
    memo.fill("调整实验时间")
    submit = button(editor, "提交教务审批")
    teacher.route("**/api/schedule/clock", lambda route: route.fulfill(json={"today": days[0]}), times=1)
    submit.click()
    expect(editor.locator("[data-online] [role=status]")).to_contain_text("未能核对学校时间")
    expect(submit).to_be_focused()
    expect(memo).to_have_value("调整实验时间")
    assert not writes
    clock = "11:15:00"
    submit.click()
    expect(submit).to_be_focused()
    expect(editor.locator("[data-online] [role=status]")).to_contain_text("已开始")
    expect(memo).to_have_value("调整实验时间")
    expect(memo).to_be_editable()
    assert not writes

    # No room collision at 10:00. The first start has just expired and only week 1 can move.
    days = ["2092-11-04", "2092-11-11"]
    clock = "10:00:00"
    api("POST", "schedule/sessions", dict(kind="CLASS", rows=[
        dict(courseId=other, roomId="rm_a", date=days[1], start="11:00", end="14:00")]))
    button(editor, "撤销回填").click()
    editor.locator("[name=date]").fill(days[0])
    editor.locator("[name=weeks]").fill("2")
    button(editor, "查找可用时段").click()
    expect(editor.locator(".weekly-checks li").first).to_contain_text("已开始")
    button(editor, "采用分周方案").click()
    with teacher.expect_response("**/api/schedule/sessions") as special:
        button(editor, "生成教务清单").click()
    chosen = special.value.request.post_data_json
    assert chosen["preview"] and [row["start"] for row in chosen["rows"]] == ["10:15", "10:00"]
    assert not writes


def test_multi_start_retry_reuses_complete_room_windows(signed_in, schedule_base):
    """Thirteen different blocked starts, one room. Two timelines cover the same 37 candidate times."""
    from datetime import date, timedelta

    teacher, admin = signed_in("teacher01"), signed_in("admin01")

    def api(page, method, path, body=None):
        response = page.request.fetch(schedule_base + "/api/" + path, method=method, data=body,
                                      headers=page.evaluate("Store.headers()"))
        assert response.ok, (path, response.status, response.text()[:150])
        return response.json()

    def clock(m):
        return f"{m//60:02d}:{m%60:02d}"

    term = api(admin, "POST", "campus/terms", dict(
        title="多起点重提测试", start="2097-01-01", end="2097-12-31"))["termId"]
    courses = [api(admin, "POST", "campus/offerings", dict(
        termId=term, code=code, name=code, teacherId="t_01", credits=2, capacity=15))["courseId"]
        for code in ("SEVERAL-1", "SEVERAL-2")]
    api(admin, "PUT", "academic/policies", dict(termId=term, classId="", version=0,
        creditLimit=None, allowConflict=False, requireApproval=True))
    opening = next(c for c in api(teacher, "GET", "schedule")["courses"] if c["courseId"] == courses[0])
    minutes = list(range(480, 661, 15))
    slots = [dict(courseId=courses[1], roomId="rm_a", date=(date(2097, 4, 1)+timedelta(weeks=i)).isoformat(),
                  start=clock(m), end=clock(m+60)) for i,m in enumerate(minutes)]
    request = api(teacher, "POST", "academic/requests", dict(kind="EXTRA", slot=dict(slots[0], courseId=courses[0]),
        courseId=courses[0], weeklyStarts=minutes, expectedRevision=opening["revision"],
        expectedCode=opening["code"], reason="多周实验室调课"))
    api(admin, "POST", f"academic/requests/{request['id']}/decision",
        dict(action="REJECT", version=1, note="复查原教室"))
    api(admin, "POST", "schedule/sessions", dict(kind="CLASS", rows=slots))
    teacher.goto(schedule_base + "/#/campus/requests?view=inbox&requestId=" + request["id"])
    zone = teacher.locator("[data-retry-weekly]")
    prepared = button(zone, "核对后重提")
    submit = button(zone, "确认重新送审")
    plans = []
    teacher.on("request", lambda r: plans.append(r.post_data_json["slot"]["start"][:5])
               if r.url.endswith("/api/schedule/suggestions") and r.method=="POST" else None)
    prepared.press("Enter")
    expect(submit).to_be_enabled()
    assert sorted(plans)==["08:00", "11:00"]
    weeks = zone.locator("[data-retry-preview] li")
    expect(weeks).to_have_count(13)
    for line, m in zip(weeks.all_inner_texts(), minutes, strict=True):
        assert clock(m+60)+"–"+clock(m+120) in line
    button(zone, "取消").press("Enter")

    # Simulate a concurrent booking in just one of the overlapping snapshots.
    def changed_calendar(route):
        response = route.fetch()
        plan = response.json()
        if route.request.post_data_json["slot"]["start"][:5]=="11:00":
            topic = next(w for w in plan["roomTimeline"] if w["start"][:5]=="09:00")
            assert 1 not in topic["conflictWeeks"]
            topic["conflictWeeks"].append(1)
        route.fulfill(response=response, json=plan)

    endpoint = "**/api/schedule/suggestions"
    teacher.route(endpoint, changed_calendar)
    prepared.press("Enter")
    expect(zone).to_contain_text("空档已变化")
    expect(prepared).to_be_focused()
    expect(submit).to_have_count(0)
    teacher.unroute(endpoint, changed_calendar)
    assert not [r for r in api(teacher, "GET", "academic")["requests"] if r.get("retryOf")==request["id"]]
    prepared.press("Enter")
    expect(submit).to_be_enabled()
    submit.press("Enter")
    expect(zone).to_contain_text("已提交新申请")
    link, = [r for r in api(teacher, "GET", "academic")["requests"] if r.get("retryOf")==request["id"]]
    assert link["status"]=="OFFICE"
    assert [s["start"][:5] for s in link["weeklySlots"]]==[clock(m+60) for m in minutes]


@pytest.mark.parametrize("kind,tab,day,neighbor,width", [
    ("CLASS", "timetable", "2026-10-21", "2026-10-22", 375),
    ("EXAM", "exams", "2026-10-24", "2026-10-25", 1366),
])
def test_student_live_calendar_keeps_selected_day_and_week(signed_in, schedule_base, kind, tab, day, neighbor, width):
    admin = signed_in("admin01")
    headers = admin.evaluate("Store.headers()")

    def add(*items):
        rows = [dict(courseId="crs_01", roomId="rm_a", date=d, start=a, end=b) for d, a, b in items]
        result = admin.request.post(schedule_base + "/api/schedule/sessions", headers=headers,
                                    data={"kind":kind, "rows":rows})
        assert result.ok, result.text()
        return result.json()["saved"]

    _, moved = add((day, "08:01", "09:01"), (neighbor, "08:01", "09:01"))
    student = signed_in("s2026010101")
    student.set_viewport_size({"width":width, "height":850})
    visit(student, schedule_base, tab)
    week = student.locator("[data-week]")
    week.select_option("2026-10-19")
    current = student.locator(f'[data-date="{day}"]')
    current.click()
    current.focus()
    expect(current).to_have_attribute("aria-pressed","true")
    listing = student.locator("[data-list]")
    expect(listing).not_to_contain_text(neighbor)
    with student.expect_response("**/api/schedule",timeout=30000) as refreshed:
        add((day, "12:02", "13:02"))
    assert refreshed.value.ok
    expect(listing).to_contain_text("12:02–13:02",timeout=12000)
    expect(current).to_have_attribute("aria-pressed","true")
    expect(week).to_have_value("2026-10-19")
    expect(listing).not_to_contain_text(neighbor)
    expect(current).to_be_focused()

    # If the selected day's last session moves, show the revised week and explain the reset.
    other = student.locator(f'[data-date="{neighbor}"]')
    other.click()
    expect(other).to_have_attribute("aria-pressed", "true")
    slot = dict(courseId="crs_01", roomId="rm_a", date=day, start="15:03", end="16:03")
    result = admin.request.put(schedule_base + "/api/schedule/sessions/" + moved,
                               headers=headers, data={"slot":slot, "version":1})
    assert result.ok, result.text()
    expect(listing).to_contain_text("15:03–16:03", timeout=30000)
    expect(other).to_have_count(0)
    expect(week).to_have_value("2026-10-19")
    expect(student.locator("#sc-jump-feedback")).to_contain_text(neighbor)
    expect(student.locator('.sc-dates [data-date=""]')).to_have_attribute("aria-pressed", "true")

    # Exercise a live refresh that removes the last selectable day.
    def empty_calendar(route):
        response = route.fetch()
        payload = response.json()
        payload['sessions'] = []
        route.fulfill(response=response, json=payload)

    student.route('**/api/schedule', empty_calendar, times=1)
    current.focus()
    with student.expect_response('**/api/schedule', timeout=30000):
        add((day, '18:03', '19:03'))
    expect(student.locator('.sc-dates')).to_be_hidden()
    expect(week).to_be_focused()
