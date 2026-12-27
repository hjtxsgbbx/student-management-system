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
    peer.close()
    page.bring_to_front()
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
    traces=[]
    def take(name, region):
        expect(region).to_be_focused()
        expect(region.locator("tbody tr")).to_have_count(4)
        last=region.locator("tbody tr").last
        expect(last).to_contain_text("86")
        def positions():
            return region.evaluate("""el => [el.scrollTop,el.scrollHeight,el.clientHeight,
                    el.closest('.body').scrollTop, document.activeElement===el]""")
        print(region.evaluate("""area => [getComputedStyle(area).overflowY,document.hasFocus(),
                    document.visibilityState,area.closest(".body").clientHeight]"""),flush=True)
        start=positions()
        print("Before",name,start,flush=True)
        page.keyboard.press("End")
        page.wait_for_timeout(450)
        end=positions()
        print("After",name,end,flush=True)
        probe="""el => {
          const r=el.getBoundingClientRect();
          return {top:r.top,bottom:r.bottom,visible:[r.top+5,r.bottom-5,(r.top+r.bottom)/2].every(y =>
            el.contains(document.elementFromPoint(r.left+r.width/2,y)))}
        }"""
        attempts=0
        while not last.evaluate(probe)["visible"] and attempts<8:
            page.keyboard.press("ArrowDown")
            page.wait_for_timeout(220)
            attempts+=1
        row=last.evaluate(probe)
        expect(region).to_be_focused()
        audit = section.evaluate("""(section, id) => {
          const area = id === 'snapshot' ? section.querySelector('#latest-snapshot') : section.querySelector('.conflict-rows');
          const measure = el => {
            const r=el.getBoundingClientRect();
            const x=r.left+r.width/2;
            const probes=[r.top+5,(r.top+r.bottom)/2,r.bottom-5];
            return {width:r.width,height:r.height,top:r.top,bottom:r.bottom,
                    inside:r.left>=0&&r.right<=innerWidth&&r.top>=0&&r.bottom<=innerHeight,
                    hit:probes.map(y=>el.contains(document.elementFromPoint(x,y)))};
          };
          const cap = area.querySelector('#snapshot-version');
          return {buttons:['#preview-latest','#keep-mine','#see-latest'].map(q=>measure(section.querySelector(q))),
                  title:measure(section.querySelector('#conflict-title')),
                  columns:[...area.querySelectorAll('thead th')].map(measure),
                  cells:[...area.querySelectorAll('tbody tr:last-child td')].map(measure),
                  caption:cap && measure(cap), label:cap && cap.textContent.trim()};
        }""", name)
        checked = [audit["title"], *audit["buttons"], *audit["columns"], *audit["cells"]]
        if name == "snapshot":
            assert f"v{version}" in audit["label"]
            checked.append(audit["caption"])
        assert min(min(b["width"],b["height"]) for b in audit["buttons"]) >= 24
        assert all(o["inside"] and all(o["hit"]) for o in checked), audit
        path=target/(name+".png")
        page.screenshot(path=path,animations="disabled")
        traces.append(dict(region=name,geometry=audit,down=attempts,last=row,initial=start,afterEnd=end,final=positions(),sha256=sha(path)))
        print(traces[-1],flush=True)
        assert row["visible"] and attempts == 0
    expect(section.locator("#conflict-title")).to_be_focused()
    page.keyboard.press("Tab")
    take("differences",section.locator(".conflict-rows").first)
    page.keyboard.press("Tab")
    expect(button).to_be_focused()
    page.keyboard.press("Enter")
    for control in ("#keep-mine","#see-latest","#latest-snapshot"):
        page.keyboard.press("Tab")
        expect(section.locator(control)).to_be_focused()
    take("snapshot",snap)
    for control in ("#see-latest","#keep-mine","#preview-latest"):
        page.keyboard.press("Shift+Tab")
        expect(section.locator(control)).to_be_focused()
    page.keyboard.press("Space")
    expect(snap).to_be_hidden()
    expect(button).to_be_focused()
    expect(mine).to_have_value("79.5")
    assert writes==["PUT"] and not errors
    context.close()
    return dict(width=width,height=height,conflict=409,observedVersion=version,
                keyEvidence=traces,finalFocus="preview-latest",sheetRequests=writes,unchangedDraft="79.5")


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    jar = Path(sys.argv[1]).resolve(strict=True)
    target = Path(sys.argv[2]).resolve()
    target.mkdir(parents=True,exist_ok=False)
    initial = sha(jar)
    many = True
    assert_runtime_fixture_free(jar)
    data = {"jar":initial,"fixture":sha(FIXTURE),"cases":[]}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge")
        data["edge"]=browser.version
        for width in [320]:
            with test_server(jar=jar,verification_fixture=True) as base:
                data["cases"].append(capture(browser,base,width,target,568,many))
                print("PASS",width)
        browser.close()
    assert sha(jar)==initial
    (target/"results.json").write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf8")
