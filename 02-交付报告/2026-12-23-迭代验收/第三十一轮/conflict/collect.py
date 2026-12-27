"""Run from backend. Use a fresh in-memory teaching database per browser width."""
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import traceback
from urllib.parse import parse_qs, urlsplit

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(Path("tools").resolve()))
for key in tuple(os.environ):
    if key.upper() not in {
        "SYSTEMROOT", "WINDIR", "COMSPEC", "PATH", "PATHEXT", "TEMP", "TMP", "USERPROFILE",
        "LOCALAPPDATA", "JAVA_HOME", "SYSTEMDRIVE", "PROGRAMDATA", "APPDATA", "PROGRAMFILES",
        "PROGRAMFILES(X86)", "PROGRAMW6432",
    }:
        del os.environ[key]

from playwright.sync_api import expect, sync_playwright
from e2e_test import STUDENT, TEACHER
import local_test_server as server
from verify_local_reliability import loopback_port, send

SHEET = "/api/teacher/courses/crs_01/scoresheets/grp_01a"
MEMBERS = "/api/teacher/courses/crs_01/members"
SEED = HERE / "fixture.sql"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def projected(items):
    # Keep only the four fields needed to reproduce the comparison. All 103 identities are synthetic.
    rows = [[r["studentId"], r["name"], r["sno"], r["score"]] for r in items]
    assert all(row[0].startswith("r31_") and row[2].startswith("209931") for row in rows)
    return rows


def batch(body):
    assert body["scoresheetId"] == "sh_01a" and body["groupId"] == "grp_01a" and body["courseId"] == "crs_01"
    assert body["status"] == "DRAFT" and body["total"] == body["classTotal"]
    return dict(version=body["version"], page=body["page"], size=body["pageSize"], total=body["total"],
                rows=projected(body["scores"]))


def capture(browser, base, folder, width):
    port = loopback_port(base)

    def login(account):
        status, body, _ = send(port, "POST", "/api/auth/login",
                               body=dict(loginName=account[0], password=account[1]))
        assert status == 200
        return body["token"]

    peer = login(TEACHER)
    events = []

    def request(method, url, payload=None):
        status, body, _ = send(port, method, url, peer, payload)
        assert status == 200
        return body

    def read():
        # Independent login, different page boundaries from the editor's 100-row GETs.
        return [batch(request("GET", f"{SHEET}?page={i}&pageSize=50")) for i in range(1, 4)]

    def save(version, changes):
        scores = [dict(studentId=f"r31_{n:03d}", score=s) for n, s in changes]
        result = request("PUT", SHEET, dict(version=version, scores=scores))
        events.append(["peer", version, result["version"], result["savedDraftCount"], scores])

    def replace(old, new):
        roster = request("GET", MEMBERS)
        member = next(m for m in roster["members"] if m["studentId"] == old)
        assert member["groupId"] == "grp_01a" and not member["hasDraftScore"]
        result = request("DELETE", f"{MEMBERS}/{old}?expectedRosterVersion={member['rosterVersion']}")
        events.append(["leave", result["studentId"], result["removed"], result["memberTotalAfter"]])
        result = request("POST", MEMBERS, dict(studentId=new, expectedCourseVersion=roster["courseVersion"]))
        events.append(["join", result["studentId"], result["name"], result["sno"], result["groupId"]])

    page = browser.new_page(viewport={"width": width, "height": 920})
    page.set_default_timeout(20000)
    errors = []
    page.on("pageerror", lambda _: errors.append("page"))
    page.goto(base + "/#/login")
    page.fill("#loginName", TEACHER[0])
    page.fill("#password", TEACHER[1])
    page.click("#login-btn")
    expect(page.locator(".rail")).to_be_visible()
    with page.expect_response(lambda r: SHEET + "?" in r.url) as initial:
        page.goto(base + "/#/teacher/courses/crs_01?group=grp_01a")
    expect(page.locator("input[data-student]")).to_have_count(50)
    data = dict(width=width, initial=batch(initial.value.json()), events=events)
    fields = [page.locator(f'input[data-student="{i}"]') for i in ("r31_001", "r31_050")]

    def drafts():
        return [field.input_value() for field in fields]

    fields[0].fill("79.5")
    fields[1].fill("88.5")
    save(6, [(1, 63)])
    with page.expect_response(lambda r: r.url.endswith(SHEET) and r.request.method == "PUT") as rejected:
        page.click("#ws-save")
    response = rejected.value
    assert response.status == 409
    body = response.json()
    expect(page.locator("#refresh-scores")).to_be_visible()
    data["stale"] = dict(request=response.request.post_data_json, status=response.status,
                         error=body["error"], version=body["currentVersion"], rejected=body["rejectedWrite"],
                         rows=projected(body["latestValues"]), drafts=drafts())
    data["atConflict"] = read()
    forbidden = []
    for account in (STUDENT, ("teacher02", TEACHER[1])):
        status, denied, _ = send(port, "PUT", SHEET, login(account), response.request.post_data_json)
        forbidden.append([status, any(k in denied for k in ("latestValues", "yourValues", "scores", "sno", "name"))])
    data["forbidden"] = forbidden

    traffic = []

    def record(req):
        path = urlsplit(req.url).path
        if path.startswith((SHEET, MEMBERS)):
            if req.method == "GET" and req.headers.get("x-folio-background") == "1":
                traffic.append("background " + path)
            else:
                traffic.append(req.method)

    page.on("request", record)
    panel = page.locator("#class-snapshot")
    rows = panel.locator("tbody tr")
    refresh = page.locator("#refresh-scores")
    status = page.locator("#refresh-status")
    mode = "mixed"
    batches = {}

    def intercept(route):
        query = parse_qs(urlsplit(route.request.url).query)
        number = int(query["page"][0])
        assert route.request.method == "GET" and query["pageSize"] == ["100"]
        if mode == "mixed" and number == 2:
            save(7, [(50, None), (51, 73.5), (52, None), (100, 66.7), (101, 87.5)])
        source = route.fetch()
        assert source.status == 200
        obj = source.json()
        events.append(["read", mode, number, obj["version"], len(obj["scores"])])
        if mode in ("base", "changed"):
            batches.setdefault(mode, []).append(batch(obj))
        # Only negative checks modify a response. The two complete captures use the real body.
        if number == 1:
            intercept.first = obj
        if number == 2 and mode in ("name", "score", "duplicate", "repeat"):
            if mode == "name":
                obj["scores"][0]["name"] = "错名"
            elif mode == "score":
                obj["scores"][0]["score"] = 27
            elif mode == "duplicate":
                obj["scores"][0] = intercept.first["scores"][0]
            else:
                obj = intercept.first
            route.fulfill(response=source, json=obj)
        else:
            route.fulfill(response=source)

    page.route("**" + SHEET + "?*", intercept)
    refresh.press("Enter")
    expect(status).to_contain_text("未能读取同一版本")
    expect(panel).to_be_hidden()
    data["mixed"] = dict(status=status.inner_text(), visible=panel.is_visible(), drafts=drafts())

    def observe():
        # Read visible text from the rendered cells, not the page's score model.
        return rows.evaluate_all("""rs => rs.map(r => {
            const [identity,before,after] = r.cells;
            const [name,sno] = identity.innerText.trim().split(/\\s+/);
            return [r.dataset.studentId, name, sno, before.innerText, after.innerText];
        })""")

    def section():
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert panel.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
        return dict(label=page.locator("#snapshot-page").inner_text(), drafts=drafts(), rows=observe(),
                    prev=page.locator("#snapshot-prev").get_attribute("aria-disabled"),
                    next=page.locator("#snapshot-next").get_attribute("aria-disabled"))

    def preview(version):
        refresh.press("Enter")
        expect(page.locator("#class-version")).to_contain_text(f"v{version}")
        expect(page.locator("#class-version")).to_be_focused()
        assert not panel.locator("input, select, textarea, [contenteditable=true]").count()
        records = []
        for i in range(1, 4):
            if i > 1:
                page.locator("#snapshot-next").press("Enter")
            expect(page.locator("#snapshot-page")).to_contain_text(f"第 {i} / 3 页")
            records.append(section())
        end = folder / f"{mode}-last.png"
        panel.screenshot(path=end)
        page.locator("#snapshot-prev").press("Enter")
        assert section() == records[1]
        page.locator("#snapshot-changes").press("Enter")
        expect(page.locator("#snapshot-changes")).to_have_attribute("aria-pressed", "true")
        changed = section()
        shot = folder / f"{mode}-changes.png"
        panel.screenshot(path=shot)
        return dict(batches=batches[mode], api=read(), pages=records, changes=changed,
                    title=page.locator("#class-version").inner_text(), headers=panel.locator("th").all_inner_texts(),
                    shots=[digest(end), digest(shot)])

    mode = "base"
    data[mode] = preview(8)
    replace("r31_050", "r31_102")
    replace("r31_052", "r31_103")
    save(12, [(102, 91.5), (103, 0)])
    mode = "changed"
    data[mode] = preview(13)
    faults = {}
    for mode in ("name", "score", "duplicate", "repeat"):
        with page.expect_response(lambda r: SHEET + "?page=2&" in r.url):
            refresh.press("Enter")
        expect(status).to_contain_text("未能读取同一版本")
        assert section() == data["changed"]["changes"]
        faults[mode] = dict(status=status.inner_text(), preserved=section())
    data["faults"] = faults
    # The normal post-save page has 50 entries. It must bypass the 100-row preview checks.
    page.unroute("**" + SHEET + "?*", intercept)
    keep = page.locator("#keep-mine")
    expect(keep).to_have_text("只暂存其他 1 项")
    keep.click()
    dialog = page.locator(".decision-dialog")
    expect(dialog).to_be_visible()
    warning = dialog.locator("#decision-message").inner_text()
    dialog.locator("[value=cancel]").click()
    expect(dialog).to_be_hidden()
    data["cancel"] = dict(warning=warning, drafts=drafts(), api=read(), traffic=traffic.copy())
    keep.click()
    with page.expect_response(lambda r: r.url.endswith(SHEET) and r.request.method == "PUT") as confirmed:
        dialog.locator("[value=accept]").click()
    expect(page.locator("#draft-indicator")).to_have_text("已暂存")
    accepted = confirmed.value
    data["confirmed"] = dict(request=accepted.request.post_data_json, status=accepted.status,
                             version=accepted.json()["version"], count=accepted.json()["savedDraftCount"],
                             traffic=traffic.copy(), api=read(), pageErrors=len(errors))
    page.close()
    return data


def main(jar, expected, output, width):
    assert width in (320, 1280) and digest(jar) == expected and not output.exists()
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
    assert digest(jar) == expected
    data.update(jar=expected, fixture=digest(server.FIXTURE), seed=digest(SEED), script=digest(Path(__file__)))
    with (output / "observed.json").open("x", encoding="utf8") as fp:
        json.dump(data, fp, ensure_ascii=False, separators=(",", ":"))


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 5:
        raise SystemExit("Use python -B -X utf8 collect.py JAR SHA256 NEW_OUTPUT_DIR WIDTH")
    try:
        main(Path(sys.argv[1]).resolve(), sys.argv[2].lower(), Path(sys.argv[3]).resolve(), int(sys.argv[4]))
    except Exception as error:
        frames = [f"{f.name}@{f.lineno}" for f in traceback.extract_tb(error.__traceback__)
                  if Path(f.filename).parent.resolve() == HERE]
        raise SystemExit(f"{type(error).__name__}: {' / '.join(frames)}") from None
    print("Capture complete", sys.argv[4])
