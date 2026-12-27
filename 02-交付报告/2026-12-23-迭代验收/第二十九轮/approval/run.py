"""Collect one version from the backend directory. No external services or existing database."""
from datetime import datetime, timezone
from pathlib import Path
import json
import os
import re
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
from sample import ADMIN, INVALID, NEW, OLD, SAME, ROOM, TARGET, arrange, digest
from verify import CURRENT, LEGACY, hashes, sha

HISTORY = "/api/campus/history"
DRAFT = "另附教学要求"


def button(view, name):
    return view.get_by_role("button", name=name, exact=True)


def exercise(page, cases, folder, legacy, extra=None):
    june, may, april, march = cases
    width = page.viewport_size["width"]
    print("Edge", width, flush=True)
    history, searches, events, images, sizes = [], [], [], {}, {}

    def watch(request):
        url = urlsplit(request.url)
        if url.path == HISTORY:
            history.append(request.method)
        if url.path == "/api/academic" and "approvedQuery" in parse_qs(url.query, keep_blank_values=True):
            searches.append(request.method)

    page.on("request", watch)
    rows = page.locator("article.ac-request:visible")
    finder = page.locator("[data-find-approved]")
    jump = page.locator("[data-jump-approved]")
    status = page.locator("[data-approved-count]")
    all_pages = page.locator("[data-search-all]")
    results = page.locator("[data-approved-results]")
    back = page.locator("[data-return-approved]")
    note = rows.locator("textarea[name=note]")
    refresh = page.locator(".ac-refresh")
    press = page.keyboard.press

    def reach(control, backwards=False):
        expect(control).to_be_visible()
        for _ in range(110):
            if control.evaluate("e=>e===document.activeElement"):
                return
            press("Shift+Tab" if backwards else "Tab")
        raise AssertionError("unreachable by keyboard")

    def measure(control, name):
        expect(control).to_be_focused()
        expect(control).to_be_in_viewport()
        probe = control.evaluate("""e=>{
            const r=e.getBoundingClientRect(), s=getComputedStyle(e);
            const hit=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);
            return {w:Math.floor(r.width),h:Math.floor(r.height),
                focus:e.matches(':focus-visible'),hit:e.contains(hit),
                fits:document.documentElement.scrollWidth<=innerWidth,
                outline:s.outlineStyle!=='none' && parseFloat(s.outlineWidth)>0};
        }""")
        assert min(probe["w"], probe["h"]) >= 24 and all(probe.values())
        sizes.setdefault(name, probe)

    def row(case):
        if legacy:
            return rows.filter(has_text=case.label)
        return page.locator(f'article.ac-request[data-approved-application="{case.app}"]:visible')

    def capture(element, name):
        path = folder / f"{width}-{name}.png"
        masks = [element.locator("small:not(.ac-course-names):not(#ac-find-hint)")] if name in ("all", "name") else []
        element.screenshot(path=path, animations="disabled", mask=masks, mask_color="#677783")
        images[path.name] = sha(path)

    def lookup(case, action="enter"):
        trigger = button(row(case), "查创建记录")
        measure(trigger, "record")
        event = events[-1]
        ordinal = None
        if event["scope"] in ("all", "pages"):
            ordinal = (event.get("page", 1) - 1) * 25 + event["matched"].index(digest(case.app)) + 1
            description = (rf"申请时课程.*当前课程.*第 {ordinal} 条.*{re.escape(case.course)}"
                           rf".*{re.escape(case.app)}.*全部匹配")
            expect(trigger).to_have_accessible_description(re.compile(description))
        expect(page.locator("dialog[open]")).to_have_count(0)
        term, address = finder.input_value(), page.url
        if term == NEW and events[-1]["scope"] == "page" and width == 320:
            capture(row(case), "name")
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
        measure(button(dialog, "关闭"), "close")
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
                                       sessions=list(map(digest, record["sessionIds"])), status=reply.status,
                                       ordinal=ordinal, returned=True))

    def step(source, direction, target):
        move = row(source).locator(f"[data-{direction}-approved]")
        reach(move)
        measure(move, direction)
        press("Enter")
        lookup(target, direction)

    def search(term, count, first=None, *, page_no=1, invalid=False, retained=False, snap=None):
        if not retained:
            reach(finder, True)
            press("Control+a")
            if term.isascii() and not term.startswith("#"):
                for key in term:
                    press(key)
            else:
                page.keyboard.insert_text(term)
        measure(finder, "find")
        expect(finder).to_have_value(term)
        expected = f"本页匹配 {count} 条" if count else "本页没有匹配的已通过补课"
        if invalid:
            expected = "日期无效，请输入八位数字或 YYYY-MM-DD"
        expect(status).to_have_text(expected)
        if count:
            expect(jump).to_be_enabled()
        else:
            expect(jump).to_be_disabled()
        expect(finder).to_have_attribute("aria-invalid", str(invalid).lower())
        if invalid and not legacy:
            reach(all_pages)
            press("Enter")
            expect(finder).to_be_focused()
            expect(status).to_have_text(expected)
        for direction in ("prev", "next"):
            expect(page.locator(f"[data-{direction}-approved]")).to_have_count(max(0, count - 1))
        if snap and (snap == "march" or width == 320):
            capture(page.locator(".ac-finder"), snap)
        events.append(dict(page=page_no, scope="page", term=term if term != april.course else digest(term),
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

    def is_search(response):
        split = urlsplit(response.url)
        return split.path == "/api/academic" and "approvedQuery" in parse_qs(split.query)

    def across(*matches, fail=False, leave="Escape"):
        if legacy:
            return
        term = finder.input_value()
        reach(all_pages, not finder.evaluate("e=>e===document.activeElement"))
        measure(all_pages, "all")
        if fail:
            page.route("**/api/academic?*approvedQuery=*", lambda r: r.fulfill(
                status=503, json={"message": "临时不可用，请重试"}), times=1)
        with page.expect_response(is_search) as pending:
            press("Enter")
        reply = pending.value
        assert parse_qs(urlsplit(reply.url).query) == {"approvedQuery": [term], "page": ["1"]}
        assert reply.status == (503 if fail else 200)
        ids = []
        if not fail:
            body = reply.json()
            assert body["page"]["total"] == len(matches)
            for case, raw in zip(matches, body["requests"], strict=True):
                case.check(raw, False, search=True)
                ids.append(digest(raw["request_id"]))
        event = dict(scope="all", term=term if term != april.course else digest(term), http=reply.status,
                     matched=ids, hits=[], leave=leave if matches else None)
        events.append(event)
        if matches:
            expect(results).to_be_visible()
            expect(rows).to_have_count(len(matches))
            for case in matches:
                expect(row(case)).to_contain_text("批准课日　" + "、".join(case.dates))
                expect(row(case)).to_contain_text(case.app)
                expect(row(case)).to_contain_text(case.course)
                expect(row(case).locator(".ac-course-names")).to_contain_text("申请时课程 " + case.row["submittedCourseName"])
                expect(row(case).locator(".ac-course-names")).to_contain_text("当前课程 " + case.row["courseName"])
            expect(status).to_have_text(f"全部匹配 {len(matches)} 条 · 第 1 / 1 页 · Esc 返回申请第 1 页")
            event["status"] = status.inner_text()
            expect(button(row(matches[0]), "查创建记录")).to_be_focused()
            if term == "2097-03-09":
                capture(results.locator(".."), "all")
            lookup(matches[0])
            if term == SAME:
                step(june, "next", may)
                step(may, "next", march)
                step(march, "prev", may)
            if leave == "Enter":
                reach(back, True)
                measure(back, "return")
            press(leave)
        else:
            expect(status).to_have_text("查全部失败，已返回本页。请重试。" if fail else "全部申请中没有匹配的已通过补课，已返回本页")
            event["status"] = status.inner_text()
        expect(results).not_to_be_visible()
        expect(rows).to_have_count(25)
        expect(finder).to_be_focused()
        expect(finder).to_have_value(term)
        expect(note).to_have_value(DRAFT)

    def late_response():
        # Delay the request until the reviewer has already resumed editing a decision.
        held = []
        page.route("**/api/academic?*approvedQuery=*", lambda r: held.append(r), times=1)
        reach(all_pages)
        press("Enter")
        expect(all_pages).to_have_attribute("aria-busy", "true")
        reach(note)
        press("Control+End")
        page.keyboard.insert_text("补充")
        with page.expect_response(is_search) as pending:
            held.pop().continue_()
        reply = pending.value
        assert reply.status == 200
        assert parse_qs(urlsplit(reply.url).query) == {"approvedQuery": [march.dates[1]], "page": ["1"]}
        [raw] = reply.json()["requests"]
        march.check(raw, False, search=True)
        expect(all_pages).not_to_have_attribute("aria-busy", "true")
        expect(results).not_to_be_visible()
        expect(note).to_be_focused()
        expect(note).to_have_value(DRAFT + "补充")
        expect(status).to_have_text("本页没有匹配的已通过补课")
        events.append(dict(scope="late", term=march.dates[1], http=reply.status,
                           matched=[digest(raw["request_id"])], focus="note", hits=[]))

    def result_pages():
        sequence = [*extra, june, may, march]
        expect(status).to_have_text("本页匹配 23 条")
        reach(note)
        page.keyboard.insert_text(DRAFT)
        reach(finder, True)
        page.keyboard.insert_text(SAME)
        controls = page.locator("[data-approved-pages]")

        def move(control, action, number, target, *, open_record=True):
            reach(control)
            measure(control, action)
            with page.expect_response(is_search) as pending:
                press("Enter")
            reply = pending.value
            assert reply.status == 200
            assert parse_qs(urlsplit(reply.url).query) == {"approvedQuery": [SAME], "page": [str(number)]}
            payload = reply.json()
            assert payload["page"]["total"] == 26 and payload["page"]["page"] == number
            expected = sequence[(number - 1) * 25:number * 25]
            for case, raw in zip(expected, payload["requests"], strict=True):
                case.check(raw, False, search=True)
            expect(rows).to_have_count(len(expected))
            displayed = rows.evaluate_all("els => els.map(e=>e.dataset.approvedApplication)")
            assert displayed == [case.app for case in expected]
            expect(status).to_have_text(f"全部匹配 26 条 · 第 {number} / 2 页 · Esc 返回申请第 1 页")
            expect(button(row(target), "查创建记录")).to_be_focused()
            events.append(dict(scope="pages", action=action, page=number, matched=list(map(digest, displayed)),
                               focused=digest(target.app), status=status.inner_text(), hits=[]))
            if open_record:
                lookup(target, action)

        move(all_pages, "all", 1, extra[0], open_record=False)
        move(button(controls, "下一页"), "nextPage", 2, march)
        move(row(march).locator("[data-prev-approved]"), "prev", 1, may)
        move(row(may).locator("[data-next-approved]"), "next", 2, march)
        move(button(controls, "上一页"), "prevPage", 1, extra[0])
        press("Escape")
        expect(results).not_to_be_visible()
        expect(rows).to_have_count(25)
        expect(finder).to_be_focused()
        expect(finder).to_have_value(SAME)
        expect(note).to_have_value(DRAFT)
        assert searches == ["GET"] * 5 and history == ["GET"] * 4
        return dict(width=width, events=events, draftKept=True, targets=sizes,
                    queries=len(searches), gets=len(history))

    reach(button(page, "全部教务"))
    press("Enter")
    reach(page.locator("dialog[open] #staff-services").get_by_role("link", name="教务申请", exact=True))
    press("Enter")
    expect(page.locator(".ac-desk nav [aria-current=page]")).to_be_focused()
    expect(rows).to_have_count(25)
    if extra:
        return result_pages()
    expect(status).to_have_text("本页匹配 3 条")
    expect(status).to_have_attribute("role", "status")
    expect(finder).to_have_attribute("aria-describedby", "ac-find-hint" if legacy else "ac-find-hint ac-find-status")
    expect(page.locator("#ac-find-hint")).to_be_visible()
    expect(button(page, "查创建记录")).to_have_count(3)
    expect(all_pages).to_have_count(0 if legacy else 1)
    expect(row(june)).to_contain_text(ROOM)
    expect(row(april)).to_contain_text(OLD)
    if not legacy:
        expect(row(april)).to_contain_text(NEW)
    reach(jump)
    measure(jump, "jump")
    reach(note)
    page.keyboard.insert_text(DRAFT)
    search("2097-03-09", 0, snap="march")
    across(fail=True)
    across(march)
    search("20970309", 0)
    across(march, leave="Enter")
    search("#" + OLD, 0 if legacy else 1, None if legacy else april, snap="old")
    across(april)
    search(NEW, 1, april)
    across(april)
    search(OLD, 0)
    across()
    search(TARGET, 1, may)
    across(may)
    search("20970511", 1, may)
    across(may)
    search("明德楼 302", 0)
    across()
    search(INVALID, 0, invalid=True)
    search("20970229", 0, invalid=True)
    search("#" + INVALID, 2, june)
    across(june, may, march)
    search("2097-04-06", 1, april)
    across(april)
    search("look-29b", 1, june)
    across(june)
    search(april.course, 1, april)
    across(april)
    search(SAME, 2, june)
    step(june, "next", may)
    step(may, "prev", june)
    across(june, may, march)
    reach(refresh, True)
    measure(refresh, "refresh")
    press("Enter")
    expect(page.locator(".ac-desk .ac-message")).to_have_text("已刷新")
    expect(refresh).to_be_focused()
    expect(note).to_have_value(DRAFT)
    expect(finder).to_have_value(SAME)
    reach(button(page, "下一页"))
    measure(button(page, "下一页"), "pageNext")
    press("Enter")
    expect(rows).to_have_count(1)
    search(SAME, 1, march, page_no=2, retained=True)
    search("2097-03-09", 1, march, page_no=2)
    reach(button(page, "上一页"))
    measure(button(page, "上一页"), "pagePrev")
    press("Enter")
    expect(rows).to_have_count(25)
    search("2097-03-09", 0, retained=True)
    expect(note).to_have_value(DRAFT)
    if not legacy:
        late_response()
    assert history == ["GET"] * sum(len(event["hits"]) for event in events)
    assert searches == ["GET"] * sum(event["scope"] in ("all", "late") for event in events)
    return dict(width=width, events=events, gets=len(history), queries=len(searches), draftKept=True,
                refreshFocus=True, pagingFocus=True, targets=sizes, screenshots=images)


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
        errors = []
        with server.test_server(jar=copied, verification_fixture=True) as base, sync_playwright() as pw:
            api = pw.request.new_context()
            cases, change, checks, extend_results = arrange(api, base, legacy)
            browser = pw.chromium.launch(channel="msedge")

            def visit(width, extra=None):
                page = browser.new_page(viewport=dict(width=width, height=900), locale="zh-CN")
                page.set_default_timeout(10000)
                page.on("pageerror", lambda _: errors.append("error"))
                page.goto(base + "/#/login")
                login(page, ADMIN)
                sample = exercise(page, cases, folder, legacy, extra)
                page.context.close()
                return sample

            results = [visit(width) for width in (320, 1280)]
            extended = None
            if not legacy:
                extra = extend_results()
                extended = dict(cases={case.label: case.evidence() for case in extra},
                                samples=[visit(width, extra) for width in (320, 1280)])
            api.dispose()
            data = dict(extended=extended, jar=signature, scripts=hashes(), fixture=sha(server.FIXTURE), store="H2",
                        engine="msedge", browser=browser.version, utc=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                        pageErrors=len(errors), change=change, checks=checks, cases={case.label: case.evidence() for case in cases}, samples=results)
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
