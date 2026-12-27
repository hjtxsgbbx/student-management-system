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
        "capture": HERE / "capture.py", "checker": HERE / "verify.py",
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


def verify(data, smoke, jar):
    assert data["scripts"] == inputs()
    assert data["source"] == read(OLD / "rebuild.json")["sourceZipSha256"]
    assert data["schema"] == read(OLD / "sql.json")["01-schema.sql"]
    assert data["fixture"] == FIXTURE and data["mysql"] == "8.4.11 Win64"
    assert data["jar"] == jar and re.fullmatch("[0-9a-f]{64}", jar)
    assert data["smoke"] is smoke and data["warmups"] == 2
    size, n = (1000, 2) if smoke else (50000, 20)
    assert data["size"] == size and data["samples"] == n
    duration = datetime.fromisoformat(data["end"]) - datetime.fromisoformat(data["start"])
    http_ids, event_ids, signatures, snapshots = set(), set(), {}, set()
    prev_http = prev_sql = 0

    def event(record, op, expected):
        nonlocal prev_sql
        thread, number, begin, end, wait, examined, sent, error, sorted_rows, affected, name, sig = record
        assert all(type(item) is int and item >= 0 for item in record[:10])
        assert min(thread, number, wait) > 0 and (thread, number) not in event_ids
        event_ids.add((thread, number))
        assert prev_sql < begin < end and abs(end - begin - wait) <= 1000000
        prev_sql = end
        assert name == op and error == 0 and re.fullmatch("[a-f0-9]{64}", sig)
        assert signatures.setdefault(op, sig) == sig
        if op == "SELECT":
            assert sent == expected and examined >= sent and affected == 0
        else:
            assert affected == 1 and sent == sorted_rows == 0

    result = ["mode,damaged_pct,indexed,approved,distinct_valid_slots,hits,sql_candidates,"
              "http_n,http_errors,http_p50_ms,http_p95_ms,http_p99_ms,read_sql_n,read_sql_errors,"
              "examined_min,examined_max,sort_min,sort_max,read_sql_p50_ms,read_sql_p95_ms,read_sql_p99_ms,"
              "insert_n,insert_errors,insert_p50_ms,insert_p95_ms,insert_p99_ms,"
              "update_n,update_errors,update_p50_ms,update_p95_ms,update_p99_ms,all_valid_p95_lt_1s"]
    assert len(data["groups"]) == 6
    for i, group in enumerate(data["groups"]):
        mode = ("sparse", "half", "all")[i // 2]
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
            calls, reads = arm["calls"], arm["reads"]
            assert len(calls) == len(reads) == n + 5
            for k, (call, query) in enumerate(zip(calls, reads, strict=True)):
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
                event(query, "SELECT", candidates)
                assert query[4] <= (end - start + 1000000) * 1000
            assert len(set(versions.values())) == 2 and len(set(pages.values())) == 3
            writes = arm["writes"]
            assert writes["readback"] == [n + 2, n + 2] and len(writes["events"]) == 2 * (n + 2)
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
            line.append(int(percentile(elapsed, 95) < 1000000000) if mode == "all" else "")
            result.append(",".join(map(str, line)))
    assert len(http_ids) == 12 * (n + 5) and len(event_ids) == len(http_ids) + 24 * (n + 2)
    assert len(set(signatures.values())) == 3
    return "\n".join(result) + "\n"


def negatives(data, smoke, jar):
    group = data["groups"][0]
    arm = group["arms"][0]
    row, event = arm["calls"][2], arm["reads"][2]
    cases = [(data, "jar", ""), (data["scripts"], "capture", ""), (data, "samples", 0),
             (group, "damagedPct", 5), (group["fixture"], 6, 1), (arm, "index", INDEX),
             (row, "status", 503), (row, "page", 2), (row["ids"], 0, 0), (row, "end", row["start"]),
             (row, "request", arm["calls"][0]["request"]), (event, 4, 0), (event, 6, 0), (event, 7, 1),
             (arm["calls"][-3], "version", row["version"]), (arm["calls"][-2], "public", row["public"]),
             (group["arms"][1]["calls"][0], "version", "0" * 64),
             (arm["writes"]["events"][4], 9, 0), (arm["writes"]["events"][5], 10, "INSERT"),
             (arm["writes"]["readback"], 1, 0), (arm, "restored", []), (arm, "reads", [])]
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
