"""Prove that the offline checks reject altered records without editing the evidence."""
from copy import deepcopy
import sys
from unittest.mock import patch

sys.dont_write_bytecode = True
import verify_round as records
import verify_samples
from race import run as race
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
    for field, invalid in (("errors", False), ("attempts", 120.0)):
        changed = deepcopy(starting)
        changed["summary"]["read"][field] = invalid
        reject(f"read {field} type", lambda: mixed.check(changed))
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

    enrolled = original("samples.json")
    report = (records.HERE/"load.md").read_text(encoding="utf8")
    verify_samples.check(enrolled, report)
    for key, invalid in (("passed", "false"), ("rosterVerified", "false"), ("workers", True),
                         ("attempts", 120.0), ("errors", False)):
        changed = deepcopy(enrolled)
        target = changed if key=="passed" else changed["batches"][0]
        target[key] = invalid
        reject(f"load {key}", lambda: verify_samples.check(changed, report))

    raw = original("race/samples.json")
    race.verify(raw)
    changed = deepcopy(raw)
    changed["jarSha256"] = "0"*64
    reject("race wrong build", lambda: race.verify(changed))
    changed = deepcopy(raw)
    row = next(r for r in changed["samples"] if r["kind"]=="delete" and r["pair"][1]["status"]==404)
    delete, rename = row["pair"]
    rename["startNs"], rename["endNs"] = delete["startNs"]-2, delete["startNs"]-1
    row["overlapNs"] = race.overlap(row["pair"])
    changed["summary"] = race.summarize(changed)
    reject("nonoverlapping stale rename before deletion", lambda: race.verify(changed))

    changed = deepcopy(raw)
    changed["summary"]["create"]["readbackFailures"] = False
    reject("race false instead of zero", lambda: race.verify(changed))
    records.check_keys_and_trial()
    for name, path, fields, invalid in (
        ("wrong conflict", "conflict/keys/results.json", ("cases",0,"conflict"), 200),
        ("wrong version", "conflict/keys/results.json", ("cases",0,"observedVersion"), 999),
        ("hidden last row", "conflict/keys/results.json", ("cases",0,"keyEvidence",0,"last","visible"), "false"),
        ("false drill", "drill/review.json", ("attempts",0,"savedCorrect"), "false"),
        ("missing headers", "conflict/keys/results.json", ("cases",0,"keyEvidence",1,"geometry","columns"), []),
        ("wrong version text", "conflict/keys/results.json", ("cases",0,"keyEvidence",1,"geometry","label"), "v3"),
        ("short target", "conflict/keys/results.json", ("cases",0,"keyEvidence",0,"geometry","buttons",1,"width"), 23),
        ("false tool match", "drill/review.json", ("reviewToolMatchesOriginal",), "false"),
        ("boolean attempt", "drill/review.json", ("attempts",0,"attempt"), True),
        ("wrong path", "drill/review.json", ("attempts",0,"method"), "weekly"),
    ):
        result = original(path)
        node = result
        for key in fields[:-1]:
            node = node[key]
        node[fields[-1]] = invalid
        with patch.object(records, "get", side_effect=lambda f: result if f == path else original(f)):
            reject(name, records.check_keys_and_trial)

    records.check_tests()
    path = "confirmed/summary.json"
    baseline = original(path)
    for field, value in (("cases", 0), ("cases", 398.0), ("nodePassed", 1), ("nodeCases", 2), ("suites", {}),
                         ("sourceSHA256", "0" * 64)):
        reject(field, wrong_summary)
    records.check_visuals()
    path = "conflict/current/results.json"
    missing = original(path)
    del missing["cases"][1]["height"]
    with patch.object(records, "get", side_effect=lambda f: missing if f == path else original(f)):
        reject("missing viewport height", records.check_visuals)
    wrong = original(path)
    wrong["cases"][1]["after"][0]["fits"]="false"
    with patch.object(records, "get", side_effect=lambda f: wrong if f == path else original(f)):
        reject("viewport false flag", records.check_visuals)
    path = "conflict/landscape/results.json"
    records.check_landscape()
    for name, keys, invalid in (
        ("float version", ("version",), 4.0),
        ("End without scroll", ("steps",7,"endState","offset"), 0),
        ("covered last score", ("steps",7,"endState","cells",4,"hits",2), False),
        ("reused previous frame", ("steps",7,"sha256"), original(path)["cases"][0]["steps"][6]["sha256"]),
    ):
        data = original(path)
        node = data["cases"][0]
        for key in keys[:-1]:
            node = node[key]
        node[keys[-1]] = invalid
        with patch.object(records, "get", side_effect=lambda f: data if f == path else original(f)):
            reject(name, records.check_landscape)
    print("PASS 37 negative controls in memory")


if __name__ == "__main__":
    main()
