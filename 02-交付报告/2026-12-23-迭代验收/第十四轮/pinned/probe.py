"""Record browser startups through the same fixture. Independent of the suite reports."""
import json
import os
import sys
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path

sys.modules["_wmi"] = None
sys.path.insert(0, str(Path("tools").resolve()))
from e2e_test import browser


def probe():
    result = dict(utc=datetime.now(timezone.utc).isoformat(), python=sys.version.split()[0],
                  playwright=version("playwright"), pytest=version("pytest"), observations=[])
    for key in ["chromium","msedge",""]:
        os.environ["SMS_BROWSER_CHANNEL"] = key
        fixture = browser.__wrapped__()
        item = {"channel":key}
        try:
            active = next(fixture)
            page = active.new_page()
            item.update(version=active.version, userAgent=page.evaluate("navigator.userAgent"))
            page.close()
        except Exception as exc:
            item["error"] = str(exc).splitlines()[0]
        finally:
            fixture.close()
        result["observations"].append(item)
    return result


if __name__ == "__main__":
    with Path(sys.argv[1]).open("x",encoding="utf8") as output:
        json.dump(probe(),output,indent=2)
        output.write("\n")
