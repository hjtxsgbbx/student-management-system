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
    seed("campus/offerings", dict(common, code="LAB-01", name="材料实训", addOpensOn="2098-01-01"))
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
    teacher.goto(schedule_base + "/#/campus/timetable?session=" + lesson)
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

