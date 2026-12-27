"""Exercise production Flyway migration on an isolated Windows MySQL 8.4 instance."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import shutil
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from zipfile import ZipFile

from verify import OLD, STAMP, V12, check, digest, equal

sys.path.insert(0, str(Path("tools").resolve(strict=True)))
from verify_local_reliability import DB, WindowsRecovery, check_jar, check_server, loopback_port, send, test_server


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def query(db, sql):
    return [json.loads(bytes.fromhex(line)) for line in db.sql(DB, sql).stdout.splitlines()]


def state(db):
    column, = query(db, """
        SELECT HEX(JSON_ARRAY(t.engine, c.data_type, c.character_maximum_length, c.is_nullable,
                              c.character_set_name))
        FROM information_schema.columns c JOIN information_schema.tables t USING (table_schema, table_name)
        WHERE c.table_schema=DATABASE() AND c.table_name='campus_log' AND c.column_name='details'""")
    history = query(db, """
        SELECT HEX(JSON_ARRAY(installed_rank,version,script,checksum,CAST(success AS UNSIGNED),
                              DATE_FORMAT(installed_on,'%Y-%m-%d %H:%i:%s.%f')))
        FROM flyway_schema_history ORDER BY installed_rank""")
    rows = query(db, """
        SELECT HEX(JSON_ARRAY(event_id,actor,action_name,DATE_FORMAT(created_at,'%Y-%m-%d %H:%i:%s.%f'),
                              CHAR_LENGTH(details),OCTET_LENGTH(details),SHA2(details,256)))
        FROM campus_log ORDER BY event_id""")
    count = len(db.sql(DB, "SHOW TABLES").stdout.splitlines())
    return dict(column=column, history=history, rows=rows, tableCount=count)


def insert(db, name, size, expected_error=None):
    value = "NULL" if size is None else f"REPEAT('课',{size})"
    command = f"""
        SET SESSION sql_mode='STRICT_ALL_TABLES';
        INSERT INTO campus_log (event_id, actor, action_name, details, created_at)
        VALUES ('{name}','模拟操作人','升级边界测试',{value},'{STAMP}')"""
    result = db.sql(DB, command, check=False)
    if expected_error is None:
        if result.returncode:
            raise ValueError("Probe insert failed")
        return None
    error = re.search(r"ERROR (\d+) ", result.stderr)
    if not result.returncode or not error or int(error[1]) != expected_error:
        raise ValueError(f"Expected MySQL error {expected_error}")
    return int(error[1])


@contextmanager
def production(db, jar, record):
    with test_server("--spring.profiles.active=prod", "--spring.config.location=classpath:/",
                     env=db.app_env(DB), jar=jar) as base:
        port = loopback_port(base)
        deadline = monotonic() + 45
        while True:
            status, payload, _ = send(port, "GET", "/actuator/health/readiness")
            if status == 200 and payload == {"status": "UP"}:
                break
            if monotonic() >= deadline:
                raise RuntimeError("Readiness failed")
            sleep(0.25)
        record["readiness"].append(payload["status"])
        yield


def scripts(jar):
    with ZipFile(jar) as z:
        names = [n for n in z.namelist() if n.startswith("BOOT-INF/classes/db/migration/V") and n.endswith(".sql")]
        assert len(names) == len(set(names))
        return {Path(n).name: z.read(n).replace(b"\r\n", b"\n") for n in names}


def execute(args):
    if args.out.exists():
        raise FileExistsError(args.out)
    equal(digest(args.old), OLD)
    check_jar(args.jar)
    previous, current = scripts(args.old), scripts(args.jar)
    assert len(previous) == 11 and current.keys() - previous.keys() == {V12}
    assert all(current[k] == v for k, v in previous.items())
    record = dict(startedUtc=now(), jarSha256=digest(args.jar), oldJarSha256=OLD,
                  probeSha256=digest(Path(__file__)), states={}, readiness=[], rejected={})
    states, rejected = record["states"], record["rejected"]
    with TemporaryDirectory(prefix="folio-upgrade-") as tmp, WindowsRecovery(args.mysql_bin).open() as db:
        old = Path(shutil.copyfile(args.old, Path(tmp) / "v11.jar"))
        new = Path(shutil.copyfile(args.jar, Path(tmp) / "v12.jar"))
        equal(digest(old), OLD)
        equal(digest(new), record["jarSha256"])
        record["mysql"], _ = check_server(db)
        print("V11 start", flush=True)
        with production(db, old, record):
            insert(db, "old500", 500)
            rejected["old501"] = insert(db, "old501", 501, 1406)
            states["seeded"] = state(db)
        print("V12 upgrade", flush=True)
        with production(db, new, record):
            states["migrated"] = state(db)
            insert(db, "new4096", 4096)
            rejected["new4097"] = insert(db, "new4097", 4097, 1406)
            rejected["newNull"] = insert(db, "newNull", None, 1048)
            states["extended"] = state(db)
        print("V12 restart", flush=True)
        with production(db, new, record):
            states["restart"] = state(db)
        states["stopped"] = state(db)
        equal(digest(old), OLD)
        equal(digest(new), record["jarSha256"])
    record["finishedUtc"] = now()
    check(record, args.jar)
    with args.out.open("x", encoding="utf8") as stream:
        json.dump(record, stream, indent=2, ensure_ascii=False)
        stream.write("\n")
    print("PASS V11 to V12 and clean restart")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Do not disable assertions")
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("--old", "--jar", "--mysql-bin", "--out"):
        parser.add_argument(flag, type=Path, required=True)
    try:
        execute(parser.parse_args())
    except Exception as exc:
        # Startup errors can contain data-source settings. Never print process output.
        tb = exc.__traceback__
        while tb:
            print(Path(tb.tb_frame.f_code.co_filename).name, tb.tb_lineno, file=sys.stderr)
            tb = tb.tb_next
        raise SystemExit(f"Upgrade check failed ({type(exc).__name__})") from None
