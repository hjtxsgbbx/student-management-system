"""Independently recompute the archived load table from anonymized local observations."""
from collections import Counter
from pathlib import Path
import argparse
import math
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "第十九轮"))
from strict_build import read


def require(condition, label):
    if not condition:
        raise ValueError(label)


def number(value):
    return type(value) in (int, float) and math.isfinite(value)


def integers(record, fields):
    return all(type(record[key]) is int for key in fields)


def verify(directory):
    data = read(directory / "samples.json")
    report = (directory / "load.md").read_text(encoding="utf-8")
    check(data, report)


def check(data, report):
    require(data["jarSha256"] == "da6b16a6d3211c572801bb798a9dc6a82df7f4e2805c3a1d1aed53e8c8430380"
            and data["jarSha256"] in report and data["passed"] is True, "build or status")
    prose = report.splitlines()
    require(prose and prose[-1] == "PASS。复验前后的 JAR 摘要一致。"
            and [line for line in prose if "PASS" in line or "FAIL" in line] == [prose[-1]], "report conclusion")
    summaries = [line for line in prose if line.startswith("报名错误")]
    require(summaries == ["报名错误 0/1080，完成名单、递补和审计核对 9/9 门。"], "report summary")
    require(data["percentileMethod"] == "nearest rank, ceil(percent * N / 100), all attempts including errors",
            "percentile method")
    require(integers(data, ("attempts", "plannedAttempts", "errors")), "total type")
    require(data["attempts"] == data["plannedAttempts"] == 1080 and data["errors"] == 0, "summary")
    lines = [[v.strip() for v in line.strip("|").split("|")] for line in report.splitlines()
             if line.startswith(("| 1 |", "| 2 |", "| 3 |"))]
    expected = [(r, w) for r in (1, 2, 3) for w in (1, 8, 24)]
    require(len(lines) == len(data["batches"]) == len(expected), "missing or additional batches")
    for pair, batch, cells in zip(expected, data["batches"], lines, strict=True):
        require(integers(batch, ("round", "workers", "attempts", "errors", "enrolled",
                                 "waiting", "databaseSamples")), "batch count type")
        require(pair == (batch["round"], batch["workers"]), "batch order")
        samples = batch["samples"]
        require(len(samples) == batch["attempts"] == 120 and batch["errors"] == 0, "size")
        require(all(set(row) == {"status", "latencyMs"} for row in samples), "unexpected data")
        counts = Counter(row["status"] for row in samples)
        require(counts == {"ENROLLED": 30, "WAITING": 90} and batch["rosterVerified"] is True, "outcomes")
        require(batch["enrolled"] == 30 and batch["waiting"] == 90, "mismatched counts")
        require(all(number(row["latencyMs"]) and row["latencyMs"] >= 0 for row in samples),
                "invalid latency")
        ms = sorted(row["latencyMs"] for row in samples)
        require(all(number(batch[key]) for key in ("p50Ms", "p95Ms", "p99Ms", "maxMs",
                                                   "elapsedSeconds", "requestsPerSecond"))
                and batch["elapsedSeconds"] > 0, "invalid measurement")
        percentiles = [ms[(p * len(ms) + 99) // 100 - 1] for p in (50, 95, 99, 100)]
        require(percentiles == [batch[k] for k in ("p50Ms", "p95Ms", "p99Ms", "maxMs")], "percentiles")
        snapshots = batch["databaseThreads"]
        require(len(snapshots) == batch["databaseSamples"] > 0, "missing database readings")
        require(all(len(row) == 2 and all(type(n) is int and n >= 0 for n in row)
                    for row in snapshots), "database counts")
        running, connected = zip(*snapshots, strict=True)
        seconds = batch["elapsedSeconds"]
        require(math.isclose(batch["requestsPerSecond"], 120 / seconds), "throughput")
        result = [*pair, 120, 0, 30, 90, f"{seconds:.1f}", f"{120/seconds:.1f}"]
        result.extend(f"{v:.1f}" for v in percentiles)
        result.extend([len(snapshots), max(running), max(connected), "通过"])
        require(list(map(str, result)) == cells, "report row " + str(pair))
        print(" ".join(cells))
    print("PASS: 1080 requests, 9 batches, nearest ranks and thread peaks match the report.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, nargs="?", default=Path(__file__).parent)
    verify(parser.parse_args().folder)
