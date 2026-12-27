"""Corrupt copies only. Reject inconsistent load conclusions and invalid SQL projections."""
from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
from runpy import run_path
from tempfile import TemporaryDirectory

import verify_samples

HERE = Path(__file__).resolve().parent


def rejected(operation, arg):
    try:
        operation(arg)
    except (AssertionError, ValueError):
        return
    raise AssertionError("Incorrect record was accepted")


def load_cases():
    raw, report = [(HERE / name).read_text("utf8") for name in ("samples.json", "load.md")]
    inputs = [
        (raw.replace("{", '{"passed":false,', 1), report),
        (raw.replace('"rosterVerified": true', '"rosterVerified": false, "rosterVerified": true', 1), report),
        (raw, report.replace("PASS。", "NOT PASS。")),
        (raw, report.replace("报名错误 0/1080", "报名错误 12/1080")),
        (raw, report.replace("审计核对 9/9", "审计核对 8/9")),
        (raw, report + "PASS。复验前后的 JAR 摘要一致。\n"),
    ]
    with TemporaryDirectory() as folder, redirect_stdout(StringIO()):
        work = Path(folder)
        verify_samples.verify(HERE)
        for data, summary in inputs:
            assert (raw, report) != (data, summary)
            (work / "samples.json").write_text(data, encoding="utf8")
            (work / "load.md").write_text(summary, encoding="utf8")
            rejected(verify_samples.verify, work)
    return len(inputs)


def schedule_cases():
    check = run_path(str(HERE / "staged/verify.py"))["check_sql"]
    cases = json.loads((HERE / "staged/result.json").read_text("utf8"))["cases"]
    for case in cases:
        check(case)
        changed = deepcopy(case)
        for when in ("before", "occupied", "after"):
            for schedule in changed[when]["schedules"].values():
                slot = next(row for row in schedule if row["sessionId"] == "class_01")
                slot["rollTaken"] = int(slot["rollTaken"])
        rejected(check, changed)
        for table in ("members", "requests", "sessions", "notices"):
            changed = deepcopy(case)
            changed["sql"]["stopped"][table].pop()
            rejected(check, changed)
        for field in ("reason", "reviewed_by", "decided_at"):
            changed = deepcopy(case)
            for when in ("before", "occupied", "after"):
                item = changed[when]["records"]["teacher"][0]
                item[field] = None if item[field] is not None else "unexpected"
            rejected(check, changed)
    return 8 * len(cases)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O")
    print("PASS rejected", load_cases(), "load variants and", schedule_cases(), "SQL variants")
