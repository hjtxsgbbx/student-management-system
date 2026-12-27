"""Recompute keyboard observations from the raw key and geometry records."""
from datetime import datetime, timedelta
from hashlib import sha256
import json
from math import isclose
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PROFILES = {
    "last": ("2097-05-06 至 2097-05-12", "2097-05-11", "周六", 100),
    "exam": ("2097-09-23 至 2097-09-29", "2097-09-23", "周一", 1),
}
JAR = "da6b16a6d3211c572801bb798a9dc6a82df7f4e2805c3a1d1aed53e8c8430380"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def expected(path):
    keys, controls = [], []

    def reach(name, tabs):
        keys.extend(["Tab"] * tabs)
        controls.append((name, len(keys)))
        keys.append("Enter")

    if path == "last":
        reach("排课中心", 4)
    else:
        reach("全部教务", 6)
        reach("教务申请" if path == "approval" else "考试安排", 1 if path == "approval" else 9)
    start = len(keys)
    if path == "approval":
        reach("跳到已通过的补课", 4)
        reach("查创建记录", 0)
    else:
        keys.append("Tab")
        controls.append(("查找日期", len(keys)))
        keys.extend(PROFILES[path][1].replace("-", ""))
        keys.append("Enter")
        reach("查创建记录", 2)
    controls.append(("关闭", len(keys)))
    return keys + ["Escape"], controls, start


def geometry(item, width):
    x, y = item["left"], item["top"]
    w, h = item["width"], item["height"]
    ow = min(width, x+w) - max(0, x)
    oh = min(900, y+h) - max(0, y)
    assert isclose(item["onWidth"], ow, abs_tol=.001) and isclose(item["onHeight"], oh, abs_tol=.001)
    assert min(ow, oh) >= 24 and item["minSize"] is True
    assert item["focusVisible"] is True and item["centerHit"] is True
    fits = x >= 0 and y >= 0 and x+w <= width+.5 and y+h <= 900.5
    assert item["visible"] is fits
    assert fits


def extra_cases(r, day, weekday):
    invalid = "请填入有效日期，如 20261216 或 2026-12-16。"
    kind = "考试" if r["path"] == "exam" else "上课"
    assert r["edgeCases"] == [
        dict(value="20970229", status=invalid, selection=day),
        dict(value="04-01", status=invalid, selection=day),
        dict(value="2097-12-28", status=f"2097-12-28 没有{kind}安排，保留当前筛选。", selection=day),
        dict(value=day, status=f"{day} {weekday} · 1 场", selection=day)
    ]


def audit():
    folder = ROOT / "after"
    data = json.loads((folder / "evidence.json").read_text("utf8"))
    assert data["mode"] == "after" and data["jar"] == JAR
    assert data["scripts"] == {n: digest(ROOT / n) for n in ("run.py", "scenario.py")}
    assert (data["engine"], data["store"], data["humanAttempts"], data["pageErrors"]) == ("msedge", "H2", 0, 0)
    assert datetime.fromisoformat(data["utc"]).utcoffset() == timedelta(0)
    count = 0
    photos = set()
    jobs = [(w, k) for w in (320, 1280) for k in ("approval", "last", "exam")]
    for r, (width, path) in zip(data["samples"], jobs, strict=True):
        assert r["width"] == width and r["path"] == path
        keys, controls, start = expected(path)
        assert r["keys"] == keys and r["navigationKeys"] == start
        assert r["toTriggerKeys"] == len(keys[start:-2]) and r["toTriggerTabs"] == keys[start:-2].count("Tab")
        assert r["http"] == 200 and r["matches"] == 1
        assert r["noOverflow"] is r["sameLocation"] is r["focusReturned"] is True
        assert [(i["name"], i["atKey"]) for i in r["controls"]] == controls
        for item in r["controls"]:
            geometry(item, width)
        count += len(controls)
        if path == "approval":
            assert r["query"] == "creationApplication" and r["checkedIds"] == 3 and "week" not in r
            shots = ["jump", "trigger"]
        else:
            shots = ["week", "trigger"]
            label, day, weekday, size = PROFILES[path]
            extra_cases(r, day, weekday)
            assert r["query"] == "creationSession" and r["checkedIds"] == size
            week = r["week"]
            assert week["label"] == label and week["arrowReserve"] == 19
            assert (week["text"], week["available"]) == ((178, 235) if width == 1280 else (178, 220))
            assert week["fits"] is True and week["available"] > week["text"]
        for image, key in zip(r["shots"], shots, strict=True):
            name = f"{width}-{path}-{key}.png"
            assert image == {"name": name, "sha256": digest(folder / name)}
            assert (folder / name).read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
            photos.add(name)
    assert {f.name for f in folder.iterdir()} == photos | {"evidence.json"}
    assert (count, len(photos)) == (28, 12)
    old = ROOT.parents[1] / "第二十六轮/keyboard/after/evidence.json"
    prior = json.loads(old.read_text("utf8"))
    assert prior["jar"] == "ec838cb8ac6c55c6ef8c12494a0f2e4a9815df4f3c13c45ac082048012dfcb11"
    for left, right in zip(prior["samples"], data["samples"], strict=True):
        assert (left["width"], left["path"]) == (right["width"], right["path"])
        assert left["checkedIds"] == right["checkedIds"] and left["focusReturned"] is True
        before, after = {"approval": (16, 16), "exam": (45, 31), "last": (52, 19)}[left["path"]]
        assert (len(left["keys"]), len(right["keys"])) == (before, after)
    print("PASS keyboard-only | 6 routes, 28 target observations, 12 screenshots, 16 date checks")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Use Python without -O")
    audit()
