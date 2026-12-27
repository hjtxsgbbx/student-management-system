"""Render the packaged score editor with synthetic conflict responses, without saving."""
from hashlib import sha256
from pathlib import Path
import json
import sys
from playwright.sync_api import sync_playwright, expect

sys.path.insert(0, str(Path("tools").resolve()))
import e2e_test
from local_test_server import test_server, assert_runtime_fixture_free

if not __debug__:
    raise ValueError("Assertions required")
jar = Path(sys.argv[1]).resolve(strict=True)
target = Path(sys.argv[2]).resolve()
target.mkdir(parents=True, exist_ok=False)
assert_runtime_fixture_free(jar)
data: dict = dict(jar=sha256(jar.read_bytes()).hexdigest(), cases=[])
with test_server(jar=jar, verification_fixture=True) as base, sync_playwright() as pw:
    e2e_test.BASE = base
    browser = pw.chromium.launch(channel="msedge")
    data["edge"] = browser.version
    page = browser.new_page(reduced_motion="reduce")
    e2e_test.login(page, e2e_test.TEACHER)
    page.goto(base + "/#/teacher/courses/crs_01?group=grp_01b")
    expect(page.locator('input[data-student="stu_0201"]')).to_be_visible()
    writes = []
    page.on("request",lambda r: writes.append(r.method) if "/scoresheets/" in r.url else None)
    for width,height,count,version in ((320,820,50,1234),(800,320,4,2),(844,390,4,2),
                                       (320,568,4,4),(320,568,50,1234),(1366,768,50,1234)):
        page.set_viewport_size(dict(width=width,height=height))
        page.evaluate("""([n,currentVersion]) => {
          const scores=Array.from({length:n},(_,i)=>({
            studentId:'sample'+i,sno:String(2026010101+i),name:'测试'+(i+1),score:75
          }));
          ws.sheet.scores=scores;
          const latestValues=scores.map(row=>({...row,score:86}));
          ScoreEditor.conflict(document.querySelector('#ws-msg'),
            {yourVersion:currentVersion-1,currentVersion,latestValues},[{studentId:'sample0',score:79.5}]);
        }""",[count,version])
        page.locator('#preview-latest').press('Enter')
        region = page.locator('#latest-snapshot')
        expect(region.get_by_role("table")).to_have_accessible_name(f"冲突时的服务器快照 v{version} · 本页 {count} 人 · 只读")
        region.focus()
        region.evaluate("el=>el.scrollIntoView({block:'center',behavior:'instant'})")
        page.keyboard.press('End')
        page.wait_for_function("el=>el.scrollHeight-el.scrollTop-el.clientHeight<=1",arg=region.element_handle())
        expect(region).to_be_focused()
        check = region.evaluate("""area=>{
          const probe=e=>{
            const r=e.getBoundingClientRect(),x=r.left+r.width/2;
            const hit=[r.top+4,r.top+r.height/2,r.bottom-4].map(y=>e.contains(document.elementFromPoint(x,y)));
            return {text:e.textContent.trim(),top:r.top,bottom:r.bottom,hits:hit};
          };
          return {label:probe(area.querySelector('caption,#snapshot-version')),
            headings:[...area.querySelectorAll('thead th')].map(probe),
            last:[...area.querySelectorAll('tbody tr:last-child td')].map(probe),
            fits:area.scrollWidth<=area.clientWidth+1};
        }""")
        expect(region.locator("tbody tr")).to_have_count(count)
        assert [cell["text"] for cell in check["headings"]] == ["学生","最新值"]
        assert [cell["text"] for cell in check["last"]] == [f"测试{count}{2026010100+count}", "86"]
        items = [check["label"],*check["headings"],*check["last"]]
        fits = check["fits"] and all(all(row["hits"]) for row in items)
        path = target/f"w{width}-h{height}-{count}.png"
        page.screenshot(path=path,animations="disabled")
        data["cases"].append(dict(width=width,height=height,count=count,version=version,
                                  geometry=check,unobstructed=fits,image=path.name,
                                  sha256=sha256(path.read_bytes()).hexdigest()))
        print(width,height,count,fits,flush=True)
    data["requests"]=writes
    browser.close()
(target/"results.json").write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n","utf8")
assert not writes
if "--baseline" not in sys.argv:
    assert all(row["unobstructed"] for row in data["cases"])
