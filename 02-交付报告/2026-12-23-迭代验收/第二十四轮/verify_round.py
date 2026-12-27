"""Offline checks for R24. Run with Python 3.12 without optimization."""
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

JAR = "88239d845b7e4d2863ecc99e9df2fd1afbb9d7130b0bc0864d9ab604a5a2fb45"
SOURCE = "b627179adad039c186a10c521cad4cf28e4daeeb"
MANIFEST = "5155730346e321d6527c9e2ca104824f0307fa6884002a57466557476c83bf96"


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
    assert merge["commits"] == 83 and git["gitPrerequisites"] == [] and git["fsck"] == "passed"
    assert git["equalSourceBytes"] is True and git["usesAlternateObjectStore"] is False
    changes = get("changes.json")
    assert meta["comparedEntries"] == sum(meta["entriesByType"].values()) == 565
    assert len(changes["files"]) == 13 and len(changes["entries"]) == 15
    lines = (HERE / "contents.sha256").read_text("utf8").splitlines()
    content = {name: h for h, name in (line.split("  ", 1) for line in lines)}
    prior = {name: h for h, name in (line.split("  ", 1) for line in
             (OLD / "contents.sha256").read_text("utf8").splitlines())}
    assert len(lines) == len(content) == 565 and len(prior) == 564
    assert sorted(n for n in set(content) | set(prior) if prior.get(n) != content.get(n)) == changes["entries"]
    assert set(content) - set(prior) == {"BOOT-INF/classes/db/migration/V12__schedule_log_details.sql"}
    assert set(prior) <= set(content)
    assert len(get("red.json")) == 4 and set(get("red.json").values()) == {"expected: 1\n but was: 0"}
    print("PASS 398 files, V12 as the only new JAR entry, 83-commit local rehearsal")


def office():
    evidence = get("office.json")
    assert evidence["jar"] == JAR and evidence["script"] == digest(HERE / "office.py")
    assert evidence["engine"] == "msedge" and evidence["store"] == "H2" and not evidence["pageErrors"]
    assert type(evidence["humanAttempts"]) is int and evidence["humanAttempts"] == 0
    rows = evidence["queries"]
    assert [r["width"] for r in rows] == [1280, 1280, 375, 320]
    direct, approved = rows[0]["sessions"], rows[1]["sessions"]
    assert len(direct) == 2 and len(approved) == 3
    app = evidence["application"]
    assert len(set(direct + approved + [app, rows[0]["request"], rows[1]["request"]])) == 8
    for i, (q, result) in enumerate(zip([direct[-1], app, approved[1], direct[0]], rows, strict=True)):
        assert result["width"] == result["bodyWidth"] and result["query"] == q
        assert result["status"] == 200 and type(result["count"]) is int and result["count"] == 1
        assert result["actor"] == "ADMIN · adm_01"
        expected = i in (1, 2)
        assert result["action"] == ("批准补课" if expected else "直接排课")
        ids = approved if expected else direct
        request = rows[int(expected)]["request"]
        assert result["request"] == request and result["sessions"] == ids
        prefix = f"请求号={request} | 申请号={app if expected else '-'} | 类型=CLASS | 课次="
        assert result["details"].startswith(prefix)
        assert sorted(result["details"][len(prefix):].split(",")) == sorted(ids)
    print("PASS office audit search, three widths, two batches, four queries")


def recovery():
    assert get("upgrade/result.json")["jarSha256"] == get("mysql/result.json")["jarSha256"] == JAR
    live = (HERE / "live.md").read_text("utf8")
    for item in (JAR, "8.4.11", "305 / 302 次", "回放 2 个文件", "当前成绩为 74 分，原成绩快照仍为 42 分",
                 "305 次已确认的学期写入及其教务记录，缺失 0 次，重复 0 次", "46 张业务表的定义和 911 行数据与停写后的源库一致"):
        assert item in live
    routes = (HERE / "routes.md").read_text("utf8")
    records = [line.strip("|").split("|") for line in routes.splitlines() if " | /api/" in line]
    assert JAR in routes and "**104 / 104**" in routes
    assert len(records) == len({tuple(r[:2]) for r in records}) == 104
    assert all(len(r) == 5 and r[3].strip().startswith("2") for r in records)
    print("PASS 104 mapped HTTP routes and 305 writes after log replay")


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
        assert len(lines) == len(manifest) == 565
        with ZipFile(BytesIO(app)) as jar:
            entries = [p for p in jar.namelist() if not p.endswith("/")]
            assert len(entries) == 565 and {n: sha256(jar.read(n)).hexdigest() for n in entries} == manifest
        prefix = "backend/src/main/resources/"
        assets = [n for n in src.namelist() if n.startswith(prefix + "static/")]
        assert len(assets) == 79
        assets.extend(["backend/src/main/resources/db/migration/V12__schedule_log_details.sql",
                       "backend/src/main/resources/db/h2/schema.sql"])
        for name in assets:
            assert sha256(src.read(name)).hexdigest() == manifest["BOOT-INF/classes/" + name[len(prefix):]]
    print("PASS 3 artifacts, 398 source files, 13 shared files, 79 resources, 565 JAR entries")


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
    office()
    recovery()
    tests()
    run(HERE / "java_check.py")
    for script in ("mysql/verify.py", "mysql/negatives.py", "upgrade/verify.py", "verify_samples.py", "negative.py"):
        run(HERE / script)
    run(HERE / "verify_samples.py", "repeat-load")
    latest = max(datetime.fromisoformat(get(f"browser/full/{name}.json")["utc"])
                 for name in read(OLD / "runtimes.json")["suites"])
    assert datetime.fromisoformat(get("samples.json")["startedUtc"]) < latest
    assert latest < datetime.fromisoformat(get("repeat-load/samples.json")["startedUtc"])
    assert get("samples.json")["batches"] != get("repeat-load/samples.json")["batches"]
    run(HERE.parent / "第二十三轮" / "verify_round.py")
    print("PASS R24 scheduling audit, rollback, migration, recovery, release and earlier evidence")
