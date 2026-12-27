"""Reproduce an equal-distance two-week conflict with real HTTP calls on a fresh H2 fixture."""
import json
import sys
from pathlib import Path
from urllib.parse import quote

sys.modules["_wmi"] = None
sys.path.insert(0, str(Path('tools').resolve()))
from local_test_server import test_server, assert_runtime_fixture_free
from playwright.sync_api import expect, sync_playwright
from schedule_ui_test import button, login
from weekly_trial import package_digest


def verify(browser, base, out):
    admin, teacher = [browser.new_page(viewport={'width':320, 'height':820}) for _ in range(2)]
    for page, name in ((admin, 'admin01'), (teacher, 'teacher01')):
        page.goto(base+'/#/login')
        login(page, (name, '123456'))

    def api(page, method, path, data=None):
        res = page.request.fetch(base+'/api/'+path, method=method, data=data,
                                 headers=page.evaluate('Store.headers()'))
        assert res.ok, (path, res.status, res.text()[:90])
        return res.json()

    day = '2027-01-12'
    api(admin,'PUT','academic/policies',dict(termId='term_autumn', classId='', version=0, creditLimit=None,
                                           allowConflict=False, requireApproval=True))
    first = dict(courseId='crs_01', roomId='rm_a', date=day, start='09:00', end='10:30')
    opening = next(c for c in api(teacher,'GET','schedule')['courses'] if c['courseId']=='crs_01')
    rec = api(teacher, 'POST','academic/requests',dict(kind='EXTRA', reason='前三周实验课安排',
        courseId='crs_01', slot=first, weeklyStarts=[540,540,450],
        expectedRevision=opening['revision'], expectedCode=opening['code']))
    api(admin, 'POST','academic/requests/'+quote(rec['id'])+'/decision',
        dict(action='REJECT',version=1,note='请避开前两周占用并尽量统一上课时间'))
    days=[day,'2027-01-19','2027-01-26']
    api(admin, 'POST', 'schedule/sessions', dict(kind='CLASS', rows=[
        dict(first, courseId='crs_02', date=d) for d in days[:2]]))
    teacher.set_viewport_size({'width':1280, 'height':920})
    teacher.goto(base+'/#/campus/requests?view=inbox&requestId='+rec['id'])
    zone=teacher.locator('[data-retry-weekly]')
    with teacher.expect_response('**/api/schedule/suggestions') as check:
        button(zone,'核对后重提').press('Enter')
    assert check.value.ok
    timeline=check.value.json()['roomTimeline']
    preview=zone.locator('[data-retry-preview] li')
    expect(preview).to_have_count(3)
    for li in preview.all():
        expect(li).to_contain_text('07:30–09:00')
    rendered=preview.all_inner_texts()
    teacher.screenshot(path=out/'three.png')
    zone.locator('textarea').fill('调到七点半统一上课，第三周照旧')
    with teacher.expect_response('**/api/academic/requests') as sent:
        button(zone,'确认重新送审').press('Enter')
    assert sent.value.ok
    req=sent.value.request.post_data_json
    assert req['weeklyStarts']==[450]*3 and req['retryOf']==rec['id']
    new=sent.value.json()['id']
    api(admin, 'POST', 'academic/requests/'+new+'/decision',dict(action='APPROVE', version=1, note='三周时间已核对'))
    receipts=[]
    for actor in (teacher,admin):
        r,=api(actor,'GET','academic?requestId='+new)['requests']
        assert r['retryOf']==rec['id'] and r['status']=='APPROVED'
        receipts.append(r)
    saved=sorted((r['date'],r['start'][:5],r['end'][:5],r['roomId']) for r in api(teacher,'GET','schedule')['sessions']
                 if r['courseId']=='crs_01' and r['date'] in days and r['start'][:5]=='07:30')
    assert saved==[(d,'07:30','09:00','rm_a') for d in days], saved
    return dict(occupied=days[:2],original=[540,540,450],receivedTimeline=timeline,preview=rendered,
                submitted=req,readback=receipts,scheduled=saved)


if __name__=='__main__':
    jar = Path(sys.argv[1]).resolve(strict=True)
    folder = Path(sys.argv[2])
    folder.mkdir(exist_ok=False)
    assert_runtime_fixture_free(jar)
    digest=package_digest(jar)
    with test_server(verification_fixture=True, jar=jar) as base, sync_playwright() as pw:
        browser=pw.chromium.launch(channel='msedge', headless=True)
        expect.set_options(timeout=15000)
        facts=verify(browser,base,folder)
        facts.update(jar=digest, clockOverriddenInBrowser=False, edge=browser.version)
        browser.close()
    assert digest==package_digest(jar)
    (folder/'tied.json').write_text(json.dumps(facts,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print('PASS two collisions, one common start, approval and readback',digest)
