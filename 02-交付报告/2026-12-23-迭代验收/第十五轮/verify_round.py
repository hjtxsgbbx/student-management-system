"""Offline checks for the same-artifact browser and requirements follow-up."""
from pathlib import Path
from hashlib import sha256
from collections import Counter
import json
import subprocess
import sys

BASE = Path(__file__).resolve().parent
PREVIOUS = BASE.parent/"第十四轮"
JAR = "a2ff98822ab8c098831930274f74ec625b15f443c621381c5d2f651f9052d7cd"
CASE = "test_rejected_weeks_retry_rechecks_and_preserves_reason"


def get(path):
    return json.loads((BASE/path).read_text(encoding="utf8"))


def run(folder, script, *args):
    subprocess.run([sys.executable, "-B", "-X", "utf8", str(folder/script),*args], cwd=folder, check=True)


def check_module(doc, name, *, pinned=True):
    source = get(PREVIOUS/f"browser/{name}.json")
    expected = {row["case"] for row in source["cases"]}
    assert doc["suite"] == name and doc["sha256"] == JAR
    if pinned:
        assert doc["requestedChannel"] == "chromium" and doc["isolatedBrowserPath"]
        assert doc["python"] == "3.12.8" and doc["playwright"] == "1.58.0" and doc["pytest"] == "8.3.4"
    statuses = {r["case"]:r["state"] for r in doc["cases"]}
    assert statuses.keys() == expected and len(doc["cases"]) == len(expected)
    assert set(statuses.values()) <= {"error","failure","skipped","passed"}
    failed = {k:v for k,v in statuses.items() if v!="passed"}
    assert bool(failed) == (not doc["complete"]) == (doc["returnCode"]!=0)
    return failed


def check_startup():
    bad, good, live = [get(name+"/preflight.json") for name in ("gateold","gatenew","gatelive")]
    for item in (bad,good,live):
        assert item["files"] == 397 and item["jar"] == JAR and item["channel"] == "chromium"
        assert item["packages"] == {"playwright":"1.58.0","pytest":"8.3.4"}
    assert not bad["ready"] and not bad["usesBrowserDirectory"] and "spawn UNKNOWN" in bad["problem"]
    assert all(i["ready"] and i["usesBrowserDirectory"] and i["version"]=="145.0.7632.6" for i in (good,live))
    for root, name in (("gatenew","motion_scheduler_test"),("gatelive","interaction_race_test")):
        assert not check_module(get(f"{root}/browser/{name}.json"),name)
    probe = get("recheck/probe.json")
    assert probe["observations"][0]["channel"] == "chromium" and probe["observations"][0]["version"] == good["version"]
    for name, count in (("board_studio_ui_test",63),("learning_ui_test",47)):
        then = get(PREVIOUS/f"pinned/chromium/{name}.json")
        now = get(f"recheck/{name}.json")
        assert len(check_module(then,name,pinned=False))==count and all(t["state"]=="error" for t in then["cases"])
        assert not check_module(now,name,pinned=False)
    print("PASS startup failure retained, isolated Chromium probe and two-module replay")


def check_first_run():
    metadata = get("first-run.json")
    suites = metadata["suites"]
    assert metadata["sha256"]==JAR and suites==get(PREVIOUS/"first-run/expected.json")["suites"]
    assert {p.stem for p in (BASE/"first-run").glob("*.json")} == set(suites)
    collected = get("runtimes.json")
    assert collected["pytest"]=="8.3.4"
    failures = {}
    totals = Counter()
    for name, count in suites.items():
        doc = get(f"first-run/{name}.json")
        assert len(doc["cases"])==count
        failed = check_module(doc, name)
        if failed:
            failures[name] = failed
        for row in doc["cases"]:
            kind=collected["suites"][name]["tests"][row["case"]]["runtime"]
            totals[kind,row["state"]] += 1
    assert sum(totals.values())==389 and totals["node","passed"]==3
    assert failures==metadata["failures"]
    issue = get("failure.json")
    assert issue["case"]==CASE and issue["expected"]=="提交结果待核实" and "已提交新申请" in issue["observed"]
    assert failures["schedule_ui_test"][CASE]=="failure"
    recovered = set()
    for path in (BASE/"repeated").glob("*/*.json"):
        assert path.stem in failures
        if not check_module(get(path), path.stem):
            recovered.add(path.stem)
    print("First attempts",dict(totals))
    assert set(failures)=={"schedule_ui_test","workspace_ui_test","interaction_ui_test","board_studio_ui_test"}
    assert totals["browser fixture","passed"]==380 and totals["browser fixture","failure"]==6
    assert recovered=={"schedule_ui_test","board_studio_ui_test"}
    print("Unmodified tests later passed",sorted(recovered))


def check_entry():
    sample = get("entry/results.json")
    assert sample["jar"] == JAR and sample["retainedPriorFormEvidence"]
    for rec in sample["cases"]:
        if rec["role"]=="STUDENT":
            assert rec["landing"]=="/student/today" and rec["landingRows"]==0 and not rec["landingHasClass"]
            assert [r["status"] for r in rec["rows"]]==["未公布","未公布","未通过","未通过"]
            assert sum(r["position"]["first"] for r in rec["rows"])=={320:2,1440:3}[rec["width"]]
        else:
            assert rec["landing"]=="/teacher/dashboard" and rec["groups"]==5
            assert "/api/teacher/gradebook" in rec["requests"]
    run(BASE/"entry", "verify.py")


def check_current():
    before = get("runtimes.json")["suites"]
    after = get("current-runtimes.json")["suites"]
    assert set(before)==set(after)
    changed = get("test-changes.json")
    assert set(changed)=={"backend/tools/"+s+"_test.py" for s in ("e2e","schedule_ui","interaction_ui","workspace_ui")}
    for suite, data in before.items():
        assert data["tests"]==after[suite]["tests"]
        key = "backend/tools/"+suite+".py"
        if key in changed:
            assert changed[key]=={"before":data["source"], "after":after[suite]["source"]}
            assert sha256((BASE/"baseline"/(suite+".py")).read_bytes()).hexdigest()==data["source"]
        else:
            assert after[suite]==data
    assert {p.stem for p in (BASE/"updated").glob("*.json")}=={Path(key).stem for key in changed}
    for path in (BASE/"updated").glob("*.json"):
        assert not check_module(get(path),path.stem)
    preflight = get("confirmed/preflight.json")
    assert preflight["channel"]=="chromium" and preflight["jar"]==JAR and preflight["version"]=="145.0.7632.6"
    assert preflight["ready"] and preflight["usesBrowserDirectory"] and preflight["files"]==397
    assert set(after)=={p.stem for p in (BASE/"confirmed/browser").glob("*.json")}
    totals = Counter()
    failures = {}
    for name in after:
        doc = get(f"confirmed/browser/{name}.json")
        failed = check_module(doc,name)
        if failed:
            failures[name] = failed
        for case in doc["cases"]:
            totals[after[name]["tests"][case["case"]]["runtime"],case["state"]] += 1
    assert sum(totals.values()) == 389
    assert failures == get("confirmed/summary.json")["failures"]
    assert totals["node","passed"]==3
    replayed = set()
    for path in (BASE/"confirmed/recheck").glob("*/*.json"):
        assert path.stem in failures
        if not check_module(get(path),path.stem):
            replayed.add(path.stem)
    if failures.keys()!=replayed:
        raise ValueError("Unresolved current failures: "+str(failures.keys()-replayed))
    print("Current full run",dict(totals),"separate successful reruns",sorted(replayed))


def check_sources():
    current, previous = get("rebuild.json"), get(PREVIOUS/"rebuild.json")
    assert previous["sourceZipSha256"]!=current["sourceZipSha256"]
    assert current["commit"]=="72aba0db92af29b3cae9d38ee0c3377cc92f3bbe"
    assert current["jarSha256"] == previous["jarSha256"] == current["rebuildSha256"] == JAR
    assert not current["differences"] and current["comparedEntries"]==564
    assert (BASE/"contents.sha256").read_bytes()==(PREVIOUS/"contents.sha256").read_bytes()
    merge, bundle = get("merge.json"), get("bundle-verified.json")
    assert merge["source"]==bundle["sourceCommit"]==current["commit"]
    assert merge["sourceSHA256"]==current["sourceZipSha256"] and merge["staticChecks"] and merge["clean"]
    assert merge["byteIdentical"]==274 and len(merge["onlyLineEndings"])==123 and not merge["different"]
    restored=get("restored.json")
    assert restored["matchedFiles"]==397 and not restored["differences"]
    assert restored["zip14"]==previous["sourceZipSha256"] and restored["zip15"]==current["sourceZipSha256"]
    assert merge["commits"]==60 and merge["fsckConnectivity"]
    assert bundle["standaloneFiles"]==397 and bundle["fsck"]=="passed" and not bundle["gitPrerequisites"]
    assert bundle["equalSourceBytes"] and not bundle["usesAlternateObjectStore"]
    checks = get("java.json")
    old = get("java-baseline.json")
    assert old["jar"]==checks["jar"]==JAR
    for doc in (old,checks):
        cases = [c for s in doc["reports"] for c in s["cases"]]
        assert len(cases)==435 and all(c["state"]=="passed" for c in cases)
    assert get("JUnit.json")["tests"]==[{k:v for k,v in c.items() if k!="state"} for c in cases]


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Run without -O")
    check_sources()
    check_current()
    run(BASE,"verify_routing.py")
    run(BASE,"java_check.py")
    run(BASE,"classify.py")
    run(BASE/"requirements","verify.py","--offline")
    check_entry()
    check_startup()
    check_first_run()
    run(PREVIOUS,"verify_round.py")
    print("PASS R15 evidence checked, including failed first attempts and same-package historical records")
