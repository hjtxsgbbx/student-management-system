"""Run from backend. Read a pinned archive without executing or copying its code or request data."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
from zipfile import ZipFile

sys.path.insert(0, str(Path.cwd() / "tools"))
from local_test_server import test_server
from verify_local_reliability import check_jar, loopback_port, send


ARCHIVE = "9fc49f93a0eec5347036197c4627c5c0e81c69b7bda6567abfe78cc2b1399d69"
EXPERIMENT = "ca852d8206049eb65b54ee637ff02e129cbe878b7e306371ac9c8f3d50f4f115"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def historical(archive, report):
    if digest(archive) != ARCHIVE or digest(report) != EXPERIMENT:
        raise ValueError("原件摘要不符，请使用原始交付材料")
    files = []
    with ZipFile(archive) as z:
        for name in sorted(z.namelist()):
            if name.startswith("项目源码摘录/") or name.endswith("/AuthService.java"):
                rel = name.split("/", 1)[1]
                old = sha256(z.read(name)).hexdigest()
                new = digest(Path(rel))
                files.append(dict(path=rel, group=name.split("/")[0], old=old, current=new, identical=old==new))
        assert len(files)==11 and len({f["path"] for f in files})==11
        maven = z.read("接口验收/Maven-复测摘录.txt").decode("utf-8-sig")
        assert "Tests run: 1, Failures: 0, Errors: 0, Skipped: 0" in maven and "BUILD SUCCESS" in maven
        responses = json.loads(z.read("接口验收/Apifox-响应正文.json").decode("utf-8-sig"))
        outcomes = []
        for i, row in enumerate(responses):
            status, body = row["status"], row["body"]
            assert row["name"].startswith("项目" if i < 5 else "课堂")
            if status == 400:
                assert body["fieldErrors"] == [{"field":"password","reason":"口令不能为空"}]
            outcomes.append([status, body.get("error")])
        assert outcomes == [[200, None], [401, "BAD_CREDENTIALS"], [400, "VALIDATION_FAILED"],
                            [500, "INTERNAL_ERROR"], [401, "BAD_CREDENTIALS"]] * 2
    return dict(archive=ARCHIVE, report=EXPERIMENT, source=files, recorded=outcomes, mavenRecorded=1)


def exercise(jar):
    check_jar(jar)
    results = []
    with test_server(verification_fixture=True, jar=jar) as url:
        port = loopback_port(url)

        def login(payload):
            code, data, _ = send(port, "POST", "/api/auth/login", body=payload)
            return code, data

        for label, fields, reason in [
            ("口令缺失", {}, "口令不能为空"), ("口令为空", {"password":""}, "口令长度不正确")]:
            code, body = login(dict(loginName="teacher01", **fields))
            assert code == 400 and body["error"] == "VALIDATION_FAILED"
            assert body["fieldErrors"] == [{"field":"password", "reason":reason}]
            results.append(dict(case=label, status=code, reason=reason))
        for label, user in [("不匹配", "teacher01"), ("无此教学账号", "folio-missing")]:
            code, body = login(dict(loginName=user, password="wrong"))
            assert code == 401 and body["error"] == "BAD_CREDENTIALS"
            assert "token" not in body and "user" not in body
            results.append(dict(case=label,status=code,error=body["error"]))
        for label, user, role, page in [("教师登录名首尾留空"," teacher01 ","TEACHER","/teacher/dashboard"),
                                       ("学生落点","s2026010101","STUDENT","/student/grades")]:
            code, body = login(dict(loginName=user, password="123456"))
            assert code == 200 and body["user"]["role"] == role and body["redirectTo"] == page
            status, identity, _ = send(port, "GET", "/api/me", body["token"])
            assert status == 200 and identity["userId"] == body["user"]["userId"] and identity["role"] == role
            results.append(dict(case=label,status=code,me=status,role=role,landing=page))
    return results


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Enable assertions")
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("archive", type=Path)
    ap.add_argument("report", type=Path)
    ap.add_argument("output", type=Path)
    ap.add_argument("--jar", type=Path)
    args = ap.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)
    args.output.parent.mkdir(exist_ok=True, parents=True)
    result = historical(args.archive, args.report)
    if args.jar:
        jar = args.jar.resolve(strict=True)
        result["jar"] = digest(jar)
        result["current"] = exercise(jar)
        assert result["jar"] == digest(jar)
    with args.output.open("x", encoding="utf8") as stream:
        json.dump(result,stream,indent=2,ensure_ascii=False)
    print("source matches",sum(f["identical"] for f in result["source"]),"of",len(result["source"]),
          "historical cases",len(result["recorded"]),"current cases",len(result.get("current",[])))
