"""From backend, python -B -X utf8 run.py tested.jar new-folder."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path("tools").resolve()))
from enterprise_ui_test import login
from local_test_server import FIXTURE, assert_runtime_fixture_free, test_server
from playwright.sync_api import expect, sync_playwright


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def exercise(browser, base, out, log):
    endpoint = base + "/api/teacher/courses/crs_01/scoresheets/grp_01a"
    route = base + "/#/teacher/courses/crs_01?group=grp_01a"
    ctx = browser.new_context(viewport={"width":1280,"height":920}, reduced_motion="reduce")
    page = ctx.new_page()
    page.goto(base + "/#/login")
    login(page, ("teacher01", "123456"))
    peer = page.context.new_page()
    headers = page.evaluate("Store.headers()")
    writes = []
    for window in [page, peer]:
        window.on("request", lambda req: writes.append(req.method) if req.method == "PUT" and req.url == endpoint else None)
        window.goto(route)
        expect(window.locator('[data-student="stu_0101"]')).to_be_visible(timeout=15000)

    def get(url):
        response = page.request.get(url, headers=headers)
        assert response.status == 200
        return response.json()

    def state():
        sheet = get(endpoint)
        courses = get(base + "/api/teacher/courses")
        if isinstance(courses, dict):
            courses = courses["items"]
        course, = [course for course in courses if course["courseId"] == "crs_01"]
        group, = [group for group in get(base+"/api/teacher/gradebook")["groups"] if group["groupId"]=="grp_01a"]
        return dict(version=sheet["version"], locked=sheet["locked"], status=sheet["status"],
                    scores={row["studentId"]:row["score"] for row in sheet["scores"]},
                    stats=[course["stats"][key] for key in ("totalStudents","notRecorded","failed")],
                    group=[group[key] for key in ("members","recorded","below60","points")])

    def cell(window, i):
        return window.locator(f'input[data-student="stu_010{i}"]')

    def shot(window, name):
        path = out / f"{name}.png"
        window.screenshot(path=path, animations="disabled")
        log.setdefault("captures", {})[path.name] = digest(path)

    def save(window, button, tag):
        with window.expect_response(lambda r:r.url==endpoint and r.request.method=="PUT") as pending:
            window.locator(button).click()
        r = pending.value
        body = r.json()
        record = {"http":r.status,"payload":r.request.post_data_json}
        log[tag] = record
        if r.status==409:
            record.update({key:body[key] for key in ("error","yourVersion","currentVersion")})
            panel = window.locator(".score-conflict")
            expect(panel).to_be_visible(timeout=15000)
            record["messages"] = panel.inner_text()
            record["buttons"] = panel.locator("button").all_inner_texts()
            record["draft"] = [cell(window,i).input_value() for i in range(1,5)]
            shot(window,tag)
        else:
            assert r.status==200
            expect(window.locator('#draft-indicator')).to_have_text("已暂存",timeout=15000)
            record["savedVersion"] = body["version"]
            record["summary"] = window.locator("#score-summary").text_content()
        record["after"] = state()
        print(tag, record, flush=True)

    log["initial"] = state()
    invalid = {"version":6, "scores":[dict(studentId="stu_0101",score=84),dict(studentId="stu_0102",score=101)]}
    response = page.request.put(endpoint, data=invalid, headers=headers)
    result = response.json()
    log["invalid"] = dict(payload=invalid,http=response.status,error=result["error"],partialSave=result.get("partialSave"),fields=result["fieldErrors"],after=state())
    print("initial",log["initial"],"invalid",log["invalid"], flush=True)
    cell(peer,1).fill("59")
    cell(page,1).fill("80.5")
    cell(page,2).fill("60")
    save(page,"#ws-save","first")
    save(peer,"#ws-save","stale")
    save(peer,"#keep-mine","merge")
    expect(cell(peer,2)).to_have_value("60")
    log["mergedInputs"] = [cell(peer,i).input_value() for i in range(1,5)]
    cell(page,3).fill("90")
    save(page,"#ws-save","staleAgain")
    page.locator("#see-latest").click()
    page.locator('.decision-dialog [value="cancel"]').click()
    expect(cell(page,3)).to_have_value("90")
    log["afterCancel"] = cell(page,3).input_value()
    page.locator("#see-latest").click()
    page.locator('.decision-dialog [value="accept"]').click()
    expect(cell(page,3)).to_have_value("59.9",timeout=15000)
    log["discard"] = dict(inputs=[cell(page,i).input_value() for i in range(1,5)],after=state(),uiPut=len(writes))
    shot(page,"discard")
    print("discard",log["discard"],flush=True)


def main(jar, out):
    if not __debug__:
        raise RuntimeError("Assertions required")
    out.mkdir(exist_ok=False)
    assert_runtime_fixture_free(jar)
    log = dict(utc=datetime.now(timezone.utc).isoformat(),jar=digest(jar),fixture=digest(FIXTURE))
    with test_server(verification_fixture=True, jar=jar) as base, sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge",headless=True)
        log["edge"] = browser.version
        try:
            exercise(browser,base,out,log)
        finally:
            browser.close()
    assert log["jar"]==digest(jar)
    (out/"results.json").write_text(json.dumps(log,ensure_ascii=False,indent=2)+"\n","utf8")


if __name__=="__main__":
    main(*(Path(arg).resolve() for arg in sys.argv[1:]))

