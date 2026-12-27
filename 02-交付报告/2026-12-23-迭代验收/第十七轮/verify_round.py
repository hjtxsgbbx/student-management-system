"""Check offline delivery records. Use Python 3.12 without -O."""
from collections import Counter
from pathlib import Path
from hashlib import sha256
import json
import subprocess
import sys

HERE = Path(__file__).resolve().parent
PREV = HERE.parent / "第十六轮"
JAR = "00be90dd5637fc44736aed17a8a5f39936637ca1718e625ab8a4e6062e4829b5"
SOURCE = "51a1c2ba923d0bd41f26fe94ab56bb8cfdfc6daf"


def get(relative):
    return json.loads((HERE/relative).read_text(encoding="utf8"))


def check_build():
    manifest = get("rebuild.json")
    assert manifest["commit"] == SOURCE and manifest["sourceFiles"] == 397
    assert manifest["jarSha256"] == manifest["rebuildSha256"] == JAR
    assert not manifest["differences"] and manifest["comparedEntries"] == 564
    merge = get("merge.json")
    bundle = get("bundle-verified.json")
    assert merge["source"] == bundle["sourceCommit"] == SOURCE
    assert merge["sourceSHA256"] == manifest["sourceZipSha256"]
    assert merge["commits"] == 64 and merge["byteIdentical"] == 274 and len(merge["onlyLineEndings"]) == 123
    assert merge["staticChecks"] and merge["fsckConnectivity"] and merge["clean"] and not merge["different"]
    assert bundle["standaloneFiles"] == 397 and bundle["fsck"] == "passed" and not bundle["gitPrerequisites"]
    assert bundle["equalSourceBytes"] and not bundle["usesAlternateObjectStore"]
    def hashes(folder):
        lines = (folder/"contents.sha256").read_text(encoding="utf8").splitlines()
        mapping = {name:val for val,name in (line.split("  ",1) for line in lines)}
        assert len(mapping)==len(lines)==564
        return mapping
    latest, previous = hashes(HERE), hashes(PREV)
    assert latest.keys()==previous.keys()
    changed = get("changes.json")
    assert sorted(name for name in latest if latest[name]!=previous[name]) == changed["entries"]
    assert len(changed["entries"])==4 and len(changed["files"])==6
    assert all(row["before"]!=row["after"] for row in changed["files"].values())
    assert "211 passed" in (HERE/"unit17.txt").read_text(encoding="utf8")
    print("PASS source export, merge drill and four changed JAR entries")


def check_visuals():
    for folder, height in [("current",850),("previous",850),("short",568)]:
        data = get(f"conflict/{folder}/results.json")
        assert data["jar"]==(JAR if folder!="previous" else get(PREV/"rebuild.json")["jarSha256"]) and data["fixture"]=="077c9cbbb50b955ff35a53e11c7984a8236797f29d756623b3992cb2a6d09880"
        assert [r["width"] for r in data["cases"]]==[1366,320]
        for row in data["cases"]:
            assert row["height"]==height and row["conflict"]==409
            assert row["observedVersion"]==4 and row["savedVersion"]==5
            assert row["preview"]==["未录入","0","88","45"]
            assert row["changes"]==1 and row["previewSheetRequests"]==0
            assert row["sheetRequests"]==["PUT","PUT","GET","GET"] and row["readback"]==[79.5,0]
            for action in ("before","after"):
                observed=row[action]
                assert [z["selector"] for z in observed]==["#conflict-title","#preview-latest","#keep-mine","#see-latest"]
                if folder=="current" and row["width"]==320:
                    assert all(z["center"] and z["fits"] and 0<=z["top"]<z["bottom"]<=850 for z in observed)
                if folder=="short" and row["width"]==320 and action=="before":
                    assert observed[3]["center"] and not observed[3]["fits"]
                if folder=="short" and row["width"]==320 and action=="after":
                    assert observed[0]["bottom"]<0 and not observed[0]["center"]
                    assert all(z["center"] and z["fits"] for z in observed[1:])
                if folder=="previous" and row["width"]==320 and action=="after":
                    assert not observed[0]["center"]
            for state in ["collapsed","expanded","closedViewport","openedViewport"]:
                file = row[state]
                prefix={"closedViewport":"collapsed-viewport","openedViewport":"expanded-viewport"}.get(state,state)
                assert file["file"] == f"{prefix}-{row['width']}.png"
                assert sha256((HERE/"conflict"/folder/file["file"]).read_bytes()).hexdigest() == file["sha256"]
    print("PASS S18 two widths, old and new builds, conflict, preview, retry, reload")


def check_original():
    facts = get("original/results.json")
    assert facts["jar"]==JAR and facts["fixture"]==get("conflict/current/results.json")["fixture"]
    assert facts["S05"]==dict(sameId=True,unchanged=[6,2,8],status=404,error="NOT_FOUND",
                              message="该班级已被删除",refreshStatus=200,deletedVisible=False)
    assert facts["S18"]==dict(initial=[4,5,6],sent=6,latest=7,status=409,error="STALE_VERSION",
                              controls=["保留我填的","查看最新值"],previewReads=0,
                              retryRows=1,saved=8,readback=["79.5","0"])
    assert set(facts["shots"])=={"conflict-v7.png","deleted.png"}
    for key,digest in facts["shots"].items():
        assert sha256((HERE/"original"/key).read_bytes()).hexdigest()==digest
    deferred = get("deferred/results.json")
    assert deferred["jar"]==JAR and deferred["fixture"]==facts["fixture"]
    assert deferred["result"] == dict(statuses=[409,409,200],sent=[1,2,3],rowCounts=[2,1,1],savedVersion=4,
                                      afterCancel=1,afterShortcut=1,readback=["75","缓考","91"])
    assert set(deferred["shots"])=={"review.png","confirm.png","second.png"}
    for name,digest in deferred["shots"].items():
        assert sha256((HERE/"deferred"/name).read_bytes()).hexdigest()==digest
    raw=(HERE/"routes.md").read_text(encoding="utf8")
    rows=[line.split("|")[1:-1] for line in raw.splitlines() if line.startswith("| ") and "/api/" in line]
    assert JAR in raw and "104 / 104" in raw
    assert len(rows)==len({(r[0],r[1]) for r in rows})==104
    assert all(r[3].strip().startswith("2") for r in rows)
    print("PASS S05, S18 v6/v7/v8 and 104 API routes")


def check_tests():
    preflight = get("confirmed/preflight.json")
    assert preflight["channel"]=="chromium" and preflight["jar"]==JAR and preflight["version"]=="145.0.7632.6"
    assert preflight["ready"] and preflight["usesBrowserDirectory"] and preflight["files"]==397
    assert preflight["packages"]=={"playwright":"1.58.0","pytest":"8.3.4"}
    before = get(PREV/"runtimes.json")["suites"]
    after = get("runtimes.json")["suites"]
    assert len(before)==23 and after.keys()==before.keys()
    delta = set()
    counts = Counter()
    failures = {}
    tests = get("changes.json")["files"]
    def inspect(report, name):
        assert report["sha256"]==JAR and report["suite"]==name
        assert report["requestedChannel"]=="chromium" and report["isolatedBrowserPath"]
        assert report["python"]=="3.12.8" and report["playwright"]=="1.58.0" and report["pytest"]=="8.3.4"
        rows = {case["case"]:case["state"] for case in report["cases"]}
        assert rows.keys()==after[name]["tests"].keys() and len(rows)==len(report["cases"])
        assert set(rows.values()) <= {"passed","failure","error","skipped"}
        assert report["complete"]==(report["returnCode"]==0)==(set(rows.values())=={"passed"})
        return rows

    assert set(after)=={p.stem for p in (HERE/"confirmed/browser").glob("*.json")}
    for name, suite in after.items():
        old = before[name]
        key = "backend/tools/"+name+".py"
        if key in tests:
            assert tests[key]=={"before":old["source"],"after":suite["source"]}
        else:
            assert suite==old
        for label, record in old["tests"].items():
            if name=="score_editor_ui_test" and label.startswith("test_conflict_preview_preserves_draft_across_retry"):
                record=dict(record,fixtures=sorted(record["fixtures"]+["height"]))
            assert suite["tests"][label]==record, label
        delta.update(set(suite["tests"])-set(old["tests"]))
        states = inspect(get(f"confirmed/browser/{name}.json"),name)
        for case,state in states.items():
            counts[suite["tests"][case]["runtime"],state] += 1
            if state!="passed":
                failures.setdefault(name,{})[case]=state
    assert delta=={"test_deferral_approved_during_entry_requires_review_after_each_conflict",
                   "test_approved_deferral_blocks_stale_shortcuts_and_preserves_unsaved_rows",
                   "test_conflict_preview_preserves_draft_across_retry_and_confirmed_discard[320x850]"}
    assert sum(counts.values())==395 and counts["node","passed"]==3
    summary = get("confirmed/summary.json")
    assert summary["failures"]==failures and summary["sha256"]==JAR
    assert summary["sourceSHA256"]==get("rebuild.json")["sourceZipSha256"]
    assert summary["suites"]=={n:len(group["tests"]) for n,group in after.items()}
    assert summary["cases"]==sum(counts.values())
    assert summary["nodePassed"]==counts["node","passed"]==summary["nodeCases"]==3
    assert summary["passed"]==counts["browser fixture","passed"]+3
    assert summary["browserPassed"]==counts["browser fixture","passed"] and summary["browserCases"]==392
    reruns = set()
    for f in (HERE/"confirmed/recheck").glob("*/*.json"):
        assert f.stem in failures
        if set(inspect(get(f),f.stem).values())=={"passed"}:
            reruns.add(f.stem)
    assert failures.keys()==reruns==set(summary["successfulSeparateRechecks"])
    assert "2 passed" in (HERE/"candidate/deferred.txt").read_text(encoding="utf8")
    for name in ("score_editor_ui_test",):
        assert set(inspect(get(f"candidate/{name}.json"),name).values())=={"passed"}
    print("Full run",dict(counts),"separate successful reruns",sorted(reruns))


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run without -O")
    assert get("samples.json")["jarSha256"]==JAR
    live = (HERE/"live.md").read_text(encoding="utf8")
    assert JAR in live and "8.4.11" in live and "302 / 298 次" in live
    assert "回放 2 个文件" in live and "302 次已确认的学期写入及其教务记录，缺失 0 次，重复 0 次" in live
    assert "全部 46 张业务表的定义和 905 行数据与停写后的源库一致" in live
    assert "当前成绩为 74 分，原成绩快照仍为 42 分" in live
    print("PASS recovery report fields (no database connections)")
    check_build()
    check_visuals()
    check_original()
    check_tests()
    for folder, name in [(HERE,"java_check.py"), (HERE,"classify.py"), (HERE,"verify_samples.py"),
                         (HERE/"mixed","verify.py"), (HERE,"verify_rejections.py"), (PREV,"verify_round.py")]:
        subprocess.run([sys.executable,"-B","-X","utf8",name],cwd=folder,check=True)
    print("PASS R17 offline records and earlier evidence")
