"""Record a V13 -> V14 migration in one disposable Windows MySQL instance."""
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import sys
import traceback

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(Path("tools").resolve()))
sys.dont_write_bytecode = True
from verify_local_reliability import DB, WindowsRecovery, check_server, check_jar
from verify_mysql import verify_approval_day_upgrade


def digest(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def run(jar, mysql, out):
    assert not out.exists()
    check_jar(jar)
    expected = json.loads((HERE.parent/"rebuild.json").read_text("utf8"))["jarSha256"]
    assert digest(jar) == expected
    tools = ["tools/check_docs.py", "tools/verify_mysql.py", "tools/verify_live_restore.py",
             "tools/verify_local_reliability.py", "../deploy/database_admin.py", "../deploy/DatabaseAdmin.java"]
    result = dict(jar=expected, files={name:digest(name) for name in tools},
                  script=digest(Path(__file__)), begin=datetime.now(timezone.utc).isoformat())
    snapshots, plans, lookups, moves = [], [], [], []

    class TracedDB(WindowsRecovery):
        def sql(self, database, query, **kwargs):
            res = super().sql(database, query, **kwargs)
            q = query.strip()
            rows = res.stdout.strip().splitlines()
            if q == "SELECT * FROM academic_request ORDER BY request_id":
                snapshots.append(dict(count=len(rows), sha=sha256(res.stdout.encode()).hexdigest()))
            if q.startswith("EXPLAIN FORMAT=TRADITIONAL SELECT request_id FROM academic_request"):
                cols = rows[0].split("\t")
                plans.append([cols[4],cols[6]])
            if q.startswith("SELECT request_id FROM academic_request FORCE INDEX"):
                lookups.append(sorted(rows))
            if q.startswith("START TRANSACTION; UPDATE academic_request SET proposed_slot="):
                moves.append(sorted(rows))
            return res

    with TracedDB(mysql).open() as db:
        result["mysql"] = check_server(db)[0]
        verify_approval_day_upgrade(db, DB, jar)
        history = db.sql(DB, "SELECT version, success FROM flyway_schema_history ORDER BY installed_rank").stdout
        result.update(snapshots=snapshots, plans=plans, lookups=lookups, updates=moves,
                      history=[line.split() for line in history.splitlines()])
    result["end"] = datetime.now(timezone.utc).isoformat()
    assert digest(jar) == expected and all(digest(name) == v for name,v in result["files"].items())
    assert len(snapshots)==3 and plans==[["range","idx_approval_day"]]
    with out.open("x", encoding="utf8", newline="\n") as file:
        file.write(json.dumps(result,indent=2,ensure_ascii=False)+"\n")
    print("PASS V13 to V14 with historical data, direct edit and rollback")


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 4:
        sys.exit("upgrade.py JAR MYSQL_BIN NEW_JSON")
    try:
        run(*(Path(s).resolve() for s in sys.argv[1:]))
    except Exception as exc:
        print(type(exc).__name__, [(f.name,f.lineno) for f in traceback.extract_tb(exc.__traceback__)])
        sys.exit(1)
