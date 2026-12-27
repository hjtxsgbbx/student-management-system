"""From the exported backend root: python -B -X utf8 run.py NEW_DIRECTORY."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
import json
import os
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import time_ns
from xml.etree import ElementTree

CASES = [
    "test_status_definitions_keep_empty_separate_from_ready[missing-1-3 / 10]",
    "test_combined_course_status_search_updates_all_visible_metrics",
    "test_malformed_percent_query_does_not_break_board",
]
BOARD = "tools/board_studio_ui_test.py"


def checksum(p):
    return sha256(p.read_bytes()).hexdigest()


def sources():
    paths = [Path(f) for f in (BOARD,"tools/e2e_test.py","tools/pytest_entry.py")]
    paths.extend(sorted(p for p in Path("src/main/resources/static").rglob("*") if p.is_file()))
    return {p.as_posix(): checksum(p) for p in paths}


def redact(text, root):
    for path, tag in [(root, "<WORK>"), (Path.cwd(), "<BACKEND>"), (Path.home(), "<HOME>")]:
        for name in (str(path), path.as_posix(), repr(str(path))[1:-1]):
            text = text.replace(name, tag)
    return text


def attempt(key, offset, out):
    with TemporaryDirectory(prefix="board-repeat-", dir=out.resolve()) as work:
        root = Path(work)
        xml = root / "cases.xml"
        args = [sys.executable, "-B", "-X", "utf8", "tools/pytest_entry.py",
                "-p", "no:cacheprovider", "-q", "-o", "addopts=", "--rootdir=.",
                "--confcutdir=.", "--tb=long", "--junitxml="+str(xml), "--basetemp="+str(root/"pytest")]
        args.extend(["-p", "board_call_probe"])
        args.extend(BOARD+"::"+case for case in CASES[offset:] + CASES[:offset])
        env = dict(os.environ, SMS_BROWSER_CHANNEL="msedge", PYTHONDONTWRITEBYTECODE="1",
                   PYTEST_ADDOPTS="", PYTHONIOENCODING="utf-8")
        script_dir = str(Path(__file__).resolve().parent)
        env["PYTHONPATH"] = os.pathsep.join(filter(None, [script_dir, env.get("PYTHONPATH")]))
        calls = root / "calls.jsonl"
        env["BOARD_CALLS"] = str(calls)
        start = time_ns()
        t = subprocess.Popen(args, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        output, _ = t.communicate()
        end = time_ns()
        rows = []
        if xml.exists():
            for node in ElementTree.parse(xml).findall(".//testcase"):
                issue = next((x for x in node if x.tag in ("failure", "error", "skipped")), None)
                rows.append(dict(case=node.get("name"), seconds=float(node.get("time")),
                                 state=issue.tag if issue is not None else "passed",
                                 error=redact(issue.text or issue.get("message"), root) if issue is not None else None))
        record = dict(key=key, pid=t.pid, startNs=start, endNs=end, exit=t.returncode,
                      calls=[json.loads(s) for s in calls.read_text("utf8").splitlines()] if calls.exists() else [],
                      cases=rows, output=redact(output.decode("utf8", "replace"), root) if t.returncode else None)
        print(key, t.returncode, [x["state"] for x in rows], flush=True)
        return record


def main(out):
    out.mkdir(exist_ok=False, parents=True)
    if "context.set_default_timeout(2500)" not in Path(BOARD).read_text("utf8"):
        raise ValueError("Expected the original 2500 ms board fixture")
    result = dict(timeoutMs=2500, python=sys.version.split()[0], playwright=version("playwright"),
                  pytest=version("pytest"), sources=sources(), script=checksum(Path(__file__)),
                  probe=checksum(Path(__file__).with_name("board_call_probe.py")), trials=[])
    for step in range(1,4):
        result["trials"].append(attempt(f"serial-{step}", step-1, out))
        with ThreadPoolExecutor(max_workers=3) as pool:
            batch = [pool.submit(attempt, f"parallel-{step}-{worker}", (step+worker-2)%3, out)
                     for worker in range(1,4)]
            result["trials"].extend(future.result() for future in batch)
        result["unchanged"] = sources() == result["sources"]
        (out/"results.json").write_text(json.dumps(result, indent=2, ensure_ascii=False)+"\n", "utf8")
        if not result["unchanged"]:
            raise RuntimeError("Source files changed during measurement")
    if any(t["exit"] for t in result["trials"]):
        raise SystemExit("Review captured failures before interpreting timings")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
