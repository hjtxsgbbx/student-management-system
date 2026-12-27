"""Offline approval compatibility checks. No database, app, or writes."""
from copy import deepcopy
from datetime import date, datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path
import re
import runpy
import sys

HERE = Path(__file__).resolve().parent
OLD = HERE.parents[1] / "第三十三轮"
SCHEMA = HERE.parents[1] / "第三十一轮"
LEGACY = HERE.parents[1] / "第三十轮/malformed"
RUNS = ("old", "noIndex", "indexed")
MIGRATION = "BOOT-INF/classes/db/migration/V14__approval_day_index.sql"
FIRST = date(2037, 9, 14)

# Only the fixture definitions are reused. The old JAR and its historical
# measurements do not stand in for the current run of that scenario.
FIXTURES = runpy.run_path(str(LEGACY / "verify.py"))


def read(path):
    return json.loads(path.read_text("utf8"), object_pairs_hook=FIXTURES["unique"])


def equal(actual, expected, label):
    # JSON treats true, 1 and 1.0 as distinct values even where Python equality does not.
    assert json.dumps(actual, sort_keys=True, allow_nan=False) == json.dumps(
        expected, sort_keys=True, allow_nan=False
    ), label


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def migration_digest():
    entries = [line.split("  ", 1) for line in (HERE.parent / "contents.sha256").read_text("utf8").splitlines()]
    matches = [value for value, name in entries if name == MIGRATION]
    assert len(matches) == 1 and re.fullmatch("[0-9a-f]{64}", matches[0])
    return matches[0]


def register(seen, key, value, label):
    assert re.fullmatch("[0-9a-f]{64}", value) and value != "0" * 64, label
    if key not in seen:
        assert value not in seen.values(), label
        seen[key] = value
    assert seen[key] == value, label


def check_legacy(data):
    assert set(data) == {"inputs", "denied", "sessionsAdded", "states"}
    equal(data["inputs"], FIXTURES["inputs"](), "legacy rows")
    equal(data["sessionsAdded"], 4, "created sessions")
    equal(data["denied"], {"teacher": 403, "student": 403}, "permission denials")
    accepted = ("single", "ordinary", "indented", "approved")
    scenarios = {"initial": accepted, "repeated": accepted, "secondWeek": accepted[1:]}
    for change in ("otherTeacher", "withdrawn", "corruptParent"):
        scenarios[change] = accepted[:2]
        scenarios[change + "Restored"] = accepted
    assert data["states"].keys() == scenarios.keys()
    versions = {}
    for key, labels in scenarios.items():
        state = data["states"][key]
        version = state["resultVersion"]
        register(versions, labels, version, key)
        equal(state, dict(query="20370921" if key == "secondWeek" else "java2026a",
                          status=200, page=dict(page=1, size=25, total=len(labels)),
                          resultVersion=version, hits=[FIXTURES["hit"](name) for name in labels]), key)
    return versions


def extra_inputs():
    single = dict(courseId="crs_01", date="2037-09-14", start="09:00", end="10:30", roomId="rm_a")
    week = dict(firstDate="2037-09-14", roomId="rm_a", duration=90, weeklyStarts=[540] * 52)
    return {
        "week52": json.dumps(week),
        "escaped": json.dumps(single).replace("14", r"1\u0034", 1),
        "legacyTime": json.dumps(dict(single, date="2037-09-14T00:00:00")),
        "padded": json.dumps(dict(single, date=" 2037-09-14 ")),
        "roomText": json.dumps(dict(single, roomId="2037-09-15")),
        "brackets": json.dumps(dict(single, roomId="[" * 104)),
        "otherDay": json.dumps(dict(single, date="2037-09-15")),
        **{f"copy{i:02}": json.dumps(single) for i in range(26)},
    }


def queries():
    # Jan 2 synthetic records descend by ID, then Jan 1 records by ID,
    # then the live retry. Only the keyword search includes otherDay on this date.
    copies = [f"copy{i:02}" for i in reversed(range(26))]
    tail = ["brackets", "roomText", "padded", "legacyTime", "escaped", "week52",
            "single", "weekly", "indented", "retry"]
    day = copies + tail
    week = ["week52", "weekly", "indented", "retry"]
    result = {
        "first": ("20370914", 1, day),
        "second": ("20370914", 2, day),
        "clamp": ("20370914", 11, day),
        "room": ("20370915", 1, ["otherDay"]),
        "week2": ("2037-09-21", 1, week),
        "last": ((FIRST + timedelta(weeks=51)).isoformat(), 1, ["week52"]),
        "after": ((FIRST + timedelta(weeks=52)).isoformat(), 1, []),
        "keyword": ("java2026a", 1, copies + ["otherDay"] + tail),
    }
    result["outside"] = result["reset"] = result["first"]
    for edit in ("actor", "status", "duration"):
        result[edit] = ("2037-09-21", 1, week[:2])
        result[edit + "Reset"] = result["week2"]
    result["escapedKey"] = result["storedReset"] = result["week2"]
    result["escapedMissingParent"] = result["status"]
    result["noRevision"] = result["negativeRevision"] = ("2037-09-21", 1, week[:3])
    remaining = [label for label in day if label != "copy00"]
    result["mixedCourse"] = ("20370914", 1, remaining)
    result["mixedCourseEnd"] = ("20370914", 2, remaining)
    return result


def check_run(run, previous_versions):
    scenarios = queries()
    assert run.keys() == scenarios.keys()
    versions, pages = {}, {}
    for key, (term, requested, labels) in scenarios.items():
        item = run[key]
        page = min(requested, max(1, (len(labels) + 24) // 25))
        visible = labels[25 * (page - 1):25 * page]
        version, fingerprint = item["version"], item["digest"]
        equal(item, dict(term=term, requested=requested, page=dict(page=page, size=25, total=len(labels)),
                         status=200, version=version, labels=visible, digest=fingerprint), key)
        # Only a changed summary on page 2 can alter the full version while
        # both the visible IDs and public row digest on page 1 remain identical.
        register(versions, (tuple(labels), key == "outside"), version, key + " full version")
        register(pages, tuple(visible), fingerprint, key + " visible fields")
        if not labels:
            assert version == sha256(b"").hexdigest() and fingerprint == sha256(b"[]").hexdigest()
    assert len(versions) == 10 and len(pages) == 9
    assert set(versions.values()).isdisjoint(previous_versions)


def verify(data):
    assert set(data) == {
        "jars", "collector", "scenario", "migration", "started", "ended", "mysql", "oldSchema",
        "legacy", "extras", "snapshots", "indexes", *RUNS,
    }
    equal(data["jars"], [read(root / "rebuild.json")["jarSha256"] for root in (OLD, HERE.parent)], "builds")
    assert data["jars"][0] != data["jars"][1]
    assert data["collector"] == digest(HERE / "compare.py")
    assert data["scenario"] == digest(LEGACY / "capture.py")
    assert data["migration"] == migration_digest()
    assert data["oldSchema"] == read(SCHEMA / "sql.json")["01-schema.sql"]
    assert data["mysql"] == "8.4.11 Win64"
    start, finish = (datetime.fromisoformat(data[key]) for key in ("started", "ended"))
    assert start.tzinfo and finish.tzinfo and start < finish
    previous = check_legacy(data["legacy"])
    equal(data["extras"], extra_inputs(), "additional fixtures")
    equal(data["indexes"], [0, 1], "visible expression index")
    snapshot = data["snapshots"][0]
    assert re.fullmatch("[0-9a-f]{64}", snapshot["digest"]) and snapshot["digest"] != "0" * 64
    equal(data["snapshots"], [dict(rows=51, digest=snapshot["digest"])] * 3, "stored row snapshots")
    for name in RUNS:
        check_run(data[name], previous.values())
        equal(data[name], data["old"], name + " differs from prior build")


def negatives(data):
    first = data["old"]["first"]
    edits = [
        (("collector",), ""), (("scenario",), ""), (("jars", 1), data["jars"][0]),
        (("oldSchema",), ""), (("migration",), ""), (("ended",), data["started"]),
        (("indexes", 0), 1), (("indexes", 1), 0), (("indexes", 1), True),
        (("snapshots", 0, "rows"), 50), (("snapshots", 2, "digest"), "0" * 64),
        (("legacy", "inputs", "deep151", "raw"), "[]"),
        (("legacy", "denied", "teacher"), 200),
        (("legacy", "states", "secondWeek", "hits", 0, "dates"), []),
        (("legacy", "states", "corruptParent", "page", "total"), 4),
        (("legacy", "states", "withdrawnRestored", "resultVersion"), "0" * 64),
        (("extras", "week52"), data["extras"]["copy00"]), (("extras", "escaped"), ""),
        (("noIndex", "first", "version"), "a" * 64),
        (("indexed", "week2", "status"), 500),
        (("indexed", "room", "digest"), "b" * 64),
        (("*", "first", "labels", 0), "copy00"),
        (("*", "second", "labels", 0), "copy01"),
        (("*", "second", "page", "total"), 35),
        (("*", "second", "version"), data["old"]["room"]["version"]),
        (("*", "clamp", "page", "page"), 11),
        (("*", "clamp", "requested"), 2),
        (("*", "room", "labels"), ["roomText"]),
        (("*", "last", "labels"), []), (("*", "after", "labels"), ["week52"]),
        (("*", "after", "version"), "c" * 64),
        (("*", "keyword", "page", "total"), 36),
        (("*", "outside", "version"), first["version"]),
        (("*", "outside", "digest"), data["old"]["second"]["digest"]),
        (("*", "reset", "version"), data["old"]["outside"]["version"]),
    ]
    for edit in ("actor", "status", "duration"):
        edits.append((("*", edit, "labels"), data["old"]["week2"]["labels"]))
        edits.append((("*", edit + "Reset", "version"), data["old"][edit]["version"]))
    for key in ("escapedKey", "storedReset", "escapedMissingParent", "noRevision",
                "negativeRevision", "mixedCourse", "mixedCourseEnd"):
        edits.append((("*", key, "page", "total"), 51))
    for path, replacement in edits:
        altered = deepcopy(data)
        # Mutate every run identically to test errors a simple comparison would miss.
        for key in RUNS if path[0] == "*" else (path[0],):
            obj = altered
            keys = (key, *path[1:])
            for part in keys[:-1]:
                obj = obj[part]
            obj[keys[-1]] = replacement
        try:
            verify(altered)
        except AssertionError:
            continue
        raise AssertionError(f"Accepted alteration {path}")
    return len(edits)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) not in (1, 2):
        sys.exit("Use unoptimized Python. Optional path to observed.json.")
    record = read(Path(sys.argv[1]) if len(sys.argv) == 2 else HERE / "observed.json")
    verify(record)
    print("PASS 51 stored rows, 9 legacy reads, 2 denials, 3 x 23 searches,",
          negatives(record), "negative checks")
