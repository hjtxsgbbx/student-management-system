"""在 backend 下运行。每题启动独立的内存 H2，保留白名单内的业务字段。"""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory


HERE = Path(__file__).resolve().parent
DRIVER = HERE.parents[1] / "第十三轮/comparison/manual11.py"
DRIVER_HASH = "42a1881e669fc057b2c402aa6f24e6923951256437f81c2a8247dbc441462311"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def driver():
    if not __debug__ or digest(DRIVER) != DRIVER_HASH:
        raise RuntimeError("需要启用断言并保留原版第十三轮采集脚本")
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location("manual11", DRIVER)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def times(rows):
    return [r["start"] + "-" + r["end"] for r in rows]


def capture(m, trial, last):
    item = trial.item
    blocks = [m.busy(2, 510, 675), m.busy(3, 540, 630), m.busy(4, *last)]
    m.TARGET = None  # 先收集实际预览，再用它核对后续送审与落库，不向界面提供答案。
    trial.setup(blocks)
    trial.observe()
    m.button(trial.zone, "核对后重提").click()
    lines = trial.zone.locator("[data-retry-preview] li")
    m.expect(lines).to_have_count(4)
    m.expect(trial.zone.locator("input[type=time]")).to_have_count(0)
    trial.flush()
    before, query, after = [r for r in item["network"] if r["method"] == "POST"]
    assert before["path"] == after["path"] == "/api/schedule/sessions"
    assert before["payload"]["rows"] == m.ORIGINAL and not after["result"]["conflicts"]
    assert query["path"] == "/api/schedule/suggestions" and query["payload"]["slot"] == m.ORIGINAL[0]
    plan = query["result"]
    assert plan["weeks"] == 4 and plan["roomTooSmall"] is False and plan["today"] < m.DAYS[0]
    rows = m.TARGET = after["payload"]["rows"]
    assert len(rows) == 4 and all(r == dict(s, start=r["start"], end=r["end"])
                                  for r, s in zip(rows, m.ORIGINAL))
    trial.rows(lines, rows)
    rid = trial.submit(trial.zone, rows, retry=True)
    trial.approve([rid])
    trial.readback()
    trial.flush()
    sent, approval = [r for r in item["network"] if r["method"] == "POST"][3:]
    occupied = m.slots(s for s in trial.baseline if s["date"] in m.DAYS)
    assert occupied == blocks
    added = m.slots(trial.item["audit"][-1]["added"])
    assert added == rows
    return dict(
        name=item["mode"], dates=m.DAYS, original=times(before["payload"]["rows"]),
        occupied={s["date"]: t for s, t in zip(occupied, times(occupied))},
        conflictWeeks=sorted(set(c["row"] for c in before["result"]["conflicts"])),
        timeline=[[s["start"], s["end"], s["conflictWeeks"]] for s in plan["roomTimeline"]],
        preview=times(rows), submitted=sent["payload"]["weeklyStarts"],
        status=[sent["result"]["status"], approval["result"]["status"]], added=times(added),
        teacher=times(item["readback"]["teacher"]["rows"]),
        student=times(item["readback"]["student"]["rows"]),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jar", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        raise SystemExit("请指定尚不存在的新文件。")
    if digest(args.jar) != "fcd59145340a2fb49fa2341d574610c1fd5172741839730b49e2ace48d4d5211":
        raise SystemExit("应用摘要不属于第二十八轮。")
    m = driver()
    work = Path("target/solver28")
    work.mkdir(parents=True, exist_ok=True)
    report = dict(jarSha256=digest(args.jar), driverSha256=DRIVER_HASH, cases=[])
    with TemporaryDirectory(dir=work) as temp, m.package(args.jar, Path(temp), report) as jar, \
            m.sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=True)
        report["edge"] = browser.version
        try:
            for name, last in [("early", (540, 645)), ("late", (525, 630))]:
                with m.server.test_server(jar=jar, verification_fixture=True) as base:
                    trial = m.Trial(browser, base, Path(temp), dict(mode=name))
                    try:
                        record = capture(m, trial, last)
                        print(name, record["student"], flush=True)
                        report["cases"].append(record)
                    finally:
                        trial.close()
        finally:
            browser.close()
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    import traceback
    try:
        main()
    except Exception as exc:
        frames = [f"{f.name}@{f.lineno}" for f in traceback.extract_tb(exc.__traceback__)
                  if Path(f.filename).resolve().parent == HERE]
        raise SystemExit("FAIL " + type(exc).__name__ + " " + " / ".join(frames)) from None
