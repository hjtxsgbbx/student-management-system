"""Stage attribution in a disposable, instrumented JVM on synthetic data."""
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import json
import re
import runpy
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from zipfile import ZipFile

import instrument

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parent / "matrix"))
m = runpy.run_path(str(HERE.parent / "matrix/capture.py"))
plans = runpy.run_path(str(HERE.parent / "plans/verify.py"))


def sort_tree(sql, query):
    # This is a second execution, not part of any measured HTTP request.
    sig = sha256(query.encode("ascii")).hexdigest()
    assert sig in {plans["SIGNATURES"][k][4] for k in ("plain", "shortcut")}
    value = sql("EXPLAIN ANALYZE FORMAT=TREE " + query).replace("\\n", "\n")
    text = value.splitlines()
    marker = re.compile(r"actual time=([0-9.eE+-]+)\.\.([0-9.eE+-]+) rows=(\d+) loops=(\d+)")
    found = [i for i, line in enumerate(text) if re.search(r"-> Sort:", line)]
    assert len(found) == 1, len(found)
    rows, nodes = [], []
    for line in text[found[0]:found[0] + 2]:
        match = marker.search(line)
        assert match is not None
        start, end, count, loops = match.groups()
        rows.append([float(start), float(end), int(count), int(loops)])
        prefix = line.split("->", 1)[1].split("(", 1)[0].replace(chr(96), "").lower()
        operation = next((k for k in ("sort", "nested loop", "table scan", "index", "filter",
                                     "inner hash join", "left hash join", "hash", "stream", "materialize")
                          if prefix.lstrip().startswith(k)), "other")
        keys = re.findall(r"\b(submitted_at|request_id)\b", prefix) if operation == "sort" else []
        nodes.append(dict(depth=line.index("->"), op=operation, keys=keys, timing=match.group(0)))
    return dict(sql=sig, sort=rows[0], input=rows[1], nodes=nodes)


def observe(db, port, timing, queries):
    def sql(statement):
        return db.sql(m["DB"], statement).stdout.strip()

    auth, original = m["base"]["seed"](port)
    start = perf_counter_ns()
    groups = []
    # The R34 source already includes V14. Keep this DDL inside the disposable database.
    assert sql(m["INDEX_STATE"]).split() == plans["INDEX"]
    sql("DROP INDEX idx_approval_day ON academic_request")
    assert not sql(m["INDEX_STATE"])
    indexed = False
    for bad in (0, 10):
        hits = 50000 - 500 * bad
        m["seed_group"](sql, original, 50000, hits, bad)
        for enabled in (indexed, not indexed):
            if indexed != enabled:
                sql(m["MIGRATION"].read_text("utf8") if enabled else "DROP INDEX idx_approval_day ON academic_request")
                indexed = enabled
            sql("ANALYZE TABLE academic_request")
            assert bool(sql(m["INDEX_STATE"])) == indexed
            calls = []
            for page in (1, hits // 25) * 4:
                count = len(timing.read_text("ascii").splitlines())
                call = m["fetch"](port, auth, original, page, start)
                assert call["status"] == 200
                lines = timing.read_text("ascii").splitlines()
                assert len(lines) == count + 1
                call["nanos"] = list(map(int, lines[-1].split()))
                calls.append(call)
            key = "shortcut" if calls[-1]["nanos"][1] else "plain"
            trees = [sort_tree(sql, queries[key]) for _ in range(3)]
            groups.append(dict(bad=bad, index=indexed, calls=calls, trees=trees))
            print("group", bad, enabled, len(calls), len(trees), flush=True)
    return groups


def main(jar, source, bindir, output):
    assert not output.exists()
    digest = m["digest"]
    assert digest(source) == m["read"](HERE.parent / "rebuild.json")["sourceZipSha256"]
    queries = plans["source_check"](Path.cwd())
    with TemporaryDirectory() as folder:
        tmp = Path(folder)
        app, info = instrument.make(tmp, source, jar)
        timing = tmp / "timing.txt"
        timing.touch()
        data = dict(jar=instrument.JAR, source=digest(source), diagnostic=info,
                    start=datetime.now(timezone.utc).isoformat(), tools={
                        name: digest(HERE / name) for name in
                        ("capture.py", "instrument.py", "../matrix/capture.py", "../plans/verify.py")})
        with m["WindowsRecovery"](bindir).open() as db:
            data["mysql"] = m["check_server"](db)[0]
            fixture = tmp / "fixture.sql"
            m["shifted"](fixture)
            data["fixture"] = digest(fixture)
            with ZipFile(source) as z:
                for script in (z.read("backend/sql/01-schema.sql"), fixture.read_bytes(),
                               z.read("backend/sql/03-indexes-mysql.sql")):
                    db.sql(m["DB"], script.decode("utf8"))
            env = dict(db.app_env(m["DB"], demo=True), FOLIO_TIMING_FILE=str(timing))
            with m["test_server"]("--spring.profiles.active=mysql", "--spring.config.location=classpath:/",
                                  env=env, jar=app) as url:
                data["groups"] = observe(db, m["loopback_port"](url), timing, queries)
        data["end"] = datetime.now(timezone.utc).isoformat()
        assert digest(app) == info["jar"] and digest(jar) == instrument.JAR
    with output.open("x", encoding="utf8", newline="\n") as file:
        file.write(json.dumps(data, separators=(",", ":")) + "\n")


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 5:
        sys.exit("capture.py JAR SOURCE_ZIP MYSQL_BIN OUTPUT")
    main(*(Path(s).resolve() for s in sys.argv[1:]))
