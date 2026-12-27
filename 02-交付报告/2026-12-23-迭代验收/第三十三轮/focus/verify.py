"""Offline verifier for the Edge captures. Python standard library only, no writes."""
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
METADATA = {"before": HERE.parents[1] / "第三十二轮/rebuild.json", "after": HERE.parent / "rebuild.json"}
METADATA["extra"] = METADATA["after"]
FIXTURE = "077c9cbbb50b955ff35a53e11c7984a8236797f29d756623b3992cb2a6d09880"
ME, COURSES = "/api/student/me", "/api/student/courses"
TITLES = {"courses": "我的课程", "grades": "我的成绩"}
ROWS = [
    ["JAVA2026A", "—", "未公布"],
    ["WEB-101", "—", "未公布"],
    ["DB-201", "42.0", "未通过"],
    ["PY-301", "0.0", "未通过"],
]
OLD_PATH = ["skip", "today"] + ["rail"] * 3 + ["other"] * 6 + ["retry"]


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate JSON property")
    return obj


def read(file):
    return json.loads(file.read_text("utf8"), object_pairs_hook=unique)


def photo(file, width):
    raw = file.read_bytes()
    assert raw.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"), file.name
    assert unpack(">II", raw[16:24]) == (width, 920), file.name
    pos, chunks = 8, []
    while pos < len(raw):
        length = int.from_bytes(raw[pos:pos + 4], "big")
        end = pos + 8 + length
        assert end + 4 <= len(raw)
        assert crc32(raw[pos + 4:end]) == int.from_bytes(raw[end:end + 4], "big"), file.name
        chunks.append(raw[pos + 4:pos + 8])
        pos = end + 4
    assert b"IDAT" in chunks and chunks[-1] == b"IEND" and chunks.count(b"IEND") == 1
    return sha256(raw).hexdigest()


def stage(width, destination, failed=None, stale=0, **extra):
    route = "/student/" + destination
    requests = [COURSES, ME]
    return dict(
        view=dict(route=route, width=width, scrollWidth=width, active=route),
        sent=requests, received=[[path, 503 if path == failed else 200] for path in requests],
        stale=stale, **extra,
    )


def failure(width, dest, fault, fixed, observed, navigation=False):
    button = observed["button"]
    for key, limit in (("width", width), ("height", 920)):
        assert type(button[key]) in (int, float) and 24 <= button[key] <= limit, key
    return stage(
        width, dest, fault,
        focus="today" if navigation else ("error" if fixed else "body"),
        title=(TITLES[dest] if fixed else "") + "读取失败", tabIndex="-1" if fixed else None,
        h1=int(fixed), alerts=int(fixed), message=True, rows=0,
        description="student-load-error" if fixed else None,
        button=dict(width=button["width"], height=button["height"], inView=True),
    )


def recovery(width, dest, fixed, navigation=False):
    return stage(
        width, dest, focus="today" if navigation else ("result" if fixed else "body"),
        title=TITLES[dest], titleVisible=True, rows=ROWS, remaining=0,
        identity=True if dest == "grades" else None,
    )


def key(tabs):
    return dict(tabs=tabs, visible=True)


def repeated(width, dest, observed):
    return dict(
        destination=dest,
        first=failure(width, dest, ME, True, observed["first"]),
        key=key(["retry"]),
        again=failure(width, dest, COURSES, True, observed["again"]),
        delayedError=dict(
            key=key(["retry"]), navigation=["body", "skip", "today"],
            outcome=failure(width, dest, ME, True, observed["delayedError"]["outcome"], navigation=True),
        ),
        delayedSuccess=dict(
            key=key(OLD_PATH[2:]), navigation=["body", "skip", "today"],
            outcome=recovery(width, dest, True, navigation=True),
        ),
    )


def visit(folder, version, width, observed):
    fixed = version == "after"
    cases, extras, labels = [], [], []
    for fault in (ME, COURSES):
        for dest in TITLES:
            source = "grades" if dest == "courses" else "courses"
            event = observed["cases"][len(cases)]
            cases.append(dict(
                destination=dest, fault=fault, marked=stage(width, source, stale=1),
                error=failure(width, dest, fault, fixed, event["error"]),
                key=key(["retry"] if fixed else OLD_PATH),
                retry=recovery(width, dest, fixed),
            ))
            labels.append(f"{dest}-{fault.split('/')[-1]}-error")
            if fixed and fault == COURSES:
                labels.extend([dest + "-tab", dest + "-result"])
                extras.append(repeated(width, dest, observed["repeated"][len(extras)]))
    photos = {label: photo(folder / f"{width}-{label}.png", width) for label in labels}
    return dict(width=width, landing=stage(width, "grades"), cases=cases, repeated=extras,
                errors=0, photos=photos)


def extra_visit(folder, version, width, observed):
    delayed, malformed, labels = [], [], []
    for dest in ("grades", "courses"):
        locked = observed["delayed"][len(delayed)]
        initial = failure(width, dest, COURSES, True, locked["error"])
        initial["received"] = [[COURSES, 503]]
        outcome = stage(
            width, dest, heldRequest=True, differentRetry=True, responseMatches=True,
            finished=True, receivedBody=True, pending=[1, 0], session=dict(status=200, student=True),
            logoutVisible=True, loginVisible=False, focus="result", sameFocus=True,
            sameTable=True, sameRows=True, rows=4, errors=0,
        )
        outcome.update(sent=[], received=[[ME, 401]])
        delayed.append(dict(destination=dest, error=initial, key=key(["retry"]),
                            retry=recovery(width, dest, True), late=outcome))
        for path in (ME, COURSES):
            for status in (204, 200):
                event = observed["incomplete"][len(malformed)]
                error = failure(width, dest, path, True, event["error"])
                error["received"] = [[p, status if p == path else 200] for p in (COURSES, ME)]
                malformed.append(dict(destination=dest, fault=path, status=status, emptyObject=status == 200,
                                      error=error, key=key(["retry"]), retry=recovery(width, dest, True)))
        labels.extend([f"{dest}-me-204", f"{dest}-courses-200"])
    photos = {label: photo(folder / f"{width}-{label}.png", width) for label in labels}
    return dict(width=width, landing=stage(width, "grades"), courses=stage(width, "courses"), delayed=delayed,
                incomplete=malformed, errors=0, photos=photos)


def check(folder, version, data):
    assert re.fullmatch(r"\d+(\.\d+){3}", data["browser"])
    assert re.fullmatch(r"\d+(\.\d+){2}", data["playwright"])
    assert datetime.fromisoformat(data["utc"]).tzinfo is not None
    build_visit = extra_visit if version == "extra" else visit
    expected = dict(
        version=version, jar=read(METADATA[version])["jarSha256"],
        script=sha256((HERE / "collect.py").read_bytes()).hexdigest(), fixture=FIXTURE,
        db="H2", engine="msedge", utc=data["utc"], browser=data["browser"],
        playwright=data["playwright"],
        visits=[build_visit(folder, version, w, data["visits"][i]) for i, w in enumerate((320, 1280))],
    )
    if version == "extra":
        expected["collector"] = expected["script"]
        expected["script"] = sha256((HERE / "supplement.py").read_bytes()).hexdigest()
    files = {"evidence.json"}
    for item in expected["visits"]:
        files.update(f"{item['width']}-{label}.png" for label in item["photos"])
    assert {f.name for f in folder.iterdir()} == files
    # Avoid the bool/int equivalence of Python's built-in dictionary equality.
    assert json.dumps(data, sort_keys=True) == json.dumps(expected, sort_keys=True), version


def verify(root):
    records = {}
    for version in METADATA:
        folder = root / version
        data = read(folder / "evidence.json")
        check(folder, version, data)
        records[version] = data
    assert len({d["jar"] for d in records.values()}) == 2
    assert len({(d["browser"], d["playwright"]) for d in records.values()}) == 1
    tests = [
        ("before", ("visits", 0, "cases", 0, "error", "focus"), "error"),
        ("before", ("visits", 1, "cases", 2, "key", "tabs"), ["retry"]),
        ("after", ("jar",), records["before"]["jar"]),
        ("after", ("fixture",), "1" * 64),
        ("after", ("script",), "2" * 64),
        ("after", ("visits", 0, "landing", "view", "scrollWidth"), 321),
        ("after", ("visits", 1, "photos", "courses-me-error"), "0" * 64),
        ("after", ("visits", 1, "errors"), 1),
    ]
    main = [
        (("fault",), COURSES),
        (("marked", "stale"), 0),
        (("error", "focus"), "body"),
        (("error", "title"), "读取失败"),
        (("error", "h1"), 0),
        (("error", "alerts"), 0),
        (("error", "tabIndex"), "0"),
        (("error", "message"), 1),
        (("error", "description"), "other"),
        (("error", "rows"), 4),
        (("error", "button", "width"), 23.99),
        (("error", "button", "height"), 23),
        (("error", "button", "inView"), False),
        (("error", "received", 1, 1), 200),
        (("key", "tabs"), ["skip", "retry"]),
        (("key", "visible"), False),
        (("retry", "sent"), [COURSES]),
        (("retry", "received"), [[COURSES, 200], [ME, 200], [ME, 200]]),
        (("retry", "stale"), 1),
        (("retry", "focus"), "body"),
        (("retry", "remaining"), 1),
        (("retry", "titleVisible"), False),
        (("retry", "identity"), False),
        (("retry", "rows", 0, 1), "0.0"),
        (("retry", "rows", 3, 1), "—"),
    ]
    tests.extend(("after", ("visits", 0, "cases", 1) + path, value) for path, value in main)
    extra = [
        (("again", "focus"), "retry"),
        (("delayedError", "outcome", "focus"), "error"),
        (("delayedSuccess", "outcome", "focus"), "result"),
        (("delayedSuccess", "navigation"), []),
    ]
    tests.extend(("after", ("visits", 1, "repeated", 0) + path, value) for path, value in extra)
    late = [
        (("error", "received"), [[COURSES, 503], [ME, 401]]),
        (("retry", "received"), [[COURSES, 200]]),
        (("late", "heldRequest"), False),
        (("late", "differentRetry"), False),
        (("late", "responseMatches"), False),
        (("late", "finished"), False),
        (("late", "receivedBody"), False),
        (("late", "pending"), [1, 1]),
        (("late", "session", "student"), False),
        (("late", "session", "status"), 401),
        (("late", "loginVisible"), True),
        (("late", "sameRows"), False),
        (("late", "sameTable"), False),
        (("late", "sameFocus"), False),
        (("late", "focus"), "body"),
        (("late", "received"), []),
    ]
    tests.extend(("extra", ("visits", 0, "delayed", 1) + path, value) for path, value in late)
    tests.extend([
        ("extra", ("script",), records["after"]["script"]),
        ("extra", ("visits", 1, "incomplete", 0, "error", "received", 1, 1), 200),
        ("extra", ("visits", 1, "incomplete", 1, "emptyObject"), False),
        ("extra", ("visits", 0, "incomplete", 2, "error", "message"), False),
        ("extra", ("visits", 0, "incomplete", 7, "retry", "focus"), "body"),
    ])
    for version, path, replacement in tests:
        altered = deepcopy(records[version])
        obj = altered
        for name in path[:-1]:
            obj = obj[name]
        assert obj[path[-1]] != replacement or type(obj[path[-1]]) is not type(replacement)
        obj[path[-1]] = replacement
        try:
            check(root / version, version, altered)
        except AssertionError:
            continue
        raise ValueError(f"Unexpected acceptance in {version} at {path}")
    print("PASS 2 packages, 16 keyboard retries, 4 repeated-failure sequences,",
          "4 late 401s, 16 incomplete responses, 32 screenshots,",
          len(tests), "alterations rejected")


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) > 2:
        sys.exit("python -B -X utf8 verify.py [NEW_CAPTURE_ROOT] without -O")
    verify(Path(sys.argv[1]).resolve() if len(sys.argv) == 2 else HERE)

