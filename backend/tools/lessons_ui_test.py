"""Teacher and student use independent browser sessions on a private teaching database."""
import os
from contextlib import ExitStack
from pathlib import Path

from playwright.sync_api import expect

from campus_test_server import campus_engine, campus_server  # noqa: F401
from e2e_test import browser  # noqa: F401
from enterprise_ui_test import login


def test_lesson_cycle(browser, campus_engine):
    with campus_server(campus_engine) as base, ExitStack() as stack:
        errors = []

        def signed(account, width):
            page = browser.new_page(viewport={'width': width, 'height': 910})
            stack.callback(page.close)
            page.set_default_timeout(10000)
            page.on('pageerror', lambda exc: errors.append(str(exc)))
            page.goto(base + '/#/login')
            login(page, (account, '123456'))
            return page

        def check_page(page, name):
            folder = os.environ.get('SMS_LESSON_SHOTS')
            if folder:
                Path(folder).mkdir(parents=True, exist_ok=True)
                page.screenshot(path=Path(folder)/(name + '.png'))
            overflow = page.evaluate('''() => [document.documentElement,...document.querySelectorAll('#lessons,#lessons *')]
                .filter(e=>e.clientWidth && e.scrollWidth>e.clientWidth+1 && !e.matches('option,input,textarea,select'))
                .map(e=>[e.id||e.className||e.tagName,e.scrollWidth,e.clientWidth]).slice(0,10)''')
            assert not overflow, (name, overflow)

        def button(page, name):
            return page.get_by_role('button', name=name, exact=True)

        teacher = signed('teacher01', 1360)
        student = signed('s2026010101', 390)
        teacher.goto(base + '/#/teacher/courses/crs_01?view=overview')
        teacher.get_by_role('link', name='课次学习', exact=True).click()
        button(teacher, '填入示例').click()
        teacher.locator('[name=goal]').fill('把没选课的同学找回来')
        teacher.locator('#lesson-editor summary').click()
        teacher.locator('[name=assignment]').fill('解释林山为什么没有消失')
        teacher.locator('[name=rubric]').fill('说清完整保留的表')
        button(teacher, '保存草稿').click()
        expect(teacher.locator('#lesson-status')).to_contain_text('草稿已保存')
        teacher.reload()
        expect(teacher.locator('[name=goal]')).to_have_value('把没选课的同学找回来')
        check_page(teacher, 'teacher')
        student.goto(base + '/#/student/courses/crs_01')
        student.get_by_role('link', name='课次学习', exact=True).click()
        expect(student.locator('#lessons')).to_contain_text('暂无已发布')
        expect(student.locator('#lessons')).not_to_contain_text('把没选课的同学找回来')
        button(teacher, '发布本课').click()
        expect(teacher.locator('#lesson-status')).to_contain_text('已发布')
        student.reload()
        first = student.locator('[data-question="1"]')
        expect(first).to_be_visible()
        check_page(student, 'student')
        student.locator('[name=work]').fill('暂时没有写完')
        student.route('**/api/lessons/class_01/study', lambda r: r.abort(), times=1)
        first.locator('[data-choice=A]').click()
        expect(student.locator('#lesson-status')).to_contain_text('网络')
        first.locator('[data-choice=A]').click()
        expect(first).to_contain_text('再试')
        expect(student.locator('[name=work]')).to_have_value('暂时没有写完')
        first.locator('[data-choice=B]').focus()
        student.keyboard.press('Enter')
        expect(first).to_contain_text('答对')
        first.locator('[data-fold]').click()
        expect(first.locator('[data-fold]')).to_have_attribute('aria-pressed','true')
        student.locator('[data-question="2"] [data-choice=A]').click()
        expect(student.locator('[data-question="2"]')).to_contain_text('答对')
        button(student, '暂存作业').click()
        expect(student.locator('#lesson-status')).to_contain_text('作业已暂存')
        student.reload()
        expect(student.locator('[name=work]')).to_have_value('暂时没有写完')
        expect(first.locator('[data-fold]')).to_have_attribute('aria-pressed','true')
        student.locator('[name=work]').fill('第一稿 <em>普通文本</em>')
        button(student, '提交作业').click()
        expect(student.locator('#lesson-work')).to_contain_text('待批改')
        teacher.reload()
        expect(teacher.locator('#lesson-summary')).to_contain_text('1 / 8')
        teacher.locator('[name=reply]').fill('下节课开头一起找林山')
        button(teacher, '发布回应').click()
        expect(teacher.locator('#lesson-status')).to_contain_text('回应已发布')
        row = teacher.locator('[data-review]').first
        expect(row).to_contain_text('第一稿 <em>普通文本</em>')
        expect(row.locator('em')).to_have_count(0)
        row.locator('[name=feedback]').fill('换一张表再试一次')
        button(row,'退回修订').click()
        expect(teacher.locator('#lesson-status')).to_contain_text('批改已保存')
        student.reload()
        expect(student.locator('#lessons')).to_contain_text('下节课开头一起找林山')
        expect(student.locator('#lesson-work')).to_contain_text('换一张表再试一次')
        student.locator('[name=work]').fill('第二稿保留全部学生')
        button(student, '提交作业').click()
        expect(student.locator('#lesson-work')).to_contain_text('第 2 稿')
        teacher.reload()
        expect(row).to_contain_text('第二稿保留全部学生')
        row.locator('[name=feedback]').fill('这次说清楚了')
        button(row,'通过').click()
        expect(teacher.locator('#lesson-status')).to_contain_text('批改已保存')
        student.reload()
        expect(student.locator('#lesson-work')).to_contain_text('这次说清楚了')
        expect(student.locator('#lesson-work')).to_contain_text('第一稿')
        check_page(student, 'feedback')
        student.set_viewport_size({'width': 320, 'height': 750})
        check_page(student, 'student-small')
        teacher.set_viewport_size({'width': 390, 'height': 844})
        check_page(teacher, 'teacher-small')
        assert not errors, errors
