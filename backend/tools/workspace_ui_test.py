"""学序工作区交互验收。在独立的 H2 或 MySQL 实例上运行。"""
import pytest
from playwright.sync_api import expect

from e2e_test import BASE, STUDENT, TEACHER, browser as browser, hold_request, login, page as page, route_steps, submit_login


def test_compact_login_keeps_demo_and_submit_in_view(page):
    page.set_viewport_size({"width": 360, "height": 640})
    page.goto(BASE + '/#/login')
    expect(page.locator('#fill-admin')).to_be_visible()
    for width, height in [(360, 640), (320, 568), (390, 844), (1280, 720)]:
        page.set_viewport_size({"width": width, "height": height})
        for selector in ('#fill-teacher', '#fill-student', '#fill-admin', '#login-btn'):
            expect(page.locator(selector)).to_be_in_viewport(ratio=1)
        assert page.locator('#login-btn').evaluate("""button => {
            const label = button.querySelector('span').getBoundingClientRect();
            const box = button.getBoundingClientRect();
            return Math.abs(label.left + label.right - box.left - box.right) < 3;
        }""")
    page.locator('#loginName').press('Tab')
    expect(page.locator('#password')).to_be_focused()
    page.click('#fill-admin')
    expect(page.locator('#login-btn')).to_be_focused()
    page.fill('#loginName', 'other')
    expect(page.locator('.demo-roles [aria-pressed=true]')).to_have_count(0)


def test_late_demo_choices_preserve_mobile_input_and_failed_login_clears_selection(page):
    page.emulate_media(reduced_motion='reduce')
    page.set_viewport_size({"width": 320, "height": 568})
    pending = hold_request(page, lambda: page.goto(BASE + '/#/login'), '**/demo-accounts.json')
    name = page.locator('#loginName')
    name.fill('user')
    y = name.bounding_box()['y']
    pending.continue_()
    expect(page.locator('#fill-admin')).to_be_visible()
    expect(name).to_have_value('user')
    expect(name).to_be_focused()
    assert abs(name.bounding_box()['y'] - y) < 1
    page.route('**/api/auth/login', lambda route: route.fulfill(status=401, json={'error': 'BAD_CREDENTIALS'}))
    page.click('#fill-admin')
    expect(page.locator('#fill-admin')).to_have_attribute('aria-pressed', 'true')
    page.click('#login-btn')
    expect(page.locator('#login-err')).to_contain_text('登录名或口令不正确')
    expect(page.locator('#password')).to_have_value('')
    expect(page.locator('#password')).to_be_focused()
    expect(page.locator('.demo-roles [aria-pressed=true]')).to_have_count(0)


def open_today(page):
    expect(page.locator('.rail [aria-current=page]')).to_have_text('成绩')
    page.locator('.rail a[href="#/student/today"]').click()
    expect(page.locator('.rail [aria-current=page]')).to_have_text('今日')
    expect(page).to_have_url(BASE + '/#/student/today')


def test_login_demo_and_password_controls(page):
    page.goto(BASE + '/#/login')
    page.click('#login-btn')
    expect(page.locator('#loginName')).to_be_focused()
    expect(page.get_by_role('alert')).to_contain_text('登录名不能为空')
    page.click('#fill-student')
    expect(page.locator('#fill-student')).to_have_attribute('aria-pressed', 'true')
    page.get_by_role('button', name='显示口令').click()
    expect(page.locator('#password')).to_have_attribute('type', 'text')
    page.get_by_role('button', name='隐藏口令').click()
    expect(page.locator('#password')).to_have_attribute('type', 'password')
    role = submit_login(page, lambda: page.locator('#password').press('Enter'))
    assert role == 'STUDENT'
    expect(page).to_have_url(BASE + '/#/student/grades')
    expect(page.locator('.results-list .river-art .river-boat')).to_be_visible()
    open_today(page)
    expect(page.locator('.daybook .river-art .river-boat')).to_be_visible()
    expect(page.locator('.daybook .weather')).to_have_count(0)


def test_login_keeps_submitted_identity_until_the_request_finishes(page):
    page.goto(BASE + '/#/login')
    page.click('#fill-teacher')
    held = []
    page.route('**/api/auth/login', lambda route: held.append(route), times=1)
    with page.expect_request('**/api/auth/login'):
        page.click('#login-btn')
    expect(page.locator('#fill-student')).to_be_disabled()
    expect(page.locator('#loginName')).not_to_be_editable()
    expect(page.locator('#password')).not_to_be_editable()
    held.pop().fulfill(status=503, json={'message': '请稍后重试'})
    expect(page.locator('#loginName')).to_be_editable()
    expect(page.locator('#password')).to_be_editable()
    page.click('#fill-student')
    expect(page.locator('#loginName')).to_have_value(STUDENT[0])


def test_today_keeps_day_selection_without_canvas(page):
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.add_init_script('HTMLCanvasElement.prototype.getContext = () => null')
    login(page, STUDENT)
    open_today(page)
    expect(page.locator('.landscape .weather.day .plane')).to_have_count(4)
    expect(page.locator('.landscape .river-art')).to_have_count(0)
    page.locator('[data-day="2"]').click()
    expect(page.locator('[data-day="2"]')).to_have_attribute('aria-pressed', 'true')
    assert not errors, errors


def test_light_switch_spreads_from_both_controls(page):
    page.emulate_media(reduced_motion='no-preference')
    login(page, STUDENT)
    page.click('.userbar')
    expect(page.locator('#session-list[data-state=ready]')).to_be_visible()
    # The old page must open up around the control, with a moving soft edge.
    def blend(selector, mode):
        result = page.evaluate(r"""async selector => {
            const start = performance.now();
            const button = document.querySelector(selector);
            const rect = (button.querySelector('span') || button).getBoundingClientRect();
            button.click();
            let first;
            while (performance.now() - start < 1800) {
                await new Promise(requestAnimationFrame);
                for (const a of document.getAnimations()) {
                    if (a.effect?.pseudoElement !== '::view-transition-old(root)') continue;
                    const style = getComputedStyle(document.documentElement, a.effect.pseudoElement);
                    const origin = style.maskImage.match(/radial-gradient\(circle.*? at ([\d.]+)px ([\d.]+)px/);
                    if (!origin || Math.abs(origin[1] - rect.x - rect.width/2) > 1 ||
                        Math.abs(origin[2] - rect.y - rect.height/2) > 1) return [style.maskImage];
                    const [inner, outer] = style.maskImage.match(/-?[\d.]+%/g).map(parseFloat);
                    if (!(inner > 0 && inner < outer && outer < 100)) continue;
                    first ??= outer;
                    if (outer > first) {
                        const colors = document.getAnimations().filter(t =>
                            t instanceof CSSTransition && /color|box-shadow/.test(t.transitionProperty));
                        return [a.effect.getTiming().duration, document.documentElement.dataset.light,
                                colors.length, style.opacity];
                    }
                }
            }
            return [0, document.documentElement.dataset.light];
        }""", selector)
        assert result[1:] == [mode, 0, '1'] and 450 <= result[0] <= 850, result
        expect(page.locator('html.blending-light')).to_have_count(0)
    blend('.shan-switch', 'night')
    page.click('.display-preferences')
    blend('[data-light-mode=day]', 'day')
    expect(page.locator('[data-light-mode=day]')).to_have_attribute('aria-pressed', 'true')
    page.click('#display-done')
    page.click('.campus-nav')
    expect(page.locator('.edu[data-area=home]')).to_be_visible()


def test_light_switch_reverses_without_a_second_sky_fade(page):
    page.emulate_media(reduced_motion='no-preference')
    login(page, TEACHER)
    sun = page.locator('#grade-board .river-sun')
    expect(sun).to_be_visible()
    # Slow just this animation so a real second click reliably lands halfway.
    page.locator('.shan-switch').press('Enter')
    page.wait_for_function("""() => {
        const a = document.getAnimations().find(a => a.effect?.pseudoElement === '::view-transition-old(root)');
        if (!a) return false;
        a.updatePlaybackRate(.1);
        a.currentTime = a.effect.getTiming().duration * .42;
        window.firstReveal = a;
        return true;
    }""", timeout=3000)
    box = page.locator('.shan-switch').bounding_box()
    page.mouse.click(box['x'] + box['width']/2, box['y'] + box['height']/2)
    page.wait_for_function('firstReveal.playbackRate < 0', timeout=1500)
    expect(page.locator('html.blending-light')).to_have_count(0)
    expect(page.locator('html')).to_have_attribute('data-light', 'day')
    # A reversed reveal must not leave the night sky fading over the day page.
    assert sun.evaluate("el => getComputedStyle(el, '::after').opacity") == '0'
    assert not page.evaluate("document.documentElement.style.getPropertyValue('--light-origin')")
    expect(page.locator('.shan-switch')).to_have_accessible_name('切换到月夜')
    assert page.evaluate("localStorage.getItem('folio.shan.light')") == 'day'


def test_account_light_switch_updates_paper_and_controls_in_one_frame(page):
    page.set_viewport_size({'width': 1156, 'height': 621})
    page.emulate_media(reduced_motion='reduce')
    for account in (STUDENT, TEACHER, ('admin01', '123456')):
        login(page, account)
        page.click('.userbar')
        expect(page.locator('#session-list[data-state=ready]')).to_be_visible()
        # Read computed styles in the click task. A delayed snapshot or an
        # inherited color transition would leave the old paper under new text.
        result = page.evaluate("""() => {
            const shell = document.querySelector('.shell');
            const paper = () => getComputedStyle(shell).backgroundColor;
            const day = paper();
            const toggle = document.querySelector('.shan-switch');
            return [1, 2, 3].map(() => {
                toggle.click();
                const colors = document.getAnimations().filter(a =>
                    a instanceof CSSTransition && /color|box-shadow/.test(a.transitionProperty)
                ).map(a => a.transitionProperty);
                return [paper() === day, document.documentElement.dataset.light,
                        toggle.getAttribute('aria-label'), colors];
            });
        }""")
        assert result == [
            [False, 'night', '切换到日景', []],
            [True, 'day', '切换到月夜', []],
            [False, 'night', '切换到日景', []],
        ]
        expect(page.locator('html.changing-light')).to_have_count(0)
        page.click('.display-preferences')
        assert page.evaluate("""() => {
            const paper = () => getComputedStyle(document.querySelector('.shell')).backgroundColor;
            const night = paper();
            let changes = 0;
            const count = () => changes++;
            document.addEventListener('shan:light', count);
            const states = ['night','day','night','day'].map(mode => {
                document.querySelector('[data-light-mode='+mode+']').click();
                return paper() === night;
            });
            document.removeEventListener('shan:light', count);
            return [states, changes, localStorage.getItem('folio.shan.light')];
        }""") == [[True, False, True, False], 3, 'day']
        expect(page.locator('html.changing-light')).to_have_count(0)
        expect(page.locator('[data-light-mode=day]')).to_have_attribute('aria-pressed', 'true')
        page.click('#display-done')
        page.click('[data-logout]')
        expect(page.locator('#loginName')).to_be_visible()


def test_board_starts_both_reads_before_roster_and_never_shows_a_stale_sheet(page):
    login(page, TEACHER)
    held = []
    page.route('**/crs_01/members', lambda route: held.append(route), times=1)
    page.evaluate("""() => {
        window.workspaceReads = [];
        const fetch = window.fetch;
        window.fetch = function(path, options) {
            if (String(path).includes('/courses/crs_01/')) workspaceReads.push(String(path));
            return fetch.call(this, path, options);
        };
        document.addEventListener('folio:route-start', () => {
            queueMicrotask(() => window.onDispatch = workspaceReads.slice());
        }, {once:true});
    }""")
    with page.expect_request('**/crs_01/members'):
        page.locator('#queue a[href*="grp_01b"]').click()
    reads = page.evaluate('onDispatch')
    assert any('/scoresheets/grp_01b?' in url for url in reads), reads
    assert any(url.endswith('/members') for url in reads), reads
    expect(page.locator('.body-inner > .sk-row').first).to_be_visible()
    expect(page.locator('.score-table, .course-flight')).to_have_count(0)
    page.go_back()
    expect(page.locator('#queue a[href*="grp_01b"]')).to_be_focused()
    page.locator('#queue a[href*="grp_01a"]').click()
    expect(page.locator('#group-select')).to_have_value('grp_01a')
    held[0].fulfill(status=503, json={'message':'过期请求'})
    expect(page.locator('#group-select')).to_have_value('grp_01a')
    expect(page.locator('#retry-ws')).to_have_count(0)


def test_large_teacher_lists_keep_totals_search_and_page_when_returning(page):
    def expand(route):
        data = route.fetch().json()
        key = 'groups' if 'groups' in data else 'items'
        data[key] = [dict(data[key][0], courseId=f'c{i:03}', groupId=f'g{i:03}',
                          name=f'课程{i:03}', courseName=f'课程{i:03}') for i in range(65)]
        route.fulfill(json=data)

    page.route('**/api/teacher/gradebook', expand)
    page.route('**/api/teacher/courses', expand)
    login(page, TEACHER)
    expect(page.locator('#board-count')).to_contain_text('65 / 65')
    expect(page.locator('#queue a')).to_have_count(30)
    page.click('.folio-pages [data-step="1"]')
    link = page.locator('#queue a').first
    expect(link).to_have_attribute('href', '#/teacher/courses/c030?group=g030')
    with page.expect_download() as download:
        page.click('#board-export')
    assert len(download.value.path().read_text(encoding='utf-8-sig').splitlines()) == 66
    link.click()
    expect(page.locator('#retry-ws')).to_be_visible()
    page.go_back()
    expect(page.locator('.folio-pages')).to_contain_text('第 2 / 3 页')
    expect(link).to_be_focused()
    page.fill('#board-search', '064')
    expect(page.locator('#queue a')).to_have_count(1)
    expect(link).to_contain_text('课程064')
    page.click('[data-nav="#/teacher/courses"]')
    expect(page.locator('.course-card')).to_have_count(18)
    page.click('.folio-pages [data-step="1"]')
    page.click('[data-catalog-view=list]')
    expect(page.locator('.course-list .row-link').first).to_have_text('课程018')
    page.fill('#catalog-search', '064')
    expect(page.locator('.course-list .row-link')).to_have_text('课程064')
    expect(page.locator('.folio-pages')).to_have_count(0)


def test_member_paging_search_and_first_class_link_survive_reload(page):
    def expand(route):
        data = route.fetch().json()
        data['groups'][0]['memberCount'] = 100
        data['members'] = [dict(data['members'][0], groupId=data['groups'][0]['groupId'],
                                studentId=f'id{i}', name=f'成员{i:03}') for i in range(100)]
        route.fulfill(json=dict(data, memberTotal=100))

    login(page, TEACHER)
    page.route('**/crs_01/members', expand, times=1)
    page.goto(BASE + '/#/teacher/courses/crs_01?view=members')
    expect(page.locator('[data-remove]')).to_have_count(50)
    page.click('.folio-pages [data-step="1"]')
    expect(page.locator('[data-remove]').first).to_have_attribute('data-remove', 'id50')
    page.fill('#member-search', '成员003')
    expect(page.locator('[data-remove]')).to_have_attribute('data-remove', 'id3')
    expect(page.locator('#member-count')).to_have_text('显示 1 / 100 人')
    page.click('.context-trigger')
    first = page.locator('[data-group]').first
    group = first.get_attribute('data-group')
    first.click()
    expect(page.locator('#group-select')).to_have_value(group)
    other = 'grp_01a' if group == 'grp_01b' else 'grp_01b'
    page.select_option('#group-select', other)
    expect(page.locator('.shell')).to_have_attribute('data-route', f'#/teacher/courses/crs_01?group={other}')
    page.reload()
    expect(page.locator('#group-select')).to_have_value(other)
    page.click('[data-tab=members]')
    page.reload()
    expect(page.locator('#member-search')).to_be_visible()
    page.click('[data-tab=scores]')
    expect(page.locator('#group-select')).to_have_value(other)
    page.goto(BASE + '/#/teacher/courses/crs_01?group=gone')
    expect(page.locator('#retry-sheet')).to_be_visible()
    expect(page.locator('.score-table')).to_have_count(0)
    page.click('.context-trigger')
    page.locator('[data-group]').first.click()
    expect(page.locator('#group-select')).to_have_value(group)


def test_pending_sheet_page_protects_edits_and_directory_hides_stale_rows(page):
    login(page, TEACHER)
    held = []
    sheet = '**/crs_01/scoresheets/grp_01b?*'

    def first(route):
        route.fulfill(json=dict(route.fetch().json(), total=55, pageSize=50))

    sheet_steps = route_steps(page, sheet)
    sheet_steps.append(first)
    page.locator('#queue a[href*="grp_01b"]').click()
    page.wait_for_selector('[data-sheet-page="2"]')
    assert not sheet_steps
    sheet_steps.append(held.append)
    with page.expect_request(sheet):
        page.click('[data-sheet-page="2"]')
    expect(page.locator('.score-input').first).to_be_disabled()
    expect(page.locator('#focus-entry')).to_be_disabled()
    expect(page.locator('#ws-save')).to_be_disabled()
    held.pop().fulfill(status=503, json={'message': '请重试'})
    page.click('#retry-sheet')
    expect(page.locator('.score-input').first).to_be_enabled()
    page.click('.rail [data-nav="#/teacher/classes"]')
    page.wait_for_selector('#stu-search')
    students = '**/api/classes/*/students?*'
    directory_steps = route_steps(page, students)
    directory_steps.append(held.append)
    with page.expect_request(students):
        page.locator('[data-class]:not(.active)').first.click()
    expect(page.locator('#add-student')).to_be_disabled()
    expect(page.locator('[data-transfer-student]')).to_have_count(0)
    held.pop().continue_()
    expect(page.locator('#add-student')).to_be_enabled()
    assert not sheet_steps and not directory_steps


def test_reader_rapid_turns_apply_each_click_and_key(page):
    login(page, STUDENT)
    page.click('.rail a[href="#/student/courses"]')
    page.click('#open-volume')
    counter = page.locator('.book-reader .turn span')
    expect(counter).to_have_text('1 / 4')
    page.locator('.book-reader .next').dblclick()
    expect(counter).to_have_text('3 / 4')
    for key in ['ArrowLeft', 'ArrowLeft', 'ArrowLeft', 'ArrowRight']:
        page.keyboard.press(key)
    expect(counter).to_have_text('1 / 4')
    expect(page.locator('.book-reader .flip')).to_have_count(0)
    page.locator('.book-reader .next').click()
    expect(counter).to_have_text('2 / 4')
    page.get_by_role('link', name='课程详情', exact=True).click()
    page.get_by_role('link', name='返回我的课程').click()
    expect(page.locator('[data-choose][aria-pressed=true]')).to_contain_text('Web 前端基础')
    expect(page.locator('#featured-book')).to_contain_text('Web 前端基础')
    page.click('#open-volume')
    expect(counter).to_have_text('2 / 4')


def test_student_service_and_filtered_grade_return_paths(page):
    login(page, STUDENT)
    page.locator('.rail a[href="#/campus/home"]').click()
    page.click('.svc-search')
    page.locator('.command-option', has_text='数据库应用').click()
    page.get_by_role('link', name='返回校园服务').click()
    expect(page.locator('.svc-search')).to_be_visible()
    page.locator('.rail a[href="#/student/grades"]').click()
    page.select_option('#student-status', 'PUBLISHED')
    for target in ('个人成绩单', '学期成长档案'):
        expect(page).to_have_url(BASE + '/#/student/grades?status=PUBLISHED')
        page.get_by_role('link', name=target, exact=True).click()
        page.get_by_role('link', name='返回我的成绩').click()
        expect(page.locator('#student-status')).to_have_value('PUBLISHED')
        expect(page.locator('.student-courses tbody tr')).to_have_count(2)


def test_board_resume_scoped_and_keyboard_capture(page):
    login(page, TEACHER)
    page.select_option('#board-course', 'crs_01')
    resume = page.locator('#resume-sheet')
    assert resume.get_attribute('href') == page.locator('#queue a').first.get_attribute('href')
    resume.click()
    page.click('#next-unfilled')
    field = page.locator('input.score-input:focus')
    expect(field).to_have_value('')
    first = field.get_attribute('data-student')
    field.fill('86')
    expect(page.locator('#draft-indicator')).to_contain_text('1 项未暂存')
    expect(field.locator('xpath=ancestor::tr')).to_contain_text('未暂存')
    field.press('Enter')
    assert page.locator('.score-input:focus').get_attribute('data-student') != first
    page.locator('.score-input:focus').press('Shift+Enter')
    expect(page.locator(f'[data-student="{first}"]')).to_be_focused()
    page.click('#toggle-analysis')
    page.fill('#score-search', '张伟')
    field = page.locator(f'[data-student="{first}"]')
    field.focus()
    field.press('Control+s')
    expect(page.locator('#draft-indicator')).to_contain_text('已暂存')
    expect(page.locator('tr.just-saved')).to_have_count(1)
    expect(field).to_be_focused()
    expect(page.locator('#score-search')).to_have_value('张伟')
    expect(page.locator('#sheet-analysis')).to_be_visible()
    expect(page.locator('#next-unfilled')).to_be_disabled()


def test_staff_service_permissions_and_attendance_shortcut(page):
    page.emulate_media(reduced_motion='reduce')
    common = {'home', 'notices', 'alerts', 'timetable', 'exams', 'enroll',
              'attendance', 'reviews', 'attempts', 'requests'}
    for account, extra in [(TEACHER, {'weights'}), (('admin01', '123456'),
                            {'staff', 'directory', 'terms', 'handoff', 'transcript'})]:
        login(page, account)
        if account == TEACHER:
            page.locator('.campus-nav').click()
        toggle = page.locator('.service-toggle')
        toggle.click()
        links = page.locator('#staff-services a')
        paths = links.evaluate_all("a => a.map(link => link.hash)")
        assert sorted(paths) == sorted('#/campus/' + tab for tab in common | extra)
        page.locator('#staff-services a[href="#/campus/timetable"]').press('Enter')
        row = page.locator('[data-list] tbody tr').filter(has_text='JavaWeb 应用开发')
        lesson = row.locator('a[href*="/attendance?session="]')
        expect(lesson).to_have_attribute('href', '#/campus/attendance?session=class_01')
        lesson.click()
        expect(page.locator('.sc-select select')).to_have_value('class_01')
        toggle.click()
        expect(page.locator('#staff-services [aria-current]')).to_have_text('考勤与请假')
        page.keyboard.press('Escape')
        expect(toggle).to_be_focused()
        page.locator('[data-logout]').click()
        expect(page.locator('#loginName')).to_be_visible()


def test_teacher_header_and_empty_course_identify_the_bulk_target(page):
    login(page, TEACHER)
    expect(page.get_by_role('button', name='教学概览', exact=True)).to_be_visible()
    page.goto(BASE + '/#/teacher/courses/crs_04')
    title = page.locator('.page-intro h1')
    expect(title).to_be_visible()
    expect(title).to_have_text('Python 程序设计')
    expect(page.locator('.page-intro p')).to_contain_text('PY-101')
    page.click('#bulk-empty')
    dialog = page.get_by_role('dialog', name='按班批量加入')
    expect(dialog).to_contain_text('Python 程序设计 · PY-101')
    dialog.locator('#b-cancel').click()
    expect(page.locator('#bulk-empty')).to_be_focused()
    page.click('[data-tab=members]')
    expect(page.locator('[data-tab=members]')).to_have_attribute('aria-pressed', 'true')
    expect(page.locator('#bulk-empty')).to_be_visible()
    page.click('[data-tab=overview]')
    expect(page.locator('#course-overview')).to_be_visible()


def test_teacher_audit_back_and_reset(page):
    login(page, TEACHER)
    page.goto(BASE + '/#/teacher/audit')
    page.fill('#audit-search', '验收无匹配')
    page.get_by_role('button', name='应用筛选').click()
    expect(page.locator('.audit-empty')).to_contain_text('没有符合筛选的记录')
    page.get_by_role('button', name='教学概览', exact=True).click()
    expect(page.locator('#board-course')).to_be_visible()
    page.go_back()
    expect(page.locator('#audit-search')).to_have_value('验收无匹配')
    expect(page.locator('.audit-empty')).to_contain_text('没有符合筛选的记录')
    page.click('#audit-reset')
    expect(page.locator('#audit-search')).to_have_value('')


def test_course_shortcut_starts_cover_transition_before_menu_closes(page):
    page.emulate_media(reduced_motion='no-preference')
    login(page, TEACHER)
    page.get_by_role('button', name='我的课程', exact=True).click()
    expect(page.locator('#catalog-results')).to_be_visible()
    page.get_by_role('button', name='课程速查').click()
    link = page.locator('[data-course-shortcut]').first
    destination = link.get_attribute('href')
    page.evaluate('''() => {
        document.addEventListener('click', () => {
            window.hasFlight = Boolean(document.querySelector('.course-flight'));
        }, {once:true});
    }''')
    link.click()
    expect(page).to_have_url(BASE + '/' + destination)
    assert page.evaluate('window.hasFlight')
    expect(page.locator('.bound-heading')).to_be_visible()
    expect(page.locator('dialog.staff-popup')).to_have_count(0)


def test_mobile_navigation_focus_and_width(page):
    page.set_viewport_size({'width': 360, 'height': 780})
    login(page, TEACHER)
    rail = page.locator('.rail').bounding_box()
    assert rail['y'] >= 680 and rail['width'] >= 350
    toggle = page.get_by_role('button', name='本页目录')
    toggle.click()
    expect(page.locator('#app-sidebar')).to_be_visible()
    page.keyboard.press('Escape')
    expect(toggle).to_be_focused()
    page.locator('.rail [data-nav="#/teacher/classes"]').click()
    expect(page.locator('#stu-search')).to_be_visible()
    toggle = page.get_by_role('button', name='切换班级')
    toggle.click()
    page.click('#new-class-side')
    expect(page.get_by_role('dialog', name='新建班级')).to_be_visible()
    page.keyboard.press('Escape')
    expect(page.get_by_role('dialog')).to_have_count(0)
    expect(toggle).to_be_focused()
    assert page.evaluate('document.documentElement.scrollWidth === innerWidth')


def test_dirty_navigation_and_cancelled_publication(page):
    login(page, TEACHER)
    page.goto(BASE + '/#/teacher/courses/crs_01?group=grp_01b')
    field = page.locator('input.score-input').first
    before = field.input_value()
    field.fill('73.5')
    page.locator('.rail [data-nav="#/teacher/dashboard"]').click()
    page.click('.decision-dialog [value=cancel]')
    # The old DOM already satisfies the field assertions before hashchange runs.
    # Wait for the dismissed guard to restore the URL before checking the draft.
    expect(page).to_have_url(BASE + '/#/teacher/courses/crs_01?group=grp_01b')
    expect(page.locator('#draft-indicator')).to_contain_text('未暂存')
    expect(field).to_have_value('73.5')
    # The initial site entry can have no hash, even though it renders the login view.
    page.evaluate("location.hash = ''")
    page.click('.decision-dialog [value=cancel]')
    expect(page).to_have_url(BASE + '/#/teacher/courses/crs_01?group=grp_01b')
    expect(field).to_have_value('73.5')
    # Back from the discard prompt already returns to this exact editor.
    page.locator('.rail [data-nav="#/teacher/dashboard"]').click()
    expect(page.locator('.decision-dialog[open]')).to_be_visible()
    page.go_back()
    expect(page).to_have_url(BASE + '/#/teacher/courses/crs_01?group=grp_01b')
    expect(page.locator('.decision-dialog[open]')).to_have_count(0)
    expect(field).to_have_value('73.5')
    field.fill(before)
    requests = []
    page.on('request', lambda r: requests.append(r.url) if r.url.split('?', 1)[0].endswith('/confirm') else None)
    page.click('#ws-confirm')
    dialog = page.get_by_role('dialog', name='公布本班成绩？')
    expect(dialog).to_contain_text('2026计算机应用2班')
    expect(dialog).to_contain_text('4 名')
    page.get_by_role('button', name='返回检查').click()
    expect(dialog).to_have_count(0)
    expect(page.locator('#ws-confirm')).to_be_focused()
    assert not requests


def test_cancelled_leave_after_slow_save_keeps_editor_usable(page):
    login(page, TEACHER)
    url = BASE + '/#/teacher/courses/crs_01?group=grp_01b'
    page.goto(url)
    held = []
    field = page.locator('input.score-input').first
    field.fill('72.5')
    path = '**/crs_01/scoresheets/grp_01b'
    page.fill('#score-search', '不匹配的学号')
    expect(page.locator('#score-reset')).to_be_visible()
    writes = route_steps(page, path)
    writes.append(held.append)
    with page.expect_request(path):
        page.click('#ws-save')
    expect(page.locator('#score-reset')).to_be_disabled()
    expect(page.locator('#ws-save')).to_be_disabled()
    page.locator('.rail [data-nav="#/teacher/dashboard"]').click()
    cancel = page.locator('.decision-dialog [value=cancel]')
    expect(cancel).to_be_visible()
    held.pop().fulfill(status=503, json={'message': '暂存失败'})
    expect(page.locator('#ws-msg')).to_contain_text('核实暂存结果')
    cancel.click()
    expect(page).to_have_url(url)
    page.click('#score-reset')
    expect(field).to_have_value('72.5')
    expect(field).to_be_editable()
    expect(page.locator('#ws-save')).to_be_enabled()

    # A cancelled route can outlive an ambiguous PUT. Reconcile before a second write.
    page.click('#check-draft')
    expect(page.locator('#ws-msg')).to_contain_text('尚未保存')
    expect(field).to_have_value('72.5')
    # A PUT receipt alone must not attach a fresh version to the old rows.
    version = page.evaluate('ws.sheet.version')
    read_back = path + '?*'
    writes.append(lambda route: route.fulfill(json={'version': version + 1}))
    reads = route_steps(page, read_back)
    reads.append(held.append)
    with page.expect_request(read_back):
        page.click('#ws-save')
    page.locator('.rail [data-nav="#/teacher/dashboard"]').click()
    expect(cancel).to_be_visible()
    held.pop().continue_()
    expect(page.locator('#ws-msg')).to_contain_text('核实暂存结果')
    cancel.click()
    expect(page).to_have_url(url)
    expect(field).to_have_value('72.5')
    assert not writes and not reads
    page.click('#check-draft')
    expect(page.locator('#ws-msg')).to_contain_text('尚未保存')
    expect(field).to_have_value('72.5')
    writes.append(lambda route: route.fulfill(status=503, json={'message': '测试终止写入'}))
    with page.expect_request(path) as retry:
        page.click('#ws-save')
    assert retry.value.post_data_json['version'] == version
    expect(page.locator('#ws-msg')).to_contain_text('暂存失败')
    assert not writes


def test_class_filter_survives_typing_and_resize(page):
    page.set_viewport_size({'width': 390, 'height': 844})
    login(page, TEACHER)
    page.locator('.rail [data-nav="#/teacher/classes"]').click()
    expect(page.locator('#stu-search')).to_be_visible()
    page.get_by_role('button', name='切换班级').click()
    field = page.get_by_role('searchbox', name='搜索班级')
    field.fill('不存在的班名')
    expect(field).to_be_focused()
    expect(page.get_by_text('没有匹配的班级')).to_be_visible()
    field.fill('计算机应用2班')
    expect(page.locator('[data-class]:visible')).to_have_count(1)
    page.set_viewport_size({'width': 1000, 'height': 800})
    expect(page.get_by_role('dialog')).to_have_count(0)
    assert not page.locator('main').evaluate('e => e.inert')
    page.locator('[data-class]:visible').click()
    expect(page.locator('.topbar .title')).to_contain_text('2班')
    page.locator('#class-search').fill('')
    assert page.locator('[data-class]:visible').count() > 1


def test_locked_table_and_transcript_fit_narrow_screens(page):
    widths = (320, 390, 768)
    login(page, TEACHER)
    page.goto(BASE + '/#/teacher/courses/crs_03?group=grp_03a')
    expect(page.locator('[data-note]').first).to_be_visible()
    for width in widths:
        page.set_viewport_size({'width': width, 'height': 844})
        assert page.locator('.sheet-panel').evaluate('e => e.scrollWidth <= e.clientWidth + 1'), width
        if width <= 390:
            first = page.locator('tr[data-row]').first
            expect(first.locator('td.mono')).to_be_hidden()
            first.locator('.expand-score').click()
            expect(first.locator('td.mono')).to_be_visible()
            expect(first.locator('[data-note]')).to_be_visible()
            first.locator('.expand-score').click()
    page.locator('#personal-tools').click()
    page.locator('[data-logout]').click()
    login(page, STUDENT)
    page.locator('.rail a[href="#/student/grades"]').click()
    page.get_by_role('link', name='个人成绩单').click()
    scores = page.locator('#transcript .score-num')
    expect(scores.first).to_be_visible()
    for width in widths:
        page.set_viewport_size({'width': width, 'height': 844})
        assert scores.evaluate_all('''cells => cells.every(cell => {
            const range = document.createRange();
            range.selectNodeContents(cell);
            return range.getClientRects().length === 1 && cell.scrollWidth <= cell.clientWidth + 1;
        })'''), width


def test_daybook_dates_letter_and_attendance_use_current_student(page):
    # Fix the browser clock, not the server. Both course IDs and sessions are real fixture rows.
    page.clock.set_fixed_time("2026-12-14T08:00:00")
    page.set_viewport_size({'width': 390, 'height': 844})
    login(page, STUDENT)
    open_today(page)
    days = page.locator('[data-day]')
    expect(days).to_have_count(7)
    expect(page.locator('.lead h1')).to_have_text('JavaWeb 应用开发')
    expect(page.locator('.when')).to_contain_text('明德楼 302')
    days.first.press('End')
    expect(days.last).to_have_attribute('aria-pressed', 'true')
    expect(page.locator('.lead')).to_contain_text('当天没有安排')
    days.last.press('ArrowRight')
    days.first.press('ArrowRight')
    expect(days.nth(1)).to_be_focused()
    expect(page.locator('.lead h1')).to_have_text('Web 前端基础')
    expect(page.locator('.heroactions a')).to_have_attribute('href', '#/campus/attendance?session=class_02')
    page.click('.heroactions button')
    expect(page.locator('.book-reader .leaf.left')).to_contain_text('Web 前端基础')
    page.keyboard.press('Escape')
    page.click('#personal-tools')
    page.click('.scholar .shan-switch')
    page.keyboard.press('Escape')
    expect(page.locator('html')).to_have_attribute('data-light', 'night')
    expect(page.locator('#revealed')).to_be_hidden()
    page.click('#marksNote')
    expect(page.locator('#revealed')).to_contain_text('42.0')
    # Headless tabs can all stay visible. Exercise the browser visibility handler explicitly.
    page.evaluate('''() => {
        Object.defineProperty(document,'hidden',{configurable:true,value:true});
        document.dispatchEvent(new Event('visibilitychange'));
        delete document.hidden;
        document.dispatchEvent(new Event('visibilitychange'));
    }''')
    expect(page.locator('#marksNote')).to_have_attribute('aria-expanded','false')
    expect(page.locator('#revealed')).to_be_hidden()
    page.click('#marksNote')
    page.click('#revealedNote a[href*="reviews"]')
    expect(page.locator('.rs-record[open] summary')).to_contain_text('DB-201')
    page.go_back()
    expect(page.locator('#marksNote')).to_have_attribute('aria-expanded','false')
    expect(days.nth(1)).to_have_attribute('aria-pressed', 'true')
    expect(page.locator('html')).to_have_attribute('data-light', 'night')
    page.click('.heroactions a')
    expect(page.locator('.sc-select select')).to_have_value('class_02')
    expect(page.locator('.rail [aria-current=page]')).to_have_text('服务')
    page.goto(BASE + '/#/campus/attendance?session=missing')
    expect(page.locator('.sc-view')).to_contain_text('该课次已调整')
    expect(page.locator('[data-roster]')).to_have_count(0)


def test_daybook_failures_are_independent_and_retryable(page):
    overview = route_steps(page, '**/api/campus/overview')
    courses = route_steps(page, '**/api/student/courses')
    overview.append(lambda route: route.abort())
    login(page, STUDENT)
    open_today(page)
    expect(page.locator('#retry-day')).to_be_visible()
    expect(page.locator('#marksNote')).to_be_visible()
    page.click('#marksNote')
    page.click('#retry-day')
    expect(page.locator('#sail')).to_be_visible()
    expect(page.locator('#revealed')).to_be_visible()
    assert not overview
    courses.append(lambda route: route.abort())
    page.reload()
    expect(page.locator('#sail')).to_be_visible()
    page.locator('[data-day="4"]').click()
    page.click('#retry-letter')
    assert not courses
    expect(page.locator('[data-day="4"]')).to_have_attribute('aria-pressed','true')
    expect(page.locator('#marksNote')).to_be_visible()
    expect(page.locator('[data-day][aria-pressed=true]')).to_have_count(1)


@pytest.mark.parametrize('width,height,count', [(320, 568, 0), (1280, 720, 0), (320, 920, 4), (1280, 920, 4)])
@pytest.mark.parametrize('retry', [False, True], ids=['initial', 'retry'])
def test_late_calendar_keeps_grade_retry_in_view(page, width, height, count, retry):
    page.set_viewport_size({'width': width, 'height': height})
    page.emulate_media(reduced_motion='reduce')
    page.clock.set_fixed_time("2026-12-14T08:00:00")
    login(page, STUDENT)
    expect(page.locator('.results-list .student-courses')).to_be_visible()
    overview = '**/api/campus/overview'
    courses = '**/api/student/courses'
    delayed = []

    def visit():
        delayed.append(hold_request(page, lambda: open_today(page), overview))

    grades = hold_request(page, visit, courses)
    calendar = delayed[0]
    if retry:
        calendar.abort()
        expect(page.locator('#retry-day')).to_be_visible()
        calendar = hold_request(page, lambda: page.locator('#retry-day').press('Enter'), overview)
        expect(page.locator('#retry-day')).to_be_disabled()
    grades.abort()
    expect(page.locator('.notation h4')).to_be_focused()
    page.keyboard.press('Tab')
    button = page.locator('#retry-letter')
    expect(button).to_be_focused()
    expect(button).to_be_in_viewport(ratio=0.99)
    sessions = [
        {'session_id': f's{i}', 'course_id': f'c{i}', 'session_date': '2026-12-15',
         'course_name': f'示例课程 {i}', 'room': 'A101', 'kind': 'CLASS',
         'starts_at': f'{8 + 2*i:02}:00', 'ends_at': f'{9 + 2*i:02}:00'}
        for i in range(count)
    ]
    calendar.fulfill(json={'unread': 0, 'sessions': sessions})
    expect(page.locator('[data-day]')).to_have_count(7)
    # The first appointment appears in the lead when the day itself is empty.
    appointments = page.locator('.daybook .next-session, .daybook .agenda-row')
    expect(appointments).to_have_count(count)
    for i in range(count):
        expect(appointments.nth(i)).to_contain_text(f'示例课程 {i}')
    # Read the geometry before any interaction that could scroll the target into view.
    state = button.evaluate("""async el => {
        await new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)));
        const b = el.getBoundingClientRect(), body = el.closest('.body').getBoundingClientRect();
        return {focus: el.matches(':focus-visible'), top: b.top, bottom: b.bottom,
                min: body.top, max: body.bottom,
                hit: el.contains(document.elementFromPoint(b.x + b.width/2, b.y + b.height/2))};
    }""")
    assert state['focus'] and state['hit'] and state['min'] <= state['top'] + .5 \
        and state['bottom'] <= state['max'] + .5, state
    route_steps(page, courses).append(lambda route: route.abort())
    page.keyboard.press('Enter')
    expect(page.locator('.notation h4')).to_be_focused()
    page.keyboard.press('Tab')
    expect(button).to_be_focused()
    page.keyboard.press('Enter')
    expect(page.locator('#marksNote')).to_be_focused()


@pytest.mark.parametrize("width,height", [(320, 568), (1280, 720)])
def test_calendar_repeated_retry_follows_new_control_only_when_still_active(page, width, height):
    page.set_viewport_size({"width": width, "height": height})
    page.emulate_media(reduced_motion='reduce')
    login(page, STUDENT)
    expect(page.locator('.results-list .student-courses')).to_be_visible()
    pattern = '**/api/campus/overview'
    route_steps(page, pattern).append(lambda route: route.abort())
    open_today(page)
    retry = page.locator('#retry-day')
    expect(retry).to_be_enabled()
    delayed = hold_request(page, lambda: retry.press('Enter'), pattern)
    expect(retry).to_be_disabled()
    delayed.abort()
    expect(retry).to_be_enabled()
    expect(retry).to_be_focused()
    expect(retry).to_be_in_viewport(ratio=1)
    page.keyboard.press('Enter')
    active = page.locator('[data-day][aria-pressed=true]')
    expect(active).to_be_focused()
    expect(active).to_be_in_viewport(ratio=1)
    page.keyboard.press('ArrowRight')
    expect(page.locator('[data-day="1"]')).to_be_focused()


def test_calendar_retry_leaves_keyboard_navigation_alone(page):
    login(page, STUDENT)
    expect(page.locator('.results-list .student-courses')).to_be_visible()
    overview = '**/api/campus/overview'
    route_steps(page, overview).append(lambda route: route.abort())
    route_steps(page, '**/api/student/courses').append(lambda route: route.abort())
    open_today(page)
    expect(page.locator('#retry-letter')).to_be_visible()
    calendar = hold_request(page, lambda: page.locator('#retry-day').press('Enter'), overview)
    link = page.locator('.rail a[href="#/student/courses"]')
    link.focus()
    calendar.fulfill(json={'unread': 0, 'sessions': []})
    expect(page.locator('[data-day]')).to_have_count(7)
    expect(link).to_be_focused()
    page.keyboard.press('Enter')
    expect(page).to_have_url(BASE + '/#/student/courses')


def test_student_catalog_resizes_and_keeps_one_readable_cover(page):
    page.emulate_media(reduced_motion='reduce')
    login(page, STUDENT)
    open_today(page)
    expect(page.locator('#marksNote')).to_be_visible()
    page.click('.rail a[href="#/student/courses"]')
    expect(page.locator('.volume-cover')).to_have_count(1)

    def courses(route):
        response = route.fetch()
        payload = response.json()
        items = payload['items']
        expanded = [dict(items[i % len(items)], courseId=f'course-{i}', code=f'TEST-{i:02}',
                         name=f'跨学科人工智能与计算机辅助设计综合工程实践（双语实验班）第{i+1}卷')
                    for i in range(size)]
        route.fulfill(response=response, json={**payload, 'items': expanded, 'total': len(expanded)})

    page.route('**/api/student/courses', courses)
    for size, width in [(1, 320), (4, 390), (8, 768), (20, 1280), (20, 320)]:
        page.set_viewport_size({'width': width, 'height': 820})
        page.click('#refresh-grades')
        names = page.locator('.student-courses [data-choose]')
        expect(names).to_have_count(size)
        expect(names.last).to_be_visible()
        expect(page.locator('.volume-cover')).to_have_count(1)
        if names.last.get_attribute('aria-pressed') != 'true':
            names.last.click()
        expect(page.locator('.volume-cover')).to_contain_text(f'TEST-{size-1:02}')
        assert page.locator('.body,.study-index,.study-filters,.volume-cover').evaluate_all(
            "nodes => nodes.every(el => el.scrollWidth <= el.clientWidth + 2)"
        ), (width, size)
    last = page.locator('.student-courses .row-link').last
    last.scroll_into_view_if_needed()
    top = page.locator('.body').evaluate('el => el.scrollTop')
    assert top > 0
    last.click()
    expect(page.locator('#student-course-detail')).to_be_visible()
    page.click('.back-link')
    expect(last).to_be_focused()
    assert abs(top - page.locator('.body').evaluate('el => el.scrollTop')) <= 2
    names.last.press('ArrowDown')
    expect(names.first).to_be_focused()
    expect(page.locator('.volume-cover')).to_contain_text('TEST-00')


def test_daybook_rapid_dates_and_sky_drag_do_not_reset_the_selection(page):
    page.emulate_media(reduced_motion='no-preference')
    login(page, STUDENT)
    open_today(page)
    expect(page.locator('#sail')).to_be_visible()
    for n in [1, 6, 3]:
        page.locator(f'[data-day="{n}"]').click()
    box = page.locator('.plate').bounding_box()
    x, y = box['x'] + box['width'] * .9, box['y'] + box['height'] * .45
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x - 180, y, steps=5)
    expect(page.locator('.landscape.scrub')).to_have_count(1)
    page.mouse.up()
    expect(page.locator('html')).to_have_attribute('data-light', 'night')
    expect(page.locator('[data-day="3"]')).to_have_attribute('aria-pressed', 'true')
    expect(page.locator('.landscape.scrub')).to_have_count(0)
    page.emulate_media(reduced_motion='reduce')
    expect(page.locator('html')).to_have_attribute('data-motion', 'paused')
    page.locator('[data-day="1"]').click()
    assert not page.locator('.daybook').evaluate('el => el.getAnimations({subtree:true}).length')
    page.click('.scholar .shan-switch')
    expect(page.locator('html')).to_have_attribute('data-light', 'day')
    expect(page.locator('[data-day="1"]')).to_have_attribute('aria-pressed', 'true')
