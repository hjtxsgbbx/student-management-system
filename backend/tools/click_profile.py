"""Measure real clicks in the local teaching fixture. Times use the page clock.

Run from backend with --jar PATH --output target/clicks.json --rounds 2.
The output is diagnostic. Timing depends on machine load and viewport.
"""
import argparse
import json
import os
from pathlib import Path

from playwright.sync_api import sync_playwright

from local_test_server import JAR, test_server


SERVICES = {
    'teacher': 'timetable attendance weights reviews attempts exams enroll alerts notices',
    'student': 'timetable enroll attendance exams weights reviews attempts transcript notices',
    'admin': 'staff terms handoff directory alerts timetable exams enroll attendance reviews attempts transcript notices',
}


# Record separately when data mounts, the route overlay clears, and entry
# animations end. Frame gaps are rAF intervals, not hardware presentation FPS.
PROBE = r"""
target => {
  const result = window.clickSample = {};
  const tasks = [];
  const observer = new PerformanceObserver(list => tasks.push(...list.getEntries()));
  observer.observe({type:'longtask'});
  document.addEventListener('click', () => {
    const start = performance.now();
    let last = start, worst = 0;
    function frame() {
      const now = performance.now();
      const ms = Math.round(now - start);
      worst = Math.max(worst, now - last);
      last = now;
      const panel = document.querySelector(target);
      if (panel && result.mount == null) result.mount = ms;
      if (panel && !document.querySelector('html.turning-page,.course-flight')) {
        result.clear ??= ms;
        if (!document.getAnimations().some(a => a.id.startsWith('shan-'))) {
          const calls = performance.getEntriesByType('resource').filter(
            r => r.startTime >= start && r.initiatorType === 'fetch');
          result.requests = calls.map(r => [new URL(r.name).pathname,
            Math.round(r.startTime-start), Math.round(r.duration)]);
          result.gap = Math.round(worst);
          result.long = tasks.concat(observer.takeRecords()).filter(t => t.startTime >= start-1)
            .map(t => Math.round(t.duration));
          observer.disconnect();
          result.end = ms;
          return;
        }
      }
      requestAnimationFrame(frame);
    }
    requestAnimationFrame(frame);
  }, {capture:true, once:true});
}
"""


def profile(page, role, samples, rounds):
    def click(label, selector, target):
        source = page.locator(selector).first
        source.wait_for()
        source.scroll_into_view_if_needed()
        page.evaluate(PROBE, target)
        source.click()
        page.wait_for_function('window.clickSample.end != null', timeout=6000)
        sample = page.evaluate('window.clickSample')
        assert not page.locator('#edu-retry, #retry-ws, #retry-sheet, #retry-overview').count()
        samples.append(dict(role=role, action=label, **sample))
        print(role, label, sample['mount'], sample['clear'], sample['end'], sample['gap'],
              sample['requests'], flush=True)

    def nav(path):
        return f'.rail :is([data-nav="#/{path}"],[href="#/{path}"])'

    def dialog(label, trigger, target):
        click(label, trigger, target)
        page.locator(target).first.wait_for()
        page.keyboard.press('Escape')
        page.wait_for_selector('dialog[open]', state='hidden')

    board = '.board-queue a'
    desk = '.sheet-panel'
    courses = '.course-card'
    if role == 'teacher':
        page.wait_for_selector(board)
        dialog('preferences', '.display-preferences', '#display-done')
        dialog('search', '.quick-jump', '#command-query')
        click('compare', '[data-board-view=compare]', '#queue[data-view=compare]')
        click('tasks', '[data-board-view=list]', '#queue[data-view=list]')
        click('published', '[data-mode=published]', '[data-mode=published][aria-pressed=true]')
        click('all', '[data-mode=all]', '[data-mode=all][aria-pressed=true]')
        entries = page.locator(board).evaluate_all('rows => rows.map(row => row.hash)')
        assert any('group=' in url for url in entries), 'Missing class links on the board'
        for _ in range(rounds):
            for index, url in enumerate(entries):
                group = url.partition('group=')[2]
                click('queue-' + str(index), f'{board}[href="{url}"]', desk if group else '#bulk-empty')
                if group:
                    assert page.locator('#group-select').input_value() == group
                click('dashboard', nav('teacher/dashboard'), board)
            click('resume', '#resume-sheet', desk)
            click('analysis', '#toggle-analysis', '#sheet-analysis:not([hidden])')
            click('close-analysis', '#toggle-analysis', '#sheet-analysis[hidden]')
            dialog('bulk', '#bulk-top', '#b-class')
            dialog('paste', '#paste-scores', '#paste-data')
            dialog('individual', '#focus-entry', '#rapid-cancel')
            dialog('publish-prompt', '#ws-confirm', '#publish-cancel')
            click('members', '[data-tab=members]', '.member-table')
            click('scores', '[data-tab=scores]', desk)
            click('overview', '[data-tab=overview]', '#course-overview')
            click('class-link', '.class-progress-row', desk)
            click('courses', nav('teacher/courses'), courses)
            dialog('new-course', '#new-course', '#c-code')
            dialog('batch-courses', '#batch-courses', '#batch-input')
            dialog('cover', '[data-edit-cover]', '#cover-cancel')
            dialog('delete-course-prompt', '[data-catalog-delete]', '#d-cancel')
            click('jacket', '.course-card h3 a', '#course-overview')
            click('catalog-return', nav('teacher/courses'), courses)
            click('list', '[data-catalog-view=list]', '.course-list')
            click('course-row', '.course-list .row-link', '#course-overview')
            click('list-return', nav('teacher/courses'), '.course-list')
            click('cards', '[data-catalog-view=cards]', courses)
            click('dashboard', nav('teacher/dashboard'), board)
        click('classes', nav('teacher/classes'), '.class-details')
        dialog('rename', '#rename-class', '#cls-cancel')
        dialog('import', '#import-students', '#directory-import-text')
        dialog('create-student', '#add-student', '#stu-sno')
        dialog('transfer', '[data-transfer-student]', '#directory-transfer-class')
        dialog('remove-prompt', '[data-del-student]', '#ds-cancel')
        click('audit', nav('teacher/audit'), '#audit-results:not([data-state=loading])')
    elif role == 'student':
        page.wait_for_selector('.results-list .row-link')
        click('courses', nav('student/courses'), '.reading-desk .row-link')
        dialog('reader', '#open-volume', '.book-reader[open] .folio')
        click('detail', '.reading-desk .row-link', '#student-course-detail')
        click('back', '.back-link', '.reading-desk .row-link')
        click('grades', nav('student/grades'), '.results-list .row-link')
        click('result-detail', '.results-list .row-link', '#student-course-detail')
        click('back-grades', '.back-link', '.results-list .row-link')
        click('report', 'a[href="#/student/report"]', '#transcript')
        click('today', nav('student/today'), '#sail')
    else:
        page.wait_for_selector('.edu-hero')
        click('roster', nav('campus/roster'), '.class-details')

    click('account', '.userbar', '#session-list[data-state=ready]')
    home = '.service-index' if role == 'student' else '.edu-hero'
    click('home', nav('campus/home'), home)
    if role != 'student':
        page.click('.service-toggle')
    links = page.locator('.edu-side-link').evaluate_all('rows => rows.map(row => row.hash)')
    missing = {'#/campus/' + name for name in SERVICES[role].split()} - set(links)
    assert not missing, (role, missing)
    for url in dict.fromkeys(links):
        if not url.startswith('#/campus/') or url.endswith('/home'):
            continue
        tab = url.split('/')[-1]
        if role != 'student' and not page.locator('#staff-services:visible').count():
            page.click('.service-toggle')
        click(tab, f'.edu-side-link[href="{url}"]',
              f'.edu[data-area="{tab}"] #campus-view > :not(.edu-empty[role=status])')
        if role == 'student':
            click('home', nav('campus/home'), home)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jar', type=Path, default=JAR)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--rounds', type=int, default=1)
    parser.add_argument('--width', type=int, default=1210)
    parser.add_argument('--roles', nargs='+', choices=('teacher', 'student', 'admin'),
                        default=['teacher', 'student', 'admin'])
    args = parser.parse_args()
    if args.rounds < 1 or args.width < 1:
        parser.error('--rounds and --width must be positive')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    samples, errors = [], []
    with test_server(verification_fixture=True, jar=args.jar.resolve()) as base, sync_playwright() as pw:
        browser = pw.chromium.launch(channel=os.environ.get('SMS_BROWSER_CHANNEL', 'msedge'))
        try:
            for role in args.roles:
                page = browser.new_page(viewport={'width': args.width, 'height': 768},
                                        reduced_motion='no-preference')
                page.set_default_timeout(5000)
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(base, wait_until='networkidle')
                page.click('#fill-' + role)
                page.click('#login-btn')
                profile(page, role, samples, args.rounds)
                page.close()
        finally:
            args.output.write_text(json.dumps(samples, indent=2), encoding='utf-8')
            browser.close()
        assert not errors, errors
    print(f'{len(samples)} measured clicks, {len({(s["role"], s["action"]) for s in samples})} role/action pairs')


if __name__ == '__main__':
    main()
