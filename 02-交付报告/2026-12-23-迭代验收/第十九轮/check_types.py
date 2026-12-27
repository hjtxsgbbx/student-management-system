"""Repeat each type mutation in memory on the previous and current valid records."""
from copy import deepcopy
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import sys
from unittest.mock import patch

HERE = Path(__file__).resolve().parent


def module(name, path):
    spec = spec_from_file_location(name, path)
    obj = module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


def attempt(call, should_pass, name):
    try:
        call()
    except (AssertionError, ValueError):
        if should_pass:
            raise
        print(name, "rejected")
    else:
        if not should_pass:
            raise AssertionError(name + " unexpectedly accepted")
        print(name, "accepted")


if __name__ == "__main__":
    if not __debug__:
        raise ValueError("Remove -O")
    sys.dont_write_bytecode = True
    for folder in (HERE.parent/"第十八轮", HERE):
        old = folder != HERE
        records = module("delivery", folder/"verify_round.py")
        mixed = module("metrics", folder/"mixed"/"verify.py")
        valid = records.get("mixed/samples.json")
        mixed.check(valid)
        records.check_keys_and_trial()
        print(folder.name, "two original reports accepted")
        for key,value in (("errors",False),("attempts",120.0)):
            sample = deepcopy(valid)
            assert type(sample["summary"]["read"][key]) is int
            sample["summary"]["read"][key] = value
            attempt(lambda: mixed.check(sample), old, key)
        original = records.get
        report = original("drill/review.json")
        assert report["reviewToolMatchesOriginal"] is True
        report["reviewToolMatchesOriginal"] = "false"
        with patch.object(records,"get",side_effect=lambda name: report if name=="drill/review.json" else original(name)):
            attempt(records.check_keys_and_trial, old, "tool flag")
    print("PASS three false acceptances reproduced, three rejected, both originals valid")
