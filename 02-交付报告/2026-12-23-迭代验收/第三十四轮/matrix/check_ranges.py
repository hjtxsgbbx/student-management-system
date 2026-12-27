"""Extra checks of the observed 8.4.11 fixture, independent of percentile reporting."""
from pathlib import Path
import sys

import verify as matrix

HERE = Path(__file__).resolve().parent
# SHA-256 of the SQL_TEXT captured by Performance Schema. It may be truncated.
PREFIX = {
    "SELECT": "b3bb9056eb7b171543808cc4f960b2c12735f4044f8222252f02c28714486c50",
    "EXPLAIN": "7c82e6f39dbbea05167b5079a8197bd7debf29db12b04516dfbcf426bd73f746",
}


def counters(group, arm):
    candidates = group["hits"] + group["damagedPct"] * 500
    # Determine the observed range access from independent batch I/O counters.
    # The two packages actually chose different paths for sparse damaged rows.
    sparse_index = arm["fetches"][1][1] > arm["fetches"][0][1]
    if sparse_index:
        assert group["mode"] == "sparse" and arm["index"]
    if group["mode"] == "sparse" and not group["damagedPct"] and arm["index"]:
        assert sparse_index
    n = 50 if group["mode"] == "all" else 20
    for i, (plan, query) in enumerate(zip(arm["explains"], arm["reads"], strict=True)):
        assert plan[11] == PREFIX["EXPLAIN"] and query[11] == PREFIX["SELECT"]
        assert query[6] == query[8] == candidates
        in_range = query[13] == 1
        if 2 <= i < 2 + n:
            assert in_range == sparse_index
        if in_range:
            assert group["mode"] == "sparse" and arm["index"]
            assert (query[5], tuple(query[12:])) in {
                (4 * candidates, (0, 1, 0)),
                (3 * candidates + 5, (0, 1, 1)),
            }
        else:
            # Some non-timed calls have a different join order. Check each pair of
            # observed counters together, not a fabricated single access plan.
            assert (query[5], tuple(query[12:])) in {
                (50000 + 3 * candidates, (0, 0, 0)),
                (50005 + 2 * candidates, (0, 0, 1)),
            }
    delta = matrix.fetch_delta(arm, bool(arm["index"]), n, bool(sparse_index))
    if sparse_index:
        assert delta == [0, n * (candidates + (53 if not group["damagedPct"] else 52)), 0, 0]
    else:
        assert delta == [0, 0, 0, n * 50000]


def altered(data):
    group = data["groups"][0]
    standard, indexed = group["arms"]
    query = standard["reads"][2]
    bad = [(standard, query, 8, 0), (standard, query, 5, 50000),
           (standard, query, 11, "d" * 64), (standard, standard["explains"][2], 11, "a" * 64),
           (standard, query, 14, 1), (indexed, indexed["reads"][2], 13, 0)]
    for arm, index in ((standard, 3), (indexed, 1)):
        after = arm["fetches"][1].copy()
        after[index] -= 1
        after[4] -= 1
        bad.append((arm, arm["fetches"], 1, after))
    for arm, target, key, replacement in bad:
        original = target[key]
        try:
            target[key] = replacement
            counters(group, arm)
        except AssertionError:
            continue
        finally:
            target[key] = original
        raise ValueError(f"Modified counter accepted, field {key}")
    return len(bad)


def main():
    if not __debug__:
        sys.exit("Use Python without -O")
    migration = matrix.MIGRATION.relative_to(matrix.BACKEND)
    matrix.BACKEND = HERE / "inputs"
    matrix.MIGRATION = matrix.BACKEND / migration
    for label, source in (("pilot", "scale/pilot-build.json"), ("observed", "rebuild.json")):
        jar = matrix.read(HERE.parent / source)["jarSha256"]
        data = matrix.read(HERE / (label + ".json"))
        expected_csv = matrix.verify(data, False, jar)
        assert (HERE / (label + ".csv")).read_text("utf-8-sig") == expected_csv
        if label == "pilot":
            assert matrix.negatives(data, False, jar) == 50
        total = 0
        for group in data["groups"]:
            for arm in group["arms"]:
                counters(group, arm)
                total += len(arm["reads"])
        assert total == 420
        assert altered(data) == 8
        print("PASS", label, total, "sort, server rows, fetch and SQL_TEXT checks, 8 controls")


if __name__ == "__main__":
    main()
