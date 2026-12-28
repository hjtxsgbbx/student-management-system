"""Exercise long lists and enrollment using a phone-sized browser on an isolated H2 JVM."""

import argparse
import os
from pathlib import Path
from playwright.sync_api import expect, sync_playwright

from local_test_server import fixture_args, server_env, test_server
from verify_mysql import check_jar
from verify_routes import Audit


def seed(base):
    audit = Audit(base)
    teacher, admin = audit.login("teacher01"), audit.login("admin01")
    group = audit.call("POST", "/classes", teacher, {"name": "翻页班"}, 201)["classId"]
    for i, n in ((1, 100), (101, 3)):
        items = [
            dict(sno=f"209912{j:04d}", name=f"翻页学生{j}") for j in range(i, i + n)
        ]
        audit.call(
            "POST",
            "/student-accounts/import",
            teacher,
            dict(students=items, classId=group, dryRun=False),
            201,
        )
    term = audit.call(
        "POST",
        "/campus/terms",
        admin,
        dict(title="触屏验证学期", start="2020-01-01", end="2199-12-31"),
    )["termId"]
    for i in range(26):
        audit.call(
            "POST",
            "/campus/offerings",
            admin,
            dict(
                termId=term,
                teacherId="t_01",
                code=f"LIST-{i:02d}",
                name=f"新课翻页{i:02d}",
                capacity=45,
                credits=2,
            ),
        )


def check_target(control):
    """A multiline link can have a large bounding box with a dead centre."""
    expect(control).to_be_visible()
    if not control.evaluate("""el => {
        el.scrollIntoView({block: 'center', behavior: 'instant'});
        const r = el.getBoundingClientRect();
        return r.width >= 40 && r.height >= 40 &&
            el.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2));
    }"""):
        raise AssertionError(f"Small or obscured touch target: {control}")


def exercise(base, browser):
    errors = []

    def visit(role, route):
        page = browser.new_page(
            viewport=dict(width=390, height=844),
            has_touch=True,
            is_mobile=True,
            reduced_motion="reduce",
        )
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.goto(base + "/#/login")
        page.click("#fill-" + role)
        page.click("#login-btn")
        page.wait_for_selector(".rail")
        page.goto(base + "/#/campus/" + route)
        page.set_default_timeout(15000)
        return page

    page = visit("admin", "directory")
    page.set_viewport_size(dict(width=320, height=568))
    page.locator(".rail .service-toggle").tap()
    attendance = page.locator('#staff-services a[href="#/campus/attendance"]')
    expect(attendance).to_be_in_viewport(ratio=1)
    attendance.tap()
    expect(page.locator('.edu[data-area="attendance"]')).to_be_visible()
    page.set_viewport_size(dict(width=390, height=844))
    page.goto(base + "/#/campus/directory")
    page.fill("#edu-search [name=query]", "209912")
    page.locator("#edu-search button").tap()
    expect(page.locator("#list-content [role=status]")).to_contain_text("共 103 条")
    for n in (2, 3):
        page.locator(f'#list-content [data-list-page="{n}"]').tap()
    expect(page.locator("#student-rows tbody tr")).to_have_count(3)
    expect(page.locator("#student-rows")).to_contain_text("2099120103")
    page.locator("[data-transfer]").last.tap()
    expect(page.locator("#transfer-box")).to_contain_text("翻页学生103")
    print("PASS directory with 103 hits: page 3, transfer selected", flush=True)
    page.close()
    page = visit("teacher", "notices")
    page.fill("#edu-search [name=query]", "新课翻页")
    expect(page.locator("#list-content [role=status]")).to_contain_text("共 26 条")
    page.locator('[data-list-page="2"]').tap()
    expect(page.locator(".edu-notice")).to_have_count(1)
    expect(page.locator(".edu-notice")).to_contain_text("新课翻页00")
    page.locator(".notice-preview").tap()
    expect(page.locator(".notice-body")).to_contain_text("新课翻页00")
    expect(page.locator(".edu-notice")).to_contain_text("未读")
    page.locator("[data-open-notice]").tap()
    page.wait_for_url("**/campus/home")
    page.goto(base + "/#/campus/notices")
    page.fill("#edu-search [name=query]", "新课翻页")
    page.locator("#only-unread").tap()
    expect(page.locator("#list-content [role=status]")).to_contain_text("共 25 条")
    print("PASS notifications 26 hits: last page, open oldest, unread = 25", flush=True)
    page.set_viewport_size(dict(width=320, height=568))
    page.goto(base + "/#/teacher/courses/crs_03?group=grp_03a")
    student = page.locator('tr[data-row]').filter(has_text='2026010101')
    expand = student.locator('.expand-score')
    check_target(expand)
    expand.tap()
    change = student.get_by_role("link", name="申请变更")
    check_target(change)
    check_target(student.get_by_role("link", name="补考或重修"))
    change.tap()
    selected = page.locator('.rs-record[open]')
    expect(selected).to_have_count(1)
    expect(selected).to_contain_text('2026010101')
    expect(selected).to_contain_text('数据库应用')
    print("PASS published grade: phone opens the selected student's change request", flush=True)
    page.goto(base + "/#/campus/timetable")
    check_target(page.locator('.sc-view [data-list] td > a').first)
    check_target(page.locator('.sc-view .edu-card > summary').first)
    roll_call = page.locator('.sc-view a[href^="#/campus/attendance?"]').first
    check_target(roll_call)
    roll_call.tap()
    expect(page.locator('.edu[data-area="attendance"]')).to_be_visible()
    page.close()
    page = visit("student", "enroll")
    page.fill("[data-catalog] [name=q]", "LIST-")
    page.locator("[data-catalog] [type=submit]").tap()
    expect(page.locator("[data-course]")).to_have_count(20)
    page.locator('[data-enroll-page="2"]').tap()
    expect(page.locator("[data-course]")).to_have_count(6)
    expect(page.locator("[data-course]").last).to_contain_text("LIST-25")

    page.locator("[data-course]").last.locator("[data-enroll=join]").tap()
    expect(
        page.locator("[data-course]")
        .filter(has_text="LIST-25")
        .locator("[data-enroll=drop]")
    ).to_be_visible()
    page.locator('.rail a[href="#/student/grades"]').tap()
    page.fill("#student-course-search", "LIST-25")
    page.tap("#study-toggle")
    # select_option alone can succeed even if a stretched summary link intercepts the user's tap.
    for field in ("student-term", "student-status", "student-course-sort"):
        control = page.locator("#" + field)
        expect(control).to_be_visible()
        receives_taps = control.evaluate("""el => {
            el.scrollIntoView({block: 'center', behavior: 'instant'});
            const r = el.getBoundingClientRect();
            return [0.1, 0.5, 0.9].every(fraction =>
                el.contains(document.elementFromPoint(r.left + r.width * fraction, r.top + r.height / 2)));
        }""")
        if not receives_taps:
            raise AssertionError(f"Grade filter obscured on touch viewport: {field}")
    page.locator("#student-term").select_option(label="触屏验证学期")
    page.locator("#student-course-sort").select_option("name")
    page.locator("#student-status").select_option("UNPUBLISHED")
    page.wait_for_url("**/student/grades?status=UNPUBLISHED")
    row = page.locator("table.student-courses tbody tr:visible")
    expect(row).to_have_count(1)
    expect(row).to_contain_text("新课翻页25")
    page.set_viewport_size(dict(width=320, height=568))
    check_target(row.locator(".row-link"))
    row.locator("a").first.tap()
    back = page.locator("#student-course-detail .back-link")
    # Check the stable hit area after the route changes, then test both return paths.
    back.tap(trial=True)
    check_target(back)
    expect(page.locator("#student-course-detail")).to_contain_text("成绩尚未公布")
    expect(page.locator("#detail-score")).to_have_count(0)
    page.go_back()
    expect(page.locator("#student-course-search")).to_have_value("LIST-25")
    expect(page.locator("#student-term")).to_have_value("触屏验证学期")
    expect(page.locator("#student-course-sort")).to_have_value("name")
    expect(page.locator("#student-status")).to_have_value("UNPUBLISHED")
    expect(row).to_have_count(1)
    expect(row).to_contain_text("新课翻页25")
    row.locator("a").first.tap()
    back.tap()
    expect(page.locator("#student-course-search")).to_have_value("LIST-25")
    expect(page.locator("#student-status")).to_have_value("UNPUBLISHED")
    expect(row).to_have_count(1)
    expect(row).to_contain_text("新课翻页25")
    page.close()
    if errors:
        raise RuntimeError(str(errors))
    print(
        "PASS enrollment page 2, grades via navigation, unpublished score, Back preserves filter"
    )


def main():
    if not __debug__:
        raise RuntimeError("Run without -O to enable assertions")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jar", type=Path, required=True)
    jar = parser.parse_args().jar.resolve(strict=True)
    check_jar(jar)
    with test_server(
        *fixture_args(),
        "--management.endpoints.web.exposure.include=health,mappings",
        jar=jar,
        env=server_env(os.environ, True),
    ) as base:
        seed(base)
        with sync_playwright() as pw:
            with pw.chromium.launch(
                channel=os.environ.get("SMS_BROWSER_CHANNEL", "msedge")
            ) as browser:
                exercise(base, browser)


if __name__ == "__main__":
    main()
