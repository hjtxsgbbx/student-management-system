"""自动抓取「增量二（学生侧）实验报告」要的截图。

前置：先起一个**干净**的服务（H2 内存库，每次重启复位）
    java -jar target/student-management-system-1.0.0.jar --spring.profiles.active=h2

跑：
    python tools/capture_student_screenshots.py

产出：项目根目录 `实验报告截图/` 下 3 张 PNG（1440×900）。

为什么需要先"造"一步数据：
  种子数据里张伟没有任何"已通过"的课（两门未公布、两门未通过）。
  为了在一张图里同时展示「已通过 / 未公布 / 未通过 / 0 分」四种形态，
  脚本会先以教师身份把 crs_01 的 1 班成绩录满并**最终确认**（不可逆），
  这样学生侧那门课就变成「已通过」。所以每跑一次前要重启服务。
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
    print(f"  ✔ {name}  ({os.path.getsize(path) // 1024} KB)")


def login(page, user, pwd="123456"):
    page.goto(BASE + "/#/login")
    page.fill("#loginName", user)
    page.fill("#password", pwd)
    page.click("#login-btn")
    expect(page.locator(".rail")).to_be_visible()


def publish_crs01(page):
    """教师把 crs_01 的 1 班录满并确认 → 学生侧那门课变成「已通过」。"""
    login(page, "teacher01")
    page.goto(BASE + "/#/teacher/courses/crs_01")
    expect(page.locator(".score-input").first).to_be_visible()
    if page.locator(".notice.neutral").count() > 0:
        print("！crs_01 已确认，请重启服务后再跑", file=sys.stderr)
        return False
    for sid, val in (("stu_0101", "78"), ("stu_0102", "11"),
                     ("stu_0103", "59.9"), ("stu_0104", "60")):
        page.fill(f'input[data-student="{sid}"]', val)
    page.click("#ws-save")
    page.wait_for_timeout(600)
    page.click("#ws-confirm")
    page.click('#publish-now')
    expect(page.locator(".notice.neutral")).to_contain_text("整班永久只读")
    page.wait_for_timeout(300)
    return True


def main():
    os.makedirs(OUT, exist_ok=True)
    print("输出目录:", OUT)

    with sync_playwright() as p:
        browser = p.chromium.launch(channel=CHANNEL)

        # ---- 准备：让 crs_01 变成「已公布」----
        ctx = browser.new_context(viewport=VIEWPORT)
        pg = ctx.new_page()
        pg.set_default_timeout(15_000)
        print("[准备] 教师端确认 crs_01 的成绩单")
        if not publish_crs01(pg):
            browser.close()
            return 1
        ctx.close()

        # ---- 图 1：四种形态并存 ----
        print("[1/3] 学生成绩页：已通过 / 未公布 / 未通过 / 0 分")
        ctx = browser.new_context(viewport=VIEWPORT)
        pg = ctx.new_page()
        pg.set_default_timeout(15_000)
        login(pg, "s2026010101")          # 张伟：4 门课
        pg.goto(BASE + "/#/student/grades")
        expect(pg.locator(".topbar .title")).to_have_text("我的课程与成绩")
        pg.wait_for_timeout(500)
        shot(pg, "08-学生成绩-四种形态并存.png")
        ctx.close()

        # ---- 图 2：筛选无匹配（陈晨只修过一门且已通过，筛"未通过"必然 0 条）----
        print("[2/3] 筛选无匹配：与「无课程」区分开")
        ctx = browser.new_context(viewport=VIEWPORT)
        pg = ctx.new_page()
        pg.set_default_timeout(15_000)
        login(pg, "s2026010105")          # 陈晨：只在 crs_03（已通过 90.5）
        pg.goto(BASE + "/#/student/grades")
        pg.wait_for_timeout(400)
        pg.click('[data-filter="FAILED"]')
        expect(pg.locator("text=当前筛选没有课程")).to_be_visible()
        pg.wait_for_timeout(300)
        shot(pg, "09-学生成绩-筛选无匹配.png")
        ctx.close()

        # ---- 图 3：无课程空态（新建一个学生，他还没被加进任何课）----
        print("[3/3] 无课程空态：与「未公布」区分开")
        ctx = browser.new_context(viewport=VIEWPORT)
        pg = ctx.new_page()
        pg.set_default_timeout(15_000)
        login(pg, "teacher01")
        pg.goto(BASE + "/#/teacher/classes")
        expect(pg.locator("#new-class-side")).to_be_visible()
        pg.click("#add-student")
        expect(pg.locator("#stu-sno")).to_be_visible()
        pg.fill("#stu-sno", "2026018888")
        pg.fill("#stu-name", "空课生")
        pg.click("#stu-create")
        expect(pg.locator("text=创建成功")).to_be_visible()
        pg.click("#stu-cancel")
        ctx.close()

        # 用新学生登录（口令固定 123456，账号名 = s + 学号）
        ctx = browser.new_context(viewport=VIEWPORT)
        pg = ctx.new_page()
        pg.set_default_timeout(15_000)
        login(pg, "s2026018888")
        pg.goto(BASE + "/#/student/grades")
        expect(pg.locator("text=还没有加入任何课程")).to_be_visible()
        pg.wait_for_timeout(300)
        shot(pg, "10-学生成绩-无课程空态.png")
        ctx.close()

        browser.close()

    print("\n全部完成。截图在:", OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
