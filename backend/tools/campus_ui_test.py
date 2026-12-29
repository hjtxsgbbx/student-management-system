"""End-to-end office flows. Use a disposable server with the teaching fixture."""
import pytest
from playwright.sync_api import expect

from e2e_test import browser  # noqa: F401
from e2e_test import TEACHER, submit_login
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
        if task == 'offering' and key in ('addOpensOn', 'addClosesOn', 'dropClosesOn') and not field.is_visible():
            form.locator('.offering-dates summary').click()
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
        preview = page.locator('.notice-preview').first
        preview.click()
        expect(page.locator('.notice-body').first).to_be_visible()
        expect(notice).to_contain_text('未读')
        preview.press('Enter')
        expect(preview).to_be_focused()
        expect(page.locator('.notice-body').first).to_be_hidden()
        with page.expect_response('**/api/campus/notices/*/read') as response:
            notice.click()
        assert response.value.ok
        page.goto(campus_base + '/#/campus/notices')
        expect(notice).to_contain_text('已读')


def test_core_manual_keeps_automatic_rows_unchanged(browser):
    import os
    from learning_ui_test import create_course
    from local_test_server import fixture_args, server_env, test_server as isolated

    with isolated(*fixture_args(), "--app.core-teaching=true", env=server_env(os.environ, True)) as base, \
            browser.new_context() as ctx:
        page, other = ctx.new_page(), ctx.new_page()
        page.set_default_timeout(15000)
        page.goto(base + "/#/login")
        login(page, ("teacher01", "123456"))
        expect(page).to_have_url(base + "/teacher/dashboard")
        fixture = create_course(page, 121)
        students = fixture["students"]
        url = base + fixture["url"]
        route = base + "/#/teacher/courses/" + fixture["course"] + "?group=" + fixture["group"]
        first = f'[data-student="{students[0]["studentId"]}"]'
        page.goto(route)
        other.goto(route)
        expect(other.locator(first)).to_be_visible()
        page.fill(first, "0")
        last_page = url + "?page=2&pageSize=100"

        def corrupt_last(response_route):
            response = response_route.fetch()
            body = response.json()
            assert body["scores"][-1]["studentId"] == students[-1]["studentId"]
            assert body["scores"][-1]["score"] is None
            body["scores"][-1]["score"] = 99
            response_route.fulfill(response=response, json=body)

        def read_back():
            data = other.evaluate("""async url=>{
                const a=await api('GET',url+'?page=1&pageSize=100');
                const b=await api('GET',url+'?page=2&pageSize=100');
                return [a.version,b.version,...[...a.scores,...b.scores].map(row=>row.score)];
            }""", fixture["url"])
            assert data[0] == data[1] and len(data) == 123
            return data[0], data[2:]

        def save():
            with page.expect_response(lambda r: r.url == url and r.request.method == "PUT") as sent:
                page.click("#ws-save")
            return sent.value

        original = read_back()
        assert original == (1, [None] * 121)
        # A consistent version number alone cannot prove an automatically filled mark is correct.
        page.route(last_page, corrupt_last)
        rejected = save()
        after = read_back()
        assert after == original, (rejected.status, after[0], after[1][0], after[1][-1])
        assert rejected.status == 409 and rejected.json()["error"] == "UNEXPECTED_SCORE_CHANGE"
        expect(page.locator("#ws-msg")).to_contain_text("未编辑")
        expect(page.locator(first)).to_have_value("0")
        page.unroute(last_page, corrupt_last)
        saved = save()
        assert saved.status == 200
        assert len(saved.request.post_data_json["scores"]) == 121
        assert saved.request.post_data_json["editedStudentIds"] == [students[0]["studentId"]]
        expect(page.locator("#class-progress")).to_have_text("1 / 121")
        assert read_back() == (2, [0] + [None] * 120)
        other.fill(first, "71")
        with other.expect_response(lambda r: r.url == url and r.request.method == "PUT") as stale:
            other.click("#ws-save")
        assert stale.value.status == 409 and stale.value.json()["error"] == "STALE_VERSION"
        expect(other.locator(first)).to_have_value("71")
        other.click("#keep-mine")
        with other.expect_response(lambda r: r.url == url and r.request.method == "PUT") as retry:
            other.locator(".decision-dialog [value=accept]").click()
        assert retry.value.status == 200 and len(retry.value.request.post_data_json["scores"]) == 121
        page.reload()
        expect(page.locator(first)).to_have_value("71")
        assert read_back() == (3, [71] + [None] * 120)


def test_core_paste_preserves_other_pages_and_rechecks_stale_preview(browser):
    import os
    from learning_ui_test import create_course
    from local_test_server import fixture_args, server_env, test_server as isolated

    with isolated(*fixture_args(), "--app.core-teaching=true", env=server_env(os.environ, True)) as base, \
            browser.new_context() as ctx:
        page = ctx.new_page()
        page.set_default_timeout(15000)
        page.goto(base + "/#/login")
        login(page, ("teacher01", "123456"))
        expect(page).to_have_url(base + "/teacher/dashboard")
        fixture = create_course(page, 121)
        students = fixture["students"]
        url = base + fixture["url"]
        page.goto(base + "/#/teacher/courses/" + fixture["course"] + "?group=" + fixture["group"])
        page.get_by_role("button", name="粘贴录分", exact=True).click()
        field = page.locator("#paste-data")
        text = students[0]["sno"] + "\t0\n" + students[-1]["sno"] + "\t88.5"
        field.fill(text)
        reads = []

        def inconsistent(route):
            response = route.fetch()
            body = response.json()
            reads.append(body["version"])
            if len(reads) == 2:
                body["scores"][0]["score"] = 99
            route.fulfill(response=response, json=body)

        last_page = url + "?page=2&pageSize=100"
        page.route(last_page, inconsistent)
        page.click("#paste-review")
        expect(page.locator("#paste-preview")).to_contain_text("成绩不一致")
        assert len(reads) == 2 and reads[0] == reads[1]
        expect(page.locator("#paste-save")).to_be_disabled()
        expect(field).to_have_value(text)
        page.unroute(last_page, inconsistent)
        page.click("#paste-review")
        expect(page.locator("#paste-preview")).to_contain_text("本班共 121 人")
        expect(page.locator("#paste-save")).to_be_enabled()
        # Independently save one unrelated mark on the middle page.
        other = ctx.new_page()
        other.goto(page.url)
        first = other.locator(f'[data-student="{students[0]["studentId"]}"]')
        expect(first).to_be_visible()
        other.evaluate("""async ({url,students}) => {
            const one=await api('GET',url+'?page=1&pageSize=100');
            const two=await api('GET',url+'?page=2&pageSize=100');
            const scores=[...one.scores,...two.scores].map(({studentId,score})=>({
                studentId,score:studentId===students[50].studentId?56.2:score
            }));
            await api('PUT',url,{version:one.version,scores});
        }""", fixture)
        with page.expect_response(lambda r: r.url == url and r.request.method == "PUT") as stale:
            page.click("#paste-save")
        assert stale.value.status == 409
        expect(field).to_have_value(text)
        expect(page.locator("#paste-preview")).to_contain_text("重新预览")
        expect(page.locator("#paste-save")).to_be_disabled()
        page.click("#paste-review")
        with page.expect_response(lambda r: r.url == url and r.request.method == "PUT") as retry:
            page.click("#paste-save")
        result = retry.value
        assert result.status == 200, (result.status, result.json().get("error"))
        sent = result.request.post_data_json
        assert sent["version"] == stale.value.json()["currentVersion"]
        assert set(sent["editedStudentIds"]) == {students[i]["studentId"] for i in (0, 120)}
        assert len(sent["scores"]) == 121
        assert len({s["studentId"] for s in sent["scores"]}) == 121
        expect(page.locator("#class-progress")).to_have_text("3 / 121")
        other.reload()
        expect(first).to_have_value("0")
        values = other.evaluate("""async url=>{
            const one=await api('GET',url+'?page=1&pageSize=100');
            const two=await api('GET',url+'?page=2&pageSize=100');
            return Object.fromEntries([...one.scores,...two.scores].map(r=>[r.studentId,r.score]));
        }""", fixture["url"])
        expected = {0: 0, 50: 56.2, 120: 88.5}
        assert values == {row["studentId"]: expected.get(i) for i, row in enumerate(students)}


@pytest.mark.parametrize("core,width", [(True, 320), (False, 1280)])
def test_select_conflicting_students_individually(browser, core, width):
    import os
    from local_test_server import fixture_args, server_env, test_server as isolated

    args = (*fixture_args(), "--app.core-teaching=" + str(core).lower())
    with isolated(*args, env=server_env(os.environ, True)) as base, \
            browser.new_context(viewport={"width": width, "height": 568 if width == 320 else 720}) as ctx:
        page, other = ctx.new_page(), ctx.new_page()
        page.set_default_timeout(12_000)
        other.set_default_timeout(12_000)
        page.goto(base + "/#/login")
        login(page, ("teacher01", "123456"))
        expect(page).to_have_url(base + ("/teacher/dashboard" if core else "/#/teacher/dashboard"))
        sheet = base + "/#/teacher/courses/crs_01?group=grp_01b"
        page.goto(sheet)
        other.goto(sheet)

        def field(tab, row):
            return tab.locator(f'[data-student="stu_020{row}"]')

        for row, mine, theirs in [(1, "72", "0"), (2, "89", "83")]:
            field(page, row).fill(mine)
            field(other, row).fill(theirs)
        other.click("#ws-save")
        expect(other.locator("#draft-indicator")).to_have_text("已暂存")
        with page.expect_response(lambda r: r.request.method == "PUT") as stale:
            page.click("#ws-save")
        assert stale.value.status == 409
        version = stale.value.json()["currentVersion"]
        choices = page.locator("[data-use-server]")
        expect(choices).to_have_count(2)
        assert choices.evaluate_all("""items => items.every(item => {
            const r = item.closest('tr').getBoundingClientRect();
            const region = item.closest('.conflict-rows');
            const box = region.getBoundingClientRect();
            return r.bottom <= box.bottom + 1 && r.top >= box.top
                && item.closest('label').getBoundingClientRect().height >= 44;
        })""")
        expect(choices.first).to_have_accessible_name(
            f"孙悦（2026010201）采用 v{version} 的 0，放弃我填的 72")
        choices.first.press("Space")
        choices.last.press("Space")
        expect(page.locator("#keep-mine")).to_be_disabled()
        expect(page.locator("#conflict-help")).to_contain_text("无需暂存")
        choices.last.press("Space")
        expect(page.locator("#keep-mine")).to_have_text("暂存我的 1 项")
        page.keyboard.press("Control+s")
        expect(choices.first).to_be_checked()
        expect(choices.last).not_to_be_checked()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert page.locator(".score-conflict").evaluate("e => e.scrollWidth <= e.clientWidth + 1")
        writes = []
        page.on("request", lambda r: writes.append(r.post_data_json) if r.method == "PUT" else None)
        page.click("#keep-mine")
        question = page.locator(".decision-dialog")
        expect(question).to_contain_text("孙悦（2026010201）保留 0")
        expect(question).to_contain_text("周航（2026010202）")
        expect(question).to_contain_text("覆盖这 1 项")
        question.locator("[value=cancel]").click()
        expect(field(page, 1)).to_have_value("72")
        expect(choices.first).to_be_checked()
        assert not writes
        if core:
            field(other, 1).fill("66")
            other.click("#ws-save")
            expect(other.locator("#draft-indicator")).to_have_text("已暂存")
            page.click("#keep-mine")
            with page.expect_response(lambda r: r.request.method == "PUT") as again:
                question.locator("[value=accept]").click()
            assert again.value.status == 409
            assert writes[0]["version"] == version
            assert {r["studentId"]: r["score"] for r in writes[0]["scores"]}["stu_0201"] == 0
            expect(choices.first).not_to_be_checked()
            expect(field(page, 1)).to_have_value("72")
            choices.first.check()
            version += 1
        page.click("#keep-mine")
        expected = 66 if core else 0
        expect(question).to_contain_text(f"孙悦（2026010201）保留 {expected}")
        question.locator("[value=accept]").click()
        expect(page.locator("#draft-indicator")).to_have_text("已暂存")
        assert len(writes) == (2 if core else 1)
        assert writes[-1]["version"] == version
        sent = {r["studentId"]: r["score"] for r in writes[-1]["scores"]}
        assert len(sent) == (4 if core else 1) and sent["stu_0202"] == 89
        if core:
            assert sent["stu_0201"] == expected
        other.reload()
        for tab in page, other:
            expect(field(tab, 1)).to_have_value(str(expected))
            expect(field(tab, 2)).to_have_value("89")


@pytest.mark.parametrize("core", [True, False], ids=["classroom", "extended"])
def test_course_name_edges_and_length_are_checked_before_storage(browser, core):
    """The raw pasted name must reach validation intact, including the final character."""
    import os
    from local_test_server import fixture_args, server_env, test_server as isolated

    flag = "--app.core-teaching=" + str(core).lower()
    with isolated(*fixture_args(), flag, env=server_env(os.environ, True)) as base, \
            browser.new_context(viewport={"width": 360, "height": 740}) as ctx:
        page = ctx.new_page()
        page.goto(base + "/#/login")
        login(page, TEACHER)
        page.goto(base + "/#/teacher/courses")
        for index, space in enumerate((" ", "\u3000", "\u00a0")):
            code = f"NAME-{index}"
            page.click("#new-course")
            page.fill("#c-code", code)
            card = page.locator(".course-card").filter(has_text=code)
            title = ("甲" * 99 + "尾", "课" * 98 + "𠮷末", "𠮷" * 100)[index]
            for invalid in (space, "\u200b", title + "超"):
                page.fill("#c-name", invalid)
                with page.expect_response(lambda r: r.url.endswith("/api/teacher/courses")
                                          and r.request.method == "POST") as rejected:
                    page.click("#c-submit")
                assert rejected.value.status == 400
                expect(page.locator("#c-name-err")).to_be_visible()
                expect(page.locator("#c-name")).to_have_value(invalid)
                expect(card).to_have_count(0)
            page.fill("#c-name", space + title + space)
            with page.expect_response(lambda r: r.url.endswith("/api/teacher/courses")
                                      and r.request.method == "POST") as saved:
                page.click("#c-submit")
            assert saved.value.status == 201 and saved.value.json()["name"] == title
            expect(card).to_contain_text(title)
            page.reload()
            expect(card).to_contain_text(title)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_core_office_preserves_long_titles_and_omits_parallel_sections(browser):
    import os
    from local_test_server import fixture_args, server_env, test_server as isolated

    with isolated(*fixture_args(), '--app.core-teaching=true', '--sms.allow-parallel-sections=true',
                  env=server_env(os.environ, True)) as base, browser.new_context() as ctx:
        page = ctx.new_page()
        page.set_default_timeout(12_000)
        page.goto(base + '/#/login')
        page.click('#fill-admin')
        assert submit_login(page, lambda: page.click('#login-btn')) == 'ADMIN'
        visit(page, 'terms')
        term = submit(page, 'term', 'terms', title='课堂补充学期', start='2029-01-01', end='2029-06-30')
        expect(page.locator('tr').filter(has_text='课堂补充学期')).to_have_count(1)
        form = page.locator('[data-office="offering"]')
        title = '课' * 98 + '𠮷末'
        for key, value in [('teacherId','t_01'), ('termId', term['termId'])]:
            form.locator(f'[name="{key}"]').select_option(value)
        form.locator('[name=code]').fill('LAB-905')
        field = form.locator('[name=name]')
        field.fill(title + '超')
        expect(field).to_have_value(title + '超')
        with page.expect_response('**/api/campus/offerings') as rejected:
            form.locator('button[type=submit]').click()
        assert rejected.value.status == 400
        expect(field).to_have_value(title + '超')
        expect(page.locator('tr').filter(has_text='LAB-905')).to_have_count(0)
        submit(page, 'offering', 'offerings', name='　' + title + '　')
        expect(page.locator('tr').filter(has_text='LAB-905')).to_contain_text(title)
        page.reload()
        expect(page.locator('tr').filter(has_text='LAB-905')).to_contain_text(title)
        expect(form.locator('[name=mode] option')).to_have_count(2)
        expect(form.locator('[name=mode] option[value=archive]')).to_have_count(1)
        expect(form.locator('[name=mode] option[value=repeat]')).to_have_count(0)
        page.click('#bulk-offerings')
        expect(page.locator('#batch-mode option[value=copy]')).to_have_count(0)
        expect(page.locator('#batch-paste')).to_be_visible()


def test_core_teaching_first_screen_and_immutable_identity(browser):
    import os
    from local_test_server import fixture_args, server_env, test_server as isolated

    with isolated(*fixture_args(), '--app.core-teaching=true', env=server_env(os.environ, True)) as base, \
            browser.new_context() as ctx:
        page = ctx.new_page()
        page.set_default_timeout(10_000)
        requested = []
        page.on("request", lambda req: requested.append(req.url) if "/api/teacher/" in req.url else None)
        page.goto(base + "/#/login")
        sends = []
        page.on("request", lambda r: sends.append(r.method) if r.url == base + "/api/auth/login" else None)
        page.click("#login-btn")
        expect(page.locator("#loginName")).to_be_focused()
        page.fill("#loginName", "teacher01")
        page.click("#login-btn")
        expect(page.locator("#password")).to_be_focused()
        assert not sends
        page.fill("#password", "wrong-demo-input")
        with page.expect_response("**/api/auth/login") as denied:
            page.evaluate("""()=>{
                const button=document.getElementById('login-btn');
                button.click();
                if (!button.disabled) throw Error("登录未锁定");
                button.form.requestSubmit();
            }""")
        assert denied.value.status == 401 and denied.value.json()["error"] == "BAD_CREDENTIALS"
        expect(page.locator("#password")).to_have_value("")
        expect(page.locator("#loginName")).to_have_value("teacher01")
        assert sends == ["POST"]
        login(page, ("teacher01", "123456"))
        expect(page).to_have_url(base + "/teacher/dashboard")
        cards = page.locator(".core-entries a")
        expect(cards).to_have_count(2)
        expect(cards.first).to_contain_text("我的课程")
        expect(cards.last).to_contain_text("班级与学生目录")
        for width, height in [(1280, 880), (390, 844), (320, 568)]:
            page.set_viewport_size({"width": width, "height": height})
            first, second = cards.evaluate_all("""nodes => nodes.map(node => {
                const title=node.querySelector('strong'), range=document.createRange();
                range.selectNodeContents(title);
                return {...node.getBoundingClientRect().toJSON(), overflow:node.scrollWidth-node.clientWidth,
                        lines:new Set([...range.getClientRects()].map(rect=>Math.round(rect.top))).size};
            })""")
            assert first["y"] == second["y"] and abs(first["width"] - second["width"]) <= 1
            assert first["height"] == second["height"] and first["right"] <= second["left"]
            assert all(card["bottom"] < height and card["overflow"] <= 1 and card["lines"] == 1
                       for card in (first, second)), (width, first, second)
        assert not requested
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        cards.first.press("Enter")
        page.click("#new-course")
        expect(page.locator(".modal")).to_contain_text("创建后不能修改")
        page.fill("#c-code", "CORE-101")
        page.fill("#c-name", "课程原名")
        with page.expect_response("**/api/teacher/courses") as create:
            page.click("#c-submit")
        course = create.value.json()["courseId"]
        card = page.locator(".course-card").filter(has_text="CORE-101")
        expect(card).to_contain_text("课程原名")
        expect(page.locator("[data-edit-course]")).to_have_count(0)
        expect(card.locator("[data-edit-cover]")).to_have_count(1)
        response = page.request.put(base + "/api/teacher/courses/" + course,
                                    headers=page.evaluate("Store.headers()"),
                                    data={"expectedCode": "CORE-101", "expectedName": "课程原名",
                                          "code": "CORE-102", "name": "另一个课程名"})
        assert response.status == 409 and response.json()["error"] == "COURSE_IDENTITY_LOCKED"
        page.reload()
        expect(card).to_contain_text("课程原名")
        page.goto(base + "/#/teacher/dashboard")
        cards.last.press("Enter")
        expect(page).to_have_url(base + "/#/teacher/classes")
        page.set_viewport_size({"width": 1280, "height": 880})
        sheet = base + '/#/teacher/courses/crs_01?group=grp_01b'
        page.goto(sheet)
        other = ctx.new_page()
        other.goto(sheet)
        first = page.locator('[data-student="stu_0201"]')
        second = other.locator('[data-student="stu_0202"]')
        first.fill('78')
        second.fill('97')
        with other.expect_request(lambda r: r.method == 'PUT') as sent:
            other.click('#ws-save')
        assert len(sent.value.post_data_json["scores"]) == 4
        expect(other.locator('#draft-indicator')).to_have_text('已暂存')
        with page.expect_response(lambda r: r.request.method == 'PUT') as outdated:
            page.click('#ws-save')
        assert outdated.value.status == 409
        expect(first).to_have_value('78')
        page.click('#preview-latest')
        expect(page.locator('#latest-snapshot')).to_contain_text('97')
        with page.expect_request(lambda r: r.method == 'PUT') as retry:
            page.click('#keep-mine')
        scores = {r["studentId"]: r["score"] for r in retry.value.post_data_json["scores"]}
        assert len(scores) == 4 and scores["stu_0201"] == 78 and scores["stu_0202"] == 97
        expect(page.locator('#draft-indicator')).to_have_text('已暂存')
        other.reload()
        expect(other.locator('[data-student="stu_0201"]')).to_have_value('78')
        expect(second).to_have_value('97')
        other.close()
        page.goto(base + "/#/teacher/dashboard")
        expect(cards).to_have_count(2)
        revoked = page.request.post(base + "/api/auth/logout", headers=page.evaluate("Store.headers()"))
        assert revoked.ok
        requested.clear()
        with page.expect_response("**/api/me") as expired:
            page.reload()
        assert expired.value.status == 401
        expect(page).to_have_url(base + "/#/login")
        expect(cards).to_have_count(0)
        expect(page.locator("#login-err")).to_contain_text("过期")
        assert not requested
        with browser.new_context() as student_ctx:
            student = student_ctx.new_page()
            loads = []
            student.on("request", lambda req: loads.append(req.url) if "/api/student/" in req.url else None)
            student.goto(base + "/#/login")
            login(student, ("s2026010101", "123456"))
            expect(student).to_have_url(base + "/student/grades")
            expect(student.locator(".results-list .student-courses")).to_be_visible()
            expect(student).to_have_title("我的成绩 · 基础教学 · 学序 Folio")
            expect(student.locator(".results-list")).to_contain_text("JavaWeb 应用开发")
            assert loads == [base + "/api/student/courses?includeProfile=true"]
            expect(student.locator(".rail a")).to_have_count(1)
            expect(student.locator(".results-list a")).to_have_count(0)
            expect(student.locator(".study-kicker")).to_contain_text("2026010101")
            student.locator("#student-status").select_option("UNPUBLISHED")
            expect(student.locator("#student-status")).to_have_value("UNPUBLISHED")
            assert len(loads) == 1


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
    expect(title).to_be_hidden()
    expect(name).to_be_hidden()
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
    offering.locator('[name=mode]').select_option('new')
    expect(name).to_have_value('计算机网络')
    offering.locator('details summary').first.click()
    selector.select_option('term_autumn')
    expect(office.locator('.shell[data-route*="termId=term_autumn"] [data-office-term]')).to_be_focused()
    expect(offering.locator('details[open]')).to_have_count(1)
    offering.locator('[name=mode]').select_option('archive')
    expect(offering.locator('[name=ref]')).to_have_value(reference)
    expect(offering.locator('[name=capacity]')).to_have_value('93')


def test_phone_term_panels_and_mode_drafts(office):
    office.set_viewport_size({'width': 320, 'height': 720})
    visit(office, 'terms')
    form = office.locator('[data-office=offering]')
    expect(office.locator('#campus-view > .edu-card:visible')).to_have_count(1)
    form.locator('[name=name]').fill('数据结构')
    form.locator('[name=capacity]').fill('61')
    form.locator('[name=mode]').select_option('archive')
    expect(form.locator('[name=teacherId]')).to_be_hidden()
    form.locator('[name=mode]').select_option('new')
    expect(form.locator('[name=name]')).to_have_value('数据结构')
    office.get_by_role('button', name='定位到课程目录').press('Enter')
    expect(office.locator('[data-office-term]')).to_be_visible()
    expect(form).to_be_hidden()
    office.get_by_role('button', name='定位到开课安排').click()
    expect(form.locator('[name=capacity]')).to_have_value('61')
    assert office.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')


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
