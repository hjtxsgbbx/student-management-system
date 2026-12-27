"""Prepare one disposable, unscored four-week scheduling task. Run from backend."""
import argparse
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

import capture_race


def prepare(browser, base, folder, module, trigger):
    setup = module.Trial(browser, base, Path(folder), {"mode": "paired-forward"})
    try:
        setup.setup(module.PAIRED)
        module.expect(module.button(setup.zone, trigger)).to_be_enabled()
        module.expect(module.button(setup.zone, "核对后重提")).to_be_enabled()
        assert len(setup.baseline) == 8 and len(setup.ids) == 8
        assert len(setup.api()["sessions"]) == 8 and not setup.item["errors"]
        deep_link = setup.teacher.url
    finally:
        setup.close()
    # Check the handoff from a separate teacher session, after closing all setup contexts.
    context = browser.new_context(viewport=module.VIEW, locale="zh-CN", timezone_id="Asia/Shanghai")
    try:
        page = context.new_page()
        page.goto(base + "/#/login")
        module.login(page, ("teacher01", "123456"))
        page.goto(deep_link)
        panel = page.locator(module.ZONE)
        module.expect(module.button(panel, trigger)).to_be_enabled()
        module.expect(module.button(panel, "核对后重提")).to_be_enabled()
        module.expect(page.locator(".ac-request")).to_contain_text("已驳回")
        assert deep_link.startswith(base + "/#/campus/requests?")
    finally:
        context.close()
    return deep_link


def main():
    if not __debug__:
        raise SystemExit("请启用 Python 断言")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jar", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="只验证准备过程，随后关闭")
    mode.add_argument("--host", action="store_true", help="保持教学库运行，供主持人安排一次试用")
    args = parser.parse_args()
    jar = args.jar.resolve(strict=True)
    if capture_race.digest(jar) != capture_race.JAR:
        raise SystemExit("应用摘要不符，请使用本轮试用包。")
    helper, module = capture_race.load()
    data = {"jarSha256": capture_race.JAR}
    with TemporaryDirectory() as folder, module.package(jar, folder, data) as copied:
        with module.server.test_server(jar=copied, verification_fixture=True) as base:
            assert urlsplit(base).hostname in ("127.0.0.1", "localhost", "::1")
            with module.sync_playwright() as pw:
                browser = pw.chromium.launch(channel="msedge", headless=True)
                try:
                    link = prepare(browser, base, folder, module, helper["TRIGGER"])
                finally:
                    browser.close()
            print("PASS 4 weeks, 8 existing sessions, 8 members, 2 enabled routes, separate teacher login")
            if args.host:
                print("主持人请使用教学账号登录，打开原单后再出示任务卡。")
                print("登录页", base + "/#/login")
                print("教师原单", link)
                print("此脚本只准备环境。计时、同意、提交和独立回查按记录表执行。")
                input("回查完毕后按回车关闭本次教学库，操作结果不会保留。")


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    main()
