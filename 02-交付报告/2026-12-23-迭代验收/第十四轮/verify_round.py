"""Verify round 14 evidence offline and independently recheck the round 13 baseline."""
from hashlib import sha256
import json
from pathlib import Path
import re
from statistics import median
import subprocess
import sys

BASE = Path(__file__).resolve().parent
OLD = BASE.parent / "第十三轮"
JAR = "a2ff98822ab8c098831930274f74ec625b15f443c621381c5d2f651f9052d7cd"
SOURCE = "c5131e2e7a65dee6c6fd76d735cba401595970ba"


def read(file):
    return json.loads((BASE/file).read_text(encoding="utf8"))


def verify_archive_changes():
    rebuilt, repeat, handoff = (read(x) for x in ("rebuild.json","repeated.json","merge.json"))
    export = read("bundle-verified.json")
    assert rebuilt["jarSha256"] == rebuilt["rebuildSha256"] == repeat["tested"] == JAR
    assert rebuilt["commit"] == repeat["source"] == handoff["source"] == export["sourceCommit"] == SOURCE
    assert rebuilt["sourceZipSha256"] == repeat["zipSHA256"] == handoff["sourceSHA256"]
    assert export["fsck"] == "passed" and export["equalSourceBytes"] and not export["gitPrerequisites"]
    assert len(repeat["results"]) == 2 and repeat["sameArchive"] and repeat["sameAsTested"]
    assert all(x["sha256"] == JAR and not x["differentFromTested"] for x in repeat["results"])
    assert handoff["commits"] == 58 and handoff["clean"] and handoff["staticChecks"]
    assert handoff["byteIdentical"] == 274 and len(handoff["onlyLineEndings"]) == 123
    assert export["standaloneFiles"] == handoff["files"] == 397 and not handoff["different"]
    delta = read("delta.json")
    before, after = [dict(line.split("  ",1)[::-1] for line in
                          (p/"contents.sha256").read_text(encoding="utf8").splitlines()) for p in (OLD,BASE)]
    assert len(before) == len(after) == 564 and before.keys() == after.keys()
    changes = {k:[before[k],v] for k,v in after.items() if before[k] != v}
    assert changes == delta["jar"]["changes"] and len(changes) == 2
    for name in ("index.html", "library.css"):
        assert changes["BOOT-INF/classes/static/"+name] == delta["source"]["changes"]["backend/src/main/resources/static/"+name]
    assert set(delta["source"]["changes"]) == {"backend/src/main/resources/static/"+n for n in
                                               ("index.html","library.css")} | {"backend/tools/learning_ui_test.py"}
    assert delta["source"]["unchanged"] == 394 and delta["jar"]["unchanged"] == 562
    launches = read("launchers.json")
    assert launches["jarSHA256"] == read("drill/study.json")["jarSha256"] == JAR
    assert launches["returnCodes"] == dict.fromkeys(["Demo.cmd","Drill.cmd","Practice.cmd","Start.cmd"],0)
    assert launches["humanAttempts"] == 0 and launches["drillChecks"] == 4
    for i in range(1,5):
        entries = [json.loads(x) for x in (BASE/f"drill/{i:03d}.jsonl").read_text(encoding="utf8").splitlines()]
        assert entries[0]["study"] == read("drill/study.json")
        assert [e["event"] for e in entries] == ["start","simulated","readback"]


def verify_tests():
    java = read("JUnit.json")
    assert java["distribution"] == java["jar"] == JAR
    assert len(java["tests"]) == len({(x["group"],x["case"]) for x in java["tests"]}) == 435
    assert len({x["group"] for x in java["tests"]}) == 42
    assert "211 passed" in (BASE/"unit14.txt").read_text(encoding="utf8")
    smoke = (BASE/"smoke.txt").read_text(encoding="utf8")
    assert len(re.findall("^  PASS ",smoke,re.M)) == 92 and "通过 92 项，失败 0 项" in smoke
    routes = (BASE/"routes.md").read_text(encoding="utf8")
    rows = re.findall(r"^\| ([A-Z]+) \| (/[^ ]+) \| [^|]+ \| (2\d\d) \|",routes,re.M)
    assert JAR in routes and len(rows) == len(set((a,b) for a,b,_ in rows)) == 104
    environment = read("pinned/environment.json")
    assert environment["pytest"] == "8.3.4" and environment["playwright"] == "1.58.0"
    full, edge, shell = environment["observations"]
    assert full == {"channel":"chromium","error":"BrowserType.launch: spawn UNKNOWN"}
    assert edge["channel"] == "msedge" and shell["channel"] == "" and all(x["version"] for x in (edge,shell))
    startup = read("pinned/startup.json")
    assert {t["suite"]:t["count"] for t in startup if t["error"] == full["error"]} == {
        "learning_ui_test":47,"board_studio_ui_test":63}
    first = read("first-run/expected.json")
    assert not first["failures"] and first["suites"] == read(OLD/"first-run/expected.json")["suites"]
    assert len(first["suites"]) == 23 and sum(first["suites"].values()) == 389
    assert {p.stem for p in (BASE/"browser").glob("*.json")} == set(first["suites"])
    for suite, size in first["suites"].items():
        path = f"browser/{suite}.json"
        ids = {t["case"] for t in read(OLD/path)["cases"]}
        assert len(ids) == size
        targets = {path:"passed"}
        if suite in ("learning_ui_test", "board_studio_ui_test"):
            for env in ("chromium","shell","edge"):
                targets[f"pinned/{env}/{suite}.json"] = "error" if env == "chromium" else "passed"
        for source, expected in targets.items():
            doc = read(source)
            assert doc["sha256"] == JAR and doc["suite"] == suite
            assert doc["complete"] == (expected == "passed") == (doc["returnCode"] == 0)
            assert len(doc["cases"]) == size and {t["case"] for t in doc["cases"]} == ids
            assert all(t["state"] == expected for t in doc["cases"])
    pages = (BASE/"browser/page-evidence.md").read_text(encoding="utf8")
    assert "19 个场景" in pages and "25 个浏览器用例" in pages and JAR in pages


def verify_experiment():
    raw = read("preload/results.json")
    assert raw["candidateRestored"] and [b["kind"] for b in raw["batches"]] == ["baseline","candidate","candidate","baseline"]
    for name in ("baseline","candidate"):
        digest = sha256((BASE/"preload"/(name+".py")).read_bytes()).hexdigest()
        assert digest == raw[name+"Sources"]["tools/board_studio_ui_test.py"]
        timings = []
        for batch in raw["batches"]:
            if batch["kind"] != name:
                continue
            assert batch["unchanged"] and len(batch["trials"]) == 3
            for t in batch["trials"]:
                assert t["exit"] == 0 and len(t["cases"]) == 3 and all(c["state"] == "passed" for c in t["cases"])
                timings.append((t["endNs"]-t["startNs"])/1e6)
        print(name, "18/18, process median/max ms", round(median(timings),2), round(max(timings),2))


def check(folder, script, *args):
    subprocess.run([sys.executable, "-B", "-X", "utf8", str(folder/script), *args], cwd=folder, check=True)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run without -O")
    verify_archive_changes()
    verify_tests()
    verify_experiment()
    assert read("columns/evidence/results.json")["jarSha256"] == read("realboard/results.json")["jar"] == JAR
    assert read(OLD/"columns/evidence/results.json")["temporary"] == read("columns/evidence/results.json")["release"]
    for name in ("cards","list"):
        for w in (320,768,1280):
            path = f"views/after/{name}-{w}.png"
            assert (BASE/path).read_bytes() == (OLD/path).read_bytes()
    for group in ("columns","views","rotated","realboard","members","stories"):
        args = {"columns":["--require-fixed"],"rotated":["--strict"]}.get(group,[])
        check(BASE/group, "verify.py", *args)
    print("Rechecking historical evidence from round 13, no new database run.", flush=True)
    check(OLD,"verify_round.py")
    print("PASS R14: Java 435, tools 211, smoke 92, H2 routes 104, primary browser 389, headers, S08 and S13.")
