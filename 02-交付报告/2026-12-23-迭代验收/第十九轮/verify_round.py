"""Check offline delivery records. Use Python 3.12 without -O."""
from collections import Counter
from pathlib import Path
from hashlib import sha256
import json
import subprocess
import sys

HERE = Path(__file__).resolve().parent
PREV = HERE.parent / "第十八轮"
JAR = "e4adc123fb8d4344c69256db367d1224e396a5c92ffff48b5a0ebb52204a9852"
SOURCE = "79a24a350b3964ab2d83eb2a0596b87d241b16c8"


sys.path.insert(0, str(HERE))
import strict_build


def get(relative):
    return strict_build.read(HERE / relative)


def check_build():
    strict_build.check_build(get)
    strict_build.verify_files(HERE)

    def hashes(folder):
        lines = (folder/"contents.sha256").read_text(encoding="utf8").splitlines()
        mapping = {name:val for val,name in (line.split("  ",1) for line in lines)}
        assert len(mapping)==len(lines)==564
        return mapping
    latest, previous = hashes(HERE), hashes(PREV)
    assert latest.keys()==previous.keys()
    changed = get("changes.json")
    assert sorted(name for name in latest if latest[name]!=previous[name]) == changed["entries"]
    assert len(changed["entries"])==5 and len(changed["files"])==8
    assert all(row["before"]!=row["after"] for row in changed["files"].values())
    check_tools()
    print("PASS source export, merge drill and five changed JAR entries")


def check_landscape():
    data = get("conflict/landscape/results.json")
    assert data["jar"] == JAR and data["fixture"] == get("original/results.json")["fixture"]
    sequence = [
        (None,"#conflict-title"), ("Tab",".conflict-rows:not(#latest-snapshot)"),
        ("Tab","#preview-latest"), ("Enter","#preview-latest"), ("Tab","#keep-mine"),
        ("Tab","#see-latest"), ("Tab","#latest-snapshot"), ("End","#latest-snapshot"),
        ("Shift+Tab","#see-latest"), ("Shift+Tab","#keep-mine"), ("Shift+Tab","#preview-latest"),
        ("Space","#preview-latest")
    ]
    dimensions = [(800,320,4), (844,390,5)]
    for row,(w,h,version) in zip(data["cases"], dimensions, strict=True):
        assert all(type(row[k]) is int for k in ("width","height","version","conflict"))
        assert (row["width"],row["height"],row["version"]) == (w,h,version)
        end = row["steps"][7]["endState"]
        assert row["steps"][7]["sha256"] != row["steps"][6]["sha256"]
        assert all(type(end[k]) is int for k in ("offset","height","total","rows"))
        assert end["total"]-end["height"] == end["offset"] > 0 and end["rows"] == 4
        assert [v["text"] for v in end["cells"]] == [
            f"冲突时的服务器快照 v{version} · 本页 4 人 · 只读","学生","最新值","郑爽2026010204",str(82+version)]
        for v in end["cells"]:
            assert 0 <= v["top"] < v["bottom"] <= h
            assert len(v["hits"])==3 and all(state is True for state in v["hits"])
        assert row["conflict"] == 409 and row["requests"] == ["PUT"] and row["unchanged"] == "79.5"
        assert [(r["key"],r["selector"]) for r in row["steps"]] == sequence
        for i,item in enumerate(row["steps"]):
            assert len(item["hits"])==3 and all(v is True for v in item["hits"])
            assert 0 <= item["top"] < item["bottom"] <= h and 0 < item["width"] <= w
            assert abs(item["bottom"] - item["top"] - item["height"]) < .1
            if item["selector"] in ("#preview-latest","#keep-mine","#see-latest"):
                assert min(item["height"],item["width"]) >= 24
            assert item["image"] == f"{w}-{i:02d}.png"
            assert sha256((HERE/"conflict/landscape"/item["image"]).read_bytes()).hexdigest() == item["sha256"]
    print("PASS two landscape keyboard paths, 24 focused steps, no extra writes")


def check_geometry():
    from bounds.run import verify as check_bounds
    check_bounds(get("bounds/before.json"), True)
    check_bounds(get("bounds/length-c.json"), False)
    old = "20427831c916f53c728b8686674686b51df25f7a21b82ce38e51e61a11ab653b"
    expected = [(320,820,50,1234),(800,320,4,2),(844,390,4,2),
                (320,568,4,4),(320,568,50,1234),(1366,768,50,1234)]
    for folder, build in (("first", old), ("revised", JAR)):
        result = get(f"conflict/{folder}/results.json")
        assert result["jar"] == build and result["requests"] == []
        for i, (r, dims) in enumerate(zip(result["cases"], expected, strict=True)):
            w,h,n,v = dims
            assert all(type(r[key]) is int for key in ("width","height","count","version"))
            assert (r["width"],r["height"],r["count"],r["version"]) == dims
            assert r["image"] == f"w{w}-h{h}-{n}.png"
            assert sha256((HERE/"conflict"/folder/r["image"]).read_bytes()).hexdigest() == r["sha256"]
            geo = r["geometry"]
            assert geo["fits"] is True
            assert geo["label"]["text"] == f"冲突时的服务器快照 v{v} · 本页 {n} 人 · 只读"
            assert [cell["text"] for cell in geo["headings"]] == ["学生","最新值"]
            assert [cell["text"] for cell in geo["last"]] == [f"测试{n}{2026010100+n}","86"]
            items = [geo["label"],*geo["headings"],*geo["last"]]
            assert all(len(k["hits"])==3 and all(type(hit) is bool for hit in k["hits"]) for k in items)
            good = all(all(k["hits"]) for k in items)
            assert r["unobstructed"] is good and good is (folder=="revised" or i>=3)
            if good:
                assert all(0<=k["top"]<k["bottom"]<=h for k in items)
                assert geo["label"]["bottom"] <= min(k["top"] for k in geo["headings"]) + 1
                assert max(k["bottom"] for k in geo["headings"]) <= min(k["top"] for k in geo["last"]) + 1
    print("PASS 48 class-name results, 12 geometry cases, three reproduced obstructions before revision")


def check_targets(row, version):
    geom = row["geometry"]
    latest = row["region"] == "snapshot"
    count = 2 if latest else 4
    assert len(geom["columns"]) == len(geom["cells"]) == count
    assert len(geom["buttons"]) == 3
    assert all(min(b["width"],b["height"]) >= 24 for b in geom["buttons"])
    checked = [geom["title"],*geom["buttons"],*geom["columns"],*geom["cells"]]
    if latest:
        assert geom["label"] == f"冲突时的服务器快照 v{version} · 本页 4 人 · 只读"
        checked.append(geom["caption"])
    for item in checked:
        assert item["inside"] is True and len(item["hit"])==3 and all(v is True for v in item["hit"])
        assert all(type(item[field]) in (int,float) for field in ("top","bottom","width","height"))
        assert 0 <= item["top"] < item["bottom"] <= 568 and 0 < item["width"] <= 320
        assert abs(item["bottom"]-item["top"]-item["height"]) < .1


def check_tools():
    results = get("tools.json")
    assert results["jar"] == JAR
    assert "228 passed" in (HERE/"unit19.txt").read_text(encoding="utf8")
    assert len(results["modules"]) == 11
    rows = [(name,example) for name, module in results["modules"].items() for example in module["cases"]]
    assert len(rows) == 228 and len(set(rows)) == 228
    assert all(m["cases"] and len(m["source"]) == 64 for m in results["modules"].values())
    assert results["passed"] == 228 and results["failures"] == [] and results["skipped"] == []


def check_classes():
    for folder in ("current",):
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
    print("PASS S04 requests, draft validation, focus, name errors, 404 and class deletion")


def check_visuals():
    for folder, height, widths in [("current",850,[1366,320]),("short",568,[320]),("many",568,[320])]:
        many = folder=="many"
        data = get(f"conflict/{folder}/results.json")
        assert data["jar"]==JAR and data["fixture"]==get("original/results.json")["fixture"]
        assert [r["width"] for r in data["cases"]]==widths
        for row in data["cases"]:
            assert row["height"]==height and row["conflict"]==409 and row["many"]==many
            assert all(type(row[k]) is int for k in ("observedVersion","savedVersion","width","height","conflict"))
            assert row["observedVersion"]==4 and row["savedVersion"]==5
            assert row["preview"]==(["未录入","0","69","86"] if many else ["未录入","0","88","45"])
            assert row["changes"]==1 and row["previewSheetRequests"]==0
            assert row["sheetRequests"]==["PUT","PUT","GET","GET"] and row["readback"]==[79.5,0]
            for action in ("before","after","closedAgain"):
                observed=row[action]
                assert [z["selector"] for z in observed]==["#conflict-title","#preview-latest","#keep-mine","#see-latest"]
                assert all(min(z["width"],z["height"])>=24 for z in observed[1:])
                assert all(z["center"] is True and z["fits"] is True and 0<=z["top"]<z["bottom"]<=height for z in observed)
            for state in ["collapsed","expanded","closedViewport","openedViewport","againViewport"]:
                file = row[state]
                prefix={"closedViewport":"collapsed-viewport","openedViewport":"expanded-viewport",
                        "againViewport":"closed-again-viewport"}.get(state,state)
                assert file["file"] == f"{prefix}-{row['width']}.png"
                assert sha256((HERE/"conflict"/folder/file["file"]).read_bytes()).hexdigest() == file["sha256"]
    print("PASS four viewports, preview, reclose, retry and readback")


def check_keys_and_trial():
    keys = get("conflict/keys/results.json")
    assert keys["jar"]==JAR and keys["fixture"]==get("original/results.json")["fixture"]
    trial, = keys["cases"]
    assert (trial["width"],trial["height"],trial["sheetRequests"])==(320,568,["PUT"])
    assert type(trial["observedVersion"]) is int
    assert trial["conflict"]==409 and trial["observedVersion"]==4
    assert trial["finalFocus"]=="preview-latest" and trial["unchangedDraft"]=="79.5"
    assert [k["region"] for k in trial["keyEvidence"]]==["differences","snapshot"]
    for k in trial["keyEvidence"]:
        check_targets(k, trial["observedVersion"])
        assert type(k["down"]) is int and k["initial"][0]==k["down"]==0 and k["initial"][-1] is True
        assert k["afterEnd"]==k["final"] and k["final"][-1] is True
        pos,height,visible=k["final"][:3]
        assert pos>0 and abs(height-visible-pos)<=1
        assert k["last"]["visible"] is True and 0<k["last"]["top"]<k["last"]["bottom"]<=568
        assert sha256((HERE/"conflict/keys"/(k["region"]+".png")).read_bytes()).hexdigest()==k["sha256"]
    result = get("drill/review.json")
    assert result["study"]==get("drill/study.json")
    assert result["study"]["mode"]=="drill" and result["study"]["jarSha256"]==JAR
    assert result["reviewToolMatchesOriginal"] is True and result["reviewToolSha256"]==result["study"]["toolSha256"]
    assert result["study"]["fixtureSha256"]==keys["fixture"]
    assert result["manualMinusWeeklySeconds"] == result["legacyManualMinusWeeklySeconds"] == {}
    assert [r["task"] for r in result["attempts"]]==["P01-X","P01-Y","P02-X","P02-Y"]
    for index, row in enumerate(result["attempts"], 1):
        assert row["status"]=="drill" and type(row["attempt"]) is int and row["attempt"]==index
        assert all(row[k] is True for k in ("proposedCorrect","savedCorrect","originalIntact"))
        assert len(row["added"])==3 and row["first"] is False and row["eligible"] is False and "totalNs" not in row
        events = [json.loads(line) for line in (HERE/f"drill/{index:03d}.jsonl").read_text(encoding="utf8").splitlines()]
        assert [event["event"] for event in events]==["start","simulated","readback"]
        start, sim, readback=events
        assert start["study"]==result["study"] and type(start["number"]) is int and start["number"]==index and start["task"]==row["task"]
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
    assert preflight["ready"] is True and preflight["usesBrowserDirectory"] is True and preflight["files"]==397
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
        assert report["requestedChannel"]=="chromium" and report["isolatedBrowserPath"] is True
        assert report["python"]=="3.12.8" and report["playwright"]=="1.58.0" and report["pytest"]=="8.3.4"
        rows = {case["case"]:case["state"] for case in report["cases"]}
        assert rows.keys()==after[name]["tests"].keys() and len(rows)==len(report["cases"])
        assert set(rows.values()) <= {"passed","failure","error","skipped"}
        assert type(report["returnCode"]) is int and type(report["complete"]) is bool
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
    assert delta=={"test_class_name_length_blocks_writes_until_corrected[#new-class-side-POST]",
                   "test_class_name_length_blocks_writes_until_corrected[#rename-class-PATCH]"}
    assert sum(counts.values())==398 and counts["node","passed"]==3
    summary = get("confirmed/summary.json")
    assert all(type(summary[k]) is int for k in ("cases","passed","nodePassed","nodeCases","browserPassed","browserCases"))
    assert all(type(n) is int for n in summary["suites"].values())
    assert summary["failures"]==failures and summary["sha256"]==JAR
    assert summary["sourceSHA256"]==get("rebuild.json")["sourceZipSha256"]
    assert summary["suites"]=={n:len(group["tests"]) for n,group in after.items()}
    assert summary["cases"]==sum(counts.values())
    assert summary["nodePassed"]==counts["node","passed"]==summary["nodeCases"]==3
    assert summary["passed"]==counts["browser fixture","passed"]+3
    assert summary["browserPassed"]==counts["browser fixture","passed"] and summary["browserCases"]==395
    reruns = set()
    for f in (HERE/"confirmed/recheck").glob("*/*.json"):
        assert f.stem in failures
        if set(inspect(get(f),f.stem).values())=={"passed"}:
            reruns.add(f.stem)
    assert failures.keys()==reruns==set(summary["successfulSeparateRechecks"])
    candidate_hash=JAR
    for name in ("score_editor_ui_test","directory_flow_test"):
        data=get(f"candidate/{name}.json")
        assert data["sha256"]==candidate_hash and data["complete"] is True
        assert len(data["cases"])==len(after[name]["tests"])
        assert set(after[name]["tests"])=={r["case"] for r in data["cases"] if r["state"]=="passed"}
    print("Full run",dict(counts),"separate successful reruns",sorted(reruns))


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run without -O")
    check_build()
    assert get("samples.json")["jarSha256"]==JAR
    live = (HERE/"live.md").read_text(encoding="utf8")
    assert JAR in live and "8.4.11" in live and "326 / 323 次" in live
    assert "回放 2 个文件" in live and "326 次已确认的学期写入及其教务记录，缺失 0 次，重复 0 次" in live
    assert "全部 46 张业务表的定义和 953 行数据与停写后的源库一致" in live
    assert "当前成绩为 74 分，原成绩快照仍为 42 分" in live
    print("PASS recovery report fields (no database connections)")
    check_classes()
    check_geometry()
    check_landscape()
    check_keys_and_trial()
    check_visuals()
    check_original()
    subprocess.run([sys.executable,"-B","-X","utf8",str(HERE/"race/run.py"),"--verify",
                    "--samples",str(HERE/"race/samples.json")],check=True)
    check_tests()
    for folder, name in [(HERE,"java_check.py"), (HERE,"classify.py"), (HERE,"verify_samples.py"),
                         (HERE/"mixed","verify.py"), (HERE,"verify_rejections.py"), (HERE,"check_types.py"), (HERE/"comparison","verify.py"), (PREV,"verify_round.py")]:
        subprocess.run([sys.executable,"-B","-X","utf8",name],cwd=folder,check=True)
    print("PASS R19 offline records and earlier evidence")
