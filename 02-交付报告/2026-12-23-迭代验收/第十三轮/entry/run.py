"""Use only the local, isolated teaching fixture. Run from backend."""
from pathlib import Path
import hashlib
import json
import sys
from urllib.parse import urlsplit
sys.path.insert(0, str(Path('tools').resolve()))
from local_test_server import test_server, assert_runtime_fixture_free, FIXTURE, TEST_RESOURCES
from playwright.sync_api import sync_playwright, expect

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def exercise(browser, base, folder, role, account):
    username = account[role.lower()]
    page = browser.new_page(viewport={'width':1100,'height':775})
    page.set_default_timeout(13000)
    page.goto(base+'/#/login')
    login = page.locator('#login-btn')
    expect(login).to_be_visible()
    requests = []
    page.on('request', lambda r: requests.append(r.method+' '+urlsplit(r.url).path)
            if r.url.startswith(base+'/api/') else None)
    record = {'empty': [], 'images': {}}
    def capture(name):
        path = folder/(name+'.png')
        page.screenshot(path=path, animations='disabled', full_page=True)
        record['images'][path.name]=digest(path)
    for absent, message in [('loginName','登录名不能为空'),('password','口令不能为空')]:
        page.fill('#loginName', '' if absent=='loginName' else username)
        page.fill('#password', '' if absent=='password' else account['password'])
        before = len(requests)
        login.click()
        field = page.locator('#'+absent)
        expect(page.locator('#login-err')).to_contain_text(message)
        expect(field).to_be_focused()
        expect(field).to_have_attribute('aria-invalid','true')
        record['empty'].append([absent, page.locator('#login-err').inner_text().strip(),
                                requests[before:], field.get_attribute('aria-invalid')])
    held = []
    page.fill('#loginName', username)
    page.fill('#password', account['password'])
    endpoint = base+'/api/auth/login'
    page.route(endpoint, lambda route: held.append(route), times=1)
    with page.expect_request(endpoint):
        login.click()
    page.wait_for_function("document.querySelector('#login-btn').disabled")
    expect(login).to_be_disabled()
    record['disabled']=login.is_disabled()
    # Submit a second form event while the first legitimate request is paused.
    page.locator('#login-form').evaluate('form=>form.requestSubmit()')
    assert len(held)==1
    with page.expect_response(endpoint) as response:
        held.pop().continue_()
    res = response.value
    record['status']=res.status
    record['role']=res.json()['user']['role']
    expect(page.locator('.rail')).to_be_visible()
    if role=='TEACHER':
        expect(page.locator('#board-course')).to_be_visible()
        expect(page.locator('#board-data')).not_to_have_attribute('aria-busy','true')
        expect(page.locator('#queue a').first).to_be_visible()
        record['queueLinks']=page.locator('#queue a').count()
    else:
        expect(page.locator('.day-scene .plate')).to_be_visible()
        expect(page.locator('.notation')).not_to_have_attribute('aria-busy','true')
        expect(page.locator('.rail a')).to_have_text(['今日','课程','成绩','服务'])
        record['todayGradeRows']=page.locator('.student-courses tbody tr').count()
        record['tabs']=page.locator('.rail a').all_inner_texts()
    record['landed']=urlsplit(page.url).fragment
    record['landingRequests']=requests.copy()
    record['postCount']=requests.count('POST /api/auth/login')
    capture(role.lower())
    if role=='TEACHER':
        # Reload the current teacher view with only GET /api/me answered locally.
        page.add_init_script("""window.sawBusiness=false;
          const watch=new MutationObserver(records=>{
            for(const r of records)for(const n of r.addedNodes)
              if(n.nodeType===1 && (n.matches('#board-data,.rail,#queue') ||
                 n.querySelector('#board-data,.rail,#queue'))) window.sawBusiness=true;
          }); watch.observe(document,{childList:true,subtree:true});""")
        identity=base+'/api/me'
        def expired(route):
            if route.request.method=='GET':
                route.fulfill(status=401,json={'code':401,'error':'UNAUTHORIZED','message':'登录已过期'})
            else:
                route.continue_()
        page.route(identity, expired, times=1)
        requests.clear()
        with page.expect_response(identity) as observed:
            page.reload()
        expect(login).to_be_visible()
        expect(page).to_have_url(base+'/#/login')
        expect(page.locator('#login-err')).to_contain_text('登录已过期')
        expect(page.locator('#loginName')).to_have_value('')
        expect(page.locator('#password')).to_have_value('')
        capture('expired')
        record['simulatedIdentity']={'status':observed.value.status, 'requests':requests.copy(),
            'landed':urlsplit(page.url).fragment,'sawBusiness':page.evaluate('window.sawBusiness'),
            'finalPanels':page.locator('#board-data,.rail,#queue').count()}
    else:
        page.locator('.rail a[href="#/student/grades"]').click()
        expect(page.locator('.results-list .study-kicker')).to_contain_text('2026计算机应用1班')
        grades=page.locator('.results-list tbody tr')
        expect(grades).to_have_count(4)
        record['gradeRows']=grades.evaluate_all(
          'rs=>rs.map(r=>[r.dataset.name, r.cells[1].innerText, r.cells[2].innerText])')
        record['class']=page.locator('.results-list .study-kicker').inner_text()
        record['opened']=urlsplit(page.url).fragment
        capture('grades')
    page.close()
    return record

def main(jar,folder):
    if not __debug__:
        raise RuntimeError('Do not use -O')
    folder.mkdir(exist_ok=False)
    assert_runtime_fixture_free(jar)
    data = {'jar':digest(jar),'fixture':digest(FIXTURE)}
    with test_server(verification_fixture=True,jar=jar) as base, sync_playwright() as pw:
        browser=pw.chromium.launch(channel='msedge',headless=True)
        data['browser']=browser.version
        accounts=json.loads((TEST_RESOURCES/'demo/demo-accounts.json').read_text('utf8'))
        for role in ['TEACHER','STUDENT']:
            data[role]=exercise(browser,base,folder,role,accounts)
            print(role,data[role]['landed'],data[role]['postCount'],flush=True)
        browser.close()
    assert digest(jar)==data['jar']
    (folder/'results.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n','utf8')

if __name__=='__main__':
    main(Path(sys.argv[1]).resolve(strict=True),Path(sys.argv[2]))

