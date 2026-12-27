"""Change a single archived field per test, in memory. Never overwrite evidence."""
from contextlib import redirect_stdout
from copy import deepcopy
from datetime import datetime, timedelta
from io import StringIO
from pathlib import Path
import sys

sys.dont_write_bytecode = True
from verify import parse, verify


def check(raw):
    with redirect_stdout(StringIO()):
        verify(raw)


def main(source):
    good = parse(source.read_text("utf8"))
    check(good)
    case = good["cases"][0]
    winner = case["concurrent"]["replies"]["approve"]["requestId"]
    event = next(r for r in case["after"]["db"]["audit"] if r[0] == winner)
    index = case["after"]["db"]["audit"].index(event)
    prefix, sessions = event[3].split("课次=")
    reversed_ids = ",".join(reversed(sessions.split(",")))
    changed = f"cases.0.after.db.audit.{index}."
    key = "creationApplication:" + case["retry"]
    target = "cases.0.exact." + key + ".rows.0."
    row = case["exact"][key]["rows"][0]
    shifted = datetime.fromisoformat(row["createdAt"]) + timedelta(hours=8)
    approved = "cases.0.after.search.approve." + case["retry"]
    dates = case["after"]["search"]["approve"][case["retry"]]["approvedDates"]
    tests = [
        (approved + ".approvedDates", dates[::-1]),
        (approved + ".approvedDates", dates[1:]),
        (approved + ".sectionCode", "OTHER"),
        ("cases.0.after.search.teacher." + case["retry"], {"approvedDates": dates}),
        ("cases.0.before.search.approve." + case["retry"], {"approvedDates": dates}),
        (target + "createdAt", shifted.isoformat()),
        (target + "sessionIds", list(reversed(row["sessionIds"]))),
        (target + "applicationId", case["parent"]),
        (target + "requestId", case["retry"]),
        ("cases.0.exact.creationSession:class_01.rows", [row]),
        (changed + "0", case["concurrent"]["replies"]["insert"]["requestId"]),
        (changed + "1", "ADMIN · adm_02"),
        (changed + "2", "直接排课"),
        (changed + "3", prefix + "课次=" + reversed_ids),
        (changed + "3", event[3].replace(case["retry"], case["retry"].upper())),
        ("cases.0.inputs.approve.0", case["inputs"]["approve"][0].replace(case["retry"].upper(), case["retry"])),
        ("cases.0.searches.retry.total", 0),
        ("cases.0.searches.insert.rows", [event[:4]]),
        ("cases.0.setup.requestId", winner),
        ("cases.0.concurrent.observedLocks.2", case["concurrent"]["observedLocks"][1]),
        ("cases.0.concurrent.replies.insert.status", 200),
        ("cases.1.concurrent.replies.insert.requestId", winner),
        ("rollbacks.insert.signal.1", 0),
        ("rollbacks.approve.signal.2", "r24-approve-" + winner),
        ("rollbacks.approve.readback.db.audit", case["after"]["db"]["audit"]),
        ("cases.0.after.cross.hits", []),
        ("cases.0.after.cross.denied.teacher", 200),
        ("cases.0.after.cross.denied.student", 200),
        ("cases.0.after.cross.version", case["before"]["cross"]["version"]),
        ("cases.1.after.cross.version", "f" * 64),
        ("cases.0.after.db.refs", []),
        ("cases.0.after.db.refs.0.2", "0" * 32),
        ("rollbacks.insert.readback.db.refs", case["after"]["db"]["refs"]),
        ("recovery.restored.rowCounts.schedule_log_ref", 0),
        ("afterJvm.audit", []),
        ("recovery.restored.rowCounts.campus_log", 7),
        ("recovery.restored.rowsSha256", "0" * 64),
        ("recovery.serverIdSha256.0", good["recovery"]["serverIdSha256"][1]),
    ]
    for path, replacement in tests:
        mutated = deepcopy(good)
        obj = mutated
        keys = [int(k) if k.isdigit() else k for k in path.split(".")]
        for key in keys[:-1]:
            obj = obj[key]
        assert obj[keys[-1]] != replacement
        obj[keys[-1]] = replacement
        try:
            check(mutated)
        except AssertionError:
            continue
        raise AssertionError(f"Accepted a mutation at {path}")
    print(f"PASS rejected {len(tests)} altered copies, untouched original accepted")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Remove -O")
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name("result.json"))
