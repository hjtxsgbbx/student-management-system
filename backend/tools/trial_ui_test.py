"""T01. Exercise the generated local recording sheet without using any participant data."""
import csv
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest
from playwright.sync_api import expect

from e2e_test import browser  # noqa: F401
from local_test_server import JAR


@pytest.fixture(scope="module")
def sheet(tmp_path_factory):
    output = tmp_path_factory.mktemp("trial") / "观察.html"
    cli = [sys.executable, "-X", "utf8", str(Path(__file__).with_name("prepare_observation.py"))]
    help_text = subprocess.check_output([*cli, "--help"], encoding="utf8")
    assert "--trial-html" in help_text, "missing generator for the four-round field trial"
    subprocess.run([*cli, "--jar", str(JAR), "--trial-html", str(output)], check=True, timeout=180)
    assert hashlib.sha256(JAR.read_bytes()).hexdigest() in output.read_text(encoding="utf8")
    return output


@pytest.fixture
def trial(browser, sheet):
    page = browser.new_page(viewport={"width": 390, "height": 844})
    errors = []
    page.on("pageerror", lambda err: errors.append(str(err)))
    page.set_default_timeout(4000)
    page.goto(sheet.as_uri())
    yield page
    page.close()
    assert not errors


def record(page, answers, outcome="独立完成", role="排课教师"):
    if page.locator("#role").is_enabled():
        page.select_option("#role", label=role)
    page.click("#start")
    expect(page.locator("#round")).to_be_disabled()
    expect(page.locator("#save")).to_be_disabled()
    page.click("#stop")
    for i, value in enumerate(answers):
        page.locator("[data-time]").nth(i).fill(value)
    page.select_option("#outcome", label=outcome)
    page.click("#save")


def csv_rows(page):
    with page.expect_download() as output:
        page.click("#download")
    with output.value.path().open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


X = ["10:30", "07:30", "10:45"]
Y = ["16:30", "13:30", "16:45"]


def test_real_api_grid_and_recording_order_are_independent_of_observed_answers(trial):
    p = trial
    expect(p.locator("#start")).to_be_disabled()
    expect(p.locator("#download")).to_be_disabled()
    for index, answers in enumerate([X, Y, X, Y]):
        expect(p.locator("#round")).to_have_value(str(index))
        record(p, answers)
        if index < 3:
            expect(p.locator("#summary")).not_to_contain_text("用时差")
        if index == 0:
            p.reload()
            expect(p.locator("#role")).to_be_disabled()
    rows = csv_rows(p)
    assert [(r["人员"], r["样本"], r["方法"]) for r in rows] == [
        ("P01", "X", "逐次试排"), ("P01", "Y", "时段建议"),
        ("P02", "X", "时段建议"), ("P02", "Y", "逐次试排")]
    for row, answers in zip(rows, (X, Y, X, Y)):
        assert row["预期起点"] == row["实际起点"] == "、".join(answers)
        assert row["冲突漏检数"] == "0" and row["判定"] == "正确"
        assert row["包摘要"] == hashlib.sha256(JAR.read_bytes()).hexdigest()
        assert float(row["用时秒"]) > 0
    expect(p.locator("#progress")).to_contain_text("4 / 4")
    expect(p.locator("#summary")).to_contain_text("用时差")
    for width in (320, 390, 1366):
        p.set_viewport_size({"width": width, "height": 800})
        assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_a_new_observation_sheet_does_not_mix_previous_records(trial, sheet, tmp_path):
    p = trial
    record(p, X, role="自动演练")
    data = json.loads(p.locator("#fixture").text_content())
    assert data["sheetId"]
    previous = sheet.read_text(encoding="utf-8")
    new = tmp_path / "第二组.html"
    new.write_text(previous.replace(data["sheetId"], "second-sheet"), encoding="utf-8")
    p.goto(new.as_uri())
    expect(p.locator("#progress")).to_contain_text("0 / 4")
    expect(p.locator("#download")).to_be_disabled()


def test_misses_distinguish_wrong_order_duplicates_interruptions_and_retries(trial):
    p = trial
    record(p, ["09:00", "09:00", "09:15"], role="同学代测")
    record(p, list(reversed(Y)))
    record(p, [], "中断")
    record(p, Y, "协助完成")
    p.select_option("#round", "0")
    record(p, X)
    rows = csv_rows(p)
    assert len(rows) == 5 and rows[-1]["次数"] == "2"
    assert rows[0]["冲突漏检数"] == "2" and "重复" in rows[0]["判定"]
    assert "第2周" in rows[0]["冲突明细"]
    assert rows[1]["判定"] == "顺序不符" and rows[1]["冲突漏检数"] == "0"
    assert rows[2]["冲突漏检数"] == "无法判定" and rows[2]["结果"] == "中断"
    assert rows[3]["结果"] == "协助完成"
    assert rows[4]["身份"] == "同学代测"
    expect(p.locator("#summary")).not_to_contain_text("用时差")


def test_each_participant_starts_with_x_and_answers_stay_hidden_while_timing(trial):
    p = trial
    rounds = p.locator("#round")
    first_y = rounds.locator('option[value="1"]')
    second_y = rounds.locator('option[value="3"]')
    # Playwright 1.58 can report the enabled select's state for a disabled option.
    expect(first_y).to_have_js_property("disabled", True)
    expect(second_y).to_have_js_property("disabled", True)
    rounds.press("ArrowDown")
    expect(rounds).to_have_value("2")
    rounds.press("ArrowUp")
    expect(rounds).to_have_value("0")
    record(p, X, role="自动演练")
    expect(first_y).to_have_js_property("disabled", False)
    expect(second_y).to_have_js_property("disabled", True)
    expect(rounds).to_have_value("1")
    p.locator("#review summary").click()
    p.click("#start")
    expect(p.locator("#review")).to_be_hidden()
    expect(p.locator("#download")).to_be_disabled()
    expect(p.locator("#report")).to_be_disabled()
    p.click("#stop")
    expect(p.locator("#review")).to_be_hidden()
    p.select_option("#outcome", label="未完成")
    p.locator("[data-time]").first.fill("13:22")
    p.click("#save")
    assert csv_rows(p)[1]["冲突漏检数"] == "无法判定"
    with p.expect_download() as output:
        p.click("#report")
    report = output.value.path().read_text(encoding="utf-8")
    assert "自动演练" in report and "13:22" in report and "另行预检" in report
    assert "用时差" not in report
