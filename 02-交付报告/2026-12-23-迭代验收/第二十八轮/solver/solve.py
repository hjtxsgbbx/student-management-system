"""默认用标准库枚举复核留档。加 --highs 独立重跑整数规划。"""
import argparse
import hashlib
import json
import platform
from itertools import pairwise, product
from pathlib import Path


HERE = Path(__file__).resolve().parent
DATES = ["2038-01-04", "2038-01-11", "2038-01-18", "2038-01-25"]
START, LENGTH = 540, 90
GRID = range(START - 180, START + 181, 15)
LAST = {"early": "09:00-10:45", "late": "08:45-10:30"}
GOALS = ["changedWeeks", "maxAbsMinutes", "sumAbsMinutes", "switches"]


def check(condition, message):
    if not condition:
        raise ValueError(message)


def clock(t):
    return f"{t // 60:02}:{t % 60:02}"


def minute(t):
    return 60 * int(t[:2]) + int(t[3:])


def instance(case):
    occupied = case["occupied"]
    check(case["dates"] == DATES and case["original"] == ["09:00-10:30"] * 4
          and occupied == dict(zip(DATES[1:], ["08:30-11:15", "09:00-10:30", LAST[case["name"]]])),
          "日期、原课或占用与对照题不符")
    return {i: tuple(map(minute, occupied[d].split("-")))
            for i, d in enumerate(DATES) if d in occupied}


def score(starts):
    distances = [abs(t - START) for t in starts]
    return [sum(t != START for t in starts), max(distances), sum(distances),
            sum(a != b for a, b in pairwise(starts))]


def enumerate_all(busy):
    choices = [[t for t in GRID if i not in busy or t + LENGTH <= busy[i][0] or t >= busy[i][1]]
               for i in range(4)]
    pool = [(score(row), row) for row in product(*choices)]
    counts = [len(pool)]
    for i in range(3):
        best = min(s[i] for s, _ in pool)
        pool = [(s, r) for s, r in pool if s[i] == best]
        counts.append(len(pool))
    pool.sort()
    check(len(pool) == 2 and pool[0][0][3] < pool[1][0][3], "第四项未打破两解并列")
    counts.append(sum(s == pool[0][0] for s, _ in pool))
    ties = [dict(starts=list(map(clock, r)), score=s) for s, r in pool]
    return choices, dict(available=list(map(len, choices)), remaining=counts, tiedAfterThree=ties)


def optimize(busy):
    """直接从占用建模，既不读取枚举候选，也不固定应用选择。"""
    import numpy as np
    from scipy.optimize import Bounds, LinearConstraint, milp

    n = 4 * len(GRID)
    eye = np.eye(n + 4)
    x = eye[:n].reshape(4, len(GRID), -1)
    peak, changes = eye[n], eye[n + 1:]
    upper = np.ones(n + 4)
    upper[n] = 180
    for week, (lo, hi) in busy.items():
        for j, t in enumerate(GRID):
            if max(t, lo) < min(t + LENGTH, hi):
                upper[week * len(GRID) + j] = 0
    distance = np.abs(np.array(GRID) - START) @ x
    constraints = [LinearConstraint(x.sum(axis=1), 1, 1),
                   LinearConstraint(distance - peak, -np.inf, 0)]
    for (a, b), change in zip(pairwise(x), changes):
        constraints.extend([LinearConstraint(a - b - change, -np.inf, 0),
                            LinearConstraint(a + b + change, -np.inf, 2)])
    costs = (x[:, np.array(GRID) != START].sum(axis=(0, 1)), peak,
             distance.sum(axis=0), changes.sum(axis=0))
    stages = []
    for i, cost in enumerate((*costs, costs[-1])):
        result = milp(cost, integrality=1, bounds=Bounds(0, upper),
                      constraints=constraints, options={"mip_rel_gap": 0.0})
        check(result.success and result.mip_gap == 0, result.message)
        best = round(result.fun)
        check(abs(best - result.fun) < 1e-6 and abs(best - result.mip_dual_bound) < 1e-6,
              "HiGHS 最优值和对偶界不一致")
        stages.append(dict(status="Optimal", value=best, dualBound=result.mip_dual_bound, gap=result.mip_gap))
        if i < 3:
            constraints.append(LinearConstraint(cost, best, best))
        else:
            indices = result.x[:n].reshape(4, -1).argmax(axis=1)
            stages[-1]["starts"] = [clock(GRID[j]) for j in indices]
            if i == 3:  # 保留前三项最优值，只排除刚选中的整张课表，再求最少换时。
                constraints.append(LinearConstraint(x[np.arange(4), indices].sum(axis=0), -np.inf, 3))
    return stages


def compare(case, choices, enumeration, stages):
    ties = enumeration["tiedAfterThree"]
    expected = ties[0]["score"] + [ties[1]["score"][3]]
    check(len(stages) == 5 and all(s["status"] == "Optimal" and s["value"] == s["dualBound"] == v and s["gap"] == 0
                                  for s, v in zip(stages, expected))
          and [s["starts"] for s in stages[3:]] == [t["starts"] for t in ties],
          "HiGHS 与枚举不一致")
    timeline = [[clock(t) + ":00", clock(t + LENGTH) + ":00",
                 [i for i, week in enumerate(choices, 1) if t not in week]] for t in GRID]
    check(case["conflictWeeks"] == [2, 3, 4] and case["timeline"] == timeline, "应用冲突矩阵不符")
    starts = list(map(minute, ties[0]["starts"]))
    rows = [f"{clock(t)}-{clock(t + LENGTH)}" for t in starts]
    check(case["submitted"] == starts and case["status"] == ["OFFICE", "APPROVED"]
          and all(case[key] == rows for key in ("preview", "added", "teacher", "student")),
          "应用预览、送审、审批、新增课次或师生回读与唯一最优解不符")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", type=Path, default=HERE / "capture.json")
    parser.add_argument("--highs", action="store_true")
    parser.add_argument("--out", type=Path, help="将新求解结果另存为 JSON，仅用于 --highs")
    args = parser.parse_args()
    raw = args.capture.read_bytes()
    if args.out and args.out.exists():
        raise SystemExit("请指定尚不存在的新文件。")
    capture = json.loads(raw)
    check(capture["jarSha256"] == "fcd59145340a2fb49fa2341d574610c1fd5172741839730b49e2ace48d4d5211", "应用摘要不属于第二十八轮")
    check(capture["driverSha256"] == "42a1881e669fc057b2c402aa6f24e6923951256437f81c2a8247dbc441462311", "驱动摘要不符")
    cases = capture["cases"]
    check([c["name"] for c in cases] == list(LAST), "须同时提供两道对照题")
    if args.highs:
        import numpy
        import scipy
        from scipy.optimize._highspy import _core
        versions = dict(python=platform.python_version(), numpy=numpy.__version__,
                        scipy=scipy.__version__, highs=_core._Highs().version())
    else:
        check(not args.out, "请加 --highs 后生成新记录")
        saved = json.loads((HERE / "results.json").read_text(encoding="utf-8"))
        versions = saved["versions"]
    report = dict(captureSha256=hashlib.sha256(raw).hexdigest(),
                  versions=versions, objectives=GOALS, cases={})
    for case in cases:
        name = case["name"]
        busy = instance(case)
        choices, enumeration = enumerate_all(busy)
        stages = optimize(busy) if args.highs else saved["cases"][name]["highs"]
        compare(case, choices, enumeration, stages)
        report["cases"][name] = dict(enumeration=enumeration, highs=stages, matchedCells=4 * len(GRID))
    if not args.highs:
        check(report == saved, "采集摘要或枚举结果与留档不符")
    if args.out:
        args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(("HiGHS 重算" if args.highs else "HiGHS 留档") + "与枚举、应用均一致")
    for name, case in report["cases"].items():
        print(name, case["enumeration"]["tiedAfterThree"])


if __name__ == "__main__":
    try:
        main()
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
