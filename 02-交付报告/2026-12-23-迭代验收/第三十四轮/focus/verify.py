"""Recompute both Edge runs and cross-check the corresponding PNGs. No browser, JVM or writes."""
from copy import deepcopy
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import re
from struct import unpack
import sys
from zlib import crc32

HERE = Path(__file__).resolve().parent
JARS = {
    "before": "581bcde438222d350fd00d2453743d639e38896ce24b01f08f999b6a470c4a59",
    "after": "b7a113f4f064ee42c18852d8d103df43f36d16818e1cfd8f712c6b717987ca86",
}
# An exploratory run used the first R34 build. It has a separate digest and never
# contributes to the final two-version comparison, even if pilot/ is available.
PILOT = "b91ca66d5da698572008863511fa309365ee05580de9db07c313ec5325e8e290"
FIXTURE = "077c9cbbb50b955ff35a53e11c7984a8236797f29d756623b3992cb2a6d09880"
ROWS = [["JAVA2026A", "—", "未公布"], ["WEB-101", "—", "未公布"],
        ["DB-201", "42.0", "未通过"], ["PY-301", "0.0", "未通过"]]
DRAFT = dict(publishStatus="UNPUBLISHED", score=None, passStatus=None, statusLabel="未公布",
             serverDraftScoreHidden=True)
FAILED = dict(publishStatus="PUBLISHED", passStatus="FAILED", statusLabel="未通过")
PASSED = dict(publishStatus="PUBLISHED", score=91, passStatus="PASSED", statusLabel="已通过")
EXAM = dict(publishStatus="PUBLISHED", score=None, passStatus=None)
INPUT = [dict(id=i, code=ROWS[i][0], **state) for i, state in enumerate(
    (DRAFT, DRAFT, dict(FAILED, score=42.0), dict(FAILED, score=0.0)))]
# Independently specify the changed response fields and the corresponding R33 rendering.
SAMPLES = {
    "published91": {2: (PASSED, "91.0", "已通过")},
    "examStates": {1: (dict(EXAM, examState="ABSENT", statusLabel="缺考"), "—", "缺考"),
                   2: (dict(EXAM, examState="DEFERRED", statusLabel="缓考"), "—", "缓考")},
    "missingLabel": {2: ({k: v for k, v in PASSED.items() if k != "statusLabel"}, "91.0", "未公布")},
    "over100": {2: (dict(PASSED, score=101), "101.0", "已通过")},
    "duplicateId": {2: (dict(FAILED, score=42.0, id=3), "42.0", "未通过")},
    "unpublishedScore": {1: (dict(DRAFT, score=91), "—", "未公布")},
    "passConflict": {2: (dict(FAILED, score=91), "91.0", "未通过")},
    "examConflict": {2: (dict(PASSED, examState="ABSENT"), "91.0", "已通过")},
}
VALID = {"published91", "examStates"}


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return result


def same(actual, expected, path):
    if type(actual) is not type(expected):
        raise ValueError(f"{path} type")
    if isinstance(actual, dict):
        if actual.keys() != expected.keys():
            raise ValueError(f"{path} keys")
        for k, v in expected.items():
            same(actual[k], v, f"{path}.{k}")
    elif isinstance(actual, list):
        if len(actual) != len(expected):
            raise ValueError(f"{path} length")
        for i, v in enumerate(expected):
            same(actual[i], v, f"{path}[{i}]")
    elif actual != expected:
        raise ValueError(f"{path} mismatch")


def photo(path, width):
    data = path.read_bytes()
    assert data.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")
    assert unpack(">II", data[16:24]) == (width, 920)
    pos, chunks = 8, []
    while pos < len(data):
        n = int.from_bytes(data[pos:pos + 4], "big")
        end = pos + n + 8
        assert end + 4 <= len(data)
        assert crc32(data[pos + 4:end]) == int.from_bytes(data[end:end + 4], "big")
        chunks.append(data[pos + 4:pos + 8])
        pos = end + 4
    assert b"IDAT" in chunks and chunks[-1] == b"IEND" and chunks.count(b"IEND") == 1
    return sha256(data).hexdigest()


def view(width, route, focus="body", events=(), *, rows=ROWS, search="", pending=0):
    return dict(route=route, focus=focus, events=list(events), search=search, loading=pending == 1,
                pending=pending, width=width, scrollWidth=width, rows=rows)


def navigation(width, fixed, mode):
    def course(focus, *events):
        return view(width, "courses", focus, events, search="DB-201", rows=[ROWS[2]])

    stolen = not fixed and mode != "normal"
    grades = view(width, "grades", events=["grades"])
    result = dict(detail="42.0", grades=grades, later_row_focus=stolen,
                  later=course("row", "courses", "row") if stolen else course("body", "courses"))
    if mode == "normal":
        result.update(back=course("row", "row"))
    elif mode in ("tab", "leave"):
        waiting = view(width, "courses", rows=[], search=None, pending=1)
        result.update(waiting=waiting)
        if mode == "tab":
            tabs = ["skip", "today"]
            result.update(tabs=tabs, held=200, beforeRelease=dict(waiting, focus="today", events=tabs),
                          back=course("today"))
        else:
            result.update(held="cancelled", beforeRelease=grades, grades=dict(grades, events=[]))
    return result


def results(width, fixed, box):
    def failure(route):
        return view(width, route, "error", ["refresh-grades", "error"], rows=[], search=None)

    def recovery(route):
        return view(width, route, "title", ["retry-stu", "title"])

    result = dict(input=INPUT, real=view(width, "grades", pending=None), box=box,
                  failure=failure("grades"), recovery=recovery("grades"),
                  message="课程暂不可用，请重试。", tab="retry-stu")
    for route in ("grades", "courses"):
        group = result[route] = {}
        for name, changes in SAMPLES.items():
            payload, rendered = deepcopy(INPUT), deepcopy(ROWS)
            for i, (fields, score, status) in changes.items():
                payload[i] = {"id": i, "code": ROWS[i][0], **fields}
                rendered[i][1:] = [score, status]
            if fixed and name not in VALID:
                group[name] = dict(input=payload, tables=0, alerts=1, observed=failure(route),
                                   message="课程数据不完整或存在冲突，请重试。", tab="retry-stu",
                                   recovery=recovery(route))
            else:
                group[name] = dict(input=payload, tables=1, alerts=0,
                                   observed=view(width, route, events=["refresh-grades"], rows=rendered))
    return result


def gaps(box, width, fixed):
    assert set(box) == {"top", "bottom", "above", "below", "outline", "offset", "visible"}
    assert box["visible"] is True and box["outline"] == 2 and box["offset"] == (0 if fixed else 4)
    assert all(type(value) in (int, float) for k, value in box.items() if k != "visible")
    assert 0 < box["above"] <= box["top"] < box["bottom"] <= box["below"] < 920
    edge = box["outline"] + box["offset"]
    measured = (box["top"] - edge - box["above"], box["below"] - box["bottom"] - edge)
    if fixed:
        assert min(measured) >= 4
    else:
        assert measured == ((-6, -6) if width == 320 else (3, -6))
    return measured


def verify(folder, version, data, *, pilot=False):
    fixed = version == "after"
    assert re.fullmatch(r"\d+(\.\d+){3}", data["browser"])
    assert re.fullmatch(r"\d+(\.\d+){2}", data["playwright"])
    assert datetime.fromisoformat(data["utc"]).utcoffset().total_seconds() == 0
    script = (HERE / "collect.py").read_bytes().replace(b"\r\n", b"\n")
    expected = dict(version=version, jar=PILOT if pilot else JARS[version], script=sha256(script).hexdigest(),
                    fixture=FIXTURE, browser=data["browser"], engine="msedge", db="H2",
                    utc=data["utc"], playwright=data["playwright"], visits=[])
    photos, measurements = set(), {}
    for index, width in enumerate((320, 1280)):
        names = ("clearance", "missing", "tab") if width == 320 else ("leave",)
        images = {f"{width}-{name}.png": photo(folder / f"{width}-{name}.png", width) for name in names}
        photos.update(images)
        box = data["visits"][index]["results"]["box"]
        measurements[width] = gaps(box, width, fixed)
        paths = {mode: navigation(width, fixed, mode) for mode in ("normal", "tab", "leave", "direct")}
        expected["visits"].append(dict(width=width, results=results(width, fixed, box), paths=paths,
                                       errors=0, photos=images))
    same(data, expected, version)
    assert {p.name for p in folder.glob("*.png")} == photos
    return measurements


def negative_controls(folder, version, data):
    # Change one observation at a time. Each mutation must make the comparison fail.
    changes = [
        ("paths.tab.later_row_focus", None), ("paths.tab.later.events", ["row"]),
        ("paths.tab.back.focus", "body"), ("paths.normal.back.focus", "body"),
        ("paths.direct.later.search", ""), ("paths.leave.held", "released"),
        ("results.grades.missingLabel.input.2.score", 90),
        ("results.courses.duplicateId.input.2.id", 2),
        ("results.courses.examStates.observed.rows.1.2", "未公布"),
        ("results.grades.over100.observed.rows", [["DB-201", "101.0", "已通过"]]),
        ("results.recovery.rows.3.1", "—"), ("results.box.offset", 8),
    ]
    if version == "after":
        changes.append(("results.grades.unpublishedScore.recovery.focus", "body"))
    for path, wrong in changes:
        changed = deepcopy(data)
        keys = [int(k) if k.isdigit() else k for k in path.split(".")]
        node = changed["visits"][0]
        for k in keys[:-1]:
            node = node[k]
        node[keys[-1]] = wrong
        try:
            verify(folder, version, changed)
        except (ValueError, AssertionError):
            continue
        raise ValueError(f"Mutation accepted at {path}")
    return len(changes)


def main(root):
    versions, signatures, rejected = [], set(), 0
    for version in JARS:
        folder = root / version
        metadata = HERE.parent if version == "after" else HERE.parent.parent / "第三十三轮"
        rebuild = metadata / "rebuild.json"
        if rebuild.is_file():
            assert json.loads(rebuild.read_text("utf8"), object_pairs_hook=unique)["jarSha256"] == JARS[version]
        data = json.loads((folder / "evidence.json").read_text("utf8"), object_pairs_hook=unique)
        measurements = verify(folder, version, data)
        rejected += negative_controls(folder, version, data)
        versions.append((data["browser"], data["playwright"]))
        signatures.update(value for visit in data["visits"] for value in visit["photos"].values())
        stolen = sum(case["later_row_focus"] for v in data["visits"]
                     for name, case in v["paths"].items() if name != "normal")
        errors = sum(case["alerts"] for visit in data["visits"] for page in ("grades", "courses")
                     for name, case in visit["results"][page].items() if name not in VALID)
        print(version, "unexpected row focus", stolen, "/6, blocked malformed lists", errors,
              "/24, title gaps (above, below)", measurements)
    assert len(set(versions)) == 1 and len(signatures) == 8
    if (root / "pilot").exists():
        folder = root / "pilot"
        exploratory = json.loads((folder / "evidence.json").read_text("utf8"), object_pairs_hook=unique)
        verify(folder, "after", exploratory, pilot=True)
        print(f"Pilot {PILOT[:8]} checked separately, excluded from totals")
    print(f"PASS R34 focus | 8 PNG | {rejected} rejected mutations")


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) > 2:
        raise SystemExit("Usage: python -B -X utf8 verify.py [captures_directory] without -O")
    main(Path(sys.argv[1]) if len(sys.argv) == 2 else HERE)
