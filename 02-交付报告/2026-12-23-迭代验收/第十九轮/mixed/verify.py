"""Offline check of the anonymous R19 catalog and enrollment measurements."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import re

JAR = "e4adc123fb8d4344c69256db367d1224e396a5c92ffff48b5a0ebb52204a9852"
WIDTH, WAVES, SEATS = 6, 20, 30
SIZE = WIDTH * WAVES
DEFAULT = Path(__file__).with_name("samples.json")


def require(condition, label):
    if not condition:
        raise ValueError(label)


def stats(rows):
    values = sorted(r["endNs"] - r["startNs"] for r in rows)
    result = {"attempts": len(rows), "errors": sum(r["status"] == "ERROR" for r in rows)}
    for p in (50, 95, 99, 100):
        result[f"p{p}Ms"] = values[(len(values) * p + 99) // 100 - 1] / 1_000_000
    return result


def summarize(rows):
    reads = [r for r in rows if r["kind"] == "read"]
    writes = [r for r in rows if r["kind"] == "write"]
    pairs = [(r, w) for r in reads for w in writes
             if max(r["startNs"], w["startNs"]) < min(r["endNs"], w["endNs"])]
    return dict(read=stats(reads), write=stats(writes), overall=stats(rows),
                overlappingPairs=len(pairs), overlappingReads=len({id(r) for r, _ in pairs}),
                overlappingWaves=len({r["wave"] for r, _ in pairs}),
                enrolled=sum(w["status"] == "ENROLLED" for w in writes),
                waiting=sum(w["status"] == "WAITING" for w in writes))


def check(data):
    require(set(data) == {"jarSha256", "startedUtc", "mysql", "initial", "samples", "final",
                          "db", "summary", "finished"}, "unexpected fields")
    require(data["jarSha256"] == JAR and data["finished"] is True, "build or run incomplete")
    require(datetime.fromisoformat(data["startedUtc"]).utcoffset().total_seconds() == 0, "UTC")
    require(re.fullmatch(r"8\.4\.\d+ Win64", data["mysql"]), "database")
    require(all(type(n) is int for k in ("initial", "final") for n in data[k]), "catalog type")
    require(data["db"]["eventsMatch"] is True and data["db"]["rosterMatches"] is True, "database flags")
    require(all(type(data["db"][k]) is int for k in ("members", "queued", "events")), "database type")
    require(data["initial"] == [SEATS, 0, 0] and data["final"] == [SEATS, SEATS, SIZE-SEATS], "catalog")
    require(data["db"] == dict(members=SEATS, queued=SIZE-SEATS, events=SIZE,
                               rosterMatches=True, eventsMatch=True), "database checks")
    rows = data["samples"]
    require(len(rows) == 2 * SIZE, "attempt count")
    for row in rows:
        read = row["kind"] == "read"
        require(set(row) == {"kind", "wave", "startNs", "endNs", "status"} |
                ({"counts"} if read else set()), "sample fields")
        require(row["kind"] in ("read", "write") and all(type(row[k]) is int for k in
                ("wave", "startNs", "endNs")) and 0 <= row["startNs"] < row["endNs"], "timing")
        require(row["status"] in (("OK",) if read else ("ENROLLED", "WAITING")), "failed attempt")
    last = 0
    for wave in range(1, WAVES+1):
        group = [r for r in rows if r["wave"] == wave]
        require(len(group) == WIDTH*2 and sum(r["kind"] == "read" for r in group) == WIDTH, "wave")
        require(last <= min(r["startNs"] for r in group), "wave order")
        expected = max(0, min(WIDTH, SEATS - (wave - 1) * WIDTH))
        require(sum(r["status"] == "ENROLLED" for r in group) == expected, "premature queue")
        last = max(r["endNs"] for r in group)
    summary = summarize(rows)
    require(json.dumps(summary, sort_keys=True, allow_nan=False) == json.dumps(data["summary"], sort_keys=True, allow_nan=False), "statistics")
    require(summary["enrolled"] == SEATS and summary["waiting"] == SIZE-SEATS, "write counts")
    require(summary["overlappingWaves"] > 0, "no overlapping reads and writes")
    reads = [r for r in rows if r["kind"] == "read"]
    writes = [r for r in rows if r["kind"] == "write"]
    for r in reads:
        cap, joined, waiting = r["counts"]
        require(all(type(n) is int and n >= 0 for n in r["counts"]) and cap == SEATS
                and joined == min(SEATS, joined+waiting), "invalid capacity or queue")
        for status, n in (("ENROLLED", joined), ("WAITING", waiting)):
            matches = [w for w in writes if w["status"] == status]
            require(sum(w["endNs"] <= r["startNs"] for w in matches) <= n <=
                    sum(w["startNs"] < r["endNs"] for w in matches), "impossible read")
        require(all(p["counts"][1] <= joined and p["counts"][2] <= waiting
                    for p in reads if p["endNs"] <= r["startNs"]), "read regression")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("samples", nargs="?", type=Path, default=DEFAULT)
    evidence = json.loads(parser.parse_args().samples.read_text(encoding="utf-8"))
    print(json.dumps(check(evidence), indent=2))
    print("PASS")
