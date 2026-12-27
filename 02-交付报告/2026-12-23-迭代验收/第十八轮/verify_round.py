"""Check offline delivery records. Use Python 3.12 without -O."""
from collections import Counter
from pathlib import Path
from hashlib import sha256
import json
import subprocess
import sys

HERE = Path(__file__).resolve().parent
PREV = HERE.parent / "第十七轮"
JAR = "c64d551e5bfd373036dc4e3af2fdde81ece1b1ffc8296bd346b0e9d843e3a59e"
SOURCE = "33e194a84da375c8991210fc85df3c0b15716672"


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
    assert merge["commits"] == 67 and merge["byteIdentical"] == 272 and len(merge["onlyLineEndings"]) == 125
    assert merge["docs"]=="10ba72b427886e922fc59ec3224490177986df96"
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
    assert len(changed["entries"])==5 and len(changed["files"])==11
    assert all(row["before"]!=row["after"] for row in changed["files"].values())
    assert "228 passed" in (HERE/"unit18.txt").read_text(encoding="utf8")
    print("PASS source export, merge drill and five changed JAR entries")


def check_classes():
    for folder in ("before","current"):
        old = folder=="before"
        info=get("classes/"+folder+"/results.json")
        assert info["jar"]==(get(PREV/"rebuild.json")["jarSha256"] if old else JAR)
        assert info["before"] is old and info["restored"] and info["fixture"]==get("original/results.json")["fixture"]
        assert info["S05"]==dict(status=404,error="NOT_FOUND",message="该班级已被删除",directoryUnchanged=True)
        test=info["S04"]
        assert test["sameId"] and test["uiDirectoryUnchanged"]
        for method in ("POST","PATCH"):
            items=test["api"][method]
            assert [k["case"] for k in items]==["empty","spaces","ideographic","duplicate","missing","null"]
            for index,r in enumerate(items):
                if old and index==2:
                    assert r["status"]==(201 if method=="POST" else 200) and not r["directoryUnchanged"]
                    assert r["readback"]=="U+3000" and r["restored"]
                    continue
                assert r["directoryUnchanged"] is True
                if index>=4 or (old and index<2):
                    assert r["status"]==400 and r["error"]=="VALIDATION_FAILED"
                else:
                    assert r["status"]==409 and r["error"]=="NAME_TAKEN"
                    assert r["message"]==("该班级名称已存在" if index==3 else "班级名称不能为空")
                    if not old:
                        assert r["fieldErrors"]==[dict(field="name",reason=r["message"])]
            forms=test["forms"][method]
            assert [r["case"] for r in forms]==["blank","duplicate"]
            for i,r in enumerate(forms):
                assert (r["writes"],r["status"])==((1,409) if i else (0,None))
                assert r["message"]==("该班级名称已存在" if i else "班级名称不能为空")
                if not old:
                    assert (r["focus"],r["ariaInvalid"],r["ariaDescribedBy"])==("cls-name","true","cls-err")
                assert sha256((HERE/"classes"/folder/r["shot"]).read_bytes()).hexdigest()==info["shots"][r["shot"]]
        assert len(info["shots"])==4
    assert get("race/samples.json")["jarSha256"]==JAR
    first=get("candidate/race-first.json")
    assert first["finished"] is False and first["samples"]==[]
    print("PASS S04 requests, draft validation, focus, name errors, 404 and both builds")


def check_visuals():
    for folder, height, widths in [("current",850,[1366,320]),("short",568,[320]),("many",568,[320])]:
        many = folder=="many"
        data = get(f"conflict/{folder}/results.json")
        assert data["jar"]==JAR and data["fixture"]==get("original/results.json")["fixture"]
        assert [r["width"] for r in data["cases"]]==widths
        for row in data["cases"]:
            assert row["height"]==height and row["conflict"]==409 and row["many"]==many
            assert row["observedVersion"]==4 and row["savedVersion"]==5
            assert row["preview"]==(["未录入","0","69","86"] if many else ["未录入","0","88","45"])
            assert row["changes"]==1 and row["previewSheetRequests"]==0
            assert row["sheetRequests"]==["PUT","PUT","GET","GET"] and row["readback"]==[79.5,0]
            for action in ("before","after","closedAgain"):
                observed=row[action]
                assert [z["selector"] for z in observed]==["#conflict-title","#preview-latest","#keep-mine","#see-latest"]
                assert all(z["center"] is True and z["fits"] is True and 0<=z["top"]<z["bottom"]<=height for z in observed)
            for state in ["collapsed","expanded","closedViewport","openedViewport","againViewport"]:
                file = row[state]
                prefix={"closedViewport":"collapsed-viewport","openedViewport":"expanded-viewport",
                        "againViewport":"closed-again-viewport"}.get(state,state)
                assert file["file"] == f"{prefix}-{row['width']}.png"
                assert sha256((HERE/"conflict"/folder/file["file"]).read_bytes()).hexdigest() == file["sha256"]
    first=get("candidate/four-first/results.json")
    assert first["cases"][0]["after"][0]["bottom"]<0
    print("PASS four viewports, preview, reclose, retry and readback")


def check_keys_and_trial():
    keys = get("conflict/keys/results.json")
    assert keys["jar"]==JAR and keys["fixture"]==get("original/results.json")["fixture"]
    trial, = keys["cases"]
    assert (trial["width"],trial["height"],trial["sheetRequests"])==(320,568,["PUT"])
    assert trial["conflict"]==409 and trial["observedVersion"]==4
    assert trial["finalFocus"]=="preview-latest" and trial["unchangedDraft"]=="79.5"
    assert [k["region"] for k in trial["keyEvidence"]]==["differences","snapshot"]
    for k in trial["keyEvidence"]:
        assert k["initial"][0]==k["down"]==0 and k["initial"][-1] is True
        assert k["afterEnd"]==k["final"] and k["final"][-1] is True
        pos,height,visible=k["final"][:3]
        assert pos>0 and abs(height-visible-pos)<=1
        assert k["last"]["visible"] is True and 0<k["last"]["top"]<k["last"]["bottom"]<=568
        assert sha256((HERE/"conflict/keys"/(k["region"]+".png")).read_bytes()).hexdigest()==k["sha256"]
    result = get("drill/review.json")
    assert result["study"]==get("drill/study.json")
    assert result["study"]["mode"]=="drill" and result["study"]["jarSha256"]==JAR
    assert result["reviewToolMatchesOriginal"] and result["reviewToolSha256"]==result["study"]["toolSha256"]
    assert result["study"]["fixtureSha256"]==keys["fixture"]
    assert not result["manualMinusWeeklySeconds"] and not result["legacyManualMinusWeeklySeconds"]
    assert [r["task"] for r in result["attempts"]]==["P01-X","P01-Y","P02-X","P02-Y"]
    for index, row in enumerate(result["attempts"], 1):
        assert row["status"]=="drill" and row["attempt"]==index
        assert all(row[k] is True for k in ("proposedCorrect","savedCorrect","originalIntact"))
        assert len(row["added"])==3 and row["first"] is False and row["eligible"] is False and "totalNs" not in row
        events = [json.loads(line) for line in (HERE/f"drill/{index:03d}.jsonl").read_text(encoding="utf8").splitlines()]
        assert [event["event"] for event in events]==["start","simulated","readback"]
        start, sim, readback=events
        assert start["study"]==result["study"] and start["number"]==index and start["task"]==row["task"]
        assert start["method"]==row["method"]==("manual","weekly","weekly","manual")[index-1]
        ids={s["sessionId"]:s for s in start["before"]}
        actual={s["sessionId"]:s for s in readback["after"]}
        assert len(ids)==len(start["before"]) and len(actual)==len(readback["after"])==len(ids)+3
        assert all(actual[key]==value for key, value in ids.items())
        added=[value for key,value in actual.items() if key not in ids]
        assert row["added"]==added
        expected = {
            "X": [("05","10:30","12:00"),("12","07:30","09:00"),("19","09:00","10:30")],
            "Y": [("06","13:30","15:00"),("13","16:30","18:00"),("20","15:00","16:30")],
        }
        assert sim["proposed"]==[dict(courseId="crs_01", roomId="rm_a", date="2026-11-"+day,
                                      start=start_at,end=end_at)
                                for day,start_at,end_at in expected[row["task"][-1]]]
        for proposed, entry in zip(sim["proposed"],sorted(added,key=lambda x:x["date"]),strict=True):
            assert entry["kind"]=="CLASS"
            for key in ("courseId","date","roomId"):
                assert proposed[key]==entry[key]
            for key in ("start","end"):
                assert entry[key] in (proposed[key],proposed[key]+":00")
    print("PASS keyboard access and four drill records, zero human trials")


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
            assert suite["tests"][label]==record, label
        delta.update(set(suite["tests"])-set(old["tests"]))
        states = inspect(get(f"confirmed/browser/{name}.json"),name)
        for case,state in states.items():
            counts[suite["tests"][case]["runtime"],state] += 1
            if state!="passed":
                failures.setdefault(name,{})[case]=state
    assert delta=={"test_conflict_preview_preserves_draft_across_retry_and_confirmed_discard[320x568]"}
    assert sum(counts.values())==396 and counts["node","passed"]==3
    summary = get("confirmed/summary.json")
    assert summary["failures"]==failures and summary["sha256"]==JAR
    assert summary["sourceSHA256"]==get("rebuild.json")["sourceZipSha256"]
    assert summary["suites"]=={n:len(group["tests"]) for n,group in after.items()}
    assert summary["cases"]==sum(counts.values())
    assert summary["nodePassed"]==counts["node","passed"]==summary["nodeCases"]==3
    assert summary["passed"]==counts["browser fixture","passed"]+3
    assert summary["browserPassed"]==counts["browser fixture","passed"] and summary["browserCases"]==393
    reruns = set()
    for f in (HERE/"confirmed/recheck").glob("*/*.json"):
        assert f.stem in failures
        if set(inspect(get(f),f.stem).values())=={"passed"}:
            reruns.add(f.stem)
    assert failures.keys()==reruns==set(summary["successfulSeparateRechecks"])
    candidate_hash="46324fb9d6d62322064ec8ef0fcf4ca257f7c617dd48cf7bf3e29f21140748e1"
    for name in ("score_editor_ui_test","directory_flow_test"):
        data=get(f"candidate/{name}.json")
        assert data["sha256"]==candidate_hash and data["complete"]
        assert len(data["cases"])==len(after[name]["tests"])
        assert set(after[name]["tests"])=={r["case"] for r in data["cases"] if r["state"]=="passed"}
    print("Full run",dict(counts),"separate successful reruns",sorted(reruns))


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run without -O")
    assert get("samples.json")["jarSha256"]==JAR
    live = (HERE/"live.md").read_text(encoding="utf8")
    assert JAR in live and "8.4.11" in live and "322 / 319 次" in live
    assert "回放 2 个文件" in live and "322 次已确认的学期写入及其教务记录，缺失 0 次，重复 0 次" in live
    assert "全部 46 张业务表的定义和 945 行数据与停写后的源库一致" in live
    assert "当前成绩为 74 分，原成绩快照仍为 42 分" in live
    print("PASS recovery report fields (no database connections)")
    check_build()
    check_classes()
    check_keys_and_trial()
    check_visuals()
    check_original()
    subprocess.run([sys.executable,"-B","-X","utf8",str(HERE/"race/run.py"),"--verify",
                    "--samples",str(HERE/"race/samples.json")],check=True)
    check_tests()
    for folder, name in [(HERE,"java_check.py"), (HERE,"classify.py"), (HERE,"verify_samples.py"),
                         (HERE/"mixed","verify.py"), (HERE,"verify_rejections.py"), (PREV,"verify_round.py")]:
        subprocess.run([sys.executable,"-B","-X","utf8",name],cwd=folder,check=True)
    print("PASS R18 offline records and earlier evidence")
