"""Synthetic T01 inputs only. Neither a running application nor participant data is needed."""
import csv
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

import pytest

from prepare_observation import write_trial
import review_observation as review


HEADER = ("人员 样本 方法 身份 次数 记录时间UTC 用时秒 结果 实际起点 预期起点 冲突漏检数 "
          "冲突明细 判定 浏览器 包摘要 生成时工作区版本 记录表编号 记录用途 首测筛选").split()
X = "10:30、07:30、10:45"
Y = "16:30、13:30、16:45"


def sample(hour, expected):
    def clock(offset):
        minutes = hour * 60 + offset
        return f"{minutes // 60:02d}:{minutes % 60:02d}"

    grid = {clock(d): [2] if abs(d) < 90 else [] for d in range(-180, 181, 15)}
    return dict(start=clock(0), end=clock(90), grid=grid, expected=expected.split("、"))


@pytest.fixture(scope="module")
def fixture_html(tmp_path_factory):
    sheet = tmp_path_factory.mktemp("source") / "原表.html"
    samples = {"X": sample(9, X), "Y": sample(15, Y)}
    # Use the real generator, including its git metadata and fresh sheet number.
    write_trial(sheet, "b" * 64, samples, field=True)
    return sheet.read_text(encoding="utf-8")


@pytest.fixture
def inputs(tmp_path, fixture_html):
    sheet = tmp_path / "原表.html"
    sheet.write_text(fixture_html, encoding="utf-8")
    data = json.loads(fixture_html.split('<script id="fixture" type="application/json">')[1].split("</script>")[0])
    rows = []
    for i, (person, task, method, role, seconds, answer) in enumerate([
        ("P01", "X", "逐次试排", "排课教师", "12.01", X),
        ("P01", "Y", "时段建议", "排课教师", "7.77", Y),
        ("P02", "X", "时段建议", "教务排课人员", "7.34", X),
        ("P02", "Y", "逐次试排", "教务排课人员", "6.28", Y),
    ]):
        rows.append(dict(zip(HEADER, [
            person, task, method, role, "1", f"2026-12-23T09:0{i}:00.000Z", seconds, "独立完成",
            answer, answer, "0", "—", "正确", "Edg/142.0.0.0", data["sha"], data["checkout"],
            data["sheetId"], "现场表（待核实身份）", "已配对",
        ], strict=True)))
    return sheet, rows


def export(sheet, rows, header=HEADER):
    path = sheet.with_suffix(".csv")
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle, quoting=csv.QUOTE_ALL)
        writer.writerow(header)
        writer.writerows(row.values() for row in rows)
    return path


def command(sheet, path, output):
    return subprocess.run([sys.executable, "-I", "-S", "-O", "-X", "utf8", review.__file__,
                           "--sheet", sheet, "--csv", path, "--output", output],
                          capture_output=True, encoding="utf-8", timeout=15)


def test_generator_preserves_original_sheet_even_when_name_taken_after_preflight(inputs, tmp_path):
    sheet, _ = inputs
    original = sheet.read_bytes()
    # The CLI should spot the collision before loading the JAR or starting a JVM.
    jar = tmp_path / "unused.jar"
    jar.write_bytes(b"not an application")
    cli = Path(__file__).with_name("prepare_observation.py")
    result = subprocess.run([sys.executable, "-B", "-X", "utf8", cli, "--jar", jar,
                             "--trial-html", sheet, "--serve"], input="", capture_output=True,
                            encoding="utf-8", timeout=15)
    assert result.returncode == 2 and "已存在" in result.stderr and "新文件名" in result.stderr
    assert sheet.read_bytes() == original
    # The final write must remain exclusive even if the earlier CLI check was bypassed.
    with pytest.raises(FileExistsError):
        write_trial(sheet, "c" * 64, {"X": sample(9, X), "Y": sample(15, Y)})
    assert sheet.read_bytes() == original


def test_cli_no_site_packages_or_assertions_and_no_overwrite(inputs, tmp_path):
    sheet, rows = inputs
    path = export(sheet, rows)
    output = tmp_path / "复核" / "结果.md"
    result = command(sheet, path, output)
    assert result.returncode == 0, result.stderr
    text = output.read_text(encoding="utf-8")
    assert "X 用时差" in text and "4.67 秒" in text
    assert "Y 用时差" in text and "-1.49 秒" in text
    assert "不能证明" in text and "待核实身份" in text
    for file in (sheet, path, output):
        original = file.read_bytes()
        if file != output:
            assert sha256(original).hexdigest() in text
        assert command(sheet, path, file).returncode != 0
        assert file.read_bytes() == original
    rows[0]["实际起点"] = "09:00、09:15、09:30"
    bad = tmp_path / "虚报.md"
    failed = command(sheet, export(sheet, rows), bad)
    assert failed.returncode != 0 and "第 2 行" in failed.stderr and not bad.exists()


def test_failed_first_attempt_survives_correct_retry_and_equal_times(inputs):
    sheet, rows = inputs
    retry = dict(rows[0], 次数="2", 首测筛选="重测", 记录时间UTC="2026-12-23T09:04:00.000Z")
    rows[0].update(实际起点="09:00、09:15、09:00", 冲突漏检数="2", 判定="有冲突、重复",
                   冲突明细="09:00 第2周、09:15 第2周", 首测筛选="有冲突、重复")
    rows[2]["首测筛选"] = "本轮符合，未配对"
    rows[3]["用时秒"] = rows[1]["用时秒"]
    text = review.review(sheet, export(sheet, [*rows, retry]))
    assert "X 不计时差" in text and "有冲突、重复" in text and "重测 1 条" in text
    assert "Y 用时差" in text and "用时相同" in text
    assert "漏检 2 个起点" in text and "1 / 2 组" in text


def test_conflict_in_both_weeks_counts_once_and_p02_can_start_first(inputs):
    sheet, rows = inputs
    replace(sheet, '"09:15": [2]', '"09:15": [1, 2]')
    rows[0].update(实际起点="09:15", 判定="有冲突、少报", 冲突明细="09:15 第1、2周",
                   冲突漏检数="1", 首测筛选="有冲突、少报")
    rows[2]["首测筛选"] = "本轮符合，未配对"
    order = [rows[2], rows[0], rows[3], rows[1]]
    for i, row in enumerate(order):
        row["记录时间UTC"] = f"2026-12-23T09:0{i}:00.000Z"
    text = review.review(sheet, export(sheet, order))
    assert "漏检 1 个起点" in text and "X 不计时差" in text and "Y 用时差" in text


def test_shared_noon_slot_requires_same_conflict_weeks(inputs):
    sheet, rows = inputs
    replace(sheet, '"12:00": []', '"12:00": [1]')
    with pytest.raises(ValueError, match="12:00"):
        review.review(sheet, export(sheet, rows))


def test_stopwatch_exceeding_wall_interval_holds_only_affected_sample(inputs):
    sheet, rows = inputs
    rows[1]["用时秒"] = "3600.00"
    text = review.review(sheet, export(sheet, rows))
    assert "第 3 行" in text and "时钟异常待核" in text and "3600.00" in text
    assert "Y 不计时差" in text and "Y 用时差" not in text
    assert "X 用时差" in text and "可比较 1 / 2 组" in text
    rows[1]["首测筛选"] = "重测"
    with pytest.raises(ValueError, match="首测筛选"):
        review.review(sheet, export(sheet, rows))


def test_allow_centisecond_rounding_and_no_lower_bound_on_first_row(inputs):
    sheet, rows = inputs
    rows[0]["用时秒"] = "3600.00"
    rows[1].update(用时秒="60.00", 记录时间UTC="2026-12-23T09:00:59.995Z")
    text = review.review(sheet, export(sheet, rows))
    assert "时钟异常待核" not in text and "可比较 2 / 2 组" in text


def test_unknown_time_and_off_grid_are_not_zero_misses(inputs):
    sheet, rows = inputs
    rows[0].update(实际起点="", 用时秒="未停表", 结果="中断", 冲突漏检数="无法判定",
                   判定="少报", 首测筛选="中断")
    rows[1].update(实际起点="15:00、13:22", 结果="协助完成", 冲突漏检数="无法判定",
                   冲突明细="15:00 第2周", 判定="超出候选范围，需另行预检、有冲突、少报", 首测筛选="协助完成")
    for row in rows[2:]:
        row["首测筛选"] = "本轮符合，未配对"
    text = review.review(sheet, export(sheet, rows))
    assert "未停表" in text and "中断" in text and "协助完成" in text
    assert text.count("1 轮漏检无法判定") == 2
    assert "15:00 第2周" in text and "用时差" not in text


@pytest.mark.parametrize("answer,verdict", [
    ("07:30、10:30、10:45", "顺序不符"),
    ("10:30、07:30、11:00", "非最近三项"),
    ("10:30、07:30", "少报"),
])
def test_correctness_requires_all_three_nearest_in_order(inputs, answer, verdict):
    sheet, rows = inputs
    rows[0].update(实际起点=answer, 判定=verdict, 首测筛选=verdict)
    rows[2]["首测筛选"] = "本轮符合，未配对"
    text = review.review(sheet, export(sheet, rows))
    assert "X 不计时差" in text and verdict in text and "Y 用时差" in text


def test_incomplete_field_requires_all_four_before_pairing(inputs):
    sheet, rows = inputs
    for row in rows:
        row["首测筛选"] = "本轮符合，未配对"
    partial = review.review(sheet, export(sheet, rows[:3]))
    assert "3 / 4" in partial and "P02 Y" in partial and "缺记录" in partial
    assert "用时差" not in partial
    rows[0].update(用时秒="0.00", 首测筛选="用时无效")
    rows[1]["首测筛选"] = rows[3]["首测筛选"] = "已配对"
    text = review.review(sheet, export(sheet, rows))
    assert "X 不计时差" in text and "用时无效" in text and "Y 用时差" in text


@pytest.mark.parametrize("role", ["自动演练", "同学代测"])
def test_substitute_never_counts_as_staff(inputs, role):
    sheet, rows = inputs
    for r in rows[:2]:
        r.update(身份=role, 首测筛选=role)
    for r in rows[2:]:
        r["首测筛选"] = "本轮符合，未配对"
    text = review.review(sheet, export(sheet, rows))
    assert "2 / 4" in text and "0 / 2" in text and role in text and "用时差" not in text


def test_practice_with_staff_roles_never_counts_as_field(inputs):
    sheet, rows = inputs
    replace(sheet, '"field": true', '"field": false')
    path = export(sheet, rows)
    with pytest.raises(ValueError, match="记录用途"):
        review.review(sheet, path)
    for r in rows:
        r.update(记录用途="演练表", 首测筛选="演练表")
    text = review.review(sheet, export(sheet, rows))
    assert "0 / 4" in text and "0 / 2" in text and "用时差" not in text


@pytest.mark.parametrize("checkout", ["无 Git 信息", "c" * 40, "d" * 64 + "（本地有修改）"])
def test_original_build_metadata_preserved_even_without_git(inputs, checkout):
    sheet, rows = inputs
    replace(sheet, json.dumps(rows[0]["生成时工作区版本"], ensure_ascii=False), json.dumps(checkout))
    for row in rows:
        row["生成时工作区版本"] = checkout
    assert checkout in review.review(sheet, export(sheet, rows))


@pytest.mark.parametrize("key,value", [
    ("记录表编号", "0" * 32), ("包摘要", "0" * 63), ("生成时工作区版本", "main | false"),
])
def test_malformed_metadata_rejected_even_if_both_inputs_match(inputs, key, value):
    sheet, rows = inputs
    replace(sheet, rows[0][key], value)
    for row in rows:
        row[key] = value
    with pytest.raises(ValueError, match="原表"):
        review.review(sheet, export(sheet, rows))


@pytest.mark.parametrize("key,value", [
    ("记录表编号", "a" * 32), ("包摘要", "d" * 64), ("生成时工作区版本", "e" * 40),
    ("记录用途", "演练表"), ("身份", "同学代测"), ("身份", "教务人员"), ("次数", "2"),
    ("方法", "逐次试排"), ("人员", "P03"), ("样本", "Z"), ("浏览器", "<script>"),
    ("记录时间UTC", "2026-02-30T09:00:00.000Z"), ("记录时间UTC", "2025-03-04T09:00:00.000Z"),
    ("用时秒", "未停表"), ("用时秒", "-0.01"), ("用时秒", "NaN"), ("用时秒", "1.234"),
    ("用时秒", "1e9"), ("用时秒", "90071992547409.92"), ("结果", "通过"), ("实际起点", ""),
    ("实际起点", Y + "、17:00"), ("实际起点", "24:00"), ("预期起点", X),
    ("冲突漏检数", "1"), ("冲突明细", "09:00 第2周"), ("判定", "少报"), ("首测筛选", "重测"),
])
def test_reject_changed_columns_and_inconsistent_history(inputs, key, value):
    sheet, rows = inputs
    rows[1][key] = value
    with pytest.raises(ValueError, match="第 3 行"):
        review.review(sheet, export(sheet, rows))


def test_y_before_x_missing_retry_duplicate_header_and_extra_fields(inputs):
    sheet, rows = inputs
    with pytest.raises(ValueError, match="先.*X"):
        review.review(sheet, export(sheet, rows[1:]))
    with pytest.raises(ValueError, match="次数"):
        review.review(sheet, export(sheet, rows + [dict(rows[-1], 次数="3")]))
    with pytest.raises(ValueError, match="表头"):
        review.review(sheet, export(sheet, rows, HEADER[:-1] + ["判定"]))
    with pytest.raises(ValueError, match="记录"):
        review.review(sheet, export(sheet, []))
    rows[-1]["额外"] = "x"
    with pytest.raises(ValueError, match="列"):
        review.review(sheet, export(sheet, rows))


def replace(sheet: Path, before, after):
    html = sheet.read_text(encoding="utf-8")
    assert before in html
    sheet.write_text(html.replace(before, after, 1), encoding="utf-8")


@pytest.mark.parametrize("before,after", [
    ('"field": true', '"field": "false"'),
    ('"field": true', '"field": false, "field": true'),
    ('"09:00": [2]', '"09:00": [1]'),
    ('"09:15": [2]', '"09:15": [true]'),
    ('"09:15": [2]', '"09:15": [1, 1]'),
    ('"06:00": []', '"06:01": []'),
    ('"10:30": []', '"10:30": [2]'),
    ('"expected": ["10:30"', '"expected": ["07:00"'),
    ('</html>', '<script id="fixture" type="application/json">{}</script></html>'),
])
def test_sheet_metadata_grid_and_expected_values_checked_before_csv(inputs, before, after):
    sheet, rows = inputs
    replace(sheet, before, after)
    with pytest.raises(ValueError):
        review.review(sheet, export(sheet, rows))
