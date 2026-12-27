"""Re-verify both independent database runs before reporting paired costs."""
import argparse
import csv
from datetime import datetime
import io
from pathlib import Path

from check import serial, verify


def measurements(record, jar):
    raw = serial.read(record)
    rows = list(csv.DictReader(io.StringIO(verify(raw, jar, smoke=False))))
    keys = [(r["damaged_pct"], r["indexed"]) for r in rows]
    if keys != [("0", "0"), ("0", "1"), ("10", "1"), ("10", "0")]:
        raise ValueError("对照顺序不同")
    return raw, rows


def compare(before, after):
    old, left = before
    new, right = after
    if old["jar"] == new["jar"]:
        raise ValueError("需要两个不同的构建")
    for key in ("size", "pairs", "mysql", "fixture", "schema", "actors", "scripts"):
        if old[key] != new[key]:
            raise ValueError(f"试验条件不同 {key}")
    checks = 0
    for first, second in zip(old["groups"], new["groups"], strict=True):
        for a, b in zip(first["arms"], second["arms"], strict=True):
            for x, y in zip(a["pairs"], b["pairs"], strict=True):
                for p, q in zip(x["calls"], y["calls"], strict=True):
                    for key in ("actor", "page", "path", "status", "result", "ids"):
                        if p[key] != q[key]:
                            raise ValueError(f"跨版本结果不一致 {key}")
                    # A fresh database generates a new id for the original
                    # application on the final page, but not for the first.
                    if p["page"] == 1 and p["public"] != q["public"]:
                        raise ValueError("首页公开字段不同")
                    checks += 1
    if datetime.fromisoformat(old["end"]) < datetime.fromisoformat(new["start"]):
        order = "先运行起点再运行候选"
    elif datetime.fromisoformat(new["end"]) < datetime.fromisoformat(old["start"]):
        order = "先运行候选再运行起点"
    else:
        raise ValueError("两个样本的采集时段有重叠，不能当作先后独立运行")
    output = ["# 五万条同日申请的双账号查询", "",
              f"起点 `{old['jar']}`", "", f"候选 `{new['jar']}`", "",
              f"Windows MySQL {new['mysql']}，两次使用独立新库。每次 4 组，每组 25 对并发正式请求，{order}。耗时单位为毫秒。",
              "", "| 损坏比例 | 日期索引 | 起点 P95 | 候选 P95 | P95 变化 | 起点 ≥1 秒 | 候选 ≥1 秒 | 候选 P99 |",
              "|---|---|---:|---:|---:|---:|---:|---:|"]
    for a, b in zip(left, right, strict=True):
        change = float(b["http_p95_ms"]) / float(a["http_p95_ms"]) - 1
        index = "有" if a["indexed"] == "1" else "无"
        output.append(f"| {a['damaged_pct']}% | {index} | {a['http_p95_ms']} | {b['http_p95_ms']} | "
                      f"{change:+.1%} | {a['http_ge_1s_n']} | {b['http_ge_1s_n']} | {b['http_p99_ms']} |")
    output += ["", f"逐项对齐 {checks} 次正式读取的账号序号、页码、路径、状态、计数和归一化记录顺序。首页还比较公开字段摘要。",
               "两库各自生成末页原申请编号，不比较跨库的结果版本字符串。各自核验首页和末页、页外修改后版本变化、还原后版本恢复、查询重叠及 SQL 事件。",
               "查询是全量命中的特设压力场景。只报告本机实测，不把差异归因于索引或推算学校的真实负荷。"]
    return "\n".join(output) + "\n"


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("复算必须启用断言")
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("before", "before_jar", "after", "after_jar", "output"):
        parser.add_argument(field, type=Path)
    args = parser.parse_args()
    report = compare(measurements(args.before, args.before_jar), measurements(args.after, args.after_jar))
    with args.output.open("x", encoding="utf8") as stream:
        stream.write(report)
    print(report)
