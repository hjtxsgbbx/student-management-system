"""Exercise a locally built image on a fresh, uniquely named Compose project."""
import argparse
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
from verify_mysql import ADMIN, IMAGE, ROOT, api, check_jar, require, run

COMPOSE = ROOT / 'deploy/examples/docker-compose.mysql8.yml'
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


def ready_url(compose):
    # A container restart can change an ephemeral host port.
    base = 'http://' + endpoint(compose, 'app', '8080')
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


def verify(compose, jar, env):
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
                'FROM flyway_schema_history WHERE success=1') == '1,2,3,4', 'Unexpected migration history')
    require(sql('SELECT (SELECT COUNT(*) FROM teacher)+(SELECT COUNT(*) FROM student)'
                '+(SELECT COUNT(*) FROM campus_admin)+(SELECT COUNT(*) FROM course)') == '0',
            'Unexpected teaching data')
    print('PASS: probes, UID 10001, JAR, V1–V4, empty school and production auth flags', flush=True)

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
    require(api(base, 'POST', '/api/auth/logout', token=token)[0] == 200, 'Logout failed')
    require(api(base, 'GET', '/api/me', token=token)[0] == 401, 'Revoked session still active')
    print('PASS: teacher bootstrap, login, restart, session persistence and revocation')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--image', required=True, help='local application image built from this checkout')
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
        override.write_text(OVERRIDE, encoding='utf-8')
        empty.touch()

        def compose(*command):
            return run(['docker', 'compose', '--env-file', str(empty), '-p', name,
                        '-f', str(COMPOSE), '-f', str(override), *command], env=env,
                       redactions=(env['MYSQL_PASSWORD'], env['MYSQL_ROOT_PASSWORD'])).stdout.strip()

        compose('config', '--quiet')
        print('Disposable Compose project:', name, flush=True)
        try:
            compose('up', '-d', '--no-build', '--pull', 'never')
            verify(compose, root / 'app.jar', env)
        finally:
            compose('down', '--volumes')
            print('Removed disposable Compose project:', name)


if __name__ == '__main__':
    try:
        main()
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as failure:
        sys.exit(str(failure))
