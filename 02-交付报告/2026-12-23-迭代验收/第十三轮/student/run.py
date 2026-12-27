"""From backend, python -B -X utf8 run.py tested.jar new-folder."""
import hashlib, json, sys, tempfile
from pathlib import Path
sys.path.insert(0,str(Path('tools').resolve()))
import local_test_server as test
from enterprise_ui_test import login
from playwright.sync_api import sync_playwright, expect

FIXTURE_SQL="""
UPDATE student SET class_id=NULL WHERE student_id='stu_0407';
UPDATE score SET score=87.5 WHERE scoresheet_id='sh_02a' AND student_id='stu_0101';
UPDATE scoresheet SET status='CONFIRMED',confirmed_by='t_01',confirmed_at='2026-09-30 10:30:00'
WHERE scoresheet_id='sh_02a';
"""
def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def inspect(browser, base, folder, account, case, title):
    page=browser.new_page(viewport={'width':1080,'height':830})
    page.goto(base+'/#/login')
    login(page,(account,'123456'))
    observed={}
    for route, css in [('courses','.reading-desk'),('grades','.results-list')]:
        page.goto(base+'/#/student/'+route)
        root=page.locator(css)
        expect(root).to_be_visible(timeout=15000)
        rows=root.locator('tbody tr')
        expect(rows).to_have_count(4 if case=='four' else 0)
        heading=root.locator('.study-kicker')
        if route=='grades':
            expect(heading).to_contain_text(title)
        if case=='empty':
            expect(root.get_by_text('还没有加入任何课程',exact=True)).to_be_visible()
        evidence=folder/(case+'-'+route+'.png')
        page.screenshot(path=evidence, full_page=True,animations='disabled')
        observed[route]=dict(title=heading.inner_text(),items=rows.evaluate_all(
            """rows=>rows.map(r=>[r.dataset.name,r.cells[1].innerText,r.cells[2].innerText])"""),
            empty='还没有加入任何课程' in root.inner_text(),screenshot=digest(evidence))
    page.close()
    return observed

def main(jar, folder):
    if not __debug__:
        raise RuntimeError('Assertions required')
    folder.mkdir(exist_ok=False)
    test.assert_runtime_fixture_free(jar)
    source=test.FIXTURE
    data={'jar':digest(jar),'fixture':digest(source),'delta':FIXTURE_SQL}
    with tempfile.TemporaryDirectory() as tmp:
        test.FIXTURE=Path(tmp)/'student.sql'
        try:
            test.FIXTURE.write_bytes(source.read_bytes()+FIXTURE_SQL.encode())
            with test.test_server(verification_fixture=True,jar=jar) as base,sync_playwright() as pw:
                browser=pw.chromium.launch(channel='msedge',headless=True)
                data['edge']=browser.version
                data['four']=inspect(browser,base,folder,'s2026010101','four','2026计算机应用1班')
                data['empty']=inspect(browser,base,folder,'s2026010407','empty','未分班')
                browser.close()
        finally:
            test.FIXTURE=source
    assert digest(jar)==data['jar']
    (folder/'results.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n','utf8')
    print(data['four']['courses']['items'],data['empty']['grades']['title'])

if __name__=='__main__':
    main(*(Path(arg).resolve() for arg in sys.argv[1:]))
