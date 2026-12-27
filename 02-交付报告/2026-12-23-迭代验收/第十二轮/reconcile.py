"""Verify every first pass, then apply a complete rerun of each unsuccessful suite."""
import json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(Path('tools').resolve()))
from check_ui import SUITES, REQUIRED_PYTEST_CASES, package_digest, write_evidence

def read(path):
    return json.loads(path.read_text(encoding='utf8'))

def main(jar):
    if not __debug__:
        raise RuntimeError('Assertions required')
    sha=package_digest(jar)
    assert sha==read(ROOT/'rebuild.json')['jarSha256']
    original=ROOT/'first-run'
    final=ROOT/'browser'
    assert {p.stem for p in final.glob('*.json')}==set(SUITES)
    assert {p.stem for p in original.glob('*.json')} <= set(SUITES)
    failed=[]
    ids=set()
    for name,count in SUITES.items():
        first=original/(name+'.json')
        current=read(final/(name+'.json'))
        cases=current['cases']
        assert current['sha256']==sha and current['suite']==name
        assert current['complete'] and current['returnCode']==0
        passed={c['case'] for c in cases if c['state']=='passed'}
        assert len(passed)==len(cases)==count and REQUIRED_PYTEST_CASES.get(name,set())<=passed
        ids.update(name+'::'+c for c in passed)
        if first.exists():
            previous=read(first)
            assert previous['sha256']==sha and previous['suite']==name
            assert not previous['complete'] and previous['returnCode']!=0
            assert {c['case'] for c in previous['cases']}==passed and len(previous['cases'])==count
            failed.extend(name+'::'+c['case'] for c in previous['cases'] if c['state']!='passed')
    assert failed==['board_studio_ui_test::test_status_definitions_keep_empty_separate_from_ready[missing-1-3 / 10]', 'board_studio_ui_test::test_combined_course_status_search_updates_all_visible_metrics', 'board_studio_ui_test::test_malformed_percent_query_does_not_break_board']
    print('First pass issues',len(failed),failed)
    assert len(ids)==385
    print('After complete module reruns',len(ids),sha)
    if '--render' in sys.argv:
        target=final/'page-evidence.md'
        write_evidence(target,jar,sha,ids)
        text=target.read_text(encoding='utf8').replace('python -X utf8 tools/run_all_tests.py',
            'python -B -X utf8 "../02-交付报告/2026-12-23-迭代验收/第十二轮/check_ui.py" --jar 受测包 --out 新目录')
        text+='\n本表含整组复跑，首次运行有 '+str(len(failed))+' 个用例未通过。详见 [首轮记录](../first-run/README.md)。\n'
        target.write_text(text,encoding='utf8')

if __name__=='__main__':
    main(Path(sys.argv[1]).resolve(strict=True))
