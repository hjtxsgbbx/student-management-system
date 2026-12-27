"""Offline checks for R29. Run with Python 3.12 without optimization."""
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

JAR = "bb7ae47cb43280e0ee86238da184101a8df402c298590b8c13a8d607b8bcc14e"
SOURCE = "0d8b8439d15720400e863f7c1e813950ed30163b"
MANIFEST = "e9d9585cdacf13dc2a84d434a3c49a037e88db104cc0f624688a10a77bc4fadb"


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
    assert meta["sourceFiles"] == merge["files"] == git["standaloneFiles"] == 399
    assert merge["sourceSHA256"] == meta["sourceZipSha256"] and merge["different"] == []
    assert all(merge[k] is True for k in ("clean", "staticChecks", "fsckConnectivity"))
    assert len(set(merge["onlyLineEndings"])) == len(merge["onlyLineEndings"]) == 399 - merge["byteIdentical"]
    assert merge["commits"] == 103 and git["gitPrerequisites"] == [] and git["fsck"] == "passed"
    assert git["equalSourceBytes"] is True and git["usesAlternateObjectStore"] is False
    changes = get("changes.json")
    assert meta["comparedEntries"] == sum(meta["entriesByType"].values()) == 569
    assert len(changes["files"]) == 20 and len(changes["entries"]) == 19
    lines = (HERE / "contents.sha256").read_text("utf8").splitlines()
    content = {name: h for h, name in (line.split("  ", 1) for line in lines)}
    prior = {name: h for h, name in (line.split("  ", 1) for line in
             (HERE.parent / "第二十八轮/contents.sha256").read_text("utf8").splitlines())}
    assert len(lines) == len(content) == 569 and len(prior) == 566
    assert sorted(n for n in set(content) | set(prior) if prior.get(n) != content.get(n)) == changes["entries"]
    assert set(prior) < set(content)
    files = {"index.html", "academic.css", "academic.js"}
    sources = {
        "backend/sql/01-schema.sql",
        "backend/src/main/java/com/example/sms/campus/OfficeQueries.java",
        "backend/src/main/java/com/example/sms/schedule/AcademicController.java",
        "backend/src/main/java/com/example/sms/schedule/AcademicRequests.java",
        "backend/src/main/java/com/example/sms/schedule/TimetableService.java",
        "backend/src/main/resources/db/h2/schema.sql",
        "backend/src/main/resources/db/migration/V13__schedule_log_refs.sql",
        "backend/src/main/resources/static/academic.css",
        "backend/src/main/resources/static/academic.js",
        "backend/src/main/resources/static/index.html",
        "backend/src/test/java/com/example/sms/schedule/AcademicWorkflowTest.java",
        "backend/src/test/java/com/example/sms/schedule/ScheduleApiTest.java",
        "backend/tools/README.md",
        "backend/tools/check_docs.py",
        "backend/tools/schedule_ui_test.py",
        "backend/tools/verify_compose.py",
        "backend/tools/verify_local_reliability.py",
        "backend/tools/verify_local_reliability_test.py",
        "backend/tools/verify_mysql.py",
        "backend/tools/verify_upgrade.py",
    }
    entries = {
        "BOOT-INF/classes/com/example/sms/campus/OfficeQueries.class",
        "BOOT-INF/classes/com/example/sms/schedule/AcademicController.class",
        "BOOT-INF/classes/com/example/sms/schedule/AcademicRequests$Application.class",
        "BOOT-INF/classes/com/example/sms/schedule/AcademicRequests$ApprovalQuery.class",
        "BOOT-INF/classes/com/example/sms/schedule/AcademicRequests$Decision.class",
        "BOOT-INF/classes/com/example/sms/schedule/AcademicRequests$Lesson.class",
        "BOOT-INF/classes/com/example/sms/schedule/AcademicRequests$Pending.class",
        "BOOT-INF/classes/com/example/sms/schedule/AcademicRequests$Proposal.class",
        "BOOT-INF/classes/com/example/sms/schedule/AcademicRequests$RetrySource.class",
        "BOOT-INF/classes/com/example/sms/schedule/AcademicRequests$SwitchProposal.class",
        "BOOT-INF/classes/com/example/sms/schedule/AcademicRequests$Target.class",
        "BOOT-INF/classes/com/example/sms/schedule/AcademicRequests$Weekly.class",
        "BOOT-INF/classes/com/example/sms/schedule/AcademicRequests.class",
        "BOOT-INF/classes/com/example/sms/schedule/TimetableService.class",
        "BOOT-INF/classes/db/h2/schema.sql",
        "BOOT-INF/classes/db/migration/V13__schedule_log_refs.sql",
        "BOOT-INF/classes/static/academic.css",
        "BOOT-INF/classes/static/academic.js",
        "BOOT-INF/classes/static/index.html",
    }
    assert set(changes["entries"]) == entries
    assert set(changes["files"]) == sources
    assert get("merge.json")["docs"] == "ed32432acbb397965f397726868c5c41c82be86e"
    for name in files:
        entry = "BOOT-INF/classes/static/" + name
        file = "backend/src/main/resources/static/" + name
        assert changes["files"][file] == {"before": prior[entry], "after": content[entry]}
    print("PASS 399 sources, 20 changed sources, 19 changed JAR entries, 103-commit local rehearsal")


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
        assert len(src.namelist()) == len(set(src.namelist())) == 399
        assert src.testzip() is None and demo.testzip() is None
        common = sorted(n for n in src.namelist() if n.startswith("backend/") and "Folio/" + n[8:] in demo.namelist())
        assert common == get("trial.json")["shared"] and len(common) == 13
        for name in common:
            assert src.read(name) == demo.read("Folio/" + name[8:])
        for name, item in get("changes.json")["files"].items():
            assert sha256(src.read(name)).hexdigest() == item["after"] != item["before"]
        sql = get("sql.json")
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
                previous = read(HERE.parent / "第二十八轮/changes.json")["files"][path]
                assert expected == previous["before"] and previous["after"] == change["before"]
                expected = change["after"]
            assert sha256(src.read(path)).hexdigest() == expected
        fixture = sha256(src.read("backend/src/test/resources/verification/teaching-fixture.sql")).hexdigest()
        assert get("classroom/record/evidence.json")["fixture"] == fixture
        app = demo.read("Folio/app.jar")
        assert sha256(app).hexdigest() == JAR
        lines = (HERE / "contents.sha256").read_text("utf8").splitlines()
        manifest = {name: h for h, name in (line.split("  ", 1) for line in lines)}
        assert len(lines) == len(manifest) == 569
        with ZipFile(BytesIO(app)) as jar:
            entries = [p for p in jar.namelist() if not p.endswith("/")]
            assert len(entries) == 569 and {n: sha256(jar.read(n)).hexdigest() for n in entries} == manifest
        prefix = "backend/src/main/resources/"
        assets = [n for n in src.namelist() if n.startswith(prefix + "static/")]
        assert len(assets) == 79
        assets.extend(["backend/src/main/resources/db/migration/V12__schedule_log_details.sql",
                       "backend/src/main/resources/db/migration/V13__schedule_log_refs.sql",
                       "backend/src/main/resources/db/h2/schema.sql"])
        for name in assets:
            assert sha256(src.read(name)).hexdigest() == manifest["BOOT-INF/classes/" + name[len(prefix):]]
    print("PASS 3 artifacts, 399 source files, 13 shared files, 79 resources, 569 JAR entries")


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
    assert get("approval/before/evidence.json")["jar"] == read(HERE.parent / "第二十八轮/rebuild.json")["jarSha256"]
    assert get("approval/after/evidence.json")["jar"] == JAR
    assert get("mysql/result.json")["jarSha256"] == JAR
    run(HERE / "approval/verify.py")
    assert get("classroom/record/evidence.json")["jar"] == get("conflict/observed.json")["jar"] == JAR
    run(HERE / "classroom/verify.py")
    run(HERE / "conflict/verify.py")
    run(HERE / "query/verify.py")
    run(HERE / "verify_samples.py")
    run(HERE / "negative.py")
    assert get("mysql/pages.json")["jar"] == JAR
    run(HERE / "mysql/pages.py")
    run(HERE / "mysql/verify.py")
    run(HERE / "mysql/negatives.py")
    run(HERE / "recovery/verify.py", "--jar-sha256", JAR)
    run(HERE.parent / "第二十八轮/verify_round.py")
    print("PASS R29 cross-page approval results, paired history reads, MySQL role checks, recovery and earlier evidence")
