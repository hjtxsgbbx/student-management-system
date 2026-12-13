"""Offline database administration using only dependencies from the reviewed application JAR.

Requires Python 3.10+ and JDK 17 (source-file execution); does not start Spring or an HTTP server.
Secrets come from SPRING_DATASOURCE_* environment variables, never command arguments.
"""
import argparse
import getpass
import warnings
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = Path(__file__).with_name("DatabaseAdmin.java")
DEFAULT_JAR = ROOT / "backend/target/student-management-system-1.0.0.jar"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jar", type=Path, default=Path(os.environ.get("SMS_TEST_JAR", DEFAULT_JAR)),
                        help="reviewed Spring Boot JAR (default: backend/target/...jar)")
    parser.add_argument("command", choices=("info", "baseline", "migrate", "passwords", "init-teacher", "init-admin"))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="passwords: read-only preview (default)")
    mode.add_argument("--execute", action="store_true", help="passwords: convert legacy plaintext in one transaction")
    parser.add_argument("--confirm-database", help="required for writes; must exactly match the JDBC database name")
    parser.add_argument("--login-name", help="init-teacher: nonsecret account login name")
    parser.add_argument("--teacher-name", "--display-name", dest="teacher_name", help="initial account display name")
    parser.add_argument("--department", default="", help="init-teacher: optional department")
    args = parser.parse_args()
    if args.command in ("init-teacher", "init-admin"):
        if not args.login_name or not args.teacher_name:
            parser.error("Account creation requires --login-name and --teacher-name")
    elif args.login_name or args.teacher_name or args.department:
        parser.error("Account fields apply only to init-teacher or init-admin")
    if args.command != "passwords" and (args.execute or args.dry_run):
        parser.error("--execute/--dry-run apply only to passwords")
    if (args.command in ("baseline", "migrate", "init-teacher", "init-admin") or args.execute) and not args.confirm_database:
        parser.error("writes require --confirm-database")
    for name in ("SPRING_DATASOURCE_URL", "SPRING_DATASOURCE_USERNAME", "SPRING_DATASOURCE_PASSWORD"):
        if not os.environ.get(name):
            parser.error(name + " must be nonempty")
    if not args.jar.is_file():
        parser.error("application JAR not found; build it separately before running this tool")
    child_env = dict(os.environ)
    secret_key = "FOLIO_INITIAL_ADMIN_PASSWORD" if args.command == "init-admin" else "FOLIO_INITIAL_TEACHER_PASSWORD"
    if args.command in ("init-teacher", "init-admin") and not child_env.get(secret_key):
        # Refuse getpass's visible-input fallback on terminals that cannot hide input.
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            secret = getpass.getpass("Initial account password (15-128 characters): ")
            if secret != getpass.getpass("Repeat password: "):
                parser.error("password confirmation does not match")
        child_env[secret_key] = secret
    # Extract only runtime libraries/classes into a private OS temporary directory.
    # Reject path traversal instead of ZipFile.extractall, including on Windows.
    with tempfile.TemporaryDirectory(prefix="folio-db-admin-") as temporary:
        runtime = Path(temporary)
        with zipfile.ZipFile(args.jar) as archive:
            for entry in archive.infolist():
                for prefix, target in (("BOOT-INF/lib/", "lib"), ("BOOT-INF/classes/", "classes")):
                    if not entry.filename.startswith(prefix) or entry.is_dir():
                        continue
                    relative = Path(entry.filename[len(prefix):])
                    if relative.is_absolute() or ".." in relative.parts or ":" in str(relative):
                        raise ValueError("invalid runtime entry in application JAR")
                    destination = runtime / target / relative
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    destination.write_bytes(archive.read(entry))
        classpath = os.pathsep.join((str(runtime / "classes"), str(runtime / "lib" / "*")))
        command = ["java", "-Dfile.encoding=UTF-8", "--class-path", classpath, str(SOURCE), args.command]
        if args.execute:
            command.append("--execute")
        if args.confirm_database:
            command.extend(("--confirm-database", args.confirm_database))
        if args.command in ("init-teacher", "init-admin"):
            command.extend(("--login-name", args.login_name, "--teacher-name", args.teacher_name))
            if args.department:
                command.extend(("--department", args.department))
        try:
            return subprocess.run(command, env=child_env, check=False).returncode
        finally:
            child_env.pop(secret_key, None)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, zipfile.BadZipFile, getpass.GetPassWarning):
        # Never echo connection data or row values in a failure report.
        sys.exit("Offline administration failed before completion; check JDK, JAR and file permissions.")
