"""Offline replay of the evidence checks. No browser, JVM, or dependency is needed."""
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import struct
import sys

HERE = Path(__file__).resolve().parent
JAR = "d75f6747d23dbf2d7588247eb8e4adc51d9d33b495b1a3905f1fbe0f323b89d3"
FIXTURE = "077c9cbbb50b955ff35a53e11c7984a8236797f29d756623b3992cb2a6d09880"
ARCHIVE = "3441b77ad9bf96ba0ac86dda5205d03b36e2d33e4aac3206c4f54ed5d515cb93"
WARNING = "课程数据不完整或存在冲突，请重试。"
CODES = ["JAVA2026A", "WEB-101", "DB-201", "PY-301"]
TITLE = {"grades": "我的成绩", "courses": "我的课程"}


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def check_samples(visit):
    full, subset = visit["full"], visit["subset"]
    assert set(full) == {"total", "items", "passLine"} and full["passLine"] == 60
    items = full["items"]
    assert full["total"] == len(items) == 4
    assert [i["code"] for i in items] == CODES
    assert [i["score"] for i in items] == [None, None, 42, 0]
    for i in items:
        pub = i["score"] is not None
        assert i["publishStatus"] == ("PUBLISHED" if pub else "UNPUBLISHED")
        assert i["statusLabel"] == ("未通过" if pub else "未公布")
        assert i["passStatus"] == ("FAILED" if pub else None)
    failed = [i for i in items if i["passStatus"] == "FAILED"]
    assert subset == dict(total=len(failed), matchedOf=4, filter="FAILED", passLine=60, items=failed)
    assert 0 < subset["total"] < full["total"]
    return items


def check_journey(case, path, items, width):
    assert set(path) == {"control", "blocked", "recovery"}
    assert path["control"] == path["recovery"]
    for stage, r in path.items():
        bad = stage == "blocked"
        assert r["method"] == "GET" and r["endpoint"] == "/api/student/courses"
        assert r["status"] == 200 and r["payload"] == ("subset" if bad else "full")
        assert r["layout"] == [width, width]
        if case == "command":
            assert "我的成绩" in r["navigation"]
            assert r["search"] == {code: [] if bad else [code + " · 课程"] for code in CODES}
            if bad:
                assert "仍可跳转" in r["message"] and WARNING in r["message"]
            else:
                assert "页面与课程" in r["message"] and WARNING not in r["message"]
            continue
        assert r["retryCount"] == int(bad)
        if bad:
            assert r["message"] == WARNING and r["retry"] == "重试"
        if case == "report":
            assert r["printButton"] == r["printCalls"] == r["papers"] == int(not bad)
            expected = [[i["code"], format(i["score"], ".1f"), i["statusLabel"]]
                        for i in items if i["publishStatus"] == "PUBLISHED"]
            assert r["rows"] == ([] if bad else expected)
        elif case in {"included", "excluded"}:
            i = items[2 if case == "included" else 0]
            assert r["target"] == i["code"] and r["missing"] == 0
            assert r["articles"] == int(not bad)
            assert r["code"] == ([] if bad else [i["code"]])
            assert r["score"] == ([] if bad or i["score"] is None else [format(i["score"], ".1f")])
            assert r["unpublished"] == int(not bad and i["score"] is None)
        else:
            assert case == "today" and r["days"] == 7 and r["empty"] == 0
            recent = max((i for i in items if i["publishStatus"] == "PUBLISHED"),
                         key=lambda i: datetime.fromisoformat(i["publishedAt"]).timestamp() if i["publishedAt"] else 0)
            assert r["reminders"] == int(not bad)
            assert r["links"] == ([] if bad else [recent["code"]])
            assert r["scores"] == ([] if bad else [format(recent["score"], ".1f")])


def check_delivery(case, items):
    origin, dest, order = case["origin"], case["destination"], case["order"]
    assert {origin, dest} == set(TITLE)
    assert case["oldHTTP"] == case["newHTTP"] == 200
    waiting, before, after, final = (case[k] for k in ("waiting", "before", "after", "final"))
    assert waiting["page"] == waiting["active"] == origin
    assert waiting["loading"] and waiting["pending"] == 1 and not waiting["rows"]
    assert before == after
    assert before["page"] == before["active"] == final["page"] == final["active"] == dest
    assert not any(v["errors"] for v in (waiting, before, after, final))
    assert final["title"] == TITLE[dest] and not final["loading"] and final["pending"] == 0
    assert final["rows"] == [["PY-301", "0.0", "未通过"]] and final["search"] == "PY-301"
    if order == "newFirst":
        assert before == final and before["focus"] == "student-course-search"
    else:
        assert order == "oldFirst" and before["pending"] == 1 and before["loading"]
        assert not before["rows"] and before["title"] is None
        assert before["focus"] == final["focus"] == "today"
    trace = case["trace"]
    assert trace["sameFocus"] and trace["sameNode"] and not trace["focus"] and trace["edits"] == 0
    assert trace["events"] == [
        dict(name="start", page=origin, aborted=False),
        dict(name="abort", page=dest),
        dict(name="release", page=dest),
        dict(name="headers", page=dest, status=200),
        dict(name="body", page=dest, rows=[[i["code"], i["score"]] for i in items]),
        dict(name="settled", page=dest, pending=before["pending"]),
    ]


def verify(folder):
    raw = (folder / "evidence.json").read_bytes()
    data = json.loads(raw)
    assert data["db"] == "H2" and data["engine"] == "msedge"
    assert data["script"] == digest(HERE / "collect_continuity.py")
    assert data["fixture"] == FIXTURE
    assert isinstance(data["jar"], str) and len(bytes.fromhex(data["jar"])) == 32
    assert [visit["width"] for visit in data["visits"]] == [320, 1280]
    journeys = late = photos = 0
    for visit in data["visits"]:
        width = visit["width"]
        assert not visit["errors"]
        items = check_samples(visit)
        assert set(visit["journeys"]) == {"report", "included", "excluded", "today", "command"}
        for case, path in visit["journeys"].items():
            check_journey(case, path, items, width)
            journeys += 1
        assert len(visit["late"]) == 4
        assert {(r["origin"], r["order"]) for r in visit["late"]} == {
            (origin, order) for origin in TITLE for order in ("newFirst", "oldFirst")}
        for case in visit["late"]:
            check_delivery(case, items)
            late += 1
        expected = {"320-report.png", "320-late-grades.png"} if width == 320 else {"1280-command.png"}
        assert set(visit["photos"]) == expected
        for filename, expected_hash in visit["photos"].items():
            photo = folder / filename
            assert digest(photo) == expected_hash
            png = photo.read_bytes()
            assert png.startswith(b"\x89PNG\r\n\x1a\n")
            w, h = struct.unpack(">II", png[16:24])
            assert 200 <= w <= width and 120 <= h <= 920
            photos += 1
    if folder == HERE:
        assert data["jar"] == JAR and sha256(raw).hexdigest() == ARCHIVE
    print(f"PASS | {journeys} 组正常、子集拦截与恢复 | {late} 组旧响应读完且页面与焦点稳定 | {photos} 张截图")
    print("JAR SHA-256", data["jar"])
    print("evidence.json SHA-256", sha256(raw).hexdigest())


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) > 2:
        raise SystemExit("Use python -B -X utf8 verify_continuity.py [EVIDENCE_DIRECTORY] without -O")
    verify(Path(sys.argv[1]).resolve() if len(sys.argv) == 2 else HERE)
