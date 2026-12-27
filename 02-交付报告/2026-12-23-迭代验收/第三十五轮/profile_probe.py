"""Read-only Edge observations on an isolated loopback teaching instance."""
import json
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import sys
from urllib.parse import urlparse
from zipfile import ZipFile

from playwright.sync_api import sync_playwright, expect

sys.path.insert(0, "tools")
from enterprise_ui_test import STUDENT, login


def observe(browser, base, width, view, mode):
    page = browser.new_page(viewport={"width": width, "height": 920}, reduced_motion="reduce")
    page.set_default_timeout(15000)
    errors = []
    page.on("pageerror", lambda e: errors.append(e.name))
    page.add_init_script("window.calledPrint=0; window.print=()=>++window.calledPrint")
    page.goto(base + "/#/login")
    login(page, STUDENT)
    expect(page.locator(".student-courses tbody tr")).to_have_count(4)
    if mode != "normal":
        response = {"status": 204} if mode == "empty" else {"json": {}}
        page.route("**/api/student/me", lambda route: route.fulfill(**response), times=1)
    with page.expect_response("**/api/student/me") as me, page.expect_response("**/api/student/courses") as data:
        if view == "report":
            page.locator('.study-links a[href="#/student/report"]').click()
        else:
            page.locator(".student-courses .row-link").first.click()
    assert data.value.status == 200 and len(data.value.json()["items"]) == 4
    page.wait_for_timeout(1300)
    visible = page.locator("#transcript" if view == "report" else "#student-course-detail").is_visible()
    can_print = page.locator("#print-report").is_visible()
    if can_print:
        page.locator("#print-report").click()
    text = page.locator("#transcript header p").inner_text() if view == "report" and visible else ""
    sample = dict(width=width, view=view, mode=mode, meStatus=me.value.status, courses=4,
                  content=visible, retry=page.locator("#retry-" + view).is_visible(),
                  errors=errors, printCalls=page.evaluate("window.calledPrint"),
                  onlyClassFallback="".join(text.split()) == "／／未分班")
    page.close()
    return sample


def main():
    base, jar, target = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
    assert urlparse(base).hostname == "127.0.0.1" and not target.exists()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge")
        with ZipFile(jar) as archive:
            ctx = browser.new_context()
            for asset in ("index.html", "app.js", "student-catalog.js", "learning.js", "gradebook.js"):
                assert ctx.request.get(base + "/" + asset).body() == archive.read("BOOT-INF/classes/static/" + asset)
            ctx.close()
        rows = []
        for width in (320, 1280):
            for view in ("report", "detail"):
                for mode in ("normal", "empty", "blank"):
                    rows.append(observe(browser, base, width, view, mode))
                    print(rows[-1], flush=True)
        evidence = dict(utc=datetime.now(timezone.utc).isoformat(), engine=browser.version,
                        jar=sha256(jar.read_bytes()).hexdigest(), rows=rows)
        browser.close()
    target.write_text(json.dumps(evidence, indent=2) + "\n", "utf8")


if __name__ == "__main__":
    main()
