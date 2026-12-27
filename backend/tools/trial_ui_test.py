"""T01. Exercise the generated local recording sheet without using any participant data."""
import csv
import hashlib
import json
import subprocess
import sys
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from playwright.sync_api import expect

from e2e_test import browser  # noqa: F401
from local_test_server import JAR
from prepare_observation import write_trial
import review_observation


@pytest.fixture(scope="module")
def sheet(tmp_path_factory):
    output = tmp_path_factory.mktemp("trial") / "模拟试用.html"
    cli = [sys.executable, "-X", "utf8", "-B", str(Path(__file__).with_name("prepare_observation.py"))]
    help_text = subprocess.check_output([*cli, "--help"], encoding="utf8")
    assert "--trial-html" in help_text, "missing generator for the four-round field trial"
    # Exercise field-mode UI with synthetic entries in a disposable browser context only.
    subprocess.run([*cli, "--jar", str(JAR), "--trial-html", str(output), "--serve"],
                   input=b"\n", check=True, timeout=180)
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


def record(page, answers, outcome="独立完成", role="排课教师", *, elapsed_ms=None, minute=None):
    if minute is not None:
        # Give mocked stopwatch readings corresponding wall-clock intervals between saves.
        page.clock.set_fixed_time(datetime(2026, 12, 23, 9, minute, tzinfo=timezone.utc))
    if page.locator("#role").is_enabled():
        page.select_option("#role", label=role)
    if elapsed_ms is not None:
        # Playwright's installed clock defines its own now(), native browsers inherit it.
        page.evaluate("""() => {
            window.__trialNow = Object.getOwnPropertyDescriptor(performance, 'now');
            performance.now = () => 0;
        }""")
    page.click("#start")
    expect(page.locator("#round")).to_be_disabled()
    expect(page.locator("#save")).to_be_disabled()
    if elapsed_ms is not None:
        page.evaluate("ms => { performance.now = () => ms; }", elapsed_ms)
    page.click("#stop")
    if elapsed_ms is not None:
        page.evaluate("""() => {
            if (window.__trialNow) Object.defineProperty(performance, 'now', window.__trialNow);
            else delete performance.now;
            delete window.__trialNow;
        }""")
    for i, value in enumerate(answers):
        page.locator("[data-time]").nth(i).fill(value)
    page.select_option("#outcome", label=outcome)
    page.click("#save")


def download_csv(page):
    with page.expect_download() as output:
        page.click("#download")
    return output.value.path()


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def csv_rows(page):
    return read_csv(download_csv(page))


def report_text(page):
    with page.expect_download() as output:
        page.click("#report")
    return output.value.path().read_text(encoding="utf-8")


X = ["10:30", "07:30", "10:45"]
Y = ["16:30", "13:30", "16:45"]


def test_real_api_grid_and_recording_order_are_independent_of_observed_answers(trial, sheet):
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
    path = download_csv(p)
    rows = read_csv(path)
    offline = review_observation.review(sheet, path)
    assert "可比较 2 / 2 组" in offline and "时钟异常待核" not in offline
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
    expect(p.locator("#fieldCount")).to_contain_text("排课人员首测 2 / 4 轮 · 可比较 0 / 2 组")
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
    report = report_text(p)
    assert "自动演练" in report and "13:22" in report and "另行预检" in report
    assert "用时差" not in report


def test_paired_differences_are_reproducible_from_csv_in_both_directions(trial, sheet):
    p = trial
    for minute, (answers, ms) in enumerate(zip((X, Y, X, Y), (12010, 7770, 7340, 6280))):
        record(p, answers, elapsed_ms=ms, minute=minute)
    p.reload()
    path = download_csv(p)
    rows = read_csv(path)
    offline = review_observation.review(sheet, path)
    report = report_text(p)
    assert "排课人员首测 4 / 4 轮 · 可比较 2 / 2 组" in report and "不能据此推算" in report
    assert {r["首测筛选"] for r in rows} == {"已配对"}
    for manual, smart in ((0, 2), (3, 1)):
        a, b = rows[manual], rows[smart]
        diff = Decimal(a["用时秒"]) - Decimal(b["用时秒"])
        direction = "少用" if diff > 0 else "多用"
        line = (f'{a["样本"]} 用时差　{a["人员"]} 逐次试排 {a["用时秒"]} 秒 − '
                f'{b["人员"]} 时段建议 {b["用时秒"]} 秒 = {diff} 秒。时段建议{direction}{abs(diff)} 秒。')
        assert line in report and line in offline and line in p.locator("#summary").text_content()


def test_missing_round_and_first_misses_survive_successful_retry(trial, sheet):
    p = trial
    record(p, ["09:00", "09:00", "09:15"], minute=0)
    p.select_option("#round", "0")
    record(p, X, minute=1)
    record(p, Y, elapsed_ms=10000, minute=2)
    record(p, X, minute=3)
    partial = report_text(p)
    assert "排课人员首测 3 / 4" in partial and "P02 Y（缺记录）" in partial
    assert "用时差" not in partial
    record(p, Y, elapsed_ms=10000, minute=4)
    p.reload()
    report = report_text(p)
    assert "逐次试排首测 2 轮，独立答对 1 轮。2 轮可判定，漏检 2 个起点" in report
    assert "含重测 1 条" in report and "X 不计时差。P01 有冲突、重复" in report
    assert "可比较 1 / 2 组" in report and "Y 用时差" in report and "用时相同" in report
    path = download_csv(p)
    offline = review_observation.review(sheet, path)
    assert "X 不计时差。P01 有冲突、重复" in offline and "漏检 2 个起点" in offline
    assert "可比较 1 / 2 组" in offline and "Y 用时差" in offline and "用时相同" in offline
    assert [r["首测筛选"] for r in read_csv(path)] == [
        "有冲突、重复", "重测", "已配对", "本轮符合，未配对", "已配对"]


def test_reload_preserves_interruption_and_restores_stopped_draft(trial, sheet):
    p = trial
    p.select_option("#role", label="教务排课人员")
    p.click("#start")
    p.once("dialog", lambda dialog: dialog.accept())
    p.reload()
    expect(p.locator("#error")).to_contain_text("已保留为中断")
    first = csv_rows(p)[0]
    assert (first["结果"], first["用时秒"], first["冲突漏检数"]) == ("中断", "未停表", "无法判定")
    p.click("#start")
    p.click("#stop")
    clock = p.locator("#clock").text_content()
    p.locator("[data-time]").first.fill("13:22")
    p.select_option("#outcome", label="协助完成")
    p.once("dialog", lambda dialog: dialog.accept())
    p.reload()
    expect(p.locator("#clock")).to_have_text(clock)
    expect(p.locator("#review")).to_be_hidden()
    expect(p.locator("#report")).to_be_disabled()
    expect(p.locator("#round")).to_have_value("1")
    expect(p.locator("[data-time]").first).to_have_value("13:22")
    expect(p.locator("#outcome")).to_have_value("协助完成")
    p.click("#save")
    record(p, X)
    record(p, Y)
    record(p, X)
    report = report_text(p)
    assert "X 不计时差。P01 中断" in report and "Y 不计时差。P01 协助完成" in report
    assert report.count("1 轮漏检无法判定") == 2 and "用时差" not in report
    path = download_csv(p)
    offline = review_observation.review(sheet, path)
    assert "未停表" in offline and "时钟异常待核" not in offline and "用时差" not in offline
    assert [r["次数"] for r in read_csv(path)] == ["1", "1", "1", "1", "2"]


def test_practice_sheet_never_counts_as_field_even_with_staff_role(trial, tmp_path):
    p = trial
    data = json.loads(p.locator("#fixture").text_content())
    practice = tmp_path / "演练表.html"
    write_trial(practice, data["sha"], data["samples"])
    p.goto(practice.as_uri())
    expect(p.locator("#mode")).to_contain_text("--serve")
    for answers in (X, Y, X, Y):
        record(p, answers)
    expect(p.locator("#fieldCount")).to_contain_text("0 / 4")
    report = report_text(p)
    assert "演练表" in report and "用时差" not in report
    path = download_csv(p)
    offline = review_observation.review(practice, path)
    assert "排课人员首测 0 / 4 轮" in offline and "用时差" not in offline
    assert {r["记录用途"] for r in read_csv(path)} == {"演练表"}


def test_restore_rechecks_answers_and_rejects_mixed_or_misordered_attempts(trial):
    p = trial
    record(p, ["09:00"])
    record(p, Y)
    key = p.evaluate("storageKey")
    saved = p.evaluate("key => sessionStorage.getItem(key)", key)

    def restore(rows):
        p.evaluate("([key, data]) => sessionStorage.setItem(key, JSON.stringify(data))",
                   [key, {"rows": rows, "draft": None}])
        p.reload()

    rows = json.loads(saved)["rows"]
    rows[0].update(verdict="正确", missed=0)
    restore(rows)
    first = csv_rows(p)[0]
    assert first["冲突漏检数"] == "1" and first["判定"] != "正确"
    for changed in (list(reversed(rows)), [rows[0], dict(rows[1], role="自动演练")],
                    [rows[0], dict(rows[1], source="另一个包")], [dict(rows[0], attempt=2)]):
        restore(changed)
        expect(p.locator("#error")).to_contain_text("暂停记录与统计")
        expect(p.locator("#start")).to_be_disabled()
        expect(p.locator("#report")).to_be_disabled()
        assert p.evaluate("key => JSON.parse(sessionStorage.getItem(key)).rows", key) == changed


@pytest.mark.parametrize("blocked_key", ["storageKey", "currentKey"])
def test_temporary_read_failure_preserves_first_attempt_until_reload(trial, blocked_key):
    p = trial
    record(p, X, elapsed_ms=12500)
    snapshot = "[sessionStorage.getItem(storageKey), sessionStorage.getItem(currentKey)]"
    saved = p.evaluate(snapshot)
    p.evaluate("key => sessionStorage.setItem('blockOnce', key)", p.evaluate(blocked_key))
    p.add_init_script("""(() => {
        const blocked = sessionStorage.getItem('blockOnce');
        if (!blocked) return;
        sessionStorage.removeItem('blockOnce');
        const read = Storage.prototype.getItem;
        Storage.prototype.getItem = function(key) {
            if (key !== blocked) return read.call(this, key);
            Storage.prototype.getItem = read;
            throw new DOMException('blocked', 'SecurityError');
        };
    })()""")
    p.reload()
    expect(p.locator("#error")).to_contain_text("恢复存储权限后")
    for control in ("round", "role", "start", "stop", "save", "clear", "download", "report"):
        expect(p.locator("#" + control)).to_be_disabled()
    assert p.evaluate(snapshot) == saved

    p.reload()
    expect(p.locator("#error")).to_be_empty()
    expect(p.locator("#progress")).to_contain_text("1 / 4")
    expect(p.locator("#round")).to_have_value("1")
    record(p, Y)
    first, second = csv_rows(p)
    assert (first["样本"], first["次数"], first["实际起点"], first["用时秒"]) == (
        "X", "1", "、".join(X), "12.50")
    assert (second["样本"], second["次数"]) == ("Y", "1")


def test_failed_write_warns_before_leaving_and_never_turns_a_saved_answer_into_interruption(trial):
    p = trial
    p.select_option("#role", label="排课教师")
    p.click("#start")
    assert p.evaluate("JSON.parse(sessionStorage.getItem(storageKey)).draft.seconds") is None
    p.evaluate("""() => {
        Storage.prototype.setItem = () => { throw new DOMException("full", "QuotaExceededError"); };
    }""")
    p.click("#stop")
    for i, time in enumerate(X):
        p.locator("[data-time]").nth(i).fill(time)
    p.select_option("#outcome", label="独立完成")
    p.click("#save")
    expect(p.locator("#storageWarning")).to_contain_text("暂存失败")
    expect(p.locator("#storageWarning")).to_contain_text("导出")
    assert csv_rows(p)[0]["判定"] == "正确"
    dialogs = []

    def accept_warning(dialog):
        dialogs.append(dialog.type)
        dialog.accept()

    p.once("dialog", accept_warning)
    p.reload()
    assert dialogs == ["beforeunload"]
    expect(p.locator("#error")).to_contain_text("暂存失败")
    expect(p.locator("#start")).to_be_disabled()
    expect(p.locator("#report")).to_be_disabled()
    expect(p.locator("#rows")).not_to_contain_text("中断")


def test_resume_after_temporary_storage_failure(trial):
    p = trial
    p.select_option("#role", label="排课教师")
    p.click("#start")
    p.evaluate("""() => {
        const write = Storage.prototype.setItem;
        Storage.prototype.setItem = () => {
            Storage.prototype.setItem = write;
            throw new DOMException("blocked", "SecurityError");
        };
    }""")
    p.click("#stop")
    expect(p.locator("#storageWarning")).to_contain_text("暂存失败")
    p.select_option("#outcome", label="未完成")
    p.click("#save")
    expect(p.locator("#storageWarning")).to_be_empty()
    p.reload()
    assert csv_rows(p)[0]["结果"] == "未完成"


def test_running_draft_with_outcome_or_answers_is_rejected_without_overwriting(trial):
    p = trial
    p.select_option("#role", label="排课教师")
    p.click("#start")
    stored = p.evaluate("JSON.parse(sessionStorage.getItem(storageKey))")
    p.once("dialog", lambda dialog: dialog.accept())
    for outcome, answers in (("独立完成", X), ("未完成", []), ("", X), ("", [""])):
        stored["draft"].update(outcome=outcome, answers=answers)
        p.evaluate("data => sessionStorage.setItem(storageKey, JSON.stringify(data))", stored)
        p.reload()
        expect(p.locator("#error")).to_contain_text("暂停记录与统计")
        expect(p.locator("#start")).to_be_disabled()
        expect(p.locator("#report")).to_be_disabled()
        assert p.evaluate("JSON.parse(sessionStorage.getItem(storageKey))") == stored
