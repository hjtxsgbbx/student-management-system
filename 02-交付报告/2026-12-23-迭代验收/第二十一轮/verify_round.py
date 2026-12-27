"""Verify extracted R21 evidence offline. Replays the earlier checks without running the app."""
from collections import Counter
from hashlib import file_digest, sha256
from pathlib import Path
from zipfile import ZipFile
import argparse
import io
import subprocess
import sys

HERE = Path(__file__).resolve().parent
PREVIOUS_APP = HERE.parent / "第十九轮"
sys.path.insert(0, str(PREVIOUS_APP))
from strict_build import read

JAR = "75e65befe0f61a143cf919c2ff8f826281807d01d11e61069ed3b98db3b929db"
SOURCE = "31487cb3824c877f89e5f68aaa4ac3247df14922"
INVENTORY = "b1b2af411b94e8570315ed8075775dbf842231c5c21133103223866d508f6c1a"


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def get(name):
    return read(HERE / name)


def inventory():
    manifest = HERE / "records.sha256"
    if digest(manifest) != INVENTORY:
        raise ValueError("Inventory differs")
    listed = set()
    for line in manifest.read_text("utf8").splitlines():
        expected, name = line.split("  ", 1)
        if name in listed or digest(HERE / name) != expected:
            raise ValueError("Record differs: " + name)
        listed.add(name)
    print("Verified", len(listed), "frozen records", flush=True)


def entries(archive):
    names = [item.filename for item in archive.infolist() if not item.is_dir()]
    assert len(names) == len(set(names))
    return set(names)


def build():
    meta, git, bundle = (get(n) for n in ("rebuild.json", "merge.json", "bundle-verified.json"))
    assert meta["sourceFileBytesMatchWorktree"] is True and meta["differences"] == []
    assert meta["jarSha256"] == meta["rebuildSha256"] == JAR
    assert meta["commit"] == git["source"] == bundle["sourceCommit"] == SOURCE
    assert meta["sourceZipSha256"] == git["sourceSHA256"]
    assert all(git[key] is True for key in ("clean", "staticChecks", "fsckConnectivity"))
    assert git["different"] == [] and git["commits"] == 74
    assert len(set(git["onlyLineEndings"])) == len(git["onlyLineEndings"]) == 125
    assert git["byteIdentical"] + 125 == git["files"] == meta["sourceFiles"] == 397
    assert bundle["equalSourceBytes"] is True and bundle["usesAlternateObjectStore"] is False
    assert bundle["standaloneFiles"] == 397 and bundle["fsck"] == "passed"
    assert bundle["gitPrerequisites"] == [] and bundle["entryCount"] == 399
    assert sum(meta["entriesByType"].values()) == meta["comparedEntries"] == 564

    def hashes(folder):
        lines = (folder / "contents.sha256").read_text("utf8").splitlines()
        result = {name: value for value, name in (line.split("  ", 1) for line in lines)}
        assert len(result) == len(lines) == 564
        return result

    app, old = hashes(HERE), hashes(PREVIOUS_APP)
    assert app.keys() == old.keys()
    changes = sorted(name for name in app if app[name] != old[name])
    assert changes == get("changes.json")["entries"] == [
        "BOOT-INF/classes/static/academic.js", "BOOT-INF/classes/static/index.html"]
    print("PASS rebuild and handoff records, 2 changed resources in 564 entries")
    return app


def verify_files(folder, manifest):
    source = folder / "Folio-source.zip"
    trial = folder / "Folio-trial.zip"
    bundle = folder / "Folio-standalone.bundle"
    trial_record = get("trial.json")
    for path, wanted in [(source, get("rebuild.json")["sourceZipSha256"]),
                         (trial, trial_record["trialSha256"]),
                         (bundle, get("bundle-verified.json")["sha256"])]:
        if digest(path) != wanted:
            raise ValueError("Different artifact: " + path.name)
    with ZipFile(source) as src, ZipFile(trial) as demo:
        names, included = entries(src), entries(demo)
        assert src.comment.decode("ascii") == SOURCE and len(names) == 397
        assert src.testzip() is None and demo.testzip() is None
        shared = sorted(n for n in names if n.startswith("backend/") and "Folio/" + n[8:] in included)
        assert shared == trial_record["shared"] and len(shared) == 13
        for name in shared:
            assert src.read(name) == demo.read("Folio/" + name[8:])
        for name, item in get("changes.json")["files"].items():
            assert sha256(src.read(name)).hexdigest() == item["after"] != item["before"]
        for name, item in get("tools.json")["modules"].items():
            assert sha256(src.read("backend/" + name)).hexdigest() == item["source"]
        for suite, item in get("runtimes.json")["suites"].items():
            assert sha256(src.read("backend/tools/" + suite + ".py")).hexdigest() == item["source"]
        prefix = "backend/src/main/resources/"
        static = [n for n in names if n.startswith(prefix + "static/")]
        assert len(static) == 79
        for name in static:
            assert sha256(src.read(name)).hexdigest() == manifest["BOOT-INF/classes/" + name[len(prefix):]]
        app = demo.read("Folio/app.jar")
        assert sha256(app).hexdigest() == JAR
        with ZipFile(io.BytesIO(app)) as jar:
            assert {n: sha256(jar.read(n)).hexdigest() for n in entries(jar)} == manifest
    print("PASS 3 software artifacts, 397 source files, 13 shared files, 79 assets and 564 JAR entries")


def field_and_schedule():
    probe = get("trial/result.json")
    assert probe["syntheticOnly"] is True and probe["actualHumanFirstAttempts"] == 0
    assert probe["zipSha256"]["r21"] == get("rebuild.json")["sourceZipSha256"]
    cases = probe["cases"]
    for name in ("duplicateHelp", "missingDigests"):
        assert cases[name]["r20"]["pairs"] == ["X", "Y"]
        assert cases[name]["r21"]["exit"] == 1 and cases[name]["r21"]["stdoutEmpty"] is True
    assert cases["help"]["r21"]["pairs"] == ["Y"] and cases["normal"]["r21"]["pairs"] == ["X", "Y"]
    review = get("drill/review.json")
    assert review["study"] == get("drill/study.json")
    assert review["study"]["mode"] == "drill" and review["study"]["jarSha256"] == JAR
    assert review["reviewToolMatchesOriginal"] is True
    assert review["reviewToolSha256"] == probe["weeklyTrialSha256"]["r21"] == review["study"]["toolSha256"]
    assert review["manualMinusWeeklySeconds"] == review["legacyManualMinusWeeklySeconds"] == {}
    assert len(review["attempts"]) == 4
    for attempt in review["attempts"]:
        assert attempt["eligible"] is False and attempt["first"] is False
        assert all(attempt[k] is True for k in ("proposedCorrect", "originalIntact", "savedCorrect"))
    script = get("changes.json")["files"]["backend/src/main/resources/static/academic.js"]["after"]
    node = get("forward_test.json")
    assert node["sha256"] == script and len(set(node["passed"])) == 33 and node["failed"] == []
    assert node["boundary"] == {"valid": 9075, "noRoomToDelay": 120}
    for name in ("chromium", "edge"):
        data = get(name + ".json")
        assert data["sha256"] == script and data["doubleSubmitWrites"] == 1
        for key in ("simulatedApi", "stale", "partial", "policy", "manualBack", "editBack", "cancel", "expired", "uncertain"):
            assert data[key] is True
    solutions = get("solver/results.json")["cases"]
    assert len(solutions) == 2
    for row, name, count in zip(solutions, ("common", "paired"), (2375, 5), strict=True):
        assert row["file"] == name + "-forward.json" and row["sha256"] == digest(HERE / "comparison" / row["file"])
        assert row["remainingCounts"][0] == count and row["remainingCounts"][-1] == 1
        assert row["app"]["matchedCells"] == 100 and row["app"]["previewSubmitReadbacksMatch"] is True
        assert row["highs"]["score"] == row["app"]["score"] == [3, 360, 750, 3]
        assert row["highs"]["status"] == "OPTIMAL" and len(row["highs"]["stages"]) == 4
        for stage in row["highs"]["stages"]:
            assert stage["gap"] == 0 and stage["value"] == stage["dualBound"]
    print("PASS 2 independent solutions, 2 focus replays, 4 drills and 0 real trials")


def tests():
    routes = (HERE / "routes.md").read_text("utf8")
    rows = [[field.strip() for field in line.split("|")[1:5]]
            for line in routes.splitlines() if line.startswith("| ") and " | /api/" in line]
    assert JAR in routes and len(rows) == len({(m, p) for m, p, _, _ in rows}) == 104
    assert all(code.startswith("2") for _, _, _, code in rows)
    unit = get("tools.json")
    assert unit["jar"] == JAR and unit["failures"] == unit["skipped"] == []
    tools = unit["modules"]
    ids = [(file, label) for file in tools for label in tools[file]["cases"]]
    assert len(tools) == 11 and len(ids) == len(set(ids)) == unit["passed"] == 259
    assert len(tools["tools/weekly_trial_test.py"]["cases"]) == 73
    preflight = get("confirmed/preflight.json")
    assert preflight["ready"] is True and preflight["jar"] == JAR and preflight["files"] == 397
    print("PASS 104 API combinations, 259 tool checks including 73 T32 cases")


def browser_checks():
    runtimes = get("runtimes.json")["suites"]
    assert runtimes == read(PREVIOUS_APP / "runtimes.json")["suites"] and len(runtimes) == 23
    totals, failures = Counter(), {}

    def inspect(name, root):
        record = get(f"confirmed/{root}/{name}.json")
        rows = {row["case"]: row["state"] for row in record["cases"]}
        assert record["sha256"] == JAR and record["suite"] == name
        assert record["requestedChannel"] == "chromium" and record["isolatedBrowserPath"] is True
        assert record["playwright"] == "1.58.0" and record["pytest"] == "8.3.4"
        assert rows.keys() == runtimes[name]["tests"].keys() and len(rows) == len(record["cases"])
        assert set(rows.values()) <= {"error", "failure", "passed", "skipped"}
        assert type(record["returnCode"]) is int and type(record["complete"]) is bool
        assert record["complete"] == (record["returnCode"] == 0) == (set(rows.values()) == {"passed"})
        return rows

    for name in runtimes:
        for case, state in inspect(name, "browser").items():
            runtime = runtimes[name]["tests"][case]["runtime"]
            totals[runtime, state] += 1
            if state != "passed":
                failures.setdefault(name, {})[case] = state
    summary = get("confirmed/summary.json")
    assert summary["sha256"] == JAR and summary["failures"] == failures
    assert set(failures) == {p.stem for p in (HERE / "confirmed/recheck").glob("*.json")}
    assert totals["browser fixture", "passed"] == summary["browserPassed"]
    assert totals["node", "passed"] == summary["nodePassed"] == 3
    assert sum(totals.values()) == summary["cases"] == 398
    for name in failures:
        assert set(inspect(name, "recheck").values()) == {"passed"}
    assert sorted(failures) == summary["successfulSeparateRechecks"]
    assert summary["passed"] == sum(n for (_, state), n in totals.items() if state == "passed")
    print("PASS recorded results", dict(totals), "successful separate replays", sorted(failures))


def run(script, *args):
    subprocess.run([sys.executable, "-B", "-X", "utf8", script.name, *args], cwd=script.parent, check=True)


def main():
    if not __debug__:
        raise SystemExit("Use Python without -O")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--distribution", type=Path, help="Folder holding the trial and source ZIPs and standalone bundle")
    args = parser.parse_args()
    inventory()
    manifest = build()
    if args.distribution:
        verify_files(args.distribution.resolve(strict=True), manifest)
    else:
        print("No distribution supplied. Checking recorded evidence only.")
    field_and_schedule()
    tests()
    browser_checks()
    run(HERE / "java_check.py")
    run(HERE / "classify.py")
    run(HERE / "comparison/verify.py")
    run(HERE / "mysql/run.py", "--verify", "result.json")
    run(HERE.parent / "第二十轮/verify_round.py")
    print("PASS R21 delivery controls, scheduling, study review and earlier evidence")


if __name__ == "__main__":
    main()
