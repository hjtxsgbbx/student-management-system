"""Offline cross-checks. This file needs only a Python 3.12 standard library."""
import argparse
from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import re

TABLES = set("""
teacher school_class student course course_group scoresheet course_member score grade_feedback id_seq
auth_session grade_audit_event campus_mutex campus_admin campus_hold campus_term campus_offering
campus_notice campus_program campus_transfer campus_log schedule_log_ref campus_room campus_session campus_attendance
campus_attendance_change campus_waitlist result_review result_change result_scheme result_component
result_transcript result_required auth_attempt account_recovery campus_leave_archive academic_policy
academic_request academic_lottery academic_entry roster_event lesson_page lesson_study lesson_work
lesson_followup lesson_reflection learning_signal
""".split())
POSITIONS = ("snapshot", "first_restore", "before_replay", "stopped", "after_replay")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(value):
    require(isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value), "invalid digest")
    return value


def number(value):
    require(type(value) is int and value >= 0, "invalid nonnegative integer")
    return value


def check_logs(e):
    logs = e["logs"]
    first, start = logs["start"]
    last, stop = logs["end"]
    require(e["snapshot_position"] == logs["start"], "wrong snapshot boundary")
    require(logs["start-position"] == start and logs["stop-position"] == stop, "wrong decode boundary")
    require(all(re.fullmatch(r"binlog\.\d{6}", name) for name in (first, last)), "log name")
    a, b = int(first[-6:]), int(last[-6:])
    inventory = logs["inventory"]
    require(a < b and len(inventory) == b - a + 1 and len(logs["headers"]) == len(inventory),
            "missing log segment")
    require(inventory == logs["input"], "decoder input differs from source")
    for index, (item, trace) in enumerate(zip(inventory, logs["headers"], strict=True), a):
        name = f"binlog.{index:06d}"
        require(item["file"] == trace["file"] == name, "log order")
        require(trace["successor"] == [f"binlog.{index + 1:06d}", 4], "rotation chain")
        digest(item["sha256"])
        events = trace["events"]
        require(events and events[0][0] == 15 and events[-1][0] == 4, "event framing")
        pos = 4
        boundaries = {pos}
        for i, (kind, size, end) in enumerate(events):
            require(0 < number(kind) < 256 and number(size) >= 19 and number(end) == pos + size,
                    "broken event chain")
            require(kind != 4 or i == len(events) - 1, "early rotation")
            boundaries.add(end)
            pos = end
        require(pos == number(item["size"]), "log size")
        if index == a:
            require(number(start) in boundaries and start < events[-2][2], "invalid start")
        if index == b:
            require(number(stop) in boundaries and stop == events[-2][2], "invalid end")
    require(logs["checksum"] is True and number(logs["decode_exit"]) == number(logs["replay_exit"]) == 0,
            "decode/replay error")
    require(digest(logs["decoded_sha256"]) == logs["replayed_sha256"], "replay payload")
    return len(inventory)


def check_sequence(actual, expected, label):
    numbers = [number(i) for i in actual]
    observed, wanted = Counter(numbers), Counter(expected)
    missing = sum((wanted - observed).values())
    repeats = sum(count - 1 for count in observed.values())
    unknown = len(observed.keys() - wanted.keys())
    require(not (missing or repeats or unknown), f"{label} missing={missing} duplicate={repeats} extra={unknown}")
    require(numbers == expected, label + " order")


def check_state(state, ack, name):
    expected = list(range(len(ack)))
    check_sequence([i for i, _ in state["terms"]], expected, name + " terms")
    check_sequence(state["audits"], expected, name + " audits")
    require(state["terms"] == [pair[:2] for pair in ack], name + " term identity")
    require(set(state["tables"]) == TABLES, name + " table set")
    count = 0
    for table, info in state["tables"].items():
        rows = info["rows"]
        require(number(info["count"]) == len(rows) and sorted(rows) == rows, name + " row count/order")
        calculated = sha256("\n".join(digest(r) for r in rows).encode("ascii")).hexdigest()
        require(calculated == info["rows_sha256"], name + " table digest")
        digest(info["ddl_sha256"])
        count += len(rows)
        if table in ("campus_term", "campus_log"):
            require(len(rows) >= len(ack), name + " insufficient rows")
    require(count == number(state["count"]), name + " total rows")
    digest(state["data_sha256"])
    digest(state["schema_sha256"])


def verify(e, report, jar_hash=None):
    require(e["version"] == 1, "unsupported evidence")
    jar = digest(e["jar_sha256"])
    require(jar_hash is None or jar == jar_hash.lower(), "unexpected JAR")
    require(set(e["tools"]) == {"verify_live_restore.py", "verify_peak_recovery.py", "verify_mysql.py",
                                "verify_enrollment_load.py", "local_test_server.py"}, "tools")
    for item in e["tools"].values():
        digest(item)
    instances = e["instances"]
    require(set(instances) == {"source", "first", "second"} and
            len({digest(db["uuid_sha256"]) for db in instances.values()}) == 3 and
            all(db["version"] == "8.4.11" and db["os"] == "Win64" for db in instances.values()),
            "server identities")
    segments = check_logs(e)
    ack = e["acknowledged"]
    total = len(ack)
    check_sequence([i for i, _, _ in ack], list(range(total)), "ack")
    require(len({digest(key) for _, key, _ in ack}) == total, "reused term ID")
    times = [number(t) for _, _, t in ack]
    require(times == sorted(set(times)), "confirmation clock")
    start, end = map(number, e["snapshot_window_us"])
    during = sum(start < t < end for t in times)
    saved = sum(t <= end for t in times)
    states = e["states"]
    require(set(states) == set(POSITIONS), "state set")
    snapshot, stopped = states["snapshot"], states["stopped"]
    included = len(snapshot["terms"])
    require(during > 0 and 0 < included <= saved < total, "no live snapshot or no replay delta")
    for name in POSITIONS:
        early = name in POSITIONS[:3]
        check_state(states[name], ack[:included] if early else ack, name)
        require(states[name] == (snapshot if early else stopped), name + " source mismatch")
    for table in ("campus_term", "campus_log"):
        old = Counter(snapshot["tables"][table]["rows"])
        new = Counter(stopped["tables"][table]["rows"])
        require(not old - new and sum((new - old).values()) == total - included,
                table + " inconsistent row delta")
    first, separator, last = report.partition("## 回放至停写位置")
    require(separator and separator not in last, "report sections")
    for section, state, label in ((first, snapshot, "张表"), (last, stopped, "张业务表")):
        row = f"{len(TABLES)} {label}的定义和 {state['count']} 行数据"
        require(len(re.findall(r"(?<![0-9])" + re.escape(row), section)) == 1 and f"表定义摘要为 `{state['schema_sha256']}`" in section and
                f"行摘要为 `{state['data_sha256']}`" in section, "report differs from measured data")
    before = [f"仍有 {during} 次写入成功", f"| {saved} / {included} 次 |", f"| {total} / {total-included} 次 |"]
    after = [jar, f"回放 {segments} 个文件", f"共核对 {total} 次", "缺失 0 次，重复 0 次"]
    for boundary in ("start", "end"):
        file, pos = e["logs"][boundary]
        after.append(f"`{file}:{pos}`")
    require(all(x in first for x in before) and all(x in last for x in after), "report differs from measured data")
    for label, duration in [("备份耗时", end - start),
                            ("最后纳入与最后提交的客户端确认时间差", times[-1] - times[included - 1])]:
        matches = re.findall(r"^\| " + re.escape(label) + r" \| (\d+)\.(\d{3}) 秒 \|$", report, re.M)
        require(len(matches) == 1, "report time field")
        seconds, millis = map(int, matches[0])
        # Report is rounded to milliseconds. Captured offsets use whole microseconds.
        require(abs(duration - seconds * 1_000_000 - millis * 1000) <= 501, "report time mismatch")
    return dict(confirmed=total, snapshot=included, recovered=total-included, during=during, segments=segments,
                tables=len(TABLES), snapshot_rows=snapshot["count"], final_rows=stopped["count"])


def negative_tests(e, report):
    def altered(obj, path, action):
        for key in path:
            obj = obj[key]
        action(obj)

    final = ("states", "after_replay")
    cases = [
        (("acknowledged", -1), lambda row: row.__setitem__(2, row[2] + 3_000_000), "report time mismatch"),
        (final + ("terms",), lambda x: x.pop(), "terms missing=1"),
        (final + ("audits",), lambda x: x.append(x[-1]), "duplicate=1"),
        (("acknowledged",), lambda x: x.pop(0), "ack missing=1"),
        (("logs", "inventory"), lambda x: x.pop(0), "missing log segment"),
        (("logs", "headers", 0, "events"), lambda x: x.pop(1), "broken event chain"),
        (("logs",), lambda x: x.update({"start-position": x["start-position"]+1}), "wrong decode boundary"),
        (("logs", "input", 0), lambda x: x.update(sha256="0"*64), "decoder input"),
        (final + ("tables", "campus_term"), lambda x: x.update(rows_sha256="0"*64), "table digest"),
        (final + ("tables", "campus_log"), lambda x: x.update(ddl_sha256="0"*64), "source mismatch"),
        (("states", "before_replay", "tables"), lambda x: x.pop("campus_term"), "table set"),
    ]
    for path, action, reason in cases:
        changed = deepcopy(e)
        altered(changed, path, action)
        try:
            verify(changed, report)
        except ValueError as exc:
            require(reason in str(exc), f"wrong rejection, expected {reason} but got {exc}")
        else:
            raise ValueError(f"accepted a corrupt variant at {path}")
    initial = str(e["states"]["snapshot"]["count"]) + " 行数据"
    final_rows = str(e["states"]["stopped"]["count"]) + " 行数据"
    swapped = report.replace(initial, "#ROWS#").replace(final_rows, initial).replace("#ROWS#", final_rows)
    wrong_tables = report.replace(f"{len(TABLES)} 张表", f"1{len(TABLES)} 张表", 1)
    for bad in (report.replace(final_rows, "1" + final_rows), swapped, wrong_tables):
        try:
            verify(e, bad)
        except ValueError as exc:
            require("report differs" in str(exc), f"wrong rejection: {exc}")
        else:
            raise ValueError("accepted a different row total")
    return len(cases) + 3


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--directory", type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument("--jar-sha256")
    args = parser.parse_args()
    e = json.loads((args.directory / "evidence.json").read_text(encoding="utf8"))
    report = (args.directory / "live.md").read_text(encoding="utf8")
    summary = verify(e, report, args.jar_sha256)
    summary["rejected"] = negative_tests(e, report)
    print("PASS recovery", json.dumps(summary, sort_keys=True))


if __name__ == "__main__":
    main()

