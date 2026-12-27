"""从 backend 复跑。使用新建的 Windows MySQL、临时 JVM 和三个独立的 Edge 上下文。"""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
JAR = "75e65befe0f61a143cf919c2ff8f826281807d01d11e61069ed3b98db3b929db"
ORIGINAL = "68f1f94d67f45a71b59a79b93be618fe9aef8549329ab01fb5006acedce9cfb6"
SHIFTED = "b06f13f79cc093cb0a81699c0f7e8a9fd4a133685703db421732bdbfd5f9e9e2"
MODE = "paired-forward"
TARGET = [["2038-01-04", "09:00", "10:30"], ["2038-01-11", "10:30", "12:00"],
          ["2038-01-18", "14:00", "15:30"], ["2038-01-25", "15:00", "16:30"]]


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def verify_report(data):
    assert set(data) == {
        "jarSha256", "mysql", "sourceSha256", "shiftedSha256", "edge", "route", "trigger",
        "sqlOriginal", "sqlRetry", "sqlRetryOfOriginal", "sqlSessions", "addedPerAudit", "rosters",
        "teacher", "student", "preview", "scriptSha256", "startedUtc", "finishedUtc",
    }
    assert datetime.fromisoformat(data["finishedUtc"]) >= datetime.fromisoformat(data["startedUtc"])
    for field in ("sqlOriginal", "sqlRetry"):
        assert all(type(value) is int for value in [*data[field][1], data[field][2]])
    assert all(type(value) is int for value in [*data["rosters"], *data["addedPerAudit"]])
    assert data["jarSha256"] == JAR and data["mysql"] == "8.4.11 Win64"
    assert data["sourceSha256"] == ORIGINAL and data["shiftedSha256"] == SHIFTED
    assert re.fullmatch(r"\d+(?:\.\d+){3}", data["edge"])
    assert data["route"] == MODE and data["trigger"] == "只往后找 6 小时"
    assert data["sqlOriginal"] == ["REJECTED", [540] * 4, 90]
    assert data["sqlRetry"] == ["APPROVED", [540, 630, 840, 900], 90]
    assert data["sqlRetryOfOriginal"] is True
    assert data["addedPerAudit"] == [0, 0, 0, 4, 4]
    assert data["rosters"] == [8] * 4
    assert data["teacher"] == data["student"] == data["sqlSessions"] == data["preview"] == TARGET
    assert data["scriptSha256"] == digest(Path(__file__))
    print("PASS", MODE, data["mysql"], data["edge"], "4 sessions")


def read_sql(db, database, item):
    rows = db.sql(database, """
        SELECT request_id, status, HEX(proposed_slot) FROM academic_request
        WHERE kind='EXTRA' AND course_id='crs_01' ORDER BY status DESC
    """).stdout.splitlines()
    parent, child = (row.split("\t") for row in rows)
    assert parent[0] == item["parent"] and child[0] != parent[0]
    submission, = [e for e in item["network"] if e["path"] == "/api/academic/requests"]
    assert child[0] == submission["result"]["id"]
    old, new = (json.loads(bytes.fromhex(r[2])) for r in (parent, child))
    assert not old.get("retryOf")
    assert all(r["firstDate"] == TARGET[0][0] and r["roomId"] == "rm_a" for r in (old, new))
    sessions = db.sql(database, """
        SELECT session_date, starts_at, ends_at FROM campus_session
        WHERE course_id='crs_01' AND room_id='rm_a' AND kind='CLASS'
          AND session_date BETWEEN '2038-01-04' AND '2038-01-25' ORDER BY session_date
    """).stdout.splitlines()
    slots = [line.split("\t") for line in sessions]
    assert slots == [[d, s + ":00", e + ":00"] for d, s, e in TARGET]
    return dict(sqlOriginal=[parent[1], old["weeklyStarts"], old["duration"]],
                sqlRetry=[child[1], new["weeklyStarts"], new["duration"]],
                sqlRetryOfOriginal=new["retryOf"] == parent[0],
                sqlSessions=[[d, s[:5], e[:5]] for d, s, e in slots])


def run(args):
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path("../02-交付报告/2026-12-23-迭代验收/第二十一轮/comparison").resolve(strict=True)))
    import capture
    import verify

    manual = capture.from_history("manual11.py", capture.CAPTURE)
    ui = capture.from_history("verify_manual11.py", verify.VERIFIER)
    capture.extend(manual)
    from verify_local_reliability import DB, WindowsRecovery, check_jar, check_server, loopback_port, test_server

    assert digest(args.jar) == JAR
    check_jar(args.jar)
    data = dict(startedUtc=datetime.now(timezone.utc).isoformat(), route=MODE, jarSha256=JAR,
                scriptSha256=digest(Path(__file__)))
    with TemporaryDirectory(dir=args.out.resolve().parent) as tmp:
        work = Path(tmp)
        jar = Path(shutil.copyfile(args.jar, work / "app.jar"))
        assert digest(jar) == JAR
        shifted = work / "shifted.sql"
        fixture = manual.shifted(Path("sql/02-data.sql"), shifted)
        data.update(sourceSha256=fixture["fixture"], shiftedSha256=fixture["used"])
        assert data["sourceSha256"] == ORIGINAL and data["shiftedSha256"] == SHIFTED
        print("Starting disposable MySQL", flush=True)
        with WindowsRecovery(args.mysql_bin).open() as db:
            data["mysql"], _ = check_server(db)
            assert data["mysql"] == "8.4.11 Win64"
            for script in (Path("sql/01-schema.sql"), shifted, Path("sql/03-indexes-mysql.sql")):
                db.sql(DB, script.read_text(encoding="utf-8"))
            print("Launching test JVM and Edge", flush=True)
            with test_server("--spring.profiles.active=mysql", "--spring.config.location=classpath:/",
                             env=db.app_env(DB, demo=True), jar=jar) as base, manual.sync_playwright() as p:
                loopback_port(base)
                browser = p.chromium.launch(channel="msedge", headless=True)
                data["edge"] = browser.version
                item = dict(mode=MODE, passed=False)
                try:
                    trial = manual.Trial(browser, base, work, item)
                    try:
                        trial.setup(manual.PAIRED)
                        trial.execute()
                        item["passed"] = True
                    finally:
                        trial.close()
                finally:
                    browser.close()
            print("Verifying UI trace and SQL after JVM shutdown", flush=True)
            ui.check_terms(item)
            verify.check_forward(item, ui)
            data.update(read_sql(db, DB, item))
            data["trigger"] = item["ui"][0]["action"]
            data["addedPerAudit"] = [len(a["added"]) for a in item["audit"]]
            data["rosters"] = [len(a["ids"]) for a in item["attendance"]]
            data["preview"] = ui.projected(item["network"][1]["payload"]["rows"])
            for role in ("teacher", "student"):
                data[role] = ui.projected(item["readback"][role]["rows"])
        assert digest(args.jar) == digest(jar) == JAR
    data["finishedUtc"] = datetime.now(timezone.utc).isoformat()
    capture.check_privacy(data)
    raw = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    verify_report(json.loads(raw))
    with args.out.open("x", encoding="utf-8") as file:
        file.write(raw)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("请启用 Python 断言")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--jar", type=Path, default=Path("target/assessment/r21release/student-management-system-1.0.0.jar"))
    parser.add_argument("--mysql-bin", type=Path, default=Path("target/mysql-8.4.11-winx64/bin"))
    args = parser.parse_args()
    if args.verify:
        sys.path.insert(0, str(HERE.parents[1] / "第十九轮"))
        from strict_build import read
        verify_report(read(args.verify))
    elif not args.out or args.out.suffix != ".json" or args.out.exists() or args.out.is_symlink():
        parser.error("请指定 --out 新文件.json")
    else:
        run(args)
