"""Profile JS drawing callbacks in a real browser, not GPU presentation FPS.

The optional workspace overlay is labelled separately from packaged HTTP assets.
"""
import argparse
import json
import mimetypes
from pathlib import Path
from urllib.parse import unquote, urlsplit

from playwright.sync_api import Page, Route, expect, sync_playwright

STATIC = Path(__file__).resolve().parents[1] / 'src/main/resources/static'
INSTRUMENT = r"""(() => {
  let sample = null, observer = null;
  const recordLongTasks = entries => {
    if (!sample) return;
    const end = sample.endMs ?? Infinity;
    sample.long.push(...entries.filter(e => e.startTime >= sample.startMs && e.startTime < end)
      .map(e => e.duration));
  };
  try {
    observer = new PerformanceObserver(list => recordLongTasks(list.getEntries()));
    observer.observe({type:'longtask'});
  } catch (_) { observer = null; }
  window.startMotionSample = () => {
    if (observer) observer.takeRecords();
    sample = {callbacks:0, draws:0, costs:[], gaps:[], long:[], previous:null,
      startMs:performance.now(), endMs:null, firstDrawMs:null, lastDrawMs:null,
      longTaskObserverSupported:observer !== null};
    window.motionSample = sample;
  };
  window.stopMotionSample = () => {
    if (!sample || sample.endMs !== null) throw Error('No active motion sample');
    sample.endMs = performance.now();
    if (observer) recordLongTasks(observer.takeRecords());
    return sample;
  };
  const request = window.requestAnimationFrame.bind(window);
  window.requestAnimationFrame = fn => request(time => {
    if (!sample || sample.endMs !== null) { fn(time); return; }
    const current = sample;
    const before = window.FolioAtmosphere?.getState().frames;
    const start = performance.now();
    try { fn(time); }
    finally {
      const end = performance.now();
      const after = window.FolioAtmosphere?.getState().frames;
      current.callbacks++;
      if (after > before) {
        current.draws++;
        current.costs.push(end - start);
        if (current.previous !== null) current.gaps.push(time - current.previous);
        current.previous = time;
        if (current.firstDrawMs === null) current.firstDrawMs = start;
        current.lastDrawMs = end;
      }
    }
  });
})();"""

METRIC_DEFINITIONS = {
    'draws': 'RAF callbacks that advance FolioAtmosphere.frames; not presented GPU frames.',
    'durationMs': 'Actual performance.now() stop minus start, including idle time.',
    'wholeWindowDrawRateHz': 'draws * 1000 / durationMs over the entire measured window.',
    'approximateFps': 'Compatibility alias for wholeWindowDrawRateHz; not display FPS.',
    'drawingRafCadenceHz': '1000 / mean(gaps): RAF timestamp cadence between drawing callbacks; '
                           'excludes window-edge idle time and does not measure presentation FPS.',
    'gapsSummary': 'Milliseconds between RAF timestamps of callbacks that advance the frame counter.',
    'costsSummary': 'Elapsed JS callback milliseconds; excludes asynchronous raster/compositor/GPU work.',
    'leadingIdleMs': 'Start to first drawing callback start; the whole window when no draws occur.',
    'trailingIdleMs': 'Last drawing callback end to stop; the whole window when no draws occur.',
    'long': 'Durations of observed long tasks starting inside the window; '
            'an empty array is inconclusive when longTaskObserverSupported is false.',
}


def summarize(values: list[float]) -> dict | None:
    ordered = sorted(values)
    if not ordered:
        return None
    return {'n': len(ordered), 'mean': sum(ordered) / len(ordered),
            'p50': ordered[len(ordered) // 2],
            'p95': ordered[min(len(ordered) - 1, int(len(ordered) * .95))],
            'max': max(ordered)}


def summarize_sample(sample: dict) -> dict:
    """Keep whole-window throughput separate from cadence during drawing."""
    duration = sample['endMs'] - sample['startMs']
    if duration <= 0:
        raise ValueError('Motion sample requires a positive performance.now() window')
    gaps = summarize(sample['gaps'])
    rate = sample['draws'] * 1000 / duration
    return {**sample, 'durationMs': duration,
            'costsSummary': summarize(sample['costs']), 'gapsSummary': gaps,
            'wholeWindowDrawRateHz': rate, 'approximateFps': rate,
            'drawingRafCadenceHz': 1000 / gaps['mean'] if gaps and gaps['mean'] > 0 else None,
            'leadingIdleMs': (sample['firstDrawMs'] - sample['startMs']
                              if sample['firstDrawMs'] is not None else duration),
            'trailingIdleMs': (sample['endMs'] - sample['lastDrawMs']
                               if sample['lastDrawMs'] is not None else duration),
            'metricDefinitions': METRIC_DEFINITIONS}


def workspace_asset(route: Route) -> None:
    target = (STATIC / (unquote(urlsplit(route.request.url).path).lstrip('/') or 'index.html')).resolve()
    if target.is_relative_to(STATIC.resolve()) and target.is_file():
        route.fulfill(path=str(target),
                      content_type=mimetypes.guess_type(str(target))[0] or 'application/octet-stream')
    else:
        route.continue_()


def capture_profile(page: Page, args: argparse.Namespace) -> dict:
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.goto(args.base.rstrip('/') + '/#/login')
    expect(page.locator('.folio-flight-scene')).to_be_visible()
    page.wait_for_timeout(1000)
    page.evaluate('startMotionSample()')
    page.wait_for_timeout(args.duration)
    sample = summarize_sample(page.evaluate('stopMotionSample()'))
    sample.update(requestedDurationMs=args.duration, cpuRate=args.cpu_rate,
                  source='workspace-overlay' if args.workspace_assets else 'packaged-http',
                  pageErrors=errors, state=page.evaluate('FolioAtmosphere.getState()'))
    page.screenshot(path=str(args.output / 'login.png'))
    page.click('.display-preferences')
    page.check('input[name="display-motion"][value="paused"]')
    page.click('#display-done')
    frames = page.evaluate('FolioAtmosphere.getState().frames')
    page.wait_for_timeout(650)
    assert page.evaluate('FolioAtmosphere.getState().frames') == frames
    sample['pausedFramesStable'] = True
    assert not errors, errors
    return sample


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', default='http://127.0.0.1:18180')
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--workspace-assets', action='store_true')
    parser.add_argument('--duration', type=int, default=6000)
    parser.add_argument('--cpu-rate', type=int, default=1)
    args = parser.parse_args()
    if urlsplit(args.base).hostname not in {'127.0.0.1', 'localhost', '::1'}:
        parser.error('explicit loopback target required')
    if args.duration <= 0 or args.cpu_rate < 1:
        parser.error('duration must be positive and cpu-rate must be at least 1')
    args.output.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel='msedge')
        context = None
        try:
            context = browser.new_context(viewport={'width': 1440, 'height': 1000},
                                          reduced_motion='no-preference')
            context.add_init_script(INSTRUMENT)
            if args.workspace_assets:
                context.route('**/*', workspace_asset)
            page = context.new_page()
            if args.cpu_rate > 1:
                context.new_cdp_session(page).send('Emulation.setCPUThrottlingRate', {'rate': args.cpu_rate})
            sample = capture_profile(page, args)
            sample['browser'] = browser.version
            (args.output / 'performance.json').write_text(
                json.dumps(sample, ensure_ascii=False, indent=2), encoding='utf-8')
            print(json.dumps({key: value for key, value in sample.items() if key not in {'costs', 'gaps'}},
                             ensure_ascii=False))
        finally:
            try:
                if context is not None:
                    context.close()
            finally:
                browser.close()


if __name__ == '__main__':
    main()
