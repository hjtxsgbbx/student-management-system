"""Read-only offline checks. The source tree and browser are not needed."""
from datetime import datetime
import json
from pathlib import Path
import sys

HASH='891064a596c3a65f5dba112a75fa1097c5e425d7174b9c999d50616b4823c300'
SEED='077c9cbbb50b955ff35a53e11c7984a8236797f29d756623b3992cb2a6d09880'

def verify(facts, first=False):
    if not __debug__:
        raise RuntimeError('Enable assertions')
    assert facts['jar']==HASH and facts['fixture']==SEED
    assert facts['edge'] and datetime.fromisoformat(facts['start'])<datetime.fromisoformat(facts['end'])
    p=[f'stu_010{i}' for i in range(1,7)]
    assert facts['S05']==dict(classId='cls_01',name='计算机一班修正',studentsBefore=p,studentsAfter=p,
        unchangedMembers=8,unchangedGroups=['grp_01a','grp_01b'],
        afterSecondTeacherDelete=[404,'NOT_FOUND','该班级已被删除，请刷新'])
    zeros=dict(totalStudents=0,notRecorded=0,failed=0)
    assert facts['S11']==dict(status=201,stats=zeros,readBack=zeros,
        duplicate=[400,'VALIDATION_FAILED','code','该课程代码已被使用'],
        blank=[400,'VALIDATION_FAILED','name'])
    assert facts['S12']==dict(course='crs_04',members=0,requests=[0,1],deleted=True,
        populated=dict(totalStudents=1,notRecorded=1,failed=0),scores=[None],
        refused=[409,'HAS_MEMBERS'],preserved=True)
    assert facts['S14']==dict(warning='之后该班新增的学生不会自动进课。',preview=[6,4],previewUnchanged=True,
        executed=[6,4,14],sync=False,duplicate=[409,'ALREADY_MEMBER'],unchanged=True,afterNewStudent=[11,14,True])
    assert facts['S07']==dict(status=201,showOnce=True,displayed=True,emptyOnReopen=True,
        directoryCounts=[10,11,11],duplicate=[409,'SNO_TAKEN'],
        atomicity=dict(accountCreated=False,profileCreated=False),dbCounts=[34,33,1,0])
    if not first:
        assert facts['studentLogin']==[200,'STUDENT',True]
    print('PASS S05 S07 S11 S12 S14',facts['start'])

if __name__=='__main__':
    root=Path(__file__).resolve().parent
    if len(sys.argv)>1:
        verify(json.loads(Path(sys.argv[1]).read_text('utf8')))
    else:
        for n in (1,2):
            verify(json.loads((root/f'try{n}'/'results.json').read_text('utf8')),first=n==1)
