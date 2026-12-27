"""Check the same-package failure, independent repeat, input event trace and corrected suite."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "第十九轮"))
from strict_build import read

TEST = "test_empty_catalog_hides_read_command_until_filters_are_cleared"
MODULE = "interaction_ui_test"
PATH = f"backend/tools/{MODULE}.py"


def check_runs(data):
    counts = Counter()
    assert len(data["runs"]) == 24
    for step, row in enumerate(data["runs"]):
        guarded = bool(step % 2)
        assert row["guarded"] is guarded
        event, = row["events"]
        assert event["route"] == "#/student/courses" and event["matches"] is True
        assert event["view"] in ("student-courses", "student-grades")
        right = event["view"] == "student-courses"
        assert event["courses"] is right and row["disabled"] is right and row["retained"] is right
        if guarded:
            assert right
        counts[guarded, right] += 1
    return counts


def verify():
    old = HERE / "initial"
    latest = HERE.parent
    record = read(HERE / "observed.json")
    jar = read(latest / "rebuild.json")["jarSha256"]
    assert record["jar"] == read(old / "rebuild.json")["jarSha256"] == jar
    assert read(old / "rebuild.json")["commit"] == "97a1a82d8aa1df50f367208ca941f73137b8e028"
    assert record["script"] == sha256((HERE / "probe.py").read_bytes()).hexdigest()
    assert record["playwright"] == "1.58.0" and record["browser"] == "145.0.7632.6"
    changes = read(latest / "changes.json")
    initial = read(old / "changes.json")
    assert changes["entries"] == initial["entries"]
    assert {name: val for name, val in changes["files"].items() if name != PATH} == initial["files"]
    assert PATH not in initial["files"] and PATH in changes["files"]
    expected = read(HERE.parents[1] / "第二十一轮/runtimes.json")["suites"]
    total = 0
    for name in expected:
        path = "all" if name == MODULE else name
        result = read(old / (path + ".json"))
        assert result["sha256"] == jar and result["suite"] == name
        passed = name != MODULE
        assert result["complete"] is passed and result["returnCode"] == (0 if passed else 1)
        cases = result["cases"]
        names = set(expected[name]["tests"])
        if name == "e2e_test":
            names.remove("test_student_can_register_then_lands_on_today")
            names.add("test_student_can_register_then_lands_on_grades")
        assert {c["case"] for c in cases} == names and len(cases) == len(names)
        assert [(c["case"], c["state"]) for c in cases if c["state"] != "passed"] == (
            [] if passed else [(TEST, "failure")])
        total += len(cases)
    assert total == 398
    repeat = read(old / "retry.json")
    assert repeat["sha256"] == jar and repeat["suite"] == MODULE
    assert repeat["complete"] is False and repeat["returnCode"] == 1
    assert len(repeat["cases"]) == 33
    assert {c["case"] for c in repeat["cases"]} == set(expected[MODULE]["tests"])
    assert [(c["case"], c["state"]) for c in repeat["cases"] if c["state"] != "passed"] == [(TEST, "failure")]
    counts = check_runs(record)
    assert counts == {(False, False): 11, (False, True): 1, (True, True): 12}
    print("PASS retained 397/398 and 32/33 failures, course field selected 1/12 vs 12/12")


if __name__ == "__main__":
    if not __debug__:
        sys.exit("Remove -O")
    verify()
