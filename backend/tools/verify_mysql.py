"""Verify a reviewed JAR on a disposable MySQL instance with a random loopback port.

Does not build with Maven. Each scenario gets its own database; no shared service
is reset. Only the container ID returned by this invocation is ever removed.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from threading import Barrier
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import time
from urllib import error, request
from uuid import uuid4
import zipfile

from local_test_server import BACKEND, JAR, test_server, assert_runtime_fixture_free, DEMO_ASSETS
from run_all_tests import clean_pytest_environment, run_pytest, test_environment

ROOT = BACKEND.parent
IMAGE = 'mysql:8.4.11'
MIGRATIONS = BACKEND / 'src/main/resources/db/migration'
STATIC = BACKEND / 'src/main/resources/static'
ADMIN = ROOT / 'deploy/database_admin.py'
APPROVAL_INDEX_SQL = """
    SELECT COUNT(*)=1 AND MIN(index_type='BTREE' AND non_unique=1 AND is_visible='YES'
                              AND column_name IS NULL AND expression IS NOT NULL AND sub_part IS NULL)
    FROM information_schema.statistics
    WHERE table_schema=DATABASE() AND table_name='academic_request' AND index_name='idx_approval_day'
"""
BUSINESS_TABLES = {'teacher', 'school_class', 'student', 'course', 'course_group',
                   'scoresheet', 'course_member', 'score', 'grade_feedback', 'id_seq',
                   'auth_session', 'grade_audit_event',
                   'campus_mutex', 'campus_admin', 'campus_hold', 'campus_term', 'campus_offering',
                   'campus_notice', 'campus_program', 'campus_transfer', 'campus_log', 'schedule_log_ref', 'campus_room',
                   'campus_session', 'campus_attendance', 'campus_attendance_change', 'campus_waitlist',
                   'result_review', 'result_change', 'result_scheme', 'result_component', 'result_transcript',
                   'result_required', 'auth_attempt', 'account_recovery', 'campus_leave_archive',
                   'academic_policy','academic_request','academic_lottery','academic_entry','roster_event',
                   'lesson_page','lesson_study','lesson_work',
                   'lesson_followup','lesson_reflection','learning_signal'}


def run(command, *, env=None, text=None, timeout=900, check=True, redactions=()):
    result = subprocess.run(command, cwd=BACKEND, env=env, input=text, capture_output=True,
                            text=True, encoding='utf-8', errors='replace', timeout=timeout)
    if check and result.returncode:
        output = (result.stdout + result.stderr)[-3000:]
        for secret in redactions:
            output = output.replace(secret, '[redacted]')
        raise RuntimeError(output or 'subprocess failed')
    return result


def api(base, method, path, *, token=None, body=None):
    headers = {'Content-Type': 'application/json'}
    if token:
        headers['Authorization'] = 'Bearer ' + token
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode('utf-8')
    req = request.Request(base + path, data=data, headers=headers, method=method)
    try:
        response = request.urlopen(req, timeout=15)
    except error.HTTPError as failure:
        response = failure
    with response:
        raw = response.read()
        try:
            payload = json.loads(raw) if raw else None
        except ValueError:
            payload = None
        return response.status, payload


def require(condition, message):
    if not condition:
        raise RuntimeError(message)  # Never include credentials, tokens or complete response bodies.


class Sandbox:
    def __init__(self, image, keep):
        self.image, self.keep, self.cid = image, keep, None
        self.root_password, self.password = secrets.token_urlsafe(30), secrets.token_urlsafe(30)
        self.docker_env = dict(os.environ, MYSQL_ROOT_PASSWORD=self.root_password,
                               MYSQL_PASSWORD=self.password, MYSQL_DATABASE='sms_verify',
                               MYSQL_USER='sms_test', MYSQL_PWD=self.root_password,
                               PYTHONIOENCODING='utf-8')

    def call(self, command, **kwargs):
        return run(command, redactions=(self.root_password, self.password), **kwargs)

    def sql(self, database, query, *, check=True, timeout=45):
        require(bool(re.fullmatch(r'sms_verify(?:_[a-z0-9_]+)?', database)), 'Unexpected database name')
        return self.call(['docker', 'exec', '-i', '-e', 'MYSQL_PWD', self.cid, 'mysql',
                          '--protocol=TCP', '-h127.0.0.1', '-uroot',
                          '--default-character-set=utf8mb4', '-NB', database],
                         env=self.docker_env, text=query, timeout=timeout, check=check)

    def wait(self):
        for _ in range(90):
            if self.sql('sms_verify', 'SELECT 1;', check=False).returncode == 0:
                return
            time.sleep(1)
        raise TimeoutError('MySQL did not become ready')

    def address(self):
        value = self.call(['docker', 'port', self.cid, '3306/tcp']).stdout.strip()
        require(bool(re.fullmatch(r'127\.0\.0\.1:\d+', value)), 'MySQL is not isolated on loopback')
        return value

    def create_database(self, label):
        name = 'sms_verify_' + label + '_' + uuid4().hex[:10]
        self.sql('sms_verify', f"CREATE DATABASE `{name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci; "
                 f"GRANT ALL PRIVILEGES ON `{name}`.* TO 'sms_test'@'%';")
        return name

    def app_env(self, database, *, demo=False):
        # Separate Flyway URLs, JSON/config imports and JVM -D options override a
        # datasource; discard all host Spring/app settings before adding our own.
        blocked = {'JAVA_TOOL_OPTIONS', '_JAVA_OPTIONS', 'JDK_JAVA_OPTIONS', 'MAVEN_OPTS', 'MAVEN_ARGS'}
        inherited = {key: value for key, value in os.environ.items()
                     if not key.upper().startswith(('SPRING_', 'APP_')) and key.upper() not in blocked}
        return dict(clean_pytest_environment(inherited),
                    SPRING_PROFILES_ACTIVE='mysql' if demo else 'prod',
                    SPRING_DATASOURCE_URL=f'jdbc:mysql://{self.address()}/{database}?characterEncoding=utf8&serverTimezone=UTC&sslMode=DISABLED&allowPublicKeyRetrieval=true',
                    SPRING_DATASOURCE_USERNAME='sms_test', SPRING_DATASOURCE_PASSWORD=self.password,
                    SPRING_DATASOURCE_DRIVER_CLASS_NAME='com.mysql.cj.jdbc.Driver',
                    SPRING_FLYWAY_ENABLED='false' if demo else 'true',
                    SPRING_FLYWAY_BASELINE_ON_MIGRATE='false', SPRING_SQL_INIT_MODE='never',
                    APP_AUTH_DEMO_MODE='true' if demo else 'false',
                    APP_AUTH_SELF_REGISTRATION_ENABLED='true' if demo else 'false',
                    PYTHONIOENCODING='utf-8')

    def admin(self, jar, database, command, *options):
        result = self.call([sys.executable, str(ADMIN), '--jar', str(jar), command, *options],
                           env=self.app_env(database), timeout=180)
        return result.stdout

    @contextmanager
    def open(self):
        cid = self.call(['docker', 'run', '-d', '--name', 'sms-verify-' + uuid4().hex,
                         '-p', '127.0.0.1::3306', '-e', 'MYSQL_ROOT_PASSWORD', '-e', 'MYSQL_DATABASE',
                         '-e', 'MYSQL_USER', '-e', 'MYSQL_PASSWORD', self.image,
                         '--character-set-server=utf8mb4', '--collation-server=utf8mb4_0900_ai_ci'],
                        env=self.docker_env).stdout.strip()
        require(bool(re.fullmatch(r'[0-9a-f]{64}', cid)), 'No valid newly created container ID; no cleanup by name')
        self.cid = cid
        try:
            self.wait()
            print(f'MySQL ready on {self.address()}; disposable container {cid[:12]}', flush=True)
            yield self
        finally:
            if self.keep:
                print(f'Retained only this run\'s container: {cid}; cleanup: docker rm -fv {cid}')
            else:
                self.call(['docker', 'rm', '-fv', cid], timeout=90)
                print(f'Removed this run\'s container {cid[:12]} and its anonymous volumes')


def check_static_resources(archive: zipfile.ZipFile, *, static_root=None) -> None:
    """Bind workspace mock tests to every byte of the reviewed JAR's frontend."""
    prefix = 'BOOT-INF/classes/static/'
    root = STATIC if static_root is None else static_root
    expected = {path.relative_to(root).as_posix(): path
                for path in root.rglob('*') if path.is_file()}
    require(bool(expected), 'Workspace static resources are missing')
    entries = [entry.filename[len(prefix):] for entry in archive.infolist()
               if entry.filename.startswith(prefix) and not entry.is_dir()]
    require(len(entries) == len(set(entries)), 'JAR has duplicate static resources')
    missing, extra = set(expected) - set(entries), set(entries) - set(expected)
    require(not missing and not extra,
            'JAR static resource set differs from workspace; missing: '
            + ', '.join(sorted(missing)) + '; extra: ' + ', '.join(sorted(extra)))
    for name, source in sorted(expected.items()):
        require(archive.read(prefix + name) == source.read_bytes(),
                'JAR static resource differs from workspace: ' + name
                + '; rebuild the reviewed JAR')


def check_jar(jar, *, static_root=None):
    require(jar.is_file(), 'JAR missing; build separately, or pass --jar / SMS_TEST_JAR')
    assert_runtime_fixture_free(jar)
    with zipfile.ZipFile(jar) as archive:
        check_static_resources(archive, static_root=static_root)
        names = archive.namelist()
        for migration in MIGRATIONS.glob('V*.sql'):
            name = 'BOOT-INF/classes/db/migration/' + migration.name
            require(name in names and archive.read(name).replace(b'\r\n', b'\n') == migration.read_bytes().replace(b'\r\n', b'\n'),
                    'JAR migration differs from workspace; ask the build owner for a fresh JAR')
        for marker in ('BOOT-INF/classes/com/example/sms/auth/Passwords.class',
                       'BOOT-INF/classes/application-prod.yml'):
            require(marker in names, 'JAR does not contain the enterprise runtime')
        for dependency in ('flyway-core-', 'flyway-mysql-', 'mysql-connector-j-', 'spring-security-crypto-'):
            require(any(name.startswith('BOOT-INF/lib/' + dependency) for name in names),
                    'JAR is missing runtime dependency: ' + dependency)


def check_schema(db, database):
    tables = set(db.sql(database, 'SHOW TABLES;').stdout.split())
    require(tables == BUSINESS_TABLES | {'flyway_schema_history'}, 'Unexpected final table set')
    history = db.sql(database, 'SELECT version,type,success FROM flyway_schema_history ORDER BY installed_rank;').stdout.splitlines()
    later = [f'{v}\tSQL\t1' for v in range(2, 16)]
    require(history in (['1\tSQL\t1', *later], ['1\tBASELINE\t1', *later]),
            'Expected V1 or explicit baseline 1 followed by V2 through V15')
    require(db.sql(database, APPROVAL_INDEX_SQL).stdout.strip() == '1',
            'Missing or invalid approval day functional index')
    submitted = db.sql(database, "SELECT column_name,data_type,character_maximum_length,is_nullable "
        "FROM information_schema.columns WHERE table_schema=DATABASE() AND table_name='academic_request' "
        "AND column_name IN ('submitted_name','submitted_code') ORDER BY column_name").stdout.split()
    require(submitted == ['submitted_code','varchar','20','YES','submitted_name','varchar','100','YES'],
            'Unexpected application course snapshot columns')
    widths = db.sql(database, "SELECT character_maximum_length FROM information_schema.columns WHERE table_schema=DATABASE() AND table_name IN ('teacher','student') AND column_name='password' ORDER BY table_name;").stdout.split()
    require(widths == ['255', '255'], 'Account hash columns were not widened')
    details = db.sql(database, "SELECT data_type,character_maximum_length,is_nullable "
                     "FROM information_schema.columns WHERE table_schema=DATABASE() "
                     "AND table_name='campus_log' AND column_name='details'").stdout.split()
    require(details == ['varchar', '4096', 'NO'], 'Unexpected schedule audit column definition')
    refs = db.sql(database, "SELECT index_name,GROUP_CONCAT(column_name ORDER BY seq_in_index) "
                  "FROM information_schema.statistics WHERE table_schema=DATABASE() "
                  "AND table_name='schedule_log_ref' GROUP BY index_name;").stdout.splitlines()
    require({'PRIMARY\tref_kind,ref_id,event_id', 'idx_schedule_log_event\tevent_id'} <= set(refs),
            'Schedule log lookup or event index missing or misordered')
    indexes = set(db.sql(database, "SELECT DISTINCT index_name FROM information_schema.statistics WHERE table_schema=DATABASE();").stdout.split())
    require({'idx_lesson_course', 'idx_lesson_inbox'} <= indexes, 'Lesson lookup indexes missing')
    require({'idx_student_class', 'idx_member_group', 'idx_group_course', 'idx_sheet_course', 'idx_course_owner',
             'idx_auth_session_user', 'idx_auth_session_expiry', 'idx_auth_session_absolute_expiry',
             'idx_grade_audit_course_time', 'idx_grade_audit_course_action_time', 'idx_grade_audit_request',
             'idx_roster_scope', 'idx_roster_request', 'idx_roster_time'} <= indexes,
            'A business/session/audit index is missing')
    constraints = set(db.sql(database, "SELECT constraint_name FROM information_schema.table_constraints WHERE table_schema=DATABASE() AND constraint_type='CHECK';").stdout.split())
    require({'ck_auth_session_role', 'ck_grade_audit_action', 'ck_grade_audit_version'} <= constraints,
            'Audit/session CHECK constraints are missing')


def verify_empty(db, jar):
    database = db.create_database('empty')
    with test_server('--spring.profiles.active=prod', env=db.app_env(database), jar=jar) as base:
        check_schema(db, database)
        require(db.sql(database, 'SELECT (SELECT COUNT(*) FROM teacher),(SELECT COUNT(*) FROM student),(SELECT COUNT(*) FROM course),(SELECT COUNT(*) FROM auth_session),(SELECT COUNT(*) FROM grade_audit_event),(SELECT COUNT(*) FROM id_seq WHERE next_val=0);').stdout.strip() == '0\t0\t0\t0\t0\t4',
                'Production migration must have no teaching seeds and must initialize four counters')
        health_contracts = {
            '/actuator/health': {'status': 'UP', 'groups': ['liveness', 'readiness']},
            '/actuator/health/liveness': {'status': 'UP'},
            '/actuator/health/readiness': {'status': 'UP'},
        }
        for path, expected in health_contracts.items():
            status, payload = api(base, 'GET', path)
            require(status == 200 and payload == expected, 'Health check failed or leaked details: ' + path)
        for path in ('/actuator/env', '/actuator', '/h2-console/'):
            require(api(base, 'GET', path)[0] >= 400, 'A production diagnostic endpoint is exposed')
        status, options = api(base, 'GET', '/api/auth/options')
        require(status == 200 and options.get('demoMode') is False
                and options.get('selfRegistrationEnabled') is False, 'Production auth flags are incorrect')
        env = db.app_env(database)
        env['FOLIO_INITIAL_ADMIN_PASSWORD'] = secret = uuid4().hex
        init = [sys.executable, str(ADMIN), '--jar', str(jar), 'init-admin', '--confirm-database',
                database, '--login-name', 'first_ops', '--display-name', 'Office']
        db.call(init, env=env, timeout=180)
        status, payload = api(base, 'POST', '/api/auth/login', body={'loginName': 'first_ops', 'password': secret})
        require(status == 200 and api(base, 'GET', '/api/me', token=payload['token'])[1]['role'] == 'ADMIN',
                'Initial office account unavailable')
        require(db.call(init, env=env, timeout=180, check=False).returncode != 0, 'Repeated bootstrap must fail')
    print('PASS: empty database -> V1 through V15, no demo seeds, counters, indexes, production probes', flush=True)


def verify_schedule_backfill(db, database, jar):
    with test_server('--spring.profiles.active=prod', '--spring.flyway.target=12',
                     env=db.app_env(database), jar=jar):
        history = db.sql(database, 'SELECT version FROM flyway_schema_history '
                         'WHERE success=1 ORDER BY installed_rank').stdout.splitlines()
        require(history == [str(i) for i in range(1, 13)], 'Expected a fresh V12 database')

    entries = []
    session = 'b' * 32
    application = 'a' * 32
    hundred = [f'{i:032x}' for i in range(100)]

    def log(actor='ADMIN · office', action='直接排课', app='-', kind='CLASS', ids=session, request_id=None):
        event = f'ae{len(entries):030x}'
        details = f'请求号={request_id or event} | 申请号={app} | 类型={kind} | 课次={ids}'
        # Hex literals preserve quotes, backslashes and control characters across the CLI.
        values = ','.join(f"CONVERT(0x{s.encode().hex()} USING utf8mb4)" for s in (event, actor, action, details))
        entries.append(f"({values},NOW(6))")
        return event

    direct = log(actor='ADMIN · ' + '师' * 32)
    exam = log(actor='TEACHER · teacher', kind='EXAM', ids=','.join(hundred))
    approved = log(action='批准补课', app=application, ids=session + ',' + application)
    expected = [f'{direct}\tS\t{session}', f'{approved}\tA\t{application}', f'{approved}\tS\t{session}',
                f'{approved}\tS\t{application}', *(f'{exam}\tS\t{sid}' for sid in hundred)]
    for actor in ('STUDENT · student', 'admin · ops', 'ADMIN · ', 'ADMIN · ' + '师' * 33, 'ADMIN · ops\n'):
        log(actor=actor)
    log(action='直接排课 ')
    log(app=application)
    log(action='批准补课')
    log(action='批准补课', app=application, actor='TEACHER · teacher')
    log(action='批准补课', app=application, kind='EXAM')
    log(action='批准补课', app=application.upper())
    log(request_id='f' * 32)
    log(request_id=f'AE{len(entries):030x}')
    log(kind='class')
    log(kind='OTHER')
    for ids in ('', session.upper(), session + '\n', session + ' ', session + ',', session + ',"]\\',
                ','.join([*hundred, session]), ','.join([*hundred[:-1], hundred[0]])):
        log(action='批准补课', app=application, ids=ids)

    db.sql(database, 'INSERT INTO campus_log(event_id,actor,action_name,details,created_at) VALUES '
           + ','.join(entries))
    snapshot = 'SELECT event_id,HEX(actor),HEX(action_name),HEX(details),created_at FROM campus_log ORDER BY event_id'
    before = db.sql(database, snapshot).stdout
    db.admin(jar, database, 'migrate', '--confirm-database', database)
    check_schema(db, database)
    require(db.sql(database, snapshot).stdout == before, 'V13 changed existing logs')
    actual = db.sql(database, 'SELECT event_id,ref_kind,ref_id FROM schedule_log_ref').stdout.splitlines()
    require(sorted(actual) == sorted(expected), 'V13 accepted an invalid batch or missed a valid reference')
    for kind in ('s', 'a', 'X'):
        result = db.sql(database, f"INSERT INTO schedule_log_ref VALUES ('{direct}','{kind}','{application}')",
                        check=False)
        require(result.returncode != 0 and '3819' in result.stderr, 'Expected a ref_kind CHECK violation')
    db.sql(database, f"DELETE FROM campus_log WHERE event_id='{approved}'")
    actual = db.sql(database, 'SELECT event_id,ref_kind,ref_id FROM schedule_log_ref').stdout.splitlines()
    require(sorted(actual) == sorted(row for row in expected if not row.startswith(approved)),
            'Deleting a log must cascade to exactly its own references')
    print('PASS: V12 -> V13 schedule references, 100 sessions, invalid batches, original logs and cascade', flush=True)


def verify_approval_day_upgrade(db, database, jar):
    """Exercise V14 and V15 on a populated V13 schema, including malformed historical slot text."""
    from check_docs import approval_day_expression

    def sql(query):
        return db.sql(database, query).stdout.strip()

    with test_server('--spring.profiles.active=prod', '--spring.flyway.target=13',
                     env=db.app_env(database), jar=jar):
        history = sql('SELECT version,type,success FROM flyway_schema_history ORDER BY installed_rank')
        require(history.splitlines() == [f'{v}\tSQL\t1' for v in range(1, 14)], 'Expected a fresh V13 database')
        require(sql(APPROVAL_INDEX_SQL) == '0', 'Approval day index must first appear in V14')

    single = json.dumps(dict(courseId="crs", roomId="rm", date="2037-09-14", start="09:00", end="10:30"))
    weekly = json.dumps(dict(firstDate="2037-09-07", roomId="rm", duration=90, weeklyStarts=[540, 615]))
    slots = {
        'direct': single,
        'escaped': single.replace('2037', r'\u0032037'),
        'weekly': weekly,
        'other': single.replace('09-14', '09-15'),
        'invalid': '{"date":',
        'deep': '[' * 110 + ']' * 110,
        'unknown': single.replace('09-14', '09-14T00:00:00'),
        'empty': None,
    }
    sql("INSERT INTO campus_term(term_id,title,starts_on,ends_on) VALUES ('fall','Fall','2037-09-01','2037-12-31')")
    values = []
    for rid, raw in slots.items():
        slot = 'NULL' if raw is None else f'CONVERT(0x{raw.encode().hex()} USING utf8mb4)'
        values.append(f"('{rid}','EXTRA','t','TEACHER','Teacher','fall','crs','t',{slot},"
                      "'Legacy','verification','APPROVED',1,NOW())")
    sql('INSERT INTO academic_request(request_id,kind,actor_id,actor_role,actor_name,term_id,course_id,'
        'teacher_id,proposed_slot,summary,reason,status,version,submitted_at) VALUES ' + ','.join(values))
    columns = sql("SELECT GROUP_CONCAT(column_name ORDER BY ordinal_position) FROM information_schema.columns "
                  "WHERE table_schema=DATABASE() AND table_name='academic_request'")
    snapshot = f'SELECT {columns} FROM academic_request ORDER BY request_id'
    before = sql(snapshot)
    require(len(before.splitlines()) == len(slots), 'Incomplete V13 approval sample')
    db.admin(jar, database, 'migrate', '--confirm-database', database)
    check_schema(db, database)
    require(sql(snapshot) == before, 'V14 or V15 changed historical requests')
    require(sql('SELECT COUNT(*) FROM academic_request WHERE submitted_name IS NOT NULL '
                'OR submitted_code IS NOT NULL') == '0', 'Legacy titles must not be inferred during migration')

    key = approval_day_expression((MIGRATIONS / 'V14__approval_day_index.sql').read_text('utf-8-sig'))
    # Force the tiny fixture to use this index. The access type distinguishes a lookup from a full index scan.
    query = f'SELECT request_id FROM academic_request FORCE INDEX (idx_approval_day) WHERE {key}'
    lookup = query + " IN ('D2037-09-14','W2037-09-07')"
    plan = sql('EXPLAIN FORMAT=TRADITIONAL ' + lookup).split('\t')
    require(len(plan) >= 7 and plan[4] == 'range' and plan[6] == 'idx_approval_day',
            'Approval day predicate did not use indexed ranges')
    require(sorted(sql(lookup).splitlines()) == ['direct', 'escaped', 'weekly'],
            'V14 did not index the existing single and weekly dates')
    require(sorted(sql(query + " = '?'").splitlines()) == ['deep', 'empty', 'invalid', 'unknown'],
            'Unknown historical formats must stay eligible for Java validation')
    moved = sql("START TRANSACTION; UPDATE academic_request SET proposed_slot="
                "REPLACE(proposed_slot,'09-14','09-15') WHERE request_id='direct'; " + lookup + '; ROLLBACK;')
    require(sorted(moved.splitlines()) == ['escaped', 'weekly'] and sql(snapshot) == before
            and sorted(sql(lookup).splitlines()) == ['direct', 'escaped', 'weekly'],
            'Approval day index did not follow a transactional edit and rollback')
    print('PASS: V13 -> V15, 8 historical requests unchanged, date ranges, fallback and rollback', flush=True)


def verify_environment_isolation():
    # Synthetic values only; address is stubbed and no process/network is started.
    from unittest.mock import patch
    inherited = {
        'KEEP_TEST_MARKER': 'preserved',
        'SPRING_DATASOURCE_URL': 'jdbc:mysql://external.invalid/forbidden',
        'SPRING_DATASOURCE_USERNAME': 'external_user',
        'SPRING_DATASOURCE_PASSWORD': 'synthetic-secret',
        'SPRING_FLYWAY_URL': 'jdbc:mysql://external.invalid/forbidden',
        'SPRING_FLYWAY_USER': 'external_migrator',
        'SPRING_FLYWAY_PASSWORD': 'synthetic-secret',
        'SPRING_APPLICATION_JSON': '{"spring":{"flyway":{"url":"jdbc:mysql://external.invalid/forbidden"}}}',
        'SPRING_CONFIG_LOCATION': 'file:/synthetic/external.yml',
        'SPRING_CONFIG_ADDITIONAL_LOCATION': 'file:/synthetic/additional.yml',
        'SPRING_CONFIG_IMPORT': 'file:/synthetic/import.yml',
        'SPRING_CONFIG_NAME': 'external',
        'SPRING_PROFILES_ACTIVE': 'prod,external',
        'spring_flyway_url': 'jdbc:mysql://external.invalid/lowercase',
        'APP_AUTH_DEMO_MODE': 'unsafe',
        'APP_AUTH_SELF_REGISTRATION_ENABLED': 'unsafe',
        'APP_AUTH_SESSION_TIMEOUT_MINUTES': 'unsafe',
        'app_auth_min_password_length': 'unsafe',
        'APP_CORS_ALLOWED_ORIGIN_PATTERNS': 'unsafe',
        'MAVEN_OPTS': '-Dspring.flyway.url=jdbc:mysql://external.invalid/maven',
        'MAVEN_ARGS': '-Dspring.config.location=file:/synthetic/maven.yml',
        'JAVA_TOOL_OPTIONS': '-Dspring.flyway.url=jdbc:mysql://external.invalid/tool',
        '_JAVA_OPTIONS': '-Dspring.config.location=file:/synthetic/override.yml',
        'JDK_JAVA_OPTIONS': '-Dspring.flyway.user=external_migrator',
        'java_tool_options': '-Dspring.profiles.active=external',
    }
    spring_keys = {'SPRING_PROFILES_ACTIVE', 'SPRING_DATASOURCE_URL', 'SPRING_DATASOURCE_USERNAME',
                   'SPRING_DATASOURCE_PASSWORD', 'SPRING_DATASOURCE_DRIVER_CLASS_NAME',
                   'SPRING_FLYWAY_ENABLED', 'SPRING_FLYWAY_BASELINE_ON_MIGRATE', 'SPRING_SQL_INIT_MODE'}
    auth_keys = {'APP_AUTH_DEMO_MODE', 'APP_AUTH_SELF_REGISTRATION_ENABLED'}
    java_options = {'JAVA_TOOL_OPTIONS', '_JAVA_OPTIONS', 'JDK_JAVA_OPTIONS', 'MAVEN_OPTS', 'MAVEN_ARGS'}
    with patch.dict(os.environ, inherited, clear=True), \
            patch.object(Sandbox, 'address', return_value='127.0.0.1:43210'):
        db = Sandbox('synthetic-not-started', False)
        for demo in (False, True):
            env = db.app_env('sms_verify_synthetic', demo=demo)
            require({key for key in env if key.upper().startswith('SPRING_')} == spring_keys,
                    'Inherited Spring configuration escaped the test environment boundary')
            require({key for key in env if key.upper().startswith('APP_')} == auth_keys,
                    'Inherited authentication configuration escaped the test environment boundary')
            require(not any(key.upper() in java_options for key in env),
                    'Inherited JVM options escaped the test environment boundary')
            require(env['KEEP_TEST_MARKER'] == 'preserved'
                    and env['SPRING_DATASOURCE_URL'].startswith('jdbc:mysql://127.0.0.1:43210/sms_verify_synthetic?')
                    and env['SPRING_DATASOURCE_USERNAME'] == 'sms_test'
                    and env['SPRING_DATASOURCE_PASSWORD'] == db.password
                    and env['SPRING_PROFILES_ACTIVE'] == ('mysql' if demo else 'prod')
                    and env['SPRING_FLYWAY_ENABLED'] == ('false' if demo else 'true')
                    and env['APP_AUTH_DEMO_MODE'] == str(demo).lower()
                    and env['APP_AUTH_SELF_REGISTRATION_ENABLED'] == str(demo).lower(),
                    'Explicit isolated datasource/profile/auth settings were not applied')
    print('PASS: synthetic environment isolation; external Spring/JVM/auth settings never inherited', flush=True)


def verify_password_rollback(db, jar, database):
    # The valid teacher sorts before this record, so execute must roll back a
    # conversion and session deletion already performed earlier in the batch.
    db.sql(database, """
INSERT INTO teacher VALUES ('t_zz_invalid','invalid_phc','Invalid PHC',
 '$argon2id$v=19$m=19456,t=2,p=1$A$A','verification',NOW());
INSERT INTO auth_session VALUES
 ('rollback_teacher',REPEAT('a',64),'t_verify','TEACHER',1,1,4102444800000,4102444800000),
 ('rollback_student',REPEAT('b',64),'stu_v0','STUDENT',1,1,4102444800000,4102444800000);
""")
    snapshot_sql = """
SELECT teacher_id,HEX(password) FROM teacher ORDER BY teacher_id;
SELECT student_id,HEX(password) FROM student ORDER BY student_id;
SELECT * FROM auth_session ORDER BY session_id;
"""
    before = db.sql(database, snapshot_sql).stdout
    failures = []
    try:
        for label, options in (('dry-run', ['--dry-run']),
                               ('execute', ['--execute', '--confirm-database', database])):
            result = db.call([sys.executable, str(ADMIN), '--jar', str(jar), 'passwords', *options],
                             env=db.app_env(database), timeout=180, check=False)
            counters = re.search(r'invalid=1 committed=0 sessionsRevoked=0(?:\s|$)', result.stdout)
            unchanged = db.sql(database, snapshot_sql).stdout == before
            if result.returncode == 0 or not counters or not unchanged:
                failures.append(f'{label}: exit={result.returncode}, invalid_report={bool(counters)}, unchanged={unchanged}')
        require(not failures, 'Malformed PHC must fail preview/execute and preserve every credential/session: '
                + '; '.join(failures))
    finally:
        db.sql(database, "DELETE FROM teacher WHERE teacher_id='t_zz_invalid';")
    print('PASS: malformed PHC rejects preview/execute; all credentials and sessions unchanged', flush=True)


def verify_legacy(db, jar):
    database = db.create_database('legacy')
    db.sql(database, (MIGRATIONS / 'V1__original_schema.sql').read_text(encoding='utf-8'))
    # Install the historical optional indexes to prove V2 tolerates their presence.
    db.sql(database, (BACKEND / 'sql/03-indexes-mysql.sql').read_text(encoding='utf-8'))
    password = 'legacy-' + secrets.token_urlsafe(24)
    fixture = f"""
INSERT INTO teacher VALUES ('t_verify','verify_teacher','迁移教师','{password}','验证',NOW());
INSERT INTO school_class VALUES ('cls_01','迁移验证班',NOW());
INSERT INTO student VALUES ('stu_v0','V0','零分','cls_01','verify_student','{password}',NOW()),
 ('stu_vn','VN','未录入','cls_01',NULL,NULL,NOW());
INSERT INTO course (course_id,code,name,owner_teacher_id,created_at) VALUES ('crs_01','VERIFY','迁移课程','t_verify',NOW());
INSERT INTO course_group VALUES ('grp_01a','crs_01','cls_01','迁移验证班',NOW());
INSERT INTO scoresheet VALUES ('sh_01a','crs_01','grp_01a','DRAFT',7,NULL,NULL);
INSERT INTO course_member VALUES ('crs_01','stu_v0','grp_01a','cls_01','迁移验证班',NOW()),
 ('crs_01','stu_vn','grp_01a','cls_01','迁移验证班',NOW());
INSERT INTO score VALUES ('sh_01a','stu_v0',0,NOW()),('sh_01a','stu_vn',NULL,NOW());
INSERT INTO grade_feedback VALUES ('sh_01a','stu_v0','保留原评语',3);
INSERT INTO id_seq VALUES ('course',900);
"""
    # SQL is passed on stdin, never in process arguments or logs.
    db.sql(database, fixture)
    refused = False
    try:
        with test_server('--spring.profiles.active=prod', env=db.app_env(database), jar=jar):
            pass
    except RuntimeError as failure:
        refused = bool(re.search(r'non-empty|schema history', str(failure), re.I))
    require(refused, 'Unbaselined legacy database must fail for the nonempty-schema reason')
    db.admin(jar, database, 'baseline', '--confirm-database', database)
    with test_server('--spring.profiles.active=prod', env=db.app_env(database), jar=jar) as base:
        check_schema(db, database)
        require(db.sql(database, "SELECT (SELECT version FROM scoresheet WHERE scoresheet_id='sh_01a'), (SELECT COUNT(*) FROM score WHERE score IS NULL), (SELECT COUNT(*) FROM score WHERE score=0), (SELECT note FROM grade_feedback), (SELECT next_val FROM id_seq WHERE seq_name='course'), (SELECT COUNT(*) FROM id_seq);").stdout.strip()
                == '7\t1\t1\t保留原评语\t900\t4', 'Legacy grades, NULL/zero distinction, feedback or counter changed')
        require(api(base, 'POST', '/api/auth/login', body={'loginName': 'verify_teacher', 'password': password})[0] == 401,
                'Production accepted a plaintext credential')
    verify_password_rollback(db, jar, database)
    before = db.sql(database, 'SELECT COUNT(*) FROM teacher WHERE password NOT LIKE \'$argon2id$%\';').stdout.strip()
    preview = db.admin(jar, database, 'passwords', '--dry-run')
    require('convertible=2' in preview and 'committed=0' in preview, 'Password dry-run did not preview both accounts')
    require(db.sql(database, 'SELECT COUNT(*) FROM teacher WHERE password NOT LIKE \'$argon2id$%\';').stdout.strip() == before,
            'Dry-run changed stored credentials')
    result = db.admin(jar, database, 'passwords', '--execute', '--confirm-database', database)
    require('committed=2' in result, 'Password migration did not commit exactly both legacy accounts')
    require('sessionsRevoked=2' in result and db.sql(database, 'SELECT COUNT(*) FROM auth_session;').stdout.strip() == '0',
            'Successful conversion did not revoke both preserved fixture sessions')
    require('convertible=0' in db.admin(jar, database, 'passwords'), 'Password migration is not idempotent')

    def login(base, supplied=password):
        status, payload = api(base, 'POST', '/api/auth/login', body={'loginName': 'verify_teacher', 'password': supplied})
        require(status == 200 and isinstance(payload.get('token'), str), 'Migrated account cannot log in')
        return payload['token']

    with test_server('--spring.profiles.active=prod', env=db.app_env(database), jar=jar) as base:
        token = login(base)
        status, courses = api(base, 'GET', '/api/teacher/courses', token=token)
        require(status == 200 and courses['items'][0].get('coverKey') is None
                and courses['items'][0]['coverRevision'] == 0, 'V4 failed to preserve original artwork')
        change = {'coverKey': 'v1.tea.music', 'coverRevision': 0}
        route = '/api/teacher/courses/crs_01/cover'
        require(api(base, 'PUT', route, token=token, body=change)[0] == 200, 'Cover update failed')
        require(api(base, 'PUT', route, token=token, body=change)[0] == 409, 'Stale cover update succeeded')
        status, sessions = api(base, 'GET', '/api/auth/sessions', token=token)
        require(status == 200 and any(item.get('current') for item in sessions['items']), 'Session metadata is missing')
        stored = db.sql(database, "SELECT COUNT(*) FROM auth_session WHERE CHAR_LENGTH(token_hash)=64 AND token_hash REGEXP '^[0-9a-f]{64}$';").stdout.strip()
        require(stored == '1', 'Bearer token was not stored as a digest')
    # Restart only our container, with no running application and no shared service.
    db.call(['docker', 'restart', db.cid], timeout=120)
    db.wait()
    with test_server('--spring.profiles.active=prod', env=db.app_env(database), jar=jar) as base:
        require(api(base, 'GET', '/api/me', token=token)[0] == 200, 'Session did not survive DB and JVM restart')
        status, courses = api(base, 'GET', '/api/teacher/courses', token=token)
        require(status == 200 and courses['items'][0]['coverKey'] == 'v1.tea.music'
                and courses['items'][0]['coverRevision'] == 1, 'Saved artwork did not survive restart')
        require(api(base, 'POST', '/api/auth/logout', token=token)[0] == 200, 'Logout failed')
    with test_server('--spring.profiles.active=prod', env=db.app_env(database), jar=jar) as base:
        require(api(base, 'GET', '/api/me', token=token)[0] == 401, 'Revoked session survived restart')
        for column in ('expires_at', 'absolute_expires_at'):
            expired = login(base)
            db.sql(database, f"UPDATE auth_session SET {column}=1 WHERE user_id='t_verify';")
            require(api(base, 'GET', '/api/me', token=expired)[0] == 401, 'Expired session was accepted: ' + column)
        first, second = login(base), login(base)
        new_password = secrets.token_urlsafe(30)
        require(api(base, 'PUT', '/api/auth/password', token=first,
                    body={'currentPassword': password, 'newPassword': new_password})[0] == 200, 'Password change failed')
        for old in (first, second):
            require(api(base, 'GET', '/api/me', token=old)[0] == 401, 'Password change did not revoke all sessions')
        login(base, new_password)
    print('PASS: old schema refuses auto-baseline -> explicit baseline 1 -> V2 through V15; plaintext rejection, offline conversion, restart, revocation, expiry, password change', flush=True)


def stage_failure_message(name: str, output: str, db: Sandbox | None, reason: str) -> str:
    """Redact before truncation so the tail cannot expose partial credentials."""
    secrets_to_hide = (db.root_password, db.password) if db else ()
    for secret in sorted(secrets_to_hide, key=len, reverse=True):
        if secret:
            output = output.replace(secret, '[redacted]')
    output = re.sub(r'(?i)(\bBearer\s+)[A-Za-z0-9._~+/-]+=*', r'\1[redacted]', output)
    output = re.sub(
        r'''(?i)(\b(?:sms\.token|(?:access|refresh|auth)[_-]?token|token)\b["']?\s*[:=]\s*["']?)([^"'\s,;}\]]+)''',
        r'\1[redacted]', output)
    # TokenStore issues 43-character base64url tokens; pytest may print them unlabelled.
    output = re.sub(r'(?<![A-Za-z0-9_-])[A-Za-z0-9_-]{43}(?![A-Za-z0-9_-])',
                    '[redacted]', output)
    return f'{name} did not fully execute ({reason})\n' + output[-3000:]


def verify_enrollment_isolation(db, database, base, students, owner):
    """Hold course A from a separate connection until course B has committed."""
    db.sql(database, """
        INSERT INTO course(course_id,code,name,owner_teacher_id,created_at)
        VALUES ('lane_a','LANE-A','独立甲','t_01',CURRENT_TIMESTAMP),
               ('lane_b','LANE-B','独立乙','t_01',CURRENT_TIMESTAMP);
        INSERT INTO campus_offering(course_id,term_id,subject_code,credits,capacity) VALUES ('lane_a','concurrent_term','LANE-A',2,8),
                                           ('lane_b','concurrent_term','LANE-B',2,8);
    """)

    def enroll(course, token):
        return api(base, 'POST', '/api/schedule/enroll/' + course, token=token, body={})

    def wait_for_lock(condition):
        limit = time.monotonic() + 5
        while time.monotonic() < limit:
            if db.sql(database, f"""
                    SELECT COUNT(*) FROM performance_schema.data_locks
                    WHERE OBJECT_SCHEMA=DATABASE() AND INDEX_NAME='PRIMARY' AND {condition}
                    """).stdout.strip() != '0':
                return
            time.sleep(0.05)
        raise RuntimeError('Could not observe expected course row lock: ' + condition)

    with ThreadPoolExecutor(max_workers=2) as pool, subprocess.Popen(
            ['docker', 'exec', '-i', '-e', 'MYSQL_PWD', db.cid, 'mysql', '-uroot', '-NB', database],
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, env=db.docker_env) as holder:
        try:
            holder.stdin.write(b"START TRANSACTION; SELECT course_id FROM course WHERE course_id='lane_a' FOR UPDATE;\n")
            holder.stdin.flush()
            course_lock = "OBJECT_NAME='course' AND LOCK_DATA LIKE '%lane_a%'"
            wait_for_lock(course_lock + " AND LOCK_STATUS='GRANTED'")
            blocked = pool.submit(enroll, 'lane_a', students[0])
            wait_for_lock(course_lock + " AND LOCK_STATUS='WAITING'")
            independent = pool.submit(enroll, 'lane_b', students[1])
            try:
                status, body = independent.result(timeout=5)
            except FutureTimeout:
                raise RuntimeError('Independent enrollment blocked behind another course') from None
            require(status == 200 and body['status'] == 'ENROLLED' and not blocked.done(),
                    'Independent enrollment did not commit while first course was locked')
            writer = pool.submit(api, base, 'POST', '/api/schedule/rooms', token=owner,
                                 body={'name': '隔离校验教室', 'capacity': 8})
            wait_for_lock("OBJECT_NAME='campus_mutex' AND LOCK_STATUS='WAITING' AND LOCK_MODE LIKE 'X%'")
            require(not writer.done(), 'Campus writer bypassed an in-flight enrollment')
        finally:
            # End the private client session. Disconnect rolls back the holding transaction.
            holder.stdin.close()
            holder.wait(timeout=10)
        status, body = blocked.result(timeout=5)
        require(status == 200 and body['status'] == 'ENROLLED', 'Blocked applicant did not resume')
        require(writer.result(timeout=5)[0] == 200, 'Campus writer did not resume')
    print('PASS: same-class student enrolled in B while A was demonstrably blocked; A resumed', flush=True)
    print('PASS: exclusive scheduling writer waited for the admission and resumed', flush=True)

    db.sql(database, """
        INSERT INTO campus_room VALUES ('lane_r1','独立一',8),('lane_r2','独立二',8);
        INSERT INTO campus_session(session_id,course_id,room_id,kind,session_date,starts_at,ends_at)
        VALUES ('lane_s1','lane_a','lane_r1','CLASS','2030-05-07','09:00','11:00'),
               ('lane_s2','lane_b','lane_r2','EXAM','2030-05-07','10:00','12:00');
    """)
    start = Barrier(2, timeout=10)

    def compete(course):
        start.wait()
        return enroll(course, students[2])

    with ThreadPoolExecutor(max_workers=2) as pool:
        answers = list(pool.map(compete, ('lane_a', 'lane_b')))
    require(sorted((code, data.get('status') or data.get('error')) for code, data in answers)
            == [(200, 'ENROLLED'), (409, 'ENROLLMENT_BLOCKED')], 'Conflicting courses both accepted or failed')
    require(db.sql(database, """
        SELECT COUNT(*) FROM course_member WHERE course_id IN ('lane_a','lane_b') AND student_id='stu_0103';
        SELECT COUNT(*) FROM campus_waitlist WHERE course_id IN ('lane_a','lane_b');
    """).stdout.splitlines() == ['1', '0'], 'Cross-course race left an inconsistent roster or queue')
    print('PASS: one student racing overlapping class and exam received exactly one seat', flush=True)

    # Simulate unfilled seats on two courses with the same two students in opposite FIFO order.
    db.sql(database, """
        INSERT INTO course(course_id,code,name,owner_teacher_id,created_at)
        VALUES ('lane_c','LANE-C','递补甲','t_01',CURRENT_TIMESTAMP),
               ('lane_d','LANE-D','递补乙','t_01',CURRENT_TIMESTAMP);
        INSERT INTO campus_offering(course_id,term_id,subject_code,credits,capacity) VALUES ('lane_c','concurrent_term','LANE-C',2,1),
                                           ('lane_d','concurrent_term','LANE-D',2,1);
        INSERT INTO campus_waitlist(course_id,student_id,queued_at) VALUES
          ('lane_c','stu_0102',CURRENT_TIMESTAMP),('lane_c','stu_0101',CURRENT_TIMESTAMP),
          ('lane_d','stu_0101',CURRENT_TIMESTAMP),('lane_d','stu_0102',CURRENT_TIMESTAMP);
    """)
    retry = Barrier(2, timeout=10)

    def reapply(course, student):
        retry.wait()
        return enroll(course, student)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(reapply, ('lane_c', 'lane_d'), students[:2]))
    require(all(code == 200 and body['status'] == 'WAITING' for code, body in results),
            'Concurrent queue processing failed or let a reapplicant jump the queue')
    require(db.sql(database, """
        SELECT student_id FROM course_member WHERE course_id IN ('lane_c','lane_d') ORDER BY course_id;
        SELECT student_id FROM campus_waitlist WHERE course_id IN ('lane_c','lane_d') ORDER BY course_id;
    """).stdout.splitlines() == ['stu_0102', 'stu_0101', 'stu_0101', 'stu_0102'],
            'Opposite queues did not promote in ticket order')
    print('PASS: opposite student queues preserved FIFO on both courses', flush=True)


def verify_campus_races(db, database, base, admin, owner):
    """Use real MySQL transactions on a private schema. No shared accounts or URLs."""
    def login(user):
        code, result = api(base, 'POST', '/api/auth/login', body={'loginName': user, 'password': '123456'})
        require(code == 200, 'Campus race fixture login failed')
        return result['token']

    def race(tokens, route, body):
        start = Barrier(len(tokens), timeout=10)

        def submit(token):
            start.wait()
            return api(base, 'POST', route, token=token, body=body)

        with ThreadPoolExecutor(max_workers=len(tokens)) as pool:
            return list(pool.map(submit, tokens))

    db.sql(database, """
        INSERT INTO campus_admin(admin_id,login_name,name,password)
        SELECT 'adm_race','campus_verifier','复核人二',password FROM campus_admin WHERE admin_id='adm_01';
        INSERT INTO campus_term VALUES ('concurrent_term','并发选课','2020-01-01','2099-12-31');
    """)
    other = login('campus_verifier')
    code, proposal = api(base, 'POST', '/api/results/changes', token=owner,
                         body={'sheetId': 'sh_03a', 'studentId': 'stu_0101', 'version': 5,
                               'kind': 'RETAKE', 'score': 66, 'reason': '重修通过'})
    require(code == 200, 'Cannot propose a grade change')
    decision_path = '/api/results/changes/' + proposal['id']
    code, preview = api(base, 'GET', decision_path + '/impact', token=admin)
    require(code == 200 and preview['version'] == 5, 'Missing approval preview')
    decisions = race([admin, other], decision_path + '/decision',
                     {'approve': True, 'decision': '复核通过', 'preview': preview})
    require(sorted(status for status, _ in decisions) == [200, 409], 'Competing reviewers both committed or failed')
    proof = db.sql(database, """
        SELECT version FROM scoresheet WHERE scoresheet_id='sh_03a';
        SELECT COUNT(*) FROM grade_audit_event a JOIN result_change c ON a.request_id=c.change_id;
        SELECT COUNT(*) FROM campus_notice n JOIN result_change c ON n.event_key=CONCAT('approved:',c.change_id);
    """).stdout.splitlines()
    require(proof == ['6', '1', '1'], 'Expected one increment, one audit event and one student notice')

    students = [login(f's202601010{i}') for i in range(1, 5)]
    verify_enrollment_isolation(db, database, base, students, owner)
    for index in range(10):
        key = f'race{index}'
        db.sql(database, f"""
            INSERT INTO course (course_id,code,name,owner_teacher_id,created_at) VALUES ('{key}','{key}','并发选课','t_01',CURRENT_TIMESTAMP);
            INSERT INTO campus_offering(course_id,term_id,subject_code,credits,capacity) VALUES ('{key}','concurrent_term','{key}',2,1);
        """)
        route = '/api/schedule/enroll/' + key
        answers = race(students, route, {})
        require(all(status == 200 for status, _ in answers), 'Enrollment request failed')
        states = [item['status'] for _, item in answers]
        require(sorted(states) == ['ENROLLED', 'WAITING', 'WAITING', 'WAITING'], 'Last place was oversubscribed')
        queue = db.sql(database, f"SELECT student_id FROM campus_waitlist WHERE course_id='{key}' ORDER BY ticket;").stdout.splitlines()
        require(len(queue) == 3, 'Missing waiting list entries')
        status, _ = api(base, 'DELETE', route, token=students[states.index('ENROLLED')])
        require(status == 200, 'Cannot release the last place')
        members = db.sql(database, f"SELECT student_id FROM course_member WHERE course_id='{key}';").stdout.splitlines()
        require(members == [queue[0]], 'Waiting list promotion was out of order')
    print('PASS: MySQL double approval + 10 races of four students for one seat with FIFO promotion', flush=True)


def verify_campus(db, jar):
    database = db.create_database('campus')
    for file in ('01-schema.sql', '02-data.sql', '03-indexes-mysql.sql', '01-schema.sql'):
        db.sql(database, (BACKEND / 'sql' / file).read_text(encoding='utf-8'))
    with test_server('--spring.profiles.active=mysql', env=db.app_env(database, demo=True), jar=jar) as base:
        def call(token, path, body=None, expected=200):
            status, result = api(base, 'GET' if body is None else 'POST', '/api/' + path, token=token, body=body)
            require(status == expected, f'{path} returned {status}, expected {expected}')
            return result

        admin, owner, next_owner, learner = [
            call(None, 'auth/login', {'loginName': user, 'password': '123456'})['token']
            for user in ('admin01', 'teacher01', 'teacher02', 's2026010101')]
        require(len(call(admin, 'campus/overview')['staff']) >= 2, 'Missing staff')
        call(learner, 'campus/directory', expected=403)
        call(admin, 'campus/directory?q=2026010101')
        term = call(admin, 'campus/terms', {'title': '春季学期', 'start': '2027-02-01', 'end': '2027-06-30'})
        opening = {'teacherId': 't_01', 'termId': term['termId'], 'code': 'DB-201',
                   'name': '数据库应用', 'capacity': 45, 'credits': 3}
        course_id = call(admin, 'campus/offerings', opening)['courseId']
        call(admin, 'campus/offerings', opening, 409)
        # MySQL accepts this legacy spelling through the case-insensitive foreign key.
        changed = db.sql(database, """
            UPDATE campus_offering SET term_id=UPPER(term_id)
            WHERE subject_code='DB-201' AND term_id=(SELECT term_id FROM campus_term WHERE title='春季学期');
            SELECT ROW_COUNT();
        """)
        require(changed.stdout.strip() == '1', 'Expected one mixed-case offering for the catalog check')
        catalog = call(learner, 'schedule/enroll?courseId=' + course_id)
        require(len(catalog['courses']) == 1 and catalog['courses'][0]['termId'] == term['termId'],
                'Enrollment catalog did not return the canonical term ID')
        call(admin, 'campus/courses/crs_01/handoff', {'from': 't_01', 'to': 't_02'})
        call(owner, 'teacher/courses/crs_01/scoresheets/grp_01a', expected=403)
        notice = call(next_owner, 'campus/overview')['notices'][0]
        path = 'campus/notices/' + notice['notice_id'] + '/read'
        call(owner, path, {}, 404)
        call(next_owner, path, {})
        for preview in (True, False):
            call(owner, 'teacher/courses/crs_03/members:bulk', {'classId': 'cls_01', 'dryRun': preview}, 409)
        call(learner, 'schedule')
        call(learner, 'schedule/enroll')
        question = {'sheetId': 'sh_03a', 'version': 5, 'question': '请核对实验成绩'}
        review = call(learner, 'results/reviews', question)
        call(learner, 'results/reviews', question, 409)
        call(owner, 'results/reviews/' + review['id'] + '/reply', {'reply': '已核对原始记录'})
        require('已核对原始记录' in str(call(learner, 'results/records')), 'Reply missing')
        verify_campus_races(db, database, base, admin, owner)
        call(admin, 'classes')
        call(admin, 'student-accounts', {'name': '测试学生', 'sno': '0001888', 'classId': 'cls_01'}, 201)
        other = call(None, 'auth/login', {'loginName': 'admin01', 'password': '123456'})['token']
        call(admin, 'auth/sessions/revoke-others', {})
        call(other, 'me', expected=401)
        changed = secrets.token_urlsafe(30)
        require(api(base, 'PUT', '/api/auth/password', token=admin,
                    body={'currentPassword': '123456', 'newPassword': changed})[0] == 200,
                'Office password change failed')
        call(admin, 'me', expected=401)
        call(None, 'auth/login', {'loginName': 'admin01', 'password': changed})
    print('PASS: MySQL campus roles, terms, handoff, notices, roster locks, schedule and grade review', flush=True)


def verify_demo(db, jar, skip_e2e, workers=1):
    groups = [[(f'concurrency {target}', ['tools/concurrency_probe.py', '--target', target, '-n', '8'], '✔ 通过')
               for target in ('save', 'confirm', 'bulk', 'create')],
              [('smoke', ['tools/smoke_test.py'], r'通过 \d+ 项，失败 0 项')]]
    if not skip_e2e:
        groups.extend([(name, ['-m', 'pytest', '-q', 'tools/' + file], r'\d+ passed')]
                      for name, file in [('prototype', 'e2e_test.py'), ('gradebook', 'gradebook_e2e_test.py'),
                                         ('workspace', 'workspace_ui_test.py'), ('score-editor', 'score_editor_ui_test.py'), ('learning', 'learning_ui_test.py'), ('import-mapping', 'import_mapping_ui_test.py'),
                                         ('enterprise', 'enterprise_ui_test.py'), ('directory', 'directory_flow_test.py'),
                                         ('atmosphere', 'atmosphere_ui_test.py'),
                                         ('board-studio', 'board_studio_ui_test.py'),
                                         ('motion-clock', 'motion_scheduler_test.py')])
        groups.extend([[('interaction', ['-m', 'pytest', '-q', 'tools/interaction_ui_test.py'], r'\d+ passed')],
                       [('interaction-race', ['-m', 'pytest', '-q', 'tools/interaction_race_test.py'], r'\d+ passed')]])
    def verify_group(stages):
        database = db.create_database('demo')
        for filename in ('01-schema.sql', '02-data.sql', '03-indexes-mysql.sql', '01-schema.sql'):
            db.sql(database, (BACKEND / 'sql' / filename).read_text(encoding='utf-8'))
        require(set(db.sql(database, 'SHOW TABLES;').stdout.split()) == BUSINESS_TABLES, 'Unexpected demo table set')
        require(db.sql(database, APPROVAL_INDEX_SQL).stdout.strip() == '1', 'Missing demo approval day index')
        require(db.sql(database, "SELECT COUNT(*) FROM student; SELECT name FROM teacher WHERE teacher_id='t_01';").stdout.splitlines()
                == ['33', '李明'], 'Demo seed or Unicode encoding is incorrect')
        env = dict(db.app_env(database, demo=True), SMS_TEST_JAR=str(jar),
                   SPRING_WEB_RESOURCES_STATIC_LOCATIONS=DEMO_ASSETS)
        for name, arguments, expected in stages:
            try:
                if name == 'enterprise':
                    # This suite creates its own JVM; pass datasource/profile/JAR through its child environment.
                    result = run_pytest(*arguments[3:], env=env)
                else:
                    with test_server('--spring.profiles.active=mysql', env=env, jar=jar) as base:
                        client_env = {**env, 'SMS_BASE_URL': base, 'SMS_ISOLATED_BASE_URL': base,
                                      'SMS_DIRECTORY_LIVE_TESTS': '1'}
                        if arguments[:2] == ['-m', 'pytest']:
                            result = run_pytest(*arguments[3:], env=client_env)
                        else:
                            result = db.call([sys.executable, *arguments], env=client_env)
            except subprocess.TimeoutExpired as failure:
                parts = [part.decode('utf-8', 'replace') if isinstance(part, bytes) else part or ''
                         for part in (failure.stdout, failure.stderr)]
                raise RuntimeError(stage_failure_message(
                    name, '\n'.join(parts), db, f'timeout after {failure.timeout}s')) from None
            output = result.stdout + result.stderr
            match = re.search(expected, output)
            if result.returncode != 0 or not match or re.search(r'\d+ (?:skipped|deselected)', output):
                raise RuntimeError(stage_failure_message(
                    name, output, db, f'exit {result.returncode}'))
            print(f'PASS: {name}: {match[0]}', flush=True)

    # Parallel groups have independent schemas. Each individual group is sequential.
    if workers == 1:
        for group in groups:
            verify_group(group)
    else:
        with ThreadPoolExecutor(max_workers=workers) as executor:
            list(executor.map(verify_group, groups))


def verify_campus_ui(jar):
    # campus_test_server owns one disposable database container per pytest process.
    env = dict(test_environment(), SMS_TEST_JAR=str(jar), SMS_CAMPUS_DOCKER='1')
    for name in ('campus', 'schedule', 'results', 'academic', 'lessons'):
        result = run_pytest(f'tools/{name}_ui_test.py', env=env)
        output = result.stdout + result.stderr
        match = re.search(r'\b[1-9]\d* passed\b', output)
        if result.returncode or not match:
            raise RuntimeError(stage_failure_message(name, output, None, f'exit {result.returncode}'))
        print(f'PASS: {name}: {match[0]}', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jar', type=Path, default=JAR, help='prebuilt reviewed JAR; no Maven is run')
    parser.add_argument('--image', default=IMAGE, help='MySQL image reference (pin a reviewed digest for releases)')
    parser.add_argument('--keep', action='store_true', help='retain only this run\'s container')
    parser.add_argument('--workers', type=int, default=1, choices=range(1, 5),
                        help='maximum parallel isolated demo databases (default 1)')
    parser.add_argument('--skip-e2e', action='store_true', help='skip browser suites')
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument('--campus-ui-only', action='store_true',
                       help='only campus, schedule, results, academic and lessons browsers, each with its own MySQL container')
    scope.add_argument('--campus-only', action='store_true', help='only three-role workflows and campus races')
    scope.add_argument('--migrations-only', action='store_true', help='only prod migration/session/password scenarios')
    args = parser.parse_args()
    if args.campus_ui_only and (args.skip_e2e or args.keep or args.image != IMAGE or args.workers != 1):
        parser.error('--campus-ui-only runs serially with disposable default images; use with --jar only')
    verify_environment_isolation()
    jar = args.jar.resolve()
    check_jar(jar)
    if args.campus_ui_only:
        verify_campus_ui(jar)
        return 0
    with Sandbox(args.image, args.keep).open() as db:
        if args.campus_only:
            verify_campus(db, jar)
            return 0
        verify_empty(db, jar)
        verify_legacy(db, jar)
        verify_schedule_backfill(db, db.create_database('schedule'), jar)
        verify_approval_day_upgrade(db, db.create_database('approval'), jar)
        if not args.migrations_only:
            verify_campus(db, jar)
            verify_demo(db, jar, args.skip_e2e, args.workers)
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired, zipfile.BadZipFile) as failure:
        sys.exit(str(failure))
