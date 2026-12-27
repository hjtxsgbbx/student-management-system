"""Check original Edge observations against four independent MySQL snapshots per scenario."""
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
RACE = HERE.parents[1] / "第二十二轮/race"
sys.path.insert(0, str(RACE))
from verify_race import MODES, check_network, check_state, equal, nonfinite, unique


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def request_rows(case):
    parent = case["parent"]
    base = dict(firstDate="2038-01-04", roomId="rm_a", duration=90, weeklyStarts=[540] * 4)
    rows = [[parent, "REJECTED", 2, "crs_01", "EXTRA", "四周实验课，请核对教室",
             "后三周上午有冲突，请重新核对。", base, True, True]]
    notices = [["apply-" + parent, "ADMIN"], [f"decision-{parent}-1", "TEACHER"]]
    if case["mode"] == "before-approval":
        retry = case["retry"]
        rows.append([retry, "OFFICE", 1, "crs_01", "EXTRA", "四周实验课，时间与教室已核对。",
                     None, dict(base, retryOf=parent, weeklyStarts=[540, 630, 840, 900]), False, False])
        notices.append(["apply-" + retry, "ADMIN"])
    return sorted(rows), sorted(notices)


def check_sql(case):
    assert case["mysql"] == "8.4.11 Win64"
    snapshots = case["sql"]
    assert set(snapshots) == {"before", "occupied", "after", "stopped"}
    before, occupied = snapshots["before"], snapshots["occupied"]
    equal(snapshots["after"], occupied)
    equal(snapshots["stopped"], occupied)
    assert set(before) == {"requests", "sessions", "members", "rosterEvents", "attendance", "log", "notices"}
    assert occupied.keys() == before.keys()
    for key in before.keys() - {"sessions"}:
        equal(before[key], occupied[key])
    for key in ("rosterEvents", "attendance", "log"):
        equal(before[key], [])
    rows, events = request_rows(case)
    actual = []
    for row in before["requests"]:
        proposal = json.loads(row[7], object_pairs_hook=unique, parse_constant=nonfinite)
        actual.append([*row[:7], proposal, *row[8:]])
    equal(sorted(actual), rows)
    expected_requests = {row[0]: row for row in rows}
    decisions = {}
    for when in ("before", "occupied", "after"):
        for records in case[when]["records"].values():
            assert sorted(row["request_id"] for row in records) == sorted(expected_requests)
            for item in records:
                request_id = item["request_id"]
                reviewer, decided = item["reviewed_by"], item["decided_at"]
                fields = ["request_id", "status", "version", "course_id", "kind", "reason", "decision"]
                current = [item[key] for key in fields] + [reviewer is not None, decided is not None]
                wanted = expected_requests[request_id]
                equal(current, wanted[:7] + wanted[8:])
                if decided is not None:
                    assert reviewer == "adm_01" and isinstance(decided, str)
                    datetime.fromisoformat(decided)
                    assert decisions.setdefault(request_id, decided) == decided
    ids = [n[0] for n in before["notices"]]
    assert all(isinstance(n, str) and n.strip() for n in ids) and len(set(ids)) == len(ids)
    equal(sorted(n[1:] for n in before["notices"]), events)
    members = before["members"]
    assert len(members) == 16 == len({tuple(row) for row in members})
    group = [f"stu_0{k}0{i}" for k in (1, 2) for i in range(1, 5)]
    for course, wanted in [("crs_01", group), ("crs_02", group[:4])]:
        equal([student for cid, student in members if cid == course], wanted)
    for when, state in (("before", before), ("occupied", occupied), ("after", snapshots["after"])):
        for schedule in case[when]["schedules"].values():
            assert all(type(s["rollTaken"]) is bool and type(s["version"]) is int for s in schedule)
            expected = sorted([s["sessionId"], s["courseId"], s["roomId"], s["kind"], s["date"],
                               s["start"] + ".000000", s["end"] + ".000000", s["version"],
                               int(s["rollTaken"])] for s in schedule)
            equal(state["sessions"], expected)


def verify(folder):
    data = json.loads((folder / "result.json").read_text("utf8"), object_pairs_hook=unique, parse_constant=nonfinite)
    equal(data["humanAttempts"], 0)
    assert data["jarSha256"] == "75e65befe0f61a143cf919c2ff8f826281807d01d11e61069ed3b98db3b929db"
    assert data["fixture"]["used"] == "b06f13f79cc093cb0a81699c0f7e8a9fd4a133685703db421732bdbfd5f9e9e2"
    assert data["scriptSha256"] == digest(HERE / "run.py")
    assert data["captureSha256"] == digest(RACE / "capture_race.py")
    assert [c["mode"] for c in data["cases"]] == list(MODES)
    for case in data["cases"]:
        assert case["shot"] == case["mode"] + "-feedback.png"
        assert digest(folder / case["shot"]) == case["shotSha256"]
        check_state(case)
        check_network(case)
        check_sql(case)
    print("PASS MySQL/Edge 3 scenarios, 12 snapshots, 75 starts, 2 conflicts, 0 partial writes")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O")
    verify(Path(sys.argv[1]) if len(sys.argv) > 1 else HERE)
