"""从 backend 目录运行，只使用项目自带的隔离测试库。"""
import json
from pathlib import Path
import sys
from urllib.request import Request, urlopen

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
        body = dict(term, code=code, name=name, teacherId='t_01', credits=2, capacity=10)
        return call('POST', '/campus/offerings', admin, body)['courseId']

    def edit(key, code, name):
        body = dict(code=code, name=name, revision=0, expectedTeacherId='t_01')
        return call('PUT', '/campus/offerings/' + key, admin, body)['revision']

    def lookup(key):
        rows = call('GET', '/schedule/enroll?q=QA-', student)['courses']
        return next(c for c in rows if c['courseId'] == key)

    def curriculum():
        return call('GET', '/results/curriculum', admin)

    course = new('QA-A1', '水彩入门')
    before = lookup(course)
    rev = edit(course, 'QA-A2', '高等代数')
    result, receipt = send('POST', '/schedule/enroll/' + before['courseId'], student)
    after = lookup(course)
    log('旧页面选课', seen=[before['code'], before['name']], revision=rev,
        http=result, status=receipt.get('status'), saved=[after['code'], after['name']], joined=after['joined'])
    status, error = send('PUT', '/campus/offerings/' + course, admin, dict(
        code='QA-A3', name='法律基础', revision=1, expectedTeacherId='t_01'))
    log('已有成员后尝试再次改码', http=status, error=error.get('error'), saved=lookup(course)['code'])

    group = call('POST', '/classes', teacher, dict(name='临时班级甲'))['classId']
    call('PUT', '/campus/programs/' + group, admin,
         dict(faculty='信息学院', major='应用开发', year=2026))
    second = new('QA-B1', '计算机基础')
    selection = next(c for c in curriculum()['subjects'] if c['courseId'] == second)
    rev = edit(second, 'QA-B2', '统计学')
    status, receipt = send('POST', '/results/curriculum', admin,
                           dict(classId=group, courseId=selection['courseId']))
    saved = curriculum()
    required = [r['code'] for r in saved['required'] if r['classId'] == group]
    log('旧页面列为必修', seen=selection['code'], revision=rev, http=status,
        assigned=receipt.get('assigned'), required=required)
    if not required:
        call('POST', '/results/curriculum', admin, dict(classId=group, courseId=second))
        saved = curriculum()
    major = next(c for c in saved['classes'] if c['id'] == group)['major']
    status, receipt = send('DELETE', '/classes/' + group, teacher)
    updated = curriculum()
    log('空班有专业和必修时删除', beforeMajor=major,
        beforeRequired=sum(c['classId'] == group for c in saved['required']), http=status,
        deleted=receipt.get('deleted'), afterClass=any(c['id'] == group for c in updated['classes']),
        afterRequired=sum(c['classId'] == group for c in updated['required']))

    weights = {'version': 2, 'weights': {'practice': 40, 'routine': 0, 'exam': 60}, 'rows': [
        {'studentId': 'stu_0101', 'examState': 'REGULAR', 'practice': 80, 'exam': 90},
        {'studentId': 'stu_0102', 'examState': 'ABSENT'},
        {'studentId': 'stu_0103', 'examState': 'DEFERRED'},
        {'studentId': 'stu_0104', 'examState': 'REGULAR', 'practice': 0, 'exam': 0}]}
    call('PUT', '/results/weights/sh_02a', teacher, weights)
    sheet = '/teacher/courses/crs_02/scoresheets/grp_02a'
    call('POST', sheet + '/confirm?version=3', teacher)
    deferred = login('s2026010103')
    proposal = dict(sheetId='sh_02a', studentId='stu_0103', version=4, kind='MAKEUP',
                    score=76, reason='缓考后核分')
    change = call('POST', '/results/changes', teacher, proposal)
    path = '/results/changes/' + change['id']
    preview = call('GET', path + '/impact', admin)
    decision = dict(approve=True, decision='已核实成绩', preview=preview)
    approval = call('POST', path + '/decision', admin, decision)
    retry, _ = send('POST', path + '/decision', admin, decision)
    t = call('GET', '/results/transcript', deferred)
    line = next(c for period in t['terms'] for c in period['courses'] if c.get('score') == 76)
    grade = next(c for c in call('GET', sheet, teacher)['scores'] if c['studentId'] == 'stu_0103')
    req = Request(base + '/api' + sheet + '/export', headers={'Authorization': 'Bearer ' + teacher})
    with urlopen(req, timeout=15) as resp:
        row = next(x for x in resp.read().decode('utf-8-sig').splitlines() if '2026010103' in x)
    log('缓考后审批通过并重复提交', approval=approval['status'], retry=retry,
        before=preview['before']['status'], transcript=[line['score'], line['state'], line['attempts']],
        effectiveCredits=preview['after']['earned'], teacher=[grade['score'], grade.get('examState')],
        csvContainsScore='76' in row, csvStillDeferred='缓考' in row, csvShowsMakeup='补考' in row)


if __name__ == '__main__':
    jar = Path(sys.argv[1]).resolve(strict=True)
    check_jar(jar)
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
