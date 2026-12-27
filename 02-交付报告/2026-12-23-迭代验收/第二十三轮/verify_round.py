"""Run offline from any directory with all evidence present, Python 3.12 without -O."""
import argparse
from hashlib import file_digest
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
PREVIOUS = HERE.parent / "第二十二轮"
sys.path.insert(0, str(HERE.parent / "第十九轮"))
from strict_build import read

MANIFEST = "ee43cc13f529e365d530b4cb9646ac002caa6f02d9a40247c9920bfc81041e2d"
JAR = "75e65befe0f61a143cf919c2ff8f826281807d01d11e61069ed3b98db3b929db"


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def inventory():
    manifest = HERE / "records.sha256"
    if digest(manifest) != MANIFEST:
        raise ValueError("Manifest differs")
    saved = set()
    for line in manifest.read_text("utf8").splitlines():
        expected, relative = line.split("  ", 1)
        if relative in saved or digest(HERE / relative) != expected:
            raise ValueError(relative)
        saved.add(relative)
    print("PASS", len(saved), "frozen records", flush=True)


def recovery(folder):
    live = (HERE / "live.md").read_text("utf8")
    assert JAR == read(PREVIOUS / "rebuild.json")["jarSha256"] == read(HERE / "samples.json")["jarSha256"]
    for item in (JAR, "8.4.11", "232 / 229 次", "回放 2 个文件", "当前成绩为 74 分，原成绩快照仍为 42 分",
                 "232 次已确认的学期写入及其教务记录，缺失 0 次，重复 0 次", "46 张业务表的定义和 765 行数据与停写后的源库一致"):
        assert item in live
    data = read(HERE / "log-gap.json")
    assert data["script"] == digest(HERE / "log_gap.py")
    assert data["versions"] == ["8.4.11", "8.4.11"]
    assert data["rejected"] == "Binary log sequence is incomplete" and data["afterRejection"] == []
    assert data["source"] == data["afterReplay"] == [1, 2, 3]
    assert all(type(i) is int for key in ("source", "afterReplay") for i in data[key])
    names = sorted(data["files"])
    assert names == [f"binlog.{i:06d}" for i in range(3, 6)] and data["omitted"] == names[1]
    for key, name in (("start", names[0]), ("end", names[2])):
        file, pos = data[key]
        assert file == name and type(pos) is int and 4 <= pos <= data["files"][name]
    if folder:
        with ZipFile(folder / "Folio-source.zip") as archive:
            from hashlib import sha256
            assert sha256(archive.read("backend/tools/verify_live_restore.py")).hexdigest() == data["validator"]
    print("PASS recorded recovery and separate three-log gap check", flush=True)


def run(script, *args):
    subprocess.run([sys.executable, "-B", "-X", "utf8", script.name, *args], cwd=script.parent, check=True)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Use Python without -O")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--distribution", type=Path, help="Source and trial ZIPs and standalone bundle")
    args = parser.parse_args()
    folder = args.distribution.resolve(strict=True) if args.distribution else None
    inventory()
    recovery(folder)
    for name in ("negative.py", "mysql/verify.py", "staged/verify.py", "focus/verify_focus.py", "verify_samples.py"):
        run(HERE / name)
    run(PREVIOUS / "verify_round.py", *(["--distribution", str(folder)] if folder else []))
    print("PASS R23 concurrent approvals, MySQL interleavings, keyboard retry, recovery and earlier records")
