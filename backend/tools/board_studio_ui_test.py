"""Teacher studio UI acceptance: real local app/router, mocked aggregate and schedule data.

Run serially: python tools/pytest_entry.py tools/board_studio_ui_test.py -q
No HTTP server, database, remote asset, or student record is used.
"""
import csv
from functools import lru_cache
import io
import mimetypes
from pathlib import Path
from urllib.parse import unquote, urlencode, urlsplit

import pytest
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError, expect

from e2e_test import browser  # noqa: F401

STATIC = (Path(__file__).resolve().parents[1] / 'src/main/resources/static').resolve()
ORIGIN = 'http://folio-board.test'
BOARD = ORIGIN + '/#/teacher/dashboard'
TEACHER = {'role': 'TEACHER', 'name': '教师甲', 'department': '教学部', 'navigation': [
    {'key': 'courses', 'label': '我的课程', 'to': '/teacher/courses'},
    {'key': 'directory', 'label': '班级与学生目录', 'to': '/teacher/classes'},
]}


def group(course, name, ident, classroom, members, recorded, status='DRAFT', **extra):
    return dict(courseId=course, courseName=name, code=course.upper(), groupId=ident,
                className=classroom, members=members, recorded=recorded, status=status,
                points=0, below60=0, from60=0, from70=0, from85=0, **extra)


ROWS = [
    group('c-a', 'A 数据工程', 'g-a1', '计科一班', 10, 3),
    group('c-a', 'A 数据工程', 'g-a2', '计科二班', 4, 4),
    group('c-b', 'B 软件设计', 'g-b1', '设计一班', 6, 6, 'CONFIRMED'),
    group('c-b', 'B 软件设计', 'g-b0', '空班', 0, 0),
    group('c-c', 'C 零分课堂', 'g-c1', '零分班', 1, 1),
    group('c-d', 'D 待建课程', None, None, 0, 0),
]
ROWS[0].update(points=130, below60=1, from60=2)
ROWS[1].update(points=310, below60=1, from70=2, from85=1)
ROWS[2].update(points=480, from60=1, from70=2, from85=3)
ROWS[4].update(below60=1)  # recorded zero is valid; never treat it as missing.

# Deferral ignores AbortSignal deliberately, simulating a late network/body reply.
DEFER = """() => {
  const original = window.fetch.bind(window);
  window.boardReplies = [];
  window.fetch = (path, options) => String(path) === '/api/teacher/gradebook'
    ? new Promise(resolve => window.boardReplies.push((body, status=200) => resolve(
        new Response(JSON.stringify(body), {status, headers:{'Content-Type':'application/json'}}))))
    : original(path, options);
}"""


# Cache only the immutable files of this suite's build. Every context still
# fetches the actual index, scripts and styles. API state stays per test.
@lru_cache(maxsize=96)
def static_asset(path):
    asset = (STATIC / (unquote(path).lstrip('/') or 'index.html')).resolve()
    if not asset.is_relative_to(STATIC) or not asset.is_file():
        return None
    if asset.name == 'index.html':
        html = asset.read_text(encoding='utf-8')
        return html, 'text/html'
    return asset.read_bytes(), mimetypes.guess_type(str(asset))[0] or 'application/octet-stream'


@pytest.fixture()
def board_page(browser):
    context = browser.new_context(viewport={'width': 1440, 'height': 1000},
                                  reduced_motion='reduce', accept_downloads=True)
    context.set_default_timeout(2500)
    errors, requests, api_calls = [], [], []
    data = {'groups': [dict(row) for row in ROWS], 'status': 200}
    context.on('page', lambda page: page.on('pageerror', lambda error: errors.append(str(error))))

    def serve(route):
        url = urlsplit(route.request.url)
        requests.append(route.request.url)
        if url.netloc != urlsplit(ORIGIN).netloc:
            route.fulfill(status=404, body='External requests are forbidden')
            return
        if url.path.startswith('/api/'):
            api_calls.append((route.request.method, url.path))
            if url.path == '/api/me':
                route.fulfill(json=TEACHER, headers={'X-CSRF-Token': 'board-proof'})
            elif url.path == '/api/campus/overview':
                route.fulfill(json={'sessions': data.get('sessions', [])})
            elif url.path == '/api/teacher/gradebook':
                route.fulfill(status=data['status'], json={'groups': data['groups']} if data['status'] == 200 else {'message': '暂时无法读取'})
            elif url.path == '/api/auth/options':
                route.fulfill(json={'demoMode': False, 'selfRegistrationEnabled': False,
                                    'minPasswordLength': 15, 'maxPasswordLength': 128})
            else:
                route.fulfill(status=404, json={'message': 'Unexpected test API'})
            return
        resource = static_asset(url.path)
        if resource is None:
            route.fulfill(status=404, body='Unexpected test asset')
        else:
            body, content_type = resource
            route.fulfill(body=body, content_type=content_type)

    context.route('**/*', serve)
    page = context.new_page()
    page.board_data = data
    page.board_api_calls = api_calls
    page.board_requests = requests
    page.board_errors = errors
    try:
        yield page
        assert not errors, errors
        assert all(url.startswith(ORIGIN + '/') for url in requests), requests
        assert all(method == 'GET' and path in {'/api/me', '/api/teacher/gradebook', '/api/campus/overview', '/api/auth/options'}
                   for method, path in api_calls), api_calls
    finally:
        context.close()


def navigate(page, url):
    offset = len(page.board_requests)
    try:
        page.goto(url)
    except PlaywrightTimeoutError as exc:
        paths = [urlsplit(item).path for item in page.board_requests[offset:]]
        raise AssertionError(
            f'Board navigation timeout: {len(paths)} requests, last paths={paths[-3:]}, '
            f'API calls={page.board_api_calls}, page errors={page.board_errors}'
        ) from exc


def open_board(page, **query):
    navigate(page, BOARD + ('?' + urlencode(query) if query else ''))
    expect(page.locator('#board-data')).to_be_visible()
    # Check the resolved stylesheet after the workspace loads, outside the route callback.
    assert page.evaluate('''() => [...document.styleSheets].some(sheet =>
        sheet.href && new URL(sheet.href).origin === location.origin &&
        new URL(sheet.href).pathname === '/board-studio.css' &&
        !sheet.disabled && sheet.cssRules.length > 0)'''), 'The board stylesheet is missing or inactive'
    expect(page.locator('#board-filter-toggle' if page.viewport_size['width'] <= 670 else '#board-course')).to_be_visible()
    expect(page.locator('#board-data')).not_to_have_attribute('aria-busy', 'true')


def ordered_groups(page):
    return page.locator('#queue a').evaluate_all("links => links.map(a => new URL(a.href).hash.split('group=')[1] || 'no-group')")


def test_board_includes_next_lesson_and_preserves_it_across_filters(board_page):
    page = board_page
    page.board_data['sessions'] = [
        dict(session_id='next-1', session_date='2099-10-01', starts_at='10:00:00', ends_at='11:30:00',
             kind='CLASS', course_name='软件设计', room='A302')
    ]
    open_board(page)
    lesson = page.locator('#board-lesson')
    expect(lesson).to_have_attribute('href', '#/campus/attendance?session=next-1')
    page.fill('#board-search', '无匹配')
    expect(lesson).to_contain_text('软件设计 · A302')


def test_distribution_uses_scored_count_and_keeps_queue_on_mode_changes(board_page):
    page = board_page
    row = group('c-a', '程序设计', 'grp', '一班', 4, 4)
    # One zero, one 86, and two exam statuses that have no numeric grade.
    row.update(points=86, below60=1, from85=1)
    page.board_data['groups'] = [row]
    open_board(page)
    expect(page.locator('#metric-recorded')).to_have_text('4 / 4')
    expect(page.locator('.plot-ring b')).to_have_text('2')
    expect(page.locator('#board-sample')).to_have_text('含草稿 · 有效成绩 2 人次')
    expect(page.locator('.chart-numbers strong')).to_have_text(['43.0', '50%'])
    page.evaluate("window.firstEntry = document.querySelector('#queue a')")
    page.click('[data-mode=published]')
    expect(page.locator('#board-sample')).to_have_text('仅已公布 · 有效成绩 0 人次')
    expect(page.locator('#distribution')).to_contain_text('暂无已公布分数')
    page.click('[data-board-view=compare]')
    expect(page.locator('#queue')).to_have_attribute('data-view', 'compare')
    assert page.evaluate("window.firstEntry === document.querySelector('#queue a')")
    assert page.board_api_calls.count(('GET', '/api/teacher/gradebook')) == 1
    row.update(points=0, below60=0, from85=0)
    page.click('[data-mode=all]')
    page.click('#board-refresh')
    expect(page.locator('#distribution')).to_contain_text('暂无已录入分数')
    expect(page.locator('#metric-recorded')).to_have_text('4 / 4')
    expect(page.locator('#board-notice')).to_be_empty()


def test_teacher_workbench_retains_legacy_contract_and_aggregate_counts(board_page):
    page = board_page
    open_board(page)
    expect(page.locator('#board-status')).to_be_visible()
    expect(page.locator('#metric-recorded')).to_have_text('14 / 21')
    expect(page.locator('#queue a')).to_have_count(6)
    expect(page.locator('#board-count')).to_contain_text('6 / 6')
    expect(page.locator('#board-resume a')).to_have_attribute('href', '#/teacher/courses/c-a?group=g-a1')
    expect(page.locator('[data-mode="published"]')).to_have_attribute('aria-pressed', 'false')
    assert ordered_groups(page)[0] == 'g-a1'
    assert page.board_api_calls.count(('GET', '/api/teacher/gradebook')) == 1


@pytest.mark.parametrize('status,count,recorded', [
    ('all', 6, '14 / 21'), ('missing', 1, '3 / 10'), ('ready', 2, '5 / 5'),
    ('published', 1, '6 / 6'), ('empty', 2, '0 / 0'),
])
def test_status_definitions_keep_empty_separate_from_ready(board_page, status, count, recorded):
    page = board_page
    open_board(page, status=status)
    expect(page.locator('#board-status')).to_have_value(status)
    expect(page.locator('#queue a')).to_have_count(count)
    expect(page.locator('#metric-recorded')).to_have_text(recorded)
    if status in {'published', 'empty'}:
        expect(page.locator('#resume-sheet')).to_have_count(0)
    if status == 'empty':
        expect(page.locator('#queue')).to_contain_text('暂无成员')
        expect(page.locator('#queue')).to_contain_text('待建分组')


def test_combined_course_status_search_updates_all_visible_metrics(board_page):
    page = board_page
    open_board(page)
    page.select_option('#board-course', 'c-a')
    page.select_option('#board-status', 'ready')
    page.fill('#board-search', '计科二班')
    expect(page.locator('#queue a')).to_have_count(1)
    expect(page.locator('#queue')).to_contain_text('A 数据工程')
    expect(page.locator('#metric-recorded')).to_have_text('4 / 4')
    expect(page.locator('#board-count')).to_contain_text('1 / 6')
    expect(page.locator('#band-below60')).to_have_text('1')
    page.locator('[data-mode="published"]').click()
    expect(page.locator('#distribution')).to_contain_text('暂无已公布分数')
    expect(page.locator('#board-search')).to_have_value('计科二班')


@pytest.mark.parametrize('query,expected', [('A 数据', 2), ('  计科  二班  ', 1), ('c-b', 2)])
def test_search_supports_course_class_code_and_words(board_page, query, expected):
    open_board(board_page)
    board_page.fill('#board-search', query)
    expect(board_page.locator('#queue a')).to_have_count(expected)


def test_empty_search_is_actionable_and_reset_preserves_focus(board_page):
    page = board_page
    open_board(page, course='c-a', status='ready', q='不存在', view='compare')
    expect(page.get_by_text('没有匹配的教学分组', exact=True)).to_be_visible()
    expect(page.locator('#metric-recorded')).to_have_text('0 / 0')
    expect(page.locator('#board-export')).to_be_disabled()
    expect(page.locator('#board-resume a')).to_have_count(0)
    page.locator('#board-reset').click()
    expect(page.locator('#queue a')).to_have_count(6)
    expect(page.locator('#board-search')).to_have_value('')
    expect(page.locator('#board-search')).to_be_focused()


@pytest.mark.parametrize('sort,first', [('priority', 'g-a1'), ('progress', 'g-a1'), ('course', 'g-a1')])
def test_sorts_are_deterministic_and_continuation_remains_prioritized(board_page, sort, first):
    page = board_page
    open_board(page, sort=sort)
    assert ordered_groups(page)[0] == first
    if sort == 'progress':
        assert ordered_groups(page) == ['g-a1', 'g-a2', 'g-b1', 'g-c1', 'g-b0', 'no-group']
    if sort == 'course':
        assert ordered_groups(page) == ['g-a1', 'g-a2', 'g-b0', 'g-b1', 'g-c1', 'no-group']
    expect(page.locator('#resume-sheet')).to_have_attribute('href', '#/teacher/courses/c-a?group=g-a1')


def test_comparison_has_real_text_bars_and_view_survives_reload(board_page):
    page = board_page
    open_board(page)
    page.locator('[data-board-view="compare"]').click()
    expect(page.locator('#queue')).to_have_attribute('data-view', 'compare')
    expect(page.locator('[data-board-view="compare"]')).to_have_attribute('aria-pressed', 'true')
    expect(page.locator('#queue [role="progressbar"]')).to_have_count(4)
    expect(page.locator('#queue [role="progressbar"]').first).to_have_attribute('aria-valuenow', '30')
    expect(page.locator('#queue')).to_contain_text('3 / 10')
    page.reload()
    expect(page.locator('#queue')).to_have_attribute('data-view', 'compare')
    expect(page.locator('#queue a')).to_have_count(6)


def test_url_is_shareable_without_router_remounts_or_typing_focus_loss(board_page):
    page = board_page
    open_board(page)
    page.evaluate("window.originalBoard = document.getElementById('grade-board')")
    page.select_option('#board-course', 'c-a')
    page.select_option('#board-status', 'ready')
    page.select_option('#board-sort', 'progress')
    page.locator('#board-search').press_sequentially('计科二班')
    expect(page.locator('#board-search')).to_be_focused()
    assert page.evaluate("window.originalBoard === document.getElementById('grade-board')")
    assert page.board_api_calls.count(('GET', '/api/teacher/gradebook')) == 1
    url = page.url
    assert 'course=c-a' in url and 'status=ready' in url and 'sort=progress' in url and 'q=' in url
    navigate(page, url)
    expect(page.locator('#board-search')).to_have_value('计科二班')
    expect(page.locator('#queue a')).to_have_count(1)
    navigate(page, BOARD + '?status=published')
    expect(page.locator('#board-status')).to_have_value('published')
    expect(page.locator('#metric-recorded')).to_have_text('6 / 6')


@pytest.mark.parametrize('query', [
    {'course': '"><svg onload=alert(1)>', 'status': 'bogus', 'sort': '__proto__', 'view': 'iframe', 'mode': 'evil'},
    {'q': '<img src=x onerror=window.boardXss=1>', 'other': 'discard-me'},
    {'q': 'x' * 2000, 'status': 'ALL', 'course': 'unknown'},
])
def test_malicious_query_is_bounded_allowlisted_escaped_and_canonical(board_page, query):
    page = board_page
    open_board(page, **query)
    assert not page.evaluate('window.boardXss || false')
    expect(page.locator('#grade-board img, #grade-board iframe, #grade-board svg[onload]')).to_have_count(0)
    assert len(page.locator('#board-search').input_value()) <= 120
    assert page.locator('#board-status').input_value() in {'all', 'missing', 'ready', 'published', 'empty'}
    assert page.locator('#board-course').input_value() == ''
    assert 'other=' not in page.url and '__proto__' not in page.url and 'iframe' not in page.url


def test_malformed_percent_query_does_not_break_board(board_page):
    page = board_page
    navigate(page, BOARD + '?course=%E0%A4%A&status=%&view=%ZZ')
    expect(page.locator('#board-status')).to_have_value('all')
    expect(page.locator('#queue a')).to_have_count(6)


def test_csv_contains_only_filtered_aggregate_rows_and_protects_formulas(board_page):
    page = board_page
    hostile = [dict(ROWS[0], courseName=' =HYPERLINK("bad")', code='\t+cmd', className='@SUM(1,2)'),
               dict(ROWS[1], courseName=' =HYPERLINK("bad")', code='\t+cmd', className='普通,"班级"\n第二行')]
    page.board_data['groups'] = hostile + [dict(ROWS[2])]
    open_board(page, course='c-a')
    with page.expect_download() as download:
        page.locator('#board-export').click()
    payload = Path(download.value.path()).read_bytes()
    assert payload.startswith(b'\xef\xbb\xbf')
    rows = list(csv.reader(io.StringIO(payload.decode('utf-8-sig'))))
    assert len(rows) == 3
    assert '课程' in rows[0] and '班级 / 分组' in rows[0]
    assert rows[1][0].startswith("'") and rows[1][1].startswith("'") and rows[1][2].startswith("'")
    assert rows[2][2] == '普通,"班级"\n第二行'
    assert all('学生' not in cell and 'board-teacher' not in cell for row in rows for cell in row)
    assert 'B 软件设计' not in payload.decode('utf-8-sig')
    assert not any('/export' in path for _, path in page.board_api_calls)


def test_no_courses_keeps_refresh_and_zero_state_operable(board_page):
    page = board_page
    page.board_data['groups'] = []
    navigate(page, BOARD)
    expect(page.get_by_text('还没有任教课程', exact=True)).to_be_visible()
    expect(page.locator('#board-export')).to_be_disabled()
    expect(page.locator('#metric-recorded')).to_have_text('0 / 0')
    page.board_data['groups'] = [dict(ROWS[4])]
    page.locator('#board-refresh').click()
    expect(page.locator('#metric-recorded')).to_have_text('1 / 1')
    expect(page.locator('#distribution')).to_contain_text('0.0')


@pytest.mark.parametrize('old_status', [200, 401, 503])
def test_refresh_preserves_filters_focus_and_uses_latest_response(board_page, old_status):
    page = board_page
    open_board(page, course='c-a', status='missing')
    page.evaluate(DEFER)
    page.locator('#board-refresh').click()
    page.wait_for_function('boardReplies.length === 1')
    page.fill('#board-search', '计科一班')  # URL changes during request must not invalidate it.
    page.locator('#board-refresh').click()
    page.wait_for_function('boardReplies.length === 2')
    page.evaluate('rows => boardReplies[1]({groups: rows})', [dict(ROWS[0], recorded=8)])
    expect(page.locator('#metric-recorded')).to_have_text('8 / 10')
    page.evaluate('(args) => boardReplies[0]({groups: args.rows, message:"OLD RESPONSE"}, args.status)',
                  {'rows': [dict(ROWS[0], recorded=1)], 'status': old_status})
    expect(page.locator('#metric-recorded')).to_have_text('8 / 10')
    expect(page.locator('#board-status')).to_have_value('missing')
    expect(page.locator('#board-search')).to_have_value('计科一班')
    expect(page.locator('#board-refresh')).to_be_focused()


@pytest.mark.parametrize('status', [200, 401, 503])
def test_late_response_cannot_mutate_new_route_or_session(board_page, status):
    page = board_page
    open_board(page)
    page.evaluate(DEFER)
    page.locator('#board-refresh').click()
    page.wait_for_function('boardReplies.length === 1')
    navigate(page, ORIGIN + '/#/login')
    expect(page.locator('#login-form')).to_be_visible()
    page.evaluate("Store.start()")
    page.evaluate('(status) => boardReplies[0]({groups:[], message:"OLD RESPONSE"}, status)', status)
    expect(page.locator('#login-form')).to_be_visible()
    assert page.evaluate('Store.token') == 2
    expect(page.get_by_text('OLD RESPONSE', exact=True)).to_have_count(0)


def test_refresh_failure_keeps_snapshot_and_retry_filters(board_page):
    page = board_page
    open_board(page, course='c-a', q='计科')
    page.board_data['status'] = 503
    page.locator('#board-refresh').click()
    expect(page.locator('#board-notice')).to_contain_text('暂时无法读取')
    expect(page.locator('#metric-recorded')).to_have_text('7 / 14')
    expect(page.locator('#queue a')).to_have_count(2)
    page.board_data.update(status=200, groups=[dict(ROWS[0], recorded=9)])
    page.locator('#board-refresh').click()
    expect(page.locator('#metric-recorded')).to_have_text('9 / 10')
    expect(page.locator('#board-search')).to_have_value('计科')


@pytest.mark.parametrize('width', [320, 390, 1440])
def test_mobile_controls_comparison_keyboard_and_no_horizontal_overflow(board_page, width):
    page = board_page
    page.set_viewport_size({'width': width, 'height': 1000})
    open_board(page)
    if width <= 670:
        page.locator('#board-filter-toggle').press('Enter')
    page.locator('#board-search').focus()
    page.keyboard.type('A')
    expect(page.locator('#queue a')).to_have_count(2)
    page.keyboard.press('Tab')
    expect(page.locator('#board-sort')).to_be_focused()
    page.locator('[data-board-view="compare"]').focus()
    page.keyboard.press('Enter')
    expect(page.locator('#queue')).to_have_attribute('data-view', 'compare')
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), width
    for selector in ['#board-search', '#board-status', '#board-refresh', '#board-export']:
        box = page.locator(selector).bounding_box()
        assert box and box['width'] >= 40 and box['height'] >= 40


def test_initial_failure_is_retryable_without_losing_url_state(board_page):
    page = board_page
    page.board_data['status'] = 503
    navigate(page, BOARD + '?course=c-a&status=ready')
    expect(page.locator('#board-notice')).to_contain_text('暂时无法读取')
    page.board_data['status'] = 200
    page.locator('#board-refresh').click()
    expect(page.locator('#board-status')).to_have_value('ready')
    expect(page.locator('#board-course')).to_have_value('c-a')
    expect(page.locator('#queue a')).to_have_count(1)


def test_filter_edit_during_one_refresh_keeps_response_in_scope(board_page):
    page = board_page
    open_board(page)
    page.evaluate(DEFER)
    page.locator('#board-refresh').click()
    page.wait_for_function('boardReplies.length === 1')
    page.select_option('#board-course', 'c-a')
    page.fill('#board-search', '一班')
    page.evaluate('rows => boardReplies[0]({groups: rows})', [dict(ROWS[0], recorded=8), dict(ROWS[1])])
    expect(page.locator('#metric-recorded')).to_have_text('8 / 10')
    expect(page.locator('#board-search')).to_be_focused()
    expect(page.locator('#board-data')).not_to_have_attribute('aria-busy', 'true')


@pytest.mark.parametrize('replacement', ['token', 'identity'])
def test_same_mount_session_change_rejects_late_unauthorized_response(board_page, replacement):
    page = board_page
    open_board(page)
    page.evaluate(DEFER)
    page.locator('#board-refresh').click()
    page.wait_for_function('boardReplies.length === 1')
    page.evaluate("replacement => { if (replacement === 'token') Store.start(); else Store.me = {...Store.me, name:'教师乙'}; }", replacement)
    page.evaluate("boardReplies[0]({message:'OLD RESPONSE'}, 401)")
    expect(page.locator('#metric-recorded')).to_have_text('14 / 21')
    assert page.evaluate('Store.token') == (2 if replacement == 'token' else 1)
    expect(page.locator('#login-form')).to_have_count(0)


def test_same_route_remount_ignores_old_response_and_does_not_duplicate_controls(board_page):
    page = board_page
    open_board(page)
    page.evaluate(DEFER)
    page.locator('#board-refresh').click()
    page.wait_for_function('boardReplies.length === 1')
    page.evaluate('render()')
    page.wait_for_function('boardReplies.length === 2')
    page.evaluate('rows => boardReplies[1]({groups: rows})', [dict(ROWS[4])])
    expect(page.locator('#metric-recorded')).to_have_text('1 / 1')
    page.evaluate("boardReplies[0]({message:'OLD RESPONSE'}, 401)")
    expect(page.locator('#metric-recorded')).to_have_text('1 / 1')
    expect(page.locator('#board-toolbar, .board-toolbar')).to_have_count(1)
    expect(page.locator('#board-refresh')).to_have_count(1)


def test_refresh_rejects_malformed_payload_without_erasing_valid_snapshot(board_page):
    page = board_page
    open_board(page)
    page.evaluate(DEFER)
    page.locator('#board-refresh').click()
    page.wait_for_function('boardReplies.length === 1')
    page.evaluate("boardReplies[0]({groups: {student:'must-not-render'}})")
    expect(page.locator('#board-notice')).to_contain_text('数据格式有误')
    expect(page.locator('#metric-recorded')).to_have_text('14 / 21')
    expect(page.locator('#queue a')).to_have_count(6)


def test_hostile_aggregate_labels_and_group_identifiers_are_escaped(board_page):
    page = board_page
    page.board_data['groups'] = [dict(ROWS[0], courseId='c/\"<evil>', groupId='g/\"<evil>',
                                     courseName='<svg onload=window.boardXss=1>', className='<img onerror=window.boardXss=2>')]
    open_board(page)
    expect(page.locator('#queue')).to_contain_text('<svg onload=window.boardXss=1>')
    expect(page.locator('#queue img, #queue svg[onload]')).to_have_count(0)
    href = page.locator('#queue a').get_attribute('href')
    assert 'c%2F%22%3Cevil%3E' in href and 'group=g%2F%22%3Cevil%3E' in href
    assert not page.evaluate('window.boardXss || false')


@pytest.mark.parametrize('prefix', [
    '=1+1', '+cmd', '-42', '@SUM(1,2)', ' \t=1', '\n=1', '\r+1',
    '\tplain', '  -1', '\ufeff=1', '\x00=1',
])
def test_csv_neutralizes_each_formula_and_control_prefix(board_page, prefix):
    page = board_page
    page.board_data['groups'] = [dict(ROWS[0], courseName=prefix, className=prefix,
                                     studentName='PRIVATE_STUDENT_SENTINEL', studentId='PRIVATE_ID_SENTINEL')]
    open_board(page)
    with page.expect_download() as download:
        page.locator('#board-export').click()
    payload = Path(download.value.path()).read_bytes().decode('utf-8-sig')
    rows = list(csv.reader(io.StringIO(payload, newline='')))
    assert rows[1][0] == "'" + prefix
    assert rows[1][2] == "'" + prefix
    assert 'PRIVATE_STUDENT_SENTINEL' not in payload and 'PRIVATE_ID_SENTINEL' not in payload


def test_current_session_unauthorized_refresh_still_expires_login(board_page):
    page = board_page
    open_board(page)
    page.evaluate(DEFER)
    page.locator('#board-refresh').click()
    page.wait_for_function('boardReplies.length === 1')
    page.evaluate("boardReplies[0]({message:'请重新登录'}, 401)")
    expect(page.locator('#login-form')).to_be_visible()
    assert page.evaluate('Store.token') is None


def test_filter_url_back_forward_uses_existing_router(board_page):
    page = board_page
    open_board(page, course='c-a', status='ready', mode='published', view='compare')
    expect(page.locator('[data-mode="published"]')).to_have_attribute('aria-pressed', 'true')
    navigate(page, BOARD + '?status=published')
    expect(page.locator('#board-status')).to_have_value('published')
    page.go_back()
    expect(page.locator('#board-course')).to_have_value('c-a')
    expect(page.locator('#board-status')).to_have_value('ready')
    expect(page.locator('#queue')).to_have_attribute('data-view', 'compare')
    expect(page.locator('#queue a')).to_have_count(1)
    expect(page.locator('#distribution')).to_contain_text('暂无已公布分数')
    page.go_forward()
    expect(page.locator('#board-status')).to_have_value('published')
    expect(page.locator('#metric-recorded')).to_have_text('6 / 6')


@pytest.mark.parametrize('width', [320, 390])
@pytest.mark.parametrize('view', ['list', 'compare'])
def test_narrow_queue_gives_course_name_a_readable_column(board_page, width, view):
    page = board_page
    page.set_viewport_size({'width': width, 'height': 1000})
    open_board(page, view=view)
    name = page.locator('#queue .queue-name').first.bounding_box()
    row = page.locator('#queue a').first.bounding_box()
    assert name and row
    assert name['width'] >= min(125, row['width'] * 0.5), (width, view, name, row)


def test_published_empty_group_keeps_publication_label_filter_and_csv(board_page):
    page = board_page
    page.board_data['groups'] = [group('c-empty', '已公布空班课程', 'g-empty', '空班', 0, 0, 'CONFIRMED')]
    open_board(page)
    expect(page.locator('#board-stats')).to_contain_text('1 / 1')
    page.select_option('#board-status', 'published')
    expect(page.locator('#queue a')).to_have_count(1)
    expect(page.locator('#queue .state-tag')).to_have_text('已公布')
    expect(page.locator('#queue')).to_contain_text('暂无成员')
    expect(page.locator('#board-workflow')).to_contain_text('1 项暂无成员')
    with page.expect_download() as download:
        page.click('#board-export')
    text = download.value.path().read_text(encoding='utf-8-sig')
    assert list(csv.reader(io.StringIO(text)))[1][-1] == '已公布'


def test_clearing_filters_after_initial_error_keeps_unknown_data_state(board_page):
    page = board_page
    page.board_data['status'] = 503
    navigate(page, BOARD + '?course=c-a&status=ready')
    expect(page.locator('#board-notice')).to_have_attribute('data-error', 'true')
    page.click('#board-reset')
    expect(page.locator('#queue')).to_contain_text('尚未读取教学数据')
    expect(page.locator('#board-stats')).to_be_empty()
    expect(page.locator('#queue')).not_to_contain_text('还没有任教课程')
    assert page.url == BOARD
    page.board_data['status'] = 200
    page.click('#board-refresh')
    expect(page.locator('#queue a')).to_have_count(6)


@pytest.mark.parametrize('width', [320, 1366])
def test_board_pickers_follow_theme_and_keep_native_keyboard(board_page, width):
    page = board_page
    page.set_viewport_size({'width': width, 'height': 900})
    open_board(page)
    if width <= 670:
        page.locator('#board-filter-toggle').click()
    expect(page.locator('.folio-flight-scene')).to_have_count(1)
    expect(page.locator('.folio-flight-scene button')).to_have_count(0)
    for field in ('board-course', 'board-status', 'board-sort'):
        control = page.locator('#' + field)
        control.scroll_into_view_if_needed()
        control.click()
        expect(page.locator('#' + field + ':open')).to_have_count(1)
        if page.evaluate("CSS.supports('appearance: base-select')"):
            assert control.evaluate("el => getComputedStyle(el).appearance") == 'base-select'
            option = control.locator('option').first
            expect(option).to_be_visible()
            box = option.bounding_box()
            assert box and -1 <= box['x'] and box['x'] + box['width'] <= width + 1
            assert option.evaluate("el => getComputedStyle(el).borderRadius") != '0px'
        page.keyboard.press('Escape')
        expect(control).to_be_focused()
    page.locator('#board-status').click()
    page.keyboard.press('ArrowDown')
    page.keyboard.press('Enter')
    expect(page.locator('#board-status')).to_have_value('missing')
    expect(page.locator('#queue a')).to_have_count(1)
    assert 'status=missing' in page.url


def test_short_board_exposes_resume_and_keeps_filters_when_folded(board_page):
    page = board_page
    page.set_viewport_size({'width': 320, 'height': 568})
    open_board(page)
    toggle = page.locator('#board-filter-toggle')
    expect(page.locator('#resume-sheet')).to_be_in_viewport(ratio=1)
    expect(page.locator('#board-search')).to_be_hidden()
    expect(page.locator('#queue a').first).to_be_in_viewport(ratio=1)
    expect(toggle).to_be_in_viewport(ratio=1)
    toggle.press('Enter')
    page.select_option('#board-status', 'missing')
    toggle.press('Space')
    expect(toggle).to_have_attribute('aria-expanded', 'false')
    expect(toggle).to_contain_text('1')
    expect(page.locator('#queue a')).to_have_count(1)
    page.set_viewport_size({'width': 1200, 'height': 800})
    expect(page.locator('#board-status')).to_be_visible()
    expect(page.locator('#board-status')).to_have_value('missing')


def test_board_scene_and_progress_respect_display_settings(board_page):
    page = board_page
    page.emulate_media(reduced_motion='no-preference')
    open_board(page)
    page.wait_for_function("FolioAtmosphere.getState().frames > 2")
    page.select_option('#board-status', 'published')
    expect(page.locator('#metric-recorded')).to_have_text('6 / 6')
    assert page.locator('#board-stats .meter').evaluate(
        "el => el.getAnimations().some(a => a.animationName === 'folio-meter-change')")
    page.click('.display-preferences')
    page.check('input[name="display-motion"][value="paused"]')
    page.click('#display-done')
    expect(page.locator('.folio-flight-scene')).to_have_attribute('data-state', 'paused')
    page.select_option('#board-status', 'all')
    assert not page.evaluate("FolioAtmosphere.getState().raf")
    assert not page.locator('#board-stats .meter').evaluate("el => el.getAnimations().length")
