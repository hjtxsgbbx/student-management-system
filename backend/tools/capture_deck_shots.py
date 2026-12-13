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
    page.wait_for_selector(".shell, .login-wrap")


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
        page.wait_for_timeout(350)
        shot(page, "02-教师看板")

        # 3 我的课程
        page.click('[data-nav="#/teacher/courses"]')
        expect(page.locator(".topbar .title")).to_have_text("全部课程")
        page.wait_for_timeout(350)
        shot(page, "03-我的课程")

        # 4 班级与学生目录（网1 班第 2 页，能看到「未注册」标签）
        page.click('[data-nav="#/teacher/classes"]')
        expect(page.locator(".topbar .title")).to_contain_text("2026")
        page.get_by_text("2026网络技术1班", exact=False).first.click()
        page.wait_for_timeout(300)
        page.get_by_text("下一页").first.click()
        page.wait_for_timeout(350)
        shot(page, "04-班级目录-未注册")

        # 5a 课程工作台：先抓「加载中」的骨架屏（三态证据，故意在数据回来前截）
        page.click('[data-nav="#/teacher/courses"]')
        page.wait_for_timeout(250)
        page.get_by_text("JavaWeb 应用开发", exact=False).first.click()
        page.wait_for_timeout(120)
        shot(page, "05a-骨架屏-加载中")

        # 5b 等数据真正渲染出来（.score-input 出现即表示成绩录入框已就绪）
        page.wait_for_selector(".score-input, .score-box", timeout=15000)
        page.wait_for_timeout(400)
        shot(page, "05-课程工作台-成绩录入")

        # 6 学生成绩（三态并存）
        page.click('[data-rail-logout], .nav-item[data-logout]')
        page.wait_for_timeout(400)
        login(page, "s2026010101", "123456")
        expect(page.locator(".topbar .title")).to_have_text("我的课程与成绩")
        page.wait_for_timeout(400)
        shot(page, "06-学生成绩-三态")

        browser.close()
    print(f"完成，输出目录：{OUT}")


if __name__ == "__main__":
    main()
