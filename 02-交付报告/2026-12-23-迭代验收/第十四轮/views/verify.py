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
versions = {'before':'5f8457454ccfb1d54ba63033654f1516725970a8e5bc5ea441a1f37b421a973c', 'after':'a2ff98822ab8c098831930274f74ec625b15f443c621381c5d2f651f9052d7cd'}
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
            assert content['overflow']==0
            for item in content['rows']:
                values=list(map(str,expected[item['name']]))
                assert item['labels']==['学生数','未录入','不及格']
                assert item['values']==values and item['visible']==[True]*3 and not item['clipped']
                assert len(item['buttons'])>=2 and all(visible for _,visible in item['buttons'])
print('PASS 2 builds x 6 widths x 2 views x 4 courses. 12 screenshots match.')
