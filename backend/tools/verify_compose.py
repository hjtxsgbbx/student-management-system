"""Exercise a locally built image on a fresh, uniquely named Compose project."""
import argparse
import json
from urllib import request
from pathlib import Path
import re
import secrets
import subprocess
import sys
import tempfile
import time
from urllib.error import URLError
from uuid import uuid4

from run_all_tests import test_environment
from verify_mysql import ADMIN, APPROVAL_INDEX_SQL, IMAGE, ROOT, api, check_jar, require, run

COMPOSE = ROOT / 'deploy/examples/docker-compose.mysql8.yml'
HA = COMPOSE.with_name('docker-compose.ha.yml')
HA_OVERRIDE = """  standby:
    image: ${TEST_APP_IMAGE}
    ports: !override
      - "127.0.0.1::8080"
  gateway:
    ports: !override
      - "127.0.0.1::8080"
"""
OVERRIDE = """services:
  db:
    image: ${TEST_MYSQL_IMAGE}
    ports: !override
      - "127.0.0.1::3306"
  app:
    image: ${TEST_APP_IMAGE}
    ports: !override
      - "127.0.0.1::8080"
"""


def endpoint(compose, service, port):
    binding = compose('port', service, port)
    require(re.fullmatch(r'127\.0\.0\.1:\d+', binding), 'Expected a single loopback port')
    return binding


def ready_url(compose, service="app"):
    # A container restart can change an ephemeral host port.
    base = 'http://' + endpoint(compose, service, '8080')
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        try:
            if api(base, 'GET', '/actuator/health/readiness') == (200, {'status': 'UP'}):
                require(api(base, 'GET', '/actuator/health/liveness') == (200, {'status': 'UP'}),
                        'Liveness check failed')
                return base
        except (URLError, ConnectionError, TimeoutError):
            pass
        time.sleep(1)
    raise TimeoutError('Application did not become ready')


def browser_session(gateway, login, secret):
    # Reproduce the headers from a trusted HTTPS terminator on the private HTTP hop.
    headers = {'Host': 'school.example', 'Origin': 'https://school.example',
               'Sec-Fetch-Site': 'same-origin', 'X-SMS-Client': 'browser', 'Content-Type': 'application/json'}
    data = json.dumps({'loginName': login, 'password': secret}).encode()
    with request.urlopen(request.Request(gateway + '/api/auth/login', data=data, headers=headers), timeout=15) as r:
        cookie = r.headers['Set-Cookie'] or ''
        require('token' not in json.load(r) and cookie.startswith('__Host-sms-session=')
                and all(x in cookie for x in ('HttpOnly', 'Secure', 'SameSite=Strict', 'Path=/')),
                'Invalid browser login response behind gateway')
        headers['Cookie'] = cookie.split(';')[0]
    with request.urlopen(request.Request(gateway + '/api/me', headers=headers), timeout=15) as r:
        require(r.headers['X-CSRF-Token'] and json.load(r)['role'] == 'TEACHER', 'Missing CSRF proof')
        headers['X-CSRF-Token'] = r.headers['X-CSRF-Token']
    return headers


def verify(compose, jar, env, failover=False):
    base = ready_url(compose)
    require(compose('exec', '-T', 'app', 'id', '-u') == '10001', 'Unexpected application UID')
    compose('cp', 'app:/app/app.jar', str(jar))
    check_jar(jar)
    status, options = api(base, 'GET', '/api/auth/options')
    require(status == 200 and options.get('demoMode') is False
            and options.get('selfRegistrationEnabled') is False, 'Production auth flags are incorrect')

    def sql(query):
        return compose('exec', '-T', 'db', 'sh', '-c',
                       'MYSQL_PWD="$MYSQL_PASSWORD" mysql -u"$MYSQL_USER" -NB "$MYSQL_DATABASE" -e "$1"',
                       'sh', query)

    require(sql('SELECT GROUP_CONCAT(version ORDER BY installed_rank) '
                'FROM flyway_schema_history WHERE success=1') == '1,2,3,4,5,6,7,8,9,10,11,12,13,14,15', 'Unexpected migration history')
    require(sql(APPROVAL_INDEX_SQL) == '1', 'Missing or invalid approval day functional index')
    require(sql('SELECT (SELECT COUNT(*) FROM teacher)+(SELECT COUNT(*) FROM student)'
                '+(SELECT COUNT(*) FROM campus_admin)+(SELECT COUNT(*) FROM course)') == '0',
            'Unexpected teaching data')
    print('PASS: probes, UID 10001, JAR, V1–V15, empty school and production auth flags', flush=True)

    # Bootstrap via the same offline command and libraries as the deployed image.
    database = env['MYSQL_DATABASE']
    address = endpoint(compose, 'db', '3306')
    secret = secrets.token_urlsafe(30)
    login = 'verify_teacher'
    admin_env = dict(env, SPRING_DATASOURCE_USERNAME=env['MYSQL_USER'],
                     SPRING_DATASOURCE_PASSWORD=env['MYSQL_PASSWORD'],
                     SPRING_DATASOURCE_URL=f'jdbc:mysql://{address}/{database}?serverTimezone=UTC&sslMode=REQUIRED',
                     FOLIO_INITIAL_TEACHER_PASSWORD=secret)
    run([sys.executable, str(ADMIN), '--jar', str(jar), 'init-teacher', '--confirm-database', database,
         '--login-name', login, '--display-name', 'Trial'], env=admin_env, timeout=180,
        redactions=(secret, env['MYSQL_PASSWORD'], env['MYSQL_ROOT_PASSWORD']))
    status, auth = api(base, 'POST', '/api/auth/login', body={'loginName': login, 'password': secret})
    require(status == 200, 'First teacher login failed')
    token = auth['token']
    compose('restart', 'app')
    base = ready_url(compose)
    status, user = api(base, 'GET', '/api/me', token=token)
    require(status == 200 and user.get('role') == 'TEACHER', 'Session lost after restart')
    if failover:
        standby = ready_url(compose, 'standby')
        gateway = ready_url(compose, 'gateway')
        require(api(standby, 'GET', '/api/me', token=token)[0] == 200, 'Session not shared')
        require(api(gateway, 'GET', '/api/me', token=token)[0] == 200, 'Gateway session unavailable')
        browser = browser_session(gateway, login, secret)
        invalid = {'loginName': 'check_window', 'password': secrets.token_urlsafe(25)}
        for node in [base, standby, base, standby, base]:
            require(api(node, 'POST', '/api/auth/login', body=invalid)[0] == 401, 'Login rejection mismatch')
        require(api(standby, 'POST', '/api/auth/login', body=invalid)[0] == 429, 'Rate limit not shared')
        print('PASS: shared login rate limit across both nodes')
        compose('stop', 'app')
        started = time.monotonic()
        status, current = api(gateway, 'GET', '/api/me', token=token)
        require(status == 200 and current['role'] == 'TEACHER', 'Failover did not preserve session')
        elapsed = time.monotonic() - started
        logout = request.Request(gateway + '/api/auth/logout', headers=browser, data=b'{}')
        with request.urlopen(logout, timeout=15) as r:
            require(r.status == 200 and 'Max-Age=0' in (r.headers['Set-Cookie'] or ''), 'Cookie not cleared')
        print('PASS: HTTPS origin, Secure cookie and CSRF across primary stop')
        require(api(gateway, 'POST', '/api/auth/logout', token=token)[0] == 200, 'Standby logout failed')
        require(api(standby, 'GET', '/api/me', token=token)[0] == 401, 'Standby session survived logout')
        compose('start', 'app')
        base = ready_url(compose)
        print(f'PASS: same gateway after primary stop, first successful GET {elapsed:.2f}s, standby logout')
    else:
        require(api(base, 'POST', '/api/auth/logout', token=token)[0] == 200, 'Logout failed')
    require(api(base, 'GET', '/api/me', token=token)[0] == 401, 'Revoked session still active')
    print('PASS: teacher bootstrap, login, restart, session persistence and revocation')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--image', required=True, help='local application image built from this checkout')
    parser.add_argument('--failover', action='store_true', help='run two prod nodes behind a local Nginx gateway')
    args = parser.parse_args()
    name = 'folio-verify-' + uuid4().hex
    env = {k: v for k, v in test_environment().items()
           if not k.upper().startswith(('COMPOSE_', 'MYSQL_', 'FOLIO_'))}
    env.update(TEST_MYSQL_IMAGE=IMAGE, TEST_APP_IMAGE=args.image, MYSQL_DATABASE='sms_verify_app',
               MYSQL_USER='sms_sandbox', MYSQL_PASSWORD=secrets.token_urlsafe(30),
               MYSQL_ROOT_PASSWORD=secrets.token_urlsafe(30))
    with tempfile.TemporaryDirectory(prefix='folio-compose-') as folder:
        root = Path(folder)
        override, empty = root / 'override.yaml', root / 'empty.env'
        override.write_text(OVERRIDE + (HA_OVERRIDE if args.failover else ""), encoding='utf-8')
        empty.touch()

        def compose(*command):
            return run(['docker', 'compose', '--env-file', str(empty), '-p', name,
                        '-f', str(COMPOSE), *(['-f', str(HA)] if args.failover else []),
                        '-f', str(override), *command], env=env,
                       redactions=(env['MYSQL_PASSWORD'], env['MYSQL_ROOT_PASSWORD'])).stdout.strip()

        compose('config', '--quiet')
        print('Disposable Compose project:', name, flush=True)
        try:
            compose('up', '-d', '--no-build', '--pull', 'never')
            verify(compose, root / 'app.jar', env, args.failover)
        finally:
            compose('down', '--volumes')
            print('Removed disposable Compose project:', name)


if __name__ == '__main__':
    try:
        main()
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as failure:
        sys.exit(str(failure))
