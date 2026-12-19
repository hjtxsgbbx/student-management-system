"""Inject failures only in a disposable MySQL teaching database and loopback JVM."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import time
from urllib import request

from local_test_server import BACKEND, test_server
from verify_mysql import IMAGE, Sandbox, api, check_jar, require

MEMBERS = '/api/teacher/courses/crs_04/members'
BULK = MEMBERS + ':bulk'


def teacher(base):
    code, row = api(base, 'POST', '/api/auth/login', body=dict(loginName='teacher01', password='123456'))
    require(code == 200, 'Fixture login failed')
    return row['token']


def measure(db, jar):
    name = db.create_database('recovery')
    for filename in ('01-schema.sql', '02-data.sql', '03-indexes-mysql.sql'):
        db.sql(name, (BACKEND / 'sql' / filename).read_text(encoding='utf-8'))
    env = db.app_env(name, demo=True)
    # Keep the outage bounded even if the server is frozen mid-query.
    env['SPRING_DATASOURCE_URL'] += '&socketTimeout=5000&connectTimeout=2000'
    env['SPRING_DATASOURCE_HIKARI_CONNECTION_TIMEOUT'] = '4000'

    def sql(query):
        return db.sql(name, query).stdout.strip()

    def counts():
        rows = sql(''.join(f"SELECT COUNT(*) FROM {t} WHERE course_id='crs_04';"
                           for t in ('course_member', 'course_group', 'scoresheet', 'roster_event')))
        return tuple(map(int, rows.splitlines()))

    with test_server('--spring.profiles.active=mysql', env=env, jar=jar) as base:
        token = teacher(base)
        status, data = api(base, 'POST', BULK, token=token, body=dict(classId='cls_01', dryRun=True))
        require(status == 200 and data['toAdd'] == 6 and counts() == (0, 0, 0, 0), 'Dirty fixture')
        confirm = dict(classId='cls_01', dryRun=False, preview=data['preview'])

        # Refuse the fourth insert in roster order. The first three inserts must also disappear.
        sql("""ALTER TABLE course_member ADD CONSTRAINT test_partial_write
               CHECK (course_id <> 'crs_04' OR student_id <> 'stu_0104')""")
        failed, _ = api(base, 'POST', BULK, token=token, body=confirm)
        rolled_back = counts()
        require(failed in (400, 409, 500) and rolled_back == (0, 0, 0, 0), 'Partial transaction survived')
        sql('ALTER TABLE course_member DROP CHECK test_partial_write')
        print('Injected insert failure rolled back', failed, flush=True)

        # Refuse the fourth event independently of membership writes.
        sql("""ALTER TABLE roster_event ADD CONSTRAINT test_missing_event
               CHECK (course_id <> 'crs_04' OR student_id <> 'stu_0104')""")
        audit_failed, _ = api(base, 'POST', BULK, token=token, body=confirm)
        after_audit_failure = counts()
        require(audit_failed in (400, 409, 500) and after_audit_failure == (0, 0, 0, 0),
                'Membership outlived rejected audit event')
        sql('ALTER TABLE roster_event DROP CHECK test_missing_event')
        print('Injected event failure rolled back', audit_failed, flush=True)

        # Only the exact container returned by Sandbox.open can be paused.
        db.call(['docker', 'pause', db.cid], timeout=20)
        try:
            outage, problem = api(base, 'POST', BULK, token=token, body=confirm)
        finally:
            db.call(['docker', 'unpause', db.cid], timeout=20)
        db.wait()
        require(outage == 503 and problem.get('error') == 'SERVICE_UNAVAILABLE'
                and '核对结果' in problem.get('message', ''), f'Expected a clear outage response, got HTTP {outage}')
        after_outage = counts()
        require(after_outage == (0, 0, 0, 0), 'Unexpected rows during outage')
        status, data = api(base, 'GET', MEMBERS, token=token)
        require(status == 200 and data['memberTotal'] == 0, 'Connection pool did not recover')
        print('Pool recovered after DB pause', outage, flush=True)

        # Delay this write long enough to lose the HTTP response, then verify the committed rows independently.
        with ThreadPoolExecutor(max_workers=1) as pool:
            hold = pool.submit(sql, """START TRANSACTION;
                SELECT course_id FROM course WHERE course_id='crs_04' FOR UPDATE;
                SELECT GET_LOCK('test_bulk_ready',0); DO SLEEP(2.5); COMMIT;""")
            deadline = time.monotonic() + 5
            while sql("SELECT IS_USED_LOCK('test_bulk_ready') IS NOT NULL") != '1':
                require(time.monotonic() < deadline and not hold.done(), 'Test lock unavailable')
                time.sleep(.05)
            req = request.Request(base + BULK, data=json.dumps(confirm).encode(),
                                  headers={'Content-Type': 'application/json', 'Authorization': 'Bearer ' + token})
            try:
                with request.urlopen(req, timeout=.35):
                    raise RuntimeError('Expected client timeout while the course was locked')
            except TimeoutError:
                pass
            hold.result(timeout=10)
        deadline = time.monotonic() + 10
        while counts() != (6, 1, 1, 6):
            require(time.monotonic() < deadline, 'Expected one committed batch after losing response')
            time.sleep(.2)
        print('Committed once after client timeout', flush=True)

    # test_server terminates its own JVM on exit. Start fresh against the same database.
    with test_server('--spring.profiles.active=mysql', env=env, jar=jar) as restarted:
        token = teacher(restarted)

        def retry(_):
            status, result = api(restarted, 'POST', BULK, token=token, body=confirm)
            require(status == 200 and result['added'] == 0 and result['skipped'] == 6,
                    'Retry did not acknowledge the committed batch')

        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(retry, range(8)))
        status, data = api(restarted, 'GET', MEMBERS, token=token)
        require(status == 200 and counts() == (6, 1, 1, 6), 'Duplicate group, sheet or student')
        require({m['studentId'] for m in data['members']} == {f'stu_010{i}' for i in range(1, 7)},
                'Student identity mismatch after restart')
        trace = sql("""SELECT COUNT(DISTINCT request_id),COUNT(DISTINCT student_id)
                       FROM roster_event WHERE course_id='crs_04' AND event_type='JOINED'
                       AND actor_role='TEACHER'""")
        require(trace.split() == ['1', '6'], 'Expected one request covering all six students')
        return dict(insertFailureHttp=failed, databasePauseHttp=outage, error=problem['error'],
                    eventFailureHttp=audit_failed, afterEventFailure=list(after_audit_failure),
                    joinedRequests=1, distinctStudents=6,
                    afterFailure=list(rolled_back), afterOutage=list(after_outage),
                    httpTimeoutMs=350, afterJvmRestartAndEightRetries=list(counts()), additionalStudents=0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jar', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    jar = args.jar.resolve(strict=True)
    check_jar(jar)
    digest = sha256(jar.read_bytes()).hexdigest()
    with Sandbox(IMAGE, False).open() as db:
        report = measure(db, jar)
    require(sha256(jar.read_bytes()).hexdigest() == digest, 'JAR changed during testing')
    report.update(jarSha256=digest, engine=IMAGE, countsOrder=['members', 'groups', 'scoresheets', 'rosterEvents'])
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print('PASS rollback, outage, timeout and restart with eight retries')


if __name__ == '__main__':
    main()
