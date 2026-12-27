"""Capture S18 with the packaged app and two windows on a disposable teaching dataset."""
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path("tools").resolve()))
from local_test_server import test_server, FIXTURE, assert_runtime_fixture_free
from playwright.sync_api import sync_playwright, expect

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save_screenshot(node, path):
    node.screenshot(path=path, animations="disabled")
    return {"file":path.name,"sha256":sha(path)}


def capture(browser, base, width, target, height, many):
    import e2e_test
    e2e_test.BASE = base
    context = browser.new_context(viewport={"width":width,"height":height},reduced_motion="reduce")
    page = context.new_page()
    errors = []
    page.on("pageerror",lambda _: errors.append("script error"))
    e2e_test.login(page,e2e_test.TEACHER)
    url = base+"/#/teacher/courses/crs_01?group=grp_01b"
    page.goto(url)
    first = 'input[data-student="stu_0201"]'
    second = 'input[data-student="stu_0202"]'
    mine = page.locator(first)
    mine.fill("79.5")
    peer = context.new_page()
    peer.goto(url)
    peer.fill(second,"0")
    if many:
        peer.fill('input[data-student="stu_0203"]', "69")
        peer.fill('input[data-student="stu_0204"]', "86")
    peer.click("#ws-save")
    expect(peer.locator("#draft-indicator")).to_have_text("已暂存")
    writes = []
    page.on("request",lambda r: writes.append(r.method) if "/scoresheets/" in r.url else None)
    with page.expect_response("**/scoresheets/grp_01b") as stale:
        page.click("#ws-save")
    assert stale.value.status == 409 and stale.value.json()["error"] == "STALE_VERSION"
    version = stale.value.json()["currentVersion"]
    section = page.locator("#ws-msg .score-conflict")
    expect(section).to_be_visible()
    button = section.locator("#preview-latest")
    snap = section.locator("#latest-snapshot")
    def visible_state():
        return section.evaluate('''panel => ['#conflict-title','#preview-latest','#keep-mine','#see-latest'].map(selector => {
            const el=panel.querySelector(selector), rect=el.getBoundingClientRect();
            const hit=(x,y)=>el.contains(document.elementFromPoint(x,y));
            return {selector, width:rect.width, height:rect.height, top:rect.top, bottom:rect.bottom, center:hit(rect.left+rect.width/2,rect.top+rect.height/2),
                    fits:[rect.top+5,rect.bottom-5].every(y=>hit(rect.left+rect.width/2,y))};
        })''')
    def viewport_shot(name):
        path=target/f"{name}-viewport-{width}.png"
        page.screenshot(path=path,animations="disabled")
        return {"file":path.name,"sha256":sha(path)}
    closed_state=visible_state()
    closed_view=viewport_shot("collapsed")
    before = save_screenshot(section,target/f"collapsed-{width}.png")
    expect(button).to_have_attribute("aria-expanded","false")
    button.focus()
    page.keyboard.press("Enter")
    expect(button).to_be_focused()
    expect(snap.locator("#snapshot-version")).to_contain_text(f"v{version}")
    expect(snap.locator("tbody tr")).to_have_count(4)
    expect(mine).to_have_value("79.5")
    scores = snap.locator("tbody tr td:last-child").all_text_contents()
    assert scores == (["未录入","0","69","86"] if many else ["未录入","0","88","45"]),scores
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    opened_state=visible_state()
    opened_view=viewport_shot("expanded")

    opened = save_screenshot(section,target/f"expanded-{width}.png")
    page.keyboard.press("Space")
    expect(snap).to_be_hidden()
    expect(mine).to_have_value("79.5")
    again_state=visible_state()
    again_view=viewport_shot("closed-again")
    expect(button).to_be_focused()
    if width == 320:
        assert all(i["center"] and i["fits"] for i in closed_state + opened_state + again_state)
    assert writes == ["PUT"]
    with page.expect_response("**/scoresheets/grp_01b") as reply:
        page.click("#keep-mine")
    data = reply.value.request.post_data_json
    assert data == {"version":version,"scores":[{"studentId":"stu_0201","score":79.5}]}
    assert reply.value.ok and reply.value.json()["version"] == version+1
    expect(section).to_have_count(0)
    page.reload()
    expect(mine).to_have_value("79.5")
    expect(page.locator(second)).to_have_value("0")
    assert writes.count("PUT")==2 and not errors
    context.close()
    return dict(width=width,height=height,conflict=409,observedVersion=version,savedVersion=version+1,preview=scores,
                changes=1,previewSheetRequests=0,sheetRequests=writes,readback=[79.5,0],
                collapsed=before,expanded=opened,closedViewport=closed_view,openedViewport=opened_view,
                before=closed_state,after=opened_state,closedAgain=again_state,againViewport=again_view,many=many)


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    jar = Path(sys.argv[1]).resolve(strict=True)
    target = Path(sys.argv[2]).resolve()
    target.mkdir(parents=True,exist_ok=False)
    initial = sha(jar)
    many = len(sys.argv)>4 and sys.argv[4]=="--many"
    assert_runtime_fixture_free(jar)
    data = {"jar":initial,"fixture":sha(FIXTURE),"cases":[]}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge")
        data["edge"]=browser.version
        for width in ([320] if many or sys.argv[3]=="568" else [1366,320]):
            with test_server(jar=jar,verification_fixture=True) as base:
                data["cases"].append(capture(browser,base,width,target,int(sys.argv[3]),many))
                print("PASS",width)
        browser.close()
    assert sha(jar)==initial
    (target/"results.json").write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf8")
