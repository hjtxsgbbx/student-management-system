"""Run request-order regressions offline with real application assets."""
import mimetypes
from pathlib import Path
from urllib.parse import unquote, urlsplit

import pytest

import e2e_test
import interaction_ui_test as interactions
from e2e_test import browser  # noqa: F401

STATIC = Path(__file__).resolve().parents[1] / "src/main/resources/static"
ORIGIN = "http://interaction-regression.invalid"


@pytest.mark.parametrize("delay_ms", [0, 500])
@pytest.mark.parametrize("scenario", [
    interactions.test_request_progress_does_not_claim_completion,
    interactions.test_course_response_preserves_keyboard_selection,
    interactions.test_page_completion_does_not_destroy_open_command_panel,
], ids=["pending-progress", "keyboard-selection", "page-and-panel"])
def test_course_request_handshakes_survive_delayed_fetch(browser, monkeypatch, scenario, delay_ms):
    monkeypatch.setattr(e2e_test, "BASE", ORIGIN)
    monkeypatch.setattr(interactions, "BASE", ORIGIN)
    context = browser.new_context(viewport={"width": 1440, "height": 900})
    context.add_init_script("""const originalFetch = window.fetch;
      window.fetch = (...args) => String(args[0]).includes('/api/teacher/courses')
        ? new Promise(resolve => setTimeout(resolve, DELAY)).then(() => originalFetch(...args))
        : originalFetch(...args);""".replace("DELAY", str(delay_ms)))
    identity = {"role": "TEACHER", "name": "教师甲", "navigation": [
        {"key": "courses", "label": "我的课程", "to": "/teacher/courses"},
        {"key": "directory", "label": "班级目录", "to": "/teacher/classes"},
    ]}
    payloads = {
        "/api/auth/login": {"user": identity, "redirectTo": "/teacher/dashboard"},
        "/api/me": identity,
        "/api/auth/options": {"demoMode": True, "selfRegistrationEnabled": True,
                              "minPasswordLength": 15, "maxPasswordLength": 128},
        "/api/teacher/gradebook": {"groups": []},
        "/api/teacher/courses": {"items": []},
    }

    def respond(route):
        parsed = urlsplit(route.request.url)
        if parsed.netloc != urlsplit(ORIGIN).netloc:
            route.abort()
            return
        if parsed.path.startswith("/api/"):
            if parsed.path in payloads:
                route.fulfill(json=payloads[parsed.path], headers={"X-CSRF-Token": "offline-proof"})
            else:
                route.fulfill(status=404, json={"message": "Unexpected offline API"})
            return
        relative = unquote(parsed.path).lstrip("/") or "index.html"
        target = (STATIC / relative).resolve()
        if target.is_relative_to(STATIC.resolve()) and target.is_file():
            route.fulfill(path=str(target), content_type=mimetypes.guess_type(str(target))[0]
                          or "application/octet-stream")
        else:
            route.fulfill(status=404)

    context.route("**/*", respond)
    page = context.new_page()
    page.set_default_timeout(5000)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    try:
        scenario(page)
        assert not errors, errors
    finally:
        context.close()
