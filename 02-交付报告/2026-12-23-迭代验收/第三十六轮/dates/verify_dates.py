"""Check the archived results or a fresh replay. Requires only the standard library."""
from argparse import ArgumentParser
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import re
from struct import unpack
from zlib import crc32

HERE = Path(__file__).resolve().parent
BUILDS = {"before": "d75f6747d23dbf2d7588247eb8e4adc51d9d33b495b1a3905f1fbe0f323b89d3",
          "after": "cf6d1670a79a6052dc65922ce4bfab0df75dd260bb107e837c69c559a82d7407"}
ARCHIVE = {"before": "7048d46549cdec5f7395b14b9d789c1d53024a6ad189e55c969386beb7f03a62",
           "after": "dd32b33c773c156b1809b19ba9bb4cb52290c84cac89990a01e7af51e177d164"}
FIXTURE = "077c9cbbb50b955ff35a53e11c7984a8236797f29d756623b3992cb2a6d09880"
COURSES, PROFILE = "/api/student/courses", "/api/student/me"
CALENDAR = "/api/campus/overview"
BAD_TIME = {"text": "not-a-date", "array": [], "calendar": "2026-09-31T15:42:00+08:00"}
ISO = {"offset": "2026-09-20T10:15:00+09:00", "utc": "2026-09-20T02:30:00Z"}
OLD = ("missing", "null", "legacy")
BAD_PERSON = ("wrongId", "conflict")
PERSON = (*BAD_PERSON, "unassigned")
NAMES = {"grades": "我的成绩", "courses": "我的课程", "today": ""}
ROWS = [["JAVA2026A", "—", "未公布"], ["WEB-101", "—", "未公布"],
        ["DB-201", "42.0", "未通过"], ["PY-301", "0.0", "未通过"]]


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return obj


def compare(got, expected, path):
    if type(got) is not type(expected):
        raise ValueError(f"Type mismatch at {path}")
    if isinstance(expected, dict):
        if got.keys() != expected.keys():
            raise ValueError(f"Unexpected keys at {path}")
        for key, value in expected.items():
            compare(got[key], value, f"{path}.{key}")
    elif isinstance(expected, list):
        if len(got) != len(expected):
            raise ValueError(f"Wrong item count at {path}")
        for index, value in enumerate(expected):
            compare(got[index], value, f"{path}[{index}]")
    elif got != expected:
        raise ValueError(f"Mismatch at {path}")


def png(path, width):
    data = path.read_bytes()
    assert data.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"), path.name
    w, h = unpack(">II", data[16:24])
    assert (width == 320 and w == 288 and 100 < h <= 920) or (width == 1280 and (w, h) == (1280, 920))
    offset, chunks = 8, []
    while offset < len(data):
        size = int.from_bytes(data[offset:offset + 4], "big")
        end = offset + 8 + size
        assert end + 4 <= len(data)
        assert crc32(data[offset + 4:end]) == int.from_bytes(data[end:end + 4], "big")
        chunks.append(data[offset + 4:offset + 8])
        offset = end + 4
    assert b"IDAT" in chunks and chunks[-1] == b"IEND" and chunks.count(b"IEND") == 1
    return sha256(data).hexdigest()


def expected_courses(case):
    items = [dict(code=code, statusLabel=label, publishStatus="UNPUBLISHED" if mark == "—" else "PUBLISHED",
                  score=None if mark == "—" else float(mark)) for code, mark, label in ROWS]
    if case not in ("missing", "legacy"):
        items[2]["publishedAt"] = {**BAD_TIME, **ISO, "null": None}.get(case, "2026-09-27T15:42:00+08:00")
    items[3]["publishedAt"] = None if case == "legacy" else "2026-09-20T10:00:00+08:00"
    return dict(total=4, passLine=60.0, items=items)


def expected_person(case):
    assigned = case != "unassigned"
    return dict(idPresent=True, idMatches=case != "wrongId", nameMatches=True, hasNumber=True,
                hasClassId=assigned, hasClassName=assigned, label="未分班" if case in ("conflict", "unassigned") else None)


def expected_letter(case, courses):
    db, py = courses["items"][2:]
    if case in BAD_TIME:
        # The old build rolled Sep 31 forward, and put unparseable values last.
        selected = db if case == "calendar" else py
    else:
        dated = [c for c in (db, py) if c.get("publishedAt")]
        selected = max(dated, key=lambda c: datetime.fromisoformat(c["publishedAt"].replace("Z", "+00:00")),
                       default=db)
    return dict(code=selected["code"], scores=[f'{selected["score"]:.1f}'], expanded="true", sealedVisible=False)


def observation(width, page, fixed, case=None, recovery=False):
    today = page == "today"
    calls = [COURSES, PROFILE] if not today else ([COURSES] if recovery else [CALENDAR, COURSES])
    view = dict(hash="#/student/" + page, layout=[width, width], pending=0, loaders=0, titles=[], errors=[],
                retry=[], tables=0, count=[], rows=[], metrics=[], unassigned=False, days=7 if today else 0,
                sealed=[], letters=[], hiddenScores=0, visibleScores=[], detailLinks=0)
    item = dict(mock=PROFILE if case in PERSON else COURSES if case else None,
                calls=[["GET", path, 200] for path in calls], courses=expected_courses(case),
                profile=None if today else expected_person(case), view=view)
    if fixed and (case in BAD_TIME or case in BAD_PERSON):
        error = ("个人资料不完整或与当前账号不符，请重试。" if case in BAD_PERSON else
                 "课程数据不完整或存在冲突，请重试。")
        view.update(titles=[NAMES[page] + "读取失败"], errors=[error],
                    retry=[["retry-letter" if today else "retry-stu", "重试", False]])
    elif today:
        when = "已公布" if fixed and case in OLD else "最近公布"
        view.update(sealed=[f"点开信封查看{when}的成绩。"], letters=["false"], hiddenScores=1, detailLinks=1)
        item["opened"] = expected_letter(case, item["courses"])
    else:
        view.update(titles=[NAMES[page]], tables=1, count=["4 / 4 门"], rows=ROWS,
                    metrics=["4", "2", "21.0"] if page == "grades" else [],
                    unassigned=case == "unassigned" and page == "grades")
    return item


def expected_visit(width, fixed, folder, cancelled):
    pages = {}
    for page in NAMES:
        tests = {}
        cases = (*BAD_TIME, *ISO, *OLD) + (() if page == "today" else PERSON)
        for case in cases:
            tests[case] = dict(attempt=observation(width, page, fixed, case))
            if fixed and (case in BAD_TIME or case in BAD_PERSON):
                tests[case]["recovery"] = observation(width, page, fixed, recovery=True)
        pages[page] = dict(entry=observation(width, page, fixed), tests=tests)
    names = ["320-today-calendar", "320-today-null"] if width == 320 else ["1280-courses-wrongId"]
    if fixed:
        names.append(names[0] + "-retry")
    photos = {name + ".png": png(folder / (name + ".png"), width) for name in names}
    assert type(cancelled) is int and 0 <= cancelled <= 30
    return dict(width=width, pages=pages, photos=photos, errors=[], cancelledLive=cancelled)


def verify(stage, replay):
    folder = replay if replay else HERE / stage
    raw = (folder / "evidence.json").read_bytes()
    data = json.loads(raw, object_pairs_hook=unique)
    assert datetime.fromisoformat(data["utc"]).utcoffset().total_seconds() == 0
    assert re.fullmatch(r"\d+(?:\.\d+){3}", data["browser"])
    assert re.fullmatch(r"\d+(?:\.\d+){2}", data["playwright"])
    visits = [expected_visit(w, stage == "after", folder, data["visits"][i]["cancelledLive"])
              for i, w in enumerate((320, 1280))]
    expected = dict(stage=stage, jar=BUILDS[stage], fixture=FIXTURE, db="H2", engine="msedge",
                    script=sha256((HERE / "collect_dates.py").read_bytes()).hexdigest(),
                    browser=data["browser"], playwright=data["playwright"], utc=data["utc"], visits=visits)
    compare(data, expected, stage)
    assert {p.name for p in folder.glob("*.png")} == {name for visit in visits for name in visit["photos"]}
    if not replay:
        assert sha256(raw).hexdigest() == ARCHIVE[stage], "Archived JSON changed"
    tests = [t for v in visits for p in v["pages"].values() for t in p["tests"].values()]
    print(stage, "cases", len(tests), "blocked and recovered", sum("recovery" in t for t in tests),
          "screenshots", sum(len(v["photos"]) for v in visits))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O")
    parser = ArgumentParser(description=__doc__)
    for key in BUILDS:
        parser.add_argument("--" + key, type=Path, help="directory from a fresh " + key + " run")
    args = parser.parse_args()
    for key in BUILDS:
        verify(key, getattr(args, key))
