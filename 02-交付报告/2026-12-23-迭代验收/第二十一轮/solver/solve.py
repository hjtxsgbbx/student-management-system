"""用 HiGHS 独立求解四周原教室重提，求解后才检查应用结果。"""
import argparse
import hashlib
import json
import platform
from datetime import date, time, timedelta
from itertools import product
from pathlib import Path

import numpy as np
import scipy
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.optimize._highspy import _core


HERE = Path(__file__).resolve().parent
GRID = tuple(range(0, 361, 15))
START, DURATION = 540, 90
OBJECTIVES = ("changedWeeks", "maxDelayMinutes", "sumDelayMinutes", "switches")


def check(ok, message):
    if not ok:
        raise ValueError(message)


def minute(value):
    t = time.fromisoformat(value)
    check(not t.second and not t.microsecond, "输入时刻须为整分")
    return 60 * t.hour + t.minute


def clock(m):
    return f"{m // 60:02d}:{m % 60:02d}"


def instance(record):
    original = record["task"]["original"]
    first = original[0]
    day = date.fromisoformat(first["date"])
    check(len(original) == 4 and minute(first["start"]) == START
          and minute(first["end"]) == START + DURATION, "题目须为四周 09:00–10:30")
    check(all(row == dict(first, date=(day + timedelta(weeks=i)).isoformat())
              for i, row in enumerate(original)), "日期、课程、时段或教室不一致")
    days = [row["date"] for row in original]
    busy = sorted((r["date"], minute(r["start"]), minute(r["end"]))
                  for r in record["baseline"]
                  if r["date"] in days and r["roomId"] == first["roomId"])
    check(busy == sorted((r["date"], minute(r["start"]), minute(r["end"]))
                         for r in record["task"]["occupied"] if r["roomId"] == first["roomId"]),
          "排课前快照与题设占用不符")
    return original, days, busy


def availability(days, busy):
    return [[d for d in GRID if not any(day == when and START + d < end
                                        and START + d + DURATION > start
                                        for when, start, end in busy)] for day in days]


def score(delays):
    return (sum(d != 0 for d in delays), max(delays), sum(delays),
            sum(a != b for a, b in zip(delays, delays[1:])))


def solve(options):
    """每周一组选择变量，另设最大偏移和相邻周是否换时的整数变量。"""
    n, k = len(options), len(GRID)
    peak = n * k
    size = peak + n
    unit = np.eye(size)
    x = unit[:peak].reshape(n, k, size)
    switches = unit[peak + 1:]
    upper = np.ones(size)
    upper[:peak] = [d in week for week in options for d in GRID]
    upper[peak] = max(GRID)
    delay = np.array(GRID) @ x
    constraints = [
        LinearConstraint(x.sum(axis=1), 1, 1),
        LinearConstraint(delay - unit[peak], -np.inf, 0),
    ]
    for prev, curr, switch in zip(x, x[1:], switches):
        # 若上周选中本周未选的格，换时为 1。若两周选中同一格，换时为 0。
        constraints.append(LinearConstraint(prev - curr - switch, -np.inf, 0))
        constraints.append(LinearConstraint(prev + curr + switch, -np.inf, 2))
    costs = [x[:, 1:].sum(axis=(0, 1)), unit[peak], delay.sum(axis=0), switches.sum(axis=0)]
    stages = []
    for label, cost in zip(OBJECTIVES, costs):
        result = milp(cost, integrality=1, bounds=Bounds(0, upper),
                      constraints=constraints, options={"mip_rel_gap": 0.0})
        if result.status == 2 and not stages:
            return {"status": "INFEASIBLE", "message": result.message}
        check(result.success and result.mip_gap == 0, result.message)
        best = round(result.fun)
        check(abs(best - result.fun) < 1e-6 and abs(best - result.mip_dual_bound) < 1e-6,
              f"{label} 未证得最优")
        stages.append(dict(objective=label, value=best, dualBound=result.mip_dual_bound,
                           gap=result.mip_gap, message=result.message))
        constraints.append(LinearConstraint(cost, best, best))
    choices = result.x[:peak].reshape(n, k)
    delays = [GRID[i] for i in choices.argmax(axis=1)]
    check(all(d in week for d, week in zip(delays, options)), "解含冲突")
    check(score(delays) == tuple(s["value"] for s in stages), "目标值复核失败")
    return dict(status="OPTIMAL", stages=stages, delays=delays, score=score(delays))


def compare(record, original, options, solution):
    def post(path):
        item, = [e for e in record["network"] if e["path"] == path and e["method"] == "POST"]
        check(item["status"] == 200, f"{path} 调用失败")
        return item

    source = post("/api/schedule/suggestions")["result"]
    timeline = sorted(source["roomTimeline"], key=lambda slot: minute(slot["start"]))
    check(len(timeline) == len(GRID) and source["roomTooSmall"] is False, "时间窗或容量不符")
    for cell, d in zip(timeline, GRID):
        conflicts = [i for i, week in enumerate(options, 1) if d not in week]
        check((minute(cell["start"]), minute(cell["end"]), sorted(cell["conflictWeeks"])) ==
              (START + d, START + d + DURATION, conflicts), f"偏移 {d} 的冲突矩阵不一致")
    teacher = record["readback"]["teacher"]["rows"]
    actual = [minute(row["start"]) - START for row in teacher]
    expected = [dict(row, start=clock(START + d), end=clock(START + d + DURATION))
                for row, d in zip(original, solution["delays"])]
    preview = post("/api/schedule/sessions")
    sent = post("/api/academic/requests")["payload"]
    check(preview["payload"]["preview"] and preview["result"]["conflicts"] == []
          and preview["payload"]["rows"] == teacher == record["readback"]["student"]["rows"]
          and sent["weeklyStarts"] == [d + START for d in actual] and sent["slot"] == teacher[0],
          "预览、提交、师生回读不一致")
    check(expected == teacher and score(actual) == solution["score"], "应用结果与独立最优解不一致")
    return dict(matchedCells=len(timeline) * len(original), previewSubmitReadbacksMatch=True,
                starts=[row["start"] for row in teacher], score=score(actual), optimalMatch=True)


def run(path):
    raw = path.read_bytes()
    record = json.loads(raw)
    original, days, busy = instance(record)
    options = availability(days, busy)
    solution = solve(options)
    check(solution["status"] == "OPTIMAL", "真实题未找到可行解")
    # 独立枚举仅复核，不参与建模或剪枝。
    scores = [score(p) for p in product(*options)]
    check(min(scores) == solution["score"], "枚举与 HiGHS 结果不符")
    soft_counts = [sum(s[:n] == solution["score"][:n] for s in scores) for n in range(5)]
    observed = compare(record, original, options, solution)
    # 派生反例只测试模型。将末周占用延长一格会封死窗口，清空末周则应改变解。
    longer = [(day, start, end + 15 * (day == days[-1])) for day, start, end in busy]
    blocked = solve(availability(days, longer))
    cleared = solve(availability(days, [row for row in busy if row[0] != days[-1]]))
    check(blocked["status"] == "INFEASIBLE" and cleared["delays"][-1] == 0
          and cleared["delays"] != solution["delays"], "派生反例未通过")
    return dict(file=path.name, sha256=hashlib.sha256(raw).hexdigest(), room=original[0]["roomId"],
                dates=days, occupancy=[[day, clock(s), clock(e)] for day, s, e in busy],
                feasibleDelays=options, remainingCounts=soft_counts, highs=solution, app=observed,
                modelOnly={"lastBusyEndPlus15": blocked, "clearLastWeekDelays": cleared["delays"]})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, nargs="?", default=HERE.parent / "comparison")
    parser.add_argument("--out", type=Path, help="另存结果，默认只输出到终端")
    args = parser.parse_args()
    report = dict(python=platform.python_version(), numpy=np.__version__, scipy=scipy.__version__,
                  highs=_core._Highs().version(), gridMinutes=[0, 360, 15], start=clock(START),
                  durationMinutes=DURATION, minimizeLexicographically=OBJECTIVES,
                  cases=[run(args.source / f"{name}-forward.json") for name in ("common", "paired")])
    result = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        args.out.write_text(result + "\n", encoding="utf-8", newline="\n")
    print(result)


if __name__ == "__main__":
    main()
