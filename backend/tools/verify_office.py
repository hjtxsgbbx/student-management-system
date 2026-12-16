"""Compare two office dashboards against one private MySQL database, then check paging."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
from time import perf_counter
from urllib import request

from local_test_server import BACKEND, JAR, assert_runtime_fixture_free, test_server
from verify_mysql import IMAGE, Sandbox, api, require

OVERVIEW = '/api/campus/overview'
HISTORY = '/api/campus/history'


def seed(db, database):
    # Only use fixture identities. Giving both releases exactly 1,001 courses is intentional.
    fixture = (BACKEND / 'sql/02-data.sql').read_text(encoding='utf-8')
    db.sql(database, fixture.split('INSERT INTO course (')[0] + '\n' +
           next(line for line in fixture.splitlines() if line.startswith('INSERT INTO campus_admin(')))
    db.sql(database, """
        SET SESSION cte_max_recursion_depth=1100;
        CREATE TEMPORARY TABLE sample(n INT PRIMARY KEY, id VARCHAR(12), stamp DATETIME(6));
        INSERT INTO sample WITH RECURSIVE nums(n) AS
          (SELECT 0 UNION ALL SELECT n+1 FROM nums WHERE n<1000)
          SELECT n, CONCAT('page',1000+n),
            IF(n=0,'2026-01-01 23:59:59.999999','2026-01-02 00:00:00') FROM nums;
        INSERT INTO campus_term VALUES ('large','分页学期','2001-01-01','2199-01-01'),
                                       ('empty','空学期','2000-01-01','2000-12-31');
        INSERT INTO campus_room VALUES ('small','小考场',9);
        INSERT INTO course(course_id,code,name,owner_teacher_id,created_at)
          SELECT id,UPPER(id),CONCAT('测试课程',n),IF(n=1000,'t_02','t_01'),'2026-01-01' FROM sample;
        INSERT INTO campus_offering(course_id,term_id,subject_code,credits,capacity)
          SELECT id,'large',UPPER(id),3,IF(n=0,1,20) FROM sample;
        INSERT INTO campus_session(session_id,course_id,room_id,kind,session_date,starts_at,ends_at)
          SELECT id,id,'small','EXAM',DATE_ADD('2100-01-01', INTERVAL n DAY),'08:00','09:00' FROM sample;
        INSERT INTO course_group VALUES ('g1','page1000','cls_01','一班','2026-01-01');
        INSERT INTO course_member VALUES ('page1000','stu_0101','g1','cls_01','一班','2026-01-01');
        INSERT INTO campus_log SELECT id,'教务','调整',id,stamp FROM sample WHERE n<151;
        INSERT INTO campus_transfer
          SELECT id,'gone','甲','乙',id,'教务','2026-01-01',stamp FROM sample WHERE n<101;
    """)


def login(base, user):
    status, data = api(base, 'POST', '/api/auth/login', body={'loginName': user, 'password': '123456'})
    require(status == 200, 'Fixture login failed')
    return data['token']


def read(base, token, path, expected=200):
    status, data = api(base, 'GET', path, token=token)
    require(status == expected, f'{path} returned {status} instead of {expected}')
    return data


def measure(base, token, label, path, counts):
    req = request.Request(base + path, headers={'Authorization': 'Bearer ' + token, 'Accept-Encoding': 'identity'})
    elapsed, sizes = [], set()
    for i in range(13):
        start = perf_counter()
        with request.urlopen(req, timeout=45) as response:
            raw = response.read()
        ms = (perf_counter() - start) * 1000
        data = json.loads(raw)
        require((len(data['courses']), len(data['sessions'])) == counts, 'Unexpected payload: ' + label)
        if i >= 3:
            elapsed.append(ms)
            sizes.add(len(raw))
    require(len(sizes) == 1, 'Response length changed between samples')
    print(label, 'courses/sessions', counts, 'bytes', sizes.pop(), 'median_ms', round(median(elapsed), 2),
          'samples_ms', [round(x, 2) for x in elapsed], flush=True)
    return data


def check_courses(base, admin):
    path = OVERVIEW + '?termId=large&size=100'
    ids = []
    expected = dict(total=1001, counted=1001, enrolled=1, seats=9001, available=9000, full_count=1)
    for page in range(1, 12):
        data = read(base, admin, path + f'&page={page}')
        rows = [r['course_id'] for r in data['courses']]
        require(data['total'] == 1001 and data['page'] == page and len(rows) == (1 if page == 11 else 100),
                'Wrong page size or count')
        require(data['occupancy'] == expected, 'Wrong occupancy: ' + str(data['occupancy']))
        require({r['course_id']: r['room_capacity'] for r in data['limits']} == dict.fromkeys(rows, 9),
                'Missing or unrelated room limits')
        ids.extend(rows)
    require(ids == [f'page{i}' for i in range(1000, 2001)], 'Course order or membership mismatch')
    require(read(base, admin, path + '&page=999')['courses'] == data['courses'], 'Last page not clamped')
    empty = read(base, admin, OVERVIEW + '?termId=empty')
    require(not any((empty['courses'], empty['sessions'], empty['total'], empty['alertTotal'])), 'Term leak')
    read(base, admin, OVERVIEW + '?size=101', 400)
    print('PASS: 11 ordered pages, page1000 through page2000, empty term, room limits, totals', expected)


def check_history(base, admin):
    for kind, key, total in [('log', 'event_id', 151), ('transfers', 'transfer_id', 101)]:
        path = HISTORY + '?kind=' + kind + '&q=page'
        ids = []
        for page in range(1, total // 25 + 2):
            data = read(base, admin, path + f'&start=2026-01-01&end=2026-01-02&size=25&page={page}')
            require(data['total'] == total and data['page'] == page, 'Wrong history counts')
            ids.extend(row[key] for row in data['rows'])
        require(ids == [f'page{1000+i}' for i in reversed(range(total))], 'History ID or order mismatch')
        oldest = read(base, admin, path + '&end=2026-01-01')
        require(oldest['total'] == 1 and oldest['rows'][0][key] == 'page1000', 'Missing oldest record')
        require(read(base, admin, path + '&start=2026-01-02')['total'] == total - 1, 'Start boundary')
        print('PASS:', kind, total, 'ordered IDs including page1000, microsecond date boundary')
    read(base, admin, HISTORY + '?start=2026-01-02&end=2026-01-01', 400)


def check_roles(base):
    for user, course in [('teacher02', 'page2000'), ('s2026010101', 'page1000')]:
        token = login(base, user)
        data = read(base, token, OVERVIEW)
        for key in ('courses', 'sessions'):
            require([r['course_id'] for r in data[key]] == [course], 'Out-of-scope ' + key)
        require(not {'alerts', 'alertCounts', 'occupancy', 'staff', 'log'} & data.keys(), 'Admin data leaked')
        for path in [OVERVIEW + '?termId=large', OVERVIEW + '?category=full',
                     HISTORY + '?kind=log', HISTORY + '?kind=transfers']:
            read(base, token, path, 403)
    print('PASS: teacher and student each see only their course/session, 8 forbidden admin queries')


def check_full(base, admin):
    path = OVERVIEW + '?termId=large&category=full'
    before = read(base, admin, path)
    require(before['alertTotal'] == before['alertCounts']['full'] == before['alerts']['total'] == 1
            and [r['course_id'] for r in before['alerts']['rows']] == ['page1000'], 'Full course missing')
    status, _ = api(base, 'PUT', '/api/campus/offerings/page1000', token=admin, body={
        'expectedTeacherId': 't_01', 'revision': 0, 'code': 'PAGE1000', 'name': '测试课程0', 'capacity': 3})
    require(status == 200, f'Capacity update failed: {status}')
    after = read(base, admin, path)
    require(after['alertTotal'] == after['alerts']['total'] == after['alertCounts']['full'] == 0
            and not after['alerts']['rows'] and after['occupancy']['available'] == 9002, 'Stale full alert')
    print('PASS: capacity 1 -> 3, full alert 1 -> 0, available 9000 -> 9002')


def check_summary(base, admin, data):
    require('alerts' not in data and data['alertCounts'] == dict(full=1, pending=0, missing=0, setup=0),
            'Default overview should include counts without an alert page')
    detailed = read(base, admin, OVERVIEW + '?category=all')
    require(detailed['alertCounts'] == data['alertCounts'] and data['alertTotal'] == 1
            and detailed['alerts']['total'] == 1 and len(detailed['alerts']['rows']) == 1
            and detailed['alerts']['rows'][0]['course_id'] == 'page1000', 'Alert summary and details differ')
    agenda = read(base, admin, OVERVIEW + '?termId=large&day=2100-01-10')
    require([r['course_id'] for r in agenda['sessions']] == ['page1009'], 'Wrong date-specific agenda')
    print('PASS: summary vs. explicit category=all, day-specific session beyond first four')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--before', required=True, type=Path, help='Unpaged baseline JAR')
    parser.add_argument('--jar', type=Path, default=JAR)
    args = parser.parse_args()
    old, new = args.before.resolve(), args.jar.resolve()
    for jar in (old, new):
        assert_runtime_fixture_free(jar)
        print(jar.name, sha256(jar.read_bytes()).hexdigest(), flush=True)
    with Sandbox(IMAGE, False).open() as db:
        database = db.create_database('office')
        env = db.app_env(database)
        with test_server('--spring.profiles.active=prod', env=env, jar=old) as base:
            seed(db, database)
            measure(base, login(base, 'admin01'), 'before', OVERVIEW, (1001, 1001))
        with test_server('--spring.profiles.active=prod', env=env, jar=new) as base:
            admin = login(base, 'admin01')
            summary = measure(base, admin, 'after', OVERVIEW, (50, 4))
            measure(base, admin, 'filtered', OVERVIEW + '?termId=large&size=100', (100, 4))
            check_summary(base, admin, summary)
            check_courses(base, admin)
            check_history(base, admin)
            check_roles(base)
            check_full(base, admin)


if __name__ == '__main__':
    main()
