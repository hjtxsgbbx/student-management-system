"""Verify redacted observations and screenshot hashes offline with Python's standard library."""
import argparse
from datetime import date, datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path
import re
import struct
import sys

ROOT = Path(__file__).resolve().parent
DIGESTS = {
    "before": "88239d845b7e4d2863ecc99e9df2fd1afbb9d7130b0bc0864d9ab604a5a2fb45",
    "after": "02c2fdb76424ca0b7870908eeb2b66041dfdc14588db207987b8b7bb0cb8612e",
}
WIDTHS = (1280, 320)
CASES = {
    "last": ("timetable", "2097-05-11", 100, 100),
    "extra": ("timetable", "2097-10-11", 2, 3),
    "legacy": ("timetable", "2026-12-14", 1, 1),
    "exam": ("exams", "2097-09-23", 1, 1),
    "approval": ("requests", "2097-10-04", 0, 3),
}


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def selection(day, index):
    if not index:
        return {"tab": "申请审核"}
    dt = date.fromisoformat(day)
    monday = dt - timedelta(days=dt.weekday())
    return {"week": f"{monday} 至 {monday + timedelta(days=6)}", "day": day}


def match_image(folder, ref, name, width):
    image = (folder / name).read_bytes()
    assert ref == {"name": name, "sha256": sha256(image).hexdigest()}
    assert image[:8] == b"\x89PNG\r\n\x1a\n" and image[12:16] == b"IHDR"
    w, h = struct.unpack(">II", image[16:24])
    assert 160 <= w <= width and 50 <= h <= 900


def expected_record(key, width, index, count):
    retried = key == "extra" and width == 320
    fields = dict(modal=True, focusReturned=True, selectionRestored=True, sameLocation=True, dialogFits=True,
                  close="关闭" if key in ("exam", "legacy") else "Escape", matches=int(key != "legacy"),
                  query="creationSession" if index else "creationApplication", http=[503, 200] if retried else [200])
    if key == "legacy":
        return dict(fields, status="没有找到创建记录", checkedIds=0)
    approved = key in ("extra", "approval")
    action = "批准补课" if approved else "直接排课"
    status = action + (" · 考试" if key == "exam" else " · 上课") + f" · 共 {count} 场"
    labels = ["操作人", "创建时间", "请求号"]
    if index:
        status += f"，当前第 {index} 场"
        labels.append("当前课次")
    if approved:
        labels.append("申请号")
    return dict(fields, checkedIds=count, action=action, fields=labels, currentMarked=bool(index),
                lastVisible=key == "last", type="EXAM" if key == "exam" else "CLASS", status=status)


def verify(mode, folder):
    report = json.loads((folder / "evidence.json").read_text(encoding="utf8"))
    after = mode == "after"
    scripts = ["run.py", "scenario.py"] + (["check_dialog.py"] if after else [])
    assert report["jar"] == DIGESTS[mode] and report["mode"] == mode
    assert report["scripts"] == {f: digest(ROOT / f) for f in scripts}
    assert report["store"] == "H2" and report["engine"] == "msedge"
    assert re.fullmatch(r"\d+\.\d+\.\d+\.\d+", report["browser"])
    assert re.fullmatch(r"3\.12\.\d+", report["python"])
    assert report["humanAttempts"] == report["pageErrors"] == 0
    assert datetime.fromisoformat(report["utc"]).utcoffset() == timedelta(0)
    assert set(report) == {"jar", "mode", "scripts", "store", "engine", "browser", "python",
                           "humanAttempts", "pageErrors", "utc", "samples", "nonOffice"}
    assert report["nonOffice"] == [
        dict(role=role, section=section, width=w, entryCount=0)
        for role in ("teacher", "student") for w in WIDTHS for section in ("timetable", "exams", "requests")
    ]
    inventory = {"evidence.json"}
    expected = [(key, w) for w in WIDTHS for key in CASES]
    for row, (key, w) in zip(report["samples"], expected, strict=True):
        section, day, index, count = CASES[key]
        spec = dict(case=key, section=section, width=w, date=day, selection=selection(day, index),
                    entryCount=int(after), originIndex=index, sourceCount=count, bodyWidth=w)
        photos = {"source": "source"}
        if after:
            spec.update(expected_record(key, w, index, count))
            assert type(row["tabs"]) is int and 1 <= row["tabs"] <= 64
            spec["tabs"] = row["tabs"]
            photos["dialog"] = "dialog"
            if spec["http"] == [503, 200]:
                photos["fallback"] = "retry"
        else:
            spec["internalIdsShown"] = False
        for field, suffix in photos.items():
            filename = f"{w}-{key}-{suffix}.png"
            match_image(folder, row[field], filename, w)
            inventory.add(filename)
            spec[field] = row[field]
        assert row == spec
        assert all(type(row[k]) is type(value) for k, value in spec.items())
    assert inventory == {p.name for p in folder.iterdir()}
    return len(inventory) - 1


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--before", type=Path, default=ROOT / "before")
    parser.add_argument("--after", type=Path, default=ROOT / "after")
    parser.add_argument("--jar", type=Path, help="optional round 25 application")
    args = parser.parse_args()
    if args.jar:
        assert digest(args.jar) == DIGESTS["after"]
    assert verify("before", args.before) == 10
    assert verify("after", args.after) == 21
    print("PASS trace | 10 paired office observations | 24 role observations | 31 screenshots")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Enable Python assertions.")
    try:
        main()
    except Exception as exc:
        raise SystemExit("FAIL trace " + type(exc).__name__) from None
