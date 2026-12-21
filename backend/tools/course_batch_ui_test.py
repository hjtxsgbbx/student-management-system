"""Batch writes run against a private, seeded H2 instance."""
import pytest
from playwright.sync_api import expect

from enterprise_ui_test import TEACHER, browser as browser, login
from local_test_server import test_server as isolated_server


@pytest.fixture(scope='module')
def batch_base():
    with isolated_server(verification_fixture=True) as base:
        yield base


@pytest.fixture
def page(browser, batch_base):
    errors = []
    with browser.new_context(viewport={'width': 1366, 'height': 850}) as context:
        tab = context.new_page()
        tab.set_default_timeout(12_000)
        tab.on('pageerror', lambda error: errors.append(str(error)))
        tab.goto(batch_base + '/#/login')
        yield tab
        assert not errors, errors


def test_teacher_batch_maps_lines_and_keeps_edited_preview_closed(page, batch_base):
    login(page, TEACHER)
    page.goto(batch_base + '/#/teacher/courses')
    page.set_viewport_size({'width': 320, 'height': 705})
    page.click('#batch-courses')
    field = page.locator('#batch-input')
    field.fill('课程代码,课程名称\n\nDB-201,重复\nBC-2,批量测试乙\nBC-3,多列,多余')
    page.click('#batch-preview')
    report = page.locator('#batch-report')
    expect(report).to_contain_text('2 行有误')
    expect(report).to_contain_text('已被使用')
    expect(report).to_contain_text('应为 2 列')
    expect(page.locator('#batch-save')).to_be_disabled()
    report.get_by_role('button', name='第 3 行').click()
    assert field.evaluate('e=>e.value.slice(e.selectionStart,e.selectionEnd)') == 'DB-201,重复'
    assert page.locator('.course-batch').evaluate('e=>e.scrollWidth <= e.clientWidth')
    field.fill('BC-1\t批量测试甲\nBC-2\t批量测试乙')
    page.click('#batch-preview')
    expect(page.locator('#batch-save')).to_be_enabled()
    field.fill('BC-1\t批量测试甲\nBC-3\t批量测试丙')
    expect(page.locator('#batch-save')).to_be_disabled()
    page.click('#batch-preview')
    page.click('#batch-save')
    expect(page.locator('.course-card', has_text='批量测试甲')).to_contain_text('未归入学期')
    expect(page.locator('.course-card', has_text='批量测试丙')).to_be_visible()
    expect(page.locator('.course-card', has_text='批量测试乙')).to_have_count(0)


def test_office_batch_copy_is_empty_and_uses_the_new_teacher(page, batch_base, browser):
    login(page, ('admin01', '123456'))
    page.goto(batch_base + '/#/campus/terms')
    form = page.locator('[data-office=term]')
    form.locator('[name=title]').fill('批量新学期')
    form.locator('[name=start]').fill('2030-01-01')
    form.locator('[name=end]').fill('2030-06-30')
    with page.expect_response('**/api/campus/terms') as response:
        form.locator('button[type=submit]').click()
    term = response.value.json()['termId']
    expect(page.locator('[data-office=offering] [name=termId]')).to_contain_text('批量新学期')
    page.set_viewport_size({'width': 390, 'height': 790})
    page.click('#bulk-offerings')
    page.select_option('#batch-term', term)
    page.select_option('#batch-teacher', 't_02')
    page.fill('#batch-input', 'BC-6,批量选修,1.25,44\nBC-7,批量实习,1,1.5')
    page.click('#batch-window summary')
    opening = page.locator('#batch-window [name=addOpensOn]')
    opening.fill('1899-12-31')
    page.click('#batch-window summary')
    page.click('#batch-preview')
    expect(page.locator('#batch-report')).to_contain_text('完整有效的选退课日期')
    expect(opening).to_be_visible()
    expect(page.locator('#batch-save')).to_be_disabled()
    opening.fill('')
    page.click('#batch-preview')
    expect(page.locator('#batch-report')).to_contain_text('2 行有误')
    page.select_option('#batch-mode', 'copy')
    page.select_option('#batch-source', 'term_autumn')
    page.check('#batch-sources input[value=crs_01]')
    page.check('#batch-sources input[value=crs_03]')
    page.click('#batch-preview')
    expect(page.locator('#batch-report')).to_contain_text('已核对 2 门')
    assert page.locator('.course-batch').evaluate('e=>e.scrollWidth <= e.clientWidth')
    with page.expect_response('**/api/campus/offerings/batch') as created:
        page.click('#batch-save')
    assert len(created.value.json()['courseIds']) == 2
    with browser.new_context() as context:
        teacher = context.new_page()
        teacher.goto(batch_base + '/#/login')
        login(teacher, ('teacher02', '123456'))
        teacher.goto(batch_base + '/#/teacher/courses')
        copies = teacher.locator('.course-card', has_text='批量新学期')
        expect(copies).to_have_count(2)
        for card in copies.all():
            expect(card).to_contain_text('待加入成员')


def test_score_errors_name_the_member_and_select_the_source_line_or_cell(page, batch_base):
    login(page, TEACHER)
    page.goto(batch_base + '/#/teacher/courses/crs_01?group=grp_01a')
    page.click('#paste-scores')
    data = page.locator('#paste-data')
    data.fill('学号,成绩\n2026010101,-1\n2026010102,101\n2026010103,65.22\n2026010104,八十')
    page.click('#paste-review')
    issues = page.locator('.paste-issues li')
    expect(issues).to_have_count(4)
    for index, (name, reason) in enumerate([('张伟', '低于 0'), ('李静', '超过 100'),
                                           ('王强', '一位小数'), ('赵敏', '十进制数字')]):
        expect(issues.nth(index)).to_contain_text(name)
        expect(issues.nth(index)).to_contain_text(reason)
    expect(page.locator('#paste-save')).to_be_disabled()
    issues.nth(2).get_by_role('button').click()
    assert data.evaluate('e=>e.value.slice(e.selectionStart,e.selectionEnd)') == '2026010103,65.22'
    data.fill('学号,成绩\n2026010101,83\n2026010102,70.5')
    page.click('#paste-review')
    expect(page.locator('#paste-save')).to_be_enabled()
    # A membership change between preview and save must point back to the pasted row.
    page.route('**/scoresheets/grp_01a', lambda route: route.fulfill(status=400, json={
        'error': 'INVALID_SCORE', 'partialSave': False,
        'fieldErrors': [{'studentId': 'stu_0102', 'reason': '该学生不在本成绩单中'}],
    }))
    page.click('#paste-save')
    expect(issues).to_have_count(1)
    expect(issues).to_contain_text('李静')
    expect(issues).to_contain_text('不在本成绩单中')
    issues.get_by_role('button').click()
    assert data.evaluate('e=>e.value.slice(e.selectionStart,e.selectionEnd)') == '2026010102,70.5'
    expect(page.locator('#paste-save')).to_be_disabled()
    page.click('#paste-cancel')
    page.fill('input[data-student=stu_0101]', '-1')
    page.fill('input[data-student=stu_0103]', '79.55')
    page.click('#ws-save')
    expect(page.locator('#ws-msg')).to_contain_text('一位小数')
    page.locator('#ws-msg button', has_text='王强').click()
    expect(page.locator('input[data-student=stu_0103]')).to_be_focused()


def test_bulk_add_keeps_the_selected_sheet_and_deep_link(page, batch_base):
    login(page, TEACHER)
    url = batch_base + '/#/teacher/courses/crs_01?group=grp_01b'
    page.goto(url)
    page.click('#bulk-top')
    page.select_option('#b-class', 'cls_02')
    page.click('#b-preview-btn')
    expect(page.locator('#b-run')).to_be_enabled()
    with page.expect_response('**/crs_01/members') as refresh:
        page.click('#b-run')
    assert refresh.value.ok
    expect(page.locator('#group-select')).to_have_value('grp_01b')
    expect(page.locator('.score-input')).to_have_count(10)
    expect(page).to_have_url(url)


def test_first_bulk_after_last_group_disappears_drops_stale_link(page, batch_base):
    login(page, TEACHER)
    url = batch_base + '/#/teacher/courses/crs_04'
    page.goto(url + '?group=retired_group')
    expect(page.locator('#bulk-empty')).to_be_visible()
    expect(page).to_have_url(url)
    page.click('#bulk-empty')
    page.select_option('#b-class', 'cls_01')
    page.click('#b-preview-btn')
    page.click('#b-run')
    expect(page.locator('.score-input')).to_have_count(6)
    expect(page).to_have_url(url)
    page.reload()
    expect(page.locator('.score-input')).to_have_count(6)


def test_removed_member_during_paste_marks_original_line(page, batch_base):
    login(page, TEACHER)
    page.goto(batch_base + '/#/teacher/courses/crs_01?group=grp_01a')
    page.click('#paste-scores')
    data = page.locator('#paste-data')
    data.fill('学号,成绩\n2026010102,70.5\n2026010101,83')
    page.click('#paste-review')
    expect(page.locator('#paste-save')).to_be_enabled()
    headers = page.evaluate('Store.headers()')
    members = batch_base + '/api/teacher/courses/crs_01/members'
    roster = page.request.get(members, headers=headers).json()['members']
    seat = next(r for r in roster if r['studentId'] == 'stu_0101')
    assert page.request.delete(members + '/stu_0101', headers=headers,
                               params={'expectedRosterVersion': seat['rosterVersion']}).ok
    try:
        with page.expect_response('**/scoresheets/grp_01a') as write:
            page.click('#paste-save')
        assert write.value.status == 409 and write.value.json()['error'] == 'STALE_VERSION'
        issue = page.locator('.paste-issues li')
        expect(issue).to_have_count(1)
        expect(issue).to_contain_text('不在本成绩单中')
        issue.get_by_role('button').click()
        assert data.evaluate('e=>e.value.slice(e.selectionStart,e.selectionEnd)') == '2026010101,83'
        expect(page.locator('#paste-save')).to_be_disabled()
    finally:
        assert page.request.post(members, headers=headers, data={'studentId': 'stu_0101'}).ok
