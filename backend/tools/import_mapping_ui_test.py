"""Column mapping in the actual dialog. All scoresheet writes are intercepted."""
import csv
from io import StringIO

import pytest
from playwright.sync_api import expect

from e2e_test import TEACHER, browser, login, page  # noqa: F401
from learning_ui_test import open_paste


@pytest.fixture()
def importer(page):
    login(page, TEACHER)
    with page.expect_response('**/scoresheets/grp_01a?*') as opened:
        field = open_paste(page)
    actual = opened.value.json()
    identity = {key: actual[key] for key in ('scoresheetId', 'courseId', 'groupId')}
    assert identity['groupId'] == 'grp_01a' and identity['courseId'] == 'crs_01'
    writes = []

    def sheet(route):
        if route.request.method == 'GET':
            route.fulfill(json={**identity, 'page': 1, 'pageSize': 100, 'total': 2, 'version': 9,
                                'classTotal': 2, 'componentMode': False, 'locked': False, 'scores': [
                                    {'studentId': 's1', 'sno': '00017', 'name': '林,乔', 'score': 65.5},
                                    {'studentId': 's2', 'sno': '00018', 'name': '贺宁', 'score': None},
                                ]})
        else:
            writes.append(route.request.post_data_json)
            route.fulfill(status=409, json={'error': 'STALE_VERSION', 'message': '版本过期'})

    page.route('**/scoresheets/**', sheet)
    return field, writes


def test_partial_roster_receipt_never_enables_paste(page, importer):
    field, writes = importer
    field.fill('学号,成绩\n00017,80')
    page.route('**/scoresheets/**', lambda route: route.fulfill(json={
        'page': 1, 'pageSize': 100, 'total': 1, 'version': 9, 'locked': False,
        'scores': [{'studentId': 's1', 'sno': '00017', 'name': '林,乔', 'score': 65.5}],
    }))
    page.click('#paste-review')
    expect(page.locator('#paste-preview')).to_contain_text('请重新预览')
    expect(page.locator('#paste-save')).to_be_disabled()
    expect(field).to_have_value('学号,成绩\n00017,80')
    assert not writes


def test_reordered_columns_preserve_text_ids_and_stale_draft(page, importer):
    field, writes = importer
    data = '\ufeff说明,成绩,学号,姓名,编号\n作业,0,00017,"林,乔",99\n测试,86.5,00018,贺宁,20'
    field.fill(data)
    expect(page.get_by_label('首行为表头')).to_be_checked()
    expect(page.get_by_label('学号列', exact=True)).to_have_value('2')
    expect(page.get_by_label('成绩列', exact=True)).to_have_value('1')
    page.click('#paste-review')
    rows = page.locator('.paste-table-wrap tbody tr')
    expect(rows).to_have_count(2)
    expect(rows.first).to_contain_text('00017')
    expect(rows.first).to_contain_text('65.5')
    expect(rows.first.locator('.new-score')).to_have_text('0')
    expect(page.locator('.paste-summary .paste-lower')).to_have_text('其中 1 人降分')
    expect(rows.first.locator('.paste-lower')).to_have_text('降分')
    expect(rows.last.locator('.paste-lower')).to_have_count(0)
    page.click('#paste-save')
    expect(page.locator('#paste-preview')).to_contain_text('另一窗口更新')
    expect(page.locator('#paste-preview .paste-lower')).to_have_count(0)
    expect(page.locator('#paste-save')).to_be_disabled()
    expect(field).to_have_value(data)
    assert writes == [{'version': 9, 'scores': [{'studentId': 's1', 'score': 0},
                                                {'studentId': 's2', 'score': 86.5}]}]


def test_lower_score_preview_only_counts_existing_marks_and_expires_on_edit(page, importer):
    field, writes = importer
    page.set_viewport_size({'width': 320, 'height': 568})
    summary = page.locator('.paste-summary')
    preview = page.locator('#paste-preview')
    for raw in ('65.5', '', '99'):
        field.fill(f'学号,成绩\n00018,0\n00017,{raw}')
        page.click('#paste-review')
        expect(summary).to_contain_text('新录 1')
        expect(preview.locator('.paste-lower')).to_have_count(0)
        expect(preview.locator('.new-score').first).to_have_text('0')
    field.fill('学号,成绩\n00018,0\n00017,65.4')
    page.click('#paste-review')
    expect(summary.locator('.paste-lower')).to_have_text('其中 1 人降分')
    expect(preview.locator('tr:has(.paste-lower)')).to_contain_text('00017')
    expect(preview.locator('tr:has(.paste-lower) .new-score')).to_have_text('65.4')
    expect(page.locator('#paste-save')).to_be_enabled()
    assert page.locator('.paste-table-wrap').evaluate('e => e.scrollWidth <= e.clientWidth + 1')
    expect(summary).to_be_in_viewport(ratio=1)
    expect(page.locator('#paste-save')).to_be_in_viewport(ratio=1)
    field.fill('学号,成绩\n00017,80')
    expect(preview.locator('.paste-lower')).to_have_count(0)
    expect(page.locator('#paste-save')).to_be_disabled()
    assert not writes


def test_bulk_decreases_are_reachable_without_filtering_or_reordering_the_write(page, importer):
    field, writes = importer
    page.set_viewport_size({'width': 320, 'height': 568})
    roster = [{'studentId': f's{i}', 'sno': f'{i:010d}', 'name': '张同学', 'score': 76}
              for i in range(1, 21)]
    reads = []

    def many_students(route):
        if route.request.method != 'GET':
            route.fallback()
            return
        reads.append(route.request.url)
        sheet = route.fetch().json()
        route.fulfill(json={**sheet, 'page': 1, 'pageSize': 100, 'total': len(roster),
                            'classTotal': len(roster), 'version': 9, 'scores': roster})

    page.route('**/scoresheets/**', many_students)
    scores = [0 if i in (1, 6, 20) else 79 for i in range(1, 21)]
    field.fill('学号,成绩\n' + '\n'.join(f"{row['sno']},{mark}" for row, mark in zip(roster, scores)))
    page.click('#paste-review')
    expect(page.locator('.paste-summary .paste-lower')).to_have_text('其中 3 人降分')
    expect(page.locator('#paste-save')).to_be_in_viewport(ratio=1)
    # readWholeSheet reads the roster twice to catch concurrent student changes.
    assert len(reads) == 2 and reads[0] == reads[1]
    reads.clear()
    jump = page.locator('#paste-find-lower')
    jump.focus()
    for index in [1, 6, 20, 1]:
        jump.press('Enter')
        expect(jump).to_be_focused()
        match = page.locator('#paste-changes tr[aria-current=true]')
        expect(match).to_have_count(1)
        expect(match).to_contain_text(f'{index:010d}')
        expect(match).to_be_in_viewport(ratio=1)
        header = page.locator('#paste-changes thead')
        expect(header).to_be_in_viewport(ratio=1)
        box = header.bounding_box()
        assert box['y'] + box['height'] <= match.bounding_box()['y'] + 1
        expect(page.locator('#paste-current-change')).to_contain_text(f'{index:010d}')
        expect(page.locator('#paste-current-change')).to_contain_text('从 76 分调至 0 分')
        expect(page.locator('#paste-location')).to_contain_text(f'第 {index + 1} 行')
        expect(page.locator('#paste-changes tbody tr:visible')).to_have_count(20)
        assert not writes and not reads
    page.click('#paste-save')
    expect(page.locator('#paste-preview')).to_contain_text('另一窗口更新')
    assert writes == [{'version': 9, 'scores': [
        {'studentId': row['studentId'], 'score': mark} for row, mark in zip(roster, scores)
    ]}]


def test_no_header_manual_columns_and_mapping_invalidates_preview(page, importer):
    field, writes = importer
    field.fill('81\tA\t00017\t88\n92\tB\t00018\t10')
    expect(page.get_by_label('首行为表头')).not_to_be_checked()
    page.select_option('#paste-sno', '2')
    page.select_option('#paste-score', '3')
    page.click('#paste-review')
    expect(page.locator('#paste-save')).to_be_enabled()
    expect(page.locator('.new-score')).to_have_text(['88', '10'])
    page.select_option('#paste-score', '2')
    expect(page.locator('#paste-save')).to_be_disabled()
    expect(page.locator('#paste-preview')).to_contain_text('重新预览')
    page.click('#paste-review')
    expect(page.locator('#paste-preview')).to_contain_text('不同的列')
    page.select_option('#paste-score', '0')
    page.click('#paste-review')
    expect(page.locator('.new-score')).to_have_text(['81', '92'])
    page.get_by_label('首行为表头').check()
    expect(page.locator('#paste-save')).to_be_disabled()
    assert not writes


def test_ambiguous_score_and_inflight_remap(page, importer):
    field, writes = importer
    field.fill('学号,成绩,成绩\n00017,81,57')
    expect(page.locator('#paste-score')).to_have_value('')
    page.click('#paste-review')
    expect(page.locator('#paste-preview')).to_contain_text('请选择')
    pending = []

    def defer(route):
        if not pending:
            pending.append(route)
        else:
            route.fallback()

    page.route('**/scoresheets/**', defer)
    page.select_option('#paste-score', '1')
    with page.expect_request('**/scoresheets/**'):
        page.click('#paste-review')
    page.select_option('#paste-score', '2')
    pending[0].fallback()
    expect(page.locator('#paste-review')).to_be_enabled()
    expect(page.locator('#paste-save')).to_be_disabled()
    expect(page.locator('#paste-preview')).to_contain_text('重新预览')
    assert not writes


@pytest.mark.parametrize('width', [320, 1366])
def test_all_error_rows_download_and_navigation_are_safe(page, importer, width):
    field, writes = importer
    page.set_viewport_size({'width': width, 'height': 760})
    field.fill('班级,学号,成绩,姓名\n"无关\n内容",00017,101,"林,乔"\nA,00017,82,"林,乔"\n'
               'B,=1+1,+99,@test\nC,00018,90\n' + 'Z,00019,75,张晓\n' * 22)
    page.click('#paste-review')
    preview = page.locator('#paste-preview')
    expect(preview).to_contain_text('重复学号')
    expect(preview).to_contain_text('不在本班')
    expect(preview).to_contain_text('0—100')
    expect(preview).to_contain_text('列数')
    expect(page.locator('#paste-save')).to_be_disabled()
    expect(page.locator('.new-score')).to_have_count(0)
    export = page.get_by_role('button', name='导出错误行 CSV')
    with page.expect_download() as download:
        export.click()
    exported = download.value.path().read_text(encoding='utf-8-sig')
    rows = list(csv.reader(StringIO(exported)))
    assert len(rows) == 27
    assert rows[1][:4] == ['2', '00017', '林,乔', '101']
    assert rows[2][0] == '4' and rows[-1][0] == '28'
    assert rows[3][1:4] == ["'=1+1", "'@test", "'+99"]
    assert '无关' not in exported
    preview.get_by_role('button', name='下一页').click()
    expect(preview.get_by_role('button', name='定位第 28 行')).to_be_visible()
    expect(preview.get_by_role('button', name='下一页')).to_be_disabled()
    preview.get_by_role('button', name='上一页').click()
    preview.get_by_role('button', name='定位第 2 行').click()
    assert field.evaluate('e => e.value.slice(e.selectionStart, e.selectionEnd)') == '"无关\n内容",00017,101,"林,乔"'
    preview.get_by_role('button', name='定位第 4 行').click()
    expect(field).to_be_focused()
    assert field.evaluate('e => e.value.slice(e.selectionStart, e.selectionEnd)') == 'A,00017,82,"林,乔"'
    assert page.locator('.paste-dialog').evaluate('e => e.scrollWidth <= e.clientWidth')
    assert not writes


@pytest.mark.parametrize('width,height', [(320, 568), (1366, 768)])
def test_preview_keyboard_returns_to_changes_and_recovers_after_stale_save(page, importer, width, height):
    field, writes = importer
    page.set_viewport_size({'width': width, 'height': height})
    data = '学号,成绩\n00017,0\n00018,59.8'
    field.fill(data)
    page.locator('#paste-review').focus()
    page.keyboard.press('Enter')
    save = page.locator('#paste-save')
    expect(save).to_be_enabled()
    summary = page.locator('.paste-summary')
    expect(summary).to_be_focused()
    expect(summary).to_be_in_viewport(ratio=1)
    expect(summary).to_contain_text('其中 1 人降分')
    expect(save).to_be_in_viewport(ratio=1)
    page.keyboard.press('Enter')
    page.keyboard.press('Tab')
    expect(page.locator('#paste-changes')).to_be_focused()
    assert not writes
    for button in ['paste-cancel', 'paste-review', 'paste-save']:
        page.keyboard.press('Tab')
        expect(page.locator('#' + button)).to_be_focused()
    page.keyboard.press('Enter')
    warning = page.locator('#paste-preview .notice')
    expect(warning).to_contain_text('已在另一窗口更新')
    expect(warning).to_be_focused()
    expect(warning).to_be_in_viewport(ratio=1)
    expect(field).to_have_value(data)
    expect(save).to_be_disabled()
    page.keyboard.press('Enter')
    page.keyboard.press('Escape')
    expect(page.locator('#paste-scores')).to_be_focused()
    assert len(writes) == 1


def test_paste_keyboard_can_fix_first_error_and_preview_again_without_writing(page, importer):
    field, writes = importer
    page.set_viewport_size({'width': 320, 'height': 568})
    field.fill('学号,成绩\n00017,159.8\n00018,0')
    page.locator('#paste-review').focus()
    page.keyboard.press('Enter')
    target = page.get_by_role('button', name='定位第 2 行')
    expect(target).to_be_focused()
    expect(target).to_be_in_viewport(ratio=1)
    expect(page.locator('#paste-save')).to_be_disabled()
    assert page.locator('.paste-dialog').evaluate('e => e.scrollWidth <= e.clientWidth')
    page.keyboard.press('Enter')
    expect(field).to_be_focused()
    assert field.evaluate('e => e.value.slice(e.selectionStart, e.selectionEnd)') == '00017,159.8'
    page.keyboard.insert_text('00017,59.8')
    expect(field).to_have_value('学号,成绩\n00017,59.8\n00018,0')
    page.locator('#paste-review').focus()
    page.keyboard.press('Enter')
    expect(page.locator('.paste-summary')).to_be_focused()
    expect(page.locator('#paste-save')).to_be_enabled()
    expect(page.locator('.paste-issues')).to_have_count(0)
    assert not writes
