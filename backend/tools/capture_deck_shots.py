"""抓 6 张项目界面图，供演示文稿内嵌（1440×900，与设计稿基准一致）。

用法（服务需在 8080 运行，使用 tools/demo.py 启动的独立教学实例）：
    python capture_deck_shots.py
输出：C:/Users/xsgbbbx/Desktop/javaweb/学生管理系统/03-分析与审计/deck-assets/*.png
"""
import os
from playwright.sync_api import sync_playwright, expect

BASE = os.environ.get("SMS_BASE_URL", "http://127.0.0.1:8080")
CHANNEL = os.environ.get("SMS_BROWSER_CHANNEL", "msedge")
PROJECT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(PROJECT, "03-分析与审计", "deck-assets")
VIEWPORT = {"width": 1440, "height": 900}


def shot(page, name):
    path = os.path.join(OUT, name + ".png")
    page.screenshot(path=path, full_page=False)
    print(f"  {name}.png  ({os.path.getsize(path) // 1024} KB)")


def login(page, user, pwd):
    page.goto(BASE + "/#/login")
    page.fill("#loginName", user)
    page.fill("#password", pwd)
    page.click("#login-btn")
    expect(page.locator(".rail")).to_be_visible()


def main():
    os.makedirs(OUT, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=CHANNEL)
        page = browser.new_page(viewport=VIEWPORT, device_scale_factor=2)

        # 1 登录页
        page.goto(BASE + "/#/login")
        expect(page.locator(".login-card")).to_be_visible()
        page.wait_for_timeout(350)
        shot(page, "01-登录")

        # 2 教师看板
        login(page, "teacher01", "123456")
        expect(page.locator(".topbar .title")).to_have_text("我的看板")
        expect(page.locator("#board-updated")).not_to_be_empty()
        shot(page, "02-教师看板")

        # 3 我的课程
        page.click('[data-nav="#/teacher/courses"]')
        expect(page.locator(".course-card").filter(has_text="JavaWeb 应用开发")).to_be_visible()
        shot(page, "03-我的课程")

        # 4 班级与学生目录（网1 班第 2 页，能看到「未注册」标签）
        page.click('[data-nav="#/teacher/classes"]')
        expect(page.locator(".topbar .title")).to_contain_text("2026")
        page.locator("[data-class]").filter(has_text="2026网络技术1班").click()
        expect(page.locator(".topbar .title")).to_contain_text("2026网络技术1班")
        page.click("#page-next")
        expect(page.get_by_text("未注册", exact=True).first).to_be_visible()
        shot(page, "04-班级目录-未注册")

        # 课程卡片默认打开总览。直接进入录分页，暂缓成员请求以稳定捕获加载态。
        held = []

        def hold_members(route):
            held.append(route)
            page.evaluate("window.membersHeld = true")

        page.route("**/api/teacher/courses/crs_01/members", hold_members, times=1)
        page.goto(BASE + "/#/teacher/courses/crs_01?group=grp_01a")
        page.wait_for_function("window.membersHeld === true")
        expect(page.locator(".topbar .title")).to_have_text("课程工作台")
        expect(page.locator(".body .sk-row").first).to_be_visible()
        shot(page, "05a-骨架屏-加载中")
        held[0].continue_()

        # 5b 等数据真正渲染出来（.score-input 出现即表示成绩录入框已就绪）
        expect(page.locator('input[data-student="stu_0101"]')).to_be_visible()
        page.wait_for_timeout(400)
        shot(page, "05-课程工作台-成绩录入")

        # 6 学生成绩（三态并存）
        page.click('[data-rail-logout], .nav-item[data-logout]')
        page.wait_for_timeout(400)
        login(page, "s2026010101", "123456")
        page.locator('.rail a[href="#/student/grades"]').click()
        expect(page.locator(".study-title h1")).to_have_text("我的成绩")
        page.wait_for_timeout(400)
        shot(page, "06-学生成绩-三态")

        browser.close()
    print(f"完成，输出目录：{OUT}")


if __name__ == "__main__":
    main()
