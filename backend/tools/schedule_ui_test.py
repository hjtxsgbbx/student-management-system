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
                                    headers={"Authorization": "Bearer " + admin.evaluate("Store.token")})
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
    visit(second, schedule_base, "enroll")
    button(second.locator(row), "申请候补").click()
    expect(second.locator(row)).to_contain_text("第 1 位")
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

