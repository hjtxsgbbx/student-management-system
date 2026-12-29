"""Run real role-to-role grade flows on a fresh loopback instance (H2 or disposable MySQL).

From backend after packaging, run python -X utf8 tools/results_ui_test.py.
Set SMS_TEST_JAR to test a specific packaged build. Existing application URLs
are deliberately ignored. Each test owns its disposable JVM.
"""
import csv
import os
import re
from contextlib import contextmanager

import pytest
from playwright.sync_api import expect, sync_playwright

from e2e_test import hold_request, submit_login
from local_test_server import JAR, assert_runtime_fixture_free
from campus_test_server import campus_engine, campus_server  # noqa: F401


@pytest.fixture()
def base_url(campus_engine):
    assert_runtime_fixture_free(JAR)
    with campus_server(campus_engine) as base:
        yield base


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as playwright:
        instance = playwright.chromium.launch(channel=os.environ.get("SMS_BROWSER_CHANNEL", "msedge"))
        try:
            yield instance
        finally:
            instance.close()


@contextmanager
def signed_in(browser, base_url, login):
    context = browser.new_context(viewport={"width": 1440, "height": 960})
    try:
        page = context.new_page()
        page.set_default_timeout(10_000)
        page.goto(base_url + "/#/login")
        page.fill("#loginName", login)
        page.fill("#password", "123456")
        submit_login(page, lambda: page.click("#login-btn"))
        expect(page.locator(".rail")).to_be_visible()
        yield page
    finally:
        context.close()


def visit(page, base, tab):
    page.goto(base + "/#/campus/" + tab)
    area = tab.split("?", 1)[0]
    expect(page.locator(f'[data-area="{area}"] .rs-panel').first).to_be_visible()


def post(page, base, path, **body):
    result = page.request.post(base + "/api/" + path, data=body, headers=page.evaluate("Store.headers()"))
    assert result.ok, (path, result.status, result.text())
    return result.json()


def assert_responsive(page):
    original = page.viewport_size
    try:
        for width in (390, 320):
            page.set_viewport_size({"width": width, "height": 812})
            assert page.locator("#campus-view, .rs-panel").evaluate_all(
                "nodes => nodes.every(e => e.scrollWidth <= e.clientWidth + 1)"
            ), f"Result panel overflow at {width}px in {page.url}"
    finally:
        page.set_viewport_size(original)


def record(page, code, sno=None):
    match = page.locator(".rs-record").filter(has_text=code)
    if sno:
        match = match.filter(has_text=sno)
    expect(match).to_have_count(1)
    match.locator("summary").click()
    return match


def export_single_course(student):
    with student.expect_download() as event:
        student.locator("[data-export]").click()
    with event.value.path().open(encoding="utf-8-sig", newline="") as file:
        data = list(csv.DictReader(file))
    assert len(data) == 1
    return data[0]


def test_approval_review_keeps_credit_comparison_visible(browser, base_url, tmp_path):
    """Open a known pending correction and read both outcomes. Stop before a decision."""
    import json
    from time import monotonic
    from phone_readability import GROW
    from mobile_trial import at_rest

    with signed_in(browser, base_url, "teacher01") as teacher:
        post(teacher, base_url, "results/changes", sheetId="sh_03a", studentId="stu_0101",
             version=5, kind="CORRECTION", score=82.5, reason="补入实训记录")
    with signed_in(browser, base_url, "admin01") as admin:
        admin.set_viewport_size(dict(width=390, height=844))
        visit(admin, base_url, "reviews")
        case = admin.locator(".rs-record").filter(has_text="DB-201").filter(has_text="2026010101")
        summary = case.locator("summary")
        expect(summary).to_contain_text("待审批")
        summary.scroll_into_view_if_needed()
        at_rest(admin)
        reads, errors = [], []
        admin.on("request", lambda r: reads.append(r.method) if "/api/results/" in r.url else None)
        admin.on("pageerror", lambda error: errors.append(str(error)))
        admin.evaluate("""()=>{
            window.impactSamples=[];
            const observer=new MutationObserver(()=>{
                const cell=document.querySelector('.rs-record[open] [data-after]');
                if (!cell) return;
                observer.disconnect();
                const start=performance.now();
                const frame=now=>{
                    const alpha=el=>Number(getComputedStyle(el).opacity);
                    window.impactSamples.push([Math.round(now-start),alpha(cell),alpha(cell.querySelector('strong'))]);
                    if (now-start<460) requestAnimationFrame(frame);
                };
                requestAnimationFrame(frame);
            });
            observer.observe(document.querySelector('.rs-list'),{subtree:true,childList:true});
        }""")
        start = monotonic()
        summary.click()
        before, after = case.locator("[data-before]"), case.locator("[data-after]")
        expect(before).to_contain_text("0.0 学分")
        expect(after).to_contain_text("3.0 学分")
        expect(after).to_contain_text("3.25")
        expect(case.locator("[value=approve]")).to_be_enabled()
        admin.wait_for_function("window.impactSamples.at(-1)?.[0] >= 460")
        at_rest(admin)
        bounds = """el=>{
            const top=document.querySelector('.scholar-head').getBoundingClientRect().bottom;
            const rail=document.querySelector('.rail').getBoundingClientRect().top;
            const box=selector=>{
                const node=el.querySelector(selector), r=node.getBoundingClientRect();
                const hit=(x,y)=>node.contains(document.elementFromPoint(x,y));
                return {top:r.top,bottom:r.bottom,width:r.width,height:r.height,
                  clear:r.top>=top && r.bottom<=rail && hit(r.x+r.width/2,r.y+3) && hit(r.x+r.width/2,r.bottom-3)};
            };
            return {top,rail,before:box('[data-before]'),after:box('[data-after]'),
                    panel:box('.rs-effects'),comment:box('[name=decision]'),approve:box('[value=approve]'),
                    reject:box('[value=reject]'),back:box('[data-back]')};
        }"""
        opening = case.evaluate(bounds)
        admin.screenshot(path=tmp_path / "open.png")
        moves = 0
        if not opening["before"]["clear"] or not opening["after"]["clear"]:
            case.locator(".rs-effects").evaluate("el=>el.scrollIntoView({block:'center',behavior:'instant'})")
            moves += 1
            at_rest(admin)
        finish = case.evaluate(bounds)
        elapsed = round(1000 * (monotonic() - start))
        samples = admin.evaluate("window.impactSamples")
        result = dict(width=390, height=844, start=opening, finish=finish, samples=samples,
                      clicks=1, scrolls=moves, elapsedMs=elapsed, pageErrors=errors,
                      minOpacity=min(a*b for _, a, b in samples), requests=list(reads),
                      completed=finish["before"]["clear"] and finish["after"]["clear"])
        admin.screenshot(path=tmp_path / "review.png")
        sizes = []
        for w,h in [(320,568), (568,320), (390,844)]:
            admin.set_viewport_size(dict(width=w, height=h))
            if w == 390:
                admin.evaluate(GROW, 1.5)
            case.locator(".rs-effects").evaluate("el=>el.scrollIntoView({block:'center',behavior:'instant'})")
            at_rest(admin)
            admin.screenshot(path=tmp_path / f"read-{w}.png")
            overflow = case.evaluate("""el=>[el, ...el.querySelectorAll(
                '.rs-effects,.rs-effects *, .rs-impact,.rs-impact-title,[data-action=decide],.edu-toolbar,button'
            )].filter(n=>n.clientWidth && n.scrollWidth>n.clientWidth+1).map(n=>n.className||n.tagName)""")
            sizes.append(dict(width=w, height=h, overflow=overflow, bounds=case.evaluate(bounds)))
        result["sizes"] = sizes
        (tmp_path / "review.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf8")
        assert not errors and reads == ["GET"]
        assert result["completed"] and not moves, result
        assert result["minOpacity"] >= .99, samples
        assert not any(size["overflow"] for size in sizes), sizes
        assert all(opening[key]["height"] >= 44 for key in ("back", "approve", "reject"))


def _inspect_approval_history(admin, pending, tmp_path):
    import json
    from mobile_trial import at_rest
    from phone_readability import GROW

    toggle = pending.locator(".rs-replies")
    thread = pending.locator(".rs-thread")
    expect(toggle).to_have_accessible_name(re.compile("复核往来.*2 条.*均已答复"))
    expect(toggle).to_have_attribute("aria-expanded", "false")
    expect(thread).to_be_hidden()
    assert toggle.get_attribute("aria-controls") == thread.get_attribute("id")
    at_rest(admin)
    opening = pending.evaluate("""el=>{
        const rail=document.querySelector('.rail').getBoundingClientRect().top;
        const top=document.querySelector('.scholar-head').getBoundingClientRect().bottom;
        const active=selector=>{
            const node=el.querySelector(selector), r=node.getBoundingClientRect();
            return {top:r.top,bottom:r.bottom,width:r.width,height:r.height,
               hit:node.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2))};
        };
        return {rail, top, toggle:active('.rs-replies'), back:active('[data-back]'),
             decision:active('[name=decision]'), approve:active('[value=approve]'),
             reject:active('[value=reject]'), after:active('[data-after]')};
    }""")
    admin.screenshot(path=tmp_path / "overview.png")
    requests = []

    def observe(request):
        if "/api/results/" in request.url:
            requests.append(request.method)

    admin.on("request", observe)
    try:
        toggle.press("Enter")
        expect(toggle).to_have_attribute("aria-expanded", "true")
        expect(toggle).to_be_focused()
        expect(thread.locator(".rs-answer")).to_have_count(2)
        expect(thread).to_contain_text("请复核实训成绩")
        expect(thread).to_contain_text("已核对实训，申请更正")
        expect(thread).to_contain_text("更正审批完成了吗")
        expect(thread).to_contain_text("已提交，正在审批")
        at_rest(admin)
        admin.screenshot(path=tmp_path / "thread.png")
        admin.set_viewport_size({"width": 320, "height": 568})
        admin.evaluate("""()=>window.originalTextStyles=new Map(
            Array.from(document.querySelectorAll('main *, .scholar-head *, .rail *'),
                el=>[el,[el.style.fontSize,el.style.getPropertyPriority('font-size')]]))""")
        admin.evaluate(GROW, 1.5)
        expect(toggle).to_be_focused()
        at_rest(admin)
        admin.screenshot(path=tmp_path / "enlarged.png")
        overflow = pending.evaluate("""el=>[el, ...el.querySelectorAll('.rs-thread, .rs-exchange, .rs-answer, .rs-replies, .rs-exchange p')].filter(n=>n.scrollWidth>n.clientWidth+1).map(n=>n.className)""")
        toggle.press("Space")
        expect(thread).to_be_hidden()
        expect(toggle).to_be_focused()
        expect(pending.locator("[name=decision]")).to_have_value("依据完整")
        expect(pending.locator("[value=approve]")).to_be_enabled()
        pending.locator("[data-action=decide] .edu-toolbar").evaluate(
            "el=>el.scrollIntoView({block:'center',behavior:'instant'})")
        at_rest(admin)
        actions = pending.locator("[value=approve],[value=reject]").evaluate_all("""buttons=>buttons.map(el=>{
            const r=el.getBoundingClientRect(), x=r.x+r.width/2;
            return {action:el.value, height:r.height,width:r.width,bottom:r.bottom,top:r.top,
                rail:document.querySelector('.rail').getBoundingClientRect().top,
                header:document.querySelector('.scholar-head').getBoundingClientRect().bottom,
                clear:[r.y+4, r.bottom-4].every(y=>el.contains(document.elementFromPoint(x,y)))};
        })""")
        admin.screenshot(path=tmp_path / "actions.png")
        admin.evaluate("""()=>{
            for (const [el,[value,priority]] of window.originalTextStyles) {
                if (value) el.style.setProperty('font-size',value,priority);
                else el.style.removeProperty('font-size');
            }
            delete window.originalTextStyles;
        }""")
        admin.set_viewport_size({"width": 390, "height": 820})
        at_rest(admin)
    finally:
        admin.remove_listener("request", observe)
    data = dict(opening=opening, actions=actions, requests=requests, overflow=overflow,
                replies=thread.locator(".rs-answer").count(), decision=pending.locator("[name=decision]").input_value())
    (tmp_path / "thread.json").write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf8")
    assert requests == [] and overflow == [], data
    assert [a["action"] for a in actions] == ["approve", "reject"], actions
    for a in actions:
        assert a["clear"] and a["header"] <= a["top"] < a["bottom"] <= a["rail"]
        assert min(a["height"], a["width"]) >= 44
    for name in ("back", "toggle", "after", "decision", "approve", "reject"):
        box = opening[name]
        assert opening["top"] <= box["top"] and box["bottom"] <= opening["rail"] and box["hit"], (name, data)
        assert min(box["width"], box["height"]) >= 44, name


def test_review_reply_correction_and_versioned_transcript(browser, base_url, tmp_path):
    with signed_in(browser, base_url, "s2026010101") as student, \
            signed_in(browser, base_url, "teacher01") as teacher, \
            signed_in(browser, base_url, "admin01") as admin:
        visit(student, base_url, "reviews")
        second = record(student, "PY-301")
        second.locator("[name=question]").fill("另一门课程的复核草稿")
        first = record(student, "DB-201")
        expect(first.locator(".rs-value")).to_have_text("42.0")
        first.locator("[name=question]").fill("请复核实训成绩")
        first.get_by_role("button", name="提交复核").click()
        expect(first.locator("summary")).to_contain_text("待答复")
        expect(first.locator("[name=question]")).to_have_count(0)
        progress = student.get_by_label("筛选处理进度")
        progress.select_option("case")
        expect(first).to_be_visible()
        expect(second).not_to_be_visible()
        progress.select_option("all")
        expect(second.locator("[name=question]")).to_have_value("另一门课程的复核草稿")
        second.locator("summary").click()
        second.locator("[name=question]").fill("")

        visit(teacher, base_url, "reviews")
        case = record(teacher, "DB-201", "2026010101")
        expect(case).to_contain_text("请复核实训成绩")
        case.locator("[name=score]").fill("82.5")
        case.locator("[name=reason]").fill("补入实训记录")
        case.locator("[name=reply]").fill("已核对实训，申请更正")
        case.get_by_role("button", name="答复学生").click()
        expect(case.locator("summary")).to_contain_text("已答复")
        expect(case.locator("[name=reply]")).to_have_count(0)
        expect(case.locator(".rs-value")).to_have_text("42.0")
        expect(case.locator("[name=score]")).to_have_value("82.5")
        expect(case.locator("[name=reason]")).to_have_value("补入实训记录")
        assert teacher.evaluate("ResultsUI.dirty()")
        case.get_by_role("button", name="提交教务审批").click()
        expect(case.locator("summary")).to_contain_text("待审批")
        assert not teacher.evaluate("ResultsUI.dirty()")

        student.reload()
        answered = record(student, "DB-201")
        expect(answered).to_contain_text("已核对实训，申请更正")
        expect(answered.locator(".rs-value")).to_have_text("42.0")
        expect(answered).not_to_contain_text("82.5")
        student.screenshot(path=tmp_path / "pending.png")
        student.set_viewport_size({"width": 320, "height": 568})
        answered.evaluate("el=>el.scrollIntoView({block:'start',behavior:'instant'})")
        expect(answered.locator(".rs-answer")).to_be_visible()
        expect(answered.locator(".rs-replies")).to_have_count(0)
        assert answered.evaluate("el=>el.scrollWidth<=el.clientWidth+1")
        student.screenshot(path=tmp_path / "student-reply.png")
        student.set_viewport_size({"width": 1440, "height": 960})
        answered.locator("[name=question]").fill("更正审批完成了吗")
        answered.get_by_role("button", name="提交复核").click()
        expect(answered.locator("summary")).to_contain_text("待答复")
        visit(admin, base_url, "reviews?status=todo")
        unanswered = record(admin, "DB-201", "2026010101")
        expect(unanswered.get_by_text("等待教师答复")).to_be_visible()
        expect(unanswered.locator(".rs-replies")).to_have_count(0)
        expect(unanswered.locator(".rs-exchange")).to_have_count(2)
        teacher.reload()
        other = record(teacher, "DB-201", "2026010105")
        other.locator("[name=reason]").fill("保留另一位同学的草稿")
        case = record(teacher, "DB-201", "2026010101")
        case.locator("[name=reply]").fill("已提交，正在审批")
        case.get_by_role("button", name="答复学生").click()
        expect(case.locator("[name=reply]")).to_have_count(0)
        expect(case.locator("summary")).to_contain_text("待审批")
        expect(other.locator("[name=reason]")).to_have_value("保留另一位同学的草稿")
        visit(admin, base_url, "reviews")
        admin.locator("[data-pending]").click()
        expect(admin.locator("[data-pending]")).to_have_attribute("aria-pressed", "true")
        expect(admin.locator(".rs-record:visible")).to_have_count(1)
        admin.route("**/api/results/changes/*/impact", lambda route: route.abort(), times=1)
        pending = record(admin, "DB-201", "2026010101")
        expect(pending).to_contain_text("42.0 调整为 82.5")
        retry = pending.get_by_role("button", name="重试预览")
        expect(retry).to_be_visible()
        expect(pending.get_by_role("button", name="批准并生效")).to_be_disabled()
        retry.click()
        expect(pending.locator(".rs-impact")).to_contain_text("获批后")
        expect(pending.locator(".rs-impact-title")).to_contain_text("班级成绩册")
        assert pending.locator("[value=approve],[value=reject]").evaluate_all(
            "buttons => new Set(buttons.map(b=>getComputedStyle(b).backgroundColor)).size === 2"
        )
        expect(pending.locator("[data-after]")).to_contain_text("3.0 学分")
        expect(pending.locator("[data-after]")).to_contain_text("3.25")
        assert_responsive(admin)
        admin.set_viewport_size({"width": 390, "height": 820})
        pending.locator("[name=decision]").fill("依据完整")
        pending.get_by_role("button", name="返回名单").click()
        expect(pending.locator("summary")).to_be_visible()
        expect(admin.locator(".rs-panel select")).to_have_value("todo")
        expect(pending.locator("summary")).to_be_focused()
        admin.emulate_media(reduced_motion="reduce")
        pending.locator("summary").press("Enter")
        expect(pending.get_by_role("button", name="返回名单")).to_be_focused()
        expect(pending.locator("[name=decision]")).to_have_value("依据完整")
        after = pending.locator("[data-after]")
        expect(after).to_contain_text("3.25")
        _inspect_approval_history(admin, pending, tmp_path)
        after.scroll_into_view_if_needed()
        expect(after).to_be_in_viewport(ratio=1)
        admin.screenshot(path=tmp_path / "impact.png")
        student.evaluate("window.dispatchEvent(new Event('pagehide'))")
        pending.get_by_role("button", name="批准并生效").click()
        expect(pending.locator(".rs-value")).to_have_text("82.5")
        expect(admin.locator(".rs-panel select")).to_have_value("todo")
        expect(admin.locator(".rs-record:visible")).to_have_count(0)

        visit(student, base_url, "transcript")
        student.locator("[data-term]").select_option("term_autumn")
        report = student.locator(".rs-print")
        expect(report.locator(".score-num").first).to_have_text("82.5")
        expect(report).not_to_contain_text("JAVA2026A")
        student.locator("[data-version]").select_option("1")
        expect(report.locator(".score-num").first).to_have_text("42.0")
        expect(student.locator('[data-changes]')).to_contain_text("82.5 → 42.0")
        expect(report.locator("tr.rs-changed")).to_have_count(1)
        # A delayed approval must not switch a historical print or CSV back to current grades.
        student.locator("[data-version]").blur()
        with student.expect_response(base_url + "/api/results/transcript") as refreshed:
            student.evaluate("window.dispatchEvent(new Event('pageshow'))")
        assert refreshed.value.status == 200
        expect(student.locator("[data-term]")).to_have_value("term_autumn")
        expect(student.locator("[data-version]")).to_have_value("1")
        expect(student.locator('[data-changes]')).to_contain_text('82.5 → 42.0')
        expect(report.locator(".score-num").first).to_have_text("42.0")
        data = export_single_course(student)
        assert data["学号"] == "2026010101" and data["代码"] == "DB-201"
        assert float(data["分数"]) == 42 and data["版本"] == "存档 V1"
        student.screenshot(path=tmp_path / "v1.png")
        student.locator("[data-version]").select_option("2")
        expect(report.locator(".score-num").first).to_have_text("82.5")
        expect(student.locator('[data-changes]')).to_contain_text("42.0 → 82.5")
        student.screenshot(path=tmp_path / "v2.png")
        student.locator('[data-baseline]').select_option("off")
        expect(report.locator("tr.rs-changed")).to_have_count(0)
        student.emulate_media(media="print")
        expect(report).to_be_visible()
        expect(student.locator(".rs-metrics")).to_be_hidden()
        expect(student.locator("[data-export]")).to_be_hidden()


def test_decision_refreshes_only_submitted_record_and_survives_navigation(browser, base_url):
    with signed_in(browser, base_url, "teacher01") as teacher, \
            signed_in(browser, base_url, "admin01") as admin:
        for student, score in [("stu_0101", 83), ("stu_0105", 91)]:
            post(teacher, base_url, "results/changes", sheetId="sh_03a", studentId=student,
                 version=5, kind="CORRECTION", score=score, reason="补入实训记录")
        link = base_url + "/#/campus/reviews?termId=term_autumn&status=todo&sheet=sh_03a&student=stu_0101&courseId=crs_03"
        admin.goto(link)
        expect(admin.locator(".rs-record[open] summary")).to_contain_text("2026010101")
        admin.locator("[data-pending]").click()
        expect(admin.locator(".rs-panel select")).to_have_value("all")
        other = admin.locator(".rs-record").filter(has_text="DB-201").filter(has_text="2026010105")
        change_id = other.locator("[data-action=decide]").get_attribute("data-id")
        impact = base_url + f"/api/results/changes/{change_id}/impact"
        reading = hold_request(admin, other.locator("summary").click, impact)
        other.locator("[name=decision]").fill("另一条意见待核实")
        admin.locator('.rail [data-nav="#/campus/home"]').click()
        leave = admin.locator(".decision-dialog[open]")
        expect(leave).to_contain_text("放弃修改并离开")
        with admin.expect_response(impact) as original:
            reading.continue_()
        v5 = original.value.json()
        assert v5["version"] == 5
        leave.get_by_role("button", name="取消").click()
        expect(admin).to_have_url(link)
        expect(other.locator(".rs-impact-title")).to_contain_text("V5 至 V6")
        expect(other.locator("[value=approve]")).to_be_enabled()
        expect(other.locator("[name=decision]")).to_have_value("另一条意见待核实")
        decision = record(admin, "DB-201", "2026010101")
        decision.locator("[name=decision]").fill("已核实材料")
        approve = decision.locator("[value=approve]")
        admin.route("**/api/results/changes/*/decision", lambda route: route.abort(), times=1)
        approve.click()
        expect(decision.locator("[role=alert]")).to_contain_text("审批结果尚未核实")
        expect(approve).to_be_disabled()
        decision.get_by_role("button", name="重新核对预览").click()
        expect(approve).to_be_enabled()
        pending = hold_request(admin, approve.click, "**/api/results/changes/*/decision")
        assert admin.evaluate("ResultsUI.busy()")
        admin.locator('.rail [data-nav="#/campus/home"]').click()
        expect(admin).to_have_url(link)
        expect(admin.locator(".decision-dialog[open]")).to_have_count(0)
        pending.continue_()
        expect(decision.locator(".rs-value")).to_have_text("83.0")
        expect(decision).to_contain_text("班级成绩册 V6")
        expect(decision.locator(".rs-entry > strong")).to_contain_text("已批准")
        expect(decision.locator(".rs-entry")).to_contain_text("生效版本 6")
        expect(decision).to_contain_text("已核实材料")
        expect(approve).to_have_count(0)
        expect(admin.locator("[data-pending] b")).to_have_text("1")
        assert admin.evaluate("ResultsUI.dirty() && !ResultsUI.busy()")
        expect(other.locator("[name=decision]")).to_have_value("另一条意见待核实")
        expect(other.locator(".rs-impact-title")).to_contain_text("V5 至 V6")
        # Read-only rows on the same sheet share the new sheet version.
        sibling = record(admin, "DB-201", "2026010106")
        expect(sibling.locator("[data-sheet-version]")).to_have_text("V6")
        expect(sibling.locator(".rs-value")).to_have_text("77.0")
        expect(decision.locator(".rs-entry")).to_contain_text("生效版本 6")
        # Simulate a V5 read that arrives after a newer open has already read V6.
        late = hold_request(admin, other.locator("summary").click, impact)
        expect(other.locator("[value=approve]")).to_be_disabled()
        other.locator("summary").click()
        expect(other).not_to_have_attribute("open", "")
        other.locator("summary").click()
        expect(other.locator(".rs-impact-title")).to_contain_text("V6 至 V7")
        late.fulfill(json=v5)
        admin.wait_for_function("!Enterprise.hasPending()")
        expect(other.locator(".rs-impact-title")).to_contain_text("V6 至 V7")
        expect(other.locator("[value=approve]")).to_be_enabled()
        expect(other.locator("[data-sheet-version]")).to_have_text("V6")
        expect(other.locator("[name=decision]")).to_have_value("另一条意见待核实")
        other.locator("[value=reject]").click()
        expect(other.locator("summary")).to_contain_text("已驳回")
        expect(admin).to_have_url(base_url + "/#/campus/reviews?termId=term_autumn&status=todo")
        expect(admin.get_by_text("该记录已更新，请重新核对。")).to_have_count(0)
        assert not admin.evaluate("ResultsUI.dirty()")


def test_received_preview_conflict_survives_a_long_discard_prompt(browser, base_url):
    with signed_in(browser, base_url, "teacher01") as teacher, \
            signed_in(browser, base_url, "admin01") as admin:
        post(teacher, base_url, "results/changes", sheetId="sh_03a", studentId="stu_0101",
             version=5, kind="CORRECTION", score=83, reason="复核实训记录")
        visit(admin, base_url, "reviews")
        admin.clock.install()
        # Synchronize with the page reading the body, not the driver's network events.
        admin.evaluate("""() => {
          const read = Response.prototype.text;
          Response.prototype.text = async function() {
            const body = await read.call(this);
            if (this.status === 409 && this.url.endsWith('/impact')) {
              Response.prototype.text = read;
              window.previewConflictRead = true;
            }
            return body;
          };
        }""")
        case = admin.locator(".rs-record").filter(has_text="DB-201").filter(has_text="2026010101")
        pattern = "**/api/results/changes/*/impact"
        reading = hold_request(admin, case.locator("summary").click, pattern)
        case.locator("[name=decision]").fill("保留当前意见")
        admin.locator('.rail [data-nav="#/campus/home"]').click()
        leave = admin.locator(".decision-dialog[open]")
        expect(leave).to_contain_text("放弃修改并离开")
        message = "该申请已审批，请刷新后查看结果"
        with admin.expect_response(pattern) as response:
            reading.fulfill(status=409, json={"error": "RESULT_CONFLICT", "message": message})
        assert response.value.json()["message"] == message
        admin.wait_for_function("window.previewConflictRead === true")
        # Time spent reading a dialog must not turn a received conflict into a timeout.
        admin.clock.fast_forward(16_000)
        leave.get_by_role("button", name="取消").click()
        expect(case.locator(".rs-impact")).to_contain_text(message)
        expect(case.locator("[value=approve]")).to_be_disabled()
        expect(case.locator("[name=decision]")).to_have_value("保留当前意见")


def test_reopened_request_is_counted_during_partial_refresh(browser, base_url):
    with signed_in(browser, base_url, "teacher01") as teacher, \
            signed_in(browser, base_url, "admin01") as admin:
        def propose(student, score):
            return post(teacher, base_url, "results/changes", sheetId="sh_03a", studentId=student,
                        version=5, kind="CORRECTION", score=score, reason="复核实训记录")["id"]

        propose("stu_0101", 83)
        propose("stu_0105", 91)
        visit(admin, base_url, "reviews")
        other = record(admin, "DB-201", "2026010105")
        other.locator("[name=decision]").fill("保留意见")
        case = record(admin, "DB-201", "2026010101")
        case.locator("[name=decision]").fill("需要补充依据")
        read = hold_request(admin, case.locator("[value=reject]").click, "**/api/results/records")
        expect(admin.locator("[data-pending] b")).to_have_text("1")
        propose("stu_0101", 84)
        third = propose("stu_0106", 88)
        read.continue_()
        expect(admin.locator("[data-pending] b")).to_have_text("3")
        admin.locator("[data-pending]").click()
        expect(admin.locator(".rs-record:visible")).to_have_count(3)
        expect(case.locator("summary")).to_contain_text("待审批")
        expect(other.locator("[name=decision]")).to_have_value("保留意见")
        # Another desk resolves two requests before this rejection. A later
        # request for the same student must not inherit the earlier opinion.
        earlier = other.locator("[data-action=decide]").get_attribute("data-id")
        post(admin, base_url, f"results/changes/{earlier}/decision", approve=False, decision="异地已办")
        propose("stu_0105", 93)
        impact = admin.request.get(f"{base_url}/api/results/changes/{third}/impact",
                                   headers=admin.evaluate("Store.headers()"))
        assert impact.ok
        post(admin, base_url, f"results/changes/{third}/decision", approve=True, decision="另一窗口核准",
             preview=impact.json())
        if not case.evaluate("row => row.open"):
            case.locator("summary").click()
        case.locator("[name=decision]").fill("仍需补充")
        case.locator("[value=reject]").click()
        expect(admin.locator("[data-pending] b")).to_have_text("1")
        admin.locator("[data-pending]").click()
        sibling = record(admin, "DB-201", "2026010106")
        expect(sibling.locator(".rs-value")).to_have_text("88.0")
        expect(sibling.locator(".rs-entry")).to_contain_text("另一窗口核准")
        other.locator("summary").click()
        expect(other.locator("[name=decision]")).to_have_value("")
        expect(other.locator("[role=alert]")).to_contain_text("保留意见")
        assert admin.evaluate("ResultsUI.dirty()")
        other.locator("[data-clear-note]").click()
        admin.click(".decision-dialog [value=accept]")
        expect(other.locator("[data-clear-note]")).to_have_count(0)
        assert not admin.evaluate("ResultsUI.dirty()")


def test_older_decision_read_cannot_rewind_a_later_approval(browser, base_url):
    with signed_in(browser, base_url, "teacher01") as teacher, \
            signed_in(browser, base_url, "admin01") as admin:
        for student, score in [("stu_0101", 83), ("stu_0105", 91), ("stu_0106", 88)]:
            post(teacher, base_url, "results/changes", sheetId="sh_03a", studentId=student,
                 version=5, kind="CORRECTION", score=score, reason="复核实训记录")
        visit(admin, base_url, "reviews")
        draft = record(admin, "DB-201", "2026010105")
        draft.locator("[name=decision]").fill("尚待核对")
        first = record(admin, "DB-201", "2026010101")
        first.locator("[name=decision]").fill("核准第一份")
        held = hold_request(admin, first.locator("[value=approve]").click, "**/api/results/records")
        earlier = held.fetch()
        assert earlier.ok
        second = record(admin, "DB-201", "2026010106")
        second.locator("[name=decision]").fill("核准第二份")
        later = hold_request(admin, second.locator("[value=approve]").click, "**/api/results/records")
        draft.locator("summary").click()
        opinion = draft.locator("[name=decision]")
        opinion.focus()
        opinion.press("End")
        later.continue_()
        expect(second.locator("[data-sheet-version]")).to_have_text("V7")
        expect(opinion).to_be_focused()
        admin.keyboard.insert_text("材料")
        held.fulfill(response=earlier)
        admin.wait_for_function("!ResultsUI.busy() && !Enterprise.hasPending()")
        expect(first.locator("[data-sheet-version]")).to_have_text("V7")
        expect(first.locator(".rs-entry")).to_contain_text("生效版本 6")
        expect(first.locator(".rs-value")).to_have_text("83.0")
        expect(second.locator(".rs-entry")).to_contain_text("生效版本 7")
        expect(opinion).to_have_value("尚待核对材料")
        expect(admin.locator("[data-pending] b")).to_have_text("1")


@pytest.mark.parametrize("read_order", ["newest_first", "oldest_first"])
def test_late_gateway_read_cannot_reopen_a_completed_decision(browser, base_url, read_order):
    with signed_in(browser, base_url, "teacher01") as teacher, \
            signed_in(browser, base_url, "admin01") as admin:
        for student, score in [("stu_0101", 83), ("stu_0105", 91)]:
            post(teacher, base_url, "results/changes", sheetId="sh_03a", studentId=student,
                 version=5, kind="CORRECTION", score=score, reason="复核实训记录")
        visit(admin, base_url, "reviews?sheet=sh_03a&student=stu_0101")
        admin.locator("[data-pending]").click()
        first = admin.locator(".rs-record[open]")
        expect(first.locator("summary")).to_contain_text("2026010101")
        first.locator("[name=decision]").fill("第一条驳回")
        sent = hold_request(admin, first.locator("[value=reject]").click, "**/api/results/changes/*/decision")
        assert sent.fetch().ok
        held = hold_request(admin, lambda: sent.fulfill(status=504, body="Gateway Timeout"),
                            "**/api/results/records")
        earlier = held.fetch()
        assert earlier.ok
        second = record(admin, "DB-201", "2026010105")
        second.locator("[name=decision]").fill("第二条驳回")
        later = hold_request(admin, second.locator("[value=reject]").click, "**/api/results/records")
        expect(admin.locator("[data-pending] b")).to_have_text("1")
        if read_order == "newest_first":
            later.continue_()
            expect(second).not_to_be_visible()
            held.fulfill(response=earlier)
        else:
            second.locator("summary").click()
            held.fulfill(response=earlier)
            expect(admin.locator("[data-pending] b")).to_have_text("0")
            later.continue_()
        admin.wait_for_function("!ResultsUI.busy() && !Enterprise.hasPending()")
        expect(admin).to_have_url(base_url + "/#/campus/reviews")
        expect(admin.locator("[data-pending] b")).to_have_text("0")
        expect(admin.locator(".rs-record:visible")).to_have_count(0)
        admin.locator("[data-pending]").click()
        expect(second.locator(".rs-entry")).to_contain_text("第二条驳回")
        assert not admin.evaluate("ResultsUI.dirty()")


def test_overlapping_reads_merge_new_answers_and_external_decisions(browser, base_url):
    with signed_in(browser, base_url, "s2026010101") as student, \
            signed_in(browser, base_url, "teacher01") as teacher, \
            signed_in(browser, base_url, "admin01") as admin:
        question = post(student, base_url, "results/reviews", sheetId="sh_03a", studentId="stu_0101",
                        version=5, question="请核对期末成绩")["id"]
        for student_id, score in [("stu_0101", 83), ("stu_0105", 91), ("stu_0106", 88)]:
            post(teacher, base_url, "results/changes", sheetId="sh_03a", studentId=student_id,
                 version=5, kind="CORRECTION", score=score, reason="复核实训记录")
        visit(admin, base_url, "reviews")
        draft = record(admin, "DB-201", "2026010105")
        draft.locator("[name=decision]").fill("尚待核对")
        change = draft.locator("[data-action=decide]").get_attribute("data-id")

        def reject(sno):
            case = record(admin, "DB-201", sno)
            case.locator("[name=decision]").fill("需补充材料")
            return case, hold_request(admin, case.locator("[value=reject]").click, "**/api/results/records")

        first, earlier = reject("2026010101")
        second, later = reject("2026010106")
        earlier.continue_()
        expect(second.locator(".rs-entry")).to_contain_text("批复")
        expect(first).to_contain_text("等待教师答复")
        # Both submitted rows have been replaced. The second response still
        # carries new information about an application and an independent reply.
        post(teacher, base_url, f"results/reviews/{question}/reply", reply="已核对试卷")
        post(admin, base_url, f"results/changes/{change}/decision", approve=False, decision="另一窗口驳回")
        later.continue_()
        admin.wait_for_function("!ResultsUI.busy() && !Enterprise.hasPending()")
        expect(admin.locator("[data-pending] b")).to_have_text("0")
        expect(first).to_contain_text("已核对试卷")
        expect(first).not_to_contain_text("等待教师答复")
        expect(draft.locator("[role=alert]")).to_contain_text("尚待核对")
        expect(draft.locator("[data-action=decide]")).to_have_count(0)


def test_busy_decision_conflict_and_newly_published_sheet_are_reconciled(browser, base_url):
    with signed_in(browser, base_url, "teacher01") as teacher, \
            signed_in(browser, base_url, "admin01") as admin:
        for student_id, score in [("stu_0101", 83), ("stu_0105", 91)]:
            post(teacher, base_url, "results/changes", sheetId="sh_03a", studentId=student_id,
                 version=5, kind="CORRECTION", score=score, reason="核对分数")
        visit(admin, base_url, "reviews")
        other = record(admin, "DB-201", "2026010105")
        other.locator("[name=decision]").fill("本页意见")
        change = other.locator("[data-action=decide]").get_attribute("data-id")
        first = record(admin, "DB-201", "2026010101")
        first.locator("[name=decision]").fill("核查第一份")
        refresh = hold_request(admin, first.locator("[value=reject]").click, "**/api/results/records")
        other.locator("summary").click()
        expect(other.locator("[value=approve]")).to_be_enabled()
        post(admin, base_url, f"results/changes/{change}/decision", approve=False, decision="另一窗口驳回")
        pending = hold_request(admin, other.locator("[value=reject]").click, "**/api/results/changes/*/decision")
        conflict = pending.fetch()
        assert conflict.status == 409

        path = "teacher/courses/crs_01/scoresheets/grp_01a"
        saved = teacher.request.put(base_url + "/api/" + path, headers=teacher.evaluate("Store.headers()"),
                                    data={"version": 6, "scores": [{"studentId": "stu_0101", "score": 78}]})
        assert saved.ok, saved.text()
        post(teacher, base_url, path + "/confirm?version=7")
        post(teacher, base_url, "results/changes", sheetId="sh_01a", studentId="stu_0101",
             version=8, kind="CORRECTION", score=79, reason="新成绩册的更正")
        refresh.continue_()
        expect(first.locator(".rs-entry")).to_contain_text("批复")
        pending.fulfill(response=conflict)
        admin.wait_for_function("!ResultsUI.busy() && !Enterprise.hasPending()")
        expect(other.locator("[role=alert]")).to_contain_text("本页意见")
        expect(other.locator("[data-action=decide]")).to_have_count(0)
        expect(admin.locator("[data-pending] b")).to_have_text("1")
        admin.locator("[data-pending]").click()
        expect(admin.locator(".rs-record:visible")).to_contain_text("新成绩册的更正")


@pytest.mark.parametrize("failure", ["disconnect", "gateway"])
def test_empty_next_opinion_and_lost_decision_receipt(browser, base_url, failure):
    with signed_in(browser, base_url, "teacher01") as teacher, \
            signed_in(browser, base_url, "admin01") as admin:
        for student_id, score in [("stu_0101", 83), ("stu_0105", 91)]:
            post(teacher, base_url, "results/changes", sheetId="sh_03a", studentId=student_id,
                 version=5, kind="CORRECTION", score=score, reason="复核实训记录")
        visit(admin, base_url, "reviews?sheet=sh_03a&student=stu_0105" if failure == "gateway" else "reviews")
        first = record(admin, "DB-201", "2026010101")
        first.locator("[name=decision]").fill("核准第一份")
        path = "**/api/results/changes/*/decision"
        sending = hold_request(admin, first.locator("[value=approve]").click, path)
        second = record(admin, "DB-201", "2026010105")
        opinion = second.locator("[name=decision]")
        opinion.focus()
        records_url = "**/api/results/records"
        if failure == "gateway":
            # Only the first verification read after each decision is available.
            opinion.fill("另一份草稿")
            assert sending.fetch().ok
            admin.route(records_url, lambda r: r.abort())
            admin.route(records_url, lambda r: r.continue_(), times=1)
            sending.fulfill(status=504, content_type="text/plain", body="Gateway Timeout")
        else:
            sending.continue_()
        expect(first.locator(".rs-value")).to_have_text("83.0")
        expect(opinion).to_be_focused()
        if failure == "gateway":
            expect(opinion).to_have_value("另一份草稿")
            opinion.fill("")
        # Java strips the outer ideographic space, but keeps the non-breaking one.
        note = "核查后驳回\u00a0\u3000"
        admin.keyboard.insert_text(note)
        expect(opinion).to_have_value(note)

        # The server committed, but the browser lost the POST receipt.
        reject = second.locator("[value=reject]")
        lost = hold_request(admin, reject.click, path)
        assert lost.fetch().ok
        if failure == "gateway":
            admin.route(records_url, lambda r: r.continue_(), times=1)
            lost.fulfill(status=502, content_type="text/plain", body="Bad Gateway")
            expect(admin).to_have_url(base_url + "/#/campus/reviews")
        else:
            # Lose the verification read as well. Retrying must reconcile the 409.
            admin.route(records_url, lambda r: r.abort(), times=1)
            lost.abort()
            expect(second.locator("[role=alert]")).to_contain_text("审批结果尚未核实")
            reject.click()
        expect(second.locator(".rs-entry")).to_contain_text("批复　核查后驳回")
        assert "核查后驳回\u00a0" in second.locator(".rs-entry").text_content()
        expect(second.locator("[data-action=decide], [data-clear-note]")).to_have_count(0)
        expect(admin.locator("[data-pending] b")).to_have_text("0")
        assert not admin.evaluate("ResultsUI.dirty()")


def test_component_conflict_keeps_original_roster_and_marks_until_discard(browser, base_url):
    with signed_in(browser, base_url, "teacher01") as teacher:
        visit(teacher, base_url, "weights")
        picker = teacher.get_by_label("选择成绩单")
        picker.select_option("sh_01a")
        form = teacher.locator(".rs-draft")
        form.locator(".edu-toolbar [name=practice]").fill("25")
        form.locator(".edu-toolbar [name=exam]").fill("75")
        row = form.locator("tbody tr").first
        row.locator("[name=practice]").fill("70")
        row.locator("[name=exam]").fill("88")
        picker.select_option("sh_02a")
        row.locator("[name=exam]").fill("81")
        picker.select_option("sh_01b")
        other = teacher.context.new_page()
        visit(other, base_url, "weights")
        other.get_by_label("选择成绩单").select_option("sh_01a")
        other.locator(".rs-draft tbody tr").first.locator("[name=exam]").fill("93")
        other.get_by_role("button", name="暂存全班分项").click()
        expect(other.locator(".rs-draft")).to_contain_text("已存版本 7")
        removed = other.request.delete(
            base_url + "/api/teacher/courses/crs_02/members/stu_0101?expectedRosterVersion=0",
            headers=other.evaluate("Store.headers()"))
        assert removed.ok, removed.text()
        row.locator("[name=exam]").fill("85")
        teacher.get_by_role("button", name="暂存全班分项").click()
        expect(form).to_contain_text("已存版本 4")
        picker.select_option("sh_01a")
        conflict = teacher.locator("[data-draft-conflict]")
        expect(conflict).to_contain_text("原版本 6")
        expect(conflict).to_contain_text("服务器记录 · 版本 7")
        local = conflict.locator("table").first
        expect(local).to_contain_text("实训 25%")
        expect(local.locator("tbody tr").first).to_contain_text("2026010101")
        expect(local.locator("tbody tr").first.locator("td").last).to_have_text("88")
        expect(conflict.locator("table").last.locator("tbody tr").first.locator("td").last).to_have_text("93")
        expect(teacher.locator(".rs-draft, [data-publish]")).to_have_count(0)
        assert teacher.evaluate("ResultsUI.dirty()")
        conflict.locator("[data-discard]").click()
        teacher.click('.decision-dialog [value=cancel]')
        assert teacher.evaluate("ResultsUI.dirty()")
        picker.select_option("sh_01b")
        picker.select_option("sh_01a")
        conflict.locator("[data-discard]").click()
        teacher.click('.decision-dialog [value=accept]')
        expect(row.locator("[name=exam]")).to_have_value("93")
        assert teacher.evaluate("ResultsUI.dirty()")
        picker.select_option("sh_02a")
        expect(local.locator("tbody tr")).to_have_count(4)
        expect(local.locator("tbody tr").first).to_contain_text("2026010101")
        expect(local.locator("tbody tr").first.locator("td").last).to_have_text("81")
        server = conflict.locator("table").last
        expect(server.locator("tbody tr")).to_have_count(3)
        expect(server.locator("tbody tr").first).to_contain_text("2026010102")
        conflict.locator("[data-discard]").click()
        teacher.click('.decision-dialog [value=accept]')
        expect(row).to_contain_text("2026010102")
        expect(row.locator("[name=exam]")).to_have_value("0")
        assert not teacher.evaluate("ResultsUI.dirty()")


def test_invalid_component_target_requires_reselection_and_dirty_guard(browser, base_url):
    with signed_in(browser, base_url, "teacher01") as teacher:
        url = base_url + "/#/campus/weights?sheet=retired_test_sheet"
        teacher.goto(url)
        picker = teacher.get_by_label("选择成绩单")
        expect(picker).to_have_value("")
        expect(teacher.locator(".rs-sheet [role=alert]")).to_contain_text("请重新选择成绩单")
        expect(teacher.locator(".rs-draft, [data-publish]")).to_have_count(0)
        picker.select_option("sh_01a")
        field = teacher.locator(".rs-draft tbody tr").first.locator("[name=exam]")
        field.fill("89")
        picker.select_option("sh_01b")
        assert teacher.evaluate("!window.dispatchEvent(new Event('beforeunload', {cancelable:true}))")
        teacher.locator('.rail [data-nav="#/teacher/dashboard"]').click()
        teacher.click('.decision-dialog [value=cancel]')
        expect(teacher).to_have_url(url)
        teacher.locator('[data-logout]').click()
        teacher.click('.decision-dialog [value=cancel]')
        picker.select_option("sh_01a")
        expect(field).to_have_value("89")
        field.fill("")
        assert not teacher.evaluate("ResultsUI.dirty()")
        field.fill("88")
        teacher.get_by_role("button", name="暂存全班分项").click()
        expect(teacher.locator(".rs-draft")).to_contain_text("已存版本 7")
        assert not teacher.evaluate("ResultsUI.dirty()")
        assert teacher.evaluate("window.dispatchEvent(new Event('beforeunload', {cancelable:true}))")
        # A partial number has an empty value even when its text is not empty.
        # A zero-weight optional score must still block publishing and switching.
        publish = teacher.locator("[data-publish]")
        practice = teacher.locator(".rs-draft tbody tr").first.locator("[name=practice]")
        expect(publish).to_be_enabled()
        practice.press_sequentially("1e")
        assert practice.evaluate("input => input.validity.badInput && input.value === ''")
        expect(publish).to_be_disabled()
        assert teacher.evaluate("ResultsUI.dirty()")
        picker.select_option("sh_01b")
        expect(picker).to_have_value("sh_01a")
        assert practice.evaluate("input => input.validity.badInput")
        practice.press("Control+a")
        practice.press("Backspace")
        expect(publish).to_be_enabled()
        assert not teacher.evaluate("ResultsUI.dirty()")
        picker.select_option("sh_01b")
        expect(picker).to_have_value("sh_01b")


def test_teacher_result_links_and_mobile_components(browser, base_url):
    with signed_in(browser, base_url, "teacher01") as teacher:
        teacher.set_viewport_size({"width": 390, "height": 844})
        for area in ("reviews", "attempts"):
            visit(teacher, base_url, area + "?sheet=sh_03a&student=stu_0101")
            expect(teacher.locator(".rs-record[open] summary")).to_contain_text("2026010101")
        visit(teacher, base_url, "weights")
        form = teacher.locator(".rs-draft")
        field = form.locator("tbody input").first
        expect(field).to_be_visible()
        assert field.evaluate("""el => {
            const r = el.getBoundingClientRect();
            return r.top >= 0 && r.bottom <= innerHeight &&
                document.elementFromPoint(r.x+r.width/2,r.bottom-3) === el;
        }""")
        exam = form.locator(".edu-toolbar [name=exam]")
        exam.fill("80")
        expect(form.locator(".edu-toolbar output")).to_contain_text("还差 20%")
        form.locator("[data-first-issue]").press("Enter")
        expect(form.locator(".edu-toolbar [name=practice]")).to_be_focused()
        exam.fill("100")
        first = form.locator("tbody tr").first
        first.locator("[name=exam]").fill("76")
        first.locator("select").select_option("ABSENT")
        expect(first.locator("output")).to_have_text("请清空期末分")
        form.locator("[data-first-issue]").press("Enter")
        expect(first.locator("[name=exam]")).to_be_focused()
        # Keep the identity with the field even when the keyboard shrinks the viewport.
        for width, height in [(740, 320), (320, 568), (320, 320), (390, 844)]:
            teacher.set_viewport_size({"width": width, "height": height})
            if width == 740:
                form.locator("[data-first-issue]").press("Enter")
            teacher.wait_for_function("""() => {
                const field = document.activeElement;
                if (!field.matches('.rs-draft tbody input[name=exam]')) return false;
                const row = field.closest('tr'), scroller = field.closest('.body').getBoundingClientRect();
                return [row.cells[0], row.cells[0].querySelector('small'), field].every(el => {
                    const r = el.getBoundingClientRect();
                    return r.top >= Math.max(0, scroller.top) && r.bottom <= Math.min(innerHeight, scroller.bottom)
                        && el.contains(document.elementFromPoint(r.x + r.width/2, r.y + r.height/2));
                });
            }""", timeout=3000)
            expect(first.locator("[name=exam]")).to_have_value("76")


def test_components_distinguish_absence_deferral_and_zero(browser, base_url):
    with signed_in(browser, base_url, "teacher01") as teacher:
        # Inspect the first frame of the full-width total before its animation can settle.
        hold = teacher.add_style_tag(content=".rs-draft .edu-toolbar output.is-balanced {animation-play-state: paused !important}")
        visit(teacher, base_url, "weights")
        expect(teacher.locator(".rs-draft .edu-toolbar output.is-balanced")).to_be_visible()
        assert_responsive(teacher)
        hold.evaluate("style => style.remove()")
        picker = teacher.get_by_label("选择成绩单")
        picker.select_option("sh_01a")
        weights = teacher.locator(".rs-draft .edu-toolbar")
        row = teacher.locator(".rs-draft tbody tr").first
        weights.locator("[name=practice]").fill("23")
        weights.locator("[name=exam]").fill("77")
        row.locator("[name=practice]").fill("0")
        row.locator("[name=examState]").select_option("ABSENT")
        picker.select_option("sh_01b")
        expect(weights.locator("[name=practice]")).to_have_value("0")
        picker.select_option("sh_01a")
        expect(weights.locator("[name=practice]")).to_have_value("23")
        expect(weights.locator("[name=exam]")).to_have_value("77")
        expect(row.locator("[name=practice]")).to_have_value("0")
        expect(row.locator("[name=examState]")).to_have_value("ABSENT")
        expect(teacher.locator("[data-publish]")).to_be_disabled()
        teacher.get_by_label("选择成绩单").select_option("sh_02a")
        form = teacher.locator(".rs-draft")
        total = form.locator(".edu-toolbar output")
        for value in ("", "-1", "0.5"):
            form.locator(".edu-toolbar [name=practice]").fill(value)
            expect(total).to_contain_text("整数")
            assert not total.evaluate("e => e.classList.contains('is-balanced')")
            assert total.evaluate("e => e.style.getPropertyValue('--amount')") == "0%"
        form.locator(".edu-toolbar [name=practice]").fill("40")
        form.locator(".edu-toolbar [name=exam]").fill("60")
        expect(total).to_have_text("合计 100%")
        assert total.evaluate("e => e.classList.contains('is-balanced')")
        rows = form.locator("tbody tr")
        # Editing row one must leave the other rows and live weight total alone.
        teacher.evaluate("""() => {
            const others = document.querySelectorAll('.rs-draft .edu-toolbar output, .rs-draft tbody tr:not(:first-child) output');
            window.untouched = [...others].map(el => el.firstChild);
        }""")
        rows.nth(0).locator("[name=practice]").fill("80")
        rows.nth(0).locator("[name=exam]").fill("90")
        assert teacher.evaluate("window.untouched.every(node => node?.isConnected)")
        for index, state in [(1, "ABSENT"), (2, "DEFERRED")]:
            rows.nth(index).locator("[name=exam]").fill("")
            rows.nth(index).locator("[name=examState]").select_option(state)
        rows.nth(3).locator("[name=practice]").fill("0")
        rows.nth(3).locator("[name=exam]").fill("0")
        expect(rows.locator("output")).to_have_text(["86.0", "缺考", "缓考", "0.0"])
        expect(form.locator("[data-publish]")).to_be_disabled()
        form.get_by_role("button", name="暂存全班分项").click()
        expect(form.locator("[data-publish]")).to_be_enabled()
        picker.select_option("sh_01a")
        expect(weights.locator("[name=practice]")).to_have_value("23")
        expect(row.locator("[name=examState]")).to_have_value("ABSENT")
        picker.select_option("sh_02a")
        expect(form.locator("[data-publish]")).to_be_enabled()
        teacher.goto(base_url + "/#/teacher/courses/crs_02?group=grp_02a")
        # Saving sh_02a did not discard the still-dirty sh_01a.
        teacher.click('.decision-dialog [value=accept]')
        expect(teacher.locator(".record-state")).to_have_text(["已录入", "缺考", "缓考", "不及格"])
        expect(teacher.locator(".score-input, #ws-save, #paste-scores")).to_have_count(0)
        teacher.get_by_role("link", name="编辑分项").click()
        expect(teacher.get_by_label("选择成绩单")).to_have_value("sh_02a")
        form.locator("[data-publish]").click()
        teacher.click('.decision-dialog [value=accept]')
        expect(teacher.locator(".rs-sheet")).to_contain_text("公布时分项方案")
        expect(teacher.locator(".rs-sheet")).to_contain_text("86.0")
        teacher.goto(base_url + "/#/teacher/courses/crs_02?group=grp_02a")
        states = teacher.locator(".record-state")
        expect(states).to_have_text(["已录入", "缺考", "缓考", "不及格"])
        heights = teacher.locator(".score-table tr[data-row]").evaluate_all(
            "rows => rows.map(row => row.getBoundingClientRect().height)")
        assert max(heights) <= min(heights) + 12, heights
        expect(teacher.locator('[data-tally="all"] strong')).to_have_text("4 / 4")
        expect(teacher.locator("#sheet-average")).to_have_text("43.0")
        expect(teacher.locator("#sheet-rate")).to_have_text("50.0%")
        teacher.select_option("#score-filter", "ABSENT")
        expect(teacher.locator(".score-table tr[data-row]:visible")).to_contain_text("李静")
        teacher.locator('[data-tab="overview"]').click()
        expect(teacher.locator("#course-recorded")).to_have_text("4 / 4")
        expect(teacher.locator("#course-distribution .chart-numbers strong")).to_have_text(["43.0", "50%"])
        expect(teacher.locator("#course-groups")).not_to_contain_text("尚缺")

    with signed_in(browser, base_url, "s2026010102") as student:
        student.locator('.rail a[href="#/student/grades"]').click()
        student.locator("#student-status").select_option("ABSENT")
        expect(student.locator(".student-courses tbody tr")).to_have_count(1)
        expect(student.locator(".student-courses .chip")).to_have_text("缺考")
        expect(student.locator(".student-courses .dash-score")).to_have_text("—")
        student.locator(".student-courses .row-link").click()
        expect(student.locator(".grade-ticket")).to_contain_text("缺考")
        student.goto(base_url + "/#/student/report")
        expect(student.locator("#transcript .score-num")).to_have_text("—")
        visit(student, base_url, "weights")
        assert_responsive(student)
        visit(student, base_url, "transcript")
        expect(student.locator(".rs-print")).to_contain_text("缺考")
        expect(student.locator(".rs-exceptions")).to_contain_text("缺考")
        expect(student.locator(".rs-exceptions")).to_contain_text("任课教师")
        original = export_single_course(student)
        assert original["考核"] == "缺考" and original["分数"] == "" and original["绩点"] == ""
        student.get_by_text("查看课程依据与计算规则", exact=True).click()
        expect(student.locator(".rs-panel details tr").filter(has_text="WEB-101")).to_contain_text("缺考")
        assert_responsive(student)

        with signed_in(browser, base_url, "teacher01") as teacher, \
                signed_in(browser, base_url, "admin01") as admin:
            visit(teacher, base_url, "attempts")
            deferred = record(teacher, "WEB-101", "2026010103")
            deferred.locator("[name=score]").fill("76")
            deferred.locator("[name=reason]").fill("待核对缓考凭据")
            deferred.get_by_role("button", name="提交教务审批").click()
            expect(deferred.locator("summary")).to_contain_text("待审批")
            visit(admin, base_url, "attempts")
            rejected = record(admin, "WEB-101", "2026010103")
            expect(rejected.locator("[data-before]")).to_contain_text("缓考")
            rejected.locator("[name=decision]").fill("依据不完整")
            rejected.get_by_role("button", name="驳回", exact=True).click()
            expect(rejected.locator("summary")).to_contain_text("已驳回")
            expect(rejected.locator(".rs-value")).to_have_text("缓考")
            teacher.reload()
            rejected = record(teacher, "WEB-101", "2026010103")
            expect(rejected).to_contain_text("依据不完整")
            expect(rejected.locator(".rs-value")).to_have_text("缓考")
            case = record(teacher, "WEB-101", "2026010102")
            case.locator("[name=kind]").select_option("MAKEUP")
            case.locator("[name=score]").fill("77")
            case.locator("[name=reason]").fill("完成补考")
            case.get_by_role("button", name="提交教务审批").click()
            expect(case.locator("summary")).to_contain_text("待审批")
            admin.reload()
            decision = record(admin, "WEB-101", "2026010102")
            expect(decision.locator(".rs-entry > strong")).to_contain_text("缺考 调整为 77.0")
            expect(decision.locator(".rs-impact")).to_contain_text("缺考")
            expect(decision.locator("[data-after]")).to_contain_text("3.0 学分")
            decision.locator("[name=decision]").fill("已核对补考成绩")
            decision.get_by_role("button", name="批准并生效").click()
            expect(decision.locator(".rs-value")).to_have_text("77.0")
            teacher.goto(base_url + "/#/teacher/courses/crs_02?group=grp_02a")
            expect(teacher.locator(".record-state")).to_have_text(["已录入", "已录入", "缓考", "不及格"])
            expect(teacher.locator("#sheet-average")).to_have_text("54.3")
            expect(teacher.locator("#sheet-rate")).to_have_text("66.7%")
        student.reload()
        expect(student.locator(".rs-exceptions")).to_have_count(0)
        expect(student.locator(".rs-print")).to_contain_text("补考 · 第 2 次")
        student.locator(".rs-panel details summary").click()
        expect(student.locator(".rs-panel details tr").filter(has_text="WEB-101")).to_contain_text("3.0 / 3.0")
        expect(student.locator(".rs-print .score-num")).to_have_text("77.0")
        active = export_single_course(student)
        assert active["考核"] == "补考" and active["次数"] == "2"
        assert float(active["分数"]) == 77 and float(active["绩点"]) == 2.7
        student.locator("[data-version]").select_option("1")
        expect(student.locator(".rs-print")).to_contain_text("缺考")
        assert export_single_course(student) == {**original, "版本": "存档 V1"}


def test_archived_transcript_stays_available_after_last_legacy_course_moves(browser, base_url):
    with signed_in(browser, base_url, "s2026010101") as student, \
            signed_in(browser, base_url, "admin01") as admin:
        visit(student, base_url, "transcript")
        period = student.locator("[data-term]")
        version = student.locator("[data-version]")
        period.select_option("legacy")
        original = export_single_course(student)
        assert original["代码"] == "PY-301"
        student.locator("[data-save]").click()
        expect(version.locator('option[value="1"]')).to_have_count(1)
        post(admin, base_url, "campus/offerings", existingId="crs_05", termId="term_autumn",
             teacherId="t_02", code="PY-301", name="Python 程序设计（提高）", credits=2, capacity=80)
        student.reload()
        expect(period.locator('option[value="legacy"]')).to_contain_text("仅存档")
        period.select_option("legacy")
        expect(version.locator("option")).to_have_count(1)
        expect(version).to_have_value("1")
        expect(student.locator("[data-save]")).to_be_disabled()
        expect(student.locator(".rs-print")).to_contain_text("存档 V1")
        assert export_single_course(student) == {**original, "版本": "存档 V1"}
        student.emulate_media(media="print")
        expect(student.locator(".rs-print")).to_be_visible()
        expect(student.locator(".rs-print")).to_contain_text("PY-301")


def test_half_tenth_mean_agrees_in_editor_and_overview_regardless_of_order(browser, base_url):
    with signed_in(browser, base_url, "teacher01") as teacher:
        values = ["70", "70.2", "71.6", "80"]
        for scores in (values, values[::-1]):
            teacher.goto(base_url + "/#/teacher/courses/crs_02?group=grp_02a")
            for index, score in enumerate(scores):
                teacher.locator(".score-input").nth(index).fill(score)
            expect(teacher.locator("#sheet-average")).to_have_text("73.0")
            teacher.locator("#ws-save").click()
            expect(teacher.locator("#draft-indicator")).to_have_text("已暂存")
            expect(teacher.locator("#sheet-average")).to_have_text("73.0")
            teacher.locator('[data-tab="overview"]').click()
            expect(teacher.locator("#course-distribution .chart-numbers strong").first).to_have_text("73.0")


@contextmanager
def pending_deferral(browser, base_url):
    with signed_in(browser, base_url, "teacher01") as teacher, \
            signed_in(browser, base_url, "s2026010102") as student, \
            signed_in(browser, base_url, "admin01") as admin:
        term = post(admin, base_url, "campus/terms", title="缓考录分验收", start="2020-01-01", end="2099-12-31")
        course = post(admin, base_url, "campus/offerings", termId=term["termId"], teacherId="t_01",
                      name="缓考录分验收", code="EX-100", credits=2, capacity=30)["courseId"]
        bulk = f"teacher/courses/{course}/members:bulk"
        preview = post(teacher, base_url, bulk, classId="cls_01", dryRun=True)
        post(teacher, base_url, bulk, classId="cls_01", dryRun=False, preview=preview["preview"])
        slot = dict(courseId=course, date="2098-03-12", roomId="rm_a", start="08:00", end="09:00")
        exam = post(teacher, base_url, "schedule/sessions", kind="EXAM", rows=[slot])["saved"][0]
        request = post(student, base_url, "academic/requests", kind="DEFER", sessionId=exam,
                       reason="另行安排考试", evidence="校医院凭据")
        decision = f"academic/requests/{request['id']}/decision"
        post(teacher, base_url, decision, action="APPROVE", version=1, note="已核实")

        def approve():
            post(admin, base_url, decision, action="APPROVE", version=2, note="已核实")

        yield teacher, course, approve


def test_approved_deferral_is_skipped_in_regular_grade_entry(browser, base_url):
    with pending_deferral(browser, base_url) as (teacher, course, approve):
        approve()
        teacher.goto(base_url + f"/#/teacher/courses/{course}")
        rows = teacher.locator(".score-table tr[data-row]")
        expect(rows.nth(1)).to_contain_text("缓考")
        expect(rows.nth(1).locator(".score-input")).to_have_count(0)
        teacher.select_option("#score-filter", "DEFERRED")
        expect(teacher.locator("#focus-entry")).to_be_disabled()
        teacher.select_option("#score-filter", "all")
        teacher.click("#focus-entry")
        expect(teacher.locator(".rapid-current")).to_contain_text("2026010101")
        teacher.fill("#rapid-value", "86")
        teacher.click("#rapid-next")
        expect(teacher.locator(".rapid-current")).to_contain_text("2026010103")
        teacher.fill("#rapid-value", "75")
        teacher.click("#rapid-apply")
        expect(rows.nth(2).locator(".score-input")).to_have_value("75")
        peer = teacher.context.new_page()
        peer.goto(teacher.url)
        peer.fill('input[data-student="stu_0101"]', "77")
        with teacher.expect_response(lambda r: r.request.method == "PUT" and "/scoresheets/" in r.url) as saved:
            teacher.click("#ws-save")
        assert saved.value.ok
        assert saved.value.request.post_data_json["scores"] == [
            {"studentId": "stu_0101", "score": 86}, {"studentId": "stu_0103", "score": 75}]
        expect(teacher.locator("#draft-indicator")).to_have_text("已暂存")
        teacher.click("#paste-scores")
        teacher.fill("#paste-data", "学号\t成绩\n2026010102\t88\n2026010104\t80")
        teacher.click("#paste-review")
        expect(teacher.locator("#paste-preview")).to_contain_text("已批准缓考")
        expect(teacher.locator("#paste-save")).to_be_disabled()

        with peer.expect_response(lambda r: r.request.method == "PUT" and "/scoresheets/" in r.url) as stale:
            peer.click("#ws-save")
        assert stale.value.status == 409
        conflict = stale.value.json()
        assert conflict["error"] == "STALE_VERSION"
        saved_rows = {row["studentId"]: row for row in conflict["latestValues"]}
        assert saved_rows["stu_0102"]["examState"] == "DEFERRED"
        peer.click("#preview-latest")
        preview = peer.locator("#latest-snapshot tbody tr")
        expect(preview.filter(has_text="2026010102").locator("td").last).to_have_text("缓考")
        expect(preview.filter(has_text="2026010104").locator("td").last).to_have_text("未录入")
        expect(peer.locator('input[data-student="stu_0101"]')).to_have_value("77")
        peer.close()


def test_deferral_approved_during_entry_requires_review_after_each_conflict(browser, base_url):
    with pending_deferral(browser, base_url) as (teacher, course, approve):
        teacher.goto(base_url + f"/#/teacher/courses/{course}")
        regular = teacher.locator('input[data-student="stu_0101"]')
        deferred = teacher.locator('input[data-student="stu_0102"]')
        regular.fill("75")
        deferred.fill("88")
        approve()

        writes = []
        teacher.on("request", lambda r: writes.append(r) if r.method == "PUT" else None)
        conflict = teacher.locator("#ws-msg .score-conflict")
        differences = conflict.locator(".conflict-rows").first.locator("tbody tr")
        keep = conflict.locator("#keep-mine")
        dialog = teacher.locator(".decision-dialog[open]")
        valid_scores = [{"studentId": "stu_0101", "score": 75}]

        def save(button):
            with teacher.expect_response(lambda r: r.request.method == "PUT" and "/scoresheets/" in r.url) as event:
                button.click()
            return event.value

        def check_conflict(response):
            assert response.status == 409
            body = response.json()
            assert body["error"] == "STALE_VERSION"
            expect(conflict.locator("#conflict-help")).to_contain_text("缓考")
            expect(differences.filter(has_text="2026010101")).to_contain_text("75")
            expect(differences.filter(has_text="2026010102")).to_contain_text("88")
            expect(regular).to_have_value("75")
            expect(deferred).to_have_value("88")
            expect(keep).to_be_enabled()
            expect(keep).to_have_text("只暂存其他 1 项")
            return body["currentVersion"]

        first = save(teacher.locator("#ws-save"))
        version = check_conflict(first)
        assert first.request.post_data_json["scores"] == valid_scores + [{"studentId": "stu_0102", "score": 88}]
        conflict.locator("#preview-latest").click()
        snapshot = conflict.locator("#latest-snapshot")
        expect(snapshot.locator("tbody tr").filter(has_text="2026010102")).to_contain_text("缓考")
        keep.click()
        expect(dialog).to_contain_text("缓考")
        expect(dialog).to_contain_text("成功后，不能暂存的 1 项输入将被放弃")
        dialog.locator("[value=cancel]").click()
        expect(dialog).to_have_count(0)
        expect(snapshot).to_be_visible()
        expect(regular).to_have_value("75")
        expect(deferred).to_have_value("88")
        assert writes == [first.request]

        # A second writer advances the version while the teacher reviews the first conflict.
        keep.click()
        expect(dialog).to_contain_text("缓考")
        peer = teacher.context.new_page()
        peer.goto(teacher.url)
        peer.fill('input[data-student="stu_0103"]', "91")
        peer.click("#ws-save")
        expect(peer.locator("#draft-indicator")).to_have_text("已暂存")
        peer.close()
        assert writes == [first.request]

        retry = save(dialog.locator("[value=accept]"))
        next_version = check_conflict(retry)
        assert next_version == version + 1
        assert retry.request.post_data_json == {"version": version, "scores": valid_scores}
        expect(differences.filter(has_text="2026010103")).to_contain_text("91")
        keep.click()
        expect(dialog).to_contain_text("缓考")
        assert writes == [first.request, retry.request]
        saved = save(dialog.locator("[value=accept]"))
        assert saved.ok
        assert saved.request.post_data_json == {"version": next_version, "scores": valid_scores}
        expect(teacher.locator("#draft-indicator")).to_have_text("已暂存")
        expect(conflict).to_have_count(0)
        assert writes == [first.request, retry.request, saved.request]

        teacher.reload()
        row = teacher.locator(".score-table tr[data-row]").filter(has_text="2026010102")
        expect(row).to_contain_text("缓考")
        expect(deferred).to_have_count(0)
        expect(regular).to_have_value("75")
        expect(teacher.locator('input[data-student="stu_0103"]')).to_have_value("91")


def test_approved_deferral_blocks_stale_shortcuts_and_preserves_unsaved_rows(browser, base_url):
    with pending_deferral(browser, base_url) as (teacher, course, approve):
        teacher.goto(base_url + f"/#/teacher/courses/{course}")
        regular = teacher.locator('input[data-student="stu_0101"]')
        deferred = teacher.locator('input[data-student="stu_0102"]')
        deferred.fill("88")
        approve()
        writes = []
        teacher.on("request", lambda r: writes.append(r) if r.method == "PUT" else None)
        save = teacher.locator("#ws-save")
        keep = teacher.locator("#keep-mine")
        with teacher.expect_response(lambda r: r.request.method == "PUT" and "/scoresheets/" in r.url) as event:
            save.click()
        assert event.value.status == 409 and event.value.json()["error"] == "STALE_VERSION"
        expect(keep).to_be_disabled()
        expect(teacher.locator("#conflict-help")).to_contain_text("缓考")
        deferred.focus()
        teacher.keyboard.press("Control+s")
        expect(teacher.locator("#conflict-title")).to_be_focused()
        expect(keep).to_be_disabled()
        assert writes == [event.value.request]

        regular.fill("75")
        save.click()
        expect(keep).to_have_text("只暂存其他 1 项")
        expect(keep).to_be_enabled()
        expect(deferred).to_have_value("88")
        expect(regular).to_have_value("75")
        assert writes == [event.value.request]
        regular.fill("")
        teacher.keyboard.press("Control+s")
        expect(keep).to_be_disabled()
        expect(teacher.locator("#conflict-title")).to_be_focused()
        expect(deferred).to_have_value("88")
        assert writes == [event.value.request]
        teacher.click("#see-latest")
        teacher.locator(".decision-dialog [value=accept]").click()
        expect(deferred).to_have_count(0)
        expect(teacher.locator(".score-table tr[data-row]").filter(has_text="2026010102")).to_contain_text("缓考")
        expect(regular).to_have_value("")
        assert writes == [event.value.request]


def test_required_course_is_visible_before_enrollment(browser, base_url):
    with signed_in(browser, base_url, "admin01") as admin:
        visit(admin, base_url, "transcript")
        assert_responsive(admin)
        admin.locator("[name=classId]").select_option("cls_01")
        admin.locator("[name=courseId]").select_option("crs_02")
        expect(admin.locator(".rs-requirements")).not_to_contain_text("WEB-101")
        admin.get_by_role("button", name="列为必修").click()
        expect(admin.locator(".rs-requirements")).to_contain_text("WEB-101")
    with signed_in(browser, base_url, "s2026010105") as student:
        visit(student, base_url, "transcript")
        student.locator(".rs-panel details summary").click()
        requirement = student.locator(".rs-panel details tbody tr").filter(has_text="WEB-101")
        expect(requirement).to_contain_text("待选修")
        expect(requirement).to_contain_text("班级必修")
        expect(student.locator(".rs-print")).not_to_contain_text("WEB-101")


if __name__ == "__main__":
    raise SystemExit(pytest.main(["-q", "-p", "no:cacheprovider", __file__]))
