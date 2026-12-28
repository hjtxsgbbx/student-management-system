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
    page.click('#paste-save')
    expect(page.locator('#paste-preview')).to_contain_text('另一窗口更新')
    expect(page.locator('#paste-save')).to_be_disabled()
    expect(field).to_have_value(data)
    assert writes == [{'version': 9, 'scores': [{'studentId': 's1', 'score': 0},
                                                {'studentId': 's2', 'score': 86.5}]}]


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
