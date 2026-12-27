"""Observe the actual SQL branch on a private MySQL instance, without exporting SQL text."""
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import traceback
from unittest.mock import patch

sys.dont_write_bytecode = True
sys.modules["_wmi"] = None
HERE = Path(__file__).resolve().parent
MATRIX = HERE.parent / "matrix"
CHECK = runpy.run_path(str(HERE / "verify.py"))
sys.path.insert(0, str(MATRIX))
ref = runpy.run_path(str(MATRIX / "capture.py"))
import verify_live_restore as restore

# Only numeric observations, SQL operation labels and hashes leave MySQL.
# The other LOCATE in the parent join occurs in both statements and is irrelevant.
EVENTS = f"""
SELECT SUBSTRING_INDEX(SQL_TEXT,' ',1),THREAD_ID,EVENT_ID,MYSQL_ERRNO,ROWS_SENT,
       ROWS_EXAMINED,SORT_ROWS,SELECT_SCAN,SELECT_RANGE,NO_INDEX_USED,
       OCTET_LENGTH(SQL_TEXT),
       LOCATE('AND CAST(CASE',CAST(SQL_TEXT AS BINARY)),
       LOCATE('AND CASE WHEN LOCATE(CAST(',CAST(SQL_TEXT AS BINARY)),
       LOCATE('ORDER BY r.submitted_at DESC,r.request_id DESC',CAST(SQL_TEXT AS BINARY)),
       SHA2(SQL_TEXT,256),SHA2(CONCAT(LEFT(SQL_TEXT,1021),'...'),256)
FROM performance_schema.events_statements_history_long
WHERE CURRENT_SCHEMA=DATABASE() AND (SQL_TEXT LIKE '{ref["SELECT_PREFIX"]}%'
   OR SQL_TEXT LIKE '{ref["EXPLAIN_PREFIX"]}%')
ORDER BY TIMER_START
"""


def extended_server(command, **kwargs):
    # The existing sandbox owns the random port, fresh data directory and shutdown.
    # Extend only its server invocation. Client tools use their own subprocess module.
    assert Path(command[0]).name.lower() == "mysqld.exe" and "--no-defaults" in command
    assert "--bind-address=127.0.0.1" in command and any(arg.startswith("--init-file=") for arg in command)
    return subprocess.Popen([*command, "--performance-schema-max-sql-text-length=8192",
                             "--performance-schema-events-statements-history-long-size=128",
                             "--performance-schema-events-statements-history-size=2"], **kwargs)


def events(sql):
    observations = []
    for line in sql(EVENTS).splitlines():
        op, *numbers, digest, prefix = line.split()
        assert op in ("EXPLAIN", "SELECT") and len(numbers) == 13
        assert all(re.fullmatch("[a-f0-9]{64}", value) for value in (digest, prefix))
        keys = ("thread", "id", "error", "sent", "examined", "sort", "scan", "range", "noIndex",
                "bytes", "plainAt", "shortcutAt", "orderAt")
        observations.append(dict(op=op, **dict(zip(keys, map(int, numbers), strict=True)),
                                 sha256=digest, truncatedSha256=prefix))
    assert len(observations) == 2
    return observations


def sample(sql, port, auth, original, page, changed):
    sql(ref["CLEAR"])
    call = ref["fetch"](port, auth, original, page, ref["perf_counter_ns"]())
    assert call["status"] == 200
    call.pop("start")
    call.pop("end")
    call["changed"] = changed
    call["events"] = events(sql)
    return call


def arm(sql, port, auth, original, hits, before):
    sql("ANALYZE TABLE academic_request")
    index = sql(ref["INDEX_STATE"]).split()
    counters = lambda: list(map(int, sql(ref["INDEX_FETCHES"]).split()))
    start = counters()
    calls = [sample(sql, port, auth, original, page, False) for page in (1, (hits + 24) // 25)]
    end = counters()
    # The real seed is the oldest record. Change only its summary, keeping page 1 intact.
    sql(f"UPDATE academic_request SET summary=CONCAT(summary,'X') WHERE request_id='{original}'")
    calls.append(sample(sql, port, auth, original, 1, True))
    sql(f"UPDATE academic_request SET summary=LEFT(summary,CHAR_LENGTH(summary)-1) WHERE request_id='{original}'")
    restored = ref["snapshot"](sql)
    assert restored == before
    print("Captured", hits, bool(index), "SELECT bytes and shortcut positions",
          [(c["events"][1]["bytes"], c["events"][1]["shortcutAt"]) for c in calls], flush=True)
    return dict(index=index, fetches=[start, end], calls=calls, restored=restored[-1])


def exercise(db, port):
    def sql(statement):
        return db.sql(ref["DB"], statement).stdout.strip()

    auth, original = ref["base"]["seed"](port)
    sql("UPDATE performance_schema.setup_consumers SET ENABLED='YES' "
        "WHERE NAME IN ('events_statements_current','events_statements_history_long')")
    assert sql("SELECT ENABLED FROM performance_schema.setup_instruments "
               "WHERE NAME='wait/io/table/sql/handler'") == "YES"
    assert sql(ref["INDEX_STATE"])
    groups = []
    for hits, bad in ((31, 0), (50000, 0), (45000, 10)):
        ref["seed_group"](sql, original, 50000, hits, bad)
        fixture = ref["snapshot"](sql)
        with_index = arm(sql, port, auth, original, hits, fixture)
        sql("DROP INDEX idx_approval_day ON academic_request")
        without_index = arm(sql, port, auth, original, hits, fixture)
        groups.append(dict(hits=hits, damagedPct=bad, fixture=fixture, arms=[with_index, without_index]))
        if bad == 0:
            sql(Path("src/main/resources/db/migration/V14__approval_day_index.sql").read_text("utf8"))
    sql(ref["CLEAR"])
    return groups


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def inputs():
    paths = {"matrix": MATRIX / "capture.py", "matrixCheck": MATRIX / "verify.py",
             "seed": HERE.parent.parent / "第三十轮/scale/collect.py",
             "fixtureBuilder": HERE.parent.parent / "第二十九轮/mysql/collect.py",
             "migration": Path("src/main/resources/db/migration/V14__approval_day_index.sql"),
             "seedData": Path("sql/02-data.sql"), "indexes": Path("sql/03-indexes-mysql.sql"),
             "queryBuilder": Path("src/main/java/com/example/sms/schedule/AcademicRequests.java")}
    for name in ("local_test_server", "verify_mysql", "verify_live_restore", "verify_local_reliability"):
        paths[name] = Path("tools") / (name + ".py")
    return {name: digest(path) for name, path in paths.items()}


def capture(jar, mysql, output):
    assert not output.exists() and output.parent.is_dir()
    ref["assert_runtime_fixture_free"](jar)
    assert digest(jar) == CHECK["JAR"]
    CHECK["source_check"](Path.cwd())
    binding = inputs()
    assert sha256(json.dumps(binding, sort_keys=True).encode()).hexdigest() == CHECK["INPUTS"]
    data = dict(jar=digest(jar), script=digest(Path(__file__)), inputs=binding,
                schema=digest(Path("sql/01-schema.sql")), start=datetime.now(timezone.utc).isoformat())
    assert data["schema"] == CHECK["SCHEMA"]
    proxy = SimpleNamespace(Popen=extended_server, STDOUT=subprocess.STDOUT, CREATE_NO_WINDOW=subprocess.CREATE_NO_WINDOW)
    with TemporaryDirectory(dir=HERE) as tmp, patch.object(restore, "subprocess", proxy), \
            ref["WindowsRecovery"](mysql).open() as db:
        data["mysql"] = ref["check_server"](db)[0]
        assert data["mysql"] == "8.4.11 Win64"
        settings = db.sql(ref["DB"], "SELECT @@performance_schema_max_sql_text_length,"
                          "@@performance_schema_events_statements_history_long_size,@@general_log,@@log_bin")
        data["settings"] = list(map(int, settings.stdout.split()))
        assert data["settings"] == [8192, 128, 0, 0]
        fixture = Path(tmp) / "fixture.sql"
        ref["shifted"](fixture)
        data["fixture"] = digest(fixture)
        assert data["fixture"] == CHECK["FIXTURE"]
        for path in (Path("sql/01-schema.sql"), fixture, Path("sql/03-indexes-mysql.sql")):
            db.sql(ref["DB"], path.read_text("utf8"))
        local = Path(tmp) / "app.jar"
        shutil.copyfile(jar, local)
        assert digest(local) == data["jar"]
        with ref["test_server"]("--spring.profiles.active=mysql", "--spring.config.location=classpath:/",
                                env=db.app_env(ref["DB"], demo=True), jar=local) as url:
            data["groups"] = exercise(db, ref["loopback_port"](url))
    data["end"] = datetime.now(timezone.utc).isoformat()
    assert inputs() == binding and digest(jar) == data["jar"]
    raw = json.dumps(data, ensure_ascii=False, indent=2)
    assert not re.search(r"password|token|authorization|127[.]0[.]0[.]1|admin01|teacher01|SELECT r[.]", raw, re.I)
    with output.open("x", encoding="utf8", newline="\n") as stream:
        stream.write(raw + "\n")
    CHECK["verify"](data)
    print("Verified 18 HTTP, EXPLAIN and SELECT triples")


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 4:
        raise SystemExit("Run from backend with JAR MYSQL_BIN NEW_JSON, without -O")
    try:
        capture(*(Path(arg).resolve() for arg in sys.argv[1:]))
    except Exception as exc:
        print("STOP", type(exc).__name__, [(f.name, f.lineno) for f in traceback.extract_tb(exc.__traceback__)])
        sys.exit(1)
