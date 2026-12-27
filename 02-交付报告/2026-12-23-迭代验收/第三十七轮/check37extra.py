"""Cross-check the two frozen builds, full key sequences and documented open issue."""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
OLD = "cf6d1670a79a6052dc65922ce4bfab0df75dd260bb107e837c69c559a82d7407"
FINAL = "ef6e829c04aeba24ea1dac604dcf84b5a923823a927947b441bb18f8caf6598f"
TARGETS = {
    "detail": ("link:courses", "#retry-detail", "student-course-detail H1"),
    "report": ("link:report", "#retry-report", "transcript H1"),
    "today": ("rail:today", "#retry-letter", "#marksNote"),
}


def read(path):
    return json.loads((HERE / path).read_bytes())


def owners(stage, jar):
    record = read(f"owners/{stage}/evidence.json")
    assert record["jar"] == jar and record["stage"] == stage
    for visit in record["visits"]:
        checksums = None
        for page in visit["pages"].values():
            own = page["control"]["bodySHA256"]
            cases = {k: v["attempt"]["bodySHA256"] for k, v in page["tests"].items()}
            assert checksums is None or cases == checksums
            checksums = cases
            assert (cases["noOwner"] == own) == (stage == "before")
            assert all(h != own for k, h in cases.items() if k != "noOwner")
            assert len(set(cases.values())) == len(cases)


def keyboard(stage, jar):
    record = read(f"focus/{stage}.json")
    assert record["jar"] == jar and len(record["rows"]) == 48
    fixed = stage == "after"
    for row in record["rows"]:
        case, view = row["case"], row["view"]
        entry, retry, success = TARGETS[view]
        enters = [target for key, target, trusted in row["keys"] if key == "Enter"]
        expected = [entry, retry, retry] if case == "repeat" else [] if case == "leave-error" else [retry]
        if case.startswith("leave-"):
            expected.append("rail:courses")
        elif view == "today":
            expected.append("#marksNote")
        assert enters == expected
        if "delay" in row:
            delay = row["delay"]
            retained = delay["sameElement"] and delay["before"]["focus"] == delay["after"]["focus"] and not delay["moves"]
            assert bool(retained) == (fixed or not (case == "move-success" and view == "detail"))
            if fixed:
                assert delay["after"]["centerVisible"] and delay["after"]["focusVisible"]
            continue
        for failure in row["failures"]:
            if fixed:
                assert failure["focus"] == "main H4" and failure["centerVisible"]
                assert failure["tabCount"] == 1 and failure["tabs"] == [retry]
                assert failure["atRetry"]["centerVisible"] and failure["atRetry"]["focusVisible"]
            elif case != "repeat":
                assert failure["tabCount"] == (24 if view == "today" else 12)
        actual = row["recovery"]
        assert actual["focus"] == (success if fixed else "BODY")
        if fixed:
            assert actual["centerVisible"] and actual["focusVisible"]
            assert actual["nextTab"]["focus"] == ("link:reviews" if view == "detail" else "BODY")


def calendar():
    data = read("calendar/observations.json")
    files = read("changes.json")["files"]
    for name, checksum in data["sha256"].items():
        assert checksum == files["backend/src/main/resources/static/" + name]["after"]
    assert len(data["cases"]) == 8
    for row in data["cases"]:
        after = row["after"]
        assert row["before"]["fullyVisible"] and after["activeId"] == "retry-letter"
        passed = after["fullyVisible"] and after["centerVisible"]
        assert passed == row["passed"] == (not row["calendarRetry"] or row["width"] == 1280 and row["height"] == 920)
    print("OPEN ISSUE: 3/4 calendar retries move the focused grade retry out of view")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O")
    for name, build in [("before", OLD), ("after", FINAL)]:
        owners(name, build)
        keyboard(name, build)
    print("PASS course response binding, keyboard focus and navigation checks")
    calendar()
