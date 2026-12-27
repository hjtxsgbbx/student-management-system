"""Validate content and keystrokes, then print observed focus, without assigning a score."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys

RETRY = {"today": "#retry-letter", "detail": "#retry-detail", "report": "#retry-report"}
CASES = ("date", "503", "disconnect", "repeat", "move-error", "move-success", "leave-error", "leave-success")
WARNINGS = {
    "date": ("课程数据不完整或存在冲突，请重试。", []),
    "503": ("服务暂时不可用，请稍后刷新。如果刚刚提交了操作，请先核对结果，避免重复提交。", ["SERVICE_UNAVAILABLE"]),
    "disconnect": ("网络连接中断，请检查网络。请恢复连接后重试。", ["NETWORK_ERROR"]),
}


def check(row):
    case, view, keys = row["case"], row["view"], row["keys"]
    leave = case.startswith("leave-")
    modes = [case if case in WARNINGS else "503"]
    if case == "repeat":
        modes.append("disconnect")
    shown = [] if case == "leave-error" else modes[:]
    if shown:
        modes.append("success")
    assert [r["mode"] for r in row["requests"]] == modes
    assert row["requestsSeen"] == ["GET"] * (len(modes) + int(leave))
    for item in row["requests"]:
        if item["mode"] == "disconnect":
            assert item["failure"] == "net::ERR_INTERNET_DISCONNECTED"
        else:
            assert item["http"] == (503 if item["mode"] == "503" else 200) and item["payloadMatches"]
    assert row["errors"] == [] and row["prints"] == row["overflow"] == 0
    assert all(trusted and key in ("Tab", "Enter") for key, _, trusted in keys)
    retry = RETRY[view]
    indices = [i for i, (key, focus, _) in enumerate(keys) if key == "Enter" and focus == retry]
    assert len(shown) == len(row["failures"]) == len(indices)
    for mode, state, i in zip(shown, row["failures"], indices):
        text, codes = WARNINGS[mode]
        assert state["codes"] == codes and state["text"] == "读取失败\n\n" + "\n".join([text, *codes]) + "\n\n重试"
        path = [state["focus"], *state["tabs"]]
        count = state["tabCount"]
        assert count == len(path) - 1 and retry not in path[:-1] and path[-1] == state["atRetry"]["focus"] == retry
        assert keys[i-count:i] == [["Tab", focus, True] for focus in path[:-1]]
    if case == "repeat":
        entry = {"today": "rail:today", "detail": "link:courses", "report": "link:report"}[view]
        assert keys[len(row["entryTabs"])] == ["Enter", entry, True]
    if case.startswith(("move-", "leave-")):
        before = row["delay"]["before"]
        assert before["focus"] == ("#student-course-search" if leave else "rail:courses")
        assert before["centerVisible"] and before["focusVisible"]
    if leave:
        assert row["destination"] == "#/student/courses" and ["Enter", "rail:courses", True] in keys
        assert "recovery" not in row
        return
    recovered = row["recovery"]
    assert ["Tab", recovered["focus"], True] in keys[indices[-1]+1:]
    if view != "today":
        assert recovered["profileMatches"]
    if view == "report":
        assert recovered["rows"] == [["DB-201", "42.0", "未通过"], ["PY-301", "0.0", "未通过"]]
    else:
        assert recovered["code"] == "DB-201" and recovered["score"] == "42.0"
        if view == "today":
            assert recovered["sealed"] and keys[-1] == ["Enter", "#marksNote", True]


def describe(state):
    return "{} (center={}, :focus-visible={})".format(state["focus"], int(state["centerVisible"]), int(state["focusVisible"]))


def verify(file):
    data = json.loads(file.read_bytes())
    assert data["script"] == sha256(Path(__file__).with_name("collect_focus.py").read_bytes()).hexdigest()
    assert data["engine"] == "msedge" and data["db"] == "H2:mem" and data["endpoint"] == "/api/student/courses"
    assert data["badPublishedAt"] == "2026-09-31T15:42:00+08:00"
    rows = data["rows"]
    assert Counter((r["width"], r["view"], r["case"]) for r in rows) == Counter(
        (width, view, case) for width in (320, 1280) for view in RETRY for case in CASES)
    summary = Counter()
    for row in rows:
        check(row)
        case = row["case"]
        if case in WARNINGS or case == "repeat":
            errors = " / ".join(f"{describe(f)} + {f['tabCount']} Tab" for f in row["failures"])
            ok = row["recovery"]
            summary[f"{row['view']} {'once' if case in WARNINGS else case}: {errors} -> {describe(ok)} -> {describe(ok['nextTab'])}"] += 1
        else:
            d = row["delay"]
            kept = d["sameElement"] and d["before"]["focus"] == d["after"]["focus"] and not d["moves"]
            summary[f"{case}: {row['view']} {describe(d['before'])} -> {describe(d['after'])}, retained={kept}"] += 1
    print(file.name, "Edge", data["browser"], "JAR", data["jar"])
    print("48 journeys verified. Observations are reported separately.")
    for line, count in summary.items():
        print(f"{count:2} x {line}")
    return data["fixture"]


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) < 2:
        raise SystemExit("python -B -X utf8 verify_focus.py BEFORE_JSON [AFTER_JSON ...]")
    assert len({verify(Path(path)) for path in sys.argv[1:]}) == 1, "fixture changed"
