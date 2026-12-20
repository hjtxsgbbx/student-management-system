"""Run real role-to-role grade flows on a fresh loopback instance (H2 or disposable MySQL).

From backend after packaging, run python -X utf8 tools/results_ui_test.py.
Set SMS_TEST_JAR to test a specific packaged build. Existing application URLs
are deliberately ignored. Each test owns its disposable JVM.
"""
import csv
import os
from contextlib import contextmanager

import pytest
from playwright.sync_api import expect, sync_playwright

from e2e_test import submit_login
from local_test_server import JAR, assert_runtime_fixture_free
from campus_test_server import campus_engine, campus_server  # noqa: F401


@pytest.fixture()
def base_url(campus_engine):
    assert_runtime_fixture_free(JAR)
    with campus_server(campus_engine) as base:
        yield base


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as playwright:
        instance = playwright.chromium.launch(channel=os.environ.get("SMS_BROWSER_CHANNEL", "msedge"))
        try:
            yield instance
        finally:
            instance.close()


@contextmanager
def signed_in(browser, base_url, login):
    context = browser.new_context(viewport={"width": 1440, "height": 960})
    try:
        page = context.new_page()
        page.set_default_timeout(10_000)
        page.goto(base_url + "/#/login")
        page.fill("#loginName", login)
        page.fill("#password", "123456")
        submit_login(page, lambda: page.click("#login-btn"))
        expect(page.locator(".rail")).to_be_visible()
        yield page
    finally:
        context.close()


def visit(page, base, tab):
    page.goto(base + "/#/campus/" + tab)
    expect(page.locator(f'[data-area="{tab}"] .rs-panel').first).to_be_visible()


def assert_responsive(page):
    original = page.viewport_size
    try:
        for width in (390, 320):
            page.set_viewport_size({"width": width, "height": 812})
            assert page.locator("#campus-view, .rs-panel").evaluate_all(
                "nodes => nodes.every(e => e.scrollWidth <= e.clientWidth + 1)"
            ), f"Result panel overflow at {width}px in {page.url}"
    finally:
        page.set_viewport_size(original)


def record(page, code, sno=None):
    match = page.locator(".rs-record").filter(has_text=code)
    if sno:
        match = match.filter(has_text=sno)
    expect(match).to_have_count(1)
    match.locator("summary").click()
    return match


def export_single_course(student):
    with student.expect_download() as event:
        student.locator("[data-export]").click()
    with event.value.path().open(encoding="utf-8-sig", newline="") as file:
        data = list(csv.DictReader(file))
    assert len(data) == 1
    return data[0]


def test_review_reply_correction_and_versioned_transcript(browser, base_url):
    with signed_in(browser, base_url, "s2026010101") as student, \
            signed_in(browser, base_url, "teacher01") as teacher, \
            signed_in(browser, base_url, "admin01") as admin:
        visit(student, base_url, "reviews")
        first = record(student, "DB-201")
        expect(first.locator(".rs-value")).to_have_text("42.0")
        first.locator("[name=question]").fill("请复核实训成绩")
        first.get_by_role("button", name="提交复核").click()
        expect(first.locator("summary")).to_contain_text("待答复")
        expect(first.locator("[name=question]")).to_have_count(0)

        visit(teacher, base_url, "reviews")
        case = record(teacher, "DB-201", "2026010101")
        expect(case).to_contain_text("请复核实训成绩")
        case.locator("[name=reply]").fill("已核对实训，申请更正")
        case.get_by_role("button", name="答复学生").click()
        expect(case.locator("summary")).to_contain_text("已答复")
        case.locator("summary").click()
        expect(case.locator(".rs-value")).to_have_text("42.0")
        case.locator("[name=score]").fill("82.5")
        case.locator("[name=reason]").fill("补入实训记录")
        case.get_by_role("button", name="提交教务审批").click()
        expect(case.locator("summary")).to_contain_text("待审批")

        student.reload()
        answered = record(student, "DB-201")
        expect(answered).to_contain_text("已核对实训，申请更正")
        expect(answered.locator(".rs-value")).to_have_text("42.0")
        expect(answered).not_to_contain_text("82.5")
        visit(admin, base_url, "reviews")
        admin.locator("[data-pending]").click()
        expect(admin.locator("[data-pending]")).to_have_attribute("aria-pressed", "true")
        expect(admin.locator(".rs-record:visible")).to_have_count(1)
        admin.route("**/api/results/changes/*/impact", lambda route: route.abort(), times=1)
        pending = record(admin, "DB-201", "2026010101")
        expect(pending).to_contain_text("42.0 调整为 82.5")
        retry = pending.get_by_role("button", name="重试预览")
        expect(retry).to_be_visible()
        expect(pending.get_by_role("button", name="批准并生效")).to_be_disabled()
        retry.click()
        expect(pending.locator(".rs-impact")).to_contain_text("获批后")
        expect(pending.locator(".rs-impact-title")).to_contain_text("班级成绩册")
        assert pending.locator("[value=approve],[value=reject]").evaluate_all(
            "buttons => new Set(buttons.map(b=>getComputedStyle(b).backgroundColor)).size === 2"
        )
        expect(pending.locator("[data-after]")).to_contain_text("3.0 学分")
        expect(pending.locator("[data-after]")).to_contain_text("3.25")
        assert_responsive(admin)
        admin.set_viewport_size({"width": 390, "height": 820})
        pending.locator("[name=decision]").fill("依据完整")
        pending.get_by_role("button", name="返回名单").click()
        expect(pending.locator("summary")).to_be_visible()
        expect(admin.locator(".rs-panel select")).to_have_value("todo")
        pending.locator("summary").click()
        expect(pending.locator("[name=decision]")).to_have_value("依据完整")
        student.evaluate("window.dispatchEvent(new Event('pagehide'))")
        pending.get_by_role("button", name="批准并生效").click()
        expect(pending.locator(".rs-value")).to_have_text("82.5")
        expect(admin.locator(".rs-panel select")).to_have_value("todo")
        expect(admin.locator(".rs-record:visible")).to_have_count(0)

        visit(student, base_url, "transcript")
        student.locator("[data-term]").select_option("term_autumn")
        report = student.locator(".rs-print")
        expect(report.locator(".score-num").first).to_have_text("82.5")
        expect(report).not_to_contain_text("JAVA2026A")
        student.locator("[data-version]").select_option("1")
        expect(report.locator(".score-num").first).to_have_text("42.0")
        # A delayed approval must not switch a historical print or CSV back to current grades.
        student.locator("[data-version]").blur()
        with student.expect_response(base_url + "/api/results/transcript") as refreshed:
            student.evaluate("window.dispatchEvent(new Event('pageshow'))")
        assert refreshed.value.status == 200
        expect(student.locator("[data-term]")).to_have_value("term_autumn")
        expect(student.locator("[data-version]")).to_have_value("1")
        expect(report.locator(".score-num").first).to_have_text("42.0")
        data = export_single_course(student)
        assert data["学号"] == "2026010101" and data["代码"] == "DB-201"
        assert float(data["分数"]) == 42 and data["版本"] == "存档 V1"
        student.locator("[data-version]").select_option("2")
        expect(report.locator(".score-num").first).to_have_text("82.5")
        student.emulate_media(media="print")
        expect(report).to_be_visible()
        expect(student.locator(".rs-metrics")).to_be_hidden()
        expect(student.locator("[data-export]")).to_be_hidden()


def test_components_distinguish_absence_deferral_and_zero(browser, base_url):
    with signed_in(browser, base_url, "teacher01") as teacher:
        # Inspect the first frame of the full-width total before its animation can settle.
        hold = teacher.add_style_tag(content=".rs-draft .edu-toolbar output.is-balanced {animation-play-state: paused !important}")
        visit(teacher, base_url, "weights")
        expect(teacher.locator(".rs-draft .edu-toolbar output.is-balanced")).to_be_visible()
        assert_responsive(teacher)
        hold.evaluate("style => style.remove()")
        picker = teacher.get_by_label("选择成绩单")
        picker.select_option("sh_01a")
        weights = teacher.locator(".rs-draft .edu-toolbar")
        row = teacher.locator(".rs-draft tbody tr").first
        weights.locator("[name=practice]").fill("23")
        weights.locator("[name=exam]").fill("77")
        row.locator("[name=practice]").fill("0")
        row.locator("[name=examState]").select_option("ABSENT")
        picker.select_option("sh_01b")
        expect(weights.locator("[name=practice]")).to_have_value("0")
        picker.select_option("sh_01a")
        expect(weights.locator("[name=practice]")).to_have_value("23")
        expect(weights.locator("[name=exam]")).to_have_value("77")
        expect(row.locator("[name=practice]")).to_have_value("0")
        expect(row.locator("[name=examState]")).to_have_value("ABSENT")
        expect(teacher.locator("[data-publish]")).to_be_disabled()
        teacher.get_by_label("选择成绩单").select_option("sh_02a")
        form = teacher.locator(".rs-draft")
        total = form.locator(".edu-toolbar output")
        for value in ("", "-1", "0.5"):
            form.locator(".edu-toolbar [name=practice]").fill(value)
            expect(total).to_contain_text("整数")
            assert not total.evaluate("e => e.classList.contains('is-balanced')")
            assert total.evaluate("e => e.style.getPropertyValue('--amount')") == "0%"
        form.locator(".edu-toolbar [name=practice]").fill("40")
        form.locator(".edu-toolbar [name=exam]").fill("60")
        expect(total).to_have_text("合计 100%")
        assert total.evaluate("e => e.classList.contains('is-balanced')")
        rows = form.locator("tbody tr")
        # Editing row one must leave the other rows and live weight total alone.
        teacher.evaluate("""() => {
            const others = document.querySelectorAll('.rs-draft .edu-toolbar output, .rs-draft tbody tr:not(:first-child) output');
            window.untouched = [...others].map(el => el.firstChild);
        }""")
        rows.nth(0).locator("[name=practice]").fill("80")
        rows.nth(0).locator("[name=exam]").fill("90")
        assert teacher.evaluate("window.untouched.every(node => node?.isConnected)")
        for index, state in [(1, "ABSENT"), (2, "DEFERRED")]:
            rows.nth(index).locator("[name=exam]").fill("")
            rows.nth(index).locator("[name=examState]").select_option(state)
        rows.nth(3).locator("[name=practice]").fill("0")
        rows.nth(3).locator("[name=exam]").fill("0")
        expect(rows.locator("output")).to_have_text(["86.0", "缺考", "缓考", "0.0"])
        expect(form.locator("[data-publish]")).to_be_disabled()
        form.get_by_role("button", name="暂存全班分项").click()
        expect(form.locator("[data-publish]")).to_be_enabled()
        picker.select_option("sh_01a")
        expect(weights.locator("[name=practice]")).to_have_value("23")
        expect(row.locator("[name=examState]")).to_have_value("ABSENT")
        picker.select_option("sh_02a")
        expect(form.locator("[data-publish]")).to_be_enabled()
        teacher.goto(base_url + "/#/teacher/courses/crs_02?group=grp_02a")
        expect(teacher.locator(".record-state")).to_have_text(["已录入", "缺考", "缓考", "不及格"])
        expect(teacher.locator(".score-input, #ws-save, #paste-scores")).to_have_count(0)
        teacher.get_by_role("link", name="编辑分项").click()
        expect(teacher.get_by_label("选择成绩单")).to_have_value("sh_02a")
        form.locator("[data-publish]").click()
        teacher.click('.decision-dialog [value=accept]')
        expect(teacher.locator(".rs-sheet")).to_contain_text("公布时分项方案")
        expect(teacher.locator(".rs-sheet")).to_contain_text("86.0")
        teacher.goto(base_url + "/#/teacher/courses/crs_02?group=grp_02a")
        states = teacher.locator(".record-state")
        expect(states).to_have_text(["已录入", "缺考", "缓考", "不及格"])
        heights = teacher.locator(".score-table tr[data-row]").evaluate_all(
            "rows => rows.map(row => row.getBoundingClientRect().height)")
        assert max(heights) <= min(heights) + 12, heights
        expect(teacher.locator('[data-tally="all"] strong')).to_have_text("4 / 4")
        expect(teacher.locator("#sheet-average")).to_have_text("43.0")
        expect(teacher.locator("#sheet-rate")).to_have_text("50.0%")
        teacher.select_option("#score-filter", "ABSENT")
        expect(teacher.locator(".score-table tr[data-row]:visible")).to_contain_text("李静")
        teacher.locator('[data-tab="overview"]').click()
        expect(teacher.locator("#course-recorded")).to_have_text("4 / 4")
        expect(teacher.locator("#course-distribution .chart-numbers strong")).to_have_text(["43.0", "50%"])
        expect(teacher.locator("#course-groups")).not_to_contain_text("尚缺")

    with signed_in(browser, base_url, "s2026010102") as student:
        student.locator('.rail a[href="#/student/grades"]').click()
        student.locator("#student-status").select_option("ABSENT")
        expect(student.locator(".student-courses tbody tr")).to_have_count(1)
        expect(student.locator(".student-courses .chip")).to_have_text("缺考")
        expect(student.locator(".student-courses .dash-score")).to_have_text("—")
        student.locator(".student-courses .row-link").click()
        expect(student.locator(".grade-ticket")).to_contain_text("缺考")
        student.goto(base_url + "/#/student/report")
        expect(student.locator("#transcript .score-num")).to_have_text("—")
        visit(student, base_url, "weights")
        assert_responsive(student)
        visit(student, base_url, "transcript")
        expect(student.locator(".rs-print")).to_contain_text("缺考")
        expect(student.locator(".rs-exceptions")).to_contain_text("缺考")
        expect(student.locator(".rs-exceptions")).to_contain_text("任课教师")
        original = export_single_course(student)
        assert original["考核"] == "缺考" and original["分数"] == "" and original["绩点"] == ""
        student.get_by_text("查看课程依据与计算规则", exact=True).click()
        expect(student.locator(".rs-panel details tr").filter(has_text="WEB-101")).to_contain_text("缺考")
        assert_responsive(student)

        with signed_in(browser, base_url, "teacher01") as teacher, \
                signed_in(browser, base_url, "admin01") as admin:
            visit(teacher, base_url, "attempts")
            deferred = record(teacher, "WEB-101", "2026010103")
            deferred.locator("[name=score]").fill("76")
            deferred.locator("[name=reason]").fill("待核对缓考凭据")
            deferred.get_by_role("button", name="提交教务审批").click()
            expect(deferred.locator("summary")).to_contain_text("待审批")
            visit(admin, base_url, "attempts")
            rejected = record(admin, "WEB-101", "2026010103")
            expect(rejected.locator("[data-before]")).to_contain_text("缓考")
            rejected.locator("[name=decision]").fill("依据不完整")
            rejected.get_by_role("button", name="驳回", exact=True).click()
            expect(rejected.locator("summary")).to_contain_text("已驳回")
            expect(rejected.locator(".rs-value")).to_have_text("缓考")
            teacher.reload()
            rejected = record(teacher, "WEB-101", "2026010103")
            expect(rejected).to_contain_text("依据不完整")
            expect(rejected.locator(".rs-value")).to_have_text("缓考")
            case = record(teacher, "WEB-101", "2026010102")
            case.locator("[name=kind]").select_option("MAKEUP")
            case.locator("[name=score]").fill("77")
            case.locator("[name=reason]").fill("完成补考")
            case.get_by_role("button", name="提交教务审批").click()
            expect(case.locator("summary")).to_contain_text("待审批")
            admin.reload()
            decision = record(admin, "WEB-101", "2026010102")
            expect(decision.locator(".rs-entry > strong")).to_contain_text("缺考 调整为 77.0")
            expect(decision.locator(".rs-impact")).to_contain_text("缺考")
            expect(decision.locator("[data-after]")).to_contain_text("3.0 学分")
            decision.locator("[name=decision]").fill("已核对补考成绩")
            decision.get_by_role("button", name="批准并生效").click()
            expect(decision.locator(".rs-value")).to_have_text("77.0")
            teacher.goto(base_url + "/#/teacher/courses/crs_02?group=grp_02a")
            expect(teacher.locator(".record-state")).to_have_text(["已录入", "已录入", "缓考", "不及格"])
            expect(teacher.locator("#sheet-average")).to_have_text("54.3")
            expect(teacher.locator("#sheet-rate")).to_have_text("66.7%")
        student.reload()
        expect(student.locator(".rs-exceptions")).to_have_count(0)
        expect(student.locator(".rs-print")).to_contain_text("补考 · 第 2 次")
        student.locator(".rs-panel details summary").click()
        expect(student.locator(".rs-panel details tr").filter(has_text="WEB-101")).to_contain_text("3.0 / 3.0")
        expect(student.locator(".rs-print .score-num")).to_have_text("77.0")
        active = export_single_course(student)
        assert active["考核"] == "补考" and active["次数"] == "2"
        assert float(active["分数"]) == 77 and float(active["绩点"]) == 2.7
        student.locator("[data-version]").select_option("1")
        expect(student.locator(".rs-print")).to_contain_text("缺考")
        assert export_single_course(student) == {**original, "版本": "存档 V1"}


def test_required_course_is_visible_before_enrollment(browser, base_url):
    with signed_in(browser, base_url, "admin01") as admin:
        visit(admin, base_url, "transcript")
        assert_responsive(admin)
        admin.locator("[name=classId]").select_option("cls_01")
        admin.locator("[name=courseId]").select_option("crs_02")
        expect(admin.locator(".rs-requirements")).not_to_contain_text("WEB-101")
        admin.get_by_role("button", name="列为必修").click()
        expect(admin.locator(".rs-requirements")).to_contain_text("WEB-101")
    with signed_in(browser, base_url, "s2026010105") as student:
        visit(student, base_url, "transcript")
        student.locator(".rs-panel details summary").click()
        requirement = student.locator(".rs-panel details tbody tr").filter(has_text="WEB-101")
        expect(requirement).to_contain_text("待选修")
        expect(requirement).to_contain_text("班级必修")
        expect(student.locator(".rs-print")).not_to_contain_text("WEB-101")


if __name__ == "__main__":
    raise SystemExit(pytest.main(["-q", "-p", "no:cacheprovider", __file__]))
