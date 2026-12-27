"""Recompute paired date-search and DML measurements without Java or a database."""
import argparse
from datetime import datetime
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
OLD = HERE.parents[1] / "第三十一轮"
BACKEND = HERE.parents[3] / "backend"
MIGRATION = BACKEND / "src/main/resources/db/migration/V14__approval_day_index.sql"
INDEX = ["idx_approval_day", "BTREE", "YES", "1", "1", "1"]
FIXTURE = "b06f13f79cc093cb0a81699c0f7e8a9fd4a133685703db421732bdbfd5f9e9e2"


def read(path):
    def strict(items):
        obj = dict(items)
        if len(obj) != len(items):
            raise ValueError("Repeated field")
        return obj

    return json.loads(path.read_text("utf8"), object_pairs_hook=strict)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def inputs():
    sources = {
        "capture": HERE / "capture.py", "checker": HERE / "verify.py", "offline": HERE / "offline.py",
        "seed": HERE.parents[1] / "第三十轮/scale/collect.py",
        "fixtureBuilder": HERE.parents[1] / "第二十九轮/mysql/collect.py",
        "migration": MIGRATION, "seedData": BACKEND / "sql/02-data.sql",
        "indexes": BACKEND / "sql/03-indexes-mysql.sql",
    }
    for name in ("local_test_server", "verify_mysql", "verify_live_restore", "verify_local_reliability"):
        sources[name] = BACKEND / "tools" / (name + ".py")
    return {key: digest(path) for key, path in sources.items()}


def percentile(values, q):
    return sorted(values)[math.ceil(len(values) * q / 100) - 1]


def latencies(values, unit):
    return [f"{percentile(values, q) / unit:.3f}" for q in (50, 95, 99)]


def meets_goal(elapsed):
    return percentile(elapsed, 95) < 1000000000


def fetch_delta(arm, indexed, n, sparse_clean):
    # The measurements bracket the formal batch only. A DDL can reset the I/O
    # counters, so never subtract readings taken on opposite sides of a DDL.
    before, after = arm["fetches"]
    for values in (before, after):
        assert len(values) == 6 and all(type(value) is int and value >= 0 for value in values)
        assert sum(values[:4]) == values[4]
        if not indexed:
            assert values[1] == 0
    delta = [end - start for start, end in zip(before, after, strict=True)]
    assert min(delta) >= 0 and delta[4] >= n and delta[5] == 0
    if indexed and sparse_clean:
        assert delta[1] >= n
    return delta[:4]


def verify(data, smoke, jar):
    assert data["scripts"] == inputs()
    assert data["source"] == read(OLD / "rebuild.json")["sourceZipSha256"]
    assert data["schema"] == read(OLD / "sql.json")["01-schema.sql"]
    assert data["fixture"] == FIXTURE and data["mysql"] == "8.4.11 Win64"
    assert data["jar"] == jar and re.fullmatch("[0-9a-f]{64}", jar)
    assert data["smoke"] is smoke and data["warmups"] == 2
    size, regular, full, write_n = (1000, 2, 2, 2) if smoke else (50000, 20, 50, 20)
    assert data["size"] == size and data["samples"] == regular
    assert data["allSamples"] == full and data["writeSamples"] == write_n
    duration = datetime.fromisoformat(data["end"]) - datetime.fromisoformat(data["start"])
    http_ids, event_ids, signatures, snapshots, selects = set(), set(), {}, set(), set()
    prev_http = prev_sql = 0

    def event(record, op, expected):
        nonlocal prev_sql
        thread, number, begin, end, wait, examined, sent, error, sorted_rows, affected, name, sig = record[:12]
        scans, ranges, no_index = record[12:]
        assert all(type(item) is int and item >= 0 for item in record[:10] + record[12:])
        assert min(thread, number, wait) > 0 and (thread, number) not in event_ids
        event_ids.add((thread, number))
        assert prev_sql < begin < end and abs(end - begin - wait) <= 1000000
        prev_sql = end
        assert name == op and error == 0 and re.fullmatch("[a-f0-9]{64}", sig)
        assert no_index in (0, 1)
        if op == "SELECT":
            # Both counters may be zero. Never infer a scan from a missing range.
            assert (scans, ranges) in ((1, 0), (0, 1), (0, 0))
            assert examined >= sent == expected and affected == 0
            selects.add(sig)
            return
        assert signatures.setdefault(op, sig) == sig
        if op == "EXPLAIN":
            # One traditional plan row per alias (r, o, c, p) of this four-table query.
            assert sent == expected and examined == affected == sorted_rows == scans == ranges == 0
        else:
            assert affected == 1 and sent == sorted_rows == 0

    result = ["mode,damaged_pct,indexed,approved,distinct_valid_slots,hits,sql_candidates,"
              "http_n,http_errors,http_p50_ms,http_p95_ms,http_p99_ms,read_sql_n,read_sql_errors,"
              "examined_min,examined_max,sort_min,sort_max,read_sql_p50_ms,read_sql_p95_ms,read_sql_p99_ms,"
              "insert_n,insert_errors,insert_p50_ms,insert_p95_ms,insert_p99_ms,"
              "update_n,update_errors,update_p50_ms,update_p95_ms,update_p99_ms,"
              "explain_n,explain_errors,explain_p50_ms,explain_p95_ms,explain_p99_ms,"
              "select_scan_n,select_range_n,select_neither_n,no_index_used_n,"
              "fetch_no_index,fetch_day_index,fetch_primary,fetch_other_indexes,http_ge_1s_n,all_valid_p95_lt_1s"]
    assert len(data["groups"]) == 6
    for i, group in enumerate(data["groups"]):
        mode = ("sparse", "half", "all")[i // 2]
        n = full if mode == "all" else regular
        bad = (i % 2) * 10
        assert group["mode"] == mode and group["damagedPct"] == bad
        valid = [k for k in range(size) if not bad or k % 10 != 9]
        count = {"sparse": 31, "half": len(valid) // 2, "all": len(valid)}[mode]
        ids = valid[:count][::-1]
        last = (count + 24) // 25
        candidates = count + size - len(valid)
        assert group["hits"] == count
        fixture = group["fixture"]
        assert fixture[:-1] == [size, size, 2, size, size - len(valid), count, len(valid), 2, size * 64]
        assert re.fullmatch("[0-9a-f]{64}", fixture[-1]) and fixture[-1] not in snapshots
        snapshots.add(fixture[-1])
        versions, pages = {}, {}
        assert len(group["arms"]) == 2
        for j, arm in enumerate(group["arms"]):
            indexed = (i + j) % 2
            assert arm["index"] == (INDEX if indexed else []) and arm["restored"] == fixture
            calls, plans, reads = arm["calls"], arm["explains"], arm["reads"]
            assert len(calls) == len(plans) == len(reads) == n + 5
            sparse_clean = mode == "sparse" and bad == 0
            delta = fetch_delta(arm, indexed, n, sparse_clean)
            observed = {}
            for k, (call, plan, query) in enumerate(zip(calls, plans, reads, strict=True)):
                page = 1 if k % 2 == 0 else last
                changed = k in (n + 2, n + 3)
                assert call["page"] == page and call["status"] == 200
                assert call["path"] == f"/api/academic?approvedQuery=20370914&page={page}"
                assert call["result"] == dict(page=page, size=25, total=count)
                assert all(type(value) is int for value in call["ids"])
                assert call["ids"] == ids[25 * (page - 1):25 * page]
                start, end = call["start"], call["end"]
                assert type(start) is type(end) is int and prev_http < start < end < duration.total_seconds() * 1e9
                prev_http = end
                assert all(re.fullmatch("[0-9a-f]{64}", call[key]) for key in ("request", "version", "public"))
                assert call["request"] not in http_ids
                http_ids.add(call["request"])
                assert versions.setdefault(changed, call["version"]) == call["version"]
                # On a last-page edit, page one is identical even as the result version changes.
                key = (page, changed and page == last)
                assert pages.setdefault(key, call["public"]) == call["public"]
                event(plan, "EXPLAIN", 4)
                event(query, "SELECT", candidates)
                assert plan[0] == query[0] and plan[1] < query[1]
                # Compare durations, not independent clock origins. The two SQL
                # events and the gap between them must fit inside this HTTP call.
                budget = (end - start + 1000000) * 1000
                assert query[3] - plan[2] <= budget and plan[4] + query[4] <= budget
                # SQL_TEXT can end before the predicate. Within one workload, the
                # same observed access counters must have the same SQL_TEXT digest.
                assert observed.setdefault(tuple(query[12:]), query[11]) == query[11]
                if indexed and sparse_clean:
                    assert query[12:] == [0, 1, 0] and query[5] == 4 * candidates
                if not indexed:
                    assert query[5] >= size
            assert len(set(versions.values())) == 2 and len(set(pages.values())) == 3
            writes = arm["writes"]
            assert writes["readback"] == [write_n + 2] * 2 and len(writes["events"]) == 2 * (write_n + 2)
            for pos, query in enumerate(writes["events"]):
                event(query, ("INSERT", "UPDATE")[pos % 2], 1)
            elapsed = [call["end"] - call["start"] for call in calls[2:2 + n]]
            timed = reads[2:2 + n]
            examined = [row[5] for row in timed]
            sorted_rows = [row[8] for row in timed]
            line = [mode, bad, indexed, size, len(valid), count, candidates,
                    len(elapsed), sum(c["status"] != 200 for c in calls[2:2 + n]),
                    *latencies(elapsed, 1e6), len(timed), sum(row[7] != 0 for row in timed),
                    min(examined), max(examined), min(sorted_rows), max(sorted_rows),
                    *latencies([row[4] for row in timed], 1e9)]
            for offset in (4, 5):
                statements = writes["events"][offset::2]
                line.extend([len(statements), sum(row[7] != 0 for row in statements),
                             *latencies([row[4] for row in statements], 1e9)])
            timed_plans = plans[2:2 + n]
            line.extend([len(timed_plans), sum(row[7] != 0 for row in timed_plans),
                         *latencies([row[4] for row in timed_plans], 1e9),
                         sum(row[12] for row in timed), sum(row[13] for row in timed),
                         sum(row[12:14] == [0, 0] for row in timed), sum(row[14] for row in timed),
                         *delta,
                         sum(ns >= 1000000000 for ns in elapsed)])
            line.append(int(meets_goal(elapsed)) if mode == "all" else "")
            result.append(",".join(map(str, line)))
    assert len(http_ids) == 8 * regular + 4 * full + 12 * 5
    assert len(event_ids) == 2 * len(http_ids) + 24 * (write_n + 2)
    assert set(signatures) == {"EXPLAIN", "INSERT", "UPDATE"}
    assert 1 <= len(selects) <= 2 and len(set(signatures.values()) | selects) == 3 + len(selects)
    return "\n".join(result) + "\n"


def negatives(data, smoke, jar):
    # The 19th and 48th order statistics set the cutoffs. 1 second itself fails.
    for n, rank in ((20, 19), (50, 48)):
        assert percentile(range(n, 0, -1), 95) == rank
        assert percentile(range(n, 0, -1), 99) == n
        assert meets_goal([1000000000] * (n - rank) + [999999999] * rank)
        assert not meets_goal([1000000000] * (n - rank + 1) + [999999999] * (rank - 1))
    group = data["groups"][0]
    arm = group["arms"][0]
    row, event = arm["calls"][2], arm["reads"][2]
    plan = arm["explains"][2]
    indexed = group["arms"][1]
    ranged = indexed["reads"][2]
    full = data["groups"][4]["arms"][0]
    # Remove all day-index fetches from the formal batch, keeping the totals coherent.
    missing = indexed["fetches"][1].copy()
    missing[4] -= missing[1] - indexed["fetches"][0][1]
    missing[1] = indexed["fetches"][0][1]
    cases = [(data, "jar", ""), (data["scripts"], "capture", ""), (data, "samples", 0),
             (group, "damagedPct", 5), (group["fixture"], 6, 1), (arm, "index", INDEX),
             (row, "status", 503), (row, "page", 2), (row["ids"], 0, 0), (row, "end", row["start"]),
             (row, "request", arm["calls"][0]["request"]), (event, 4, 0), (event, 6, 0), (event, 7, 1),
             (arm["calls"][-3], "version", row["version"]), (arm["calls"][-2], "public", row["public"]),
             (group["arms"][1]["calls"][0], "version", "0" * 64),
             (arm["writes"]["events"][4], 9, 0), (arm["writes"]["events"][5], 10, "INSERT"),
             (arm["writes"]["readback"], 1, 0), (arm, "restored", []), (arm, "reads", []),
             (data, "allSamples", 0), (data, "writeSamples", 0), (arm, "explains", []),
             (plan, 0, event[0] + 1), (plan, 1, event[1] + 1), (plan, 2, event[3]),
             (plan, 4, 0), (plan, 5, 1), (plan, 6, 0), (plan, 7, 1), (plan, 9, 1),
             (plan, 10, "SELECT"), (plan, 11, "0" * 64), (plan, 12, 1), (plan, 13, 1),
             (event, 5, 0), (event, 14, 2), (event, 11, plan[11]),
             (ranged, 12, 1), (ranged, 13, 0), (ranged, 5, data["size"]),
             (full, "calls", full["calls"][:-1]), (full["writes"], "events", full["writes"]["events"][:-2]),
             (arm["fetches"][0], 1, 1), (arm["fetches"], 1, arm["fetches"][0]),
             (indexed["fetches"], 1, missing), (arm["fetches"][1], 5, arm["fetches"][0][5] + 1),
             (arm["fetches"][1], 4, 0)]
    for obj, key, altered in cases:
        original = obj[key]
        try:
            obj[key] = altered
            verify(data, smoke, jar)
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
    parser.add_argument("record", type=Path, nargs="?")
    parser.add_argument("--jar", type=Path)
    parser.add_argument("--csv", type=Path)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    if args.smoke and not (args.jar and args.record):
        parser.error("--smoke requires a record and --jar")
    expected = digest(args.jar) if args.jar else read(HERE.parent / "rebuild.json")["jarSha256"]
    raw = read(args.record or HERE / "observed.json")
    summary = verify(raw, args.smoke, expected)
    rejected = negatives(raw, args.smoke, expected)
    if args.record is None:
        assert (HERE / "observed.csv").read_text("utf-8-sig") == summary
    if args.csv:
        with args.csv.open("x", encoding="utf8", newline="\n") as output:
            output.write(summary)
    print(summary, end="")
    print("PASS", rejected, "alterations rejected")
