"""Recompute the captured workload with the exact packaged inputs, independent of Git line endings."""
from pathlib import Path
import sys

import verify as matrix


def main():
    if not __debug__:
        sys.exit("Run without -O")
    root = Path(__file__).resolve().parent
    assert matrix.HERE == root
    # Relocate only the input root. The captured checker and every input hash stay unchanged.
    migration = matrix.MIGRATION.relative_to(matrix.BACKEND)
    matrix.BACKEND = root / "inputs"
    matrix.MIGRATION = matrix.BACKEND / migration
    expected = matrix.read(root.parent / "rebuild.json")["jarSha256"]
    data = matrix.read(root / "observed.json")
    csv = matrix.verify(data, False, expected)
    assert (root / "observed.csv").read_text("utf-8-sig") == csv
    assert matrix.negatives(data, False, expected) == 22
    print("PASS 12 measured workloads, 22 alterations rejected, 7 original backend inputs")


if __name__ == "__main__":
    main()
