"""Pure-Python replay of the private-H2 Edge measurements. No server or browser required."""

import argparse
from datetime import date, timedelta
import gzip
import hashlib
import json
from pathlib import Path
import re
from statistics import median


WEEKS = list(range(1, 53))
# Name -> distinct starting minutes, weeks without any legal replacement, expected R13 queries.
CASES = {
    "52-feasible": (52, [], 4),
    "13-feasible": (13, [], 2),
    "52-blocked": (52, [2, 23, 52], 4),
    "13-blocked": (13, [1, 14, 27, 40, 52], 2),
    "52-last": (52, [52], 4),
    "52-edges": (52, [], 4),
}
COURSE = "crs_01"
ROOM = "rm_a"
SESSIONS = "/api/schedule/sessions"
SUGGEST = "/api/schedule/suggestions"
EXTEND = """UPDATE campus_term SET starts_on=LEAST(starts_on,CURRENT_DATE),
    ends_on=DATEADD('DAY',420,GREATEST(ends_on,CURRENT_DATE))
    WHERE term_id='term_autumn';"""
HERE = Path(__file__).resolve().parent


def digest(path):
    # Windows checkouts can change line endings. Binaries are always hashed byte-for-byte.
    data = path.read_bytes()
    if path.suffix == ".py":
        data = data.replace(b"\r\n", b"\n")
    return hashlib.sha256(data).hexdigest()


def clock(t):
    assert 0 <= t < 1440
    return f"{t // 60:02d}:{t % 60:02d}"


def minute(s):
    assert re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d(?::00)?", s), s
    return 60 * int(s[:2]) + int(s[3:5])


def row(day, start, end):
    assert start < end
    return dict(courseId=COURSE, roomId=ROOM, date=day, start=clock(start), end=clock(end))


def slot(s):
    return {k: clock(minute(s[k])) if k in ("start", "end") else s[k]
            for k in ("courseId", "roomId", "date", "start", "end")}


def scenario(first, name):
    distinct, blocked, _ = CASES[name]
    dates = [(first + timedelta(weeks=w - 1)).isoformat() for w in WEEKS]
    starts = [405 + 15 * ((w - 1) % distinct) for w in WEEKS]
    if name == "52-edges":
        # Each residue has a 13-start group at either end of the day.
        starts = [m for k in range(0, 181, 15) for m in (2+k, 1379-k, 14+k, 1367-k)]
    occupied = [[m-180, m+240] if w in blocked else [m, m+60] for w, m in enumerate(starts, 1)]
    if name == "52-edges":
        # First and last quartet must travel exactly three hours in opposite directions.
        for i in (0, 2):
            lo, hi = starts[i:i+2]
            occupied[i:i+2] = [[lo, lo+180], [hi-120, hi+60]]
            lo, hi = starts[48+i:50+i]
            occupied[48+i:50+i] = [[lo-120, lo+240], [hi-180, hi+180]]
    assert len(set(starts)) == distinct
    assert all(0 <= a <= t < t+60 <= b < 1440 for t, (a, b) in zip(starts, occupied, strict=True))
    return dict(name=name, dates=dates, starts=starts, occupied=occupied, blockedWeeks=blocked)


def legal(m):
    # Independently enumerate minute-of-day starts, including both +/-180 endpoints.
    return [t for t in range(m % 15, 1440-60, 15) if abs(t-m) <= 180]


def answers(case):
    nearest = []
    for start, (a, b) in zip(case["starts"], case["occupied"], strict=True):
        free = [t for t in legal(start) if t+60 <= a or t >= b]
        distance = min((abs(t-start) for t in free), default=None)
        nearest.append([t for t in free if abs(t-start) == distance])
    assert [w for w in WEEKS if not nearest[w-1]] == case["blockedWeeks"]
    # No two adjacent weeks can share a nearest start. All paths have the same
    # switches, so choosing the later nearest minute resolves every tie.
    assert all(set(left).isdisjoint(right) for left, right in zip(nearest, nearest[1:]))
    if case["name"] == "52-edges":
        assert nearest[:4] == [[182], [1199], [194], [1187]]
        assert nearest[-4:] == [[2], [1379], [14], [1367]]
    else:
        assert all(not ns or ns == [m-60, m+60] for ns, m in zip(nearest, case["starts"], strict=True))
    return [] if case["blockedWeeks"] else [max(ns) for ns in nearest]


def verify_display(case, trial, chosen):
    days = case["dates"]
    if not chosen:
        text = trial["message"]
        assert "lines" not in trial and "没有合适空档" in text
        assert [int(n) for n in re.findall(r"第\s*(\d+)\s*周", text)] == case["blockedWeeks"]
        assert re.findall(r"\d{4}-\d{2}-\d{2}", text) == [days[w-1] for w in case["blockedWeeks"]]
        return text
    assert "message" not in trial
    for w, line, day, start, original in zip(WEEKS, trial["lines"], days, chosen, case["starts"], strict=True):
        assert f"第 {w} 周" in line and f"{day} · {clock(start)}–{clock(start+60)}" in line, line
        assert f"原时段 {clock(original)}–{clock(original+60)} 已冲突" in line, line
    return trial["lines"]


def peak(events, start):
    # End before start at identical timestamps.
    points = [(e[k], delta) for e in events if e[start] < e["end"]
              for k, delta in ((start, 1), ("end", -1))]
    current = maximum = 0
    for _, delta in sorted(points):
        current += delta
        maximum = max(current, maximum)
    return maximum


def verify_trial(case, trial, edition, baseline):
    assert trial["before"] == trial["after"] == baseline
    assert trial["url"] == "/campus/requests?view=inbox&requestId=" + case["parent"]
    chosen = answers(case)
    verify_display(case, trial, chosen)
    starts, days = case["starts"], case["dates"]
    timing = trial["timing"]
    elapsed = timing["end"] - timing["begin"]
    assert timing["trusted"] is True and elapsed > 0
    queries, covered = [], set()
    distinct, _, target = CASES[case["name"]]
    count = target if edition == 13 else distinct
    paths = [SESSIONS] + [SUGGEST]*count + ([SESSIONS] if chosen else [])
    resources = timing["entries"]
    assert [r["path"] for r in resources] == paths, (case["name"], len(resources), len(paths))
    expected_conflicts = {t: [w for w, (a, b) in enumerate(case["occupied"], 1) if t < b and t+60 > a]
                          for t in {t for m in starts for t in legal(m)}}
    for i, (req, event) in enumerate(zip(trial["http"], resources, strict=True)):
        assert req["status"] == 200 and req["method"] == "POST" and req["path"] == paths[i]
        assert 0 <= event["fetch"] <= event["send"] <= event["end"] <= elapsed + 0.2, event
        body, result = req["body"], req["result"]
        assert body["kind"] == "CLASS"
        if req["path"] == SESSIONS:
            assert body["preview"] is True and result["saved"] == [] and result["approvalRows"] == WEEKS
            assert [c["row"] for c in result["conflicts"]] == ([] if i else WEEKS)
            assert [slot(s) for s in body["rows"]] == [
                row(d, m, m+60) for d, m in zip(days, chosen if i else starts, strict=True)]
            continue
        m = minute(body["slot"]["start"])
        assert m in starts and m not in queries and slot(body["slot"]) == row(days[0], m, m+60)
        queries.append(m)
        assert body["weeks"] == result["weeks"] == 52 and result["lastDate"] == days[-1]
        assert result["roomTooSmall"] is False and result["approvalRequired"] is True
        assert result["conflictWeeks"] == expected_conflicts[m]
        for t, period in zip(legal(m), result["roomTimeline"], strict=True):
            assert minute(period["start"]) == t and minute(period["end"]) == t+60
            assert period["conflictWeeks"] == expected_conflicts[t], (m, t)
            covered.add(t)
    # Check every candidate from every week, including unavailable windows.
    assert covered == set(expected_conflicts), (set(expected_conflicts)-covered, covered-set(expected_conflicts))
    if edition == 10:
        assert set(queries) == set(starts)
    suggestions = [r for r in resources if r["path"] == SUGGEST]
    peak_fetch, peak_send = peak(suggestions, "fetch"), peak(suggestions, "send")
    assert 1 <= peak_send <= peak_fetch <= 4
    return dict(posts=len(resources), suggestions=len(queries), previews=len(resources)-len(queries),
                latencyMs=round(elapsed, 2), peakFetch=peak_fetch, peakSend=peak_send,
                centers=sorted(queries), covered=len(covered), weeklyCandidates=sum(len(legal(m)) for m in starts))


def verify_baseline(report):
    before, baseline = report["beforeSetup"], report["baseline"]
    assert before["total"] == 0 and before["requests"] == [] and len(before["sessions"]) == 3
    assert baseline == report["final"] and len(baseline["requests"]) == baseline["total"] == len(CASES)
    records = {r["request_id"]: r for r in baseline["requests"]}
    old = {s["sessionId"]: s for s in before["sessions"]}
    sessions = {s["sessionId"]: s for s in baseline["sessions"]}
    assert len(old) == 3 and len(sessions) == len(baseline["sessions"]) == len(old) + 52*len(CASES)
    assert all(sessions[k] == v for k, v in old.items())
    added = [s for k, s in sessions.items() if k not in old]
    assert all(s["kind"] == "CLASS" for s in added)
    assert set(records) == {c["parent"] for c in report["cases"]}
    first = max(date.fromisoformat(report["today"]) + timedelta(days=14),
                max(date.fromisoformat(s["date"]) for s in before["sessions"]) + timedelta(days=7))
    expected = []
    for i, case in enumerate(report["cases"]):
        key = scenario(first + timedelta(days=i), case["name"])
        assert {k: case[k] for k in key} == key
        parent = records[case["parent"]]
        assert parent["kind"] == "EXTRA" and parent["status"] == "REJECTED" and parent["course_id"] == COURSE
        assert parent["reason"] == "长学期核对 " + case["name"]
        assert [slot(dict(s, courseId=COURSE)) for s in parent["weeklySlots"]] == [
            row(day, m, m+60) for day, m in zip(case["dates"], case["starts"], strict=True)]
        expected += [row(day, a, b) for day, (a, b) in zip(case["dates"], case["occupied"], strict=True)]
    assert sorted(map(slot, added), key=lambda s: s["date"]) == sorted(expected, key=lambda s: s["date"])


def summary(trials):
    measured = trials[1:]
    times = [t["latencyMs"] for t in measured]
    stable = ("posts", "suggestions", "previews", "centers", "covered", "weeklyCandidates")
    assert all(t[k] == trials[0][k] for t in measured for k in stable)
    return dict(n=len(measured), warmupMs=trials[0]["latencyMs"], measuredMs=times,
                medianMs=median(times), minMs=min(times), maxMs=max(times),
                peakFetch=max(t["peakFetch"] for t in measured), peakSend=max(t["peakSend"] for t in measured),
                **{k: trials[0][k] for k in stable})


def totals(cases):
    times = [t for c in cases for t in c["measuredMs"]]
    rounds = [round(sum(group), 2) for group in zip(*(c["measuredMs"] for c in cases), strict=True)]
    return dict(measuredClicks=len(times), medianClickMs=round(median(times), 3),
                roundSumsMs=rounds, medianRoundSumMs=median(rounds),
                peakFetch=max(c["peakFetch"] for c in cases), peakSend=max(c["peakSend"] for c in cases),
                **{k: sum(c[k]*c["n"] for c in cases) for k in ("posts", "suggestions", "previews")})


def inspect_run(folder, edition):
    raw = folder / "raw.json.gz"
    with gzip.open(raw, "rt", encoding="utf8") as source:
        report = json.load(source)
    assert report["edition"] == edition and report["passed"] is True and not report["pageErrors"]
    assert report["scriptSha256"] == digest(HERE / "longterm13.py")
    assert report["verifierSha256"] == digest(HERE / "verify_long13.py")
    assert report["termExtensionSql"] == EXTEND and report["course"] == COURSE and report["room"] == ROOM
    assert report["python"].startswith("3.12.") and 'version "17.' in report["java"]
    assert report["humanAttempts"] == 0 and report["rounds"] >= 1
    assert [c["name"] for c in report["cases"]] == list(CASES)
    verify_baseline(report)
    stats, outputs = {}, {}
    for case in report["cases"]:
        trials = []
        for i, trial in enumerate(case["trials"]):
            assert trial["index"] == i and trial["warmup"] is (i == 0)
            trials.append(verify_trial(case, trial, edition, report["baseline"]))
            display = trial.get("lines", trial.get("message"))
            assert outputs.setdefault(case["name"], display) == display
        assert len(trials) == report["rounds"]+1
        stats[case["name"]] = summary(trials)
    shared = {k: report[k] for k in ("java", "python", "edge", "scriptSha256", "verifierSha256",
                                     "fixtureSha256", "helpers", "today", "terms", "rounds")}
    return shared, outputs, dict(jarSha256=report["jarSha256"], utc=report["utc"], rawSha256=digest(raw),
                                 cases=stats, originalFive=totals(list(stats.values())[:5]),
                                 allSix=totals(list(stats.values())),
                                 unchanged=dict(requests=report["baseline"]["total"],
                                                sessions=len(report["baseline"]["sessions"]),
                                                beforeAfterPairs=len(CASES)*(report["rounds"]+1)))


def compare(folder):
    old_env, old_ui, old = inspect_run(folder / "r10", 10)
    new_env, new_ui, new = inspect_run(folder / "r13", 13)
    assert old_env == new_env and old_ui == new_ui and old["jarSha256"] != new["jarSha256"]
    assert old["unchanged"] == new["unchanged"]
    for name in CASES:
        a, b = old["cases"][name], new["cases"][name]
        assert a["previews"] == b["previews"] and a["covered"] == b["covered"]
        assert a["weeklyCandidates"] == b["weeklyCandidates"]
    return dict(environment=old_env, r10=old, r13=new, identicalDisplay=list(old_ui),
                measured="index 1..rounds, one warmup per case excluded from counts, peaks and medians")


def main():
    if not __debug__:
        raise RuntimeError("Assertions required")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, nargs="?", default=HERE)
    parser.add_argument("--write", action="store_true", help="Create a new paired.json after validating both runs")
    args = parser.parse_args()
    result = compare(args.folder)
    output = args.folder / "paired.json"
    if args.write:
        with output.open("x", encoding="utf8", newline="\n") as dest:
            json.dump(result, dest, ensure_ascii=False, indent=2)
            dest.write("\n")
    else:
        assert json.loads(output.read_text(encoding="utf8")) == result, "paired.json differs from replay"
    for edition in ("r10", "r13"):
        for name, group in result[edition]["cases"].items():
            print(edition, name, *(f"{k}={group[k]}" for k in
                                  ("suggestions", "previews", "medianMs", "peakFetch", "peakSend", "covered")))
        print(edition, "originalFive", result[edition]["originalFive"])
        print(edition, "allSix", result[edition]["allSix"])
    print("PASS", output)


if __name__ == "__main__":
    main()
