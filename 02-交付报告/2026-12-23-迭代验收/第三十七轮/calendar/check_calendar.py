"""Replay late calendar responses against the local candidate37b static tree only."""
import json
import sys
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
ROOT = (HERE.parents[1] / "assessment/candidate37b/backend/src/main/resources/static").resolve(strict=True)
BASE = "http://calendar.test"
OVERVIEW, COURSES = "/api/campus/overview", "/api/student/courses"
IDENTITY = {
    "role": "STUDENT", "userId": "a", "name": "测试学生",
    "navigation": [
        {"key": name, "label": label, "to": route}
        for name, label, route in (
            ("today", "今日", "/student/today"), ("courses", "课程", "/student/courses"),
            ("grades", "成绩", "/student/grades"), ("campus", "服务", "/campus/home")
        )
    ],
}


def calendar(count):
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    return {"unread": 0, "sessions": [
        {"session_id": f"s{i}", "course_id": f"c{i}", "session_date": tomorrow,
         "course_name": f"示例课程 {i}", "room": "A101", "kind": "CLASS",
         "starts_at": f"{8 + 2 * i:02}:00", "ends_at": f"{9 + 2 * i:02}:00"}
        for i in range(count)
    ]}


def snapshot(page):
    # Measuring an offscreen locator must not scroll it into view.
    return page.evaluate("""async () => {
        await new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)));
        const button = document.querySelector('#retry-letter');
        const b = button.getBoundingClientRect(), body = document.querySelector('.body');
        const clip = body.getBoundingClientRect();
        const hit = document.elementFromPoint(b.x + b.width/2, b.y + b.height/2);
        return {activeId:document.activeElement.id, outline:button.matches(':focus-visible'),
                buttonY:[b.top,b.bottom], bodyY:[clip.top,clip.bottom], scrollTop:body.scrollTop,
                centerVisible:!!hit && button.contains(hit),
                fullyVisible:b.top >= clip.top-0.5 && b.bottom <= clip.bottom+0.5};
    }""")


def replay(browser, width, height, count, retry):
    page = browser.new_page(viewport={"width": width, "height": height}, locale="zh-CN",
                            service_workers="block", reduced_motion="reduce")
    page.set_default_timeout(6000)
    errors, held, calls = [], {}, []
    page.on("pageerror", lambda error: errors.append(str(error)))

    def intercept(route):
        url = urlsplit(route.request.url)
        path = url.path
        if url.hostname != "calendar.test":
            return route.abort()
        if path == "/api/me":
            return route.fulfill(json=IDENTITY, headers={"X-CSRF-Token": "mock"})
        if path in (OVERVIEW, COURSES):
            calls.append(path)
            if retry and path == OVERVIEW and calls.count(path) == 1:
                return route.fulfill(status=503, json={"message": "课历读取失败"})
            held[path] = route
            return
        file = (ROOT / (path.lstrip("/") or "index.html")).resolve()
        if file.is_relative_to(ROOT) and file.is_file():
            return route.fulfill(path=file)
        return route.abort()

    page.route("**/*", intercept)
    try:
        page.goto(BASE + "/#/student/today", wait_until="domcontentloaded")
        expect(page.locator(".notation .sk-row")).to_be_attached()
        if retry:
            button = page.locator("#retry-day")
            expect(button).to_be_visible()
            for _ in range(25):
                if page.evaluate("document.activeElement.id === 'retry-day'"):
                    break
                page.keyboard.press("Tab")
            expect(button).to_be_focused()
            page.keyboard.press("Enter")
            expect(button).to_be_disabled()
            page.wait_for_function("document.activeElement === document.body")
        for _ in range(100):
            if OVERVIEW in held and COURSES in held:
                break
            page.wait_for_timeout(20)
        assert set(held) == {OVERVIEW, COURSES}, calls
        held.pop(COURSES).fulfill(status=503, json={"message": "课程读取失败"})
        expect(page.locator(".notation h4")).to_be_focused()
        page.keyboard.press("Tab")
        expect(page.locator("#retry-letter")).to_be_focused()
        before = snapshot(page)
        assert before["centerVisible"] and before["outline"], before
        held.pop(OVERVIEW).fulfill(json=calendar(count))
        expect(page.locator("[data-day]")).to_have_count(7)
        expect(page.locator(".agenda-row")).to_have_count(count)
        after = snapshot(page)
        assert not errors and calls.count(OVERVIEW) == 1 + int(retry) and calls.count(COURSES) == 1, (errors, calls)
        passed = (after["activeId"] == "retry-letter" and after["outline"]
                  and after["centerVisible"] and after["fullyVisible"])
        return {"width": width, "height": height, "sessions": count, "calendarRetry": retry,
                "before": before, "after": after, "passed": passed}
    finally:
        page.close()


def main():
    files = ("daybook.js", "daybook.css", "student-catalog.js", "index.html")
    report = {
        "candidate": "candidate37b", "started": datetime.now(timezone.utc).isoformat(),
        "sha256": {name: sha256((ROOT / name).read_bytes()).hexdigest() for name in files},
        "cases": [],
    }
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge", headless=True)
        report["edge"] = browser.version
        for width, height, count in ((320, 568, 0), (1280, 720, 0), (320, 920, 4), (1280, 920, 4)):
            for retry in (False, True):
                row = replay(browser, width, height, count, retry)
                report["cases"].append(row)
                print(width, height, count, "retry" if retry else "initial",
                      "PASS" if row["passed"] else "FAIL", row["after"]["buttonY"], flush=True)
        browser.close()
    (HERE / "observations.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return int(any(not case["passed"] for case in report["cases"]))


if __name__ == "__main__":
    sys.exit(main())
