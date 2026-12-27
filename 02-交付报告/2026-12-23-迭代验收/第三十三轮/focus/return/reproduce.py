"""Reproduce unrelated focus restoration after navigating away from a delayed detail return."""
import sys
sys.modules['_wmi']=None
sys.path.insert(0,"tools")
from enterprise_ui_test import STUDENT,login
from playwright.sync_api import sync_playwright,expect

link='.student-courses .row-link:visible'
def nav(p,where):
    return p.locator(f'.rail a[href="#/student/{where}"]')
with sync_playwright() as api:
    b=api.chromium.launch(channel='msedge')
    base=sys.argv[1]
    for width in [1280,320]:
        page=b.new_page(viewport={'width':width,'height':920})
        page.set_default_timeout(8500)
        page.goto(base+'/#/login')
        login(page,STUDENT)
        expect(page.locator('.study-title h1')).to_have_text('我的成绩')
        nav(page,'courses').click()
        page.locator('#student-course-search').fill('DB-201')
        item=page.locator(link)
        expect(item).to_have_count(1)
        item.click()
        expect(page.locator('#detail-score')).to_have_text('42.0')
        held=[]
        path=base+'/api/student/courses'
        page.route(path,lambda route:held.append(route))
        with page.expect_request(path):
            page.go_back()
        for i in range(40):
            if held:break
            page.wait_for_timeout(40)
        assert len(held)==1
        target=nav(page,'today')
        for i in range(26):
            if target.evaluate('e=>e===document.activeElement'):break
            page.keyboard.press('Tab')
        expect(target).to_be_focused()
        held.pop().continue_()
        page.unroute(path)
        expect(item).to_have_count(1)
        expect(target).to_be_focused()
        nav(page,'grades').click()
        expect(page.locator('.study-title h1')).to_have_text('我的成绩')
        nav(page,'courses').click()
        expect(item).to_have_count(1)
        expect(page.locator('#student-course-search')).to_have_value('DB-201')
        page.wait_for_timeout(500)
        print('width',width,'delayed_return_nav_preserved',True,'later_row_focus',item.evaluate('e=>e===document.activeElement'))
        page.close()
    b.close()
