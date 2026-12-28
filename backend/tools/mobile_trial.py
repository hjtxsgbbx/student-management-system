"""Replay fixed phone tasks, measuring visible rows and actions on isolated test servers."""
import argparse
import hashlib
import json
import time
from datetime import datetime
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from local_test_server import assert_runtime_fixture_free, fixture_args, server_env, test_server
from run_all_tests import test_environment

# The inner scroller and the visual viewport can both clip a control.
MEASURE = """node => {
    const box = node.getBoundingClientRect();
    const viewport = window.visualViewport;
    const content = node.closest('.body').getBoundingClientRect();
    const top = Math.max(content.top,viewport.offsetTop);
    let edge = Math.min(content.bottom,viewport.offsetTop+viewport.height);
    for (const bar of document.querySelectorAll('.footbar,.rail')) {
        const bounds=bar.getBoundingClientRect();
        if (bounds.height && bounds.top > top) edge = Math.min(edge,bounds.top);
    }
    const hit = document.elementFromPoint(box.left+box.width/2,box.top+box.height/2);
    return {top:box.top,bottom:box.bottom,stop:edge,clear:box.top>=top && box.bottom<=edge
        && Boolean(hit && node.contains(hit)),width:box.width,height:box.height};
}"""


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def at_rest(page):
    page.evaluate("""async () => {
        await document.fonts.ready;
        await new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(()=>done())));
    }""")


def reach(node, actions):
    box = node.evaluate(MEASURE)
    if not box["clear"]:
        node.evaluate("el => el.scrollIntoView({block:'center',behavior:'instant'})")
        actions.append("滚动至目标行")
        at_rest(node.page)
    assert node.evaluate(MEASURE)["clear"], box
    return box


def locate(page, account, base, route, width, height):
    page.set_viewport_size({"width": width, "height": height})
    page.goto(base + "/#/login")
    page.fill("#loginName", account)
    page.fill("#password", "123456")
    with page.expect_response("**/api/me") as response:
        page.click("#login-btn")
    assert response.value.ok
    expect(page.locator(".rail")).to_be_visible()
    page.goto(base + "/#/" + route)


def measure(page, record, node, task, name, out):
    expect(node).to_be_visible()
    at_rest(page)
    page.screenshot(path=out / (name + "-start.png"), animations="disabled")
    start = time.perf_counter()
    entry = {"task": name, "actions": [], "retries": 0, "help": None, "complete": False}
    record["tasks"].append(entry)
    entry["initial"] = reach(node, entry["actions"])
    task(entry["actions"])
    entry.update(complete=True, elapsedMs=round((time.perf_counter()-start)*1000),
                 operations=len(entry["actions"]))
    page.screenshot(path=out / (name + "-finish.png"), animations="disabled")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def run_one(browser, base, size, out, record):
    w, h = size
    for account, route in [
        ("s2026010101", "student/grades"),
        ("admin01", "campus/home"),
        ("teacher01", "teacher/courses/crs_01?group=grp_01a"),
    ]:
        with browser.new_context(locale="zh-CN", is_mobile=True, has_touch=True,
                                 reduced_motion="reduce") as context:
            page = context.new_page()
            page.set_default_timeout(20000)
            page.on("pageerror", lambda e: record["errors"].append(e.name))
            page.on("response", lambda r: record["errors"].append(r.status) if r.status >= 400 else None)
            writes = []
            locate(page, account, base, route, w, h)
            page.on("request", lambda r: writes.append(r.method) if r.method not in ["GET", "HEAD"] else None)
            if account.startswith("s"):
                rows = page.locator(".student-courses tbody tr")
                expect(rows).to_have_count(4)
                row = rows.filter(has_text="PY-301")

                def zero(actions):
                    expect(row.locator(".result-number")).to_have_text("0.0")
                    expect(row.locator(".chip")).to_have_text("未通过")
                    actions.append("核对零分与状态")
                    row.locator(".row-link").tap()
                    actions.append("进入课程详情")
                    expect(page.locator("#detail-score")).to_have_text("0.0")
                    page.locator("#student-course-detail .back-link").tap()
                    actions.append("返回原课程")
                    expect(row.locator(".row-link")).to_be_focused()
                    expect(row.locator(".row-link")).to_be_in_viewport()
                    expect(row.locator(".result-number")).to_have_text("0.0")

                measure(page, record, row, zero, "read-zero", out)
            elif account == "admin01":
                alert = page.locator('.office-tasks a[href*="/alerts"]')

                def check_alert(actions):
                    expect(alert).to_contain_text("2 项需核查")
                    alert.tap()
                    actions.append("查看待处理异常")
                    expect(page.locator('[data-area="alerts"]')).to_be_visible()
                    expect(page.locator("[data-office-term]")).to_have_value("")
                    page.go_back()
                    actions.append("返回教务首页")
                    expect(alert).to_contain_text("2 项需核查")

                measure(page, record, alert, check_alert, "check-alert", out)
            else:
                field = page.locator('.score-input[data-student="stu_0104"]')
                expect(field).to_have_value("60")

                def edit(actions):
                    field.tap()
                    actions.append("点第四名学生的分数")
                    field.fill("86.5")
                    actions.append("输入 86.5，不提交")
                    expect(field).to_be_focused()
                    expect(field).to_have_value("86.5")
                    # Approximate a shrinking keyboard viewport, without claiming OS keyboard coverage.
                    page.set_viewport_size({"width": w, "height": min(380, h-220)})
                    at_rest(page)
                    expect(field).to_be_focused()
                    expect(field).to_have_value("86.5")
                    record["keyboardProxy"] = field.evaluate(MEASURE)
                    page.screenshot(path=out / "shortened.png", animations="disabled")
                    page.set_viewport_size({"width": w, "height": h})
                    at_rest(page)
                    field.fill("60")
                    actions.append("恢复原分")
                    expect(field).to_have_value("60")

                measure(page, record, field, edit, "focus-last", out)
            assert not writes, writes
    assert not record["errors"], record["errors"]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--jar", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    jar = args.jar.resolve()
    assert_runtime_fixture_free(jar)
    out = args.output.resolve()
    out.mkdir(parents=True)
    data = {"jar": digest(jar), "script": digest(Path(__file__)),
            "start": datetime.now().astimezone().isoformat(timespec="seconds"),
            "protocol": "Edge 自动化，H2 扩展版。进入同一路由并等到目标出现，至执行指定动作并回查。"
                        "计数含读分、定位滚动与显式输入，不含初始化、视口设置与断言。"
                        "elapsedMs 含浏览器等待，录分项含缩窗截图耗时，不代表人类耗时。"
                        "help 未测，0 重试为脚本没有二次尝试。键盘只模拟可见区域变小。", "views": []}
    expect.set_options(timeout=16000)
    with test_server(*fixture_args(), "--app.core-teaching=false",
                     env=server_env(test_environment(),True), jar=jar) as base, sync_playwright() as pw:
        with pw.chromium.launch(channel="msedge") as browser:
            data["browser"] = browser.version
            for size in [(320, 568), (390, 844)]:
                record = {"viewport":size, "tasks":[], "errors":[]}
                data["views"].append(record)
                folder = out / str(size[0])
                folder.mkdir()
                try:
                    run_one(browser, base, size, folder, record)
                finally:
                    (out/"trial.json").write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf8")
                    print(size, [(v["task"],v["complete"],v.get("operations")) for v in record["tasks"]])
    assert digest(jar) == data["jar"]


if __name__ == "__main__":
    main()
