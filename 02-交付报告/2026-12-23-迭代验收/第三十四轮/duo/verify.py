"""Check the two-office date-search evidence using only archived files and Python."""
import argparse
from datetime import datetime
from hashlib import sha256
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from matrix import verify as serial

assert serial.HERE == HERE.parent / "matrix"
migration = serial.MIGRATION.relative_to(serial.BACKEND)
serial.BACKEND = serial.HERE / "inputs"
serial.MIGRATION = serial.BACKEND / migration
ACTORS = [sha256(name.encode()).hexdigest() for name in ("adm_01", "adm_31")]
JAR = "b7a113f4f064ee42c18852d8d103df43f36d16818e1cfd8f712c6b717987ca86"
HEADER = ("damaged_pct,indexed,approved,distinct_valid_slots,hits,sql_candidates,pairs,http_overlap_pairs,"
          "select_overlap_pairs,http_n,http_errors,http_p50_ms,http_p95_ms,http_p99_ms,http_ge_1s_n,http_p95_lt_1s,"
          "explain_n,explain_errors,explain_p50_ms,explain_p95_ms,explain_p99_ms,"
          "select_n,select_errors,select_p50_ms,select_p95_ms,select_p99_ms,examined_min,examined_max,"
          "sort_min,sort_max,select_scan_n,select_range_n,select_neither_n,no_index_used_n,"
          "fetch_no_index,fetch_day_index,fetch_primary,fetch_other_indexes")


def inputs(first=False):
    checker = HERE / ("verify-first.py" if first else "verify.py")
    return dict(serial.inputs(), duoCapture=serial.digest(HERE / "capture.py"),
                duoChecker=serial.digest(checker))


def jar_digest():
    value = serial.read(HERE.parent / "rebuild.json")["jarSha256"]
    assert value == JAR
    return value


def summary(group, arm, size, delta):
    pairs = arm["pairs"]
    calls = [c for pair in pairs for c in pair["calls"]]
    plans, reads = ([e for pair in pairs for e in pair["events"] if e[10] == op] for op in ("EXPLAIN", "SELECT"))
    overlaps = http_overlaps = 0
    for pair in pairs:
        http_overlaps += max(c["start"] for c in pair["calls"]) < min(c["end"] for c in pair["calls"])
        left, right = [e for e in pair["events"] if e[10] == "SELECT"]
        overlaps += max(left[2], right[2]) < min(left[3], right[3])
    if size == 50000:
        assert overlaps > 0
    elapsed = [c["end"] - c["start"] for c in calls]
    line = [group["damagedPct"], int(bool(arm["index"])), size, group["fixture"][6], group["hits"], size,
            len(pairs), http_overlaps, overlaps, len(calls), sum(c["status"] != 200 for c in calls),
            *serial.latencies(elapsed, 1e6), sum(t >= 1_000_000_000 for t in elapsed), int(serial.meets_goal(elapsed))]
    for events in (plans, reads):
        line.extend([len(events), sum(e[7] != 0 for e in events), *serial.latencies([e[4] for e in events], 1e9)])
    for k in (5, 8):
        line.extend([min(e[k] for e in reads), max(e[k] for e in reads)])
    line.extend([sum(e[12] for e in reads), sum(e[13] for e in reads),
                 sum(e[12:14] == [0, 0] for e in reads), sum(e[14] for e in reads), *delta])
    assert len(line) == len(HEADER.split(","))
    return ",".join(map(str, line))


def verify(data, smoke=False, first=False):
    assert not (smoke and first)
    assert data["scripts"] == inputs(first) and data["jar"] == jar_digest()
    assert data["source"] == serial.read(serial.OLD / "rebuild.json")["sourceZipSha256"]
    assert data["schema"] == serial.read(serial.OLD / "sql.json")["01-schema.sql"]
    assert data["fixture"] == serial.FIXTURE and data["mysql"] == "8.4.11 Win64"
    size, n = (1000, 2) if smoke else (50000, 25)
    assert data["size"] == size and data["pairs"] == n and data["smoke"] is smoke
    assert data["actors"] == ACTORS and len(data["groups"]) == 2
    duration = datetime.fromisoformat(data["end"]) - datetime.fromisoformat(data["start"])
    result = [HEADER]
    http_ids, sql_ids, signatures = set(), set(), {}
    previous_http = previous_sql = 0

    def check_events(events, calls, first_warmup):
        nonlocal previous_sql
        assert len(events) == 4
        by_thread = {}
        for e in events:
            thread, number, start, end, wait, examined, sent, error, sort, affected, op, sig, scan, rng, unused = e
            assert all(type(x) is int and x >= 0 for x in e[:10] + e[12:])
            assert min(thread, number, wait) > 0 and (thread, number) not in sql_ids
            sql_ids.add((thread, number))
            assert previous_sql < start < end and abs(end - start - wait) <= 1_000_000
            assert re.fullmatch("[0-9a-f]{64}", sig) and signatures.setdefault(op, sig) == sig
            assert error == affected == 0 and unused in (0, 1)
            if op == "EXPLAIN":
                assert sent == 4 and examined == sort == scan == rng == 0
            else:
                assert op == "SELECT" and sent == sort == size
                # The indexed, damaged fixture can exhibit a different first warm-up
                # path. Keep every timed query and both version checks strict.
                alternate = first_warmup and (examined, scan, rng, unused) == (150005, 0, 0, 1)
                assert examined == 4 * size or alternate
                assert (scan, rng) in ((0, 0), (1, 0), (0, 1))
            by_thread.setdefault(thread, []).append(e)
        assert len(by_thread) == 2 and [e[2] for e in events] == sorted(e[2] for e in events)
        spans = []
        for stream in by_thread.values():
            assert [e[10] for e in stream] == ["EXPLAIN", "SELECT"]
            plan, read = stream
            assert plan[1] < read[1] and plan[3] < read[2]
            spans.append(read[3] - plan[2])
        # Distinct clock origins and no per-account SQL attribution. Test whether
        # the two SQL spans can fit inside the two HTTP durations, in either order.
        durations = sorted(c["end"] - c["start"] for c in calls)
        assert all(span <= (t + 1_000_000) * 1000 for span, t in zip(sorted(spans), durations, strict=True))
        previous_sql = max(e[3] for e in events)
        span = max(c["end"] for c in calls) - min(c["start"] for c in calls)
        assert previous_sql - events[0][2] <= (span + 1_000_000) * 1000

    for i, group in enumerate(data["groups"]):
        bad = 10 * i
        valid = [v for v in reversed(range(size)) if not bad or v % 10 != 9]
        count, last = len(valid), len(valid) // 25
        assert group["damagedPct"] == bad and group["hits"] == count
        fixture = group["fixture"]
        assert fixture[:-1] == [size, size, 2, size, size - count, count, count, 2, 64 * size]
        assert re.fullmatch("[0-9a-f]{64}", fixture[-1])
        versions, pages = {}, {}
        assert len(group["arms"]) == 2
        for j, arm in enumerate(group["arms"]):
            indexed = i != j
            assert arm["index"] == (serial.INDEX if indexed else []) and arm["restored"] == fixture
            assert len(arm["warmups"]) == 2 and len(arm["pairs"]) == n
            delta = serial.fetch_delta(arm, indexed, 2 * n, False)
            rounds = arm["warmups"] + arm["pairs"] + [arm["changed"], arm["reverted"]]
            for turn, pair in enumerate(rounds):
                changed = turn == n + 2
                reverse = turn % 2 if turn < n + 2 else turn == n + 3
                expected = (last, 1) if reverse else (1, last)
                calls = pair["calls"]
                assert len(calls) == 2
                for actor, c in enumerate(calls):
                    page = expected[actor]
                    assert type(c["actor"]) is int and c["actor"] == actor and c["status"] == 200
                    assert c["path"] == f"/api/academic?approvedQuery=20370914&page={page}" and c["page"] == page
                    assert c["result"] == dict(page=page, size=25, total=count)
                    assert all(type(v) is int for v in c["ids"])
                    assert c["ids"] == valid[25 * (page - 1):25 * page]
                    start, end = c["start"], c["end"]
                    assert type(start) is type(end) is int and previous_http < start < end < duration.total_seconds() * 1e9
                    assert all(re.fullmatch("[0-9a-f]{64}", c[k]) for k in ("request", "public", "version"))
                    assert c["request"] not in http_ids
                    http_ids.add(c["request"])
                    assert versions.setdefault(changed, c["version"]) == c["version"]
                    key = (page, changed and page == last)
                    assert pages.setdefault(key, c["public"]) == c["public"]
                assert max(c["start"] for c in calls) < min(c["end"] for c in calls)
                previous_http = max(c["end"] for c in calls)
                check_events(pair["events"], calls, not smoke and bad == 10 and indexed and turn == 0)
            assert len(set(versions.values())) == 2 and len(set(pages.values())) == 3
            result.append(summary(group, arm, size, delta))
    assert data["groups"][0]["fixture"][-1] != data["groups"][1]["fixture"][-1]
    assert len(http_ids) == 8 * (n + 4) and len(sql_ids) == 2 * len(http_ids)
    assert set(signatures) == {"EXPLAIN", "SELECT"} and len(set(signatures.values())) == 2
    return "\n".join(result) + "\n"


def negatives(data, smoke=False, first=False):
    assert [serial.percentile(range(50, 0, -1), q) for q in (50, 95, 99)] == [25, 48, 50]
    assert serial.meets_goal([999_999_999] * 48 + [1_000_000_000] * 2)
    assert not serial.meets_goal([999_999_999] * 47 + [1_000_000_000] * 3)
    group = data["groups"][0]
    arm, other = group["arms"]
    pair = arm["pairs"][0]
    a, b = pair["calls"]
    plan = next(e for e in pair["events"] if e[10] == "EXPLAIN")
    read = next(e for e in pair["events"] if e[10] == "SELECT" and e[0] == plan[0])
    damaged = data["groups"][1]["arms"][0]
    warm = next(e for e in damaged["warmups"][0]["events"] if e[10] == "SELECT")
    timed = next(e for e in damaged["pairs"][0]["events"] if e[10] == "SELECT")
    # A plausible first-warm-up event must still fail if substituted into a timed pair.
    altered = timed.copy()
    altered[5], altered[12:] = 150005, [0, 0, 1]
    event_list = damaged["pairs"][0]["events"]
    cases = [(data, "jar", ""), (data, "source", ""), (data, "schema", ""), (data, "fixture", ""),
             (data["scripts"], "duoCapture", ""), (data["scripts"], "duoChecker", ""),
             (data["scripts"], "seedData", ""), (data["scripts"], "capture", ""),
             (data, "smoke", not smoke), (data["actors"], 1, data["actors"][0]),
             (group["fixture"], 6, 1), (group, "damagedPct", 10), (group, "hits", 1), (arm, "restored", []),
             (arm, "index", serial.INDEX), (arm, "warmups", []), (arm, "pairs", arm["pairs"][:-1]),
             (a, "actor", 1), (a, "status", 503), (a, "path", ""), (a, "page", b["page"]),
             (a["ids"], 0, 0), (b["result"], "total", 1), (b, "start", a["end"]),
             (a, "request", b["request"]), (pair, "events", []), (read, 0, read[0] + 99999),
             (read, 1, plan[1]), (plan, 2, read[3]), (plan, 4, 0), (plan, 6, 1), (plan, 7, 1),
             (read, 4, 0), (read, 5, 1), (read, 6, 1), (read, 7, 1), (read, 8, 1), (read, 11, plan[11]),
             (read, 12, 2), (arm["fetches"], 1, arm["fetches"][0]), (other, "index", []),
             (arm["changed"]["calls"][0], "version", a["version"]),
             (arm["changed"]["calls"][1], "public", b["public"]),
             (arm["reverted"]["calls"][0], "version", arm["changed"]["calls"][0]["version"]),
             (other["pairs"][0]["calls"][0], "public", b["public"]),
             (data["groups"][1]["arms"][1]["pairs"][-1]["calls"][1]["ids"], 0, 9),
             (warm, 5, 150006), (event_list, event_list.index(timed), altered)]
    for obj, key, replacement in cases:
        original = obj[key]
        try:
            obj[key] = replacement
            verify(data, smoke, first)
        except AssertionError:
            continue
        finally:
            obj[key] = original
        raise ValueError(f"Accepted altered field {key}")
    return len(cases)


if __name__ == "__main__":
    if not __debug__:
        sys.exit("Run without -O")
    parser = argparse.ArgumentParser()
    parser.add_argument("record", nargs="?", type=Path)
    parser.add_argument("--csv", type=Path)
    parser.add_argument("--jar", type=Path)
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--first", action="store_true", help="Recheck the initial run against its archived checker")
    args = parser.parse_args()
    if args.first and args.smoke:
        parser.error("--first and --smoke are mutually exclusive")
    if args.smoke and not args.record:
        parser.error("--smoke requires a record path")
    if args.jar:
        assert serial.digest(args.jar) == jar_digest()
    stem = "first" if args.first else "observed"
    raw = serial.read(args.record or HERE / (stem + ".json"))
    report = verify(raw, args.smoke, args.first)
    rejected = negatives(raw, args.smoke, args.first)
    if not args.record:
        assert (HERE / (stem + ".csv")).read_text("utf-8-sig") == report
    if args.csv:
        with args.csv.open("x", encoding="utf8", newline="\n") as stream:
            stream.write(report)
    print(report, end="")
    print("PASS", rejected, "alterations rejected")
