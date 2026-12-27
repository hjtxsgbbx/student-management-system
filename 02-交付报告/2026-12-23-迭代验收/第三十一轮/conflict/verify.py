"""Recompute synthetic scores and compare real 409, GET and rendered rows. Python 3.12, no dependencies."""
from copy import deepcopy
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
JAR = "004d17db43d10a3858f27690aecb129d30dbdccec4676d33d0602ccccec6f0aa"
TEACHING = "077c9cbbb50b955ff35a53e11c7984a8236797f29d756623b3992cb2a6d09880"
DRAFTS = ["79.5", "88.5"]
FAILED = "未能读取同一版本的全班成绩。原快照和输入已保留，请重试。"
FAULTS = ("name", "score", "duplicate", "repeat")


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def person(n, score):
    name = "同名样本" if n in (1, 50, 51, 52, 102, 103) else f"样本{n}"
    number = {102: 5, 103: 995}.get(n, 10 * n)
    return [f"r31_{n:03d}", name, f"209931{number:04d}", score]


def roster(version):
    scores = {n: (100+n) / 10 for n in range(1, 102)}
    scores.update({2: 0, 3: None, 101: 99.5})
    if version >= 7:
        scores[1] = 63
    if version >= 8:
        scores.update({50: None, 51: 73.5, 52: None, 100: 66.7, 101: 87.5})
    if version >= 13:
        del scores[50], scores[52]
        scores.update({102: 91.5, 103: 0})
    if version == 14:
        scores[1] = 79.5
    return sorted((person(n, s) for n, s in scores.items()), key=lambda r: r[2])


def reads(version, size):
    rows = roster(version)
    return [dict(version=version, page=i // size + 1, size=size, total=101, rows=rows[i:i+size])
            for i in range(0, 101, size)]


def inputs(*items):
    return [dict(studentId=f"r31_{n:03d}", score=score) for n, score in items]


def events():
    result = [
        ["peer", 6, 7, 1, inputs((1, 63))], ["read", "mixed", 1, 7, 100],
        ["peer", 7, 8, 5, inputs((50, None), (51, 73.5), (52, None), (100, 66.7), (101, 87.5))],
        ["read", "mixed", 2, 8, 1],
        ["read", "base", 1, 8, 100], ["read", "base", 2, 8, 1],
        ["leave", "r31_050", True, 104], ["join", "r31_102", "同名样本", "2099310005", "grp_01a"],
        ["leave", "r31_052", True, 104], ["join", "r31_103", "同名样本", "2099310995", "grp_01a"],
        ["peer", 12, 13, 2, inputs((102, 91.5), (103, 0))],
    ]
    for mode in ("changed", *FAULTS):
        result += [["read", mode, 1, 13, 100], ["read", mode, 2, 13, 1]]
    return result


def labels(row):
    if row[-1] is None:
        return "未录入"
    return f"{row[-1]:g}"


def comparison(snapshot, pages):
    # Rebuild the join from a separate API session using 50-row requests.
    previous = {r[0]: r for r in snapshot}
    current = {r[0]: r for p in pages for r in p["rows"]}
    assert len(previous) == len(current) == 101
    display = []
    for sid in [*current, *(i for i in previous if i not in current)]:
        old, new = previous.get(sid), current.get(sid)
        if old and new:
            assert old[:3] == new[:3]
        display.append([*(new or old)[:3], labels(old) if old else "未加入", labels(new) if new else "已移除"])
    return display


def validate_preview(data, folder, mode, version):
    part = data[mode]
    assert part["api"] == reads(version, 50)
    assert part["batches"] == reads(version, 100)
    assert part["headers"] == ["学生", "冲突 v7", f"读取 v{version}"]
    assert re.fullmatch(rf"全班只读 · v{version} · \d{{2}}:\d{{2}}:\d{{2}} 读取", part["title"])
    assert part["shots"] == [digest(folder / f"{mode}-{tag}.png") for tag in ("last", "changes")]
    expected = comparison(data["stale"]["rows"], part["api"])
    changes = [r for r in expected if r[-2] != r[-1]]
    assert (len(expected), len(changes)) == ((101, 5) if version == 8 else (103, 7))
    suffix = "" if version == 8 else "（现有 101 人，新增 2 人，已移除 2 人）"
    flat = [r for page in part["pages"] for r in page["rows"]]
    assert len({r[0] for r in flat}) == len({r[2] for r in flat}) == len(expected)
    for i, (actual, wanted) in enumerate(zip(flat, expected, strict=True), 1):
        assert actual == wanted, f"{mode}, comparison row {i}"
    assert len(part["pages"]) == 3
    for i, page in enumerate(part["pages"]):
        assert page == dict(label=f"第 {i+1} / 3 页 · 共 {len(expected)} 人{suffix}", drafts=DRAFTS,
                            rows=expected[i*50:i*50+50], prev=str(i == 0).lower(), next=str(i == 2).lower())
    assert part["changes"] == dict(label=f"第 1 / 1 页 · 共 {len(changes)} 人{suffix}", drafts=DRAFTS,
                                   rows=changes, prev="true", next="true")


def boolean_fields(value, path=()):
    # Equality alone cannot distinguish JSON false/true from numeric 0/1 in Python.
    if type(value) is bool:
        yield path, value
    elif isinstance(value, (dict, list)):
        for key, item in (value.items() if isinstance(value, dict) else enumerate(value)):
            yield from boolean_fields(item, (*path, key))


def check(data, folder, width):
    assert dict(boolean_fields(data)) == {
        ("stale", "rejected"): True,
        ("forbidden", 0, 1): False, ("forbidden", 1, 1): False,
        ("events", 6, 2): True, ("events", 8, 2): True,
        ("mixed", "visible"): False,
    }
    assert data["jar"] == JAR and data["fixture"] == TEACHING
    assert data["seed"] == digest(HERE / "fixture.sql") and data["script"] == digest(HERE / "collect.py")
    assert data["width"] == width and data["browser"] and datetime.fromisoformat(data["utc"]).tzinfo
    assert data["initial"] == reads(6, 50)[0]
    assert data["stale"] == dict(request=dict(version=6, scores=inputs((1, 79.5), (50, 88.5))),
                                  status=409, error="STALE_VERSION", version=7, rejected=True,
                                  rows=roster(7), drafts=DRAFTS)
    assert data["atConflict"] == reads(7, 50)
    assert data["forbidden"] == [[403, False], [403, False]]
    assert data["events"] == events()
    assert data["mixed"] == dict(status=FAILED, visible=False, drafts=DRAFTS)
    validate_preview(data, folder, "base", 8)
    validate_preview(data, folder, "changed", 13)
    assert data["faults"] == {k: dict(status=FAILED, preserved=data["changed"]["changes"]) for k in FAULTS}
    traffic = ["GET"] * 14
    warning = ("1 项涉及已移除，不能按普通成绩暂存。确认只暂存其他 1 项？保存成功后，不能暂存的 1 项输入将被放弃。"
               "双方都改了1人的成绩。同名样本（2099310010）在 v13 为 63，你填的是 79.5。确认用你的修改覆盖这 1 项？")
    assert data["cancel"] == dict(warning=warning, drafts=DRAFTS, api=reads(13, 50), traffic=traffic)
    # Live notifications can trigger paired background reads after the save completes.
    foreground = traffic + ["PUT", "GET"]
    sync = ["background /api/teacher/courses/crs_01/members",
            "background /api/teacher/courses/crs_01/scoresheets/grp_01a"]
    recorded = data["confirmed"]["traffic"]
    assert recorded in (foreground, foreground + sync)
    assert data["confirmed"] == dict(request=dict(version=13, scores=inputs((1, 79.5))), status=200,
                                      version=14, count=1, traffic=recorded,
                                      api=reads(14, 50), pageErrors=0)


def mutations(data, folder, width):
    # Modify copies only. Repeat a page without changing its page number, size or button state.
    samples = [
        (("initial", "rows", 1, 3), False),
        (("stale", "rows", 1, 3), False),
        (("base", "batches", 0, "rows", 1, 3), False),
        (("changed", "api", 1, "rows", 48, 3), False),
        (("confirmed", "api", 1, "rows", 48, 3), False),
        (("stale", "rejected"), 1),
        (("base", "pages", 0, "rows", 1, 1), "错名"),
        (("base", "pages", 1, "rows", 0, 2), "2099310500"),
        (("base", "pages", 1, "rows", 0, 3), "15"),
        (("base", "pages", 2, "rows", 0, 4), "87"),
        (("base", "pages", 1, "rows"), data["base"]["pages"][0]["rows"]),
        (("base", "pages", 2, "rows"), []),
        (("base", "batches", 1, "version"), 7),
        (("base", "api", 1, "rows", 0, 3), 74),
        (("stale", "rows", 51, 2), ""),
        (("changed", "pages", 0, "rows", 0, 0), "r31_001"),
        (("changed", "pages", 0, "rows", 0, 3), "未录入"),
        (("changed", "pages", 2, "rows", 1, 2), "r31_050"),
        (("changed", "pages", 2, "rows", 2, 4), "0"),
        (("changed", "changes", "rows", 2, 4), "未录入"),
        (("changed", "changes", "drafts", 1), ""),
        (("changed", "pages", 1, "rows"), data["changed"]["pages"][0]["rows"]),
        (("mixed", "visible"), True),
        (("faults", "repeat", "preserved", "rows"), []),
        (("forbidden", 1, 1), True),
        (("cancel", "traffic", 0), "PUT"),
        (("cancel", "warning"), "确认覆盖"),
        (("confirmed", "traffic", 15), "PUT"),
        (("confirmed", "traffic"), data["confirmed"]["traffic"] + ["GET", "GET"]),
        (("confirmed", "request", "scores", 0, "studentId"), "r31_102"),
        (("confirmed", "api", 0, "rows", 0, 3), 88.5),
        (("confirmed", "pageErrors"), 1),
    ]
    for path, replacement in samples:
        broken = deepcopy(data)
        node = broken
        for key in path[:-1]:
            node = node[key]
        original = node[path[-1]]
        assert type(original) != type(replacement) or original != replacement
        if replacement is False:
            assert type(original) in (int, float) and original == 0
        node[path[-1]] = replacement
        try:
            check(broken, folder, width)
        except AssertionError:
            continue
        raise AssertionError(f"Mutation not detected: {path}")
    return len(samples)


def main(root):
    total = 0
    for width in (320, 1280):
        folder = root / f"w{width}"
        data = json.loads((folder / "observed.json").read_text("utf8"))
        check(data, folder, width)
        total += mutations(data, folder, width)
        print(f"PASS {width}px: 101 + 103 DOM rows vs 409 and GET, 2 exits, 2 additions, 4 rejected responses")
    print(f"PASS {total} offline mutations, no writes before consent, one accepted edit, v14 verified")


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) > 2:
        raise SystemExit("Use Python without -O, optionally with a recording directory")
    main(Path(sys.argv[1]) if len(sys.argv) == 2 else HERE)
