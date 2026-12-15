"""从独立 H2 种子生成答辩用截图和 A4 PDF；不连接既有服务。先 mvn package。"""
import os
from playwright.sync_api import expect, sync_playwright
from local_test_server import BACKEND, test_server

OUTPUT = BACKEND.parent / '02-交付报告' / '期末演示截图'


def capture():
    OUTPUT.mkdir(exist_ok=True)
    with test_server(verification_fixture=True) as base, sync_playwright() as pw:
        browser = pw.chromium.launch(channel=os.environ.get('SMS_BROWSER_CHANNEL', 'msedge'))
        ctx = browser.new_context(viewport={'width': 1440, 'height': 900}, locale='zh-CN')
        page = ctx.new_page()
        page.set_default_timeout(10000)

        def shot(name):
            page.evaluate('document.fonts.ready')
            page.screenshot(path=OUTPUT / (name + '.png'), animations='disabled')

        page.goto(base + '/#/login')
        expect(page.get_by_role('heading', name='登录工作区')).to_be_visible()
        page.locator('.campus-plate').evaluate('img => img.decode()')
        shot('00-login')
        page.click('#fill-teacher')
        page.click('#login-btn')
        expect(page.locator('#metric-recorded')).to_have_text('12 / 15')
        shot('01-teacher-board')
        page.locator('#queue a[href$="group=grp_01a"]').click()
        expect(page.get_by_label('张伟的成绩')).to_have_value('')
        shot('02-course-workspace')
        page.goto(base + '/#/teacher/courses')
        expect(page.locator('#catalog-results')).to_be_visible()
        shot('05-course-catalog')
        page.goto(base + '/#/teacher/courses/crs_01?view=overview')
        expect(page.locator('#course-overview')).to_be_visible()
        shot('06-course-overview')
        page.goto(base + '/#/teacher/courses/crs_01?group=grp_01a')
        page.click('#paste-scores')
        page.fill('#paste-data', '学号\t成绩\n2026010101\t78\n2026010103\t86')
        page.click('#paste-review')
        expect(page.locator('#paste-save')).to_be_enabled()
        expect(page.locator('#paste-preview')).to_contain_text('2 项变更')
        shot('07-paste-preview')
        page.click('#paste-cancel')
        page.click('[data-logout]')
        page.click('#fill-student')
        page.click('#login-btn')
        page.locator('.rail a[href="#/student/grades"]').click()
        page.get_by_role('link', name='个人成绩单').click()
        report = page.locator('#transcript')
        expect(report).to_contain_text('主键和外键')
        shot('03-transcript')
        page.pdf(path=OUTPUT / 'transcript-a4.pdf', prefer_css_page_size=True, print_background=True)
        page.get_by_role('link', name='返回我的成绩', exact=False).click()
        page.set_viewport_size({'width': 390, 'height': 844})
        expect(page.locator('.rail [aria-current=page]')).to_have_text('成绩')
        expect(page.get_by_role('row').filter(has_text='JavaWeb 应用开发')).to_contain_text('未公布')
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        shot('04-mobile-student')
        page.set_viewport_size({'width': 1440, 'height': 900})
        page.goto(base + '/#/student/courses/crs_03')
        expect(page.locator('#detail-score')).to_have_text('42.0')
        shot('08-student-course-detail')
        page.goto(base + '/#/student/courses/crs_01')
        expect(page.locator('#student-course-detail')).to_contain_text('成绩尚未公布')
        shot('09-unpublished-course-detail')
        ctx.close()
        browser.close()


if __name__ == '__main__':
    capture()
    print(OUTPUT)
