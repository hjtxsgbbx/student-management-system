"""Paired approved-page reads and concurrent non-approved writes on disposable Windows MySQL."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import shutil
import sys
from tempfile import TemporaryDirectory
from threading import Barrier
from time import perf_counter_ns

from capture import check, m
from duo.capture import accounts

PAIRS = 10
WRITES = 8


def writer(sql, original):
    statements = ["SET autocommit=1"]
    for n in range(WRITES):
        key = f"w{n:031d}"
        statements.append(f"""INSERT INTO academic_request(request_id,kind,actor_id,actor_role,actor_name,
            term_id,course_id,teacher_id,proposed_slot,summary,reason,status,version,open_key,submitted_at,session_version)
            SELECT '{key}',kind,actor_id,actor_role,actor_name,term_id,course_id,teacher_id,proposed_slot,
            '待审演练','混合访问','OFFICE',1,'{key}','2099-02-01 10:00:00',session_version
            FROM academic_request WHERE request_id='{original}'""")
        statements.append(f"""UPDATE academic_request SET proposed_slot=REPLACE(proposed_slot,
            '{m.DAY}','2037-09-16'),version=version+1 WHERE request_id='{key}' AND version=1""")
    sql(";\n".join(statements))
    return int(sql("""SELECT COUNT(*) FROM academic_request WHERE request_id LIKE 'w%'
        AND status='OFFICE' AND version=2 AND JSON_VALUE(proposed_slot,'$.date')='2037-09-16'"""))


def measure(db, port, data):
    def sql(statement):
        return db.sql(m.DB, statement).stdout.strip()

    tokens, actors, original = accounts(sql, port)
    data["actors"] = actors
    assert re.fullmatch("[0-9a-f]{32}", original)
    sql("UPDATE performance_schema.setup_consumers SET ENABLED='YES' "
        "WHERE NAME IN ('events_statements_current','events_statements_history_long')")
    assert sql(m.INDEX_STATE).split() == check.serial.INDEX
    anchor = perf_counter_ns()
    with ThreadPoolExecutor(max_workers=3) as pool:
        for mode in ("sparse", "half"):
            for damage in (0, 10):
                valid = data["size"] * (100 - damage) // 100
                count = 31 if mode == "sparse" else valid // 2
                last = (count + 24) // 25
                m.seed_group(sql, original, data["size"], count, damage)
                sql("ANALYZE TABLE academic_request")
                group = dict(mode=mode, damage=damage, before=m.snapshot(sql), pairs=[])
                data["groups"].append(group)
                group["warmup"] = [m.fetch(port, tokens[i], original, page, anchor)
                                   for i, page in enumerate((1, last))]
                for turn in range(data["turns"]):
                    sql(m.CLEAR)
                    gate = Barrier(3, timeout=20)

                    def read(actor, page):
                        gate.wait()
                        return m.fetch(port, tokens[actor], original, page, anchor)

                    a, b = (last, 1) if turn % 2 else (1, last)
                    x, y = pool.submit(read, 0, a), pool.submit(read, 1, b)
                    gate.wait()
                    # One independent client issues an autocommitted sequence.
                    # Count actual SQL overlap from MySQL timers, not client launch time.
                    changed = writer(sql, original)
                    calls = [x.result(), y.result()]
                    events = m.trace(sql)
                    group["pairs"].append(dict(calls=calls, changes=changed, events=events))
                    sql("DELETE FROM academic_request WHERE request_id LIKE 'w%'")
                group["after"] = m.snapshot(sql)
                print(mode, damage, count, "hits", len(group["pairs"]), "pairs", flush=True)


def verify(data, jar):
    assert data["jar"] == m.digest(jar) and data["mysql"] == "8.4.11 Win64"
    assert data["source"] == m.digest(Path(__file__)) and data["inputs"] == check.inputs()
    assert data["schema"] == m.digest(Path("sql/01-schema.sql")) and data["fixture"] == check.serial.FIXTURE
    assert data["actors"] == check.ACTORS
    assert (data["size"], data["turns"]) in ((1000, 2), (50000, PAIRS))
    names = [(mode, bad) for mode in ("sparse", "half") for bad in (0, 10)]
    totals, request_ids = [], set()
    for group, (mode, damage) in zip(data["groups"], names, strict=True):
        assert group["mode"] == mode and group["damage"] == damage and group["before"] == group["after"]
        assert group["before"][0] == data["size"] and group["before"][4] == data["size"] * damage // 100
        ids = [n for n in range(data["size"]) if not damage or n % 10 != 9]
        count = 31 if mode == "sparse" else len(ids) // 2
        expected = ids[:count][::-1]
        last = (count + 24) // 25
        assert len(group["pairs"]) == data["turns"]
        version, pages, latencies, overlap = None, {}, [], 0
        for turn, pair in enumerate([{"calls": group["warmup"]}, *group["pairs"]], -1):
            page_order = (1, last) if turn < 0 or turn % 2 == 0 else (last, 1)
            for call, page in zip(pair["calls"], page_order, strict=True):
                assert call["page"] == page and call["status"] == 200
                assert call["result"] == dict(page=page, size=25, total=count)
                assert call["ids"] == expected[25*(page-1):25*page]
                assert re.fullmatch("[0-9a-f]{64}", call["version"])
                assert call["request"] not in request_ids
                request_ids.add(call["request"])
                version = version or call["version"]
                assert call["version"] == version and pages.setdefault(page, call["public"]) == call["public"]
                delta = call["end"] - call["start"]
                assert delta > 0
                if turn >= 0:
                    latencies.append(delta)
            if turn == -1:
                continue
            assert pair["changes"] == WRITES
            events = pair["events"]
            assert all(e[7] == 0 and e[3] >= e[2] for e in events)
            events_by_name = {name: [e for e in events if e[10] == name]
                              for name in ("SELECT", "EXPLAIN", "INSERT", "UPDATE")}
            reads = events_by_name["SELECT"]
            writes = events_by_name["INSERT"] + events_by_name["UPDATE"]
            assert len(reads) == len(events_by_name["EXPLAIN"]) == 2
            assert len(events_by_name["INSERT"]) == len(events_by_name["UPDATE"]) == WRITES
            assert all(e[9] == 1 for e in writes)
            overlap += int(any(max(r[2], w[2]) < min(r[3], w[3]) for r in reads for w in writes))
        totals.append(dict(mode=mode, percentDamaged=damage, hits=count, reads=len(latencies),
                           statements=data["turns"] * WRITES * 2, pairsWithSqlOverlap=overlap,
                           p95ms=round(check.serial.percentile(latencies, 95) / 1e6, 3)))
    return totals


def main(args):
    jar, out = args.jar.resolve(strict=True), args.output.resolve()
    if args.verify:
        print(json.dumps(verify(check.serial.read(out), jar), indent=2))
        return
    assert not out.exists() and Path.cwd() == check.serial.BACKEND and args.mysql is not None
    m.assert_runtime_fixture_free(jar)
    data = dict(jar=m.digest(jar), inputs=check.inputs(), source=m.digest(Path(__file__)),
                schema=m.digest(Path("sql/01-schema.sql")), started=datetime.now(timezone.utc).isoformat(),
                size=1000 if args.smoke else 50000, turns=2 if args.smoke else PAIRS, groups=[])
    with TemporaryDirectory(dir=out.parent) as temp, m.WindowsRecovery(args.mysql.resolve(strict=True)).open() as db:
        data["mysql"] = m.check_server(db)[0]
        assert data["mysql"] == "8.4.11 Win64"
        tmp = Path(temp)
        fixture = tmp / "fixture.sql"
        m.shifted(fixture)
        data["fixture"] = m.digest(fixture)
        for path in (Path("sql/01-schema.sql"), fixture, Path("sql/03-indexes-mysql.sql")):
            db.sql(m.DB, path.read_text("utf8"))
        app = tmp / "app.jar"
        shutil.copyfile(jar, app)
        assert m.digest(app) == data["jar"]
        with m.test_server("--spring.profiles.active=mysql", "--spring.config.location=classpath:/",
                           env=db.app_env(m.DB, demo=True), jar=app) as url:
            measure(db, m.loopback_port(url), data)
    data["ended"] = datetime.now(timezone.utc).isoformat()
    raw = json.dumps(data, separators=(",", ":"))
    assert not re.search("password|token|authorization|127[.]0[.]0[.]1|admin01|teacher01|review31", raw, re.I)
    with out.open("x", encoding="utf8") as stream:
        stream.write(raw + "\n")
    summary = verify(data, jar)
    with out.with_suffix(".summary.json").open("x", encoding="utf8") as stream:
        json.dump(summary, stream, indent=2)
    print(summary)


if __name__ == "__main__":
    if not __debug__:
        sys.exit("Assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("jar", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--mysql", type=Path)
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--verify", action="store_true")
    main(parser.parse_args())
