"""Run the JAR's WeeklyPlanner.solve on the shared subset of the existing 392 cases."""
import argparse
import json
from pathlib import Path
import subprocess
import zipfile

from multi10 import cases, digest, rows


NODE = r"""
const fs = require('node:fs'), vm = require('node:vm');
const {source, inputs} = JSON.parse(fs.readFileSync(0, 'utf8'));
const planner = vm.runInNewContext(source + '\nwindow.WeeklyPlanner', {window:{}});
process.stdout.write(JSON.stringify(inputs.map(({plan, slot}) => planner.solve(plan, slot))));
"""


def shared_cases():
    """WeeklyPlanner takes one common original start, without a clock filter."""
    for index, c in enumerate(cases(), 1):
        if len(set(c["starts"])) != 1 or c["today"] >= c["dates"][0]:
            continue
        center, duration = c["starts"][0], c["duration"]
        slot = rows(c, c["starts"])[0]
        timeline = []
        for minute in range(center - 180, center + 181, 15):
            if minute < 0 or minute + duration >= 1440:
                continue
            hits = [week for week, blocks in enumerate(c["occupied"], 1)
                    if any(a < minute + duration and b > minute for a, b in blocks)]
            start_h, start_m = divmod(minute, 60)
            end_h, end_m = divmod(minute + duration, 60)
            timeline.append(dict(start=f"{start_h:02d}:{start_m:02d}", end=f"{end_h:02d}:{end_m:02d}",
                                 conflictWeeks=hits))
        conflicts = next(t["conflictWeeks"] for t in timeline if t["start"] == slot["start"])
        if conflicts:
            plan = dict(weeks=len(c["starts"]), lastDate=c["dates"][-1], roomTooSmall=False,
                        suitableRooms=1, conflictWeeks=conflicts, roomTimeline=timeline)
            yield dict(id=index, plan=plan, slot=slot)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("jar", type=Path)
    parser.add_argument("matrix", type=Path, help="output folder from multi10.py")
    args = parser.parse_args()
    summary = json.loads((args.matrix / "summary.json").read_bytes())
    jar = digest(args.jar.read_bytes())
    if jar != summary["jarSha256"]:
        raise ValueError("Use the same JAR for the initial and retry runs")
    with zipfile.ZipFile(args.jar) as bundle:
        source = bundle.read("BOOT-INF/classes/static/weekly-planner.js")
    inputs = list(shared_cases())
    payload = json.dumps(dict(source=source.decode("utf-8-sig"), inputs=inputs))
    process = subprocess.run(["node", "-e", NODE], input=payload, capture_output=True, check=True,
                             text=True, encoding="utf-8", timeout=60)
    matrix = json.loads((args.matrix / "cases.json").read_bytes())
    results = []
    for sample, answer in zip(inputs, json.loads(process.stdout), strict=True):
        index = sample["id"]
        record = matrix[index - 1]
        if not answer:
            raise ValueError(f"WeeklyPlanner rejected input {index}")
        vector = [s + w["shiftMinutes"] for s, w in
                  zip(record["case"]["starts"], answer["slots"], strict=True)] if "slots" in answer else None
        retry = record["observed"][2] if record["observed"] else None
        results.append(dict(id=index, initial=answer, starts=vector, retry=retry, same=vector == retry))
    report = dict(jarSha256=jar, weeklyPlannerSha256=digest(source), scriptSha256=digest(Path(__file__).read_bytes()),
                  inputSha256=digest(json.dumps(inputs, sort_keys=True).encode()),
                  total=len(results), different=sum(not r["same"] for r in results), results=results)
    if digest(args.jar.read_bytes()) != jar:
        raise ValueError("JAR changed during the experiment")
    with (args.matrix / "initial.json").open("x", encoding="utf-8", newline="\n") as output:
        output.write(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(f"Initial vs retry: {report['different']} different in {len(results)} shared cases")


if __name__ == "__main__":
    main()
