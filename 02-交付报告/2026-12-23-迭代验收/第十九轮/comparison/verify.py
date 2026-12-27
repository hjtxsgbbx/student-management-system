"""只读复核本轮学序及 FET 结果。由第十三轮原有函数检查轨迹、约束和逐格内容。"""
import argparse
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from itertools import product
from pathlib import Path

from capture import CAPTURE, HERE, HISTORY, JAR, MODES


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def check_archive():
    paths = [HERE / "capture.py", HERE / "manual.json", HERE.parent / "fet" / "origin.json",
             HERE.parent / "fet" / "data" / "manifest.json", *HERE.glob("*.png")]
    actual = {f"{digest(p)}  {p.relative_to(HERE.parent).as_posix()}" for p in paths}
    saved = (HERE / "files.sha256").read_text(encoding="ascii").splitlines()
    assert len(saved) == len(actual) == 25 and actual == set(saved)
    print("PASS archived capture script, 21 screenshots, provenance and manifests")


def verifier(path, expected):
    if digest(path) != expected:
        raise ValueError(f"复核依赖已变动 {path}")
    spec = spec_from_file_location(path.stem, path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def check_noon(item, ui):
    """枚举 B 组从 12 点查找时的所有完整组合，比较实际送审结果。"""
    occupied = item["task"]["occupied"]
    grid = range(540, 901, 15)
    choices = [
        {t for t in grid if not any(s["date"] == day and t < ui.minutes(s["end"])
                                   and t + 90 > ui.minutes(s["start"]) for s in occupied)}
        for day, _, _ in ui.GOAL
    ]
    assert not set.intersection(*choices)

    def cost(starts):
        shifts = [abs(t - 720) for t in starts]
        return (sum(t != 720 for t in starts), max(shifts), sum(shifts),
                sum(a != b for a, b in zip(starts, starts[1:])))

    options = list(product(*choices))
    sent, = [e for e in item["network"] if e["path"] == "/api/academic/requests"]
    actual = tuple(sent["payload"]["weeklyStarts"])
    assert len(options) == 5 and actual in options and cost(actual) == min(map(cost, options))
    print("B noon, 0 shared starts, 5 full plans, changed weeks/max min/total min/switches", cost(actual))


def check_ui(root):
    ui = verifier(HISTORY / "verify_manual11.py",
                  "b2db660daf6b23a3de815a83c24ca89895a3ff22155a56794c17240155fae3f1")
    summary = ui.load(root / "manual.json")
    assert summary["complete"] and summary["passed"] and summary["jarSha256"] == JAR
    assert summary["scriptSha256"] == CAPTURE == digest(HISTORY / "manual11.py")
    assert summary["fixture"]["fixture"] == "077c9cbbb50b955ff35a53e11c7984a8236797f29d756623b3992cb2a6d09880"
    assert summary["fixture"]["used"] == "264682746da9f64460ad1297a5ce12e7196a30109a5f0700a5cc9693357ae721"
    assert summary["humanAttempts"] == 0 and summary["humanMinutes"] is None
    assert summary["viewport"] == {"width": 1366, "height": 900}
    assert set(summary["results"]) == set(MODES) == {*ui.MODES, "probe"}
    starts, notes = {}, set()
    fields = (*ui.PHASES, "save", "all")
    print("Edge", summary["edge"], "actions/requests", *fields)
    for mode in MODES:
        item, starts[mode] = ui.read_result(root, summary, mode)
        counts = ui.recalc(item)
        print(mode, *(f'{counts[k]["actions"]}/{counts[k]["requests"]}' for k in fields))
        if mode == "probe":
            assert "没有可用时段" in item["blocked"] and not item["readback"]
            assert all(day in item["blocked"] for day, _, _ in ui.GOAL[2:])
            assert all(not s["added"] and len(s["records"]) == 1 for s in item["audit"])
            assert all(e["method"] == "GET" or e["path"] == "/api/schedule/suggestions"
                       for e in item["network"])
        else:
            notes.add(ui.check_delivery(item))
            if mode == "paired-new":
                check_noon(item, ui)
    assert starts["common-split"] == starts["common-retry"] == starts["probe"]
    assert starts["paired-new"] == starts["paired-retry"] and len(notes) == 1
    print("PASS 4 UI routes, approvals, rosters, teacher/student readback and 1 unsent probe")


def check_fet(source, data):
    folder = HISTORY.parent / "fet"
    fet = verifier(folder / "verify.py", "d0d5ff2097e5d27de6564515ea673ceda7c0acd2515e36e0487586c4220d521c")
    manifest = fet.read(data / "manifest.json")
    origin = fet.read(HERE.parent / "fet" / "origin.json")
    assert manifest["folioSha256"] == JAR and manifest["captureSha256"] == digest(source / "manual.json")
    assert manifest["scriptSha256"] == digest(folder / "run.py") == (
        "f030290f579367f0f4f681a0a7c242a59819f57b56bcd4c07cdd872446ef3731")
    assert manifest["fetSha256"] == origin["cliSha256"] == (
        "c9321243e0dea9819eb9735e126a29d074d1069cebb4e27e06f8a492edd0d446")
    assert origin["archiveSha256"] == "928cdfd5dcaf04a5fa3b2aefda658de72a0c0619acdc18904cfecd9e3693a99c"
    assert manifest["seeds"] == [90123, 57812, 11946, 48752, 31701, 87325] and manifest["seconds"] == 2
    trials = manifest["trials"]
    assert len(trials) == 8 and {t["case"] for t in trials} == set(fet.CASES)
    for trial in trials:
        fet.inspect(data, trial, source)
    print("PASS 8 FET trials, 2 partial, 6 complete")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("需要启用 Python 断言")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=HERE)
    parser.add_argument("--data", type=Path, default=HERE.parent / "fet" / "data")
    parser.add_argument("--jar", type=Path)
    args = parser.parse_args()
    if args.jar:
        assert digest(args.jar) == JAR
    if args.source.resolve() == HERE and args.data.resolve() == HERE.parent / "fet" / "data":
        check_archive()
    check_ui(args.source)
    check_fet(args.source, args.data)
    print("PASS", JAR)
