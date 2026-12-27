"""Two independent office sessions, one paired full-hit date workload per index state."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import sys
from tempfile import TemporaryDirectory
from threading import Barrier
from time import perf_counter_ns
import traceback
from zipfile import ZipFile

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from duo import verify as check

# The serial collector imports its own adjacent "verify" as a top-level module.
# Keep its live input paths separate from check.serial's archived copies.
sys.path.insert(0, str(HERE.parent / "matrix"))
from matrix import capture as m


def accounts(sql, port):
    sql("""INSERT INTO campus_admin(admin_id,login_name,name,password)
           SELECT 'adm_31','review31','测试乙',password FROM campus_admin WHERE admin_id='adm_01'""")
    first, original = m.base["seed"](port)
    status, body, _ = m.send(port, "POST", "/api/auth/login",
                             body=dict(loginName="review31", password="123456"))
    assert status == 200
    sessions = (first, body["token"])
    assert all(sessions) and first != sessions[1]
    actors = []
    for session in sessions:
        code, me, _ = m.send(port, "GET", "/api/me", session)
        assert code == 200 and me["role"] == "ADMIN"
        actors.append(sha256(me["userId"].encode()).hexdigest())
    assert actors == check.ACTORS
    return sessions, actors, original


def exercise(db, port, pool, data):
    def sql(statement):
        return db.sql(m.DB, statement).stdout.strip()

    assert not sql(m.INDEX_STATE)
    sessions, actors, original = accounts(sql, port)
    data["actors"] = actors
    sql("UPDATE performance_schema.setup_consumers SET ENABLED='YES' "
        "WHERE NAME IN ('events_statements_current','events_statements_history_long')")
    assert sql("SELECT ENABLED FROM performance_schema.setup_instruments "
               "WHERE NAME='wait/io/table/sql/handler'") == "YES"
    anchor = perf_counter_ns()

    def fetch(gate, actor, page):
        gate.wait(timeout=20)
        call = m.fetch(port, sessions[actor], original, page, anchor)
        return dict(actor=actor, **call)

    def pair(last, turn):
        sql(m.CLEAR)
        gate = Barrier(2)
        pages = (last, 1) if turn % 2 else (1, last)
        jobs = [pool.submit(fetch, gate, actor, page) for actor, page in enumerate(pages)]
        calls = [job.result() for job in jobs]
        # Never infer account-to-SQL attribution from the collector's completion order.
        return dict(calls=calls, events=m.trace(sql))

    def arm(enabled, last):
        sql("ANALYZE TABLE academic_request")
        state = sql(m.INDEX_STATE).split()
        assert state == (check.serial.INDEX if enabled else [])
        warmups = [pair(last, i) for i in range(2)]
        before = list(map(int, sql(m.INDEX_FETCHES).split()))
        pairs = [pair(last, i) for i in range(data["pairs"])]
        after = list(map(int, sql(m.INDEX_FETCHES).split()))
        summary = sql(f"SELECT HEX(summary) FROM academic_request WHERE request_id='{original}'")
        assert re.fullmatch("[0-9A-F]+", summary)
        sql(f"UPDATE academic_request SET summary='页外更新' WHERE request_id='{original}'")
        try:
            changed = pair(last, 0)
        finally:
            sql(f"UPDATE academic_request SET summary=X'{summary}' WHERE request_id='{original}'")
        reverted = pair(last, 1)
        return dict(index=state, warmups=warmups, pairs=pairs, fetches=[before, after],
                    changed=changed, reverted=reverted, restored=m.snapshot(sql))

    indexed = False
    for damaged in (0, 10):
        hits = data["size"] * (100 - damaged) // 100
        m.seed_group(sql, original, data["size"], hits, damaged)
        group = dict(damagedPct=damaged, hits=hits, fixture=m.snapshot(sql), arms=[])
        data["groups"].append(group)
        for enabled in (indexed, not indexed):
            if enabled != indexed:
                sql(m.MIGRATION.read_text("utf8") if enabled else "DROP INDEX idx_approval_day ON academic_request")
                indexed = enabled
            result = arm(enabled, (hits + 24) // 25)
            group["arms"].append(result)
            print("damaged_pct", damaged, "indexed", enabled, "timed pairs", len(result["pairs"]),
                  "HTTP errors", sum(c["status"] != 200 for p in result["pairs"] for c in p["calls"]),
                  "SQL events", sum(len(p["events"]) for p in result["pairs"]), flush=True)


def main(args):
    jar, mysql, output = args.jar.resolve(), args.mysql.resolve(), args.output.resolve()
    assert Path.cwd() == m.MIGRATION.parents[5] and not output.exists() and output.parent.is_dir()
    assert m.HERE == HERE.parent / "matrix"
    assert m.digest(jar) == check.jar_digest()
    m.assert_runtime_fixture_free(jar)
    bindings = check.inputs()
    assert m.inputs() == check.serial.inputs()
    assert m.digest(args.source) == m.read(m.OLD / "rebuild.json")["sourceZipSha256"]
    with ZipFile(args.source) as archive:
        schema = archive.read("backend/sql/01-schema.sql")
    assert sha256(schema).hexdigest() == m.read(m.OLD / "sql.json")["01-schema.sql"]
    with ZipFile(jar) as archive:
        assert archive.read("BOOT-INF/classes/db/migration/" + m.MIGRATION.name) == m.MIGRATION.read_bytes()
    data = dict(jar=m.digest(jar), scripts=bindings, source=m.digest(args.source),
                schema=sha256(schema).hexdigest(), start=datetime.now(timezone.utc).isoformat(),
                smoke=args.smoke, size=1000 if args.smoke else 50000, pairs=2 if args.smoke else 25, groups=[])
    work = Path("target/score-main/duo34")
    work.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=work) as tmp, m.WindowsRecovery(mysql).open() as db:
        data["mysql"] = m.check_server(db)[0]
        assert data["mysql"] == "8.4.11 Win64"
        fixture = Path(tmp) / "shifted.sql"
        m.shifted(fixture)
        data["fixture"] = m.digest(fixture)
        for statement in (schema.decode("utf8"), fixture.read_text("utf8"),
                          Path("sql/03-indexes-mysql.sql").read_text("utf8")):
            db.sql(m.DB, statement)
        copied = Path(tmp) / "app.jar"
        shutil.copyfile(jar, copied)
        assert m.digest(copied) == data["jar"]
        with m.test_server("--spring.profiles.active=mysql", "--spring.config.location=classpath:/",
                           env=db.app_env(m.DB, demo=True), jar=copied) as url:
            with ThreadPoolExecutor(max_workers=2) as pool:
                exercise(db, m.loopback_port(url), pool, data)
    data["end"] = datetime.now(timezone.utc).isoformat()
    assert check.inputs() == bindings and m.inputs() == check.serial.inputs()
    assert data["jar"] == m.digest(jar) and data["source"] == m.digest(args.source)
    raw = json.dumps(data, separators=(",", ":"))
    assert not re.search("password|token|authorization|127[.]0[.]0[.]1|admin01|teacher01|review31", raw, re.I)
    with output.open("x", encoding="utf8", newline="\n") as stream:
        stream.write(raw + "\n")
    check.verify(data, args.smoke)
    print("Verified", 8 * data["pairs"], "timed HTTP reads", flush=True)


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
