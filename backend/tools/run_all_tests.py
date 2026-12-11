"""一条命令跑完三层测试，并给出一张汇总表。

用法（在 backend/ 下）：
    python tools/run_all_tests.py
    python tools/run_all_tests.py --skip-e2e      # 不跑浏览器那层

它会按顺序跑：
    1) mvn package：运行 JUnit 并重建 jar；若失败，不复用旧包。
    2) 冒烟、原型 E2E、成绩册 E2E、工作区 UX、课程深化 UX、企业 UI 各用自己的随机回环端口及 H2 内存库。
    3) 检查文档，汇总结果。

退出码：全部通过 0，有任何一层失败 1。可直接挂在 CI 或实验报告的"自测结果"里。
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
from local_test_server import BACKEND, test_server

# IntelliJ 自带的 Maven（本机没配 PATH 时用它）
IDEA_MVN = (r"C:\Program Files\JetBrains\IntelliJ IDEA Community Edition 2025.2"
            r"\plugins\maven\lib\maven3\bin\mvn.cmd")


def find_mvn():
    for cand in (os.environ.get('SMS_MVN'), shutil.which("mvn"), IDEA_MVN):
        if cand and os.path.exists(cand):
            return cand
    return None


def test_environment(source=None):
    """Never pass host Spring connections or JVM property injections to tests."""
    source = os.environ if source is None else source
    blocked = {'JAVA_TOOL_OPTIONS', '_JAVA_OPTIONS', 'JDK_JAVA_OPTIONS',
               'MAVEN_OPTS', 'MAVEN_ARGS'}
    return {key: value for key, value in source.items()
            if not key.upper().startswith(('SPRING_', 'APP_'))
            and key.upper() not in blocked}


def run(cmd, cwd, timeout=900, env=None):
    print("  $", " ".join(cmd) if isinstance(cmd, list) else cmd)
    if env is None:
        env = dict(test_environment(), PYTHONIOENCODING='utf-8')
    return subprocess.run(cmd, cwd=cwd, timeout=timeout,
                          capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-e2e", action="store_true", help="跳过 Playwright 那层")
    ap.add_argument('--static-only', action='store_true', help='仅运行 schema/文档/部署契约检查；不构建、不启动服务')
    args = ap.parse_args()
    if args.static_only:
        return subprocess.run([sys.executable, str(BACKEND / 'tools/check_docs.py')], cwd=BACKEND).returncode

    os.chdir(BACKEND)
    build_dir = BACKEND / 'target/verification'
    jar = build_dir / 'student-management-system-1.0.0.jar'
    results = []          # (层, 是否通过, 摘要)

    isolation = run([sys.executable, '-m', 'pytest', '-q', 'tools/runner_isolation_test.py'], BACKEND)
    isolation_output = isolation.stdout + isolation.stderr
    isolation_ok = isolation.returncode == 0 and '3 passed' in isolation_output and not re.search(r'\d+ skipped', isolation_output)
    results.append(('测试环境隔离', isolation_ok, '3 passed' if isolation_ok else isolation_output[-1800:]))
    if not isolation_ok:
        summarize(results)
        return 1

    # ---------- 1) JUnit ----------
    print("\n===== 1/4 集成测试（JUnit + MockMvc）+ 打包 =====")
    mvn = find_mvn()
    if not mvn:
        results.append(("JUnit", False, "找不到 mvn"))
        print("  ! 找不到 mvn，跳过")
    else:
        # 用 package 而不是 test：后面两层跑的是 jar 里的前端，jar 不重建就会测到旧代码。
        r = run([mvn, '-B', f'-Dsms.build.directory={build_dir}', 'package'], BACKEND)
        out = (r.stdout or "") + (r.stderr or "")
        m = re.search(r"Tests run: (\d+), Failures: (\d+), Errors: (\d+), Skipped: (\d+)$",
                      out, re.MULTILINE)
        if m:
            total, fail, err, skip = map(int, m.groups())
            ok = r.returncode == 0 and total > 0 and fail == 0 and err == 0 and skip == 0
            results.append(("JUnit", ok, f"{total} 个用例 / 失败 {fail} / 错误 {err}"))
            print(f"  {total} 个用例，失败 {fail}，错误 {err}")
        else:
            results.append(("JUnit", False, "未找到用例汇总或构建失败"))
        if not results[-1][1]:
            print(out[-2500:])

    if not results[-1][1] or not jar.is_file():
        print("\n! 没有 jar，后面两层无法跑。先 mvn package")
        summarize(results)
        return 1

    # ---------- 2) 冒烟 + 3) E2E ----------
    layers = [('黑盒冒烟', ['tools/smoke_test.py'], r'通过 \d+ 项，失败 0 项')]
    if not args.skip_e2e:
        layers.extend((name, ['-m', 'pytest', '-q', 'tools/' + file], r'\d+ passed') for name, file in
                      [('原型 E2E', 'e2e_test.py'), ('成绩册 E2E', 'gradebook_e2e_test.py'),
                       ('工作区 UX', 'workspace_ui_test.py'), ('课程深化 UX', 'learning_ui_test.py'),
                       ('企业 UI', 'enterprise_ui_test.py')])
    # Remove all external Spring/config/JVM settings, including separate Flyway credentials.
    isolated_env = test_environment()
    isolated_env.update(SPRING_PROFILES_ACTIVE='h2', SMS_TEST_JAR=str(jar), PYTHONIOENCODING='utf-8')
    for name, cmd, expected in layers:
        try:
            if name == '企业 UI':
                # The enterprise fixture starts its own JVM; do not nest another test_server.
                r = run([sys.executable, *cmd], BACKEND, env=isolated_env)
            else:
                with test_server('--spring.profiles.active=h2', jar=jar, env=isolated_env) as base:
                    r = run([sys.executable, *cmd], BACKEND,
                            env={**isolated_env, 'SMS_BASE_URL': base})
            out = r.stdout + r.stderr
            m = re.search(expected, out)
            ok = r.returncode == 0 and bool(m) and not re.search(r'\d+ skipped', out)
            results.append((name, ok, m[0] if ok else out[-1800:]))
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as failure:
            results.append((name, False, str(failure)[-1800:]))
        print(name, results[-1][2], flush=True)

    # ---------- 4) 文档一致性（不需要服务） ----------
    print("\n===== 4/4 文档一致性（数字是否与代码对得上）=====")
    r = run([sys.executable, os.path.join("tools", "check_docs.py")], BACKEND, timeout=180)
    out = (r.stdout or "") + (r.stderr or "")
    ok = r.returncode == 0
    detail = "全部一致" if ok else out.strip()[-1700:]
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
