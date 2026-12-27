"""从 backend 运行。复用第十三轮采集器，仅执行四条业务路线和一次无解探测。"""
import argparse
from hashlib import sha256
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
HISTORY = HERE.parents[1] / "第十三轮" / "comparison"
JAR = "e4adc123fb8d4344c69256db367d1224e396a5c92ffff48b5a0ebb52204a9852"
CAPTURE = "42a1881e669fc057b2c402aa6f24e6923951256437f81c2a8247dbc441462311"
MODES = ("common-split", "common-retry", "paired-new", "paired-retry", "probe")


def main():
    if not __debug__:
        raise SystemExit("需要启用 Python 断言")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jar", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    if sha256((HISTORY / "manual11.py").read_bytes()).hexdigest() != CAPTURE:
        raise ValueError("第十三轮采集器摘要不符")
    sys.path.insert(0, str(HISTORY))
    import manual11

    # complete 表示本轮五项均执行，键盘专项单独验收。
    manual11.MODES = MODES
    sys.argv = [manual11.__file__, "--jar", str(args.jar), "--sha256", JAR, "--out", str(args.out)]
    return manual11.main()


if __name__ == "__main__":
    raise SystemExit(main())
