"""Offline checks for R22. Run with Python 3.12 without optimization."""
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

JAR = "75e65befe0f61a143cf919c2ff8f826281807d01d11e61069ed3b98db3b929db"
SOURCE = "005e4ae2e738cb69146cdea833bc842bf7c4b738"
MANIFEST = "26042dd2228aa8c11ef45118ac6ed74329363a718d6ae326ef84a6cbcef5d3e1"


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
    assert meta["jarSha256"] == meta["rebuildSha256"] == read(OLD / "rebuild.json")["jarSha256"] == JAR
    assert meta["sourceFileBytesMatchWorktree"] is True and meta["differences"] == []
    assert meta["sourceFiles"] == merge["files"] == git["standaloneFiles"] == 397
    assert merge["sourceSHA256"] == meta["sourceZipSha256"] and merge["different"] == []
    assert all(merge[k] is True for k in ("clean", "staticChecks", "fsckConnectivity"))
    assert len(set(merge["onlyLineEndings"])) == len(merge["onlyLineEndings"]) == 397 - merge["byteIdentical"]
    assert merge["commits"] == 79 and git["gitPrerequisites"] == [] and git["fsck"] == "passed"
    assert git["equalSourceBytes"] is True and git["usesAlternateObjectStore"] is False
    changes = get("changes.json")
    assert changes["entries"] == [] and set(changes["files"]) == {
        "backend/tools/weekly_trial" + s for s in (".py", ".md", "_test.py")}
    transport = get("transport.json")
    assert transport["lineEndingsOnly"] == 686 and transport["oldFiles"] == 3206
    assert transport["archiveMismatches"] == 0 and transport["verifiedFromGit"] is True
    print("PASS rebuild, isolated handoff and record transport")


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
        assert len(src.namelist()) == len(set(src.namelist())) == 397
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
        lines = (OLD / "contents.sha256").read_text("utf8").splitlines()
        manifest = {name: h for h, name in (line.split("  ", 1) for line in lines)}
        assert len(lines) == len(manifest) == 564
        with ZipFile(BytesIO(app)) as jar:
            entries = [p for p in jar.namelist() if not p.endswith("/")]
            assert len(entries) == 564 and {n: sha256(jar.read(n)).hexdigest() for n in entries} == manifest
        prefix = "backend/src/main/resources/"
        assets = [n for n in src.namelist() if n.startswith(prefix + "static/")]
        assert len(assets) == 79
        for name in assets:
            assert sha256(src.read(name)).hexdigest() == manifest["BOOT-INF/classes/" + name[len(prefix):]]
    print("PASS 3 artifacts, 397 source files, 13 shared files, 79 resources, 564 JAR entries")


def trials():
    probe = get("trial/result.json")
    assert probe["syntheticOnly"] is True and probe["recordsUnchanged"] is True
    assert probe["actualHumanFirstAttempts"] == 0
    assert probe["zipSha256"] == {"r21": read(OLD / "rebuild.json")["sourceZipSha256"],
                                  "r22": get("rebuild.json")["sourceZipSha256"]}
    assert probe["drillSha256"] == [digest(OLD / "drill" / f"{i:03}.jsonl") for i in range(1, 5)]
    cases = probe["cases"]
    assert len(cases) == 17
    for name in ("nullId", "blankId", "emptyId", "malformedId", "reusedId", "oldBoolVersion",
                 "oldBoolPending", "oldBoolVersionNumericRoll", "newNumericFlag", "missingFlag"):
        assert cases[name]["r21"]["pairs"] == ["X", "Y"]
        assert cases[name]["r22"]["exit"] == 1 and cases[name]["r22"]["stdoutEmpty"] is True
    for version in ("r21", "r22"):
        assert cases["duplicateId"][version]["exit"] == 1
        for key, expected in [("help", ["Y"]), ("lostOld", ["Y"]), ("drill", []),
                              ("normal", ["X", "Y"]), ("sevenFields", ["X", "Y"])]:
            assert cases[key][version]["pairs"] == expected
    roll = cases["newRollTaken"]
    assert roll["r21"]["pairs"] == ["X", "Y"] and roll["r22"]["pairs"] == ["Y"]
    assert roll["r22"]["firstSavedCorrect"] is False
    review = get("drill/review.json")
    assert review["study"] == get("drill/study.json") and review["study"]["mode"] == "drill"
    assert review["study"]["jarSha256"] == JAR and review["reviewToolMatchesOriginal"] is True
    assert review["reviewToolSha256"] == probe["weeklyTrialSha256"]["r22"] == review["study"]["toolSha256"]
    assert review["manualMinusWeeklySeconds"] == review["legacyManualMinusWeeklySeconds"] == {}
    assert len(review["attempts"]) == 4
    for attempt in review["attempts"]:
        assert attempt["eligible"] is False and attempt["first"] is False
        assert all(attempt[k] is True for k in ("proposedCorrect", "originalIntact", "savedCorrect"))
    print("PASS 17 pairs of synthetic CLI runs, 4 drills, 0 human trials")


def tests():
    unit = get("tools.json")
    assert unit["jar"] == JAR and unit["failures"] == unit["skipped"] == []
    modules = unit["modules"]
    ids = [(file, label) for file in modules for label in modules[file]["cases"]]
    assert len(modules) == 11 and len(ids) == len(set(ids)) == unit["passed"] == 326
    assert len(modules["tools/weekly_trial_test.py"]["cases"]) == 140
    checks = read(OLD / "runtimes.json")["suites"]
    assert len(checks) == 23 and sum(len(v["tests"]) for v in checks.values()) == 398
    for group, names in [("full", checks.keys()), ("repeat", ["results_ui_test", "enterprise_ui_test", "score_editor_ui_test"])]:
        for name in names:
            result = get(f"browser/{group}/{name}.json")
            assert result["sha256"] == JAR and result["suite"] == name
            assert result["requestedChannel"] == "chromium" and result["isolatedBrowserPath"] is True
            assert result["pytest"] == "8.3.4" and result["playwright"] == "1.58.0"
            assert result["complete"] is True and result["returnCode"] == 0
            items = result["cases"]
            assert len(items) == len(checks[name]["tests"])
            assert {r["case"] for r in items if r["state"] == "passed"} == checks[name]["tests"].keys()
    print("PASS 326 tool checks, 398 browser/Node layer cases and separate three-module recheck")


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
    trials()
    tests()
    run(HERE / "java_check.py")
    run(HERE / "race/verify_race.py")
    run(OLD / "verify_round.py")
    print("PASS R22 trial checks, scheduling conflicts, release and earlier evidence")
