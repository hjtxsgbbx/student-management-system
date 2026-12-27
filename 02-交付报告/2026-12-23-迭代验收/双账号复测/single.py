"""Single-office control for the current schema, with independent read and write checks."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import shutil
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from capture import check, m


def bindings(jar):
    with ZipFile(jar) as archive:
        assert archive.read("BOOT-INF/classes/db/migration/" + m.MIGRATION.name) == m.MIGRATION.read_bytes()
    return dict(jar=m.digest(jar), scripts=check.inputs(), single=m.digest(Path(__file__)),
                schema=m.digest(check.serial.BACKEND / "sql/01-schema.sql"))


def collect(jar, mysql, out, smoke):
    assert Path.cwd() == check.serial.BACKEND and not out.exists()
    m.assert_runtime_fixture_free(jar)
    data = dict(**bindings(jar), start=datetime.now(timezone.utc).isoformat(), smoke=smoke,
                size=1000 if smoke else 50000, samples=2 if smoke else 20, allSamples=2 if smoke else 50,
                writeSamples=2 if smoke else 20, groups=[])
    with TemporaryDirectory(dir=out.parent) as tmp, m.WindowsRecovery(mysql.resolve(strict=True)).open() as db:
        data["mysql"] = m.check_server(db)[0]
        assert data["mysql"] == "8.4.11 Win64"
        fixture = Path(tmp) / "data.sql"
        m.shifted(fixture)
        data["fixture"] = m.digest(fixture)
        for source in (Path("sql/01-schema.sql"), fixture, Path("sql/03-indexes-mysql.sql")):
            db.sql(m.DB, source.read_text("utf8"))
        assert db.sql(m.DB, m.INDEX_STATE).stdout.split() == check.serial.INDEX
        db.sql(m.DB, "DROP INDEX idx_approval_day ON academic_request")
        app = Path(tmp) / "app.jar"
        shutil.copyfile(jar, app)
        assert m.digest(app) == data["jar"]
        with m.test_server("--spring.profiles.active=mysql", "--spring.config.location=classpath:/",
                           env=db.app_env(m.DB, demo=True), jar=app) as url:
            m.exercise(db, m.loopback_port(url), data)
    data["end"] = datetime.now(timezone.utc).isoformat()
    raw = json.dumps(data, separators=(",", ":"))
    assert not re.search("password|token|authorization|127[.]0[.]0[.]1|admin01|teacher01", raw, re.I)
    with out.open("x", encoding="utf8") as stream:
        stream.write(raw + "\n")


def readback(data, jar, smoke):
    size, regular, full, writes = (1000, 2, 2, 2) if smoke else (50000, 20, 50, 20)
    assert all(data[k] == v for k, v in bindings(jar).items())
    assert data["smoke"] is smoke and data["mysql"] == "8.4.11 Win64"
    assert data["fixture"] == check.serial.FIXTURE
    assert (data["size"], data["samples"], data["allSamples"], data["writeSamples"]) == (size, regular, full, writes)
    duration = (datetime.fromisoformat(data["end"]) - datetime.fromisoformat(data["start"])).total_seconds()
    assert len(data["groups"]) == 6
    last_end = 0
    requests, events, snapshots, summaries = set(), set(), set(), []

    def event(row, kind):
        key = tuple(row[:2])
        assert key not in events and row[10] == kind and row[7] == 0
        assert row[2] < row[3] and row[4] > 0 and abs(row[3] - row[2] - row[4]) <= 1000000
        events.add(key)

    def p95(samples, scale):
        return round(check.serial.percentile(samples, 95) / scale, 3)

    for idx, group in enumerate(data["groups"]):
        mode, damage = ("sparse", "half", "all")[idx // 2], 10 * (idx % 2)
        valid = [i for i in range(size) if not damage or i % 10 != 9]
        count = {"sparse": 31, "half": len(valid) // 2, "all": len(valid)}[mode]
        ids, last = valid[:count][::-1], (count + 24) // 25
        n = full if mode == "all" else regular
        assert (group["mode"], group["damagedPct"], group["hits"]) == (mode, damage, count)
        assert group["fixture"][:-1] == [size, size, 2, size, size - len(valid), count, len(valid), 2, size * 64]
        signature = group["fixture"][-1]
        assert re.fullmatch("[0-9a-f]{64}", signature) and signature not in snapshots
        snapshots.add(signature)
        assert len(group["arms"]) == 2
        versions, pages = {}, {}
        for j, arm in enumerate(group["arms"]):
            indexed = bool((idx + j) % 2)
            assert arm["index"] == (check.serial.INDEX if indexed else [])
            assert arm["restored"] == group["fixture"]
            check.serial.fetch_delta(arm, indexed, n, mode == "sparse" and not damage)
            calls, plans, reads = arm["calls"], arm["explains"], arm["reads"]
            assert len(calls) == len(plans) == len(reads) == n + 5
            for i, (call, plan, read) in enumerate(zip(calls, plans, reads, strict=True)):
                page = last if i % 2 else 1
                changed = i in (n + 2, n + 3)
                assert call["page"] == page and call["status"] == 200
                assert call["path"] == f"/api/academic?approvedQuery=20370914&page={page}"
                assert call["result"] == dict(page=page, size=25, total=count)
                assert call["ids"] == ids[25 * (page - 1):25 * page]
                assert last_end < call["start"] < call["end"] < duration * 1e9
                last_end = call["end"]
                assert all(re.fullmatch("[0-9a-f]{64}", call[k]) for k in ("request", "public", "version"))
                assert call["request"] not in requests
                requests.add(call["request"])
                assert versions.setdefault(changed, call["version"]) == call["version"]
                assert pages.setdefault((page, changed and page == last), call["public"]) == call["public"]
                event(plan, "EXPLAIN")
                event(read, "SELECT")
                assert plan[0] == read[0] and plan[1] < read[1] and plan[3] <= read[2]
                assert plan[6] == 4 and read[6] == count + size - len(valid)
                assert read[3] - plan[2] <= (call["end"] - call["start"] + 1000000) * 1000
            assert len(set(versions.values())) == 2 and len(set(pages.values())) == 3
            commands = arm["writes"]["events"]
            assert len(commands) == 2 * (writes + 2) and arm["writes"]["readback"] == [writes + 2] * 2
            for i, row in enumerate(commands):
                event(row, ("INSERT", "UPDATE")[i % 2])
                assert row[9] == 1
            delays = [c["end"] - c["start"] for c in calls[2:2+n]]
            summaries.append(dict(mode=mode, damage=damage, indexed=indexed, hits=count, sample=n,
                                  p95ms=p95(delays, 1e6), over1s=sum(x >= 1e9 for x in delays),
                                  selectP95ms=p95([r[4] for r in reads[2:2+n]], 1e9),
                                  writePairs=writes, insertP95ms=p95([r[4] for r in commands[4::2]], 1e9),
                                  updateP95ms=p95([r[4] for r in commands[5::2]], 1e9)))
    return summaries


def main():
    if not __debug__:
        sys.exit("Assertions required")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("jar", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--mysql", type=Path)
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    jar, out = args.jar.resolve(strict=True), args.output.resolve()
    if not args.verify:
        if not args.mysql:
            parser.error("Provide --mysql for collection")
        collect(jar, args.mysql, out, args.smoke)
    result = readback(check.serial.read(out), jar, args.smoke)
    report = json.dumps(result, indent=2) + "\n"
    summary = out.with_suffix(".summary.json")
    if args.verify:
        assert summary.read_text("utf8") == report
    else:
        with summary.open("x", encoding="utf8") as stream:
            stream.write(report)
    print("Verified", sum(r["sample"] for r in result), "HTTP reads and", sum(r["writePairs"] for r in result),
          "committed write pairs excluding warmup")


if __name__ == "__main__":
    main()
