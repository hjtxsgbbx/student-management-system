"""Run from any directory on the four observation pairs."""
from pathlib import Path
from hashlib import sha256
import json, sys
base=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else Path(__file__).resolve().parent
if not __debug__:
    raise RuntimeError('Assertions required')
r=json.loads((base/'results.json').read_text('utf8'))
assert r['fixture']=='077c9cbbb50b955ff35a53e11c7984a8236797f29d756623b3992cb2a6d09880' and r['delta']=="\nUPDATE student SET class_id=NULL WHERE student_id='stu_0407';\nUPDATE score SET score=87.5 WHERE scoresheet_id='sh_02a' AND student_id='stu_0101';\nUPDATE scoresheet SET status='CONFIRMED',confirmed_by='t_01',confirmed_at='2026-09-30 10:30:00'\nWHERE scoresheet_id='sh_02a';\n"
assert r['jar']=='891064a596c3a65f5dba112a75fa1097c5e425d7174b9c999d50616b4823c300'
rows=[['JavaWeb 应用开发','—','未公布'],['Web 前端基础','87.5','已通过'],
      ['数据库应用','42.0','未通过'],['Python 程序设计（提高）','0.0','未通过']]
for case,title in [('four','张伟　/　2026计算机应用1班'),('empty','岳鹏　/　未分班')]:
    assert r[case]['grades']['title']==title
    for route in ['courses','grades']:
        actual=r[case][route]
        assert sorted(actual['items'])==(sorted(rows) if case=='four' else [])
        assert actual['empty']==(case=='empty')
        assert actual['screenshot']==sha256((base/(case+'-'+route+'.png')).read_bytes()).hexdigest()
print('PASS S21 S24 | 2 students x 2 views, 4 screens')
