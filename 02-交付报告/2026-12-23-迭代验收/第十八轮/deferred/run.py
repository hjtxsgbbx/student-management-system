"""Record the ordinary-grade retry after a live two-stage exam deferral."""
from hashlib import sha256
from pathlib import Path
import json
import sys

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path("tools").resolve()))
from local_test_server import test_server, FIXTURE, assert_runtime_fixture_free
from results_ui_test import pending_deferral


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def run(page, course, approve, base, folder):
    page.set_viewport_size({"width":1280,"height":1030})
    page.goto(base + f"/#/teacher/courses/{course}")
    first = page.locator('input[data-student="stu_0101"]')
    second = page.locator('input[data-student="stu_0102"]')
    first.fill("75")
    second.fill("88")
    approve()
    submitted = []
    def watch(req):
        if req.method == "PUT" and "/scoresheets/" in req.url:
            submitted.append(req.post_data_json)
    page.on("request",watch)
    def click(button):
        with page.expect_response(lambda res: res.request.method=="PUT" and "/scoresheets/" in res.url) as event:
            button.click()
        return event.value
    conflict=page.locator(".score-conflict")
    retry=page.locator("#keep-mine")
    dialog=page.locator(".decision-dialog[open]")
    initial=click(page.locator("#ws-save"))
    version=initial.json()["currentVersion"]
    assert initial.status==409 and initial.json()["error"]=="STALE_VERSION"
    expect(retry).to_have_text("只暂存其他 1 项")
    expect(conflict.locator("#conflict-help")).to_contain_text("缓考")
    conflict.screenshot(path=folder/"review.png",animations="disabled")
    retry.click()
    expect(dialog).to_contain_text("成功后，不能暂存的 1 项输入将被放弃")
    dialog.screenshot(path=folder/"confirm.png",animations="disabled")
    dialog.locator("[value=cancel]").click()
    expect(dialog).to_have_count(0)
    expect(first).to_have_value("75")
    expect(second).to_have_value("88")
    after_cancel=len(submitted)
    first.focus()
    page.keyboard.press("Control+s")
    expect(conflict.locator("h3")).to_be_focused()
    after_key=len(submitted)
    page.click("#ws-save")
    expect(conflict.locator("h3")).to_be_focused()
    assert after_cancel==after_key==len(submitted)==1
    retry.click()
    expect(dialog).to_contain_text("缓考")
    peer=page.context.new_page()
    peer.goto(page.url)
    peer.fill('input[data-student="stu_0103"]',"91")
    peer.click("#ws-save")
    expect(peer.locator("#draft-indicator")).to_have_text("已暂存")
    peer.close()
    repeated=click(dialog.locator("[value=accept]"))
    assert repeated.status==409 and repeated.json()["currentVersion"]==version+1
    expect(conflict).to_contain_text("91")
    expect(first).to_have_value("75")
    expect(second).to_have_value("88")
    conflict.screenshot(path=folder/"second.png",animations="disabled")
    retry.click()
    saved=click(dialog.locator("[value=accept]"))
    final=saved.json()["version"]
    assert saved.ok and final==version+2
    expect(page.locator("#draft-indicator")).to_have_text("已暂存")
    page.reload()
    expect(first).to_have_value("75")
    expect(second).to_have_count(0)
    expect(page.locator('input[data-student="stu_0103"]')).to_have_value("91")
    expect(page.locator(".score-table tr[data-row]").filter(has_text="2026010102")).to_contain_text("缓考")
    valid={"studentId":"stu_0101","score":75}
    assert len(submitted)==3 and submitted[0]["scores"]==[valid,{"studentId":"stu_0102","score":88}]
    assert submitted[1:]==[{"version":v,"scores":[valid]} for v in [version,version+1]]
    return dict(statuses=[initial.status,repeated.status,saved.status],
                sent=[s["version"] for s in submitted],rowCounts=[len(s["scores"]) for s in submitted],
                savedVersion=final,afterCancel=after_cancel,afterShortcut=after_key,
                readback=[first.input_value(),"缓考",page.locator('input[data-student="stu_0103"]').input_value()])


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Run without -O")
    jar=Path(sys.argv[1]).resolve(strict=True)
    folder=Path(sys.argv[2]).resolve()
    folder.mkdir(parents=True,exist_ok=False)
    assert_runtime_fixture_free(jar)
    record=dict(jar=digest(jar),fixture=digest(FIXTURE))
    with test_server(jar=jar,verification_fixture=True) as base, sync_playwright() as pw:
        browser=pw.chromium.launch(channel="msedge")
        record["edge"]=browser.version
        with pending_deferral(browser,base) as (teacher,course,approve):
            record["result"]=run(teacher,course,approve,base,folder)
        browser.close()
    assert record["jar"]==digest(jar)
    record["shots"]={f.name:digest(f) for f in folder.glob("*.png")}
    (folder/"results.json").write_text(json.dumps(record,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    print("PASS",record["result"])
