"""Verify the synthetic identities, swapped payloads, keyboard traversal and writes without a browser."""
from copy import deepcopy
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
JAR = "004d17db43d10a3858f27690aecb129d30dbdccec4676d33d0602ccccec6f0aa"
FIXTURE = "077c9cbbb50b955ff35a53e11c7984a8236797f29d756623b3992cb2a6d09880"
INVALID = "冲突快照中的学生身份或成绩不一致。输入已保留，请重新暂存以核对。"
FAILED = "未能读取同一版本的全班成绩。原快照和输入已保留，请重试。"
NAMES = {9: "暂离样本", 10: "加入甲", 11: "加入乙", 12: "加入丙"}
EDITS = [dict(studentId=f"r31_{n:03d}", score=80.5+n) for n in range(1, 9)]


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def sheet(version, size=50):
    scores = {6: range(11, 19), 9: range(31, 39), 11: range(31, 39),
              15: [0, None, 63.5, 64.5, 65.5, 66.5, 67.5, 68.5], 16: [s["score"] for s in EDITS]}[version]
    members = [*range(1, 9), *{6: [9], 9: [10], 11: [11], 15: list(NAMES), 16: list(NAMES)}[version]]
    rows = [[f"r31_{n:03d}", NAMES.get(n, "同名样本"), f"209931{n:04d}", scores[n-1] if n <= 8 else None]
            for n in members]
    return dict(version=version, page=1, size=size, total=len(members), rows=rows)


def inputs(count=3, total=9):
    return dict(writeCount=count, inputs=[[s["studentId"], str(s["score"])] for s in EDITS] +
                [[f"r31_{n:03d}", ""] for n in range(9, total+1)])


def display(v):
    return "未录入" if v is None else str(v)


def check_table(table, version):
    old = {row[0]: row for row in sheet(9)["rows"]}
    current = {row[0]: row for row in sheet(version)["rows"]}
    rows = []
    for key, person in (current | old).items():
        before = display(old[key][-1]) if key in old else "未加入"
        after = display(current[key][-1]) if key in current else "已移除"
        rows.append([*person[:3], before, after])
    assert re.fullmatch(rf"全班只读 · v{version} · \d{{2}}:\d{{2}}:\d{{2}} 读取", table["title"])
    assert table == dict(title=table["title"], rows=rows, **inputs())


def check_dialog(dialog, folder, version, width, height):
    latest = sheet(version)
    lines = ["双方都改了8人的成绩。"]
    for (key, name, sno, current), edit in zip(latest["rows"][:8], EDITS, strict=True):
        assert key == edit["studentId"]
        lines.append(f"{name}（{sno}）在 v{version} 为 {display(current)}，你填的是 {edit['score']}。")
    lines.append("确认用你的修改覆盖这 8 项？")
    assert dialog["details"] == "\n\n".join(lines)
    assert dialog["cancel"] == dict(api=latest, **inputs())
    assert all(dialog[k] == v for k, v in inputs().items())
    w, sw, h, sh, start = dialog["geometry"]
    assert 0 < w <= width and w <= sw <= w + 1 and 0 < h <= height and sh >= h and start == 0
    if width == 320:
        assert sh > h and dialog["End"]["top"] > 0
    for key, pos in (("Home", 0), ("End", sh - h)):
        assert abs(dialog[key]["top"] - pos) <= 1
        assert dialog[key]["image"] == digest(folder / f"v{version}-{key.lower()}.png")


def swapped(version, n, fields):
    expected = sheet(version, 50 if version == 9 else 100)
    rows = expected["rows"]
    # Key n and the first-time arrival exchange the selected columns only.
    partner = rows[-1]
    for field in fields:
        column = {"name": 1, "sno": 2}[field]
        rows[n-1][column], partner[column] = partner[column], rows[n-1][column]
    return expected


def reject_booleans(value):
    # The only JSON boolean is the rejectedWrite flag, checked by identity in check().
    if isinstance(value, dict):
        for child in value.values():
            reject_booleans(child)
    elif isinstance(value, list):
        for child in value:
            reject_booleans(child)
    else:
        assert type(value) is not bool


def check(data, folder, width):
    height = 568 if width == 320 else 920
    assert data["jar"] == JAR and data["fixture"] == FIXTURE
    assert data["seed"] == digest(HERE / "fixture.sql") and data["script"] == digest(HERE / "run.py")
    assert data["helper"] == digest(HERE.parent / "conflict/collect.py")
    assert data["browser"] and datetime.fromisoformat(data["utc"]).tzinfo
    assert (data["width"], data["height"]) == (width, height)
    assert data["pageErrors"] == 0
    assert data["conflict"]["rejected"] is True
    reject_booleans(dict(data, conflict=dict(data["conflict"], rejected=None)))
    assert data["initial"] == sheet(6) and data["atConflict"] == sheet(9)
    assert data["bad409"] == {
        field: dict(status=409, version=9, rows=swapped(9, 1, [field])["rows"], warning=INVALID, **inputs(i))
        for i, field in enumerate(("name", "sno"), 1)}
    assert data["conflict"] == dict(status=409, version=9, rejected=True, rows=sheet(9)["rows"], **inputs())
    check_dialog(data["at9"], folder, 9, width, height)
    assert data["firstRead"] == sheet(11) and data["latest"] == sheet(15)
    check_table(data["at11"], 11)
    failures = {}
    for n in (9, 10, 11):
        for fields in (["name"], ["sno"], ["name", "sno"]):
            key = f"{n}-" + "-".join(fields)
            failures[key] = dict(status=200, received=swapped(15, n, fields), warning=FAILED, retained=data["at11"])
    assert data["badReads"] == failures
    check_table(data["at15"], 15)
    check_dialog(data["review"], folder, 15, width, height)
    assert data["reopened"] == data["review"]["details"]
    assert data["writes"] == [dict(version=v, scores=EDITS) for v in (6, 6, 6, 15)]
    assert data["accepted"] == dict(status=200, version=16, count=8, api=sheet(16), **inputs(4, 12))


def mutations(data, folder, width):
    cases = [
        (("initial", "rows", 8, 1), "加入甲"),
        (("bad409", "name", "rows", 0, 1), "同名样本"),
        (("bad409", "sno", "inputs", 0, 1), ""),
        (("at9", "details"), data["review"]["details"]),
        (("badReads", "9-name", "received", "rows", 8, 1), "暂离样本"),
        (("badReads", "10-sno", "received", "rows", 9, 2), "2099310010"),
        (("badReads", "11-name-sno", "retained", "rows", 8, 1), "加入丙"),
        (("badReads", "11-name", "retained", "inputs", 7, 1), "81.5"),
        (("badReads", "11-sno", "retained", "writeCount"), 4),
        (("latest", "rows", 0, 3), False),
        (("at15", "rows", 1, 4), "0"),
        (("review", "details"), data["review"]["details"].replace("2099310002", "2099310001")),
        (("review", "details"), data["review"]["details"].replace("68.5", "67.5")),
        (("review", "details"), data["review"]["details"].replace("88.5", "87.5")),
        (("review", "geometry", 1), width+2),
        (("review", "End", "top"), -4),
        (("review", "cancel", "api", "version"), 16),
        (("writes", 3, "scores", 0, "studentId"), "r31_002"),
        (("accepted", "api", "rows", 8, 3), 81.5),
    ]
    for path, replacement in cases:
        broken = deepcopy(data)
        node = broken
        for key in path[:-1]:
            node = node[key]
        before = node[path[-1]]
        assert type(before) != type(replacement) or before != replacement
        node[path[-1]] = replacement
        try:
            check(broken, folder, width)
        except AssertionError:
            continue
        raise AssertionError(f"Undetected change at {path}")
    return len(cases)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) > 2:
        raise SystemExit("Run without -O, optionally supplying a recording directory")
    root = Path(sys.argv[1]) if len(sys.argv) == 2 else HERE
    for width in (320, 1280):
        folder = root / f"w{width}"
        data = json.loads((folder / "observed.json").read_text(encoding="utf8"))
        check(data, folder, width)
        count = mutations(data, folder, width)
        print(f"PASS {width}px: 2 invalid 409s, 9 rejected swaps, 8 same-name reviews at v9/v15, "
              f"v16 read-back, {count} negative checks")
