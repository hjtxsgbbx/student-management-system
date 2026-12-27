"""Run in backend with the frozen JAR and an unused output directory."""
from datetime import datetime, timezone
from hashlib import sha256
import importlib.metadata
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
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

BUILD = "004d17db43d10a3858f27690aecb129d30dbdccec4676d33d0602ccccec6f0aa"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def photograph(section, output, name, masks=()):
    where = output / (name + ".png")
    section.screenshot(path=where, animations="disabled", mask=list(masks), mask_color="#d5d5d5")
    return digest(where)


def visit(browser, base, output, role):
    page = browser.new_page(locale="zh-CN", viewport={"width":1440, "height":1440})
    page.set_default_timeout(15000)
    errors, gets = [], []
    page.on("pageerror", lambda _: errors.append(1))

    def observe(response):
        path = urlsplit(response.url).path
        if path.startswith("/api/") and response.request.method == "GET":
            gets.append([path, response.status])

    page.goto(base + "/#/login")
    page.on("response", observe)
    with page.expect_response(lambda r: r.url.endswith("/api/me")) as profile:
        login(page, TEACHER if role == "TEACHER" else STUDENT)
    assert profile.value.status == 200 and profile.value.json()["role"] == role
    result = dict(role=role)
    if role == "TEACHER":
        expect(page.locator("#queue .board-queue li").first).to_be_visible()
        result["progressRows"] = page.locator("#queue .board-queue li:visible").count()
        result["shot"] = photograph(page.locator("#queue-section"), output, "teacher")
    else:
        expect(page.locator(".daybook .landscape")).to_be_visible()
        expect(page.locator(".daybook .notation")).not_to_have_attribute("aria-busy", "true")
        link = page.locator('.daybook a[href="#/student/grades"]')
        expect(link).to_have_text("学期成绩")
        result["gradeTable"] = page.locator(".student-courses:visible").count()
        result["reminder"] = link.inner_text()
        result["shot"] = photograph(page.locator(".daybook .after"), output, "today")
    result.update(route=urlsplit(page.url).fragment, gets=gets.copy())
    if role == "STUDENT":
        gets.clear()
        with page.expect_response(lambda r: r.url.endswith("/api/student/me")) as student:
            link.click()
        rows = page.locator(".results-list .student-courses tbody tr:visible")
        expect(rows.first).to_be_visible()
        statuses = rows.locator(".chip:visible").all_inner_texts()
        heading = page.locator(".results-list .study-kicker")
        expect(heading).to_be_visible()
        affiliation = student.value.json().get("className") or student.value.json().get("classLabel")
        result["followUp"] = dict(route=urlsplit(page.url).fragment, gets=gets.copy(),
                                  count=rows.count(), statuses=statuses,
                                  affiliation=bool(affiliation and affiliation in heading.inner_text()),
                                  shot=photograph(page.locator(".results-list"), output, "grades", [heading]))
    result["errors"] = len(errors)
    print(role, result["route"], result["gets"], flush=True)
    if "followUp" in result:
        follow = result["followUp"]
        print(follow["route"], follow["gets"], follow["count"], follow["affiliation"], flush=True)
    page.close()
    return result


def main(jar, target):
    assert not target.exists() and digest(jar) == BUILD
    server.assert_runtime_fixture_free(jar)
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        app = Path(shutil.copyfile(jar, Path(temp) / "app.jar"))
        folder = Path(temp) / "capture"
        folder.mkdir()
        assert digest(app) == BUILD
        fixture = digest(server.FIXTURE)
        with server.test_server(jar=app, verification_fixture=True) as base, sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge")
            evidence = dict(jar=BUILD, fixture=fixture, script=digest(Path(__file__)), engine="msedge",
                            browser=browser.version, playwright=importlib.metadata.version("playwright"),
                            utc=datetime.now(timezone.utc).isoformat(timespec="seconds"), db="H2",
                            teacher=visit(browser,base,folder,"TEACHER"),
                            student=visit(browser,base,folder,"STUDENT"))
            browser.close()
        assert digest(app) == digest(jar) == BUILD and digest(server.FIXTURE) == fixture
        data = json.dumps(evidence,ensure_ascii=False,indent=2)
        assert all(item not in data for item in [TEACHER[0],STUDENT[0],"127.0.0.1","Authorization"])
        (folder/"evidence.json").write_text(data+"\n","utf8",newline="\n")
        folder.rename(target)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv)!=3:
        raise SystemExit("Use Python 3.12 without -O. Supply JAR NEW_DIRECTORY")
    try:
        main(*(Path(x).resolve() for x in sys.argv[1:]))
    except Exception as exc:
        trace = [(f.name,f.lineno) for f in traceback.extract_tb(exc.__traceback__) if f.filename==__file__]
        raise SystemExit(f"FAIL {type(exc).__name__}, {trace}") from None
