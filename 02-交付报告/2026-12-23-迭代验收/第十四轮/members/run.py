"""Run from backend. Supply the frozen JAR and a fresh output directory."""
import hashlib
import json
import os
import shutil
import sys
import tempfile
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path

sys.modules["_wmi"] = None
from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path("tools").resolve()))
from enterprise_ui_test import TEACHER, login
from local_test_server import FIXTURE, assert_runtime_fixture_free, fixture_args, server_env, test_server

JAR_HASH = "a2ff98822ab8c098831930274f74ec625b15f443c621381c5d2f651f9052d7cd"
FIXTURE_HASH = "077c9cbbb50b955ff35a53e11c7984a8236797f29d756623b3992cb2a6d09880"
SEED = """INSERT INTO student (student_id,sno,name,class_id,login_name,created_at)
VALUES ('stu_occupy','2026019901','占位学生','cls_01','s2026010107',CURRENT_TIMESTAMP);
"""


def digest(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def exercise(page, base, output):
    def api(method, path, data=None):
        res = page.request.fetch(base + "/api/" + path, method=method,
                                 headers=page.evaluate("Store.headers()"), data=data)
        if res.status != 200:
            raise ValueError((path, res.status))
        return res.json()

    def current():
        found = []
        for cid in ("cls_01", "cls_02"):
            data = api("GET", "classes/" + cid + "/students?page=1&pageSize=20")
            found.extend(cid for s in data["items"] if s["studentId"] == "stu_0101")
        return found

    def capture(filename):
        # A new document forces a fresh course request after the transfer.
        page.goto(base + "/#/teacher/dashboard")
        expect(page.locator('[data-tab="members"]')).to_have_count(0)
        with page.expect_response(lambda r: r.url.endswith("/api/teacher/courses/crs_01/members")) as event:
            page.goto(base + "/#/teacher/courses/crs_01?group=grp_01a")
        response = event.value
        roster = response.json()
        page.locator('[data-tab="members"]').click()
        expect(page.locator("#member-search")).to_have_value("")
        root = page.locator("#member-list")
        expect(root.locator(".member-table:visible")).to_have_count(2)
        expect(root.locator("tbody tr:visible")).to_have_count(8)
        panels = root.locator(".panel:visible")
        expect(panels).to_have_count(2)
        groups = []
        for panel in panels.all():
            heading = panel.locator(".panel-head h3:visible")
            rows = []
            for tr in panel.locator("tbody tr:visible").all():
                cells = tr.locator("td")
                for index in range(3):
                    expect(cells.nth(index)).to_be_visible()
                sno, name, basis = cells.all_inner_texts()[:3]
                rows.append(dict(sno=sno, name=name, basis=basis))
            groups.append(dict(heading=heading.inner_text(), rows=rows))
        root.screenshot(path=output / filename, animations="disabled")
        return dict(status=response.status, currentClassIds=current(), ui=groups,
                    api=[{k: row[k] for k in ("sno", "name", "groupId", "joinedClassName")}
                         for row in roster["members"]])

    page.goto(base + "/#/login")
    login(page, TEACHER)
    print("S13 before", flush=True)
    before = capture("before.png")
    moved = api("PATCH", "students/stu_0101/class",
                {"classId": "cls_02", "expectedClassId": "cls_01"})
    print("S13 after", flush=True)
    page.reload()
    expect(page.locator(".rail")).to_be_visible()
    after = capture("after.png")
    print("S08", flush=True)
    page.goto(base + "/#/teacher/classes")
    page.click('[data-class="cls_01"]')
    page.click("#add-student")
    page.fill("#stu-sno", "2026010107")
    page.fill("#stu-name", "后缀测试")

    def submit(selector, status):
        with page.expect_response(lambda r: r.url.endswith("/api/student-accounts")
                                  and r.request.method == "POST") as event:
            page.click(selector)
        response = event.value
        if response.status != status:
            raise ValueError((selector, response.status))
        return response.status, response.json()

    dry, preview = submit("#stu-preview", 200)
    box = page.locator("#stu-result")
    expect(box.locator("b.mono")).to_have_text("s2026010107-2")
    displayed = box.locator("b.mono").inner_text()
    status, created = submit("#stu-create", 201)
    account = created["account"]
    expect(box.locator(".notice.ok b.mono")).to_have_count(2)
    final = box.locator(".notice.ok b.mono").first
    expect(final).to_have_text("s2026010107-2")
    box.screenshot(path=output / "suffix.png", mask=[box.locator(".notice.ok b.mono").last],
                   mask_color="#283549", animations="disabled")
    return {
        "S13": dict(course="crs_01", before=before, transfer=moved, after=after),
        "S08": dict(seed=SEED.strip(), previewStatus=dry, preview=preview["preview"]["loginName"],
                    previewUI=displayed, status=status, sno=created["sno"], name=created["name"],
                    account={k: account[k] for k in ("baseName", "baseNameTaken", "loginName")},
                    finalUI=final.inner_text()),
    }


def run(jar, output):
    if digest(jar) != JAR_HASH or digest(FIXTURE) != FIXTURE_HASH:
        raise ValueError("Expected the round 14 release JAR and its teaching fixture")
    assert_runtime_fixture_free(jar)
    output.mkdir(parents=True, exist_ok=False)
    facts = dict(start=timestamp(), jar=JAR_HASH, fixture=FIXTURE_HASH, playwright=version("playwright"))
    with tempfile.TemporaryDirectory(dir=output) as work:
        local = Path(shutil.copyfile(jar, Path(work) / "release.jar"))
        if digest(local) != JAR_HASH:
            raise ValueError("JAR copy mismatch")
        seed = Path(work) / "occupant.sql"
        seed.write_text(SEED, encoding="utf8")
        args = [v + "," + seed.as_uri() if v.startswith("--spring.sql.init.data-locations=") else v
                for v in fixture_args()]
        with test_server(*args, env=server_env(os.environ, True), jar=local) as base, sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", headless=True)
            try:
                facts["edge"] = browser.version
                page = browser.new_page(viewport={"width": 1440, "height": 1500}, reduced_motion="reduce")
                errors = []
                page.on("pageerror", lambda _: errors.append("pageerror"))
                facts.update(exercise(page, base, output))
                if errors:
                    raise ValueError("Unexpected page errors")
            finally:
                browser.close()
    if digest(jar) != JAR_HASH or digest(FIXTURE) != FIXTURE_HASH:
        raise ValueError("Source changed during run")
    facts["end"] = timestamp()
    facts["screenshots"] = {p.name: digest(p) for p in sorted(output.glob("*.png"))}
    (output / "results.json").write_text(json.dumps(facts, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    from verify import verify
    verify(output)


if __name__ == "__main__":
    run(Path(sys.argv[1]).resolve(strict=True), Path(sys.argv[2]).resolve())
