"""Exercise the MySQL streaming search on private, disposable data only."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
import traceback

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
for key in list(os.environ):
    if key.upper() not in {"SYSTEMROOT", "WINDIR", "PATH", "PATHEXT", "TEMP", "TMP", "COMSPEC",
                           "JAVA_HOME", "SYSTEMDRIVE", "USERPROFILE", "LOCALAPPDATA", "APPDATA", "PROGRAMDATA"}:
        del os.environ[key]
sys.path.insert(0, str(HERE.parent/"mysql"))
sys.path.insert(0, str(Path("tools").resolve()))
from collect import (DB, JAR, REQUEST, WindowsRecovery, check_jar, check_server, digest, loopback_port,
                     rows, send, shifted, test_server)


def as_hex(value):
    return "X'" + value.encode("utf8").hex() + "'"


def exercise(db, port):
    def sql(statement):
        return db.sql(DB, statement).stdout.strip()

    sessions = int(sql("SELECT COUNT(*) FROM campus_session"))
    auth = {}
    for role, name in [("office", "admin01"), ("teacher", "teacher01"), ("student", "s2026010101")]:
        status, body, _ = send(port, "POST", "/api/auth/login", body=dict(loginName=name, password="123456"))
        assert status == 200
        auth[role] = body["token"]

    def api(method, url, payload=None, role="office"):
        status, body, _ = send(port, method, url, auth[role], payload)
        assert status == 200
        return body

    api("PUT", "/api/academic/policies", dict(termId="term_autumn", classId="", version=0,
        allowConflict=False, requireApproval=True, creditLimit=None))
    slot = dict(courseId="crs_01", date="2037-09-14", start="09:00", end="10:30", roomId="rm_a")
    plan = dict(courseId="crs_01", kind="EXTRA", expectedRevision=0, expectedCode="JAVA2026A", slot=slot)
    parent = api("POST", REQUEST, dict(plan, weeklyStarts=[540]*4, reason="四周实验课，请核对教室"), "teacher")["id"]
    api("POST", f"{REQUEST}/{parent}/decision", dict(action="REJECT", version=1, note="请核对后三周的时间"))
    child = api("POST", REQUEST, dict(plan, weeklyStarts=[540,630,840,900], retryOf=parent,
                reason="四周实验课，已核对时间和教室"), "teacher")["id"]
    api("POST", f"{REQUEST}/{child}/decision", dict(action="APPROVE", version=1, note="已复核，同意安排"))
    assert all(re.fullmatch("[a-f0-9]{32}", value) for value in (parent, child))
    assert parent != child
    ids = {parent:"parent", child:"approved"}
    live = rows(db, "academic_request", "request_id,status,proposed_slot", "request_id")
    assert {ids[r[0]]:r[1] for r in live} == {"parent":"REJECTED", "approved":"APPROVED"}
    proposals = {ids[r[0]]:json.loads(r[2]) for r in live}
    assert proposals["approved"]["retryOf"] == parent
    original = proposals["approved"]
    plain = {k:v for k,v in original.items() if k != "retryOf"}
    single = json.dumps(slot, separators=(",",":"))
    invalid = {
        "broken": '{"roomId":',
        "deep151": "["*151 + "]"*151,
        "missing": json.dumps(dict(plain, retryOf="f"*32)),
        "upperLink": json.dumps(dict(plain, retryOf="D"*32)),
        "lowerAlias": json.dumps(dict(plain, retryOf="d"*32)),
        "extra": json.dumps(dict(original, unexpected="x")),
        "duplicate": '{"duration":90,' + json.dumps(original)[1:],
        "trailing": json.dumps(original) + " []",
        "badWeek": json.dumps(dict(original, weeklyStarts=[540,630,840,1440])),
        "wrongRoom": json.dumps(dict(original, roomId="rm_x")),
        "spectator": json.dumps(original),
        "revision": json.dumps(original),
    }
    examples = dict(indented=json.dumps(dict(reversed(list(original.items()))), indent=2),
                    ordinary=json.dumps(plain), single=single, **invalid)
    # Deliberately uppercase source. A lower-case lookup can match its primary key in the
    # database, but only the exact stored id may pass the Java retry validator.
    ids["D"*32] = "upperParent"
    sql(f"""INSERT INTO academic_request(request_id,kind,actor_id,actor_role,actor_name,term_id,course_id,
                teacher_id,proposed_slot,summary,reason,status,version,submitted_at,session_version)
            SELECT '{"D"*32}',kind,actor_id,actor_role,actor_name,term_id,course_id,teacher_id,proposed_slot,
                summary,reason,status,version,submitted_at,session_version
            FROM academic_request WHERE request_id='{parent}'""")
    for i, (name, stored) in enumerate(examples.items(), 1):
        rid = f"{i:032d}"
        assert rid not in ids and len(stored) <= 512
        ids[rid] = name
        teacher = "'different'" if name=="spectator" else "teacher_id"
        revision = "session_version+1" if name=="revision" else "session_version"
        sql(f"""INSERT INTO academic_request(request_id,kind,actor_id,actor_role,actor_name,term_id,course_id,
                    teacher_id,proposed_slot,summary,reason,status,version,submitted_at,session_version)
                SELECT '{rid}',kind,actor_id,actor_role,actor_name,term_id,course_id,{teacher},{as_hex(stored)},
                    '归档样例',reason,status,version,'2099-01-01 10:00:00',{revision}
                FROM academic_request WHERE request_id='{child}'""")

    def archived_inputs():
        fields = "request_id,status,proposed_slot,session_version,actor_id=teacher_id"
        return {ids[rid]:dict(status=state, raw=raw.replace(parent, "<parent>"), revision=v, sameTeacher=same)
                for rid,state,raw,v,same in rows(db, "academic_request", fields, "request_id")}

    before = archived_inputs()
    assert len(before) == len(ids)
    path = "/api/academic?approvedQuery="

    def search(term="java2026a"):
        status, data, _ = send(port, "GET", path+term, auth["office"])
        assert status == 200
        hits = []
        for row in data["requests"]:
            assert row["kind"] == "EXTRA" and row["status"] == "APPROVED"
            assert row["course_id"] == "crs_01"
            hits.append(dict(label=ids[row["request_id"]], fields=sorted(row), dates=row["approvedDates"]))
        return dict(query=term, status=status, page=data["page"], resultVersion=data["resultVersion"], hits=hits)

    states = dict(initial=search(), repeated=search(), secondWeek=search("20370921"))
    denied = {}
    for who in ["teacher","student"]:
        status, data, _ = send(port, "GET", path+"20370914", auth[who])
        assert status == 403 and not {"requests", "page", "resultVersion"}.intersection(data)
        denied[who] = status
    for name, change, restore in [
            ("otherTeacher","teacher_id='different'","teacher_id=actor_id"),
            ("withdrawn","status='WITHDRAWN'","status='REJECTED'"),
            ("corruptParent", "proposed_slot='{bad'", "proposed_slot="+as_hex(before["parent"]["raw"]))]:
        sql(f"UPDATE academic_request SET {change} WHERE request_id='{parent}'")
        states[name] = search()
        sql(f"UPDATE academic_request SET {restore} WHERE request_id='{parent}'")
        states[name+"Restored"] = search()
    assert archived_inputs() == before
    return dict(inputs=before, denied=denied, states=states, sessionsAdded=int(sql("SELECT COUNT(*) FROM campus_session"))-sessions)


def main(args):
    assert digest(args.jar) == JAR and not args.out.exists()
    check_jar(args.jar)
    with TemporaryDirectory() as tmp, WindowsRecovery(args.mysql_bin).open() as db:
        server = check_server(db)[0]
        seed = Path(tmp)/"seed.sql"
        shifted(seed)
        for path in [Path("sql/01-schema.sql"), seed, Path("sql/03-indexes-mysql.sql")]:
            db.sql(DB, path.read_text("utf8"))
        with test_server("--spring.profiles.active=mysql", "--spring.config.location=classpath:/",
                         env=db.app_env(DB, demo=True), jar=args.jar) as base:
            result = exercise(db, loopback_port(base))
        result.update(jar=digest(args.jar), script=digest(Path(__file__)), helper=digest(HERE.parent/"mysql/collect.py"),
                      fixture=digest(seed), mysql=server, utc=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    raw = json.dumps(result, ensure_ascii=False, indent=2)
    assert not re.search("password|token|authorization|admin01|teacher01|s2026010101|127[.]0[.]0[.]1",raw,re.I)
    with args.out.open("x", encoding="utf8", newline="\n") as f:
        f.write(raw+"\n")
    print("Captured",len(result["inputs"]),"rows;",len(result["states"]),"office responses")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Remove -O")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jar", type=Path, required=True)
    parser.add_argument("--mysql-bin", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    try:
        main(parser.parse_args())
    except Exception as exc:
        frames = [(f.name,f.lineno) for f in traceback.extract_tb(exc.__traceback__) if Path(f.filename).name==Path(__file__).name]
        raise SystemExit(f"Collection failed ({type(exc).__name__}, capture frames {frames})") from None
