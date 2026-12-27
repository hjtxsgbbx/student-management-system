"""用两份可信的源码 ZIP 对同一组合成输入做 T32 离线复算。"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile


CASES = ("duplicateHelp", "missingDigests", "help", "normal", "legacy", "drill")
REJECTIONS = {"duplicateHelp": "重复字段 help", "missingDigests": "标识缺失或格式错误 jarSha256"}
CURRENT = {
    "X": dict(prep=7, execution=5, firstSave=12, readback=-2, total=10),
    "Y": dict(prep=-2, execution=-4, firstSave=-6, readback=2, total=-4),
}
LEGACY = {"X": dict(prep=7, execution=5, total=12), "Y": dict(prep=-2, execution=-4, total=-6)}


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def unpack(source, root):
    tools = root / "backend" / "tools"
    tools.mkdir(parents=True)
    with ZipFile(source) as archive:
        for name in ("weekly_trial", "weekly_trial_test", "local_test_server", "page_evidence",
                     "verify_routes", "verify_weekly_plans"):
            (tools / f"{name}.py").write_bytes(archive.read(f"backend/tools/{name}.py"))
    return tools / "weekly_trial.py"


def generate(folder, samples, original_digest):
    folder.mkdir()
    case = folder.name
    study = dict(id="0" * 32, mode="drill" if case == "drill" else "field",
                 toolSha256=original_digest, jarSha256=sha256(b"synthetic jar").hexdigest(),
                 fixtureSha256=sha256(b"synthetic fixture").hexdigest())
    if case not in ("legacy", "drill"):
        study["timingVersion"] = 2
    if case == "missingDigests":
        # 先删除，确保 study.json 和全部四个 start.study 一致缺项。
        del study["jarSha256"], study["fixtureSha256"]
    (folder / "study.json").write_text(json.dumps(study), encoding="utf-8")
    for number, task in enumerate(samples.ROUNDS, 1):
        rows = samples.events(study, number, *task)
        if number == 1 and case in ("help", "duplicateHelp"):
            rows[-1]["help"] = "y"
        raw = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
        if number == 1 and case == "duplicateHelp":
            check(raw.count('"help": "y"') == 1, "未定位唯一求助字段")
            raw = raw.replace('"help": "y"', '"help": "y", "help": "n"')
        (folder / f"{number:03d}.jsonl").write_text(raw, encoding="utf-8")


def snapshot(folder):
    return {p.name: p.read_bytes() for p in folder.iterdir()}


def review(version, cli, folder, digest):
    case = folder.name
    label = f"{version}/{case}"
    before = snapshot(folder)
    run = subprocess.run(
        [sys.executable, "-B", "-E", "-X", "utf8", str(cli), "--review", "--out", str(folder)],
        cwd=cli.parent, stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", timeout=30,
    )
    check(snapshot(folder) == before, f"{label} 修改了记录")
    if version == "r21" and case in REJECTIONS:
        check(run.returncode != 0 and run.stdout == "" and REJECTIONS[case] in run.stderr
              and "MinusWeeklySeconds" not in run.stderr, f"{label} 拒绝结果异常 {run.stderr}")
        return dict(exit=run.returncode, stdoutEmpty=True, error=run.stderr.strip())

    check(run.returncode == 0, f"{label} 异常退出 {run.stderr}")
    report = json.loads(run.stdout)
    check(report["reviewToolSha256"] == digest and report["reviewToolMatchesOriginal"] is (version == "r20"),
          f"{label} 复算工具摘要异常")
    current, legacy = report["manualMinusWeeklySeconds"], report["legacyManualMinusWeeklySeconds"]
    expected = {} if case in ("legacy", "drill") else CURRENT
    if case == "help":
        expected = {"Y": CURRENT["Y"]}
    check(current == expected and legacy == (LEGACY if case == "legacy" else {}), f"{label} 差值异常")
    attempts = report["attempts"]
    timing = report["timingVersion"]
    check(len(attempts) == 4 and timing == {"legacy": 1, "drill": None}.get(case, 2), f"{label} 计时版本或轮数异常")
    result = dict(exit=run.returncode, pairs=list(current), legacyPairs=list(legacy))
    if case == "drill":
        check(all(a["status"] == "drill" and not a["first"] and not a["eligible"]
                  and "totalNs" not in a for a in attempts), f"{label} 演练混入首测")
        result.update(first=0, eligible=0)
    if case == "legacy":
        check(all("readbackNs" not in a for a in attempts), f"{label} 旧数据补算了读回时间")
    return result


def verify(root, archives):
    scripts = {v: unpack(path, root / v) for v, path in archives.items()}
    digests = {v: sha256(script.read_bytes()).hexdigest() for v, script in scripts.items()}
    sys.path.insert(0, str(scripts["r20"].parent))
    try:
        import weekly_trial_test as samples
    finally:
        sys.path.pop(0)
    cases = {}
    for case in CASES:
        folder = root / case
        generate(folder, samples, digests["r20"])
        cases[case] = {v: review(v, script, folder, digests[v]) for v, script in scripts.items()}
    return dict(syntheticOnly=True, actualHumanFirstAttempts=0,
                zipSha256={v: sha256(path.read_bytes()).hexdigest() for v, path in archives.items()},
                weeklyTrialSha256=digests, cases=cases, recordsUnchanged=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("r20", type=Path)
    parser.add_argument("r21", type=Path)
    parser.add_argument("--output", type=Path, help="另存至新 JSON 文件，默认仅显示")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="t32-synthetic-") as tmp:
        result = verify(Path(tmp), {"r20": args.r20, "r21": args.r21})
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        with args.output.open("x", encoding="utf-8") as output:
            print(text, file=output)
    print(text)


if __name__ == "__main__":
    main()
