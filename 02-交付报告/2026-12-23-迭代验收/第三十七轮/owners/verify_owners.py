"""Check owner binding observations with the standard library only."""
from argparse import ArgumentParser
from collections import Counter
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import re
from struct import unpack
from zlib import crc32

HERE = Path(__file__).resolve().parent
OLD_BUILD = "cf6d1670a79a6052dc65922ce4bfab0df75dd260bb107e837c69c559a82d7407"
INITIAL = "f55a7046e96d6db055e1ce2614e1d4b74bc9654444fc06e658ff958b19653275"
FINAL = "ef6e829c04aeba24ea1dac604dcf84b5a923823a927947b441bb18f8caf6598f"
ARCHIVE = {
    "before": "2a08851bd3a76766ee95bf8c216283a34258718f691fda8debe60d36999d7869",
    "after": "c9c62baac74970b7351b02f9647de2632c64305bb7d5c2829f57c0958c05e91c",
}
FIXTURE = "077c9cbbb50b955ff35a53e11c7984a8236797f29d756623b3992cb2a6d09880"
VIEWS = ("grades", "courses", "today", "detail", "report", "quick")
INJECTED = ("swap", "foreignOwner", "noOwner", "arrayOwner", "paddedOwner", "foreignEmpty", "ownEmpty")
ROWS = {"A": [["JAVA2026A", None, "未公布"], ["WEB-101", None, "未公布"],
              ["DB-201", 42.0, "未通过"], ["PY-301", 0.0, "未通过"]],
        "B": [["DB-201", 90.5, "已通过"]]}
WARNING = "课程数据不完整或存在冲突，请重试。"
LOGIN, ACTOR = "/api/auth/login", "/api/me"
PROFILE, COURSES = "/api/student/me", "/api/student/courses"
CALENDAR = "/api/campus/overview"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def unique(pairs):
    values = dict(pairs)
    if len(values) != len(pairs):
        raise ValueError("Duplicate key")
    return values


def compare(actual, expected, label):
    if type(actual) is not type(expected):
        raise ValueError("Type mismatch at " + label)
    if isinstance(expected, dict):
        if expected.keys() != actual.keys():
            raise ValueError("Field set mismatch at " + label)
        for key, value in expected.items():
            compare(actual[key], value, label + "." + key)
    elif isinstance(expected, list):
        if len(expected) != len(actual):
            raise ValueError("Item count mismatch at " + label)
        for index, value in enumerate(expected):
            compare(actual[index], value, label + "." + str(index))
    elif actual != expected:
        raise ValueError("Mismatch at " + label)


def photo(path):
    data = path.read_bytes()
    assert data.startswith(b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR")
    w, h = unpack(">II", data[16:24])
    assert 100 <= w <= int(path.name.split("-")[0]) and 50 < h <= 1600
    offset, chunks = 8, []
    while offset < len(data):
        size = int.from_bytes(data[offset:offset + 4], "big")
        end = offset + 8 + size
        assert end + 4 <= len(data)
        assert crc32(data[offset + 4:end]) == int.from_bytes(data[end:end + 4], "big")
        chunks.append(data[offset + 4:offset + 8])
        offset = end + 4
    assert b"IDAT" in chunks and chunks[-1] == b"IEND" and chunks.count(b"IHDR") == 1
    return digest(path)


def courses(actor, other, case, fixed):
    owner = {None: "self" if fixed else "absent", "swap": "other" if fixed else "absent",
             "foreignOwner": "other", "noOwner": "absent", "arrayOwner": "array-self",
             "paddedOwner": "padded-self", "foreignEmpty": "other", "ownEmpty": "self"}[case]
    items = [] if case in ("ownEmpty", "foreignEmpty") else ROWS[other if case == "swap" else actor]
    return dict(owner=owner, total=len(items), passLine=60.0, items=items)


def network(view, action):
    calls = [["GET", COURSES, 200]]
    if action == "login":
        calls.append(["POST", LOGIN, 200])
    if action in ("login", "reload"):
        calls.append(["GET", ACTOR, 200])
    if view not in ("today", "quick"):
        calls.append(["GET", PROFILE, 200])
    elif view == "today" and action != "retry":
        calls.append(["GET", CALENDAR, 200])
    return sorted(calls)


def quick(items, blocked):
    status = ("课程暂时无法读取，仍可跳转到上方页面。" + WARNING if blocked
              else "页面与课程 · 仅当前账号可访问的内容")
    codes = [] if blocked else [i[0] for i in items]
    matches = {code:[code + " · 课程"] if code in codes else [] for code, *_ in ROWS["A"]}
    return dict(status=status, matches=matches, navigation=["账号与安全"], pending=0, printCalls=0)


def state(width, view, items, blocked):
    if view == "quick":
        return quick(items, blocked)
    ui = dict(pending=0, seen=not blocked, layout=[width, width], skeleton=0, tables=0, results=[],
              papers=0, printed=[], printButton=0, reportsEmpty=[], articles=0, detail=[], code=[],
              courseMissing=0, enrollmentEmpty=0, days=7 if view == "today" else 0, noteEmpty=[],
              letters=0, revealed=[], paperLinks=0, marksInDom=0, unrelatedError=False,
              printCalls=0, retry="", warning="", printMediaRows=0, nameShown=False, snoShown=False)
    if blocked:
        return dict(ui, retry="重试", warning=WARNING)
    if view in ("grades", "report") or (view == "detail" and items):
        ui.update(nameShown=True, snoShown=True)
    if not items:
        if view in ("grades", "courses"):
            ui.update(enrollmentEmpty=1)
        elif view == "today":
            ui.update(noteEmpty=["还没有加入任何课程。 我的课程"])
        elif view == "detail":
            ui.update(courseMissing=1)
        else:
            ui.update(papers=1, reportsEmpty=["尚无已公布成绩"])
        return ui
    rows = [[code, "—" if score is None else f"{score:.1f}", name] for code, score, name in items]
    db = next(row[1] for row in rows if row[0] == "DB-201")
    if view in ("grades", "courses"):
        ui.update(tables=1, results=rows, marksInDom=len(rows))
    elif view == "today":
        ui.update(letters=1, paperLinks=1, revealed=[db], marksInDom=1)
    elif view == "detail":
        ui.update(articles=1, detail=[db], code=["DB-201"], marksInDom=1)
    else:
        published = [row for row in rows if row[1] != "—"]
        ui.update(papers=1, printed=published, printButton=1, printCalls=1,
                  printMediaRows=len(published), marksInDom=len(published))
    return ui


def visit(data, fixed, bodies, count):
    width, actor = data["width"], data["actor"]
    other = "B" if actor == "A" else "A"
    assert data["errors"] == []
    assert type(data["cancelledLive"]) is int and 0 <= data["cancelledLive"] <= 70
    pages = data["pages"]
    assert set(pages) == set(VIEWS)
    for view, page in pages.items():
        def check(record, action, case=None):
            label = f"{width}.{actor}.{view}.{case}.{action}"
            reply = courses(actor, other, case, fixed)
            blocked = fixed and case not in (None, "ownEmpty")
            body = record["bodySHA256"]
            assert re.fullmatch(r"[0-9a-f]{64}", body)
            if case is None or case == "swap":
                assert body == bodies[other if case else actor], label
            source = "server" if case is None else "replay-" + other if case == "swap" else "synthetic"
            expected = dict(action=action, source=source, calls=network(view, action), sameActor=True,
                            profileMatches=None if view in ("quick", "today") else True, bodySHA256=body,
                            courses=reply, ui=state(width, view, reply["items"], blocked))
            compare(record, expected, label)
            if case and case != "ownEmpty":
                count["blocked" if blocked else "accepted"] += 1
                count["invalidPrintCalls"] += record["ui"]["printCalls"]
                if case == "swap":
                    count["swapPrintCalls"] += record["ui"]["printCalls"]
        check(page["control"], "login" if view == "grades" else "open")
        count["controls"] += 1
        assert set(page["tests"]) == set(INJECTED)
        for case, test in page["tests"].items():
            check(test["attempt"], "open" if view == "quick" else "reload", case)
            if case == "ownEmpty":
                count["ownEmpty"] += 1
                assert set(test) == {"attempt"}
            else:
                assert set(test) == {"attempt", "recovery"}
                method = "reopen-" + case if view == "quick" else "retry" if fixed else "reload"
                check(test["recovery"], method)
                count[method.split("-")[0]] += 1


def check_injections(visits, fixed):
    # The same payload is replayed for all views and both widths.
    hashes = {}
    for v in visits:
        for page in v["pages"].values():
            student = v["actor"]
            for case, entry in page["tests"].items():
                value = entry["attempt"]["bodySHA256"]
                assert hashes.setdefault((student, case), value) == value
            original = page["control"]["bodySHA256"]
            assert (hashes[student, "noOwner"] == original) != fixed
    for actor, other in (("A", "B"), ("B", "A")):
        assert len({hashes[actor, case] for case in INJECTED}) == len(INJECTED)
        assert hashes[actor, "ownEmpty"] == hashes[other, "foreignEmpty"]


def verify(folder, jar=None):
    raw = (folder / "evidence.json").read_bytes()
    data = json.loads(raw, object_pairs_hook=unique)
    assert data["stage"] in ("before", "after")
    fixed = data["stage"] == "after"
    if folder.resolve() in (HERE / "before", HERE / "after"):
        assert data["stage"] == folder.resolve().name
        assert sha256(raw).hexdigest() == ARCHIVE[data["stage"]]
        assert data["jar"] == (FINAL if fixed else OLD_BUILD)
    assert data["jar"] in ((INITIAL, FINAL) if fixed else (OLD_BUILD,))
    if jar:
        assert digest(jar) == data["jar"]
    assert data["db"] == "H2" and data["engine"] == "msedge"
    assert datetime.fromisoformat(data["utc"]).utcoffset().total_seconds() == 0
    assert re.fullmatch(r"\d+(?:\.\d+){3}", data["browser"])
    assert re.fullmatch(r"\d+(?:\.\d+){2}", data["playwright"])
    assert data["fixture"] == FIXTURE and data["script"] == digest(HERE / "collect_owners.py")
    visits = data["visits"]
    assert [(v["width"], v["actor"]) for v in visits] == [(320, "A"), (320, "B"), (1280, "A"), (1280, "B")]
    check_injections(visits, fixed)
    count, photos = Counter(), set()
    for v in visits:
        bodies = {x["actor"]: x["pages"]["grades"]["control"]["bodySHA256"]
                  for x in visits if x["width"] == v["width"]}
        assert bodies["A"] != bodies["B"]
        visit(v, fixed, bodies, count)
        view = {(320,"A"): "report", (1280,"A"): "today", (1280,"B"): "quick"}.get((v["width"], v["actor"]))
        names = [f'{v["width"]}-{view}-swap{s}.png' for s in ("", "-restored")] if view else []
        assert v["photos"] == {name:photo(folder / name) for name in names}
        photos.update(names)
    assert {p.name for p in folder.glob("*.png")} == photos
    print(data["stage"], dict(count), "screenshots", len(photos), "evidence SHA256", sha256(raw).hexdigest())


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O")
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, nargs="?")
    parser.add_argument("--jar", type=Path)
    args = parser.parse_args()
    if args.folder:
        verify(args.folder, args.jar)
    else:
        assert not args.jar
        for stage in ("before", "after"):
            verify(HERE / stage)
