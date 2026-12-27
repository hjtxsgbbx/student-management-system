"""Change temporary copies, then check the real verification entry points."""
from pathlib import Path
import json
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
PREV = HERE.parent/"第十九轮"


def inspect(folder, script, expected):
    args = ["--jar", "nonexistent.jar"] if script == "verify_delivery.py" else []
    result = subprocess.run([sys.executable,"-B","-X","utf8",script,*args],
                            cwd=folder, capture_output=True)
    error = result.stderr.decode("utf8","replace")
    if result.returncode == 0 or expected not in error.splitlines()[-1]:
        raise AssertionError((script, expected, error[-180:]))


def main():
    with TemporaryDirectory(prefix="folio-damaged-") as work:
        root = Path(work)/"capture"
        shutil.copytree(PREV,root,ignore=shutil.ignore_patterns("__pycache__"))
        sys.path.insert(0, str(PREV))
        import strict_build
        strict_build.verify_files(root)
        checks = (
            ("merge.json","staticChecks","false","merge.staticChecks"),
            ("merge.json","clean","false","merge.clean"),
            ("merge.json","fsckConnectivity",1,"merge.fsckConnectivity"),
            ("bundle-verified.json","equalSourceBytes","false","bundle-verified.equalSourceBytes"),
            ("rebuild.json","sourceFileBytesMatchWorktree",False,"rebuild.sourceFileBytesMatchWorktree"),
        )
        for file,key,invalid,expected in checks:
            record = root/file
            doc = strict_build.read(record)
            doc[key] = invalid
            record.write_text(json.dumps(doc),"utf8")
            for script in ("verify_round.py","verify_delivery.py"):
                inspect(root,script,expected)
            shutil.copyfile(PREV/file,record)
        for name in ("confirmed/summary.json","conflict/landscape/800-07.png","drill/001.jsonl","load.md"):
            with (root/name).open("ab") as stream:
                stream.write(b" ")
            for script in ("verify_round.py","verify_delivery.py"):
                inspect(root,script,"Measurement differs: "+name)
            shutil.copyfile(PREV/name,root/name)
        strict_build.verify_files(root)
    print("PASS 18 file-based rejections from two real CLI entry points. Restored copy matches.")


if __name__=="__main__":
    main()
