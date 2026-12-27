"""Independently recompute the fourth round load table from anonymized local observations."""
from collections import Counter
from pathlib import Path
import argparse
import json
import math


def require(condition, label):
    if not condition:
        raise ValueError(label)


def verify(directory):
    data = json.loads((directory / "samples.json").read_text(encoding="utf-8"))
    report = (directory / "load.md").read_text(encoding="utf-8")
    require(data["jarSha256"] in report and data["passed"] and "PASS" in report, "build or status")
    require(data["attempts"] == data["plannedAttempts"] == 1080 and data["errors"] == 0, "summary")
    lines = [[v.strip() for v in line.strip("|").split("|")] for line in report.splitlines()
             if line.startswith(("| 1 |", "| 2 |", "| 3 |"))]
    expected = [(r, w) for r in (1, 2, 3) for w in (1, 8, 24)]
    require(len(lines) == len(data["batches"]) == len(expected), "missing or additional batches")
    for pair, batch, cells in zip(expected, data["batches"], lines, strict=True):
        require(pair == (batch["round"], batch["workers"]), "batch order")
        samples = batch["samples"]
        require(len(samples) == batch["attempts"] == 120 and batch["errors"] == 0, "size")
        require(all(set(row) == {"status", "latencyMs"} for row in samples), "unexpected data")
        counts = Counter(row["status"] for row in samples)
        require(counts == {"ENROLLED": 30, "WAITING": 90} and batch["rosterVerified"], "outcomes")
        require(batch["enrolled"] == 30 and batch["waiting"] == 90, "mismatched counts")
        ms = sorted(row["latencyMs"] for row in samples)
        require(all(math.isfinite(v) and v >= 0 for v in ms), "invalid latency")
        percentiles = [ms[(p * len(ms) + 99) // 100 - 1] for p in (50, 95, 99, 100)]
        require(percentiles == [batch[k] for k in ("p50Ms", "p95Ms", "p99Ms", "maxMs")], "percentiles")
        snapshots = batch["databaseThreads"]
        require(len(snapshots) == batch["databaseSamples"] > 0, "missing database readings")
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
