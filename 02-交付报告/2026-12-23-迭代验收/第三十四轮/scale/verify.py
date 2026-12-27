"""Verify saved timing intervals, versions, request IDs and exact page order without a DB."""
import argparse
from copy import deepcopy
from datetime import datetime
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parents[1] / "第三十轮"
TERMS = {"full": "java2026a", "few": "20370916", "none": "20370917"}
SIGNATURE = "b3bb9056eb7b171543808cc4f960b2c12735f4044f8222252f02c28714486c50"


def strict(pairs):
    result = {}
    for k, v in pairs:
        if k in result:
            raise ValueError("Repeated field")
        result[k] = v
    return result


def read(path):
    return json.loads(path.read_text("utf8"), object_pairs_hook=strict)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def percentile(values, q, units):
    return f"{sorted(values)[math.ceil(len(values) * q / 100) - 1] / units:.3f}"


def verify(data, smoke=False, pilot=False):
    root = HERE.parent
    check = read(HERE.parent / "sql.json")
    assert data["sql"] == {"01-schema.sql": check["01-schema.sql"], "03-indexes-mysql.sql": check["03-indexes-mysql.sql"],
                           "shifted.sql": "b06f13f79cc093cb0a81699c0f7e8a9fd4a133685703db421732bdbfd5f9e9e2"}
    assert data["jar"] == read(HERE / "pilot-build.json" if pilot else root / "rebuild.json")["jarSha256"]
    assert data["collector"] == digest(HERE / "parallel.py") and data["base"] == digest(PRIOR / "scale/collect.py")
    assert data["index"] == ["idx_approval_day","YES","1","1","1"]
    assert data["mysql"] == "8.4.11 Win64" and data["smoke"] is smoke
    assert data["counts"] == [50001, 50001, 3, 31, 50000, 1, 1] and data["approved"] == 50001
    duration = datetime.fromisoformat(data["end"]) - datetime.fromisoformat(data["start"])
    http_ids, sql_ids, versions = set(), set(), {}
    times = {m: [] for m in TERMS}
    waits = {m: [] for m in TERMS}
    sql_overlaps = dict.fromkeys(TERMS, 0)
    prior_http, prior_sql = 0, 0

    def request_id(key):
        assert re.fullmatch("[a-f0-9]{64}", key) and key not in http_ids
        http_ids.add(key)

    def query(call, mode, office, page, added=False):
        assert call["status"] == 200 and call["actor"] == office
        assert call["term"] == TERMS[mode] and call["requested"] == page
        request_id(call["request"])
        start, end = call["start"], call["end"]
        assert type(start) is type(end) is int and prior_http < start < end < duration.total_seconds() * 1e9
        count = (50001 if added else 50000) if mode == "full" else 31 if mode == "few" else 0
        assert call["result"] == dict(page=page, size=25, total=count)
        begin = (page - 1) * 25
        if mode == "full":
            expected = list(range(count - 1, -1, -1)[begin:begin + 25])
        elif mode == "few":
            expected = list(range(49600, 0, -1600)[begin:begin + 25])
        else:
            expected = []
        assert call["ids"] == expected and all(type(i) is int for i in call["ids"])
        tag = "changed" if added else mode
        version = call["version"]
        assert re.fullmatch("[0-9a-f]{64}", version)
        if tag not in versions:
            assert version not in versions.values()
            versions[tag] = version
        assert version == versions[tag]
        return end - start

    def sql(events, size, calls, mode="full"):
        nonlocal prior_sql
        n = len(calls)
        assert len(events) == n
        # Use spans within the same clock. MySQL displays picoseconds, the client nanoseconds.
        # The two SQL events are not attributed to individual accounts.
        span = max(c["end"] for c in calls) - min(c["start"] for c in calls)
        assert max(e[3] for e in events) - min(e[2] for e in events) <= (span + 1_000_000) * 1000
        elapsed = sorted(c["end"] - c["start"] for c in calls)
        waits_ps = sorted(e[4] for e in events)
        assert all(w <= (t + 1_000_000) * 1000 for t, w in zip(elapsed, waits_ps, strict=True))
        for event in events:
            thread, number, begin, end, wait, examined, sent, err, sorted_rows, statement = event
            assert all(type(x) is int for x in event[:-1])
            assert (thread, number) not in sql_ids and min(thread, number) > 0
            sql_ids.add((thread, number))
            assert prior_sql < begin < end and abs(end - begin - wait) < 1000000 and wait > 0
            assert statement == SIGNATURE and err == 0
            expected = size if mode == "full" else 31 if mode == "few" else 0
            assert (examined, sent, sorted_rows) == (4 * expected, expected, expected)
            if mode != "full":
                assert examined <= 0.1 * 4 * size
        prior_sql = max(e[3] for e in events)
        return len({e[0] for e in events}) == n and max(e[2] for e in events) < min(e[3] for e in events)

    rounds = 1 if smoke else 50
    assert len(data["warmup"]) == 3 and len(data["pairs"]) == rounds * 3
    order = ["full", "few", "none"]
    for i, record in enumerate(data["warmup"] + data["pairs"]):
        turn = max(0, i // 3 - 1)
        mode = order[(i + turn) % 3]
        assert record["mode"] == mode and len(record["calls"]) == 2
        last = {"full": 2000, "few": 2, "none": 1}[mode]
        pages = (last, 1) if turn % 2 else (1, last)
        calls = record["calls"]
        durations = [query(c, mode, j, pages[j]) for j, c in enumerate(calls)]
        assert max(c["start"] for c in calls) < min(c["end"] for c in calls)
        prior_http = max(c["end"] for c in calls)
        overlapped = sql(record["sql"], 50000, calls, mode)
        if i >= 3:
            times[mode].extend(durations)
            waits[mode].extend(row[4] for row in record["sql"])
            sql_overlaps[mode] += int(overlapped)

    change = data["change"]
    assert change["actor"] == 1 and change["status"] == 200
    request_id(change["request"])
    reads = change["reads"]
    for j, (p, event) in enumerate(zip([1, 2, 1, 2, 2001], reads, strict=True)):
        query(event["call"], "full", 0, p, j != 0)
        prior_http = event["call"]["end"]
        sql(event["sql"], 50000 + int(j != 0), [event["call"]])
    ids = [r["call"]["ids"] for r in reads]
    assert ids[0][-1] == ids[1][0] and ids[1] == ids[3]
    assert ids[2] + ids[3] == list(range(50000, 49950, -1)) and ids[4] == [0]
    assert len(versions) == 4 and len(http_ids) == 6 * rounds + 12 and len(sql_ids) == len(http_ids) - 1
    results = ["类型,请求,错误,主查询,每请求检查行数,SQL重叠对数,HTTP_P50_ms,HTTP_P95_ms,HTTP_P99_ms,SQL_P95_ms,SQL_P99_ms"]
    for m, label in zip(order, ["全部命中", "命中31条", "无命中"], strict=True):
        assert len(times[m]) == len(waits[m]) == 2 * rounds
        if m == "full":
            assert sql_overlaps[m] > 0
        examined = [event[5] for pair in data["pairs"] if pair["mode"] == m for event in pair["sql"]]
        assert len(set(examined)) == 1
        stats = [percentile(times[m], q, 1e6) for q in (50, 95, 99)]
        stats += [percentile(waits[m], q, 1e9) for q in (95, 99)]
        results.append(",".join(map(str, [label, len(times[m]), 0, len(waits[m]), examined[0], sql_overlaps[m], *stats])))
    return "\n".join(results) + "\n"


def negatives(data, pilot=False):
    top = ("pairs", 0)
    a = top + ("calls", 0)
    b = top + ("calls", 1)
    s = top + ("sql", 0)
    examples = [
        (("change", "reads", 0, "call", "end"), data["change"]["reads"][0]["call"]["start"] + 1),
        (("jar",), "0" * 64), (("collector",), ""), (("smoke",), True), (("counts", 3), 0),
        (a + ("actor",), 1), (a + ("status",), 503), (a + ("term",), "other"),
        (a + ("result", "total"), 49999), (a + ("ids", 0), 1), (a + ("version",), "0" * 64),
        (a + ("request",), data["pairs"][0]["calls"][1]["request"]),
        (b + ("start",), data["pairs"][0]["calls"][0]["end"] + 10),
        (s + (2,), -1), (s + (4,), 1), (s + (5,), 1), (s + (6,), 9), (s + (7,), 23),
        (s + (8,), 10), (s + (9,), "0" * 64), (top + ("sql",), []),
        (("pairs", 1, "calls", 0, "ids", 0), 100), (("pairs", 2, "calls", 0, "ids"), [0]),
        (("pairs", 1, "sql", 0, 5), 200000), (("pairs", 2, "sql", 0, 6), 50000),
        (("pairs", 1, "sql", 0, 8), 50000), (("index", 1), "NO"),
        (("change", "actor"), 0), (("change", "reads", 1, "call", "version"), data["pairs"][0]["calls"][0]["version"]),
        (("change", "reads", 2, "call", "ids", 0), 49999), (("approved",), 50000),
    ]
    for path, value in examples:
        edited = deepcopy(data)
        parent = edited
        for key in path[:-1]:
            parent = parent[key]
        parent[path[-1]] = value
        try:
            verify(edited, pilot=pilot)
        except AssertionError:
            continue
        raise ValueError(f"Accepted altered field {path}")
    return len(examples)


if __name__ == "__main__":
    if not __debug__:
        sys.exit("Use Python without -O")
    parser = argparse.ArgumentParser()
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--pilot", action="store_true")
    parser.add_argument("record", type=Path, nargs="?")
    args = parser.parse_args()
    if args.smoke and args.record is None:
        parser.error("Supply a smoke record path")
    stem = "pilot" if args.pilot else "after"
    original = read(args.record or HERE / (stem+".json"))
    summary = verify(original, args.smoke, args.pilot)
    print(summary, end="")
    if not args.smoke:
        if args.record is None:
            assert (HERE / (stem+".csv")).read_text("utf-8-sig") == summary
        print("PASS", negatives(original, args.pilot), "altered inputs rejected and 300 requests checked")
