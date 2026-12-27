"""Record the call interval and diagnostic state without changing the page or timing limits."""
import json
import os
from pathlib import Path
from time import time_ns
from urllib.parse import urlsplit

import pytest


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_call(item):
    page = item.funcargs["board_page"]
    start = time_ns()
    result = yield
    end = time_ns()
    row = dict(case=item.name, startNs=start, endNs=end, edge=item.funcargs["browser"].version,
               requests=len(page.board_requests), api=page.board_api_calls,
               paths=[urlsplit(url).path for url in page.board_requests],
               lastPaths=[urlsplit(url).path for url in page.board_requests[-4:]],
               errors=page.board_errors, failed=result.excinfo is not None)
    with Path(os.environ["BOARD_CALLS"]).open("a", encoding="utf8") as output:
        output.write(json.dumps(row, ensure_ascii=False)+"\n")
