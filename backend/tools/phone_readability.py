"""Edge phone viewport observations, normal motion, reduced motion and text enlargement.
This does not measure physical-device latency or emulate assistive technology.
"""
import argparse
import json
import statistics
from datetime import datetime
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from local_test_server import assert_runtime_fixture_free, fixture_args, server_env, test_server
from mobile_trial import at_rest, digest, locate
from run_all_tests import test_environment

# For this local test only, multiply the computed text size of each visible element once.
# Parent and child sizes are captured before any inline sizes change.
GROW = """factor => {
    const controls=Array.from(document.querySelectorAll('main *, .scholar-head *, .rail *'));
    const leaves=controls.filter(e=>e.offsetWidth && e instanceof HTMLElement &&
        (e.matches('button,input,select') ||
         [...e.childNodes].some(n=>n.nodeType===3 && n.textContent.trim())));
    const sizes=leaves.map(el=>parseFloat(getComputedStyle(el).fontSize));
    leaves.forEach((el,i)=>el.style.setProperty('font-size',(sizes[i]*factor)+'px','important'));
    return leaves.length;
}"""
LAYOUT = """() => {
    const elements = Array.from(document.querySelectorAll(
        '.study-kicker span,.study-title h1,.grade-actions a,.grade-actions summary,.study-breakdown button,'+
        '.student-courses .row-link,.student-courses td,.rail a,.sheet-tools button,'+
        '.workspace-tabs button,.footbar button,.score-table td,.score-input,.expand-score,.context-trigger,'+
        '#student-match-count,#group-select,.sheet-group-name,.sheet-completion'
    )).filter(e=>e.getClientRects().length && e.offsetHeight);
    const group=document.querySelector('#group-select'), total=document.querySelector('#student-match-count');
    const label=document.querySelector('.sheet-group-name');
    // At phone widths the native control receives taps. Its transparent, single-line
    // text is replaced by a visible wrapping label. Check every line and its hit area.
    const overlay=group && getComputedStyle(group).opacity==='0';
    const clipping=elements.filter(el=>
        (el.scrollWidth>el.clientWidth+2 && el.clientWidth>0 && !el.matches('input') &&
            !(el===group && overlay)) ||
        el.getBoundingClientRect().right>innerWidth+1 || el.getBoundingClientRect().left< -1
    ).map(el=>({tag:el.tagName,key:el.id || el.className,extra:el.scrollWidth-el.clientWidth}));
    let overlap=null, countLines=null, picker=null;
    if(group){
        const a=group.getBoundingClientRect(), b=document.querySelector('.sheet-completion').getBoundingClientRect();
        overlap=Math.min(a.right,b.right)>Math.max(a.left,b.left)+1 &&
            Math.min(a.bottom,b.bottom)>Math.max(a.top,b.top)+1;
        if(overlay){
            const range=document.createRange();
            range.selectNodeContents(label);
            const lines=[...range.getClientRects()];
            picker={nativeOverflow:group.scrollWidth-group.clientWidth, lines:lines.length,
                matches:label.innerText.trim()===group.selectedOptions[0].text.trim(),
                visible:label.checkVisibility({opacityProperty:true,visibilityProperty:true}) &&
                    lines.length>0 && lines.every(r=>r.left>=a.left-1 && r.right<=a.right+1 &&
                        r.top>=a.top-1 && r.bottom<=a.bottom+1),
                tappable:a.height>=44 && a.width>=44 && !group.disabled &&
                    document.elementFromPoint(a.left+a.width/2, a.top+a.height/2)===group};
            if(!picker.visible || !picker.matches || !picker.tappable)
                clipping.push({key:'sheet-group-name',picker});
        }
    }
    if(total){
        const r=document.createRange();
        r.selectNodeContents(total);
        countLines=new Set([...r.getClientRects()].map(x=>Math.round(x.top))).size;
    }
    const wrappedMarks=[];
    for (const mark of document.querySelectorAll('.student-courses .result-number')) {
        if (!mark.offsetHeight || !mark.textContent.includes('.')) continue;
        const range=document.createRange();
        range.selectNodeContents(mark);
        const glyphs=range.getBoundingClientRect(),box=mark.getBoundingClientRect();
        if (new Set([...range.getClientRects()].map(r=>Math.round(r.top))).size !== 1 ||
            glyphs.left<box.left-1 || glyphs.right>box.right+1) wrappedMarks.push(mark.textContent);
    }
    const body=document.querySelector('.body');
    const search=document.querySelector('#student-course-search');
    let hint=null;
    if(search){
        const style=getComputedStyle(search,'::placeholder'), box=getComputedStyle(search);
        const measure=document.createElement('canvas').getContext('2d');
        measure.font=style.fontWeight+' '+style.fontSize+' '+style.fontFamily;
        hint={text:search.placeholder, width:measure.measureText(search.placeholder).width,
            space:search.clientWidth-parseFloat(box.paddingLeft)-parseFloat(box.paddingRight)};
    }
    const first=document.querySelector('.score-input');
    let firstMark=null;
    if(first){
        const row=first.closest('tr').getBoundingClientRect(), box=first.getBoundingClientRect();
        const bar=document.querySelector('.footbar').getBoundingClientRect();
        const sno=document.createRange();
        sno.selectNodeContents(first.closest('tr').querySelector('td.mono'));
        firstMark={rowBottom:row.bottom, stop:bar.top, numberLines:sno.getClientRects().length,
            visible:row.top>=body.getBoundingClientRect().top && row.bottom<=bar.top &&
                document.elementFromPoint(box.x+box.width/2,box.y+box.height/2)===first};
    }
    return {inspected:elements.length,clipping,overlap,countLines,picker,firstMark,hint,documentOverflow:document.documentElement.scrollWidth-innerWidth,
        scrollerOverflow:body.scrollWidth-body.clientWidth,wrappedMarks};
}"""
SAMPLE = """async () => {
    const dates=[...document.querySelectorAll('[data-day]')];
    const next=dates.find(d=>d.getAttribute('aria-pressed')!=='true');
    const y=next.getBoundingClientRect().top;
    const t0=performance.now(),times=[],animations=new Set();
    next.click();
    const accepted=next.getAttribute('aria-pressed')==='true';
    do {
        times.push(await new Promise(done=>requestAnimationFrame(done)));
        for(const a of document.getAnimations())if(a.id)animations.add(a.id);
    } while(performance.now()-t0 < 850 || times.length<4);
    return {accepted,shift:next.getBoundingClientRect().top-y,firstFrameMs:times[0]-t0,
        intervals:times.slice(1).map((t,i)=>Math.round((t-times[i])*100)/100),animations:[...animations]};
}"""


def observe(page, report, output, role):
    selector = ".student-courses tr[data-order]" if role == "student" else ".score-input"
    # A fragment navigation may return before the score sheet has replaced the home page.
    expect(page.locator(selector).first).to_be_visible()
    address = page.url
    for width, height in [(320, 568), (390, 844)]:
        for percent in (100, 130, 150):
            page.set_viewport_size({"width": width, "height": height})
            page.reload()
            expect(page).to_have_url(address)
            expect(page.locator(selector).first).to_be_visible()
            at_rest(page)
            n = page.evaluate(GROW, percent/100) if percent > 100 else 0
            at_rest(page)
            key = f"{role}-{width}-{percent}"
            report["layouts"][key] = dict(page.evaluate(LAYOUT), enlarged=n)
            if percent != 100:
                page.screenshot(path=output/(key+".png"))
            print(key, report["layouts"][key], flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--jar", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    jar = args.jar.resolve()
    out = args.output.resolve()
    assert_runtime_fixture_free(jar)
    out.mkdir(parents=True)
    report = {"jar":digest(jar), "script":digest(Path(__file__)), "layouts":{}, "motion":{},
              "time":datetime.now().astimezone().isoformat(timespec="seconds"),
              "limits":"局部放大可见文字并检查横向溢出。页面缩放、读屏和实体设备未测。帧间隔含本机并发负载和采样开销。"}
    expect.set_options(timeout=20000)
    with test_server(*fixture_args(), "--app.core-teaching=false", jar=jar,
                     env=server_env(test_environment(), True)) as base, sync_playwright() as pw:
        with pw.chromium.launch(channel="msedge") as browser:
            report["browser"] = browser.version
            for role, user, route in (("student","s2026010101","student/grades"),
                                      ("teacher","teacher01","teacher/courses/crs_01?group=grp_01a")):
                with browser.new_context(locale="zh-CN", has_touch=True, is_mobile=True,
                                         reduced_motion="reduce") as ctx:
                    page = ctx.new_page()
                    locate(page, user, base, route, 320, 568)
                    observe(page,report,out,role)
                    if role == "student":
                        page.goto(base+"/#/student/today")
                        expect(page.locator("[data-day]")).to_have_count(7)
                        for preference in ("no-preference","reduce"):
                            page.emulate_media(reduced_motion=preference)
                            at_rest(page)
                            sample = page.evaluate(SAMPLE)
                            sample["medianMs"] = round(statistics.median(sample["intervals"]),2)
                            report["motion"][preference] = sample
                            print(preference, sample["accepted"], sample["animations"], sample["medianMs"])
    assert digest(jar)==report["jar"]
    (out/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    for preference, sample in report["motion"].items():
        assert sample["accepted"] and abs(sample["shift"]) < 2
        assert ("folio-date" in sample["animations"]) == (preference=="no-preference")
    assert all(not (r["documentOverflow"] or r["scrollerOverflow"] or r["clipping"])
               for r in report["layouts"].values())
    for key, result in report["layouts"].items():
        if key.startswith("student-"):
            assert result["countLines"] == 1 and not result["wrappedMarks"], (key, result)
            assert result["hint"]["text"] and result["hint"]["width"] <= result["hint"]["space"], (key, result)
        else:
            assert result["overlap"] is False and result["firstMark"]["visible"], (key, result)
            assert result["firstMark"]["numberLines"] == 1, (key, result)


if __name__ == "__main__":
    main()
