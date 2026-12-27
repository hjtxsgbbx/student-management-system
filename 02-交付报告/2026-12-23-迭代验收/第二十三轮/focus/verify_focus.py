"""Check the archived H2 keyboard path or a new run, without accessing the application."""
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import re
import runpy
import struct
import sys


HERE = Path(__file__).resolve().parent
JAR = "75e65befe0f61a143cf919c2ff8f826281807d01d11e61069ed3b98db3b929db"
NOTE = "已核对时间及教室，同意补课。"
TASK = "四周实验课，时间与教室已核对。"
PROPOSED = "第 3 行 JAVA2026A 2038-01-18 14:00–15:30 明德楼 302"
OTHER = "WEB-101 明德楼 302 上课 2038-01-18 14:00–16:30"
REASONS = ["教师时间冲突", "同一教室重复安排", "4 名学生时间冲突"]
ALERT = f"{PROPOSED} 与 {OTHER} " + "、".join(REASONS)
NAMES = ("search preview reason confirm cancel return preview reason submit receipt original note approve "
         "alert note-kept retry success").split()


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def preceding():
    base = HERE.parents[1]
    if base.name == "score-main":
        base = HERE.parents[4] / "02-交付报告/2026-12-23-迭代验收"
    path = base / "第二十二轮/race/verify_race.py"
    assert digest(path) == "668c6b1f1f7a3e662736dc261a0b4aaa9245cf7bb9bc64f0df38062c35aa710b"
    return runpy.run_path(str(path))


def check_geometry(step, equal):
    equal(step["viewport"], [320, 820])
    for name in ("focus", "focusVisible", "inside", "outlineInside", "noOverflow", "hit9", "toastClear"):
        assert step[name] is True, name
    equal(step["hits"], [True] * 9)
    assert not step["toast"]
    x, y, w, h, ring = (step[k] for k in ("x", "y", "width", "height", "ring"))
    assert all(type(v) in (int, float) for v in [x, y, w, h, ring])
    equal(step["clientArea"], dict(left=0, right=320, top=64, bottom=764))
    assert ring > 0 and w > 0 and h > 0 and step["outline"].startswith("2px solid ")
    assert x - ring >= 0 and x + w + ring <= 320
    assert y - ring >= 64 and y + h + ring <= 764
    assert step["interactive"] is (step["tag"] in ("BUTTON", "A", "TEXTAREA"))
    if step["interactive"]:
        assert min(w, h) >= 24


def check_path(data, folder, equal):
    equal(data["viewport"], dict(width=320, height=820))
    equal(data["humanAttempts"], 0)
    tabs = ["Tab"]
    enter = ["Enter"]
    fill = ["Control+a", "insert_text"]
    equal(data["keys"], tabs * 21 + enter + tabs * 3 + enter * 2 + tabs + fill + tabs + enter +
          tabs * 19 + fill + tabs * 2 + enter + tabs * 4 + enter)
    steps = data["steps"]
    equal([r["keyCount"] for r in steps], [21, 22, 23, 24, 25, 26, 27, 28, 31, 32, 50, 51, 55, 56, 58, 60, 61])
    equal([s["tag"] for s in steps], ("BUTTON H3 TEXTAREA BUTTON BUTTON BUTTON H3 TEXTAREA BUTTON "
                                      "A A TEXTAREA BUTTON DIV TEXTAREA BUTTON DIV").split())
    search, title = "只往后找 6 小时", "核对新申请 · JavaWeb 应用开发"
    equal([s["text"] for s in steps], [search, title, "申请理由", "确认重新送审", "取消", search,
                                      title, "申请理由", "确认重新送审", "查看新申请", "查看原申请",
                                      "办理意见", "通过", ALERT, "办理意见", "通过", "办理结果已保存"])
    equal([s["aria"] for s in steps], [None] * 13 + ["alert", None, None, "status"])
    assert steps[2]["value"] == steps[7]["value"] == "四周实验课，请核对教室"
    assert steps[14]["value"] == NOTE and steps[12]["value"] == steps[15]["value"] == "APPROVE"
    for i, (step, label) in enumerate(zip(steps, NAMES, strict=True), 1):
        name = f"{i:02d}-{label}"
        assert step["role"] == ("teacher" if i <= 10 else "office")
        assert step["name"] == name and step["file"] == name + ".png" and step["issues"] == []
        path = folder / step["file"]
        assert digest(path) == step["sha256"]
        raw = path.read_bytes()
        assert raw[:8] == b"\x89PNG\r\n\x1a\n" and struct.unpack(">II", raw[16:24]) == (320, 820)
        check_geometry(step, equal)
    others = data["otherControls"]
    equal([[r["keyCount"], r["text"], r["tag"], r["role"]] for r in others],
          [[20, "核对后重提", "BUTTON", "teacher"], [54, "驳回", "BUTTON", "office"],
           [57, "查看原申请", "A", "office"], [59, "驳回", "BUTTON", "office"]])
    for step in others:
        check_geometry(step, equal)
    return [step for step in steps + others if step["interactive"]]


def check_records(data, prior):
    equal = prior["equal"]
    case, cleared, complete = (data[k] for k in ("conflict", "cleared", "completed"))
    assert case["mode"] == "before-approval"
    prior["check_state"](case)
    equal([data["submitted"], data["rejected"], data["retry"]], [200, 409, 200])
    assert data["receipt"] == "已提交新申请，待教务审核。原驳回记录已保留。"
    equal(data["error"], dict(code=409, error="SCHEDULE_CONFLICT", message=ALERT,
                              conflicts=[dict(row=3, proposed=PROPOSED, other=OTHER, reasons=REASONS)]))
    equal(data["approved"], dict(status="APPROVED"))
    equal(case["after"]["records"], cleared["records"])
    assert set(complete["records"]) == {"teacher", "office"}
    for role, records in complete["records"].items():
        original = {r["request_id"]: r for r in cleared["records"][role]}
        new = prior["unique"]([(r["request_id"], r) for r in records])
        assert set(new) == set(original)
        equal(new[case["parent"]], original[case["parent"]])
        request = new[case["retry"]]
        assert request["reason"] == TASK and datetime.fromisoformat(request["decided_at"]).tzinfo
        equal(request, dict(original[case["retry"]], status="APPROVED", version=2, decision=NOTE,
                            reviewed_by="adm_01", decided_at=request["decided_at"]))
    blocker, = case["otherClass"]["response"]["saved"]
    phases = [case[k] for k in ("before", "occupied", "after")] + [cleared, complete]
    for phase in phases:
        schedules = phase["schedules"]
        assert set(schedules) == {"teacher", "office", "student"}
        for records in schedules.values():
            equal(records, schedules["office"])
    equal(data["counts"], {role: [len(p["schedules"][role]) for p in phases] for role in schedules})
    equal(data["counts"], {role: [8, 9, 9, 9, 13] for role in schedules})

    def indexed(snapshot):
        return prior["unique"]([(r["sessionId"], r) for r in snapshot["schedules"]["office"]])

    expected = indexed(case["after"])
    expected[blocker] = dict(expected[blocker], start="17:00:00", end="19:30:00", version=2)
    equal(indexed(cleared), expected)
    after = indexed(complete)
    equal({key: after[key] for key in expected}, expected)
    added = sorted((row for k, row in after.items() if k not in expected), key=lambda r: r["date"])
    for i, (row, planned) in enumerate(zip(added, prior["rows"](prior["STARTS"]), strict=True)):
        assert re.fullmatch(r"[0-9a-f]{32}", row["sessionId"])
        equal(row, dict(planned, sessionId=row["sessionId"], kind="CLASS", version=1, pending=0, rollTaken=False,
                        hasLeave=False, hasArchivedLeave=False, start=planned["start"]+":00", end=planned["end"]+":00"))
        assert planned["date"] in data["preview"][i] and planned["start"]+"–"+planned["end"] in data["preview"][i]
    assert len(data["preview"]) == 4


def verify(folder):
    if not __debug__:
        raise SystemExit("Use Python without -O")
    prior = preceding()
    data = json.loads((folder/"results.json").read_text("utf8"), object_pairs_hook=prior["unique"],
                      parse_constant=prior["nonfinite"])
    assert data["jarSha256"] == JAR and data["captureSha256"] == digest(HERE/"capture_focus.py")
    assert data["raceSha256"] == "1fd27c84a0c978aee4f645f65e138e5f959d0b9b16a6cfa956f53511927f90a7"
    assert data["fixture"]["used"] == "264682746da9f64460ad1297a5ce12e7196a30109a5f0700a5cc9693357ae721"
    targets = check_path(data, folder, prior["equal"])
    assert len(targets) == 17
    check_records(data, prior)
    print("PASS 320x820, 21 focus points, 17 target visits, 200/409/200, 8/9/9/9/13 for all roles")


if __name__ == "__main__":
    verify(Path(sys.argv[1]) if len(sys.argv) > 1 else HERE/"evidence")

