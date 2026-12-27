"""Run from backend/ using: python -B -X utf8 PATH/run.py NEW_DIRECTORY [JAR]."""
import argparse
import asyncio
import importlib.metadata
import json
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from urllib.parse import urlsplit

from playwright.async_api import async_playwright
from verify import CASES, audit, digest

ROOT = Path.cwd()
sys.path.insert(0, str(ROOT / "tools"))
from local_test_server import test_server, assert_runtime_fixture_free

API = {"login": "/api/auth/login", "me": "/api/me", "board": "/api/teacher/gradebook",
       "overview": "/api/campus/overview"}
BANDS = ("below60", "from60", "from70", "from85")
TARGET = "2026计算机应用2班"
READY = '#board-data:not([aria-busy="true"]) #metric-recorded'
CLOCK = perf_counter_ns()


def us():
    return (perf_counter_ns() - CLOCK) // 1000


def projection(body):
    """Only group totals, never a raw response."""
    return sorted([[g["courseId"], g.get("groupId") or "", g.get("status"), g["recorded"],
                    g["members"], *[g[b] for b in BANDS]] for g in body["groups"]])


async def snapshot(page):
    return await page.evaluate("""target => {
      const find = s => document.querySelector(s);
      const visible = el => !!el && el.checkVisibility({opacityProperty:true, visibilityProperty:true})
          && el.getClientRects().length > 0;
      const list = s => [...document.querySelectorAll(s)];
      const counts = find('#board-count').innerText.match(/[0-9]+/g).map(Number);
      const chart = list('#distribution td[id^=band-]');
      const links = list('#queue a');
      const mode = find('[data-mode][aria-pressed=true]').dataset.mode;
      const q = find('#board-search').value;
      const course = find('#board-course').value;
      const status = find('#board-status').value;
      const params = new URLSearchParams(location.hash.split('?')[1]||'');
      const expected = new URLSearchParams();
      if (course) expected.set('course',course);
      if (status !== 'all') expected.set('status',status);
      if (q) expected.set('q',q);
      if (mode !== 'all') expected.set('mode',mode);
      const box = find('#distribution .folio-blank');
      return {
        visible:['#board-course','#board-status','#board-search','#queue','#metric-recorded',
          '#board-count','#distribution','[data-mode][aria-pressed=true]'].every(s=>visible(find(s)))
          && links.every(visible) && chart.every(visible),
        normalized:location.hash.split('?')[0]==='#/teacher/dashboard' && params.toString()===expected.toString(),
        clean:!find('#board-notice').textContent && !find('#board-data').hasAttribute('aria-busy'),
        course,status,search:q===target?'target':q?'other':'',mode,view:find('#queue').dataset.view,
        counts,progress:find('#metric-recorded').innerText.trim(),
        links:links.map(a=>a.hash).sort(),
        labels:!q || links.every(a=>a.innerText.includes(target)&&a.innerText.includes('JavaWeb 应用开发')),
        bands:chart.map(e=>Number(e.innerText)),empty:visible(box)&&box.innerText.includes('暂无已公布分数')
      };
    }""", TARGET)


async def collect(row, page, base, account):
    responses = {k: [] for k in API}
    row.update(errors=0, external=0, requests=0, states=[], http={k: [] for k in API})

    def received(r):
        for name, path in API.items():
            if r.url == base + path:
                responses[name].append(r)
                row["http"][name].append([r.request.method, r.status])

    def requested(r):
        row["requests"] += 1
        if not r.url.startswith(base + "/"):
            row["external"] += 1

    page.on("response", received)
    page.on("request", requested)
    page.on("pageerror", lambda _: row.update(errors=row["errors"] + 1))
    case = row["case"]
    step = "document"
    try:
        row["start"] = us()
        doc = await page.goto(base + CASES[case], wait_until="load")
        row["load"] = us()
        row["doc"] = doc.status
        if case == "login":
            step = "login_form"
            await page.fill("#loginName", account["teacher"])
            await page.fill("#password", account["password"])
            step = "submit"
            row["click"] = us()
            await page.click("#login-btn")
        step = "visible"
        await page.locator(READY).wait_for(state="visible")
        row["visible"] = us()
        step = "state"
        row["states"].append(await snapshot(page))
        if case == "combined":
            step = "filters"
            row["edit"] = us()
            await page.select_option("#board-course", "crs_01")
            await page.select_option("#board-status", "missing")
            row["states"].append(await snapshot(page))
            await page.fill("#board-search", TARGET)
            row["states"].append(await snapshot(page))
            await page.click('[data-mode="published"]')
            row["states"].append(await snapshot(page))
            row["edited"] = us()
        step = "responses"
        # The optional schedule request can end later than the visible grade summary.
        async with asyncio.timeout(15):
            while not responses["overview"]:
                await asyncio.sleep(0.02)
            row["teacher"] = (await responses["me"][0].json()).get("role") == "TEACHER"
            row["groups"] = projection(await responses["board"][0].json())
            row["schedule"] = isinstance((await responses["overview"][0].json()).get("sessions"), list)
            row["bytes"] = await page.evaluate("performance.getEntriesByType('navigation')[0].transferSize")
    except Exception as exc:
        row["failure"] = [step, type(exc).__name__]
    finally:
        row["end"] = us()


async def batch(browser, base, account, archive, cycle, width):
    contexts = [await browser.new_context(viewport={"width": 1440, "height": 1000},
                                          reduced_motion="reduce") for _ in range(width)]
    try:
        order = list(CASES)[1:]
        for case in ["login"] + order[cycle:] + order[:cycle]:
            pages = await asyncio.gather(*(c.new_page() for c in contexts))
            rows = [dict(cycle=cycle + 1, width=width, lane=i + 1, case=case) for i in range(width)]
            for p in pages:
                p.set_default_timeout(15_000)
            await asyncio.gather(*(collect(r, p, base, account) for r, p in zip(rows, pages)))
            await asyncio.gather(*(p.close() for p in pages))
            archive["rows"].extend(rows)
            print(cycle + 1, width, case, [(r.get("failure") or (r["visible"]-r["start"])/1000)
                                            for r in rows], flush=True)
    finally:
        await asyncio.gather(*(c.close() for c in contexts))


async def measure(base, account, out, archive):
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(channel="msedge", headless=True)
        archive["edge"] = browser.version
        try:
            for n in range(3):
                for width in (1, 3):
                    await batch(browser, base, account, archive, n, width)
                    (out / "results.json").write_text(json.dumps(archive, ensure_ascii=False, indent=2)+"\n","utf8")
        finally:
            await browser.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("jar", nargs="?", type=Path, default=Path("target/student-management-system-1.0.0.jar"))
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    account = json.loads(Path("src/test/resources/demo/demo-accounts.json").read_text("utf8"))
    archive = dict(jar=digest(args.jar), python=sys.version.split()[0],
                   playwright=importlib.metadata.version("playwright"), rows=[],
                   run=digest(Path(__file__)), seed=digest(Path("src/test/resources/verification/teaching-fixture.sql")),
                   server=digest(Path("tools/local_test_server.py")))
    with TemporaryDirectory(dir=out) as scratch:
        os.environ.update(TEMP=scratch, TMP=scratch, TMPDIR=scratch)
        jar = Path(scratch) / args.jar.name
        shutil.copyfile(args.jar, jar)
        if digest(jar) != archive["jar"]:
            raise RuntimeError("JAR changed")
        assert_runtime_fixture_free(jar)
        with test_server(jar=jar, verification_fixture=True) as base:
            asyncio.run(measure(base, account, out, archive))
    audit(out / "results.json")


if __name__ == "__main__":
    main()
