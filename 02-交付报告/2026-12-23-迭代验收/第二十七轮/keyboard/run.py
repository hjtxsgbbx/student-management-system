"""Edge keyboard-only creation lookup. Run from backend with a new output directory."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import traceback
from datetime import date, datetime, timedelta, timezone
from urllib.parse import parse_qs, urlsplit

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(Path.cwd() / "tools"))
from enterprise_ui_test import login
from local_test_server import assert_runtime_fixture_free, test_server
from playwright.sync_api import expect, sync_playwright
from scenario import ADMIN, APPROVAL, arrange


def sha(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def shot(page, folder, case, control, key):
    # Capture the visible pixels without making the browser scroll the target for us.
    bounds = control.bounding_box()
    assert bounds and min(bounds['x'], bounds['y']) >= 0
    file = folder / f"{page.viewport_size['width']}-{case.key}-{key}.png"
    page.screenshot(path=file, clip=bounds)
    return dict(name=file.name, sha256=sha(file))


def week_metrics(control, label):
    expect(control.locator("option:checked")).to_have_text(label)
    # This app uses a CSS base-select. Include the picker icon, its outer edge and the gap.
    return control.evaluate("""el => {
        const s = getComputedStyle(el), ctx = document.createElement('canvas').getContext('2d');
        ctx.font = [s.fontStyle, s.fontWeight, s.fontSize, s.fontFamily].join(' ');
        ctx.letterSpacing = s.letterSpacing === 'normal' ? '0px' : s.letterSpacing;
        const label = el.selectedOptions[0].label;
        const text = Math.ceil(ctx.measureText(label).width);
        const icon = getComputedStyle(el, '::picker-icon');
        const iconWidth = parseFloat(icon.width) + (icon.boxSizing==='border-box' ? 0 :
            parseFloat(icon.borderLeftWidth) + parseFloat(icon.borderRightWidth));
        const arrowReserve = iconWidth + parseFloat(icon.marginRight) + parseFloat(s.columnGap);
        const available = Math.floor(el.clientWidth - parseFloat(s.paddingLeft) - parseFloat(s.paddingRight) - arrowReserve);
        if (s.appearance!=='base-select' || !Number.isFinite(arrowReserve) || arrowReserve<1)
            throw new Error("Unmeasured picker");
        return {label, text, available, fits: text<=available, arrowReserve};
    }""")


def press_to(page, target, name, results):
    expect(target).to_be_visible()
    for _ in range(70):
        if target.evaluate("e=>document.activeElement===e"):
            break
        results["keys"].append("Tab")
        page.keyboard.press("Tab")
    expect(target).to_be_focused()
    # Allow native scroll/focus and application transitions to settle.
    page.wait_for_function("""e=>{
        const b=e.getBoundingClientRect();
        return e.contains(document.elementFromPoint(b.x+b.width/2,b.y+b.height/2));
    }""", arg=target.element_handle())
    target.evaluate("e=>Promise.all(e.getAnimations({subtree:false}).filter(a=>a.effect.getTiming().iterations === 1).map(a=>a.finished.catch(()=>null)))")
    page.evaluate("()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>r(true))))")
    report = target.evaluate("""e=>{
        const b=e.getBoundingClientRect();
        const onWidth = Math.min(innerWidth,b.right)-Math.max(0,b.left);
        const onHeight = Math.min(innerHeight,b.bottom)-Math.max(0,b.top);
        return {left:b.left, top:b.top, width:b.width, height:b.height, onWidth, onHeight,
            focusVisible:e.matches(':focus-visible'),
            visible:b.left>=0 && b.top>=0 && b.right<=innerWidth+0.5 && b.bottom<=innerHeight+0.5,
            centerHit:e.contains(document.elementFromPoint(b.x+b.width/2,b.y+b.height/2)),
            minSize:onWidth>=24 && onHeight>=24};
    }""")
    assert report["minSize"] and report["centerHit"] and report["focusVisible"]
    assert report["visible"]
    results["controls"].append(dict(name=name, atKey=len(results["keys"]), **report))


def run_path(page, case, mode, folder):
    width = page.viewport_size["width"]
    print("route", mode, width, case.key, flush=True)
    r = dict(width=width, path=case.key, keys=[], controls=[], shots=[])
    keys = r["keys"]

    def press(key):
        page.keyboard.press(key)
        keys.append(key)

    def reach(target, label):
        press_to(page, target, label, r)

    def open_link(container, name):
        reach(container.get_by_role("link", name=name, exact=True), name)
        press("Enter")

    assert page.url.split("#")[-1] == "/campus/home"
    if case.key == "last":
        open_link(page.locator(".rail"), "排课中心")
    else:
        reach(page.get_by_role("button", name="全部教务"), "全部教务")
        press("Enter")
        index = page.locator("dialog[open] #staff-services")
        open_link(index, "教务申请" if case.key == "approval" else "考试安排")
    r["navigationKeys"] = start = len(keys)
    expect(page).to_have_url(page.url.split("#")[0] + "#/campus/" + case.section)
    initial_url = page.url
    if case.key == "approval":
        row = page.locator("article.ac-request").filter(has_text=APPROVAL)
        expect(row).to_contain_text("已通过")
        expect(row).to_contain_text(case.day)
        expect(row.locator("[data-weekly-request] li")).to_have_count(3)
        jump = page.locator("[data-jump-approved]")
        if mode == "after":
            expect(jump).to_be_visible()
            reach(jump, "跳到已通过的补课")
            r["shots"].append(shot(page, folder, case, jump, "jump"))
            press("Enter")
        else:
            expect(jump).to_have_count(0)
    else:
        week = page.get_by_role("combobox", name="按周筛选")
        locator = page.get_by_role("textbox", name="查找日期")
        reach(locator, "查找日期")
        day = date.fromisoformat(case.day)
        monday = day - timedelta(days=day.weekday())
        label = f"{monday} 至 {monday+timedelta(days=6)}"
        for digit in day.strftime("%Y%m%d"):
            press(digit)
        press("Enter")
        region = page.locator("[data-list] [role=region]")
        expect(region).to_be_focused()
        expect(locator).to_have_value(case.day)
        r["week"] = week_metrics(week, label)
        print("week", r["week"], flush=True)
        assert r["week"]["fits"]
        r["shots"].append(shot(page, folder, case, week, "week"))
        date_button = page.get_by_role("group", name="按日期筛选").get_by_role("button", name=case.day)
        expect(date_button).to_have_attribute("aria-pressed", "true")
        row = page.locator("[data-list] tbody tr").filter(has_text=case.course).filter(has_text=case.day)
    trigger = row.get_by_role("button", name="查创建记录")
    if case.key == "approval" and mode == "after":
        expect(trigger).to_be_focused()
        expect(page.locator("dialog[open]")).to_have_count(0)
    reach(trigger, "查创建记录")
    r.update(toTriggerTabs=keys[start:].count("Tab"), toTriggerKeys=len(keys)-start)
    print("trigger", r["toTriggerTabs"], r["toTriggerKeys"], flush=True)
    if case.key == "approval" and mode == "after":
        assert r["toTriggerTabs"] <= 5 and r["toTriggerKeys"] == r["toTriggerTabs"]+1
    r["shots"].append(shot(page, folder, case, trigger, "trigger"))
    kind = "creationSession" if case.index else "creationApplication"
    lookup = case.sessions[case.index-1] if case.index else case.application
    with page.expect_response(lambda resp: urlsplit(resp.url).path == "/api/campus/history") as pending:
        press("Enter")
    response = pending.value
    assert response.status == 200 and response.request.method == "GET"
    assert parse_qs(urlsplit(response.url).query) == {"kind": [kind], "q": [lookup]}
    [record] = response.json()["rows"]
    assert record["requestId"] == case.request and tuple(record["sessionIds"]) == case.sessions
    dialog = page.locator("dialog[data-creation-record][open]")
    close = dialog.get_by_role("button", name="关闭", exact=True)
    expect(close).to_be_focused()
    expect(dialog).to_contain_text(record["actor"])
    expect(dialog).to_contain_text(case.request)
    if case.index:
        expect(dialog).to_contain_text(f"当前第 {case.index} 场")
    else:
        expect(dialog).to_contain_text(case.application)
    reach(close, "关闭")
    press("Escape")
    expect(dialog).to_have_count(0)
    expect(trigger).to_be_focused()
    expect(trigger).to_be_in_viewport()
    assert page.url == initial_url
    if case.index:
        expect(date_button).to_have_attribute("aria-pressed", "true")
        expect(week.locator("option:checked")).to_have_text(label)
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    r.update(query=kind, checkedIds=len(case.sessions), focusReturned=True, sameLocation=True,
             http=200, matches=1, noOverflow=True)
    if case.index:
        assert len(keys) < (52 if case.key=="last" else 45)
        r["edgeCases"] = check_date_errors(page, locator, week, label, case.day, date_button)
    return r


def check_date_errors(page, locator, week, label, day, selected):
    observed = []
    feedback = page.locator("#sc-jump-feedback")
    for value, expected in [("20970229", "请填入有效日期"), ("04-01", "请填入有效日期"),
                            ("2097-12-28", "保留当前筛选"), (day, day)]:
        for _ in range(42):
            if locator.evaluate("el=>el===document.activeElement"):
                break
            page.keyboard.press("Shift+Tab")
        expect(locator).to_be_focused()
        page.keyboard.press("Control+a")
        for digit in value:
            page.keyboard.press(digit)
        page.keyboard.press("Enter")
        expect(feedback).to_contain_text(expected)
        expect(week.locator("option:checked")).to_have_text(label)
        expect(selected).to_have_attribute("aria-pressed", "true")
        if expected.startswith("请"):
            expect(locator).to_have_attribute("aria-invalid", "true")
        else:
            assert locator.get_attribute("aria-invalid") is None
        observed.append(dict(value=value, status=feedback.inner_text(), selection=day))
    return observed


def main(mode, jar_name, output):
    assert mode in ("before", "after")
    jar = Path(jar_name).resolve(strict=True)
    signature = sha(jar)
    assert_runtime_fixture_free(jar)
    assert mode == "after"
    destination = Path(output).resolve()
    assert not destination.exists()
    destination.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as work:
        copied = Path(work) / "app.jar"
        shutil.copyfile(jar, copied)
        assert sha(copied) == signature
        folder = Path(work) / "measurements"
        folder.mkdir()
        samples = []
        errors = []
        with test_server(jar=copied, verification_fixture=True) as base, sync_playwright() as pw:
            client = pw.request.new_context()
            cases = {v.key: v for v in arrange(client, base)}
            client.dispose()
            browser = pw.chromium.launch(channel="msedge")
            for width in (320, 1280):
                for key in ("approval", "last", "exam"):
                    page = browser.new_page(viewport={"width":width,"height":900}, locale="zh-CN")
                    page.set_default_timeout(8000)
                    page.on("pageerror", lambda _: errors.append(key))
                    page.goto(base + "/#/login")
                    login(page, ADMIN)
                    samples.append(run_path(page, cases[key], mode, folder))
                    page.context.close()
            data = dict(mode=mode, jar=signature, scripts={p: sha(HERE / p) for p in ("run.py", "scenario.py")},
                        utc=datetime.now(timezone.utc).isoformat(timespec="seconds"), engine="msedge",
                        browser=browser.version, python=".".join(map(str,sys.version_info[:3])),
                        store="H2", humanAttempts=0, pageErrors=len(errors), samples=samples)
            browser.close()
        assert not errors and sha(copied) == sha(jar) == signature
        (folder / "evidence.json").write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf8")
        folder.rename(destination)


if __name__ == "__main__":
    if len(sys.argv)!=4 or not __debug__ or sys.version_info[:2] != (3,12):
        raise SystemExit("Use py -3.12 -B -X utf8 run.py before|after JAR NEW_DIRECTORY")
    for flag in list(os.environ):
        if flag.upper() in ("DEBUG", "PWDEBUG", "NODE_DEBUG", "NODE_OPTIONS", "PLAYWRIGHT_DEBUG") or any(
                s in flag.upper() for s in ("SECRET", "TOKEN", "PASSWORD", "API_KEY")):
            os.environ.pop(flag, None)
    try:
        main(*sys.argv[1:])
    except Exception as exc:
        frames = [f"{f.name}@{f.lineno}" for f in traceback.extract_tb(exc.__traceback__)
                  if Path(f.filename).parent.resolve() == HERE]
        raise SystemExit("FAIL " + type(exc).__name__ + " " + " / ".join(frames)) from None
    print("PASS", sys.argv[1], "six keyboard-only routes")
