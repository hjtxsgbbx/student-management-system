"""Use real saved versions in two browser tabs and reach the snapshot by keyboard."""
from pathlib import Path
import json
import sys
from hashlib import sha256
from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path("tools").resolve()))
from local_test_server import test_server, FIXTURE, assert_runtime_fixture_free
import e2e_test

if not __debug__:
    raise ValueError("Assertions required")
jar = Path(sys.argv[1]).resolve(strict=True)
target = Path(sys.argv[2]).resolve()
target.mkdir(parents=True, exist_ok=False)
assert_runtime_fixture_free(jar)
data = {"jar":sha256(jar.read_bytes()).hexdigest(),"fixture":sha256(FIXTURE.read_bytes()).hexdigest(),"cases":[]}
with test_server(jar=jar,verification_fixture=True) as base, sync_playwright() as pw:
    e2e_test.BASE = base
    browser = pw.chromium.launch(channel="msedge")
    data["edge"]=browser.version
    context = browser.new_context(reduced_motion="reduce")
    page = context.new_page()
    e2e_test.login(page,e2e_test.TEACHER)
    url = base+"/#/teacher/courses/crs_01?group=grp_01b"
    for i,(width,height) in enumerate([(800,320),(844,390)]):
        page.set_viewport_size(dict(width=width,height=height))
        page.goto(url) if not i else page.reload()
        mine=page.locator('input[data-student="stu_0201"]')
        mine.fill("79.5")
        peer=context.new_page()
        peer.goto(url)
        for n,value in enumerate((["0","69","86"],["1","68","87"])[i],2):
            peer.fill(f'input[data-student="stu_020{n}"]',value)
        peer.click("#ws-save")
        expect(peer.locator("#draft-indicator")).to_have_text("已暂存")
        peer.close()
        page.bring_to_front()
        writes=[]
        def monitor(req):
            if "/scoresheets/" in req.url:
                writes.append(req.method)
        page.on("request",monitor)
        with page.expect_response("**/scoresheets/grp_01b") as stale:
            page.click("#ws-save")
        assert stale.value.status==409
        current=stale.value.json()["currentVersion"]
        panel=page.locator(".score-conflict")
        steps=[]
        def check(key,selector):
            if key:
                page.keyboard.press(key)
            active=panel.locator(selector)
            expect(active).to_be_focused()
            page.wait_for_timeout(230)
            report=active.evaluate("""el=>{
              const r=el.getBoundingClientRect();
              const hits=[r.top+5,(r.top+r.bottom)/2,r.bottom-5].map(y=>
                el.contains(document.elementFromPoint(r.left+r.width/2,y)));
              return {top:r.top,bottom:r.bottom,height:r.height,width:r.width,hits};
            }""")
            filename=f"{width}-{len(steps):02d}.png"
            page.screenshot(path=target/filename,animations="disabled")
            report.update(key=key,selector=selector,image=filename,sha256=sha256((target/filename).read_bytes()).hexdigest())
            steps.append(report)
            print(width,selector,report["hits"],flush=True)
        check(None,"#conflict-title")
        check("Tab",".conflict-rows:not(#latest-snapshot)")
        check("Tab","#preview-latest")
        check("Enter","#preview-latest")
        check("Tab","#keep-mine")
        check("Tab","#see-latest")
        check("Tab","#latest-snapshot")
        check("End","#latest-snapshot")
        page.wait_for_function("e=>e.scrollHeight-e.clientHeight-e.scrollTop<=1",
                               arg=panel.locator("#latest-snapshot").element_handle())
        markers=panel.locator("#latest-snapshot").evaluate("""area=>{
          const probe=e=>{
            const r=e.getBoundingClientRect(),x=r.left+r.width/2;
            const hits=[r.top+4,r.top+r.height/2,r.bottom-4].map(y=>e.contains(document.elementFromPoint(x,y)));
            return {text:e.textContent.trim(),top:r.top,bottom:r.bottom,hits};
          };
          return {offset:area.scrollTop,height:area.clientHeight,total:area.scrollHeight,
                  rows:area.querySelectorAll("tbody tr").length,
                  cells:[...area.querySelectorAll('#snapshot-version,thead th,tbody tr:last-child td')].map(probe)};
        }""")
        assert len(markers["cells"])==5 and all(all(cell["hits"]) for cell in markers["cells"])
        steps[-1]["endState"]=markers
        expect(panel.locator("#snapshot-version")).to_contain_text(f"v{current}")
        expect(panel.locator("#latest-snapshot tbody tr:last-child td:last-child")).to_have_text(str(86+i))
        check("Shift+Tab","#see-latest")
        check("Shift+Tab","#keep-mine")
        check("Shift+Tab","#preview-latest")
        check("Space","#preview-latest")
        expect(panel.locator("#latest-snapshot")).to_be_hidden()
        expect(mine).to_have_value("79.5")
        page.remove_listener("request",monitor)
        assert writes==["PUT"]
        data["cases"].append(dict(width=width,height=height,requests=writes,conflict=409,version=current,
                                  unchanged="79.5",steps=steps))
    browser.close()
(target/"results.json").write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n","utf8")
print("PASS keyboard sequence and draft. Inspect hit results separately.")
