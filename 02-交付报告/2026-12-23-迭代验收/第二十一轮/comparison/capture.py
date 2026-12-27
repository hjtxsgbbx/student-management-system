"""从 backend 运行，采集五条既有路线和两条只往后找的重提路线。"""
import argparse
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import re
import sys


HERE = Path(__file__).resolve().parent
HISTORY = HERE.parents[1] / "第十三轮" / "comparison"
if HERE.parents[1].name == "score-main":
    # 归档前在 backend/target/score-main/candidate21/comparison 直接运行。
    HISTORY = HERE.parents[4] / "02-交付报告/2026-12-23-迭代验收/第十三轮/comparison"
CAPTURE = "42a1881e669fc057b2c402aa6f24e6923951256437f81c2a8247dbc441462311"
LEGACY = ("common-split", "common-retry", "paired-new", "paired-retry", "probe")
FORWARD = ("common-forward", "paired-forward")
MODES = (*LEGACY, *FORWARD)
TRIGGER = "只往后找 6 小时"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def jar_hash(value):
    if value is None:
        value = json.loads((HERE.parent / "rebuild.json").read_text(encoding="utf-8-sig"))["jarSha256"]
    if not re.fullmatch("[0-9a-fA-F]{64}", value):
        raise ValueError("JAR 的 SHA-256 格式错误")
    return value.lower()


def from_history(name, expected):
    path = HISTORY / name
    if digest(path) != expected:
        raise ValueError(f"第十三轮脚本摘要不符 {path}")
    spec = spec_from_file_location(path.stem, path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def check_privacy(data):
    # 原采集器只观察两个业务前缀。若响应中新增凭据字段，拒绝将记录写入交付目录。
    raw = json.dumps(data, ensure_ascii=False)
    if re.search(r'authorization|cookie|bearer\s|password|passwd|token|csrf|jsessionid|'
                 r'"(?:headers|secret|pwd|api[_-]?key)"\s*:|/api/(?:login|auth)|'
                 r'\b(?:teacher01|admin01|s2026010101|123456)\b', raw, re.I):
        raise ValueError("采集记录中存在登录信息或凭据字段")


def extend(manual):
    class Trial(manual.Trial):
        def execute(self):
            if self.mode not in FORWARD:
                return super().execute()
            self.observe()
            panel = self.zone
            trigger = manual.button(panel, TRIGGER)
            manual.expect(trigger).to_be_enabled()
            self.item["entry"] = panel.inner_text()
            self.shot("entry", panel)
            self.act(TRIGGER, trigger.click)
            self.item["preview"] = [self.rows(panel.locator("[data-retry-preview] li"), manual.TARGET)]
            manual.expect(panel.locator("textarea")).to_have_value(manual.REASON)
            manual.expect(panel.locator("input[type=time]")).to_have_count(0)
            rid = self.submit(panel, manual.TARGET, retry=True)
            self.approve([rid])
            self.readback()
            self.flush()

    original_dump = manual.dump

    def checked_dump(path, data):
        if path.name == "manual.json" and data["complete"]:
            data["captureSha256"] = digest(HERE / "capture.py")
            data["screenshots"] = {p.name: digest(p) for p in sorted(path.parent.glob("*.png"))}
        check_privacy(data)
        original_dump(path, data)

    manual.MODES = MODES
    manual.Trial = Trial
    manual.dump = checked_dump


def main():
    if not __debug__:
        raise SystemExit("需要启用 Python 断言")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jar", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--sha256", help="默认读取本轮 rebuild.json 的 jarSha256")
    args = parser.parse_args()
    expected = jar_hash(args.sha256)
    sys.dont_write_bytecode = True
    manual = from_history("manual11.py", CAPTURE)
    extend(manual)
    sys.argv = [manual.__file__, "--jar", str(args.jar), "--sha256", expected, "--out", str(args.out)]
    return manual.main()


if __name__ == "__main__":
    raise SystemExit(main())
