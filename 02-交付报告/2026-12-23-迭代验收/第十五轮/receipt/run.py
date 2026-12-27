"""Run from backend with the locked interpreter. Only the test fixture starts a server."""
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
from importlib.metadata import version
import inspect
import json
import os
from pathlib import Path
import platform
import sys
import tempfile
from unittest.mock import patch

ROOT = Path.cwd()
JAR = Path(sys.argv[1]).resolve(strict=True)
OUT = Path(sys.argv[2]).resolve()
TOOLS = ROOT / "tools"
TEST = "test_rejected_weeks_retry_rechecks_and_preserves_reason"
PATTERN = "**/api/academic/requests"
MODES = ["two_once", "persistent"] * 4
LOCK = {
    "jar": "a2ff98822ab8c098831930274f74ec625b15f443c621381c5d2f651f9052d7cd",
    "test": "de7685a30c340598aa55deb401e7abbbc9eb21bb117a696481342489af420e6c",
    "playwright": "1.58.0", "pytest": "8.3.4", "chromium": "145.0.7632.6",
}


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def receipt(response, ids):
    data = response.json()
    return dict(http=response.status, empty_object=data == {},
                has_id=bool(data.get("id")), id_matches_child=data.get("id") in ids,
                status=data.get("status"), already_applied=data.get("error") == "ALREADY_APPLIED")


class Probe:
    def __init__(self, mode, n):
        self.result = dict(mode=mode, index=n, registrations=0, hits=[], finished=[], assertion="pending")
        self.callbacks, self.responses, self.upstream = [], [], []
        self.readback = None

    def watch(self, teacher, base, course, old, reason, amended, readback):
        self.teacher = teacher
        self.readback = readback
        self.course, self.old, self.reason, self.amended = course, old, reason, amended
        url = base + "/api/academic/requests"

        def capture(response):
            if response.url == url and response.request.method == "POST":
                self.responses.append(response)  # Defer body reads until after all assertions.

        teacher.on("response", capture)

    def register(self, pattern, callback, *, times):
        assert pattern == PATTERN and times == 1
        number = len(self.callbacks)
        self.callbacks.append(callback)
        if self.result["mode"] == "two_once":
            self.teacher.route(pattern, lambda route: self.dispatch(route, number), times=times)
        elif number == 0:
            self.teacher.route(pattern, lambda route: self.dispatch(route, len(self.result["hits"])))
        else:
            return
        self.result["registrations"] += 1

    def dispatch(self, route, index):
        self.result["hits"].append(index + 1)
        if index >= len(self.callbacks) or route.request.method != "POST":
            route.abort()
            return
        self.callbacks[index](route)
        self.result["finished"].append(index + 1)

    def collect(self):
        if self.readback is None:
            return
        zone = self.teacher.locator("[data-retry-weekly]")
        self.result["ui"] = zone.inner_text(timeout=1500) if zone.count() == 1 else None
        academic, schedule = self.readback()
        requests = academic["requests"]
        rows = [r for r in requests if r["course_id"] == self.course]
        children = [r for r in requests if r.get("retryOf") == self.old]
        ids = {r["request_id"] for r in children}
        self.result["readback"] = dict(
            course_records=len(rows), children=len(children),
            states=sorted(r["status"] for r in rows),
            old_unchanged=any(r["request_id"] == self.old and r["status"] == "REJECTED"
                              and r["reason"] == self.reason for r in rows),
            correct_child=len(children) == 1 and children[0]["course_id"] == self.course
                          and children[0]["reason"] == self.amended and children[0]["status"] == "OFFICE",
            classes=sum(s["courseId"] == self.course for s in schedule["sessions"]))
        self.result["browser_post"] = [receipt(r, ids) for r in self.responses]
        self.result["upstream"] = [receipt(r, ids) for r in self.upstream]


def instrument(module, probe):
    """Preserve test statements and line numbers. Vary data to isolate cases in one JVM."""
    lines, lineno = inspect.getsourcelines(getattr(module, TEST))
    source = "".join(lines)
    n = probe.result["index"]
    day = date(2095, 9, 3) - timedelta(days=28 * n)
    probe.result["start"] = day.isoformat()
    for old, new in [
        ("2095-09-03", day.isoformat()), ("2095-09-17", (day + timedelta(days=14)).isoformat()),
        ("驳回重提测试", f"驳回重提测试{n}"), ("RETRY-", f"RETRY{n}-"),
        ("三周安排已重新核对", f"三周安排已重新核对{n}"),
        ("# A new booking wins the race between preview and submit.",
         'probe.watch(teacher, schedule_base, courses[0], old["id"], reason, amended, '
         'lambda: (api(teacher, "GET", "academic"), api(admin, "GET", "schedule")))'),
        ("teacher.route(", "probe.register("),
        ("accepted = route.fetch()", "accepted = route.fetch(); probe.upstream.append(accepted)"),
    ]:
        assert old in source
        source = source.replace(old, new)
    namespace = dict(vars(module), probe=probe)
    exec(compile("\n" * (lineno - 1) + source, module.__file__, "exec"), namespace)
    return namespace[TEST]


def record_error(probe, key, exc, filename):
    line = None
    frame = exc.__traceback__
    while frame:
        if frame.tb_frame.f_code.co_filename == filename:
            line = frame.tb_lineno
        frame = frame.tb_next
    probe.result[key] = dict(kind=type(exc).__name__, line=line)


def run_one(module, browser, base, n, mode):
    probe = Probe(mode, n)
    test = instrument(module, probe)
    try:
        with contextmanager(module.signed_in.__wrapped__)(browser, base) as signed_in:
            try:
                test(signed_in, base)
                probe.result["assertion"] = "pass"
            except Exception as exc:
                record_error(probe, "assertion", exc, module.__file__)
            probe.collect()
    except Exception as exc:
        record_error(probe, "probe_error", exc, module.__file__)
    return probe.result


def main():
    if not __debug__ or not sys.dont_write_bytecode or not sys.flags.utf8_mode:
        raise SystemExit("Use -B -X utf8 without -O")
    OUT.mkdir(exist_ok=False,parents=True)
    original_file = tempfile.NamedTemporaryFile
    with tempfile.TemporaryDirectory(prefix="receipt-", dir=OUT) as work:
        os.environ.update(TEMP=work, TMP=work, TMPDIR=work, SMS_BROWSER_CHANNEL="chromium",
                          PLAYWRIGHT_BROWSERS_PATH=os.environ["PLAYWRIGHT_BROWSERS_PATH"],
                          SMS_TEST_JAR=str(JAR), SMS_CAMPUS_DOCKER="0")
        tempfile.tempdir = work
        sys.path.insert(0, str(TOOLS))
        import schedule_ui_test as module

        def temporary_file(*args, **kwargs):
            # local_test_server normally creates a short-lived log next to the jar.
            if kwargs.get("dir") == JAR.parent:
                kwargs["dir"] = work
            return original_file(*args, **kwargs)

        with contextmanager(module.browser.__wrapped__)() as browser:
            runtime = dict(jar=digest(JAR), test=digest(Path(module.__file__)),
                           playwright=version("playwright"), pytest=version("pytest"), chromium=browser.version)
            assert runtime == LOCK, "Inputs differ from the recorded lock"
            report = dict(lock=runtime, python=platform.python_version(), script=digest(Path(__file__)),
                          utc=datetime.now(timezone.utc).isoformat(), rounds=[])
            with patch.object(tempfile, "NamedTemporaryFile", temporary_file), module.campus_server(None) as base:
                assert base.startswith("http://127.0.0.1:")
                for n, mode in enumerate(MODES):
                    row = run_one(module, browser, base, n, mode)
                    report["rounds"].append(row)
                    (OUT / "results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
                    print(n, mode, row["assertion"], row["hits"], row.get("probe_error"), flush=True)
    (OUT / "results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return int(any(r["assertion"] != "pass" or "probe_error" in r for r in report["rounds"]))


if __name__ == "__main__":
    sys.exit(main())
