"""Offline checks for R36. Run with Python 3.12 without optimization."""
import argparse
from datetime import datetime
from hashlib import file_digest, sha256
from io import BytesIO
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
OLD = HERE.parent / "第二十一轮"
sys.path.insert(0, str(HERE.parent / "第十九轮"))
from strict_build import read

JAR = "cf6d1670a79a6052dc65922ce4bfab0df75dd260bb107e837c69c559a82d7407"
SOURCE = "b635b52bd555ee4f35a63a709eb2d259ba7cc582"
MANIFEST = "6d4cf5d4bc10b204eba5ff2acae7670f038c05f3ecce3e134bcc6429e8e3a0b0"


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
    coverage = get("coverage/summary.json")["run"]
    assert meta["jarSha256"] == meta["rebuildSha256"] == coverage["jarSha256"] == JAR
    assert coverage["sourceZipSha256"] == meta["sourceZipSha256"]
    assert meta["sourceFileBytesMatchWorktree"] is True and meta["differences"] == []
    assert meta["sourceFiles"] == merge["files"] == git["standaloneFiles"] == 401
    assert merge["sourceSHA256"] == meta["sourceZipSha256"] and merge["different"] == []
    assert all(merge[k] is True for k in ("clean", "staticChecks", "fsckConnectivity"))
    assert len(set(merge["onlyLineEndings"])) == len(merge["onlyLineEndings"]) == 401 - merge["byteIdentical"]
    assert merge["commits"] == 135 and git["gitPrerequisites"] == [] and git["fsck"] == "passed"
    assert git["equalSourceBytes"] is True and git["usesAlternateObjectStore"] is False
    changes = get("changes.json")
    assert meta["comparedEntries"] == sum(meta["entriesByType"].values()) == 571
    assert len(changes["files"]) == 8 and len(changes["entries"]) == 6
    lines = (HERE / "contents.sha256").read_text("utf8").splitlines()
    content = {name: h for h, name in (line.split("  ", 1) for line in lines)}
    prior = {name: h for h, name in (line.split("  ", 1) for line in
             (HERE.parent / "第三十五轮/contents.sha256").read_text("utf8").splitlines())}
    assert len(lines) == len(content) == 571 and len(prior) == 571
    assert sorted(n for n in set(content) | set(prior) if prior.get(n) != content.get(n)) == changes["entries"]
    assert set(prior) == set(content)
    assert merge["docs"] == "b635b52bd555ee4f35a63a709eb2d259ba7cc582"
    assert all(item["before"] for item in changes["files"].values())
    views = {"static/" + n for n in ("gradebook.js", "daybook.js", "student-catalog.js",
                                   "learning.js", "app.js", "index.html")}
    assert set(changes["entries"]) == {"BOOT-INF/classes/" + path for path in views}
    for path in views:
        entry = "BOOT-INF/classes/" + path
        file = "backend/src/main/resources/" + path
        assert changes["files"][file] == {"before": prior[entry], "after": content[entry]}
    assert all(content[k] == prior[k] for k in prior if k.endswith(".class"))
    print("PASS 401 sources, 8 changed sources, only 6 static JAR changes, 135-commit local rehearsal")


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
        assert len(src.namelist()) == len(set(src.namelist())) == 401
        assert src.testzip() is None and demo.testzip() is None
        common = sorted(n for n in src.namelist() if n.startswith("backend/") and "Folio/" + n[8:] in demo.namelist())
        assert common == get("trial.json")["shared"] and len(common) == 13
        for name in common:
            assert src.read(name) == demo.read("Folio/" + name[8:])
        for name, item in get("changes.json")["files"].items():
            assert sha256(src.read(name)).hexdigest() == item["after"] != item["before"]
        sql = get("sql.json")
        assert set(sql) == {"01-schema.sql", "02-data.sql", "03-indexes-mysql.sql", "04-sync-id-seq.sql"}
        for name, key in sql.items():
            assert sha256(src.read("backend/sql/" + name)).hexdigest() == key
        for name, key in get("recovery/evidence.json")["tools"].items():
            assert sha256(src.read("backend/tools/" + name)).hexdigest() == key
        for name, item in get("tools.json")["modules"].items():
            assert sha256(src.read("backend/" + name)).hexdigest() == item["source"]
        for name, item in read(OLD / "runtimes.json")["suites"].items():
            path = "backend/tools/" + name + ".py"
            expected = item["source"]
            for directory in (HERE.parent / "第二十八轮", HERE.parent / "第二十九轮", HERE.parent / "第三十轮", HERE.parent / "第三十一轮", HERE.parent / "第三十二轮", HERE.parent / "第三十三轮", HERE.parent / "第三十四轮", HERE.parent / "第三十五轮", HERE):
                changes = read(directory / "changes.json")["files"]
                if path in changes:
                    assert changes[path]["before"] == expected
                    expected = changes[path]["after"]
            assert sha256(src.read(path)).hexdigest() == expected
        fixture = sha256(src.read("backend/src/test/resources/verification/teaching-fixture.sql")).hexdigest()
        for label in ("profile/before", "profile/after", "dates/before", "dates/after"):
            assert get(f"{label}/evidence.json")["fixture"] == fixture, label
        for name, key in get("mysql/upgrade.json")["files"].items():
            if name.startswith("tools/"):
                assert sha256(src.read("backend/" + name)).hexdigest() == key
            else:
                assert name in {"../deploy/database_admin.py", "../deploy/DatabaseAdmin.java"}
                assert digest(HERE.parents[2] / "deploy" / Path(name).name) == key
        app = demo.read("Folio/app.jar")
        assert sha256(app).hexdigest() == JAR
        lines = (HERE / "contents.sha256").read_text("utf8").splitlines()
        manifest = {name: h for h, name in (line.split("  ", 1) for line in lines)}
        assert len(lines) == len(manifest) == 571
        with ZipFile(BytesIO(app)) as jar:
            entries = [p for p in jar.namelist() if not p.endswith("/")]
            assert len(entries) == 571 and {n: sha256(jar.read(n)).hexdigest() for n in entries} == manifest
        with TemporaryDirectory(prefix="coverage-check-") as work:
            jar_path = Path(work) / "app.jar"
            jar_path.write_bytes(app)
            run(HERE / "coverage/verify_coverage.py", "--source", str(source), "--jar", str(jar_path))
        prefix = "backend/src/main/resources/"
        # ArchivePath exposes implicit directories. Only actual files have JAR digests.
        assets = [n for n in src.namelist() if n.startswith(prefix + "static/") and not n.endswith("/")]
        assert len(assets) == 79
        assets.extend(["backend/src/main/resources/db/migration/V14__approval_day_index.sql",
                       "backend/src/main/resources/db/migration/V12__schedule_log_details.sql",
                       "backend/src/main/resources/db/migration/V13__schedule_log_refs.sql",
                       "backend/src/main/resources/db/h2/schema.sql"])
        for name in assets:
            assert sha256(src.read(name)).hexdigest() == manifest["BOOT-INF/classes/" + name[len(prefix):]]
    print("PASS 3 artifacts, 401 source files, 13 shared files, 79 resources, 571 JAR entries")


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
    print("PASS offline handoff file checks")


def upgrade_environment(result):
    assert result["mysql"] == "8.4.11 Win64"
    assert datetime.fromisoformat(result["begin"]) < datetime.fromisoformat(result["end"])


def upgrade():
    result = get("mysql/upgrade.json")
    upgrade_environment(result)
    for bad in (dict(result, mysql="unknown"), dict(result, begin=result["end"], end=result["begin"])):
        try:
            upgrade_environment(bad)
        except AssertionError:
            continue
        raise AssertionError("Invalid upgrade metadata accepted")
    assert result["jar"] == JAR and digest(HERE / "mysql/upgrade.py") == result["script"]
    assert set(result["files"]) == {
        "tools/check_docs.py", "tools/verify_mysql.py", "tools/verify_live_restore.py",
        "tools/verify_local_reliability.py", "../deploy/database_admin.py", "../deploy/DatabaseAdmin.java"}
    before, after, rollback = result["snapshots"]
    assert before == after == rollback and before["count"] == 8 and len(before["sha"]) == 64
    assert result["history"] == [[str(i), "1"] for i in range(1, 15)]
    assert result["plans"] == [["range", "idx_approval_day"]]
    day = ["direct", "escaped", "weekly"]
    assert result["lookups"] == [day, ["deep", "empty", "invalid", "unknown"], day]
    assert result["updates"] == [["escaped", "weekly"]]
    print("PASS V13 through V14, 8 historical rows, index lookup and transaction rollback")


def tests():
    unit = get("tools.json")
    assert unit["jar"] == JAR and unit["failures"] == unit["skipped"] == []
    modules = unit["modules"]
    ids = [(file, label) for file in modules for label in modules[file]["cases"]]
    assert len(modules) == 11 and len(ids) == len(set(ids)) == unit["passed"] == 327
    assert len(modules["tools/weekly_trial_test.py"]["cases"]) == 140
    assert sum(label == "test_approval_day_index_is_the_only_mysql_table_difference" for _, label in ids) == 1
    checks = read(OLD / "runtimes.json")["suites"]
    assert len(checks) == 23 and sum(len(v["tests"]) for v in checks.values()) == 398
    registration = checks["e2e_test"]["tests"]
    old = registration.pop("test_student_can_register_then_lands_on_today")
    registration["test_student_can_register_then_lands_on_grades"] = old
    for name in checks:
        result = get(f"browser/full/{name}.json")
        assert result["sha256"] == JAR and result["suite"] == name
        assert result["requestedChannel"] == "chromium" and result["isolatedBrowserPath"] is True
        assert result["pytest"] == "8.3.4" and result["playwright"] == "1.58.0"
        assert result["complete"] is True and result["returnCode"] == 0
        items = result["cases"]
        assert len(items) == len(checks[name]["tests"])
        assert {r["case"] for r in items if r["state"] == "passed"} == checks[name]["tests"].keys()
    first = get("browser/first/enterprise_ui_test.json")
    assert first["sha256"] == JAR and first["complete"] is False and first["returnCode"] == 1
    assert len(first["cases"]) == 31 and {r["case"] for r in first["cases"]} == checks["enterprise_ui_test"]["tests"].keys()
    assert {r["case"] for r in first["cases"] if r["state"] != "passed"} == {
        f"test_client_old_login_response_cannot_overwrite_next_login[{code}]" for code in (200, 401)}
    key = "backend/tools/enterprise_ui_test.py"
    pilot = get("browser/first/changes.json")
    assert pilot["entries"] == get("changes.json")["entries"]
    assert {n for n, v in pilot["files"].items() if get("changes.json")["files"].get(n) != v} == {key}
    assert digest(HERE / "browser/first/enterprise_ui_test.py") == pilot["files"][key]["after"]
    assert get("browser/first/rebuild.json")["jarSha256"] == JAR
    print("PASS 327 tool checks, 398 browser/Node cases including full rerun of two failed login cases")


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
    upgrade()
    previous = HERE.parent / "第三十五轮"
    old_jar = read(previous / "rebuild.json")["jarSha256"]
    for path in ("profile", "dates"):
        assert get(f"{path}/before/evidence.json")["jar"] == old_jar
        assert get(f"{path}/after/evidence.json")["jar"] == JAR
        run(HERE / path / ("verify_" + path + ".py"))
    identity = get("identity_probe.json")
    assert identity["jar"] == JAR and identity["script"] == digest(HERE / "identity_probe.py")
    assert identity["fixture"] == get("changes.json")["files"]["backend/tools/enterprise_ui_test.py"]["after"]
    assert identity["cases"] == [
        dict(role=role, width=width, mismatchRejected=True, cleared=True, normalLogin=True)
        for role in ("TEACHER", "STUDENT") for width in (320, 1280)]
    print("PASS same-role session mismatch and login recovery")
    run(HERE / "keyboard/verify_keyboard.py")
    if not args.distribution:
        run(HERE / "coverage/verify_coverage.py")
    assert get("mysql/result.json")["jarSha256"] == JAR
    run(HERE / "verify_samples.py")
    run(HERE / "negative.py")
    run(HERE / "mysql/verify.py")
    run(HERE / "mysql/negatives.py")
    run(HERE / "recovery/verify.py", "--jar-sha256", JAR)
    run(previous / "verify_round.py")
    print("PASS R36 student identity, printing, publication times, coverage and delivery")
