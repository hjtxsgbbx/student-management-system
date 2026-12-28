"""Real classroom workflow. All state is disposable. Uses seed accounts only."""

from pathlib import Path
import os
import argparse
import time
import hashlib
import json
from datetime import datetime
from local_test_server import (
    test_server,
    fixture_args,
    server_env,
    assert_runtime_fixture_free,
)
from playwright.sync_api import sync_playwright, expect

expect.set_options(timeout=20000)
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--output", required=True, type=Path)
parser.add_argument("--jar", required=True, type=Path)
args = parser.parse_args()
proof = args.output.resolve()
jar = args.jar.resolve()
assert_runtime_fixture_free(jar)
out = proof / "classroom"
out.mkdir(parents=True)
meta = {
    "script": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    "jar": hashlib.sha256(jar.read_bytes()).hexdigest(),
    "type": "isolated H2 · core teaching · browser automation",
    "events": [],
}


def note(s, **kw):
    event = dict(
        at=datetime.now().astimezone().isoformat(timespec="seconds"), name=s, **kw
    )
    print(event, flush=True)
    meta["events"].append(event)
    (out / "flow.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf8"
    )


def snap(page, step):
    page.screenshot(path=out / (step + ".png"), animations="disabled")


def page_for(b, w, h):
    ctx = b.new_context(
        locale="zh-CN",
        viewport={"width": w, "height": h},
        reduced_motion="no-preference",
        has_touch=True,
        is_mobile=True,
    )
    p = ctx.new_page()
    p.set_default_timeout(15000)
    p.on("pageerror", lambda e: errors.append(str(e)))
    return p


def login(p, user):
    p.goto(base + "/#/login")
    p.fill("#loginName", user)
    p.fill("#password", "123456")
    started = time.monotonic()
    with p.expect_response(
        lambda r: r.url.endswith("/api/me"), timeout=24000
    ) as session:
        p.click("#login-btn")
    assert session.value.status == 200
    note("读取已登录身份", elapsed_ms=round((time.monotonic() - started) * 1000))


def field(p, i):
    return p.locator('.score-input[data-student="stu_020' + str(i) + '"]')


def save(p, status):
    with p.expect_response(
        lambda r: r.request.method == "PUT" and r.url.endswith("/scoresheets/grp_01b")
    ) as result:
        p.click("#ws-save")
    assert result.value.status == status
    body = result.value.request.post_data_json
    assert (
        len(body["scores"]) == 4 and len({r["studentId"] for r in body["scores"]}) == 4
    )
    if status == 200:
        expect(p.locator("#draft-indicator")).to_have_text("已暂存")
    return body["version"]


def studentView(p, hidden):
    row = p.locator(".student-courses tbody tr").filter(has_text="JAVA2026A")
    expect(row).to_have_count(1)
    expect(row.locator(".chip")).to_have_text("未公布" if hidden else "未通过")
    expect(row.locator(".result-number")).to_have_text("—" if hidden else "0.0")
    expect(p.locator(".rail")).to_be_hidden()
    assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
    return row


errors = []
with (
    test_server(
        *fixture_args(),
        "--app.core-teaching=true",
        env=server_env(os.environ, True),
        jar=jar,
    ) as base,
    sync_playwright() as pw,
):
    b = pw.chromium.launch(channel="msedge")
    meta["edge"] = b.version
    try:
        a = page_for(b, 320, 568)
        login(a, "teacher01")
        expect(a).to_have_url(base + "/#/teacher/dashboard")
        expect(a.get_by_text("查看各班录入进度", exact=True)).to_be_visible()
        snap(a, "01-start")
        peer = a.context.new_page()
        peer.set_default_timeout(15000)
        peer.on("pageerror", lambda e: errors.append(str(e)))
        sheet = base + "/#/teacher/courses/crs_01?group=grp_01b"
        for p in [a, peer]:
            p.goto(sheet)
            expect(field(p, 2)).to_have_value("75.5")
        note("登录及同版本课表", viewports=[320, 568])
        a.click("#ws-confirm")
        with a.expect_response(
            lambda r: "/confirm?version=" in r.url and r.request.method == "POST"
        ) as result:
            a.click("#publish-now")
        assert (
            result.value.status == 409
            and result.value.json()["error"] == "INCOMPLETE_SHEET"
        )
        expect(a.locator("#ws-msg")).to_contain_text("孙悦")
        snap(a, "02-incomplete")
        note(
            "漏分阻止公布",
            http=409,
            missing=result.value.json()["notRecorded"][0]["studentId"],
        )
        for i, left, right in [(1, "72", "0"), (2, "89", "83")]:
            field(a, i).fill(left)
            field(peer, i).fill(right)
        version = save(peer, 200)
        assert save(a, 409) == version
        choices = a.locator("[data-use-server]")
        expect(choices).to_have_count(2)
        expect(field(a, 1)).to_have_value("72")
        choices.first.check()
        snap(a, "03-conflict")
        a.click("#keep-mine")
        question = a.locator(".decision-dialog")
        expect(question).to_contain_text("保留 0")
        question.locator("[value=cancel]").click()
        expect(field(a, 1)).to_have_value("72")
        a.click("#keep-mine")
        with a.expect_response(lambda r: r.request.method == "PUT") as result:
            question.locator("[value=accept]").click()
        assert result.value.ok
        body = result.value.request.post_data_json
        assert (
            len(body["scores"]) == 4
            and body["editedStudentIds"] == ["stu_0202"]
            and body["version"] == version + 1
        )
        expect(a.locator("#draft-indicator")).to_have_text("已暂存")
        peer.reload()
        for i, value in enumerate(["0", "89", "88", "45"], 1):
            expect(field(peer, i)).to_have_value(value)
        note(
            "第二个窗口重新读取整班草稿",
            scores=[0, 89, 88, 45],
            version=version + 2,
            editedStudentIds=body["editedStudentIds"],
        )
        snap(peer, "04-merged")
        peer.close()
        s = page_for(b, 390, 844)
        loads = []
        s.on(
            "request",
            lambda r: (
                loads.append(r.url[len(base) :])
                if r.url.startswith(base + "/api/student/")
                else None
            ),
        )
        login(s, "s2026010201")
        studentView(s, True)
        assert loads == ["/api/student/courses?includeProfile=true"], loads
        snap(s, "05-student-hidden")
        note("学生仅请求一次课程和个人资料，草稿隐藏", requests=list(loads))
        a.click("#ws-confirm")
        with a.expect_response(
            lambda r: "/confirm?version=" in r.url and r.request.method == "POST"
        ) as sent:
            a.click("#publish-now")
        assert sent.value.ok and sent.value.json()["locked"]
        expect(a.locator(".published-notice")).to_contain_text("永久只读")
        expect(a.locator(".published-actions a")).to_have_count(0)
        snap(a, "06-locked")
        expect(
            s.locator(".student-courses tbody tr")
            .filter(has_text="JAVA2026A")
            .locator(".result-number")
        ).to_have_text("0.0", timeout=35000)
        studentView(s, False)
        assert loads == ["/api/student/courses?includeProfile=true"] * 2, loads
        note("教师确认，学生页面自动更新", result=0, requests=list(loads))
        snap(s, "07-live-update")
        s.reload()
        studentView(s, False)
        snap(s, "08-student-published")
        assert loads == ["/api/student/courses?includeProfile=true"] * 3, loads
        note("教师确认，学生刷新见零分及未通过", result=0, requests=list(loads))
        assert not errors, errors
        note("完成", pageErrors=errors)
    except Exception:
        for i, ctx in enumerate(b.contexts):
            for j, p in enumerate(ctx.pages):
                if not p.is_closed():
                    snap(p, "failure-%d-%d" % (i, j))
        raise
    finally:
        b.close()
