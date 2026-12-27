"""Collect MySQL 8.4 scheduling interleavings using R22 Edge scenarios."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory


HERE = Path(__file__).resolve().parent
ARCHIVE = HERE.parents[1]
if ARCHIVE.name == "score-main":
    ARCHIVE = HERE.parents[4] / "02-交付报告/2026-12-23-迭代验收"
RACE = ARCHIVE / "第二十二轮/race"
JAR = "75e65befe0f61a143cf919c2ff8f826281807d01d11e61069ed3b98db3b929db"
CAPTURE = "1fd27c84a0c978aee4f645f65e138e5f959d0b9b16a6cfa956f53511927f90a7"
FIXTURE = "b06f13f79cc093cb0a81699c0f7e8a9fd4a133685703db421732bdbfd5f9e9e2"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def snapshot_sql(db, database):
    # No concurrent write while reading. Individual tables have a deterministic row order.
    def rows(fields, table, order):
        sql = f"SELECT HEX(JSON_ARRAY({fields})) FROM {table} ORDER BY {order}"
        return [json.loads(bytes.fromhex(line)) for line in db.sql(database, sql).stdout.splitlines()]

    return dict(
        sessions=rows("session_id, course_id, room_id, kind, session_date, starts_at, ends_at, version, roll_taken",
                      "campus_session", "session_id"),
        members=rows("course_id, student_id", "course_member", "course_id,student_id"),
        attendance=rows("session_id, student_id, mark, version, leave_status",
                        "campus_attendance", "session_id,student_id"),
        requests=rows("request_id, status, version, course_id, kind, reason, decision, proposed_slot,"
                      "reviewed_by IS NOT NULL, decided_at IS NOT NULL", "academic_request", "request_id"),
        log=rows("event_id, action_name, details", "campus_log", "event_id"),
        notices=rows("notice_id, event_key, recipient_role", "campus_notice", "notice_id"),
        rosterEvents=rows("event_id, event_type, course_id, student_id", "roster_event", "event_id"))


def run(args):
    sys.dont_write_bytecode = True
    assert digest(RACE / "capture_race.py") == CAPTURE and digest(args.jar) == JAR
    sys.path.insert(0, str(RACE))
    import capture_race as race
    helper, manual = race.load()
    from verify_local_reliability import DB, WindowsRecovery, check_jar, check_server, loopback_port, test_server
    check_jar(args.jar)
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    report = dict(jarSha256=JAR, scriptSha256=digest(Path(__file__)), captureSha256=CAPTURE,
                  startedUtc=datetime.now(timezone.utc).isoformat(), playwright=version("playwright"),
                  humanAttempts=0, cases=[])
    with TemporaryDirectory() as tmp, manual.sync_playwright() as pw:
        jar = Path(shutil.copyfile(args.jar, Path(tmp) / "app.jar"))
        assert digest(jar) == JAR
        shifted = Path(tmp) / "shifted.sql"
        report["fixture"] = manual.shifted(Path("sql/02-data.sql"), shifted)
        assert report["fixture"]["used"] == FIXTURE
        edge = pw.chromium.launch(channel="msedge", headless=True)
        report["edge"] = edge.version
        try:
            for mode in race.MODES:
                print("START", mode, flush=True)
                with WindowsRecovery(args.mysql_bin).open() as db:
                    mysql, _ = check_server(db)
                    assert mysql == "8.4.11 Win64"
                    for script in (Path("sql/01-schema.sql"), shifted, Path("sql/03-indexes-mysql.sql")):
                        db.sql(DB, script.read_text("utf8"))
                    with test_server("--spring.profiles.active=mysql", "--spring.config.location=classpath:/",
                                     env=db.app_env(DB, demo=True), jar=jar) as base:
                        loopback_port(base)
                        trial = manual.Trial(edge, base, out, dict(mode=mode))
                        snapshots = []
                        original = race.snapshot

                        def record_snapshot(t):
                            state = original(t)
                            snapshots.append(snapshot_sql(db, DB))
                            return state

                        race.snapshot = record_snapshot
                        try:
                            case = race.run_case(trial, manual, helper["TRIGGER"])
                        finally:
                            race.snapshot = original
                            trial.close()
                    # This last observation is from the DB after the JVM has exited.
                    assert len(snapshots) == 3
                    snapshots.append(snapshot_sql(db, DB))
                    case["sql"] = dict(zip(("before", "occupied", "after", "stopped"), snapshots, strict=True))
                    case["mysql"] = mysql
                    case["shotSha256"] = digest(out / case["shot"])
                    helper["check_privacy"](case)
                    report["cases"].append(case)
                    print("DONE", mode, [len(s["sessions"]) for s in snapshots], flush=True)
        finally:
            edge.close()
        assert digest(jar) == digest(args.jar) == JAR
    report["finishedUtc"] = datetime.now(timezone.utc).isoformat()
    helper["check_privacy"](report)
    manual.dump(out / "result.json", report)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--jar", type=Path, required=True)
    parser.add_argument("--mysql-bin", type=Path, default=Path("target/mysql-8.4.11-winx64/bin"))
    run(parser.parse_args())

