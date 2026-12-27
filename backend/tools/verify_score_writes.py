"""Measure the footprint of a whole-class save on new disposable Windows MySQL instances."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter_ns

from verify_local_reliability import DB, WindowsRecovery, check_jar, check_server, loopback_port, send, test_server


PATH = "/api/teacher/courses/crs_01/scoresheets/grp_01b"
STUDENTS = """
INSERT INTO student(student_id, sno, name, class_id, login_name, password, created_at)
WITH RECURSIVE seq(n) AS (SELECT 1 UNION ALL SELECT n+1 FROM seq WHERE n<117)
SELECT CONCAT('w', LPAD(n,3,'0')), CONCAT('2099111',LPAD(n,3,'0')), CONCAT('演示',n),
       'cls_02', CONCAT('writer',n), s.password, '2026-09-01 00:00:00'
FROM seq CROSS JOIN student s WHERE s.student_id='stu_0201';
INSERT INTO course_member(course_id,student_id,group_id,joined_class_id,joined_class_name,joined_at)
SELECT c.course_id,s.student_id,c.group_id,c.joined_class_id,c.joined_class_name,c.joined_at
FROM student s JOIN course_member c ON c.student_id='stu_0201' AND c.group_id='grp_01b'
WHERE s.student_id REGEXP '^w[0-9]{3}$';
INSERT INTO score(scoresheet_id,student_id,score,updated_at)
SELECT 'sh_01b',student_id,IF(MOD(CAST(SUBSTRING(student_id,2) AS UNSIGNED),2)=0,60,NULL),
       '2026-09-27 14:10:00' FROM student WHERE student_id REGEXP '^w[0-9]{3}$';
"""


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def run(jar, mysql, guard, static_root):
    check_jar(jar, static_root=static_root)
    report = dict(jar=digest(jar), start=datetime.now(timezone.utc).isoformat(), saves=[])
    with WindowsRecovery(mysql).open() as db:
        report["mysql"] = check_server(db)[0]
        assert report["mysql"] == "8.4.11 Win64"

        def sql(query):
            return db.sql(DB, query).stdout.strip()

        for file in ("01-schema.sql", "02-data.sql", "03-indexes-mysql.sql"):
            sql((Path("sql") / file).read_text("utf8"))
        sql(STUDENTS)
        assert sql("SELECT COUNT(*) FROM score WHERE scoresheet_id='sh_01b'") == "121"
        with test_server("--spring.profiles.active=mysql", "--spring.config.location=classpath:/",
                         "--app.core-teaching=true", env=db.app_env(DB, demo=True), jar=jar) as url:
            port = loopback_port(url)
            status, identity, _ = send(port, "POST", "/api/auth/login",
                                        body=dict(loginName="teacher01", password="123456"))
            assert status == 200
            token = identity["token"]
            status, profile, _ = send(port, "GET", "/api/me", token)
            assert status == 200 and profile["coreTeaching"] and profile["role"] == "TEACHER"

            def read():
                rows = {}
                for page in (1, 2):
                    code, data, _ = send(port, "GET", PATH + f"?page={page}&pageSize=100", token)
                    assert code == 200 and data["classTotal"] == data["total"] == 121 and data["page"] == page
                    if page == 1:
                        version = data["version"]
                    assert data["version"] == version
                    for row in data["scores"]:
                        assert row["studentId"] not in rows
                        rows[row["studentId"]] = row["score"]
                assert len(rows) == 121
                return version, rows

            version, marks = read()
            assert marks["stu_0201"] is None and marks["w117"] is None
            initial = version
            for index, changes in enumerate(({"stu_0201": 0, "w117": 88.5}, {}, {"w117": None}, {"w117": 88.5})):
                # Establish an unambiguous measurement marker outside each measured request.
                sql("UPDATE score SET updated_at='2001-01-01 00:00:00' WHERE scoresheet_id='sh_01b'")
                expected = {**marks, **changes}
                rows = [dict(studentId=k, score=v) for k, v in expected.items()]
                payload = dict(version=version, scores=rows)
                if index == 0:
                    if guard:
                        wrong = dict(payload, editedStudentIds=["stu_0201"])
                        code, error, _ = send(port, "PUT", PATH, token, wrong)
                        assert code == 409 and error["error"] == "UNEXPECTED_SCORE_CHANGE"
                        assert read() == (version, marks)
                        report["unselectedChange"] = {"status": code, "error": error["error"], "unchanged": 121}
                    for bad, wanted, reason in [
                        (dict(version=version, scores=rows[1:]), 400, "INCOMPLETE_SHEET"),
                        (dict(version=version, scores=[*rows[:-1], {**rows[-1], "score": 101}]), 400, "INVALID_SCORE")
                    ]:
                        code, error, _ = send(port, "PUT", PATH, token, bad)
                        assert code == wanted and error["error"] == reason and read() == (version, marks)
                if guard:
                    # The second request repeats the same selection and values.
                    payload["editedStudentIds"] = ["stu_0201", "w117"] if index <= 1 else ["w117"]
                start = perf_counter_ns()
                code, result, _ = send(port, "PUT", PATH, token, payload)
                elapsed = perf_counter_ns() - start
                assert code == 200 and result["savedDraftCount"] == 121 and result["version"] == version+1
                stale, error, _ = send(port, "PUT", PATH, token, payload)
                assert stale == 409 and error["error"] == "STALE_VERSION"
                assert read() == (version+1, expected)
                affected = sql("SELECT student_id FROM score WHERE scoresheet_id='sh_01b' "
                               "AND updated_at<>'2001-01-01 00:00:00' ORDER BY student_id").splitlines()
                audited = sql("SELECT student_id FROM grade_audit_event WHERE scoresheet_id='sh_01b' "
                              f"AND from_version={version} AND action='SCORE_CHANGED' ORDER BY student_id").splitlines()
                assert sorted(changes) == audited and set(audited) <= set(affected)
                report["saves"].append(dict(version=version+1, sent=len(rows), audit=len(audited),
                                            timestamps=len(affected), stale=stale, elapsedNs=elapsed,
                                            matchingMarks=121, unchangedTouched=len(affected)-len(audited)))
                marks = expected
                version += 1
            assert version == initial+4
    assert digest(jar) == report["jar"]
    report["end"] = datetime.now(timezone.utc).isoformat()
    return report


def main():
    if not __debug__:
        raise RuntimeError("Run without -O")
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("before", type=Path)
    ap.add_argument("after", type=Path)
    ap.add_argument("--before-backend", type=Path, required=True, help="Original source tree's backend directory")
    ap.add_argument("--mysql-bin", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    assert not args.out.exists() and digest(args.before) != digest(args.after)
    data = {"script": digest(Path(__file__)), "builds": []}
    before_static = (args.before_backend / "src/main/resources/static").resolve(strict=True)
    for jar, guard, static in ((args.before, False, before_static), (args.after, True, None)):
        record = run(jar.resolve(strict=True), args.mysql_bin.resolve(strict=True), guard, static)
        data["builds"].append(record)
        print(record["jar"], [s["timestamps"] for s in record["saves"]], flush=True)
    with args.out.open("x", encoding="utf8") as stream:
        json.dump(data, stream, indent=2)
    before, after = data["builds"]
    assert all(s["unchangedTouched"] == 0 for s in after["saves"])
    assert [(s["audit"],s["version"]) for s in before["saves"]] == [
        (s["audit"],s["version"]) for s in after["saves"]]
    print("PASS identical marks and versions, untouched timestamps retained")


if __name__ == "__main__":
    main()
