"""一条命令跑完三层测试，并给出一张汇总表。

用法（在 backend/ 下）：
    python tools/run_all_tests.py
    python tools/run_all_tests.py --skip-e2e      # 不跑浏览器那层

它会按顺序跑：
    1) mvn package                   —— 73 个 JUnit 用例，同时重建 jar（后面两层跑的是 jar）
    2) 启动 h2 服务 → smoke_test.py  —— 84 项黑盒断言
    3) → e2e_test.py                 —— 9 条前端 E2E（复用刚起的服务）
    4) 关掉服务（h2 内存库，数据自动复位）

退出码：全部通过 0，有任何一层失败 1。可直接挂在 CI 或实验报告的"自测结果"里。
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = "http://127.0.0.1:8080"
JAR = os.path.join(BACKEND, "target", "student-management-system-1.0.0.jar")

# IntelliJ 自带的 Maven（本机没配 PATH 时用它）
IDEA_MVN = (r"C:\Program Files\JetBrains\IntelliJ IDEA Community Edition 2025.2"
            r"\plugins\maven\lib\maven3\bin\mvn.cmd")


def find_mvn():
    for cand in (shutil.which("mvn"), IDEA_MVN):
        if cand and os.path.exists(cand):
            return cand
    return None


def run(cmd, cwd, timeout=900):
    print("  $", " ".join(cmd) if isinstance(cmd, list) else cmd)
    return subprocess.run(cmd, cwd=cwd, timeout=timeout,
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


def port_busy():
    try:
        urllib.request.urlopen(BASE + "/", timeout=2)
        return True
    except urllib.error.HTTPError:
        return True          # 有响应就算在跑
    except Exception:
        return False


def start_server():
    print("[起服务] java -jar ... --spring.profiles.active=h2")
    log = open(os.path.join(BACKEND, "target", "run-all-tests-server.log"), "w", encoding="utf-8")
    proc = subprocess.Popen(["java", "-jar", JAR, "--spring.profiles.active=h2"],
                            cwd=BACKEND, stdout=log, stderr=subprocess.STDOUT)
    for _ in range(60):
        time.sleep(1)
        if port_busy():
            print("  服务就绪")
            return proc
    proc.kill()
    raise RuntimeError("服务 60 秒内没起来，看 target/run-all-tests-server.log")


def stop_server(proc):
    if proc and proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
        print("  服务已停止")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-e2e", action="store_true", help="跳过 Playwright 那层")
    args = ap.parse_args()

    os.chdir(BACKEND)
    results = []          # (层, 是否通过, 摘要)

    # ---------- 1) JUnit ----------
    print("\n===== 1/4 集成测试（JUnit + MockMvc）+ 打包 =====")
    mvn = find_mvn()
    if not mvn:
        results.append(("JUnit", False, "找不到 mvn"))
        print("  ! 找不到 mvn，跳过")
    else:
        # 用 package 而不是 test：后面两层跑的是 jar 里的前端，jar 不重建就会测到旧代码。
        r = run([mvn, "-B", "package"], BACKEND)
        out = (r.stdout or "") + (r.stderr or "")
        m = re.search(r"Tests run: (\d+), Failures: (\d+), Errors: (\d+), Skipped: (\d+)$",
                      out, re.MULTILINE)
        if m:
            total, fail, err, skip = map(int, m.groups())
            ok = fail == 0 and err == 0
            results.append(("JUnit", ok, f"{total} 个用例 / 失败 {fail} / 错误 {err}"))
            print(f"  {total} 个用例，失败 {fail}，错误 {err}")
        else:
            ok = r.returncode == 0
            results.append(("JUnit", ok, "已运行" if ok else "构建失败"))
            print("  解析不到汇总行，按退出码判断:", r.returncode)

    if not os.path.exists(JAR):
        print("\n! 没有 jar，后面两层无法跑。先 mvn package")
        summarize(results)
        return 1

    # ---------- 2) 冒烟 + 3) E2E ----------
    if port_busy():
        print("\n! 8080 已被占用。请先停掉那个服务（本脚本要自己起一个干净的）。")
        results.append(("黑盒冒烟", False, "8080 被占用"))
        if not args.skip_e2e:
            results.append(("前端 E2E", False, "未运行"))
        summarize(results)
        return 1

    proc = None
    try:
        print("\n===== 2/4 黑盒冒烟（真实 HTTP）=====")
        proc = start_server()
        r = run([sys.executable, os.path.join("tools", "smoke_test.py")], BACKEND)
        out = (r.stdout or "") + (r.stderr or "")
        m = re.search(r"通过 (\d+) 项，失败 (\d+) 项", out)
        ok = bool(m) and int(m.group(2)) == 0
        results.append(("黑盒冒烟", ok, f"通过 {m.group(1)} / 失败 {m.group(2)}" if m else "解析失败"))
        print("  " + (f"通过 {m.group(1)}，失败 {m.group(2)}" if m else "解析不到汇总"))

        if args.skip_e2e:
            results.append(("前端 E2E", True, "已跳过"))
        else:
            print("\n===== 3/4 前端 E2E（Playwright）=====")
            # 冒烟会写数据（确认成绩单等），E2E 也假设干净数据 → 重启一次
            stop_server(proc)
            proc = start_server()
            r = run([sys.executable, "-m", "pytest", os.path.join("tools", "e2e_test.py"), "-q"],
                    BACKEND, timeout=600)
            out = (r.stdout or "") + (r.stderr or "")
            m = re.search(r"(\d+) passed", out)
            bad = re.search(r"(\d+) (failed|error)", out)
            ok = r.returncode == 0
            summary = (f"{m.group(1)} 条通过" if m else "已运行")
            if bad:
                summary += f"，{bad.group(1)} 条失败"
            results.append(("前端 E2E", ok, summary))
            print("  " + summary)
    finally:
        stop_server(proc)

    # ---------- 4) 文档一致性（不需要服务） ----------
    print("\n===== 4/4 文档一致性（数字是否与代码对得上）=====")
    r = run([sys.executable, os.path.join("tools", "check_docs.py")], BACKEND, timeout=180)
    out = (r.stdout or "") + (r.stderr or "")
    ok = r.returncode == 0
    detail = "全部一致" if ok else "有漂移，运行 python tools/check_docs.py 看详情"
    results.append(("文档一致性", ok, detail))
    print("  " + detail)

    return summarize(results)


def summarize(results):
    print("\n" + "=" * 52)
    print("  测试汇总")
    print("=" * 52)
    for name, ok, detail in results:
        # 不用 ljust：中文是双宽字符，对齐会歪
        print(f"  [{'OK' if ok else 'FAIL'}]  {name}：{detail}")
    all_ok = all(ok for _, ok, _ in results)
    print("=" * 52)
    print("  " + ("全部通过" if all_ok else "有失败，见上方"))
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
