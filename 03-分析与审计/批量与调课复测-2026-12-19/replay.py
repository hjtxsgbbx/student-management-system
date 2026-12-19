"""从 backend 目录运行，只使用项目自带的隔离测试库。"""
import json
from pathlib import Path
import sys
import hashlib

sys.path.insert(0, str(Path.cwd() / 'tools'))
from local_test_server import BACKEND, test_server
from verify_mysql import IMAGE, Sandbox, api, check_jar


def exercise(base, db):
    def send(method, path, who=None, data=None):
        return api(base, method, '/api' + path, token=who, body=data)

    def call(*args):
        status, payload = send(*args)
        if status not in (200, 201):
            raise RuntimeError(f'{args[:2]} {status} {payload.get("error")}')
        return payload

    def login(name):
        return call('POST', '/auth/login', None, dict(loginName=name, password='123456'))['token']

    def log(case, **fields):
        print(json.dumps(dict(db=db, case=case, **fields), ensure_ascii=False), flush=True)

    admin, teacher, student = map(login, ('admin01', 'teacher01', 's2026010101'))
    term = call('POST', '/campus/terms', admin,
                dict(title='多窗口核验', start='2020-01-01', end='2099-12-31'))

    def new(code, name):
        body = dict(term, code=code, name=name, teacherId='t_01', credits=2, capacity=60)
        return call('POST', '/campus/offerings', admin, body)['courseId']

    def edit(key, code, name):
        body = dict(code=code, name=name, revision=0, expectedTeacherId='t_01')
        return call('PUT', '/campus/offerings/' + key, admin, body)['revision']


    def members(course):
        return '/teacher/courses/'+course+'/members'

    def review(course, cid):
        current = call('GET', members(course), teacher)
        plan = call('POST', members(course)+':bulk', teacher, dict(
            classId=cid, dryRun=True, expectedCourseVersion=current['courseVersion']))
        return current, plan

    def commit(course, cid, plan):
        return send('POST', members(course)+':bulk', teacher,
                    dict(classId=cid, dryRun=False, preview=plan['preview']))

    orig = new('AR-A1', '水彩初阶')
    viewed, one = review(orig, 'cls_01')
    assert one['toAdd'] == 6
    edit(orig, 'AR-A2', '高等代数')
    stale, _ = send('POST', '/schedule/enroll/'+orig+'?expectedRevision=0&expectedCode=AR-A1&expectedTeacherId=t_01', student)
    status, result = commit(orig, 'cls_01', one)
    single, _ = send('POST', members(orig), teacher, dict(
        studentId='stu_0101', expectedCourseVersion=viewed['courseVersion']))
    actual, fresh = review(orig, 'cls_01')
    joined = next(c for c in call('GET', '/schedule/enroll?q=AR-A2', student)['courses'] if c['courseId'] == orig)
    assert status == single == stale == 409 and result['error'] == 'OFFERING_CHANGED'
    assert not joined['joined'] and actual['memberTotal'] == 0 and not actual['groups']
    success, added = commit(orig, 'cls_01', fresh)
    retry_status, retry = commit(orig, 'cls_01', fresh)
    assert success == retry_status == 200 and added['added'] == 6 and retry['added'] == 0
    assert len(call('GET', members(orig), teacher)['groups']) == 1
    log('教师整班加入前教务改课', preview=[viewed['name'], one['toAdd']], selfEnrollment=stale,
        single=single, bulk=status, error=result['error'], after=[actual['name'], actual['memberTotal']],
        studentJoined=joined['joined'], refreshedAdded=added['added'], retryAdded=retry['added'])

    cid = call('POST', '/classes', teacher, dict(name='名单转入验证班'))['classId']

    def create(num, name, klass):
        return call('POST', '/student-accounts', teacher,
                    dict(sno='20269888'+num, name=name, classId=klass))['studentId']

    first, second = create('01', '测试甲', cid), create('02', '测试乙', 'cls_02')
    other = new('AR-B1', '写生课')
    _, plan = review(other, cid)
    assert plan['toAdd'] == 1
    for sid, old, fresh in [(first, cid, 'cls_02'), (second, 'cls_02', cid)]:
        call('PATCH', '/students/'+sid+'/class', teacher, dict(expectedClassId=old, classId=fresh))
    status, error = commit(other, cid, plan)
    updated, next_plan = review(other, cid)
    assert status == 409 and error['error'] == 'ROSTER_CHANGED'
    assert not updated['members'] and next_plan['toAdd'] == 1
    success, added = commit(other, cid, next_plan)
    final = call('GET', members(other), teacher)
    assert success == 200 and added['added'] == 1 and [m['studentId'] for m in final['members']] == [second]
    log('同一班级等人数换人', preview=[s['name'] for s in plan['sample']], status=status, error=error['error'],
        after=updated['memberTotal'], newPreview=[s['name'] for s in next_plan['sample']],
        confirmed=[m['name'] for m in final['members']])

    lesson = new('AR-C1', '绘画训练')

    def board():
        return call('GET', '/academic', teacher)['board']

    def selected():
        return next(c for c in board()['courses'] if c['courseId'] == lesson)

    def extra(c):
        slot = dict(courseId=lesson, date='2031-11-12', start='08:00', end='09:00', roomId='rm_a')
        return send('POST', '/academic/requests', teacher, dict(kind='EXTRA', courseId=lesson,
                    expectedCode=c['code'], expectedRevision=c['revision'], reason='补课核对', slot=slot))

    def approve(req):
        return send('POST', '/academic/requests/'+req['id']+'/decision', admin,
                    dict(action='APPROVE', note='核对', version=1))

    seen = selected()
    edit(lesson, 'AR-C2', '程序设计')
    n, res = extra(seen)
    pending = call('GET', '/academic', admin)['requests']
    assert n == 409 and res['error'] == 'OFFERING_CHANGED' and not pending
    log('教师准备补课时课程已更名', seen=seen['name'], current=selected()['name'], status=n,
        error=res['error'], requests=len(pending))
    sent, req = extra(selected())
    assert sent == 200 and req['status'] == 'OFFICE'
    call('PUT', '/campus/offerings/'+lesson, admin, dict(code='AR-C2', name='程序设计', revision=1,
         expectedTeacherId='t_01', capacity=59))
    n, res = approve(req)
    assert n == 409 and not any(s['courseId'] == lesson for s in board()['sessions'])
    pending = next(r for r in call('GET', '/academic', admin)['requests'] if r['request_id'] == req['id'])
    assert pending['status'] == 'OFFICE'
    call('POST', '/academic/requests/'+req['id']+'/decision', teacher, dict(action='WITHDRAW', version=1))
    _, fresh = extra(selected())
    success, done = approve(fresh)
    assert success == 200 and done['status'] == 'APPROVED'
    assert sum(s['courseId'] == lesson for s in board()['sessions']) == 1
    log('补课待审批期间调整容量', approval=n, error=res['error'], oldStatus=pending['status'],
        resubmitted=done['status'], sessions=1)

    def count_notes():
        return call('GET', '/campus/notices?size=1', student)['total']

    slot = dict(courseId=orig, date='2031-11-14', start='10:00', end='11:00', roomId='rm_b')
    saved = call('POST', '/schedule/sessions', teacher, dict(kind='CLASS', rows=[slot]))['saved'][0]

    def match():
        return next(s for s in call('GET', '/academic', student)['board']['sessions'] if s['sessionId'] == saved)

    before, initial = match(), count_notes()

    def change(proposal):
        return send('POST', '/academic/requests', teacher, dict(kind='MOVE', sessionId=saved,
                    sessionVersion=before['version'], reason='调课验证', slot=proposal))

    status, error = change(slot)
    after, delta = match(), count_notes()-initial
    assert status == 409 and error['error'] == 'NO_SCHEDULE_CHANGE' and before == after and delta == 0
    assert not any(r['kind'] == 'MOVE' for r in call('GET', '/academic', admin)['requests'])
    _, req = change(dict(slot, roomId='rm_a'))
    success, done = approve(req)
    moved, notes = match(), count_notes()-initial
    assert success == 200 and done['status'] == 'APPROVED'
    assert moved['version'] == before['version']+1 and moved['roomId'] == 'rm_a' and notes == 1
    log('同时间同教室调课', request=status, error=error['error'], original=before['version'],
        after=after['version'], unchangedNoticeDelta=delta, roomOnly=done['status'],
        newVersion=moved['version'], roomNoticeDelta=notes)

if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('请启用 Python 断言运行本脚本')
    jar = Path(sys.argv[1]).resolve(strict=True)
    check_jar(jar)
    print('JAR', hashlib.sha256(jar.read_bytes()).hexdigest(), flush=True)
    with test_server(verification_fixture=True, jar=jar) as base:
        exercise(base, 'H2')
    if '--mysql' in sys.argv:
        with Sandbox(IMAGE, False).open() as db:
            dbname = db.create_database('followup')
            for filename in ('01-schema.sql', '02-data.sql', '03-indexes-mysql.sql'):
                db.sql(dbname, (BACKEND / 'sql' / filename).read_text(encoding='utf-8'))
            with test_server('--spring.profiles.active=mysql', env=db.app_env(dbname, demo=True),
                             jar=jar) as base:
                exercise(base, 'MySQL')
