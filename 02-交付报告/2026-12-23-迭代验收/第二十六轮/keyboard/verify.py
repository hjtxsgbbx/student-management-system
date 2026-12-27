"""Recompute keyboard observations from the raw key and geometry records."""
from datetime import datetime, timedelta
from hashlib import sha256
import json
from math import isclose
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PROFILES = {
    "last": ("2097-05-06 至 2097-05-12", 16, 8, 100),
    "exam": ("2097-09-23 至 2097-09-29", 2, 3, 1),
}
JARS = {"before": "02c2fdb76424ca0b7870908eeb2b66041dfdc14588db207987b8b7bb0cb8612e",
        "after": "ec838cb8ac6c55c6ef8c12494a0f2e4a9815df4f3c13c45ac082048012dfcb11"}


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def expected(path, new):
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
        if new:
            reach("跳到已通过的补课", 4)
        reach("查创建记录", 0 if new else 18)
    else:
        _, downs, days, _ = PROFILES[path]
        keys.extend(["Tab"] * 14)
        controls.append(("按周筛选", len(keys)))
        keys.extend(["Space", "Home"] + ["ArrowDown"] * downs + ["Enter"])
        reach("按日期筛选", days)
        reach("查创建记录", 3)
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
    if not fits:
        assert width == 320 and item["name"] in ("全部教务", "排课中心")
        assert (ow, oh, h) == (64, 55, 56)
    return not fits


def audit(mode):
    folder = ROOT / mode
    data = json.loads((folder / "evidence.json").read_text("utf8"))
    assert data["mode"] == mode and data["jar"] == JARS[mode]
    assert data["scripts"] == {n: digest(ROOT / n) for n in ("run.py", "scenario.py")}
    assert (data["engine"], data["store"], data["humanAttempts"], data["pageErrors"]) == ("msedge", "H2", 0, 0)
    assert datetime.fromisoformat(data["utc"]).utcoffset() == timedelta(0)
    new = mode == "after"
    count = clipped = 0
    photos = set()
    jobs = [(w, k) for w in (320, 1280) for k in ("approval", "last", "exam")]
    for r, (width, path) in zip(data["samples"], jobs, strict=True):
        assert r["width"] == width and r["path"] == path
        keys, controls, start = expected(path, new)
        assert r["keys"] == keys and r["navigationKeys"] == start
        assert r["toTriggerKeys"] == len(keys[start:-2]) and r["toTriggerTabs"] == keys[start:-2].count("Tab")
        assert r["http"] == 200 and r["matches"] == 1
        assert r["noOverflow"] is r["sameLocation"] is r["focusReturned"] is True
        assert [(i["name"], i["atKey"]) for i in r["controls"]] == controls
        clipped += sum(geometry(i, width) for i in r["controls"])
        count += len(controls)
        if path == "approval":
            assert r["query"] == "creationApplication" and r["checkedIds"] == 3 and "week" not in r
            shots = ["jump", "trigger"] if new else ["trigger"]
        else:
            shots = ["week", "trigger"]
            label, _, _, size = PROFILES[path]
            assert r["query"] == "creationSession" and r["checkedIds"] == size
            week = r["week"]
            assert week["label"] == label and week["arrowReserve"] == 19
            assert (week["text"], week["available"]) == ((178, 178) if width == 1280 else
                                                        (178, 220) if new else (204, 130))
            assert week["fits"] is (week["text"] <= week["available"]) is (new or width == 1280)
        for image, key in zip(r["shots"], shots, strict=True):
            name = f"{width}-{path}-{key}.png"
            assert image == {"name": name, "sha256": digest(folder / name)}
            assert (folder / name).read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
            photos.add(name)
    assert {f.name for f in folder.iterdir()} == photos | {"evidence.json"}
    assert (count, clipped, len(photos)) == ((32, 3, 12) if new else (30, 3, 10))
    print(mode, "6 routes", count, "control observations", len(photos), "crops")
    return data["browser"], data["python"]


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Use Python without -O")
    assert audit("before") == audit("after")
    print("PASS Edge keyboard paths, date ranges and focus return")
