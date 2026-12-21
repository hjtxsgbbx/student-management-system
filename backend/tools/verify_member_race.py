"""Check concurrent removal and draft writes only on private, disposable servers."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from urllib.parse import urlencode

from local_test_server import BACKEND, test_server
from verify_mysql import IMAGE, Sandbox, api, check_jar, require

COURSE = '/api/teacher/courses/crs_01'
SHEET = COURSE + '/scoresheets/grp_01a'
STUDENT = 'stu_0101'


def run_races(base, rounds):
    status, login = api(base, 'POST', '/api/auth/login',
                        body={'loginName': 'teacher01', 'password': '123456'})
    require(status == 200, 'Teaching login failed')
    token = login['token']

    def read_sheet():
        code, sheet = api(base, 'GET', SHEET + '?pageSize=50', token=token)
        require(code == 200, 'Cannot read scoresheet')
        scores = {r['studentId']: r['score'] for r in sheet['scores']}
        require(not sheet.get('rosterIssue') and
                len(scores) == len(sheet['scores']) == sheet['classTotal'] == sheet['total'],
                'Incomplete scoresheet or detached grade after a roster change')
        return sheet['version'], scores

    def save(version, score):
        return api(base, 'PUT', SHEET, token=token,
                   body={'version': version, 'scores': [{'studentId': STUDENT, 'score': score}]})

    def read_roster_version():
        code, roster = api(base, 'GET', COURSE + '/members', token=token)
        require(code == 200, 'Cannot read course members')
        versions = [m['rosterVersion'] for m in roster['members'] if m['studentId'] == STUDENT]
        require(len(versions) == 1 and versions[0] is not None, 'Missing or ambiguous roster version')
        return versions[0]

    def remove(roster_version):
        query = urlencode({'expectedRosterVersion': roster_version})
        return api(base, 'DELETE', COURSE + '/members/' + STUDENT + '?' + query, token=token)

    def simultaneous(barrier, action, *args):
        barrier.wait(timeout=10)
        return action(*args)

    outcomes = Counter()
    with ThreadPoolExecutor(max_workers=2) as pool:
        # Check each order explicitly before submitting synchronized requests.
        for index in range(-2, rounds):
            version, scores = read_sheet()
            require(STUDENT in scores and scores[STUDENT] is None, 'Incorrect initial draft state')
            # Re-adding a student creates a new seat. Take its snapshot before starting either writer.
            roster_version = read_roster_version()
            if index == -2:
                write, deletion = save(version, 88), remove(roster_version)
            elif index == -1:
                deletion, write = remove(roster_version), save(version, 88)
            else:
                barrier = Barrier(2)
                first = pool.submit(simultaneous, barrier, save, version, 88)
                second = pool.submit(simultaneous, barrier, remove, roster_version)
                write, deletion = first.result(), second.result()
            current, after = read_sheet()
            if write[0] == 200:
                require(after == {**scores, STUDENT: 88} and current == version + 1,
                        'Saved draft, class scores or sheet version changed unexpectedly')
                require(deletion[0] == 409 and deletion[1]['error'] == 'HAS_DRAFT_SCORE',
                        'Removal after save must be rejected with HAS_DRAFT_SCORE')
                require(save(current, None)[0] == 200, 'Cannot reset draft')
                winner = 'save'
            else:
                require(deletion[0] == 200 and current == version + 1
                        and write[0] == 409 and write[1]['error'] == 'STALE_VERSION'
                        and after == {k: v for k, v in scores.items() if k != STUDENT},
                        f'Unexpected race result: save={write[0]}, remove={deletion[0]}')
                code, _ = api(base, 'POST', COURSE + '/members', token=token, body={'studentId': STUDENT})
                require(code in (200, 201), 'Cannot restore student')
                stale = remove(roster_version)
                require(stale[0] == 409 and stale[1]['error'] == 'ROSTER_CHANGED',
                        'An obsolete seat must not remove the re-admitted student')
                require(read_sheet() == (current + 1, scores), 'Unexpected scores or version after re-admission')
                winner = 'remove'
            require(read_sheet()[1] == scores, 'Unexpected scores after restoring membership')
            if index >= 0:
                outcomes[winner] += 1
    return f'2 ordered cases, {rounds} races (save first {outcomes["save"]}, remove first {outcomes["remove"]})'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jar', type=Path, required=True)
    parser.add_argument('--mysql', action='store_true', help='Also run against a fresh Docker database')
    parser.add_argument('--rounds', type=int, default=20)
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error('rounds must be positive')
    jar = args.jar.resolve()
    check_jar(jar)
    with test_server(verification_fixture=True, jar=jar) as base:
        print('PASS H2:', run_races(base, args.rounds), flush=True)
    if args.mysql:
        with Sandbox(IMAGE, False).open() as db:
            database = db.create_database('race')
            for filename in ('01-schema.sql', '02-data.sql', '03-indexes-mysql.sql'):
                db.sql(database, (BACKEND / 'sql' / filename).read_text(encoding='utf-8'))
            with test_server('--spring.profiles.active=mysql', env=db.app_env(database, demo=True),
                             jar=jar) as base:
                print('PASS MySQL:', run_races(base, args.rounds), flush=True)


if __name__ == '__main__':
    main()
