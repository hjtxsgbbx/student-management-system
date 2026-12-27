"""Offline check of 10 observed Q01 edit requests and 20 independent course reads."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
A = ["CLS31", "工作坊"]
B = ["CLS32", "设计工作坊"]
C = ["CLS33", "材料工作坊"]
X = ["Q31-A", "创作课"]
Y = ["Q31-B", "创作实践"]
Z = ["Q31-C", "美术实践"]
EXPECTED = [
    ("other-owner", "peer", A, A, B, 403, "FORBIDDEN", A, None),
    ("student", "student", A, A, B, 403, "FORBIDDEN", A, None),
    ("empty", "owner", A, A, B, 200, None, B, None),
    ("stale", "owner", B, A, C, 409, "COURSE_CHANGED", B, None),
    ("has-member", "owner", B, B, C, 409, "COURSE_HISTORY", B, None),
    ("offered", "owner", X, X, Y, 409, "ALREADY_OFFERED", X, None),
    ("office-empty", "office", X, X, Y, 200, None, Y, 1),
    ("office-stale", "office", Y, X, Z, 409, "OFFERING_CHANGED", Y, None),
    ("required", "office", Y, Y, Z, 409, "REQUIRED_SUBJECT", Y, None),
    ("has-session", "office", Y, Y, Z, 409, "COURSE_HISTORY", Y, None),
]


def verify(record):
    assert record["jar"] == json.loads((HERE.parent / "rebuild.json").read_text("utf8"))["jarSha256"]
    assert record["script"] == sha256((HERE / "q01.py").read_bytes()).hexdigest()
    assert record["seed"] == "077c9cbbb50b955ff35a53e11c7984a8236797f29d756623b3992cb2a6d09880"
    columns = ("label", "who", "previous", "expected", "proposed", "status", "error", "after", "revision")
    assert [tuple(r[k] for k in columns) for r in record["checks"]] == EXPECTED
    ids = [key for row in record["checks"] for key in row["requests"]]
    assert all(isinstance(r["requests"], list) and len(r["requests"]) == 3 and
               all(isinstance(x, str) for x in r["requests"]) for r in record["checks"])
    assert type(record["checks"][6]["revision"]) is int
    assert len(set(ids)) == 30 and all(re.fullmatch(r"[a-f0-9]{64}", item) for item in ids)


if __name__ == "__main__":
    if not __debug__:
        sys.exit("Use Python without -O")
    if len(sys.argv) > 2:
        sys.exit("verify.py [record.json]")
    source = Path(sys.argv[1]) if len(sys.argv) == 2 else HERE / "q01.json"
    result = json.loads(source.read_text("utf8"))
    verify(result)
    for n in range(10):
        edited = deepcopy(result)
        row = edited["checks"][n]
        row["after"] = row["previous"] if row["status"] == 200 else row["proposed"]
        try:
            verify(edited)
        except AssertionError:
            continue
        raise SystemExit("Accepted inconsistent readback")
    print("PASS Q01: 10 edits with 20 readbacks, 2 accepted, 8 rejected, 10 invalid variants rejected")
