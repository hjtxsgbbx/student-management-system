"""Identical old/new jumps to the last approved request in a private H2 teaching instance."""
import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright

from enterprise_ui_test import login
from local_test_server import JAR, assert_runtime_fixture_free, fixture_args, server_env, test_server
from page_evidence import package_digest


SEED = """
INSERT INTO academic_request(request_id,kind,actor_id,actor_role,actor_name,term_id,
    course_id,teacher_id,proposed_slot,summary,reason,status,version,submitted_at)
SELECT LPAD(CAST(x AS VARCHAR),32,'0'),'EXTRA','t_01','TEACHER','验收教师','term_autumn',
    'crs_01','t_01','{"courseId":"crs_01","date":"2026-12-21","roomId":"rm_a","start":"09:00","end":"10:30"}',
    CONCAT('原排课申请 ',x),'跨页核对','APPROVED',2,'2026-12-12 08:00:00'
FROM SYSTEM_RANGE(1,251);
INSERT INTO academic_request(request_id,kind,actor_id,actor_role,actor_name,term_id,
    course_id,teacher_id,summary,reason,status,version,submitted_at)
VALUES ('pending-note','EXTRA','t_01','TEACHER','验收教师','term_autumn',
    'crs_01','t_01','核实开放时间','审批草稿保留','OFFICE',1,'2026-12-12 09:00:00');
"""
NOTE = "先核实地点，再联系任课教师"


@contextmanager
def desk(browser, width, jar=JAR):
    assert_runtime_fixture_free(jar)
    with TemporaryDirectory() as folder:
        seed = Path(folder).resolve() / "extra.sql"
        seed.write_text(SEED, encoding="utf8")
        args = [s + "," + seed.as_uri() if s.startswith("--spring.sql.init.data-locations=") else s
                for s in fixture_args()]
        with test_server(*args, env=server_env(os.environ,True), jar=jar) as base, \
                browser.new_context(viewport={"width":width,"height":820}, reduced_motion="reduce") as context:
            page = context.new_page()
            page.set_default_timeout(15000)
            errors, pages, writes = [], [], []
            page.on("pageerror", lambda e: errors.append(e.name))
            page.goto(base + "/#/login")
            login(page, ("admin01", "123456"))
            page.goto(base + "/#/campus/requests?view=inbox")
            note = page.locator(".ac-request").filter(has_text="审批草稿保留").locator("[name=note]")
            note.fill(NOTE)

            def observe(request):
                address = urlsplit(request.url)
                query = parse_qs(address.query)
                if address.path.startswith("/api/academic") and request.method != "GET":
                    writes.append(request.method)
                if address.path == "/api/academic" and "approvedQuery" in query:
                    pages.append(int(query["page"][0]))

            page.on("request", observe)
            # The comparison build predates the collapsible history.
            if page.locator("[data-request-history]").count():
                expect(page.locator("[data-find-approved]")).to_be_hidden()
                page.locator("[data-request-history] > summary").click()
            page.locator("[data-find-approved]").fill("20261221")
            page.locator("[data-search-all]").click()
            expect(page.locator("[data-approved-count]")).to_contain_text("全部匹配 251 条 · 第 1 / 11 页")
            assert pages == [1]
            yield page,pages,note
            page.keyboard.press("Escape")
            expect(page.locator("[data-find-approved]")).to_be_focused()
            expect(note).to_have_value(NOTE)
            assert not writes and not errors


def exercise(browser, jar, width, direct):
    with desk(browser,width,jar) as (page,pages,_):
        status = page.locator("[data-approved-count]")
        controls = page.locator("[data-approved-pages]")
        started = perf_counter_ns()
        for number in ([11] if direct else range(2,12)):
            controls.get_by_role("button",name="末页" if direct else "下一页",exact=True).click()
            expect(status).to_contain_text(f"第 {number} / 11 页")
        hit = page.locator("[data-approved-results] [data-approved-application]")
        expect(hit).to_have_count(1)
        expect(hit).to_have_attribute("data-approved-application","1".zfill(32))
        expect(hit.get_by_role("button",name="查创建记录")).to_be_focused()
        ms = round((perf_counter_ns()-started)/1e6,2)
        assert pages == ([1,11] if direct else list(range(1,12)))
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
    return dict(jar=package_digest(jar),width=width,mode="direct" if direct else "next",
                pages=pages,actions=len(pages)-1,elapsedMs=ms,last=1,noteRetained=True,writes=0)


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Enable assertions")
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before",type=Path)
    parser.add_argument("after",type=Path)
    parser.add_argument("out",type=Path)
    args=parser.parse_args()
    builds=[p.resolve(strict=True) for p in (args.before,args.after)]
    hashes=list(map(package_digest,builds))
    assert len(set(hashes))==2 and not args.out.exists()
    args.out.mkdir(parents=True)
    trial={"script":package_digest(Path(__file__)), "runs":[],
           "scope":"合成 251 条归档。已展开查询首页，至末页唯一结果取得焦点。返回后核对审批草稿与写入次数。"}
    with sync_playwright() as driver:
        browser=driver.chromium.launch(channel=os.environ.get("SMS_BROWSER_CHANNEL","msedge"))
        for width,direct in [(1280,False),(1280,True),(320,True),(320,False)]:
            result=exercise(browser,builds[direct],width,direct)
            assert result["jar"]==hashes[direct]
            trial["runs"].append(result)
            print(width,direct,result["pages"],result["elapsedMs"],flush=True)
            (args.out/"pages.json").write_text(json.dumps(trial,ensure_ascii=False,indent=2),encoding="utf8")
        browser.close()
