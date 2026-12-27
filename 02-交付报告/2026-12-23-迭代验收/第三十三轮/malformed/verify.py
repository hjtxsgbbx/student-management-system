"""Reconstruct the archived inputs and expected public search results without a server."""
from copy import deepcopy
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
JAR = "581bcde438222d350fd00d2453743d639e38896ce24b01f08f999b6a470c4a59"
FIXTURE = "b06f13f79cc093cb0a81699c0f7e8a9fd4a133685703db421732bdbfd5f9e9e2"
DAYS = ["2037-09-14", "2037-09-21", "2037-09-28", "2037-10-05"]
LABELS = ["single", "ordinary", "indented", "approved"]
CHANGES = ("otherTeacher", "withdrawn", "corruptParent")


def unique(pairs):
    value = dict(pairs)
    assert len(value) == len(pairs)
    return value


def check_equal(actual, expected):
    assert json.dumps(actual, sort_keys=True, allow_nan=False) == json.dumps(expected, sort_keys=True, allow_nan=False)


def compact(value):
    return json.dumps(value, separators=(",", ":"))


def inputs():
    week = dict(firstDate=DAYS[0], roomId="rm_a", duration=90, weeklyStarts=[540, 630, 840, 900])
    old = compact(dict(week, weeklyStarts=[540]*4))
    child = dict(week, retryOf="<parent>")
    raw = {
        "parent": old, "upperParent": old, "approved": compact(child),
        "indented": json.dumps(dict(reversed(list(child.items()))), indent=2),
        "ordinary": json.dumps(week),
        "single": compact(dict(courseId="crs_01", date=DAYS[0], start="09:00", end="10:30", roomId="rm_a")),
        "broken": '{"roomId":',
        "deep151": "["*151 + "]"*151,
        "missing": json.dumps(dict(week, retryOf="f"*32)),
        "upperLink": json.dumps(dict(week, retryOf="D"*32)),
        "lowerAlias": json.dumps(dict(week, retryOf="d"*32)),
        "extra": json.dumps(dict(child, unexpected="x")),
        "duplicate": '{"duration":90,' + json.dumps(child)[1:],
        "trailing": json.dumps(child) + " []",
        "badWeek": json.dumps(dict(child, weeklyStarts=[540, 630, 840, 1440])),
        "wrongRoom": json.dumps(dict(child, roomId="rm_x")),
        "spectator": json.dumps(child),
        "revision": json.dumps(child),
    }
    return {name: dict(status="REJECTED" if name in ("parent", "upperParent") else "APPROVED",
                       raw=text, revision=int(name == "revision"), sameTeacher=name != "spectator")
            for name, text in raw.items()}


def hit(label):
    fields = ["approvedDates", "courseName", "course_id", "kind", "request_id",
              "sectionCode", "status", "subjectCode", "submitted_at", "summary"]
    if label == "approved":
        fields += ["submittedCourseName", "submittedSubjectCode"]
    return dict(label=label, fields=sorted(fields), dates=DAYS[:1] if label == "single" else DAYS)


def verify(data):
    assert data["jar"] == JAR and data["fixture"] == FIXTURE
    assert data["script"] == sha256((HERE/"capture.py").read_bytes()).hexdigest()
    assert data["helper"] == sha256((HERE.parent/"mysql/collect.py").read_bytes()).hexdigest()
    assert data["mysql"] == "8.4.11 Win64" and datetime.fromisoformat(data["utc"]).tzinfo
    assert data["sessionsAdded"] == 4
    check_equal(data["denied"], dict(teacher=403, student=403))
    check_equal(data["inputs"], inputs())
    states = data["states"]
    expected = dict(initial=LABELS, repeated=LABELS, secondWeek=LABELS[1:])
    for name in CHANGES:
        expected[name] = LABELS[:2]
        expected[name+"Restored"] = LABELS
    assert states.keys() == expected.keys()
    versions = {}
    for name, labels in expected.items():
        version = states[name]["resultVersion"]
        assert re.fullmatch("[a-f0-9]{64}", version)
        assert versions.setdefault(tuple(labels), version) == version
        query = "20370921" if name == "secondWeek" else "java2026a"
        check_equal(states[name], dict(query=query, status=200, resultVersion=version,
                    page=dict(page=1, size=25, total=len(labels)), hits=[hit(label) for label in labels]))
    assert len(set(versions.values())) == 3


def negative_checks(data):
    edits = [
        (("inputs", "deep151", "raw"), "[]"),
        (("inputs", "revision", "revision"), 0),
        (("inputs", "spectator", "sameTeacher"), True),
        (("denied", "student"), 200),
        (("denied", "teacher"), 200),
        (("states", "repeated", "resultVersion"), data["states"]["secondWeek"]["resultVersion"]),
        (("states", "secondWeek", "hits", 0, "dates"), DAYS[:1]),
        (("states", "initial", "hits", 0, "fields"), ["actor_id"]),
        (("states", "initial", "hits", 1, "label"), "broken"),
        (("states", "otherTeacher", "hits"), data["states"]["initial"]["hits"]),
        (("states", "withdrawnRestored", "resultVersion"), data["states"]["withdrawn"]["resultVersion"]),
        (("states", "corruptParent", "status"), 500),
        (("states", "corruptParentRestored", "page", "total"), 2),
    ]
    for keys, value in edits:
        bad = deepcopy(data)
        cursor = bad
        for key in keys[:-1]:
            cursor = cursor[key]
        assert cursor[keys[-1]] != value
        cursor[keys[-1]] = value
        try:
            verify(bad)
        except AssertionError:
            continue
        raise AssertionError(keys)
    return len(edits)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) not in (1, 2):
        raise SystemExit("Use Python without -O. Optional argument: path to observed.json")
    source = Path(sys.argv[1]) if len(sys.argv) == 2 else HERE/"observed.json"
    data = json.loads(source.read_text("utf8"), object_pairs_hook=unique)
    verify(data)
    print("PASS 18 inputs, 9 responses, 3 parent changes, 2 denied roles,", negative_checks(data), "negative checks")
