"""Recompute the strict one-second criterion per distribution and session count."""
from datetime import datetime
from pathlib import Path
from statistics import median
import sys

from verify import read

HERE = Path(__file__).resolve().parent
LIMIT = 1_000_000_000


def criterion(times):
    assert len(times) == 50 and all(type(t) is int and t > 0 for t in times)
    return sorted(times)[47] < LIMIT


def groups(path, dual):
    record = read(path)
    assert record["jar"] == read(HERE.parent / "rebuild.json")["jarSha256"]
    assert record["size"] == 50000 and record["smoke"] is False
    entries = {}
    for group in record["groups"]:
        if not dual and group["mode"] != "all":
            continue
        damage = group["damagedPct"]
        assert group["hits"] == group["fixture"][6] == 50000 - damage * 500
        for arm in group["arms"]:
            key = (damage, bool(arm["index"]))
            assert key not in entries
            if dual:
                assert len(arm["pairs"]) == 25
                calls = [c for pair in arm["pairs"] for c in pair["calls"]]
            else:
                assert len(arm["calls"]) == 55
                calls = arm["calls"][2:52]
            pages = [c["page"] for c in calls]
            assert pages.count(1) == pages.count(group["hits"] // 25) == 25
            assert all(c["status"] == 200 and c["result"]["total"] == group["hits"] for c in calls)
            values = [c["end"] - c["start"] for c in calls]
            blocks = [round(median(values[i:i+10]) / 1e6) for i in range(0, 50, 10)]
            entries[key] = (criterion(values), sorted(values)[47], sum(t >= LIMIT for t in values), blocks)
    assert entries.keys() == {(d, i) for d in (0, 10) for i in (True, False)}
    return entries, datetime.fromisoformat(record["start"]), datetime.fromisoformat(record["end"])


def main():
    if not __debug__:
        sys.exit("Use Python without -O")
    assert criterion([LIMIT] * 2 + [LIMIT - 1] * 48)
    assert not criterion([LIMIT - 1] * 47 + [LIMIT] * 3)
    reports = [
        ("dual-first", HERE.parent / "duo/first.json", True),
        ("single", HERE / "observed.json", False),
        ("dual-repeat", HERE.parent / "duo/observed.json", True),
    ]
    prev = None
    for label, path, dual in reports:
        rows, start, end = groups(path, dual)
        assert start < end and (prev is None or prev < start)
        prev = end
        for (damage, index), (ok, ns, slow, blocks) in rows.items():
            print(label, damage, int(index), "P95 ns", ns, ">=1s", slow, "MET" if ok else "MISSED", "blocks ms", blocks)
        print(label, "groups below one second", sum(ok for ok, _, _, _ in rows.values()), "of 4")


if __name__ == "__main__":
    main()
