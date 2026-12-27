"""Independent 0/1 reference for the original-room weekly timetable in a trusted local JAR."""
import argparse
from collections import Counter
from datetime import date, timedelta
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import random
import subprocess
import warnings
import zipfile

for key in ("OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "OMP_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[key] = "1"

import numpy as np
import scipy
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.optimize._highspy._core import _Highs
from scipy.sparse import coo_matrix

ENTRY = "BOOT-INF/classes/static/weekly-planner.js"
SEED = 40261223
NODE = """
const vm = require('node:vm');
const packet = JSON.parse(require('node:fs').readFileSync(0,'utf8'));
const window = {};
vm.runInNewContext(packet.js, {window}, {timeout:5000});
const values = packet.inputs.map(pair => {
  const answer = window.WeeklyPlanner.solve(...pair);
  if (answer === undefined) throw Error('undefined result');
  return answer;
});
process.stdout.write(JSON.stringify({node:process.version, values}));
"""


def grid(start, duration):
    return [i for i in range(-12, 13) if 0 <= start + 15*i <= 1439-duration]


def cases():
    # The unit of a candidate is 15 minutes relative to the requested time.
    fixed = [
        ("mirror", [[-1, 1]] * 4),
        ("forced-earlier-52", [[-2, 2]] * 51 + [[-2]]),
        ("forced-later-52", [[-2, 2]] * 51 + [[2]]),
        ("first-difference", [[-1], [-1, 1], [-1, 1], [1]]),
        ("common-but-far", [[0, 5], [1, 5], [-1, 5], [0, 5]]),
        ("lock-free-weeks-52", [[0, 12], [12]] * 26),
        ("sum-before-switch", [[-5], [-5, 1], [-5]]),
        ("none-52", [[]] + [[-1, 1]] * 50 + [[]]),
        ("all-blocked", [[], [], []]),
        ("unchanged", [[0, 1], [-2, 0], [0]]),
        ("unchanged-52", [[0, -2, 2]] * 52),
        ("multi-tie-52", [[-1, 1], [-2, 2], [-1, 1], [0]] * 13),
    ]
    for name, rows in fixed:
        yield name, 605, 73, rows
    yield "day-start", 0, 1, [[12], [0, 1]]
    yield "day-end", 1379, 60, [[-12], [0, -12]]
    yield "single-week", 601, 99, [[-4, 4]]
    yield "whole-day", 0, 1439, [[]]
    rng = random.Random(SEED)
    for i in range(96):
        n = rng.choice([2, 3, 5, 7, 12, 19, 26, 39, 52])
        start = rng.randrange(144, 1060) if i % 4 == 1 else rng.randrange(1440-1)
        length = rng.randint(1, min(237, 1439-start))
        domain = grid(start, length)
        common = rng.choice([t for t in domain if t])
        rows = []
        for _ in range(n):
            picks = set(rng.sample(domain, rng.randint(1, len(domain))))
            if i % 4 == 0:
                picks.add(common)
            if i % 4 == 1:
                distance = rng.choice([1, 1, 2, 3])
                picks = {t for t in picks if abs(t) > distance} | {-distance, distance}
            rows.append(sorted(picks))
        if i % 4 == 2:
            rows[rng.randrange(n)] = []
        yield f"seed-{i:03}", start, length, rows


def hhmm(minutes):
    return f"{minutes // 60:02}:{minutes % 60:02}"


def js_input(start, length, rows, rng):
    first = date(2028, 2, 29)
    shifts = grid(start, length)
    if not 1 <= len(rows) <= 52 or any(set(r) - set(shifts) for r in rows):
        raise ValueError("out-of-domain fixture")
    original = dict(start=hhmm(start), end=hhmm(start+length), date=str(first),
                    roomId="room", courseId="course")
    windows = []
    for t in shifts:
        blocked = [w for w, values in enumerate(rows, 1) if t not in values]
        rng.shuffle(blocked)
        windows.append(dict(start=hhmm(start+15*t)+":00", end=hhmm(start+15*t+length)+":00.000",
                            conflictWeeks=blocked))
        if t == 0:
            conflicts = sorted(blocked)
    rng.shuffle(windows)
    return [dict(weeks=len(rows), lastDate=str(first+timedelta(weeks=len(rows)-1)),
                 conflictWeeks=conflicts, suitableRooms=1, roomTooSmall=False,
                 availableStarts=sum(not w["conflictWeeks"] for w in windows),
                 roomTimeline=windows), original]


def oracle(rows):
    """Each available x[w,t] is represented, even if changing a free week or moving far away."""
    n = len(rows)
    x = {}
    for w, values in enumerate(rows):
        for t in values:
            x[w, t] = len(x)
    # 12 unary bits for the absolute peak, plus one transition bit for every week boundary.
    peak = list(range(len(x), len(x)+12))
    switch = list(range(len(x)+12, len(x)+12+n-1))
    size = len(x)+12+n-1
    ri, ci, co, lo, hi = [], [], [], [], []

    def constrain(terms, lower, upper):
        for idx, coeff in terms:
            ri.append(len(lo))
            ci.append(idx)
            co.append(coeff)
        lo.append(lower)
        hi.append(upper)

    for w, values in enumerate(rows):
        constrain([(x[w, t], 1) for t in values], 1, 1)
        constrain([(x[w, t], abs(t)) for t in values] + [(p, -1) for p in peak], -np.inf, 0)
        if w:
            for t in values:
                terms = [(x[w, t], 1), (switch[w-1], -1)]
                if (w-1, t) in x:
                    terms.append((x[w-1, t], -1))
                constrain(terms, -np.inf, 0)

    matrix = coo_matrix((co, (ri, ci)), shape=(len(lo), size)).tocsc()
    constraints = [LinearConstraint(matrix, lo, hi)]
    objectives = np.zeros((4, size))
    for (_, t), idx in x.items():
        objectives[0, idx] = int(t != 0)
        objectives[2, idx] = abs(t)
    objectives[1, peak] = 1
    objectives[3, switch] = 1
    low, high = np.zeros(size), np.ones(size)
    solves = []

    def optimize(cost):
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", message="Unrecognized options detected: .*threads.*")
            result = milp(cost, integrality=1, bounds=Bounds(low, high), constraints=constraints,
                          options={"threads": 1, "mip_rel_gap": 0.0})
        solves.append(result.status)
        if result.status == 2 and len(solves) == 1:
            return None
        if result.status != 0 or abs(result.fun-round(result.fun)) > 1e-5:
            raise RuntimeError(result.message)
        return result

    best = []
    for cost in objectives:
        result = optimize(cost)
        if result is None:
            blocked = [i for i, values in enumerate(rows, 1) if not values]
            if not blocked:
                raise RuntimeError("unexplained infeasibility")
            return dict(feasible=False, blockedWeeks=blocked, status=solves)
        value = round(result.fun)
        best.append(value)
        constraints.append(LinearConstraint(cost, value, value))
    # Exact lexicographic comparison in blocks. The radix is 25 because offsets span [-12,12].
    offsets = []
    for first in range(0, n, 4):
        chunk = range(first, min(first+4, n))
        cost = np.zeros(size)
        for w in chunk:
            for t in rows[w]:
                cost[x[w, t]] = -t*25**(chunk.stop-1-w)
        result = optimize(cost)
        for w in chunk:
            t, = [t for t in rows[w] if result.x[x[w, t]] > 0.5]
            low[x[w, t]] = 1
            offsets.append(15*t)
    obj = [best[0], best[1]*15, best[2]*15, best[3]]
    if metrics(offsets) != obj:
        raise RuntimeError("inconsistent reference objective")
    return dict(feasible=True, objective=obj, offsets=offsets, status=solves)


def metrics(offsets):
    return [sum(t != 0 for t in offsets), max(map(abs, offsets)), sum(map(abs, offsets)),
            sum(a != b for a, b in zip(offsets, offsets[1:]))]


def compare(start, length, rows, ref, answer):
    if not ref["feasible"]:
        return "blocked", answer == {"blockedWeeks": ref["blockedWeeks"]}
    changed, peak, total, switches = ref["objective"]
    if not changed:
        return "unchanged", answer is None
    slots = [dict(start=hhmm(start+t), end=hhmm(start+t+length), shiftMinutes=t)
             for t in ref["offsets"]]
    expected = dict(slots=slots, maxShift=peak, totalShift=total, switches=switches, blockedWeeks=[])
    return ("common" if set.intersection(*map(set, rows)) else "split"), answer == expected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jar", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    with args.jar.open("rb") as jar:
        digest = sha256(jar.read()).hexdigest()
        with zipfile.ZipFile(jar) as z:
            js = z.read(ENTRY)
    data = list(cases())
    rng = random.Random(SEED+1)
    inputs = [js_input(start, length, rows, rng) for _, start, length, rows in data]
    packet = dict(js=js.decode("utf-8"), inputs=inputs)
    result = subprocess.run(["node", "-e", NODE], check=True, timeout=30,
                            input=json.dumps(packet), stdout=subprocess.PIPE, encoding="utf-8")
    node = json.loads(result.stdout)
    counts, failed, statuses = Counter(), [], Counter()
    long_cases = 0
    args.out.mkdir(parents=True, exist_ok=False)
    details = args.out / "cases.jsonl"
    with details.open("w", encoding="utf-8", newline="\n") as f:
        for (name, start, length, rows), pair, answer in zip(data, inputs, node["values"], strict=True):
            ref = oracle(rows)
            group, passed = compare(start, length, rows, ref, answer)
            counts[group] += 1
            statuses.update(ref["status"])
            long_cases += len(rows) == 52
            if not passed:
                failed.append(name)
                print("MISMATCH", name, flush=True)
            js_obj = metrics([s["shiftMinutes"] for s in answer["slots"]]) if answer and "slots" in answer else None
            record = dict(case=name, group=group, input=pair, milp=ref, js=answer, jsObjective=js_obj, match=passed)
            f.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")
    hashes = {"jar":digest, "js":sha256(js).hexdigest(), "script":sha256(Path(__file__).read_bytes()).hexdigest(),
              "details":sha256(details.read_bytes()).hexdigest()}
    versions = dict(python=platform.python_version(), numpy=np.__version__, scipy=scipy.__version__,
                    highs=_Highs().version(), node=node["node"])
    summary = dict(seed=SEED, orderSeed=SEED+1, total=len(data), random=96, fixed=len(data)-96,
                   matched=len(data)-len(failed), failed=failed, groups=counts, cases52=long_cases,
                   solverStatuses=dict(statuses), versions=versions, sha256=hashes, entry=ENTRY)
    encoded = json.dumps(summary, indent=2, ensure_ascii=False)
    (args.out / "summary.json").write_text(encoded+"\n", encoding="utf-8")
    print(encoded)
    report = f"""# 第四轮原教室分周排课独立对照

{summary['matched']} / {len(data)} 组结果一致，差异 {len(failed)} 组。16 组定向边界，96 组固定种子模拟（{SEED}），其中共 {long_cases} 组为 52 周。候选顺序和冲突周顺序另用种子 {SEED+1} 打乱。

| 模拟情形 | 组数 |
|---|---:|
| 原时间全程可用，接口应返回 null | {counts['unchanged']} |
| 原时间冲突，存在共同可用起点 | {counts['common']} |
| 无共同起点，按周可全排 | {counts['split']} |
| 至少一周无解，应仅列出全部受阻周 | {counts['blocked']} |

Node 从 JAR 的 `{ENTRY}` 直接执行求解函数。[SciPy milp](https://docs.scipy.org/doc/scipy/reference/generated/scipy.optimize.milp.html) 调用 HiGHS，在原起点前后 180 分钟内每 15 分钟取一个同日候选，保留全部可用选项。每周必须选一个起点，12 个二元变量之和限制最大偏移步数，相邻周换时各用一个二元变量。按顺序最小化改动周数、最大绝对偏移、总绝对偏移和相邻换时次数，每次固定上一步最优值。仍相同时，按周优先较晚起点，每四周按 25 进制精确比较，固定后继续。HiGHS 单线程，最优相对间隙要求为零。

逐例核对完整起止时间、逐周偏移、汇总值或受阻周。定向用例含对称平局、末周迫使前 51 周统一提前、共同起点更远、可行周锁定、51 次切换、首尾周受阻、单周和日界。原时无冲突的 null 表示无需改排。此处仅测合成可用性网格上的函数行为，不涉及真人、生产数据、其他产品、界面、跨教室联排或服务端冲突识别。

[逐例输入和输出](cases.jsonl) 中 objective 数组依次为改动周数、最大偏移分钟、累计偏移分钟、换时次数，status 每项对应一次求解，0 表示最优，2 表示无解。[统计和摘要](summary.json) 记录文件哈希和差异编号。

Python {versions['python']}，NumPy {versions['numpy']}，SciPy {versions['scipy']}，HiGHS {versions['highs']}，Node {versions['node']}。SHA-256 如下。

| 文件 | SHA-256 |
|---|---|
| {args.jar.name} | `{digest}` |
| weekly-planner.js | `{hashes['js']}` |
| compare_milp.py | `{hashes['script']}` |
| cases.jsonl | `{hashes['details']}` |

在 backend 目录用相同版本重跑，脚本复制后可替换路径，输出目录须为新目录。

```powershell
& "$env:LOCALAPPDATA/Programs/Python/Python312/python.exe" -B target/assessment/solver4/compare_milp.py --jar target/assessment/r4/{args.jar.name} --out target/assessment/solver4/replay
```
"""
    (args.out / "README.md").write_text(report, encoding="utf-8")
    return int(bool(failed))


if __name__ == "__main__":
    raise SystemExit(main())
