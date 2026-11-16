"""在真 MySQL 上跑一遍验证（一条命令，自动收尾）。

为什么需要它：
    本项目日常测试都跑在 H2 上，但交付环境是 MySQL，而**两者的隔离级别不同**
    （H2 = READ COMMITTED，MySQL = REPEATABLE READ），并发写唯一键的路径在 H2 上
    永远测不出问题。这个脚本用 Docker 起一个临时 MySQL，把四层验证跑一遍。

用法（在 backend/ 下）：
    python tools/verify_mysql.py
    python tools/verify_mysql.py --keep      # 保留容器，便于手动检查

安全性说明：
    * 只用**固定名字** sms-verify-mysql 与**端口 3307**，不会碰你已有的 MySQL 容器；
    * 结束时删除的也只是这一个容器；
    * 数据库是临时的，跑完即弃（不影响任何现有数据）。

前置：Docker Desktop 在运行，且本地已有 mysql:8.x 镜像（没有会自动拉取）。
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONTAINER = "sms-verify-mysql"
PORT = 3307
DB = "sms_verify"
ROOT_PWD = "verify123"
JAR = os.path.join(BACKEND, "target", "student-management-system-1.0.0.jar")
BASE = "http://127.0.0.1:8080"
JDBC = (f"jdbc:mysql://127.0.0.1:{PORT}/{DB}?useUnicode=true&characterEncoding=utf8"
        "&serverTimezone=Asia/Shanghai&useSSL=false&allowPublicKeyRetrieval=true")

RESULTS = []


def run(cmd, shell=False, timeout=600, stdin_file=None):
    return subprocess.run(cmd, shell=shell, cwd=BACKEND, timeout=timeout,
                          capture_output=True, text=True, encoding="utf-8",
                          errors="replace", stdin=stdin_file)


def step(name, ok, detail=""):
    RESULTS.append((name, ok, detail))
    print(f"  [{'OK' if ok else 'FAIL'}] {name}  {detail}")


def docker_ok():
    if not shutil.which("docker"):
        return False
    r = run(["docker", "version", "--format", "{{.Server.Version}}"], timeout=60)
    return r.returncode == 0


def start_container():
    run(["docker", "rm", "-f", CONTAINER], timeout=120)
    r = run(["docker", "run", "-d", "--name", CONTAINER,
             "-e", f"MYSQL_ROOT_PASSWORD={ROOT_PWD}",
             "-e", f"MYSQL_DATABASE={DB}",
             "-p", f"{PORT}:3306",
             "mysql:8.4.11",
             "--character-set-server=utf8mb4",
             "--collation-server=utf8mb4_0900_ai_ci"], timeout=900)
    if r.returncode != 0:
        step("启动 MySQL 容器", False, (r.stderr or "")[:160])
        return False
    for _ in range(60):
        time.sleep(2)
        ping = run(["docker", "exec", CONTAINER, "mysqladmin", "ping",
                    "-uroot", f"-p{ROOT_PWD}", "--silent"], timeout=60)
        if ping.returncode == 0:
            time.sleep(6)          # 初始化后会有一次重启，多等一会
            step("启动 MySQL 容器", True, f"端口 {PORT}，库 {DB}")
            return True
    step("启动 MySQL 容器", False, "60 秒内没起来")
    return False


def load_sql():
    # 关键：--default-character-set=utf8mb4，否则中文会被二次编码成乱码
    for f in ("01-schema.sql", "02-data.sql", "03-indexes-mysql.sql"):
        path = os.path.join(BACKEND, "sql", f)
        with open(path, "rb") as fh:
            r = run(["docker", "exec", "-i", CONTAINER, "mysql", "-uroot", f"-p{ROOT_PWD}",
                     "--default-character-set=utf8mb4", DB], stdin_file=fh)
        if r.returncode != 0:
            step(f"导入 {f}", False, (r.stderr or "")[:160])
            return False
    r = run(["docker", "exec", CONTAINER, "mysql", "-uroot", f"-p{ROOT_PWD}",
             "--default-character-set=utf8mb4", DB, "-e",
             "SELECT COUNT(*) FROM student; SELECT name FROM teacher WHERE teacher_id='t_01';"])
    ok = "33" in r.stdout and "李明" in r.stdout          # 顺便验中文没乱码
    step("导入 schema + 种子数据", ok, "33 名学生；中文未乱码" if ok else r.stdout[:160])
    return ok


def reset_db():
    run(["docker", "exec", CONTAINER, "mysql", "-uroot", f"-p{ROOT_PWD}", "-e",
         f"DROP DATABASE {DB}; CREATE DATABASE {DB} CHARACTER SET utf8mb4 "
         "COLLATE utf8mb4_0900_ai_ci;"], timeout=120)
    return load_sql()


def start_app():
    log = open(os.path.join(BACKEND, "target", "verify-mysql-app.log"), "w", encoding="utf-8")
    proc = subprocess.Popen(["java", "-jar", JAR,
                             f"--spring.datasource.url={JDBC}",
                             "--spring.datasource.username=root",
                             f"--spring.datasource.password={ROOT_PWD}"],
                            cwd=BACKEND, stdout=log, stderr=subprocess.STDOUT)
    for _ in range(60):
        time.sleep(1)
        try:
            urllib.request.urlopen(BASE + "/", timeout=2)
            step("应用连接 MySQL 启动", True, "JDBC → 3307")
            return proc
        except urllib.error.HTTPError:
            step("应用连接 MySQL 启动", True, "JDBC → 3307")
            return proc
        except Exception:
            continue
    proc.kill()
    step("应用连接 MySQL 启动", False, "60 秒内没起来，见 target/verify-mysql-app.log")
    return None


def run_layer(label, cmd, pattern_ok, timeout=600):
    r = run(cmd, timeout=timeout)
    out = (r.stdout or "") + (r.stderr or "")
    m = re.search(pattern_ok, out)
    ok = r.returncode == 0 and (m is not None or "全部" in out)
    step(label, ok, (m.group(0) if m else out.strip().splitlines()[-1][:80] if out.strip() else ""))
    return ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", action="store_true", help="保留容器便于检查")
    args = ap.parse_args()

    if not os.path.exists(JAR):
        print("没有 jar，先 mvn package -DskipTests")
        return 1
    if not docker_ok():
        print("Docker 不可用。手工验证步骤见 README §9.5。")
        return 1

    print("=== 在真 MySQL 上验证（临时容器，用后即删）===")
    proc = None
    try:
        if not start_container() or not load_sql():
            return 1

        proc = start_app()
        if proc is None:
            return 1

        print("\n--- 并发探针（需要干净的草稿态）---")
        for t in ("save", "confirm", "bulk", "create"):
            run_layer(f"探针 {t}",
                      [sys.executable, os.path.join("tools", "concurrency_probe.py"),
                       "--target", t, "-n", "8"],
                      r"✔ 通过")

        print("\n--- 黑盒冒烟（重置数据后）---")
        reset_db()
        run_layer("黑盒冒烟",
                  [sys.executable, os.path.join("tools", "smoke_test.py")],
                  r"通过 (\d+) 项，失败 0 项")

        print("\n--- 前端 E2E（重置数据后）---")
        reset_db()
        env = dict(os.environ, SMS_BASE_URL=BASE)
        r = subprocess.run([sys.executable, "-m", "pytest",
                            os.path.join("tools", "e2e_test.py"), "-q"],
                           cwd=BACKEND, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=900, env=env)
        out = (r.stdout or "") + (r.stderr or "")
        m = re.search(r"(\d+) passed", out)
        step("前端 E2E", r.returncode == 0 and m is not None,
             m.group(0) if m else out.strip().splitlines()[-1][:80] if out.strip() else "")
    finally:
        if proc and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=20)
            except subprocess.TimeoutExpired:
                proc.kill()
        if not args.keep:
            run(["docker", "rm", "-f", CONTAINER], timeout=120)
            print("\n临时容器已删除")
        else:
            print(f"\n容器保留：{CONTAINER}（端口 {PORT}），用完记得 docker rm -f {CONTAINER}")

    print("\n" + "=" * 46)
    for name, ok, detail in RESULTS:
        print(f"  [{'OK' if ok else 'FAIL'}]  {name}：{detail}")
    all_ok = all(ok for _, ok, _ in RESULTS)
    print("=" * 46)
    print("  " + ("MySQL 上全部通过" if all_ok else "有失败，见上方"))
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
