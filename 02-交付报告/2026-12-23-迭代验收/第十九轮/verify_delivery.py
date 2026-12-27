"""Verify this frozen delivery using the standard library. Does not execute the supplied application."""
from pathlib import Path
import argparse
import hashlib
import sys
import zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import strict_build


def require(ok, why):
    if not ok:
        raise ValueError(why)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def entries(archive):
    names = [e.filename for e in archive.infolist() if not e.is_dir()]
    require(len(names) == len(set(names)), "Duplicate archive entries")
    return names


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--jar", type=Path, required=True)
    ap.add_argument("--source", type=Path)
    ap.add_argument("--trial", type=Path, help="Compare Windows trial with source and application")
    ap.add_argument("--rebuild", type=Path, help="Optional local rebuild to compare by entry")
    args = ap.parse_args()
    def read(name):
        return strict_build.read(HERE / name)

    strict_build.check_build(read)
    strict_build.verify_files(HERE)
    data = read("rebuild.json")
    if args.trial and not args.source:
        ap.error("--trial requires --source")
    digest = sha(args.jar.read_bytes())
    require(digest == data["jarSha256"], "Wrong distribution JAR")
    manifest = {}
    for row in (HERE / "contents.sha256").read_text(encoding="utf8").splitlines():
        value, name = row.split("  ", 1)
        require(name not in manifest, "Duplicate line")
        manifest[name] = value
    require(len(manifest) == data["comparedEntries"], "Incomplete distribution inventory")
    for jar in [args.jar] + ([args.rebuild] if args.rebuild else []):
        require(sha(jar.read_bytes()) == digest, "JAR bytes differ")
        with zipfile.ZipFile(jar) as source:
            found = {name: sha(source.read(name)) for name in entries(source)}
        differences = sorted(k for k in found.keys() | manifest.keys() if found.get(k) != manifest.get(k))
        require(not differences, f"Content differs in {len(differences)} entries, first five are {differences[:5]}")
        print("Verified", jar.name, len(found), "entries")
    if args.source:
        require(sha(args.source.read_bytes()) == data["sourceZipSha256"], "Source ZIP differs")
        with zipfile.ZipFile(args.source) as source:
            names = entries(source)
            require(len(names) == data["sourceFiles"] and source.comment.decode("ascii") == data["commit"],
                    "Different source snapshot")
            for name, hashes in read("changes.json")["files"].items():
                require(sha(source.read(name)) == hashes["after"], "Wrong changed file: " + name)
            for name, record in read("tools.json")["modules"].items():
                require(sha(source.read("backend/"+name)) == record["source"], "Wrong tool: " + name)
            if args.trial:
                with zipfile.ZipFile(args.trial) as trial:
                    bundle = set(entries(trial))
                    expected = read("trial.json")
                    require(sha(args.trial.read_bytes()) == expected["trialSha256"], "Different trial ZIP")
                    require(sha(trial.read("Folio/app.jar")) == digest, "Different trial application")
                    shared = sorted(name for name in names if name.startswith("backend/") and
                                    "Folio/" + name[8:] in bundle)
                    require(shared == expected["shared"] and len(shared) == 13, "Trial assets")
                    for name in shared:
                        require(trial.read("Folio/" + name[8:]) == source.read(name), "Trial mismatch: " + name)
                    print("Verified trial, application and 13 shared files")
            prefix = "backend/src/main/resources/static/"
            assets = [key for key in names if key.startswith(prefix)]
            require(bool(assets), "Missing static assets")
            for key in assets:
                path = "BOOT-INF/classes/static/" + key[len(prefix):]
                require(sha(source.read(key)) == manifest.get(path), "Source asset differs: " + path)
            print("Verified", len(names), "source files in archive,", len(assets), "static assets matched JAR")
    print("PASS", digest)


if __name__ == "__main__":
    main()
