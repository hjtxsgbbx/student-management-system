"""Exercise both palettes on seeded role routes, transient states and dialogs."""
import argparse
import json
import os
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from check_layout import ADMIN, CAMPUS, OVERFLOW, STUDENT, TEACHER, WIDTHS
from local_test_server import BACKEND, test_server
from verify_mysql import check_jar

CHECK = r"""() => {
 // CSS color-mix values can serialize as color(srgb ...) in the 0..1 range.
 const rgb = value => {
   const channels = value.match(/[-+]?[0-9.]+(?:e[-+]?\d+)?/gi).map(Number);
   return value.startsWith('color(srgb ') ?
      channels.map((n,i)=>i<3 ? n*255 : n) : channels;
 };
 const l = color => rgb(color).slice(0,3).reduce((n,v,i)=>{
   const s=v/255;
   return n+[.2126,.7152,.0722][i]*(s<=.04045?s/12.92:((s+.055)/1.055)**2.4);
 },0);
 const issues=new Set();
 for(const el of document.querySelectorAll('body *')){
   if(!el.getClientRects().length||el.closest('svg, .sr-only, .skip-link, .cover, .book-reader, .folio-flight-scene')||
   ![...el.childNodes].some(n=>n.nodeType===3&&n.textContent.trim()))continue;
   const st=getComputedStyle(el);
   if(st.visibility!=='visible')continue;
   for(let a=el;a;a=a.parentElement){
     const style=getComputedStyle(a), bg=style.backgroundColor;
     if(style.backgroundImage.includes('linear-gradient('))break;
     if(rgb(bg)[3]!==undefined)continue;
     const x=l(st.color),y=l(bg),contrast=(Math.max(x,y)+.05)/(Math.min(x,y)+.05);
     if(contrast<4.45 && (contrast<3||parseFloat(st.fontSize)<24))
       issues.add([el.tagName,el.className,st.color,bg,contrast.toFixed(1),el.textContent.trim().slice(0,8)].join(':'));
     break;
   }
 }
 return [...issues];
}"""

STYLES = """mode => {
 const problems=[];
 if (document.documentElement.dataset.light !== mode) problems.push('wrong light mode');
 if (getComputedStyle(document.body).backgroundColor !==
    (mode==='day'?'rgb(248, 245, 237)':'rgb(16, 28, 40)')) problems.push('wrong paper');
 const paper=document.querySelector('.shell .body');
 if (paper && getComputedStyle(paper).backgroundColor !==
     (mode==='day'?'rgb(248, 245, 237)':'rgb(16, 31, 41)')) problems.push('wrong workspace paper');
 for(const el of document.querySelectorAll('.daybook .weather')){
   if(el.querySelectorAll('img.plane').length!==4) problems.push('missing daybook layer');
 }
 const mountains = Array.from(document.styleSheets).find(sheet =>
   sheet.href && new URL(sheet.href).origin === location.origin &&
   new URL(sheet.href).pathname === '/mountains.css' && !sheet.disabled);
 if (!mountains?.cssRules.length ||
     document.querySelector('link[href*=festival],img[src*=evening],.folio-flight-scene button'))
   problems.push('legacy scene or missing stylesheet');
 for (const el of document.querySelectorAll('.btn,.action-link,.course-open,.edu-jump')) {
   if (el.clientWidth && el.innerText.includes('${glyph(')) problems.push('unrendered icon');
 }
 for (const el of document.querySelectorAll('.shan-overview,.metric,.course-card,.course-card header,.course-counts,.edu-metrics a,.edu-jump,.folio-columns>section')) {
   if (el.clientWidth && el.scrollWidth>el.clientWidth+2)
     problems.push(['card overflow',el.className,el.clientWidth,el.scrollWidth]);
 }
 for(const host of document.querySelectorAll('.login-left,#grade-board .intro-line,.student-strip .page-intro,.edu-hero')){
   if(host.querySelectorAll('.peak').length!==4) problems.push('missing landscape');
 }
 for(const el of document.querySelectorAll('dialog[open],.modal,.light-options,.reading-desk,.student-courses tbody,.stage,.spread,.leaf.right,.edu-form,.command-dialog')){
    if(el.clientWidth && el.scrollWidth > el.clientWidth+3)
      problems.push([el.className,el.clientWidth,el.scrollWidth]);
 }
 for(const dialog of document.querySelectorAll('dialog[open]')){
   const frame=dialog.getBoundingClientRect();
   for(const ctrl of dialog.querySelectorAll('button,select,input:not([type=hidden]),textarea')){
     const r=ctrl.getBoundingClientRect();
     if(r.width && (r.left<frame.left-1 || r.right>frame.right+1))
        problems.push('control outside dialog '+(ctrl.id||ctrl.className));
   }
 }
 for(const el of document.querySelectorAll('select:not([multiple]):not([size])')){
   if(el.clientWidth && CSS.supports('appearance:base-select') && getComputedStyle(el).appearance!=='base-select')
     problems.push('unstyled picker '+el.id);
 }
 for(const el of document.querySelectorAll('.chip, .student-courses td, .board-state, .edu-notice')){
   if(el.innerText?.includes('→') || el.querySelector('use[href*="arrow-right"],use[href*="chevron-right"]'))
      problems.push('decorative arrow '+el.className);
 }
 if(document.querySelector('button[aria-label*="暂停"],button[title*="暂停"]')) problems.push('pause control');
 return problems;
}"""


def run(base, output, browser):
    failures = []
    captures = []
    output.mkdir(parents=True, exist_ok=True)

    def capture(name):
        page.evaluate('document.fonts.ready')
        for mode in ('day', 'night'):
            page.evaluate("""mode=>{
                if(document.documentElement.dataset.light!==mode)
                   document.querySelector('.shan-switch').click();
            }""", mode)
            for width in WIDTHS:
                page.set_viewport_size({'width': width, 'height': 820})
                page.evaluate('new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(()=>done())))')
                key = f'{name}-{mode}-{width}'
                issues = page.evaluate(OVERFLOW) + page.evaluate(STYLES, mode) + page.evaluate(CHECK)
                for issue in issues:
                    failures.append([key, issue])
                page.screenshot(path=output / (key+'.png'), animations='disabled')
                captures.append(key)
        page.set_viewport_size({'width': WIDTHS[0], 'height': 820})
        print(name, 'checked', len(captures), 'issues', len(failures), flush=True)

    def popup(trigger, name):
        page.locator(trigger).first.click()
        expect(page.locator('dialog[open]')).to_be_visible()
        if name == 'single-reader':
            expect(page.locator('.book-reader .turn')).to_be_hidden()
        capture(name)
        page.keyboard.press('Escape')
        expect(page.locator('dialog[open]')).to_have_count(0)

    for role, routes in [('teacher', TEACHER), ('student', STUDENT + (
            ('student-security', 'account/security', '#session-list[data-state=ready]'),)), ('admin', ADMIN)]:
        page = browser.new_page(viewport={'width': WIDTHS[0], 'height': 820}, reduced_motion='reduce')
        page.set_default_timeout(10000)
        page.on('pageerror', lambda e: failures.append(['exception', str(e)]))
        page.on('response', lambda r: failures.append([r.status,r.url]) if r.status>=400 else None)
        page.goto(base + '/#/login')
        page.wait_for_selector('#fill-'+role)
        if role == 'teacher':
            capture('login')
            popup('.display-preferences','preferences')
            page.click('#login-btn')
            expect(page.locator('#login-err')).not_to_be_empty()
            capture('validation')
            page.goto(base+'/#/register')
            page.wait_for_selector('#register-form')
            capture('registration')
            page.goto(base+'/#/login')
        page.click('#fill-'+role)
        page.click('#login-btn')
        page.wait_for_selector('.rail')
        for name,route,ready in routes:
            page.goto(base+'/#/'+route)
            page.wait_for_selector(ready)
            capture(name)
            if name == 'board':
                popup('.quick-jump','jump')
                page.click('.quick-jump')
                page.fill('#command-query','不存在的入口')
                capture('jump-empty')
                page.keyboard.press('Escape')
                page.click('[data-board-view=compare]')
                page.wait_for_selector('#queue[data-view=compare]')
                capture('compare')
                if page.locator('#board-search').is_hidden():
                    page.click('#board-filter-toggle')
                page.fill('#board-search','不存在的班级')
                page.wait_for_selector('.board-empty')
                capture('board-empty')
                page.click('#board-reset')
            if name == 'account':
                popup('[data-revoke-session][data-current=true]','revoke')
            if name == 'course':
                page.goto(base+'/#/student/courses/crs_01')
                page.get_by_text('成绩尚未公布',exact=False).first.wait_for()
                expect(page.locator('#detail-score')).to_have_count(0)
                capture('unpublished')
            if name == 'sheet':
                page.click('.display-preferences')
                page.locator('[name=display-density][value=compact]').check()
                page.click('#display-done')
                expect(page.locator('html')).to_have_attribute('data-density','compact')
                capture('sheet-compact')
                page.click('#toggle-analysis')
                capture('sheet-analysis')
                page.click('#toggle-analysis')
                page.click('.display-preferences')
                page.locator('[name=display-density][value=comfortable]').check()
                page.click('#display-done')
                popup('#paste-scores','paste')
                popup('#bulk-top','bulk')
                popup('#ws-confirm','publication')
                field = page.locator('.score-input').first
                original = field.input_value()
                field.fill('83')
                popup('#revert-page','decision')
                expect(field).to_have_value('83')
                field.fill(original)
            if name == 'locked':
                popup('[data-note]','note')
            if name == 'courses':
                popup('#new-course','create-course')
                popup('[data-catalog-delete]','delete-course')
                page.locator('[data-catalog-view="list"]').click()
                capture('course-list')
            if name == 'classes':
                for trigger, title in [('#new-class-side','create-class'),('#rename-class','rename-class'),
                        ('#import-students','import'), ('#add-student','add-student'),
                        ('[data-transfer-student]','transfer'),('[data-del-student]','delete-student'),
                        ('#del-class','delete-class')]:
                    popup(trigger,title)
            if name == 'today':
                page.click('#marksNote')
                capture('open-letter')
                page.click('#marksNote')
            if name == 'student-books':
                popup('#open-volume','reader')
                page.fill('#student-course-search','DB-201')
                popup('.volume-cover:visible','single-reader')
                page.fill('#student-course-search','不存在的课程')
                expect(page.locator('#open-volume')).to_be_hidden()
                capture('no-matches')
                page.fill('#student-course-search','')
                if page.locator('#study-toggle').is_visible():
                    page.click('#study-toggle')
                page.select_option('#student-status','PASSED')
                page.wait_for_url('**/courses?status=PASSED')
                page.wait_for_selector('#clear-filter')
                capture('empty')
                page.click('#clear-filter')
                page.wait_for_selector('#open-volume')
                page.route('**/api/student/courses',lambda route:route.abort('failed'),times=1)
                page.click('#refresh-grades')
                page.wait_for_selector('#retry-stu')
                capture('network-error')
                page.click('#retry-stu')
                page.wait_for_selector('#open-volume')
        for tab in CAMPUS[role].split():
            page.goto(base+'/#/campus/'+tab)
            page.wait_for_selector(f'.edu[data-area="{tab}"]')
            page.wait_for_function("""() => {
                const v=document.querySelector('#campus-view');
                return v?.innerText.length && !v.innerText.startsWith('正在读取');
            }""")
            expect(page.locator('#edu-retry')).to_have_count(0)
            capture(role+'-'+tab)
            if role == 'admin' and tab == 'reviews':
                page.locator('.rs-record summary').first.click()
                expect(page.locator('.rs-record[open] .rs-detail')).to_be_visible()
                capture('admin-review-detail')
        page.close()
    report = dict(count=len(captures), failures=failures, captures=captures)
    (output/'audit.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf8')
    gallery = Path(__file__).with_name('shan_gallery.html').read_text(encoding='utf8')
    (output/'index.html').write_text(
        gallery.replace('/*CAPTURES*/[]', json.dumps(captures)), encoding='utf8')
    if failures:
        raise SystemExit(str(failures[:12]))
    print(f'PASS {len(captures)} captures, two themes, {WIDTHS}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jar', type=Path, required=True)
    parser.add_argument('--output', type=Path, default=BACKEND/'target/shan-audit')
    args = parser.parse_args()
    check_jar(args.jar.resolve())
    with test_server(verification_fixture=True,jar=args.jar.resolve()) as url, sync_playwright() as pw:
        with pw.chromium.launch(channel=os.environ.get('SMS_BROWSER_CHANNEL','msedge')) as browser:
            run(url,args.output,browser)

