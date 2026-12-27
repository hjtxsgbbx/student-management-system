"""Offline checks for R31. Run with Python 3.12 without optimization."""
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

JAR = "004d17db43d10a3858f27690aecb129d30dbdccec4676d33d0602ccccec6f0aa"
SOURCE = "76c3fcb66defb764df7d398ee3cfa785e5ae23d5"
MANIFEST = "a1fc632cd86c348c9b9573a76b76c44694a7155c7351c60dc753cdd8cc93f092"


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
    assert merge["commits"] == 113 and git["gitPrerequisites"] == [] and git["fsck"] == "passed"
    assert git["equalSourceBytes"] is True and git["usesAlternateObjectStore"] is False
    changes = get("changes.json")
    assert meta["comparedEntries"] == sum(meta["entriesByType"].values()) == 569
    assert len(changes["files"]) == 8 and len(changes["entries"]) == 5
    lines = (HERE / "contents.sha256").read_text("utf8").splitlines()
    content = {name: h for h, name in (line.split("  ", 1) for line in lines)}
    prior = {name: h for h, name in (line.split("  ", 1) for line in
             (HERE.parent / "第三十轮/contents.sha256").read_text("utf8").splitlines())}
    assert len(lines) == len(content) == 569 and len(prior) == 569
    assert sorted(n for n in set(content) | set(prior) if prior.get(n) != content.get(n)) == changes["entries"]
    assert set(prior) == set(content)
    files = {"index.html", "academic.js", "score-editor.js", "teaching-polish.css"}
    sources = {
        "backend/src/main/java/com/example/sms/workspace/ScoresheetService.java",
        "backend/src/main/resources/static/academic.js",
        "backend/src/main/resources/static/index.html",
        "backend/src/main/resources/static/score-editor.js",
        "backend/src/main/resources/static/teaching-polish.css",
        "backend/src/test/java/com/example/sms/workspace/WorkspaceApiTest.java",
        "backend/tools/schedule_ui_test.py",
        "backend/tools/score_editor_ui_test.py",
    }
    entries = {
        "BOOT-INF/classes/com/example/sms/workspace/ScoresheetService.class",
        "BOOT-INF/classes/static/academic.js",
        "BOOT-INF/classes/static/index.html",
        "BOOT-INF/classes/static/score-editor.js",
        "BOOT-INF/classes/static/teaching-polish.css",
    }
    assert set(changes["entries"]) == entries
    assert set(changes["files"]) == sources
    assert get("merge.json")["docs"] == "2b418982b5a546eb9ae3c1b7709872220fd12257"
    for name in files:
        entry = "BOOT-INF/classes/static/" + name
        file = "backend/src/main/resources/static/" + name
        assert changes["files"][file] == {"before": prior[entry], "after": content[entry]}
    print("PASS 399 sources, 8 changed sources, 5 changed JAR entries, 113-commit local rehearsal")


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
            for directory in (HERE.parent / "第二十八轮", HERE.parent / "第二十九轮", HERE.parent / "第三十轮", HERE):
                changes = read(directory / "changes.json")["files"]
                if path in changes:
                    assert changes[path]["before"] == expected
                    expected = changes[path]["after"]
            assert sha256(src.read(path)).hexdigest() == expected
        fixture = sha256(src.read("backend/src/test/resources/verification/teaching-fixture.sql")).hexdigest()
        for label in ("approval/after/evidence", "conflict/w320/observed", "conflict/w1280/observed",
                      "classroom/record/evidence"):
            assert get(label + ".json")["fixture"] == fixture, label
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


def handoff():
    result = get("handoff.json")
    assert result["source"] == SOURCE
    assert result["page"] == digest(HERE / "T95交接核验.html")
    assert result["script"] == digest(HERE / "handoff_test.py")
    assert result["files"] == {
        "Folio-source.zip": get("rebuild.json")["sourceZipSha256"],
        "Folio-trial.zip": get("trial.json")["trialSha256"],
        "Folio-standalone.bundle": get("bundle-verified.json")["sha256"],
    }
    assert result["cases"] == [
        dict(width=width, correctFiles=3, failedFiles=1, rejectedFields=9,
             userinfoBlocked=True, downloads=3, longHoursRestored=True, staleVersionRejected=True,
             recheckOnImport=True, httpRequests=0, pageErrors=0) for width in (320, 1280)
    ]
    attempt = get("initial/revised-attempt.json")
    assert attempt["source"] == SOURCE and attempt["completed"] is False and attempt["jar"] is None
    assert attempt["bytesRequested"] == 1111456 and "test_server" in attempt["recoveryAttempt"]
    assert len(attempt["reports"]) == 32 and sum(len(r["cases"]) for r in attempt["reports"]) == 347
    print("PASS offline handoff file checks and preserved incomplete run")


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
    handoff()
    tests()
    run(HERE / "java_check.py")
    assert get("approval/before/evidence.json")["jar"] == read(HERE.parent / "第三十轮/rebuild.json")["jarSha256"]
    assert get("approval/after/evidence.json")["jar"] == JAR
    assert get("mysql/result.json")["jarSha256"] == JAR
    run(HERE / "approval/verify.py")
    for name in ("conflict/w320/observed", "conflict/w1280/observed", "classroom/record/evidence",
                 "classroom/q01", "scale/parallel"):
        assert get(name + ".json")["jar"] == JAR
    pilot = get("initial/rebuild.json")
    assert pilot["commit"] == "764ca83241ecd275a087cba0c1e00a8299abb691"
    assert pilot["jarSha256"] == pilot["rebuildSha256"] == "253731a8ac6cf426affe5ecf10bd4f2452863cd42c43b4751ecb1a370ace90da"
    assert get("initial/parallel.json")["jar"] == pilot["jarSha256"]
    initial_score = get("initial/score_editor_ui_test.json")
    assert initial_score["sha256"] == pilot["jarSha256"] and initial_score["complete"] is False
    assert initial_score["returnCode"] == 1
    assert [(r["case"], r["state"]) for r in initial_score["cases"] if r["state"] != "passed"] == [
        ("test_two_reviewers_preserve_unrelated_changes_and_block_stale_publication", "failure")]
    testlist = read(OLD / "runtimes.json")["suites"]
    for key, suite in testlist.items():
        record = get(f"initial/{key}.json")
        assert record["suite"] == key and record["sha256"] == pilot["jarSha256"]
        assert len(record["cases"]) == len(suite["tests"])
        assert {r["case"] for r in record["cases"]} == suite["tests"].keys()
        if key != "score_editor_ui_test":
            assert record["complete"] and all(r["state"] == "passed" for r in record["cases"])
    run(HERE / "refresh/verify.py")
    run(HERE / "conflict/verify.py")
    run(HERE / "identity/verify.py")
    run(HERE / "classroom/verify.py")
    run(HERE / "classroom/login_check.py")
    run(HERE / "scale/verify.py", "--initial")
    run(HERE / "scale/verify.py")
    run(HERE / "verify_samples.py")
    run(HERE / "negative.py")
    run(HERE / "mysql/verify.py")
    run(HERE / "mysql/negatives.py")
    run(HERE / "recovery/verify.py", "--jar-sha256", JAR)
    run(HERE.parent / "第三十轮/verify_round.py")
    print("PASS R31 student identity, request reuse, two-user load, classroom cases and earlier evidence")
