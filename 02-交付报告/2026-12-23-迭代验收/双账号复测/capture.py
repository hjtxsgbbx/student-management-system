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
import traceback
from zipfile import ZipFile

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
import check
from duo.capture import exercise, m


def main(args):
    jar, mysql, output = args.jar.resolve(), args.mysql.resolve(), args.output.resolve()
    assert Path.cwd() == m.MIGRATION.parents[5] and not output.exists() and output.parent.is_dir()
    assert m.HERE == check.ARCHIVE / "matrix"
    m.assert_runtime_fixture_free(jar)
    bindings = check.inputs()
    assert m.inputs() == check.serial.inputs()
    schema = Path("sql/01-schema.sql").read_bytes()
    with ZipFile(jar) as archive:
        assert archive.read("BOOT-INF/classes/db/migration/" + m.MIGRATION.name) == m.MIGRATION.read_bytes()
    data = dict(jar=m.digest(jar), scripts=bindings,
                schema=sha256(schema).hexdigest(), start=datetime.now(timezone.utc).isoformat(),
                smoke=args.smoke, size=1000 if args.smoke else 50000, pairs=2 if args.smoke else 25, groups=[])
    work = Path("target/paired-search")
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
        # The current schema already includes V14. Recreate the original
        # unindexed starting point inside the new disposable database only.
        assert db.sql(m.DB, m.INDEX_STATE).stdout.split() == check.serial.INDEX
        db.sql(m.DB, "DROP INDEX idx_approval_day ON academic_request")
        copied = Path(tmp) / "app.jar"
        shutil.copyfile(jar, copied)
        assert m.digest(copied) == data["jar"]
        with m.test_server("--spring.profiles.active=mysql", "--spring.config.location=classpath:/",
                           env=db.app_env(m.DB, demo=True), jar=copied) as url:
            with ThreadPoolExecutor(max_workers=2) as pool:
                exercise(db, m.loopback_port(url), pool, data)
    data["end"] = datetime.now(timezone.utc).isoformat()
    assert check.inputs() == bindings and m.inputs() == check.serial.inputs()
    assert data["jar"] == m.digest(jar)
    raw = json.dumps(data, separators=(",", ":"))
    assert not re.search("password|token|authorization|127[.]0[.]0[.]1|admin01|teacher01|review31", raw, re.I)
    with output.open("x", encoding="utf8", newline="\n") as stream:
        stream.write(raw + "\n")
    report = check.verify(data, jar, args.smoke)
    with output.with_suffix(".csv").open("x", encoding="utf8") as stream:
        stream.write(report)
    print("Verified", 8 * data["pairs"], "timed HTTP reads", flush=True)


if __name__ == "__main__":
    if not __debug__:
        sys.exit("Run without -O")
    parser = argparse.ArgumentParser()
    parser.add_argument("jar", type=Path)
    parser.add_argument("mysql", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--smoke", action="store_true")
    try:
        main(parser.parse_args())
    except Exception as exc:
        print("STOP", type(exc).__name__, [(f.name, f.lineno) for f in traceback.extract_tb(exc.__traceback__)])
        sys.exit(1)
