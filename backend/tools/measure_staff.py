"""Compare trusted Folio packages on isolated, seeded JVMs. No external targets."""
import argparse
from contextlib import ExitStack
from hashlib import sha256
import json
import os
from pathlib import Path
from statistics import median

from playwright.sync_api import expect, sync_playwright

from local_test_server import assert_runtime_fixture_free, test_server
from verify_mysql import check_jar


# Include script, stylesheet and SVG body bytes, excluding headers, APIs and WebPs.
RESOURCES = r"""() => {
  const entries = performance.getEntriesByType('resource')
    .filter(e => /\.(js|css|svg)(\?|$)/.test(e.name));
  return {
    requests: entries.length,
    assetBytes: entries.reduce((n, e) => n + e.encodedBodySize, 0),
    loginFcpMs: performance.getEntriesByName('first-contentful-paint')[0].startTime
  };
}"""

# Synchronous handler and layout cost, not paint time or INP. Give each click
# its own frame. Check whether the original class list nodes were reused.
SWITCH = """async () => {
  const queue = document.querySelector('#queue');
  const durations = [];
  let replaced = 0;
  for (let i=0; i<22; i++) {
    await new Promise(resolve => requestAnimationFrame(resolve));
    const mode = i%2 ? 'list' : 'compare';
    const button = document.querySelector('[data-board-view='+mode+']');
    const entry = queue.querySelector('a');
    const start = performance.now();
    button.click();
    queue.getBoundingClientRect();
    const elapsed = performance.now()-start;
    if (!entry || queue.dataset.view !== mode) throw new Error('Wrong task view');
    if (i<2) continue;
    durations.push(elapsed);
    if (!entry.isConnected) replaced++;
  }
  return {durations, replaced};
}"""


def sample(browser, base, role):
    with browser.new_context(viewport={'width': 1440, 'height': 940},
                             reduced_motion='reduce') as context:
        page = context.new_page()
        session = context.new_cdp_session(page)
        session.send('Network.enable')
        session.send('Network.emulateNetworkConditions', dict(
            offline=False, latency=20, downloadThroughput=500_000, uploadThroughput=250_000))
        page.goto(base + '/#/login')
        page.click('#fill-' + role)
        page.click('#login-btn')
        ready = '#board-data:not([aria-busy]) #queue a' if role == 'teacher' else '.capacity-rows summary'
        expect(page.locator(ready).first).to_be_visible()
        page.wait_for_load_state('networkidle')
        metrics = page.evaluate(RESOURCES)
        if role == 'teacher':
            switch = page.evaluate(SWITCH)
            metrics['switchMs'] = median(switch['durations'])
            metrics['replacedOf20'] = switch['replaced']
        return metrics


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jar', type=Path, required=True)
    parser.add_argument('--baseline', type=Path, help='Trusted previous build with the same fixture contract')
    parser.add_argument('--rounds', type=int, default=3)
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error('--rounds must be positive')
    jars = {'current': args.jar.resolve()}
    check_jar(jars['current'])
    if args.baseline:
        jars['baseline'] = args.baseline.resolve()
        assert_runtime_fixture_free(jars['baseline'])
    with ExitStack() as stack:
        urls = {}
        for key, jar in jars.items():
            digest = sha256()
            with jar.open('rb') as f:
                for chunk in iter(lambda: f.read(1024 * 1024), b''):
                    digest.update(chunk)
            print(key, digest.hexdigest(), flush=True)
            urls[key] = stack.enter_context(test_server(jar=jar, verification_fixture=True))
        pw = stack.enter_context(sync_playwright())
        browser = stack.enter_context(pw.chromium.launch(channel=os.getenv('SMS_BROWSER_CHANNEL', 'msedge')))
        print('Browser', browser.version, '20ms, 4 Mbps down, 2 Mbps up, reduced motion')
        for role in ('teacher', 'admin'):
            runs = {key: [] for key in jars}
            for i in range(args.rounds + 1):
                for key in (list(jars) if i % 2 else reversed(jars)):
                    result = sample(browser, urls[key], role)
                    if i:  # First pair warms both servers. Each sample gets a fresh browser context.
                        runs[key].append(result)
                        print(role, key, i, json.dumps(result), flush=True)
            for key, rows in runs.items():
                summary = {k: round(median(row[k] for row in rows), 2) for k in rows[0]}
                print('Median', role, key, json.dumps(summary), flush=True)


if __name__ == '__main__':
    main()
