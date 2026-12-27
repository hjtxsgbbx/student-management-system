"""Offline checks require Python >= 3.10. Pass the backend path as argument 2 to compare sources."""
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import sys

ROOT = Path(__file__).resolve().parent
CASES = ["test_status_definitions_keep_empty_separate_from_ready[missing-1-3 / 10]",
         "test_combined_course_status_search_updates_all_visible_metrics",
         "test_malformed_percent_query_does_not_break_board"]


def digest(file):
    return sha256(file.read_bytes()).hexdigest()


def overlap(records):
    """Maximum simultaneous pytest call intervals, not just process lifetime."""
    events = []
    for record in records:
        for call in record["calls"]:
            events.extend([(call["startNs"],1), (call["endNs"],-1)])
    peak = active = 0
    for _, change in sorted(events):
        active += change
        peak = max(peak, active)
    return peak


def verify(folder, source=None):
    if not __debug__:
        raise RuntimeError("Enable assertions")
    r = json.loads((folder/"results.json").read_text("utf8"))
    assert r["unchanged"]
    assert r["script"] == digest(ROOT/"run.py")
    assert r["probe"] == digest(ROOT/"board_call_probe.py")
    assert set(r["sources"]) >= {"tools/board_studio_ui_test.py", "tools/e2e_test.py",
                                 "tools/pytest_entry.py", "src/main/resources/static/index.html"}
    assert len(r["sources"]) == 82
    if source:
        files = [Path("tools/"+x+".py") for x in ("board_studio_ui_test","e2e_test","pytest_entry")]
        files += [p.relative_to(source) for p in (source/"src/main/resources/static").rglob("*") if p.is_file()]
        assert {p.as_posix(): digest(source/p) for p in files} == r["sources"]
    previous = ROOT.parent.parent/"第十二轮/first-run/board_studio_ui_test.json"
    if previous.exists():
        cases = json.loads(previous.read_text("utf8"))["cases"]
        assert [x["case"] for x in cases if x["state"]!="passed"] == CASES
    records = r["trials"]
    assert len(records)==12
    by_key = {row["key"]:row for row in records}
    assert len(by_key)==12
    completed = 0
    failures = []
    versions = set()
    serial_times, parallel_times, peaks = [], [], []
    for round_id in range(1,4):
        serial = by_key[f"serial-{round_id}"]
        group = [by_key[f"parallel-{round_id}-{i}"] for i in range(1,4)]
        assert len({x["pid"] for x in group})==3
        assert completed < serial["startNs"] < serial["endNs"] <= min(x["startNs"] for x in group)
        assert max(x["startNs"] for x in group) < min(x["endNs"] for x in group)
        assert overlap([serial]) == 1
        peaks.append(overlap(group))
        assert peaks[-1] >= 2
        completed = max(x["endNs"] for x in group)
        for task in [serial]+group:
            assert [x["case"] for x in task["cases"]] == CASES
            assert [x["case"] for x in task["calls"]] == CASES
            if task["exit"]:
                assert task["output"]
                failures.append(task["key"])
            last = task["startNs"]
            for entry, call in zip(task["cases"],task["calls"],strict=True):
                versions.add(call["edge"])
                assert last <= call["startNs"] < call["endNs"] <= task["endNs"]
                last = call["endNs"]
                if entry["state"] != "passed":
                    assert entry["error"]
                    failures.append(task["key"]+"/"+entry["case"])
                else:
                    assert not call["failed"] and not call["errors"] and entry["error"] is None
                    assert call["requests"] > 0 and ["GET","/api/teacher/gradebook"] in call["api"]
                assert entry["seconds"]>0
                dest = serial_times if task is serial else parallel_times
                dest.append(entry["seconds"])
    assert len(versions)==1
    print("Edge",*versions,"parallel call peaks",peaks)
    for name, times in [("serial",serial_times),("parallel",parallel_times)]:
        print(name,len(times),"JUnit seconds: median",median(times),"max",max(times))
    failed_counts = []
    for work in (records[::4], [row for row in records if row["key"].startswith("parallel-")]):
        failed_counts.append(sum(1 for t in work for c in t["cases"] if c["state"]!="passed"))
    print("Observed failures (serial, parallel)", failed_counts)
    for trial in records:
        assert (trial["exit"]!=0)==any(c["state"]!="passed" for c in trial["cases"])
        for c, call in zip(trial["cases"], trial["calls"], strict=True):
            if c["state"]!="passed":
                message = c["error"]
                print(trial["key"], c["case"], c["state"], message[-225:])
                assert call["failed"]
                if "Board navigation timeout:" in message:
                    assert "Board navigation timeout: "+str(call["requests"])+" requests" in message
                    assert "Timeout 2500ms exceeded" in message
    if folder.resolve()==ROOT:
        assert digest(folder/"results.json") == "4ef3952f252b6f940fd8690dfd36dabea8ce9bd0692374c7da985eed60d8b4f7"
        assert failed_counts==[0, 3]
    elif failures:
        raise ValueError(failures)
    print("Checked 36 case records. Evidence integrity only. Failures remain in the report.")


if __name__=="__main__":
    verify(Path(sys.argv[1]) if len(sys.argv)>1 else ROOT,Path(sys.argv[2]) if len(sys.argv)>2 else None)
