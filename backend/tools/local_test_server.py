"""Run tests only against the loopback port allocated to our own JVM."""
from contextlib import contextmanager
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time

BACKEND = Path(__file__).resolve().parents[1]
JAR = Path(os.environ.get('SMS_TEST_JAR', BACKEND / 'target/student-management-system-1.0.0.jar'))


@contextmanager
def test_server(*args, env=None, jar=JAR):
    # Let Tomcat bind port 0; probing a free port first leaves a race. Only use
    # the port reported by this JVM, never an existing service on 8080.
    # Use independent handles: inspecting startup must not move the JVM's write offset.
    with tempfile.NamedTemporaryFile(prefix='sms-test-', suffix='.log', dir=jar.parent,
                                     delete=False) as output:
        path = Path(output.name)
        proc = subprocess.Popen(['java', '-jar', str(jar), *args, '--server.address=127.0.0.1', '--server.port=0'],
                                cwd=BACKEND, env=env, stdout=output, stderr=subprocess.STDOUT)
    try:
        with path.open('rb') as log:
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
        path.unlink(missing_ok=True)


def client_env(base):
    return dict(os.environ, SMS_BASE_URL=base, PYTHONIOENCODING='utf-8')
