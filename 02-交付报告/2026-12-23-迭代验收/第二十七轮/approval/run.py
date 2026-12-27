"""Verify approved makeup lookup in an isolated H2 database. Run from backend."""
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import traceback
from urllib.parse import parse_qs, urlsplit

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(Path.cwd() / "tools"))
from enterprise_ui_test import STUDENT, TEACHER, login
from local_test_server import assert_runtime_fixture_free, test_server
from playwright.sync_api import expect, sync_playwright
from sample import ADMIN, NAME, TARGET, arrange

DRAFT = "另附教学要求"
FINDER = "[data-find-approved]"
JUMP = "[data-jump-approved]"
STATUS = "[data-approved-count]"


def sha(file):
    return sha256(file.read_bytes()).hexdigest()


def button(view, name):
    return view.get_by_role("button", name=name, exact=True)


def row(page, case):
    return page.locator("article.ac-request").filter(has_text=case.label)


def landed(page):
    return page.locator(".ac-desk nav [aria-current=page]")


def lookup(page, case, checks, action):
    trigger = button(row(page, case), "查创建记录")
    expect(trigger).to_be_focused()
    expect(trigger).to_be_in_viewport()
    expect(page.locator("dialog[open]")).to_have_count(0)
    before = page.url
    term = page.locator(FINDER).input_value()
    with page.expect_response(lambda r: urlsplit(r.url).path == "/api/campus/history") as pending:
        page.keyboard.press("Enter")
    reply = pending.value
    query = parse_qs(urlsplit(reply.url).query)
    assert query == {"kind": ["creationApplication"], "q": [case.app]}
    assert reply.request.method == "GET" and reply.status == 200
    [record] = reply.json()["rows"]
    assert record["requestId"] == case.request and record["applicationId"] == case.app
    assert len(set(record["sessionIds"])) == 3
    dialog = page.locator("dialog[data-creation-record][open]")
    expect(button(dialog, "关闭")).to_be_focused()
    expect(dialog).to_contain_text(case.request)
    expect(dialog).to_contain_text(case.app)
    expect(dialog).to_contain_text("批准补课")
    page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)
    expect(trigger).to_be_focused()
    expect(trigger).to_be_in_viewport()
    expect(page.locator(FINDER)).to_have_value(term)
    assert page.url == before and page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    checks.append(dict(action=action, label=case.label, query=term, sessions=3, status=200, returned=True,
                       application=sha256(case.app.encode()).hexdigest(),
                       sent=sha256(query["q"][0].encode()).hexdigest(),
                       expected=sha256(case.request.encode()).hexdigest(),
                       received=sha256(record["requestId"].encode()).hexdigest()))


def run(page, base, cases, folder):
    first, second, third = cases
    width = page.viewport_size["width"]
    print("start", width, flush=True)
    keys, checks, shots, targets = [], [], [], []
    history = []
    page.on("request", lambda req: history.append(req.method) if urlsplit(req.url).path == "/api/campus/history" else None)
    finder = page.locator(FINDER)
    jump = page.locator(JUMP)
    status = page.locator(STATUS)
    desk = page.locator(".ac-desk")
    note = page.locator(".ac-request textarea[name=note]")

    def press(key):
        page.keyboard.press(key)
        keys.append(key)

    def reach(element, backwards=False):
        expect(element).to_be_visible()
        for _ in range(65):
            if element.evaluate("e=>e===document.activeElement"):
                break
            press("Shift+Tab" if backwards else "Tab")
        expect(element).to_be_focused()

    def size(element, name):
        page.wait_for_function("""e=>{const b=e.getBoundingClientRect();
            return e.contains(document.elementFromPoint(b.x+b.width/2,b.y+b.height/2)) &&
                   e.matches(':focus-visible')}""", arg=element.element_handle())
        box = element.bounding_box()
        assert box and min(box["width"], box["height"]) >= 24
        targets.append(dict(name=name, width=round(box["width"], 1), height=round(box["height"], 1)))

    def capture(element, suffix):
        path = folder / f"{width}-{suffix}.png"
        element.screenshot(path=path, animations="disabled", mask=[element.locator("small")], mask_color="#677783")
        shots.append(dict(name=path.name, sha256=sha(path)))

    def search(text, count):
        expect(finder).to_be_focused()
        press("Control+a")
        if text.isascii():
            for key in text:
                press(key)
        else:
            page.keyboard.insert_text(text)
            keys.append("IME")
        expect(finder).to_have_value(text)
        message = f"本页匹配 {count} 条" if count else "本页没有匹配的已通过补课"
        expect(status).to_have_text(message)

    reach(button(page, "全部教务"))
    press("Enter")
    reach(page.locator("dialog[open] #staff-services").get_by_role("link", name="教务申请", exact=True))
    press("Enter")
    expect(landed(page)).to_be_focused()
    expect(page.locator("article.ac-request")).to_have_count(25)
    expect(status).to_have_text("本页匹配 2 条")
    expect(button(page, "查创建记录")).to_have_count(2)
    expect(row(page, second)).to_contain_text(TARGET)
    reach(finder)
    size(finder, "search")
    search(TARGET, 1)
    capture(desk.locator(".ac-finder"), "date")
    press("Enter")
    direct_keys = keys.copy()
    lookup(page, second, checks, "date")
    capture(row(page, second), "result")
    reach(finder, True)
    search("2097-12-29", 0)
    expect(jump).to_be_disabled()
    press("Enter")
    expect(finder).to_be_focused()
    assert len(history) == 1
    capture(desk.locator(".ac-finder"), "empty")
    search(NAME, 2)
    press("Enter")
    expect(button(row(page, first), "查创建记录")).to_be_focused()
    next_item = row(page, first).locator("[data-next-approved]")
    reach(next_item)
    size(next_item, "next")
    press("Enter")
    lookup(page, second, checks, "next")
    previous = row(page, second).locator("[data-prev-approved]")
    reach(previous)
    size(previous, "previous")
    press("Enter")
    lookup(page, first, checks, "previous")
    reach(note, True)
    page.keyboard.insert_text(DRAFT)
    refresh = page.locator(".ac-refresh")
    reach(refresh, True)
    press("Enter")
    expect(desk.locator(".ac-message")).to_have_text("已刷新")
    expect(refresh).to_be_focused()
    expect(note).to_have_value(DRAFT)
    expect(finder).to_have_value(NAME)
    reach(button(page, "下一页"))
    press("Enter")
    expect(page.locator("article.ac-request")).to_have_count(1)
    expect(finder).to_be_focused()
    expect(finder).to_have_value(NAME)
    expect(status).to_have_text("本页匹配 1 条")
    expect(page.locator("[data-prev-approved],[data-next-approved]")).to_have_count(0)
    capture(desk.locator(".ac-finder"), "page2")
    press("Enter")
    lookup(page, third, checks, "page2")
    reach(button(page, "上一页"))
    press("Enter")
    expect(page.locator("article.ac-request")).to_have_count(25)
    expect(finder).to_be_focused()
    expect(finder).to_have_value(NAME)
    expect(note).to_have_value(DRAFT)
    search(TARGET, 1)
    press("Enter")
    lookup(page, second, checks, "page1")
    assert history == ["GET"] * len(checks)
    print("main passed", width, flush=True)
    reach(refresh, True)
    state = []

    def delay(route):
        result = route.fetch()
        for _ in range(16):
            page.keyboard.press("Shift+Tab")
            if page.evaluate("!!document.activeElement.closest('.rail')"):
                break
        current = page.locator(".rail :focus")
        expect(current).to_have_count(1)
        state.append(current.element_handle())
        route.fulfill(response=result)

    page.route("**/api/academic?page=1", delay, times=1)
    old = desk.element_handle()
    press("Enter")
    page.wait_for_function("e=>!e.isConnected", arg=old)
    expect(desk.locator(".ac-message")).to_have_text("已刷新")
    assert len(state) == 1 and state[0].evaluate("e=>e===document.activeElement")
    expect(finder).to_have_value(TARGET)
    expect(note).to_have_value(DRAFT)
    assert history == ["GET"] * len(checks)
    return dict(width=width, directKeys=direct_keys, queries=checks, controls=targets, photos=shots,
                blankSuppressed=True, retainedDraft=True, refreshed=True, outsideFocusKept=True)


def ancillary(browser, base, width, account, request=""):
    page = browser.new_page(viewport={"width": width, "height": 900}, locale="zh-CN")
    page.goto(base + "/#/login")
    login(page, account)
    page.goto(base + "/#/campus/requests?view=inbox" + ("&requestId=" + request if request else ""))
    expect(page.locator(".ac-content h2")).to_be_visible()
    expect(page.locator(FINDER + "," + JUMP)).to_have_count(0)
    if request:
        expect(page.locator("article.ac-request")).to_have_count(1)
        expect(button(page, "查创建记录")).to_have_count(1)
    else:
        expect(button(page, "查创建记录")).to_have_count(0)
        if account == ADMIN:
            expect(page.locator("article.ac-request")).to_have_count(0)
        if account == TEACHER:
            expect(page.locator("article.ac-request")).to_have_count(25)
    page.context.close()


def main(name, output):
    jar = Path(name).resolve(strict=True)
    signature = sha(jar)
    assert_runtime_fixture_free(jar)
    destination = Path(output).resolve()
    assert not destination.exists()
    destination.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as work:
        copied = Path(work) / "app.jar"
        shutil.copyfile(jar, copied)
        assert sha(copied) == signature
        folder = Path(work) / "report"
        folder.mkdir()
        results, errors = [], []
        with test_server(jar=copied, verification_fixture=True) as base, sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge")
            for w in (320, 1280):
                ancillary(browser, base, w, ADMIN)
            client = pw.request.new_context()
            cases = arrange(client, base)
            client.dispose()
            for w in (320, 1280):
                page = browser.new_page(viewport={"width":w,"height":900}, locale="zh-CN")
                page.set_default_timeout(10000)
                page.on("pageerror", lambda _: errors.append("error"))
                page.goto(base + "/#/login")
                login(page, ADMIN)
                results.append(run(page, base, cases, folder))
                page.context.close()
                ancillary(browser, base, w, ADMIN, cases[1].app)
                ancillary(browser, base, w, TEACHER)
                ancillary(browser, base, w, STUDENT)
            data = dict(jar=signature, scripts={p:sha(HERE/p) for p in ("run.py", "sample.py")},
                        utc=datetime.now(timezone.utc).isoformat(timespec="seconds"), engine="msedge",
                        browser=browser.version, python=".".join(map(str,sys.version_info[:3])),
                        store="H2", humanAttempts=0, mainPageErrors=len(errors), samples=results,
                        finderAbsent=["emptyOffice","receipt","teacher","student"], widths=[320,1280])
            browser.close()
        assert not errors and sha(copied) == sha(jar) == signature
        (folder / "evidence.json").write_text(json.dumps(data,indent=2,ensure_ascii=False), encoding="utf8")
        folder.rename(destination)


if __name__ == "__main__":
    if len(sys.argv)!=3 or not __debug__ or sys.version_info[:2] != (3,12):
        raise SystemExit("Use py -3.12 -B -X utf8 run.py JAR NEW_DIRECTORY")
    for flag in list(os.environ):
        if flag.upper() in ("DEBUG", "PWDEBUG", "NODE_DEBUG", "NODE_OPTIONS", "PLAYWRIGHT_DEBUG") or any(
                s in flag.upper() for s in ("SECRET", "TOKEN", "PASSWORD", "API_KEY")):
            os.environ.pop(flag, None)
    try:
        main(*sys.argv[1:])
    except Exception as exc:
        frames = [f"{f.name}@{f.lineno}" for f in traceback.extract_tb(exc.__traceback__)
                  if Path(f.filename).parent.resolve()==HERE]
        raise SystemExit("FAIL " + type(exc).__name__ + " " + " / ".join(frames)) from None
    print("PASS two widths and eight permission / small-result samples")
