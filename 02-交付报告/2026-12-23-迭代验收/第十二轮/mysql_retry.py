"""Run the guided retry on a disposable Windows MySQL instance. From backend.
python PATH/mysql_retry.py JAR MYSQL_BIN NEW_DIRECTORY
"""
import json
from pathlib import Path
import sys

from online_cost8 import run, summarize, package_digest, require, expect, sync_playwright
from local_test_server import BACKEND, DEMO_ASSETS, test_server
from verify_local_reliability import DB, check_server
from verify_live_restore import WindowsRecovery
from verify_mysql import check_jar


def main(jar, mysql_bin, out):
    check_jar(jar)
    digest = package_digest(jar)
    out.mkdir(parents=True, exist_ok=False)
    item = dict(mode='guided', lateBooking=True, stage='startup')
    log = dict(jarSha256=digest, scriptSHA256=package_digest(Path(__file__)), humanAttempts=0,
               costScriptSHA256=package_digest(Path(__file__).with_name('online_cost8.py')), attempt=item)
    with WindowsRecovery(mysql_bin).open() as db:
        log['engine'], _ = check_server(db)
        for sql in ('01-schema.sql', '02-data.sql', '03-indexes-mysql.sql'):
            db.sql(DB, (BACKEND / 'sql' / sql).read_text(encoding='utf8'))
        env = dict(db.app_env(DB, demo=True), SPRING_WEB_RESOURCES_STATIC_LOCATIONS=DEMO_ASSETS)
        with test_server('--spring.profiles.active=mysql', '--spring.config.location=classpath:/',
                         env=env, jar=jar) as base, sync_playwright() as pw:
            browser = pw.chromium.launch(channel='msedge', headless=True)
            expect.set_options(timeout=17000)
            log['browser'] = browser.version
            try:
                run(browser, base, item, out)
                summarize(item)
            finally:
                browser.close()
        history = db.sql(DB, '''SELECT status,version,open_key IS NULL,session_version
                           FROM academic_request WHERE kind='EXTRA' AND course_id='crs_01' AND actor_id='t_01'
                           ORDER BY status''').stdout.strip().splitlines()
        log['requests'] = [line.split('\t') for line in history]
        require([row[:3] for row in log['requests']] == [['APPROVED','2','1'], ['REJECTED','2','1']], 'history')
        source = db.sql(DB, '''SELECT n.request_id,r.request_id FROM academic_request n
                         JOIN academic_request r ON r.request_id=JSON_UNQUOTE(JSON_EXTRACT(n.proposed_slot,'$.retryOf'))
                           AND r.actor_id=n.actor_id AND r.course_id=n.course_id
                         WHERE n.status='APPROVED' AND r.status='REJECTED'
                           AND n.actor_id='t_01' AND n.course_id='crs_01' ''').stdout.strip().split()
        require(source == [a['id'] for a in reversed(item['applications'])], 'persisted parent')
        log['approvedAndRejected'] = source
        meetings = db.sql(DB, '''SELECT session_date,starts_at,ends_at,room_id FROM campus_session
                            WHERE course_id='crs_01' AND session_date BETWEEN '2027-01-12' AND '2027-01-26'
                            ORDER BY session_date''').stdout.strip().splitlines()
        log['meetings'] = [line.split('\t') for line in meetings]
        require(log['meetings'] == [['2027-01-12','10:30:00','12:00:00','rm_a'],
                                     ['2027-01-19','07:30:00','09:00:00','rm_a'],
                                     ['2027-01-26','07:30:00','09:00:00','rm_a']], 'persisted timetable')
    require(package_digest(jar) == digest, 'package changed')
    (out/'verified.json').write_text(json.dumps(log, ensure_ascii=False, indent=2)+'\n', encoding='utf8')
    print('PASS', log['engine'], log['requests'], log['meetings'], digest)


if __name__=='__main__':
    main(*[Path(arg).resolve() for arg in sys.argv[1:]])
