"""Check saved browser evidence with Python's standard library. No browser, JVM, or writes."""
import argparse
from datetime import date, time, timedelta
from hashlib import sha256
import json
from pathlib import Path
from urllib.parse import urlsplit
from zipfile import ZipFile


OLD = "16ea471955efb4824143347e4dd81d7d12316973782249d2cab8bfd96dca730c"
NEW = "5f8457454ccfb1d54ba63033654f1516725970a8e5bc5ea441a1f37b421a973c"
CLOCK = "/api/schedule/clock"
SUBMIT = "/api/academic/requests"
STAGES = ["expired", "offline", "missing-today", "missing-localTime"]


def check_run(root, mode, jar):
    folder = root / mode
    data = json.loads((folder / "results.json").read_text(encoding="utf-8"))
    old = mode == "baseline"
    resubmit = mode == "resubmit"
    assert data["mode"] == mode and data["jar"] == (OLD if old else NEW)
    assert data["origin"].startswith("http://127.0.0.1:") and not data["pageErrors"]
    assets = {urlsplit(a["url"]).path: a["sha256"] for a in data["assets"]}
    assert set(assets) == ({"/academic.js"} if resubmit else {"/weekly-planner.js", "/schedule.js"})
    if jar:
        assert sha256(jar.read_bytes()).hexdigest() == data["jar"]
        with ZipFile(jar) as z:
            for path, digest in assets.items():
                assert sha256(z.read("BOOT-INF/classes/static" + path)).hexdigest() == digest

    day = date.fromisoformat(data["day"])
    tomorrow = str(day + timedelta(days=1))
    expected_changes = [] if resubmit else ["/api/schedule", "/api/schedule/suggestions"]
    assert [i["path"] for i in data["injections"]] == expected_changes
    for i in data["injections"]:
        assert i["original"]["today"] == str(day) and set(i["keys"]) == {"today", "localTime"}
        assert i["injected"] == {"today": str(day - timedelta(days=1)), "localTime": "23:59:50"}

    network = data["network"]
    assert all(r["url"].startswith(data["origin"] + "/") and urlsplit(r["url"]).path == r["path"]
               for r in network)
    assert sum(r["path"] == SUBMIT for r in network) == 1
    previews = [r for r in network if r["path"] == "/api/schedule/sessions"]
    assert [r["body"]["rows"][0]["date"] for r in previews] == (
        [str(day)] if old else [tomorrow] if resubmit else [str(day), tomorrow])
    for r in previews:
        assert r["method"] == "POST" and r["body"]["preview"] is True and r["status"] == 200
        assert len(r["body"]["rows"]) == 2 and r["body"]["rows"][0]["start"] == "00:00"
        assert not r["response"]["saved"] and r["response"]["approvalRows"] == [1, 2]

    before = data["before"]
    assert before["total"] == len(before["ledger"]) == int(resubmit) and before["sessions"]
    if resubmit:
        assert before["ledger"][0]["request_id"] == data["rejectedId"]
        assert before["ledger"][0]["status"] == "REJECTED"
    expected = ["expired"] if old else STAGES + ["retry"]
    assert [s["phase"] for s in data["observations"]] == expected
    shots = set(expected) | {r["phase"] for r in previews}
    if not old:
        shots.update({"teacher", "admin"})
    for shot in shots:
        assert (folder / (shot + ".png")).read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    faults = {f["phase"]: f for f in data.get("faults", [])}
    assert set(faults) == (set() if old else set(STAGES if resubmit else STAGES[1:]))
    for state in data["observations"]:
        phase = state["phase"]
        records = [r for r in network if r["phase"] == phase]
        assert state["elapsedSample"] == data["frozenSample"] and state["busy"] is None
        assert state["readback"]["sessions"] == before["sessions"]
        if phase != "retry":
            assert state["reason"] == data["reason"] and state["canEdit"] and state["canSend"]
            assert state["readback"]["ledger"] == before["ledger"]
            assert state["readback"]["total"] == before["total"]
        if old:
            assert [(r["method"], r["path"], r["status"]) for r in records] == [("POST", SUBMIT, 409)]
            assert records[0]["response"]["error"] == "APPLICATION_CHANGED"
            assert records[0]["body"]["slot"] == previews[0]["body"]["rows"][0]
            continue

        assert [(r["method"], r["path"]) for r in records] == (
            [("GET", CLOCK), ("POST", SUBMIT)] if phase == "retry" else [("GET", CLOCK)])
        clock = records[0]
        if phase != "retry":
            assert state["focused"] == ("SPAN" if resubmit else "BUTTON")
            assert ("已开始" if phase == "expired" else "未能核对学校时间") in state["message"]
        if phase == "offline":
            assert clock["status"] is None and clock["failure"] and faults[phase]["action"] == "abort"
            continue
        assert clock["status"] == 200
        current = clock["response"]
        if phase.startswith("missing-"):
            original = faults[phase]["original"].copy()
            del original[phase.removeprefix("missing-")]
            assert current == original == faults[phase]["injected"]
        elif phase == "expired" and resubmit:
            assert current == faults[phase]["injected"] == {"today": tomorrow, "localTime": "00:00:00"}
        else:
            assert current["today"] == str(day) and time.fromisoformat(current["localTime"]) >= time.min
        if phase != "retry":
            continue
        assert state["focused"] == "A" and "已提交" in state["message"]
        assert [b["path"] for b in data["busyClicks"]] == [CLOCK, SUBMIT]
        assert all(b["disabled"] and b["ariaBusy"] and b["hit"] and b["clicks"] == 2
                   for b in data["busyClicks"])
        post = records[1]
        assert post["status"] == 200 and post["response"]["status"] == "OFFICE"
        assert post["body"]["slot"] == previews[-1]["body"]["rows"][0]
        assert post["body"]["weeklyStarts"] == [0, 0] and post["body"]["reason"] == data["reason"]
        after = data["refreshed"]
        assert after["sessions"] == before["sessions"] and after["ledger"] == state["readback"]["ledger"]
        assert len(after["ledger"]) == after["total"] == before["total"] + 1
        pending, = [item for item in after["ledger"] if item["status"] == "OFFICE"]
        assert [i for i in after["ledger"] if i != pending] == before["ledger"]
        assert pending["request_id"] == post["response"]["id"] != data["rejectedId"]
        assert pending.get("retryOf") == post["body"].get("retryOf") == data["rejectedId"]
        assert pending["reason"] == data["reason"] and pending["course_id"] == data["courseId"]
        assert [w["date"] for w in pending["weeklySlots"]] == [tomorrow, str(day + timedelta(days=8))]
    print("PASS", mode, "Edge", data["edge"], "screenshots", len(shots), "ledger",
          before["total"], "->", data["observations"][-1]["readback"]["total"])
    return previews[0]["body"]


def main():
    if not __debug__:
        raise RuntimeError("Run without -O so assertions are active")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument("--old", type=Path)
    parser.add_argument("--new", type=Path)
    args = parser.parse_args()
    manifest = args.root / "SHA256SUMS"
    if manifest.is_file():
        for line in manifest.read_text(encoding="utf-8").splitlines():
            digest, name = line.split("  ", 1)
            assert sha256((args.root / name).read_bytes()).hexdigest() == digest, name
        print("PASS SHA256SUMS")
    previous = check_run(args.root, "baseline", args.old)
    current = check_run(args.root, "candidate", args.new)
    assert previous == current, "Use the same school date and initial fixture for both runs"
    check_run(args.root, "resubmit", args.new)


if __name__ == "__main__":
    main()
