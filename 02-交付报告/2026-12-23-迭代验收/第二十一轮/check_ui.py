"""Repeat the browser layer against one immutable package. Run from backend."""
import argparse
from importlib.metadata import version
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path("tools").resolve()))
from local_test_server import assert_runtime_fixture_free, test_server
from page_evidence import package_digest, write_evidence
from run_all_tests import REQUIRED_PYTEST_CASES, test_environment

# Number of concrete passing instances in the reviewed test sources.
SUITES = {
    'results_ui_test': 20, 'enterprise_ui_test': 31, 'score_editor_ui_test': 13,
    'academic_ui_test': 5, 'learning_ui_test': 47, 'schedule_ui_test': 25,
    'gradebook_e2e_test': 7, 'e2e_test': 11, 'workspace_ui_test': 28,
    'directory_ui_test': 31, 'directory_flow_test': 11, 'atmosphere_ui_test': 22,
    'board_studio_ui_test': 63, 'import_mapping_ui_test': 5, 'campus_ui_test': 10,
    'trial_ui_test': 14, 'assisted_recovery_ui_test': 1, 'course_batch_ui_test': 6,
    'office_ui_test': 4, 'lessons_ui_test': 3, 'motion_scheduler_test': 2,
    'interaction_ui_test': 33, 'interaction_race_test': 6,
}
OWN_SERVER = set(('enterprise_ui_test campus_ui_test schedule_ui_test trial_ui_test results_ui_test '
                  'assisted_recovery_ui_test course_batch_ui_test office_ui_test academic_ui_test lessons_ui_test').split())


def run_suite(name, jar, dest, digest):
    env = test_environment()
    env.pop('SMS_CAMPUS_DOCKER', None)
    env.update(SPRING_PROFILES_ACTIVE='h2', SMS_TEST_JAR=str(jar), PYTHONIOENCODING='utf-8')
    server = nullcontext() if name in OWN_SERVER else test_server(verification_fixture=True, jar=jar, env=env)
    print(datetime.now(timezone.utc).isoformat(timespec='seconds'), 'start', name, flush=True)
    with tempfile.TemporaryDirectory(prefix="folio-ui-") as work, server as base:
        if base:
            env.update(SMS_BASE_URL=base, SMS_ISOLATED_BASE_URL=base, SMS_DIRECTORY_LIVE_TESTS='1')
        xml = Path(work) / 'cases.xml'
        result = subprocess.run([sys.executable, '-B', 'tools/pytest_entry.py', '-q', '-o', 'addopts=', '--tb=short',
                                 '-p', 'no:cacheprovider', '--rootdir=.', '--confcutdir=.',
                                 '--junitxml=' + str(xml), '--basetemp=' + str(Path(work)/'tmp'),
                                 'tools/' + name + '.py'], env=env, timeout=900, capture_output=True)
        if result.returncode:
            # Local diagnostics only. Never include console output in the release automatically.
            (dest.parent/(name+'-failure.txt')).write_bytes(result.stdout + b'\n' + result.stderr)
        if not xml.exists():
            raise RuntimeError(f"{name}: pytest exited {result.returncode} with no JUnit XML. See the local output.")
        root = ET.parse(xml)
        for fail in root.findall('.//failure') + root.findall('.//error'):
            print(fail.attrib.get('message','')[:480], flush=True)
        cases = root.findall('.//testcase')
        records = []
        for case in cases:
            module = case.attrib['classname'].split('.')[-1]
            if module != name:
                raise RuntimeError(f'Unexpected module {module}')
            records.append(dict(case=case.attrib['name'], seconds=case.attrib.get('time'),
                                state=next((k for k in ('error','failure','skipped') if case.find(k) is not None),'passed')))
        passed = {r['case'] for r in records if r['state'] == 'passed'}
        complete = (result.returncode == 0 and len(passed) == len(records) == SUITES[name]
                    and REQUIRED_PYTEST_CASES.get(name, set()) <= passed
                    and package_digest(jar) == digest)
        report = dict(sha256=digest, suite=name, returnCode=result.returncode, complete=complete,
                      python=sys.version.split()[0], playwright=version("playwright"), pytest=version("pytest"),
                      requestedChannel=env.get("SMS_BROWSER_CHANNEL"), isolatedBrowserPath=bool(env.get("PLAYWRIGHT_BROWSERS_PATH")),
                      utc=datetime.now(timezone.utc).isoformat(timespec="seconds"), cases=records)
        (dest/(name+'.json')).write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n', encoding='utf8')
        print(name, len(passed), '/', SUITES[name], 'complete', complete, flush=True)
        if not complete:
            print([r['case'] for r in records if r['state'] != 'passed'], flush=True)
        return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jar', required=True, type=Path)
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--workers', type=int, choices=(1,2,3), default=2)
    parser.add_argument('--suite', action='append', choices=SUITES)
    args = parser.parse_args()
    jar = args.jar.resolve(strict=True)
    assert_runtime_fixture_free(jar)
    digest = package_digest(jar)
    args.out.mkdir(parents=True, exist_ok=False)
    names = args.suite or list(SUITES)
    if len(set(names)) != len(names):
        parser.error('Duplicate module')
    with ThreadPoolExecutor(args.workers) as pool:
        reports = list(pool.map(lambda n: run_suite(n, jar, args.out, digest), names))
    if not all(row['complete'] for row in reports) or digest != package_digest(jar):
        raise SystemExit('Incomplete. Retain individual reports.')
    ids = {r['suite']+'::'+case['case'] for r in reports for case in r['cases']}
    if set(names) == set(SUITES):
        report = args.out/'page-evidence.md'
        write_evidence(report, jar, digest, ids)
        text = report.read_text(encoding='utf8').replace('python -X utf8 tools/run_all_tests.py',
            'python -B -X utf8 "../02-交付报告/2026-12-23-迭代验收/第二十一轮/check_ui.py" --jar 受测包 --out 新目录')
        report.write_text(text, encoding='utf8')
    print('PASS', len(ids), 'cases', digest)


if __name__ == '__main__':
    main()
