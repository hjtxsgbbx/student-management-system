"""T18. A Linux Docker VM writes continuously while a Windows MySQL instance restores a consistent snapshot."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import re
import socket
import shutil
import subprocess
import tempfile
import threading
from time import perf_counter, sleep

from local_test_server import test_server
from verify_enrollment_load import seed
from verify_mysql import BUSINESS_TABLES, IMAGE, Sandbox, check_jar, require
from verify_peak_recovery import approve, dump, login, request, rows_digest, seed_academic


class WindowsRecovery(Sandbox):
    """No installed service or existing data directory is used, even for lookup."""
    def __init__(self, directory):
        super().__init__(IMAGE, False)
        self.bin = directory.resolve(strict=True)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            self.port = sock.getsockname()[1]

    def address(self):
        return f"127.0.0.1:{self.port}"

    def client(self, name, *args, text=None, check=True):
        return self.call([str(self.bin / (name + ".exe")), "--no-defaults", "--protocol=TCP",
                          "-h127.0.0.1", f"-P{self.port}", "-uroot", *args],
                         env=self.docker_env, text=text, timeout=180, check=check)

    def sql(self, database, query, **kwargs):
        require(database == "sms_verify_restore", "Unexpected restore database")
        return self.client("mysql", "-NB", "--default-character-set=utf8mb4", database, text=query, **kwargs)

    @contextmanager
    def open(self):
        with tempfile.TemporaryDirectory(prefix="folio-restore-") as tmp:
            folder = Path(tmp)
            # Native MySQL tools truncate some non-ASCII Windows command lines.
            if not str(self.bin).isascii():
                require(str(folder).isascii(), "Select an ASCII TEMP directory for Windows MySQL")
                home = folder / "mysql"
                shutil.copytree(self.bin.parent / "share", home / "share")
                shutil.copytree(self.bin, home / "bin", ignore=shutil.ignore_patterns("*.pdb"))
                self.bin = home / "bin"
            init = folder / "boot.sql"
            command = [str(self.bin / "mysqld.exe"), "--no-defaults", f"--basedir={self.bin.parent}",
                       f"--datadir={folder / 'data'}", "--mysqlx=OFF", "--bind-address=127.0.0.1",
                       f"--port={self.port}", "--skip-log-bin", "--innodb-buffer-pool-size=64M"]
            self.call([*command, "--initialize-insecure"], timeout=180)
            init.write_text(f"ALTER USER 'root'@'localhost' IDENTIFIED BY '{self.root_password}';\n"
                            "CREATE DATABASE sms_verify_restore CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;\n"
                            f"CREATE USER 'sms_test'@'localhost' IDENTIFIED BY '{self.password}';\n"
                            "GRANT ALL ON sms_verify_restore.* TO 'sms_test'@'localhost';\n", encoding="ascii")
            with (folder / "server.log").open("wb") as log:
                proc = subprocess.Popen([*command, f"--init-file={init}", "--console"], stdout=log,
                                        stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW)
                try:
                    for _ in range(90):
                        if proc.poll() is not None:
                            errors = (folder / "server.log").read_text(encoding="utf-8", errors="replace")
                            raise RuntimeError(errors[-1600:].replace(self.root_password, "***").replace(self.password, "***"))
                        if self.sql("sms_verify_restore", "SELECT 1", check=False).returncode == 0:
                            break
                        sleep(0.5)
                    else:
                        raise TimeoutError("Windows MySQL did not become ready")
                    init.unlink()
                    yield self
                finally:
                    if proc.poll() is None:
                        try:
                            self.client("mysqladmin", "shutdown", check=False)
                            proc.wait(timeout=30)
                        finally:
                            if proc.poll() is None:
                                proc.terminate()
                                proc.wait(timeout=30)


def prepare(base):
    teacher, admin = login(base, "teacher01"), login(base, "admin01")
    student = login(base, "s2026010101")
    term = request(base, "POST", "campus/terms", admin, {
        "title": "恢复学期", "start": "2020-01-01", "end": "2099-01-01"})
    course = request(base, "POST", "campus/offerings", admin, {
        **term, "teacherId": "t_01", "name": "恢复验证", "code": "LIVE-1", "credits": 2, "capacity": 1})["courseId"]
    for who, status in [(student, "ENROLLED"), (login(base, "s2026010102"), "WAITING")]:
        result = request(base, "POST", "schedule/enroll/" + course, who, {})
        require(result["status"] == status, "Unexpected admission")
    return teacher, admin, student, course


def change_grade(db, database, base, teacher, score):
    version = int(db.sql(database, "SELECT version FROM scoresheet WHERE scoresheet_id='sh_03a'").stdout)
    return request(base, "POST", "results/changes", teacher, {
        "sheetId": "sh_03a", "studentId": "stu_0101", "version": version,
        "kind": "CORRECTION", "score": score, "reason": "隔离校验成绩"})["id"]


def grades(base, student, score):
    transcript = request(base, "GET", "results/transcript", student)
    current = [c["score"] for term in transcript["terms"] for c in term["courses"] if c["subjectCode"] == "DB-201"]
    original = request(base, "GET", "results/transcript/term_autumn/1", student)
    require(current == [score] and original["courses"][0]["score"] == 42, "Transcript mismatch")


def write_until_stopped(base, admin, stop, first, times):
    while not stop.is_set():
        request(base, "POST", "campus/terms", admin, {
            "title": f"write{len(times):06d}", "start": "2020-01-01", "end": "2099-01-01"})
        times.append(perf_counter())
        first.set()
        stop.wait(0.025)


def snapshot_position(backup):
    coordinates = re.findall(
        r"^-- CHANGE REPLICATION SOURCE TO SOURCE_LOG_FILE='(binlog\.\d{6})',\s*SOURCE_LOG_POS=(\d+);$",
        backup, re.MULTILINE)
    require(len(coordinates) == 1 and int(coordinates[0][1]) >= 4, "Missing or ambiguous snapshot position")
    return coordinates[0][0], int(coordinates[0][1])


def log_range(start, end, sizes):
    for name, pos in (start, end):
        require(re.fullmatch(r"binlog\.\d{6}", name) and 4 <= pos <= sizes.get(name, 0),
                "Missing binary log or invalid position")
    require(start < end, "No forward progress in the binary logs")
    first, last = (int(name.split(".")[1]) for name, _ in (start, end))
    require(last - first < len(sizes), "Binary log sequence is incomplete")
    names = [f"binlog.{i:06d}" for i in range(first, last + 1)]
    require(all(sizes.get(name, 0) > 4 for name in names), "Binary log gap")
    return names


def verify_snapshot(target, database, expected):
    required = set(target.sql(database, "SHOW TABLES").stdout.split())
    recovered = target.client("mysqldump", "--single-transaction", "--skip-comments", "--no-tablespaces",
                              "--hex-blob", "--set-gtid-purged=OFF", "--order-by-primary",
                              "--skip-extended-insert", database).stdout
    require(required == BUSINESS_TABLES and rows_digest(recovered) == expected, "Snapshot row or table mismatch")


def replay(source, target, database, backup, course, committed, jar):
    # The source JVM has stopped. Rotate before copying so every file is closed and immutable.
    require(database == "sms_verify_restore", "Unexpected database")
    start = snapshot_position(backup)
    status = source.sql(database, "SHOW BINARY LOG STATUS").stdout.split()
    end = status[0], int(status[1])
    expected = rows_digest(dump(source, database))
    source.sql(database, "FLUSH BINARY LOGS")
    logs = source.sql(database, "SHOW BINARY LOGS").stdout.splitlines()
    sizes = {row.split()[0]: int(row.split()[1]) for row in logs}
    names = log_range(start, end, sizes)
    require(len(names) >= 2, "Expected at least one log rotation")
    with tempfile.TemporaryDirectory(prefix="folio-logs-") as tmp:
        files = []
        for name in names:
            source.call(["docker", "cp", f"{source.cid}:/var/lib/mysql/{name}", tmp])
            item = Path(tmp) / name
            require(item.is_file() and item.stat().st_size == sizes[name], "Incomplete binary log copy")
            files.append(str(item))
        # Decode all segments in order and feed one client. Never echo the decoded rows on error.
        decoded = target.call([str(target.bin / "mysqlbinlog.exe"), "--no-defaults", "--verify-binlog-checksum",
                               "--skip-gtids", "--database=" + database, f"--start-position={start[1]}",
                               f"--stop-position={end[1]}", *files], check=False)
        require(decoded.returncode == 0 and "BINLOG " in decoded.stdout, "Binary log decoding failed")
        target.sql(database, "SET autocommit=0;\n" + backup + "\nCOMMIT;")
        verify_snapshot(target, database, rows_digest(backup))
        begin = perf_counter()
        result = target.client("mysql", "--binary-mode", "--default-character-set=utf8mb4", database,
                               text=decoded.stdout, check=False)
        require(result.returncode == 0, "Binary log replay failed")
        elapsed = perf_counter() - begin
    verify_snapshot(target, database, expected)
    terms = [f"write{i:06d}" for i in range(committed)]
    for table, col in (("campus_term", "title"), ("campus_log", "details")):
        query = f"SELECT {col} FROM {table} WHERE {col} LIKE 'write%' ORDER BY {col}"
        actual = target.sql(database, query).stdout.splitlines()
        require([row.split()[0] for row in actual] == terms, "Missing or duplicate writes after replay")
    with test_server("--spring.profiles.active=mysql", env=target.app_env(database, demo=True), jar=jar) as clone:
        grades(clone, login(clone, "s2026010101"), 74)
        rows = request(clone, "GET", "campus/history?kind=roster&q=" + course, login(clone, "admin01"))["rows"]
        promoted = next(r for r in rows if r["event_type"] == "PROMOTED")
        require(promoted["student_id"] == "stu_0102" and
                any(r["event_type"] == "LEFT" and r["student_id"] == "stu_0101" and
                    r["request_id"] == promoted["request_id"] for r in rows), "Promotion history mismatch")
        require(target.sql(database, f"SELECT student_id FROM course_member WHERE course_id='{course}';"
                           f"SELECT student_id FROM campus_waitlist WHERE course_id='{course}'").stdout.split()
                == ["stu_0102", "stu_0101"], "Recovered promotion or new ticket mismatch")
    return f"""
## 回放至停写位置

另起空库，先验证同一快照，再从快照坐标开始，按顺序回放 {len(names)} 个文件至停止源端应用后的位点。回放耗时 {elapsed:.3f} 秒，不含文件准备、导入快照、核验与应用启动。

- 共核对 {committed} 次已确认的学期写入及其教务记录，缺失 0 次，重复 0 次。
- 全部 {len(BUSINESS_TABLES)} 张业务表、{expected[0]} 行的摘要与停写后源库一致。摘要为 \x60{expected[1]}\x60。
- 快照后新增的退课、候补转正和重新排队已恢复，同一请求号可以查到两条记录。当前成绩为 74 分，原成绩快照仍为 42 分。

源端日志全部可读且主动停写，此次没有模拟主机断电、异地日志传输延迟或日志永久丢失。
"""


def measure(source, database, base, target, jar):
    teacher, admin, student, course = prepare(base)
    seed_academic(base, admin)
    approve(base, admin, change_grade(source, database, base, teacher, 73))
    grades(base, student, 73)
    times, first, stop = [], threading.Event(), threading.Event()
    dest = "sms_verify_restore"
    identity = "SELECT VERSION(),@@version_compile_os;"
    source_version, source_os = source.sql(database, identity).stdout.strip().split("\t")
    target_version, target_os = target.sql(dest, identity).stdout.strip().split("\t")
    require(source_os.lower().startswith("linux") and target_os.lower().startswith("win"),
            "Expected a Linux source and a Windows destination")
    require(source.sql(database, "SELECT @@server_uuid;").stdout.strip() !=
            target.sql(dest, "SELECT @@server_uuid;").stdout.strip(), "DB identity collision")
    with ThreadPoolExecutor(max_workers=1) as pool:
        job = pool.submit(write_until_stopped, base, admin, stop, first, times)
        try:
            require(first.wait(15), "No live writes")
            start = perf_counter()
            backup = dump(source, database, with_position=True)
            saved = perf_counter()
            during = sum(start < t < saved for t in times)
            require(during > 0, "No successful write during the snapshot")
            snapshot_position(backup)
            manifest = rows_digest(backup)
            approve(base, admin, change_grade(source, database, base, teacher, 74))
            source.sql(database, "FLUSH BINARY LOGS")
            seat = request(base, "GET", "schedule/enroll?q=LIVE-1", student)["courses"][0]
            require(seat["courseId"] == course and seat["joined"], "Original seat missing")
            request(base, "DELETE", "schedule/enroll/" + course + "?expectedRosterVersion=" +
                    seat["rosterVersion"], student)
            fresh = request(base, "GET", "schedule/enroll?q=LIVE-1", student)["courses"][0]
            result = request(base, "POST", "schedule/enroll/" + course + "?expectedRosterVersion=" +
                             fresh["rosterVersion"], student)
            require(result["status"] == "WAITING", "Expected a new ticket after withdrawal")
            restore = perf_counter()
            target.sql(dest, "SET autocommit=0;\n" + backup + "\nCOMMIT;")
            imported = perf_counter()
            verify_snapshot(target, dest, manifest)
            terms = target.sql(dest, "SELECT title FROM campus_term WHERE title LIKE 'write%' ORDER BY title").stdout.split()
            n = len(terms)
            require(n > 0 and terms == [f"write{i:06d}" for i in range(n)], "Gap in restored writes")
            audits = target.sql(dest, "SELECT details FROM campus_log WHERE details LIKE 'write%' ORDER BY details").stdout.splitlines()
            require([row.split()[0] for row in audits] == terms, "Term and audit diverged")
            with test_server("--spring.profiles.active=mysql", env=target.app_env(dest, demo=True), jar=jar) as clone:
                grades(clone, login(clone, "s2026010101"), 73)
                require(target.sql(dest, f"SELECT student_id FROM course_member WHERE course_id='{course}';"
                                   f"SELECT student_id FROM campus_waitlist WHERE course_id='{course}'").stdout.split() ==
                        ["stu_0101", "stu_0102"], "Recovered roster mismatch")
                ready = perf_counter()
        finally:
            stop.set()
            job.result(timeout=30)
    committed = int(source.sql(database, "SELECT COUNT(*) FROM campus_term WHERE title LIKE 'write%'").stdout)
    require(committed == len(times) and n < committed, "Invalid reference stream")
    after = sum(t <= saved for t in times)
    return backup, course, committed, f"""# T18 持续写入与跨系统恢复

源端是 Docker Desktop Linux 虚拟机中的 {IMAGE}（实测 {source_version}，{source_os}），目标为 Windows 原生独立 MySQL（实测 {target_version}，{target_os}）。两端服务器 UUID 不同，使用全新数据目录、独立进程、不同操作系统和回环端口。同一物理机，未模拟整机或磁盘故障。

持续经 HTTP 创建合成学期，和审计记录同事务提交。InnoDB 单事务逻辑备份期间仍有 {during} 次写入成功，源端一直写到恢复实例完成业务回查。第一轮只恢复快照，第二轮在新库回放二进制日志。

| 检查项 | 结果 |
|---|---|
| 备份耗时 | {saved-start:.3f} 秒 |
| 导入耗时 | {imported-restore:.3f} 秒 |
| 开始导入至恢复应用可查询 | {ready-restore:.3f} 秒，含逐行校验和应用启动，不含预置空库 |
| 备份完成时已确认 / 快照包含 | {after} / {n} 次 |
| 源端停写时已确认 / 仅凭该备份会丢失 | {committed} / {committed-n} 次 |
| 最后纳入与最后提交的客户端确认时间差 | {times[-1]-times[n-1]:.3f} 秒 |
| 业务表及数据 | {len(BUSINESS_TABLES)} 张表、{manifest[0]} 行，按行排序后 SHA-256 一致 |
| 脱敏核查 | 所有新学期和审计逐项对应，正式与候补名单一致。原成绩快照 42 分，审批后当前成绩 73 分 |

数据行摘要为 `{manifest[1]}`。时间差仅描述本次写入间隔和恢复过程，不能直接用作学校的容灾承诺。
"""


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--jar", type=Path, required=True)
    parser.add_argument("--mysql-bin", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    jar = args.jar.resolve(strict=True)
    check_jar(jar)
    digest = sha256(jar.read_bytes()).hexdigest()
    with Sandbox(IMAGE, False).open() as source:
        # Preserve the original schema name in row events. Both ends are dedicated, newly created servers.
        database = "sms_verify_restore"
        source.sql("sms_verify", "CREATE DATABASE sms_verify_restore CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;"
                   "GRANT ALL PRIVILEGES ON sms_verify_restore.* TO 'sms_test'@'%';")
        seed(source, database)
        require(source.sql(database, "SELECT @@binlog_format").stdout.strip() == "ROW", "ROW logging required")
        source.sql(database, "FLUSH BINARY LOGS")
        with WindowsRecovery(args.mysql_bin).open() as target:
            with test_server("--spring.profiles.active=mysql", env=source.app_env(database, demo=True), jar=jar) as base:
                backup, course, count, report = measure(source, database, base, target, jar)
        print("Snapshot recovered. Checking rotated binary logs in a second clean instance.", flush=True)
        with WindowsRecovery(args.mysql_bin).open() as fresh:
            report += replay(source, fresh, database, backup, course, count, jar)
    require(sha256(jar.read_bytes()).hexdigest() == digest, "JAR changed during recovery")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(report + f"\n运行时间 {datetime.now(timezone.utc).isoformat(timespec='seconds')}，"
                          f"JAR SHA-256 为 `{digest}`。\n", encoding="utf-8")


if __name__ == "__main__":
    main()
