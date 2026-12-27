"""Prove that the offline checks reject altered records without editing the evidence."""
from copy import deepcopy
import sys
from unittest.mock import patch

sys.dont_write_bytecode = True
import verify_round as records
from mixed import verify as mixed


def reject(field, action):
    try:
        action()
    except (ValueError, KeyError, AssertionError):
        print("Rejected", field)
        return
    raise AssertionError("Unexpected acceptance: " + field)


def main():
    if not __debug__:
        raise RuntimeError("Assertions required")
    original = records.get
    starting = original("mixed/samples.json")
    mixed.check(starting)
    for key, item, invalid in (("db", "eventsMatch", 1), ("db", "rosterMatches", 1),
                               ("initial", 1, False), ("final", 0, 30.0)):
        changed = deepcopy(starting)
        changed[key][item] = invalid
        reject(f"{key}.{item}", lambda: mixed.check(changed))
    changed = deepcopy(starting)
    for wave, status in ((5, "WAITING"), (6, "ENROLLED")):
        row = next(r for r in changed["samples"] if r["wave"] == wave and r["kind"] == "write")
        row["status"] = status
    assert changed["summary"] == mixed.summarize(changed["samples"])
    reject("early queue with unchanged totals", lambda: mixed.check(changed))

    def wrong_summary():
        result = deepcopy(baseline)
        result[field] = value
        with patch.object(records, "get", side_effect=lambda f: result if f == path else original(f)):
            records.check_tests()

    records.check_tests()
    path = "confirmed/summary.json"
    baseline = original(path)
    for field, value in (("cases", 0), ("nodePassed", 1), ("nodeCases", 2), ("suites", {}),
                         ("sourceSHA256", "0" * 64)):
        reject(field, wrong_summary)
    records.check_visuals()
    path = "conflict/current/results.json"
    missing = original(path)
    del missing["cases"][1]["height"]
    with patch.object(records, "get", side_effect=lambda f: missing if f == path else original(f)):
        reject("missing viewport height", records.check_visuals)
    print("PASS 11 negative controls in memory")


if __name__ == "__main__":
    main()
