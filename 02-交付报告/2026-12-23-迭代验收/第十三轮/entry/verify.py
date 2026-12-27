"""Check observations from a capture folder. Optional jar and sibling JUnit checks."""
import argparse
import hashlib
import json
from pathlib import Path
import re

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def check(folder, jar=None):
    if not __debug__:
        raise RuntimeError('Do not use -O')
    data=json.loads((folder/'results.json').read_text('utf8'))
    assert re.fullmatch('[a-f0-9]{64}',data['jar'])
    assert data['fixture']=='077c9cbbb50b955ff35a53e11c7984a8236797f29d756623b3992cb2a6d09880'
    if jar:
        assert data['jar']==digest(jar)
    junit=folder.parent/'JUnit.json'
    if junit.exists():
        tests=json.loads(junit.read_text('utf8'))
        assert tests['jar']==data['jar']
        assert sum(t['group']=='com.example.sms.auth.AuthApiTest' and
                   t['case']=='badCredentials' for t in tests['tests'])==1
        print('Matched JUnit entry AuthApiTest.badCredentials and jar')
    for role, images in [('TEACHER',{'teacher.png','expired.png'}),('STUDENT',{'student.png','grades.png'})]:
        seen=data[role]
        assert seen['empty']==[['loginName','登录名不能为空',[],'true'],['password','口令不能为空',[],'true']]
        assert seen['disabled'] is True and seen['status']==200 and seen['role']==role
        assert seen['postCount']==seen['landingRequests'].count('POST /api/auth/login')==1
        assert 'GET /api/me' in seen['landingRequests']
        assert set(seen['images'])==images
        for name in images:
            assert seen['images'][name]==digest(folder/name)
    t=data['TEACHER']
    assert t['landed']=='/teacher/dashboard' and t['queueLinks']==5
    assert 'GET /api/teacher/gradebook' in t['landingRequests']
    probe=t['simulatedIdentity']
    assert probe['status']==401 and probe['landed']=='/login'
    assert probe['requests'].count('GET /api/me')==1
    assert set(probe['requests'])<={'GET /api/me','GET /api/auth/options'}
    assert probe['sawBusiness'] is False and probe['finalPanels']==0
    s=data['STUDENT']
    assert s['landed']=='/student/today' and s['opened']=='/student/grades'
    assert s['todayGradeRows']==0 and s['tabs']==['今日','课程','成绩','服务']
    assert 'GET /api/student/courses' in s['landingRequests']
    assert s['class']=='张伟　/　2026计算机应用1班'
    expected=[['JavaWeb 应用开发','—','未公布'],['Web 前端基础','—','未公布'],
              ['数据库应用','42.0','未通过'],['Python 程序设计（提高）','0.0','未通过']]
    assert sorted(s['gradeRows'])==sorted(expected)
    print('PASS S01a/S01b/S02 observed behavior including landing-page differences',data['jar'])

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('folder',nargs='?',type=Path,default=Path(__file__).resolve().parent)
    parser.add_argument('--jar',type=Path)
    args=parser.parse_args()
    check(args.folder.resolve(),args.jar)

