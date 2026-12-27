"""Verify both captured runs offline using the standard library only."""
from datetime import datetime, timedelta
from hashlib import sha256
from pathlib import Path
import json
import re
import sys

HERE = Path(__file__).resolve().parent
LEGACY = "da6b16a6d3211c572801bb798a9dc6a82df7f4e2805c3a1d1aed53e8c8430380"
CURRENT = "fcd59145340a2fb49fa2341d574610c1fd5172741839730b49e2ace48d4d5211"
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


def check_cases(cases, legacy):
    assert set(cases) == set(DATES)
    identifiers, courses = [], {}
    for label, days in DATES.items():
        case = cases[label]
        assert case["dates"] == days
        assert case["approvedDates"] == (None if legacy else days)
        assert len(case["timetable"]) == len(days)
        code = "LOOK-28B" if label == APRIL else "LOOK-28A"
        assert case["code"] == code
        assert courses.setdefault(code, case["course"]) == case["course"]
        identifiers.extend([case["application"], case["approval"], *case["timetable"]])
    identifiers.extend(courses.values())
    assert len(set(identifiers)) == 20  # 4 applications + 4 approvals + 10 sessions + 2 courses
    assert all(re.fullmatch("[a-f0-9]{64}", key) for key in identifiers)


def expected_events(cases, legacy):
    def event(term, count=0, first=None, *, invalid=False, page=1, step=False):
        status = f"本页匹配 {count} 条" if count else "本页没有匹配的已通过补课"
        if invalid:
            status = "日期无效，请输入八位数字或 YYYY-MM-DD"
        hits = []
        path = [("enter", first)] if first else []
        if step:
            path.extend([("next", MAY), ("prev", JUNE)])
        for action, label in path:
            case = cases[label]
            hits.append(dict(action=action, label=label, sent=case["application"],
                             application=case["application"], approval=case["approval"],
                             sessions=case["timetable"], status=200, returned=True))
        return dict(page=page, term=term, status=status, disabled=not count,
                    invalid=None if legacy else str(invalid).lower(), hits=hits)

    target = event("2097-05-11", 2, JUNE) if legacy else event("2097-05-11", 1, MAY)
    return [
        target,
        event("20970511") if legacy else event("20970511", 1, MAY),
        event("2097-12-24", 3, JUNE) if legacy else event("2097-12-24"),
        event("2097-02-29", 3, JUNE) if legacy else event("2097-02-29", invalid=True),
        event("2097-12-29"),
        event("2097-04-06", 1, APRIL),
        event("2097-06-15", 1, JUNE),
        event("20970229", invalid=not legacy),
        event("20970406") if legacy else event("20970406", 1, APRIL),
        event("#2097-12-24") if legacy else event("#2097-12-24", 3, JUNE),
        event("明德楼 302", 2, JUNE) if legacy else event("明德楼 302"),
        event("look-28b", 1, APRIL),
        event(cases[APRIL]["course"], 1, APRIL),
        event("分周实验", 3, JUNE, step=True),
        event("分周实验", 1, MARCH, page=2),
        event("2097-03-09", 1, MARCH, page=2),
        event("2097-03-09"),
        target,
    ]


def verify(folder, signature):
    data = json.loads((folder / "evidence.json").read_text("utf-8"))
    assert data["jar"] == signature and data["scripts"] == hashes()
    assert data["fixture"] == FIXTURE and data["store"] == "H2"
    assert data["engine"] == "msedge" and re.fullmatch(r"\d+(\.\d+){3}", data["browser"])
    assert data["pageErrors"] == 0 and datetime.fromisoformat(data["utc"]).utcoffset() == timedelta()
    legacy = signature == LEGACY
    check_cases(data["cases"], legacy)
    expected = expected_events(data["cases"], legacy)
    files = {"evidence.json"}
    for sample, width in zip(data["samples"], (320, 1280), strict=True):
        assert sample["width"] == width
        assert all(sample[k] is True for k in ("draftKept", "refreshFocus", "pagingFocus"))
        for idx, (actual, wanted) in enumerate(zip(sample["events"], expected, strict=True), 1):
            assert actual == wanted, f"{folder.name} / {width} / search {idx}"
        assert sample["gets"] == sum(len(row["hits"]) for row in sample["events"]) == 14
        names = ["date", "compact", "focus"] if width == 320 else ["date"]
        photos = {f"{width}-{name}.png" for name in names}
        assert set(sample["screenshots"]) == photos
        for name in photos:
            screenshot = folder / name
            assert screenshot.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
            assert sha(screenshot) == sample["screenshots"][name]
        files.update(photos)
    assert {f.name for f in folder.iterdir()} == files
    return data["browser"]


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) not in (1, 3):
        raise SystemExit("Use Python 3.12 without -O. Optional arguments: BEFORE_DIRECTORY AFTER_DIRECTORY")
    before, after = map(Path, sys.argv[1:]) if len(sys.argv) == 3 else (HERE / "before", HERE / "after")
    assert verify(before, LEGACY) == verify(after, CURRENT)
    print("PASS 2 builds x 2 widths, 72 searches, 56 history GETs, 10 scheduled sessions per build, 8 screenshots")
