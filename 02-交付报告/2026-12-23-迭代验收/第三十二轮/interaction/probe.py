"""Trace which screen owns an input event during a courses deep link. Run in backend."""
from datetime import datetime, timezone
from hashlib import sha256
from importlib.metadata import version
import json
import os
from pathlib import Path
import sys
from uuid import uuid4

from playwright.sync_api import sync_playwright, expect

sys.path.insert(0, str(Path("tools").resolve()))
from local_test_server import assert_runtime_fixture_free, test_server
from run_all_tests import test_environment

CAPTURE = """
window.observedSearch = [];
document.addEventListener('input', event => {
  if (event.target.id !== 'student-course-search') return;
  window.observedSearch.push({
    view: event.target.closest('[data-page]')?.dataset.page || '',
    courses: !!document.querySelector('#open-volume'),
    route: location.hash.split('?')[0],
    matches: event.target.value.startsWith('不可能命中的课程')
  });
}, true);
"""


def observe(browser, base, guarded):
    from e2e_test import STUDENT, login
    with browser.new_context(viewport={"width": 1440, "height": 900}) as context:
        page = context.new_page()
        page.set_default_timeout(10000)
        page.add_init_script(CAPTURE)
        login(page, STUDENT)
        page.goto(base + "/#/student/courses")
        field = "#student-course-search"
        if guarded:
            field = '[data-page="student-courses"] ' + field
        marker = "不可能命中的课程" + uuid4().hex
        page.fill(field, marker)
        button = page.locator("#open-volume")
        expect(button).to_be_attached()
        events = page.evaluate("window.observedSearch")
        retained = page.locator("#student-course-search").input_value() == marker
        disabled = button.is_disabled()
        if guarded:
            assert retained and disabled
            page.keyboard.press("Control+k")
            query = page.locator("#command-query")
            query.fill("翻阅成绩")
            expect(page.locator(".command-empty")).to_be_visible()
            query.press("Enter")
            expect(query).to_be_focused()
            page.keyboard.press("Escape")
            page.click("#student-clear-search")
            expect(button).to_be_enabled()
            page.keyboard.press("Control+k")
            query.fill("翻阅成绩")
            query.press("Enter")
            expect(page.locator(".book-reader")).to_be_visible()
        return dict(guarded=guarded, events=events, retained=retained, disabled=disabled)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 3:
        raise SystemExit("probe.py JAR NEW_JSON")
    jar, out = [Path(n).resolve() for n in sys.argv[1:]]
    assert_runtime_fixture_free(jar)
    assert not out.exists()
    data = dict(jar=digest(jar), script=digest(Path(__file__)), playwright=version("playwright"),
                started=datetime.now(timezone.utc).isoformat(), runs=[])
    with test_server(verification_fixture=True, jar=jar, env=test_environment()) as base, sync_playwright() as pw:
        os.environ["SMS_BASE_URL"] = base
        browser = pw.chromium.launch(channel="chromium")
        data["browser"] = browser.version
        for step in range(24):
            row = observe(browser, base, bool(step % 2))
            data["runs"].append(row)
            print(step, row, flush=True)
        browser.close()
    assert digest(jar) == data["jar"]
    with out.open("x", encoding="utf8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
