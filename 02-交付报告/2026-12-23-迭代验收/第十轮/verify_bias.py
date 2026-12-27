"""Check two archived rounds offline. Add --repeat DIR to rerun trusted JAR scripts and Timefold."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import zipfile

from initial10 import shared_cases
from multi10 import INPUTS, cases, choices, digest, rows

ROOT = Path(__file__).resolve().parent


def check(ok, message):
    if not ok:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_bytes())


def solver(root):
    """Each round checks its own model, input, log and output before the cross-check."""
    path = root / "Timefold"
    subprocess.run([sys.executable, "-B", "-X", "utf8", path / "run.py",
                    root / "multi/cases.json", path / "result", "--verify"], check=True)
    return [json.loads(line) for line in (path / "result/comparison.jsonl").read_bytes().splitlines()]


def verify_initial(folder, matrix, summary, different, jar):
    report = read(folder / "initial.json")
    inputs = list(shared_cases())
    check(report["inputSha256"] == digest(json.dumps(inputs, sort_keys=True).encode()), "Planner inputs")
    check(report["scriptSha256"] == digest((ROOT / "initial10.py").read_bytes()), "Planner script")
    check(report["jarSha256"] == summary["jarSha256"], "Mixed packages")
    if jar:
        check(digest(jar.read_bytes()) == summary["jarSha256"], "JAR bytes")
        with zipfile.ZipFile(jar) as bundle:
            for filename, sha in (("academic.js", summary["academicJsSha256"]),
                                  ("weekly-planner.js", report["weeklyPlannerSha256"])):
                check(digest(bundle.read("BOOT-INF/classes/static/" + filename)) == sha, filename)
    count = 0
    for sample, row in zip(inputs, report["results"], strict=True):
        index = sample["id"]
        record = matrix[index - 1]
        c, best, observed = record["case"], record["optimum"], record["observed"]
        retry = observed[2] if observed else None
        starts = best[2] if best else None
        if best:
            slots = [dict(start=s["start"], end=s["end"], shiftMinutes=t - original)
                     for s, t, original in zip(rows(c, starts), starts, c["starts"], strict=True)]
            initial = dict(slots=slots, maxShift=max(abs(s["shiftMinutes"]) for s in slots),
                           totalShift=best[0], switches=best[1], blockedWeeks=[])
        else:
            initial = dict(blockedWeeks=[i for i, ds in enumerate(choices(c), 1) if not ds])
        check(row == dict(id=index, initial=initial, starts=starts, retry=retry, same=starts == retry),
              f"Initial vs retry #{index}")
        count += starts != retry
    check(len(inputs) == report["total"] == 38 and count == report["different"] == different, "Planner count")
    return report["weeklyPlannerSha256"]


def verify(previous, old_jar=None, jar=None):
    old = (previous / "Timefold/RetryTrial.java").read_bytes()
    new = (ROOT / "Timefold/RetryTrial.java").read_bytes()
    check(old != new and old.replace(b"soft[index + 2] = -start;", b"soft[index + 2] = start;") == new,
          "Unexpected Java scoring changes")
    check((previous / "Timefold/result/input.tsv").read_bytes() == (ROOT / "Timefold/result/input.tsv").read_bytes(),
          "Java models received different questions")
    old_rows, new_rows = solver(previous), solver(ROOT)
    prior = read(previous / "multi/cases.json")
    before, after = read(ROOT / "multi-before/cases.json"), read(ROOT / "multi/cases.json")
    previous_summary = read(previous / "multi/summary.json")
    baseline = read(ROOT / "multi-before/summary.json")
    current = read(ROOT / "multi/summary.json")
    for key in ("academicJsSha256", "jarSha256", "inputSha256"):
        check(previous_summary[key] == baseline[key], "Baseline " + key)
    check(baseline["jarSha256"] != current["jarSha256"], "Same package reused")
    planners = set()
    for folder, matrix, info, differences, planner_diff, package in (
            ("multi-before", before, baseline, {"tie-only": 236}, 37, old_jar),
            ("multi", after, current, {}, 0, jar)):
        check(info["scriptSha256"] == digest((ROOT / "multi10.py").read_bytes()), "Matrix script")
        check(info["inputSha256"] == INPUTS and info["order"] ==
              ["absoluteShiftMinutes", "adjacentStartChanges", "descendingStartVector"], "Question set or order")
        check(info["total"] == len(matrix) == 392 and info["multipleBlocked"] == 384 and
              info["feasible"] == info["validPairs"] == 389 and info["impossible"] == 3 and
              info["combinations"] == 674729 and info["differences"] == differences and
              info["passed"] == 392 - sum(differences.values()), "Summary counts")
        check(info["optimumTotals"] == info["observedTotals"] ==
              dict(absoluteShiftMinutes=74760, adjacentStartChanges=492), "Cost totals")
        check(info["tieExample"] == matrix[0] and info["example"] == matrix[4], "Examples")
        rebuild = (ROOT if folder == "multi" else previous) / "rebuild.json"
        if rebuild.exists():
            check(info["jarSha256"] == read(rebuild)["jarSha256"], "Tested JAR")
        planners.add(verify_initial(ROOT / folder, matrix, info, planner_diff, package))
    check(len(planners) == 1, "WeeklyPlanner changed between rounds")

    tied = fixed = unique = impossible = 0
    for i, (case, original, a, b, early, late) in enumerate(
            zip(cases(), prior, before, after, old_rows, new_rows, strict=True), 1):
        check(case == original["case"] == a["case"] == b["case"], f"Question #{i}")
        check(a == {**original, "optimum": b["optimum"], "problems": a["problems"]}, f"Baseline replay #{i}")
        check(early["timefold"] == late["earliestOracle"] == a["observed"] and
              late["timefold"] == b["optimum"] == b["observed"], f"Solver disagreement #{i}")
        changed = a["observed"] != b["observed"]
        check(a["problems"] == (["tie-only"] if changed else []) and not b["problems"], f"Differences #{i}")
        check(changed == (late["bestCostVectors"] > 1), f"Tie count #{i}")
        check(a["blockedWeeks"] == b["blockedWeeks"] and a["previewCount"] == b["previewCount"] and
              sorted(a["queries"]) == sorted(b["queries"]), f"Preview #{i}")
        if late["blocked"]:
            impossible += 1
            for w in late["blocked"]:
                check(f"第 {w} 周（{case['dates'][w - 1]}）" in b["error"], f"Blocked date #{i}")
            continue
        x, y = a["observed"], b["observed"]
        check(x[:2] == y[:2] and x[2] <= y[2], f"Wrong preference #{i}")
        tied += changed
        unique += not changed
        for w, start in enumerate(case["starts"], 1):
            if w not in a["blockedWeeks"]:
                check(x[2][w - 1] == start == y[2][w - 1], f"Unblocked week #{i}/{w}")
                fixed += 1
    check((tied, unique, impossible, fixed) == (236, 153, 3, 357), "Outcome counts")
    print(f"PASS 392 cases: {tied} ties, {unique} unique, {impossible} impossible, {fixed} fixed lessons.")
    print("Initial/retry differences on 38 shared cases: 37 -> 0. No change in the two costs.")


def repeat(out, jar, old_jar, lib):
    """Write fresh results separately. Engine logs contain timing and will vary."""
    check((lib / "timefold-solver-core-1.35.0.jar").is_file(), "Pass --lib with Timefold 1.35.0 dependencies")
    out.mkdir(parents=True, exist_ok=False)
    python = [sys.executable, "-B", "-X", "utf8"]
    for name, package, status in (("multi-before", old_jar, 1), ("multi", jar, 0)):
        if not package:
            continue
        matrix = out / name
        result = subprocess.run([*python, ROOT / "multi10.py", "--jar", package, "--out", matrix],
                                stdout=subprocess.DEVNULL)
        # The old package must disagree with the revised tie-break on exactly 236 cases.
        check(result.returncode == status and (matrix / "summary.json").is_file(), f"Matrix run: {name}")
        subprocess.run([*python, ROOT / "initial10.py", package, matrix], check=True)
        for filename in ("cases.json", "summary.json", "initial.json"):
            check((matrix / filename).read_bytes() == (ROOT / name / filename).read_bytes(),
                  f"Different replay: {name}/{filename}")
    result = out / "Timefold/result"
    subprocess.run([*python, ROOT / "Timefold/run.py", out / "multi/cases.json", result,
                    "--lib", lib], check=True)
    for filename in ("input.tsv", "comparison.jsonl"):
        check((result / filename).read_bytes() == (ROOT / "Timefold/result" / filename).read_bytes(),
              f"Different solver replay: {filename}")
    print(f"Replay matched the archive. New files in {out}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--previous", type=Path, default=ROOT.parent / "第九轮")
    parser.add_argument("--old-jar", type=Path)
    parser.add_argument("--jar", type=Path)
    parser.add_argument("--repeat", type=Path, help="new directory for a fresh run, requires --jar")
    parser.add_argument("--lib", type=Path, default=ROOT / "Timefold/lib")
    args = parser.parse_args()
    if args.repeat and not args.jar:
        parser.error("--repeat requires --jar")
    verify(args.previous, args.old_jar, args.jar)
    if args.repeat:
        repeat(args.repeat, args.jar, args.old_jar, args.lib)
