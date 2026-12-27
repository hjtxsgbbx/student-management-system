"""Read the stored routing observations. Keep failures, never retry here."""
import json
from hashlib import sha256
from pathlib import Path
import sys

BASE = Path(__file__).resolve().parent


def check_minimal(root):
    rows = json.loads((root/"results.json").read_text(encoding="utf8"))
    assert rows["channel"]=="chromium" and rows["playwright"]=="1.58.0"
    assert len(rows["trials"])==24
    for mode in ("replace","fixed"):
        trials = [r for r in rows["trials"] if r["mode"]==mode]
        assert [r["round"] for r in trials]==list(range(1,13))
        for trial in trials:
            assert len(trial["received"])==4
            assert trial["sent"] == [v for v in trial["received"] if v!="direct"]
            assert all(v in (str(i),"direct") for i,v in enumerate(trial["received"],1))
        n = sum(r["received"].count("direct") for r in trials)
        print(mode,n,"direct of 48")
        if mode=="fixed":
            assert n==0, "Persistent page route missed an interception"
        if root == BASE/"routing":
            assert n=={"replace":7,"fixed":0}[mode]


def check_receipts(root):
    report = json.loads((root/"results.json").read_text(encoding="utf8"))
    if root == BASE/"receipt":
        assert report["script"]==sha256((root/"run.py").read_bytes()).hexdigest()
    assert report["lock"]["jar"]==json.loads((BASE/"rebuild.json").read_text(encoding="utf8"))["jarSha256"]
    assert report["lock"]["test"]==sha256((BASE/"baseline/schedule_ui_test.py").read_bytes()).hexdigest()
    assert len(report["rounds"])==8
    misses = {"two_once":0,"persistent":0}
    for i,r in enumerate(report["rounds"]):
        assert "probe_error" not in r and r["mode"]==("two_once" if i%2==0 else "persistent")
        assert r["registrations"]==(2 if i%2==0 else 1) and r["index"]==i
        assert r["readback"]==dict(course_records=2,children=1,states=["OFFICE","REJECTED"],
                                    old_unchanged=True,correct_child=True,classes=0)
        first, mock, actual = r["browser_post"]
        assert first["http"]==409 and not first["already_applied"] and mock["already_applied"] and mock["http"]==409
        assert actual["http"]==200 and r["hits"]==r["finished"]
        if r["hits"]==[1,2]:
            assert r["assertion"]=="pass" and actual["empty_object"] and not actual["has_id"]
            assert "提交结果待核实" in r["ui"] and "已提交新申请" not in r["ui"]
            upstream, = r["upstream"]
            assert upstream["id_matches_child"] and upstream["status"]=="OFFICE" and upstream["http"]==200
        else:
            misses[r["mode"]] += 1
            assert r["hits"]==[1] and not r["upstream"]
            assert r["assertion"]=={"kind":"AssertionError","line":1479}
            assert not actual["empty_object"] and actual["id_matches_child"] and actual["status"]=="OFFICE"
            assert "已提交新申请" in r["ui"] and "提交结果待核实" not in r["ui"]
    print("Missed second interception",misses)
    assert misses["persistent"] == 0, "Missed a persistent response interception"
    if root==BASE/"receipt":
        assert misses=={"two_once":4,"persistent":0}


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Do not use -O")
    if len(sys.argv) not in (1,3):
        raise SystemExit("python verify_routing.py [MINIMAL_DIR RECEIPT_DIR]")
    check_minimal(Path(sys.argv[1]) if len(sys.argv)>1 else BASE/"routing")
    check_receipts(Path(sys.argv[2]) if len(sys.argv)>1 else BASE/"receipt")
    print("PASS recorded route behavior and eight request readbacks checked.")
