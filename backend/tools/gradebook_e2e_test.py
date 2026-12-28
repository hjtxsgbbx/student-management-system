"""期末版验收；对独立、全新演示实例运行。复用现有 Edge 登录夹具。"""
import csv
import io

from playwright.sync_api import expect
from e2e_test import BASE, STUDENT, TEACHER, browser as browser, hold_request, login, page as page


def test_board_filters_chart_and_opens_exact_group(page):
    login(page, TEACHER)
    page.select_option('#board-course', 'crs_01')
    expect(page.locator('#metric-recorded')).to_have_text('6 / 8')
    expect(page.locator('#band-below60')).to_have_text('3')
    page.locator('.band-choice').first.press('Enter')
    page.locator('.band-choice').last.hover()
    expect(page.locator('.band-choice').first).to_have_attribute('aria-pressed', 'true')
    expect(page.locator('.plot-ring b')).to_have_text('3')
    expect(page.locator('.band-inspect a')).to_have_count(2)
    expect(page.locator('.band-inspect a').first).to_have_attribute('href', '#/teacher/courses/crs_01?group=grp_01a')
    page.get_by_role('button', name='仅已公布').click()
    expect(page.locator('.band-inspect')).to_have_count(0)
    expect(page.locator('#distribution')).to_contain_text('暂无已公布分数')
    page.get_by_role('button', name='含草稿').click()
    page.locator('#queue a[href$="group=grp_01b"]').click()
    expect(page.locator('#group-select')).to_have_value('grp_01b')
    expect(page.locator('input[data-student="stu_0201"]')).to_be_visible()


def test_export_feedback_and_private_printable_report(page):
    login(page, TEACHER)
    page.goto(BASE + '/#/teacher/courses/crs_03?group=grp_03a')
    expect(page.locator('#sheet-average')).to_have_text('69.8')
    expect(page.locator('#focus-entry')).to_have_count(0)
    with page.expect_download() as downloading:
        page.click('#export-sheet')
    text = downloading.value.path().read_text(encoding='utf-8-sig')
    rows = list(csv.reader(io.StringIO(text)))
    assert len(rows) == 4 and any('42.0' in row for row in rows)
    page.locator('[data-note="stu_0101"]').click()
    page.get_by_label('给学生的评语').fill('答辩验收：再练一次进程调度。')
    page.get_by_role('button', name='保存评语').click()
    expect(page.locator('dialog')).to_have_count(0)
    page.click('[data-logout]')
    login(page, STUDENT)
    page.locator('.rail a[href="#/student/grades"]').click()
    page.get_by_role('link', name='个人成绩单').click()
    report = page.locator('#transcript')
    expect(report).to_contain_text('答辩验收：再练一次进程调度。')
    expect(report).to_contain_text('0.0')
    expect(report).not_to_contain_text('JavaWeb 应用开发')
    assert page.locator('#transcript tbody tr').count() == 2
    page.emulate_media(media='print')
    expect(page.locator('.rail')).to_be_hidden()
    expect(report).to_be_visible()


def test_mobile_nav_and_empty_filter(page):
    page.set_viewport_size({'width':390, 'height':844})
    login(page, STUDENT)
    page.locator('.rail a[href="#/student/grades"]').click()
    expect(page.get_by_role('link', name='个人成绩单')).to_be_visible()
    page.locator('.course-compare summary').click()
    expect(page.locator('.score-strips a')).to_have_count(2)
    expect(page.locator('.score-strips')).to_contain_text('0.0')
    expect(page.locator('.score-strips')).not_to_contain_text('JavaWeb')
    page.locator('.score-strips a[href$="/crs_03"]').click()
    expect(page.locator('#detail-score')).to_contain_text('42')
    page.go_back()
    page.locator('.metric-link[href$="status=PUBLISHED"]').click()
    expect(page.locator('#student-status')).to_have_value('PUBLISHED')
    expect(page.locator('.student-courses tbody tr')).to_have_count(2)
    page.locator('.metric-link[aria-current]').click()
    expect(page.locator('#student-status')).to_have_value('ALL')
    page.click('#study-toggle')
    page.select_option('#student-status', 'PASSED')
    expect(page.get_by_text('当前筛选没有课程')).to_be_visible()
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')


def test_feedback_pending_save_and_sheet_refresh_protect_edits(page):
    login(page, TEACHER)
    page.goto(BASE + '/#/teacher/courses/crs_03?group=grp_03a')
    search = page.locator('#score-search')
    search.fill('张伟')
    opener = page.locator('[data-note="stu_0101"]')
    opener.click()
    note = page.get_by_label('给学生的评语')
    note.fill('请补充例子。')
    page.keyboard.press('Escape')
    page.locator('.decision-dialog [value=cancel]').click()
    expect(note).to_have_value('请补充例子。')
    save = page.locator('.note-dialog [type=submit]')
    cancel = page.locator('.note-dialog [data-close]')
    pending = hold_request(page, save.click, '**/feedback/stu_0101')
    expect(note).not_to_be_editable()
    expect(save).to_be_disabled()
    expect(cancel).to_be_disabled()
    page.keyboard.press('Escape')
    expect(note).to_be_visible()
    original = page.url
    page.evaluate("history.back()")
    expect(page.locator('.note-dialog[data-writing]')).to_be_visible()
    expect(page).to_have_url(original)
    pending.abort()
    expect(note).to_be_editable()
    expect(cancel).to_be_enabled()
    expect(note).to_have_value('请补充例子。')
    note.fill('请补充一个进程调度的例子。')
    sheet = hold_request(page, save.click, '**/scoresheets/grp_03a?*')
    expect(opener).to_be_disabled()
    sheet.continue_()
    expect(opener).to_be_enabled()
    expect(search).to_have_value('张伟')
    expect(opener).to_be_focused()
    opener.click()
    expect(note).to_have_value('请补充一个进程调度的例子。')


def test_feedback_conflict_keeps_edits_and_shows_current_note(page):
    login(page, TEACHER)
    url = BASE + '/#/teacher/courses/crs_03?group=grp_03a'
    page.goto(url)
    other = page.context.new_page()
    try:
        other.goto(url)
        for tab in (page, other):
            tab.locator('[data-note="stu_0105"]').click()
        other.get_by_label('给学生的评语').fill('先完成本章练习。')
        other.get_by_role('button', name='保存评语').click()
        expect(other.locator('dialog')).to_have_count(0)
        page.get_by_label('给学生的评语').fill('再整理一份错题清单。')
        save = page.get_by_role('button', name='保存评语')
        save.click()
        expect(save).to_be_disabled()
        page.get_by_role('button', name='查看最新评语').click()
        expect(page.locator('#note-error')).to_contain_text('先完成本章练习。')
        expect(page.get_by_label('给学生的评语')).to_have_value('再整理一份错题清单。')
        save.click()
        expect(page.locator('dialog')).to_have_count(0)
    finally:
        other.close()


def test_publish_feedback_refresh_and_print_same_student(page, browser):
    # Separate contexts let the student stay signed in while the teacher works.
    student = browser.new_context()
    try:
        pupil = student.new_page()
        login(pupil, STUDENT)
        pupil.locator('.rail a[href="#/student/grades"]').click()
        course = pupil.get_by_role('row').filter(has_text='JavaWeb 应用开发')
        expect(course).to_contain_text('未公布')
        login(page, TEACHER)
        page.locator('#queue a[href$="group=grp_01a"]').click()
        page.get_by_label('张伟的成绩').fill('78')
        page.click('#ws-save')
        expect(page.get_by_text('版本 v7', exact=False)).to_be_visible()
        pupil.click('#refresh-grades')
        expect(course).to_contain_text('未公布')
        page.click('#ws-confirm')
        page.get_by_role('button', name='确认公布').click()
        expect(page.locator('[data-group="grp_01a"]')).to_contain_text('已确认')
        page.locator('[data-note="stu_0101"]').click()
        page.get_by_label('给学生的评语').fill('接下来练习事务回滚。')
        page.get_by_role('button', name='保存评语').click()
        expect(page.locator('dialog')).to_have_count(0)
        # The other browser learns of a publication without a manual reload.
        expect(course).to_contain_text('78.0', timeout=10000)
        pupil.get_by_role('link', name='个人成绩单').click()
        expect(pupil.locator('#transcript tr').filter(has_text='JavaWeb 应用开发')).to_contain_text('接下来练习事务回滚。')
        assert pupil.pdf(prefer_css_page_size=True).startswith(b'%PDF-')
    finally:
        student.close()


def test_live_board_studio_filters_exports_and_restores_url(page):
    """Exercise new controls through packaged HTTP resources and the real aggregate API."""
    login(page, TEACHER)
    expect(page.locator('#board-data')).not_to_have_attribute('aria-busy', 'true')
    page.select_option('#board-course', 'crs_01')
    page.fill('#board-search', 'JavaWeb')
    page.select_option('#board-sort', 'progress')
    page.locator('[data-board-view="compare"]').click()
    expect(page.locator('#queue a')).to_have_count(2)
    expect(page.locator('#queue')).to_have_attribute('data-view', 'compare')
    expect(page.locator('#queue [role="progressbar"]')).to_have_count(2)
    assert 'view=compare' in page.url and 'q=JavaWeb' in page.url
    with page.expect_download() as download:
        page.click('#board-export')
    rows = list(csv.reader(io.StringIO(download.value.path().read_text(encoding='utf-8-sig'))))
    assert len(rows) == 3 and all('JavaWeb' in row[0] for row in rows[1:])
    before = page.url
    page.reload()
    expect(page.locator('#board-search')).to_have_value('JavaWeb')
    expect(page.locator('#board-course')).to_have_value('crs_01')
    expect(page.locator('#queue')).to_have_attribute('data-view', 'compare')
    with page.expect_response(lambda response: response.url.endswith('/api/teacher/gradebook') and response.request.method == 'GET') as refreshed:
        page.click('#board-refresh')
    assert refreshed.value.status == 200
    expect(page.locator('#board-data')).not_to_have_attribute('aria-busy', 'true')
    expect(page.locator('#board-notice')).to_be_empty()
    expect(page.locator('#queue a')).to_have_count(2)
    assert page.url == before


def test_published_phone_returns_to_student_and_opens_their_change_request(page):
    page.set_viewport_size({'width': 320, 'height': 568})
    login(page, TEACHER)
    page.goto(BASE + '/#/teacher/courses/crs_03?group=grp_03a')
    expect(page.locator('.published-notice')).to_contain_text('分数已锁定，评语可编辑')
    expect(page.locator('.score-input')).to_have_count(0)
    row = page.locator('tr[data-row]').filter(has_text='2026010101')
    expect(row).to_be_in_viewport(ratio=1)
    row.locator('.expand-score').click()
    opener = row.locator('[data-note]')
    opener.click()
    page.get_by_label('给学生的评语').fill('继续练习事务隔离。')
    page.get_by_role('button', name='保存评语').click()
    expect(opener).to_be_focused()
    expect(opener).to_be_in_viewport(ratio=1)
    row.get_by_role('link', name='申请变更').click()
    selected = page.locator('.rs-record[open]')
    expect(selected).to_have_count(1)
    expect(selected).to_contain_text('2026010101')
    expect(selected).to_contain_text('数据库应用')
    expect(selected).to_contain_text('2026计算机应用1班')
    expect(selected.locator('[data-action=propose]')).to_be_visible()
