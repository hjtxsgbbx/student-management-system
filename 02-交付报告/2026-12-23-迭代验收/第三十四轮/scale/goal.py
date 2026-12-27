"""Verify recorded runs, report the full-query target and preserve the two date targets."""
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
old = runpy.run_path(str(HERE.parents[1] / "第三十三轮/scale/verify.py"))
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


def full_target(samples):
    assert len(samples) == 100 and samples == sorted(samples)
    return samples[94] < 1_000_000_000


def main():
    prior = HERE.parents[1] / "第三十三轮/scale"
    prev = old["read"](prior / "after.json")
    assert old["verify"](prev) == (prior / "after.csv").read_text("utf-8-sig")
    latest = new["read"](HERE / "after.json")
    assert new["verify"](latest) == (HERE / "after.csv").read_text("utf-8-sig")
    after = {mode: rows(latest, mode) for mode in ("few", "none")}
    zero = elapsed(latest, "none")
    original = runpy.run_path(str(HERE.parents[1] / "第三十一轮/scale/verify.py"))
    baseline_day = original["read"](HERE.parents[1] / "第三十二轮/scale/before.json")
    original["verify"](baseline_day)
    before = {m: rows(baseline_day, m) for m in ("few", "none")}
    assert targets(zero, before, after)
    assert not targets(zero[:94] + [1_000_000_000] * 6, before, after)
    for mode in after:
        assert not targets(zero, before, {**after, mode: before[mode] // 10 + 1})
    print("PASS two date lookups at least 90% fewer examined rows, zero-hit p95 < 1s, 3 controls")
    full = elapsed(latest, "full")
    assert not full_target([0] * 94 + [1_000_000_000] * 6)
    assert full_target([999_999_999] * 95 + [1_200_000_000] * 5)
    assert full_target(full), f"Full-query P95 exceeds strict target, {full[94]} ns"
    print("PASS full-query P95 below one second, observed ns", full[94], "2 controls")
    for mode in ("full", "few", "none"):
        baseline, current = elapsed(prev, mode), elapsed(latest, mode)
        print(mode, "P50/P95/P99 change in percent", *(round(100*(current[i]/baseline[i]-1), 2) for i in (49, 94, 98)))


if __name__ == "__main__":
    if not __debug__:
        sys.exit("Use Python without -O")
    main()
