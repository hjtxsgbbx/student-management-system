"""Review D03 on synthetic classroom accounts and a new loopback H2 fixture."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from time import monotonic, sleep

sys.modules['_wmi'] = None
sys.path.insert(0, str(Path('tools').resolve()))
from local_test_server import test_server, assert_runtime_fixture_free
from page_evidence import package_digest
from playwright.sync_api import expect, sync_playwright
from results_ui_test import signed_in


def probe(browser, base, delay):
    events = {}
    original = browser.new_context

    def handler(route):
        events['intercepted'] = monotonic()
        sleep(delay)
        events['released'] = monotonic()
        route.continue_()

    def response(res):
        for step, path in [('login', '/api/auth/login'), ('identity', '/api/me')]:
            if res.url == base + path and step not in events:
                events[step] = monotonic()
                events[step + 'Status'] = res.status

    class Scenario:
        def new_context(self, **kwargs):
            ctx = original(**kwargs)
            ctx.route('**/api/auth/login', handler, times=1)
            ctx.on('response', response)
            return ctx

    with signed_in(Scenario(), base, 'teacher01') as page:
        expect(page.locator('.rail')).to_be_visible()
        visible = monotonic()
        assert events['loginStatus'] == events['identityStatus'] == 200
        assert events['released'] - events['intercepted'] >= delay - 0.01
        assert events['released'] <= events['login'] <= events['identity'] <= visible
        return dict(requestedDelayMs=round(delay * 1000), loginStatus=events['loginStatus'],
                    identityStatus=events['identityStatus'], navigationVisible=True,
                    actualDelayMs=round(1000 * (events['released'] - events['intercepted'])),
                    releaseToLoginMs=round(1000 * (events['login'] - events['released'])),
                    loginToMeMs=round(1000 * (events['identity'] - events['login'])),
                    meToVisibleCheckMs=round(1000 * (visible - events['identity'])))


def main():
    if not __debug__:
        raise RuntimeError('Use enabled assertions')
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--jar', type=Path, required=True)
    ap.add_argument('--out', type=Path, required=True)
    args = ap.parse_args()
    jar = args.jar.resolve(strict=True)
    assert_runtime_fixture_free(jar)
    digest = package_digest(jar)
    with test_server(verification_fixture=True, jar=jar) as base, sync_playwright() as pw:
        browser = pw.chromium.launch(channel='msedge')
        results = [probe(browser, base, delay) for delay in (0, 5.5)]
        browser.close()
    assert package_digest(jar) == digest
    report = dict(sha256=digest, testedUtc=datetime.now(timezone.utc).isoformat(timespec='seconds'),
                  fixture='H2 verification, one request delayed before dispatch, unmodified server responses',
                  runs=results)
    with args.out.open('x', encoding='utf8') as f:
        json.dump(report, f, indent=2)
        f.write('\n')
    print(results)


if __name__ == '__main__':
    main()
