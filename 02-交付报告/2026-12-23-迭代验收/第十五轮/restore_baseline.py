"""Reconstruct the original test tree from the verified export, without changing a checkout."""
import hashlib
import json
from pathlib import Path
import sys
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parent


def sha(data):
    return hashlib.sha256(data).hexdigest()


def restore(source, output):
    current = json.loads((ROOT/"rebuild.json").read_text(encoding="utf8"))
    if sha(source.read_bytes()) != current["sourceZipSha256"]:
        raise ValueError("Source ZIP does not match this report")
    changes = json.loads((ROOT/"test-changes.json").read_text(encoding="utf8"))
    output.mkdir(parents=True,exist_ok=False)
    with ZipFile(source) as z:
        names = z.namelist()
        if not changes.keys() <= set(names) or len(names) != len(set(names)) or len(names)!=397:
            raise ValueError("Unexpected distribution")
        for name in names:
            path = (output/name).resolve()
            if not path.is_relative_to(output.resolve()) or not name.startswith("backend/"):
                raise ValueError("Unexpected archive path")
            contents = z.read(name)
            if name in changes:
                previous = (ROOT/"baseline"/path.name).read_bytes()
                if sha(previous)!=changes[name]["before"] or sha(contents)!=changes[name]["after"]:
                    raise ValueError("Changed test: "+name)
                contents = previous
            path.parent.mkdir(parents=True,exist_ok=True)
            with path.open("xb") as out:
                out.write(contents)
    print("Restored", len(names), "files including", len(changes),"original test files.")


if __name__=="__main__":
    if len(sys.argv)!=3:
        raise SystemExit("python restore_baseline.py Folio-source.zip NEW_DIRECTORY")
    restore(Path(sys.argv[1]),Path(sys.argv[2]))
