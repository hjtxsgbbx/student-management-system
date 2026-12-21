"""Run with SMS_TEST_JAR set to a freshly packaged jar and pytest tools/schedule_ui_test.py.

All writes target a new JVM on its own loopback port with a temporary fixture (H2 or disposable MySQL).
"""
from contextlib import ExitStack

import pytest
from playwright.sync_api import expect

from e2e_test import browser  # noqa: F401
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
    button(other, "缺勤").click()
    other.locator("summary").filter(has_text="补签").click()
    other.locator("input[name=reason]").fill("核对签到册")
    button(other, "提交").click()
    expect(roster).to_contain_text("核对签到册")
    student.reload()
    student.locator(".sc-select select").select_option("class_01")
    expect(mine).to_contain_text("已准假")
    expect(mine).not_to_contain_text("李静")
    expect(mine).not_to_contain_text("核对签到册")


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
    assert student.locator(".sc-view").evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    button(row, "确认换班").press("Enter")
    expect(button(row, "退课")).to_be_visible()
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

