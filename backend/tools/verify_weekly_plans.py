"""Compare shared and per-week times on the same schedule. Uses disposable teaching databases only."""
import argparse
from datetime import date, timedelta
from itertools import product
import json
import os
from pathlib import Path
import subprocess
import zipfile

from local_test_server import assert_runtime_fixture_free, fixture_args, server_env, test_server
from page_evidence import package_digest
from verify_routes import Audit


def clock(t):
    return f"{t // 60:02d}:{t % 60:02d}"


def number(t):
    h, m = map(int, t.split(":"))
    return h * 60 + m


def validate_slots(slot, slots, options, *, nearest=True):
    assert len(slots) == len(options)
    shifts = []
    for entry, choices in zip(slots, options):
        offset = number(entry["start"]) - number(slot["start"])
        assert offset == entry["shiftMinutes"] and offset in choices
        if nearest:
            assert abs(offset) == min(map(abs, choices))
        assert entry["start"] == clock(number(slot["start"]) + offset)
        assert entry["end"] == clock(number(slot["end"]) + offset)
        shifts.append(offset)
    return shifts


def cases():
    # Groups use the same four Mondays. No estimates of real-world prevalence.
    for day, count in ((5, 3), (12, 2), (19, 1), (19, 2)):
        for start in range(480, 601, 30):
            for duration in (60, 90, 120):
                yield dict(courseId="crs_01", roomId="rm_a", date=f"2026-10-{day:02d}",
                           start=clock(start), end=clock(start + duration)), count


def independent_starts(slot, count):
    # Independent half-open interval checks against the injected teaching events.
    blocked = {5: (360, 630), 12: (540, 810), 26: (300, 900)}
    start, end = number(slot["start"]), number(slot["end"])
    free = []
    for i in range(count):
        day = date.fromisoformat(slot["date"]) + timedelta(weeks=i)
        occupied = blocked.get(day.day)
        free.append({s for s in range(-180, 181, 15)
                     if not occupied or start + s >= occupied[1] or end + s <= occupied[0]})
    return free


def solve_packaged(jar, inputs, *, compare=False):
    with zipfile.ZipFile(jar) as archive:
        module = archive.read("BOOT-INF/classes/static/weekly-planner.js").decode("utf-8")
    # Keep input JSON separate from trusted packaged program text.
    script = ("global.window = {};\n" + module + """
        const inputs = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));
        const planner = window.WeeklyPlanner;
        process.stdout.write(JSON.stringify(inputs.map(([plan,slot])=>process.argv[1]==='compare'
          ? [planner.solve(plan,slot), planner.alternative(plan,slot)] : planner.solve(plan,slot))));
    """)
    result = subprocess.run(["node", "-e", script, "compare" if compare else "single"],
                            input=json.dumps(inputs), encoding="utf-8",
                            stdout=subprocess.PIPE, timeout=30, check=True)
    return json.loads(result.stdout)


def stable_cost(path):
    return (sum(a != b for a, b in zip(path, path[1:])), sum(t != 0 for t in path),
            sum(map(abs, path)), tuple(-t for t in path))


def confirm_preview(audit, token, slot, solution):
    proposed = [dict(slot, date=(date.fromisoformat(slot["date"]) + timedelta(weeks=i)).isoformat(),
                     start=t["start"], end=t["end"]) for i, t in enumerate(solution["slots"])]
    check = audit.call("POST", "/schedule/sessions", token,
                       {"kind": "CLASS", "rows": proposed, "preview": True})
    assert not check["saved"] and not check["conflicts"]


def measure(jar, use_flexible):
    assert_runtime_fixture_free(jar)
    digest = package_digest(jar)
    with test_server(*fixture_args(), "--management.endpoints.web.exposure.include=health,mappings",
                     jar=jar, env=server_env(os.environ, True)) as base:
        audit = Audit(base)
        token = audit.login("teacher01")
        rows = [dict(courseId="crs_02", roomId="rm_a", date=f"2026-10-{day:02d}", start=start, end=end)
                for day, start, end in [(5, "06:00", "10:30"), (12, "09:00", "13:30"), (26, "05:00", "15:00")]]
        saved = audit.call("POST", "/schedule/sessions", token, {"kind": "CLASS", "rows": rows})
        assert len(saved["saved"]) == 3
        before = audit.call("GET", "/schedule", token)["sessions"]
        requests = list(cases())
        assert len(requests) == 60
        inputs = [(audit.call("POST", "/schedule/suggestions", token, {"slot": slot, "weeks": weeks}), slot)
                  for slot, weeks in requests]
        results = solve_packaged(jar, inputs, compare=True) if use_flexible else [(None, None)] * len(inputs)
        assert len(results) == len(inputs)
        records = []
        for (plan, slot), (solution, alternative), (_, count) in zip(inputs, results, requests, strict=True):
            assert plan["weeks"] == count
            assert plan["lastDate"] == (date.fromisoformat(slot["date"]) + timedelta(weeks=count - 1)).isoformat()
            options = independent_starts(slot, count)
            common = set.intersection(*options)
            assert len(common) == plan["availableStarts"]
            best = sorted(common, key=lambda offset: (abs(offset), -offset))[:3]
            assert len(best) == len(plan["sameRoom"])
            for choice, shift in zip(plan["sameRoom"], best, strict=True):
                assert choice["roomId"] == slot["roomId"] and choice["shiftMinutes"] == shift
                assert choice["start"][:5] == clock(number(slot["start"]) + shift)
                assert choice["end"][:5] == clock(number(slot["end"]) + shift)
            for window, shift in zip(plan["roomTimeline"], range(-180, 181, 15), strict=True):
                assert window["start"][:5] == clock(number(slot["start"]) + shift)
                assert window["end"][:5] == clock(number(slot["end"]) + shift)
                assert window["conflictWeeks"] == [i + 1 for i, row in enumerate(options) if shift not in row]
            blocked = [i + 1 for i, choices in enumerate(options) if not choices]
            original_clashes = [i + 1 for i, choices in enumerate(options) if 0 not in choices]
            assert original_clashes == plan["conflictWeeks"]
            record = dict(date=slot["date"], weeks=count, start=slot["start"], end=slot["end"],
                          shared=len(common), conflicts=original_clashes, blocked=blocked)
            if use_flexible and original_clashes:
                assert solution is not None and solution["blockedWeeks"] == blocked
                if not blocked:
                    shifts = validate_slots(slot, solution["slots"], options)
                    assert solution["totalShift"] == sum(map(abs, shifts))
                    assert solution["maxShift"] == max(map(abs, shifts))
                    assert solution["switches"] == sum(a != b for a, b in zip(shifts, shifts[1:]))
                    record.update(shifts=shifts, total=solution["totalShift"], switches=solution["switches"])
                    confirm_preview(audit, token, slot, solution)
                    best = min(product(*options), key=stable_cost)
                    changes, moved, total, _ = stable_cost(best)
                    if changes < solution["switches"]:
                        assert alternative and not alternative["blockedWeeks"]
                        picked = validate_slots(slot, alternative["slots"], options, nearest=False)
                        assert tuple(picked) == best
                        assert total == alternative["totalShift"] and changes == alternative["switches"]
                        assert alternative["maxShift"] == max(map(abs, best))
                        confirm_preview(audit, token, slot, alternative)
                        record.update(alternative=picked, fewerSwitches=solution["switches"] - changes,
                                      extraWeeks=moved - sum(t != 0 for t in shifts),
                                      extraMinutes=total - solution["totalShift"])
                    else:
                        assert alternative is None
                else:
                    assert not solution.get("slots") and alternative is None
            else:
                assert solution is None and alternative is None
            records.append(record)
        assert before == audit.call("GET", "/schedule", token)["sessions"]
    assert package_digest(jar) == digest
    print(digest, len(records), "cases verified", flush=True)
    return digest, records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jar", type=Path, required=True)
    parser.add_argument("--baseline", type=Path, help="Optional pre-change JAR for a paired comparison")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not __debug__ or args.output.exists():
        parser.error("Assertions must be enabled and output must be a new file.")
    report = {}
    if args.baseline:
        if package_digest(args.baseline) == package_digest(args.jar):
            parser.error("Paired comparison needs different builds.")
        report["baseline"], previous = measure(args.baseline.resolve(), False)
    report["jar"], records = measure(args.jar.resolve(), True)
    if args.baseline:
        assert previous == [{k: row[k] for k in baseline} for baseline, row in zip(previous, records)]
    report.update(cases=len(records), common=sum(bool(r["shared"]) for r in records),
                  feasible=sum(not r["blocked"] for r in records),
                  extra=sum(not r["shared"] and "shifts" in r for r in records),
                  blocked=sum(bool(r["blocked"]) for r in records),
                  serverPreviews=sum("shifts" in r for r in records),
                  alternativePreviews=sum("alternative" in r for r in records),
                  fewerSwitches=sum(r.get("fewerSwitches", 0) for r in records),
                  extraWeeks=sum(r.get("extraWeeks", 0) for r in records),
                  extraMinutes=sum(r.get("extraMinutes", 0) for r in records))
    assert report["cases"] == 60 and report["feasible"] == report["common"] + report["extra"]
    assert report["serverPreviews"] == sum(bool(r["conflicts"]) and not r["blocked"] for r in records)
    print(report)
    report["samples"] = records
    args.output.parent.mkdir(exist_ok=True, parents=True)
    with args.output.open("x", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
        f.write("\n")


if __name__ == "__main__":
    main()
