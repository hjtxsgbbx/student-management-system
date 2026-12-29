"""Compare the same mixed decision in two tagged teaching JARs on fresh H2 databases."""

import argparse
import json
import os
import re
from pathlib import Path
from time import perf_counter

from playwright.sync_api import expect, sync_playwright

from enterprise_ui_test import login
from local_test_server import assert_runtime_fixture_free, fixture_args, server_env, test_server
from page_evidence import package_digest


def grade(tab, row):
    return tab.locator(f'[data-student="stu_020{row}"]')


def attempt(ctx, base, log, output):
    kind, width = log["method"], log["width"]
    name = output / f"{width}-{kind}"
    page, other = ctx.new_page(), ctx.new_page()
    for tab in page, other:
        tab.set_default_timeout(15000)
        tab.on("pageerror", lambda exc: log["errors"].append(exc.name))
    page.goto(base + "/#/login")
    login(page, ("teacher01", "123456"))
    # The baseline build uses the legacy fragment. Both runs must open the same board.
    expect(page).to_have_url(re.compile(re.escape(base) + r"/(?:#/)?teacher/dashboard$"))
    expect(page.locator(".core-home")).to_be_visible()
    url = base + "/#/teacher/courses/crs_01?group=grp_01b"
    for tab in page, other:
        tab.goto(url)
        expect(grade(tab, 1)).to_have_value("")
        expect(grade(tab, 2)).to_have_value("75.5")
    for i, mine, theirs in [(1, "72", "0"), (2, "89", "83")]:
        grade(page, i).fill(mine)
        grade(other, i).fill(theirs)
    other.click("#ws-save")
    expect(other.locator("#draft-indicator")).to_have_text("已暂存")
    with page.expect_response(lambda res: res.request.method == "PUT") as conflict:
        page.click("#ws-save")
    if conflict.value.status != 409:
        raise ValueError("未能产生同一版本的竞争")
    log["version"] = conflict.value.json()["currentVersion"]
    panel = page.locator(".score-conflict")
    expect(panel).to_contain_text("周航")
    panel.screenshot(path=str(name) + "-conflict.png", animations="disabled")
    actions = log["actions"]
    started = perf_counter()
    if kind == "manual":
        # Revert exactly one field to its original, unrecorded value.
        # That removes it from the local edits without typing a new grade.
        grade(page, 1).fill("")
        actions.append("把孙悦的输入恢复到本页原值（空白）")
        page.click("#ws-save")
        actions.append("暂存并再次打开核对")
    else:
        panel.locator('[data-use-server="stu_0201"]').check()
        actions.append("勾选孙悦的服务器值 0")
    page.click("#keep-mine")
    actions.append("提交选择")
    dialog = page.locator(".decision-dialog")
    expect(dialog).to_contain_text("周航（2026010202）")
    if kind == "choose":
        expect(dialog).to_contain_text("孙悦（2026010201）保留 0")
    with page.expect_response(lambda res: res.request.method == "PUT") as saved:
        dialog.locator("[value=accept]").click()
    actions.append("核对并确认")
    expect(page.locator("#draft-indicator")).to_have_text("已暂存")
    log["elapsedMs"] = round(1000 * (perf_counter() - started))
    log["status"] = saved.value.status
    log["submitted"] = saved.value.request.post_data_json
    if log["status"] != 200 or log["submitted"]["version"] != log["version"]:
        raise ValueError("未按复核版本保存")
    for tab in page, other:
        tab.reload()
        expect(grade(tab, 1)).to_have_value("0")
        expect(grade(tab, 2)).to_have_value("89")
        log["readback"].append([grade(tab, i).input_value() for i in range(1, 5)])
    if log["errors"] or log["readback"][0] != log["readback"][1]:
        raise ValueError("页面或读回结果异常")
    log["completed"] = True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("old", type=Path)
    parser.add_argument("new", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    builds = {"manual": args.old.resolve(strict=True), "choose": args.new.resolve(strict=True)}
    for jar in builds.values():
        assert_runtime_fixture_free(jar)
    args.out.mkdir(exist_ok=False, parents=True)
    logs = []
    data = {"builds": {k: package_digest(v) for k, v in builds.items()},
            "scope": "基础教学模式。自动演练，均已知保留孙悦的零分和周航的 89 分。从 409 核对面板到保存成功。未实测真人求助。",
            "attempts": logs}
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge")
        for width, method in ((1280, "manual"), (1280, "choose"), (320, "choose"), (320, "manual")):
            entry = dict(width=width, method=method, actions=[], readback=[], errors=[], completed=False)
            logs.append(entry)
            try:
                with test_server(*fixture_args(), "--app.core-teaching=true", env=server_env(os.environ, True),
                                 jar=builds[method]) as base, browser.new_context(
                        viewport={"width": width, "height": 780}, reduced_motion="reduce") as ctx:
                    attempt(ctx, base, entry, args.out)
                    print(method, width, len(entry["actions"]), entry["elapsedMs"], flush=True)
            finally:
                (args.out / "comparison.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf8")
        browser.close()
    if any(r["readback"] != logs[0]["readback"] for r in logs):
        raise ValueError("两条路径未达到相同终点")


if __name__ == "__main__":
    main()
