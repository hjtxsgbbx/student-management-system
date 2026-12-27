"""Real weekly resubmission and approval at 320 CSS pixels. From backend, Python 3.12 + Edge."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
import runpy
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
HASH = "1fd27c84a0c978aee4f645f65e138e5f959d0b9b16a6cfa956f53511927f90a7"
VIEW = {"width": 320, "height": 820}


def digest(p):
    return sha256(p.read_bytes()).hexdigest()


def load():
    base = HERE.parents[1]
    if base.name == "score-main":
        base = HERE.parents[4] / "02-交付报告/2026-12-23-迭代验收"
    path = base / "第二十二轮/race/capture_race.py"
    assert digest(path) == HASH
    return runpy.run_path(str(path))


def settle(page):
    page.wait_for_function("""() => !document.getAnimations().some(
        a => a.playState === 'running' && Number.isFinite(a.effect?.getComputedTiming().endTime))""")
    page.evaluate("() => new Promise(done => requestAnimationFrame(()=>requestAnimationFrame(()=>done(true))))")


def run(trial, m, race, helper, data):
    b, expect = m.button, m.expect
    trial.setup(m.PAIRED)
    page = trial.teacher
    panel = trial.zone
    trigger = b(panel, helper["TRIGGER"])
    confirm = b(panel, "确认重新送审")
    cancel = b(panel, "取消")
    teacher_note = panel.locator("textarea")
    title = panel.locator("h3")
    keys = data["keys"]
    phase = "teacher"

    def press(key):
        page.keyboard.press(key)
        keys.append(key)

    def go(loc):
        expect(loc).to_be_visible()
        for n in range(85):
            if loc.evaluate("el=>el===document.activeElement"):
                return n
            press("Tab")
            active = page.locator(".ac-request :focus")
            if active.count() and not loc.evaluate("el=>el===document.activeElement"):
                settle(page)
                info = active.evaluate(m.MEASURE)
                info.update(role=phase, keyCount=len(keys))
                data["otherControls"].append(info)
        raise ValueError(f"Cannot reach {loc} with Tab")

    def capture(name, loc, by_tab=False):
        if by_tab:
            go(loc)
        expect(loc).to_be_focused()
        settle(page)
        info = loc.evaluate(m.MEASURE)
        info.update(name=name, role=phase, keyCount=len(keys), aria=loc.get_attribute("role"))
        checks = ("focus", "focusVisible", "inside", "outlineInside", "hit9", "noOverflow", "toastClear")
        info["issues"] = [key for key in checks if not info[key]]
        if info["interactive"] and min(info["width"], info["height"]) < 24:
            info["issues"].append("under24px")
        info["file"] = name + ".png"
        shot = trial.out / info["file"]
        page.screenshot(path=shot)
        info["sha256"] = digest(shot)
        data["steps"].append(info)
        print(name, info["width"], info["height"], info["issues"] or "OK", flush=True)

    def input_text(value):
        press("Control+a")
        page.keyboard.insert_text(value)
        keys.append("insert_text")

    capture("01-search", trigger, True)
    press("Enter")
    capture("02-preview", title)
    data["preview"] = trial.rows(panel.locator("[data-retry-preview] li"), m.TARGET)
    capture("03-reason", teacher_note, True)
    capture("04-confirm", confirm, True)
    capture("05-cancel", cancel, True)
    press("Enter")
    capture("06-return", trigger)
    press("Enter")
    capture("07-preview", title)
    capture("08-reason", teacher_note, True)
    input_text(m.AMENDED)
    expect(teacher_note).to_have_value(m.AMENDED)
    capture("09-submit", confirm, True)
    with page.expect_response("**/api/academic/requests") as pending:
        press("Enter")
    assert pending.value.ok and pending.value.json()["status"] == "OFFICE"
    rid = pending.value.json()["id"]
    assert pending.value.request.post_data_json["retryOf"] == trial.parent and rid != trial.parent
    expect(panel.locator("[role=status]")).to_contain_text("已提交")
    data["receipt"] = panel.locator("[role=status]").inner_text()
    capture("10-receipt", panel.locator("a"))
    data["submitted"] = pending.value.status
    page = trial.office
    phase = "office"
    page.bring_to_front()
    page.goto(trial.base + "/#/campus/requests?view=inbox")
    card = page.locator(".ac-request").filter(has_text=m.AMENDED)
    expect(card).to_contain_text("待教务审核")
    trial.rows(card.locator("[data-weekly-request] li"), m.TARGET)
    source = card.locator("[data-retry-source]")
    expect(source).to_have_attribute("href", "#/campus/requests?view=inbox&requestId=" + trial.parent)
    note = card.locator("[name=note]")
    approve = b(card, "通过")
    capture("11-original", source, True)
    capture("12-note", note, True)
    input_text(m.APPROVE)
    capture("13-approve", approve, True)
    event = {}
    race["occupy"](trial, m, event)
    with page.expect_response(f"**/api/academic/requests/{rid}/decision") as failed:
        press("Enter")
    error = failed.value.json()
    data["rejected"] = failed.value.status
    assert data["rejected"] == 409 and error["error"] == "SCHEDULE_CONFLICT"
    alert = page.locator(".ac-message[role=alert]")
    capture("14-alert", alert)
    assert alert.inner_text() == error["message"] and m.DAYS[2] in alert.inner_text()
    expect(note).to_have_value(m.APPROVE)
    expect(card).to_contain_text("待教务审核")
    after = race["snapshot"](trial)
    assert after == event["occupied"]
    assert error["conflicts"][0]["row"] == 3
    capture("15-note-kept", note, True)
    capture("16-retry", approve, True)
    old_ids = {s["sessionId"] for s in trial.baseline}
    blocker, = [s for s in after["schedules"]["office"] if s["sessionId"] not in old_ids]
    move = m.busy(3, 1020, 1170)
    trial.api("schedule/sessions/" + blocker["sessionId"], dict(slot=move, version=blocker["version"]), "PUT")
    cleared = race["snapshot"](trial)
    with page.expect_response(f"**/api/academic/requests/{rid}/decision") as done:
        press("Enter")
    data["retry"] = done.value.status
    print("retry response", done.value.status, flush=True)
    status = page.locator(".ac-message[role=status]")
    if not done.value.ok:
        raise ValueError(done.value.json().get("message"))
    expect(status).to_be_focused()
    capture("17-success", status)
    completed = race["snapshot"](trial)
    event.update(parent=trial.parent, mode="before-approval", retry=rid, after=after)
    data.update(conflict=event, error=error, approved=done.value.json(),
                cleared=cleared, completed=completed)
    data["counts"] = {}
    for role in ("teacher", "office", "student"):
        phases = [event["before"], event["occupied"], after, cleared, completed]
        counts = [len(s["schedules"][role]) for s in phases]
        data["counts"][role] = counts
        assert counts == [8, 9, 9, 9, 13]
        delta = m.compare(cleared["schedules"][role], completed["schedules"][role], m.TARGET)
        assert delta["savedCorrect"]
    for view in completed["records"].values():
        assert len(view) == 2
        parent, = [r for r in view if r["request_id"] == trial.parent]
        child, = [r for r in view if r["request_id"] == rid]
        assert parent["status"] == "REJECTED" and child["status"] == "APPROVED"
        assert child["retryOf"] == trial.parent and child["decision"] == m.APPROVE
    assert not trial.item["errors"]


def main():
    if not __debug__:
        raise SystemExit("Use Python without -O")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jar", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    jar = args.jar.resolve(strict=True)
    out = args.out.resolve()
    race = load()
    assert digest(jar) == race["JAR"]
    helper, m = race["load"]()
    out.mkdir(parents=True, exist_ok=False)
    data = dict(jarSha256=digest(jar), captureSha256=digest(Path(__file__)), raceSha256=HASH,
                utc=datetime.now(timezone.utc).isoformat(), playwright=version("playwright"),
                viewport=VIEW, humanAttempts=0, steps=[], keys=[], otherControls=[])
    with TemporaryDirectory() as tmp, m.package(jar, tmp, data) as copied, m.sync_playwright() as pw:
        edge = pw.chromium.launch(channel="msedge", headless=True)
        data["edge"] = edge.version
        try:
            with m.server.test_server(jar=copied, verification_fixture=True) as base:
                t = m.Trial(edge, base, out, dict(mode="paired-forward"))
                try:
                    for p in t.pages.values():
                        p.set_viewport_size(VIEW)
                    run(t, m, race, helper, data)
                finally:
                    t.close()
        finally:
            edge.close()
    helper["check_privacy"](data)
    m.dump(out / "results.json", data)


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    main()

