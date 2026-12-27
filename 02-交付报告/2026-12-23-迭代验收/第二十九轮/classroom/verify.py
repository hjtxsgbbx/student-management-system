"""Read-only, standard-library verification of the R29 classroom comparison."""
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
BUILD = "bb7ae47cb43280e0ee86238da184101a8df402c298590b8c13a8d607b8bcc14e"
FIXTURE = "077c9cbbb50b955ff35a53e11c7984a8236797f29d756623b3992cb2a6d09880"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def check(folder):
    data = json.loads((folder/"evidence.json").read_text("utf8"))
    assert data["jar"] == BUILD and data["fixture"] == FIXTURE
    assert data["script"] == digest(HERE/"collect.py")
    assert data["db"] == "H2" and data["engine"] == "msedge"
    assert datetime.fromisoformat(data["utc"]).tzinfo is not None
    teacher, student = data["teacher"], data["student"]
    grades = student["followUp"]
    assert teacher["errors"] == student["errors"] == 0
    assert teacher["role"] == "TEACHER" and student["role"] == "STUDENT"
    for name, stage, route, endpoints in [
        ("teacher", teacher, "/teacher/dashboard", {"me","teacher/gradebook","campus/overview"}),
        ("today", student, "/student/today", {"me","student/courses","campus/overview"}),
        ("grades", grades, "/student/grades", {"student/me","student/courses"}),
    ]:
        assert stage["route"] == route
        paths = set()
        for path, status in stage["gets"]:
            assert path.startswith("/api/") and status == 200 and "?" not in path
            paths.add(path[5:])
        assert endpoints <= paths
        assert digest(folder/(name+".png")) == stage["shot"]
    assert teacher["progressRows"] == 5
    assert student["gradeTable"] == 0 and student["reminder"] == "学期成绩"
    assert grades["affiliation"] is True and grades["count"] == 4
    assert sorted(grades["statuses"]) == sorted(["未公布","未公布","未通过","未通过"])
    print("PASS observations S01a S01b S02, 5 queue entries, 4 grade rows after navigation, 3 screenshots")


if __name__=="__main__":
    if not __debug__ or len(sys.argv) not in (1,2):
        raise SystemExit("Supply one optional capture directory. Remove -O")
    check(Path(sys.argv[1]) if len(sys.argv)==2 else HERE/"record")
