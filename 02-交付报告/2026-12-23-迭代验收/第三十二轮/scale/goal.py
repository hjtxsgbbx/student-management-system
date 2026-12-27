"""Verify both samples, then test the two quantitative targets set after round 31."""
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
old = runpy.run_path(str(HERE.parents[1] / "第三十一轮/scale/verify.py"))
new = runpy.run_path(str(HERE / "verify.py"))


def elapsed(data, mode):
    samples = sorted(c["end"] - c["start"] for p in data["pairs"] if p["mode"] == mode for c in p["calls"])
    assert len(samples) == 100
    return samples


def rows(data, mode):
    counts = [e[5] for p in data["pairs"] if p["mode"] == mode for e in p["sql"]]
    assert len(counts) == 100
    return max(counts)


def targets(miss, before, after):
    assert len(miss) == 100 and miss == sorted(miss)
    return miss[94] < 1_000_000_000 and all(
        before[m] > 0 and 0 <= 10 * after[m] <= before[m] for m in ("few", "none"))


def main():
    prev = old["read"](HERE / "before.json")
    assert old["verify"](prev) == (HERE / "before.csv").read_text("utf-8-sig")
    latest = new["read"](HERE / "after.json")
    assert new["verify"](latest) == (HERE / "after.csv").read_text("utf-8-sig")
    before = {mode: rows(prev, mode) for mode in ("few", "none")}
    after = {mode: rows(latest, mode) for mode in ("few", "none")}
    zero = elapsed(latest, "none")
    assert targets(zero, before, after)
    assert not targets(zero[:94] + [1_000_000_000] * 6, before, after)
    for mode in after:
        assert not targets(zero, before, {**after, mode: before[mode] // 10 + 1})
    print("PASS two date lookups at least 90% fewer examined rows, zero-hit p95 < 1s, 3 controls")
    for mode in ("full", "few", "none"):
        baseline, current = elapsed(prev, mode), elapsed(latest, mode)
        print(mode, "P50/P95/P99 change in percent", *(round(100*(current[i]/baseline[i]-1), 2) for i in (49, 94, 98)))


if __name__ == "__main__":
    if not __debug__:
        sys.exit("Use Python without -O")
    main()
