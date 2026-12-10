"""在独占、随机回环端口的 MySQL 容器上验证。先 mvn package，再运行本脚本。

默认只清理本次 docker run 返回的容器 ID 与其匿名卷；--keep 保留它供排查。
"""
import argparse
import os
import re
import secrets
import subprocess
import sys
import time
from uuid import uuid4

from local_test_server import BACKEND, JAR, client_env, test_server

DB = 'sms_verify'
IMAGE = 'mysql:8.4.11'


def run(cmd, *, env=None, stdin=None, timeout=900, check=True):
    r = subprocess.run(cmd, cwd=BACKEND, env=env, stdin=stdin, capture_output=True,
                       text=True, encoding='utf-8', errors='replace', timeout=timeout)
    if check and r.returncode:
        raise RuntimeError((r.stdout + r.stderr).strip()[-3000:])
    return r


def verify(keep):
    if not JAR.is_file():
        raise RuntimeError('没有打包后的 JAR，请先在 backend/ 下运行 mvn package')
    root_pwd, pwd = secrets.token_hex(20), secrets.token_hex(20)
    docker_env = dict(os.environ, MYSQL_ROOT_PASSWORD=root_pwd, MYSQL_PASSWORD=pwd,
                      MYSQL_DATABASE=DB, MYSQL_USER='sms_test', MYSQL_PWD=root_pwd)
    # No pre-delete and no lookup by shared name. If the run fails, nothing else is touched.
    cid = run(['docker', 'run', '-d', '--name', 'sms-verify-' + uuid4().hex,
               '-p', '127.0.0.1::3306', '-e', 'MYSQL_ROOT_PASSWORD', '-e', 'MYSQL_DATABASE',
               '-e', 'MYSQL_USER', '-e', 'MYSQL_PASSWORD', IMAGE,
               '--character-set-server=utf8mb4', '--collation-server=utf8mb4_0900_ai_ci'],
              env=docker_env).stdout.strip()
    if not re.fullmatch(r'[0-9a-f]{64}', cid):
        raise RuntimeError('没有收到有效的自建容器 ID；不按名称执行清理')

    def sql(*args, stdin=None, check=True):
        return run(['docker', 'exec', '-i', '-e', 'MYSQL_PWD', cid, 'mysql', '--protocol=TCP',
                    '-h127.0.0.1', '-uroot', '--default-character-set=utf8mb4', '-NB', *args],
                   stdin=stdin, env=docker_env, check=check, timeout=30)

    try:
        address = run(['docker', 'port', cid, '3306/tcp']).stdout.strip()
        if not re.fullmatch(r'127\.0\.0\.1:\d+', address):
            raise RuntimeError('MySQL 没有单独绑定回环地址')
        for _ in range(90):
            if sql(DB, '-e', 'SELECT 1', check=False).returncode == 0:
                break
            time.sleep(1)
        else:
            raise TimeoutError('MySQL 未能接受 TCP 连接')
        version = sql(DB, '-e', 'SELECT VERSION()').stdout.strip()
        print(f'MySQL {version} 就绪，{address}，临时容器 {cid[:12]}', flush=True)
        app_env = dict(os.environ, SPRING_DATASOURCE_URL=f'jdbc:mysql://{address}/{DB}?characterEncoding=utf8&serverTimezone=Asia/Shanghai&useSSL=false&allowPublicKeyRetrieval=true',
                       SPRING_DATASOURCE_USERNAME='sms_test', SPRING_DATASOURCE_PASSWORD=pwd)

        def seed():
            sql('-e', f'DROP DATABASE {DB}; CREATE DATABASE {DB} CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci')
            for file in ('01-schema.sql', '02-data.sql', '03-indexes-mysql.sql', '01-schema.sql'):
                # The second DDL run verifies that upgrading/initializing existing tables is non-destructive.
                with (BACKEND / 'sql' / file).open('rb') as fh:
                    sql(DB, stdin=fh)
            count = sql(DB, '-e', "SELECT (SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=DATABASE()), (SELECT COUNT(*) FROM student), (SELECT COUNT(*) FROM grade_feedback), (SELECT name FROM teacher WHERE teacher_id='t_01')").stdout.strip()
            if count.split('\t') != ['10', '33', '1', '李明']:
                raise RuntimeError('种子或中文编码异常：' + count)

        probes = [(f'并发 {t}', ['tools/concurrency_probe.py', '--target', t, '-n', '8'], '✔ 通过')
                  for t in ('save', 'confirm', 'bulk', 'create')]
        groups = [probes, [('黑盒冒烟', ['tools/smoke_test.py'], r'通过 \d+ 项，失败 0 项')],
                  [('原型 E2E', ['-m', 'pytest', '-q', 'tools/e2e_test.py'], r'\d+ passed')],
                  [('成绩册 E2E', ['-m', 'pytest', '-q', 'tools/gradebook_e2e_test.py'], r'\d+ passed')],
                  [('工作区 UX', ['-m', 'pytest', '-q', 'tools/workspace_ui_test.py'], r'\d+ passed')],
                  [('课程深化 UX', ['-m', 'pytest', '-q', 'tools/learning_ui_test.py'], r'\d+ passed')]]
        for stages in groups:
            seed()
            with test_server('--spring.profiles.active=mysql', env=app_env) as base:
                for name, args, expected in stages:
                    result = run([sys.executable, *args], env=client_env(base))
                    m = re.search(expected, result.stdout)
                    if not m or re.search(r'\d+ skipped', result.stdout):
                        raise RuntimeError(name + ' 没有完整通过：' + result.stdout[-1000:])
                    print(f'{name}: {m[0]}', flush=True)
    finally:
        if keep:
            print(f'本次容器已保留：{cid}（检查完可运行 docker rm -fv {cid}）')
        else:
            run(['docker', 'rm', '-fv', cid], timeout=90)
            print(f'已清理本次容器 {cid[:12]} 及匿名卷')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--keep', action='store_true', help='保留本次容器供检查')
    try:
        verify(parser.parse_args().keep)
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
        sys.exit(str(exc))
