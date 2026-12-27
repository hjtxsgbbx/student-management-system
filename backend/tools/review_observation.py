"""离线复算 T01 排课交叉试用 CSV，生成待人工核实的 Markdown。仅使用 Python 标准库。"""
import argparse
from collections import Counter
import csv
from dataclasses import dataclass
from datetime import datetime, timedelta
from hashlib import sha256
from html.parser import HTMLParser
import io
import json
from pathlib import Path
import re


HEADER = ("人员 样本 方法 身份 次数 记录时间UTC 用时秒 结果 实际起点 预期起点 冲突漏检数 "
          "冲突明细 判定 浏览器 包摘要 生成时工作区版本 记录表编号 记录用途 首测筛选").split()
METHODS = ("逐次试排", "时段建议")
PAIRS = {"X": ("P01", "P02"), "Y": ("P02", "P01")}
PLAN = {(who, sample): method for sample, pair in PAIRS.items() for who, method in zip(pair, METHODS)}
STAFF = ("排课教师", "教务排课人员")
TIME = re.compile(r"(?:[01]\d|2[0-3]):[0-5]\d(?::[0-5]\d(?:\.\d{1,3})?)?", re.ASCII)


def require(condition, message):
    if not condition:
        raise ValueError(message)


class FixtureReader(HTMLParser):
    """Read only the generator's inert application/json element, never evaluate scripts."""

    def __init__(self):
        super().__init__()
        self.reading = False
        self.raw = None

    def handle_starttag(self, tag, attrs):
        if ("id", "fixture") in attrs:
            require(self.raw is None and tag == "script" and len(attrs) == 2
                    and ("type", "application/json") in attrs, "原表 fixture 重复或格式异常")
            self.raw = ""
            self.reading = True

    def handle_data(self, data):
        if self.reading:
            self.raw += data

    def handle_endtag(self, tag):
        if tag == "script":
            self.reading = False


def unique_keys(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "原表 JSON 含重复字段")
    return obj


def clock(minutes):
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def check_grid(sample, data, start):
    require(isinstance(data, dict) and data.keys() == {"start", "end", "grid", "expected"}
            and data["start"] == clock(start) and data["end"] == clock(start + 90),
            f"{sample} 样本或时段不符")
    grid = data["grid"]
    offsets = range(-180, 181, 15)
    require(isinstance(grid, dict) and grid.keys() == {clock(start + d) for d in offsets},
            f"{sample} 应有 25 个候选起点")
    for time, weeks in grid.items():
        require(isinstance(weeks, list) and all(type(w) is int for w in weeks)
                and weeks in ([], [1], [2], [1, 2]), f"{sample} {time} 冲突周次异常")
    require(grid[clock(start)] == [2], f"{sample} 初始时段应仅第 2 周冲突")
    ranked = sorted(offsets, key=lambda d: (abs(d), -d))
    nearest = [clock(start + d) for d in ranked if not grid[clock(start + d)]][:3]
    require(nearest == [clock(start + d) for d in (90, -90, 105)] and data["expected"] == nearest,
            f"{sample} 网格重算的前三项与试用方案或原表不符")
    return "、".join(nearest)


def read_sheet(html):
    reader = FixtureReader()
    reader.feed(html)
    reader.close()
    require(reader.raw and not reader.reading, "原表缺少完整的 fixture 数据")
    data = json.loads(reader.raw, object_pairs_hook=unique_keys)
    require(isinstance(data, dict) and data.keys() == {"samples", "sha", "checkout", "sheetId", "field"}
            and type(data["field"]) is bool, "原表字段或用途不符")
    for key, pattern in [
        ("sheetId", r"[0-9a-f]{12}4[0-9a-f]{3}[89ab][0-9a-f]{15}"),
        ("sha", r"[0-9a-f]{64}"),
        ("checkout", r"无 Git 信息|[0-9a-f]{40}(?:[0-9a-f]{24})?(?:（本地有修改）)?"),
    ]:
        require(isinstance(data[key], str) and re.fullmatch(pattern, data[key]), f"原表 {key} 不符")
    samples = data["samples"]
    require(isinstance(samples, dict) and samples.keys() == PAIRS.keys(), "原表应含 X、Y 两个样本")
    expected = {s: check_grid(s, samples[s], h * 60) for s, h in (("X", 9), ("Y", 15))}
    x, y = samples["X"]["grid"], samples["Y"]["grid"]
    for time in x.keys() & y.keys():
        require(x[time] == y[time], f"原表 X、Y 共用起点 {time} 的冲突周次不一致")
    return data, expected


def assess(answers, grid, expected):
    distinct = dict.fromkeys(answers)
    outside = any(t not in grid for t in distinct)
    conflicts = [f"{t} 第{'、'.join(map(str, grid[t]))}周" for t in distinct if grid.get(t)]
    issues = []
    if outside:
        issues.append("超出候选范围，需另行预检")
    if conflicts:
        issues.append("有冲突")
    if len(distinct) < len(answers):
        issues.append("重复")
    if len(answers) < 3:
        issues.append("少报")
    if not issues and "、".join(answers) != expected:
        issues.append("顺序不符" if set(answers) == set(expected.split("、")) else "非最近三项")
    missed = None if outside or not answers else len(conflicts)
    return missed, "、".join(conflicts) or "—", "、".join(issues) or "正确"


def duration(row):
    seconds = row["用时秒"]
    if seconds == "未停表":
        require(row["结果"] == "中断" and not row["实际起点"], "未停表只能记为无答案的中断")
        return None
    require(re.fullmatch(r"(?:0|[1-9][0-9]{0,13})\.[0-9]{2}", seconds), "用时秒格式异常")
    ticks = int(seconds.replace(".", ""))
    require(ticks < 2**53, "用时秒超出计时范围")
    return ticks


def exclusion(row, field, verdict, ticks):
    if row["次数"] != "1":
        return "重测"
    if not field:
        return "演练表"
    if row["身份"] not in STAFF:
        return row["身份"]
    if row["结果"] != "独立完成":
        return row["结果"]
    if verdict != "正确":
        return verdict
    return "" if ticks else "用时无效"


@dataclass
class Attempt:
    line: int
    row: dict
    ticks: int | None
    missed: int | None
    reason: str
    clock_warning: str


def check_fields(row, expected):
    for key, value in expected.items():
        require(row[key] == value, f"{key}不符，应为 {value}")


def read_attempts(text, data, expected, purpose):
    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    require(next(reader, None) == HEADER, "CSV 表头或字段顺序与 T01 导出不符")
    source = {"记录表编号": data["sheetId"], "包摘要": data["sha"],
              "生成时工作区版本": data["checkout"], "记录用途": purpose}
    roles, counts, attempts = {}, Counter(), []
    previous = None
    for fields in reader:
        try:
            require(len(fields) == len(HEADER), "列数不符")
            row = dict(zip(HEADER, fields))
            check_fields(row, source)
            require(re.fullmatch(r"未识别|(?:Edg|Chrome|Firefox|Version)/[0-9]+(?:\.[0-9]+)*",
                                 row["浏览器"]), "浏览器字段异常")
            source["浏览器"] = row["浏览器"]
            who, sample, role = row["人员"], row["样本"], row["身份"]
            key = (who, sample)
            require(key in PLAN and row["方法"] == PLAN[key], "人员、样本或方法与交叉方案不符")
            require(role in (*STAFF, "同学代测", "自动演练") and roles.setdefault(who, role) == role,
                    "身份无效或同一人变更身份")
            require(sample == "X" or counts[who, "X"], "同一人须先做 X 再做 Y")
            counts[key] += 1
            check_fields(row, {"次数": str(counts[key])})
            at = row["记录时间UTC"]
            try:
                parsed = datetime.strptime(at, "%Y-%m-%dT%H:%M:%S.%fZ")
            except ValueError:
                raise ValueError("记录时间UTC无效") from None
            require(at == parsed.isoformat(timespec="milliseconds") + "Z" and (previous is None or parsed >= previous),
                    "记录时间UTC格式异常或时间倒序")
            require(row["结果"] in ("独立完成", "协助完成", "未完成", "中断"), "结果无效")
            ticks = duration(row)
            warning = ""
            if previous is not None and ticks is not None:
                # Each stopwatch starts after the preceding save. Allow one centisecond for rounding.
                gap_ms = (parsed - previous) // timedelta(milliseconds=1)
                if ticks * 10 > gap_ms + 10:
                    warning = (f"CSV 第 {reader.line_num} 行时钟异常待核。本轮用时 {row['用时秒']} 秒，"
                               f"距上次记录仅 {gap_ms} 毫秒。")
            previous = parsed
            answers = row["实际起点"].split("、") if row["实际起点"] else []
            require(len(answers) <= 3 and all(TIME.fullmatch(t) for t in answers), "实际起点格式异常")
            require(answers or row["结果"] in ("未完成", "中断"), "完成记录缺少实际起点")
            missed, detail, verdict = assess(answers, data["samples"][sample]["grid"], expected[sample])
            check_fields(row, {"预期起点": expected[sample], "冲突漏检数": "无法判定" if missed is None else str(missed),
                               "冲突明细": detail, "判定": verdict})
            reason = exclusion(row, data["field"], verdict, ticks)
            attempts.append(Attempt(reader.line_num, row, ticks, missed, reason, warning))
        except ValueError as exc:
            raise ValueError(f"CSV 第 {reader.line_num} 行 {exc}") from exc
    require(attempts, "CSV 没有记录")
    return attempts


def compare(first, staff, field):
    lines, exported, paired = [], set(), set()
    if not field:
        lines.append("演练表全部排除，不能计入现场统计。")
    elif len(staff) < 4:
        gaps = [f"{who} {s}（{first[who, s].row['身份'] if (who, s) in first else '缺记录'}）"
                for who, s in PLAN if (who, s) not in staff]
        lines.append("四轮排课人员首测未齐，X、Y 均不计时差。待核对 " + "、".join(gaps) + "。")
    else:
        for s, (manual, smart) in PAIRS.items():
            a, b = staff[manual, s], staff[smart, s]
            reasons = [f"{r.row['人员']} {r.reason}" for r in (a, b) if r.reason]
            if not reasons:
                # The browser does not cross-check its wall clock against performance.now().
                exported.add(s)
                reasons = [f"{r.row['人员']} 时钟异常待核" for r in (a, b) if r.clock_warning]
            if reasons:
                lines.append(f"{s} 不计时差。{'、'.join(reasons)}。")
                continue
            paired.add(s)
            diff = a.ticks - b.ticks
            amount = f"{abs(diff) // 100}.{abs(diff) % 100:02d}"
            sign = "-" if diff < 0 else ""
            direction = "用时相同" if not diff else "时段建议" + ("少用" if diff > 0 else "多用") + amount + " 秒"
            lines.append(f"{s} 用时差　{manual} 逐次试排 {a.row['用时秒']} 秒 − {smart} 时段建议 "
                         f"{b.row['用时秒']} 秒 = {sign}{amount} 秒。{direction}。")
    return lines, exported, paired


def review(sheet, csv_path):
    html, raw_csv = sheet.read_bytes(), csv_path.read_bytes()
    data, expected = read_sheet(html.decode("utf-8-sig"))
    purpose = "现场表（待核实身份）" if data["field"] else "演练表"
    attempts = read_attempts(raw_csv.decode("utf-8-sig"), data, expected, purpose)
    first = {(r.row["人员"], r.row["样本"]): r for r in attempts if r.row["次数"] == "1"}
    staff = {k: r for k, r in first.items() if data["field"] and r.row["身份"] in STAFF}
    comparisons, exported, paired = compare(first, staff, data["field"])
    for r in attempts:
        member = r.row["样本"] in exported
        reason = r.reason or ("已配对" if member else "本轮符合，未配对")
        require(r.row["首测筛选"] == reason, f"CSV 第 {r.line} 行 首测筛选不符，应为 {reason}")

    lines = [f"# T01 排课交叉试用离线复算 · {purpose}",
             "仅核对原表与 CSV 的内部一致性。不能证明真人参与、身份、计时或记录完整性，也不能排除两份文件同步改动。",
             f"按申报身份计入的排课人员首测 {len(staff)} / 4 轮，可比较 {len(paired)} / 2 组。"
             f"共 {len(attempts)} 条记录，含重测 {len(attempts)-len(first)} 条。", *comparisons]
    lines.extend(r.clock_warning for r in attempts if r.clock_warning)
    if staff:
        for method in METHODS:
            rows = [r for r in staff.values() if r.row["方法"] == method]
            correct = sum(r.row["结果"] == "独立完成" and r.row["判定"] == "正确" for r in rows)
            known = [r.missed for r in rows if r.missed is not None]
            summary = f"{method}首测 {len(rows)} 轮，独立答对 {correct} 轮。"
            if known:
                summary += f"{len(known)} 轮可判定，漏检 {sum(known)} 个起点。"
            if len(known) < len(rows):
                summary += f"{len(rows)-len(known)} 轮漏检无法判定。"
            lines.append(summary)
    lines += ["## 逐条核对",
              "按原 CSV 行序保留首测及重测。漏检按每轮不同冲突起点计，无答案或包含网格外起点的轮次不并入漏检总数。",
              f"记录表编号 {data['sheetId']}。主持人浏览器 {attempts[0].row['浏览器']}。生成时工作区版本 {data['checkout']}。",
              f"原表登记的 JAR SHA-256　{data['sha']}",
              f"HTML SHA-256　{sha256(html).hexdigest()}", f"CSV SHA-256　{sha256(raw_csv).hexdigest()}"]
    columns = HEADER[:13] + ["首测筛选"]
    table = [["CSV 行", *columns[:-1], "原表首测筛选"], ["---"] * (len(columns) + 1)]
    table.extend([str(r.line), *(r.row[c] or "—" for c in columns)] for r in attempts)
    lines += ["\n".join("| " + " | ".join(row) + " |" for row in table),
              "## 待人工复核",
              "请核对两人身份、同意情况、先后顺序、参与者浏览器、实际运行的包与教学库，逐项复查两周冲突。"
              "本工具只读取生成时的网格，未重新调用预检接口。",
              "补记试用日期、记录与复核人员代号、复核日期、异常复现步骤和处理决定。"
              "两位操作者不同，不能推算全校节时或漏检率。"]
    return "\n\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sheet", type=Path, required=True, help="本次生成的原始 HTML 表")
    parser.add_argument("--csv", type=Path, required=True, help="同表直接导出的 CSV")
    parser.add_argument("--output", type=Path, required=True, help="新建 Markdown，不覆盖已有文件")
    args = parser.parse_args()
    try:
        report = review(args.sheet, args.csv)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8") as handle:
            handle.write(report)
    except FileExistsError:
        parser.error("目标已存在，请另选新的报告路径。")
    except (OSError, ValueError, csv.Error, RecursionError) as exc:
        parser.error(f"复算未完成。{exc}")
    if "时钟异常待核" in report:
        print("有记录时钟异常待核，请查看复算单。")
    print(f"已生成离线复算单 {args.output}。参与者身份与试用条件待人工核实。")


if __name__ == "__main__":
    main()
