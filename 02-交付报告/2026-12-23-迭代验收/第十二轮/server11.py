"""Exercise real service dates in a fresh local H2 fixture. No wall clock changes."""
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


    from datetime import date, timedelta
    day=date.fromisoformat(api(teacher,'GET','schedule')['today'])
    check=teacher.request.get(base+'/api/schedule/clock',headers=teacher.evaluate('Store.headers()'))
    assert check.ok and check.json()['today']==str(day) and check.json()['localTime']
    cache=check.headers['cache-control']
    assert 'no-store' in cache.lower(),cache
    term=api(admin,'POST','campus/terms',dict(title='校时核验',start=str(day-timedelta(days=7)),
                                            end=str(day+timedelta(days=45))))['termId']
    key=api(admin,'POST','campus/offerings',dict(termId=term,code='QA-TIME',name='过期边界课',
                                             teacherId='t_01',credits=2,capacity=12))['courseId']
    api(admin,'PUT','academic/policies',dict(termId=term,classId='',version=0,creditLimit=None,
                                           allowConflict=False,requireApproval=True))
    board=api(teacher,'GET','schedule')
    opening=next(c for c in board['courses'] if c['courseId']==key)
    def ledger():
        data=api(admin, 'GET','academic')
        assert len(data['requests'])==data['page']['total']
        return {r['request_id']:r['status'] for r in data['requests']}
    admin_sessions=api(admin,'GET','schedule')['sessions']
    previous=ledger()
    samples=[]
    for offset in (-1,0,1):
        first=dict(courseId=key,roomId='rm_a',date=str(day+timedelta(days=offset)),start='00:00',end='01:00')
        offer=api(teacher,'POST','schedule/suggestions',dict(kind='CLASS',slot=first,weeks=2))
        assert offer['today']==str(day) and offer['approvalRequired']
        assert not offer['roomTimeline'][0]['conflictWeeks']
        starts=[r['start'][:5] for r in offer['choices']]
        if offset<0:
            assert offer['availableStarts']==0 and not starts
        if offset==0:
            assert all(t>offer['localTime'][:5] for t in starts)
        if offset>0:
            assert '00:00' in starts
        req=dict(kind='EXTRA',courseId=key,slot=first,weeklyStarts=[0,0],reason='校时核对',
                 expectedRevision=opening['revision'],expectedCode=opening['code'])
        res=teacher.request.post(base+'/api/academic/requests',data=req,headers=teacher.evaluate('Store.headers()'))
        after=ledger()
        assert api(admin,'GET','schedule')['sessions']==admin_sessions
        if offset<=0:
            assert res.status==409 and 'APPLICATION_CHANGED' in res.text(),(res.status,res.text()[:188])
            assert previous==after
        else:
            assert res.ok and after=={**previous,res.json()['id']:'OFFICE'},(res.status,after)
        samples.append(dict(dayOffset=offset,date=first['date'],sampled=offer['localTime'],
                            choices=starts,available=offer['availableStarts'],status=res.status,
                            response=res.json(),ledger=after))
    return dict(clock=check.json(),cacheControl=cache,day=str(day),before=previous,samples=samples,timetableUnchanged=True)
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
    (folder/'server.json').write_text(json.dumps(facts,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print('PASS two stale submissions rejected, tomorrow kept pending, no lessons',digest)
