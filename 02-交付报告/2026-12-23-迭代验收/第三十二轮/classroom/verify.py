"""Offline checks of all three login captures. No server, writes or external dependencies."""
from copy import deepcopy
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import re
from struct import unpack
import sys

HERE = Path(__file__).resolve().parent
METADATA = {
    "before": HERE.parents[1] / "第三十一轮/rebuild.json",
    "pilot": HERE.parent / "scale/pilot-build.json",
    "after": HERE.parent / "rebuild.json",
}
FIXTURE = "077c9cbbb50b955ff35a53e11c7984a8236797f29d756623b3992cb2a6d09880"
ME, COURSES = "/api/student/me", "/api/student/courses"
GRADES, BOOKS, TODAY = "/student/grades", "/student/courses", "/student/today"
BOTH = ((COURSES, 200), (ME, 200))
DAY = ((COURSES, 200),)
ROWS = [
    ["JAVA2026A", "—", "未公布"],
    ["WEB-101", "—", "未公布"],
    ["DB-201", "42.0", "未通过"],
    ["PY-301", "0.0", "未通过"],
]


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate JSON property")
    return obj


def read(file):
    return json.loads(file.read_text("utf8"), object_pairs_hook=unique)


def photo(file, width=None):
    raw = file.read_bytes()
    assert raw.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"), file.name
    assert raw.endswith(b"\x00\x00\x00\x00IEND\xaeB\x60\x82"), file.name
    w, h = unpack(">II", raw[16:24])
    if width is not None:
        assert (w, h) == (width, 920), file.name
    else:
        assert 0 < w <= 1280 and h > 0
    return sha256(raw).hexdigest()


def student(folder, version, width):
    old, fixed = version == "before", version == "after"

    def stage(route, events=(), **extra):
        active = {GRADES: "成绩", BOOKS: "课程", TODAY: "今日"}[route.split("?")[0]]
        return dict(view=dict(route=route, width=width, scrollWidth=width, active=active),
                    sent=[ev[0] for ev in events], received=[list(ev) for ev in events], **extra)

    labels = ["landing"] if old else ["landing", "filter", "error", "retry"]
    identity = dict(name=True, className=True, sno=not old)
    failed = GRADES + "?status=FAILED"
    summary = (["全部课程"] if fixed else []) + ["已通过 0", "未通过 2", "未公布 2"]
    result = dict(
        width=width, redirect=TODAY if old else GRADES, role="STUDENT",
        landing=stage(TODAY, DAY, rows=0) if old else stage(GRADES, BOTH, rows=4),
        stepsToGrades=int(old), opened=stage(GRADES, BOTH if old else ()),
        reloaded=stage(GRADES, BOTH, identity=identity), sameOnReload=True,
        gradeRows=ROWS, summary=[] if old else summary,
        filtered=stage(failed, rows=2), narrowed=stage(failed, rows=1, score="0.0"),
        all=stage(GRADES, rows=4), today=stage(TODAY, DAY), errors=0,
        photos={key: photo(folder / f"{width}-{key}.png", width) for key in labels},
    )
    if not old:
        result.update(
            marked=stage(GRADES, BOTH),
            error=stage(BOOKS, ((COURSES, 503), (ME, 200))),
            retry=stage(BOOKS, BOTH if fixed else (), rows=4, stale=0 if fixed else 1,
                        realNames=4 if fixed else 3),
        )
    return result


def check(folder, version, data):
    assert re.fullmatch(r"\d+(\.\d+){3}", data["browser"])
    assert re.fullmatch(r"\d+(\.\d+){2}", data["playwright"])
    assert datetime.fromisoformat(data["utc"]).tzinfo is not None
    expected = dict(
        version=version, jar=read(METADATA[version])["jarSha256"],
        script=sha256((HERE / "collect.py").read_bytes()).hexdigest(), fixture=FIXTURE,
        db="H2", engine="msedge", utc=data["utc"], browser=data["browser"],
        playwright=data["playwright"],
        students=[student(folder, version, width) for width in (320, 1280)],
    )
    if version == "after":
        expected["teacher"] = dict(
            role="TEACHER", route="/teacher/dashboard", rows=5,
            received=[["/api/campus/overview", 200], ["/api/teacher/gradebook", 200]],
            photo=photo(folder / "queue.png"),
        )
    # Serialized comparison also distinguishes booleans from 0 and 1.
    assert json.dumps(data, sort_keys=True) == json.dumps(expected, sort_keys=True), version


def verify(root):
    records = {}
    for version in METADATA:
        folder = root / version
        data = read(folder / "evidence.json")
        check(folder, version, data)
        records[version] = data
    assert len({d["jar"] for d in records.values()}) == 3
    assert len({(d["browser"], d["playwright"]) for d in records.values()}) == 1

    cases = [
        ("before", ("students", 0, "landing", "rows"), 4),
        ("before", ("students", 1, "stepsToGrades"), 0),
        ("pilot", ("students", 0, "retry", "stale"), 0),
        ("pilot", ("students", 1, "retry", "sent"), [COURSES, ME]),
        ("after", ("script",), "0" * 64),
        ("after", ("fixture",), "1" * 64),
        ("after", ("jar",), records["pilot"]["jar"]),
        ("after", ("students", 0, "redirect"), TODAY),
        ("after", ("students", 0, "landing", "view", "scrollWidth"), 321),
        ("after", ("students", 1, "landing", "view", "route"), TODAY),
        ("after", ("students", 1, "reloaded", "identity", "sno"), False),
        ("after", ("students", 0, "sameOnReload"), 1),
        ("after", ("students", 1, "gradeRows", 3, 1), "—"),
        ("after", ("students", 1, "gradeRows", 0, 1), "0.0"),
        ("after", ("students", 0, "summary", 1), "已通过 4"),
        ("after", ("students", 1, "filtered", "sent"), [COURSES]),
        ("after", ("students", 0, "narrowed", "rows"), 2),
        ("after", ("students", 0, "error", "received", 0, 1), 200),
        ("after", ("students", 1, "retry", "received"), []),
        ("after", ("students", 0, "retry", "stale"), 1),
        ("after", ("students", 1, "photos", "landing"), "0" * 64),
        ("after", ("students", 0, "errors"), 1),
        ("after", ("teacher", "received"), []),
        ("after", ("teacher", "rows"), 0),
    ]
    for version, path, replacement in cases:
        altered = deepcopy(records[version])
        obj = altered
        for key in path[:-1]:
            obj = obj[key]
        obj[path[-1]] = replacement
        try:
            check(root / version, version, altered)
        except AssertionError:
            continue
        raise ValueError(f"Unexpected acceptance in {version} at {path}")
    print("PASS 3 packages, 6 student visits, 1 teacher observation, 19 screenshots,",
          len(cases), "alterations rejected")


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) > 2:
        sys.exit("python -B -X utf8 verify.py [NEW_CAPTURE_ROOT] without -O")
    verify(Path(sys.argv[1]).resolve() if len(sys.argv) == 2 else HERE)
