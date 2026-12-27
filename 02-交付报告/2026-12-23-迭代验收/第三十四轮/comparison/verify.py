"""本轮四周补课对照。默认只读复核，--capture 另在新目录运行七条浏览器轨迹。"""
import argparse
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys


HERE = Path(__file__).resolve().parent
R21 = HERE.parents[1] / "第二十一轮/comparison"
R13 = HERE.parents[1] / "第十三轮/comparison"
JAR = "b7a113f4f064ee42c18852d8d103df43f36d16818e1cfd8f712c6b717987ca86"
SCRIPTS = {
    R21 / "capture.py": "5fa66d7e5ca69d04fe47119728627ea1f8cc4d3bf473b6f2adddd5594d955499",
    R21 / "verify.py": "01d6d6367169907cb0894491e11b768231333e0ce9e467664d1358ba3dba087e",
    R13 / "manual11.py": "42a1881e669fc057b2c402aa6f24e6923951256437f81c2a8247dbc441462311",
    R13 / "verify_manual11.py": "b2db660daf6b23a3de815a83c24ca89895a3ff22155a56794c17240155fae3f1",
}


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def check_inputs(jar):
    assert read(HERE.parent / "rebuild.json")["jarSha256"] == JAR
    for path, expected in SCRIPTS.items():
        assert sha256(path.read_bytes()).hexdigest() == expected, path.name
    if jar:
        assert sha256(jar.read_bytes()).hexdigest() == JAR, "JAR 摘要不符"


def compare(source):
    summary = read(source / "manual.json")
    assert summary["jarSha256"] == JAR
    started = datetime.fromisoformat(summary["utc"])
    parents = set()
    totals = {}
    for mode in summary["results"]:
        item = read(source / (mode + ".json"))
        parent, = item["audit"][0]["records"]
        assert datetime.fromisoformat(parent["submitted_at"]) >= started
        parents.add(parent["request_id"])
        if mode == "probe":
            continue
        # 每条路线都要在师生两个页面上分别点选四天，不能只看最后一张截图。
        expected = ["核对 " + row["date"] for row in item["task"]["goal"]]
        for phase in ("teacher-readback", "student-readback"):
            actions = [e["action"] for e in item["ui"] if e["phase"] == phase]
            on_timetable = phase == "teacher-readback" and mode in ("common-split", "paired-new")
            prefix = [] if on_timetable else ["打开课表"]
            assert actions == [*prefix, "刷新课表", *expected]
        totals[mode] = len(item["ui"]), len(item["network"])
    assert len(parents) == 7
    for baseline in ("common-split", "common-retry", "paired-new", "paired-retry"):
        forward = baseline.split("-")[0] + "-forward"
        actions, requests = (a - b for a, b in zip(totals[baseline], totals[forward], strict=True))
        print(f"{baseline} minus {forward}: {actions} actions, {requests} requests")
    print("PASS R34 seven distinct starting requests, four dates per role per completed route")


def main():
    if not __debug__:
        raise SystemExit("需要启用 Python 断言")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=HERE)
    parser.add_argument("--jar", type=Path)
    parser.add_argument("--capture", action="store_true")
    args = parser.parse_args()
    source = args.source.resolve()
    check_inputs(args.jar)
    python = [sys.executable, "-B", "-X", "utf8"]
    if args.capture:
        if not args.jar or source.exists():
            parser.error("采集时请指定 --jar 和尚不存在的 --source 目录")
        subprocess.run([*python, R21 / "capture.py", "--sha256", JAR, "--jar", args.jar.resolve(),
                        "--out", source], cwd=HERE.parents[3] / "backend", check=True)
    subprocess.run([*python, R21 / "verify.py", "--sha256", JAR, "--source", source], check=True)
    compare(source)


if __name__ == "__main__":
    main()
