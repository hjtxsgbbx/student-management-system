"""T32 三周排课试用。现场每次运行一轮，自动演练仅验证隔离库与课表读回。"""
import argparse
from datetime import date, datetime, timedelta, timezone
import json
import math
import os
from pathlib import Path
import re
import sys
import time
from uuid import uuid4
import zipfile

from local_test_server import FIXTURE, assert_runtime_fixture_free, fixture_args, server_env, test_server
from page_evidence import package_digest
from verify_routes import Audit
from verify_weekly_plans import solve_packaged


TASKS = {"P01-X": "manual", "P01-Y": "weekly", "P02-X": "weekly", "P02-Y": "manual"}
SAMPLES = {"X": ("2026-11-05", 540, (1, -1, 0)), "Y": ("2026-11-06", 900, (-1, 1, 0))}
ROOM = "明德楼 302"
FIELDS = ("courseId", "roomId", "date", "start", "end")
SESSION_FIELDS = frozenset((*FIELDS, "sessionId", "kind"))
NEW_SESSION_STATE = dict(version=1, rollTaken=False, pending=0, hasLeave=False, hasArchivedLeave=False)
FULL_SESSION_FIELDS = SESSION_FIELDS.union(NEW_SESSION_STATE)
TIMING_VERSION = 2


def require(condition, message):
    if not condition:
        raise ValueError(message)


def clock(minutes):
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def scenario(sample):
    """An independent half-open interval check. Neither plan nor final records supply the key."""
    first, start, directions = SAMPLES[sample]
    rows, blocks, answer = [], [], []
    for i, direction in enumerate(directions):
        day = (date.fromisoformat(first) + timedelta(weeks=i)).isoformat()
        row = dict(courseId="crs_01", roomId="rm_a", date=day, start=clock(start), end=clock(start + 90))
        rows.append(row)
        options = range(start - 180, start + 181, 15)
        if direction:
            a, b = (start - 180, start + 90) if direction > 0 else (start, start + 270)
            blocks.append(dict(row, courseId="crs_02", start=clock(a), end=clock(b)))
            options = [t for t in options if t + 90 <= a or t >= b]
        best = min(options, key=lambda t: abs(t - start))
        answer.append(dict(row, start=clock(best), end=clock(best + 90)))
    return rows, blocks, answer


def slots(sessions):
    def minute(text):
        # Never silently trim a nonzero seconds component.
        return text[:-3] if len(text) == 8 and text.endswith(":00") else text

    return sorted([{k: minute(s[k]) if k in ("start", "end") else s[k] for k in FIELDS}
                   for s in sessions], key=lambda row: row["date"])


def session_time(value):
    require(isinstance(value, str) and re.fullmatch(
        r"(?:[01][0-9]|2[0-3]):[0-5][0-9](?::[0-5][0-9])?", value), "课表时间错误")
    return value + ":00" if len(value) == 5 else value


def session_index(rows, fields=None):
    """Validate one uniform snapshot before indexing or comparing any JSON values."""
    require(isinstance(rows, list), "课表必须是课次数组")
    index = {}
    for row in rows:
        require(isinstance(row, dict), "课表条目必须是对象")
        if fields is None:
            fields = row.keys()
            require(fields in (SESSION_FIELDS, FULL_SESSION_FIELDS), "课表条目字段不完整或未知")
        require(row.keys() == fields, "课表条目字段不一致")
        for key in ("sessionId", "courseId", "roomId"):
            value = row[key]
            require(isinstance(value, str) and 1 <= len(value) <= 32 and value.isprintable()
                    and not any(c.isspace() for c in value), "课表编号格式错误")
        require(row["sessionId"] not in index, "课表中出现重复的课次编号")
        require(row["kind"] in ("CLASS", "EXAM"), "课表课次类型错误")
        day = row["date"]
        try:
            parsed = date.fromisoformat(day)
        except (TypeError, ValueError):
            raise ValueError("课表日期错误") from None
        require(parsed.isoformat() == day, "课表日期错误")
        require(session_time(row["start"]) < session_time(row["end"]), "课表起止时间错误")
        if fields == FULL_SESSION_FIELDS:
            # Python equates True, 1 and 1.0. Java Session declares distinct boolean and int fields.
            for key, initial in NEW_SESSION_STATE.items():
                require(type(row[key]) is type(initial), "课表状态字段类型错误")
            require(1 <= row["version"] <= 2**31 - 1 and 0 <= row["pending"] <= 2**31 - 1,
                    "课表版本或待办数量错误")
        index[row["sessionId"]] = row
    return index


def fresh_class(row):
    return row["kind"] == "CLASS" and all(row.get(key, initial) == initial
                                           for key, initial in NEW_SESSION_STATE.items())


def compare(before, after, expected):
    old = session_index(before)
    current = session_index(after, before[0].keys() if before else None)
    added = [s for key, s in current.items() if key not in old]
    # TimetableService inserts ScheduleStore.id() values, while the teaching fixture has named IDs.
    for row in added:
        if row.keys() == FULL_SESSION_FIELDS:
            require(re.fullmatch(r"[0-9a-f]{32}", row["sessionId"]), "课表新增课次编号格式错误")
    intact = all(current.get(key) == value for key, value in old.items())
    correct = intact and all(fresh_class(s) for s in added) and slots(added) == expected
    return dict(originalIntact=intact, added=added, savedCorrect=correct)


def parse_draft(raw):
    rows = []
    for line in raw.lstrip("\ufeff").strip().splitlines():
        fields = [s.strip() for s in re.split(r"[\t,，]", line)]
        if len(fields) != 5 or fields[-1] != ROOM:
            return []
        course, day, start, end, _ = fields
        rows.append(dict(courseId=course, roomId="rm_a", date=day, start=start, end=end))
    return sorted(rows, key=lambda row: row["date"])


def prepare(call, sample):
    rows, blocks, answer = scenario(sample)
    before = call("GET", "/schedule")["sessions"]
    session_index(before)
    require(not any(row["date"] in {s["date"] for s in rows} for row in before), "教学样本日期被占用")
    call("POST", "/schedule/sessions", {"kind": "CLASS", "rows": blocks})
    baseline = call("GET", "/schedule")["sessions"]
    require(compare(before, baseline, blocks)["savedCorrect"], "三周试题预置失败")
    plan = call("POST", "/schedule/suggestions", {"slot": rows[0], "weeks": 3})
    require(plan["weeks"] == 3 and plan["lastDate"] == rows[-1]["date"]
            and plan["conflictWeeks"] == [1, 2] and plan["availableStarts"] == 0
            and not plan["sameRoom"] and len(plan["roomTimeline"]) == 25, "试题应有两周冲突且无统一空档")
    preview = call("POST", "/schedule/sessions", {"kind": "CLASS", "rows": answer, "preview": True})
    require(not preview["saved"] and not preview["conflicts"]
            and compare(baseline, call("GET", "/schedule")["sessions"], [])["savedCorrect"],
            "参考方案预检失败或改变课表")
    return baseline, plan


def drill(call, jar, sample, method, plan):
    rows, _, answer = scenario(sample)
    if method == "manual":
        raw = "\n".join(f"{r['courseId']},{r['date']},{r['start']},{r['end']},{ROOM}" for r in answer)
        proposed = parse_draft(raw)
        check = call("POST", "/schedule/sessions", {"kind": "CLASS", "rows": proposed, "preview": True})
        require(not check["saved"] and not check["conflicts"], "演练导入预检失败")
    else:
        result, = solve_packaged(jar, [(plan, rows[0])])
        proposed = [dict(row, start=s["start"], end=s["end"])
                    for row, s in zip(rows, result["slots"], strict=True)]
    require(proposed == answer, "演练方案与独立计算不一致")
    call("POST", "/schedule/sessions", {"kind": "CLASS", "rows": proposed})
    return proposed


def ask(prompt, options):
    while True:
        value = input(prompt).strip().lower()
        if value in options:
            return value
        print("请输入所列选项。")


def instructions(base, task, draft):
    print(f"{task} · 仅限本人同意的排课人员，请勿录入真实资料。")
    print(f"本机教师入口 {base}/#/login  教学账号 teacher01  密码 123456")
    print("登录后停在教师首页。主持人准备题目期间先隐藏浏览器，看到题目后再打开课表。")
    if draft:
        print("手工批量导入。请用文本编辑器打开空稿", draft.resolve())
    print("主持人记录首次尝试。首次报错、放弃或中断即停止操作。求助即使未获回应也要登记。")


def task_text(base, sample, method):
    rows, blocks, _ = scenario(sample)
    dates = "、".join(r["date"] for r in rows)
    occupied = "、".join(f"{s['date']} {s['start']} 至 {s['end']}" for s in blocks)
    steps = ("手工批量导入。每行按开课编号、日期、开始、结束、教室名称用逗号分隔。\n"
             "原样保存第一稿为 UTF-8 后报准备好，再粘贴到批量导入上课安排、检查冲突、确认导入。\n"
             "禁止查找时段。遇错即停，不要重写原稿。"
             if method == "manual" else
             "新增安排，填原时间和连续 3 周，查找可用时段，采用分周方案。\n"
             "逐周核对后报准备好，再点保存安排。记录人另记保存前的实际预览，回查后录入。")
    return (f"开始。请进入 {base}/#/campus/timetable\n"
            f"JavaWeb 应用开发 crs_01，{ROOM}。连续三周，每次 90 分钟。\n"
            f"日期 {dates}，原时间 {rows[0]['start']} 至 {rows[0]['end']}。\n已占用 {occupied}。\n"
            "日期、教室、时长不变。每周选离原时间最近的空档，前后各 180 分钟，步长 15 分钟。\n"
            + steps)


def watch(record, draft, started):
    mark = ask("准备好按回车，失败按 f，中断按 i 后回车 > ", ("", "f", "i"))
    split = time.monotonic_ns()
    if not mark:
        raw = None
        if draft:
            with draft.open("rb") as stream:
                data = stream.read(4097)
            require(len(data) <= 4096, "首稿过长，请核实是否选错了文本")
            raw = data.decode("utf-8")
        record("prepared", prepNs=split - started, draft=raw)
        mark = ask("继续。首次保存成功按回车，失败按 f，中断按 i 后回车 > ", ("", "f", "i"))
        split = time.monotonic_ns()
    status = {"": "completed", "f": "failed", "i": "interrupted"}[mark]
    record("action", status=status, actionNs=split - started)


def observe(record, manual):
    helped = ask("本轮曾求助或接受帮助？y 是，n 否，u 不明 > ", ("y", "n", "u"))
    followed = ask("全程按指定路径操作且未修正重试？y 是，n 否，u 不明 > ", ("y", "n", "u"))
    raw = ""
    if not manual:
        print("按保存前所见录入三行，格式为 开课编号,日期,开始,结束,教室名称。空行提前结束。")
        lines = []
        for i in range(3):
            line = input(f"第 {i + 1} 周 > ")
            if not line.strip():
                break
            lines.append(line)
        raw = "\n".join(lines)
    record("observed", help=helped, followed=followed, preview=raw)


def read_record(text):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, "记录含重复字段")
            result[key] = value
        return result

    def finite(token):
        value = float(token)
        require(math.isfinite(value), "记录含非有限数值")
        return value

    record = json.loads(text, object_pairs_hook=unique, parse_constant=finite, parse_float=finite)
    require(isinstance(record, dict), "试验记录必须是 JSON 对象")
    return record


def read_study(path):
    study = read_record(path.read_text(encoding="utf-8"))
    require(study.get("mode") in ("drill", "field"), "未知试验类型")
    for key in ("id", "jarSha256", "fixtureSha256", "toolSha256"):
        value = study.get(key)
        pattern = r"[0-9a-f]{32}" if key == "id" else r"[0-9a-f]{64}"
        require(isinstance(value, str) and re.fullmatch(pattern, value), f"试验标识缺失或格式错误 {key}")
    timing_version(study)
    return study


def register(folder, mode, jar):
    assert_runtime_fixture_free(jar)
    with zipfile.ZipFile(jar) as archive:
        require("BOOT-INF/classes/static/weekly-planner.js" in archive.namelist(), "应用包缺少分周排课工具")
    identity = dict(mode=mode, jarSha256=package_digest(jar), fixtureSha256=package_digest(FIXTURE),
                    toolSha256=package_digest(Path(__file__)))
    if mode == "field":
        identity["timingVersion"] = TIMING_VERSION
    path = folder / "study.json"
    if path.exists():
        study = read_study(path)
        require(mode == "field" and study == dict(identity, id=study["id"]),
                "只允许同一现场试验使用相同构建、样本和工具继续。演练请选择新目录")
        return study
    folder.mkdir(parents=True, exist_ok=True)
    require(not any(folder.iterdir()), "首次启动请选择空目录")
    study = dict(identity, id=uuid4().hex)
    with path.open("x", encoding="utf-8") as stream:
        json.dump(study, stream)
    return study


def run_attempt(jar, folder, study, number, task):
    sample, method = task[-1], TASKS[task]
    field = study["mode"] == "field"
    print(f"正在为 {task} 启动独立教学库…", flush=True)
    with test_server(*fixture_args(), "--management.endpoints.web.exposure.include=health,mappings",
                     env=server_env(os.environ, True), jar=jar) as base:
        audit = Audit(base)
        token = audit.login("teacher01")

        def call(method, path, body=None):
            return audit.call(method, path, token, body)

        draft = None
        if field:
            if method == "manual":
                draft = folder / f"first-{task}-{uuid4().hex[:8]}.txt"
                draft.touch(exist_ok=False)
            instructions(base, task, draft)
            if ask("已获同意、参与者代号无误且已准备好？y 开始，n 退出 > ", ("y", "n")) == "n":
                return
        before, plan = prepare(call, sample)
        if field:
            require(compare(before, call("GET", "/schedule")["sessions"], [])["savedCorrect"],
                    "开始前课表已变化，请重新准备")
            prompt = task_text(base, sample, method)
        path = folder / f"{number:03d}.jsonl"
        with path.open("x", encoding="utf-8") as stream:
            def record(event, **values):
                entry = dict(event=event, utc=datetime.now(timezone.utc).isoformat(), **values)
                stream.write(json.dumps(entry, ensure_ascii=False) + "\n")
                stream.flush()
                os.fsync(stream.fileno())

            record("start", study=study, task=task, number=number, method=method,
                   before=before, draftFile=draft.name if draft else None)
            started = None
            try:
                if field:
                    started = time.monotonic_ns()
                    print(prompt, flush=True)
                    watch(record, draft, started)
                else:
                    proposed = drill(call, jar, sample, method, plan)
                    record("simulated", proposed=proposed)
            except (KeyboardInterrupt, EOFError):
                record("interrupted")
                print("\n已保留中断记录。")
            finally:
                after = call("GET", "/schedule")["sessions"]
                timing = {} if started is None else {"totalNs": time.monotonic_ns() - started}
                require(package_digest(jar) == study["jarSha256"] and package_digest(FIXTURE) == study["fixtureSha256"]
                        and package_digest(Path(__file__)) == study["toolSha256"],
                        "试用期间构建、教学数据或工具改变，本轮不能比较")
                record("readback", after=after, **timing)
            if field:
                observe(record, method == "manual")
            else:
                require(compare(before, after, scenario(sample)[2])["savedCorrect"], "课表读回不符")
    print("临时库已关闭。本轮记录", path)


def timing_version(study):
    if "timingVersion" in study:
        require(study["mode"] == "field" and type(study["timingVersion"]) is int
                and study["timingVersion"] == TIMING_VERSION, "未知计时版本")
        return TIMING_VERSION
    return 1 if study["mode"] == "field" else None


def assess(events, study, number):
    start = events["start"]
    task = start.get("task")
    require(start.get("study") == study and timing_version(start["study"]) == timing_version(study)
            and type(start.get("number")) is int and start["number"] == number
            and isinstance(task, str) and task in TASKS and start.get("method") == TASKS[task]
            and (start.get("draftFile") is None or isinstance(start["draftFile"], str)),
            "记录的试验、顺序或路径不符")
    field = study["mode"] == "field"
    # Incomplete runs retain their position. Only events in the writer's order are admissible.
    current = timing_version(study) == TIMING_VERSION
    checkpoint = "action" if current else "stopped"
    order = (("start", "prepared", checkpoint, "interrupted", "readback", "observed") if field else
             ("start", "simulated", "interrupted", "readback"))
    require(list(events) == [key for key in order if key in events], "事件顺序异常、未知事件或混用演练和现场事件")
    require("observed" not in events or "readback" in events, "现场观察之前缺少课表读回")
    _, blocks, expected = scenario(task[-1])
    sample_days = {r["date"] for r in expected}
    before = start.get("before")
    session_index(before)
    occupied = [s for s in before if s["date"] in sample_days]
    require(slots(occupied) == blocks and all(fresh_class(s) for s in occupied), "预置课次不符")
    summary = dict(task=task, method=TASKS[task], attempt=number, first=field and number <= 4,
                   eligible=False, savedCorrect=None, status="interrupted")
    if "readback" in events:
        summary.update(compare(before, events["readback"].get("after"), expected))
    if not field:
        summary.update(status="drill", proposedCorrect=events.get("simulated", {}).get("proposed") == expected)
        return summary
    prep, stop, observed = (events.get(key, {}) for key in ("prepared", checkpoint, "observed"))
    draft, preview = prep.get("draft"), observed.get("preview")
    require((draft is None or isinstance(draft, str)) and (preview is None or isinstance(preview, str)),
            "首稿或预览格式错误")
    require(all(observed.get(key, "u") in ("y", "n", "u") for key in ("help", "followed")),
            "现场观察选项错误")
    raw = draft if TASKS[task] == "manual" else preview
    summary.update(help=observed.get("help", "u"), followed=observed.get("followed", "u"),
                   readbackRecorded="readback" in events,
                   interrupted="interrupted" in events or stop.get("status") == "interrupted",
                   proposedCorrect=parse_draft(raw) == expected if raw is not None else None)
    if prep:
        require(type(prep.get("prepNs")) is int and prep["prepNs"] > 0, "分段计时错误")
        summary["prepNs"] = prep["prepNs"]
    if stop:
        require(stop.get("status") in ("completed", "interrupted", "failed"), "未知操作结果")
        require(("totalNs" if current else "actionNs") not in stop, "计时版本混用")
        elapsed = stop.get("actionNs" if current else "totalNs")
        require(type(elapsed) is int and elapsed > 0, "操作计时错误")
        split = prep.get("prepNs", elapsed)
        require(split < elapsed if current and prep else split <= elapsed, "分段计时错误")
        summary.update(status=stop["status"], prepNs=split, executionNs=elapsed - split if prep else None)
        if current:
            summary["actionNs"] = elapsed
            if stop["status"] == "completed":
                require(prep, "首次保存缺少准备记录")
                summary["firstSaveNs"] = elapsed
        else:
            summary["totalNs"] = elapsed
    if current and "readback" in events:
        total = events["readback"].get("totalNs")
        require(type(total) is int and total > summary.get("actionNs", summary.get("prepNs", 0)), "回查计时错误")
        summary["totalNs"] = total
        if stop:
            summary["readbackNs"] = total - summary["actionNs"]
    if not current:
        require("totalNs" not in events.get("readback", {}), "计时版本混用")
    summary["eligible"] = bool(summary["first"] and prep and summary["status"] == "completed"
                               and summary["help"] == "n" and summary["followed"] == "y"
                               and summary["proposedCorrect"] and summary["savedCorrect"]
                               and summary["executionNs"] > 0 and "interrupted" not in events)
    return summary


def review(folder):
    study = read_study(folder / "study.json")
    version = timing_version(study)
    attempts = []
    fields = None
    baseline_ids, added_ids = set(), set()
    for number, path in enumerate(sorted(folder.glob("*.jsonl")), 1):
        require(path.name == f"{number:03d}.jsonl", "缺少历史记录或编号异常")
        rows = [read_record(line) for line in path.read_text(encoding="utf-8").splitlines()]
        require(all(isinstance(row.get("event"), str) for row in rows), "记录缺少有效事件名")
        events = {row["event"]: row for row in rows}
        require(len(events) == len(rows) and rows and rows[0]["event"] == "start", "记录缺失或重复")
        item = assess(events, study, number)
        before = events["start"]["before"]
        if fields is None:
            fields = before[0].keys()
        require(before[0].keys() == fields, "各轮课表字段不一致")
        if fields == FULL_SESSION_FIELDS:
            # Fixture IDs recur in each isolated database. Newly saved sessions get fresh IDs.
            baseline_ids.update(row["sessionId"] for row in before)
            additions = {row["sessionId"] for row in item.get("added", [])}
            require(added_ids.isdisjoint(baseline_ids) and additions.isdisjoint(baseline_ids | added_ids),
                    "课表新增课次编号跨轮复用")
            added_ids.update(additions)
        if number <= 4:
            require(item["task"] == list(TASKS)[number - 1], "首试顺序不符")
        attempts.append(item)
    pairs = {}
    parts = ("prep", "execution", "firstSave", "readback", "total") if version == TIMING_VERSION else (
        "prep", "execution", "total")
    if study["mode"] == "field" and len(attempts) >= 4:
        firsts = {item["task"]: item for item in attempts[:4]}
        for sample in SAMPLES:
            manual, weekly = [next(row for key, row in firsts.items()
                                   if key.endswith(sample) and row["method"] == method)
                              for method in ("manual", "weekly")]
            if manual["eligible"] and weekly["eligible"]:
                pairs[sample] = {part: (manual[part + "Ns"] - weekly[part + "Ns"]) / 1e9
                                 for part in parts}
    review_digest = package_digest(Path(__file__))
    return dict(study=study, reviewToolSha256=review_digest, reviewToolMatchesOriginal=review_digest == study["toolSha256"],
                comparisonDesign="同一题由不同人员交叉操作。X 为 P01 手工减 P02 分周，Y 为 P02 手工减 P01 分周。",
                attempts=attempts, timingVersion=version,
                manualMinusWeeklySeconds=pairs if version == TIMING_VERSION else {},
                legacyManualMinusWeeklySeconds=pairs if version == 1 else {})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="独立试验目录，现场连续使用同一个目录")
    parser.add_argument("--jar", type=Path)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--drill", action="store_true", help="应用接口自动演练四轮，不计入真人观察")
    modes.add_argument("--field", action="store_true", help="现场交互执行下一轮，必须人工在场")
    modes.add_argument("--review", action="store_true", help="从事件记录离线复算，输出 JSON")
    parser.add_argument("--retry", choices=TASKS.keys(), help="现场四轮首试后追加重试，示例 P01-X")
    args = parser.parse_args()
    if args.retry and not args.field:
        parser.error("--retry 只用于现场")
    if args.review:
        print(json.dumps(review(args.out), ensure_ascii=False, indent=2))
        return
    if not args.jar:
        parser.error("请指定 --jar")
    if args.field and not sys.stdin.isatty():
        parser.error("现场需交互终端。自动演练请使用 --drill")
    jar = args.jar.resolve(strict=True)
    study = register(args.out, "field" if args.field else "drill", jar)
    if args.drill:
        print("自动接口演练，不记录真人用时。")
        for number, task in enumerate(TASKS, 1):
            run_attempt(jar, args.out, study, number, task)
        summary = review(args.out)
        require(len(summary["attempts"]) == len(TASKS) and all(
            a["savedCorrect"] and a["proposedCorrect"] for a in summary["attempts"]), "演练未通过")
        print("4/4 轮课表核验通过，真人记录 0 条。")
    else:
        count = len(review(args.out)["attempts"])
        require(bool(args.retry) == (count >= 4), "四次首试前不允许重试，之后请显式选择 --retry")
        run_attempt(jar, args.out, study, count + 1, args.retry or list(TASKS)[count])


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError, RuntimeError, AssertionError) as error:
        sys.exit(f"T32 未完成，保留已有记录。{error}")
    except (KeyboardInterrupt, EOFError):
        sys.exit("现场中断。已写入的原始记录不会被下一轮覆盖。")
