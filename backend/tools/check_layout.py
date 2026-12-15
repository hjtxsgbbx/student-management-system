"""Inspect key screens at six widths on a private, seeded application."""
import argparse
import os
from pathlib import Path

from playwright.sync_api import sync_playwright

from local_test_server import BACKEND, test_server
from verify_mysql import check_jar

WIDTHS = (1440, 1366, 1280, 768, 390, 320)
TEACHER = (
    ('board', 'teacher/dashboard', '#resume-sheet'),
    ('sheet', 'teacher/courses/crs_01?group=grp_01a', '#ws-save'),
    ('locked', 'teacher/courses/crs_03?group=grp_03a', '#export-sheet'),
    ('classes', 'teacher/classes', '#stu-search'),
    ('courses', 'teacher/courses', '#catalog-sort'),
    ('overview', 'teacher/courses/crs_01?view=overview', '#course-groups'),
    ('members', 'teacher/courses/crs_01?view=members', '[data-remove]'),
    ('audit', 'teacher/audit', '#audit-results[aria-busy=false]'),
    ('account', 'account/security', '#session-list[data-state=ready]'),
)
STUDENT = (
    ('today', 'student/today', '#sail'),
    ('student-books', 'student/courses', '.volume-cover'),
    ('grades', 'student/grades', '#student-course-search'),
    ('report', 'student/report', '#transcript'),
    ('course', 'student/courses/crs_03', '#detail-score'),
)
CAMPUS = {
    'admin': 'home staff terms handoff directory alerts notices timetable exams enroll attendance reviews attempts transcript',
    'teacher': 'home timetable attendance weights reviews attempts exams enroll alerts notices',
    'student': 'home timetable enroll attendance exams weights reviews attempts transcript notices',
}
ADMIN = (('admin-roster', 'campus/roster', '#import-students'),
         ('admin-security', 'account/security', '#session-list[data-state=ready]'))
# Check containers as well as the document. A clipped toolbar can hide a
# control even when the outer page has no scrollbar.
OVERFLOW = """() => {
 const issues = Array.from(document.querySelectorAll(
    'body,#app,.body,.body-inner,.panel,.topbar,.footbar,.rail,.board-toolbar,' +
    '.sheet-tools,.score-review,.study-filters,.scholar-head,.student-courses,button,.login-wrap,.edu,#campus-view,.edu-card'
)).filter(el => el.clientWidth && el.scrollWidth > el.clientWidth + 2 &&
    !['auto', 'scroll'].includes(getComputedStyle(el).overflowX)
).map(el => [el.id || el.className, el.clientWidth, el.scrollWidth]);
 const root = document.scrollingElement;
 if (document.querySelector('.shell') && root.scrollHeight > root.clientHeight + 2)
   issues.push(['document scrolls outside workspace', root.clientHeight, root.scrollHeight]);
 return issues;
}"""


def capture(page, name, output, failures):
    page.evaluate('document.fonts.ready')
    for width in WIDTHS:
        page.set_viewport_size({'width': width, 'height': 820})
        page.evaluate('new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve())))')
        page.screenshot(path=output / f'{name}-{width}.png', animations='disabled')
        for issue in page.evaluate(OVERFLOW):
            failures.append(f'{name} at {width}px: {issue}')
    page.set_viewport_size({'width': WIDTHS[0], 'height': 820})
    print(f'Checked {name}: {WIDTHS}', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jar', type=Path, required=True)
    parser.add_argument('--output', type=Path, default=BACKEND / 'target/layout')
    args = parser.parse_args()
    jar = args.jar.resolve()
    check_jar(jar)
    args.output.mkdir(parents=True, exist_ok=True)
    failures = []
    with test_server(verification_fixture=True, jar=jar) as base, sync_playwright() as pw:
        browser = pw.chromium.launch(channel=os.environ.get('SMS_BROWSER_CHANNEL', 'msedge'))
        for role, routes in [('teacher', TEACHER), ('student', STUDENT), ('admin', ADMIN)]:
            page = browser.new_page(viewport={'width': WIDTHS[0], 'height': 820}, reduced_motion='reduce')
            page.on('pageerror', lambda error: failures.append(str(error)))
            page.on('response', lambda r: failures.append(f'{r.status} {r.url}') if r.status >= 400 else None)
            page.goto(base + '/#/login')
            page.wait_for_selector('#fill-' + role)
            if role == 'teacher':
                capture(page, 'login', args.output, failures)
            page.click('#fill-' + role)
            page.click('#login-btn')
            page.wait_for_selector('.rail')
            for name, route, ready in routes:
                page.goto(base + '/#/' + route)
                page.wait_for_selector(ready)
                capture(page, name, args.output, failures)
            for tab in CAMPUS[role].split():
                page.goto(base + '/#/campus/' + tab)
                page.wait_for_selector(f'.edu[data-area="{tab}"]')
                page.wait_for_function("""() => {
                    const view = document.querySelector('#campus-view');
                    return view?.innerText.length > 0 && !view.innerText.startsWith('正在读取');
                }""")
                if page.locator('#edu-retry').count():
                    failures.append(f'{role}/{tab} failed to load')
                capture(page, f'{role}-{tab}', args.output, failures)
            page.close()
        browser.close()
    if failures:
        raise SystemExit('\n'.join(failures))
    print(f'PASS: {1 + len(TEACHER) + len(STUDENT) + len(ADMIN) + sum(len(t.split()) for t in CAMPUS.values())} views x {len(WIDTHS)} widths; no detected overflows, HTTP or page errors')


if __name__ == '__main__':
    main()
