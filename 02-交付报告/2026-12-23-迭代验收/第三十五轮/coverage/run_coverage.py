"""Rebuild the supplied distribution offline or re-analyse the saved JaCoCo probes."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import zipfile


HERE = Path(__file__).resolve().parent
VERSION = "0.8.14"
PLUGIN = "org.jacoco:jacoco-maven-plugin:" + VERSION + ":report"
AGENT = f"org/jacoco/org.jacoco.agent/{VERSION}/org.jacoco.agent-{VERSION}-runtime.jar"
ARG_LINE = ("-Xms32m -Xmx512m -XX:+UseSerialGC -XX:ActiveProcessorCount=2 "
            "-javaagent:../agent.jar=destfile=target/jacoco.exec,append=false,"
            "includes=com.example.sms.*,sessionid=Folio-R35-JUnit")


def digest(file):
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def unpack(archive, work, prefix, suffix=""):
    names = set()
    with zipfile.ZipFile(archive) as z:
        for entry in z.infolist():
            if entry.is_dir() or not entry.filename.startswith(prefix) or not entry.filename.endswith(suffix):
                continue
            name = entry.filename.removeprefix(prefix)
            rel = PurePosixPath(name)
            dest = (work / rel).resolve()
            if (not name or ":" in name or "\\" in name or ".." in rel.parts or
                    name != rel.as_posix() or not dest.is_relative_to(work) or dest in names):
                raise ValueError("Unsafe archive path or duplicate entry")
            names.add(dest)
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open("xb") as out:
                out.write(z.read(entry))
    return len(names)


def run(args, state):
    work = args.work
    backend = work / "backend"
    target = backend / "target"
    maven = args.maven or shutil.which("mvn")
    if not maven:
        raise RuntimeError("Pass --maven with the Maven executable")
    state.update(sourceZipSha256=digest(args.source), jarSha256=digest(args.jar))
    if args.replay:
        saved = json.loads((HERE / "summary.json").read_text(encoding="utf8"))
        if (state["jarSha256"] != saved["run"]["jarSha256"] or
                state["sourceZipSha256"] != saved["run"]["sourceZipSha256"] or
                digest(HERE / "jacoco.exec") != saved["sha256"]["jacoco.exec"]):
            raise ValueError("Replay inputs differ from archived digests")
    count = unpack(args.source, backend, "backend/")
    if not count or target.exists() or not (backend / "pom.xml").is_file():
        raise ValueError("Expected clean backend sources")
    local = args.reuse or work / "repo"
    if not args.reuse:
        shutil.copytree(args.cache, local)
    agent = local / AGENT
    state.update(agentSha256=digest(agent), pluginVersion=VERSION, mode="replay" if args.replay else "package")
    cmd = ["-o", "-B", "-Dmaven.repo.local=" + Path(os.path.relpath(local, backend)).as_posix()]
    if args.replay:
        unpack(args.jar, target / "classes", "BOOT-INF/classes/", ".class")
        shutil.copyfile(HERE / "jacoco.exec", target / "jacoco.exec")
    else:
        shutil.copyfile(agent, work / "agent.jar")
        cmd.extend(["-DargLine=" + ARG_LINE, "package"])
    cmd.append(PLUGIN)
    state["mavenArgs"] = cmd
    tmp = work / "tmp"
    tmp.mkdir()
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith(("SPRING_", "APP_", "SMS_", "MAVEN_"))
           and k.upper() not in ("JAVA_TOOL_OPTIONS", "_JAVA_OPTIONS", "JDK_JAVA_OPTIONS")}
    env.update(TEMP=str(tmp), TMP=str(tmp), TMPDIR=str(tmp), MAVEN_OPTS="-Xmx384m -XX:ActiveProcessorCount=2")
    with (work / "build.log").open("xb") as log:
        result = subprocess.run([maven, *cmd], cwd=backend, stdout=log, stderr=subprocess.STDOUT, env=env)
    state["mavenExit"] = result.returncode
    if result.returncode:
        raise RuntimeError("Build failed. Inspect the private build.log in the work directory")
    if not args.replay:
        state["rebuiltJarSha256"] = digest(target / "student-management-system-1.0.0.jar")
        if state["rebuiltJarSha256"] != state["jarSha256"]:
            raise ValueError("Rebuilt JAR differs")
    if state["sourceZipSha256"] != digest(args.source) or state["jarSha256"] != digest(args.jar):
        raise ValueError("Supplied artifacts changed during the run")
    if args.replay:
        for name in ("jacoco.xml", "jacoco.csv"):
            if digest(HERE / name) != digest(target / "site/jacoco" / name):
                raise ValueError("Replayed report differs: " + name)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--source", type=Path, required=True)
    ap.add_argument("--jar", type=Path, required=True)
    ap.add_argument("--work", type=Path, required=True)
    ap.add_argument("--cache", type=Path, default=Path.home() / ".m2/repository")
    ap.add_argument("--maven")
    ap.add_argument("--replay", action="store_true")
    args = ap.parse_args()
    args.work = args.work.resolve()
    if args.work.is_relative_to(args.cache.resolve()):
        raise ValueError("Work directory must be outside the Maven repository")
    args.reuse = None
    previous = args.work / "run.json"
    if args.replay and previous.is_file():
        earlier = json.loads(previous.read_text(encoding="utf8"))
        if not earlier["passed"] or earlier["mode"] != "package":
            raise ValueError("Replay requires a new directory or a successful isolated build")
        args.reuse = args.work / "repo"
        args.work = args.work / "replay"
    args.work.mkdir(parents=True, exist_ok=False)
    state = dict(startedUtc=utc(), passed=False)
    try:
        run(args, state)
        state["passed"] = True
    except Exception as exc:
        state["failure"] = type(exc).__name__
        raise
    finally:
        state["endedUtc"] = utc()
        (args.work / "run.json").write_text(json.dumps(state, indent=2) + "\n", encoding="utf8")
    print("PASS", state["mode"])


if __name__ == "__main__":
    main()
