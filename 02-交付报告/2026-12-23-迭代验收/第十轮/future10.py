"""从 backend 运行。平移第九轮教学学期，用真实时钟复跑。--tie 单独测试同分选择。"""
import argparse
from datetime import date, datetime, timedelta
from hashlib import file_digest, sha256
from itertools import pairwise, product
import json
from math import prod
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory


ORIGIN = date(2027, 1, 4)
RESOURCES = Path("src/test/resources")
FIXTURE = RESOURCES / "verification/teaching-fixture.sql"
HELPERS = (
    "local_test_server", "page_evidence", "weekly_trial", "schedule_ui_test", "verify_routes",
    "verify_weekly_plans", "e2e_test", "enterprise_ui_test", "campus_test_server",
    "verify_mysql", "run_all_tests",
)
# 用 LF 统一换行后核对原文。接受 Git 的 CRLF 检出，不接受其他脚本或教学数据。
SOURCES = {
    "real9.py": "e65ac78a0cad714433159a0655edbc5c4d56a796cddbc9f72ff6ce764e861331",
    "keys9.py": "479e6beeae1330c670b6f1c577d2bcf321cdf7df7720b54f9fa414e26e9d9335",
    "tied.py": "22ac7b1c9da210982d3c15eb0db48d5adb7ddd73d43472d1d9517c3115b8d74b",
    FIXTURE.name: "c2e6d90f44bcb39acc64fef301c153a6e4adb7d0a03eae78cc3c5580b9aa3cab",
}
RUNS = {"real9": 4, "keys9": 22, "tied": 1}


def digest(path):
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def tie_script(data, preference):
    """沿用 real9 的真实预览、送审和读回。只换题目与独立枚举的末级比较方向。"""
    prefix, marker, _ = data.partition(b"CASES = [")
    _, end, rest = data.partition(b"def time_of(m):")
    assert marker and end and preference in ("earlier", "later")
    case = b'CASES = [("equal", 4, 90, [540]*4, {2:(540,630), 3:(540,630)}, None)]\n\n\n'
    data = prefix + case + end + rest
    if preference == "later":
        old = b"best = min((score(candidate) for candidate in product(*domain)), default=None)"
        new = (b"best = min(map(score, product(*domain)), default=None, "
               b"key=lambda r: (r[0], r[1], tuple(-m for m in r[2])))")
        assert data.count(old) == 1
        data = data.replace(old, new)
    return data


def shifted(source, year, tie=None):
    """显式列出每一处替换。日期相加而非全局替换年份，保留账号、课程号、建档时间。"""
    anchor = date(year, 1, 4)
    delta = anchor - ORIGIN
    assert delta.days % 7 == 0
    days = ("2026-09-01", "2027-01-31", "2026-12-14", "2026-12-15", "2027-01-08",
            "2027-01-12", "2027-01-19", "2027-01-26")
    moved = {d: (date.fromisoformat(d) + delta).isoformat() for d in days}
    sql = {"2026 秋季学期": f"{year - 1} 秋季学期"}
    sql.update({f"'{d}'": f"'{moved[d]}'" for d in days[:5]})
    three = {d: moved[d] for d in days[5:]}
    edits = {
        FIXTURE: sql,
        Path("real9.py"): {"date(2027,1,start_day)": f"date({year},1,start_day)"},
        Path("keys9.py"): {**three, "20270112": f"{year}0112"},
        Path("tied.py"): three,
    }
    copies, hashes = {}, {}
    for path, replacements in edits.items():
        if tie and path.name in ("keys9.py", "tied.py"):
            continue
        raw = (path if path == FIXTURE else source / path).read_bytes()
        data = raw.replace(b"\r\n", b"\n")
        if sha256(data).hexdigest() != SOURCES[path.name]:
            raise ValueError(f"原文件内容不匹配，停止执行 {path}")
        for old, new in replacements.items():
            if data.count(old.encode()) != (2 if old == "20270112" else 1):
                raise ValueError(f"日期替换数量不符 {path} {old}")
            data = data.replace(old.encode(), new.encode())
        if tie and path.name == "real9.py":
            data = tie_script(data, tie)
        copies[path] = data
        hashes[path.name] = dict(original=sha256(raw).hexdigest(), shifted=sha256(data).hexdigest())
    plan = dict(year=year, anchor=anchor.isoformat(), shiftWeeks=delta.days // 7, dates=moved, sha256=hashes)
    if tie:
        plan["tieBreak"] = tie
    return copies, plan


def launch(out, jar, copies, jar_hash):
    with TemporaryDirectory(dir=out) as tmp:
        work = Path(tmp)
        # 原 local_test_server 按自己的目录寻找测试资源。副本在临时树中自动选中平移后的 SQL。
        for path, data in copies.items():
            (work / path).parent.mkdir(parents=True, exist_ok=True)
            (work / path).write_bytes(data)
        resources = [RESOURCES / "application-verification.yml", RESOURCES / "demo/demo-accounts.json"]
        for path in resources + [Path("tools") / f"{name}.py" for name in HELPERS]:
            (work / path).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, work / path)
        package = Path(shutil.copyfile(jar, work / "app.jar"))
        assert digest(package) == jar_hash
        for name in RUNS:
            if Path(f"{name}.py") not in copies:
                continue
            args = [package, out / name] if name == "tied" else ["--jar", package, "--out", out / name]
            subprocess.run([sys.executable, "-B", "-X", "utf8", f"{name}.py", *args], cwd=work, check=True)
            assert digest(package) == digest(jar) == jar_hash


def clock(m):
    return f"{m // 60:02d}:{m % 60:02d}"


def check_choices(case, tie):
    """从冲突区间重建候选，再枚举两级最优集合，最后按周选择较早或较晚。"""
    record = case["enumeration"]
    duration = case["minutes"]
    domain = []
    for i, start in enumerate(case["starts"], 1):
        if str(i) not in case["occupied"]:
            domain.append([start])
            continue
        left, right = case["occupied"][str(i)]
        assert start < right and start + duration > left
        domain.append([m for m in range(start-180, start+181, 15)
                       if 0 <= m and m+duration < 1440 and (m+duration <= left or m >= right)])
    assert len(domain) == 4 and record["domain"] == domain
    assert record["combinations"] == prod(map(len, domain))
    blocked = [i for i, times in enumerate(domain, 1) if not times]
    assert blocked == ([case["failedWeek"]] if case["failedWeek"] else [])
    events = case["pagePostsBeforeSubmit"]
    assert all(event["status"] == 200 for event in events)
    checks = [e for e in events if e["path"] == "/api/schedule/sessions"]
    assert len(checks) == (1 if blocked else 2)
    assert all(e["body"]["preview"] and not e["result"]["saved"] for e in checks)
    assert {str(c["row"]) for c in checks[0]["result"]["conflicts"]} == set(case["occupied"])
    timelines = {e["body"]["slot"]["start"]: e["result"]["roomTimeline"]
                 for e in events if e["path"] == "/api/schedule/suggestions"}
    for week in map(int, case["occupied"]):
        timeline = timelines[clock(case["starts"][week-1])]
        free = sorted(t["start"][:5] for t in timeline if week not in t["conflictWeeks"])
        assert len(timeline) == 25 and free == list(map(clock, domain[week-1]))

    def objective(times):
        distance = sum(abs(a - b) for a, b in zip(case["starts"], times, strict=True))
        return distance, sum(a != b for a, b in pairwise(times))

    minimum = min(map(objective, product(*domain)), default=None)
    winners = [list(t) for t in product(*domain) if objective(t) == minimum]
    if tie:
        assert case["starts"] == [540]*4 and case["minutes"] == 90
        assert case["occupied"] == {"2": [540, 630], "3": [540, 630]}
        assert minimum == (180, 2) and winners == [[540, 450, 450, 540], [540, 630, 630, 540]]
    else:
        assert len(winners) <= 1, "原四组应在换时次数一级就可分出胜负"
    select = max if tie == "later" else min
    best = [*minimum, select(winners)] if winners else None
    assert record["optimum"] == best
    if best:
        assert case["submitted"]["weeklyStarts"] == best[2] and case["submitted"]["retryOf"] == case["parent"]
        proposed = [dict(courseId="crs_01", roomId="rm_a", date=day, start=clock(m), end=clock(m+duration))
                    for m, day in zip(best[2], case["dates"], strict=True)]
        assert checks[1]["body"]["rows"] == proposed and not checks[1]["result"]["conflicts"]
        assert case["readback"]["teacher"] == case["readback"]["student"] == proposed
        for text, slot in zip(case["preview"], proposed, strict=True):
            assert f"{slot['date']} · {slot['start']}–{slot['end']}" in text
        for role in ("teacher", "admin"):
            receipt = case["receipts"][role]
            assert receipt["retryOf"] == case["parent"] and receipt["request_id"] == case["newId"]
            assert receipt["status"] == "APPROVED" and case["afterApproval"][case["newId"]] == "APPROVED"
            for row, slot in zip(receipt["weeklySlots"], proposed, strict=True):
                assert all(row[k] == slot[k] for k in ("date", "start", "end", "roomId"))


def inspect(out, plan, jar_hash):
    """离线复算日期、落库结果和证据摘要。浏览器的完整断言由原脚本执行。"""
    hashes, reports = {}, {}
    tie = plan.get("tieBreak")
    runs = {"real9": 1} if tie else RUNS
    for name, count in runs.items():
        folder = out / name
        raw = folder / f"{name}.json"
        data = reports[name] = json.loads(raw.read_bytes())
        assert data.get("jarSha256", data.get("jar")) == jar_hash
        if name != "tied":
            assert data["passed"] and data["scriptSha256"] == plan["sha256"][f"{name}.py"]["shifted"]
        shots = sorted(folder.glob("*.png"))
        assert len(shots) == count, name
        for file in [raw, *shots]:
            hashes[file.relative_to(out).as_posix()] = digest(file)
    real = reports["real9"]
    anchor = date.fromisoformat(plan["anchor"])
    cases = {}
    for offset, case in enumerate(real["cases"]):
        check_choices(case, tie)
        days = [(anchor + timedelta(days=offset, weeks=w)).isoformat() for w in range(4)]
        assert case["dates"] == days and not case["issues"] and case["unchanged"]
        assert case["before"] == case["afterPreview"] and case["before"][case["parent"]] == "REJECTED"
        if case["failedWeek"]:
            assert days[case["failedWeek"] - 1] in case["message"]
        cases[case["name"]] = dict(dates=days, combinations=case["enumeration"]["combinations"],
                                   optimum=case["enumeration"]["optimum"], blockedWeek=case["failedWeek"])
    expected = ["equal"] if tie else ["morning", "afternoon", "blocked-2", "blocked-4"]
    assert [c["name"] for c in real["cases"]] == expected and not real["pageErrors"]
    if tie:
        return dict(real9=cases, edge={"real9": real["edge"]}, filesSha256=hashes)
    keys, tied = reports["keys9"], reports["tied"]
    days = [(anchor + timedelta(days=8, weeks=w)).isoformat() for w in range(3)]
    assert keys["fixtureSha256"] == plan["sha256"][FIXTURE.name]["shifted"]
    assert len(keys["steps"]) == 22 and keys["draftRestored"] and keys["linkReadback"]
    assert all(step["viewport"] == [320, 820] and not step["horizontalOverflow"] for step in keys["steps"])
    assert keys["existingIntact"] and keys["teacherReadback"]
    assert [p["status"] for p in keys["posts"]] == [200] * 3 + [409] + [200] * 4 + [409] + [200] * 5
    assert [p["payload"]["weeklyStarts"] for p in keys["posts"] if "weeklyStarts" in p["payload"]] == [
        [630, 450, 540], [630, 450, 450], [630, 450, 630]]
    assert days[0].replace("-", "") in keys["prepareKeys"] and not keys["issues"] and not keys["errors"]
    assert [s["date"] for s in keys["saved"]] == days and keys["saved"] == keys["final"]
    assert [s["start"] for s in keys["saved"]] == ["10:30", "07:30", "10:30"]
    assert tied["submitted"]["weeklyStarts"] == [450] * 3 and not tied["clockOverriddenInBrowser"]
    assert tied["scheduled"] == [[d, "07:30", "09:00", "rm_a"] for d in days]
    assert len(tied["readback"]) == 2
    for receipt in tied["readback"]:
        assert receipt["status"] == "APPROVED" and receipt["retryOf"] == tied["submitted"]["retryOf"]
        assert [[s["date"], s["start"], s["end"], s["roomId"]] for s in receipt["weeklySlots"]] == tied["scheduled"]
    return dict(real9=cases, keys9=keys["saved"], tied=tied["scheduled"],
                edge={n: r["edge"] for n, r in reports.items()}, filesSha256=hashes)


def verify(out, source, jar=None, year=None, tie=None):
    saved = json.loads((out / "summary.json").read_bytes())
    started = datetime.fromisoformat(saved["started"])
    assert started.tzinfo is not None
    assert year is None or year == saved["plan"]["year"]
    assert tie is None or tie == saved["plan"].get("tieBreak")
    year = saved["plan"]["year"]
    assert 2027 < year <= 2200 and date(year, 1, 4) > started.date()
    _, plan = shifted(source, year, saved["plan"].get("tieBreak"))
    jar_hash = digest(jar) if jar else saved["jarSha256"]
    result = dict(started=started.isoformat(), jarSha256=jar_hash, plan=plan, **inspect(out, plan, jar_hash))
    assert saved == result, f"存档与原始记录、日期计算或输入文件不符 {out}"
    return result


def compare(root, source, old_jar=None, jar=None, year=None):
    current = root / "future-new"
    before = verify(root / "future", source, old_jar, year)
    after = verify(current, source, jar, year)
    assert before["jarSha256"] != after["jarSha256"]
    for key in ("plan", "real9", "keys9", "tied"):
        assert before[key] == after[key], key
    for order, base, package in (("earlier", before, old_jar), ("later", after, jar)):
        trial = verify(current / order, source, package, base["plan"]["year"], order)
        assert trial["jarSha256"] == base["jarSha256"]
        assert trial["plan"]["sha256"][FIXTURE.name] == base["plan"]["sha256"][FIXTURE.name]
        print(order, trial["real9"]["equal"]["optimum"])
    print("PASS compare", before["plan"]["year"], "4 archives, 56 screenshots")


def main():
    if not __debug__:
        raise RuntimeError("必须启用 Python 断言")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=Path(__file__).resolve().parents[1] / "第九轮")
    parser.add_argument("--year", type=int)
    parser.add_argument("--jar", type=Path)
    parser.add_argument("--old-jar", type=Path, help="--compare 时同步核查第九轮原包")
    parser.add_argument("--tie", choices=("earlier", "later"), help="仅实跑或核查新增同分题")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--out", type=Path, help="实跑，指定全新目录")
    mode.add_argument("--verify", type=Path, help="复算已有目录，可附 --jar 核查原包")
    mode.add_argument("--compare", type=Path, nargs="?", const=Path(__file__).resolve().parent,
                      help="对照两轮的原场景及同分题，默认读取脚本所在目录")
    args = parser.parse_args()
    if args.compare:
        if args.tie:
            parser.error("--compare 默认同时检查 earlier 与 later")
        compare(args.compare, args.source, args.old_jar, args.jar, args.year)
        return
    if args.old_jar:
        parser.error("--old-jar 仅用于 --compare")
    if args.verify:
        result = verify(args.verify, args.source, args.jar, args.year, args.tie)
        print("PASS verify", result["plan"]["year"], args.verify / "summary.json")
        return
    if not args.jar:
        parser.error("实跑需要 --jar")
    started = datetime.now().astimezone()
    year = args.year
    if year is None:
        year = next((y for y in range(max(2028, started.year + 1), 2201)
                     if date(y, 1, 4).weekday() == 0), None)
    jar_hash = digest(args.jar)
    if year is None or not 2027 < year <= 2200 or date(year, 1, 4) <= started.date():
        parser.error("首场必须在验收日期之后，且年份在 2028 至 2200 之间")
    if date(year, 1, 4).weekday() != ORIGIN.weekday():
        parser.error("请选择 1 月 4 日是周一的年份，如 2038、2044、2049")
    copies, plan = shifted(args.source, year, args.tie)
    out = args.out.resolve()
    summary = out / "summary.json"
    out.mkdir(parents=True, exist_ok=False)
    launch(out, args.jar, copies, jar_hash)
    result = dict(started=started.isoformat(), jarSha256=jar_hash, plan=plan, **inspect(out, plan, jar_hash))
    summary.write_bytes((json.dumps(result, ensure_ascii=False, indent=2) + "\n").encode())
    print("PASS run", year, plan["shiftWeeks"], "weeks", summary)


if __name__ == "__main__":
    main()
