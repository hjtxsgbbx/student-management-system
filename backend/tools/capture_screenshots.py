"""自动抓取「增量一实验报告」第四节要的 7 张截图。

前置：先起一个**干净**的服务（H2 内存库，每次重启复位）
    java -jar target/student-management-system-1.0.0.jar --spring.profiles.active=h2

跑：
    python tools/capture_screenshots.py

产出：项目根目录 `实验报告截图/` 下 7 张 PNG（1440×900）。
注意：本脚本会**最终确认** crs_01 的成绩单（不可逆），所以每跑一次前要重启服务。
"""
import os
import sys

from playwright.sync_api import sync_playwright, expect

BASE = os.environ.get("SMS_BASE_URL", "http://127.0.0.1:8080")
CHANNEL = os.environ.get("SMS_BROWSER_CHANNEL", "msedge")

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                   "02-交付报告", "实验报告截图")
VIEWPORT = {"width": 1440, "height": 900}


def shot(page, name):
    path = os.path.join(OUT, name)
    page.screenshot(path=path, full_page=False)
    size = os.path.getsize(path)
    print(f"  ✔ {name}  ({size // 1024} KB)")
    return path


def login(page):
    page.goto(BASE + "/#/login")
    page.fill("#loginName", "teacher01")
    page.fill("#password", "123456")
    page.click("#login-btn")
    expect(page.locator(".rail")).to_be_visible()


def open_workspace(page):
    page.goto(BASE + "/#/teacher/courses/crs_01")
    expect(page.locator(".score-input").first).to_be_visible()
    page.wait_for_timeout(300)


def main():
    os.makedirs(OUT, exist_ok=True)
    print("输出目录:", OUT)

    with sync_playwright() as p:
        browser = p.chromium.launch(channel=CHANNEL)

        ctx_a = browser.new_context(viewport=VIEWPORT)
        page = ctx_a.new_page()
        page.set_default_timeout(12_000)

        print("\n[1/7] 草稿态：未录入 vs 0 分")
        login(page)
        open_workspace(page)
        # 若已被确认说明服务没重启，直接退出避免拍出错图
        if page.locator(".notice.neutral").count() > 0:
            print("！该成绩单已确认（不可逆）。请重启服务后再跑本脚本。", file=sys.stderr)
            browser.close()
            return 1
        shot(page, "01-草稿态-未录入与0分.png")

        print("[2/7] 非法分数：点名到人 + 不做部分保存")
        page.fill('input[data-student="stu_0103"]', "100.55")
        page.click("#ws-save")
        expect(page.locator("#ws-msg")).to_contain_text("存在非法分数")
        page.wait_for_timeout(200)
        shot(page, "02-非法分数点名到人.png")

        print("[3/7] 暂存成功：版本 v6 → v7")
        # 注意：同 URL 的 goto 不会触发重载（hash 路由），所以这里直接把
        # 刚才那格非法输入改回合法值，而不是指望页面刷新把它清掉。
        page.fill('input[data-student="stu_0103"]', "59.9")
        page.fill('input[data-student="stu_0101"]', "78")
        page.click("#ws-save")
        expect(page.locator("text=版本 v7")).to_be_visible()
        page.wait_for_timeout(400)
        shot(page, "03-暂存成功版本v7.png")

        print("[4/7] 并发冲突：并列双方的值")
        # B 窗口先把版本推到 v8
        ctx_b = browser.new_context(viewport=VIEWPORT)
        page_b = ctx_b.new_page()
        page_b.set_default_timeout(12_000)
        login(page_b)
        open_workspace(page_b)
        page_b.fill('input[data-student="stu_0102"]', "11")
        page_b.click("#ws-save")
        expect(page_b.locator("text=版本 v8")).to_be_visible()
        ctx_b.close()

        # A 窗口仍停在 v7，再存就会被拒
        page.fill('input[data-student="stu_0101"]', "90")
        page.click("#ws-save")
        expect(page.locator("#ws-msg")).to_contain_text("已被其他窗口更新")
        page.wait_for_timeout(300)
        shot(page, "04-并发冲突并列双方值.png")

        print("[5/7] 成员管理：加入时班级快照")
        page.click('[data-tab="members"]')
        expect(page.locator("text=加入时班级").first).to_be_visible()
        page.wait_for_timeout(300)
        shot(page, "07-成员管理-加入时班级快照.png")

        print("[6/7] 确认被拒：本班仍有未录入")
        page.click('[data-tab="scores"]')
        page.wait_for_timeout(500)
        page.click('[data-group="grp_01b"]')  # 切到 2 班（孙悦未录入）
        expect(page.locator("#ws-confirm")).to_be_visible()
        page.click("#ws-confirm")
        page.click('#publish-now')
        expect(page.locator("#ws-msg")).to_contain_text("整班不公布")
        page.wait_for_timeout(300)
        shot(page, "05-确认被拒-未录入.png")

        print("[7/7] 最终确认：整班永久只读")
        page.click('[data-group="grp_01a"]')
        page.wait_for_timeout(600)
        # 把 1 班四人都填满再确认
        for sid, val in (("stu_0101", "78"), ("stu_0102", "11"),
                         ("stu_0103", "59.9"), ("stu_0104", "60")):
            page.fill(f'input[data-student="{sid}"]', val)
        page.click("#ws-save")
        page.wait_for_timeout(600)
        page.click("#ws-confirm")
        page.click('#publish-now')
        expect(page.locator(".notice.neutral")).to_contain_text("整班永久只读")
        page.wait_for_timeout(400)
        shot(page, "06-已确认-整班只读.png")

        ctx_a.close()
        browser.close()

    print("\n全部完成。截图在:", OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
