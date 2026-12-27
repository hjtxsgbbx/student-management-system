"""Confirm S05 and the v6/v7 example in S18 in an isolated teaching database."""
from pathlib import Path
import hashlib
import json
import sys
from playwright.sync_api import expect, sync_playwright

sys.path.insert(0,str(Path("tools").resolve()))
import e2e_test
from local_test_server import test_server, FIXTURE, assert_runtime_fixture_free


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_class(page, other, base, out):
    def request(method,path,status=200,data=None,actor=page):
        res = actor.request.fetch(base+"/api/"+path,method=method,
                                  headers=actor.evaluate("Store.headers()"),data=data)
        assert res.status==status
        return res.json()

    def membership():
        items = request("GET","classes/cls_01/students?page=1&pageSize=20")["items"]
        roster = request("GET","teacher/courses/crs_01/members")
        return (sorted(row["studentId"] for row in items),roster["groups"],roster["members"])

    before = membership()
    changed = request("PATCH","classes/cls_01",data={"name":"计算机一班修正"})
    actual = next(row for row in request("GET","classes")["items"] if row["classId"]=="cls_01")
    assert actual["classId"]==changed["classId"] and actual["name"]==changed["name"]=="计算机一班修正"
    assert before==membership()
    counts = [len(part) for part in before]
    assert counts==[6,2,8]
    temp = request("POST","classes",201,{"name":"待撤销班"})["classId"]
    page.goto(base+"/#/teacher/classes")
    row = page.locator(f'[data-class="{temp}"]')
    row.click()
    page.click("#rename-class")
    page.fill("#cls-name","正在改名的班")
    request("DELETE","classes/"+temp,actor=other)
    with page.expect_response(lambda r:r.request.method=="GET" and r.url==base+"/api/classes") as refreshed:
        with page.expect_response(lambda r:r.request.method=="PATCH" and r.url==base+"/api/classes/"+temp) as patched:
            page.click("#cls-ok")
        assert patched.value.status==404 and patched.value.json()["error"]=="NOT_FOUND"
        notice=page.locator("#toast-host .toast.bad")
        expect(notice).to_have_text("该班级已被删除")
        text=notice.inner_text()
        notice.screenshot(path=out/"deleted.png",animations="disabled")
    assert refreshed.value.ok and not any(r["classId"]==temp for r in refreshed.value.json()["items"])
    expect(row).to_have_count(0)
    expect(page.locator("[data-class]").first).to_be_visible()
    return dict(sameId=True,unchanged=counts,status=patched.value.status,error=patched.value.json()["error"],
                message=text,refreshStatus=refreshed.value.status,deletedVisible=False)


def check_conflict(page, base, out):
    url=base+"/#/teacher/courses/crs_01?group=grp_01b"
    peer=page.context.new_page()
    peer.goto(url)
    first='input[data-student="stu_0201"]'
    second='input[data-student="stu_0202"]'
    def save(value):
        peer.fill(second,str(value))
        with peer.expect_response("**/scoresheets/grp_01b") as result:
            peer.click("#ws-save")
        assert result.value.ok
        expect(peer.locator("#draft-indicator")).to_have_text("已暂存")
        return result.value.json()["version"]

    versions=[save(v) for v in (65,70,75)]
    assert versions==[4,5,6]
    page.goto(url)
    mine=page.locator(first)
    mine.fill("79.5")
    expect(page.locator(second)).to_have_value("75")
    assert save(0)==7
    calls=[]
    page.on("request",lambda r:calls.append(r.method) if "/scoresheets/" in r.url else None)
    with page.expect_response("**/scoresheets/grp_01b") as stale:
        page.click("#ws-save")
    body=stale.value.json()
    assert stale.value.status==409 and body["error"]=="STALE_VERSION"
    assert stale.value.request.post_data_json["version"]==body["yourVersion"]==6
    assert body["currentVersion"]==7
    button=page.locator("#preview-latest")
    keep=page.locator("#keep-mine")
    expect(button).to_be_visible()
    expect(keep).to_be_visible()
    labels=[keep.inner_text(),button.inner_text()]
    assert labels[0].startswith("保留我填的") and labels[1]=="查看最新值"
    expect(mine).to_have_value("79.5")
    button.click()
    expect(page.locator("#latest-snapshot caption")).to_contain_text("v7")
    expect(page.locator("#latest-snapshot tbody tr").nth(1).locator("td").last).to_have_text("0")
    page.locator(".score-conflict").screenshot(path=out/"conflict-v7.png",animations="disabled")
    expect(mine).to_have_value("79.5")
    assert calls==["PUT"]
    with page.expect_response("**/scoresheets/grp_01b") as saved:
        keep.click()
    sent=saved.value.request.post_data_json
    assert sent=={"version":7,"scores":[{"studentId":"stu_0201","score":79.5}]}
    saved_version=saved.value.json()["version"]
    assert saved.value.ok and saved_version==8
    expect(page.locator("#draft-indicator")).to_have_text("已暂存")
    page.reload()
    expect(mine).to_have_value("79.5")
    expect(page.locator(second)).to_have_value("0")
    peer.close()
    return dict(initial=versions,sent=body["yourVersion"],latest=body["currentVersion"],
                status=stale.value.status,error=body["error"],controls=labels,
                previewReads=0,retryRows=len(sent["scores"]),saved=saved_version,
                readback=[mine.input_value(),page.locator(second).input_value()])


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Use assertions")
    jar=Path(sys.argv[1]).resolve(strict=True)
    out=Path(sys.argv[2]).resolve()
    out.mkdir(parents=True,exist_ok=False)
    assert_runtime_fixture_free(jar)
    result=dict(jar=digest(jar),fixture=digest(FIXTURE))
    with test_server(jar=jar,verification_fixture=True) as base, sync_playwright() as pw:
        e2e_test.BASE=base
        browser=pw.chromium.launch(channel="msedge")
        result["edge"]=browser.version
        context=browser.new_context(viewport={"width":1366,"height":1120},reduced_motion="reduce")
        teacher=context.new_page()
        e2e_test.login(teacher,e2e_test.TEACHER)
        other=browser.new_page()
        e2e_test.login(other,("teacher02",e2e_test.TEACHER[1]))
        result["S05"]=check_class(teacher,other,base,out)
        print("S05 passed",flush=True)
        result["S18"]=check_conflict(teacher,base,out)
        print("S18 passed",flush=True)
        browser.close()
    assert result["jar"]==digest(jar)
    result["shots"]={f.name:digest(f) for f in out.glob("*.png")}
    (out/"results.json").write_text(json.dumps(result,indent=2,ensure_ascii=False)+"\n",encoding="utf8")
