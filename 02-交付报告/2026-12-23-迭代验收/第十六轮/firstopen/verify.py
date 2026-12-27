"""Offline checks for both archived samples or one new collection."""
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
from statistics import median
import sys

ROOT = Path(__file__).resolve().parent
JAR = "f3b298fa8dff7dab45386e862c15c90745b4a7a83791b150dd950795e91e6cbd"
ARCHIVES = {
    "first": "ee2a064b3b732027fafebcc5acf7ab639a017bc3512c1c2e39a9342cfb546bf0",
    "confirmed": "57964cff33ea1da75d538ee9651797afc29bc1cebf6a423419d271cb57fbf935",
}
ORDER = list(product(("mock", "live"), (1, 2, 3), ("first", "repeat")))


def check(condition, msg):
    if not condition:
        raise SystemExit("Mismatch: " + msg)


def audit(path, archive=None):
    raw = (path / "results.json").read_bytes()
    if archive:
        check(sha256(raw).hexdigest() == ARCHIVES[archive], archive + " results digest")
    data = json.loads(raw)
    early = archive == "first"
    source = (ROOT / "run.py").read_bytes()
    if early:
        source = b"".join(s for s in source.splitlines(keepends=True) if b"X-SMS-Client" not in s)
    check(sha256(source).hexdigest() == data["run"], "collector digest")
    check(data["jar"] == JAR and data["timeoutMs"] == 2500 and data["channel"] == "chromium",
          "release, browser or threshold")
    rows = data["rows"]
    check(len(rows) == len(ORDER), "sample count")
    prev = 0
    for i, (row, key) in enumerate(zip(rows, ORDER)):
        label = str(key)
        check(tuple(row[k] for k in ("mode", "pair", "phase")) == key, label)
        start, end = row["start"], row["end"]
        check(prev < start < end and row["requests"] > 0, label + " serial")
        prev = end
        check(row["errors"] == row["external"] == 0, label + " page")
        check(all(start <= t <= end for _, _, t in row["api"] + row["responses"]), label + " events")
        mock = row["mode"] == "mock"
        if mock:
            size, misses, hits = row["cache"]
            check((size == 0 and misses > 0) if row["phase"] == "first" else (size > 0 and hits > 0),
                  label + " fixture cache")
        if early and i == 0:
            check(row["stage"] == "goto" and "load" not in row and
                  start + 2_500_000 <= row["timeout"] <= end and
                  all(t > row["timeout"] for _, _, t in row["api"]), label + " first timeout")
            continue
        check(row["document"] == 200 and start < row["load"] < end, label + " load")
        if early and not mock:
            check(row["stage"] == "visible" and row["error"] == "TimeoutError" and
                  [(k, s) for k, s, _ in row["responses"]] == [("identity", 401)] and
                  "visible" not in row, label + " invalid setup")
            continue
        check(row["stage"] == "finished" and "error" not in row and row["failed"] == 0, label + " result")
        check(row["load"] < row["visible"] < end, label + " visible")
        check(all(row[k] is True for k in ("teacher", "dashboard", "progressOK", "schedule"))
              and row["groups"] == row["queue"] == (0 if mock else 5), label + " dashboard")
        expected = ["identity"] + ["grades", "schedule"] * (2 if mock else 1)
        for field, status in (("api", "GET"), ("responses", 200)):
            names = expected + (["other"] if field == "api" and not mock else [])
            check(sorted((k, s) for k, s, _ in row[field]) == sorted((k, status) for k in names),
                  label + " " + field)
        if mock:
            check(row["refreshed"] is True, label + " refresh")
        count, transferred = row["resources"]
        check(0 <= transferred <= count and count > 0, label + " resources")
    print(archive or "new", "verified", data["jar"])
    for mode, phase in product(("mock", "live"), ("first", "repeat")):
        subset = [r for r in rows if r["mode"] == mode and r["phase"] == phase]
        if early and mode == "live":
            print(mode, phase, "excluded: identity 401 x3")
            continue
        for metric in ("load", "visible"):
            ms = [(r[metric] - r["start"]) / 1000 for r in subset if metric in r]
            print(mode, phase, metric, "n", len(ms), "missing", len(subset) - len(ms),
                  ">2500", sum(t > 2500 for t in ms), "median", round(median(ms), 3), "max", max(ms))
    return tuple(data[k] for k in ("fixture", "sql", "server", "browser", "pytest", "playwright", "python"))


if __name__ == "__main__":
    if len(sys.argv) == 1:
        check(audit(ROOT / "first", "first") == audit(ROOT / "confirmed", "confirmed"), "environment")
    else:
        audit(Path(sys.argv[1]))
