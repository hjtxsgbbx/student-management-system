"""Run the twentieth review from a trusted, extracted evidence package."""
import argparse
import hashlib
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import zipfile

HERE = Path(__file__).resolve().parent
PREV = HERE.parent/"第十九轮"
sys.path.insert(0, str(PREV))
import strict_build


def invoke(directory, script, *args):
    subprocess.run([sys.executable, "-B", "-X", "utf8", script, *args],
                   cwd=directory, check=True)


def check_artifacts(folder):
    # Compare all three deliverables with the frozen review before parsing the trial ZIP.
    files = {
        "Folio-trial.zip": strict_build.read(PREV/"trial.json")["trialSha256"],
        "Folio-source.zip": strict_build.read(PREV/"rebuild.json")["sourceZipSha256"],
        "Folio-standalone.bundle": strict_build.read(PREV/"bundle-verified.json")["sha256"],
    }
    for name, digest in files.items():
        with (folder/name).open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                raise ValueError("File differs: "+name)
    trial = folder/"Folio-trial.zip"
    with TemporaryDirectory(prefix="folio-review-") as work, zipfile.ZipFile(trial) as archive:
        if archive.namelist().count("Folio/app.jar") != 1:
            raise ValueError("Expected exactly one application JAR")
        jar = Path(work)/"app.jar"
        jar.write_bytes(archive.read("Folio/app.jar"))
        invoke(PREV, "verify_delivery.py", "--jar", jar, "--source", folder/"Folio-source.zip",
               "--trial", trial)
    print("PASS frozen source ZIP, trial ZIP and standalone Git bundle", flush=True)


def main():
    if not __debug__:
        raise SystemExit("Use Python without -O")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--distribution", type=Path, help="Directory with the source, trial and standalone bundle")
    args = parser.parse_args()
    strict_build.check_build(lambda key: strict_build.read(PREV/key))
    strict_build.verify_files(PREV)
    if args.distribution:
        check_artifacts(args.distribution.resolve(strict=True))
    else:
        print("Evidence only. Supply --distribution to verify all three software artifacts.", flush=True)
    for name in ("check_flags.py","check_mutations.py","check_edited_files.py"):
        invoke(HERE, name)
    invoke(PREV, "verify_round.py")
    print("PASS R20 delivery controls and earlier evidence")


if __name__=="__main__":
    main()
