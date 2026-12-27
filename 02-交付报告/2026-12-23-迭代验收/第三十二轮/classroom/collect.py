"""Capture the real login landing and a controlled, read-only retry on a temporary H2 server."""
from datetime import datetime, timezone
from hashlib import sha256
import importlib.metadata
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import traceback
from urllib.parse import urlsplit

sys.dont_write_bytecode = True
for key in list(os.environ):
    if key.upper() not in {"SYSTEMROOT", "WINDIR", "COMSPEC", "PATH", "PATHEXT", "TEMP", "TMP",
                           "USERPROFILE", "LOCALAPPDATA", "JAVA_HOME", "SYSTEMDRIVE", "PROGRAMDATA", "APPDATA",
                           "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMW6432"}:
        del os.environ[key]
sys.path.insert(0, str(Path("tools").resolve()))
from enterprise_ui_test import TEACHER, STUDENT, login
import local_test_server as server
from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
OLD = "004d17db43d10a3858f27690aecb129d30dbdccec4676d33d0602ccccec6f0aa"
PILOT = "fcea7e1c1e934e2c917d969ca7d61c2c59159b80543fa55d8fb658396cce630b"
MARKER = "重试前样本"
ME = "/api/student/me"
COURSES = "/api/student/courses"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def route(page):
    return urlsplit(page.url).fragment


def inspect_view(page):
    return page.evaluate("""() => ({route:location.hash.slice(1), width:innerWidth,
        scrollWidth:document.documentElement.scrollWidth,
        active:document.querySelector('.rail [aria-current=page]')?.textContent})""")


def student(browser, base, folder, version, width):
    page = browser.new_page(viewport={"width":width, "height":920}, locale="zh-CN")
    page.set_default_timeout(15000)
    requests, responses, errors, photos = [], [], [], {}
    page.on("pageerror", lambda _: errors.append(1))

    def shot(label):
        target = folder / f"{width}-{label}.png"
        masks = [page.locator(".userbar:visible"), page.locator(".study-kicker:visible")]
        page.screenshot(path=target, animations="disabled", mask=masks, mask_color="#d5d5d5")
        photos[label] = digest(target)

    def track_request(req):
        path = urlsplit(req.url).path
        if req.method == "GET" and path in (ME, COURSES):
            requests.append(path)

    def track_response(response):
        path = urlsplit(response.url).path
        if response.request.method == "GET" and path in (ME, COURSES):
            responses.append([path, response.status])

    def stage():
        snapshot = dict(view=inspect_view(page), sent=sorted(requests), received=sorted(responses))
        requests.clear()
        responses.clear()
        return snapshot

    page.goto(base + "/#/login")
    page.on("request", track_request)
    page.on("response", track_response)
    with page.expect_response("**/api/auth/login") as signed, page.expect_response("**/api/me") as profile:
        login(page, STUDENT)
    assert signed.value.status == profile.value.status == 200
    assert profile.value.json()["role"] == "STUDENT"
    result = dict(width=width, redirect=signed.value.json()["redirectTo"], role=profile.value.json()["role"])
    grade = page.locator(".results-list")
    rows = grade.locator(".student-courses tbody tr:visible")
    if version == "before":
        expect(page.locator(".daybook .landscape")).to_be_visible()
        expect(page.locator(".daybook .notation")).not_to_have_attribute("aria-busy", "true")
    else:
        expect(rows).to_have_count(4)
    result["landing"] = stage()
    result["landing"]["rows"] = rows.count()
    shot("landing")
    if version == "before":
        page.locator('.daybook a[href="#/student/grades"]').click()
    expect(rows).to_have_count(4)
    result["stepsToGrades"] = int(version == "before")
    result["opened"] = stage()
    original_heading = grade.locator(".study-kicker").inner_text()
    original_rows = rows.all_inner_texts()
    # The clean refresh checks both the actual GET responses and the rendered values.
    with page.expect_response("**"+ME) as student_data, page.expect_response("**"+COURSES) as courses:
        page.reload()
    expect(rows).to_have_count(4)
    identity, items = student_data.value.json(), courses.value.json()["items"]
    heading = grade.locator(".study-kicker").inner_text()
    result["reloaded"] = stage()
    result["sameOnReload"] = original_rows == rows.all_inner_texts() and original_heading == heading
    result["reloaded"]["identity"] = {key: bool(identity[key] and identity[key] in heading)
                                         for key in ("name", "className", "sno")}
    observed = []
    for item in items:
        row = rows.filter(has_text=item["code"])
        score = row.locator(".result-number").inner_text().strip()
        status = row.locator(".chip").inner_text().strip()
        wanted = "—" if item["score"] is None else f'{item["score"]:.1f}'
        assert score == wanted and status == item["statusLabel"]
        observed.append([item["code"], score, status])
    result["gradeRows"] = observed
    counts = grade.locator(".study-breakdown")
    totals = counts.inner_text() if counts.count() else ""
    result["summary"] = totals.splitlines()
    status = page.locator("#student-status")
    status.select_option("FAILED")
    expect(page).to_have_url(base + "/#/student/grades?status=FAILED")
    expect(rows).to_have_count(2)
    expect(rows.locator(".chip")).to_have_text(["未通过", "未通过"])
    result["filtered"] = stage()
    result["filtered"]["rows"] = rows.count()
    search = page.locator("#student-course-search")
    search.fill(next(item["name"] for item in items if item["code"] == "PY-301"))
    expect(rows).to_have_count(1)
    expect(rows.first).to_contain_text("PY-301")
    result["narrowed"] = stage()
    result["narrowed"].update(rows=rows.count(), score=rows.locator(".result-number").inner_text())
    if totals:
        assert totals == counts.inner_text()
        shot("filter")
    search.fill("")
    expect(rows).to_have_count(2)
    status.select_option("ALL")
    expect(page).to_have_url(base + "/#/student/grades")
    expect(rows).to_have_count(4)
    result["all"] = stage()
    result["all"]["rows"] = rows.count()

    if version != "before":
        # Install a marker only in one browser response. The database is unchanged.
        def marked_response(intercept):
            original = intercept.fetch()
            assert original.status == 200
            content = original.json()
            content["items"][0]["name"] = MARKER
            intercept.fulfill(response=original, json=content)

        pattern = "**"+COURSES
        page.route(pattern, marked_response, times=1)
        page.locator("#refresh-grades").click()
        expect(rows.filter(has_text=MARKER)).to_have_count(1)
        result["marked"] = stage()
        page.route(pattern, lambda r: r.fulfill(status=503, json={"message":"课程暂不可用"}), times=1)
        with page.expect_response("**"+ME) as me:
            page.locator('.rail a[href="#/student/courses"]').click()
        assert me.value.status == 200
        retry = page.locator("#retry-stu")
        expect(retry).to_be_visible()
        result["error"] = stage()
        shot("error")
        # Both one-shot response overrides are exhausted at this point.
        retry.click()
        books = page.locator(".reading-desk .student-courses tbody tr:visible")
        expect(books).to_have_count(4)
        result["retry"] = stage()
        displayed = books.locator("button[data-choose] b").all_inner_texts()
        result["retry"].update(rows=books.count(), stale=displayed.count(MARKER),
                               realNames=sum(item["name"] in displayed for item in items))
        shot("retry")
    page.locator('.rail a[href="#/student/today"]').click()
    expect(page.locator(".daybook .landscape")).to_be_visible()
    expect(page.locator(".daybook .notation")).not_to_have_attribute("aria-busy", "true")
    expect(page.locator('.daybook a[href="#/student/grades"]')).to_have_text("学期成绩")
    result["today"] = stage()
    result.update(photos=photos, errors=len(errors))
    page.close()
    print(version, width, result["landing"]["view"]["route"], result.get("retry", {}).get("stale"), flush=True)
    return result


def teacher(browser, base, folder):
    page = browser.new_page(viewport={"width":1280, "height":920}, locale="zh-CN")
    events = []
    page.goto(base + "/#/login")

    def capture(response):
        endpoint = urlsplit(response.url).path
        if endpoint in ("/api/teacher/gradebook", "/api/campus/overview"):
            events.append([endpoint, response.status])

    page.on("response", capture)
    with page.expect_response("**/api/me") as profile:
        login(page, TEACHER)
    queue = page.locator("#queue .board-queue li:visible")
    expect(queue.first).to_be_visible()
    image = folder / "queue.png"
    page.locator("#queue-section").screenshot(path=image, animations="disabled")
    result = dict(role=profile.value.json()["role"], route=route(page), received=sorted(events),
                  rows=queue.count(), photo=digest(image))
    page.close()
    return result


def main(version, jar, target):
    expected = {"before":OLD, "pilot":PILOT}
    build = expected.get(version) or json.loads((HERE.parent/"rebuild.json").read_text("utf8"))["jarSha256"]
    assert version in ("before", "pilot", "after")
    assert digest(jar) == build and not target.exists()
    if version == "after":
        assert build not in expected.values()
    server.assert_runtime_fixture_free(jar)
    fixture = digest(server.FIXTURE)
    with TemporaryDirectory(dir=target.parent) as temp:
        folder = Path(temp) / "observation"
        folder.mkdir()
        with server.test_server(jar=jar, verification_fixture=True) as base, sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge")
            data = dict(version=version, jar=build, script=digest(Path(__file__)), fixture=fixture,
                        browser=browser.version, db="H2", engine="msedge", utc=datetime.now(timezone.utc).isoformat(),
                        playwright=importlib.metadata.version("playwright"),
                        students=[student(browser, base, folder, version, w) for w in (320,1280)])
            if version == "after":
                data["teacher"] = teacher(browser, base, folder)
            browser.close()
        assert digest(jar) == build and digest(server.FIXTURE) == fixture
        raw = json.dumps(data, ensure_ascii=False, indent=2)
        assert all(value not in raw for value in [TEACHER[0], STUDENT[0], "Authorization", "127.0.0.1"])
        (folder/"evidence.json").write_text(raw+"\n", encoding="utf8", newline="\n")
        folder.rename(target)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 4:
        raise SystemExit("Supply before|pilot|after JAR NEW_DIRECTORY. Do not use -O")
    try:
        main(sys.argv[1], Path(sys.argv[2]).resolve(), Path(sys.argv[3]).resolve())
    except Exception as exc:
        print(type(exc).__name__, [(f.name, f.lineno) for f in traceback.extract_tb(exc.__traceback__)
                                   if Path(f.filename).resolve() == Path(__file__).resolve()])
        sys.exit(1)
