"""Capture serial EXPLAIN/SELECT pairs and committed DML on a fresh Windows MySQL instance."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
from http.client import HTTPException
import json
from pathlib import Path
import re
import runpy
import shutil
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns
import traceback
from zipfile import ZipFile

sys.dont_write_bytecode = True
from verify import HERE, OLD, MIGRATION, digest, inputs, read, verify

base = runpy.run_path(str(HERE.parents[1] / "第三十轮/scale/collect.py"))
from collect import DB, WindowsRecovery, check_server, loopback_port, send, shifted, test_server
from local_test_server import assert_runtime_fixture_free

DAY = "2037-09-14"
CLEAR = "TRUNCATE TABLE performance_schema.events_statements_history_long"
SELECT_PREFIX = "SELECT r.request_id,r.kind,r.status,r.summary,r.submitted_at"
EXPLAIN_PREFIX = "EXPLAIN FORMAT=TRADITIONAL " + SELECT_PREFIX
TRACE = f"""
SELECT THREAD_ID, EVENT_ID, TIMER_START, TIMER_END, TIMER_WAIT, ROWS_EXAMINED,
       ROWS_SENT, MYSQL_ERRNO, SORT_ROWS, ROWS_AFFECTED, SELECT_SCAN, SELECT_RANGE, NO_INDEX_USED, HEX(SQL_TEXT)
FROM performance_schema.events_statements_history_long
WHERE SQL_TEXT LIKE '{SELECT_PREFIX}%'
   OR SQL_TEXT LIKE '{EXPLAIN_PREFIX}%'
   OR SQL_TEXT LIKE 'INSERT INTO academic_request%'
   OR SQL_TEXT LIKE 'UPDATE academic_request SET proposed_slot%'
ORDER BY TIMER_START
"""
INDEX_STATE = """
SELECT INDEX_NAME,INDEX_TYPE,IS_VISIBLE,NON_UNIQUE,SEQ_IN_INDEX,EXPRESSION IS NOT NULL
FROM information_schema.statistics
WHERE table_schema=DATABASE() AND table_name='academic_request' AND index_name='idx_approval_day'
"""
INDEX_FETCHES = """
SELECT SUM(IF(INDEX_NAME IS NULL,COUNT_FETCH,0)),
       SUM(IF(INDEX_NAME='idx_approval_day',COUNT_FETCH,0)),
       SUM(IF(INDEX_NAME='PRIMARY',COUNT_FETCH,0)),
       SUM(IF(INDEX_NAME NOT IN ('PRIMARY','idx_approval_day'),COUNT_FETCH,0)),
       SUM(COUNT_FETCH), SUM(COUNT_WRITE)
FROM performance_schema.table_io_waits_summary_by_index_usage
WHERE object_schema=DATABASE() AND object_name='academic_request'
"""


def seed_group(sql, original, size, hits, bad):
    # 7919 permutes 0..49999. Two rooms x 600 start minutes x 42 durations cover every row.
    # Broken proposals contain no valid date. The primary key order defines the expected pages.
    sql(f"""DELETE FROM academic_request WHERE request_id<>'{original}';
    INSERT INTO academic_request(request_id,kind,actor_id,actor_role,actor_name,term_id,course_id,
           teacher_id,proposed_slot,summary,reason,status,version,submitted_at)
    WITH digit AS ({base['DIGITS']}), seq AS (
       SELECT a.d+10*b.d+100*c.d+1000*d.d+10000*e.d n
       FROM digit a CROSS JOIN digit b CROSS JOIN digit c CROSS JOIN digit d CROSS JOIN digit e),
    shifted AS (SELECT n, MOD(n*7919,50000) k FROM seq WHERE n BETWEEN 1 AND {size - 1}),
    slots AS (SELECT n,k,420+MOD(k DIV 2,600) minute_start FROM shifted)
    SELECT LPAD(n,32,'0'),kind,actor_id,actor_role,actor_name,term_id,course_id,teacher_id,
           CASE WHEN {bad}=10 AND MOD(n,10)=9 THEN CONCAT('{{"broken":',n)
           ELSE CAST(JSON_OBJECT(
                 'date',IF(n-IF({bad}=10,n DIV 10,0)<{hits},'{DAY}','2037-09-15'),
                 'start',TIME_FORMAT(SEC_TO_TIME(60*minute_start),'%H:%i'),
                 'end',TIME_FORMAT(SEC_TO_TIME(60*(minute_start+40+k DIV 1200)),'%H:%i'),
                 'roomId',IF(MOD(k,2)=0,'rm_a','rm_b'),'courseId',course_id)
                 AS CHAR CHARACTER SET utf8mb4) END,
           '存档旧格式','旧理由',status,version,'2099-01-01 10:00:00'
    FROM academic_request CROSS JOIN slots WHERE request_id='{original}'""")


def snapshot(sql):
    # The fixed-width ordered digest covers every public input on the request table.
    fields = sql("""SET SESSION group_concat_max_len=8000000;
        SELECT COUNT(*),COUNT(DISTINCT request_id),COUNT(DISTINCT submitted_at),
               SUM(status='APPROVED' AND kind='EXTRA'),SUM(JSON_VALID(proposed_slot)=0),
               SUM(proposed_slot LIKE '%2037-09-14%'),
               COUNT(DISTINCT IF(JSON_VALID(proposed_slot),proposed_slot,NULL)),
               COUNT(DISTINCT IF(JSON_VALID(proposed_slot),JSON_VALUE(proposed_slot,'$.roomId'),NULL)),
               CHAR_LENGTH(GROUP_CONCAT(sig ORDER BY request_id SEPARATOR '')),
               SHA2(GROUP_CONCAT(sig ORDER BY request_id SEPARATOR ''),256)
        FROM (SELECT request_id,submitted_at,status,kind,proposed_slot,
              SHA2(JSON_ARRAY(request_id,kind,actor_id,actor_role,teacher_id,term_id,course_id,
                   proposed_slot,summary,status,version,open_key,submitted_at,session_version),256) sig
              FROM academic_request) AS history""").split()
    return [*map(int, fields[:-1]), fields[-1]]


def fetch(port, auth, original, page, anchor):
    path = f"/api/academic?approvedQuery=20370914&page={page}"
    begin = perf_counter_ns() - anchor
    try:
        code, body, rid = send(port, "GET", path, auth)
    except (HTTPException, OSError, ValueError):
        code, body, rid = 0, {}, None
    call = dict(page=page, path=path, start=begin, end=perf_counter_ns() - anchor, status=code)
    if code != 200:
        return call
    assert re.fullmatch("[0-9a-f]{32}", rid)
    items = body["requests"]
    ids = []
    for item in items:
        assert item["approvedDates"] == [DAY] and item["status"] == "APPROVED" and item["kind"] == "EXTRA"
        assert not set(item).intersection(("actor_id", "teacher_id", "proposed_slot", "reason", "teacher_note"))
        key = item["request_id"]
        assert key == original or re.fullmatch("[0-9]{32}", key)
        ids.append(0 if key == original else int(key))
    call.update(result=body["page"], ids=ids, version=body["resultVersion"],
                request=sha256(rid.encode()).hexdigest(),
                public=sha256(json.dumps(items, sort_keys=True).encode()).hexdigest())
    return call


def trace(sql):
    observations = []
    for row in sql(TRACE).splitlines():
        *metrics, scans, ranges, no_index, text = row.split()
        statement = bytes.fromhex(text)
        assert b"academic_request" in statement
        operation = statement.split()[0].decode()
        if operation in ("EXPLAIN", "SELECT"):
            prefix = EXPLAIN_PREFIX if operation == "EXPLAIN" else SELECT_PREFIX
            assert statement.startswith(prefix.encode())
        # Preserve the original metric positions. SQL_TEXT can end before the day predicate.
        # SELECT_SCAN and SELECT_RANGE are observed on the SELECT itself.
        normalized = re.sub(rb"w[0-9]{31}", b"w{}", statement)
        observations.append([*map(int, metrics), operation, sha256(normalized).hexdigest(),
                             int(scans), int(ranges), int(no_index)])
    return observations


def write_cost(sql, original, attempts):
    # Two independent, autocommitted SQL statements per pair. No connection startup in TIMER_WAIT.
    commands = [CLEAR, "SET autocommit=1", f"""SELECT actor_id,actor_role,actor_name,term_id,course_id,
                teacher_id,proposed_slot,session_version INTO @actor,@role,@name,@term,@course,
                @teacher,@slot,@revision FROM academic_request WHERE request_id='{original}'"""]
    for i in range(attempts):
        rid = f"w{i:031d}"
        commands.append(f"""INSERT INTO academic_request(request_id,kind,actor_id,actor_role,actor_name,
                term_id,course_id,teacher_id,proposed_slot,summary,reason,status,version,open_key,
                submitted_at,session_version) VALUES ('{rid}','EXTRA',@actor,@role,@name,@term,@course,
                @teacher,@slot,'申请写入','写成本核对','OFFICE',1,'{rid}','2099-02-01 10:00:00',@revision)""")
        commands.append(f"""UPDATE academic_request SET proposed_slot=REPLACE(proposed_slot,
                '{DAY}','2037-09-16'),version=version+1 WHERE request_id='{rid}' AND version=1""")
    sql(";\n".join(commands))
    events = trace(sql)
    counts = sql("""SELECT COUNT(*),SUM(status='OFFICE' AND version=2
                 AND JSON_VALUE(proposed_slot,'$.date')='2037-09-16')
                 FROM academic_request WHERE request_id LIKE 'w%'""")
    sql("DELETE FROM academic_request WHERE request_id LIKE 'w%'")
    return dict(events=events, readback=list(map(int, counts.split())))


def arm(sql, port, auth, original, hits, indexed, attempts, write_attempts, anchor):
    sql("ANALYZE TABLE academic_request")
    state = sql(INDEX_STATE).split()
    assert bool(state) == indexed
    last = (hits + 24) // 25

    def query(page):
        return fetch(port, auth, original, page, anchor)

    sql(CLEAR)
    calls = [query(1), query(last)]
    # Take both snapshots after the DDL, with only measured requests between them.
    before = list(map(int, sql(INDEX_FETCHES).split()))
    calls.extend(query(1 if i % 2 == 0 else last) for i in range(attempts))
    after = list(map(int, sql(INDEX_FETCHES).split()))
    # Only the oldest item on the final page changes. Read page one while it is changed.
    text = sql(f"SELECT HEX(summary) FROM academic_request WHERE request_id='{original}'")
    assert re.fullmatch("[0-9A-F]+", text)
    sql(f"UPDATE academic_request SET summary='页外更新' WHERE request_id='{original}'")
    calls.extend([query(1), query(last)])
    sql(f"UPDATE academic_request SET summary=X'{text}' WHERE request_id='{original}'")
    calls.append(query(1))
    # Split by position in the time-ordered trace. The checker requires an EXPLAIN
    # followed by exactly one SELECT in the same transaction thread for every call.
    events = trace(sql)
    writes = write_cost(sql, original, write_attempts + 2)
    return dict(index=state, calls=calls, explains=events[::2], reads=events[1::2],
                fetches=[before, after], writes=writes, restored=snapshot(sql))


def exercise(db, port, data):
    def sql(statement):
        return db.sql(DB, statement).stdout.strip()

    assert not sql(INDEX_STATE)
    auth, original = base["seed"](port)
    sql("UPDATE performance_schema.setup_consumers SET ENABLED='YES' "
        "WHERE NAME IN ('events_statements_current','events_statements_history_long')")
    assert sql("SELECT ENABLED FROM performance_schema.setup_instruments "
               "WHERE NAME='wait/io/table/sql/handler'") == "YES"
    anchor = perf_counter_ns()
    indexed = False
    for mode in ("sparse", "half", "all"):
        attempts = data["allSamples"] if mode == "all" else data["samples"]
        for bad in (0, 10):
            valid = data["size"] * (100 - bad) // 100
            hits = {"sparse": 31, "half": valid // 2, "all": valid}[mode]
            seed_group(sql, original, data["size"], hits, bad)
            group = dict(mode=mode, damagedPct=bad, hits=hits, fixture=snapshot(sql), arms=[])
            data["groups"].append(group)
            for enabled in (indexed, not indexed):
                if enabled != indexed:
                    sql(MIGRATION.read_text("utf8") if enabled else "DROP INDEX idx_approval_day ON academic_request")
                    indexed = enabled
                result = arm(sql, port, auth, original, hits, enabled, attempts, data["writeSamples"], anchor)
                group["arms"].append(result)
                print(mode, "damaged", bad, "indexed", enabled, "timed reads", attempts,
                      "plan pairs including checks", len(result["explains"]), len(result["reads"]),
                      "all read errors", sum(c["status"] != 200 for c in result["calls"]),
                      "all plan errors", sum(row[7] != 0 for row in result["explains"]), flush=True)


def main(args):
    jar, mysql, output = args.jar.resolve(), args.mysql.resolve(), args.output.resolve()
    assert not output.exists() and output.parent.is_dir()
    assert_runtime_fixture_free(jar)
    binding = inputs()
    assert digest(args.source) == read(OLD / "rebuild.json")["sourceZipSha256"]
    with ZipFile(args.source) as archive:
        schema = archive.read("backend/sql/01-schema.sql")
    assert sha256(schema).hexdigest() == read(OLD / "sql.json")["01-schema.sql"]
    with ZipFile(jar) as archive:
        assert archive.read("BOOT-INF/classes/db/migration/" + MIGRATION.name) == MIGRATION.read_bytes()
    data = dict(jar=digest(jar), scripts=binding, schema=sha256(schema).hexdigest(),
                source=digest(args.source), start=datetime.now(timezone.utc).isoformat(),
                smoke=args.smoke, size=1000 if args.smoke else 50000, samples=2 if args.smoke else 20,
                allSamples=2 if args.smoke else 50, writeSamples=2 if args.smoke else 20, warmups=2, groups=[])
    work = Path("target/score-main/matrix34")
    work.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=work) as tmp, WindowsRecovery(mysql).open() as db:
        data["mysql"] = check_server(db)[0]
        assert data["mysql"] == "8.4.11 Win64"
        fixture = Path(tmp) / "fixture.sql"
        shifted(fixture)
        data["fixture"] = digest(fixture)
        for statement in (schema.decode("utf8"), fixture.read_text("utf8"),
                          Path("sql/03-indexes-mysql.sql").read_text("utf8")):
            db.sql(DB, statement)
        copied = Path(tmp) / "app.jar"
        shutil.copyfile(jar, copied)
        assert digest(copied) == data["jar"]
        with test_server("--spring.profiles.active=mysql", "--spring.config.location=classpath:/",
                         env=db.app_env(DB, demo=True), jar=copied) as url:
            exercise(db, loopback_port(url), data)
    data["end"] = datetime.now(timezone.utc).isoformat()
    assert data["scripts"] == inputs() and data["jar"] == digest(jar)
    raw = json.dumps(data, separators=(",", ":"))
    assert not re.search("password|token|authorization|127[.]0[.]0[.]1|admin01|teacher01", raw, re.I)
    with output.open("x", encoding="utf8", newline="\n") as stream:
        stream.write(raw + "\n")
    verify(data, args.smoke, data["jar"])
    print("Verified", len(data["groups"]), "paired workloads", flush=True)


if __name__ == "__main__":
    if not __debug__:
        sys.exit("Run without -O")
    parser = argparse.ArgumentParser()
    parser.add_argument("jar", type=Path)
    parser.add_argument("mysql", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--source", type=Path, default=Path("target/assessment/r31bfinal/distribution/Folio-source.zip"))
    parser.add_argument("--smoke", action="store_true")
    try:
        main(parser.parse_args())
    except Exception as exc:
        print("STOP", type(exc).__name__, [(f.name, f.lineno) for f in traceback.extract_tb(exc.__traceback__)])
        sys.exit(1)
