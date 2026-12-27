"""Run the shipped Windows restore drill with in-memory evidence observers."""
import argparse
from contextlib import ExitStack
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import struct
import sys
from time import perf_counter
from unittest.mock import patch

sys.dont_write_bytecode = True
TOOLS = Path.cwd() / "tools"
sys.path.insert(0, str(TOOLS))
import verify_live_restore as drill

DB = "sms_verify_restore"


def digest(value):
    return sha256(value.encode("utf8")).hexdigest()


def fingerprint(path):
    return sha256(path.read_bytes()).hexdigest()


def log_headers(path):
    """Read only event type, length, next position and the terminal rotate target."""
    data = path.read_bytes()
    drill.require(data[:4] == b"\xfebin", "Wrong binary log magic")
    pos, events, successor = 4, [], None
    while pos < len(data):
        kind, size, next_pos = struct.unpack_from("<B4xII", data, pos + 4)
        drill.require(size >= 19 and pos + size == next_pos <= len(data), "Invalid event boundary")
        if kind == 4:
            # MySQL 8.4 event header + relocate position + next basename + CRC32.
            target = data[pos + 27:next_pos - 4].decode("ascii")
            drill.require(re.fullmatch(r"binlog\.\d{6}", target), "Unexpected rotation target")
            successor = [target, struct.unpack_from("<Q", data, pos + 19)[0]]
        events.append([kind, size, next_pos])
        pos = next_pos
    return dict(file=path.name, events=events, successor=successor)


def summarize(sql):
    # Dump options enforce a separate INSERT per row. No raw row or DDL leaves memory.
    n, data, schema = drill.manifest(sql)
    rows = {name: [] for name in drill.BUSINESS_TABLES}
    definitions = {}
    for m in re.finditer(r"^CREATE TABLE `([a-z_]+)` \(\n.*?^\) ENGINE=[^\n]+;$", sql, re.M | re.S):
        definitions[m[1]] = digest(m[0])
    terms, audits = [], []
    for line in sql.splitlines():
        if not line.startswith("INSERT INTO "):
            continue
        table = line.split("`")[1]
        rows[table].append(digest(line))
        if table == "campus_term":
            m = re.search(r"VALUES \('([^']+)','write(\d{6})',", line)
            if m:
                terms.append([int(m[2]), digest(m[1])])
        if table == "campus_log":
            m = re.search(r",'write(\d{6})(?: |')", line)
            if m:
                audits.append(int(m[1]))
    tables = {}
    for name, items in sorted(rows.items()):
        items.sort()
        tables[name] = dict(count=len(items), rows=items, rows_sha256=digest("\n".join(items)),
                            ddl_sha256=definitions[name])
    return dict(count=n, data_sha256=data, schema_sha256=schema, tables=tables,
                terms=sorted(terms), audits=sorted(audits))


def instance(db):
    version, host, uuid = db.sql(DB, "SELECT VERSION(),@@version_compile_os,@@server_uuid").stdout.strip().split("\t")
    return dict(version=version, os=host, uuid_sha256=digest(uuid))


def observe_stream(stack, events, times):
    request, write = drill.request, drill.write_until_stopped

    def record_request(base, method, path, token=None, body=None):
        response = request(base, method, path, token, body)
        if method == "POST" and path == "campus/terms" and re.fullmatch(r"write\d{6}", body["title"]):
            events.append([int(body["title"][5:]), digest(response["termId"])])
        return response

    def record_writer(base, admin, stop, first, acknowledgements):
        write(base, admin, stop, first, acknowledgements)
        times.extend(acknowledgements)

    stack.enter_context(patch.object(drill, "request", record_request))
    stack.enter_context(patch.object(drill, "write_until_stopped", record_writer))


def observe_logs(stack, source, fresh, logs):
    log_range, call = drill.log_range, fresh.call

    def record_range(start, end, sizes):
        names = log_range(start, end, sizes)
        logs.update(start=list(start), end=list(end), inventory=[
            dict(file=name, size=sizes[name], sha256=fingerprint(source.datadir / name))
            for name in names])
        return names

    def record_call(cmd, **kwargs):
        program = Path(cmd[0]).stem
        if program == "mysqlbinlog":
            files = [Path(arg) for arg in cmd[1:] if not arg.startswith("--")]
            logs["input"] = [dict(file=p.name, size=p.stat().st_size, sha256=fingerprint(p)) for p in files]
            logs["headers"] = [log_headers(p) for p in files]
            for flag in ("start-position", "stop-position"):
                logs[flag] = int(next(arg.split("=")[1] for arg in cmd if arg.startswith("--" + flag + "=")))
            logs["checksum"] = "--verify-binlog-checksum" in cmd
        result = call(cmd, **kwargs)
        if program == "mysqlbinlog":
            logs.update(decode_exit=result.returncode, decoded_sha256=digest(result.stdout))
        elif program == "mysql" and "--binary-mode" in cmd:
            logs.update(replay_exit=result.returncode, replayed_sha256=digest(kwargs["text"]))
        return result

    stack.enter_context(patch.object(drill, "log_range", record_range))
    stack.enter_context(patch.object(fresh, "call", record_call))


def collect(jar, mysql):
    drill.check_jar(jar)
    jar_hash = fingerprint(jar)
    captures, events, times, window, logs, instances = [], [], [], [], {}, {}
    snapshot = drill.snapshot
    baseline = perf_counter()

    def micros(moment):
        return round((moment - baseline) * 1_000_000)

    def record_clock():
        # measure() reads the two snapshot boundaries itself. Observe those exact
        # values, excluding the HTTP writer and the later restore interval.
        moment = perf_counter()
        if len(window) < 2 and sys._getframe(1).f_code is drill.measure.__code__:
            window.append(micros(moment))
        return moment

    def record_snapshot(db, name, *, with_position=False):
        if with_position:
            drill.require(len(window) == 1, "Unexpected snapshot clock order")
        sql = snapshot(db, name, with_position=with_position)
        captures.append((db, sql))
        return sql

    with ExitStack() as stack:
        stack.enter_context(patch.object(drill, "snapshot", record_snapshot))
        stack.enter_context(patch.object(drill, "perf_counter", record_clock))
        observe_stream(stack, events, times)
        with drill.WindowsRecovery(mysql, source=True).open() as source:
            instances["source"] = instance(source)
            drill.seed(source, DB)
            drill.require(source.sql(DB, "SELECT @@binlog_format").stdout.strip() == "ROW", "ROW required")
            source.sql(DB, "FLUSH BINARY LOGS")
            with drill.WindowsRecovery(mysql).open() as target:
                instances["first"] = instance(target)
                with drill.test_server("--spring.profiles.active=mysql", env=source.app_env(DB, demo=True), jar=jar) as base:
                    backup, course, count, report = drill.measure(source, DB, base, target, jar)
            print("Snapshot verified. Starting second restore.", flush=True)
            with drill.WindowsRecovery(mysql).open() as fresh:
                instances["second"] = instance(fresh)
                observe_logs(stack, source, fresh, logs)
                report += drill.replay(source, fresh, DB, backup, course, count, jar)
    drill.require([db for db, _ in captures] == [source, target, source, fresh, fresh], "Unexpected dump order")
    drill.require(count == len(times) == len(events) and fingerprint(jar) == jar_hash, "Stream or JAR changed")
    stages = ["snapshot", "first_restore", "stopped", "before_replay", "after_replay"]
    states = {stage: summarize(sql) for stage, (_, sql) in zip(stages, captures, strict=True)}
    report += (f"\n运行时间 {datetime.now(timezone.utc).isoformat(timespec='seconds')}，"
               f"JAR SHA-256 为 `{jar_hash}`。\n")
    evidence = dict(version=1, jar_sha256=jar_hash, instances=instances, states=states,
                    tools={p: fingerprint(TOOLS / p) for p in (
                        "verify_live_restore.py", "verify_peak_recovery.py", "verify_mysql.py",
                        "verify_enrollment_load.py", "local_test_server.py")},
                    snapshot_window_us=window, snapshot_position=list(drill.snapshot_position(backup)),
                    acknowledged=[[seq, term, micros(t)] for (seq, term), t in zip(events, times, strict=True)],
                    logs=logs)
    return report, evidence


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--jar", type=Path, required=True)
    parser.add_argument("--mysql-bin", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    allowed = {"SYSTEMROOT", "WINDIR", "PATH", "PATHEXT", "TEMP", "TMP", "COMSPEC", "JAVA_HOME",
               "SYSTEMDRIVE", "USERPROFILE", "LOCALAPPDATA", "APPDATA", "PROGRAMDATA"}
    for name in list(os.environ):
        if name.upper() not in allowed:
            del os.environ[name]
    args.out.mkdir(parents=True, exist_ok=False)
    report, evidence = collect(args.jar.resolve(strict=True), args.mysql_bin.resolve(strict=True))
    (args.out / "live.md").write_text(report, encoding="utf8", newline="\n")
    (args.out / "evidence.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    print("Captured", len(evidence["acknowledged"]), "HTTP acknowledgements in five states.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        # Avoid leaking arguments, SQL, HTTP bodies, paths or JVM diagnostics.
        import traceback
        print(type(exc).__name__, [(f.name, f.lineno) for f in traceback.extract_tb(exc.__traceback__)])
        sys.exit(1)

