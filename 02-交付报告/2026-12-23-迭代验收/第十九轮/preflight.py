"""Check a local, pinned Playwright install before running the acceptance modules.

Run from backend with Python 3.12 from the test virtual environment. Does not
install software. Set PLAYWRIGHT_BROWSERS_PATH explicitly for isolated Chromium.
"""
import argparse
from datetime import datetime, timezone
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent


def digest(data):
    return hashlib.sha256(data).hexdigest()


def require(test, message):
    if not test:
        raise ValueError(message)


def check_sources(source):
    manifest = json.loads((HERE/"rebuild.json").read_text(encoding="utf8"))
    require(digest(source.read_bytes()) == manifest["sourceZipSha256"], "Wrong source archive")
    with ZipFile(source) as archive:
        names = archive.namelist()
        require(len(names) == len(set(names)) == manifest["sourceFiles"], "Unexpected file list")
        differences = []
        for item in names:
            path = Path("..",item)
            if not path.is_file() or path.read_bytes() != archive.read(item):
                differences.append(item)
        require(not differences, "Files differ from the source ZIP: " + ", ".join(differences[:5]))
    return len(names)


def preflight(args, record):
    require(sys.version_info[:2] == (3,12),"Use Python 3.12 for this replay")
    expected = dict(line.split("==") for line in Path("tools/requirements-test.txt").read_text(encoding="utf8").splitlines() if line.strip())
    require(expected == {"pytest":"8.3.4", "playwright":"1.58.0"}, "Unexpected lockfile")
    record["packages"] = {name:version(name) for name in expected}
    require(record["packages"] == expected,"Install tools/requirements-test.txt in the selected environment")
    data = json.loads((HERE/"rebuild.json").read_text(encoding="utf8"))
    record["jar"] = digest(args.jar.read_bytes())
    require(record["jar"] == data["jarSha256"], "Unexpected archive digest")
    record["files"] = check_sources(args.source)
    channel = os.environ.get("SMS_BROWSER_CHANNEL","msedge")
    require(channel in ("chromium", "msedge", ""), "Unexpected browser channel")
    record["channel"] = channel
    record["usesBrowserDirectory"] = bool(os.environ.get("PLAYWRIGHT_BROWSERS_PATH"))
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(channel=channel,headless=True)
        except Exception as exc:
            raise RuntimeError("Browser startup failed: " + str(exc).splitlines()[0].split(" at ")[0]) from None
        try:
            record["version"] = browser.version
            page = browser.new_page()
            page.set_content("<table><tr><th scope=col>学生数</th></tr><tr><td>4</td></tr></table>")
            require(page.get_by_role("columnheader",name="学生数",exact=True).count() == 1,
                    "Failed local browser operation")
        finally:
            browser.close()
    record["ready"] = True


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--jar", type=Path, required=True)
    cli.add_argument("--source", type=Path, required=True)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--workers", type=int, choices=(1,2,3),default=2)
    cli.add_argument("--suite",action="append")
    cli.add_argument("--probe-only",action="store_true")
    args = cli.parse_args()
    args.out.mkdir(exist_ok=False,parents=True)
    report = {"ready":False,"python":sys.version.split()[0],"utc":datetime.now(timezone.utc).isoformat()}
    try:
        preflight(args, report)
    except (OSError, ValueError, RuntimeError, ImportError) as exc:
        report["problem"] = str(exc).splitlines()[0]
        raise SystemExit(report["problem"]) from None
    finally:
        (args.out/"preflight.json").write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n",encoding="utf8")
    print("Browser ready",report["channel"],report["version"],flush=True)
    if args.probe_only:
        return
    cmd = [sys.executable,"-B","-X","utf8",str(HERE/"check_ui.py"),"--jar",str(args.jar),
           "--out",str(args.out/"browser"),"--workers",str(args.workers)]
    for suite in args.suite or []:
        cmd.extend(["--suite",suite])
    raise SystemExit(subprocess.run(cmd).returncode)


if __name__=="__main__":
    main()
