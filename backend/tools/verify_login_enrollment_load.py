"""Measure login followed by enrollment, only with synthetic accounts on a new local MySQL."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from math import ceil
import os
from pathlib import Path
import platform
import re
from time import perf_counter

from local_test_server import TEST_JVM_OPTIONS, test_server
from verify_enrollment_load import SEATS, SIZE, seed
from verify_mysql import IMAGE, Sandbox, api, check_jar, require


WORKERS = (1, 8, 24, 48)


@dataclass(frozen=True)
class Attempt:
    student: str
    login_ms: float
    enrollment_ms: float | None
    result: str


def student_flow(base, course, index):
    student = f'bench{index}'
    start = perf_counter()
    code, reply = api(base, 'POST', '/api/auth/login',
                      body={'loginName': f's209901{index:04d}', 'password': '123456'})
    login_ms = (perf_counter() - start) * 1000
    if code == 429:
        require(reply.get('error') == 'RATE_LIMITED' and reply.get('retryAfterSeconds', 0) > 0,
                'Login throttle response was missing retry information')
        return Attempt(student, login_ms, None, 'LIMITED')
    require(code == 200 and reply.get('token') and reply['user']['userId'] == student
            and reply['user']['role'] == 'STUDENT', f'Unexpected login response, HTTP {code}')

    start = perf_counter()
    code, result = api(base, 'POST', '/api/schedule/enroll/' + course, token=reply['token'])
    enrollment_ms = (perf_counter() - start) * 1000
    require(code == 200 and result.get('status') in ('ENROLLED', 'WAITING'),
            f'Unexpected enrollment response, HTTP {code}')
    return Attempt(student, login_ms, enrollment_ms, result['status'])


def verify_roster(db, database, course, answers):
    expected = Counter((a.result, a.student) for a in answers if a.enrollment_ms is not None)
    actual = db.sql(database, f"""
        SELECT 'ENROLLED',student_id FROM course_member WHERE course_id='{course}';
        SELECT IF(blocked_reason IS NULL,'WAITING','BLOCKED'),student_id
            FROM campus_waitlist WHERE course_id='{course}' ORDER BY ticket;
    """).stdout.splitlines()
    require(Counter(tuple(row.split()) for row in actual) == expected,
            'Enrollment and queue identities do not match the HTTP results')
    require(len(set(a.student for a in answers)) == len(answers) == SIZE,
            'Expected one attempt per synthetic student')
    enrolled = sum(a.result == 'ENROLLED' for a in answers)
    require(enrolled == min(SEATS, len(expected)) and enrolled > 0, 'Seat count differs from capacity')
    return enrolled, len(expected) - enrolled


def p95(values):
    times = sorted(values)
    return times[ceil(len(times) * .95) - 1]


def measure(db, database, base, workers):
    require(re.fullmatch(r'http://127\.0\.0\.1:\d+', base), 'Only the local test JVM is permitted')
    course = f'MIX-{workers}'
    db.sql(database, f"""
        INSERT INTO course(course_id,code,name,owner_teacher_id,created_at)
        VALUES ('{course}','{course}','混合负载验收','t_01',CURRENT_TIMESTAMP);
        INSERT INTO campus_offering(course_id,term_id,subject_code,credits,capacity)
        VALUES ('{course}','bench','{course}',2,{SEATS});
    """)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        start = perf_counter()
        answers = list(pool.map(lambda i: student_flow(base, course, i), range(SIZE)))
        elapsed = perf_counter() - start
    enrolled, waiting = verify_roster(db, database, course, answers)
    completed = [a for a in answers if a.enrollment_ms is not None]
    success = len(completed)
    limited = sum(a.result == 'LIMITED' for a in answers)
    require(success + limited == SIZE and enrolled + waiting == success, 'Missing flow outcomes')
    logins = p95(a.login_ms for a in completed)
    enrollments = p95(a.enrollment_ms for a in completed)
    combined = p95(a.login_ms + a.enrollment_ms for a in completed)
    print(f'{workers} workers, {success}/{SIZE} complete, {limited} limited, '
          f'{enrolled} enrolled, {waiting} queued, {elapsed:.2f}s, roster matched', flush=True)
    return (
        f'| {workers} | {success}/{SIZE} ({success/SIZE:.1%}) | {limited} | {enrolled + waiting}/{success} '
        f'({(enrolled + waiting)/success:.1%}) | {enrolled} | {waiting} | {success/SIZE:.1%} | 一致 |',
        f'| {workers} | {logins:.1f} | {enrollments:.1f} | {combined:.1f} | {elapsed:.2f} '
        f'| {SIZE/elapsed:.1f} | {success/elapsed:.1f} | {(SIZE+success)/elapsed:.1f} |',
    )


def host_summary(db):
    # Avoid hostnames, usernames, IP addresses and CPU serials in the report.
    if os.name == 'nt':
        raw = db.call(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command',
                       '(Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory']).stdout
        ram = int(raw)
    else:
        ram = os.sysconf('SC_PHYS_PAGES') * os.sysconf('SC_PAGE_SIZE')
    docker_cpus, docker_ram = db.call(['docker', 'info', '--format', '{{.NCPU}} {{.MemTotal}}']).stdout.split()
    java = db.call(['java', '-version']).stderr.splitlines()[0]
    return (f'{platform.system()} {platform.release()}，{os.cpu_count()} 个逻辑处理器，物理内存 {ram/2**30:.1f} GiB。'
            f'Docker 引擎可见 {docker_cpus} 个处理器、{int(docker_ram)/2**30:.1f} GiB 内存。'
            f'单个应用实例使用 {java}，启动选项 `{" ".join(TEST_JVM_OPTIONS)}`，数据库连接池上限 10。')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jar', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    jar = args.jar.resolve(strict=True)
    check_jar(jar)
    digest = sha256(jar.read_bytes()).hexdigest()
    when = datetime.now().astimezone().isoformat(timespec='seconds')
    with Sandbox(IMAGE, False).open() as db:
        host = host_summary(db)
        database = db.create_database('mixed_login')
        seed(db, database)
        env = db.app_env(database, demo=True)
        env.update(APP_AUTH_DEMO_MODE='false', APP_AUTH_SELF_REGISTRATION_ENABLED='false')
        with test_server('--spring.profiles.active=mysql', '--spring.datasource.hikari.maximum-pool-size=10',
                         env=env, jar=jar) as base:
            rows = [measure(db, database, base, workers) for workers in WORKERS]
    require(sha256(jar.read_bytes()).hexdigest() == digest, 'JAR changed during measurement')
    lines = [
        '# 集中登录与选课混合压测', '',
        f'本机实测开始时间 {when}。四档的录取和候补名单与接口逐人一致，均未超录或重复入列。', '',
        '## 成功率与限流', '',
        '| 并发上限 | 登录成功 | 登录限流 429 | 选课成功 | 录取 | 候补 | 全流程成功率 | 数据库核对 |',
        '|---:|---:|---:|---:|---:|---:|---:|---|',
        *(row[0] for row in rows), '',
        f'每档 {SIZE} 个独立合成账号，每人使用正确凭据登录一次，成功后立即用新会话申请同一个 {SEATS} 席教学班。'
        '每档新建一班。登录受限时核验重试提示，停止该学生的流程，不重试。'
        '选课成功包括录取和进入候补，分母是实际发起选课的人数。全流程成功率以全部登录尝试为分母。'
        '逐一比对录取、候补和阻塞状态。未完成登录者不得出现在该班名单。', '',
        '## 延迟与吞吐', '',
        '| 并发上限 | 登录 P95 ms | 选课 P95 ms | 两步合计 P95 ms | 整批秒数 | 登录请求/秒 | 完成流程/秒 | 合计请求/秒 |',
        '|---:|---:|---:|---:|---:|---:|---:|---:|',
        *(row[1] for row in rows), '',
        'P95 只取完整成功的流程，避免快速拒绝拉低延迟。按单个请求发起至响应解析完成计时，'
        '两步合计按每名学生两次耗时之和排序，取第 ⌈0.95 × 样本数⌉ 项。整批秒数从向线程池派发任务起，'
        '到最后一项返回为止。各项吞吐共用整批秒数，合计请求包含被限流的登录。数据库准备与回查不计时。', '',
        '## 运行环境与复现', '', host, '',
        f'数据库为临时容器 `{IMAGE}`，JAR 的 SHA-256 为 `{digest}`。'
        '客户端、应用和数据库均在同机，所有请求来自同一回环地址。'
        '按并发上限升序各测一轮，未另做预热。首轮冷启动、密码校验、同机其他负载和共享出口限流都会影响结果。'
        '这些数据仅供本机对照，不能推算全校并发容量或公网响应时间。', '',
        '在 `backend` 目录使用当前构建执行[混合压测脚本](../../backend/tools/verify_login_enrollment_load.py)。'
        '脚本只使用自行创建的 MySQL 和本机随机端口，异常响应或名单不符时退出失败。', '',
        '```powershell',
        'python -X utf8 tools/run_all_tests.py --build-dir target/verification --skip-e2e',
        'python -X utf8 tools/verify_login_enrollment_load.py --jar target/verification/student-management-system-1.0.0.jar --output target/mixed-login.md',
        '```',
    ]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text('\n'.join(lines) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
