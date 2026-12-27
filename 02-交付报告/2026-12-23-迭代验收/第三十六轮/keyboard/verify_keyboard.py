"""Verify archived or fresh R36 keyboard observations. Python standard library only."""
from collections import Counter
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ARCHIVE = HERE / "evidence.json"
ARCHIVE_HASH = "34fefe2a49f230698faeed11d4bcfd305a1997ba4b831d0bf88349cffbf13c8c"
JAR = "cf6d1670a79a6052dc65922ce4bfab0df75dd260bb107e837c69c559a82d7407"
FIXTURE = "077c9cbbb50b955ff35a53e11c7984a8236797f29d756623b3992cb2a6d09880"
RETRY = {"today":"#retry-letter", "detail":"#retry-detail", "report":"#retry-report"}
OUTAGE = "服务暂时不可用，请稍后刷新。如果刚刚提交了操作，请先核对结果，避免重复提交。"
OBSERVED = {
    "date": (dict(http=200, total=4, code="DB-201", publishedAt="2026-09-31T15:42:00+08:00"),
             "课程数据不完整或存在冲突，请重试。", []),
    "503": (dict(http=503, body=dict(code=503, message=OUTAGE, error="SERVICE_UNAVAILABLE")),
            OUTAGE, ["SERVICE_UNAVAILABLE"]),
    "disconnect": (dict(http=None, failure="net::ERR_INTERNET_DISCONNECTED"),
                   "网络连接中断，请检查网络。请恢复连接后重试。", ["NETWORK_ERROR"]),
}
BASE = [["JAVA2026A",None,"未公布"], ["WEB-101",None,"未公布"],
        ["DB-201",42.0,"未通过"], ["PY-301",0.0,"未通过"]]


def check(row, width):
    view = row["view"]
    fault, message, codes = OBSERVED[row["case"]]
    assert row["fault"] == fault
    error, recovery, path = row["error"], row["recovery"], row["tabs"]
    today, detail, report = view == "today", view == "detail", view == "report"
    for stage in (error, recovery):
        assert stage["pending"] == stage["skeleton"] == stage["prints"] == 0
        assert stage["layout"] == [width, width]
        assert stage["days"] == (7 if today else 0)
        assert stage["connectionFailure"] is False
    assert error["retry"] == 1 and error["courseRequests"] == ["GET"]
    assert all(error[key] == 0 for key in ("scores","articles","reports","envelopes","printButton"))
    assert error["role"] == "alert" and error["button"] == "重试" and error["heading"] == "读取失败"
    assert error["codes"] == codes and error["alert"] == "\n".join([message, *codes])
    assert error["fullText"] == "读取失败\n\n" + error["alert"] + "\n\n重试"
    assert error["focusVisible"] is True and 0 < len(path) <= 60 and path[-1] == RETRY[view]
    assert RETRY[view] not in path[:-1]
    expected = [["Tab", before, True] for before in [error["focus"], *path[:-1]]]
    assert recovery["keys"] == expected + [["Enter", RETRY[view], True]]
    assert recovery["courseRequests"] == ["GET", "GET"] and recovery["http"] == 200
    assert recovery["sameCoursePayload"] is True and recovery["retry"] == 0
    assert recovery["envelopes"] == int(today) and recovery["articles"] == int(detail)
    assert recovery["reports"] == recovery["printButton"] == int(report)
    assert recovery["scores"] == (2 if report else 1)
    if today:
        assert recovery["sealed"] is True
        assert recovery["reveal"] == ("Enter" if recovery["nextTab"] == "#marksNote" else "click")
    else:
        assert recovery["profileHttp"] == 200 and recovery["sameProfile"] is True
        assert recovery["nameMatches"] is True and recovery["snoMatches"] is True
    if report:
        assert recovery["rows"] == [["DB-201","42.0","未通过"],["PY-301","0.0","未通过"]]
    else:
        assert recovery["code"] == "DB-201" and recovery["score"] == "42.0"
    return (view, len(path), error["focus"], recovery["focus"], recovery["nextTab"])


def verify(path):
    raw = path.read_bytes()
    if path == ARCHIVE:
        assert sha256(raw).hexdigest() == ARCHIVE_HASH
    data = json.loads(raw)
    assert data["jar"] == JAR and data["fixture"] == FIXTURE
    assert data["script"] == sha256((HERE / "collect_keyboard.py").read_bytes()).hexdigest()
    assert data["db"] == "H2:mem" and data["engine"] == "msedge"
    assert data["browser"] and data["playwright"] and datetime.fromisoformat(data["utc"]).tzinfo
    assert data["endpoint"] == "/api/student/courses"
    assert [visit["width"] for visit in data["visits"]] == [320, 1280]
    focus = Counter()
    for visit in data["visits"]:
        assert visit["accountMatches"] is True and visit["baseline"] == BASE and visit["errors"] == []
        assert Counter((row["view"], row["case"]) for row in visit["cases"]) == Counter(
            (v, c) for v in RETRY for c in OBSERVED)
        for row in visit["cases"]:
            focus[check(row, visit["width"])] += 1
    print("18/18 error text, diagnostic codes, Tab/Enter and personal data verified")
    for (view, tabs, before, after, next_tab), n in focus.items():
        print(f"{view} x{n} | error focus {before} | {tabs} Tabs | recovered focus {after} | next Tab {next_tab}")
    print("Recovered with focus on BODY:", sum(n for key, n in focus.items() if key[3] == "BODY"), "/ 18")


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) > 2:
        raise SystemExit("Use python -B -X utf8 verify_keyboard.py [JSON] without -O")
    verify(Path(sys.argv[1]).resolve() if len(sys.argv) == 2 else ARCHIVE)
