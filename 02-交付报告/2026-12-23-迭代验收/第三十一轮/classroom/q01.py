"""Q01 comparison in a private H2 verification instance. Use synthetic courses only."""
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
import traceback

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path('tools').resolve()))
from local_test_server import test_server, server_env, fixture_args, assert_runtime_fixture_free, FIXTURE
from verify_local_reliability import loopback_port, send

HOME = Path(__file__).resolve().parent


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def collect(port, rows):
    def login(name):
        code, resp, _ = send(port, "POST", "/api/auth/login", body={"loginName": name, "password": "123456"})
        assert code == 200
        return resp["token"]

    roles = {k: login(v) for k, v in (("owner", "teacher01"), ("peer", "teacher02"), ("office", "admin01"),
                                      ("student", "s2026010101"))}
    assert len(set(roles.values())) == 4

    def api(role, method, path, data=None):
        status, result, request = send(port, method, "/api/" + path, roles[role], data)
        assert request
        return status, result, sha256(request.encode()).hexdigest()

    def prepare(role, method, path, data):
        status, result, _ = api(role, method, path, data)
        assert status in (200, 201), status
        return result

    def current(course):
        status, obj, key = api("owner", "GET", "teacher/courses")
        assert status == 200
        [row] = [entry for entry in obj["items"] if entry["courseId"] == course]
        return [row["code"], row["name"]], key

    def edit(label, course, actor, before, proposed, office_revision=None):
        old, query1 = current(course)
        if office_revision is None:
            path = "teacher/courses/" + course
            form = dict(code=proposed[0], name=proposed[1], expectedCode=before[0], expectedName=before[1])
        else:
            path = "campus/offerings/" + course
            form = dict(code=proposed[0], name=proposed[1], revision=office_revision,
                        expectedTeacherId="t_01", addOpensOn="2020-01-01",
                        addClosesOn="2099-06-01", dropClosesOn="2099-06-15")
        status, result, key = api(actor, "PUT", path, form)
        new, query2 = current(course)
        rows.append(dict(label=label, who=actor, previous=old, expected=before, proposed=proposed,
                         status=status, error=result.get("error"), after=new,
                         revision=result.get("revision"), requests=[query1, key, query2]))

    initial, revised, other = ["CLS31", "工作坊"], ["CLS32", "设计工作坊"], ["CLS33", "材料工作坊"]
    plain = prepare("owner", "POST", "teacher/courses", dict(code=initial[0], name=initial[1]))["courseId"]
    edit("other-owner", plain, "peer", initial, revised)
    edit("student", plain, "student", initial, revised)
    edit("empty", plain, "owner", initial, revised)
    edit("stale", plain, "owner", initial, other)
    prepare("owner", "POST", f"teacher/courses/{plain}/members", {"studentId": "stu_0101"})
    edit("has-member", plain, "owner", revised, other)
    term = prepare("office", "POST", "campus/terms", dict(title="本轮核实学期", start="2020-01-01", end="2099-12-31"))
    old, new, more = ["Q31-A", "创作课"], ["Q31-B", "创作实践"], ["Q31-C", "美术实践"]
    offered = prepare("office", "POST", "campus/offerings",
                      dict(term, code=old[0], name=old[1], teacherId="t_01", credits=2, capacity=5))["courseId"]
    edit("offered", offered, "owner", old, new)
    edit("office-empty", offered, "office", old, new, 0)
    edit("office-stale", offered, "office", old, more, 0)
    prepare("office", "POST", "results/curriculum",
            dict(classId="cls_01", courseId=offered, expectedRevision=1, expectedCode="Q31-B"))
    edit("required", offered, "office", new, more, 1)
    prepare("office", "POST", "results/curriculum/remove", dict(classId="cls_01", code="Q31-B"))
    slot = dict(courseId=offered, date="2030-10-10", roomId="rm_a", start="08:00", end="09:00")
    prepare("owner", "POST", "schedule/sessions", {"kind": "CLASS", "rows": [slot]})
    edit("has-session", offered, "office", new, more, 1)


def main(jar, output):
    assert not output.exists()
    signature = digest(jar)
    assert signature == json.loads((HOME.parent / "rebuild.json").read_text("utf8"))["jarSha256"]
    assert_runtime_fixture_free(jar)
    rows = []
    with test_server(*fixture_args(), jar=jar, env=server_env(os.environ, True)) as base:
        collect(loopback_port(base), rows)
    assert digest(jar) == signature
    data = dict(jar=signature, seed=digest(FIXTURE), script=digest(Path(__file__)), checks=rows,
                time=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    text = json.dumps(data, ensure_ascii=False, indent=2)
    assert not re.search(r"admin01|teacher0|s2026|password|token|Bearer|127\.0\.0\.1", text, re.I)
    with output.open("x", encoding="utf8", newline="\n") as f:
        f.write(text + "\n")
    print("Recorded", len(rows), "H2 checks")


if __name__ == "__main__":
    if len(sys.argv) != 3 or not __debug__:
        raise SystemExit("q01.py FROZEN_JAR NEW_OUTPUT")
    try:
        main(*(Path(v).resolve() for v in sys.argv[1:]))
    except Exception as e:
        print(type(e).__name__, [(f.name, f.lineno) for f in traceback.extract_tb(e.__traceback__)])
        sys.exit(1)
