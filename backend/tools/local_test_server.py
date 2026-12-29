"""Run tests only against the loopback port allocated to our own JVM."""
from contextlib import contextmanager
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
from uuid import uuid4
import zipfile

BACKEND = Path(__file__).resolve().parents[1]
JAR = Path(os.environ.get('SMS_TEST_JAR', BACKEND / 'target/student-management-system-1.0.0.jar'))
# On Windows, sharing one Chrome or Chromium process across the import and
# two-window tests can leave it running after the last context has closed.
# Keep the database and server lifetime independent of the browser lifetime.
BROWSER_SCOPE = (
    'function' if os.name == 'nt' and os.environ.get('SMS_BROWSER_CHANNEL') in {'chrome', 'chromium'}
    else 'module'
)
TEST_JVM_OPTIONS = ('-Xms32m', '-Xmx512m', '-XX:+UseSerialGC')
# Only short-lived UI servers use this profile. Keep JUnit, demos, MySQL and
# throughput measurements on the regular JVM. Never take raw JVM flags from the host.
_COMPACT_UI_OPTIONS = ('-Xms32m', '-Xmx256m', '-XX:+UseSerialGC',
                       '-XX:TieredStopAtLevel=1', '-XX:ActiveProcessorCount=2')


TEST_RESOURCES = BACKEND / 'src/test/resources'
FIXTURE = TEST_RESOURCES / 'verification/teaching-fixture.sql'
DEMO_ASSETS = 'classpath:/static/,' + (TEST_RESOURCES / 'demo').as_uri() + '/'


def assert_runtime_fixture_free(jar):
    """Catch stale Maven output, including a copied or renamed SQL seed."""
    with zipfile.ZipFile(jar) as archive:
        for entry in archive.namelist():
            if not entry.startswith('BOOT-INF/classes/'):
                continue
            if entry.endswith(('db/h2/data.sql', 'application-verification.yml', 'teaching-fixture.sql', 'demo-accounts.json')):
                raise ValueError(f'teaching fixture found in {entry}. Rebuild with mvn clean package')
            if entry.endswith('.sql') and re.search(rb'(?i)insert\s+into\s+`?(teacher|student|course|campus_admin)\b', archive.read(entry)):
                raise ValueError(f'teaching data found in {entry}. Rebuild with mvn clean package')


def fixture_args():
    config = TEST_RESOURCES / 'application-verification.yml'
    return [
        '--spring.profiles.active=h2,verification',
        '--spring.web.resources.static-locations=' + DEMO_ASSETS,
        '--spring.config.location=classpath:/,' + config.as_uri(),
        '--spring.datasource.driver-class-name=org.h2.Driver',
        '--spring.datasource.url=jdbc:h2:mem:sms_verification_' + uuid4().hex
        + ';MODE=MySQL;DATABASE_TO_LOWER=TRUE;CASE_INSENSITIVE_IDENTIFIERS=TRUE;DB_CLOSE_DELAY=-1',
        '--spring.sql.init.mode=always',
        '--spring.sql.init.data-locations=' + FIXTURE.as_uri(),
        '--spring.flyway.enabled=false',
        '--spring.h2.console.enabled=false',
    ]


def server_env(source, verification_fixture):
    blocked = {'JAVA_TOOL_OPTIONS', '_JAVA_OPTIONS', 'JDK_JAVA_OPTIONS', 'MAVEN_OPTS', 'MAVEN_ARGS'}
    prefixes = ('SPRING_', 'APP_', 'SERVER_') if verification_fixture else ()
    return {k: v for k, v in source.items() if k.upper() not in blocked and not k.upper().startswith(prefixes)}


def _open_log_reader(path, flags):
    # A Windows delete-on-close file requires all handles to share deletion.
    return os.open(path, flags | getattr(os, "O_TEMPORARY", 0))


@contextmanager
def test_server(*args, env=None, jar=JAR, verification_fixture=False):
    # Let Tomcat bind port 0; probing a free port first leaves a race. Only use
    # the port reported by this JVM, never an existing service on 8080.
    # Use independent handles: inspecting startup must not move the JVM's write offset.
    source_env = os.environ if env is None else env
    env = server_env(source_env, verification_fixture)
    if verification_fixture:
        if args:
            raise ValueError('Verification mode disallows custom server arguments')
        args = fixture_args()
    ui_fixture = ('--spring.profiles.active=h2,verification' in args and
                  '--spring.sql.init.data-locations=' + FIXTURE.as_uri() in args)
    options = _COMPACT_UI_OPTIONS if ui_fixture and env.get('SMS_UI_COMPACT') == '1' else TEST_JVM_OPTIONS
    # Let the OS remove the log when the final handle closes, including on
    # Windows where JVM termination can precede release of inherited handles.
    with tempfile.NamedTemporaryFile(prefix='sms-test-', suffix='.log', dir=jar.parent) as output, \
            open(output.name, 'rb', opener=_open_log_reader) as log:
        proc = subprocess.Popen(['java', *options, '-jar', str(jar), *args, '--server.address=127.0.0.1', '--server.port=0'],
                                cwd=BACKEND, env=env, stdout=output, stderr=subprocess.STDOUT)
        try:
            buf = b''
            for _ in range(300):
                buf += log.read()
                match = re.search(rb'Tomcat started on port (\d+)\b', buf)
                if proc.poll() is not None:
                    raise RuntimeError('JVM 启动失败：' + buf[-1500:].decode('utf-8', 'replace'))
                if match:
                    yield 'http://127.0.0.1:' + match[1].decode('ascii')
                    return
                time.sleep(0.25)
            raise TimeoutError('JVM 未在 75 秒内报告监听端口')
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()


def client_env(base):
    return dict(os.environ, SMS_BASE_URL=base, PYTHONIOENCODING='utf-8')
