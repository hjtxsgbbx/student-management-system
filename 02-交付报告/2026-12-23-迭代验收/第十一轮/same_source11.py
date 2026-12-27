"""From backend, python -B same_source.py Folio-source.zip tested.jar new-output-dir."""
from pathlib import Path
import hashlib
import json
import subprocess
import sys
import time
import zipfile

sys.path.insert(0,str(Path('tools').resolve()))
from run_all_tests import find_mvn

if not __debug__:
    raise RuntimeError('Rebuild checks require Python assertions')
SOURCE = '316535b25d3fd272781ef2f8fb7b475a1e30a1f8'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def manifest(path):
    with zipfile.ZipFile(path) as z:
        result = {e.filename:sha(z.read(e)) for e in z.infolist() if not e.is_dir()}
        assert len(result)==sum(not e.is_dir() for e in z.infolist())==563
        return result


def main(source, tested, directory):
    directory.mkdir(exist_ok=False)
    args=['-o','-B','-DskipTests','package']
    mvn=find_mvn()
    plan=manifest(tested)
    measurements=[]
    report=dict(source=SOURCE,zipSHA256=sha(source.read_bytes()),tested=sha(tested.read_bytes()),
                commands=args,scope='Two fresh paths on one host. Tests skipped in these two packaging checks.',
                results=measurements)
    for name in ('first','another-location'):
        root=directory/name
        with zipfile.ZipFile(source) as z:
            assert z.comment.decode()==SOURCE and len(z.namelist())==397
            assert all((root/n).resolve().is_relative_to(root) for n in z.namelist())
            z.extractall(root)
        started=int(time.time())
        subprocess.run([mvn,*args],cwd=root/'backend',check=True)
        jar=root/'backend/target/student-management-system-1.0.0.jar'
        contents=manifest(jar)
        differences=sorted(n for n in plan.keys()|contents.keys() if plan.get(n)!=contents.get(n))
        measurements.append(dict(location=name,startedUTC=started,entries=len(contents),bytes=jar.stat().st_size,
                                 sha256=sha(jar.read_bytes()),differentFromTested=differences))
    report['sameAsTested']=all(row['sha256']==report['tested'] for row in measurements)
    report['sameArchive']=(directory/'first/backend/target/student-management-system-1.0.0.jar').read_bytes()==(
        directory/'another-location/backend/target/student-management-system-1.0.0.jar').read_bytes()
    print(report)
    (directory/'comparison.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf8')
    if not report['sameArchive'] or not report['sameAsTested'] or any(x['differentFromTested'] for x in measurements):
        raise SystemExit(1)


if __name__=='__main__':
    main(*(Path(x).resolve() for x in sys.argv[1:]))
