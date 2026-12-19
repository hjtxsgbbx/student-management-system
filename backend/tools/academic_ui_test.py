"""Three real browser sessions, a disposable teaching DB, and independent read-backs."""
from contextlib import ExitStack
from pathlib import Path
import os
import pytest
from playwright.sync_api import expect

from campus_test_server import campus_engine, campus_server  # noqa: F401
from e2e_test import browser  # noqa: F401
from enterprise_ui_test import login


def screenshot(page, title):
    path = os.environ.get('SMS_ACADEMIC_SHOTS')
    if path:
        Path(path).mkdir(parents=True, exist_ok=True)
        page.screenshot(path=Path(path) / (title + '.png'), full_page=True)


def test_academic_journeys(browser, campus_engine):
    with campus_server(campus_engine) as base, ExitStack() as stack:
        errors = []

        def signed(name, width):
            page = browser.new_page(viewport={'width': width, 'height': 920})
            stack.callback(page.close)
            page.set_default_timeout(12000)
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.goto(base + '/#/login')
            login(page, (name, '123456'))
            return page

        admin = signed('admin01', 1366)
        teacher = signed('teacher01', 1280)
        student = signed('s2026010101', 390)

        def api(page, method, path, body=None):
            result = page.request.fetch(base + '/api/' + path, method=method, data=body,
                                        headers=page.evaluate('Store.headers()'))
            assert result.ok, (path, result.status)
            return result.json()

        def post(path, **data):
            return api(admin, 'POST', 'campus/' + path, data)

        def desk(page, view):
            page.goto(base + '/#/campus/requests?view=' + view)
            expect(page.locator('[data-desk="' + view + '"]')).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")

        def button(page, label):
            return page.get_by_role('button', name=label, exact=True)

        def decide(page, title):
            desk(page, 'inbox')
            row = page.locator('.ac-request').filter(has_text=title).first
            row.locator('[name=note]').fill('已核对申请和安排')
            button(row, '通过').click()
            expect(row.locator('[name=note]')).to_have_count(0)

        term = post('terms', title='教学流程验证', start='2020-01-01', end='2099-12-31')['termId']

        def offering(code, name, seats=8):
            return post('offerings', termId=term, code=code, name=name, teacherId='t_01',
                        credits=2, capacity=seats)['courseId']

        a = offering('WK-A', '课程甲')
        b = offering('WK-B', '课程乙')
        c = offering('WK-C', '绘画选修', 1)
        student.goto(base + '/#/campus/enroll')
        row = student.locator(f'tr[data-course="{a}"]')
        expect(row).to_contain_text('课程甲')
        admin.goto(base + '/#/campus/transcript')
        admin.locator('[name=classId]').select_option('cls_01')
        admin.locator('[name=courseId]').select_option(b)
        for course, code, name in [(a, 'WK-A2', '课程甲更新'), (b, 'WK-B2', '课程乙更新')]:
            api(admin, 'PUT', 'campus/offerings/' + course,
                dict(expectedTeacherId='t_01', revision=0, code=code, name=name))
        for page, path, target in [(student, 'schedule/enroll/'+a, button(row, '选课')),
                                   (admin, 'results/curriculum', button(admin, '列为必修'))]:
            with page.expect_response(lambda r: r.request.method == 'POST' and path in r.url) as response:
                target.click()
            assert response.value.status == 409
        assert not any(r['code'] == 'WK-B2' for r in api(admin, 'GET', 'results/curriculum')['required'])
        assert not api(student, 'GET', 'schedule/enroll?q=WK-A2')['courses'][0]['joined']
        expect(row).to_contain_text('课程甲更新')
        button(row, '选课').click()
        expect(button(row, '退课')).to_be_visible()
        desk(admin, 'policy')
        admin.locator('[name=termId]').select_option(term)
        admin.locator('[name=creditLimit]').fill('2')
        button(admin, '保存规则').click()
        expect(admin.locator('.ac-message')).to_contain_text('已保存')
        desk(student, 'apply')
        student.locator('[name=kind]').select_option('CREDIT')
        student.locator('[name=termId]').select_option(term)
        student.locator('[name=amount]').fill('6')
        student.locator('[name=reason]').fill('辅修培养计划')
        button(student, '提交申请').click()
        expect(student.locator('.ac-request').first).to_contain_text('待教务审核')
        decide(admin, '辅修培养计划')
        desk(admin, 'draw')
        admin.locator('[name=courseId]').select_option(c)
        admin.locator('[name=closesOn]').fill('2099-01-01')
        button(admin, '开启预选').click()
        expect(admin.locator('.ac-draw').first).to_contain_text('绘画选修')
        desk(student, 'draw')
        button(student, '参加预选').click()
        expect(button(student, '撤销预选')).to_be_visible()
        screenshot(student, 'lottery-mobile')
        admin.reload()
        button(admin, '截止并抽签').click()
        button(admin, '确认抽签').click()
        expect(admin.locator('.ac-draw').first).to_contain_text('已录取')
        assert api(student, 'GET', 'schedule/enroll?q=WK-C')['courses'][0]['joined']
        session = dict(courseId=a, date='2031-03-09', start='09:00', end='10:00', roomId='rm_a')
        for kind, date in [('CLASS', '2031-03-09'), ('EXAM', '2031-05-21')]:
            api(teacher, 'POST', 'schedule/sessions', dict(kind=kind, rows=[dict(session, date=date)]))
        desk(student, 'apply')
        student.locator('[name=sessionId]').select_option(index=1)
        student.locator('[name=evidence]').fill('校医院备案号 103')
        student.locator('[name=reason]').fill('病假申请延期考试')
        button(student, '提交申请').click()
        expect(student.locator('.ac-request').first).to_contain_text('待教师审核')
        decide(teacher, '病假申请延期考试')
        decide(admin, '病假申请延期考试')
        screenshot(admin, 'decisions-desktop')
        desk(student, 'inbox')
        expect(student.locator('.ac-request').first).to_contain_text('已通过')
        assert any(r['courseId'] == a and r['parts']['examState'] == 'DEFERRED'
                   for r in api(teacher, 'GET', 'results/weights'))
        desk(teacher, 'apply')
        teacher.locator('[name=kind]').select_option('MOVE')
        teacher.locator('[name=sessionId]').select_option(label=next(
            s for s in teacher.locator('[name=sessionId] option').all_text_contents() if '课程甲更新' in s))
        teacher.locator('[name=date]').fill('2031-03-10')
        teacher.locator('[name=start]').fill('10:00')
        teacher.locator('[name=end]').fill('11:00')
        teacher.locator('[name=roomId]').select_option('rm_a')
        teacher.locator('[name=reason]').fill('调整演示课次')
        button(teacher, '提交申请').click()
        expect(teacher.locator('.ac-request').first).to_contain_text('待教务审核')
        decide(admin, '调整演示课次')
        assert any(r['courseId'] == a and r['date'] == '2031-03-10'
                   for r in api(student, 'GET', 'academic')['board']['sessions'])
        assert not errors
