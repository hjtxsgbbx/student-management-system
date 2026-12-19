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
    def counts():
        return [call('GET', '/campus/notices?size=1', actor)['total'] for actor in (student, teacher, admin)]

    def rejected(status, payload, expected='OFFERING_CHANGED'):
        assert status == 409 and payload.get('error') == expected, (status, payload.get('error'))

    initial = counts()
    path = '/schedule/enroll/' + course
    for query in ('', '?expectedRevision=0&expectedCode=QA-A1&expectedTeacherId=t_01'):
        rejected(*send('POST', path + query, student))
    after = lookup(course)
    assert not after['joined'] and after['enrolled'] == after['waiting'] == 0
    assert counts() == initial
    current = path + '?expectedRevision=1&expectedCode=QA-A2&expectedTeacherId=t_01'
    for _ in range(2):
        assert call('POST', current, student)['status'] == 'ENROLLED'
    confirmed = lookup(course)
    assert confirmed['joined'] and confirmed['enrolled'] == 1 and confirmed['waiting'] == 0
    log('旧页面选课', seen=[before['code'], before['name']], revision=rev,
        current=[after['code'], after['name']], legacyHttp=409, staleHttp=409,
        beforeConfirmation=[after['enrolled'], after['waiting']], newNotices=0,
        repeatedConfirmationSeats=confirmed['enrolled'])
    status, error = send('PUT', '/campus/offerings/' + course, admin, dict(
        code='QA-A3', name='法律基础', revision=1, expectedTeacherId='t_01'))
    rejected(status, error, 'COURSE_HISTORY')
    log('已有成员后尝试再次改码', http=status, error=error.get('error'), saved=lookup(course)['code'])

    group = call('POST', '/classes', teacher, dict(name='临时班级甲'))['classId']
    call('PUT', '/campus/programs/' + group, admin,
         dict(faculty='信息学院', major='应用开发', year=2026))
    second = new('QA-B1', '计算机基础')
    selection = next(c for c in curriculum()['subjects'] if c['courseId'] == second)
    rev = edit(second, 'QA-B2', '统计学')
    path = '/results/curriculum'
    initial = counts()
    for expected in ({}, dict(expectedRevision=0, expectedCode='QA-B1')):
        rejected(*send('POST', path, admin, dict(classId=group, courseId=second, **expected)))
    assert not any(r['classId'] == group for r in curriculum()['required'])
    assert counts() == initial
    body = dict(classId=group, courseId=second, expectedRevision=rev, expectedCode='QA-B2')
    assert call('POST', path, admin, body)['assigned']
    assert send('POST', path, admin, body)[0] == 409
    saved = curriculum()
    required = [r['code'] for r in saved['required'] if r['classId'] == group]
    assert required == ['QA-B2']
    log('旧页面列为必修', seen=selection['code'], revision=rev, legacyHttp=409, staleHttp=409,
        beforeConfirmation=[], newNotices=0, afterConfirmation=required, repeatHttp=409)

    status, receipt = send('DELETE', '/classes/' + group, teacher)
    rejected(status, receipt, 'CLASS_CONFIGURED')
    updated = curriculum()
    major = next(c for c in updated['classes'] if c['id'] == group)['major']
    remaining = [r['code'] for r in updated['required'] if r['classId'] == group]
    assert major == '应用开发' and remaining == required
    log('空班有专业和必修时删除', http=status, afterMajor=major, afterRequired=remaining)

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
    assert retry == 409 and (line['score'], line['state'], line['attempts']) == (76, 'DEFERRED_EXAM', 1)
    assert grade['score'] == 76 and '76.0,及格（缓考）' in row and '补考' not in row
    log('缓考后审批通过并重复提交', approval=approval['status'], retry=retry,
        before=preview['before']['status'], transcript=[line['score'], line['state'], line['attempts']],
        effectiveCredits=preview['after']['earned'], teacher=[grade['score'], grade.get('examState')],
        csvContainsScore='76' in row, csvStillDeferred='缓考' in row, csvShowsMakeup='补考' in row)

    # One seat, two queued students. Verify signed rank against the live roster after each departure.
    applicants = [student, login('s2026010102'), deferred]
    art = call('POST', '/campus/offerings', admin, dict(
        term, code='QA-C1', name='绘画选修', teacherId='t_01', credits=2, capacity=1))['courseId']
    lottery = '/academic/lotteries'
    call('POST', lottery, admin, dict(courseId=art, expectedCode='QA-C1', expectedTeacherId='t_01',
                                      expectedRevision=0, closesOn='2099-01-01'))
    batch = lottery + '/' + art
    for user in applicants:
        assert call('PUT', batch + '/entry', user, {'join': True})['status'] == 'APPLIED'
    assert send('POST', '/schedule/enroll/' + art, student)[0] == 409
    draw = call('POST', batch + '/draw', admin, {'closeEarly': True})
    assert draw == {'applicants': 3, 'admitted': 1, 'waiting': 2}
    assert send('POST', batch + '/draw', admin, {'closeEarly': True})[0] == 409
    order = {}
    for user in applicants:
        record = next(r for r in call('GET', '/academic', user)['lotteries'] if r['course_id'] == art)
        order[record['draw_rank']] = user
        assert record['outcome'] == ('ENROLLED' if record['draw_rank'] == 1 else 'WAITING')
    assert sorted(order) == [1, 2, 3]
    winners = []
    for turn in (1, 2, 3):
        for rank, user in order.items():
            seat = next(r for r in call('GET', '/schedule/enroll?q=QA-C1', user)['courses'] if r['courseId'] == art)
            assert seat['enrolled'] == 1 and seat['waiting'] == 3 - turn
            assert seat['joined'] == (rank == turn)
            if rank > turn:
                assert seat['position'] == rank - turn
            if seat['joined']:
                winners.append(rank)
        if turn < 3:
            assert call('DELETE', '/schedule/enroll/' + art, order[turn])['status'] == 'WITHDRAWN'
    assert winners == [1, 2, 3]
    log('按签位递补', draw=draw, consecutiveHoldersByRank=winners, redrawHttp=409)

    # Keep the attended class separate from the lottery so its membership is deterministic.
    slot = dict(courseId=course, roomId='rm_a', date='2031-06-02', start='08:00', end='09:00')
    lesson = call('POST', '/schedule/sessions', teacher, dict(kind='CLASS', rows=[slot]))['saved'][0]
    call('PUT', '/academic/policies', admin, dict(term, version=0, requireApproval=True))

    def dates():
        sessions = call('GET', '/academic', student)['board']['sessions']
        return sorted(s['date'] for s in sessions if s['courseId'] == course)

    steps = [
        ('MOVE', dict(sessionId=lesson, sessionVersion=1, slot=dict(slot, date='2031-06-03')), ['2031-06-03']),
        ('EXTRA', dict(slot=dict(slot, date='2031-06-04')), ['2031-06-03', '2031-06-04']),
        ('CANCEL', dict(sessionId=lesson, sessionVersion=2), ['2031-06-04']),
    ]
    before_dates = ['2031-06-02']
    assert dates() == before_dates
    for kind, details, expected in steps:
        initial = counts()[0]
        request = call('POST', '/academic/requests', teacher, dict(details, kind=kind, reason='验证教师申请'))
        assert request['status'] == 'OFFICE' and dates() == before_dates and counts()[0] == initial
        approval = '/academic/requests/' + request['id'] + '/decision'
        accept = dict(action='APPROVE', version=1, note='已核对教室和在册名单')
        assert call('POST', approval, admin, accept)['status'] == 'APPROVED'
        assert send('POST', approval, admin, accept)[0] == 409
        assert dates() == expected and counts()[0] == initial + 1
        log(kind, beforeApproval=before_dates, afterApproval=expected, studentNoticeDelta=1, repeatHttp=409)
        before_dates = expected


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('请启用 Python 断言运行本脚本')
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
