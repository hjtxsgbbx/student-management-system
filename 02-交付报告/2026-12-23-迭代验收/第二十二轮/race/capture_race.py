"""在隔离的 H2 与 Edge 中，从被驳回的原单检查三个竞争条件。"""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path
from runpy import run_path
import sys
from tempfile import TemporaryDirectory


HERE = Path(__file__).resolve().parent
JAR = "75e65befe0f61a143cf919c2ff8f826281807d01d11e61069ed3b98db3b929db"
PREVIOUS = "5fa66d7e5ca69d04fe47119728627ea1f8cc4d3bf473b6f2adddd5594d955499"
MODES = ("before-submit", "before-approval", "before-search")


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def load():
    archive = HERE.parents[1]
    if archive.name == "score-main":
        archive = HERE.parents[4] / "02-交付报告/2026-12-23-迭代验收"
    old = archive / "第二十一轮/comparison/capture.py"
    assert digest(old) == PREVIOUS
    helper = run_path(str(old))
    manual = helper["from_history"]("manual11.py", helper["CAPTURE"])
    return helper, manual


def snapshot(trial):
    records = {}
    for role in ("office", "teacher"):
        reply = trial.api("academic?page=1", role=role)
        assert len(reply["requests"]) == reply["page"]["total"]
        records[role] = reply["requests"]
    schedules = {role: trial.api(role=role)["sessions"] for role in trial.pages}
    return dict(records=records, schedules=schedules)


def occupy(trial, manual, output):
    row = manual.busy(3, 840, 990)
    output["before"] = snapshot(trial)
    output["interleaveAfter"] = len(trial.item["network"])
    payload = dict(kind="CLASS", rows=[row])
    result = trial.api("schedule/sessions", payload)
    assert result["saved"]
    output["otherClass"] = dict(request=payload, response=result, status=trial.item["controls"][-1]["status"])
    output["occupied"] = snapshot(trial)


def run_case(t, manual, trigger):
    button, expect = manual.button, manual.expect
    t.setup(manual.PAIRED)
    t.observe()
    record = dict(parent=t.parent, mode=t.mode)
    if t.mode == "before-search":
        occupy(t, manual, record)
    panel = t.zone
    later = button(panel, trigger)
    expect(later).to_be_enabled()
    later.click()
    if t.mode == "before-search":
        expect(panel.locator("[role=status]")).to_contain_text("6 小时内没有当天可用的空档")
        expect(button(panel, "手动调整时段")).to_be_enabled()
        focus, notice = later, panel.locator("[role=status]")
    else:
        record["preview"] = t.rows(panel.locator("[data-retry-preview] li"), manual.TARGET)
        expect(panel.locator("textarea")).to_have_value(manual.REASON)
        if t.mode == "before-submit":
            panel.locator("textarea").fill(manual.AMENDED)
            occupy(t, manual, record)
            with t.teacher.expect_response("**/api/academic/requests"):
                button(panel, "确认重新送审").click()
            expect(panel.locator("[role=status]")).to_contain_text("空档已变化")
            focus, notice = later, panel.locator("[role=status]")
        else:
            rid = t.submit(panel, manual.TARGET, retry=True)
            record["retry"] = rid
            page = t.office
            page.bring_to_front()
            page.goto(t.base + "/#/campus/requests?view=inbox")
            card = page.locator(".ac-request").filter(has_text=manual.AMENDED)
            expect(card).to_contain_text("待教务审核")
            t.rows(card.locator("[data-weekly-request] li"), manual.TARGET)
            expect(card.locator("[data-retry-source]")).to_have_attribute(
                "href", "#/campus/requests?view=inbox&requestId=" + t.parent)
            card.locator("[name=note]").fill(manual.APPROVE)
            occupy(t, manual, record)
            with page.expect_response(f"**/api/academic/requests/{rid}/decision"):
                button(card, "通过").click()
            focus = notice = page.locator(".ac-message[role=alert]")
            expect(card.locator("[name=note]")).to_have_value(manual.APPROVE)
            expect(card).to_contain_text("待教务审核")
            panel = page.locator(".ac-desk")
    expect(focus).to_be_focused()
    expect(notice).to_contain_text(manual.DAYS[2])
    expect(button(panel, "确认重新送审")).to_have_count(0)
    record["message"] = notice.inner_text()
    record["focused"] = focus.inner_text()
    page = t.office if t.mode == "before-approval" else t.teacher
    target = notice if t.mode == "before-approval" else panel
    # Wait until the actual feedback stops moving before cropping the screenshot.
    page.wait_for_function("""() => !document.getAnimations().some(a =>
        a.playState === 'running' && Number.isFinite(a.effect?.getComputedTiming().endTime))""")
    target.evaluate("""node => new Promise(done => {
        node.scrollIntoView({behavior: 'instant', block: 'center'})
        requestAnimationFrame(() => requestAnimationFrame(() => done(true)))
    })""")
    record["shot"] = t.shot("feedback", target, page)
    record["after"] = snapshot(t)
    for entry, response in t.responses:
        entry["result"] = response.json()
    assert not t.pending and not t.item["errors"]
    record["network"] = t.item["network"]
    return record


def main():
    if not __debug__:
        raise SystemExit("请启用断言")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jar", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    jar, out = args.jar.resolve(strict=True), args.out.resolve()
    assert digest(jar) == JAR
    sys.dont_write_bytecode = True
    helper, m = load()
    out.mkdir(parents=True, exist_ok=False)
    results = dict(jarSha256=JAR, captureSha256=digest(Path(__file__)), previousSha256=PREVIOUS,
                   manualSha256=helper["CAPTURE"], utc=datetime.now(timezone.utc).isoformat(),
                   humanAttempts=0, viewport=m.VIEW, playwright=version("playwright"), cases=[])
    with TemporaryDirectory() as tmp, m.package(jar, tmp, results) as copied, m.sync_playwright() as pw:
        edge = pw.chromium.launch(channel="msedge", headless=True)
        results["edge"] = edge.version
        try:
            for mode in MODES:
                print("START", mode, flush=True)
                with m.server.test_server(jar=copied, verification_fixture=True) as base:
                    trial = m.Trial(edge, base, out, dict(mode=mode))
                    try:
                        entry = run_case(trial, m, helper["TRIGGER"])
                        entry["shotSha256"] = digest(out / entry["shot"])
                        helper["check_privacy"](entry)
                        results["cases"].append(entry)
                        print(mode, entry["message"], flush=True)
                    finally:
                        trial.close()
        finally:
            edge.close()
    helper["check_privacy"](results)
    m.dump(out / "race.json", results)


if __name__ == "__main__":
    main()
