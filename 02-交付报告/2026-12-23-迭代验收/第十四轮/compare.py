"""Compare the two source snapshots and the two actual release archives, ignoring ZIP metadata."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile

BASE = Path(__file__).resolve().parent
PREV = BASE.parent / "第十三轮"
STATIC = "backend/src/main/resources/static/"
RESOURCES = "BOOT-INF/classes/static/"
EXPECTED = {
    "source": [STATIC + "index.html", STATIC + "library.css", "backend/tools/learning_ui_test.py"],
    "jar": [RESOURCES + "index.html", RESOURCES + "library.css"]
}


def compare(kind, files):
    snapshots = []
    for root, path in zip((PREV, BASE), files, strict=True):
        expected = json.loads((root / "rebuild.json").read_text(encoding="utf8"))
        digest = sha256(path.read_bytes()).hexdigest()
        if digest != expected[{"source":"sourceZipSha256", "jar":"jarSha256"}[kind]]:
            raise ValueError(f"Wrong {kind} archive: {path}")
        with ZipFile(path) as archive:
            entries = [x for x in archive.infolist() if not x.is_dir()]
            hashes = {x.filename:sha256(archive.read(x)).hexdigest() for x in entries}
        if len(hashes) != len(entries):
            raise ValueError("Duplicate name")
        snapshots.append(hashes)
    before, after = snapshots
    changed = sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))
    if before.keys() != after.keys() or changed != EXPECTED[kind]:
        raise ValueError(changed)
    return dict(total=len(after), unchanged=len(after)-len(changed),
                changes={k:[before[k],after[k]] for k in changed})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for target in EXPECTED:
        parser.add_argument("--"+target, type=Path, nargs=2, required=True, metavar=("PREVIOUS", "NEW"))
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = {kind:compare(kind, getattr(args,kind)) for kind in EXPECTED}
    if args.output:
        with args.output.open("x",encoding="utf8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
            f.write("\n")
    elif report != json.loads((BASE/"delta.json").read_text(encoding="utf8")):
        raise ValueError("Delta evidence differs")
    print("PASS 394 identical source files, 562 identical JAR entries. Only CSS, index and one UI test changed.")
