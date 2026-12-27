"""Check the two archived Edge runs without a server, browser, or third-party packages."""
from copy import deepcopy
from datetime import datetime, timedelta
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from approval.verify import FIXTURE, SEED, code, digest, read, segment, sha

INITIAL = "253731a8ac6cf426affe5ecf10bd4f2452863cd42c43b4751ecb1a370ace90da"
RETURN = "已返回申请第 1 页，回车定位本页"
BUSY = "正在查找全部已通过的补课，按 Esc 返回本页…"
CHANGE = "补课结果已变化，已返回本页。请点“查全部”重新查询。"
ORIGINAL = digest("先核对其他年级的安排")
UPDATED = digest("核实时间后再确认教室")
PAGES = dict(first=1, older=2, refresh=1, recheck=2, restart=1, second=2, lookup=1, explicit=1)


def same(actual, expected):
    # Reject JSON booleans substituted for integer counters and vice versa.
    assert json.dumps(actual, sort_keys=True, allow_nan=False) == json.dumps(expected, sort_keys=True, allow_nan=False)


def check_timeline(timeline, initial):
    events = [
        "act:first held:first receive:first shown:initial",
        "act:older held:older act:refresh held:refresh receive:refresh shown:refreshed",
        "B:submit B:readback act:recheck held:recheck receive:older",
        "shown:stale local:dismissed" if initial else "waiting:recheck receive:recheck local:changed",
        "act:restart held:restart receive:restart shown:restarted",
        "act:second held:second receive:second shown:second local:beforeEdit",
        "act:lookup held:lookup local:typed local:returned receive:lookup",
        "shown:displaced local:restored" if initial else "local:preserved",
        "act:explicit held:explicit receive:explicit shown:explicit local:final",
    ]
    labels, times = zip(*timeline, strict=True)
    assert list(labels) == " ".join(events).split()
    assert all(type(t) is int and t > 0 for t in times) and list(times) == sorted(set(times))


def views(old, new, initial):
    def page(order, n):
        return dict(page=n, focus="first", ids=segment(order, n),
                    status=f"全部匹配 {len(order)} 条 · 第 {n} / 21 页 · Esc 返回申请第 1 页")

    def local(draft=ORIGINAL, status=RETURN, focus="input", **state):
        return dict(draft=draft, query="JAVA2026A", status=status, focus=focus, **state)

    expected = dict(initial=page(old, 1), refreshed=page(old, 1), restarted=page(new, 1),
                    second=page(new, 2), beforeEdit=local(), explicit=page(new, 1), final=local(UPDATED))
    for step, control in (("typed", "draft"), ("returned", "search")):
        expected[step] = local(UPDATED, BUSY if initial else RETURN, control, busy=initial)
    if initial:
        expected.update(stale=page(old, 2), dismissed=local(), displaced=page(new, 1), restored=local(UPDATED))
    else:
        expected.update(changed=local(status=CHANGE), preserved=local(UPDATED, RETURN, "search", busy=False))
    return expected


def check_sample(sample, width, folder, old, new, initial, requests):
    check_timeline(sample["timeline"], initial)
    steps = sample["steps"]
    assert list(steps) == list(PAGES)
    first, last = (code(steps[key]["reads"][0]["version"]) for key in ("first", "restart"))
    assert first != last
    queries = []
    for key, number in PAGES.items():
        order, version = (old, first) if key in ("first", "older", "refresh") else (new, last)
        reads = []
        if key != "recheck" or not initial:
            request = code(steps[key]["reads"][0]["request"])
            assert request not in requests
            requests.add(request)
            queries.append(["GET", number])
            reads.append(dict(http=200, delivered=200, request=request, total=len(order),
                              ids=segment(order, number), version=version))
        same(steps[key], dict(control="next" if number == 2 else "search", page=number,
                              actions=["click" if key == "lookup" else "Enter"], reads=reads))
    screenshots = {}
    for name in ("outcome", "second", "draft", "focus"):
        path = folder / f"{width}-{name}.png"
        assert path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
        screenshots[path.name] = sha(path)
    expected = dict(width=width, actor=digest("adm_01"), screens=screenshots, steps=steps, queries=queries,
                    timeline=sample["timeline"], views=views(old, new, initial), busyAfterRefresh=False,
                    busyAfterOlder=not initial, shiftTabs=1, deskWrites=0)
    if not initial:
        expected["visibleWhileWaiting"] = segment(old, 1)
    same(sample, expected)
    return first, last


def verify(data, folder, jar, initial):
    assert data["jar"] == code(jar)
    assert data["script"] == sha(HERE / "capture.py") and data["shared"] == sha(HERE.parent / "approval/collect.py")
    assert data["seed"] == SEED and data["fixture"] == FIXTURE
    assert data["store"] == "H2" and data["engine"] == "msedge"
    assert re.fullmatch(r"\d+(?:\.\d+){3}", data["browser"])
    assert datetime.fromisoformat(data["utc"]).utcoffset() == timedelta()
    same(data["pageErrors"], 0)
    outcome = data["outcome"]
    old = [code(outcome["original"])] + [digest(f"{n:032d}") for n in range(501, 0, -1)]
    new = [code(outcome["incoming"])] + old
    assert len(set(new)) == 503
    same(outcome, dict(after="APPROVED", by=digest("adm_31"), draftStatus="OFFICE", day=["2037-09-15"],
                       original=old[0], incoming=new[0], request=code(outcome["request"]), http=200))
    requests = {outcome["request"]}
    versions = {check_sample(s, w, folder, old, new, initial, requests)
                for s, w in zip(data["samples"], (320, 1280), strict=True)}
    assert len(versions) == 1
    return len(requests) - 1


def reject_changes(data, folder, jar, initial):
    sample = data["samples"][0]
    older = sample["steps"]["older"]["reads"][0]
    changes = [
        (("jar",), digest("other")),
        (("shared",), digest("other")),
        (("outcome", "by"), digest("adm_01")),
        (("outcome", "draftStatus"), "APPROVED"),
        (("samples", 0, "timeline", 9, 0), "receive:older"),
        (("samples", 1, "timeline", -1, 1), 1),
        (("samples", 0, "steps", "recheck", "reads"), [older] if initial else []),
        (("samples", 0, "steps", "restart", "reads", 0, "request"), older["request"]),
        (("samples", 0, "steps", "second", "reads", 0, "version"), older["version"]),
        (("samples", 1, "queries", 1, 1), 1),
        (("samples", 0, "busyAfterOlder"), initial),
        (("samples", 1, "views", "second", "ids", 0), older["ids"][0]),
        (("samples", 0, "shiftTabs"), True),
        (("samples", 1, "views", "returned", "busy"), not initial),
        (("samples", 0, "views", "final", "draft"), ORIGINAL),
        (("samples", 1, "deskWrites"), 1),
        (("samples", 0, "screens", "320-focus.png"), digest("other")),
    ]
    if initial:
        changes.extend([
            (("samples", 0, "views", "stale", "status"), CHANGE),
            (("samples", 1, "views", "displaced", "focus"), "search"),
        ])
    else:
        changes.extend([
            (("samples", 0, "visibleWhileWaiting"), older["ids"]),
            (("samples", 1, "views", "changed", "status"), ""),
            (("samples", 0, "views", "preserved", "focus"), "first"),
            (("samples", 1, "views", "preserved", "draft"), ORIGINAL),
        ])
    for path, new in changes:
        copy = deepcopy(data)
        target = copy
        for key in path[:-1]:
            target = target[key]
        assert json.dumps(target[path[-1]]) != json.dumps(new)
        target[path[-1]] = new
        try:
            verify(copy, folder, jar, initial)
        except (AssertionError, IndexError):
            continue
        raise AssertionError(path)
    return len(changes)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) not in (1, 4):
        raise SystemExit("Remove -O. Optional arguments: BEFORE_DIR AFTER_DIR CURRENT_JAR")
    if len(sys.argv) == 4:
        before, after, current = map(Path, sys.argv[1:])
        expected = sha(current)
    else:
        before, after = HERE / "before", HERE / "after"
        assert read(HERE.parent / "initial/rebuild.json")["jarSha256"] == INITIAL
        expected = read(HERE.parent / "rebuild.json")["jarSha256"]
    assert expected != INITIAL
    left, right = (read(folder / "evidence.json") for folder in (before, after))
    counts = verify(left, before, INITIAL, True), verify(right, after, expected, False)
    assert counts == (14, 16) and left["browser"] == right["browser"]
    for key in ("original", "incoming", "request"):
        assert left["outcome"][key] != right["outcome"][key]
    negatives = reject_changes(left, before, INITIAL, True) + reject_changes(right, after, expected, False)
    print(f"PASS 2 builds x 2 widths, {counts[0]} to {counts[1]} reads, 16 screenshots, {negatives} negatives")
