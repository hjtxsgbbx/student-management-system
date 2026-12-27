"""Offline checks for R27. Run with Python 3.12 without optimization."""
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

JAR = "da6b16a6d3211c572801bb798a9dc6a82df7f4e2805c3a1d1aed53e8c8430380"
SOURCE = "fbf56c5a27ba8742f99f64de22dd0c478ad38763"
MANIFEST = "048b303ea8cfda54f0ddc31f577439a92946ca7cb679d34b434cfdbc7836d7b9"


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
    assert merge["commits"] == 95 and git["gitPrerequisites"] == [] and git["fsck"] == "passed"
    assert git["equalSourceBytes"] is True and git["usesAlternateObjectStore"] is False
    changes = get("changes.json")
    assert meta["comparedEntries"] == sum(meta["entriesByType"].values()) == 566
    assert len(changes["files"]) == 7 and len(changes["entries"]) == 7
    lines = (HERE / "contents.sha256").read_text("utf8").splitlines()
    content = {name: h for h, name in (line.split("  ", 1) for line in lines)}
    prior = {name: h for h, name in (line.split("  ", 1) for line in
             (HERE.parent / "第二十六轮/contents.sha256").read_text("utf8").splitlines())}
    assert len(lines) == len(content) == 566 and len(prior) == 566
    assert sorted(n for n in set(content) | set(prior) if prior.get(n) != content.get(n)) == changes["entries"]
    assert content.keys() == prior.keys()
    files = {"index.html", "chapters.css", "academic.css", "schedule.css", "academic.js", "schedule.js", "staff.css"}
    assert set(changes["entries"]) == {"BOOT-INF/classes/static/" + n for n in files}
    assert set(changes["files"]) == {"backend/src/main/resources/static/" + n for n in files}
    for name in files:
        entry = "BOOT-INF/classes/static/" + name
        file = "backend/src/main/resources/static/" + name
        assert changes["files"][file] == {"before": prior[entry], "after": content[entry]}
    print("PASS 398 sources, 7 changed static files, 95-commit local rehearsal")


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
        sql = get("query/raw.json")["scriptSha256"]
        assert set(sql) == {"01-schema.sql", "02-data.sql", "03-indexes-mysql.sql"}
        for name, key in sql.items():
            assert sha256(src.read("backend/sql/" + name)).hexdigest() == key
        for name, key in get("recovery/evidence.json")["tools"].items():
            assert sha256(src.read("backend/tools/" + name)).hexdigest() == key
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


def handoff():
    checked = get("T95-check.json")
    team = HERE.parents[1] / "团队协作"
    assert digest(team / "第12组交接表-T95增补.xlsx") == checked["outputSha256"]
    assert digest(team / "第12组交接表.xlsx") == checked["originalSha256"]
    assert checked["historyMapped"] == 10 and len(checked["linkTargets"]) == 30
    assert checked["round27"]["jar"] == JAR and checked["round27"]["source"] == SOURCE
    assert checked["round27"]["humanAttempts"] == 0
    assert checked["tests"][0]["observed"] == {"H8": 0, "I8": "待复核", "I23": "待核实"}
    print("PASS T95 workbook hashes and original ten-row mapping. Human review pending.")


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
    handoff()
    run(HERE / "approval/verify.py")
    run(HERE / "approval/reconcile.py")
    assert get("approval/report/evidence.json")["jar"] == JAR
    assert get("query/raw.json")["jarSha256"] == JAR
    assert get("mysql/result.json")["jarSha256"] == JAR
    run(HERE / "query/verify.py")
    run(HERE / "verify_samples.py")
    run(HERE / "negative.py")
    run(HERE / "mysql/verify.py")
    run(HERE / "mysql/negatives.py")
    run(HERE / "recovery/verify.py", "--jar-sha256", JAR)
    run(HERE.parent / "第二十六轮/verify_round.py")
    print("PASS R27 direct dates, matching approvals, handoff, MySQL plans, recovery and earlier evidence")
