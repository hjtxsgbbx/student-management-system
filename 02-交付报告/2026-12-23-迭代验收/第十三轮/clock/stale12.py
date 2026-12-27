"""Exercise weekly submission and resubmission against an isolated packaged server."""
import argparse
from datetime import date, timedelta
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile
from urllib.parse import urlsplit
from zipfile import ZipFile


sys.dont_write_bytecode = True
sys.modules["_wmi"] = None
BASELINE = "16ea471955efb4824143347e4dd81d7d12316973782249d2cab8bfd96dca730c"
BOARD = "/api/schedule"
CLOCK = BOARD + "/clock"
SUGGEST = BOARD + "/suggestions"
PREVIEW = BOARD + "/sessions"
SUBMIT = "/api/academic/requests"
ASSETS = {"/schedule.js", "/weekly-planner.js"}


def write(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf8")


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def measure(browser, base, jar, out, mode):
    from playwright.sync_api import expect
    from schedule_ui_test import button, login, visit

    errors, assets, network, changes, observations = [], [], [], [], []
    faults, busy_clicks = [], []
    retry = mode == "resubmit"
    wanted = {"/academic.js"} if retry else ASSETS
    admin, teacher = [browser.new_page(viewport=dict(width=1366, height=900)) for _ in range(2)]
    phase = "login"
    teacher.on("pageerror", lambda exc: errors.append(str(exc)))

    def record(request):
        path = urlsplit(request.url).path
        if path.startswith(("/api/schedule", "/api/academic")):
            assert request.url.startswith(base + "/")
            network.append((phase, path, request))

    teacher.on("request", record)
    teacher.on("response", lambda res: assets.append(res) if urlsplit(res.url).path in wanted else None)
    for page, user in [(admin, "admin01"), (teacher, "teacher01")]:
        page.set_default_timeout(12_000)
        page.goto(base + "/#/login")
        login(page, (user, "123456"))

    def api(method, path, body=None, page=admin):
        response = page.request.fetch(base + "/api/" + path, method=method, data=body,
                                      headers=page.evaluate("Store.headers()"))
        assert response.ok, (path, response.status, response.text()[:160])
        return response.json()

    def snapshot():
        ledger = api("GET", "academic")
        assert len(ledger["requests"]) == ledger["page"]["total"]
        board = api("GET", "schedule")
        return dict(today=board["today"], localTime=board["localTime"],
                    ledger=ledger["requests"], total=ledger["page"]["total"], sessions=board["sessions"])

    day = date.fromisoformat(api("GET", "schedule")["today"])
    term = api("POST", "campus/terms", dict(title="跨日校时测试", start=str(day - timedelta(days=7)),
                                          end=str(day + timedelta(days=45))))["termId"]
    course = api("POST", "campus/offerings", dict(termId=term, code="TIME12", name="实验课补课",
                                               teacherId="t_01", credits=2, capacity=12))["courseId"]
    api("PUT", "academic/policies", dict(termId=term, classId="", version=0, creditLimit=None,
                                         allowConflict=False, requireApproval=True))
    tomorrow = day + timedelta(days=1)
    source = None
    if retry:
        opening = next(c for c in api("GET", "schedule", page=teacher)["courses"] if c["courseId"] == course)
        slot = dict(courseId=course, roomId="rm_a", date=str(tomorrow), start="00:00", end="01:00")
        seed = dict(kind="EXTRA", slot=slot, courseId=course, weeklyStarts=[0, 0],
                    expectedRevision=opening["revision"], expectedCode=opening["code"], reason="申请两周实验室补课")
        source = api("POST", "academic/requests", seed, teacher)["id"]
        api("POST", f"academic/requests/{source}/decision", dict(action="REJECT", version=1, note="请补充理由"))
    before = snapshot()
    assert before["total"] == int(retry)
    fake = dict(today=str(day - timedelta(days=1)), localTime="23:59:50")
    frozen = teacher.evaluate("""() => {
        const sample = performance.now();
        Object.defineProperty(performance, 'now', {value: () => sample});
        return sample;
    }""")

    def stale(route):
        original = route.fetch()
        assert original.ok
        payload = original.json()
        changed = {**payload, **fake}
        keys = [k for k in payload if payload[k] != changed[k]]
        changes.append(dict(path=urlsplit(route.request.url).path, keys=keys,
                            original={k: payload[k] for k in fake}, injected=fake))
        route.fulfill(response=original, json=changed)

    editor = teacher.locator(".sc-editor")
    online = teacher.locator("[data-retry-weekly]") if retry else editor.locator("[data-online]")
    memo = online.locator("textarea")
    send = button(online, "确认重新送审" if retry else "提交教务审批")
    status = online.get_by_role("status")
    reason = "跨日核对两周实验室补课，保留申请理由"

    def prepare(target):
        nonlocal phase
        phase = "prepare-" + str(target)
        if target == day:
            teacher.route(base + BOARD, stale, times=1)
            teacher.route(base + SUGGEST, stale, times=1)
            visit(teacher, base, "timetable")
            button(teacher, "新增安排").click()
            editor.locator("[name=courseId]").select_option(course)
            editor.locator("[name=roomId]").select_option("rm_a")
        for name, value in dict(date=str(target), start="00:00", end="01:00", weeks="2").items():
            editor.locator(f"[name={name}]").fill(value)
        with teacher.expect_response(base + SUGGEST) as suggested:
            button(editor, "查找可用时段").click()
        assert suggested.value.ok and suggested.value.json()["approvalRequired"]
        expect(editor.locator(".weekly-checks li")).to_have_count(2)
        with teacher.expect_response(base + PREVIEW) as checked:
            button(editor, "生成教务清单").click()
        preview = checked.value
        assert preview.ok and preview.request.post_data_json["preview"] is True
        assert preview.json()["approvalRows"] == [1, 2] and not preview.json()["saved"]
        memo.fill(reason)
        expect(send).to_be_enabled()
        send.focus()
        teacher.screenshot(path=out / (phase + ".png"))
        assert [v["path"] for v in changes[-2:]] == [BOARD, SUGGEST]

    def prepare_resubmission():
        nonlocal phase
        phase = "prepare-resubmit"
        teacher.goto(base + "/#/campus/requests?view=inbox&requestId=" + source)
        with teacher.expect_response(base + PREVIEW) as checked:
            button(online, "核对后重提").press("Enter")
        assert checked.value.ok and checked.value.request.post_data_json["preview"]
        expect(online.locator("[data-retry-preview] li")).to_have_count(2)
        expect(memo).to_have_value(seed["reason"])
        memo.fill(reason)
        send.focus()
        teacher.screenshot(path=out / (phase + ".png"))

    def observe():
        state = online.evaluate("""el => ({
            message: el.querySelector('[role=status]').innerText,
            reason: el.querySelector('textarea')?.value,
            focused: el.contains(document.activeElement) ? document.activeElement.tagName : null,
            busy: el.closest('[aria-busy=true]')?.getAttribute('aria-busy') || null,
            canEdit: el.querySelector('textarea')?.matches(':read-write'),
            canSend: el.querySelector('button')?.matches(':enabled'),
            elapsedSample: performance.now()
        })""")
        teacher.screenshot(path=out / (phase + ".png"))
        state.update(phase=phase, readback=snapshot())
        observations.append(state)
        assert state["elapsedSample"] == frozen
        assert state["readback"]["sessions"] == before["sessions"]
        assert state["busy"] is None

    def unchanged():
        expect(memo).to_have_value(reason)
        expect(memo).to_be_editable()
        expect(send).to_be_enabled()
        observe()
        assert observations[-1]["readback"]["ledger"] == before["ledger"]

    def fault(route):
        if phase == "offline":
            faults.append(dict(phase=phase, action="abort"))
            route.abort("failed")
            return
        original = route.fetch()
        assert original.ok
        body = original.json()
        if phase == "expired":
            # This rejected request is still in the future on the server.
            body.update(today=str(tomorrow), localTime="00:00:00")
        else:
            del body[phase.removeprefix("missing-")]
        faults.append(dict(phase=phase, original=original.json(), injected=body))
        route.fulfill(response=original, json=body)

    def check_failure(label):
        nonlocal phase
        phase = label
        if label != "expired" or retry:
            teacher.route(base + CLOCK, fault, times=1)
        send.press("Enter")
        expect(status).to_contain_text("已开始" if label == "expired" else "未能核对学校时间")
        expect(status if retry else send).to_be_focused()
        expect(status).to_be_visible()
        expect(send).to_be_enabled()
        unchanged()
        assert [p for step, p, _ in network if step == phase] == [CLOCK]

    def repeat_while_busy(route):
        # Hold each real request before dispatch. Use pointer input, never force a DOM click.
        state = send.evaluate("""el => {
            const box = el.getBoundingClientRect();
            const x = box.left + box.width/2, y = box.top + box.height/2;
            return {disabled: el.disabled, ariaBusy: !!el.closest('[aria-busy=true]'), x, y,
                    hit: el.contains(document.elementFromPoint(x,y))};
        }""")
        assert state["disabled"] and state["ariaBusy"] and state["hit"], state
        teacher.mouse.dblclick(state["x"], state["y"])
        state.update(path=urlsplit(route.request.url).path, clicks=2)
        busy_clicks.append(state)
        route.continue_()

    def succeed():
        nonlocal phase
        phase = "retry"
        teacher.route(base + CLOCK, repeat_while_busy, times=1)
        teacher.route(base + SUBMIT, repeat_while_busy, times=1)
        with teacher.expect_response(base + SUBMIT) as posted:
            send.click()
        assert posted.value.ok, posted.value.text()
        receipt = posted.value.json()
        assert receipt["status"] == "OFFICE" and receipt["id"] != source
        expect(status).to_contain_text("已提交")
        expect(online.get_by_role("link")).to_be_focused()
        expect(send).to_have_count(0)
        observe()
        assert [p for step, p, _ in network if step == phase] == [CLOCK, SUBMIT]
        after = observations[-1]["readback"]
        assert after["total"] == before["total"] + 1
        entry = next(r for r in after["ledger"] if r["request_id"] == receipt["id"])
        assert entry["status"] == "OFFICE" and entry["reason"] == reason
        assert entry.get("retryOf") == source
        assert [r for r in after["ledger"] if r != entry] == before["ledger"]

        phase = "ledger"
        online.get_by_role("link").press("Enter")
        for page in (teacher, admin):
            if page == admin:
                page.goto(base + "/#/campus/requests?view=inbox")
                page.reload()
            row = page.locator(".ac-request").filter(has_text=reason)
            expect(row).to_have_count(1)
            expect(row).to_contain_text("待教务审核")
            expect(row.locator("[data-weekly-request] li")).to_have_count(2)
            if page == teacher:
                expect(button(row, "撤回申请")).to_be_enabled()
            row.scroll_into_view_if_needed()
            page.screenshot(path=out / ("teacher.png" if page == teacher else "admin.png"))
        latest = snapshot()
        assert latest["ledger"] == after["ledger"] and latest["sessions"] == before["sessions"]
        return latest

    if retry:
        prepare_resubmission()
    else:
        prepare(day)
    bundled = []
    with ZipFile(jar) as archive:
        for res in assets:
            path = urlsplit(res.url).path
            body = res.body()
            assert res.url.startswith(base + "/") and res.ok
            assert body == archive.read("BOOT-INF/classes/static" + path)
            bundled.append(dict(url=res.url, sha256=sha256(body).hexdigest()))
    assert {urlsplit(a["url"]).path for a in bundled} == wanted, bundled
    latest = None
    phase = "expired"
    if mode == "baseline":
        with teacher.expect_response(base + SUBMIT) as rejected:
            teacher.keyboard.press("Enter")
        assert rejected.value.status == 409 and "APPLICATION_CHANGED" in rejected.value.text()
        expect(status).to_contain_text("请核对后重新提交")
        unchanged()
        assert [p for step, p, _ in network if step == phase] == [SUBMIT]
    else:
        check_failure("expired")
        if not retry:
            prepare(tomorrow)
        for label in ("offline", "missing-today", "missing-localTime"):
            check_failure(label)
        latest = succeed()

    requests = []
    for step, path, request in network:
        response = request.response()
        result = dict(phase=step, method=request.method, url=request.url, path=path,
                      body=request.post_data_json, status=response.status if response else None)
        if response:
            result["response"] = response.json()
        else:
            result["failure"] = request.failure
        requests.append(result)
    assert not errors, errors
    assert sum(r["path"] == SUBMIT for r in requests) == 1
    assert not any(r["path"] == PREVIEW and not r["body"].get("preview") for r in requests)
    return dict(mode=mode, origin=base, edge=browser.version, assets=bundled, day=str(day), courseId=course,
                pageErrors=errors, frozenSample=frozen, injections=changes, reason=reason, before=before,
                observations=observations, network=requests, faults=faults, busyClicks=busy_clicks,
                rejectedId=source, refreshed=latest)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["baseline", "candidate", "resubmit"])
    parser.add_argument("jar", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--backend", type=Path, default=Path("backend"))
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("Run without -O so assertions are active")
    sys.path.insert(0, str((args.backend / "tools").resolve(strict=True)))
    from local_test_server import test_server, assert_runtime_fixture_free
    from playwright.sync_api import sync_playwright, expect

    jar = args.jar.resolve(strict=True)
    identity = digest(jar)
    assert (identity == BASELINE) == (args.mode == "baseline")
    assert_runtime_fixture_free(jar)
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory(dir=out) as scratch:
        copy = Path(shutil.copyfile(jar, Path(scratch) / jar.name))
        assert identity == digest(copy)
        with test_server(verification_fixture=True, jar=copy) as base, sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", headless=True)
            expect.set_options(timeout=12_000)
            try:
                facts = measure(browser, base, copy, out, args.mode)
            except Exception:
                for index, ctx in enumerate(browser.contexts):
                    for n, page in enumerate(ctx.pages):
                        page.screenshot(path=out / f"failed-{index}-{n}.png")
                raise
            finally:
                browser.close()
        assert identity == digest(copy) == digest(jar)
    facts.update(jar=identity)
    write(out / "results.json", facts)
    print("PASS", args.mode, identity, "Edge", facts["edge"])


if __name__ == "__main__":
    main()
