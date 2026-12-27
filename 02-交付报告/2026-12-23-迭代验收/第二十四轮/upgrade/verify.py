"""Offline checks for the V11 -> V12 MySQL upgrade and restart."""
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
OLD = "75e65befe0f61a143cf919c2ff8f826281807d01d11e61069ed3b98db3b929db"
STAMP = "2026-12-24 00:00:00.123456"
V12 = "V12__schedule_log_details.sql"


def digest(file):
    return sha256(file.read_bytes()).hexdigest()


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return result


def reject_number(text):
    raise ValueError("Unexpected numeric representation")


def equal(left, right):
    if json.dumps(left, sort_keys=True, allow_nan=False) != json.dumps(right, sort_keys=True, allow_nan=False):
        raise ValueError("Unexpected record")


def row(tag, size):
    return [tag, "模拟操作人", "升级边界测试", STAMP, size, size * 3,
            sha256(("课" * size).encode("utf8")).hexdigest()]


def check(data, jar=None):
    if not __debug__:
        raise SystemExit("Run without -O")
    equal(data["oldJarSha256"], OLD)
    equal(data["jarSha256"], "88239d845b7e4d2863ecc99e9df2fd1afbb9d7130b0bc0864d9ab604a5a2fb45")
    if jar is not None:
        equal(data["jarSha256"], digest(jar))
    equal(data["probeSha256"], digest(HERE / "probe.py"))
    equal(data["mysql"], "8.4.11 Win64")
    assert datetime.fromisoformat(data["startedUtc"]) < datetime.fromisoformat(data["finishedUtc"])
    equal(data["rejected"], {"old501": 1406, "new4097": 1406, "newNull": 1048})
    equal(data["readiness"], ["UP"] * 3)
    snapshots = data["states"]
    equal(sorted(snapshots), sorted(["seeded", "migrated", "extended", "restart", "stopped"]))
    for phase, state in snapshots.items():
        version = 11 if phase == "seeded" else 12
        history = state["history"]
        equal(state["column"], ["InnoDB", "varchar", 500 if version == 11 else 4096, "NO", "utf8mb4"])
        equal(state["tableCount"], 47)
        equal(len(history), version)
        for index, rec in enumerate(history, 1):
            rank, number, script, checksum, success, timestamp = rec
            equal([rank, number, success], [index, str(index), 1])
            assert script.startswith(f"V{index}__") and script.endswith(".sql")
            assert type(checksum) is int and datetime.fromisoformat(timestamp)
        equal(history[:11], snapshots["seeded"]["history"])
        if version == 12:
            equal(history[-1][2], V12)
            equal(history, snapshots["migrated"]["history"])
        wanted = [row("old500", 500)]
        if phase in ("extended", "restart", "stopped"):
            wanted.insert(0, row("new4096", 4096))
        equal(state["rows"], wanted)
    equal(snapshots["extended"], snapshots["restart"])
    equal(snapshots["extended"], snapshots["stopped"])


if __name__ == "__main__":
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "result.json"
    record = json.loads(path.read_text("utf8"), object_pairs_hook=unique,
                        parse_float=reject_number, parse_constant=reject_number)
    check(record, Path(sys.argv[2]) if len(sys.argv) > 2 else None)
    print("PASS V11 to V12, 500 original characters, 4096 after migration, 3 rejections, no duplicate migration")
