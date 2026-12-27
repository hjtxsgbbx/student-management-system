"""Offline checks for R26. Run with Python 3.12 without optimization."""
import argparse
from hashlib import file_digest, sha256
from io import BytesIO
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
OLD = HERE.parent / "第二十一轮"
sys.path.insert(0, str(HERE.parent / "第十九轮"))
from strict_build import read

JAR = "ec838cb8ac6c55c6ef8c12494a0f2e4a9815df4f3c13c45ac082048012dfcb11"
SOURCE = "918c5c0b069590312fdb398b4a5e835975d2fe7e"
MANIFEST = "adf9c48ce962b80c89b4f54fe3e20c1da1479f2b40b7cb05bf8b02d799dff948"


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def get(name):
    return read(HERE / name)


def inventory():
    manifest = HERE / "records.sha256"
    assert digest(manifest) == MANIFEST, "Inventory differs"
    listed = set()
    for line in manifest.read_text("utf8").splitlines():
        expected, name = line.split("  ", 1)
        assert name not in listed and digest(HERE / name) == expected, name
        listed.add(name)
    print("PASS", len(listed), "frozen records", flush=True)


def build():
    meta, merge, git = (get(n) for n in ("rebuild.json", "merge.json", "bundle-verified.json"))
    assert meta["commit"] == git["sourceCommit"] == merge["source"] == SOURCE
    assert meta["jarSha256"] == meta["rebuildSha256"] == JAR
    assert meta["sourceFileBytesMatchWorktree"] is True and meta["differences"] == []
    assert meta["sourceFiles"] == merge["files"] == git["standaloneFiles"] == 398
    assert merge["sourceSHA256"] == meta["sourceZipSha256"] and merge["different"] == []
    assert all(merge[k] is True for k in ("clean", "staticChecks", "fsckConnectivity"))
    assert len(set(merge["onlyLineEndings"])) == len(merge["onlyLineEndings"]) == 398 - merge["byteIdentical"]
    assert merge["commits"] == 91 and git["gitPrerequisites"] == [] and git["fsck"] == "passed"
    assert git["equalSourceBytes"] is True and git["usesAlternateObjectStore"] is False
    changes = get("changes.json")
    assert meta["comparedEntries"] == sum(meta["entriesByType"].values()) == 566
    assert len(changes["files"]) == 5 and len(changes["entries"]) == 5
    lines = (HERE / "contents.sha256").read_text("utf8").splitlines()
    content = {name: h for h, name in (line.split("  ", 1) for line in lines)}
    prior = {name: h for h, name in (line.split("  ", 1) for line in
             (HERE.parent / "第二十五轮/contents.sha256").read_text("utf8").splitlines())}
    assert len(lines) == len(content) == 566 and len(prior) == 566
    assert sorted(n for n in set(content) | set(prior) if prior.get(n) != content.get(n)) == changes["entries"]
    assert content.keys() == prior.keys()
    files = {"index.html", "chapters.css", "academic.css", "schedule.css", "academic.js"}
    assert set(changes["entries"]) == {"BOOT-INF/classes/static/" + n for n in files}
    assert set(changes["files"]) == {"backend/src/main/resources/static/" + n for n in files}
    for name in files:
        entry = "BOOT-INF/classes/static/" + name
        file = "backend/src/main/resources/static/" + name
        assert changes["files"][file] == {"before": prior[entry], "after": content[entry]}
    print("PASS 398 sources, 5 changed static files, 91-commit local rehearsal")


def routes():
    routes = (HERE / "routes.md").read_text("utf8")
    records = [line.strip("|").split("|") for line in routes.splitlines() if " | /api/" in line]
    assert JAR in routes and "**104 / 104**" in routes
    assert len(records) == len({tuple(r[:2]) for r in records}) == 104
    assert all(len(r) == 5 and r[3].strip().startswith("2") for r in records)
    print("PASS 104 mapped HTTP routes for this JAR")


def packaged(folder):
    source, trial, git = (folder / name for name in
                          ("Folio-source.zip", "Folio-trial.zip", "Folio-standalone.bundle"))
    for file, wanted in [(source, get("rebuild.json")["sourceZipSha256"]),
                         (trial, get("trial.json")["trialSha256"]),
                         (git, get("bundle-verified.json")["sha256"])]:
        if digest(file) != wanted:
            raise ValueError("Different file " + file.name)
    with ZipFile(source) as src, ZipFile(trial) as demo:
        assert src.comment.decode("ascii") == SOURCE
        assert len(src.namelist()) == len(set(src.namelist())) == 398
        assert src.testzip() is None and demo.testzip() is None
        common = sorted(n for n in src.namelist() if n.startswith("backend/") and "Folio/" + n[8:] in demo.namelist())
        assert common == get("trial.json")["shared"] and len(common) == 13
        for name in common:
            assert src.read(name) == demo.read("Folio/" + name[8:])
        for name, item in get("changes.json")["files"].items():
            assert sha256(src.read(name)).hexdigest() == item["after"] != item["before"]
        for name, item in get("tools.json")["modules"].items():
            assert sha256(src.read("backend/" + name)).hexdigest() == item["source"]
        for name, item in read(OLD / "runtimes.json")["suites"].items():
            assert sha256(src.read("backend/tools/" + name + ".py")).hexdigest() == item["source"]
        app = demo.read("Folio/app.jar")
        assert sha256(app).hexdigest() == JAR
        lines = (HERE / "contents.sha256").read_text("utf8").splitlines()
        manifest = {name: h for h, name in (line.split("  ", 1) for line in lines)}
        assert len(lines) == len(manifest) == 566
        with ZipFile(BytesIO(app)) as jar:
            entries = [p for p in jar.namelist() if not p.endswith("/")]
            assert len(entries) == 566 and {n: sha256(jar.read(n)).hexdigest() for n in entries} == manifest
        prefix = "backend/src/main/resources/"
        assets = [n for n in src.namelist() if n.startswith(prefix + "static/")]
        assert len(assets) == 79
        assets.extend(["backend/src/main/resources/db/migration/V12__schedule_log_details.sql",
                       "backend/src/main/resources/db/h2/schema.sql"])
        for name in assets:
            assert sha256(src.read(name)).hexdigest() == manifest["BOOT-INF/classes/" + name[len(prefix):]]
    print("PASS 3 artifacts, 398 source files, 13 shared files, 79 resources, 566 JAR entries")


def tests():
    unit = get("tools.json")
    assert unit["jar"] == JAR and unit["failures"] == unit["skipped"] == []
    modules = unit["modules"]
    ids = [(file, label) for file in modules for label in modules[file]["cases"]]
    assert len(modules) == 11 and len(ids) == len(set(ids)) == unit["passed"] == 326
    assert len(modules["tools/weekly_trial_test.py"]["cases"]) == 140
    checks = read(OLD / "runtimes.json")["suites"]
    assert len(checks) == 23 and sum(len(v["tests"]) for v in checks.values()) == 398
    for name in checks:
        result = get(f"browser/full/{name}.json")
        assert result["sha256"] == JAR and result["suite"] == name
        assert result["requestedChannel"] == "chromium" and result["isolatedBrowserPath"] is True
        assert result["pytest"] == "8.3.4" and result["playwright"] == "1.58.0"
        assert result["complete"] is True and result["returnCode"] == 0
        items = result["cases"]
        assert len(items) == len(checks[name]["tests"])
        assert {r["case"] for r in items if r["state"] == "passed"} == checks[name]["tests"].keys()
    print("PASS 326 tool checks, 398 browser/Node layer cases")


def run(script, *args):
    subprocess.run([sys.executable, "-B", "-X", "utf8", script.name, *args], cwd=script.parent, check=True)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Use Python without -O")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--distribution", type=Path)
    args = parser.parse_args()
    inventory()
    build()
    if args.distribution:
        packaged(args.distribution.resolve(strict=True))
    else:
        print("Recorded evidence only. No distribution supplied.")
    routes()
    tests()
    run(HERE / "java_check.py")
    run(HERE / "keyboard/verify.py")
    run(HERE / "trace/verify_trace.py")
    assert get("trace/after/evidence.json")["jar"] == get("keyboard/after/evidence.json")["jar"] == JAR
    assert get("keyboard/before/evidence.json")["jar"] == read(HERE.parent / "第二十五轮/rebuild.json")["jarSha256"]
    run(HERE.parent / "第二十五轮/verify_round.py")
    print("PASS R26 keyboard-only approval, timetable and exam, visible week labels and earlier evidence")
