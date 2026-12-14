"""学序工作区交互验收。在独立的 H2 或 MySQL 实例上运行。"""
from playwright.sync_api import expect

from e2e_test import BASE, STUDENT, TEACHER, browser, login, page  # noqa: F401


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
    # 分开核验回车提交、身份读取和页面渲染，便于区分冷启动与页面故障。
    with page.expect_response('**/api/me') as identity:
        with page.expect_response('**/api/auth/login') as signin:
            page.locator('#password').press('Enter')
        assert signin.value.request.method == 'POST' and signin.value.status == 200
    assert identity.value.status == 200 and identity.value.json()['role'] == 'STUDENT'
    expect(page.locator('.topbar .title')).to_have_text('我的课程与成绩')
    expect(page).to_have_url(BASE + '/#/student/grades')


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
    page.click('#ws-save')
    expect(page.locator('#draft-indicator')).to_contain_text('已暂存')
    expect(page.locator('#next-unfilled')).to_be_disabled()


def test_mobile_navigation_focus_and_width(page):
    page.set_viewport_size({'width': 360, 'height': 780})
    login(page, TEACHER)
    rail = page.locator('.rail').bounding_box()
    assert rail['y'] >= 680 and rail['width'] >= 350
    toggle = page.get_by_role('button', name='展开侧栏')
    toggle.click()
    expect(page.locator('#app-sidebar')).to_be_visible()
    page.keyboard.press('Escape')
    expect(toggle).to_be_focused()
    page.locator('.rail [data-nav="#/teacher/classes"]').click()
    expect(page.locator('#stu-search')).to_be_visible()
    page.get_by_role('button', name='展开侧栏').click()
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


def test_class_filter_survives_typing_and_resize(page):
    page.set_viewport_size({'width': 390, 'height': 844})
    login(page, TEACHER)
    page.locator('.rail [data-nav="#/teacher/classes"]').click()
    expect(page.locator('#stu-search')).to_be_visible()
    page.get_by_role('button', name='展开侧栏').click()
    field = page.get_by_role('textbox', name='搜索班级')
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
    page.locator('[data-logout]').click()
    login(page, STUDENT)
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
