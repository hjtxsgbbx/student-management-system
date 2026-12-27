"""Offline verification. Compare actual observations with original scenarios."""
from pathlib import Path
import hashlib
import json
import sys

def rows(start,values):
    return [[f'stu_{i:04d}',value] for i,value in enumerate(values,start)]

def check(data):
    if not __debug__:
        raise RuntimeError('Do not use -O')
    assert data['fixture']=='077c9cbbb50b955ff35a53e11c7984a8236797f29d756623b3992cb2a6d09880' and data['expandedFixture']=='6edfcaed3a7d14c258dca30b060777156493d55acad3c2f31f726a96e20d13d2'
    assert data['jar']=='5f8457454ccfb1d54ba63033654f1516725970a8e5bc5ea441a1f37b421a973c'
    s=data['S22']
    assert s['sheet']['scores']==rows(101,[None,0,59.9,60])
    assert s['stats']=={'crs_02':[4,1,2],'crs_04':[0,0,0]}
    assert '已录 3 / 4' in s['cards']['crs_02'] and '2 项低于 60 分' in s['cards']['crs_02']
    assert '暂无成员' in s['cards']['crs_04'] and '0 项低于 60 分' not in s['cards']['crs_04']
    assert s['numbers']=={'crs_02':['4','1','2'],'crs_04':['0','0','0']}
    assert s['headings'][2:6]==['学生数','未录入','不及格','录入状态']
    for key,values in s['numbers'].items():
        text=s['cards'][key].split()
        for label,value in zip(['学生数','未录入','不及格'],values,strict=True):
            assert text[text.index(label)+1]==value
    clear=data['S17']
    assert clear['summary']=='本页已录 3 / 4 · 未录入 1 · 低于 60 分 2'
    assert float(clear['before'])==0 and clear['http']==200
    assert clear['stats']['crs_02']==[4,2,1]
    assert clear['after']['scores']==rows(101,[None,None,59.9,60])
    assert clear['after']['version']==3 and clear['after']['classRecorded']==2
    assert all(clear['after']['fieldPresent'])
    assert s['board']=={'members':4,'recorded':3,'points':119.9,'below60':2,'from60':1,'from70':0,'from85':0}
    assert clear['board']=={**s['board'],'recorded':2,'below60':1}
    c=data['S19']
    assert c['first']['page']==1 and c['first']['size']==4 and c['second']['page']==2
    assert c['first']['scores']==rows(101,[88.5,0,59.9,60]) and c['second']['scores']==rows(105,[None,101])
    assert c['refusal']=={'status':409,'error':'INCOMPLETE_SHEET','scannedPages':[1,2],
                          'notRecorded':[[5,'stu_0105']],'invalid':[[6,'stu_0106']]}
    assert c['unchanged'] and c['ready']['scores']==rows(105,[65,95])
    assert c['ready']['classRecorded']==6 and c['ready']['version']==7
    assert [r['page'] for r in c['confirmed']]==[1,2]
    assert all(r['status']=='CONFIRMED' and r['version']==8 and r['locked'] for r in c['confirmed'])
    assert c['lockedWrite']==c['lockedRepeat']=='SHEET_LOCKED' and c['stillLocked']
    scores=[88.5,0,59.9,60,65,95]
    assert sum([r['scores'] for r in c['confirmed']],[])==rows(101,scores)
    assert c['classPublication']==[[i,v,'PUBLISHED'] for i,v in enumerate(scores,1)]
    assert data['S25']=={'crs_01':['88.5','已通过'],'crs_02':['—','未公布'],
                         'crs_03':['42.0','未通过'],'crs_05':['0.0','未通过']}
    assert c['studentBefore']=={**data['S25'],'crs_01':['—','未公布']}
    print('S17 S19 S25 match. S22 API and both catalog modes include all three figures and zeros.')

if __name__=='__main__':
    folder=Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).resolve().parent
    data=json.loads((folder/'results.json').read_text(encoding='utf8'))
    assert set(data['captures'])=={'crs_02.png','crs_04.png'}
    for name,digest in data['captures'].items():
        assert hashlib.sha256((folder/name).read_bytes()).hexdigest()==digest
    check(data)
