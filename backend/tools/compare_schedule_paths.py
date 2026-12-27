"""Paired local Edge exercise for an identical three-week timetable and final state."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from time import perf_counter_ns

from playwright.sync_api import expect, sync_playwright

from enterprise_ui_test import login
from local_test_server import assert_runtime_fixture_free, test_server
from page_evidence import package_digest
from schedule_ui_test import button, prepare_opposite_weeks, visit


DATES = ["2026-11-07", "2026-11-14", "2026-11-21"]
TARGET = ["10:30–12:00", "07:30–09:00", "07:30–09:00"]


def require(value, message):
    if not value:
        raise ValueError(message)


def sign_in(browser, base, width, account):
    page = browser.new_page(viewport={"width": width, "height": 820}, reduced_motion="reduce")
    page.set_default_timeout(15_000)
    page.goto(base + "/#/login")
    login(page, (account, "123456"))
    visit(page, base, "timetable")
    return page


def attempt(browser, base, record):
    width, mode = record["width"], record["method"]
    teacher = sign_in(browser, base, width, "teacher01")
    prepare_opposite_weeks(teacher, base, DATES)
    teacher.reload()
    add = button(teacher, "新增安排")
    expect(add).to_be_visible()
    errors, actions, saves = [], record["actions"], record["saveSizes"]
    teacher.on("pageerror", lambda error: errors.append(error.name))
    editor = teacher.locator(".sc-editor")

    def click(control, label):
        control.click()
        actions.append(label)

    def set_field(field, value):
        control = editor.locator(f"[name={field}]")
        if control.input_value() == value:
            return
        if field in ("roomId", "courseId"):
            control.select_option(value)
        else:
            control.fill(value)
        actions.append(field + "=" + value)

    def fill(date, start, end, weeks):
        click(add, "新增安排")
        for name, value in (("courseId", "crs_01"), ("roomId", "rm_a"), ("date", date),
                            ("start", start), ("end", end), ("weeks", str(weeks))):
            set_field(name, value)

    def save(count):
        with teacher.expect_response("**/api/schedule/sessions") as saved:
            click(button(editor, "保存安排"), "保存安排")
        require(saved.value.ok and len(saved.value.json()["saved"]) == count, "保存场次数不符")
        expect(editor).to_have_count(0)
        saves.append(count)

    start = perf_counter_ns()
    if mode == "known":
        # Give the old path both optimal times in advance, with weeks 2 and 3 grouped.
        fill(DATES[0], "10:30", "12:00", 1)
        save(1)
        fill(DATES[1], "07:30", "09:00", 2)
        save(2)
    else:
        fill(DATES[0], "09:00", "10:30", 3)
        click(button(editor, "查找可用时段"), "查找可用时段")
        offer = editor.locator("[data-flex] details")
        click(offer.locator("summary"), "查看代价")
        expect(offer).to_contain_text("多移 90 分钟")
        expect(offer).to_contain_text("原本无冲突")
        require(editor.locator(".slot-finder").evaluate("e => e.scrollWidth <= e.clientWidth + 1"), "横向溢出")
        click(button(offer, "采用少换时方案"), "采用少换时方案")
        expect(editor.locator(".weekly-checks li")).to_have_count(3)
        save(3)
    record["elapsedMs"] = (perf_counter_ns() - start) // 1_000_000
    record["steps"] = len(actions)
    teacher.reload()
    student = sign_in(browser, base, width, "s2026010101")
    for role, page in (("teacher", teacher), ("student", student)):
        observed = []
        for day, expected in zip(DATES, TARGET, strict=True):
            page.locator(f'[data-date="{day}"]').click()
            row = page.locator("[data-list] tr").filter(has_text="JavaWeb 应用开发")
            expect(row).to_have_count(1)
            expect(row).to_contain_text(expected)
            expect(row).to_contain_text("明德楼 302")
            observed.append([day, expected, "明德楼 302"])
        record[role] = observed
    require(not errors, "教师端脚本错误")
    record.update(completed=True, mismatches=0, retries=0)
    student.close()
    teacher.close()


def run(before, after, folder):
    folder.mkdir(parents=True, exist_ok=False)
    output = folder / "trial.json"
    for jar in (before, after):
        assert_runtime_fixture_free(jar)
    builds = {"known": before, "compare": after}
    hashes = {key: package_digest(jar) for key, jar in builds.items()}
    require(hashes["known"] != hashes["compare"], "必须指定两个不同的运行包")
    records = []
    report = {"started": datetime.now(timezone.utc).isoformat(), "builds": hashes,
              "scope": "自动演练，原路径预知最优时间。按控件操作计数，包含保存，未计回查。无真人求助数据。",
              "attempts": records}
    with sync_playwright() as driver:
        browser = driver.chromium.launch(channel=os.environ.get("SMS_BROWSER_CHANNEL", "msedge"))
        report["browser"] = browser.version
        try:
            for width, mode in ((1280, "known"), (1280, "compare"), (320, "compare"), (320, "known")):
                record = dict(width=width, method=mode, actions=[], saveSizes=[], completed=False)
                records.append(record)
                jar = builds[mode]
                try:
                    with test_server(verification_fixture=True, jar=jar) as base:
                        attempt(browser, base, record)
                    require(package_digest(jar) == hashes[mode], "运行包意外变动")
                    print(width, mode, record["steps"], record["saveSizes"], record["elapsedMs"], flush=True)
                finally:
                    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        finally:
            browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    run(args.before.resolve(strict=True), args.after.resolve(strict=True), args.out.resolve())
