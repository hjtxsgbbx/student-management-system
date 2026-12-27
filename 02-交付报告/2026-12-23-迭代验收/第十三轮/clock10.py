"""Exercise the distributed JavaScript with a synthetic server clock on a fresh H2 fixture."""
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

    def occupy(start, end):
        api(admin, 'POST', 'schedule/sessions', dict(kind='CLASS', rows=[dict(
            first, courseId='crs_02', start=start, end=end)]))

    day = '2027-01-12'
    api(admin,'PUT','academic/policies',dict(termId='term_autumn', classId='', version=0, creditLimit=None,
                                           allowConflict=False, requireApproval=True))
    first = dict(courseId='crs_01', roomId='rm_a', date=day, start='10:00', end='11:00')
    opening = next(c for c in api(teacher,'GET','schedule')['courses'] if c['courseId']=='crs_01')
    rec = api(teacher, 'POST','academic/requests',dict(kind='EXTRA', reason='检查同日时钟与重新送审',
        courseId='crs_01', slot=first, weeklyStarts=[600,600,600],
        expectedRevision=opening['revision'], expectedCode=opening['code']))
    api(admin, 'POST','academic/requests/'+quote(rec['id'])+'/decision',
        dict(action='REJECT',version=1,note='核实首周时间'))
    def ledger():
        data=api(admin, 'GET', 'academic')
        assert len(data['requests'])==data['page']['total']
        return {r['request_id']:r['status'] for r in data['requests']}
    before_requests=ledger()
    assert before_requests[rec['id']]=='REJECTED'
    occupy('10:00','11:15')
    notes = []
    posts = []
    teacher.on('request', lambda r: posts.append(r.url.split('/api/')[-1]) if r.method=='POST' and '/api/' in r.url else None)
    clock = '10:05:00'

    def clock_reply(route):
        response = route.fetch()
        assert response.ok
        body = response.json()
        body.update(today=day, localTime=clock)
        if 'roomTimeline' in body:
            notes.append(dict(clock=clock, free=[v['start'] for v in body['roomTimeline'] if 1 not in v['conflictWeeks']]))
        route.fulfill(response=response, json=body)

    teacher.route('**/api/academic?*', clock_reply)
    teacher.route('**/api/schedule/suggestions',clock_reply)
    teacher.goto(base+'/#/campus/requests?view=inbox&requestId='+rec['id'])
    zone=teacher.locator('[data-retry-weekly]')
    prepare=button(zone, '核对后重提')
    expect(zone).to_contain_text('首周时段已开始')
    expect(prepare).to_have_count(0)
    notices=[zone.inner_text()]
    clock='09:30:00'
    teacher.reload()
    prepare.press('Enter')
    proposal=zone.locator('[data-retry-preview] li')
    expect(proposal).to_have_count(3)
    expect(proposal.first).to_contain_text('11:15–12:15')
    assert {'09:00','11:15'} <= {v[:5] for v in notes[-1]['free']}
    assert teacher.evaluate('document.documentElement.scrollWidth <= innerWidth')
    notices.append(proposal.all_inner_texts())
    proposal.first.scroll_into_view_if_needed()
    teacher.screenshot(path=out/'later.png')
    button(zone,'取消').press('Enter')
    occupy('06:00','10:00')
    occupy('11:15','15:00')
    before=api(admin,'GET','schedule')['sessions']
    prepare.press('Enter')
    expect(zone).to_contain_text('原教室没有合适空档')
    expect(zone).to_contain_text('第 1 周')
    expect(zone).to_contain_text(day)
    expect(prepare).to_be_focused()
    expect(button(zone,'确认重新送审')).to_have_count(0)
    notices.append(zone.inner_text())
    assert not notes[-1]['free']
    assert 'academic/requests' not in posts and api(admin,'GET','schedule')['sessions']==before
    # Only the clock is overridden here. The new collision in week 2 is real H2 data.
    button(zone,'手动调整时段').press('Enter')
    fields=zone.locator('input[type=time]')
    expect(fields).to_have_count(1)
    fields.first.fill("14:45")
    blocker=dict(first,date='2027-01-19',courseId='crs_02',start='06:00',end='15:00')
    api(admin,'POST','schedule/sessions',dict(kind='CLASS',rows=[blocker]))
    after=api(admin,'GET','schedule')['sessions']
    check=button(zone,'核对调整结果')
    check.press('Enter')
    expect(fields).to_have_count(2)
    expect(fields.first).to_have_value("14:45")
    expect(zone).to_contain_text('仍有冲突')
    expect(zone).to_contain_text('第 2 周（2027-01-19）')
    notices.append(zone.inner_text())
    zone.screenshot(path=out/'both.png')
    fields.first.fill("15:00")
    fields.last.fill("16:00")
    clock='15:01:00'
    check.press('Enter')
    expect(zone).to_contain_text("首周时段已开始")
    expect(fields.first).to_have_value("15:00")
    expect(fields.last).to_have_value("16:00")
    expect(button(zone,'确认重新送审')).to_have_count(0)
    notices.append(zone.inner_text())
    zone.screenshot(path=out/'elapsed.png')
    # Simulate a new capacity constraint. Never claim a real enrollment change.
    button(zone,'返回').press('Enter')
    clock='09:30:00'
    def small(route):
        response=route.fetch()
        body=response.json()
        body.update(roomTooSmall=True,roomTimeline=[],today=day,localTime=clock)
        route.fulfill(response=response,json=body)
    teacher.route('**/api/schedule/suggestions',small)
    prepare.press('Enter')
    expect(zone).to_contain_text('原教室容量不足')
    expect(button(zone,'手动调整时段')).to_have_count(0)
    expect(prepare).to_be_focused()
    notices.append(zone.inner_text())
    zone.screenshot(path=out/'capacity.png')
    assert 'academic/requests' not in posts and api(admin,'GET','schedule')['sessions']==after
    assert before_requests==ledger() and not any(s.split('?')[0].startswith('academic/requests') for s in posts)
    return dict(requestsBefore=before_requests,requestsAfter=ledger(),capacityOverride=True,clockResponses=notes, pagePostPaths=posts, observedText=notices, unchanged=True)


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
        facts.update(jar=digest, clockOverriddenInBrowser=True, edge=browser.version)
        browser.close()
    assert digest==package_digest(jar)
    (folder/'clock.json').write_text(json.dumps(facts,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print('PASS simulated clock, capacity, additional blocked week, no requests written',digest)
