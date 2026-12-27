"""Run from backend. Compare original UI deadlines on a disposable teaching JAR."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import ctypes
from datetime import datetime, timezone
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from threading import Barrier
from time import perf_counter
from zipfile import ZipFile

sys.modules['_wmi'] = None
sys.path.insert(0, str(Path("tools").resolve()))
from playwright.sync_api import expect, sync_playwright
from local_test_server import assert_runtime_fixture_free, test_server
from e2e_test import TEACHER, submit_login


def cpu():
    values = [ctypes.c_ulonglong() for _ in range(3)]
    if not ctypes.windll.kernel32.GetSystemTimes(*(ctypes.byref(v) for v in values)):
        raise OSError('GetSystemTimes failed')
    return tuple(v.value for v in values)


def load_static(temp, jar):
    # The original fixture resolves assets relative to its test module, not the JVM.
    target = Path(temp) / "tools/enterprise_ui_test.py"
    target.parent.mkdir()
    shutil.copyfile("tools/enterprise_ui_test.py", target)
    root = Path(temp) / "src/main/resources/static"
    prefix = "BOOT-INF/classes/static/"
    with ZipFile(jar) as archive:
        for entry in archive.namelist():
            if not entry.startswith(prefix) or entry.endswith('/'):
                continue
            dest = (root / entry[len(prefix):]).resolve()
            if not dest.is_relative_to(root.resolve()):
                raise ValueError("Invalid static asset")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(archive.read(entry))
    spec = importlib.util.spec_from_file_location("static_diagnostic", target)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def measure(page, base, case, gate, item):
    stamps = {}

    def request(req):
        for name, path in [('login','/api/auth/login'),('me','/api/me'),('options','/api/auth/options')]:
            if req.url == base + path:
                stamps.setdefault(name + 'Request', perf_counter())

    def response(res):
        for name, path in [('login','/api/auth/login'),('me','/api/me'),('options','/api/auth/options')]:
            if res.url == base + path and name+'Response' not in stamps:
                stamps[name+'Response'] = perf_counter()
                item[name+'Http'] = res.status

    class TimingPage:
        def __getattr__(self, attr):
            return getattr(page, attr)

        def goto(self, url):
            item['stage'] = 'navigation'
            stamps['navigate'] = perf_counter()
            result = page.goto(url)
            stamps['gotoReturned'] = perf_counter()
            item['stage'] = 'assertions'
            return result

    page.on('request', request)
    page.on('response', response)
    page.once('domcontentloaded', lambda _: stamps.setdefault('dom', perf_counter()))
    page.once('load', lambda _: stamps.setdefault('load', perf_counter()))
    if gate:
        gate.wait(timeout=40)
    initial = cpu()
    start = perf_counter()
    proxy = TimingPage()
    try:
        if case:
            case.test_client_auth_options_fail_closed(proxy, base, 'production')
        else:
            proxy.goto(base + '/#/login')
            item['stage'] = 'fill'
            page.fill('#loginName', TEACHER[0])
            page.fill('#password', TEACHER[1])
            item['stage'] = 'loginAndMe'
            stamps['loginWait'] = perf_counter()
            role = submit_login(page, lambda: page.click('#login-btn'))
            assert role == 'TEACHER'
            item['stage'] = 'render'
            expect(page.locator('.rail')).to_be_visible()
            stamps['railChecked'] = perf_counter()
        item['stage'] = 'complete'
    finally:
        end = perf_counter()
        idle, kernel, user = [b-a for a,b in zip(initial, cpu())]
        total = kernel+user
        item['machineBusyPct'] = round((total-idle)*100/total, 2) if total else None
        item['startTick'] = start
        item['endTick'] = end
        item['elapsedMs'] = round(1000*(end-start), 3)
        item['msFromStart'] = {k:round(1000*(v-start),3) for k,v in stamps.items()}


def worker(kind, base, fixture, gate):
    results = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge")
        for i in range(1, 5):
            row = dict(index=i, kind=kind, browser=browser.version, ok=False, stage='setup')
            results.append(row)
            try:
                if kind=='mock':
                    host = fixture.static_base_url.__wrapped__()
                    with contextmanager(fixture.client_page.__wrapped__)(browser, host) as page:
                        measure(page, host, fixture, gate, row)
                else:
                    with browser.new_context(viewport=dict(width=1440,height=900)) as ctx:
                        page = ctx.new_page()
                        page.set_default_timeout(10_000)
                        measure(page, base, None, gate, row)
                row['ok'] = True
            except Exception as exc:
                row['failure'] = type(exc).__name__
                print(kind, i, row['stage'], row['failure'], flush=True)
        browser.close()
    return results


def startup(jar):
    start = perf_counter()
    with test_server(verification_fixture=True, jar=jar):
        return [start,perf_counter()]


def main():
    if not __debug__:
        raise ValueError('Assertions are mandatory')
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--jar', type=Path, required=True)
    ap.add_argument('--out', type=Path, required=True)
    opts = ap.parse_args()
    if opts.out.exists():
        ap.error('Choose a new result file')
    jar = opts.jar.resolve(strict=True)
    assert_runtime_fixture_free(jar)
    digest = sha256(jar.read_bytes()).hexdigest()
    report = dict(jarSha256=digest, scriptSha256=sha256(Path(__file__).read_bytes()).hexdigest(),
                  started=datetime.now(timezone.utc).isoformat(timespec='seconds'),
                  deadlinesMs=dict(live=10000, mock=5000), planned=16)
    with TemporaryDirectory(dir=opts.out.parent) as temp, test_server(verification_fixture=True,jar=jar) as base:
        assert base.startswith('http://127.0.0.1:') and not base.endswith((':8080',':8081'))
        fixture = load_static(temp, jar)
        report['serial'] = worker("live", base, fixture, None) + worker("mock", base, fixture, None)
        print("serial done", flush=True)
        gate = Barrier(2)
        with ThreadPoolExecutor(max_workers=3) as pool:
            extra = pool.submit(startup, jar)
            live = pool.submit(worker,"live",base,fixture,gate)
            mock = pool.submit(worker,"mock",base,fixture,gate)
            report['paired'] = live.result() + mock.result()
            begin, end = extra.result()
        for row, other in zip(report['paired'][:4],report['paired'][4:]):
            if not all('startTick' in x for x in (row,other)):
                continue
            overlap = min(row['endTick'], other['endTick']) - max(row['startTick'],other['startTick'])
            for item in (row,other):
                item['pairedOverlapMs'] = round(1000*max(overlap,0),3)
                startup_ms = 1000*(min(item['endTick'],end)-max(item['startTick'],begin))
                item['additionalJvmStartingMs'] = round(max(startup_ms,0),3)
    assert sha256(jar.read_bytes()).hexdigest() == digest
    all_runs = report['serial'] + report['paired']
    for row in all_runs:
        row.pop('startTick', None)
        row.pop('endTick', None)
    report.update(passed=sum(r['ok'] for r in all_runs), failed=sum(not r['ok'] for r in all_runs))
    with opts.out.open("x", encoding="utf8") as f:
        json.dump(report,f,indent=2)
        f.write("\n")
    print(report['passed'], '/', report['planned'], 'failures', report['failed'])
    if report['failed']:
        sys.exit(1)


if __name__ == "__main__":
    main()
