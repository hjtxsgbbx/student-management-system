"""Teacher course-list ARIA probe, against a supplied release jar."""
import hashlib
import json
import re
import shutil
import sys
import tempfile
from importlib.metadata import version
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.dont_write_bytecode = True
roots = (Path.cwd(), Path.cwd() / "backend", *Path(__file__).resolve().parents)
tools = next(p / "tools" for p in roots if (p / "tools/local_test_server.py").is_file())
sys.path.insert(0, str(tools))
from local_test_server import assert_runtime_fixture_free, test_server
from enterprise_ui_test import login, TEACHER

LABELS = ["学生数", "未录入", "不及格"]
WIDTHS = [320, 540, 541, 768, 1280]
CSS = '@media (max-width:540px){.shell[data-view="courses"] #catalog-results .course-list thead th.num{display:table-cell}}'


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def inspect(page, width):
    page.set_viewport_size({"width": width, "height": 850})
    page.evaluate("() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(() => done())))")
    table = page.locator("#catalog-results table.course-list")
    result = table.evaluate("""table => ({
        width:innerWidth, headClip:getComputedStyle(table.tHead).clipPath,
        headers:[...table.querySelectorAll('th.num')].map(e=>({
            label:e.textContent.trim(), scope:e.scope, display:getComputedStyle(e).display
        })),
        cells:[...table.querySelectorAll('td.num')].map(e=>({
            label:e.dataset.label, value:e.textContent.trim(), display:getComputedStyle(e).display,
            before:getComputedStyle(e,'::before').content,
            visible:e.offsetWidth>0 && e.offsetHeight>0 && getComputedStyle(e).visibility==='visible'
        }))
    })""")
    if [h["label"] for h in result["headers"]] != LABELS or len(result["cells"]) != 12:
        raise ValueError("Unexpected fixture or markup")
    result["headSnapshot"] = table.locator("thead").aria_snapshot()
    for h in result["headers"]:
        h["byRole"] = table.get_by_role("columnheader", name=h["label"], exact=True).count()
    for i, c in enumerate(result["cells"]):
        if c["label"] != LABELS[i % 3] or not c["value"].isdecimal():
            raise ValueError("Unexpected statistic")
        target = table.locator("td.num").nth(i)
        c["snapshot"] = target.aria_snapshot()
        c["cellRole"] = target.and_(table.get_by_role("cell")).count()
        c["namedWithLabel"] = target.and_(table.get_by_role("cell", name=re.compile(c["label"]))).count()
        c["namedValueOnly"] = target.and_(table.get_by_role("cell", name=c["value"], exact=True)).count()
    print(width, [h["byRole"] for h in result["headers"]], ascii(result["cells"][0]), flush=True)
    return result


def capture(jar, output):
    assert_runtime_fixture_free(jar)
    output.mkdir(parents=True, exist_ok=False)
    data = {"jarSha256":digest(jar), "playwright":version("playwright"), "temporaryCSS":CSS}
    with tempfile.TemporaryDirectory(dir=output) as scratch:
        local = Path(shutil.copyfile(jar, Path(scratch) / "release.jar"))
        if digest(local) != data["jarSha256"]:
            raise ValueError("JAR changed during copy")
        with test_server(verification_fixture=True, jar=local) as base, sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", headless=True)
            try:
                data["edge"] = browser.version
                page = browser.new_page(viewport={"width":1280, "height":850}, reduced_motion="reduce")
                page.goto(base + "/#/login")
                login(page, TEACHER)
                page.goto(base + "/#/teacher/courses")
                page.get_by_role("button", name="列表视图").click()
                expect(page.locator("#catalog-results .course-list tbody tr")).to_have_count(4)
                data["release"] = [inspect(page, w) for w in WIDTHS]
                style = page.add_style_tag(content=CSS)
                data["temporary"] = [inspect(page, w) for w in WIDTHS]
                style.evaluate("el=>el.remove()")
                data["restored"] = inspect(page, 320)
            finally:
                browser.close()
    if digest(jar) != data["jarSha256"]:
        raise ValueError("JAR changed during probe")
    (output / "results.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf8")


if __name__ == "__main__":
    capture(*(Path(p).resolve() for p in sys.argv[1:]))
