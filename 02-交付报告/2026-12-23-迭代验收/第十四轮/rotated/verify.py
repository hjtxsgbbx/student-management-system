"""Validate the archived rotation evidence offline. Python 3.10+ standard library only."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
from statistics import median
import sys

ROOT = Path(__file__).resolve().parent
ARCHIVE_SHA256 = "8b2b19d1ffa7ef51882de9da363a179fcc536e56d7aab56f24eacb98c0ea9e43"
CASES = ["test_status_definitions_keep_empty_separate_from_ready[missing-1-3 / 10]",
         "test_combined_course_status_search_updates_all_visible_metrics",
         "test_malformed_percent_query_does_not_break_board"]
LABELS = dict(zip(CASES, ["missing", "combined", "malformed"]))


def digest(file):
    return sha256(file.read_bytes()).hexdigest()


def overlap(records):
    events = []
    for task in records:
        for call in task["calls"]:
            events.extend([(call["startNs"], 1), (call["endNs"], -1)])
    current = peak = 0
    for _, delta in sorted(events):
        current += delta
        peak = max(peak, current)
    return peak


def check_task(task, offset):
    order = CASES[offset:] + CASES[:offset]
    assert [entry["case"] for entry in task["cases"]] == order, task["key"]
    assert [entry["case"] for entry in task["calls"]] == order, task["key"]
    assert task["pid"] > 0
    assert task["exit"] in (0, 1)
    assert bool(task["exit"]) == any(x["state"] != "passed" for x in task["cases"])
    assert bool(task["output"]) == bool(task["exit"])
    last = task["startNs"]
    for result, call in zip(task["cases"], task["calls"], strict=True):
        assert last <= call["startNs"] < call["endNs"] <= task["endNs"], task["key"]
        last = call["endNs"]
        assert result["seconds"] > 0
        assert result["state"] in ("passed", "failure")
        assert call["failed"] is (result["state"] == "failure")
        assert call["requests"] == len(call["paths"])
        assert call["lastPaths"] == call["paths"][-4:]
        assert all(p.startswith("/") and "?" not in p and "#" not in p for p in call["paths"])
        assert [p for _, p in call["api"]] == [p for p in call["paths"] if p.startswith("/api/")]
        assert isinstance(call["errors"], list)
        if call["failed"]:
            error = result["error"]
            assert error
            if "Board navigation timeout:" in error:
                assert "Board navigation timeout: "+str(call["requests"])+" requests" in error
                assert "Timeout 2500ms exceeded" in error
        else:
            assert result["error"] is None and not call["errors"]
            assert ["GET", "/api/teacher/gradebook"] in call["api"]
            assert all(method == "GET" for method, _ in call["api"])


def verify(folder, source=None):
    if not __debug__:
        raise RuntimeError("Run without -O so integrity checks are enabled")
    path = folder / "results.json"
    if folder.resolve() == ROOT:
        assert digest(path) == ARCHIVE_SHA256, "Archived results.json checksum mismatch"
    raw = path.read_text("utf8")
    assert not re.search(r"(?i)[a-z]:[\\/]+users[\\/]+|/home/[^/]+/|/Users/[^/]+/", raw)
    r = json.loads(raw)
    assert r["timeoutMs"] == 2500 and r["unchanged"] is True
    assert r["script"] == digest(ROOT / "run.py")
    assert r["probe"] == digest(ROOT / "board_call_probe.py")
    tools = [Path("tools/"+x+".py") for x in ("board_studio_ui_test", "e2e_test", "pytest_entry")]
    assert set(r["sources"]) >= {p.as_posix() for p in tools} | {"src/main/resources/static/index.html"}
    assert len(r["sources"]) == 82
    assert all(re.fullmatch("[0-9a-f]{64}", s) for s in r["sources"].values())
    if source:
        files = tools + [p.relative_to(source) for p in (source/"src/main/resources/static").rglob("*")
                         if p.is_file()]
        assert {p.as_posix(): digest(source/p) for p in files} == r["sources"], "Backend differs"
    records = r["trials"]
    assert len(records) == 12
    completed = 0
    peaks = []
    for step in range(3):
        serial, *group = records[4*step:4*step+4]
        assert serial["key"] == f"serial-{step+1}"
        assert [t["key"] for t in group] == [f"parallel-{step+1}-{i}" for i in range(1, 4)]
        assert len({t["pid"] for t in group}) == 3
        assert completed < serial["startNs"] < serial["endNs"] <= min(t["startNs"] for t in group)
        assert max(t["startNs"] for t in group) < min(t["endNs"] for t in group)
        completed = max(t["endNs"] for t in group)
        check_task(serial, step)
        for i, task in enumerate(group):
            check_task(task, (step+i) % 3)
        peaks.append(overlap(group))
        assert peaks[-1] >= 2, "No overlap in test calls"
    versions = {call["edge"] for t in records for call in t["calls"]}
    assert len(versions) == 1
    print("Python", r["python"], "pytest", r["pytest"], "Playwright", r["playwright"],
          "Edge", *versions, "parallel call peaks", peaks)
    calls = [call for task in records for call in task["calls"]]
    print("Requests", sum(c["requests"] for c in calls),
          "mock API", sum(len(c["api"]) for c in calls),
          "page errors", sum(len(c["errors"]) for c in calls))
    failures = 0
    for mode, n in [("serial", 1), ("parallel", 3)]:
        rows = [(t["key"], i, c, t["calls"][i]) for t in records if t["key"].startswith(mode)
                for i, c in enumerate(t["cases"])]
        assert Counter((i, c["case"]) for _, i, c, _ in rows) == {
            (i, case): n for i in range(3) for case in CASES}
        times = [c["seconds"] for _, _, c, _ in rows]
        failed = sum(call["failed"] for _, _, _, call in rows)
        failures += failed
        print(mode, "passed", len(rows) - failed, "/", len(rows),
              "JUnit seconds median", median(times), "max", max(times))
        for i in range(3):
            items = [call for _, pos, _, call in rows if pos == i]
            durations = [(c["endNs"] - c["startNs"]) / 1e6 for c in items]
            print("  slot", i+1, "failed", sum(c["failed"] for c in items), "/", len(items),
                  "call median ms", round(median(durations), 1))
        for case, label in LABELS.items():
            medians = [median((call["endNs"] - call["startNs"]) / 1e6
                              for _, pos, c, call in rows if pos == i and c["case"] == case)
                       for i in range(3)]
            print(" ", label, "slot medians ms", [round(x, 1) for x in medians])
        for key, pos, c, call in rows:
            if call["failed"]:
                print("  FAILED", key, "slot", pos+1, LABELS[c["case"]], "requests", call["requests"],
                      "API", call["api"], "errors", call["errors"], c["error"][-225:])
    print("Evidence integrity PASS (12 processes, 36 cases).")
    print("Test outcome", "FAIL" if failures else "PASS", "failures", failures, "/ 36")
    return failures


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", nargs="?", type=Path, default=ROOT)
    parser.add_argument("backend", nargs="?", type=Path)
    parser.add_argument("--strict", action="store_true", help="Return 1 on archived test failures")
    args = parser.parse_args()
    try:
        failures = verify(args.folder, args.backend)
    except (ValueError, OSError, KeyError, TypeError, AssertionError, RuntimeError) as exc:
        print("Evidence integrity FAIL:", type(exc).__name__, str(exc), file=sys.stderr)
        sys.exit(2)
    if failures and (args.strict or args.folder.resolve() != ROOT):
        sys.exit(1)
