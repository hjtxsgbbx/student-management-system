"""Exercise the staff and recipient dialogs against a disposable H2 server."""
from playwright.sync_api import expect

from enterprise_ui_test import browser as browser
from enterprise_ui_test import login
from local_test_server import test_server as isolated_server


def test_staff_issue_and_student_reset_are_separate_browser_sessions(browser):
    with isolated_server(verification_fixture=True) as base, \
            browser.new_context(viewport={"width": 390, "height": 844}) as office, \
            browser.new_context() as recipient:
        staff = office.new_page()
        student = recipient.new_page()
        errors = []
        for page in (staff, student):
            page.set_default_timeout(12_000)
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(base + "/#/login")
        login(staff, ("admin01", "123456"))
        staff.goto(base + "/#/campus/staff")
        staff.locator('[data-assist="t_01"]').click()
        expect(staff.get_by_label("核对教师登录名")).to_be_visible()
        staff.keyboard.press("Escape")
        expect(staff.locator("#assist-password")).to_have_count(0)

        staff.goto(base + "/#/campus/directory")
        staff.locator('[data-assist="stu_0101"]').click()
        dialog = staff.get_by_role("dialog", name="协助找回账号")
        expect(dialog).to_be_visible()
        dialog.get_by_label("核对学生学号").fill("2026010101")
        dialog.get_by_label("经办教务员的当前口令").fill("incorrect")
        submit = dialog.get_by_role("button", name="签发临时恢复码")
        submit.click()
        assert not dialog.locator("form").evaluate("f => f.checkValidity()")
        dialog.get_by_role("checkbox").check()
        submit.click()
        expect(dialog.get_by_role("alert")).to_contain_text("当前口令不正确")
        expect(dialog.locator("#assist-password")).to_have_value("")
        dialog.locator("#assist-password").fill("123456")
        submit.click()
        receipt = staff.get_by_role("dialog", name="临时恢复码已签发")
        expect(receipt).to_contain_text("s2026010101")
        code = receipt.locator("code").inner_text()
        assert len(code.replace("-", "")) == 32
        assert receipt.evaluate("d => d.scrollWidth <= d.clientWidth")
        assert code not in staff.evaluate("JSON.stringify([localStorage,sessionStorage,document.cookie])")
        receipt.get_by_role("button", name="已交付，隐藏恢复码").click()
        expect(staff.locator("#assist-title")).to_have_count(0)
        assert code not in staff.content()

        student.click('a[href="#/recover"]')
        student.fill("#recover-login", "s2026010101")
        student.fill("#recover-code", code)
        replacement = "a new student password 2027"
        student.fill("#recover-new", replacement)
        student.fill("#recover-confirm", replacement)
        student.click("#recover-form button")
        expect(student.locator("#login-err")).to_contain_text("口令已重设")
        login(student, ("s2026010101", replacement))
        expect(student).to_have_url(base + "/#/student/grades")
        expect(student.locator(".results-list .study-kicker")).to_contain_text("2026010101")
        assert not errors, errors
