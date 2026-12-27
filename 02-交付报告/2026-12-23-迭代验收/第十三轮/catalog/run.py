"""Run from the extracted source backend directory with a fresh output directory."""
import json
import os
import re
import sys
import subprocess
import tempfile
import zipfile
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from verify import verify

sys.path.insert(0, str(Path('tools').resolve()))
from local_test_server import test_server, fixture_args, server_env, assert_runtime_fixture_free, FIXTURE
from enterprise_ui_test import login, TEACHER

def digest(p):
    return sha256(p.read_bytes()).hexdigest()

def run(browser, base):
    errors = []
    def teacher(account):
        tab = browser.new_page()
        tab.set_default_timeout(10_000)
        tab.on('pageerror', lambda _: errors.append('pageerror'))
        tab.goto(base+'/#/login')
        login(tab,account)
        return tab
    page = teacher(TEACHER)
    def api(method, path, status=200, data=None, tab=page):
        r = tab.request.fetch(base+'/api/'+path,method=method,headers=tab.evaluate('Store.headers()'),data=data)
        assert r.status == status, (method,path,r.status)
        return r.json()
    def click(selector, method, path, status):
        with page.expect_response(lambda r:r.request.method==method and r.url.endswith('/api/'+path)) as resp:
            page.click(selector)
        r = resp.value
        assert r.status == status, (path,r.status)
        return r.json()
    courses='teacher/courses'
    members=courses+'/crs_01/members'
    def roster():
        return api('GET',members)
    def ids(cls):
        items=api('GET','classes/'+cls+'/students?page=1&pageSize=20')['items']
        return sorted(row['studentId'] for row in items)
    def visit(path):
        page.goto(base+'/#/teacher/'+path)
    def select(cls):
        page.click('[data-class="'+cls+'"]')
        expect(page.locator('#rename-class')).to_be_enabled()
    def course(cid):
        return next((c for c in api('GET',courses)['items'] if c['courseId']==cid),None)
    facts={}
    print('S05',flush=True)
    before=roster()
    people=ids('cls_01')
    renamed=api('PATCH','classes/cls_01',200,{'name':'计算机一班修正'})
    after=roster()
    changed=next(c for c in api('GET','classes')['items'] if c['classId']=='cls_01')
    assert renamed['name']==changed['name']=='计算机一班修正'
    assert renamed['classId']==changed['classId']
    assert people==ids('cls_01') and len(people)==6
    assert before['groups']==after['groups'] and before['members']==after['members']
    assert before['memberTotal']==8 and len(after['groups'])==2
    other=teacher(('teacher02',TEACHER[1]))
    temp=api('POST','classes',201,{'name':'待撤销班'})['classId']
    visit('classes')
    select(temp)
    page.click('#rename-class')
    page.fill('#cls-name','正在改名的班')
    api('DELETE','classes/'+temp,tab=other)
    failed=click('#cls-ok','PATCH','classes/'+temp,404)
    tip='该班级已被删除，请刷新'
    expect(page.get_by_text(tip,exact=False).first).to_be_visible()
    facts['S05']=dict(classId=changed['classId'],name=changed['name'],studentsBefore=people,
                      studentsAfter=ids('cls_01'),unchangedMembers=after['memberTotal'],
                      unchangedGroups=[c['groupId'] for c in after['groups']],
                      afterSecondTeacherDelete=[404,failed['error'],tip])
    print('S11',flush=True)
    visit('courses')
    def fillcourse():
        page.click('#new-course')
        page.fill('#c-code','NET-401')
        page.fill('#c-name','计算机网络基础')
    fillcourse()
    created=click('#c-submit','POST',courses,201)
    cid=created['courseId']
    expect(page.locator('#c-submit')).to_have_count(0)
    fillcourse()
    duplicate=click('#c-submit','POST',courses,400)
    reason=next(e['reason'] for e in duplicate['fieldErrors'] if e['field']=='code')
    expect(page.locator('#c-code-err')).to_be_visible()
    expect(page.locator('#c-code-err')).to_have_text(reason)
    page.click('#c-cancel')
    blank=api('POST',courses,400,{'code':'NET-402','name':''})
    assert any(e['field']=='name' for e in blank['fieldErrors'])
    facts['S11']=dict(status=201,stats=created['stats'],readBack=course(cid)['stats'],
                      duplicate=[400,duplicate['error'],'code',reason],blank=[400,blank['error'],'name'])
    print('S12',flush=True)
    empty=course('crs_04')
    delete='[data-catalog-delete="crs_04"]'
    sent=[]
    def watch(req):
        if req.method=='DELETE' and req.url.endswith('/api/'+courses+'/crs_04'):
            sent.append('DELETE')
    page.on('request',watch)
    page.click(delete)
    expect(page.locator('#d-ok')).to_be_visible()
    page.click('#d-cancel')
    expect(page.locator('#d-ok')).to_have_count(0)
    assert course('crs_04')==empty and not sent
    page.click(delete)
    gone=click('#d-ok','DELETE',courses+'/crs_04',200)
    assert sent==['DELETE'] and gone['deleted'] and gone['courseId']=='crs_04'
    assert course('crs_04') is None
    newpath=courses+'/'+cid
    api('POST',newpath+'/members',200,{'studentId':'stu_0101'})
    populated=course(cid)['stats']
    group=api('GET',newpath+'/members')['groups'][0]
    sheet=api('GET',newpath+'/scoresheets/'+group['groupId'])
    scores=[m['score'] for m in sheet['scores']]
    ref=api('DELETE',newpath,409)
    assert course(cid)['stats']==populated
    facts['S12']=dict(course='crs_04',members=empty['stats']['totalStudents'],requests=[0,len(sent)],
                      deleted=True,populated=populated,scores=scores,refused=[409,ref['error']],preserved=True)
    print('S14',flush=True)
    visit('courses/crs_01?group=grp_01b')
    page.click('#bulk-top')
    page.select_option('#b-class','cls_02')
    warning='之后该班新增的学生不会自动进课。'
    expect(page.get_by_text(warning,exact=False).first).to_be_visible()
    expect(page.locator('#b-run')).to_be_disabled()
    preview=click('#b-preview-btn','POST',members+':bulk',200)
    assert roster()==after
    result=click('#b-run','POST',members+':bulk',200)
    added=roster()
    conflict=api('POST',members,409,{'studentId':'stu_0102'})
    assert roster()==added
    facts['S14']=dict(warning=warning,preview=[preview['toAdd'],preview['alreadyMember']],
                      previewUnchanged=True,executed=[result['added'],result['skipped'],result['memberTotalAfter']],
                      sync=result['autoSyncNewStudents'],duplicate=[409,conflict['error']],unchanged=True)
    print('S07',flush=True)
    visit('classes')
    select('cls_02')
    prior=ids('cls_02')
    page.click('#add-student')
    page.fill('#stu-sno','2026029999')
    page.fill('#stu-name','补测甲')
    account=click('#stu-create','POST','student-accounts',201)
    student=account['studentId']
    once=account['account']
    box=page.locator('#stu-result')
    expect(box).to_contain_text('最终登录名')
    expect(box).to_contain_text('初始口令')
    shown=box.inner_text()
    assert once['loginName'] in shown and once['initialPassword'] and once['initialPassword'] in shown
    page.click('#stu-cancel')
    expect(box).to_have_count(0)
    next_ids=ids('cls_02')
    assert next_ids==sorted(prior+[student])
    assert roster()==added and all(m['studentId']!=student for m in added['members'])
    facts['S14']['afterNewStudent']=[len(next_ids),len(added['members']),True]
    page.click('#add-student')
    expect(box).to_be_empty()
    page.fill('#stu-sno','2026029999')
    page.fill('#stu-name','补测乙')
    collision=click('#stu-create','POST','student-accounts',409)
    expect(page.locator('#sno-err')).to_be_visible()
    assert ids('cls_02')==next_ids
    assert not errors
    facts['S07']=dict(status=201,showOnce=once['showOnce'],displayed=True,emptyOnReopen=True,
                      directoryCounts=[len(prior),len(next_ids),len(ids('cls_02'))],
                      duplicate=[409,collision['error']],atomicity=collision['atomicity'])
    fresh=browser.new_page()
    fresh.goto(base+'/#/login')
    payload={'loginName':once['loginName'],'password':once['initialPassword']}
    log=fresh.request.post(base+'/api/auth/login',data=payload)
    assert log.status==200
    user=log.json()['user']
    assert user['role']=='STUDENT' and user['userId']==student and user['name']=='补测甲'
    facts['studentLogin']=[log.status,user['role'],True]
    return facts

def audit(db,jar,folder):
    with zipfile.ZipFile(jar) as archive:
        h2,=[p for p in archive.namelist() if re.fullmatch(r'BOOT-INF/lib/h2-[0-9.]+\.jar',p)]
        driver=folder/'driver.jar'
        driver.write_bytes(archive.read(h2))
    # Inspect only aggregate counts after the isolated JVM terminates.
    query=r"""SELECT CONCAT('audit=',COUNT(*),',',COUNT(login_name),',',
        COUNT(CASE WHEN sno='2026029999' AND login_name='s2026029999' AND password IS NOT NULL
        AND name=U&'\8865\6D4B\7532' AND class_id='cls_02' THEN 1 END),',',
        COUNT(CASE WHEN name=U&'\8865\6D4B\4E59' THEN 1 END)) AS check_result FROM student"""
    args=['java','-cp',str(driver),'org.h2.tools.Shell','-url',db+';IFEXISTS=TRUE','-user','sa',
          '-password','','-sql',query]
    proc=subprocess.run(args,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,check=True)
    return list(map(int,re.search(rb'audit=(\d+),(\d+),(\d+),(\d+)',proc.stdout).groups()))

def main(jar,output):
    output.mkdir(exist_ok=False)
    assert_runtime_fixture_free(jar)
    facts=dict(jar=digest(jar),fixture=digest(FIXTURE),start=datetime.now(timezone.utc).isoformat())
    with tempfile.TemporaryDirectory(dir=output) as path:
        folder=Path(path).resolve()
        db='jdbc:h2:file:'+(folder/'test').as_posix()+';MODE=MySQL;DATABASE_TO_LOWER=TRUE;CASE_INSENSITIVE_IDENTIFIERS=TRUE;WRITE_DELAY=0'
        args=[v for v in fixture_args() if not v.startswith('--spring.datasource.url=')]
        args.append('--spring.datasource.url='+db)
        with test_server(*args,jar=jar,env=server_env(os.environ,True)) as base, sync_playwright() as pw:
            browser=pw.chromium.launch(channel='msedge',headless=True)
            facts['edge']=browser.version
            facts.update(run(browser,base))
            browser.close()
        facts['S07']['dbCounts']=audit(db,jar,folder)
    assert digest(jar)==facts['jar']
    facts['end']=datetime.now(timezone.utc).isoformat()
    (output/'results.json').write_text(json.dumps(facts,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    verify(facts)

if __name__=='__main__':
    main(Path(sys.argv[1]).resolve(strict=True),Path(sys.argv[2]))
