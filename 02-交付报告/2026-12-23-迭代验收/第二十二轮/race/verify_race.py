"""Verify the staged H2/Edge runs offline. The optional argument is the evidence directory."""
from hashlib import sha256
import json
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
DAYS = ("2038-01-04", "2038-01-11", "2038-01-18", "2038-01-25")
STARTS = [540, 630, 840, 900]
MODES = {"before-submit": 2, "before-approval": 5, "before-search": 0}
BLOCKS = [(1, 630, 990), (2, 540, 630), (2, 720, 990), (3, 360, 840), (4, 360, 900)]


def equal(actual, expected):
    def canonical(value):
        return json.dumps(value, sort_keys=True, allow_nan=False)
    assert canonical(actual) == canonical(expected)


def unique(pairs):
    result = dict(pairs)
    assert len(result) == len(pairs)
    return result


def nonfinite(value):
    raise ValueError(f"Unexpected number {value}")


def clock(t):
    return f"{t // 60:02d}:{t % 60:02d}"


def rows(times):
    return [dict(courseId="crs_01", roomId="rm_a", date=day, start=clock(t), end=clock(t + 90))
            for day, t in zip(DAYS, times, strict=True)]


def check_state(case):
    before, occupied, after = (case[key] for key in ("before", "occupied", "after"))
    equal(before["records"], occupied["records"])
    equal(occupied, after)
    retry = case.get("retry")
    assert bool(retry) == (case["mode"] == "before-approval")
    assert set(before["records"]) == {"teacher", "office"}
    for records in before["records"].values():
        actual = unique([(row["request_id"], row) for row in records])
        assert set(actual) == ({case["parent"], retry} if retry else {case["parent"]})
        for key, row in actual.items():
            child = key == retry
            assert row["course_id"] == "crs_01" and row["kind"] == "EXTRA"
            assert row["status"] == ("OFFICE" if child else "REJECTED")
            equal(row["version"], 1 if child else 2)
            assert row.get("retryOf") == (case["parent"] if child else None)
            assert row["decision"] == (None if child else "后三周上午有冲突，请重新核对。")
            wanted = rows(STARTS if child else [540] * 4)
            equal(row["weeklySlots"], [{**{k: v for k, v in r.items() if k != "courseId"},
                                         "roomName": "明德楼 302"} for r in wanted])
    other = case["otherClass"]
    sid, = other["response"]["saved"]
    assert isinstance(sid, str) and sid.strip()
    extra = dict(courseId="crs_02", roomId="rm_a", date=DAYS[2], start="14:00", end="16:30")
    equal(other, dict(status=200, request=dict(kind="CLASS", rows=[extra]),
                      response=dict(saved=[sid], approvalRows=[], conflicts=[])))
    expected = dict(extra, start="14:00:00", end="16:30:00", sessionId=sid, kind="CLASS", version=1,
                    rollTaken=False, pending=0, hasLeave=False, hasArchivedLeave=False)
    for snap in (before, occupied):
        assert set(snap["schedules"]) == {"teacher", "office", "student"}
    for role, original in before["schedules"].items():
        previous = unique([(r["sessionId"], r) for r in original])
        assert len(previous) == 8 and sid not in previous
        current = unique([(r["sessionId"], r) for r in occupied["schedules"][role]])
        equal(current, {**previous, sid: expected})
        projected = sorted((s["date"], s["start"], s["end"], s["courseId"], s["roomId"])
                           for s in original if s["date"] in DAYS)
        assert projected == [(DAYS[i - 1], clock(a) + ":00", clock(b) + ":00", "crs_02", "rm_a")
                             for i, a, b in BLOCKS]


def check_network(case):
    net, mode = case["network"], case["mode"]
    blocked = mode == "before-search"
    review = mode == "before-approval"
    equal(case["interleaveAfter"], MODES[mode])
    calls = [("teacher", "POST", "/api/schedule/suggestions", 200),
             ("teacher", "POST", "/api/schedule/sessions", 200)]
    if not blocked:
        calls += [("teacher", "GET", "/api/schedule/clock", 200),
                  ("teacher", "POST", "/api/academic/requests", 200 if review else 409)]
    if review:
        calls += [("office", "GET", "/api/academic", 200),
                  ("office", "POST", "/api/academic/requests/" + case["retry"] + "/decision", 409)]
    equal([(r["role"], r["method"], r["path"], r["status"]) for r in net], calls)
    equal(net[0]["payload"], dict(kind="CLASS", weeks=4, slot=rows([720] * 4)[0]))
    blocks = BLOCKS + ([(3, 840, 990)] if blocked else [])
    timeline = [dict(start=clock(t) + ":00", end=clock(t + 90) + ":00",
                     conflictWeeks=sorted({i for i, a, b in blocks if t < b and a < t + 90}))
                for t in range(540, 901, 15)]
    equal(net[0]["result"]["roomTimeline"], timeline)
    equal(net[1]["payload"], dict(kind="CLASS", rows=rows([540] * 4 if blocked else STARTS),
                                  preview=True, handoff=dict(courseId="crs_01", revision=0)))
    result = net[1]["result"]
    equal(result["saved"], [])
    equal(result["approvalRows"], [1, 2, 3, 4])
    equal([r["row"] for r in result["conflicts"]], [2, 3, 4] if blocked else [])
    if not review:
        assert case["focused"] == "只往后找 6 小时"
    if blocked:
        assert "第 3 周（2038-01-18）" in case["message"] and "6 小时内没有当天可用的空档" in case["message"]
        assert "preview" not in case
        return
    for line, row in zip(case["preview"], rows(STARTS), strict=True):
        assert row["date"] in line and row["start"] + "–" + row["end"] in line
    equal(net[3]["payload"], dict(courseId="crs_01", kind="EXTRA", expectedRevision=0, expectedCode="JAVA2026A",
                                   reason="四周实验课，时间与教室已核对。", retryOf=case["parent"],
                                   slot=rows(STARTS)[0], weeklyStarts=STARTS))
    if review:
        equal(net[3]["result"], dict(id=case["retry"], status="OFFICE"))
        equal(net[-1]["payload"], dict(action="APPROVE", version=1, note="已核对时间及教室，同意补课。"))
        assert case["message"] == case["focused"]
    response = net[-1]["result"]
    assert response["error"] == "SCHEDULE_CONFLICT" and response["code"] == 409
    clash, = response["conflicts"]
    proposed = "第 3 行 JAVA2026A 2038-01-18 14:00–15:30 明德楼 302"
    other = "WEB-101 明德楼 302 上课 2038-01-18 14:00–16:30"
    reasons = ["教师时间冲突", "同一教室重复安排", "4 名学生时间冲突"]
    equal(clash, dict(row=3, proposed=proposed, other=other, reasons=reasons))
    assert response["message"] == f"{proposed} 与 {other} " + "、".join(reasons)
    assert case["message"] == ("" if review else "空档已变化，请再次核对。") + response["message"]


def main(folder):
    if not __debug__:
        raise SystemExit("Use Python without -O")
    data = json.loads((folder / "race.json").read_text("utf-8"), object_pairs_hook=unique,
                      parse_constant=nonfinite)
    equal(data["humanAttempts"], 0)
    assert data["jarSha256"] == "75e65befe0f61a143cf919c2ff8f826281807d01d11e61069ed3b98db3b929db"
    assert data["captureSha256"] == sha256((HERE / "capture_race.py").read_bytes()).hexdigest()
    assert data["fixture"]["used"] == "264682746da9f64460ad1297a5ce12e7196a30109a5f0700a5cc9693357ae721"
    assert [c["mode"] for c in data["cases"]] == list(MODES)
    for case in data["cases"]:
        assert case["shot"] == case["mode"] + "-feedback.png"
        assert case["shotSha256"] == sha256((folder / case["shot"]).read_bytes()).hexdigest()
        check_state(case)
        check_network(case)
    print("PASS 3 Edge/H2 interleavings, 75 starts, 2 rejected writes, no partial saves")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else HERE)
