"""End-to-end office flows. Use a disposable server with the teaching fixture."""
import pytest
from playwright.sync_api import expect

from e2e_test import browser  # noqa: F401
from e2e_test import submit_login
from enterprise_ui_test import login
from campus_test_server import campus_engine, campus_server  # noqa: F401


@pytest.fixture(scope='module')
def campus_base(campus_engine):
    with campus_server(campus_engine) as base:
        yield base


@pytest.fixture
def office(browser, campus_base):
    errors = []
    with browser.new_context(viewport={'width': 1366, 'height': 880}) as context:
        page = context.new_page()
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.set_default_timeout(8000)
        page.goto(campus_base + '/#/login')
        page.click('#fill-admin')
        role = submit_login(page, lambda: page.click('#login-btn'))
        assert role == 'ADMIN'
        expect(page.locator('.edu-hero')).to_contain_text('教务概览')
        yield page
        assert not errors, errors


def visit(page, tab):
    page.click(".service-toggle")
    page.locator('.edu-side-link[href="#/campus/' + tab + '"]').click()
    expect(page.locator(f'.edu[data-area="{tab}"] .edu-card').first).to_be_visible()


def submit(page, task, endpoint, **values):
    form = page.locator(f'[data-office="{task}"]')
    for key, value in values.items():
        field = form.locator(f'[name="{key}"]')
        if field.evaluate('e => e.tagName') == 'SELECT':
            field.select_option(value)
        else:
            field.fill(value)
    with page.expect_response('**/api/campus/' + endpoint) as response:
        form.locator('button[type=submit]').click()
        if task == 'handoff':
            page.click('.decision-dialog [value=accept]')
    assert response.value.ok, response.value.status
    return response.value.json() if response.value.body() else None


def test_campus_menu_reveals_current_page_and_restores_keyboard_focus(office):
    page = office
    page.locator('.allocation header button').last.click()
    expect(page.locator('.capacity-rows strong').first).to_contain_text('人')
    page.locator('.allocation header button').first.click()
    expect(page.locator('.capacity-rows strong').first).to_contain_text('%')
    page.locator('.capacity-rows summary').first.click()
    expect(page.locator('.capacity-rows details[open] p')).to_contain_text('剩余')
    days = page.locator('.agenda-days button')
    expect(days).to_have_count(7)
    initial = page.locator('.agenda-list').inner_text()
    days.last.click()
    expect(days.last).to_have_attribute('aria-pressed', 'true')
    expect(page.locator('.agenda-reset')).to_have_attribute('aria-pressed', 'false')
    page.click('.agenda-reset')
    expect(page.locator('.agenda-list')).to_have_text(initial, use_inner_text=True)
    page.set_viewport_size({'width': 1366, 'height': 670})
    toggle = page.locator('.service-toggle')
    expect(page.locator('.rail')).to_be_visible()
    first = page.locator('.rail > *').first.bounding_box()
    last = page.locator('.rail > *').last.bounding_box()
    assert first['y'] < 80 and abs(first['y'] - last['y']) < 2
    assert last['x'] > first['x'] + first['width']
    toggle.click()
    expect(page.locator('#staff-services a')).to_have_count(15)
    expect(page.locator('#staff-services [aria-current]')).to_have_text('教务概览')
    for tab in ('reviews', 'attendance', 'transcript', 'notices', 'attempts', 'requests'):
        link = page.locator(f'.edu-side-link[href="#/campus/{tab}"]')
        link.click()
        expect(page.locator(f'.edu[data-area="{tab}"] .edu-card').first).to_be_visible()
        expect(toggle).to_have_attribute('aria-expanded', 'false')
        toggle.click()
        expect(link).to_have_attribute('aria-current', 'page')
        expect(link).to_be_focused()
        expect(link).to_be_in_viewport(ratio=0.98)
    page.keyboard.press('Escape')
    expect(toggle).to_be_focused()
    page.evaluate("location.hash = '#/campus/home'")
    expect(page.locator('.edu-hero')).to_be_visible()
    page.set_viewport_size({'width': 390, 'height': 568})
    toggle.click()
    menu = page.get_by_role('dialog', name='全部教务')
    menu.evaluate('el => { el.scrollTop = el.scrollHeight }')
    notice = page.locator('.edu-side-link[href="#/campus/notices"]')
    notice.click()
    expect(page.locator('.edu[data-area=notices]')).to_be_visible()
    toggle.click()
    expect(notice).to_have_attribute('aria-current', 'page')
    expect(notice).to_be_in_viewport(ratio=0.98)
    expect(notice).to_be_focused()


def test_staff_credential_receipt_and_suspend(office):
    visit(office, 'staff')
    submit(office, 'staff', 'teachers', name='张老师', login='browser.ops', department='软件工程系')
    receipt = office.locator('dialog.edu-receipt')
    expect(receipt.locator('code')).not_to_be_empty()
    receipt.get_by_role('button').click()
    row = office.locator('tr').filter(has_text='browser.ops')
    row.get_by_role('button', name='停用').click()
    office.click('.decision-dialog [value=accept]')
    expect(row).to_contain_text('已停用')
    row.get_by_role('button', name='启用').click()
    expect(row).to_contain_text('使用中')


def test_repeat_course_across_terms(office):
    visit(office, 'terms')
    office.get_by_role('button', name='定位到新建学期').click()
    expect(office.get_by_role('heading', name='新建学期')).to_be_focused()
    term = submit(office, 'term', 'terms', title='浏览器春季学期', start='2027-02-01', end='2027-06-30')
    expect(office.locator('tr').filter(has_text='浏览器春季学期')).to_have_count(1)
    form = office.locator('[data-office="offering"]')
    form.locator('[name=mode]').select_option('repeat')
    form.locator('[name=ref]').select_option('crs_03')
    form.locator('[data-choose]').click()
    office.click('.cover-dialog [data-design=tea]')
    office.click('.cover-dialog [data-combine]')
    office.click('.cover-dialog [data-design=music]')
    office.click('.cover-dialog [data-save]')
    created = submit(office, 'offering', 'offerings', termId=term['termId'])
    expect(office.locator('tr').filter(has_text='DB-201')).to_have_count(2)
    form.locator('[name=mode]').select_option('repeat')
    form.locator('[name=ref]').select_option(created['courseId'])
    expect(form.locator('.course-preview [data-motif=tea] [data-secondary=music]')).to_be_visible()
    form.locator('[name=mode]').select_option('archive')
    expect(form.locator('[data-choose]')).to_be_hidden()


def test_capacity_preview_includes_exam_room_and_saved_roster(office, campus_base, browser):
    def seed(path, data, page=office):
        response = page.request.post(campus_base + '/api/' + path, data=data, headers=page.evaluate('Store.headers()'))
        assert response.ok, response.status
        return response.json()

    term = seed('campus/terms', {'title': '调额测试学期', 'start': '2020-01-01', 'end': '2099-12-31'})
    course = seed('campus/offerings', {'termId': term['termId'], 'teacherId': 't_01', 'code': 'LAB-90',
                                       'name': '数据实验', 'credits': 2, 'capacity': 1})['courseId']
    for kind, room, date in [('CLASS', 'rm_a', '2030-03-09'), ('EXAM', 'rm_b', '2030-06-09')]:
        seed('schedule/sessions', {'kind': kind, 'rows': [
            {'courseId': course, 'roomId': room, 'date': date, 'start': '09:00', 'end': '10:00'}]})
    for student, status in [('s2026010102', 'ENROLLED'), ('s2026010103', 'WAITING')]:
        with browser.new_context() as context:
            pupil = context.new_page()
            pupil.goto(campus_base + '/#/login')
            login(pupil, (student, '123456'))
            assert seed('schedule/enroll/' + course, {}, pupil)['status'] == status

    visit(office, 'terms')
    office.clock.set_fixed_time("2100-01-02T08:00:00Z")
    row = office.locator('tr').filter(has_text='LAB-90')
    edit = row.get_by_role('button', name='修改开课')
    edit.click()
    capacity = office.locator('#offering-editor').get_by_label('选课容量')
    preview = office.locator('#offering-editor [role=status]')
    expect(capacity).to_have_value('1')
    expect(capacity).to_be_editable(timeout=2000)
    capacity.fill('12')
    expect(preview).to_contain_text('实际名额 12 人')
    capacity.fill('90')
    expect(preview).to_contain_text('实际名额 80 人')
    expect(preview).to_contain_text('知行楼 201')
    submit(office, 'edit-offering', 'offerings/' + course)
    expect(row).to_contain_text('2 / 80')
    expect(row).to_contain_text('容量 90')
    edit.click()
    expect(capacity).to_have_value('90')
    capacity.fill('1')
    expect(preview).to_contain_text('不能低于 2 人')
    office.locator('#offering-editor button[type=submit]').click()
    expect(capacity).to_be_focused()
    expect(capacity).to_have_value('1')


def test_program_search_and_transfer(office):
    office.locator('[data-nav="#/campus/roster"]').click()
    expect(office.locator('#import-students')).to_be_visible()
    office.locator('[data-nav="#/campus/home"]').click()
    visit(office, 'directory')
    office.keyboard.press('Control+k')
    office.locator('.command-scopes button').last.click()
    office.locator('.command-option', has_text='转班记录').click()
    expect(office.locator('h2:focus')).to_contain_text('转班记录')
    submit(office, 'program', 'programs/cls_02', classId='cls_02', faculty='人工智能学院',
           major='智能科学', year='2026')
    expect(office.locator('tr').filter(has_text='智能科学')).to_have_count(1)
    office.fill('#edu-search input', '2026010101')
    office.click('#edu-search button')
    expect(office.locator('#student-rows tbody tr')).to_have_count(1)
    office.click('[data-transfer="stu_0101"]')
    submit(office, 'transfer', 'students/stu_0101/transfer', classId='cls_02', reason='学生申请转班')
    expect(office.locator('tr').filter(has_text='学生申请转班')).to_have_count(1)


def test_handoff_and_notice(office, browser, campus_base):
    visit(office, 'handoff')
    submit(office, 'handoff', 'courses/crs_01/handoff', courseId='crs_01', to='t_02')
    with browser.new_context() as context:
        page = context.new_page()
        page.goto(campus_base + '/#/login')
        login(page, ('teacher02', '123456'))
        page.locator('.campus-nav').first.click()
        visit(page, 'notices')
        notice = page.locator('.edu-notice').first
        expect(notice).to_contain_text('未读')
        page.click('#only-unread')
        expect(notice).to_be_visible()
        page.get_by_label('搜索通知').fill('不存在的通知')
        expect(page.locator('#notice-empty')).to_be_visible()
        page.get_by_label('搜索通知').fill('')
        expect(notice).to_be_visible()
        with page.expect_response('**/api/campus/notices/*/read') as response:
            notice.click()
        assert response.value.ok
        page.goto(campus_base + '/#/campus/notices')
        expect(notice).to_contain_text('已读')


def test_course_edits_and_full_code_across_terms(office, browser, campus_base):
    code = 'ALGEBRA-LONG-2024'
    with browser.new_context() as context:
        teacher = context.new_page()
        teacher.goto(campus_base + '/#/login')
        login(teacher, ('teacher01', '123456'))
        teacher.goto(campus_base + '/#/teacher/courses')
        teacher.click('#new-course')
        teacher.fill('#c-name', '矩阵初步')
        teacher.fill('#c-code', 'MATRIX-NEW')
        teacher.click('#c-submit')
        button = teacher.locator('.course-card').filter(has_text='MATRIX-NEW').locator('[data-edit-course]')
        first = button.get_attribute('data-edit-course')
        button.click()
        teacher.fill('#c-code', code)
        teacher.fill('#c-name', '线性代数')
        teacher.click('#c-submit')
        expect(teacher.locator('.course-card').filter(has_text=code)).to_contain_text('线性代数')

    visit(office, 'terms')
    for index, title in enumerate(('代数第一学期', '代数第二学期')):
        term = submit(office, 'term', 'terms', title=title, start='2020-01-01', end='2099-12-31')
        expect(office.locator('tr').filter(has_text=title)).to_have_count(1)
        created = submit(office, 'offering', 'offerings', mode='repeat' if index else 'archive',
                         ref=first, termId=term['termId'], addOpensOn='2020-01-01',
                         addClosesOn='2099-02-02', dropClosesOn='2099-03-03')
        row = office.locator('tr').filter(has_text=title).filter(has_text=code)
        expect(row).to_contain_text('2099-03-03')
    second = created['courseId']
    office.click(f'[data-edit-offering="{second}"]')
    expect(office.locator('#offering-editor [name=code]')).to_have_value(code)
    result = submit(office, 'edit-offering', 'offerings/' + second, dropClosesOn='2099-04-04')
    assert result['revision'] == 1
    expect(row).to_contain_text('2099-04-04')

    with browser.new_context() as context:
        student = context.new_page()
        student.goto(campus_base + '/#/login')
        login(student, ('s2026010101', '123456'))
        student.locator('.rail a[href="#/student/courses"]').click()
        student.locator('.study-links a[href="#/campus/enroll"]').click()
        student.fill('[data-catalog] [name=q]', code)
        student.click('[data-catalog] [type=submit]')
        expect(student.locator('[data-course]')).to_have_count(2)
        for course_id in (first, second):
            section = student.locator(f'[data-course="{course_id}"]')
            expect(section).to_contain_text(code)
            section.locator('[data-enroll=join]').click()
            expect(section.locator('[data-enroll=drop]')).to_be_visible()
        for tab in ('courses', 'grades'):
            student.goto(campus_base + '/#/student/' + tab)
            current = student.locator(f'[data-page="student-{tab}"]')
            current.locator('#student-course-search').fill(code)
            rows = current.locator('table.student-courses tbody tr:visible')
            expect(rows).to_have_count(2)
            expect(rows.filter(has_text='代数第一学期')).to_have_count(1)
            expect(rows.filter(has_text='代数第二学期')).to_have_count(1)
            current.locator('#student-term').select_option(label='代数第二学期')
            expect(rows).to_have_count(1)
            expect(rows).to_contain_text('代数第二学期')


def test_offering_directory_filter_keeps_form_drafts_and_focus(office):
    visit(office, 'terms')
    title = office.locator('[data-office=term] [name=title]')
    name = office.locator('[data-office=offering] [name=name]')
    title.fill('下学期草稿')
    name.fill('计算机网络')
    office.get_by_role('button', name='定位到课程目录').click()
    selector = office.locator('[data-office-term]')
    selector.select_option('term_autumn')
    expect(office.locator('.shell[data-route*="termId=term_autumn"] [data-office-term]')).to_be_focused()
    expect(selector).to_be_in_viewport()
    expect(title).to_have_value('下学期草稿')
    expect(name).to_have_value('计算机网络')
    selector.select_option('unassigned')
    expect(office.locator('.shell[data-route*="termId=unassigned"] [data-office-term]')).to_be_focused()
    offering = office.locator('[data-office=offering]')
    offering.locator('[name=mode]').select_option('archive')
    reference = offering.locator('[name=ref]').select_option(index=1)[0]
    offering.locator('[name=capacity]').fill('93')
    offering.locator('[name=credits]').fill('8')
    selector.select_option('')
    expect(office.locator('.shell[data-route="#/campus/terms"] [data-office-term]')).to_be_focused()
    expect(offering.locator('[name=ref]')).to_have_value(reference)
    expect(offering.locator('[name=capacity]')).to_have_value('93')
    expect(offering.locator('[name=credits]')).to_have_value('8')


def test_large_timetable_pages_after_date_filter_and_finds_deep_link(office, campus_base):
    def sessions(route):
        response = route.fetch()
        data = response.json()
        first = next(s for s in data['sessions'] if s['kind'] == 'CLASS')
        data['sessions'] = [dict(first, sessionId=f's{i}', rollTaken=False, hasLeave=False,
                                 date='2026-11-20' if i < 55 else '2026-11-21') for i in range(70)]
        route.fulfill(response=response, json=data)

    office.route('**/api/schedule', sessions)
    visit(office, 'timetable')
    rows = office.locator('[data-list] tbody tr')
    expect(rows).to_have_count(50)
    office.locator('[data-list-page="2"]').click()
    expect(rows).to_have_count(20)
    office.locator('[data-date="2026-11-21"]').click()
    expect(rows).to_have_count(15)
    office.locator('[data-date=""]').click()
    expect(rows).to_have_count(50)
    office.goto(campus_base + '/#/campus/timetable?session=s54')
    expect(rows).to_have_count(5)
    expect(office.locator('[data-move=s54]')).to_be_visible()


def test_grade_pages_search_all_records_and_preserve_unsent_changes(browser, campus_base):
    def many_records(route):
        response = route.fetch()
        data = response.json()
        data.update(grades=[dict(data['grades'][0], studentId=f'student{i}', studentName=f'同学{i}',
                                 sno=f'800{i:04d}', score=75) for i in range(110)],
                    reviews=[], changes=[])
        route.fulfill(response=response, json=data)

    with browser.new_context() as context:
        page = context.new_page()
        page.goto(campus_base + '/#/login')
        login(page, ('teacher01', '123456'))
        page.route('**/api/results/records', many_records)
        page.locator('.campus-nav').click()
        visit(page, 'reviews')
        rows = page.locator('.rs-record')
        expect(rows).to_have_count(50)
        rows.first.locator('summary').click()
        rows.first.locator('[name=reason]').fill('第一条记录的依据')
        page.locator('[data-list-page="2"]').click()
        expect(rows.first).to_contain_text('8000050')
        page.get_by_label('查找成绩').fill('8000109')
        expect(rows).to_have_count(1)
        expect(rows.first).to_contain_text('8000109')
        page.get_by_label('查找成绩').fill('')
        rows.first.locator('summary').click()
        expect(rows.first).to_contain_text('8000000')
        expect(rows.first.locator('[name=reason]')).to_have_value('第一条记录的依据')
