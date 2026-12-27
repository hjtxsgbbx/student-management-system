"""Run from backend. Isolated H2. Never writes to project data or the bundled fixture."""
from pathlib import Path
import hashlib, json, sys
from tempfile import TemporaryDirectory
from datetime import datetime, timezone
sys.path.insert(0, str(Path('tools').resolve()))
from playwright.sync_api import sync_playwright, expect
import local_test_server as server
from enterprise_ui_test import login
from verify import check

extra="""
INSERT INTO course_member (course_id, student_id, group_id, joined_class_id, joined_class_name, joined_at)
VALUES ('crs_01','stu_0105','grp_01a','cls_01','2026计算机应用1班','2026-09-01 09:00:00'),
       ('crs_01','stu_0106','grp_01a','cls_01','2026计算机应用1班','2026-09-01 09:00:00');
INSERT INTO score (scoresheet_id, student_id, score, updated_at)
VALUES ('sh_01a','stu_0105',NULL,'2026-09-27 14:00:00'),
       ('sh_01a','stu_0106',101,'2026-09-27 14:00:00');
UPDATE score SET score=88.5 WHERE scoresheet_id='sh_01a' AND student_id='stu_0101';
"""

def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def exercise(browser, base, folder, data):
    def signed(name):
        page=browser.new_page(viewport={'width':1440,'height':960})
        page.set_default_timeout(10000)
        page.goto(base+'/#/login')
        login(page,(name,'123456'))
        return page
    t=signed('teacher01')
    student=signed('s2026010101')
    def api(method,path,expected=200,payload=None):
        result=t.request.fetch(base+'/api/'+path,method=method,headers=t.evaluate('Store.headers()'),data=payload)
        assert result.status==expected,(method,path,result.status,result.json().get('error'))
        return result.json()
    def board():
        item,=[g for g in api('GET','teacher/gradebook')['groups'] if g['courseId']=='crs_02']
        return {k:item[k] for k in ('members','recorded','points','below60','from60','from70','from85')}
    def stats():
        courses=api('GET','teacher/courses')
        if isinstance(courses,dict):
            print('course keys',courses.keys())
            courses=courses['items']
        return {row['courseId']:[row['stats'][k] for k in ('totalStudents','notRecorded','failed')]
                for row in courses if row['courseId'] in ('crs_02','crs_04')}
    def cards():
        t.goto(base+'/#/teacher/courses')
        result={}
        for key in ('crs_02','crs_04'):
            card=t.locator('.course-card').filter(has=t.locator('[data-catalog-delete="'+key+'"]'))
            expect(card).to_be_visible()
            result[key]=card.inner_text()
            card.screenshot(path=folder/(key+'.png'),animations='disabled')
        return result
    def sheet(url):
        obj=api('GET',url)
        return {'version':obj['version'],'locked':obj['locked'],'status':obj['status'],
                'classRecorded':obj['classRecorded'],'page':obj['page'],'size':obj['pageSize'],
                'fieldPresent':['score' in item for item in obj['scores']], 'scores':[[item['studentId'],item.get('score')] for item in obj['scores']]}
    def studentview():
        student.goto(base+'/#/student/grades')
        rows=student.locator('.student-courses tbody tr')
        expect(rows).to_have_count(4)
        return rows.evaluate_all("""rs=>Object.fromEntries(rs.map(r=>[r.querySelector('a').hash.split('/').pop(),
            [...r.cells].slice(1,3).map(c=>c.innerText.trim())]))""")
    web='teacher/courses/crs_02/scoresheets/grp_02a'
    java='teacher/courses/crs_01/scoresheets/grp_01a'
    data['S22']={'stats':stats(),'board':board(),'cards':cards(),'sheet':sheet(web)}
    t.locator('[data-catalog-view="list"]').click()
    s22=data['S22']
    s22['headings']=t.locator('.course-list thead th').all_inner_texts()
    s22['numbers']={}
    for key in ('crs_02','crs_04'):
        row=t.locator('.course-list tbody tr').filter(has=t.locator('[data-catalog-delete="'+key+'"]'))
        expect(row).to_be_visible()
        s22['numbers'][key]=row.locator('td.num').all_inner_texts()
    print('S22',s22,flush=True)
    t.goto(base+'/#/teacher/courses/crs_02?group=grp_02a')
    item=t.locator('input[data-student="stu_0102"]')
    expect(item).to_be_visible()
    prior=item.input_value()
    tally=t.locator('#score-summary').text_content()
    item.fill('')
    with t.expect_response(lambda r:r.url.endswith('/api/'+web) and r.request.method=='PUT') as draft:
        t.click('#ws-save')
    assert draft.value.status==200
    data['S17']={'before':prior,'summary':tally,'http':draft.value.status,'stats':stats(),'board':board(),'after':sheet(web)}
    print('S17',data['S17'],flush=True)
    s=data['S19']={'first':sheet(java),'second':sheet(java+'?page=2'),'studentBefore':studentview()}
    bad=api('POST',java+'/confirm?version=6',409)
    print('conflict',bad.keys(),flush=True)
    details=bad
    s['refusal']={'status':409,'error':bad['error'],'scannedPages':details['scannedPages'],
        **{k:[[r['position'],r['studentId']] for r in details[k]] for k in ('notRecorded','invalid')}}
    s['unchanged']=s['first']==sheet(java) and s['second']==sheet(java+'?page=2')
    save={'version':6,'scores':[{'studentId':'stu_0105','score':65},{'studentId':'stu_0106','score':95}]}
    api('PUT',java,payload=save)
    s['ready']=sheet(java+'?page=2')
    api('POST',java+'/confirm?version=7')
    s['confirmed']=[sheet(java),sheet(java+'?page=2')]
    s['lockedWrite']=api('PUT',java,409,{'version':8,'scores':[{'studentId':'stu_0105','score':70}]})['error']
    s['lockedRepeat']=api('POST',java+'/confirm?version=8',409)['error']
    s['stillLocked']=s['confirmed']==[sheet(java),sheet(java+'?page=2')]
    student.reload()
    data['S25']=studentview()
    s['classPublication']=[]
    from verify_mysql import api as call
    for i in range(1,7):
        code,auth=call(base,'POST','/api/auth/login',body={'loginName':f's202601010{i}','password':'123456'})
        assert code==200
        code,listing=call(base,'GET','/api/student/courses',token=auth['token'])
        assert code==200
        course,=[g for g in listing['items'] if g['courseId']=='crs_01']
        s['classPublication'].append([i,course['score'],course['publishStatus']])
    data['captures']={file.name:digest(file) for file in folder.glob('*.png')}
    print('S19 + S25',s['classPublication'],data['S25'],flush=True)
    (folder/'results.json').write_text(json.dumps(data,indent=2,ensure_ascii=False)+'\n',encoding='utf8')
    check(data)

if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('Do not use -O')
    jar=Path(sys.argv[1]).resolve(strict=True)
    out=Path(sys.argv[2]).resolve()
    out.mkdir(exist_ok=False)
    server.assert_runtime_fixture_free(jar)
    results={'utc':datetime.now(timezone.utc).isoformat(),'jar':digest(jar),'fixture':digest(server.FIXTURE)}
    with TemporaryDirectory(dir=out) as tmp:
        seed=Path(tmp)/'test.sql'
        seed.write_bytes(server.FIXTURE.read_bytes()+extra.encode('utf8'))
        server.FIXTURE=seed
        results['expandedFixture']=digest(seed)
        with server.test_server(verification_fixture=True,jar=jar) as base,sync_playwright() as pw:
            browser=pw.chromium.launch(channel='msedge',headless=True)
            results['edge']=browser.version
            expect.set_options(timeout=10000)
            exercise(browser,base,out,results)
            browser.close()
        assert results['jar']==digest(jar)
