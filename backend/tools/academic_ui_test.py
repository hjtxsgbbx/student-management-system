"""Three real browser sessions, a disposable teaching DB, and independent read-backs."""
from contextlib import ExitStack
from pathlib import Path
from urllib.parse import urlencode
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
        expect(page.locator('#toast-host .toast')).to_have_count(0)
        page.screenshot(path=Path(path) / (title + '.png'), full_page=True)


def test_direct_approval_lookup_preserves_decision_and_checks_versions(browser):
    from verify_archive_navigation import desk

    with desk(browser,320) as (page,pages,note):
        controls = page.locator("[data-approved-pages]")
        status = page.locator("[data-approved-count]")
        jump = controls.locator("[data-page-jump]")
        last = controls.get_by_role("button",name="末页",exact=True)
        first = controls.get_by_role("button",name="首页",exact=True)
        hits = page.locator("[data-approved-results] [data-approved-application]")
        expect(first).to_be_disabled()
        for invalid in ["0", "-1", "3.2", "12", "2e0", ""]:
            jump.fill(invalid)
            jump.press("Enter")
            expect(jump).to_have_attribute("aria-invalid","true")
            expect(jump).to_be_focused()
            expect(status).to_contain_text("第 1 / 11 页")
        assert pages == [1]
        jump.fill("7")
        jump.press("Enter")
        expect(status).to_contain_text("第 7 / 11 页")
        expect(hits.first).to_have_attribute("data-approved-application",str(101).zfill(32))
        expect(hits.first.get_by_role("button",name="查创建记录")).to_be_focused()
        last.click()
        expect(last).to_be_disabled()
        expect(hits).to_have_count(1)
        expect(hits).to_have_attribute("data-approved-application","1".zfill(32))
        first.click()
        expect(status).to_contain_text("第 1 / 11 页")
        assert pages == [1,7,11,1]
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")

        # Inject only a version change. Never replace the visible set with a page from a different read.
        def changed(route):
            response = route.fetch()
            data = response.json()
            data["resultVersion"] = "b"*64
            route.fulfill(response=response,json=data)

        page.route("**/api/academic?approvedQuery=*",changed,times=1)
        last.click()
        expect(status).to_contain_text("补课结果已变化")
        expect(hits).to_have_count(0)
        expect(note).to_have_value("先核实地点，再联系任课教师")
        expect(page.locator("[data-find-approved]")).to_be_focused()
        assert pages == [1,7,11,1,11]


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
            url = base + '/#/campus/requests?view=' + view
            if page.url == url:
                page.get_by_role('button', name='刷新', exact=True).click()
                expect(page.locator('.ac-message')).to_have_text('已刷新')
            else:
                page.goto(url)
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
            notice = page.locator('.ac-offering-change')
            previous, current = ('WK-A · 课程甲', 'WK-A2 · 课程甲更新') if page == student else ('WK-B · 课程乙', 'WK-B2 · 课程乙更新')
            expect(notice).to_contain_text(previous)
            expect(notice).to_contain_text(current)
            screenshot(page, 'enrollment-changed' if page == student else 'requirement-changed')
        assert not any(r['code'] == 'WK-B2' for r in api(admin, 'GET', 'results/curriculum')['required'])
        assert not api(student, 'GET', 'schedule/enroll?q=WK-A2')['courses'][0]['joined']
        expect(admin.locator('[name=courseId]')).to_have_value('')
        admin.locator('[name=courseId]').select_option(b)
        button(admin, '列为必修').click()
        expect(admin.locator('.rs-requirements')).to_contain_text('WK-B2')
        assert sum(r['code'] == 'WK-B2' for r in api(admin, 'GET', 'results/curriculum')['required']) == 1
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
        desk(student, 'apply')
        expect(student.locator('[name=kind]')).to_have_value('CREDIT')
        expect(student.locator('[name=termId]')).to_have_value(term)
        expect(student.locator('[name=amount]')).to_have_value('6')
        expect(student.locator('[name=reason]')).to_have_value('辅修培养计划')
        button(student, '提交申请').click()
        expect(student.locator('.ac-request').first).to_contain_text('待教务审核')
        expect(student.locator('.ac-request')).to_have_count(1)
        assert 'requestId=' in student.url
        decide(admin, '辅修培养计划')
        history = admin.locator('[data-request-history]')
        completed = history.locator('.ac-request').filter(has_text='辅修培养计划')
        expect(completed.locator('.ac-trail [aria-current]')).to_be_focused()
        expect(completed.locator('.ac-trail [aria-current]')).to_be_in_viewport(ratio=1)
        history.locator('summary').click()
        expect(admin.locator('[data-find-approved]')).to_be_hidden()
        expect(completed).to_be_hidden()
        desk(admin, 'inbox')
        expect(history.locator('summary')).to_be_visible()
        expect(admin.locator('[data-find-approved]')).to_be_hidden()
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

        def same_day(route):
            response = route.fetch()
            data = response.json()
            assert data["today"] and data["localTime"]
            data.update(today="2031-03-08", localTime="12:00:00")
            sessions = data["board"]["sessions"]
            exam = next(s for s in sessions if s["courseId"] == a and s["kind"] == "EXAM")
            for hour in (9, 12, 13):
                sessions.append(dict(exam, date=data["today"], sessionId=f"probe{hour:02d}",
                                     start=f"{hour:02d}:00:00", end=f"{hour + 1:02d}:00:00"))
            route.fulfill(response=response, json=data)

        student.route("**/api/academic?page=*", same_day, times=1)
        desk(student, 'apply')
        expect(student.locator('[name=sessionId] option[value^="probe"]')).to_have_count(1)
        expect(student.locator('[name=sessionId] option[value="probe13"]')).to_have_count(1)
        student.locator('[name=sessionId]').select_option(label=next(
            s for s in student.locator('[name=sessionId] option').all_text_contents()
            if '课程甲更新' in s and '2031-05-21' in s))
        student.locator('[name=evidence]').fill('校医院备案号 103')
        student.locator('[name=reason]').fill('病假申请延期考试')
        exam_id = student.locator('[name=sessionId]').input_value()
        exam = next(s for s in api(admin, 'GET', 'schedule')['sessions'] if s['sessionId'] == exam_id)
        api(admin, 'PUT', 'schedule/sessions/' + exam_id,
            dict(slot=dict(session, date='2031-05-22'), version=exam['version']))
        button(student, '刷新').click()
        selection = student.locator('[name=sessionId]')
        expect(selection).to_be_focused()
        expect(selection).to_have_value('')
        expect(student.locator('[name=evidence]')).to_have_value('校医院备案号 103')
        expect(student.locator('[name=reason]')).to_have_value('病假申请延期考试')
        selection.select_option(exam_id)
        expect(selection.locator('option:checked')).to_contain_text('2031-05-22')
        button(student, '提交申请').click()
        expect(student.locator('.ac-request').first).to_contain_text('待教师审核')
        expect(student.locator('.ac-request').first.locator('.ac-trail [aria-current]')).to_have_text('待教师初审')
        decide(teacher, '病假申请延期考试')
        decide(admin, '病假申请延期考试')
        screenshot(admin, 'decisions-desktop')
        button(student, '刷新').click()
        expect(student.locator('.ac-request').filter(has_text='病假申请延期考试')).to_contain_text('已通过')
        trail = student.locator('.ac-request').filter(has_text='病假申请延期考试').locator('.ac-trail')
        expect(trail.locator('li')).to_have_text(['已提交','教师通过','教务通过'])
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
        desk(teacher, 'apply')
        expect(teacher.locator('.ac-comparison')).to_contain_text('2031-03-09')
        expect(teacher.locator('.ac-comparison')).to_contain_text('2031-03-10')
        expect(teacher.locator('[name=date]')).to_have_value('2031-03-10')
        expect(teacher.locator('[name=reason]')).to_have_value('调整演示课次')
        button(teacher, '提交申请').click()
        expect(teacher.locator('.ac-request').first).to_contain_text('待教务审核')
        expect(teacher.locator('.ac-request').first.locator('.ac-trail li')).to_have_text(['已提交','待教务审批'])
        decide(admin, '调整演示课次')
        assert any(r['courseId'] == a and r['date'] == '2031-03-10'
                   for r in api(student, 'GET', 'academic')['board']['sessions'])
        assert not errors


def test_teachers_review_changes_before_writing(browser, campus_engine):
    with campus_server(campus_engine) as base, ExitStack() as stack:
        errors = []
        teacher, admin = (browser.new_page(viewport={'width': 1280, 'height': 920}) for _ in range(2))
        for page, account in ((teacher, 'teacher01'), (admin, 'admin01')):
            stack.callback(page.close)
            page.set_default_timeout(12000)
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto(base + '/#/login')
            login(page, (account, '123456'))

        def api(page, method, path, body=None):
            result = page.request.fetch(base + '/api/' + path, method=method, data=body,
                                        headers=page.evaluate('Store.headers()'))
            assert result.ok, (path, result.status)
            return result.json()

        term = api(admin, 'POST', 'campus/terms', dict(title='多人操作', start='2020-01-01', end='2099-12-31'))
        course = api(admin, 'POST', 'campus/offerings', dict(term, code='RV-1', name='绘画训练',
                     teacherId='t_01', credits=2, capacity=30))['courseId']
        path = 'teacher/courses/' + course + '/members'

        def rename(revision, code, name):
            api(admin, 'PUT', 'campus/offerings/' + course,
                dict(expectedTeacherId='t_01', revision=revision, code=code, name=name))

        def preview():
            teacher.locator('#b-preview-btn').click()
            expect(teacher.locator('#b-run')).to_be_enabled()

        def confirm(status):
            with teacher.expect_response('**/members:bulk') as response:
                teacher.locator('#b-run').click()
            assert response.value.status == status

        teacher.goto(base + '/#/teacher/courses/' + course)
        teacher.locator('#bulk-empty').click()
        teacher.locator('#b-class').select_option('cls_01')
        preview()
        rename(0, 'RV-2', '程序设计')
        confirm(409)
        expect(teacher.locator('#b-run')).to_be_disabled()
        expect(teacher.locator('#b-preview')).to_contain_text('课程信息已更新')
        assert api(teacher, 'GET', path)['memberTotal'] == 0
        screenshot(teacher, 'course-changed')
        teacher.get_by_role('button', name='刷新课程', exact=True).click()
        teacher.locator('#bulk-empty').click()
        expect(teacher.locator('.bulk-course')).to_contain_text('程序设计')
        teacher.locator('#b-class').select_option('cls_01')
        preview()
        for sid, old, new in [('stu_0106', 'cls_01', 'cls_02'), ('stu_0201', 'cls_02', 'cls_01')]:
            api(admin, 'PATCH', 'students/' + sid + '/class', dict(expectedClassId=old, classId=new))
        confirm(409)
        expect(teacher.locator('#b-preview')).to_contain_text('重新预览')
        expect(teacher.locator('#b-run')).to_be_disabled()
        assert api(teacher, 'GET', path)['memberTotal'] == 0
        screenshot(teacher, 'roster-changed')
        preview()
        differences = teacher.locator('#b-preview .bulk-changes')
        expect(differences).to_contain_text('刘洋')
        expect(differences).to_contain_text('孙悦')
        teacher.locator('#b-preview summary').click()
        roster = teacher.locator('#b-preview .bulk-roster')
        expect(roster.locator('li')).to_have_count(6)
        expect(roster).to_contain_text('2026010201')
        expect(roster).not_to_contain_text('2026010106')
        screenshot(teacher, 'roster-difference')
        teacher.set_viewport_size({'width': 390, 'height': 844})
        expect(teacher.locator('#b-run')).to_be_visible()
        assert teacher.locator('dialog[open]').evaluate('el=>el.scrollWidth<=el.clientWidth+1')
        screenshot(teacher, 'roster-mobile')
        confirm(200)
        teacher.set_viewport_size({'width': 1280, 'height': 920})
        expect(teacher.locator('#b-run')).to_have_count(0)
        students = {m['studentId'] for m in api(teacher, 'GET', path)['members']}
        assert len(students) == 6 and 'stu_0201' in students and 'stu_0106' not in students

        # A second course can still be edited before a class is scheduled.
        extra = api(admin, 'POST', 'campus/offerings', dict(term, code='RV-3', name='速写',
                    teacherId='t_01', credits=2, capacity=30))['courseId']
        slot = dict(courseId=course, date='2035-03-06', roomId='rm_a', start='08:00', end='09:00')
        session = api(teacher, 'POST', 'schedule/sessions', dict(kind='CLASS', rows=[slot]))['saved'][0]
        teacher.goto(base + '/#/campus/requests?view=apply')
        form = teacher.locator('.ac-form')
        submit = form.get_by_role('button', name='提交申请', exact=True)

        def fill(kind):
            form.locator('[name=kind]').select_option(kind)
            if kind == 'MOVE':
                form.locator('[name=sessionId]').select_option(session)
            else:
                form.locator('[name=courseId]').select_option(extra)
            form.locator('[name=roomId]').select_option('rm_a')
            for key in ('date', 'start', 'end'):
                form.locator('[name=' + key + ']').fill(slot[key])
            form.locator('[name=reason]').fill('班级活动')

        fill('MOVE')
        submit.click()
        expect(teacher.locator('.ac-message')).to_contain_text('与原课表相同')
        expect(form.locator('[name=reason]')).to_have_value('班级活动')
        assert not api(admin, 'GET', 'academic')['requests']
        screenshot(teacher, 'unchanged-move')
        fill('EXTRA')
        api(admin, 'PUT', 'campus/offerings/' + extra,
            dict(expectedTeacherId='t_01', revision=0, code='RV-4', name='课程新名称'))
        with teacher.expect_response('**/academic/requests') as stale:
            submit.click()
        assert stale.value.status == 409
        expect(teacher.locator('.ac-message')).to_contain_text('请刷新')
        assert not api(admin, 'GET', 'academic')['requests']
        teacher.locator('.ac-refresh').click()
        expect(teacher.locator('.ac-message[role=alert]')).to_have_text(
            '已刷新，教学班已变更或不可用，请核对后重新选择。其他填写内容已保留。')
        choice = form.locator('[name=courseId]')
        expect(choice).to_be_focused()
        expect(choice).to_have_value('')
        expect(form.locator('[name=kind]')).to_have_value('EXTRA')
        expect(form.locator('[name=reason]')).to_have_value('班级活动')
        for key in ('date', 'start', 'end', 'roomId'):
            expect(form.locator('[name=' + key + ']')).to_have_value(slot[key])
        assert not form.evaluate('f => f.checkValidity()')
        choice.select_option(extra)
        expect(form.locator('[name=courseId] option:checked')).to_contain_text('课程新名称')
        with teacher.expect_response('**/academic/requests') as sent:
            submit.click()
        assert sent.value.ok
        assert sent.value.request.post_data_json['expectedCode'] == 'RV-4'
        assert sent.value.request.post_data_json['expectedRevision'] == 1
        expect(teacher.locator('.ac-request').first).to_contain_text('课程新名称')
        assert len(api(admin, 'GET', 'academic')['requests']) == 1
        assert not errors


def test_rescheduled_session_requires_reselection_before_request(browser, campus_engine):
    with campus_server(campus_engine) as base, ExitStack() as stack:
        errors = []
        teacher, admin = (browser.new_page() for _ in range(2))
        for page, account in ((teacher, 'teacher01'), (admin, 'admin01')):
            stack.callback(page.close)
            page.set_default_timeout(12000)
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto(base + '/#/login')
            login(page, (account, '123456'))

        def api(method, path, body=None):
            result = admin.request.fetch(base + '/api/' + path, method=method, data=body,
                                         headers=admin.evaluate('Store.headers()'))
            assert result.ok, (path, result.status)
            return result.json()

        term = api('POST', 'campus/terms', dict(title='课次版本', start='2098-01-01', end='2098-12-31'))
        course = api('POST', 'campus/offerings', dict(termId=term['termId'], code='MV-1', name='课程调整',
                     teacherId='t_01', credits=2, capacity=12))['courseId']
        slot = dict(courseId=course, roomId='rm_a', date='2098-10-09', start='08:00', end='09:00')
        session = api('POST', 'schedule/sessions', dict(kind='CLASS', rows=[slot]))['saved'][0]

        def current():
            return next(s for s in api('GET', 'schedule')['sessions'] if s['sessionId'] == session)

        source = current()
        proposal = dict(slot, date='2098-10-13')
        query = urlencode(dict(view='apply', schedule='MOVE', sessionId=session, version=source['version'], **proposal))
        teacher.goto(base + '/#/campus/requests?' + query)
        form = teacher.locator('[data-desk=apply] .ac-form')
        choice = form.locator('[name=sessionId]')
        expect(choice).to_have_value(session)
        status = teacher.locator('.ac-message')
        reason = form.locator('[name=reason]')
        reason.fill('校外实践')
        refresh = teacher.locator('.ac-refresh')
        refresh.click()
        expect(status).to_have_text('已刷新')
        expect(choice).to_have_value(session)
        expect(reason).to_have_value('校外实践')
        submit = form.get_by_role('button', name='提交申请', exact=True)
        for kind, day in [('MOVE', '2098-10-11'), ('CANCEL', '2098-10-12')]:
            if kind == 'CANCEL':
                form.locator('[name=kind]').select_option(kind)
                choice.select_option(session)
            api('PUT', 'schedule/sessions/' + session, dict(slot=dict(slot, date=day), version=source['version']))
            updated = current()
            assert updated['date'] == day and updated['version'] != source['version']
            refresh.click()
            expect(status).to_contain_text('原课次已变更或不可用')
            expect(status).to_have_attribute('role', 'alert')
            expect(choice).to_have_attribute('aria-describedby', 'ac-review-selection')
            expect(choice).to_be_focused()
            expect(choice).to_have_value('')
            expect(reason).to_have_value('校外实践')
            if kind == 'MOVE':
                for key in ('date', 'start', 'end', 'roomId'):
                    expect(form.locator('[name=' + key + ']')).to_have_value(proposal[key])
            submit.click()
            expect(choice).to_be_focused()
            assert not api('GET', 'academic')['requests']
            choice.select_option(session)
            expect(choice.locator('option:checked')).to_contain_text(day)
            expect(status).to_contain_text('已重新选择')
            source = updated
        with teacher.expect_response('**/academic/requests') as sent:
            submit.click()
        assert sent.value.ok
        assert sent.value.request.post_data_json['sessionVersion'] == source['version']
        requests = api('GET', 'academic')['requests']
        assert len(requests) == 1 and requests[0]['kind'] == 'CANCEL'
        assert current() == source
        assert not errors


def test_protected_class_requires_explicit_release(browser, campus_engine):
    with campus_server(campus_engine) as base, ExitStack() as stack:
        def session(account):
            page = browser.new_page(viewport={'width': 1366, 'height': 880})
            stack.callback(page.close)
            page.set_default_timeout(12000)
            page.goto(base + '/#/login')
            login(page, (account, '123456'))
            return page

        office = session('admin01')
        teacher = session('teacher01')
        klass = teacher.request.post(base+'/api/classes', data={'name': '保护验证班'},
                                     headers=teacher.evaluate('Store.headers()'))
        assert klass.status == 201
        cid = klass.json()['classId']
        program = office.request.put(base+'/api/campus/programs/'+cid, headers=office.evaluate('Store.headers()'),
                                     data=dict(faculty='信息学院', major='应用开发', year=2026))
        assert program.ok
        office.goto(base+'/#/campus/transcript')
        office.locator('[name=classId]').select_option(cid)
        office.locator('[name=courseId]').select_option('crs_02')
        office.get_by_role('button', name='列为必修').click()
        expect(office.locator('.rs-requirements')).to_contain_text('WEB-101')
        teacher.goto(base+'/#/teacher/classes')
        teacher.locator(f'[data-class="{cid}"]').click()
        teacher.locator('#del-class').click()
        teacher.locator('#dc-ok').click()
        expect(teacher.locator('#dc-err')).to_contain_text('应用开发')
        expect(teacher.locator('#dc-err')).to_contain_text('必修 1 门')
        screenshot(teacher, 'class-protection')
        teacher.locator('#dc-cancel').click()
        office.get_by_role('button', name='移除要求').click()
        office.locator('.decision-dialog [value=accept]').click()
        expect(office.locator('.rs-requirements')).not_to_contain_text('WEB-101')
        office.get_by_role('button', name='解除专业归属').click()
        office.locator('.decision-dialog [value=accept]').click()
        expect(office.get_by_role('button', name='解除专业归属')).to_have_count(0)
        teacher.locator('#del-class').click()
        with teacher.expect_response(lambda r: r.request.method == 'DELETE' and r.url.endswith('/classes/'+cid)) as resp:
            teacher.locator('#dc-ok').click()
        assert resp.value.status == 200
        expect(teacher.locator(f'[data-class="{cid}"]')).to_have_count(0)


def test_roster_history_protects_old_tabs(browser, campus_engine):
    with campus_server(campus_engine) as base, ExitStack() as stack:
        errors = []

        def session(account, width=1280):
            page = browser.new_page(viewport={'width': width, 'height': 920})
            stack.callback(page.close)
            page.set_default_timeout(12000)
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto(base + '/#/login')
            login(page, (account, '123456'))
            return page

        def api(page, method, path, body=None):
            response = page.request.fetch(base + '/api/' + path, method=method, data=body,
                                          headers=page.evaluate('Store.headers()'))
            assert response.ok, (path, response.status)
            return response.json()

        admin, teacher = session('admin01'), session('teacher01')
        first, second = session('s2026010101', 390), session('s2026010102')
        term = api(admin, 'POST', 'campus/terms', dict(title='席位核对', start='2020-01-01', end='2099-12-31'))
        course = api(admin, 'POST', 'campus/offerings', dict(term, code='TAB-1', name='插画实践',
                     teacherId='t_01', credits=2, capacity=1))['courseId']
        enroll, queue = 'schedule/enroll/' + course, 'schedule/waitlist/' + course
        catalog = base + '/#/campus/enroll?q=TAB-1'

        def info(page):
            return api(page, 'GET', 'schedule/enroll?q=TAB-1')['courses'][0]

        def remove(page, path):
            version = info(page)['rosterVersion']
            api(page, 'DELETE', path + '?expectedRosterVersion=' + version)

        def stale(page, button, path):
            with page.expect_response(lambda r: r.request.method == 'DELETE' and '/api/' + path + '?' in r.url) as req:
                button.click()
            assert req.value.status == 409 and req.value.json()['error'] == 'ROSTER_CHANGED'
            expect(page.locator('#toast-host')).to_contain_text('请刷新核对')
            page.evaluate("toast('成绩单同步失败', true, true); toast('课表已更新', false, true)")
            expect(page.locator('#toast-host')).to_contain_text('请刷新核对')
            expect(page.locator('#toast-host .toast.bad')).to_have_text('成绩单同步失败')

        assert api(first, 'POST', enroll)['status'] == 'ENROLLED'
        first.goto(catalog)
        first.locator('[data-enroll=drop]').click()
        teacher.goto(base + '/#/teacher/courses/' + course)
        teacher.locator('[data-tab=members]').click()
        discard = teacher.locator('[data-remove=stu_0101]')
        expect(discard).to_be_visible()
        remove(first, enroll)
        assert api(first, 'POST', enroll)['status'] == 'ENROLLED'
        stale(first, first.locator('[data-enroll=withdraw]'), enroll)
        stale(teacher, discard, 'teacher/courses/' + course + '/members/stu_0101')
        expect(first.locator('[data-enroll=drop]')).to_be_enabled()
        assert info(first)['joined']

        assert api(second, 'POST', enroll)['status'] == 'WAITING'
        second.goto(catalog)
        cancel = second.locator('[data-enroll=cancel]')
        expect(cancel).to_be_enabled()
        remove(second, queue)
        assert api(second, 'POST', enroll)['status'] == 'WAITING'
        stale(second, cancel, queue)
        assert info(second)['position'] == 1
        first.locator('[data-enroll=drop]').click()
        first.locator('[data-enroll=withdraw]').click()
        expect(first.locator('[data-enroll=join]')).to_be_visible()
        assert not info(first)['joined'] and info(second)['joined']

        admin.goto(base + '/#/campus/alerts')
        history = admin.locator('[data-history=log]')
        history.locator('[data-record-kind]').select_option('roster')
        query = history.locator('[name=q]')
        query.fill(course)
        query.press('Enter')
        rows = history.locator('tbody tr')
        expect(rows).to_have_count(8)
        promoted = rows.filter(has_text='候补转正').locator('[data-related]')
        request_id = promoted.get_attribute('data-related')
        promoted.click()
        expect(query).to_have_value(request_id)
        expect(rows).to_have_count(2)
        expect(rows.filter(has_text='候补转正')).to_contain_text('stu_0102')
        expect(rows.filter(has_text='退出课程')).to_contain_text('stu_0101')
        expect(history.locator(f'[data-related="{request_id}"]')).to_have_count(2)
        assert query.evaluate('field => field.scrollWidth <= field.clientWidth + 1')
        screenshot(admin, 'roster-history')
        for width in (390, 320):
            admin.set_viewport_size({'width': width, 'height': 844})
            picker = history.locator('[data-record-kind]')
            expect(picker).to_be_visible()
            assert picker.evaluate('field => field.clientWidth >= 120')
            assert admin.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')
            expect(rows).to_have_count(2)
        assert not errors
