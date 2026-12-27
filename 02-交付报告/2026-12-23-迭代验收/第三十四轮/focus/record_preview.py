"""Record one uninterrupted local student journey with a simulated 503. Hide identifying UI."""
import sys,time,json,subprocess
from pathlib import Path
sys.modules['_wmi']=None
sys.path.insert(0,'tools')
from enterprise_ui_test import STUDENT, login
from playwright.sync_api import sync_playwright,expect
from tempfile import TemporaryDirectory
import re
base=sys.argv[1]
assert re.fullmatch(r"http://127[.]0[.]0[.]1:[0-9]+",base) and 1 <= int(base.rsplit(":",1)[1]) <= 65535
out=Path(sys.argv[2]).resolve()
out.parent.mkdir(exist_ok=True,parents=True)
width,height=1280,864
if out.exists():
    raise FileExistsError(out)
with TemporaryDirectory() as temp, sync_playwright() as api:
    b=api.chromium.launch(channel="msedge")
    setup=b.new_page()
    setup.goto(base+'/#/login')
    login(setup,STUDENT)
    expect(setup.locator('.study-title h1')).to_have_text('我的成绩')
    opts=dict(width=width,height=height)
    ctx=b.new_context(storage_state=setup.context.storage_state(),viewport=opts,record_video_dir=temp,
                      record_video_size=opts,reduced_motion="no-preference")
    page=ctx.new_page()
    page.set_default_timeout(10000)
    bad=[]
    page.on("pageerror",lambda err:bad.append(type(err).__name__))
    page.add_init_script("""(() => {
        const hideIdentity = () => {
            const style = document.createElement('style');
            style.textContent = '.userbar,.study-kicker,.profile-name{visibility:hidden!important}';
            document.head.appendChild(style);
        };
        if (document.head) hideIdentity();
        else {
            const observer = new MutationObserver(() => {
                if (!document.head) return;
                observer.disconnect();
                hideIdentity();
            });
            observer.observe(document, {subtree:true,childList:true});
        }
    })()""")
    page.goto(base+'/#/student/courses')
    expect(page.locator('.study-title h1')).to_have_text('我的课程')
    page.add_style_tag(content='.userbar,.study-kicker,.profile-name{visibility:hidden!important}')
    page.evaluate("""() => {
        window.flightCounts = [0,0];
        window.times = [];
        const mark = name => window.times.push([name,Math.round(performance.now())]);
        document.addEventListener('folio:route-start', () => mark('route'));
        new MutationObserver((records) => {
            for (const rec of records) for (const node of rec.removedNodes)
                if (node.matches?.('.course-flight')) mark('end');
            for(const rec of records) for(const node of rec.addedNodes) {
                if (node.matches?.('.course-flight')) mark("start");
                if (node.matches?.('.opening-cover')) mark("cover");
                if(node.matches?.('.opening-cover') && node.closest('.course-flight')) {
                    window.flightCounts[+node.closest('.course-flight').classList.contains('returning')]++;
                }
            }
        }).observe(document.body,{subtree:true,childList:true})
    }""")
    page.wait_for_timeout(1200)
    page.locator('#student-course-search').press_sequentially("DB-201",delay=122)
    row=page.locator('.student-courses .row-link:visible')
    expect(row).to_have_count(1)
    page.wait_for_timeout(1100)
    row.click()
    expect(page.locator('#detail-score')).to_have_text('42.0')
    page.wait_for_timeout(1750)
    page.go_back()
    expect(row).to_be_focused()
    page.wait_for_timeout(1900)
    page.route(base+'/api/student/courses',lambda r:r.fulfill(status=503,json={'message':'课程暂不可用，请稍后重试。'}), times=1)
    page.locator('.rail a[href="#/student/grades"]').click()
    expect(page.locator('.study-error h1')).to_be_focused()
    page.wait_for_timeout(1670)
    page.keyboard.press('Tab')
    expect(page.locator('#retry-stu')).to_be_focused()
    page.wait_for_timeout(1250)
    page.keyboard.press('Enter')
    expect(page.locator('.study-title h1')).to_be_focused()
    expect(page.locator('.student-courses tbody tr:visible')).to_have_count(4)
    page.wait_for_timeout(2360)
    print('actual flights',page.evaluate('window.flightCounts'),'errors',bad)
    print("recorded marks",page.evaluate("window.times"))
    assert not bad and page.evaluate("window.flightCounts") == [1, 1]
    video=page.video
    ctx.close()
    b.close()
    subprocess.run(['ffmpeg','-loglevel','error','-y','-ss','0.35','-i',str(video.path()),'-an','-c:v','libx264','-threads','2','-crf','17','-preset','fast','-movflags','+faststart','-pix_fmt','yuv420p',str(out)],check=True)
    print("recorded MP4",out.stat().st_size)
