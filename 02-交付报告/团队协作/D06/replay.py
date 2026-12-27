"""Replay historical D06 login resources. Run from the repository root in an isolated folder."""
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit
import zipfile

sys.modules["_wmi"] = None
from playwright.sync_api import sync_playwright, expect

if len(sys.argv) != 2:
    raise SystemExit("Usage: python -B -X utf8 replay.py NEW_OUTPUT_DIRECTORY")
base = Path(sys.argv[1]).resolve()
base.mkdir(parents=True)
out = base / "results"
out.mkdir()
ref = "14baa722b95ff0ec78c7b7ccafbfe23178491af8"
new = "993e0fdbb0febfda02b452236bcde80c113be6ad"
prefix = "backend/src/main/resources/static/"
origin = "http://folio.test"
options = dict(demoMode=False, selfRegistrationEnabled=False, minPasswordLength=15, maxPasswordLength=128)
types = {".js":"text/javascript; charset=utf-8", ".css":"text/css; charset=utf-8", ".html":"text/html; charset=utf-8",
         ".webp":"image/webp", ".svg":"image/svg+xml", ".woff2":"font/woff2"}


def git(*cmd):
    return subprocess.check_output(["git", *cmd])


def replay(browser, assets, width, height, label):
    context = browser.new_context(viewport=dict(width=width, height=height), color_scheme="light",
                                  device_scale_factor=1, reduced_motion="reduce", locale="zh-CN",
                                  timezone_id="Asia/Shanghai", service_workers="block")
    page = context.new_page()
    page.set_default_timeout(7000)
    errors, requests, loaded = [], [], []
    page.on("pageerror", lambda e: errors.append(str(e)))

    def static(route):
        url = urlsplit(route.request.url)
        name = url.path.lstrip("/") or "index.html"
        if url.netloc != "folio.test" or route.request.method != "GET":
            errors.append("Skipped " + route.request.method + " " + url.geturl())
            route.abort()
        elif name == "api/auth/options":
            requests.append("GET /api/auth/options")
            route.fulfill(json=options)
        elif name in assets:
            loaded.append(name)
            route.fulfill(body=assets[name], content_type=types[Path(name).suffix])
        else:
            errors.append("Unknown " + name)
            route.abort()

    context.route("**/*", static)
    page.goto(origin + "/#/login")
    expect(page.locator("#auth-options")).to_contain_text("账号由学校或任课教师提供")
    page.evaluate("async () => {await document.fonts.ready; await Promise.all(Array.from(document.images, img => img.decode()));}")
    expect(page.locator("#login-btn")).to_be_visible()
    expect(page.locator("h1")).to_have_text("学序成绩册")
    selectors = [".plate-code", ".plate-caption", ".portal-heading h1", ".campus-plate", "#loginName", "#password", "#login-btn"]
    def describe(selector):
        loc = page.locator(selector)
        if not loc.count():
            return {"present":False}
        box = loc.bounding_box()
        return {"present":True, "visible":loc.is_visible(),
                "box":{k:round(v,2) for k,v in box.items()} if box else None}

    positions = {key:describe(key) for key in selectors}
    viewport = page.evaluate("() => [innerWidth,innerHeight,document.documentElement.scrollWidth,document.documentElement.scrollHeight]")
    assert viewport[0] == width == viewport[2], viewport
    assert positions[".plate-code"]["present"] == positions[".plate-caption"]["present"] == (label == "before")
    name = f"{label}-{width}.png"
    page.screenshot(path=out/name, animations="disabled")
    page.locator("#loginName").focus()
    results = []
    for selector, message in [("#loginName","登录名不能为空"),("#password","口令不能为空")]:
        page.keyboard.press("Enter")
        expect(page.locator("#login-err")).to_contain_text(message)
        expect(page.locator(selector)).to_be_focused()
        expect(page.locator(selector)).to_have_attribute("aria-invalid","true")
        results.append(dict(message=message, focused=selector, ariaInvalid=True))
        if selector == "#loginName":
            page.locator(selector).fill("demo-empty-check")
            page.keyboard.press("Tab")
            expect(page.locator("#password")).to_be_focused()
    assert requests == ["GET /api/auth/options"] and not errors, (requests, errors)
    context.close()
    return dict(viewportAndScroll=viewport, filename=name, sha256=hashlib.sha256((out/name).read_bytes()).hexdigest(),
                controls=positions, localRejections=results, stubRequests=requests, otherRequests=errors,
                resources=sorted(set(loaded)))


assert git("rev-parse",new+"^").decode().strip() == ref
report = dict(optionsStub=options, browser=None, environment="light, reduced motion, DPR 1, zh-CN, Asia/Shanghai", commits=[])
with tempfile.TemporaryDirectory(dir=base) as work:
    os.environ["TEMP"] = os.environ["TMP"] = work
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge")
        report["browser"] = "Microsoft Edge " + browser.version
        for commit,label in [(ref,"before"),(new,"after")]:
            with zipfile.ZipFile(io.BytesIO(git("archive", "--format=zip", commit, "--", prefix))) as archive:
                files = {n[len(prefix):]:archive.read(n) for n in archive.namelist() if n.startswith(prefix) and not n.endswith("/")}
            data = {"gitCommit":commit,"tree":git("rev-parse",commit+":"+prefix.rstrip("/")).decode().strip(),
                    "path":prefix,"resources":len(files),"viewports":[]}
            for w,h in [(1366,870),(390,844)]:
                view = replay(browser,files,w,h,label)
                print(label,w,view["controls"]["#login-btn"],view["controls"][".plate-code"],flush=True)
                data["viewports"].append(view)
            report["commits"].append(data)
        browser.close()
for old,after in zip(*(v["viewports"] for v in report["commits"])):
    for field in ["#loginName","#password","#login-btn"]:
        assert old["controls"][field]["box"] == after["controls"][field]["box"]
        print(field,old["controls"][field]["box"],after["controls"][field]["box"])
(out / "measurements.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
