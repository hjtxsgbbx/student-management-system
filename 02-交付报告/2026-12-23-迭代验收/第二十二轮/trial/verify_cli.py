"""两版可信源码对照。仅用第二十一轮自动演练的课表，全部计时与观察均为模拟值。"""
import argparse
from contextlib import nullcontext
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile


TOOLS = ("weekly_trial", "local_test_server", "page_evidence", "verify_routes", "verify_weekly_plans")
STATUS = ("version", "rollTaken", "pending", "hasLeave", "hasArchivedLeave")
TIMES = [(22, 31), (12, 21), (15, 19), (10, 15)]
PAIRS = {
    "X": dict(prep=7, execution=5, firstSave=12, readback=-2, total=10),
    "Y": dict(prep=-2, execution=-4, firstSave=-6, readback=2, total=-4),
}
ERRORS = {
    "nullId": "编号格式", "emptyId": "编号格式", "blankId": "编号格式", "malformedId": "新增课次编号格式",
    "duplicateId": "重复",
    "reusedId": "跨轮复用", "oldBoolVersion": "类型", "oldBoolPending": "类型",
    "oldBoolVersionNumericRoll": "类型", "newNumericFlag": "类型", "missingFlag": "字段",
}
CASES = (*ERRORS, "newRollTaken", "lostOld", "normal", "help", "sevenFields", "drill")


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def unpack(source, root):
    tools = root / "backend/tools"
    tools.mkdir(parents=True)
    with (nullcontext(None) if source.is_dir() else ZipFile(source)) as archive:
        for name in TOOLS:
            path = f"tools/{name}.py"
            data = archive.read("backend/" + path) if archive else (source / path).read_bytes()
            (root / "backend" / path).write_bytes(data)
    return tools / "weekly_trial.py"


def generate(folder, inputs, digest):
    folder.mkdir()
    case = folder.name
    study = dict(id="0" * 32, mode="drill" if case == "drill" else "field", toolSha256=digest,
                 jarSha256=sha256(b"synthetic jar").hexdigest(),
                 fixtureSha256=sha256(b"synthetic fixture").hexdigest())
    if case != "drill":
        study["timingVersion"] = 2
    (folder / "study.json").write_text(json.dumps(study), encoding="utf-8")
    seen_new = set()
    for i, (source, (prep, save)) in enumerate(zip(inputs, TIMES, strict=True), 1):
        original, simulated, final = map(json.loads, source.splitlines())
        task, method = original["task"], original["method"]
        before, after = original["before"], final["after"]
        ids = {s["sessionId"] for s in before}
        added = [s for s in after if s["sessionId"] not in ids]
        check(len(added) == 3 and all(len(s) == 12 for s in before + after), "演练课表不符")
        for row in added:
            key = row["sessionId"]
            check(re.fullmatch(r"[0-9a-f]{32}", key) and key not in seen_new, "演练新增编号异常")
            seen_new.add(key)
        if i == 1:
            first_id = added[0]["sessionId"]
            old = next(s for s in after if s["sessionId"] == "class_01")
            if case == "nullId":
                added[0]["sessionId"] = None
            elif case == "emptyId":
                added[0]["sessionId"] = ""
            elif case == "blankId":
                added[0]["sessionId"] = "  "
            elif case == "malformedId":
                added[0]["sessionId"] = "?"
            elif case == "duplicateId":
                added[1]["sessionId"] = first_id
            elif case == "oldBoolVersion":
                old["version"] = True
            elif case == "oldBoolVersionNumericRoll":
                old["version"] = True
                old["rollTaken"] = 0
            elif case == "oldBoolPending":
                old["pending"] = False
            elif case == "newNumericFlag":
                added[0]["hasLeave"] = 0
            elif case == "missingFlag":
                del added[0]["hasArchivedLeave"]
            elif case == "newRollTaken":
                added[0]["rollTaken"] = True
            elif case == "lostOld":
                after.remove(old)
        if i == 3 and case == "reusedId":
            added[0]["sessionId"] = first_id
        if case == "sevenFields":
            for row in before + after:
                for key in STATUS:
                    del row[key]
            for n, row in enumerate(added):
                row["sessionId"] = f"new-{n}"
        start = dict(event="start", study=study, number=i, task=task, method=method, before=before)
        end = dict(event="readback", after=after)
        proposed = simulated["proposed"]
        if case == "drill":
            events = [start, dict(event="simulated", proposed=proposed), end]
        else:
            draft = "\n".join("{courseId},{date},{start},{end},明德楼 302".format(**s) for s in proposed)
            events = [
                start, dict(event="prepared", prepNs=prep * 10**9, draft=draft if method == "manual" else None),
                dict(event="action", status="completed", actionNs=save * 10**9),
                dict(end, totalNs=(save + i) * 10**9),
                dict(event="observed", help="y" if case == "help" and i == 1 else "n", followed="y",
                     preview=draft if method == "weekly" else ""),
            ]
        text = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in events)
        (folder / f"{i:03d}.jsonl").write_bytes(text.encode("utf-8"))


def snapshot(folder):
    return {p.name: p.read_bytes() for p in folder.iterdir()}


def review(version, script, folder, digest):
    case = folder.name
    label = f"{version}/{case}"
    before = snapshot(folder)
    run = subprocess.run(
        [sys.executable, "-B", "-E", "-X", "utf8", str(script), "--review", "--out", str(folder)],
        cwd=script.parent, stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", timeout=30,
    )
    check(snapshot(folder) == before, f"{label} 修改了输入")
    if case == "duplicateId" or (version == "r22" and case in ERRORS):
        check(run.returncode == 1 and run.stdout == "" and run.stderr.startswith("T32 未完成")
              and ERRORS[case] in run.stderr and "MinusWeeklySeconds" not in run.stderr,
              f"{label} 未按预期拒绝 {run.stderr[:120]}")
        return dict(exit=1, stdoutEmpty=True, error=run.stderr.strip())

    check(run.returncode == 0, f"{label} 异常退出 {run.stderr[:120]}")
    report = json.loads(run.stdout)
    check(report["reviewToolSha256"] == digest and report["reviewToolMatchesOriginal"] is (version == "r21"),
          f"{label} 工具摘要不符")
    incorrect = case == "lostOld" or (case == "newRollTaken" and version == "r22")
    excluded = incorrect or case == "help"
    drill = case == "drill"
    pairs = {} if drill else {"Y": PAIRS["Y"]} if excluded else PAIRS
    check(report["manualMinusWeeklySeconds"] == pairs and report["legacyManualMinusWeeklySeconds"] == {},
          f"{label} 差值错误")
    attempts = report["attempts"]
    check(len(attempts) == 4 and report["timingVersion"] == (None if drill else 2), f"{label} 轮数或计时错误")
    for i, row in enumerate(attempts):
        check(row["eligible"] is (not drill and not (excluded and i == 0))
              and row["savedCorrect"] is (not (incorrect and i == 0))
              and row["originalIntact"] is (not (case == "lostOld" and i == 0)), f"{label} 判定错误")
        if drill:
            check(row["status"] == "drill" and not row["first"] and "totalNs" not in row, "演练混入首测")
    return dict(exit=0, pairs=list(pairs), eligible=sum(row["eligible"] for row in attempts),
                firstSavedCorrect=attempts[0]["savedCorrect"], firstOriginalIntact=attempts[0]["originalIntact"])


def verify(root, sources, drill):
    scripts = {v: unpack(path, root / v) for v, path in sources.items()}
    digests = {v: sha256(script.read_bytes()).hexdigest() for v, script in scripts.items()}
    inputs = [(drill / f"{i:03d}.jsonl").read_bytes() for i in range(1, 5)]
    cases = {}
    for case in CASES:
        folder = root / case
        generate(folder, inputs, digests["r21"])
        cases[case] = {v: review(v, script, folder, digests[v]) for v, script in scripts.items()}
    return dict(syntheticOnly=True, actualHumanFirstAttempts=0, recordsUnchanged=True,
                zipSha256={v: sha256(p.read_bytes()).hexdigest() if p.is_file() else None for v, p in sources.items()},
                drillSha256=[sha256(data).hexdigest() for data in inputs], weeklyTrialSha256=digests, cases=cases)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("r21", type=Path, help="第二十一轮源码 ZIP")
    parser.add_argument("r22", type=Path, help="第二十二轮源码 ZIP，开发自测可改为 backend 目录")
    parser.add_argument("--drill-dir", type=Path, default=Path(__file__).resolve().parents[2] / "第二十一轮/drill")
    parser.add_argument("--output", type=Path, help="另存至新文件，默认仅显示")
    args = parser.parse_args()
    check(args.r21.is_file(), "需要第二十一轮源码 ZIP")
    with TemporaryDirectory(prefix="synthetic-only-") as tmp:
        result = verify(Path(tmp), {"r21": args.r21, "r22": args.r22}, args.drill_dir)
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        with args.output.open("x", encoding="utf-8", newline="\n") as output:
            print(text, file=output)
    print(text)


if __name__ == "__main__":
    main()
