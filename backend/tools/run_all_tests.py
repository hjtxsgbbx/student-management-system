"""一条命令跑完三层测试，并给出一张汇总表。

用法（在 backend/ 下）：
    python tools/run_all_tests.py
    python tools/run_all_tests.py --skip-e2e      # 不跑浏览器那层

它会按顺序跑：
    1) mvn package：运行 JUnit 并重建 jar；若失败，不复用旧包。
    2) 冒烟、原型 E2E、成绩册 E2E、工作区 UX、课程深化 UX、企业 UI、目录与网络交互各用自己的随机回环端口及 H2 内存库。
    3) 检查文档，汇总结果。

退出码：全部通过 0，有任何一层失败 1。可直接挂在 CI 或实验报告的"自测结果"里。
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import os
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from local_test_server import BACKEND, TEST_JVM_OPTIONS, test_server, assert_runtime_fixture_free
from page_evidence import package_digest, write_evidence

# IntelliJ 自带的 Maven（本机没配 PATH 时用它）
IDEA_MVN = (r"C:\Program Files\JetBrains\IntelliJ IDEA Community Edition 2025.2"
            r"\plugins\maven\lib\maven3\bin\mvn.cmd")


def find_mvn():
    for cand in (os.environ.get('SMS_MVN'), shutil.which("mvn"), IDEA_MVN):
        if cand and os.path.exists(cand):
            return cand
    return None


REQUIRED_PYTEST_CASES = {
    'directory_ui_test': {'test_live_built_directory_hooks_with_preview_only'},
    'directory_flow_test': {
        'test_import_preview_create_credentials_and_transfer',
        'test_invalid_import_never_posts_commit_and_preserves_source',
        'test_mobile_directory_actions_and_transfer_dialog_fit',
    },
}


def clean_pytest_environment(source):
    """Disable host test selection and third-party plugin injection."""
    env = {key: value for key, value in source.items()
           if not key.upper().startswith('PYTEST_') and key.upper() not in ('PYTHONPATH', 'PYTHONOPTIMIZE')}
    env['PYTEST_DISABLE_PLUGIN_AUTOLOAD'] = '1'
    return env


def run_pytest(*suites, env=None, timeout=900, passed_cases=None, archive=None):
    """Require complete execution and recorded passes for mandatory live cases."""
    if archive is not None and archive.exists():
        raise FileExistsError(archive)
    env = clean_pytest_environment(test_environment() if env is None else env)
    # Nested self-tests live outside the checkout. Without an explicit root
    # pytest can walk the shared OS temp directory as browsers remove profiles.
    parents = [(BACKEND / suite).resolve().parent for suite in suites]
    root = BACKEND if all(p.is_relative_to(BACKEND) for p in parents) else Path(os.path.commonpath(parents))
    with tempfile.TemporaryDirectory(prefix='sms-pytest-') as directory:
        report = Path(directory) / 'results.xml'
        scratch = Path(directory) / 'work'
        env['PYTHONIOENCODING'] = 'utf-8'
        result = run([sys.executable, str(BACKEND / 'tools/pytest_entry.py'), '-q', '-o', 'addopts=',
                      '-p', 'no:cacheprovider', f'--rootdir={root}', f'--confcutdir={root}',
                      f'--junitxml={report}', f'--basetemp={scratch}',
                      *map(str, suites)], BACKEND, timeout=timeout, env=env)
        if archive is not None and report.is_file():
            with archive.open('xb') as saved:
                saved.write(report.read_bytes())
        if result.returncode:
            return result
        output = result.stdout + result.stderr
        problems = []
        if re.search(r'\b[1-9]\d* (?:skipped|deselected|xfailed|xpassed)\b', output):
            problems.append('pytest skipped or deselected acceptance cases')
        try:
            cases = ET.parse(report).findall('.//testcase')
        except (OSError, ET.ParseError):
            cases = []
        if not cases or any(case.find(tag) is not None for case in cases
                            for tag in ('skipped', 'failure', 'error')):
            problems.append('pytest execution report is missing or incomplete')
        for suite in suites:
            name = Path(str(suite).split("::", 1)[0]).stem
            passed = {case.get('name') for case in cases
                      if case.get('classname', '').split('.')[-1] == name
                      and not any(case.find(tag) is not None
                                  for tag in ('skipped', 'failure', 'error'))}
            if not passed:
                problems.append(f"No passing test cases recorded for {name}")
            missing = REQUIRED_PYTEST_CASES.get(name, set()) - passed
            if missing:
                problems.append('Required live cases did not pass: ' + ', '.join(sorted(missing)))
        if problems:
            return subprocess.CompletedProcess(result.args, 1, result.stdout,
                                               result.stderr + '\n' + '\n'.join(problems))
        if passed_cases is not None:
            passed_cases.update(case.get('classname', '').split('.')[-1] + '::' + case.get('name', '')
                                for case in cases)
        return result


def test_environment(source=None):
    """Never pass host Spring connections or JVM property injections to tests."""
    source = os.environ if source is None else source
    blocked = {'JAVA_TOOL_OPTIONS', '_JAVA_OPTIONS', 'JDK_JAVA_OPTIONS',
               'MAVEN_OPTS', 'MAVEN_ARGS'}
    return clean_pytest_environment(
        {key: value for key, value in source.items()
         if not key.upper().startswith(('SPRING_', 'APP_'))
         and key.upper() not in blocked})


def run(cmd, cwd, timeout=900, env=None):
    print("  $", " ".join(cmd) if isinstance(cmd, list) else cmd)
    if env is None:
        env = dict(test_environment(), PYTHONIOENCODING='utf-8')
    return subprocess.run(cmd, cwd=cwd, timeout=timeout,
                          capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--workers', type=int, choices=range(1, 5), default=1,
                    help='并行运行的隔离套件数，默认 1。每个套件独立启动 JVM 和数据库')
    ap.add_argument("--skip-e2e", action="store_true", help="跳过 Playwright 那层")
    ap.add_argument('--static-only', action='store_true', help='仅运行 schema/文档/部署契约检查；不构建、不启动服务')
    ap.add_argument('--build-dir', type=Path, default=BACKEND / 'target/verification',
                    help='验收构建目录；预览占用旧包时指定独立目录')
    args = ap.parse_args()
    if args.static_only:
        return subprocess.run([sys.executable, '-X', 'utf8', str(BACKEND / 'tools/check_docs.py')],
                              cwd=BACKEND, env=test_environment()).returncode

    os.chdir(BACKEND)
    build_dir = args.build_dir.resolve()
    jar = build_dir / 'student-management-system-1.0.0.jar'
    page_report = build_dir / 'page-evidence.md'
    # A partial or failed rerun must not leave the previous build's receipt in place.
    if page_report.exists():
        with page_report.open(encoding="utf-8") as previous:
            if previous.readline().rstrip() != "# 关键页面操作与回查":
                print(f"已有同名文件，请指定其他 --build-dir 目录 {page_report}", file=sys.stderr)
                return 1
        page_report.unlink()
    results = []          # (层, 是否通过, 摘要)

    # One directory per invocation. Keep the original XML even when a suite fails.
    build_dir.mkdir(parents=True, exist_ok=True)
    reports = Path(tempfile.mkdtemp(prefix='pytest-reports-', dir=build_dir))
    print("pytest XML", reports)
    isolation = run_pytest('tools/runner_isolation_test.py', 'tools/runner_acceptance_test.py',
                           'tools/verification_fixture_test.py', 'tools/check_docs_test.py',
                           'tools/verify_waitlist_test.py', 'tools/verify_live_restore_test.py',
                           'tools/verify_enrollment_load_test.py', 'tools/weekly_planner_test.py',
                           'tools/review_observation_test.py', 'tools/weekly_trial_test.py',
                           'tools/verify_local_reliability_test.py', archive=reports/'tools.xml')
    isolation_output = isolation.stdout + isolation.stderr
    isolation_match = re.search(r'\d+ passed', isolation_output)
    isolation_ok = isolation.returncode == 0 and bool(isolation_match)
    results.append(('验收工具与环境隔离', isolation_ok, isolation_match[0] if isolation_ok else isolation_output[-1800:]))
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
        maven_env = dict(test_environment(), PYTHONIOENCODING='utf-8',
                         MAVEN_OPTS='-Xms32m -Xmx384m -XX:+UseSerialGC')
        r = run([mvn, '-B', f'-Dsms.build.directory={build_dir}',
                 '-DargLine=' + ' '.join(TEST_JVM_OPTIONS), 'package'], BACKEND, env=maven_env)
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

    assert_runtime_fixture_free(jar)
    digest = package_digest(jar)
    # ---------- 2) 冒烟 + 3) E2E ----------
    layers = [('黑盒冒烟', ['tools/smoke_test.py'], r'通过 \d+ 项，失败 0 项')]
    if not args.skip_e2e:
        layers.extend((name, ['-m', 'pytest', '-q', 'tools/' + file], r'\d+ passed') for name, file in
                      # Each results case starts a JVM. Start this long suite early to overlap other browsers.
                      [('教务成绩','results_ui_test.py'),
                       ('原型 E2E', 'e2e_test.py'), ('成绩册 E2E', 'gradebook_e2e_test.py'),
                       ('工作区 UX', 'workspace_ui_test.py'), ('录分与响应式布局', 'score_editor_ui_test.py'), ('课程深化 UX', 'learning_ui_test.py'),
                       ('企业 UI', 'enterprise_ui_test.py'), ('目录交互', 'directory_ui_test.py'),
                       ('学序界面回归', 'folio_ui_test.py'),
                        ('目录完整流程', 'directory_flow_test.py'),
                       ('动效 UI', 'atmosphere_ui_test.py'),
                       ('教学洞察', 'board_studio_ui_test.py'),
                       ('导入列映射','import_mapping_ui_test.py'), ('教务中心','campus_ui_test.py'),
                       ('排课考勤选课','schedule_ui_test.py'), ('排课交叉试用','trial_ui_test.py'),
                       ('教务恢复','assisted_recovery_ui_test.py'), ('批量开课','course_batch_ui_test.py'),
                       ('教务筛选','office_ui_test.py'),
                       ('教务申请','academic_ui_test.py'), ('课次学习','lessons_ui_test.py'), ('动效时钟', 'motion_scheduler_test.py')])
        layers.extend([('交互与网络', ['-m', 'pytest', '-q', 'tools/interaction_ui_test.py'], r'\d+ passed'),
                       ('慢请求竞态', ['-m', 'pytest', '-q', 'tools/interaction_race_test.py'], r'\d+ passed')])
    # Remove all external Spring/config/JVM settings, including separate Flyway credentials.
    isolated_env = test_environment()
    isolated_env.pop('SMS_CAMPUS_DOCKER', None)
    isolated_env.update(SPRING_PROFILES_ACTIVE='h2', SMS_TEST_JAR=str(jar), PYTHONIOENCODING='utf-8')
    # Each parallel worker owns one set. Only the main thread publishes results.
    passed = {name: set() for name, _, _ in layers}

    def run_layer(layer):
        name, cmd, expected = layer
        try:
            if name in ('企业 UI', '学序界面回归', '教务中心', '排课考勤选课', '排课交叉试用', '教务成绩',
                        '教务恢复', '批量开课', '教务筛选', '教务申请', '课次学习'):
                # The enterprise fixture starts its own JVM; do not nest another test_server.
                r = run_pytest(*cmd[3:], env=isolated_env, passed_cases=passed[name],
                               archive=reports/(Path(cmd[3]).stem + '.xml'))
            else:
                with test_server(verification_fixture=True, jar=jar, env=isolated_env) as base:
                    client_env = {**isolated_env, 'SMS_BASE_URL': base,
                                  'SMS_ISOLATED_BASE_URL': base, 'SMS_DIRECTORY_LIVE_TESTS': '1'}
                    if cmd[:2] == ['-m', 'pytest']:
                        r = run_pytest(*cmd[3:], env=client_env, passed_cases=passed[name],
                                       archive=reports/(Path(cmd[3]).stem + '.xml'))
                    else:
                        r = run([sys.executable, *cmd], BACKEND, env=client_env)
            out = r.stdout + r.stderr
            m = re.search(expected, out)
            ok = r.returncode == 0 and bool(m) and not re.search(r'\d+ (?:skipped|deselected)', out)
            result = (name, ok, m[0] if ok else out[-1800:])
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as failure:
            result = (name, False, str(failure)[-1800:])
        print(name, result[2], flush=True)
        return result

    with ThreadPoolExecutor(max_workers=args.workers) as workers:
        results.extend(workers.map(run_layer, layers))

    # ---------- 4) 文档一致性（不需要服务） ----------
    print("\n===== 4/4 文档一致性（数字是否与代码对得上）=====")
    r = run([sys.executable, os.path.join("tools", "check_docs.py")], BACKEND, timeout=180)
    out = (r.stdout or "") + (r.stderr or "")
    ok = r.returncode == 0
    detail = "全部一致" if ok else out.strip()[-1700:]
    results.append(("文档一致性", ok, detail))
    print("  " + detail)

    if not args.skip_e2e and all(success for _, success, _ in results):
        try:
            write_evidence(page_report, jar, digest, set().union(*passed.values()))
            results.append(("页面回查", True, str(page_report)))
        except (ValueError, OSError) as failure:
            results.append(("页面回查", False, str(failure)))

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
