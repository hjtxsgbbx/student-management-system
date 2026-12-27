"""Validate the redacted Edge observations using only Python's standard library."""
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
JARS = {"before": "b7a113f4f064ee42c18852d8d103df43f36d16818e1cfd8f712c6b717987ca86",
        "after": "d75f6747d23dbf2d7588247eb8e4adc51d9d33b495b1a3905f1fbe0f323b89d3"}
FIXTURE = "077c9cbbb50b955ff35a53e11c7984a8236797f29d756623b3992cb2a6d09880"
CALLS = [["GET", "/api/student/courses", 200], ["GET", "/api/student/me", 200]]
UNPUBLISHED = dict(score=None, publishStatus="UNPUBLISHED", passStatus=None, statusLabel="未公布",
                   serverDraftScoreHidden=True)
FAILED = dict(publishStatus="PUBLISHED", passStatus="FAILED", statusLabel="未通过")
DB91 = dict(code="DB-201", score=91, publishStatus="PUBLISHED", passStatus="PASSED", statusLabel="已通过")
REAL = [dict(code="JAVA2026A", **UNPUBLISHED), dict(code="WEB-101", **UNPUBLISHED),
        dict(code="DB-201", score=42.0, **FAILED), dict(code="PY-301", score=0.0, **FAILED)]
FULL = dict(total=4, passLine=60.0, items=REAL)
BAD = {
    "emptySubset": dict(total=0, passLine=60.0, items=[], filter="ABSENT", matchedOf=4),
    "passedSubset": dict(total=1, passLine=60.0, items=[DB91], filter="PASSED", matchedOf=4),
    "missingTotal": dict(passLine=60.0, items=REAL),
    "missingPassLine": dict(total=4, items=REAL),
    "filterOnly": dict(FULL, filter="FAILED"),
    "matchedOnly": dict(FULL, matchedOf=4),
}
GOOD = {"empty": dict(total=0, passLine=60.0, items=[]),
        "full91": dict(FULL, items=[*REAL[:2], DB91, REAL[3]])}
REFRESH = ("emptySubset", "passedSubset")
ERROR = "课程数据不完整或存在冲突，请重试。"


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate key")
    return result


def read(path):
    return json.loads(path.read_text("utf8"), object_pairs_hook=unique)


def same(actual, expected, path):
    if type(actual) is not type(expected):
        raise ValueError(f"{path} type")
    if isinstance(expected, dict):
        if actual.keys() != expected.keys():
            raise ValueError(f"{path} keys")
        for key, value in expected.items():
            same(actual[key], value, f"{path}.{key}")
    elif isinstance(expected, list):
        if len(actual) != len(expected):
            raise ValueError(f"{path} count")
        for i, item in enumerate(expected):
            same(actual[i], item, f"{path}.{i}")
    elif actual != expected:
        raise ValueError(f"{path} value")


def png(path, width):
    data = path.read_bytes()
    assert data.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")
    assert unpack(">II", data[16:24]) == (width, 920)
    pos, chunks = 8, []
    while pos < len(data):
        size = int.from_bytes(data[pos:pos + 4], "big")
        end = pos + size + 8
        assert end + 4 <= len(data)
        assert crc32(data[pos + 4:end]) == int.from_bytes(data[end:end + 4], "big")
        chunks.append(data[pos + 4:pos + 8])
        pos = end + 4
    assert b"IDAT" in chunks and chunks[-1] == b"IEND" and chunks.count(b"IEND") == 1
    return sha256(data).hexdigest()


def state(width, page, data=FULL, *, blocked=False, event="load"):
    title = "我的成绩" if page == "grades" else "我的课程"
    events = {"entry": ["a"], "refresh": ["refresh-grades"], "load": [], "retry": ["retry-stu"]}[event]
    view = dict(route="#/student/" + page, width=width, scrollWidth=width, pending=0, loading=0,
                title=title, focus="body", events=events, alerts=[], retries=0, count=None, tables=0,
                empty=False, enroll=0, filter=None, choices=[], breakdown=[], metrics=[], search=None, rows=[])
    if blocked:
        view.update(title=title + "读取失败", focus="error", alerts=[ERROR], retries=1)
        events.append("error")
    else:
        rows = data["items"]
        n = len(rows)
        passed = sum(r["passStatus"] == "PASSED" for r in rows)
        failed = sum(r["passStatus"] == "FAILED" for r in rows)
        pub = passed + failed
        labels = ["全部课程", "已公布", "已通过", "未通过", "未公布"]
        counts = [n, pub, passed, failed, n-pub]
        view.update(count=f"{n} / {n} 门", tables=int(n > 0), empty=not n, enroll=int(not n),
                    filter="ALL", search="", choices=[f"{k}（{v}）" for k, v in zip(labels, counts)],
                    rows=[[r["code"], "—" if r["score"] is None else f"{r['score']:.1f}", r["statusLabel"]]
                          for r in rows])
        if page == "grades":
            if n:
                view.update(breakdown=["全部课程", f"已通过 {passed}", f"未通过 {failed}", f"未公布 {n-pub}"])
            scores = [r["score"] for r in rows if r["score"] is not None]
            mean = f"{sum(scores) / len(scores):.1f}" if scores else "—"
            view.update(metrics=[str(n), str(pub), mean])
        if event == "retry":
            view.update(focus="title")
            events.append("title")
    return dict(calls=CALLS, response=data, view=view)


def route(width, page, fixed):
    entry = "entry" if page == "courses" else "load"
    result = dict(entry=state(width, page, event=entry), final=state(width, page), load={}, refresh={})
    for action, names in (("load", list(BAD) + list(GOOD)), ("refresh", REFRESH)):
        for case in names:
            blocked = fixed and case in BAD
            data = BAD[case] if case in BAD else GOOD[case]
            record = dict(attempt=state(width, page, data, blocked=blocked, event=action))
            if action == "refresh":
                record.update(prior=state(width, page))
            if blocked:
                record.update(tab="retry-stu", recovery=state(width, page, event="retry"))
            result[action][case] = record
    return result


def digest(path):
    return sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def verify(folder, stage, data, first=False):
    fixed = stage == "after"
    assert re.fullmatch(r"\d+(\.\d+){3}", data["browser"])
    assert re.fullmatch(r"\d+(\.\d+){2}", data["playwright"])
    assert datetime.fromisoformat(data["utc"]).utcoffset().total_seconds() == 0
    script = digest(HERE / "collect.py")
    if first:
        script = "37715ce8a58353f78c0ac981d5cf24f7460c3e53a1876d5b0a5db98c2bff2520"
        assert digest(folder / "collect.py") == script
    expected = dict(stage=stage, jar=JARS[stage], script=script, fixture=FIXTURE, engine="msedge",
                    db="H2", browser=data["browser"], playwright=data["playwright"], utc=data["utc"], visits=[])
    photos = set()
    for index, width in enumerate((320, 1280)):
        keys = ["grades-emptySubset", "grades-empty"] if width == 320 else ["grades-passedSubset", "courses-passedSubset"]
        if fixed:
            keys.append("grades-recovered" if width == 320 else "courses-recovered")
        names = [f"{width}-{key}.png" for key in keys]
        images = {name: png(folder / name, width) for name in names}
        photos.update(names)
        routes = {page: route(width, page, fixed) for page in ("grades", "courses")}
        visit = dict(width=width, routes=routes, photos=images, faults=[])
        if first:
            visit["faults"] = ["request"] * 22
        else:
            aborted = data["visits"][index]["abortedLive"]
            assert type(aborted) is int and 0 <= aborted <= 22
            visit.update(reloads=22, abortedLive=aborted)
        expected["visits"].append(visit)
    same(data, expected, stage)
    assert {p.name for p in folder.glob("*.png")} == photos
    return len(photos)


def verify_rows(folder, formal):
    data = read(folder / "evidence.json")
    script = digest(HERE / "replay_rows.py")
    assert script == "9d2888761ba079180ef4d68ddf0ef840564beb071b83424e81abe845e5a784a0"
    assert datetime.fromisoformat(data["utc"]).utcoffset().total_seconds() == 0
    header = {k: formal[k] for k in ("jar", "fixture", "browser", "engine", "db", "playwright")}
    same({k: v for k, v in data.items() if k != "visits"},
         dict(header, version="after", script=script, utc=data["utc"]), "rows")
    records, photos, rejected = deepcopy(data["visits"]), set(), 0
    for visit in records:
        w = visit["width"]
        names = ["320-clearance.png", "320-missing.png", "320-tab.png"] if w == 320 else ["1280-leave.png"]
        same(visit.pop("photos"), {n: png(folder / n, w) for n in names}, "rows.png")
        photos.update(names)
        b = visit["results"].pop("box")
        assert set(b) == {"top", "bottom", "outline", "offset", "above", "below", "visible"}
        assert b["visible"] is True and b["outline"] == 2 and b["offset"] == 0
        assert 0 < b["above"] <= b["top"] < b["bottom"] <= b["below"] < 920
        assert min(b["top"]-b["above"], b["below"]-b["bottom"]) - b["outline"] >= 4
        for page in ("grades", "courses"):
            for name, case in visit["results"][page].items():
                if name not in {"published91", "examStates"}:
                    assert case["alerts"] == 1 and case["tables"] == 0 and case["message"] == ERROR
                    assert case["tab"] == "retry-stu" and case["recovery"]["focus"] == "title"
                    same(case["recovery"]["rows"], state(w, page)["view"]["rows"], "rows.recovery")
                    rejected += 1
    assert rejected == 24 and {p.name for p in folder.glob("*.png")} == photos
    # R34 focus/after/evidence.json, visits excluding photos and results.box.
    payload = json.dumps(records, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode()
    assert sha256(payload).hexdigest() == "93ec99c34bf95d21b81dade6bb59e2633b581233a378560f28c0dd618a6f9028"
    return len(photos)


def negative(folder, stage, data):
    cases = [
        ("grades.entry.view.metrics.2", "0.0"),
        ("courses.load.missingTotal.attempt.response.total", 4),
        ("grades.load.missingPassLine.attempt.response.passLine", 60.0),
        ("grades.load.emptySubset.attempt.response.matchedOf", 0),
        ("courses.load.passedSubset.attempt.response.filter", "ALL"),
        ("grades.load.filterOnly.attempt.response.filter", None),
        ("courses.load.matchedOnly.attempt.response.matchedOf", 1),
        ("grades.load.empty.attempt.view.enroll", 0),
        ("grades.load.full91.attempt.view.metrics.2", "91.0"),
        ("courses.refresh.emptySubset.prior.view.rows", []),
        ("grades.refresh.passedSubset.attempt.calls.0.1", "/api/student/courses?status=PASSED"),
        ("courses.final.view.scrollWidth", 321),
    ]
    if stage == "after":
        cases.extend([
            ("grades.load.passedSubset.attempt.view.focus", "body"),
            ("courses.load.emptySubset.attempt.view.empty", True),
            ("grades.load.filterOnly.attempt.view.metrics", ["4", "2", "21.0"]),
            ("courses.refresh.passedSubset.tab", "body"),
            ("grades.refresh.emptySubset.recovery.view.focus", "body"),
            ("grades.load.missingTotal.recovery.view.rows.3.1", "—"),
            ("courses.load.matchedOnly.recovery.calls.1.2", 503),
        ])
    for path, replacement in cases:
        changed = deepcopy(data)
        node = changed["visits"][0]["routes"]
        keys = [int(s) if s.isdigit() else s for s in path.split(".")]
        for key in keys[:-1]:
            node = node[key]
        node[keys[-1]] = replacement
        try:
            verify(folder, stage, changed)
        except (AssertionError, ValueError):
            continue
        raise AssertionError(f"Incorrect observation accepted at {path}")
    return len(cases)


def main(root):
    photos, mutations, tools = 0, 0, set()
    for stage in ("before", "after"):
        folder = root / stage
        data = read(folder / "evidence.json")
        photos += verify(folder, stage, data)
        mutations += negative(folder, stage, data)
        tools.add((data["browser"], data["playwright"]))
        metadata = HERE.parent if stage == "after" else HERE.parent.parent / "第三十四轮"
        if (metadata / "rebuild.json").exists():
            assert read(metadata / "rebuild.json")["jarSha256"] == JARS[stage]
        groups = [g for v in data["visits"] for g in v["routes"].values()]
        counts = [sum("recovery" in g[action][name] for g in groups for name in cases)
                  for action, cases in (("load", BAD), ("refresh", REFRESH))]
        print(stage, "blocked + keyboard recovered", f"load {counts[0]}/24, refresh {counts[1]}/8,",
              "controls 8/8 | cancelled live polls", [v["abortedLive"] for v in data["visits"]])
        if stage == "after":
            photos += verify_rows(root / "rows", data)
    assert len(tools) == 1
    initial = root / "initial"
    if root == HERE or initial.exists():
        extra = verify(initial, "before", read(initial / "evidence.json"), first=True)
        print("Initial capture excluded | 44 unclassified request failures |", extra, "PNG")
    print(f"PASS R35 subset | row regressions 24/24 | {photos} PNG | {mutations} rejected mutations")


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) > 2:
        raise SystemExit("Usage: python -B -X utf8 verify.py [captures_directory] without -O")
    main(Path(sys.argv[1]).resolve() if len(sys.argv) == 2 else HERE)

