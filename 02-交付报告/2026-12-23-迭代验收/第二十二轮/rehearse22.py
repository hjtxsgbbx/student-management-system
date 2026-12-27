"""Rehearse the fast-forward in a new, isolated main clone.
python -B rehearse22.py ORIGINAL_REPO HISTORY_BUNDLE SOURCE_ZIP OUTPUT
Only historical refs in the delivered files are used. No push, no SSH.
"""
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib
import json
import os
import subprocess
import sys
import zipfile


if not __debug__:
    raise RuntimeError("Verification requires Python assertions. Remove -O and PYTHONOPTIMIZE.")


BASE='3d54e15f32a4287ffa440e36cbd0ba37d9e73df8'
SOURCE='005e4ae2e738cb69146cdea833bc842bf7c4b738'
TARGET='f1d0210f63276220b3095d0c000f434b761b96d4'
repo, bundle, src, result = [Path(arg).resolve() for arg in sys.argv[1:]]
if result.exists():
    raise FileExistsError(result)
env={key:val for key,val in os.environ.items() if not key.startswith('GIT_')}
env['GIT_TERMINAL_PROMPT']='0'


def git(*args, cwd):
    return subprocess.check_output(['git','-c','core.autocrlf=false','-c','core.safecrlf=false',
        '-c','core.hooksPath=NUL','-c','core.quotepath=false',*map(str,args)],cwd=cwd,env=env).decode('utf-8').strip()


if not repo.is_dir():
    raise ValueError("Use the local Git project with the matching main branch")
with TemporaryDirectory(prefix='folio-main-') as tmp:
    root=Path(tmp)/'copy'
    git('clone','--single-branch','--no-local','--no-tags','--branch','main',repo,root,cwd=tmp)
    def run(*args):
        return git(*args,cwd=root)
    assert run('rev-parse','HEAD')==BASE and not run('status','--porcelain')
    run('bundle','verify',bundle)
    run('fetch','--no-tags',bundle,'refs/heads/validation/handoff22')
    assert run('rev-parse','FETCH_HEAD')==TARGET and run('merge-base',BASE,TARGET)==BASE
    before=run('rev-parse','HEAD^{tree}')
    run('merge','--ff-only',TARGET)
    assert run('rev-parse','HEAD')==TARGET and not run('status','--porcelain')
    tree=run('rev-parse','HEAD^{tree}')
    count=int(run('rev-list','--count',BASE+'..HEAD'))
    run('fsck','--connectivity-only','--no-dangling')
    with zipfile.ZipFile(src) as z:
        assert run('rev-parse','HEAD^^')==SOURCE
        assert set(run('diff','--name-only',SOURCE,'HEAD^').splitlines())=={'README.md','backend/README.md','docs/academic.md'}
        files = run('diff','--name-only','HEAD^','HEAD').splitlines()
        assert len(files)==9 and all(p.startswith('02-交付报告/2026-12-23-迭代验收/第二十二轮/') for p in files)
        assert z.comment.decode()==SOURCE and len(z.namelist())==397
        diffs, newline_only=[],[]
        for name in z.namelist():
            path=(root/name).resolve()
            if not path.is_relative_to(root):
                raise ValueError('invalid file name')
            left,right=path.read_bytes(),z.read(name)
            if left==right:
                continue
            if left.replace(b'\r\n',b'\n')==right.replace(b'\r\n',b'\n'):
                newline_only.append(name)
            else:
                diffs.append(name)
        assert not diffs, diffs
    runner=root/'backend/tools/run_all_tests.py'
    subprocess.run([sys.executable,'-B','-X','utf8',runner,'--static-only'],cwd=root/'backend',env=env,check=True)
    assert not run('status','--porcelain')
    report=dict(utc=datetime.now(timezone.utc).isoformat(timespec='seconds'),mode='temporary clone, fast-forward-only, no remote writes',
                base=BASE,baseTree=before,source=SOURCE,sourceTree=run("rev-parse",SOURCE+"^{tree}"),docs=TARGET,docsTree=tree,commits=count,fsckConnectivity=True,
                clean=True,staticChecks=True,sourceSHA256=hashlib.sha256(src.read_bytes()).hexdigest(),
                files=397,byteIdentical=397-len(newline_only),onlyLineEndings=newline_only,different=diffs)
result.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
print('PASS',count,'commits,',report['byteIdentical'],'files byte identical,',len(newline_only),'differ only in line endings')
