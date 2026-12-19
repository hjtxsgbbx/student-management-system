"""T19. Kill and fail back private MySQL and Nginx containers, keeping one HTTP endpoint."""
import argparse
from contextlib import ExitStack, contextmanager
from datetime import datetime, timezone
from hashlib import sha256
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import re
import secrets
from time import perf_counter, sleep
from uuid import uuid4

from verify_enrollment_load import seed
from verify_live_restore import change_grade, grades, prepare
from verify_mysql import IMAGE, Sandbox, api, check_jar, require, run
from verify_peak_recovery import approve, dump, login, request, roster, rows_digest, seed_academic


NGINX = "mirror.gcr.io/library/nginx@sha256:65645c7bb6a0661892a8b03b89d0743208a18dd2f3f17a54ef4b76fb8e2f2a10"
JRE = "eclipse-temurin:17-jre-jammy"
DB = "sms_verify"


def docker(*args, **kwargs):
    return run(["docker", *args], timeout=90, **kwargs).stdout.strip()


def resource_id(value):
    require(re.fullmatch("[0-9a-f]{64}", value), "Docker did not return a new resource ID")
    return value


@contextmanager
def lab():
    # No host binds, Compose overrides or shared networks. Remove by returned ID only.
    endpoint = docker("context", "inspect", "--format", "{{.Endpoints.docker.Host}}")
    require((os.getenv("DOCKER_HOST") or endpoint).startswith(("npipe://", "unix://")),
            "Use a local Docker engine")
    network = resource_id(docker("network", "create", "sms-t19-" + uuid4().hex))
    with ExitStack() as stack:
        stack.callback(docker, "network", "rm", network)

        def create(alias, *args, env=None):
            cid = resource_id(docker("create", "--pull=never", "--network", network,
                                     "--network-alias", alias, *args, env=env))
            stack.callback(docker, "rm", "-fv", cid)
            return cid

        yield create


class Node(Sandbox):
    def __init__(self, create, number, password):
        super().__init__(IMAGE, False)
        self.host = f"mysql{number}"
        self.password = self.docker_env["MYSQL_PASSWORD"] = password
        self.cid = create(self.host, "-e", "MYSQL_ROOT_PASSWORD", "-e", "MYSQL_DATABASE",
                          "-e", "MYSQL_USER", "-e", "MYSQL_PASSWORD", IMAGE,
                          f"--server-id={number}", "--gtid-mode=ON", "--enforce-gtid-consistency=ON",
                          "--skip-replica-start", "--innodb-buffer-pool-size=64M", env=self.docker_env)
        docker("start", self.cid)

    def query(self, sql):
        return self.sql(DB, sql).stdout.strip()

    def setup(self, repl):
        self.wait()
        # Only the empty disposable instances' Docker bootstrap transactions are discarded.
        result = self.sql(DB, f"""
            SET SESSION sql_log_bin=0;
            CREATE USER 'drill'@'%' IDENTIFIED BY '{repl}' REQUIRE SSL;
            GRANT REPLICATION SLAVE ON *.* TO 'drill'@'%';
            RESET BINARY LOGS AND GTIDS;
            SET PERSIST_ONLY super_read_only=ON;
            SET GLOBAL super_read_only=ON;
        """, check=False)
        require(result.returncode == 0, "Could not configure disposable MySQL")
        self.check_fence()

    def check_fence(self):
        require(self.query("SELECT @@read_only,@@super_read_only") == "1\t1", "Read-only fence absent")
        denied = self.sql(DB, "CREATE TABLE fence_probe (id INT)", check=False)
        require(denied.returncode != 0 and "ERROR 1290" in denied.stderr, "Fenced node accepted a write")

    def position(self):
        return self.query("SELECT REPLACE(@@GLOBAL.gtid_executed,CHAR(10),'')")

    def catch_up(self, source):
        position = source.position()
        require(position and self.query(f"SELECT WAIT_FOR_EXECUTED_GTID_SET('{position}',30)") == "0"
                and self.position() == position, "Replication behind or divergent")
        return position

    def follow(self, source, repl):
        self.check_fence()
        require(source.query(f"SELECT GTID_SUBSET('{self.position()}',@@GLOBAL.gtid_executed)") == "1",
                "Former writer has unreplicated transactions")
        result = self.sql(DB, f"""
            CHANGE REPLICATION SOURCE TO SOURCE_HOST='{source.host}', SOURCE_USER='drill',
              SOURCE_PASSWORD='{repl}', SOURCE_SSL=1, SOURCE_AUTO_POSITION=1, SOURCE_CONNECT_RETRY=1;
            START REPLICA;
        """, check=False)
        require(result.returncode == 0, "Cannot start replication")
        self.catch_up(source)

    def promote(self, position=None):
        if position:
            self.query("STOP REPLICA; RESET REPLICA ALL;")
            require(self.position() == position, "Promotion refused: inconsistent GTID set")
        self.query("SET GLOBAL super_read_only=OFF; SET GLOBAL read_only=OFF")
        require(self.query("SELECT @@read_only,@@super_read_only") == "0\t0", "Promotion failed")


def configuration(body):
    return "worker_processes 1; events {} http { access_log off; " + body + " }"


def nginx(create, alias, config, *, publish=False):
    ports = ["-p", "127.0.0.1::8080"] if publish else []
    cid = create(alias, *ports, "--entrypoint", "sh", NGINX, "-c",
                 'printf "%s" "$1" > /tmp/site.conf && exec nginx -c /tmp/site.conf -g "daemon off;"',
                 "sh", config)
    docker("start", cid)
    return cid


def db_route(node):
    return ("worker_processes 1; events {} stream { server { listen 3306; proxy_connect_timeout 1s; "
            "proxy_pass " + node.host + ":3306; } }")


def reload_proxy(cid, config):
    docker("exec", "-i", cid, "sh", "-c",
           "cat >/tmp/site.conf && nginx -t -c /tmp/site.conf && nginx -c /tmp/site.conf -s reload",
           text=config)


def start_web(create, jar, db):
    router = nginx(create, "writer", db_route(db))
    env = dict(os.environ, SPRING_DATASOURCE_PASSWORD=db.password,
               SPRING_DATASOURCE_URL=f"jdbc:mysql://writer:3306/{DB}?serverTimezone=UTC&sslMode=REQUIRED")
    app = create("app", "--user", "10001:10001", "-e", "SPRING_DATASOURCE_PASSWORD",
                 "-e", "SPRING_DATASOURCE_URL", JRE, "java", "-Xmx512m", "-jar", "/tmp/app.jar",
                 "--spring.profiles.active=mysql", "--spring.datasource.username=sms_test",
                 "--spring.datasource.hikari.connection-timeout=1200", "--app.auth.demo-mode=true", env=env)
    docker("cp", str(jar), app + ":/tmp/app.jar")
    docker("start", app)
    gateways = [nginx(create, name, configuration(
        "server { listen 8080; location / { proxy_pass http://app:8080; proxy_set_header Host $http_host; "
        "proxy_next_upstream off; add_header X-Drill-Gateway " + name + " always; } }"))
        for name in ("ga", "gb")]
    config = configuration("""
        upstream gateways { server ga:8080 max_fails=1 fail_timeout=30s; server gb:8080 backup; }
        server { listen 8080; location / {
            proxy_pass http://gateways;
            proxy_set_header Host $http_host;
            proxy_connect_timeout 1s;
            proxy_next_upstream error timeout;
            proxy_next_upstream_tries 2;
        } }
    """)
    entry = nginx(create, "entry", config, publish=True)
    address = docker("port", entry, "8080/tcp")
    require(re.fullmatch(r"127\.0\.0\.1:\d+", address), "Expected a private HTTP endpoint")
    base = "http://" + address
    for _ in range(120):
        try:
            if api(base, "GET", "/api/auth/options")[0] == 200:
                return base, router, gateways[0], entry, config
        except OSError:
            pass
        sleep(0.5)
    raise TimeoutError("Application not ready")


def probe(base, student):
    conn = HTTPConnection(base.removeprefix("http://"), timeout=4)
    try:
        conn.request("GET", "/api/me", headers={"Authorization": "Bearer " + student})
        response = conn.getresponse()
        if response.status != 200:
            require(response.status >= 500, "Lost session during failover")
            return None
        require(json.load(response)["userId"] == "stu_0101", "Session identity changed")
        return response.getheader("X-Drill-Gateway")
    except OSError:
        return None
    finally:
        conn.close()


def recovered(base, student, gateway, start, failed=0):
    while perf_counter() - start < 45:
        result = probe(base, student)
        if result == gateway:
            return perf_counter() - start, failed
        failed += result is None
        sleep(0.1)
    raise TimeoutError("No valid session from expected gateway")


def kill(cid):
    docker("kill", cid)
    require(docker("inspect", "-f", "{{.State.Status}}", cid) == "exited", "Failed to fence container")


def switch_db(source, target, router, base, student):
    require(probe(base, student) == "ga", "Primary gateway unavailable")
    position = target.catch_up(source)
    target.check_fence()
    start = perf_counter()
    kill(source.cid)
    require(probe(base, student) is None, "Session probe did not observe the outage")
    target.promote(position)
    reload_proxy(router, db_route(target))
    return recovered(base, student, "ga", start, failed=1)


def business(base, writer, users, course, pending, score, version, revoked):
    _, admin, first, second = users
    for token, role in zip(users, ("TEACHER", "ADMIN", "STUDENT", "STUDENT")):
        require(request(base, "GET", "me", token)["role"] == role, "Wrong session")
    require(api(base, "GET", "/api/me", token=revoked)[0] == 401, "Revoked session restored")
    before = ({"stu_0101"}, ["stu_0102"])
    after = ({"stu_0102"}, ["stu_0101"])
    require(roster(writer, DB, course) == before, "Pre-switch roster mismatch")
    endpoint = "schedule/enroll/" + course
    def withdraw(token):
        rows = request(base, "GET", "schedule/enroll?q=LIVE-1", token)["courses"]
        row = next(r for r in rows if r["courseId"] == course)
        require(row["joined"], "Current seat missing after switch")
        url = endpoint + "?expectedRosterVersion=" + row["rosterVersion"]
        require(request(base, "DELETE", url, token)["status"] == "WITHDRAWN", "Withdrawal failed")

    withdraw(first)
    require(request(base, "POST", endpoint, first)["status"] == "WAITING", "Rejoin failed")
    require(roster(writer, DB, course) == after, "Waitlist promotion failed")
    approve(base, admin, pending)
    grades(base, first, score)
    proof = writer.query(f"""
        SELECT version FROM scoresheet WHERE scoresheet_id='sh_03a';
        SELECT COUNT(*) FROM grade_audit_event WHERE request_id='{pending}';
        SELECT status FROM result_change WHERE change_id='{pending}';
    """)
    require(proof.split() == [str(version), "1", "APPROVED"], "Approval inconsistency")
    withdraw(second)
    require(request(base, "POST", endpoint, second)["status"] == "WAITING", "Rejoin failed")
    require(roster(writer, DB, course) == before, "Restoring roster failed")
    changes = request(base, "GET", "campus/history?kind=roster&q=" + course, admin)["rows"]
    require(any(r["course_id"] == course and r["event_type"] == "PROMOTED" for r in changes),
            "Promotion not found in history after switch")


def measure(create, jar):
    password, repl = secrets.token_hex(16), secrets.token_hex(16)
    a, b = [Node(create, n, password) for n in (1, 2)]
    for db in (a, b):
        db.setup(repl)
    a.promote()
    seed(a, DB)
    b.follow(a, repl)
    print("GTID replica ready", flush=True)
    base, router, ga, entry, config = start_web(create, jar, a)
    teacher, admin, student, course = prepare(base)
    seed_academic(base, admin)
    users = teacher, admin, student, login(base, "s2026010102")
    revoked = login(base, "s2026010103")
    request(base, "POST", "auth/logout", revoked)
    version = int(a.query("SELECT version FROM scoresheet WHERE scoresheet_id='sh_03a'"))
    rows = []
    for step, (action, score) in enumerate([
            ("主库 A 中断，B 提升", 73), ("数据库回切 A", 74),
            ("主网关 ga 中断，gb 接管", 75), ("网关回切 ga", 76)]):
        writer, standby = (b, a) if step == 1 else (a, b)
        pending = change_grade(writer, DB, base, teacher, score)
        if step < 2:
            elapsed, failed = switch_db(writer, standby, router, base, student)
            writer, standby = standby, writer
        else:
            start = perf_counter()
            if step == 2:
                kill(ga)
                gateway = "gb"
            else:
                docker("start", ga)
                reload_proxy(entry, config)
                gateway = "ga"
            elapsed, failed = recovered(base, student, gateway, start)
        print(f"Switch {step+1}: {elapsed:.3f}s, {failed} failed probes", flush=True)
        business(base, writer, users, course, pending, score, version + step + 1, revoked)
        if step < 2:
            docker("start", standby.cid)
            standby.wait()
            standby.follow(writer, repl)
        standby.catch_up(writer)
        require(rows_digest(dump(writer, DB)) == rows_digest(dump(standby, DB)), "Replica rows diverged")
        rows.append(f"| {action} | {elapsed:.3f} | {failed} | {score} | 通过 |")
    return "\n".join(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jar", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    jar = args.jar.resolve(strict=True)
    check_jar(jar)
    digest = sha256(jar.read_bytes()).hexdigest()
    with lab() as create:
        rows = measure(create, jar)
    require(sha256(jar.read_bytes()).hexdigest() == digest, "JAR changed during failover")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(report(rows, digest), encoding="utf-8")


def report(rows, digest, timestamp=None):
    timestamp = timestamp or datetime.now(timezone.utc).isoformat(timespec="seconds")
    return f"""# T19 数据库与网关故障切换

运行时间 {timestamp}。JAR SHA-256 为 `{digest}`。

## 隔离范围

在同一台电脑的 Docker Desktop Linux 环境中创建独立网络和全新数据卷，只有 HTTP 入口映射至随机回环端口。固定入口在两台 Nginx 1.27.5 网关 ga、gb 之间选择上游。单个 Java 17 进程经独立 TCP 代理访问两台 {IMAGE} 中的可写节点。每次只停一个数据库或网关进程。全程使用同一应用进程和合成教学数据，连接池获取连接的超时设为 1.2 秒。

| 事件 | 至原会话在目标节点成功返回（秒） | 失败探测次数 | 审批后成绩 | 主从数据一致 |
|---|---:|---:|---:|---|
{rows}

计时从发出容器强制停止命令开始，网关回切从发出启动命令开始，至原学生凭据请求 `GET /api/me` 首次返回正确身份及目标网关标识为止。数据库切换包含确认停机、一次主动失败探测、提升、改路由和连接池重连。秒数是本次操作到恢复的观测上界。网关探测若无失败，表示当次请求由备用路径成功处理，无法据此保证零中断。

## 一致性核对

- 每次切换前由教师提交改分申请。切换后用原管理员会话预览并审批，核验申请已批准、成绩单版本逐次加一、每个申请对应一条审计。学生查询到表中成绩，原成绩快照始终为 42 分。
- 每轮核对原教师、管理员、两名学生的会话，已注销的另一名学生仍收到 HTTP 401。对一人容量的课程核对正式和候补名单，让两人依次退课再重新加入，确认递补后两人位置交换，再恢复原顺序，并回查选课记录。
- 备用库开启 `super_read_only`，实际尝试建表被 MySQL 以 1290 拒绝。两次提升都在旧主库退出后进行。旧主库恢复时按持久化设置保持只读，确认无独有事务后才可反向复制。每轮等待 GTID 集合一致，再比较两端业务库逐行导出的 SHA-256。

## 回切和复现

1. 数据库正常时确认两端 GTID 已同步。本轮在暂停业务写入后强制停止 A，核对 A 已退出、B 无落后或额外事务，再停止 B 的复制、开放 B 写入、重载 TCP 路由。无法隔离旧主库或事务集合不符时中止提升。
2. B 完成选课和审批后，只读启动 A，从 B 按 GTID 自动定位追平并核对业务数据。回切时同样停写，强制停止 B 并确认退出，提升 A、恢复代理路由。再只读启动 B，恢复 A 向 B 复制。强制停止仅用于本次隔离故障注入。
3. 保持数据库 A 不变，强制停止 ga，让固定入口在连接失败时转交 gb。核实原会话和业务后启动 ga，校验并重载入口配置，确认响应标识回到 ga。若写请求结果不明，先查名单、审批状态和审计，避免重复提交。
4. 在仓库根目录执行下列命令。需预先在本机准备 `{IMAGE}`、`{JRE}` 和 `{NGINX}`，并提供与当前工作区资源一致的已构建 JAR。

```powershell
python backend/tools/verify_failover.py --jar $jar --output backend/target/failover.md
```

本次验证了同机独立进程切换和回切。故障注入前已等复制追平，未覆盖复制滞后时的在途写入、跨机断网或整机故障。数据库提升由脚本控制，固定入口、TCP 路由和 JVM 本身仍是单点。该演练没有改变部署样例，也未测量生产环境的恢复目标。
"""


if __name__ == "__main__":
    main()
