"""Offline audit of six viewport widths, two catalog modes, two release archives."""
from pathlib import Path
import hashlib
import json
import sys

if not __debug__:
    raise RuntimeError('Assertions are required')
base = Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).resolve().parent
observed = json.loads((base/'results.json').read_text('utf8'))
expected = {'JavaWeb 应用开发':[8,2,3], 'Web 前端基础':[4,1,2],
            '数据库应用':[3,0,1], 'Python 程序设计':[0,0,0]}
versions = {'before':'891064a596c3a65f5dba112a75fa1097c5e425d7174b9c999d50616b4823c300', 'after':'5f8457454ccfb1d54ba63033654f1516725970a8e5bc5ea441a1f37b421a973c'}
for label,digest in versions.items():
    trial=observed[label]
    assert trial['jar']==digest
    assert trial['stats']==expected
    assert set(trial['widths'])=={'320','375','768','960','1024','1280'}
    for width,views in trial['widths'].items():
        assert set(views)=={'cards','list'}
        for mode,content in views.items():
            assert len(content['rows'])==4
            assert {x['name'] for x in content['rows']}==set(expected)
            if width in ('320','768','1280'):
                path=base/label/(mode+'-'+width+'.png')
                assert hashlib.sha256(path.read_bytes()).hexdigest()==content['shot']
            if label=='after':
                assert content['overflow']==0
            for item in content['rows']:
                values=list(map(str,expected[item['name']]))
                if label=='after':
                    assert item['labels']==['学生数','未录入','不及格']
                    assert item['values']==values and item['visible']==[True]*3 and not item['clipped']
                    assert len(item['buttons'])>=2 and all(visible for _,visible in item['buttons'])
                elif mode=='cards':
                    assert not item['labels'] and not item['values']
                    assert ('暂无成员' if values[0]=='0' else '已录') in item['summary']
                else:
                    assert item['labels']==['成员','待补录'] and item['values']==values[:2]
                    assert item['visible']==[int(width)>540]*2
print('PASS 2 builds x 6 widths x 2 views x 4 courses. 12 screenshots match.')
