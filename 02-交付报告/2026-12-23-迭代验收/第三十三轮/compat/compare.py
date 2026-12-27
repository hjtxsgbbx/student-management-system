"""Compare two frozen apps and both schema states on a disposable MySQL. Run in backend."""
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import runpy
import sys
from tempfile import TemporaryDirectory
import traceback
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
OLD = HERE.parents[1] / "第三十二轮"
SCHEMA = HERE.parents[1] / "第三十一轮"
SCENARIO = HERE.parents[1] / "第三十轮/malformed/capture.py"
sys.dont_write_bytecode = True
previous = runpy.run_path(str(SCENARIO))
from collect import DB, WindowsRecovery, check_server, digest, loopback_port, send, shifted, test_server

START = date(2037, 9, 14)
INDEX = "src/main/resources/db/migration/V14__approval_day_index.sql"


def expected(spec):
    return json.loads((spec / "rebuild.json").read_text("utf8"))["jarSha256"]


def literal(raw):
    return "X'" + raw.encode("utf8").hex() + "'"


def main(old, current, mysql, output, old_source):
    assert not output.exists()
    jars = [digest(old), digest(current)]
    assert jars == [expected(OLD), expected(HERE.parent)]
    data = dict(jars=jars, collector=digest(Path(__file__)), scenario=digest(SCENARIO),
                migration=digest(Path(INDEX)), started=datetime.now(timezone.utc).isoformat())
    with TemporaryDirectory() as temp, WindowsRecovery(mysql).open() as db:
        data["mysql"] = check_server(db)[0]

        def sql(statement):
            return db.sql(DB, statement).stdout.strip()

        def app(jar):
            return test_server("--spring.profiles.active=mysql", "--spring.config.location=classpath:/",
                               env=db.app_env(DB, demo=True), jar=jar)

        with ZipFile(current) as z:
            assert z.read("BOOT-INF/classes/db/migration/V14__approval_day_index.sql") == Path(INDEX).read_bytes()
        with ZipFile(old) as z:
            assert z.read("BOOT-INF/classes/db/migration/V14__approval_day_index.sql") == Path(INDEX).read_bytes()
        # Use the V13 schema from round 31. Both JARs contain the V14 migration.
        assert digest(old_source) == json.loads((SCHEMA / "rebuild.json").read_text("utf8"))["sourceZipSha256"]
        with ZipFile(old_source) as z:
            v13 = z.read("backend/sql/01-schema.sql")
        data["oldSchema"] = sha256(v13).hexdigest()
        assert data["oldSchema"] == json.loads((SCHEMA / "sql.json").read_text("utf8"))["01-schema.sql"]
        sql(v13.decode("utf8"))
        fixture = Path(temp) / "seed.sql"
        shifted(fixture)
        sql(fixture.read_text("utf8"))
        sql(Path("sql/03-indexes-mysql.sql").read_text("utf8"))
        with app(old) as base:
            data["legacy"] = previous["exercise"](db, loopback_port(base))
        parent = sql("SELECT request_id FROM academic_request WHERE status='REJECTED' "
                     "AND BINARY request_id <> BINARY REPEAT('D',32)")
        child = sql("SELECT request_id FROM academic_request WHERE status='APPROVED' "
                    "AND submitted_at < '2099-01-01' AND kind='EXTRA'")
        assert all(re.fullmatch("[a-f0-9]{32}", rid) for rid in (parent, child))
        ids = {child: "retry", f"{1:032d}": "indented", f"{2:032d}": "weekly", f"{3:032d}": "single"}
        single = json.loads(data["legacy"]["inputs"]["single"]["raw"])
        week = json.loads(data["legacy"]["inputs"]["ordinary"]["raw"])
        examples = {
            "week52": json.dumps(dict(week, weeklyStarts=[540]*52)),
            "escaped": json.dumps(single).replace("2037-09-14", r"2037-09-1\u0034"),
            "legacyTime": json.dumps(dict(single, date="2037-09-14T00:00:00")),
            "padded": json.dumps(dict(single, date=" 2037-09-14 ")),
            "roomText": json.dumps(dict(single, roomId="2037-09-15")),
            "brackets": json.dumps(dict(single, roomId="["*104)),
            "otherDay": json.dumps(dict(single, date="2037-09-15")),
        }
        examples.update({f"copy{n:02}":json.dumps(single) for n in range(26)})
        data["extras"] = examples
        for n, (label, raw) in enumerate(examples.items(), 101):
            rid = f"{n:032d}"
            ids[rid] = label
            sql(f"""INSERT INTO academic_request(request_id,kind,actor_id,actor_role,actor_name,term_id,
                       course_id,teacher_id,proposed_slot,summary,reason,status,version,submitted_at,session_version)
                    SELECT '{rid}',kind,actor_id,actor_role,actor_name,term_id,course_id,teacher_id,
                       {literal(raw)},'课日核对',reason,status,version,'2099-01-02 12:00:00',session_version
                    FROM academic_request WHERE request_id='{child}'""")

        def snapshot():
            raw = sql("SELECT HEX(JSON_ARRAY(request_id,proposed_slot,summary,status,teacher_id,session_version,course_id)) "
                      "FROM academic_request ORDER BY request_id")
            return dict(rows=len(raw.splitlines()), digest=sha256(raw.encode()).hexdigest())

        def compare(jar):
            with app(jar) as base:
                port = loopback_port(base)
                status, auth, _ = send(port, "POST", "/api/auth/login",
                                       body=dict(loginName="admin01", password="123456"))
                assert status == 200

                def query(day="20370914", page=1):
                    path = f"/api/academic?approvedQuery={day}&page={page}"
                    code, body, _ = send(port, "GET", path, auth["token"])
                    assert code == 200
                    rows = body["requests"]
                    assert all("proposed_slot" not in r and "teacher_id" not in r and "actor_id" not in r
                               and r["status"] == "APPROVED" and r["kind"] == "EXTRA" for r in rows)
                    return dict(term=day, requested=page, page=body["page"], status=code, version=body["resultVersion"],
                                labels=[ids[r["request_id"]] for r in rows],
                                digest=sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest())

                last = (START + timedelta(weeks=51)).isoformat()
                after = (START + timedelta(weeks=52)).isoformat()
                result = dict(first=query(), second=query(page=2), clamp=query(page=11), room=query("20370915"),
                              week2=query("2037-09-21"), last=query(last), after=query(after), keyword=query("java2026a"))
                # The change is outside page one. The public fields on page one must not change.
                sql(f"UPDATE academic_request SET summary='页外更新' WHERE request_id='{1:032d}'")
                result["outside"] = query()
                sql(f"UPDATE academic_request SET summary='归档样例' WHERE request_id='{1:032d}'")
                result["reset"] = query()
                for key, edit, restore in [
                    ("actor", "teacher_id='other'", "teacher_id=actor_id"),
                    ("status", "status='WITHDRAWN'", "status='REJECTED'"),
                    ("duration", "proposed_slot=REPLACE(proposed_slot,'90','80')",
                     "proposed_slot=" + literal(data["legacy"]["inputs"]["parent"]["raw"])),
                ]:
                    sql(f"UPDATE academic_request SET {edit} WHERE request_id='{parent}'")
                    result[key] = query("2037-09-21")
                    sql(f"UPDATE academic_request SET {restore} WHERE request_id='{parent}'")
                    result[key+"Reset"] = query("2037-09-21")
                # The child has a real parent. Its encoded key must trigger the same source checks.
                original = data["legacy"]["inputs"]["approved"]
                stored = original["raw"].replace("<parent>", parent)
                assert '"retryOf"' in stored and type(original["revision"]) is int
                escaped = stored.replace('"retryOf"', r'"re\u0074ryOf"')
                sql(f"UPDATE academic_request SET proposed_slot={literal(escaped)} WHERE request_id='{child}'")
                result["escapedKey"] = query("2037-09-21")
                sql(f"UPDATE academic_request SET status='WITHDRAWN' WHERE request_id='{parent}'")
                result["escapedMissingParent"] = query("2037-09-21")
                sql(f"UPDATE academic_request SET status='REJECTED' WHERE request_id='{parent}'")
                for name, value in (("noRevision", "NULL"), ("negativeRevision", "-1")):
                    sql(f"UPDATE academic_request SET session_version={value} WHERE request_id='{child}'")
                    result[name] = query("2037-09-21")
                sql(f"UPDATE academic_request SET session_version={original['revision']},"
                    f"proposed_slot={literal(stored)} WHERE request_id='{child}'")
                result["storedReset"] = query("2037-09-21")
                # One of the 26 identical JSON proposals belongs to the wrong course.
                rid = next(k for k, v in ids.items() if v == "copy00")
                sql(f"UPDATE academic_request SET course_id='crs_02' WHERE request_id='{rid}'")
                result["mixedCourse"] = query()
                result["mixedCourseEnd"] = query(page=2)
                sql(f"UPDATE academic_request SET course_id='crs_01' WHERE request_id='{rid}'")
                return result

        def index_count():
            return int(sql("SELECT COUNT(*) FROM information_schema.statistics WHERE table_schema=DATABASE() "
                           "AND table_name='academic_request' AND index_name='idx_approval_day' "
                           "AND EXPRESSION IS NOT NULL AND IS_VISIBLE='YES'"))
        data["indexes"] = [index_count()]
        assert data["indexes"] == [0]
        data["snapshots"] = [snapshot()]
        data["old"] = compare(old)
        data["noIndex"] = compare(current)
        data["snapshots"].append(snapshot())
        sql(Path(INDEX).read_text("utf8"))
        data["indexes"].append(index_count())
        assert data["indexes"] == [0, 1]
        data["indexed"] = compare(current)
        data["snapshots"].append(snapshot())
        assert data["old"] == data["noIndex"] == data["indexed"]
        assert all(record == data["snapshots"][0] for record in data["snapshots"])
    data["ended"] = datetime.now(timezone.utc).isoformat()
    assert [digest(old), digest(current)] == jars
    raw = json.dumps(data, ensure_ascii=False, indent=2)
    assert not re.search("password|token|authorization|127[.]0[.]0[.]1|admin01|teacher01", raw, re.I)
    with output.open("x", encoding="utf8", newline="\n") as f:
        f.write(raw+"\n")
    print("PASS",len(data["old"]),"identical comparisons in three runs", data["snapshots"][0]["rows"], "rows")


if __name__ == "__main__":
    if not __debug__ or len(sys.argv)!=6:
        sys.exit("python compare.py OLD_JAR CURRENT_JAR MYSQL_BIN NEW_JSON V13_SOURCE_ZIP")
    try:
        main(*(Path(v).resolve() for v in sys.argv[1:]))
    except Exception as exc:
        print(type(exc).__name__,[(f.name,f.lineno) for f in traceback.extract_tb(exc.__traceback__)])
        sys.exit(1)
