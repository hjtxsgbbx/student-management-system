"""Corrupt copies only. Reject inconsistent load results."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import verify_samples

HERE = Path(__file__).resolve().parent


def rejected(operation, arg):
    try:
        operation(arg)
    except (AssertionError, ValueError):
        return
    raise AssertionError("Incorrect record was accepted")


def load_cases():
    raw, report = [(HERE / name).read_text("utf8") for name in ("samples.json", "load.md")]
    inputs = [
        (raw.replace("{", '{"passed":false,', 1), report),
        (raw.replace('"rosterVerified": true', '"rosterVerified": false, "rosterVerified": true', 1), report),
        (raw, report.replace("PASS。", "NOT PASS。")),
        (raw, report.replace("报名错误 0/1080", "报名错误 12/1080")),
        (raw, report.replace("审计核对 9/9", "审计核对 8/9")),
        (raw, report + "PASS。复验前后的 JAR 摘要一致。\n"),
    ]
    with TemporaryDirectory() as folder, redirect_stdout(StringIO()):
        work = Path(folder)
        verify_samples.verify(HERE)
        for data, summary in inputs:
            assert (raw, report) != (data, summary)
            (work / "samples.json").write_text(data, encoding="utf8")
            (work / "load.md").write_text(summary, encoding="utf8")
            rejected(verify_samples.verify, work)
    return len(inputs)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Remove -O")
    print("PASS", load_cases(), "negative load checks")
