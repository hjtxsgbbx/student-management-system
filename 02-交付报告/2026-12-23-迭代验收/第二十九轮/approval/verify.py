"""Verify both captured runs offline using the standard library only."""
from datetime import datetime, timedelta
from hashlib import sha256
from pathlib import Path
import json
import re
import sys

HERE = Path(__file__).resolve().parent
LEGACY = "fcd59145340a2fb49fa2341d574610c1fd5172741839730b49e2ace48d4d5211"
CURRENT = "bb7ae47cb43280e0ee86238da184101a8df402c298590b8c13a8d607b8bcc14e"
FIXTURE = "25abbd017fd1f820f4955fd7acbb55c8640b7cb3d865f1abdc9f8c9deacb4e10"
JUNE, MAY, APRIL, MARCH = "六月首条", "五月第二条", "四月单周", "三月跨页"
DATES = {
    JUNE: ["2097-06-01", "2097-06-08", "2097-06-15"],
    MAY: ["2097-05-04", "2097-05-11", "2097-05-18"],
    APRIL: ["2097-04-06"],
    MARCH: ["2097-03-02", "2097-03-09", "2097-03-16"],
}


def sha(path):
    return sha256(path.read_bytes()).hexdigest()


def hashes():
    return {p: sha256((HERE / p).read_text("utf-8").encode("utf-8")).hexdigest() for p in ("run.py", "sample.py")}


def check_cases(data, legacy):
    cases = data["cases"]
    assert set(cases) == set(DATES)
    identifiers, courses = [], {}
    expected_codes = {MARCH: "LOOK-29A", MAY: "LOOK-29A", JUNE: "LOOK-29B", APRIL: "LOOK-29C"}
    for label, days in DATES.items():
        case = cases[label]
        assert case["approvedDates"] == days and len(case["timetable"]) == len(days)
        old = "2097-12-24" if label == APRIL else "分周实验 2097-02-29"
        assert case["submitted"] == old and case["current"] == ("春季研讨" if label == APRIL else old)
        assert case["submittedField"] == (None if legacy else old)
        code = expected_codes[label]
        assert case["code"] == code
        assert courses.setdefault(code, case["course"]) == case["course"]
        identifiers.extend([case["application"], case["approval"], *case["timetable"]])
    identifiers.extend(courses.values())
    change = data["change"]
    assert change["before"] == 409 and change["revision"] == [0, 1]
    assert [change["removed"]] == cases[APRIL]["timetable"]
    assert change["remaining"] == sorted(key for label in (JUNE, MAY, MARCH) for key in cases[label]["timetable"])
    identifiers.extend(change[key] for key in ("cancellation", "approval", "edit"))
    assert len(identifiers) == len(set(identifiers)) == 24
    assert all(re.fullmatch("[a-f0-9]{64}", key) for key in identifiers)
    checks = dict(teacherPage2=1, teacherHistory=403, studentPage2=0, studentHistory=403)
    if not legacy:
        checks.update(teacherSearch=403, studentSearch=403, empty=400, hash=400, invalid=400,
                      digits=400, long=400, mixed=400)
    assert data["checks"] == checks


def hit(cases, label, action="enter", ordinal=None):
    case = cases[label]
    return dict(action=action, label=label, sent=case["application"],
                application=case["application"], approval=case["approval"],
                sessions=case["timetable"], status=200, ordinal=ordinal, returned=True)


def expected_events(cases, legacy):
    events = []

    def search(term, local=(), global_hits=None, *, page=1, invalid=False):
        count = len(local)
        status = f"本页匹配 {count} 条" if count else "本页没有匹配的已通过补课"
        if invalid:
            status = "日期无效，请输入八位数字或 YYYY-MM-DD"
        hits = [hit(cases, local[0])] if count else []
        if term == "分周实验" and page == 1:
            hits.extend([hit(cases, MAY, "next"), hit(cases, JUNE, "prev")])
        events.append(dict(page=page, term=term, scope="page", status=status, disabled=not count,
                           invalid=str(invalid).lower(), hits=hits))
        if legacy or global_hits is None:
            return
        if term == "2097-03-09":
            events.append(dict(scope="all", term=term, http=503, matched=[], hits=[],
                               leave=None, status="查全部失败，已返回本页。请重试。"))
        event = dict(scope="all", term=term, http=200, matched=[cases[k]["application"] for k in global_hits],
                     hits=[], leave=None)
        if global_hits:
            event["status"] = f"全部匹配 {len(global_hits)} 条 · 第 1 / 1 页 · Esc 返回申请第 1 页"
            event["leave"] = "Enter" if term == "20970309" else "Escape"
            event["hits"].append(hit(cases, global_hits[0], ordinal=1))
            if term == "分周实验":
                event["hits"].extend([hit(cases, MAY, "next", 2), hit(cases, MARCH, "next", 3),
                                      hit(cases, MAY, "prev", 2)])
        else:
            event["status"] = "全部申请中没有匹配的已通过补课，已返回本页"
        events.append(event)

    search("2097-03-09", (), [MARCH])
    search("20970309", (), [MARCH])
    search("#2097-12-24", [] if legacy else [APRIL], [APRIL])
    search("春季研讨", [APRIL], [APRIL])
    search("2097-12-24", (), [])
    search("2097-05-11", [MAY], [MAY])
    search("20970511", [MAY], [MAY])
    search("明德楼 302", (), [])
    search("2097-02-29", invalid=True)
    search("20970229", invalid=True)
    search("#2097-02-29", [JUNE, MAY], [JUNE, MAY, MARCH])
    search("2097-04-06", [APRIL], [APRIL])
    search("look-29b", [JUNE], [JUNE])
    search(cases[APRIL]["course"], [APRIL], [APRIL])
    search("分周实验", [JUNE, MAY], [JUNE, MAY, MARCH])
    search("分周实验", [MARCH], page=2)
    search("2097-03-09", [MARCH], page=2)
    search("2097-03-09")
    if not legacy:
        events.append(dict(scope="late", term="2097-03-09", http=200,
                           matched=[cases[MARCH]["application"]], focus="note", hits=[]))
    return events


def check_targets(sample, targets):
    assert set(sample["targets"]) == targets
    for probe in sample["targets"].values():
        assert 24 <= probe["w"] <= sample["width"] and 24 <= probe["h"] <= 900
        assert all(probe[key] is True for key in ("focus", "outline", "hit", "fits"))


def check_extended(data):
    extended, original = data["extended"], data["cases"]
    extra = extended["cases"]
    labels = [f"九月{day:02d}" for day in range(23, 0, -1)]
    assert set(extra) == set(labels)
    ids = {c[k] for c in original.values() for k in ("course", "application", "approval")}
    ids.update(s for c in original.values() for s in c["timetable"])
    for label in labels:
        case = extra[label]
        assert case["approvedDates"] == ["2097-09-" + label[-2:]]
        assert len(case["timetable"]) == 1
        for key in ("course", "code", "submitted", "current", "submittedField"):
            assert case[key] == original[MARCH][key]
        for identifier in (case["application"], case["approval"], case["timetable"][0]):
            assert re.fullmatch("[a-f0-9]{64}", identifier) and identifier not in ids
            ids.add(identifier)
    cases = {**extra, **original}
    sequence = labels + [JUNE, MAY, MARCH]
    actions = [("all", 1, 1), ("nextPage", 2, 26), ("prev", 1, 25), ("next", 2, 26), ("prevPage", 1, 1)]
    for sample, width in zip(extended["samples"], (320, 1280), strict=True):
        assert sample["width"] == width and sample["draftKept"] is True
        assert sample["queries"] == 5 and sample["gets"] == 4
        check_targets(sample, {"all", "nextPage", "prevPage", "record", "close", "next", "prev"})
        for event, (action, page, ordinal) in zip(sample["events"], actions, strict=True):
            selected = sequence[ordinal - 1]
            focused = cases[selected]["application"]
            matched = [cases[label]["application"] for label in sequence[(page - 1) * 25:page * 25]]
            hits = [] if action == "all" else [hit(cases, selected, action, ordinal)]
            assert event == dict(scope="pages", action=action, page=page, matched=matched, focused=focused,
                                 status=f"全部匹配 26 条 · 第 {page} / 2 页 · Esc 返回申请第 1 页", hits=hits)


def verify(folder, signature):
    data = json.loads((folder / "evidence.json").read_text("utf-8"))
    assert data["jar"] == signature and data["scripts"] == hashes()
    assert data["fixture"] == FIXTURE and data["store"] == "H2"
    assert data["engine"] == "msedge" and re.fullmatch(r"\d+(\.\d+){3}", data["browser"])
    assert data["pageErrors"] == 0 and datetime.fromisoformat(data["utc"]).utcoffset() == timedelta()
    legacy = signature == LEGACY
    check_cases(data, legacy)
    expected = expected_events(data["cases"], legacy)
    files = {"evidence.json"}
    targets = {"jump", "find", "record", "close", "next", "prev", "refresh", "pageNext", "pagePrev"}
    if not legacy:
        targets.update({"all", "return"})
    for sample, width in zip(data["samples"], (320, 1280), strict=True):
        assert sample["width"] == width
        assert all(sample[k] is True for k in ("draftKept", "refreshFocus", "pagingFocus"))
        for idx, (actual, wanted) in enumerate(zip(sample["events"], expected, strict=True), 1):
            assert actual == wanted, f"{folder.name} / {width} / search {idx}"
        assert sample["gets"] == sum(len(row["hits"]) for row in expected) == (12 if legacy else 27)
        assert sample["queries"] == sum(row["scope"] in ("all", "late") for row in expected) == (0 if legacy else 15)
        check_targets(sample, targets)
        names = ["march", "old", "name"] if width == 320 else ["march"]
        if not legacy:
            names.append("all")
        photos = {f"{width}-{name}.png" for name in names}
        assert set(sample["screenshots"]) == photos
        for name in photos:
            screenshot = folder / name
            assert screenshot.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
            assert sha(screenshot) == sample["screenshots"][name]
        files.update(photos)
    assert {f.name for f in folder.iterdir()} == files
    if legacy:
        assert data["extended"] is None
    else:
        check_extended(data)
    return data["browser"]


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) not in (1, 3):
        raise SystemExit("Use Python 3.12 without -O. Optional arguments: BEFORE_DIRECTORY AFTER_DIRECTORY")
    before, after = map(Path, sys.argv[1:]) if len(sys.argv) == 3 else (HERE / "before", HERE / "after")
    assert verify(before, LEGACY) == verify(after, CURRENT)
    print("PASS 2 builds x 2 widths, 72 page checks, 40 all-page attempts, 86 creation records, 54 targets")
