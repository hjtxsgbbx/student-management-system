"""Offline checks for R25. Run with Python 3.12 without optimization."""
import argparse
from hashlib import file_digest, sha256
from datetime import datetime
from io import BytesIO
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
OLD = HERE.parent / "第二十一轮"
sys.path.insert(0, str(HERE.parent / "第十九轮"))
from strict_build import read

JAR = "02c2fdb76424ca0b7870908eeb2b66041dfdc14588db207987b8b7bb0cb8612e"
SOURCE = "7209443d155b967fd8d277dcae1c48c91c142740"
MANIFEST = "1cc026d951516a662f899e3ca56ed74039977592d01c674ce6949166860f647f"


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
    assert merge["commits"] == 88 and git["gitPrerequisites"] == [] and git["fsck"] == "passed"
    assert git["equalSourceBytes"] is True and git["usesAlternateObjectStore"] is False
    changes = get("changes.json")
    assert meta["comparedEntries"] == sum(meta["entriesByType"].values()) == 566
    assert len(changes["files"]) == 7 and len(changes["entries"]) == 7
    lines = (HERE / "contents.sha256").read_text("utf8").splitlines()
    content = {name: h for h, name in (line.split("  ", 1) for line in lines)}
    prior = {name: h for h, name in (line.split("  ", 1) for line in
             (HERE.parent / "第二十四轮/contents.sha256").read_text("utf8").splitlines())}
    assert len(lines) == len(content) == 566 and len(prior) == 565
    assert sorted(n for n in set(content) | set(prior) if prior.get(n) != content.get(n)) == changes["entries"]
    assert set(content) - set(prior) == {"BOOT-INF/classes/com/example/sms/campus/OfficeQueries$Creation.class"}
    assert set(prior) <= set(content)
    print("PASS 398 sources, 7 changed JAR entries, 88-commit local rehearsal")


def clocks():
    data = get("mysql/result.json")
    proof = get("mysql/clock.json")
    assert data["jarSha256"] == proof["fixed"]["jar"] == JAR
    assert proof["pilot"]["jar"] == "3c7eeacdfbeacfe0e4fdc6a19b0957f41d74efe9bc1d49697cfefb64a5fd3e9f"
    assert datetime.fromisoformat(proof["pilot"]["end"]) < datetime.fromisoformat(proof["fixed"]["start"])
    expected = []
    for sample in data["cases"]:
        previous = sample["before"]["db"]["audit"]
        event, = [x for x in sample["after"]["db"]["audit"] if x not in previous]
        hits = [entry["rows"][0] for entry in sample["exact"].values() if entry["rows"]]
        assert hits and all(row["requestId"] == event[0] and row["createdAt"] == hits[0]["createdAt"] for row in hits)
        expected.append(dict(first=sample["days"][0], event=event[0], sql=event[-1],
                             response=hits[0]["createdAt"], hits=len(hits)))
    assert expected == proof["fixed"]["records"]
    assert sum(len(sample["exact"]) for sample in data["cases"]) == 30
    assert sum(event["hits"] for event in expected) == 12
    for group, difference in [("pilot", 28800), ("fixed", 0)]:
        rows = proof[group]["records"]
        assert len({r["event"] for r in rows}) == len(rows) == 4
        assert [(r["first"], r["hits"]) for r in rows] == [(r["first"], r["hits"]) for r in expected]
        for row in rows:
            sql = datetime.fromisoformat(row["sql"])
            value = datetime.fromisoformat(row["response"])
            assert value.utcoffset().total_seconds() == 28800
            assert (value.replace(tzinfo=None) - sql).total_seconds() == difference
    print("PASS MySQL 30 exact lookups and four original vs corrected wall clocks")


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
        for name, value in get("recovery/evidence.json")["tools"].items():
            assert sha256(src.read("backend/tools/" + name)).hexdigest() == value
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
    clocks()
    routes()
    tests()
    run(HERE / "java_check.py")
    run(HERE / "recovery/verify.py", "--jar-sha256", JAR)
    for script in ("mysql/verify.py", "mysql/negatives.py", "trace/verify_trace.py"):
        run(HERE / script)
    assert get("trace/after/evidence.json")["jar"] == JAR
    assert get("trace/before/evidence.json")["jar"] == read(HERE.parent / "第二十四轮/rebuild.json")["jarSha256"]
    run(HERE.parent / "第二十四轮/verify_round.py")
    print("PASS R25 exact creation lookup, local clock, role boundaries, replay and earlier evidence")
