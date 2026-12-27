"""Check both archived runs, or one new observation directory with an optional JAR."""
from collections import Counter
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import struct
import sys

HERE = Path(__file__).resolve().parent
FIXTURE = "077c9cbbb50b955ff35a53e11c7984a8236797f29d756623b3992cb2a6d09880"
ARCHIVE = {
    "before": ("d75f6747d23dbf2d7588247eb8e4adc51d9d33b495b1a3905f1fbe0f323b89d3",
               "d4bbabc3f05d5bf71b3225c3dfd000d273ceb7ef4a6168d20c301377d9d8df1d"),
    "after": ("cf6d1670a79a6052dc65922ce4bfab0df75dd260bb107e837c69c559a82d7407",
              "92384ea83c810101326869961a1dffecc12fae9210e0247d44fa105d3e9f2c91"),
}
INVALID = {"noContent", "object", "noName", "emptySno", "noClass", "foreignId", "classConflict"}
ROWS = [["DB-201", "42.0", "未通过"], ["PY-301", "0.0", "未通过"]]
COURSE_ERROR = "课程数据不完整或存在冲突，请重试。"
PROFILE_ERROR = "个人资料不完整或与当前账号不符，请重试。"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def profile(case):
    if case == "noContent":
        return dict(http=204, fields="noContent")
    fields = dict(studentId="same", name="same", sno="same", classId="same", className="same",
                  classLabel="absent")
    changes = {
        "object": dict.fromkeys(fields, "absent"),
        "noName": dict(name="absent"),
        "emptySno": dict(sno="empty"),
        "noClass": dict(classId="null", className="null"),
        "foreignId": dict(studentId="different"),
        "classConflict": dict(classLabel="unassigned"),
        "unassigned": dict(classId="null", className="null", classLabel="unassigned"),
    }
    fields.update(changes.get(case, {}))
    return dict(http=200, fields=fields)


def check_state(row, view, case, width, old):
    subset = case == "subset"
    assert row["courses"] == (dict(http=200, total=2, filter="FAILED", matchedOf=4) if subset else
                              dict(http=200, total=4, filter=None, matchedOf=None))
    if view == "today":
        assert "profile" not in row
    else:
        assert row["profile"] == profile(case)
    assert row["layout"] == [width, width] and row["pending"] == 0
    valid = case in ("normal", "unassigned")
    exposed = old and case in INVALID - {"noContent"}
    show = valid or exposed
    crashed = old and case == "noContent" and view == "detail"
    assert row["pageErrors"] == (["TypeError"] if crashed else [])
    assert row["skeleton"] == (3 if crashed else 0)
    retry = not show and not crashed
    assert row["retry"] == ("重试" if retry else "")
    assert row["networkFailure"] is (old and retry)
    warning = row["warning"]
    if not retry:
        assert warning == ""
    elif old:
        expected = COURSE_ERROR if subset else "Cannot read properties of null (reading 'name')"
        assert warning.splitlines() == [expected, "连接失败"]
    else:
        assert warning == (COURSE_ERROR if subset else PROFILE_ERROR)
    assert row["printButton"] == row["printCalls"] == row["papers"] == int(show and view == "report")
    assert row["articles"] == int(show and view == "detail")
    scores = ["42.0", "0.0"] if view == "report" else ["42.0"]
    assert row["scores"] == (scores if show else []) and row["visibleScores"] == len(row["scores"])
    if view == "report":
        assert row["rows"] == (ROWS if show else []) and row["printRows"] == len(row["rows"])
    elif view == "detail":
        assert row["codes"] == (["DB-201"] if show else []) and row["missing"] == 0
    else:
        assert view == "today" and row["empty"] == 0 and row["days"] == 7
        assert row["reminders"] == int(show) and row["links"] == (["DB-201"] if show else [])
        return
    assert row["nameShown"] is (show and case not in ("noName", "object"))
    assert row["snoShown"] is (show and case not in ("emptySno", "object"))
    label = "unassigned" if case in ("unassigned", "object", "noClass") else "assigned"
    assert row["affiliation"] == (label if show else "absent")


def verify(folder, jar=None):
    raw = (folder / "evidence.json").read_bytes()
    data = json.loads(raw)
    stage = data["stage"]
    assert stage in ("before", "after")
    old = stage == "before"
    assert data["db"] == "H2" and data["engine"] == "msedge"
    assert data["fixture"] == FIXTURE and data["script"] == digest(HERE / "collect_profile.py")
    assert len(bytes.fromhex(data["jar"])) == 32 and data["browser"] and data["playwright"]
    assert datetime.fromisoformat(data["utc"]).tzinfo is not None
    if folder in (HERE / "before", HERE / "after"):
        assert folder.name == stage
        assert (data["jar"], sha256(raw).hexdigest()) == ARCHIVE[stage]
    if jar is not None:
        assert digest(jar) == data["jar"]
    assert [v["width"] for v in data["visits"]] == [320, 1280]
    total = Counter()
    for visit in data["visits"]:
        width = visit["width"]
        assert visit["accountMatches"] is True and not visit["faults"]
        assert visit["full"] == [["JAVA2026A", None], ["WEB-101", None], ["DB-201", 42], ["PY-301", 0]]
        assert visit["subset"] == ["DB-201", "PY-301"]
        control = visit["controls"]
        assert set(control) == {"report", "detail", "today"}
        for view, row in control.items():
            check_state(row, view, "normal", width, old)
        expected = {(v, c) for v in ("report", "detail") for c in INVALID | {"unassigned", "subset"}}
        expected.add(("today", "subset"))
        observations = visit["observations"]
        assert len(observations) == len(expected) == 19
        assert {(r["view"], r["case"]) for r in observations} == expected
        for record in observations:
            view, case, attempt = record["view"], record["case"], record["attempt"]
            check_state(attempt, view, case, width, old)
            if case == "unassigned":
                assert set(record) == {"view", "case", "attempt"}
                assert attempt == dict(control[view], profile=profile(case), affiliation="unassigned")
                total["unassigned"] += 1
                continue
            method = "retry" if attempt["retry"] else "reopen"
            assert record["method"] == method and record["recovery"] == control[view]
            total[method] += 1
            total["exposed"] += bool(attempt["scores"])
            total["prints"] += attempt["printCalls"]
            total["errors"] += len(attempt["pageErrors"])
            total["network"] += int(attempt["networkFailure"])
        expected_images = {"320-object.png", "320-recovered.png"} if width == 320 else {"1280-subset.png"}
        assert set(visit["photos"]) == expected_images
        for name, expected_hash in visit["photos"].items():
            png = (folder / name).read_bytes()
            assert sha256(png).hexdigest() == expected_hash and png.startswith(b"\x89PNG\r\n\x1a\n")
            w, h = struct.unpack(">II", png[16:24])
            assert 200 <= w <= width and 100 <= h <= 920
    assert total == (Counter(unassigned=4, retry=8, reopen=26, exposed=24, prints=12, errors=2, network=8)
                     if old else Counter(unassigned=4, retry=34))
    print("旧版缺陷复现一致" if old else "新版拦截与恢复通过",
          f"| 28 组无效资料、6 组课程子集、4 组合法未分班 | 重试 {total['retry']}、重新打开 {total['reopen']}",
          f"| 异常时显示分数 {total['exposed']}、打印 {total['prints']}、页错 {total['errors']}、误报连接失败 {total['network']}")
    print("JAR SHA-256", data["jar"])
    print("evidence.json SHA-256", sha256(raw).hexdigest())


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) > 3:
        raise SystemExit("Use python -B -X utf8 verify_profile.py [DIRECTORY [JAR]] without -O")
    if len(sys.argv) == 1:
        for stage in ("before", "after"):
            verify(HERE / stage)
    else:
        verify(Path(sys.argv[1]).resolve(), Path(sys.argv[2]) if len(sys.argv) == 3 else None)
