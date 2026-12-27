"""Run the teaching sample on a fresh in-memory database, on loopback only."""
import argparse
import os
from pathlib import Path
import subprocess

from local_test_server import BACKEND, TEST_JVM_OPTIONS, assert_runtime_fixture_free, fixture_args, server_env
from run_all_tests import find_mvn, test_environment


def demo_jar():
    build = BACKEND / 'target/demo'
    jar = build / 'student-management-system-1.0.0.jar'
    sources = [BACKEND / 'pom.xml', *(BACKEND / 'src/main').rglob('*')]
    if not jar.exists() or any(p.stat().st_mtime > jar.stat().st_mtime for p in sources):
        mvn = find_mvn()
        if not mvn:
            raise SystemExit('找不到 Maven。请设置 SMS_MVN，或用 --jar 指向已打包的文件。')
        subprocess.run([mvn, '-B', f'-Dsms.build.directory={build}', '-DskipTests', 'package'],
                       cwd=BACKEND, env=test_environment(), check=True)
    return jar


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jar', type=Path, help='直接使用指定的运行包，跳过自动构建')
    parser.add_argument('--port', type=int, default=8080)
    parser.add_argument('--core-teaching', action='store_true', help='使用双入口教学首页，锁定已建课程的名称和代码')
    options = parser.parse_args()
    jar = options.jar.resolve() if options.jar else demo_jar()
    if not jar.is_file():
        parser.error('指定的 JAR 不存在')
    if not 1 <= options.port <= 65535:
        parser.error('端口必须在 1 到 65535 之间')
    assert_runtime_fixture_free(jar)
    print(f'本地教学演示 http://127.0.0.1:{options.port}/  停止后清空本次数据', flush=True)
    teaching_args = ['--app.core-teaching=true'] if options.core_teaching else []
    return subprocess.call(['java', *TEST_JVM_OPTIONS, '-jar', str(jar), *fixture_args(), *teaching_args,
                            '--server.address=127.0.0.1', f'--server.port={options.port}'],
                           env=server_env(os.environ, True), cwd=BACKEND)


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        pass
