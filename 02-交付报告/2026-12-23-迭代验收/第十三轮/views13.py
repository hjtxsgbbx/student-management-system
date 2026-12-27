"""Run in backend. Compare two builds using a separate teaching database per build."""
import hashlib
import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path('tools').resolve()))
from local_test_server import test_server, assert_runtime_fixture_free
from enterprise_ui_test import login
from playwright.sync_api import sync_playwright, expect

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def capture(browser, jar, dest):
    assert_runtime_fixture_free(jar)
    data={'jar':digest(jar),'widths':{}}
    dest.mkdir(exist_ok=False)
    with test_server(verification_fixture=True,jar=jar) as base:
        page=browser.new_page(viewport={'width':1280,'height':860},reduced_motion='reduce')
        page.goto(base+'/#/login')
        login(page,('teacher01','123456'))
        page.goto(base+'/#/teacher/courses')
        expect(page.locator('.course-card')).to_have_count(4)
        rows=page.request.get(base+'/api/teacher/courses',headers=page.evaluate('Store.headers()')).json()
        courses=rows['items'] if isinstance(rows,dict) else rows
        data['stats']={item['name']:[item['stats'][key] for key in ['totalStudents','notRecorded','failed']] for item in courses}
        for width in (320,375,768,960,1024,1280):
            point=data['widths'][str(width)]={}
            page.set_viewport_size({'width':width,'height':850})
            for mode in ['cards','list']:
                page.get_by_role('button',name=('卡片' if mode=='cards' else '列表')+'视图').click()
                entries=page.locator('.course-card' if mode=='cards' else '.course-list tbody tr')
                expect(entries).to_have_count(4)
                metrics=entries.evaluate_all("""rows=>rows.map(row=>{
                    const card=row.matches('.course-card');
                    const root=card?row:row.closest('table');
                    const values=[...row.querySelectorAll(card?'.course-stats dd':'td.num')];
                    const labels=[...root.querySelectorAll(card?'.course-stats dt':'th.num')];
                    const shown=e=>e.clientWidth>0&&e.clientHeight>0&&getComputedStyle(e).visibility==='visible';
                    const bounds=e=>{const r=e.getBoundingClientRect();return r.left>=-0.5&&r.right<=innerWidth+0.5};
                    return {name:row.querySelector('h3 a, .row-link').textContent.trim(),
                       labels:labels.map(t=>t.textContent.trim()),values:values.map(e=>e.textContent.trim()),
                       visible:values.map(shown),
                       clipped:values.some(e=>!bounds(e)||e.scrollWidth>e.clientWidth+1),
                       buttons:[...row.querySelectorAll('button')].map(b=>[b.title||b.textContent.trim(),shown(b)&&bounds(b)]),
                       summary:card?row.querySelector('.progress-label').innerText:null};
                })""")
                state={'rows':metrics,'overflow':page.evaluate("document.documentElement.scrollWidth-innerWidth")}
                point[mode]=state
                if width in (320,768,1280):
                    item=entries.filter(has_text='Web 前端基础')
                    shot=dest/(mode+'-'+str(width)+'.png')
                    (item if mode=='cards' else page.locator('.course-list')).screenshot(path=shot,animations='disabled')
                    state['shot']=digest(shot)
        page.close()
    assert data['jar']==digest(jar)
    return data

def main(before, after, out):
    if not __debug__:
        raise RuntimeError('Enable assertions')
    out.mkdir(exist_ok=False)
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='msedge',headless=True)
        both={'edge':browser.version,'before':capture(browser,before,out/'before'),
              'after':capture(browser,after,out/'after')}
        browser.close()
    (out/'results.json').write_text(json.dumps(both,ensure_ascii=False,indent=2)+'\n','utf8')
    print('Read back both course views and API counts in six viewports per build')

if __name__=='__main__':
    main(*(Path(arg).resolve() for arg in sys.argv[1:]))
