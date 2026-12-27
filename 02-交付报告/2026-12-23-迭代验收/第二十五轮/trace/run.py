"""Run from backend, e.g. py -3.12 -B -X utf8 trace/run.py before path/to/app.jar fresh-dir."""
import hashlib
import json
import os
import shutil
import sys
import tempfile
import traceback
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(Path.cwd() / "tools"))

from playwright.sync_api import expect, sync_playwright

from enterprise_ui_test import STUDENT, TEACHER, login
from local_test_server import assert_runtime_fixture_free, test_server
from scenario import ADMIN, APPROVAL, arrange


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def navigate(page, role, section):
    labels = {"timetable": "课程表", "exams": "考试安排", "requests": "教务申请"}
    if role == "office" and section == "timetable":
        page.get_by_role("link", name="排课中心", exact=True).click()
    else:
        if role != "office":
            page.locator(".rail .campus-nav").click()
        if role != "student":
            page.get_by_role("button", name="全部教务" if role == "office" else "全部服务").click()
        menu = page.locator(".service-index" if role == "student" else "dialog[open] #staff-services")
        menu.get_by_role("link", name=labels[section], exact=True).click()
    expect(page.locator(".ac-content" if section == "requests" else "[data-list] tbody tr").first).to_be_visible()
    assert page.url.split("#")[-1] == "/campus/" + section


def locate(page, case):
    if case.section == "requests":
        row = page.locator("article.ac-request").filter(has_text=APPROVAL)
        expect(row).to_contain_text("已通过")
        expect(row).to_contain_text(case.day)
        expect(row.locator("[data-weekly-request] li")).to_have_count(3)
        return row, {"tab": "申请审核"}
    day = date.fromisoformat(case.day)
    monday = day - timedelta(days=day.weekday())
    label = f"{monday} 至 {monday + timedelta(days=6)}"
    page.get_by_role("combobox", name="按周筛选").select_option(label=label)
    page.get_by_role("group", name="按日期筛选").get_by_role("button", name=case.day).click()
    row = page.locator("[data-list] tbody tr").filter(has_text=case.course).filter(has_text=case.day)
    expect(row).to_be_visible()
    return row, {"week": label, "day": case.day}


def snapshot(page, case):
    if case.section == "requests":
        return {"tab": page.locator(".ac-desk nav [aria-current=page]").inner_text()}
    return {"week": page.locator("[data-week] option:checked").inner_text(),
            "day": page.locator(".sc-dates [aria-pressed=true]").get_attribute("data-date")}


def capture(target, masks, folder, filename):
    path = folder / (filename + ".png")
    target.screenshot(path=path, mask=masks, mask_color="#677783", animations="disabled")
    return {"name": path.name, "sha256": digest(path)}


def observation(page, case, mode, folder):
    width = page.viewport_size["width"]
    row, selection = locate(page, case)
    assert selection == snapshot(page, case)
    trigger = row.get_by_role("button", name="查创建记录")
    expected = int(mode == "after")
    expect(trigger).to_have_count(expected)
    result = dict(case=case.key, section=case.section, width=width, date=case.day, selection=selection,
                  entryCount=trigger.count(), originIndex=case.index, sourceCount=len(case.sessions),
                  bodyWidth=page.evaluate("document.documentElement.scrollWidth"))
    assert result["bodyWidth"] <= width
    prefix = f"{width}-{case.key}"
    if mode == "after":
        from check_dialog import exercise
        exercise(page, case, row, trigger, result, folder, prefix, capture)
    else:
        assert not page.locator("dialog[data-creation-record]").count()
        result["internalIdsShown"] = any(value in row.inner_text() for value in
                                         (*case.sessions, case.application, case.request) if value)
        assert not result["internalIdsShown"]
        if case.section != "requests":
            row.get_by_role("button", name="调整" if case.section == "exams" else "调课").scroll_into_view_if_needed()
    if case.section == "requests":
        result["source"] = capture(row, [row.locator("small")], folder, prefix + "-source")
    else:
        area = page.locator(".sc-view > .edu-card").first
        result["source"] = capture(area, [row.locator("td:nth-child(4)")], folder, prefix + "-source")
    return result


def audit(browser, base, cases, mode, folder):
    errors = []
    samples = []
    limits = []
    for role, account in (("office", ADMIN), ("teacher", TEACHER), ("student", STUDENT)):
        for width in (1280, 320):
            page = browser.new_page(viewport={"width": width, "height": 900}, locale="zh-CN")
            page.set_default_timeout(12000)
            page.on("pageerror", lambda exc: errors.append("pageerror"))
            page.goto(base + "/#/login")
            login(page, account)
            for section in ("timetable", "exams", "requests"):
                navigate(page, role, section)
                if role == "office":
                    for case in cases:
                        if case.section == section:
                            samples.append(observation(page, case, mode, folder))
                else:
                    if role == "teacher" and section == "requests":
                        expect(page.locator("article.ac-request").filter(has_text=APPROVAL)).to_contain_text("已通过")
                    count = page.get_by_role("button", name="查创建记录").count()
                    assert count == 0 and not page.locator("dialog[data-creation-record]").count()
                    limits.append(dict(role=role, section=section, width=width, entryCount=count))
            page.context.close()
    assert not errors
    return dict(samples=samples, nonOffice=limits, pageErrors=len(errors))


def main(mode, name, output):
    assert mode in ("before", "after")
    jar = Path(name).resolve(strict=True)
    signature = digest(jar)
    assert_runtime_fixture_free(jar)
    if mode == "before":
        assert signature == "88239d845b7e4d2863ecc99e9df2fd1afbb9d7130b0bc0864d9ab604a5a2fb45"
    destination = Path(output).resolve()
    assert not destination.exists()
    destination.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as work:
        copied = Path(work) / "app.jar"
        shutil.copyfile(jar, copied)
        assert digest(copied) == signature
        report_dir = Path(work) / "evidence"
        report_dir.mkdir()
        with test_server(jar=copied, verification_fixture=True) as base, sync_playwright() as pw:
            client = pw.request.new_context()
            cases = arrange(client, base)
            client.dispose()
            browser = pw.chromium.launch(channel="msedge")
            data = audit(browser, base, cases, mode, report_dir)
            scripts = ["scenario.py", "run.py"] + (["check_dialog.py"] if mode == "after" else [])
            data.update(mode=mode, jar=signature, scripts={p: digest(HERE / p) for p in scripts},
                        utc=datetime.now(timezone.utc).isoformat(timespec="seconds"), engine="msedge",
                        browser=browser.version, python=".".join(map(str, sys.version_info[:3])),
                        store="H2", humanAttempts=0)
            browser.close()
        assert digest(copied) == digest(jar) == signature
        (report_dir / "evidence.json").write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf8")
        report_dir.rename(destination)


if __name__ == "__main__":
    if len(sys.argv) != 4 or not __debug__ or sys.version_info[:2] != (3, 12):
        raise SystemExit("Use py -3.12 -B -X utf8 run.py before|after JAR NEW_DIRECTORY")
    for flag in ("DEBUG", "PWDEBUG", "NODE_DEBUG", "NODE_OPTIONS", "PLAYWRIGHT_DEBUG"):
        os.environ.pop(flag, None)
    try:
        main(*sys.argv[1:])
    except Exception as exc:
        # Deliberately omit exception messages, request payloads, response bodies and server output.
        frames = [f"{f.name}@{f.lineno}" for f in traceback.extract_tb(exc.__traceback__)
                  if Path(f.filename).parent.resolve() == HERE]
        raise SystemExit("FAIL " + type(exc).__name__ + " " + " / ".join(frames)) from None
    print("PASS", sys.argv[1], "10 office observations and 12 role checks in Edge")
