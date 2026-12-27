"""Collect cross-version identity and keyboard checks against a fresh loopback JVM per viewport."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import traceback

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parent / "conflict"))
from collect import (MEMBERS, SHEET, TEACHER, batch, digest, expect, loopback_port, projected,
                     send, server, sync_playwright)

SEED = HERE / "fixture.sql"
JAR = "004d17db43d10a3858f27690aecb129d30dbdccec4676d33d0602ccccec6f0aa"


def sid(n):
    return f"r31_{n:03d}"


def capture(browser, base, folder, width):
    port = loopback_port(base)
    code, info, _ = send(port, "POST", "/api/auth/login", body=dict(loginName=TEACHER[0], password=TEACHER[1]))
    assert code == 200

    def peer(method, path, payload=None):
        code, body, _ = send(port, method, path, info["token"], payload)
        assert code == 200
        return body

    def read():
        return batch(peer("GET", SHEET + "?page=1&pageSize=50"))

    def join(n):
        roster = peer("GET", MEMBERS)
        added = peer("POST", MEMBERS, dict(studentId=sid(n), expectedCourseVersion=roster["courseVersion"]))
        assert added["studentId"] == sid(n) and added["groupId"] == "grp_01a"

    def leave(n):
        current = next(m for m in peer("GET", MEMBERS)["members"] if m["studentId"] == sid(n))
        removed = peer("DELETE", f"{MEMBERS}/{sid(n)}?expectedRosterVersion={current['rosterVersion']}")
        assert removed["removed"] and removed["studentId"] == sid(n)

    def change(version, scores):
        body = dict(version=version, scores=[dict(studentId=sid(i), score=s) for i, s in enumerate(scores, 1)])
        result = peer("PUT", SHEET, body)
        assert result["version"] == version + 1 and result["savedDraftCount"] == 8

    height = 568 if width == 320 else 920
    page = browser.new_page(viewport=dict(width=width, height=height))
    page.set_default_timeout(20000)
    errors, writes = [], []
    page.on("pageerror", lambda _: errors.append("error"))
    page.goto(base + "/#/login")
    page.fill("#loginName", TEACHER[0])
    page.fill("#password", TEACHER[1])
    page.click("#login-btn")
    expect(page.locator(".rail")).to_be_visible()
    with page.expect_response(lambda r: SHEET + "?" in r.url) as start:
        page.goto(base + "/#/teacher/courses/crs_01?group=grp_01a")
    fields = page.locator("input[data-student]")
    expect(fields).to_have_count(9)
    data = dict(width=width, height=height, initial=batch(start.value.json()), writes=writes)
    for i in range(1, 9):
        page.locator(f'input[data-student="{sid(i)}"]').fill(str(80.5 + i))

    def on_request(req):
        if req.method not in ("GET", "HEAD", "OPTIONS") and (SHEET in req.url or MEMBERS in req.url):
            assert req.url.endswith(SHEET) and req.method == "PUT"
            writes.append(req.post_data_json)

    page.on("request", on_request)
    save = page.locator("#ws-save")
    refresh = page.locator("#refresh-scores")
    keep = page.locator("#keep-mine")
    title = page.locator("#class-version")
    status = page.locator("#refresh-status")
    panel = page.locator("#class-snapshot")

    def state():
        return dict(inputs=fields.evaluate_all("xs => xs.map(x => [x.dataset.student, x.value])"),
                    writeCount=len(writes))

    def preview():
        assert panel.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
        table = panel.locator("tbody tr").evaluate_all("""rows => rows.map(r => [
          r.dataset.studentId, r.cells[0].firstChild.textContent, r.querySelector('small').innerText,
          r.cells[1].innerText, r.cells[2].innerText])""")
        return dict(title=title.inner_text(), rows=table, **state())

    def reject_swap(path, n, partner, keys, button):
        # A pairwise swap keeps all IDs, counts and unique student numbers intact.
        def alter(route):
            response = route.fetch()
            body = response.json()
            rows = body["latestValues"] if path == SHEET else body["scores"]
            by_id = {r["studentId"]: r for r in rows}
            a, b = by_id[sid(n)], by_id[sid(partner)]
            for key in keys:
                a[key], b[key] = b[key], a[key]
            route.fulfill(response=response, json=body)

        page.route("**" + path, alter, times=1)
        with page.expect_response(lambda r: r.url.endswith(SHEET) if path == SHEET else SHEET + "?" in r.url) as result:
            button.press("Enter")
        response = result.value
        payload = response.json()
        if path == SHEET:
            alert = page.locator('#ws-msg [role="alert"]')
            expect(alert).to_contain_text("冲突快照中的学生身份或成绩不一致")
            expect(keep).to_have_count(0)
            expect(refresh).to_have_count(0)
            return dict(status=response.status, version=payload["currentVersion"], rows=projected(payload["latestValues"]),
                        warning=alert.inner_text(), **state())
        expect(status).to_contain_text("未能读取同一版本")
        expect(keep).to_be_enabled()
        return dict(status=response.status, received=batch(payload), warning=status.inner_text(), retained=preview())

    leave(9)
    join(10)
    change(8, list(range(31, 39)))
    data["atConflict"] = read()
    data["bad409"] = {k: reject_swap(SHEET, 1, 10, [k], save) for k in ("name", "sno")}
    with page.expect_response(lambda r: r.url.endswith(SHEET)) as actual:
        save.press("Enter")
    expect(refresh).to_be_visible()
    body = actual.value.json()
    data["conflict"] = dict(status=actual.value.status, version=body["currentVersion"], rows=projected(body["latestValues"]),
                            rejected=body["rejectedWrite"], **state())

    def review(version):
        keep.press("Enter")
        dialog = page.get_by_role("dialog", name="确认操作")
        region = dialog.get_by_role("region", name="逐人核对将覆盖的成绩")
        cancel = dialog.get_by_role("button", name="取消")
        accept = dialog.get_by_role("button", name="确认", exact=True)
        expect(cancel).to_be_focused()
        page.keyboard.press("Shift+Tab")
        expect(region).to_be_focused()
        expect(region).to_have_attribute("tabindex", "0")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        dims = region.evaluate("e => [e.clientWidth, e.scrollWidth, e.clientHeight, e.scrollHeight, e.scrollTop]")
        assert all(el.evaluate("e => e.scrollWidth <= e.clientWidth + 1") for el in (dialog, region))
        result = dict(details=region.inner_text(), geometry=dims, **state())
        for key in ("Home", "End"):
            page.keyboard.press(key)
            page.wait_for_function("""([e, key]) => key === 'Home' ? e.scrollTop === 0 :
                Math.abs(e.scrollHeight - e.scrollTop - e.clientHeight) <= 1""", arg=[region.element_handle(), key])
            expect(region).to_be_focused()
            for button in (cancel, accept):
                expect(button).to_be_in_viewport(ratio=1)
                expect(button).to_be_enabled()
            shot = folder / f"v{version}-{key.lower()}.png"
            dialog.screenshot(path=shot)
            result[key] = dict(top=region.evaluate("e => e.scrollTop"), image=digest(shot))
        page.keyboard.press("Tab")
        expect(cancel).to_be_focused()
        page.keyboard.press("Enter")
        expect(dialog).to_have_count(0)
        expect(keep).to_be_focused()
        result["cancel"] = dict(api=read(), **state())
        return result

    data["at9"] = review(9)
    leave(10)
    join(11)
    data["firstRead"] = read()
    refresh.press("Enter")
    expect(title).to_contain_text("v11")
    expect(title).to_be_focused()
    data["at11"] = preview()
    join(9)
    join(10)
    join(12)
    change(14, [0, None, 63.5, 64.5, 65.5, 66.5, 67.5, 68.5])
    data["latest"] = read()
    data["badReads"] = {}
    for n in (9, 10, 11):
        for keys in (["name"], ["sno"], ["name", "sno"]):
            key = f"{n}-" + "-".join(keys)
            data["badReads"][key] = reject_swap(SHEET + "?*", n, 12, keys, refresh)
    refresh.press("Enter")
    expect(title).to_contain_text("v15")
    expect(title).to_be_focused()
    data["at15"] = preview()
    data["review"] = review(15)
    keep.press("Enter")
    dialog = page.get_by_role("dialog", name="确认操作")
    expect(dialog.get_by_role("button", name="取消")).to_be_focused()
    data["reopened"] = dialog.get_by_role("region").inner_text()
    page.keyboard.press("Tab")
    expect(dialog.get_by_role("button", name="确认", exact=True)).to_be_focused()
    with page.expect_response(lambda r: r.url.endswith(SHEET) and r.request.method == "PUT") as saved:
        page.keyboard.press("Enter")
    expect(page.locator("#draft-indicator")).to_have_text("已暂存")
    data["accepted"] = dict(status=saved.value.status, version=saved.value.json()["version"],
                            count=saved.value.json()["savedDraftCount"], api=read(), **state())
    page.close()
    data["pageErrors"] = len(errors)
    return data


def run(jar, output, width):
    assert width in (320, 1280) and digest(jar) == JAR and not output.exists()
    server.assert_runtime_fixture_free(jar)
    args = [s + "," + SEED.as_uri() if s.startswith("--spring.sql.init.data-locations=") else s
            for s in server.fixture_args()]
    output.mkdir(parents=True)
    with server.test_server(*args, jar=jar, env=server.server_env(os.environ, True)) as base, sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge")
        try:
            data = capture(browser, base, output, width)
            data.update(browser=browser.version, utc=datetime.now(timezone.utc).isoformat(timespec="seconds"))
        finally:
            browser.close()
    assert digest(jar) == JAR
    data.update(jar=JAR, fixture=digest(server.FIXTURE), seed=digest(SEED), script=digest(Path(__file__)),
                helper=digest(HERE.parent / "conflict/collect.py"))
    with (output / "observed.json").open("x", encoding="utf8") as fp:
        json.dump(data, fp, ensure_ascii=False, separators=(",", ":"))


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 4:
        raise SystemExit("Use python -B -X utf8 run.py JAR NEW_OUTPUT_DIR WIDTH")
    try:
        run(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), int(sys.argv[3]))
    except Exception as error:
        frames = [f"{f.name}@{f.lineno}" for f in traceback.extract_tb(error.__traceback__)
                  if Path(f.filename).parent.resolve() == HERE]
        raise SystemExit(f"{type(error).__name__}: {' / '.join(frames)}") from None
    print("Identity capture complete", sys.argv[3])
