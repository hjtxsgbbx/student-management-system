"""Check the included evidence or an independently generated rerun, offline."""
import argparse
import hashlib
import json
from pathlib import Path
import re

WIDTHS = [320, 540, 541, 768, 1280]
LABELS = ["学生数", "未录入", "不及格"]
ORIGINAL = "5f8457454ccfb1d54ba63033654f1516725970a8e5bc5ea441a1f37b421a973c"
ARCHIVE = "6e344ecb404d0b8fc5b74ae2560ecc61bd95d6c6c287ea56d1593c7972e49f41"
DEFAULT = Path(__file__).resolve().parent / "evidence"


def check(condition, detail):
    if not condition:
        raise ValueError(detail)


def verify(args):
    path = args.folder.resolve()
    file = path / "results.json" if path.is_dir() else path
    raw = file.read_bytes()
    if file == DEFAULT / "results.json":
        check(hashlib.sha256(raw).hexdigest() == ARCHIVE, "Bundled evidence changed")
    data = json.loads(raw)
    check(re.fullmatch("[0-9a-f]{64}", data["jarSha256"]), "JAR SHA-256")
    if args.jar:
        with args.jar.open("rb") as stream:
            check(hashlib.file_digest(stream, "sha256").hexdigest() == data["jarSha256"], "JAR mismatch")
    check(data["edge"] and data["playwright"], "Browser metadata")
    check(data["temporaryCSS"] == '@media (max-width:540px){.shell[data-view="courses"] #catalog-results .course-list thead th.num{display:table-cell}}', "CSS")
    check(data["restored"] == data["release"][0], "Removal did not restore the original state")
    baseline = [c["value"] for c in data["release"][0]["cells"]]
    for mode in ("release", "temporary"):
        check([p["width"] for p in data[mode]] == WIDTHS, "Widths")
        missing = []
        for p in data[mode]:
            w = p["width"]
            small = w <= 960
            check(p["headClip"] == ("inset(50%)" if small else "none"), f"{w} clipping")
            check([h["label"] for h in p["headers"]] == LABELS, f"{w} headers")
            for h in p["headers"]:
                count = h["byRole"]
                key = f'{w} {h["label"]}'
                check(count in (0, 1) and h["scope"] == "col", key)
                check(p["headSnapshot"].count(f'- columnheader "{h["label"]}"') == count, key)
                check(h["display"] == ("table-cell" if count else "none"), key)
                if not count:
                    missing.append(key)
            check([c["label"] for c in p["cells"]] == LABELS * 4, f"{w} grid")
            check([c["value"] for c in p["cells"]] == baseline, f"{w} changed values")
            for c in p["cells"]:
                label, value = c["label"], c["value"]
                name = f"{label} {value}" if small else value
                check(c["cellRole"] == 1 and c["visible"] and value.isdecimal(), name)
                check(c["snapshot"] == f'- cell "{name}"', name)
                check(c["namedWithLabel"] == int(small) and c["namedValueOnly"] == int(not small), name)
                check(c["display"] == ("flex" if small else "table-cell"), name)
                check(c["before"] == (f'"{label}"' if small else "none"), name)
        if mode == "temporary":
            check(not missing, "Temporary override did not restore every header")
        else:
            expected = [f"{w} {label}" for w in WIDTHS[:2] for label in LABELS]
            if data["jarSha256"] == ORIGINAL:
                check(missing == expected, "Unexpected original release result")
            else:
                check(missing in (expected, []), "Unexpected regression pattern")
            print("Release:", "3 headers absent at 320 and 540 px" if missing else "all 3 headers present at all widths")
            if args.require_fixed:
                check(not missing, "Missing headers on release")
    for a, b in zip(data["release"], data["temporary"]):
        check(a["cells"] == b["cells"], "Override changed cells")
        if a["width"] > 540:
            check(a == b, "Override changed unrelated widths")
    print("Evidence consistent, including override and removal.")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", nargs="?", type=Path, default=DEFAULT)
    cli.add_argument("--jar", type=Path)
    cli.add_argument("--require-fixed", action="store_true")
    verify(cli.parse_args())
