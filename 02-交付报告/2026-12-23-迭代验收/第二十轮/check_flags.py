"""Exercise the build verifier against individual changes, without modifying the source records."""
from copy import deepcopy
from pathlib import Path
import importlib.util
import json
import sys
import contextlib
import io
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent
RECORDS = ROOT.parent/"第十九轮"
TARGETS = ("merge.json", "rebuild.json", "changes.json", "bundle-verified.json")
COUNTEREXAMPLES = (
    ("merge.json","staticChecks","false"), ("merge.json","clean","false"),
    ("merge.json","fsckConnectivity",1), ("bundle-verified.json","equalSourceBytes","false"),
    ("rebuild.json","sourceFileBytesMatchWorktree",False),
)


def run(records, *, baseline=False):
    read = records.get
    result = {}
    expected = {key:read(key) for key in TARGETS}
    with contextlib.redirect_stdout(io.StringIO()):
        records.check_build()
    for filename, field, invalid in COUNTEREXAMPLES:
        sample = deepcopy(expected[filename])
        assert sample[field] is True
        sample[field] = invalid
        state = "accepted"
        with patch.object(records, "get", side_effect=lambda k: sample if k==filename else read(k)):
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    records.check_build()
            except (AssertionError, ValueError):
                state = "rejected"
        assert (state == "accepted") == baseline, (filename,field,state)
        result[filename+"."+field] = {"value":invalid,"result":state}
    return result


def load_records():
    sys.path.insert(0,str(RECORDS))
    spec = importlib.util.spec_from_file_location("evidence", RECORDS/"verify_round.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O")
    current = run(load_records())
    import strict_build
    recorded = strict_build.read(ROOT/"flags.json")
    expected = {
        "originalQa": "ee4ade6c3aa9b19d9da54304d28e78f0b7c4f799",
        "originalScript": "0fb82e54add146c89721674838ade20e78adee9b22f4fb909f49f48ad59ea937",
        "current": current,
        "original": {k:dict(value=v["value"], result="accepted") for k,v in current.items()},
    }
    # Comparing serialized JSON also distinguishes boolean true from integer 1.
    assert json.dumps(recorded, sort_keys=True) == json.dumps(expected, sort_keys=True)
    print("PASS five actual check_build calls rejected changed fields")
