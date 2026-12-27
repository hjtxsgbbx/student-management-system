"""Windows only. Exercise the real binlog range check and replay in two disposable MySQL instances."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

DB = "sms_verify_restore"
TABLE = "CREATE TABLE restore_probe (id INT PRIMARY KEY) ENGINE=InnoDB"
READ = "SELECT id FROM restore_probe ORDER BY id"


def position(db):
    name, offset, *_ = db.sql(DB, "SHOW BINARY LOG STATUS").stdout.split()
    return name, int(offset)


def ids(db):
    return [int(n) for n in db.sql(DB, READ).stdout.split()]


def test(bin_dir):
    sys.path.insert(0, str(Path("tools").resolve(strict=True)))
    from verify_live_restore import WindowsRecovery, log_range

    with WindowsRecovery(bin_dir, source=True).open() as source, WindowsRecovery(bin_dir).open() as target:
        assert source.port != target.port
        versions = [server.sql(DB, "SELECT VERSION()").stdout.strip() for server in (source, target)]
        assert versions == ["8.4.11", "8.4.11"]
        for server in (source, target):
            server.sql(DB, TABLE)
        source.sql(DB, "FLUSH BINARY LOGS")
        start = position(source)
        for i in (1, 2, 3):
            source.sql(DB, f"INSERT INTO restore_probe VALUES ({i})")
            if i != 3:
                source.sql(DB, "FLUSH BINARY LOGS")
        end = position(source)
        source.sql(DB, "FLUSH BINARY LOGS")
        sizes = {n.split()[0]: int(n.split()[1]) for n in source.sql(DB, "SHOW BINARY LOGS").stdout.splitlines()}
        files = log_range(start, end, sizes)
        assert len(files) == 3 and ids(source) == [1, 2, 3] and ids(target) == []
        with TemporaryDirectory(prefix="folio-gap-") as temp:
            folder = Path(temp)
            for name in (files[0], files[2]):
                shutil.copyfile(source.datadir / name, folder / name)

            def available():
                return {p.name: p.stat().st_size for p in folder.iterdir()}

            try:
                log_range(start, end, available())
            except RuntimeError as error:
                reason = str(error)
                assert reason in ("Binary log sequence is incomplete", "Binary log gap")
            else:
                raise AssertionError("Gap was accepted")
            before = ids(target)
            assert before == []
            shutil.copyfile(source.datadir / files[1], folder / files[1])
            assert available() == {name: sizes[name] for name in files}
            assert log_range(start, end, available()) == files
            command = [str(target.bin / "mysqlbinlog.exe"), "--no-defaults", "--no-login-paths",
                       "--verify-binlog-checksum", "--skip-gtids", "--database=" + DB,
                       f"--start-position={start[1]}", f"--stop-position={end[1]}"]
            decoded = target.call(command + [str(folder / n) for n in files], check=False)
            if decoded.returncode or "BINLOG " not in decoded.stdout:
                raise RuntimeError("Log decoding failed")
            written = target.client("mysql", "--binary-mode", "--default-character-set=utf8mb4",
                                    DB, text=decoded.stdout, check=False)
            if written.returncode:
                raise RuntimeError("Replay failed")
            assert ids(target) == ids(source) == [1, 2, 3]
            return dict(versions=versions, start=start, end=end, files=available(),
                        omitted=files[1], rejected=reason, afterRejection=before,
                        afterReplay=ids(target), source=ids(source),
                        script=sha256(Path(__file__).read_bytes()).hexdigest(),
                        validator=sha256(Path("tools/verify_live_restore.py").read_bytes()).hexdigest())


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mysql-bin", type=Path, default=Path("target/mysql-8.4.11-winx64/bin"))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        raise FileExistsError(args.out)
    result = test(args.mysql_bin)
    with args.out.open("x", encoding="utf8") as stream:
        json.dump(result, stream, indent=2)
        stream.write("\n")
    print("PASS interrupted copy rejected before replay, complete copy restored three transactions")
