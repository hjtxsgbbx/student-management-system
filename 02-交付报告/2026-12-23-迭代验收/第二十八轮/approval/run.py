"""Collect one version from the backend directory. No external services or existing database."""
from datetime import datetime, timezone
from pathlib import Path
import json
import os
import shutil
import sys
import tempfile
import traceback
from urllib.parse import parse_qs, urlsplit

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(Path.cwd() / "tools"))
import local_test_server as server
from enterprise_ui_test import login
from playwright.sync_api import expect, sync_playwright
from sample import ADMIN, COURSE, DECOY, INVALID, NAME, ROOM, TARGET, arrange, digest
from verify import CURRENT, LEGACY, hashes, sha

HISTORY = "/api/campus/history"
DRAFT = "另附教学要求"


def button(view, name):
    return view.get_by_role("button", name=name, exact=True)


def exercise(page, cases, folder, legacy):
    june, may, april, march = cases
    width = page.viewport_size["width"]
    print("Edge", width, flush=True)
    history, events, images = [], [], {}
    page.on("request", lambda r: history.append(r.method) if urlsplit(r.url).path == HISTORY else None)
    rows = page.locator("article.ac-request")
    finder = page.locator("[data-find-approved]")
    jump = page.locator("[data-jump-approved]")
    status = page.locator("[data-approved-count]")
    note = rows.locator("textarea[name=note]")
    refresh = page.locator(".ac-refresh")
    press = page.keyboard.press

    def reach(control, backwards=False):
        expect(control).to_be_visible()
        for _ in range(65):
            if control.evaluate("e=>e===document.activeElement"):
                return
            press("Shift+Tab" if backwards else "Tab")
        raise AssertionError("unreachable by keyboard")

    def row(case):
        return rows.filter(has_text=case.label)

    def capture(element, name):
        path = folder / f"{width}-{name}.png"
        masks = [element.locator("small")] if name == "focus" else []
        element.screenshot(path=path, animations="disabled", mask=masks, mask_color="#677783")
        images[path.name] = sha(path)

    def lookup(case, action="enter"):
        trigger = button(row(case), "查创建记录")
        expect(trigger).to_be_focused()
        expect(trigger).to_be_in_viewport()
        expect(page.locator("dialog[open]")).to_have_count(0)
        assert trigger.evaluate("e=>e.matches(':focus-visible')")
        if len(events) == 1 and width == 320:
            capture(row(case), "focus")
        term, address = finder.input_value(), page.url
        with page.expect_response(lambda r: urlsplit(r.url).path == HISTORY) as pending:
            press("Enter")
        reply = pending.value
        query = parse_qs(urlsplit(reply.url).query, keep_blank_values=True)
        assert query == {"kind": ["creationApplication"], "q": [case.app]}
        assert reply.request.method == "GET" and reply.status == 200
        [record] = reply.json()["rows"]
        assert record["applicationId"] == case.app and record["requestId"] == case.request
        assert record["sessionIds"] == case.scheduled
        dialog = page.locator("dialog[data-creation-record][open]")
        expect(button(dialog, "关闭")).to_be_focused()
        for text in (case.app, case.request, "批准补课"):
            expect(dialog).to_contain_text(text)
        press("Escape")
        expect(dialog).to_have_count(0)
        expect(trigger).to_be_focused()
        expect(trigger).to_be_in_viewport()
        expect(finder).to_have_value(term)
        assert page.url == address and page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        events[-1]["hits"].append(dict(action=action, label=case.label, sent=digest(query["q"][0]),
                                       application=digest(record["applicationId"]), approval=digest(record["requestId"]),
                                       sessions=list(map(digest, record["sessionIds"])), status=reply.status, returned=True))

    def search(term, count, first=None, *, page_no=1, invalid=False, retained=False):
        if not retained:
            reach(finder, True)
            press("Control+a")
            if term.isascii() and not term.startswith("#"):
                for key in term:
                    press(key)
            else:
                page.keyboard.insert_text(term)
        expect(finder).to_be_focused()
        expect(finder).to_have_value(term)
        expected = f"本页匹配 {count} 条" if count else "本页没有匹配的已通过补课"
        if invalid:
            expected = "日期无效，请输入八位数字或 YYYY-MM-DD"
        expect(status).to_have_text(expected)
        if count:
            expect(jump).to_be_enabled()
        else:
            expect(jump).to_be_disabled()
        if not legacy:
            expect(finder).to_have_attribute("aria-invalid", str(invalid).lower())
        for direction in ("prev", "next"):
            expect(page.locator(f"[data-{direction}-approved]")).to_have_count(max(0, count - 1))
        if not events or (width == 320 and term == "20970511"):
            capture(page.locator(".ac-finder"), "date" if not events else "compact")
        events.append(dict(page=page_no, term=term if term != april.course else digest(term),
                           status=status.inner_text(), disabled=jump.is_disabled(),
                           invalid=finder.get_attribute("aria-invalid"), hits=[]))
        before = len(history)
        press("Enter")
        if first:
            lookup(first)
        else:
            expect(finder).to_be_focused()
            expect(page.locator("dialog[open]")).to_have_count(0)
            assert len(history) == before

    reach(button(page, "全部教务"))
    press("Enter")
    reach(page.locator("dialog[open] #staff-services").get_by_role("link", name="教务申请", exact=True))
    press("Enter")
    expect(page.locator(".ac-desk nav [aria-current=page]")).to_be_focused()
    expect(rows).to_have_count(25)
    expect(status).to_have_text("本页匹配 3 条")
    if not legacy:
        expect(finder).to_have_attribute("aria-describedby", "ac-find-hint")
        hint = page.locator("#ac-find-hint")
        expect(hint).to_be_visible()
        expect(hint).to_contain_text("只查课程名或编号时，在开头加 #")
    expect(button(page, "查创建记录")).to_have_count(3)
    expect(row(june)).to_contain_text(ROOM)
    expect(row(may)).to_contain_text(COURSE)
    reach(finder)
    search(TARGET, 2 if legacy else 1, june if legacy else may)
    search("20970511", 0 if legacy else 1, None if legacy else may)
    search(DECOY, 3 if legacy else 0, june if legacy else None)
    search(INVALID, 3 if legacy else 0, june if legacy else None, invalid=not legacy)
    search("2097-12-29", 0)
    search("2097-04-06", 1, april)
    search("2097-06-15", 1, june)
    search("20970229", 0, invalid=not legacy)
    search("20970406", 0 if legacy else 1, None if legacy else april)
    search("#" + DECOY, 0 if legacy else 3, None if legacy else june)
    search("明德楼 302", 2 if legacy else 0, june if legacy else None)
    search("look-28b", 1, april)
    search(april.course, 1, april)
    search(NAME, 3, june)
    for source, direction, target in ((june, "next", may), (may, "prev", june)):
        reach(row(source).locator(f"[data-{direction}-approved]"))
        press("Enter")
        lookup(target, direction)
    reach(note, True)
    page.keyboard.insert_text(DRAFT)
    reach(refresh, True)
    press("Enter")
    expect(page.locator(".ac-desk .ac-message")).to_have_text("已刷新")
    expect(refresh).to_be_focused()
    expect(note).to_have_value(DRAFT)
    expect(finder).to_have_value(NAME)
    reach(button(page, "下一页"))
    press("Enter")
    expect(rows).to_have_count(1)
    search(NAME, 1, march, page_no=2, retained=True)
    search("2097-03-09", 1, march, page_no=2)
    reach(button(page, "上一页"))
    press("Enter")
    expect(rows).to_have_count(25)
    search("2097-03-09", 0, retained=True)
    expect(note).to_have_value(DRAFT)
    search(TARGET, 2 if legacy else 1, june if legacy else may)
    expect(note).to_have_value(DRAFT)
    assert history == ["GET"] * sum(len(event["hits"]) for event in events)
    return dict(width=width, events=events, gets=len(history), draftKept=True, refreshFocus=True,
                pagingFocus=True, screenshots=images)


def collect(jar, output):
    signature = sha(jar)
    assert signature in (LEGACY, CURRENT), "Unexpected build"
    legacy = signature == LEGACY
    server.assert_runtime_fixture_free(jar)
    assert not output.exists()
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as work:
        copied = Path(shutil.copyfile(jar, Path(work) / "app.jar"))
        assert sha(copied) == signature
        seed = server.FIXTURE.read_text("utf-8")
        assert seed.count("'明德楼 302'") == 1
        server.FIXTURE = Path(work) / "teaching-fixture.sql"
        server.FIXTURE.write_text(seed.replace("'明德楼 302'", f"'{ROOM}'"), encoding="utf-8", newline="\n")
        folder = Path(work) / "report"
        folder.mkdir()
        results, errors = [], []
        with server.test_server(jar=copied, verification_fixture=True) as base, sync_playwright() as pw:
            api = pw.request.new_context()
            cases = arrange(api, base, legacy)
            api.dispose()
            browser = pw.chromium.launch(channel="msedge")
            for width in (320, 1280):
                page = browser.new_page(viewport=dict(width=width, height=900), locale="zh-CN")
                page.set_default_timeout(10000)
                page.on("pageerror", lambda _: errors.append("error"))
                page.goto(base + "/#/login")
                login(page, ADMIN)
                results.append(exercise(page, cases, folder, legacy))
                page.context.close()
            data = dict(jar=signature, scripts=hashes(), fixture=sha(server.FIXTURE), store="H2",
                        engine="msedge", browser=browser.version, utc=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                        pageErrors=len(errors), cases={case.label: case.evidence() for case in cases}, samples=results)
            browser.close()
        assert not errors and sha(copied) == sha(jar) == signature
        (folder / "evidence.json").write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        folder.rename(output)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 3:
        raise SystemExit("Use py -3.12 -B -X utf8 run.py JAR NEW_DIRECTORY")
    for flag in list(os.environ):
        if "DEBUG" in flag.upper() or any(s in flag.upper() for s in ("SECRET", "TOKEN", "PASSWORD", "API_KEY", "NODE_OPTIONS")):
            os.environ.pop(flag, None)
    try:
        collect(Path(sys.argv[1]).resolve(strict=True), Path(sys.argv[2]).resolve())
    except Exception as error:
        frames = [f"{f.name}@{f.lineno}" for f in traceback.extract_tb(error.__traceback__)
                  if Path(f.filename).parent.resolve() == HERE]
        raise SystemExit("FAIL " + type(error).__name__ + " " + " / ".join(frames)) from None
    print("PASS 320 and 1280, schedule and history matched in one H2 instance")
