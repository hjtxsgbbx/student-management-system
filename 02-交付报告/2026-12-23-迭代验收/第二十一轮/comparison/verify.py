"""只读复核学序七条轨迹。Python 3.10+ 标准库即可，无须浏览器或服务器。"""
import argparse
from itertools import product
from pathlib import Path

from capture import (CAPTURE, FORWARD, HERE, HISTORY, LEGACY, MODES, TRIGGER,
                     check_privacy, digest, from_history, jar_hash)


VERIFIER = "b2db660daf6b23a3de815a83c24ca89895a3ff22155a56794c17240155fae3f1"
SUGGEST = "/api/schedule/suggestions"
PREVIEW = "/api/schedule/sessions"
SUBMIT = "/api/academic/requests"


def check_grid(item, ui):
    """按题设逐格判断四周的占用，枚举完整组合。B 从零用 12 点计偏移，重提用 9 点。"""
    task = item["task"]
    lookup, = [e for e in item["network"] if e["path"] == SUGGEST]
    sent, = [e for e in item["network"] if e["path"] == SUBMIT]
    center = dict(task["original"][0], start="12:00", end="13:30")
    assert lookup["payload"] == dict(kind="CLASS", slot=center, weeks=4)
    plan = lookup["result"]
    assert plan["weeks"] == 4 and plan["lastDate"] == ui.GOAL[-1][0]
    assert plan["approvalRequired"] and not plan["roomTooSmall"] and plan["enrolled"] == 8
    assert plan["today"] < ui.GOAL[0][0] and plan["suitableRooms"] > 0

    # 相邻课次端点相接不冲突。先从题设独立算出矩阵，再与服务端返回逐行比较。
    grid = range(540, 540 + 360 + 1, 15)
    blocked = {
        t: [i for i, (day, _, _) in enumerate(ui.GOAL, 1)
            if any(s["date"] == day and t < ui.minutes(s["end"]) and t + 90 > ui.minutes(s["start"])
                   for s in task["occupied"])]
        for t in grid
    }
    assert plan["conflictWeeks"] == blocked[720]
    assert sorted(ui.minutes(row["start"]) for row in plan["roomTimeline"]) == list(grid)
    for row in plan["roomTimeline"]:
        start = ui.minutes(row["start"])
        assert ui.minutes(row["end"]) == start + 90 and row["conflictWeeks"] == blocked[start]
    choices = [[t for t in grid if i not in blocked[t]] for i in range(1, 5)]
    shared = sum(not weeks for weeks in blocked.values())
    options = list(product(*choices))
    paired = item["mode"].startswith("paired-")
    assert (shared, len(options)) == ((0, 5) if paired else (1, 2375))
    origin = 720 if item["mode"] == "paired-new" else 540

    def cost(starts):
        shifts = [abs(t - origin) for t in starts]
        return (sum(t != origin for t in starts), max(shifts), sum(shifts),
                sum(a != b for a, b in zip(starts, starts[1:])), tuple(-t for t in starts))

    actual = tuple(sent["payload"]["weeklyStarts"])
    assert actual == min(options, key=cost) == tuple(ui.MINUTES)
    print(item["mode"], "origin", origin, "free/week", list(map(len, choices)),
          "shared", shared, "plans", len(options), "changed/max/total/switches", cost(actual)[:4])


def check_forward(item, ui):
    """新入口不经过手动补时，逐一核对真实页面动作、请求、审批记录及签到名单。"""
    task = item["task"]
    assert "核对后重提" in item["entry"] and TRIGGER in item["entry"]
    days = ["核对 " + day for day, _, _ in ui.GOAL]
    actions = [
        [TRIGGER, "填写申请理由", "确认重新送审"],
        ["打开申请审核", "填写办理意见", "通过"],
        ["打开课表", "刷新课表", *days],
        ["打开课表", "刷新课表", *days],
    ]
    assert [(s["phase"], s["action"]) for s in item["ui"]] == [
        (p, a) for p, group in zip(ui.PHASES, actions, strict=True) for a in group]
    events = item["network"]
    sent, = [e for e in events if e["path"] == SUBMIT]
    rid = sent["result"]["id"]
    assert rid and rid != item["parent"] and sent["result"]["status"] == "OFFICE"
    assert [(e["action"], e["method"], e["path"], e["query"]) for e in events] == [
        (1, "POST", SUGGEST, ""), (1, "POST", PREVIEW, ""),
        (3, "GET", "/api/schedule/clock", ""), (3, "POST", SUBMIT, ""),
        (4, "GET", "/api/academic", "page=1"), (6, "POST", f"{SUBMIT}/{rid}/decision", ""),
        (6, "GET", "/api/academic", "page=1"),
        *((n, "GET", "/api/schedule", "") for n in (7, 8, 13, 14)),
    ]
    check_grid(item, ui)
    preview, decision = events[1], events[5]
    handoff = dict(courseId="crs_01", revision=task["offering"]["expectedRevision"])
    assert preview["payload"] == dict(kind="CLASS", preview=True, rows=task["goal"], handoff=handoff)
    assert preview["result"]["approvalRows"] == [1, 2, 3, 4] and not preview["result"]["conflicts"]
    assert sent["payload"] == dict(kind="EXTRA", courseId="crs_01", reason=ui.AMENDED,
                                   retryOf=item["parent"], slot=task["goal"][0],
                                   weeklyStarts=ui.MINUTES, **task["offering"])
    assert decision["payload"] == dict(action="APPROVE", version=1, note=ui.APPROVE)
    assert decision["result"]["status"] == "APPROVED"

    for field in ("preview", "review"):
        lines, = item[field]
        for i, (line, (day, start, end)) in enumerate(zip(lines, ui.GOAL, strict=True), 1):
            assert all(s in line for s in (f"第 {i} 周", day, start + "–" + end, "明德楼 302"))
            assert "手动调整" not in line
            if field == "preview" and i > 1:
                assert f"延后 {ui.minutes(start) - 540} 分钟" in line

    snapshots = item["audit"]
    assert [(s["stage"], s["role"], s["afterAction"]) for s in snapshots] == [
        ("setup", "office", 0), ("teacher", "office", 1), ("teacher", "office", 3),
        ("office", "office", 6), ("office", "teacher", 6)]
    for snap in snapshots:
        submitted = snap["afterAction"] >= 3
        approved = snap["afterAction"] == 6
        assert len(snap["records"]) == 1 + int(submitted)
        if approved:
            ui.check_rows(snap["added"])
        else:
            assert not snap["added"]
        if submitted:
            rec, = [r for r in snap["records"] if r["request_id"] == rid]
            assert rec["status"] == ("APPROVED" if approved else "OFFICE")
            assert rec["decision"] == (ui.APPROVE if approved else None)
            assert rec["retryOf"] == item["parent"] and rec["reason"] == ui.AMENDED
            assert (rec["actor_id"], rec["actor_role"], rec["kind"]) == ("t_01", "TEACHER", "EXTRA")
            ui.check_rows([dict(s, courseId=rec["course_id"]) for s in rec["weeklySlots"]])
    assert snapshots[-2]["added"] == snapshots[-1]["added"]
    sessions = {s["sessionId"]: s["date"] for s in snapshots[-1]["added"]}
    assert len(sessions) == 4 and set(sessions).isdisjoint(r["sessionId"] for r in item["baseline"])
    assert len(item["attendance"]) == 4 and len(item["memberIds"]) == len(set(item["memberIds"])) == 8
    assert {s["session"]: s["date"] for s in item["attendance"]} == sessions
    assert all(s["ids"] == item["memberIds"] for s in item["attendance"])
    checks = [s for s in item["controls"] if s["path"].startswith("schedule/attendance/")]
    assert sorted(s["path"] for s in checks) == sorted("schedule/attendance/" + key for key in sessions)
    for role in ("teacher", "student"):
        result = item["readback"][role]
        ui.check_rows(result["rows"])
        for (day, start, end), line in zip(ui.GOAL, result["visible"], strict=True):
            assert all(s in line for s in (day, start + "–" + end, "李明", "JavaWeb 应用开发", "明德楼 302"))
    return sent["payload"]["reason"], decision["payload"]["note"]


def read_forward(root, summary, mode, ui):
    path = root / (mode + ".json")
    meta = summary["results"][mode]
    assert digest(path) == meta["sha256"]
    item = ui.load(path)
    assert item["mode"] == mode and meta["passed"] == item["passed"]
    assert meta["issues"] == item.get("issues") is None and meta["totals"] == item["totals"]
    names = ("entry", "preview", "review1", "teacher-readback", "student-readback")
    assert item["screenshots"] == [f"{mode}-{name}.png" for name in names]
    for name in item["screenshots"]:
        image = (root / name).read_bytes()
        assert image.startswith(b"\x89PNG\r\n\x1a\n") and image[-8:-4] == b"IEND"
    return item, ui.check_terms(item)


def check_ui(root, expected):
    ui = from_history("verify_manual11.py", VERIFIER)
    summary = ui.load(root / "manual.json")
    check_privacy(summary)
    assert summary["complete"] and summary["passed"] and summary["jarSha256"] == expected
    assert summary["scriptSha256"] == CAPTURE == digest(HISTORY / "manual11.py")
    assert summary["captureSha256"] == digest(HERE / "capture.py")
    assert summary["fixture"]["fixture"] == "077c9cbbb50b955ff35a53e11c7984a8236797f29d756623b3992cb2a6d09880"
    assert summary["fixture"]["used"] == "264682746da9f64460ad1297a5ce12e7196a30109a5f0700a5cc9693357ae721"
    assert summary["humanAttempts"] == 0 and summary["humanMinutes"] is None
    assert summary["viewport"] == {"width": 1366, "height": 900}
    assert set(summary["results"]) == set(MODES) == {*ui.MODES, "probe", *FORWARD}
    starts, notes, images = {}, set(), {}
    fields = (*ui.PHASES, "save", "all")
    print("Edge", summary["edge"], "actions/requests", *fields)
    for mode in MODES:
        if mode in LEGACY:
            item, starts[mode] = ui.read_result(root, summary, mode)
        else:
            item, starts[mode] = read_forward(root, summary, mode, ui)
        check_privacy(item)
        images.update({name: digest(root / name) for name in item["screenshots"]})
        counts = ui.recalc(item)
        print(mode, *(f'{counts[k]["actions"]}/{counts[k]["requests"]}' for k in fields))
        if mode in FORWARD:
            notes.add(check_forward(item, ui))
        elif mode == "probe":
            assert "没有可用时段" in item["blocked"] and not item["readback"]
            assert all(day in item["blocked"] for day, _, _ in ui.GOAL[2:])
            assert all(not s["added"] and len(s["records"]) == 1 for s in item["audit"])
            assert all(e["method"] == "GET" or e["path"] == SUGGEST for e in item["network"])
        else:
            notes.add(ui.check_delivery(item))
            if mode == "paired-new":
                check_grid(item, ui)
    assert starts["common-split"] == starts["common-retry"] == starts["probe"] == starts["common-forward"]
    assert starts["paired-new"] == starts["paired-retry"] == starts["paired-forward"] and len(notes) == 1
    assert len(images) == 31 and images == summary["screenshots"]
    print("PASS 6 routes, 7 approvals, 1 unsent probe, original links, rosters, readbacks, 31 screenshots")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("需要启用 Python 断言")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=HERE)
    parser.add_argument("--jar", type=Path)
    parser.add_argument("--sha256", help="默认读取本轮 rebuild.json 的 jarSha256")
    args = parser.parse_args()
    expected = jar_hash(args.sha256)
    if args.jar:
        assert digest(args.jar) == expected
    check_ui(args.source, expected)
    print("PASS", expected)
