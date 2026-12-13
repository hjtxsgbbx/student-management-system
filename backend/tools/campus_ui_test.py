"""End-to-end office flows. Use a disposable server with the teaching fixture."""
import pytest
from playwright.sync_api import expect

from e2e_test import browser  # noqa: F401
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
        page.click('#login-btn')
        expect(page.locator('.edu-hero')).to_contain_text('教务概览')
        yield page
        assert not errors, errors


def visit(page, tab):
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


def test_campus_menu_preserves_scroll_and_reveals_direct_links(office):
    page = office
    page.set_viewport_size({'width': 1366, 'height': 670})
    side = page.locator('#app-sidebar')
    offset = side.evaluate('el => { el.scrollTop = el.scrollHeight; return el.scrollTop }')
    assert offset > 0
    for tab in ('reviews', 'attendance', 'transcript', 'notices', 'attempts'):
        link = page.locator(f'.edu-side-link[href="#/campus/{tab}"]')
        top = link.bounding_box()['y']
        link.click()
        expect(link).to_have_attribute('aria-current', 'page')
        assert abs(link.bounding_box()['y'] - top) < 2
        assert abs(side.evaluate('el => el.scrollTop') - offset) < 2
    page.evaluate("location.hash = '#/campus/home'")
    expect(page.locator('.edu-side-link[aria-current]')).to_have_text('教务概览')
    expect(page.locator('.edu-side-link[aria-current]')).to_be_in_viewport(ratio=0.98)
    page.set_viewport_size({'width': 390, 'height': 568})
    page.click('.side-toggle')
    side.evaluate('el => { el.scrollTop = el.scrollHeight }')
    notice = page.locator('.edu-side-link[href="#/campus/notices"]')
    notice.click()
    expect(notice).to_have_attribute('aria-current', 'page')
    page.click('.side-toggle')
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


def test_program_search_and_transfer(office):
    office.locator('[data-nav="#/campus/roster"]').click()
    expect(office.locator('#import-students')).to_be_visible()
    office.locator('[data-nav="#/campus/home"]').click()
    visit(office, 'directory')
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
        with page.expect_response('**/api/campus/notices/*/read') as response:
            notice.click()
        assert response.value.ok
        page.goto(campus_base + '/#/campus/notices')
        expect(notice).to_contain_text('已读')
