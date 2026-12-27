"""Give only the original timetable to a standalone Java solver. Verify its result offline."""
import argparse
import csv
import hashlib
from itertools import pairwise, product
import json
from math import prod
import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
INPUTS = "4dfb91e5f35490299c35717e69b171f6f1233fe1585f6e5dd588289716d9e3e2"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(content):
    return hashlib.sha256(content).hexdigest()


def original(source):
    # Discard status, application response and enumeration results before serializing.
    inputs = [r["case"] for r in json.loads(source.read_bytes())]
    require(len(inputs) == 392 and sha(json.dumps(inputs, sort_keys=True).encode()) == INPUTS, "Wrong question set")
    lines = []
    for c in inputs:
        lines.append([len(c["dates"]), c["duration"], c["today"], c["now"]])
        for day, start, intervals in zip(c["dates"], c["starts"], c["occupied"], strict=True):
            lines.append([day, start, *(n for pair in intervals for n in pair)])
    return "".join("\t".join(map(str, line)) + "\n" for line in lines).encode("ascii")


def solve(folder, libs, raw):
    require((libs / "timefold-solver-core-1.35.0.jar").is_file(), "Timefold 1.35.0 library not found")
    folder.mkdir(parents=True, exist_ok=False)
    (folder / "input.tsv").write_bytes(raw)
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        classpath = str(libs / "*")
        subprocess.run(["javac", "-encoding", "UTF-8", "-cp", classpath, "-d", temp,
                        str(ROOT / "RetryTrial.java")], cwd=temp, check=True)
        with (folder / "output.tsv").open("wb") as results, (folder / "engine.txt").open("wb") as log:
            subprocess.run(["java", "-Xmx256m", "-XX:ActiveProcessorCount=2", "-XX:+UseSerialGC",
                            "-cp", temp + os.pathsep + classpath, "RetryTrial"], cwd=temp, check=True,
                           input=raw, stdout=results, stderr=log, timeout=180)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("cases", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--lib", type=Path, default=ROOT / "lib")
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    payload = original(args.cases)
    folder = args.out.resolve()
    if not args.verify:
        solve(folder, args.lib.resolve(), payload)
    require((folder / "input.tsv").read_bytes() == payload, "Mismatch between solver input and source")
    compare(args.cases, folder, args.verify)


def ranges(c):
    """Rebuild the hard constraints in Python from half-open intervals."""
    for day, start, closed in zip(c["dates"], c["starts"], c["occupied"], strict=True):
        def clear(t):
            return all(t + c["duration"] <= a or t >= b for a, b in closed)
        domain = [start] if clear(start) else list(range(start - 180, start + 181, 15))
        allowed = [t for t in domain if 0 <= t and t + c["duration"] < 1440
                   and (day > c["today"] or (day == c["today"] and t > c["now"])) and clear(t)]
        yield domain, allowed


def objective(starts, assigned):
    return [sum(abs(t - original) for original, t in zip(starts, assigned, strict=True)),
            sum(a != b for a, b in pairwise(assigned)), list(assigned)]


def extrema(starts, allowed):
    """Keep the earliest and latest vectors among all two-cost optima."""
    early = late = None
    ties = 0
    for vector in product(*allowed):
        score = objective(starts, vector)
        if early is None or score[:2] < early[:2]:
            early = late = score
            ties = 1
        elif score[:2] == early[:2]:
            early = min(early, score)
            late = max(late, score)
            ties += 1
    return early, late, ties


def check_case(index, record, answer):
    c = record["case"]
    require(int(answer["trial"]) == index, "Solver response out of order")
    require(answer["feasible"] in ("true", "false"), "Bad solver status")
    feasible = answer["feasible"] == "true"
    starts = [int(n) for n in answer["starts"].split(",")]
    domains, allowed = zip(*ranges(c))
    require(all(t in options for t, options in zip(starts, domains, strict=True)), "Unexpected start")
    invalid = [i for i, (t, options) in enumerate(zip(starts, allowed, strict=True), 1) if t not in options]
    blocked = [i for i, options in enumerate(allowed, 1) if not options]
    scored = objective(c["starts"], starts)
    require(len(invalid) == int(answer["invalid"]) and feasible == (not invalid), "Inconsistent hard score")
    require(scored[:2] == [int(answer["minutes"]), int(answer["switches"])], "Bad solver score")
    legal = prod(map(len, allowed))
    early, optimum, ties = extrema(c["starts"], allowed)
    response = scored if feasible else None
    matches = {
        "solver": invalid == blocked and response == optimum,
        "application": (record["observed"] == optimum and bool(record["error"]) == bool(blocked)
                        and not record["problems"]),
        "enumeration": record["optimum"] == optimum and record["combinations"] == legal,
    }
    return dict(id=index, name=c["name"], searchSpace=prod(map(len, domains)), legal=legal, blocked=blocked,
                bestCostVectors=ties, earliestOracle=early,
                oracle=optimum, timefold=response, application=record["observed"], matches=matches)


def compare(source, folder, verify):
    # Read responses only after Timefold has exited and output.tsv has been closed.
    records = json.loads(source.read_bytes())
    log = (folder / "engine.txt").read_text(encoding="utf8")
    require(log.startswith("Engine timefold-solver-core-1.35.0.jar\nJDK "), "Missing solver header")
    require("BRUTE_FORCE seed 9001" in log, "Unknown search")
    for marker in ("Solving started:", "Exhaustive Search phase (0) ended:", "Solving ended:"):
        require(log.count(marker) == len(records), "Missing engine record: " + marker)
    with (folder / "output.tsv").open(encoding="ascii", newline="") as results:
        rows = [check_case(i, record, row) for i, (record, row) in
                enumerate(zip(records, csv.DictReader(results, delimiter="\t"), strict=True), 1)]
    discrepancies = [r["name"] for r in rows if not all(r["matches"].values())]
    good = [r for r in rows if r["timefold"] is not None]
    failed = {r["name"]:r["blocked"] for r in rows if r["blocked"]}
    tied = [r for r in rows if r["bestCostVectors"] > 1]
    cases = "".join(json.dumps(r, separators=(",", ":")) + "\n" for r in rows).encode()
    if not verify:
        (folder / "comparison.jsonl").write_bytes(cases)
    require((folder / "comparison.jsonl").read_bytes() == cases, "Recorded comparison differs")
    keys = ("input.tsv", "engine.txt", "output.tsv", "comparison.jsonl")
    summary = dict(scope="Simulated room data. Timefold receives a schedule only. No live users or DB.",
                   order=["absoluteShiftMinutes", "adjacentStartChanges", "descendingStartVector"],
                   engine=log.splitlines()[:2], sourceSHA256=sha(source.read_bytes()), inputSHA256=INPUTS,
                   modelSHA256=sha((ROOT / "RetryTrial.java").read_bytes()),
                   verifierSHA256=sha(Path(__file__).read_bytes()),
                   files={k:sha((folder / k).read_bytes()) for k in keys}, trials=len(rows),
                   searchSpace=sum(r["searchSpace"] for r in rows), legal=sum(r["legal"] for r in rows),
                   feasible=len(good), impossible=failed, verified=len(rows)-len(discrepancies),
                   discrepancies=discrepancies, totalShift=sum(r["timefold"][0] for r in good),
                   totalSwitches=sum(r["timefold"][1] for r in good),
                   tied=len(tied), uniqueBest=len(good)-len(tied), tieExample=tied[0],
                   example=next(r for r in rows if r["name"] == "reviewer-example"))
    path = folder / "summary.json"
    if verify:
        require(json.loads(path.read_bytes()) == summary, "Previous summary differs")
    else:
        path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf8", newline="\n")
    print("Verified", summary["verified"], "of", len(rows), "cases;", len(good), "feasible;",
          summary["legal"], "legal schedules;", summary["totalShift"], "minutes;",
          summary["totalSwitches"], "time changes")
    require(not discrepancies, "Check discrepancies: " + str(discrepancies))


if __name__ == "__main__":
    main()

