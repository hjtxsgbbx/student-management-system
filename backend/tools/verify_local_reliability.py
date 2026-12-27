"""Verify V1–V15 and repeated enrollment on two new Windows MySQL instances."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, nullcontext
from datetime import datetime, timezone
from hashlib import sha256
from http.client import HTTPConnection, HTTPException
import json
from pathlib import Path
import re
from threading import Event
from time import perf_counter
from typing import NamedTuple
from urllib.parse import urlencode, urlsplit

from local_test_server import test_server
from verify_enrollment_load import SEATS, SIZE, seed, verify_history
from verify_live_restore import WindowsRecovery
from verify_mysql import check_jar, check_schema, require
from verify_peak_recovery import roster


DB = "sms_verify_restore"
WORKERS = (1, 8, 24)


class Answer(NamedTuple):
    status: str
    request_id: str | None
    ms: float


def check_server(db):
    identity = db.sql(DB, "SELECT VERSION(),@@version_compile_os,@@port,HEX(@@datadir),@@max_connections")
    version, system, port, data, limit = identity.stdout.strip().split("\t")
    require(int(port) == db.port and Path(bytes.fromhex(data).decode("ascii")).resolve() == db.datadir.resolve(),
            "Unexpected MySQL instance")
    require(re.fullmatch(r"8\.4\.\d+", version) and system == "Win64", "Expected Windows MySQL 8.4")
    require(not db.sql(DB, "SHOW TABLES").stdout.strip(), "Expected a new database")
    return f"{version} {system}", int(limit)


def verify_empty(db):
    check_schema(db, DB)
    history = db.sql(DB, "SELECT version,type,success FROM flyway_schema_history ORDER BY installed_rank")
    require(history.stdout.splitlines() == [f"{i}\tSQL\t1" for i in range(1, 16)], "Invalid migration history")
    for table in ("teacher", "student", "course", "campus_admin", "auth_session"):
        require(db.sql(DB, f"SELECT COUNT(*) FROM {table}").stdout.strip() == "0", "Unexpected seed")


def loopback_port(base):
    port = urlsplit(base).port
    require(port and base == f"http://127.0.0.1:{port}", "Unexpected test server")
    return port


def send(port, method, path, token=None, body=None):
    # No proxy, redirects, cookies or write retries. Correlate server-issued IDs in memory only.
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    data = None if body is None else json.dumps(body).encode()
    with closing(HTTPConnection("127.0.0.1", port, timeout=15)) as client:
        client.request(method, path, data, headers)
        with client.getresponse() as response:
            return response.status, json.loads(response.read()), response.getheader("X-Request-ID")


def login(port, i):
    code, payload, _ = send(port, "POST", "/api/auth/login",
                            body={"loginName": f"s209901{i:04d}", "password": "123456"})
    student = f"bench{i}"
    require(code == 200 and payload["user"]["userId"] == student and payload["token"], "Login failed")
    return student, payload["token"]


def enroll(port, url, token):
    start = perf_counter()
    try:
        code, payload, request_id = send(port, "POST", url, token)
        status = payload.get("status") if isinstance(payload, dict) else None
        if code == 200 and status in ("ENROLLED", "WAITING") and re.fullmatch("[0-9a-f]{32}", request_id or ""):
            return Answer(status, request_id, 1000 * (perf_counter() - start))
    except (OSError, HTTPException, ValueError):
        pass  # Retain failed attempts in both the error count and the latency distribution.
    return Answer("ERROR", None, 1000 * (perf_counter() - start))


def sample_status(db, stop):
    samples = []
    while not stop.is_set():
        rows = db.sql(DB, "SHOW GLOBAL STATUS WHERE Variable_name IN ('Threads_connected','Threads_running')")
        if stop.is_set():
            break
        values = dict(line.split("\t") for line in rows.stdout.splitlines())
        samples.append((int(values["Threads_running"]), int(values["Threads_connected"])))
        stop.wait(0.1)
    return samples


def nearest_rank(ordered, percent):
    return ordered[(percent * len(ordered) + 99) // 100 - 1]


def p95(values):
    return nearest_rank(sorted(values), 95)


def batch_stats(repeat, workers, answers, seconds):
    # Do not preserve input ordering, which follows the synthetic account numbers.
    ordered = sorted(answers, key=lambda answer: (answer.ms, answer.status))
    times = [a.ms for a in ordered]
    statuses = [a.status for a in ordered]
    require(all(s in ("ENROLLED", "WAITING", "ERROR") for s in statuses), "Unexpected status")
    return {
        "round": repeat, "workers": workers, "attempts": len(ordered), "errors": statuses.count("ERROR"),
        "enrolled": statuses.count("ENROLLED"), "waiting": statuses.count("WAITING"),
        "elapsedSeconds": seconds, "requestsPerSecond": len(ordered) / seconds,
        "p50Ms": nearest_rank(times, 50), "p95Ms": nearest_rank(times, 95),
        "p99Ms": nearest_rank(times, 99), "maxMs": times[-1],
        "samples": [{"status": a.status, "latencyMs": a.ms} for a in ordered],
    }


def measure(db, port, course, tokens, workers):
    db.sql(DB, f"""
        INSERT INTO course(course_id,code,name,owner_teacher_id,created_at)
        VALUES ('{course}','{course}','并发选课验收','t_01',CURRENT_TIMESTAMP);
        INSERT INTO campus_offering(course_id,term_id,subject_code,credits,capacity)
        VALUES ('{course}','bench','{course}',2,{SEATS});
    """)
    url = (f"/api/schedule/enroll/{course}?expectedRevision=0&expectedCode={course}"
           "&expectedTeacherId=t_01&expectedRosterVersion=0")
    stop = Event()
    with ThreadPoolExecutor(1) as monitor, ThreadPoolExecutor(workers) as pool:
        start = perf_counter()
        sampling = monitor.submit(sample_status, db, stop)
        try:
            answers = dict(zip(tokens, pool.map(lambda token: enroll(port, url, token), tokens.values()), strict=True))
            elapsed = perf_counter() - start
        finally:
            stop.set()
        # Preserve measured enrollments if the monitor failed. The batch is then rejected below.
        return answers, elapsed, sampling.result() if sampling.exception() is None else []


def verify_roster(db, port, course, tokens, answers):
    members, queue = roster(db, DB, course)
    require(len(members) == SEATS and members == {s for s, a in answers.items() if a.status == "ENROLLED"},
            "Unexpected seat allocation")
    require(len(queue) == SIZE - SEATS and set(queue) == {s for s, a in answers.items() if a.status == "WAITING"},
            "Unexpected queue")
    leaver = min(members)
    endpoint = "/api/schedule/enroll"
    code, catalog, _ = send(port, "GET", endpoint + "?q=" + course, tokens[leaver])
    require(code == 200 and catalog["courses"][0]["courseId"] == course, "Catalog mismatch")
    version = urlencode({"expectedRosterVersion": catalog["courses"][0]["rosterVersion"]})
    code, payload, withdrawal = send(port, "DELETE", f"{endpoint}/{course}?{version}", tokens[leaver])
    require(code == 200 and payload["status"] == "WITHDRAWN", "Withdrawal failed")
    require(roster(db, DB, course) == ((members - {leaver}) | {queue[0]}, queue[1:]), "Broken FIFO promotion")
    verify_history(db, DB, course, members, queue, leaver)
    events = db.sql(DB, f"SELECT student_id,request_id FROM roster_event WHERE course_id='{course}' ORDER BY event_id")
    rows = [line.split("\t") for line in events.stdout.splitlines()]
    require(len(rows) == SIZE + 2 and dict(rows[:-2]) == {s: a.request_id for s, a in answers.items()}
            and rows[-2:] == [[leaver, withdrawal], [queue[0], withdrawal]], "Request ID mismatch")


def benchmark(db, port, repeats, limit, report, record=None):
    with ThreadPoolExecutor(4) as pool:
        tokens = dict(pool.map(lambda i: login(port, i), range(SIZE)))
    require(len(set(tokens.values())) == SIZE, "Expected independent accounts")
    print(f"每档 {repeats} 轮，每轮 {SIZE} 个独立合成账号竞争一门新课的 {SEATS} 个名额。"
          f"数据库连接上限为 {limit}。\n", file=report)
    print("每批时延含所有尝试与失败。P50、P95、P99 按时延升序取第 ⌈百分数 × N / 100⌉ 项，"
          "不插值。表中秒数、吞吐与时延保留一位小数，恰好居中时取偶数。\n", file=report)
    if record is not None:
        print("配套 JSON 按每批时延升序保留逐次状态与原始毫秒数，包含 ERROR。"
              "批次秒数单独计时，不等于并发请求耗时之和。\n", file=report)
    print("| 轮 | 并发上限 | 尝试 | 错误 | 录取 | 候补 | 批次秒数 | 请求/秒 | P50 ms | P95 ms | P99 ms | 最大 ms |"
          " 采样数 | 运行峰值 | 连接峰值 | 名单、FIFO 和审计 |",
          "|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|", sep="\n", file=report)
    total = errors = verified = 0
    for repeat in range(1, repeats + 1):
        for workers in WORKERS:
            course = f"bench{repeat}w{workers}"
            answers, seconds, samples = measure(db, port, course, tokens, workers)
            batch = batch_stats(repeat, workers, answers.values(), seconds)
            batch.update(databaseSamples=len(samples), databaseThreads=samples, rosterVerified=False)
            failed = batch["errors"]
            total += len(answers)
            errors += failed
            if record is not None:
                record["batches"].append(batch)
                record.update(attempts=total, errors=errors)
            active = max((r for r, _ in samples), default="—")
            connected = max((c for _, c in samples), default="—")
            row = (f"| {repeat} | {workers} | {len(answers)} | {failed} | {batch['enrolled']} | "
                   f"{batch['waiting']} | {seconds:.1f} | {batch['requestsPerSecond']:.1f} | "
                   f"{batch['p50Ms']:.1f} | {batch['p95Ms']:.1f} | {batch['p99Ms']:.1f} | {batch['maxMs']:.1f} | "
                   f"{len(samples)} | {active} | {connected} |")
            status = "报名异常，未核对" if samples else "数据库采样失败，未核对"
            try:
                require(samples, "Missing database samples")
                if not failed:
                    status = "核对失败"
                    verify_roster(db, port, course, tokens, answers)
                    status = "通过"
                    batch["rosterVerified"] = True
                    verified += 1
            finally:
                print(row, status, "|", file=report, flush=True)
                print(row, status, "|", flush=True)
    print(f"\n报名错误 {errors}/{total}，完成名单、递补和审计核对 {verified}/{repeats * len(WORKERS)} 门。", file=report)
    require(errors == 0 and total == SIZE * repeats * len(WORKERS), "Enrollment failures")


def run(args, report, record=None):
    jar = args.jar.resolve(strict=True)
    digest = sha256(jar.read_bytes()).hexdigest()
    if record is not None:
        record["jarSha256"] = digest
    check_jar(jar)
    print(f"JAR SHA-256 为 `{digest}`。\n", file=report)
    print("验证独立空库迁移", flush=True)
    with WindowsRecovery(args.mysql_bin).open() as db:
        version, _ = check_server(db)
        with test_server("--spring.profiles.active=prod", "--spring.config.location=classpath:/",
                         env=db.app_env(DB), jar=jar):
            verify_empty(db)
    print(f"MySQL {version}。prod 空库按顺序执行 V1–V15，全部成功。表、索引和约束检查通过。"
          "教师、学生、课程、管理员和登录会话均为 0 行。\n", file=report)
    print("启动第二个独立实例并预登录", flush=True)
    with WindowsRecovery(args.mysql_bin).open() as db:
        current, limit = check_server(db)
        require(current == version, "MySQL version changed")
        seed(db, DB)
        with test_server("--spring.profiles.active=mysql", "--spring.config.location=classpath:/",
                         env=db.app_env(DB, demo=True), jar=jar) as base:
            benchmark(db, loopback_port(base), args.repeats, limit, report, record)
    require(sha256(jar.read_bytes()).hexdigest() == digest, "JAR changed")
    print("\n报名使用另一个临时实例的 mysql 教学配置。各轮共用 JVM 和预登录会话，按表内顺序运行，"
          "受预热和本机负载影响。每人每门课只发一次报名，使用独立回环连接。错误包括通信失败、"
          "非 200、异常状态或无有效请求号。吞吐为整批尝试数除以批次秒数。单次耗时"
          "从发起到读完响应或失败。登录、建课、回查和退课均在计时外。\n",
          "\n按回执核对正式名单及候补。退一名正式成员后，按票号核对首人递补及余队顺序。"
          "逐条核对事件类型、操作者和响应 X-Request-ID，退课与递补共用一次请求号。\n",
          "\n运行和连接峰值取自报名窗口内完成的 MySQL Threads_running 和 Threads_connected 快照。"
          "每次查询后等待 100 ms，含采样连接且有额外开销，可能漏掉短峰。仅反映数据库线程和连接压力，"
          "未测 CPU、磁盘、JVM 连接池等待或公网负载，不能据此推断生产容量。", sep="", file=report)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mysql-bin", type=Path, required=True)
    parser.add_argument("--jar", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True, help="New Markdown report path")
    parser.add_argument("--samples", type=Path, help="New JSON file with anonymous per-attempt timings")
    parser.add_argument("--repeats", type=int, choices=(1, 3), default=3, help="Use 1 for a smoke run")
    args = parser.parse_args(argv)
    for path, suffix in ((args.output, ".md"), (args.samples, ".json")):
        if path is not None and (path.suffix.lower() != suffix or path.exists() or path.is_symlink()):
            parser.error(f"Expected a new {suffix} file")
    if args.samples:
        args.samples.parent.mkdir(parents=True, exist_ok=True)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    sample_file = args.samples.open("x", encoding="utf-8") if args.samples else nullcontext()
    with sample_file as stream, args.output.open("x", encoding="utf-8") as report:
        started = datetime.now(timezone.utc).isoformat(timespec="seconds")
        print("# 本机空库迁移与选课并发复验\n", started, file=report)
        record = None
        if stream is not None:
            record = dict(startedUtc=started, plannedAttempts=args.repeats * len(WORKERS) * SIZE,
                          percentileMethod="nearest rank, ceil(percent * N / 100), all attempts including errors",
                          passed=False, attempts=0, errors=0, batches=[])
        try:
            run(args, report, record)
            if record is not None:
                record["passed"] = True
        except Exception as exc:
            # Child process diagnostics may contain SQL, passwords or entire response bodies.
            message = f"复验失败（{type(exc).__name__}），本次结果不可作为通过证据。"
            print("\n" + message, file=report)
            print(message)
            return 1
        finally:
            if stream is not None:
                json.dump(record, stream, ensure_ascii=False, indent=2, allow_nan=False)
                stream.write("\n")
                stream.flush()
        print("\nPASS。复验前后的 JAR 摘要一致。", file=report)
    print("PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
