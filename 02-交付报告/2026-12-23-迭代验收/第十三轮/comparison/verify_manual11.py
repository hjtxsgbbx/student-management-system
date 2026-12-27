"""离线复算四条路线、重建探针和 320 像素键盘记录。仅需 Python 3.10+ 标准库。"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from struct import unpack


MODES = ("common-split", "common-retry", "paired-new", "paired-retry")
GOAL = [("2038-01-04", "09:00", "10:30"), ("2038-01-11", "10:30", "12:00"),
        ("2038-01-18", "14:00", "15:30"), ("2038-01-25", "15:00", "16:30")]
MINUTES = [540, 630, 840, 900]
PHASES = ("teacher", "office", "teacher-readback", "student-readback")
OLD_JAR = "48346023f0db1f2a590bbfe2b53b20f1716578df40e0155607163f90009fba1c"
NEW_JAR = "5f8457454ccfb1d54ba63033654f1516725970a8e5bc5ea441a1f37b421a973c"
AMENDED = "四周实验课，时间与教室已核对。"
APPROVE = "已核对时间及教室，同意补课。"
MEMO = ("08a-focus", "08-reason", "08b-settled")
FRAMES = ("01-trigger", "02-adjust", "03-week3", "04-week4", "05-check", "06-back", "07-heading",
          *MEMO, "09-send", "10-cancel", "11-edit", "12-retained", "13-receipt")


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def minutes(t):
    return 60 * int(t[:2]) + int(t[3:5])


def projected(rows):
    return sorted((s["date"], s["start"].removesuffix(":00") if len(s["start"]) == 8 else s["start"],
                   s["end"].removesuffix(":00") if len(s["end"]) == 8 else s["end"]) for s in rows)


def check_rows(rows):
    assert len(rows) == 4 and projected(rows) == GOAL
    for row in rows:
        assert row["courseId"] == "crs_01" and row["roomId"] == "rm_a"
        assert row.get("kind", "CLASS") == "CLASS"


def check_terms(item, *, previous=False):
    task = item["task"]
    assert task["term"]["requireApproval"] and not task["term"]["allowConflict"]
    assert all(r["start"] == "09:00" and r["end"] == "10:30" for r in task["original"])
    assert [r["date"] for r in task["original"]] == [d for d, _, _ in GOAL]
    check_rows(task["goal"])
    assert item["start"]["teacher"] == "/campus/requests?view=inbox&requestId=" + item["parent"]
    assert all(s["status"] == 200 for s in item["controls"] + item["network"])
    assert not item["errors"] and item["passed"] is (not previous)
    changes = [s for s in item["controls"] if s["method"] != "GET"]
    assert all(s["stage"] == "setup" for s in changes)
    assert [s["path"] for s in changes] == ["academic/policies", "academic/requests",
            f"academic/requests/{item['parent']}/decision", "schedule/sessions"]
    assert changes[0]["payload"] == task["term"] and changes[3]["payload"]["rows"] == task["occupied"]
    assert changes[1]["payload"]["weeklyStarts"] == [540] * 4 and changes[2]["payload"]["action"] == "REJECT"
    used = [r for r in item["baseline"] if r["date"] in [d for d, _, _ in GOAL]]
    assert projected(used) == projected(task["occupied"])
    assert all(r["kind"] == "CLASS" and r["roomId"] == "rm_a" and r["courseId"] == "crs_02" for r in used)
    before, = item["audit"][0]["records"]
    assert before["status"] == "REJECTED" and before["request_id"] == item["parent"]
    assert before["reason"] == changes[1]["payload"]["reason"] and before["decision"] == changes[2]["payload"]["note"]
    assert projected(before["weeklySlots"]) == projected(task["original"])
    assert all(r["roomId"] == "rm_a" for r in before["weeklySlots"])
    for snapshot in item["audit"]:
        assert snapshot["existingIntact"]
        parent, = [r for r in snapshot["records"] if r["request_id"] == item["parent"]]
        assert all(parent[k] == v for k, v in before.items())
    audit = {k: v for k, v in before.items() if k not in ("request_id", "submitted_at", "decided_at")}
    start = dict(item["start"], teacher="/campus/requests?view=inbox&requestId=parent")
    baseline = sorted(json.dumps({k: v for k, v in s.items() if k != "sessionId"}, sort_keys=True)
                      for s in item["baseline"])
    return task, audit, start, baseline, item["memberIds"]


def check_windows(item):
    task = item["task"]
    busy = task["occupied"]
    expected = [(2, 540, 630), (3, 360, 840), (4, 360, 900)]
    paired = item["mode"].startswith("paired-")
    if paired:
        expected += [(1, 630, 990), (2, 720, 990)]
    assert [(s["date"], minutes(s["start"]), minutes(s["end"])) for s in busy] == [
        (GOAL[i - 1][0], a, b) for i, a, b in expected]
    assert all(s["roomId"] == "rm_a" and s["courseId"] == "crs_02" for s in busy)

    def free(day, t):
        return not any(s["date"] == day and t < minutes(s["end"]) and t + 90 > minutes(s["start"])
                       for s in busy)

    assert all(free(day, t) for t, (day, _, _) in zip(MINUTES, GOAL, strict=True))
    assert [i for i, (day, _, _) in enumerate(GOAL, 1)
            if not any(free(day, t) for t in range(360, 721, 15))] == [3, 4]
    requests = [e for e in item["network"] if e["path"] == "/api/schedule/suggestions"]
    attempts = {"common-split": [(0, 540, 2), (2, 840, 2)], "paired-new": [(0, 720, 4)],
                "probe": [(0, 540, 4)], "keys": [(0, 540, 4)] * 3}
    expected = attempts.get(item["mode"], [(0, 540, 4)] * 2)
    for event, query in zip(requests, expected, strict=True):
        plan, sent = event["result"], event["payload"]
        start = minutes(sent["slot"]["start"])
        assert event["method"] == "POST" and plan["approvalRequired"]
        assert sent["slot"]["courseId"] == "crs_01" and minutes(sent["slot"]["end"]) == start + 90
        assert sent["slot"]["roomId"] == "rm_a" and plan["weeks"] == sent["weeks"]
        offset = [d for d, _, _ in GOAL].index(sent["slot"]["date"])
        assert (offset, start, plan["weeks"]) == query
        days = GOAL[offset:offset + plan["weeks"]]
        assert plan["conflictWeeks"] == [i for i, (day, _, _) in enumerate(days, 1) if not free(day, start)]
        grid = plan["roomTimeline"]
        assert sorted(minutes(s["start"]) for s in grid) == list(range(start - 180, start + 181, 15))
        for window in grid:
            t = minutes(window["start"])
            assert minutes(window["end"]) == t + 90
            assert window["conflictWeeks"] == [i for i, (day, _, _) in enumerate(days, 1) if not free(day, t)]
        if item["mode"] == "paired-new":
            assert start == 720
            assert [min((t for t in range(540, 901, 15) if free(day, t)), key=lambda t: (abs(720-t), -t))
                    for day, _, _ in GOAL] == MINUTES


def recalc(item):
    actions, events = item["ui"], item["network"]
    assert all(s["completed"] and s["n"] == i and s["phase"] in PHASES for i, s in enumerate(actions, 1))
    for event in events:
        assert 1 <= event["action"] <= len(actions) and event["method"] in ("GET", "POST")
        assert event["phase"] == actions[event["action"] - 1]["phase"]
        assert event["role"] == event["phase"].split("-")[0]
        assert event["path"].startswith(("/api/academic", "/api/schedule"))
        if event["path"] == "/api/schedule/sessions":
            assert event["payload"]["preview"] and not event["result"]["saved"]
    result = {}
    for scope in (*PHASES, "save", "all"):
        included = PHASES[:2] if scope == "save" else PHASES if scope == "all" else [scope]
        a = [s for s in actions if s["phase"] in included]
        r = [s for s in events if s["phase"] in included]
        result[scope] = dict(actions=len(a), requests=len(r), posts=sum(s["method"] == "POST" for s in r))
    assert result == item["totals"]
    return result


def check_delivery(item):
    retry = item["mode"].endswith("retry")
    split = item["mode"] == "common-split"
    batches = [GOAL[:2], GOAL[2:]] if split else [GOAL]
    for field in ("preview", "review"):
        for lines, rows in zip(item[field], batches, strict=True):
            for n, (line, (day, start, end)) in enumerate(zip(lines, rows, strict=True), 1):
                assert all(x in line for x in [f"第 {n} 周", day, start + "–" + end, "明德楼 302"])
    if retry:
        assert ["手动调整" in line for line in item["preview"][0]] == [False, False, True, True]
        assert all(day in item["blocked"] for day, _, _ in GOAL[2:])
    previews = [e for e in item["network"] if e["path"] == "/api/schedule/sessions"
                and not e["result"]["conflicts"]]
    for preview, batch in zip(previews, batches, strict=True):
        assert projected(preview["payload"]["rows"]) == batch
        assert preview["result"]["approvalRows"] == list(range(1, len(batch) + 1))
    submitted = [s for s in item["network"] if s["path"] == "/api/academic/requests"]
    decisions = [s for s in item["network"] if s["path"].endswith("/decision")]
    assert len(submitted) == len(decisions) == (2 if split else 1)
    assert [t for s in submitted for t in s["payload"]["weeklyStarts"]] == MINUTES
    assert {s["payload"]["reason"] for s in submitted} == {AMENDED}
    ids = [s["result"]["id"] for s in submitted]
    for send, decision, batch in zip(submitted, decisions, batches, strict=True):
        assert send["method"] == decision["method"] == "POST"
        assert send["role"] == "teacher" and decision["role"] == "office"
        assert projected([send["payload"]["slot"]]) == batch[:1]
        assert send["payload"]["weeklyStarts"] == [minutes(start) for _, start, _ in batch]
        assert send["payload"].get("retryOf") == (item["parent"] if retry else None)
        assert send["result"]["status"] == "OFFICE"
        assert decision["path"] == "/api/academic/requests/" + send["result"]["id"] + "/decision"
        assert decision["payload"] == dict(action="APPROVE", version=1, note=APPROVE)
        assert decision["result"]["status"] == "APPROVED"
    assert len(set(ids + [item["parent"]])) == len(ids) + 1
    snapshots = item["audit"]
    pending = [s for s in snapshots if s["afterAction"] == submitted[-1]["action"]]
    assert pending and {r["request_id"] for r in pending[-1]["records"] if r["status"] == "OFFICE"} == set(ids)
    for s in snapshots:
        sent = sum(e["action"] <= s["afterAction"] for e in submitted)
        done = sum(e["action"] <= s["afterAction"] for e in decisions)
        assert done <= sent and len(s["records"]) == 1 + sent
        for j, rid in enumerate(ids[:sent]):
            rec, = [r for r in s["records"] if r["request_id"] == rid]
            assert rec["status"] == ("APPROVED" if j < done else "OFFICE")
            assert rec["decision"] == (APPROVE if j < done else None) and rec["reason"] == AMENDED
            assert rec.get("retryOf") == (item["parent"] if retry else None)
            assert projected(rec["weeklySlots"]) == batches[j]
        count = done * (2 if split else 4)
        assert projected(s["added"]) == GOAL[:count]
    if split:
        assert any(len(s["added"]) == 2 for s in snapshots)
    check_rows(snapshots[-1]["added"])
    for snap in snapshots[-2:]:
        assert {r["request_id"] for r in snap["records"] if r["status"] == "APPROVED"} == set(ids)
        approved = [r for r in snap["records"] if r["status"] == "APPROVED"]
        assert all(r.get("retryOf") == (item["parent"] if retry else None) for r in approved)
        check_rows([dict(row, courseId=r["course_id"]) for r in approved for row in r["weeklySlots"]])
    assert [snap["role"] for snap in snapshots[-2:]] == ["office", "teacher"]
    assert snapshots[-2]["added"] == snapshots[-1]["added"]
    assert len(item["attendance"]) == 4 and len(set(item["memberIds"])) == 8
    sessions = {s["sessionId"]: s["date"] for s in snapshots[-1]["added"]}
    assert len(sessions) == 4 and not set(sessions).intersection(r["sessionId"] for r in item["baseline"])
    assert {s["session"]: s["date"] for s in item["attendance"]} == sessions
    assert all(s["ids"] == item["memberIds"] for s in item["attendance"])
    for role in ("teacher", "student"):
        result = item["readback"][role]
        check_rows(result["rows"])
        for (day, start, end), line in zip(GOAL, result["visible"], strict=True):
            assert all(x in line for x in [day, start + "–" + end, "李明", "JavaWeb 应用开发", "明德楼 302"])
    return submitted[0]["payload"]["reason"], decisions[0]["payload"]["note"]


def keyboard(item, *, previous=False):
    steps = item["steps"]
    assert tuple(s["name"] for s in steps) == FRAMES
    assert item["screenshots"] == [s["shot"] for s in steps] == [f"keys-{label}.png" for label in FRAMES]
    expected = [[label, ["inside", "outlineInside", "hit9"]] for label in MEMO] if previous else []
    assert item["issues"] == expected
    assert len({r["text"] for r in steps if r["interactive"]}) == 11
    assert [s["text"] for s in steps[10:13]] == ["确认重新送审", "取消", "修改手动时段"]
    assert steps[-2]["value"] == "14:00" and steps[-1]["text"] == "查看新申请"
    assert [s["value"] for s in steps[7:10]] == ["四周实验课，请核对教室", AMENDED, AMENDED]
    assert item["keys"][steps[7]["throughKey"]:steps[8]["throughKey"]] == ["Control+a", "insert_text " + AMENDED]
    assert steps[8]["throughKey"] == steps[9]["throughKey"]
    assert item["keys"][steps[-1]["throughKey"]:] == ["Enter"]
    for s in steps:
        assert s["viewport"] == [320, 820] and s["ring"] > 0 and len(s["hits"]) == 9
        assert all(s[k] for k in ("focus", "focusVisible", "noOverflow", "toastClear"))
        assert all(t["overlap"] == 0 for t in s["toast"])
        if s["interactive"]:
            assert min(s["width"], s["height"]) >= 24
        frame = s["clientArea"]
        assert 0 <= frame["left"] < frame["right"] <= 320 and 0 <= frame["top"] < frame["bottom"] <= 820
        margin = min(s["x"] - frame["left"], s["y"] - frame["top"],
                     frame["right"] - s["x"] - s["width"], frame["bottom"] - s["y"] - s["height"])
        assert s["inside"] == (margin >= 0) and s["outlineInside"] == (margin >= s["ring"])
        hits = sum(h is True for h in s["hits"])
        assert s["hit9"] == (hits == 9)
        if s["name"] in MEMO:
            assert s["tag"] == "TEXTAREA" and s["text"] == "申请理由"
            bottom = frame["bottom"] - s["y"] - s["height"]
            print("before" if previous else "after", s["name"], f"bottom={bottom:.2f}px", f"hits={hits}/9")
        if previous and s["name"] in MEMO:
            assert s["y"] + s["height"] > frame["bottom"] and hits < 9
        else:
            assert hits == 9 and margin >= s["ring"]
    assert all(not s["added"] for s in item["audit"])
    assert [len(s["records"]) for s in item["audit"]] == [1, 1, 2]
    sent, = [e for e in item["network"] if e["path"] == "/api/academic/requests"]
    rec, = [s for s in item["audit"][-1]["records"] if s["status"] == "OFFICE"]
    assert sent["result"]["id"] == rec["request_id"] and sent["result"]["status"] == "OFFICE"
    assert sent["payload"]["retryOf"] == rec["retryOf"] == item["parent"]
    assert sent["payload"]["weeklyStarts"] == MINUTES and sent["payload"]["reason"] == rec["reason"] == AMENDED
    check_rows([dict(row, courseId=rec["course_id"]) for row in rec["weeklySlots"]])


def read_result(root, summary, mode, *, previous=False):
    path = root / (mode + ".json")
    rec = summary["results"][mode]
    assert digest(path) == rec["sha256"]
    item = load(path)
    assert item["mode"] == mode and rec["passed"] == item["passed"]
    assert rec["issues"] == item.get("issues") and rec["totals"] == item.get("totals")
    start = check_terms(item, previous=previous)
    check_windows(item)
    counts = {"keys": 15, "probe": 1, "common-split": 6, "paired-new": 4}
    assert len(set(item["screenshots"])) == len(item["screenshots"]) == counts.get(mode, 5)
    for file in item["screenshots"]:
        assert Path(file).name == file and file.startswith(mode + "-") and file.endswith(".png")
        data = (root / file).read_bytes()
        assert data.startswith(b"\x89PNG\r\n\x1a\n") and data[-8:-4] == b"IEND"
        if mode == "keys":
            assert unpack(">II", data[16:24]) == (320, 820)
    if mode == "keys":
        keyboard(item, previous=previous)
    return item, start


def main():
    if not __debug__:
        raise RuntimeError("需启用断言")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, nargs="?", default=Path(__file__).resolve().parent)
    parser.add_argument("--jar", type=Path)
    parser.add_argument("--before-jar", type=Path)
    args = parser.parse_args()
    root = args.root
    summary = load(root / "manual.json")
    old = load(root / "before" / "manual.json")
    assert old["jarSha256"] == OLD_JAR and summary["jarSha256"] == NEW_JAR
    assert old["scriptSha256"] == summary["scriptSha256"] == digest(Path(__file__).with_name("manual11.py"))
    assert old["fixture"] == summary["fixture"] and old["edge"] == summary["edge"]
    assert old["keyboardViewport"] == summary["keyboardViewport"] == dict(width=320, height=820)
    assert old["viewport"] == summary["viewport"] == dict(width=1366, height=900)
    assert all(s["humanAttempts"] == 0 and s["humanMinutes"] is None for s in (old, summary))
    assert set(old["results"]) == {"keys"} and not old["passed"] and not old["complete"]
    assert set(summary["results"]) == set((*MODES, "probe", "keys"))
    if args.jar:
        assert summary["jarSha256"] == digest(args.jar)
    if args.before_jar:
        assert old["jarSha256"] == digest(args.before_jar)
    assert summary["passed"] and summary["complete"]
    before, prior_start = read_result(root / "before", old, "keys", previous=True)
    print("mode teacher office teacher-readback student-readback save all (actions/requests)")
    starts, notes = {}, set()
    for mode in (*MODES, "probe", "keys"):
        item, starts[mode] = read_result(root, summary, mode)
        if mode == "keys":
            assert prior_start == starts[mode] and item["keys"] == before["keys"]
            for a, b in zip(before["steps"], item["steps"], strict=True):
                for field in ("tag", "name", "text", "throughKey", "interactive", "clientArea"):
                    assert a[field] == b[field]
            continue
        total = recalc(item)
        assert total == summary["results"][mode]["totals"]
        if mode == "probe":
            assert not item["audit"][-1]["added"] and "没有可用时段" in item["blocked"]
            assert len(item["audit"][-1]["records"]) == 1
            assert all(day in item["blocked"] for day, _, _ in GOAL[2:])
            assert all(e["path"] != "/api/academic/requests" for e in item["network"])
            print(mode, f'{total["all"]["actions"]}/{total["all"]["requests"]}', "(no submission)")
            continue
        notes.add(check_delivery(item))
        print(mode, *(str(total[k]["actions"]) + "/" + str(total[k]["requests"]) for k in (*PHASES, "save", "all")))
    assert starts["common-split"] == starts["common-retry"] == starts["probe"] == starts["keys"]
    assert starts["paired-new"] == starts["paired-retry"] and len(notes) == 1
    print("PASS matching inputs, original receipt, previews, approval outcomes, four timetable entries and rosters")
    print("PASS", len(before["keys"]), "keyboard operations per build,", len(FRAMES), "frames, expected old failure")
    print("PASS", summary["jarSha256"])


if __name__ == "__main__":
    main()
