"""Observe class-name boundaries against disposable local H2 and Windows MySQL."""
from pathlib import Path
from hashlib import sha256
import argparse
import sys
import json

API = "/api/classes"
OLD = "c64d551e5bfd373036dc4e3af2fdde81ece1b1ffc8296bd346b0e9d843e3a59e"
CASES = {
    "99": "甲" * 99, "100": "乙" * 100, "101": "丙" * 101,
    "padding": "\ufeff\u3000" + "丁" * 100 + "\xa0 ", "pair100": "戊" * 98 + "📚",
    "pair101": "己" * 99 + "📚",
}
TOO_LONG = "班级名称过长，最多 100 个长度单位（常用汉字占 1，表情通常占 2）"


def length(s):
    return len(s.encode("utf-16-le")) // 2


def exercise(port, db):
    from verify_local_reliability import DB, send
    status, auth, _ = send(port, "POST", "/api/auth/login",
                           body={"loginName": "teacher01", "password": "123456"})
    assert status == 200 and auth["user"]["role"] == "TEACHER"
    token = auth["token"]

    def snapshot():
        code, body, _ = send(port, "GET", API, token)
        assert code == 200
        names = {row["classId"]: row["name"] for row in body["items"]}
        assert len(names) == len(body["items"])
        if db is not None:
            lines = db.sql(DB, "SELECT class_id, HEX(name) FROM school_class").stdout.splitlines()
            assert names == {key: bytes.fromhex(value).decode("utf8")
                             for key, value in (line.split("\t") for line in lines)}
        return names

    initial = snapshot()
    result = []
    for method in ("POST", "PATCH"):
        for label, name in CASES.items():
            key = None
            if method == "PATCH":
                status, created, _ = send(port, "POST", API, token, {"name": "名称边界测试"})
                assert status == 201
                key = created["classId"]
            original = snapshot()
            expected = original.copy()
            trimmed = name.strip("\ufeff \xa0\u3000")
            path = API + ("/" + key if key else "")
            status, body, _ = send(port, method, path, token, {"name": name})
            if status in (200, 201):
                assert status == (201 if method == "POST" else 200) and body["name"] == trimmed
                if key is not None:
                    assert body["classId"] == key
                else:
                    assert body["classId"] not in original
                key = body["classId"]
                expected[key] = trimmed
            elif status == 400:
                assert body["error"] == "VALIDATION_FAILED"
                assert body["fieldErrors"] == [{"field": "name", "reason": TOO_LONG}], body.keys()
            current = snapshot()
            assert current == expected, (method, label, status)
            result.append(dict(method=method, case=label, units=length(trimmed), status=status,
                               error=body.get("error"), field=body.get("fieldErrors") if status == 400 else None,
                               unchanged=current == original, readback=True))
            if key:
                assert send(port, "DELETE", API + "/" + key, token)[0] == 200
            assert snapshot() == initial
            print(method, label, status, flush=True)
    return result


def main():
    if not __debug__:
        raise ValueError("Do not use optimized Python")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jar", type=Path, required=True)
    parser.add_argument("--mysql-bin", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--before", action="store_true")
    args = parser.parse_args()
    sys.path.insert(0, str(Path("tools").resolve()))
    from verify_local_reliability import (DB, WindowsRecovery, check_jar, check_server,
                                          loopback_port, seed, test_server)
    jar = args.jar.resolve(strict=True)
    digest = sha256(jar.read_bytes()).hexdigest()
    assert args.before == (digest == OLD)
    check_jar(jar)
    report = dict(jar=digest, before=args.before)
    with args.out.open("x", encoding="utf8") as f:
        with test_server(jar=jar, verification_fixture=True) as base:
            report["h2"] = exercise(loopback_port(base), None)
        with WindowsRecovery(args.mysql_bin).open() as db:
            report["mysqlVersion"], _ = check_server(db)
            seed(db, DB, 0)
            with test_server("--spring.profiles.active=mysql", "--spring.config.location=classpath:/",
                             env=db.app_env(DB, demo=True), jar=jar) as base:
                report["mysql"] = exercise(loopback_port(base), db)
        assert digest == sha256(jar.read_bytes()).hexdigest()
        json.dump(report, f, ensure_ascii=False, indent=2)
        f.write("\n")
    verify(report, args.before)
    print("PASS 24 observations", digest)


def verify(report, before):
    assert report["before"] is before
    assert report["jar"] == (OLD if before else "e4adc123fb8d4344c69256db367d1224e396a5c92ffff48b5a0ebb52204a9852")
    assert report["mysqlVersion"].startswith("8.4.")
    for group in ("h2", "mysql"):
        expected = [(method, label) for method in ("POST", "PATCH") for label in CASES]
        assert [(item["method"], item["case"]) for item in report[group]] == expected
        for item in report[group]:
            label = item["case"]
            units = length(CASES[label].strip("\ufeff \xa0\u3000"))
            assert item["units"] == units and type(item["units"]) is int
            allowed = units <= 100 or (before and group == "mysql" and label == "pair101")
            expected_status = (201 if item["method"] == "POST" else 200) if allowed else (500 if before else 400)
            assert type(item["status"]) is int and item["status"] == expected_status
            assert item["unchanged"] is (not allowed) and item["readback"] is True
            assert item["error"] == (None if allowed else ("INTERNAL_ERROR" if before else "VALIDATION_FAILED"))
            assert item["field"] == ([{"field": "name", "reason": TOO_LONG}] if expected_status == 400 else None)


if __name__ == "__main__":
    main()
