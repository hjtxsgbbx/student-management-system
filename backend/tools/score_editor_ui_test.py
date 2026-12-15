"""Real browser regressions. Requires a disposable seeded instance."""
import pytest
from playwright.sync_api import expect

from e2e_test import BASE, STUDENT, TEACHER, browser, login, page  # noqa: F401

SHEET = BASE + '/#/teacher/courses/crs_01?group=grp_01b'


def test_filters_invalid_input_undo_and_bulk_guard(page):
    login(page, TEACHER)
    page.goto(SHEET)
    first = page.locator('[data-student="stu_0201"]')
    page.click('[data-tally="missing"]')
    expect(page.locator('#score-filter')).to_have_value('missing')
    expect(first).to_be_visible()
    expect(page.locator('tr[data-row]:visible')).to_have_count(1)
    page.click('[data-tally="missing"]')
    expect(page.locator('#score-filter')).to_have_value('all')
    page.select_option('#score-filter', 'failed')
    expect(page.locator('[data-tally="failed"]')).to_have_attribute('aria-pressed', 'true')
    expect(page.locator('tr[data-row]:visible')).to_have_count(1)
    page.select_option('#score-filter', 'all')
    page.fill('#score-search', '孙悦')
    expect(page.locator('tr[data-row]:visible')).to_have_count(1)
    page.fill('#score-search', '00000000000')
    page.click('#score-reset')
    expect(page.locator('tr[data-row]:visible')).to_have_count(4)
    submissions = []
    page.on('request', lambda r: submissions.append(r.url) if r.method == 'PUT' else None)
    # The keypad holds a separate draft for the current selection, including a real zero.
    page.click('[data-tally="missing"]')
    page.keyboard.press('Alt+e')
    expect(page.locator('#rapid-position')).to_have_text('第 1 / 1 人')
    page.click('[data-digit="0"]')
    page.keyboard.press('Escape')
    expect(first).to_have_value('')
    page.click('[data-tally="missing"]')
    page.keyboard.press('Control+k')
    page.locator('.command-scopes button').last.click()
    page.locator('.command-option', has_text='逐个录分').click()
    page.fill('#rapid-value', '101')
    expect(page.locator('#rapid-next')).to_be_disabled()
    expect(page.locator('#rapid-apply')).to_be_disabled()
    page.fill('#rapid-value', '85.1')
    page.keyboard.press('Enter')
    expect(page.locator('#rapid-position')).to_have_text('第 2 / 4 人')
    page.keyboard.press('Shift+Enter')
    expect(page.locator('#rapid-value')).to_have_value('85.1')
    page.click('[data-digit="退格"]')
    expect(page.locator('#rapid-value')).to_have_value('')
    for digit in '85.5':
        page.click(f'[data-digit="{digit}"]')
    page.click('#rapid-apply')
    expect(first).to_have_value('85.5')
    expect(page.locator('#class-progress')).to_have_text('4 / 4')
    expect(page.locator('#sheet-analysis')).to_be_hidden()
    page.click('#toggle-analysis')
    expect(page.locator('#sheet-analysis')).to_be_visible()
    expect(page.locator('#sheet-rate')).to_have_text('75.0%')
    page.click('[data-range=from85]')
    expect(page.locator('#score-filter')).to_have_value('from85')
    expect(first).to_be_visible()
    page.click('[data-range=from85]')
    expect(page.locator('#score-filter')).to_have_value('all')
    assert not submissions
    for value in ('1e2', '0x10', '90.05', '-1'):
        first.fill(value)
        page.click('#ws-save')
        expect(page.locator('#ws-msg')).to_contain_text('非法分数')
        expect(first).to_have_attribute('aria-invalid', 'true')
    assert not submissions
    first.fill('0')
    expect(page.locator('[data-tally="missing"] strong')).to_have_text('0')
    expect(page.locator('[data-tally="failed"] strong')).to_have_text('2')
    expect(page.locator('#score-summary')).to_contain_text('未录入 0 · 低于 60 分 2')
    page.click('#bulk-top')
    expect(page.locator('#toast-host')).to_contain_text('请先暂存')
    expect(first).to_have_value('0')
    page.click('#revert-page')
    page.click('.decision-dialog [value=accept]')
    expect(first).to_have_value('')
    expect(page.locator('#ws-save')).to_be_disabled()


def test_batch_class_change_invalidates_previous_preview(page):
    login(page, TEACHER)
    page.goto(SHEET)
    page.click('#bulk-top')
    page.select_option('#b-class', 'cls_02')
    page.click('#b-preview-btn')
    expect(page.locator('#b-run')).to_be_enabled()
    page.select_option('#b-class', 'cls_01')
    expect(page.locator('#b-run')).to_be_disabled()
    expect(page.locator('#b-preview')).to_contain_text('重新预览')
    pending = []
    page.route('**/members:bulk', lambda route: pending.append(route))
    with page.expect_request('**/members:bulk'):
        page.click('#b-preview-btn')
    page.select_option('#b-class', 'cls_02')
    pending[0].fulfill(json={'className': '旧班级', 'toAdd': 2})
    page.click('#b-preview')
    expect(page.locator('#b-run')).to_be_disabled()
    expect(page.locator('#b-preview')).to_contain_text('重新预览')


def test_paused_write_keeps_input_and_network_failure_is_recoverable(page):
    login(page, TEACHER)
    page.goto(SHEET)
    first = page.locator('[data-student="stu_0201"]')
    first.fill('73')
    held = []
    page.route('**/scoresheets/grp_01b', lambda route: held.append(route))
    with page.expect_request('**/scoresheets/grp_01b'):
        first.press('Control+s')
    expect(first).to_be_disabled()
    expect(page.locator('#ws-confirm')).to_be_disabled()
    held[0].abort()
    expect(page.locator('#ws-msg')).to_contain_text('暂存失败')
    expect(first).to_be_enabled()
    expect(first).to_have_value('73')
    expect(page.locator('#ws-save')).to_be_enabled()


def test_two_reviewers_preserve_unrelated_changes_and_block_stale_publication(page):
    login(page, TEACHER)
    page.goto(SHEET)
    other = page.context.new_page()
    try:
        other.goto(SHEET)
        first = page.locator('[data-student="stu_0201"]')
        second = other.locator('[data-student="stu_0202"]')
        first.fill('78')
        second.fill('97')
        other.click('#ws-save')
        expect(other.locator('#draft-indicator')).to_have_text('已暂存')
        page.click('#ws-save')
        expect(page.locator('.score-conflict')).to_contain_text('97')
        with page.expect_request(lambda r: r.method == 'PUT') as write:
            page.click('#keep-mine')
        assert write.value.post_data_json['scores'] == [{'studentId':'stu_0201', 'score':78}]
        expect(page.locator('[data-student="stu_0202"]')).to_have_value('97')
        expect(first).to_have_value('78')
        page.click('#ws-confirm')
        other.reload()
        second.fill('96')
        other.click('#ws-save')
        expect(other.locator('#draft-indicator')).to_have_text('已暂存')
        page.click('#publish-now')
        expect(page.locator('#ws-msg')).to_contain_text('重新核对')
        page.click('#reload-review')
        expect(page.locator('[data-student="stu_0202"]')).to_have_value('96')
        expect(page.locator('#ws-save')).to_be_visible()
    finally:
        other.close()


@pytest.mark.parametrize('width', [320, 390, 768, 1366])
def test_workflow_controls_are_reachable_without_horizontal_scroll(page, width):
    page.set_viewport_size({'width': width, 'height': 820})
    failures = []
    page.on('response', lambda r: failures.append(r.url) if r.status >= 400 else None)
    page.on('pageerror', lambda e: failures.append(str(e)))
    login(page, TEACHER)
    expect(page.locator('#resume-sheet')).to_be_in_viewport()
    for route, selector in [('teacher/courses', '#catalog-sort'),
                            ('teacher/courses/crs_01?view=overview', '#course-groups'),
                            ('teacher/courses/crs_01?group=grp_01a', '#score-search')]:
        page.goto(BASE + '/#/' + route)
        expect(page.locator(selector)).to_be_visible()
        assert page.locator('.body-inner').evaluate('el => el.scrollWidth <= el.clientWidth + 1')
        if selector == '#catalog-sort':
            page.locator('[data-catalog-view="list"]').click()
            assert page.locator('#catalog-results .panel').evaluate('el => el.scrollWidth <= el.clientWidth + 1')
    page.click('[data-logout]')
    login(page, STUDENT)
    page.locator('.rail a[href="#/student/grades"]').click()
    expect(page.locator('.student-courses tbody tr').first).to_be_in_viewport()
    page.fill('#student-course-search', 'DB-201')
    page.select_option('#student-course-sort', 'score')
    page.select_option('#student-status', 'FAILED')
    expect(page.locator('.student-courses tbody tr:visible')).to_have_count(1)
    page.click('#refresh-grades')
    expect(page.locator('#student-course-sort')).to_have_value('score')
    expect(page.locator('#student-course-search')).to_have_value('DB-201')
    assert not failures


def test_incomplete_sheet_identifies_student_and_recovers_from_hidden_row(page):
    login(page, TEACHER)
    page.goto(BASE + '/#/teacher/courses/crs_01?group=grp_01a')
    page.select_option('#score-filter', 'failed')
    page.click('#ws-confirm')
    page.click('#publish-now')
    notice = page.locator('#ws-msg')
    expect(notice).to_contain_text('张伟')
    expect(notice).to_contain_text('2026010101')
    expect(notice).not_to_contain_text('其他分页')
    page.click('#fix-missing')
    expect(page.locator('[data-student="stu_0101"]')).to_be_focused()
    expect(page.locator('#score-filter')).to_have_value('all')
