"""Real browser regressions. Requires a disposable seeded instance."""
import pytest
from playwright.sync_api import expect

from e2e_test import BASE, STUDENT, TEACHER, browser, hold_request, login, page, route_steps  # noqa: F401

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
    expect(page.locator('#draft-indicator')).to_contain_text('已应用到本页')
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
    expect(page.locator('#draft-indicator')).to_have_text('待核对')
    expect(first).to_be_enabled()
    expect(first).to_have_value('73')
    expect(page.locator('#ws-save')).to_be_enabled()


@pytest.mark.parametrize('width,height', [(1366, 820), (320, 820), (320, 850), (320, 568)], ids=['1366', '320', '320x850', '320x568'])
def test_conflict_preview_preserves_draft_across_retry_and_confirmed_discard(page, width, height):
    page.set_viewport_size({'width': width, 'height': height})
    login(page, TEACHER)
    page.goto(SHEET)
    mine = page.locator('input[data-student="stu_0201"]')
    peer = page.locator('input[data-student="stu_0202"]')
    original, previous = mine.input_value(), peer.input_value()
    first_change = '0' if previous != '0' else '65'
    final_change = '87' if previous != '87' else '74'
    short_screen = (width, height) == (320, 568)
    unchanged = ('88', '45')
    changed = ('69', '86') if short_screen else unchanged
    mine.fill('79.5')
    other = page.context.new_page()

    def save_elsewhere(value, last_two=unchanged):
        other.fill('input[data-student="stu_0202"]', value)
        if short_screen:
            other.fill('input[data-student="stu_0203"]', last_two[0])
            other.fill('input[data-student="stu_0204"]', last_two[1])
        other.click('#ws-save')
        expect(other.locator('#draft-indicator')).to_have_text('已暂存')

    conflict = page.locator('#ws-msg .score-conflict')
    title = conflict.locator('#conflict-title')
    toggle = conflict.locator('button#preview-latest')
    keep = conflict.locator('#keep-mine')
    discard = conflict.locator('#see-latest')
    snapshot = conflict.locator('#latest-snapshot')

    def assert_unobscured(*extra):
        for item in (title, toggle, keep, discard, *extra):
            expect(item).to_be_in_viewport(ratio=1)
            if item in (toggle, keep, discard):
                box = item.bounding_box()
                assert box['width'] >= 24 and box['height'] >= 24, (item, box)
            assert item.evaluate('''node => {
                const box = node.getBoundingClientRect();
                const x = box.x + box.width / 2;
                return [box.top + 5, box.y + box.height / 2, box.bottom - 5]
                  .every(y => node.contains(document.elementFromPoint(x, y)));
            }''')

    def tab_through(*items, reverse=False):
        for item in items:
            page.keyboard.press('Shift+Tab' if reverse else 'Tab')
            expect(item).to_be_focused()

    def inspect_last_row(region, score_column, *headings):
        rows = region.locator('tbody tr')
        expect(rows).to_have_count(4)
        assert region.evaluate('el => el.scrollTop === 0 && el.scrollHeight > el.clientHeight')
        page.keyboard.press('End')
        page.wait_for_function('el => el.scrollHeight - el.clientHeight - el.scrollTop <= 1',
                               arg=region.element_handle())
        expect(region).to_be_focused()
        cells = rows.last.locator('td')
        expect(cells.first).to_contain_text('郑爽')
        expect(cells.nth(score_column)).to_have_text('86')
        assert_unobscured(*headings, region.locator('thead'), *cells.all())

    def check_preview(version, latest, last_two=unchanged, keyboard=False):
        expect(page.locator('#keep-mine')).to_be_visible()
        expect(page.locator('#keep-mine')).to_have_text('保留我填的')
        assert_unobscured()
        expect(toggle).to_have_text('查看最新值')
        expect(toggle).to_have_attribute('aria-controls', 'latest-snapshot')
        expect(toggle).to_have_attribute('aria-expanded', 'false')
        expect(snapshot).to_have_count(1)
        expect(snapshot).to_be_hidden()
        if keyboard:
            expect(title).to_be_focused()
            differences = conflict.get_by_role('region', name='本页成绩差异')
            tab_through(differences)
            inspect_last_row(differences, 2)
            tab_through(toggle)
        else:
            toggle.focus()
        page.keyboard.press('Enter')
        expect(toggle).to_be_focused()
        expect(toggle).to_have_attribute('aria-expanded', 'true')
        expect(snapshot).to_be_visible()
        expect(snapshot).to_have_accessible_name(f'本页冲突快照 v{version}')
        expect(snapshot.locator('thead th').last).to_have_text(f'冲突时 v{version}')
        expect(snapshot.get_by_role('table')).to_have_accessible_name(
            f'冲突时的服务器快照 v{version} · 本页 4 人 · 只读')
        expect(snapshot.locator('#snapshot-version')).to_contain_text(f'v{version}')
        expect(snapshot.locator('#snapshot-version')).to_contain_text('只读')
        assert_unobscured()
        expect(snapshot.locator('input, textarea, select, [contenteditable=true]')).to_have_count(0)
        rows = snapshot.locator('tbody tr')
        expect(rows).to_have_count(4)
        for name, score in [('孙悦', original or '未录入'), ('周航', latest), ('吴迪', last_two[0]), ('郑爽', last_two[1])]:
            expect(rows.filter(has_text=name).locator('td').last).to_have_text(score)
        if keyboard:
            tab_through(keep, discard, snapshot)
            inspect_last_row(snapshot, 1, snapshot.locator('#snapshot-version'))
            tab_through(discard, keep, toggle, reverse=True)
        for selector in ('html', '.body-inner', '#latest-snapshot'):
            assert page.locator(selector).evaluate('el => el.scrollWidth <= el.clientWidth + 1'), selector
        expect(mine).to_have_value('79.5')
        expect(peer).to_have_value(previous)
        expect(page.locator('#ws-save')).to_be_enabled()
        expect(page.locator('dialog[open]')).to_have_count(0)
        expect(page).to_have_url(SHEET)

    try:
        other.goto(SHEET)
        save_elsewhere(first_change, changed)
        page.bring_to_front()
        # The tab's live counter poll runs independently of the editor.
        requests = []
        page.on('request', lambda r: requests.append(r) if '/api/' in r.url and '/api/live?' not in r.url else None)
        with page.expect_response('**/scoresheets/grp_01b') as initial:
            page.click('#ws-save')
        assert initial.value.status == 409
        assert initial.value.json()['error'] == 'STALE_VERSION'
        version = initial.value.json()['currentVersion']
        check_preview(version, first_change, changed, keyboard=short_screen)
        page.keyboard.press('Space')
        expect(toggle).to_be_focused()
        expect(toggle).to_have_attribute('aria-expanded', 'false')
        expect(snapshot).to_be_hidden()
        assert_unobscured()
        expect(mine).to_have_value('79.5')
        assert requests == [initial.value.request]

        # The next save advances the version even though it restores the original score.
        save_elsewhere(previous)
        with page.expect_response('**/scoresheets/grp_01b') as retry:
            page.click('#keep-mine')
        assert retry.value.status == 409
        assert retry.value.json()['error'] == 'STALE_VERSION'
        assert retry.value.request.post_data_json == {
            'version': version, 'scores': [{'studentId': 'stu_0201', 'score': 79.5}]}
        assert retry.value.json()['currentVersion'] == version + 1
        check_preview(version + 1, previous)
        page.click('#see-latest')
        dialog = page.locator('.decision-dialog')
        expect(dialog).to_contain_text('放弃本页未暂存的修改')
        dialog.locator('[value=cancel]').click()
        expect(dialog).to_be_hidden()
        expect(snapshot).to_be_visible()
        expect(mine).to_have_value('79.5')
        assert requests == [initial.value.request, retry.value.request]

        save_elsewhere(final_change)
        page.click('#see-latest')
        with page.expect_response('**/scoresheets/grp_01b?*') as reload:
            dialog.locator('[value=accept]').click()
        assert reload.value.request.method == 'GET' and reload.value.ok
        expect(conflict).to_have_count(0)
        expect(mine).to_have_value(original)
        expect(peer).to_have_value(final_change)
        expect(page.locator('#ws-save')).to_be_disabled()
        assert [r for r in requests if r.method != 'GET'] == [initial.value.request, retry.value.request]
        save_elsewhere(previous)
    finally:
        other.close()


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
        page.click('#preview-latest')
        expect(page.locator('#latest-snapshot')).to_be_visible()
        expect(page.locator('#keep-mine')).to_contain_text('保留我填的')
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

        # The same student changes twice while the first teacher reviews a conflict.
        other.reload()
        first.fill('79.5')
        same = other.locator('[data-student="stu_0201"]')
        same.fill('61')
        other.click('#ws-save')
        expect(other.locator('#draft-indicator')).to_have_text('已暂存')
        with page.expect_response('**/scoresheets/grp_01b') as stale:
            page.click('#ws-save')
        assert stale.value.status == 409
        conflict_version = stale.value.json()['currentVersion']
        by_id = {row['studentId']: row['sno'] for row in stale.value.json()['latestValues']}
        assert by_id == {f'stu_020{i}': f'202601020{i}' for i in range(1, 5)}
        same.fill('63')
        other.click('#ws-save')
        expect(other.locator('#draft-indicator')).to_have_text('已暂存')
        page.set_viewport_size({'width':320, 'height':568})
        writes = []
        page.on('request', lambda req: writes.append(req) if req.method == 'PUT' else None)
        refresh = page.locator('#refresh-scores')
        expect(refresh).to_have_text('重新读取全班')
        steps = route_steps(page, '**/scoresheets/grp_01b?*')
        steps.append(lambda route: route.fulfill(status=503, json={'error':'OFFLINE'}))
        refresh.click()
        expect(page.locator('#refresh-status')).to_contain_text('未能读取')
        expect(first).to_have_value('79.5')
        expect(page.locator('#class-snapshot')).to_be_hidden()
        held = hold_request(page, refresh.click, '**/scoresheets/grp_01b?*')
        expect(page.locator('#keep-mine')).to_be_disabled()
        first.focus()
        held.continue_()
        expect(page.locator('#refresh-status')).to_contain_text('未更新预览')
        expect(first).to_be_focused()
        expect(page.locator('#class-snapshot')).to_be_hidden()
        refresh.press('Enter')
        version = page.locator('#class-version')
        expect(version).to_contain_text(f'v{conflict_version+1}')
        expect(page.locator('#draft-indicator')).to_have_text('待核对')
        first_conflict = page.locator('.score-conflict tbody tr[data-overlap]').first
        expect(first_conflict.locator('td')).to_have_text(['孙悦2026010201', '78', '63', '79.5'])
        expect(version).to_be_focused()
        rows = page.locator('#class-snapshot tbody tr')
        expect(rows).to_have_count(4)
        assert rows.evaluate_all('rs => rs.map(r => [r.dataset.studentId, r.querySelector("small").innerText])') == [
            [student, by_id[student]] for student in sorted(by_id)]
        expect(rows.first.locator('td').nth(1)).to_have_text('61')
        expect(rows.first.locator('td').nth(2)).to_have_text('63')

        # The accepted preview and the unsaved draft survive inconsistent reads of the same revision.
        def alter_read(field, value):
            def respond(route):
                response = route.fetch()
                body = response.json()
                body['scores'][0][field] = value
                route.fulfill(response=response, json=body)
            return respond

        for field, value in [('name', '错名'), ('sno', '2026010202'), ('studentId', 'stu_0202'), ('score', 64)]:
            steps.append(alter_read(field, value))
            refresh.press('Enter')
            expect(page.locator('#refresh-status')).to_contain_text('未能读取')
            expect(rows.first).to_have_attribute('data-student-id', 'stu_0201')
            expect(rows.first).to_contain_text('孙悦')
            expect(rows.first.locator('small')).to_have_text('2026010201')
            expect(rows.first.locator('td').last).to_have_text('63')
            expect(first).to_have_value('79.5')
            assert not steps and not writes
        page.locator('#snapshot-changes').press('Enter')
        expect(rows).to_have_count(1)
        expect(rows.first).to_contain_text('孙悦')
        for selector in ('html', '.body-inner', '#class-snapshot'):
            assert page.locator(selector).evaluate('el => el.scrollWidth <= el.clientWidth + 1')
        page.click('#preview-latest')
        expect(page.locator('#snapshot-version')).to_contain_text(f'v{conflict_version}')
        expect(page.locator('#latest-snapshot')).to_have_accessible_name(f'本页冲突快照 v{conflict_version}')
        expect(page.locator('#latest-snapshot thead th').last).to_have_text(f'冲突时 v{conflict_version}')
        expect(page.locator('#latest-snapshot tbody tr').first.locator('td').last).to_have_text('61')
        page.click('#keep-mine')
        dialog = page.locator('.decision-dialog')
        expect(dialog).to_contain_text('覆盖')
        expect(dialog).to_contain_text('孙悦（2026010201）')
        expect(dialog).to_contain_text('63')
        expect(dialog).to_contain_text('79.5')
        dialog.locator('[value=cancel]').click()
        expect(dialog).to_have_count(0)
        expect(first).to_have_value('79.5')
        assert not writes
        page.click('#keep-mine')
        accept = dialog.locator('[value=accept]')
        expect(accept).to_be_visible()
        expect(accept).to_be_enabled()
        accept.click()
        expect(page.locator('#draft-indicator')).to_have_text('已暂存')
        assert [req.post_data_json for req in writes] == [
            {'version': conflict_version+1, 'scores':[{'studentId':'stu_0201','score':79.5}]}]
        other.reload()
        expect(same).to_have_value('79.5')

        # Simulate a new conflict without changing this shared teaching fixture again.
        preview_version = conflict_version + 3
        example = dict(stale.value.json(), yourVersion=preview_version-1, currentVersion=preview_version)
        example['latestValues'][0]['score'] = 31
        example['latestValues'][1]['score'] = 32
        page.route('**/scoresheets/grp_01b', lambda r: r.fulfill(status=409, json=example))
        first.fill('81')
        page.fill('[data-student="stu_0202"]', '82')
        page.click('#ws-save')
        page.click('#keep-mine')
        review = dialog.get_by_role('region', name='逐人核对将覆盖的成绩')
        expect(review).to_contain_text(f'孙悦（2026010201）在 v{preview_version} 为 31，你填的是 81')
        expect(review).to_contain_text(f'周航（2026010202）在 v{preview_version} 为 32，你填的是 82')
        expect(accept).to_be_in_viewport(ratio=1)
        dialog.locator('[value=cancel]').click()
        expect(dialog).to_have_count(0)

        def with_addition(version, name, *, stale_counts=False):
            def respond(route):
                response = route.fetch()
                body = response.json()
                assert body['total'] == body['classTotal'] == 4
                body.update(version=version, total=5, classTotal=5)
                if not stale_counts:
                    # Adding a numeric mark also increments both progress counters.
                    body['recorded'] += 1
                    body['classRecorded'] += 1
                body['scores'].append(dict(studentId='extra', name=name, sno='2099010005', score=50))
                route.fulfill(response=response, json=body)
            return respond

        steps.append(with_addition(preview_version+1, '新增样本', stale_counts=True))
        refresh.press('Enter')
        expect(page.locator('#refresh-status')).to_contain_text('未能读取')
        expect(version).to_have_count(0)
        expect(first).to_have_value('81')
        steps.append(with_addition(preview_version+1, '新增样本'))
        refresh.press('Enter')
        expect(version).to_contain_text(f'v{preview_version+1}')
        expect(rows.last).to_contain_text('新增样本')
        steps.append(with_addition(preview_version+2, '变造'))
        refresh.press('Enter')
        expect(page.locator('#refresh-status')).to_contain_text('未能读取')
        expect(version).to_contain_text(f'v{preview_version+1}')
        expect(rows.last).to_contain_text('新增样本')
        expect(first).to_have_value('81')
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
        if selector == '#score-search' and width <= 790:
            filters = page.locator('#sheet-filters')
            expect(filters).to_be_in_viewport(ratio=1)
            expect(filters).to_have_attribute('aria-expanded', 'false')
            filters.click()
            expect(filters).to_have_attribute('aria-expanded', 'true')
        expect(page.locator(selector)).to_be_visible()
        assert page.locator('.body-inner').evaluate('el => el.scrollWidth <= el.clientWidth + 1')
        if selector == '#catalog-sort':
            page.locator('[data-catalog-view="list"]').click()
            assert page.locator('#catalog-results .panel').evaluate('el => el.scrollWidth <= el.clientWidth + 1')
    if width <= 790:
        menu = page.locator('#personal-tools')
        expect(menu).to_be_in_viewport(ratio=1)
        menu.click()
        expect(page.locator('#account-options [data-logout]')).to_be_in_viewport(ratio=1)
    page.click('[data-logout]')
    expect(page.locator('#loginName')).to_be_visible()
    login(page, STUDENT)
    page.locator('.rail a[href="#/student/grades"]').click()
    expect(page.locator('.student-courses tbody tr').first).to_be_in_viewport()
    page.fill('#student-course-search', 'DB-201')
    if width <= 700:
        page.click('#study-toggle')
    page.select_option('#student-course-sort', 'score')
    page.select_option('#student-status', 'FAILED')
    expect(page.locator('.student-courses tbody tr:visible')).to_have_count(1)
    page.click('#refresh-grades')
    expect(page.locator('#student-course-sort')).to_have_value('score')
    expect(page.locator('#student-course-search')).to_have_value('DB-201')
    assert not failures


def test_short_phone_has_two_complete_score_rows_above_actions(page):
    page.set_viewport_size({'width': 320, 'height': 568})
    login(page, TEACHER)
    page.goto(BASE + '/#/teacher/courses/crs_01?group=grp_01a')
    for field in page.locator('.score-input').first, page.locator('.score-input').nth(1):
        expect(field).to_be_in_viewport(ratio=1)
        assert field.evaluate("""el => {
            const box = el.getBoundingClientRect();
            return box.height >= 44 && box.bottom <= document.querySelector('.footbar').getBoundingClientRect().top;
        }""")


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
