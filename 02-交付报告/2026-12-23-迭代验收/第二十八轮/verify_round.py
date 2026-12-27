"""Offline checks for R28. Run with Python 3.12 without optimization."""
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

JAR = "fcd59145340a2fb49fa2341d574610c1fd5172741839730b49e2ace48d4d5211"
SOURCE = "2ea8e36a44492071b4aee5babfc8e29f8c46bb4a"
MANIFEST = "d81d2808d59cc081de69ec64ebe3307099c9635242ff55ffb70a5fb91d2965d7"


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
    assert merge["commits"] == 99 and git["gitPrerequisites"] == [] and git["fsck"] == "passed"
    assert git["equalSourceBytes"] is True and git["usesAlternateObjectStore"] is False
    changes = get("changes.json")
    assert meta["comparedEntries"] == sum(meta["entriesByType"].values()) == 566
    assert len(changes["files"]) == 7 and len(changes["entries"]) == 6
    lines = (HERE / "contents.sha256").read_text("utf8").splitlines()
    content = {name: h for h, name in (line.split("  ", 1) for line in lines)}
    prior = {name: h for h, name in (line.split("  ", 1) for line in
             (HERE.parent / "第二十七轮/contents.sha256").read_text("utf8").splitlines())}
    assert len(lines) == len(content) == 566 and len(prior) == 566
    assert sorted(n for n in set(content) | set(prior) if prior.get(n) != content.get(n)) == changes["entries"]
    assert content.keys() == prior.keys()
    files = {"index.html", "academic.css", "academic.js"}
    classes = {"AcademicController", "AcademicRequests", "AcademicRequests$Proposal"}
    entries = {"BOOT-INF/classes/static/" + n for n in files}
    entries.update("BOOT-INF/classes/com/example/sms/schedule/" + n + ".class" for n in classes)
    sources = {"backend/src/main/resources/static/" + n for n in files}
    sources.update("backend/src/main/java/com/example/sms/schedule/" + n + ".java"
                   for n in ("AcademicController", "AcademicRequests"))
    sources.update(["backend/src/test/java/com/example/sms/schedule/ScheduleApiTest.java",
                    "backend/tools/schedule_ui_test.py"])
    assert set(changes["entries"]) == entries
    assert set(changes["files"]) == sources
    assert get("merge.json")["docs"] == "faffc59792fdea8dfa31636d5c863412b5bd2aad"
    for name in files:
        entry = "BOOT-INF/classes/static/" + name
        file = "backend/src/main/resources/static/" + name
        assert changes["files"][file] == {"before": prior[entry], "after": content[entry]}
    print("PASS 398 sources, 7 changed sources, 6 changed JAR entries, 99-commit local rehearsal")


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
        sql = read(HERE.parent / "第二十七轮/query/raw.json")["scriptSha256"]
        assert set(sql) == {"01-schema.sql", "02-data.sql", "03-indexes-mysql.sql"}
        for name, key in sql.items():
            assert sha256(src.read("backend/sql/" + name)).hexdigest() == key
        for name, key in get("recovery/evidence.json")["tools"].items():
            assert sha256(src.read("backend/tools/" + name)).hexdigest() == key
        for name, item in get("tools.json")["modules"].items():
            assert sha256(src.read("backend/" + name)).hexdigest() == item["source"]
        for name, item in read(OLD / "runtimes.json")["suites"].items():
            path = "backend/tools/" + name + ".py"
            expected = item["source"]
            if name == "schedule_ui_test":
                change = get("changes.json")["files"][path]
                assert expected == change["before"]
                expected = change["after"]
            assert sha256(src.read(path)).hexdigest() == expected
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
    assert get("approval/before/evidence.json")["jar"] == read(HERE.parent / "第二十七轮/rebuild.json")["jarSha256"]
    assert get("approval/after/evidence.json")["jar"] == get("solver/capture.json")["jarSha256"] == JAR
    assert get("mysql/result.json")["jarSha256"] == JAR
    run(HERE / "approval/verify.py")
    run(HERE / "solver/solve.py")
    run(HERE / "mysql/verify.py")
    run(HERE / "mysql/negatives.py")
    run(HERE / "recovery/verify.py", "--jar-sha256", JAR)
    run(HERE.parent / "第二十七轮/verify_round.py")
    print("PASS R28 approval dates, 4th objective, MySQL role checks, recovery and earlier evidence")
