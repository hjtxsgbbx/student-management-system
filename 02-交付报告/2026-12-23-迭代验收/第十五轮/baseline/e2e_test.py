"""前端端到端测试（Playwright + pytest，驱动系统自带 Edge）。

它补的是两层接口测试覆盖不到的部分：
  1. 真实浏览器里的点击、弹窗、跳转；
  2. 上一轮"浏览器自动化点不到侧栏"而没验通的 P4 三处：
     新建班级弹窗、重命名弹窗、「该班还没有学生」空态。

前置：先起服务（数据每次重启复位）
    python -X utf8 tools/demo.py

跑：
    python -m pytest tools/e2e_test.py -v
只跑某一条：
    python -m pytest tools/e2e_test.py -k chain -v
"""
import os
import time
from uuid import uuid4

import pytest
from playwright.sync_api import sync_playwright, expect

BASE = os.environ.get("SMS_BASE_URL", "http://127.0.0.1:8080")

TEACHER = ("teacher01", "123456")
STUDENT = ("s2026010101", "123456")


def hold_request(page, action, pattern="**/api/teacher/courses"):
    """A request event may arrive before its route handler has run."""
    marker = "__sms_held_" + uuid4().hex
    held = None

    def intercept(route):
        nonlocal held
        if held is not None:
            route.fallback()
            return
        held = route
        page.evaluate("key => { window[key] = true; }", marker)

    # Keep interception active when another request is held concurrently.
    page.route(pattern, intercept)
    try:
        with page.expect_request(pattern) as requested:
            action()
        page.wait_for_function("key => window[key] === true", arg=marker)
        assert held is not None and held.request == requested.value
        return held
    finally:
        page.evaluate("key => { delete window[key]; }", marker)


@pytest.fixture(scope="session")
def browser():
    with sync_playwright() as p:
        # 用系统自带的 Edge：不必下载 Playwright 专属 chromium
        b = p.chromium.launch(channel=os.environ.get("SMS_BROWSER_CHANNEL", "msedge"))
        yield b
        b.close()


@pytest.fixture()
def page(browser):
    """每个用例一个干净上下文：localStorage 为空，等于没登录过。"""
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    pg = ctx.new_page()
    pg.set_default_timeout(10_000)
    yield pg
    ctx.close()


def submit_login(pg, submit):
    """分开核验登录请求和身份读取，后续页面断言只计渲染时间。"""
    with pg.expect_response("**/api/me") as identity:
        with pg.expect_response("**/api/auth/login") as signin:
            submit()
        assert signin.value.request.method == "POST" and signin.value.status == 200
    assert identity.value.status == 200
    return identity.value.json()["role"]


def login(pg, account):
    user, pwd = account
    pg.goto(BASE + "/#/login")
    pg.fill("#loginName", user)
    pg.fill("#password", pwd)
    submit_login(pg, lambda: pg.click("#login-btn"))
    # 登录成功后按角色落到不同页面
    expect(pg.locator(".rail")).to_be_visible()


def goto(pg, hash_path):
    pg.goto(BASE + "/" + hash_path)
    pg.wait_for_timeout(400)


# ---------------------------------------------------------------- 基础

def test_login_lands_on_role_page(page):
    """教师进看板、学生进今日页；导航项由服务端下发（BR01／BR02）。"""
    login(page, TEACHER)
    assert page.url.endswith("#/teacher/dashboard")
    expect(page.locator("text=欢迎回来，李明")).to_be_visible()

    # 教师主导航包含三个业务按钮和两个链接，退出在头像旁。
    expect(page.locator(".rail .nav-item")).to_have_count(3)
    expect(page.locator(".rail a")).to_have_count(2)
    expect(page.locator(".scholar-tools [data-logout]")).to_be_visible()

    goto(page, "#/login")
    login(page, STUDENT)
    expect(page).to_have_url(BASE + "/#/student/today")
    expect(page.locator(".rail a")).to_have_text(["今日", "课程", "成绩", "服务"])
    expect(page.locator(".rail [aria-current=page]")).to_have_text("今日")
    expect(page.locator('.rail a[href*="/teacher/"]')).to_have_count(0)
    expect(page.locator("#sail")).to_be_visible()


def test_course_list_stats(page):
    """三项统计与种子数据一致（BR13：0 与 59.9 都算不及格）。"""
    login(page, TEACHER)
    goto(page, "#/teacher/courses")

    expect(page.locator(".stat-card.info .value")).to_have_text("15")
    expect(page.locator(".stat-card.warn .value")).to_have_text("3")
    expect(page.locator(".stat-card.bad .value")).to_have_text("6")


def test_workspace_null_vs_zero(page):
    """未录入＝虚线空框、0 分＝实底框：两种形状，不只靠颜色（BR08）。"""
    login(page, TEACHER)
    goto(page, "#/teacher/courses/crs_01")

    # 张伟未录入：没有 hasvalue 类（虚线空框）
    empty_box = page.locator('input.score-input[data-student="stu_0101"]')
    expect(empty_box).to_be_visible()
    assert "hasvalue" not in (empty_box.get_attribute("class") or "")

    # 李静 0 分：有 hasvalue 类（实底框），值是 0
    zero_box = page.locator('input.score-input[data-student="stu_0102"]')
    assert "hasvalue" in (zero_box.get_attribute("class") or "")
    assert zero_box.input_value() == "0"

    # 状态列同样分开：未录入 / 已录入
    expect(page.locator(".chip.warn", has_text="未录入").first).to_be_visible()
    expect(page.locator(".chip.ok", has_text="已录入").first).to_be_visible()


def test_guarded_route_redirects_to_login(page):
    """没登录直接进受保护路由 → 回登录页，不显示任何业务数据。"""
    goto(page, "#/teacher/courses")
    expect(page.locator(".login-card")).to_be_visible()
    assert "#/login" in page.url
    assert page.locator(".stat-card").count() == 0


# ---------------------------------------------------------------- 主链路

def test_demo_chain_save_confirm_then_student_sees_score(page):
    """第 10 周要演示的那条链：录入 → 暂存 → 确认 → 学生看到分数。

    注意：确认是不可逆的，跑完这一次 crs_01 的 1 班就锁定了；
    重复跑之前请重启服务（H2 内存库复位）。
    """
    login(page, TEACHER)
    goto(page, "#/teacher/courses/crs_01")

    # 若已被上一次运行确认过，就跳过，避免误报失败
    if page.locator(".notice.neutral", has_text="原成绩单已锁定").count() > 0:
        pytest.skip("crs_01 的 1 班已确认（不可逆），重启服务后再跑")

    # 1) 录入 4 个人（张伟原本未录入，顺手把 null 填上）
    page.fill('input[data-student="stu_0101"]', "78")
    expect(page.locator("#ws-save")).to_be_enabled()
    page.click("#ws-save")

    # 暂存成功后版本号 +1（v6 → v7）
    expect(page.locator("text=版本 v7")).to_be_visible()

    # 2) 最终确认 → 整班只读
    page.click("#ws-confirm")
    page.get_by_role('button', name='确认公布').click()
    expect(page.locator(".notice.neutral")).to_contain_text("原成绩单已锁定")
    expect(page.locator(".notice.neutral")).to_contain_text("须经教务审批")
    # 只读态不再有暂存/确认按钮，也没有批量加入
    assert page.locator("#ws-save").count() == 0
    assert page.locator("#ws-confirm").count() == 0
    assert page.locator("#bulk-top").count() == 0

    # 3) 学生侧：同一门课从「未公布」变成「已通过」
    page.click("[data-logout]")
    login(page, STUDENT)
    page.locator('.rail a[href="#/student/grades"]').click()
    row = page.locator("tr", has_text="JavaWeb 应用开发")
    expect(row).to_contain_text("78.0")
    expect(row).to_contain_text("已通过")


# ---------------------------------------------------------------- P4 补齐验证

def test_directory_create_class_then_empty_state(page):
    """上一轮没验通的三处：新建班级弹窗 → 空班态 → 重命名 → 删除成功。"""
    login(page, TEACHER)
    goto(page, "#/teacher/classes")

    # 新建班级（班级列表入口）
    page.click("#new-class-side")
    expect(page.locator("#cls-name")).to_be_visible()
    page.fill("#cls-name", "2026测试新建班")
    page.click("#cls-ok")

    # 新建后自动选中，且落到「该班还没有学生」空态
    expect(page.locator("text=这个班还没有学生")).to_be_visible()
    # 0 人 + 未被引用 → 绿条提示可以删除（BR06 的反面）
    expect(page.locator(".notice.ok")).to_contain_text("人数为 0")

    # 重命名
    page.click("#rename-class")
    expect(page.locator("#cls-name")).to_be_visible()
    page.fill("#cls-name", "2026测试改名班")
    page.click("#cls-ok")
    expect(page.locator(".topbar .title")).to_have_text("2026测试改名班")

    # 删除空班级 → 成功
    page.click("#del-class")
    expect(page.locator("#dc-ok")).to_be_visible()
    page.click("#dc-ok")
    expect(page.locator("text=2026测试改名班")).to_have_count(0)


def test_directory_name_conflict_inline(page):
    """名称重复：错误落在「班级名称」字段上，弹窗不关闭、不新增。"""
    login(page, TEACHER)
    goto(page, "#/teacher/classes")

    # The hash changes before the class list request finishes.
    classes = page.locator("[data-class]")
    expect(classes.first).to_be_visible()
    before = classes.count()

    page.click("#new-class-side")
    page.fill("#cls-name", "2026计算机应用1班")
    page.click("#cls-ok")

    # 字段级错误
    expect(page.locator("#cls-err")).to_be_visible()
    expect(page.locator("#cls-err")).to_contain_text("已存在")
    # 弹窗还开着，班级数没变
    expect(page.locator("#cls-name")).to_be_visible()
    page.click("#cls-cancel")
    expect(classes).to_have_count(before)


def test_directory_search_no_match(page):
    """先按学号前缀命中，再检查无匹配时的搜索词与班级总人数。"""
    login(page, TEACHER)
    goto(page, "#/teacher/classes")

    page.fill("#stu-search", "2026010")
    expect(page.locator("#student-count")).to_have_text("匹配 6 条 · 本班共 6 名学生")
    students = page.locator(".directory-table tbody td.mono")
    expect(students).to_have_count(5)
    first = students.all_text_contents()
    page.locator("#page-next").click()
    expect(students).to_have_count(1)
    expect(page.locator("#page-next")).to_be_disabled()
    assert sorted(first + students.all_text_contents()) == [f"202601010{i}" for i in range(1, 7)]
    page.fill("#stu-search", "2026019999")
    expect(page.locator("text=没有匹配的学生")).to_be_visible()
    expect(page.locator("text=搜索「2026019999」，6 人中 0 人命中")).to_be_visible()
    # 顶栏仍报班级实际人数，不能变成 0
    expect(page.locator(".topbar .meta")).to_contain_text("6 名学生")

    # 清除筛选后回到列表
    page.click("#clear-q")
    expect(page.locator("text=张伟")).to_be_visible()


def test_directory_delete_rejected_shows_relation(page):
    """删除被拒：不能说"删不了"了事，要回填关联数（BR06）。"""
    login(page, TEACHER)
    goto(page, "#/teacher/classes")

    page.click("#del-class")
    page.click("#dc-ok")

    expect(page.locator(".notice.bad")).to_contain_text("删除会被拒绝")
    # 班级信息卡里的关联数被回填（原本是「—」）
    expect(page.locator("text=处").first).to_be_visible()


def test_switch_filter_does_not_refetch(page):
    """设计稿要求「四块内容共用同一次加载」：切筛选不应重新请求课程列表。

    回归点：早期实现每次切筛选都重新 fetch（甚至是两次请求），
    既浪费也会让两处口径漂移。现在学生页数据只加载一次、筛选在内存里做。
    """
    login(page, STUDENT)
    page.locator('.rail a[href="#/student/grades"]').click()
    expect(page.locator("#student-status")).to_have_value("ALL")

    calls = []
    page.on("request", lambda req: calls.append(req.url) if "/api/student/courses" in req.url else None)

    page.select_option('#student-status', 'FAILED')
    expect(page.locator("#student-status")).to_have_value("FAILED")
    page.wait_for_timeout(500)
    assert calls == [], f"切筛选不该重新请求课程列表，实际发了：{calls}"

    page.select_option('#student-status', 'ALL')
    expect(page.locator("#student-status")).to_have_value("ALL")
    page.wait_for_timeout(300)
    assert calls == [], f"切回全部也不该请求，实际发了：{calls}"

def test_student_can_register_then_lands_on_today(page):
    """E1-3：学生自助注册（凭学号+姓名），成功后自动登录进入「今日」。

    注意：同一个 h2 实例只能注册一次；重复跑测试前请重启服务（与「最终确认」那条同理）。
    """
    page.goto(BASE + "/#/register")
    expect(page.locator("#reg-sno")).to_be_visible()
    page.fill("#reg-sno", "2026010408")
    page.fill("#reg-name", "龚悦")
    page.fill("#reg-pwd", "abc123456789XYZ!")
    page.fill("#reg-pwd2", "abc123456789XYZ!")
    page.click("#reg-btn")

    expect(page.locator(".rail [aria-current=page]")).to_have_text("今日")
    expect(page.locator(".userbar")).to_contain_text("龚悦")
    page.locator('.rail a[href="#/student/courses"]').click()
    # 服务端下发的课程列表（龚悦没被加入任何课 → 空态）
    expect(page.get_by_text("还没有加入任何课程")).to_be_visible()
