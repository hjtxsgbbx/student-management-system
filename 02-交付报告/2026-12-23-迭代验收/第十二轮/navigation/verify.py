"""Offline consistency checks for the archived navigation investigation."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BOOK = "/api/teacher/gradebook"
TABLE = "#/campus/timetable"
BOARD = "#/teacher/dashboard"
ABORT = "net::ERR_ABORTED"
RESET = "net::ERR_CONNECTION_RESET"
CASES = ("switch", "wait", "http503", "disconnect", "timeout", "switch-overview", "wait-overview")


def read(path):
    return json.loads((ROOT / path).read_text(encoding="utf8"))


def digest(path):
    return hashlib.sha256((ROOT / path).read_bytes()).hexdigest()


def verify_flow(folder, expected, baseline):
    data = read(folder + "/keys9.json")
    assert data["passed"] is expected and not data["issues"]
    assert data["errors"] == ([] if expected else [[BOOK, ABORT]])
    if not expected:
        assert data["aborted"] == str(([], [[BOOK, ABORT]]))
    assert data["edge"] == baseline["edge"]
    for key in ("scriptSha256", "jarSha256", "fixtureSha256", "helpers"):
        assert data[key] == baseline[key]
    assert len(data["steps"]) == 22 and all(not s["issues"] for s in data["steps"])
    assert all((ROOT / folder / s["shot"]).is_file() for s in data["steps"])
    assert data["teacherReadback"] and data["linkReadback"] and data["draftRestored"] and data["existingIntact"]
    assert data["saved"] == data["final"] == baseline["saved"] and len(data["saved"]) == 3
    assert [p["status"] for p in data["posts"]] == [200] * 3 + [409] + [200] * 4 + [409] + [200] * 5
    print(folder, data["checkedUTC"], "passed =", expected, "errors =", data["errors"])


def verify_trace(name, edge):
    folder = ROOT / ("held" if name == "held" else "controls/" + name)
    events = [json.loads(line) for line in (folder / "trace.jsonl").read_text(encoding="utf8").splitlines()]
    kind = name.partition("-")[0]
    target = "/api/campus/overview" if name.endswith("-overview") else BOOK
    assert events[0]["edge"] == edge and events[0]["target"] == target
    assert not any(e["event"] in ("pageerror", "exception") for e in events)

    def one(event, **fields):
        match = [e for e in events if e["event"] == event and fields.items() <= e.items()]
        assert len(match) == 1, (name, event, fields, len(match))
        return match[0]

    paused = one("upstreamPaused", path=target, method="GET", status=200, current=BOARD)
    rid = paused["rid"]
    start = one("requestWillBeSent", rid=rid, current=BOARD, path=target, method="GET")
    switch = next(e for e in events if e["event"] == "folio:route-start" and e["hash"] == TABLE)
    assert events.index(paused) < events.index(switch)
    schedule = next(e for e in events if e["event"] == "responseReceived" and e["path"] == "/api/schedule")
    assert schedule["status"] == 200 and events.index(schedule) > events.index(switch)
    if kind in ("held", "switch", "timeout", "disconnect"):
        away = kind in ("held", "switch")
        reason = RESET if kind == "disconnect" else ABORT
        failed = one("loadingFailed", rid=rid, reason=reason, canceled=reason == ABORT,
                     current=TABLE if away else BOARD)
        one("failed", path=target, error=reason)
        dt = 1000 * (failed["cdpTime"] - start["cdpTime"])
        assert (events.index(switch) < events.index(failed)) == away
        assert dt >= 14900 if kind == "timeout" else 0 < dt < 15000
        print(name, rid, reason, round(dt, 2), "ms", failed["current"])
    else:
        status = 503 if kind == "http503" else 200
        one("responseReceived", rid=rid, status=status, current=BOARD)
        assert events.index(one("loadingFinished", rid=rid)) < events.index(switch)
        assert not any(e["event"] == "failed" for e in events)
        print(name, rid, "HTTP", status)
    if kind == "held":
        return
    one("held", board=True, pending=True, current=BOARD)
    one("timetable", table=True, board=False, role="TEACHER", pending=False, current=TABLE, badToasts=[])
    assert one("snapshotBefore")["state"] == one("snapshotAfter")["state"]
    one("verified", current=TABLE)
    if kind in ("timeout", "disconnect", "http503"):
        message = {"timeout": "请求超时", "disconnect": "网络连接中断", "http503": "上游服务不可用"}[kind]
        error = one("error", current=BOARD, pending=False, error="true")
        assert message in error["notice"]
        success = one("recovered", current=BOARD, pending=False, error=None)
        assert events.index(error) < events.index(success) < events.index(switch)
        assert success["updated"].startswith("更新于")
    elif kind == "wait":
        loaded = one("loaded", current=BOARD, pending=False, error=None)
        assert events.index(loaded) < events.index(switch)


def main():
    if not __debug__:
        raise RuntimeError("Run without -O")
    baseline = read("original/keys-first/keys9.json")
    assert baseline["jarSha256"] == "16ea471955efb4824143347e4dd81d7d12316973782249d2cab8bfd96dca730c"
    assert digest("original/keys9.py") == baseline["scriptSha256"]
    for folder in ("held", "controls"):
        info = read(folder + "/inputs.json")
        assert info["probeSha256"] == digest("probe.py")
        for key in ("scriptSha256", "jarSha256", "fixtureSha256", "helpers"):
            assert baseline[key] == info[key]
    for folder, expected in (("original/keys-first", False), ("original/keys", True),
                             ("pristine", True), ("held/flow", False)):
        verify_flow(folder, expected, baseline)
    for case in ("held", *CASES):
        verify_trace(case, baseline["edge"])
    print("Offline evidence consistent. Original failure remains unclassified.")


if __name__ == "__main__":
    main()
