"""Enter via Tab + Enter. Compare emitted HTTP requests after the click, never copy keys into UI."""
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect


def tab_to(page, trigger):
    for n in range(1, 65):
        page.keyboard.press("Tab")
        if trigger.evaluate("b => b === document.activeElement"):
            expect(trigger).to_be_in_viewport()
            return n
    raise AssertionError("keyboard focus")


def history(page, kind, target):
    with page.expect_response(lambda r: urlsplit(r.url).path == "/api/campus/history") as pending:
        page.keyboard.press("Enter")
    response = pending.value
    assert response.request.method == "GET"
    assert parse_qs(urlsplit(response.url).query) == {"kind": [kind], "q": [target]}
    return response


def bounds(dialog):
    return dialog.evaluate("""el => el.scrollWidth <= el.clientWidth &&
        el.getBoundingClientRect().left >= 0 && el.getBoundingClientRect().right <= innerWidth &&
        el.getBoundingClientRect().top >= 0 && el.getBoundingClientRect().bottom <= innerHeight + 1""")


def verify_details(page, dialog, case, record, result):
    action = "批准补课" if case.application else "直接排课"
    kind = "EXAM" if case.section == "exams" else "CLASS"
    assert record["actor"] == "ADMIN · adm_01"
    assert record["requestId"] == case.request and record["action"] == action
    assert (record.get("applicationId") or "") == case.application
    assert record["sessionType"] == kind and record["sessionIds"] == list(case.sessions)
    message = action + " · " + ("考试" if kind == "EXAM" else "上课") + f" · 共 {len(case.sessions)} 场"
    expected = {"操作人": record["actor"], "创建时间": record["createdAt"].replace("T", " "), "请求号": case.request}
    if case.index:
        expected["当前课次"] = case.sessions[case.index - 1]
        message += f"，当前第 {case.index} 场"
    if case.application:
        expected["申请号"] = case.application
    expect(dialog.get_by_role("status")).to_have_text(message)
    actual = dialog.locator("dt").evaluate_all("els=>Object.fromEntries(els.map(el=>[el.innerText,el.nextElementSibling.innerText]))")
    assert actual == expected and bounds(dialog)
    summary = dialog.locator("summary")
    expect(summary).to_have_text(f"全部课次编号（{len(case.sessions)}）")
    page.keyboard.press("Tab")
    expect(summary).to_be_focused()
    page.keyboard.press("Enter")
    items = dialog.locator("ol li")
    expect(items.last).to_be_visible()
    assert items.all_inner_texts() == list(case.sessions) and bounds(dialog)
    current = dialog.locator("ol li[aria-current=true]").all_inner_texts()
    assert current == ([case.sessions[case.index - 1]] if case.index else [])
    if len(case.sessions) == 100:
        page.keyboard.press("End")
        # Wait for Edge to finish scrolling before issuing the opposite navigation key.
        page.wait_for_function(
            "d => d.scrollHeight - d.scrollTop - d.clientHeight <= 1",
            arg=dialog.element_handle())
        expect(items.last).to_be_in_viewport(ratio=0.95, timeout=12000)
        page.keyboard.press("Home")
        expect(summary).to_be_in_viewport(timeout=12000)
    result.update(status=message, fields=list(expected), checkedIds=items.count(), currentMarked=bool(current),
                  lastVisible=len(case.sessions) == 100, action=action, type=kind)
    page.keyboard.press("Enter")
    expect(items.first).to_be_hidden()


def exercise(page, case, row, trigger, result, folder, prefix, capture):
    # snapshot is also used by the baseline runner. Avoid introducing a dependency on a CLI entry point.
    from __main__ import snapshot
    original = page.url
    tabs = tab_to(page, trigger)
    kind = "creationSession" if case.index else "creationApplication"
    key = case.sessions[case.index - 1] if case.index else case.application
    retry = case.key == "extra" and result["width"] == 320
    if retry:
        page.route("**/api/campus/history?*", lambda route: route.fulfill(status=503, json={}), times=1)
    response = history(page, kind, key)
    dialog = page.locator("dialog[data-creation-record][open]")
    expect(dialog).to_be_visible()
    close = dialog.get_by_role("button", name="关闭", exact=True)
    expect(close).to_be_focused()
    assert dialog.evaluate("el => el.matches(':modal')")
    if retry:
        assert response.status == 503
        expect(dialog.get_by_role("status")).to_contain_text("读取失败")
        result["fallback"] = capture(dialog, [], folder, prefix + "-retry")
        page.keyboard.press("Tab")
        expect(dialog.get_by_role("button", name="重试")).to_be_focused()
        response = history(page, kind, key)
        expect(close).to_be_focused()
    assert response.status == 200 and page.url == original
    records = response.json()["rows"]
    if case.key == "legacy":
        assert records == []
        expect(dialog.get_by_role("status")).to_contain_text("没有找到创建记录")
        assert not dialog.locator("dl,details").count()
        result.update(status="没有找到创建记录", checkedIds=0)
    else:
        assert len(records) == 1
        verify_details(page, dialog, case, records[0], result)
    assert bounds(dialog)
    masks = [dialog.locator("dd:not(:nth-of-type(2))")]
    result["dialog"] = capture(dialog, masks, folder, prefix + "-dialog")
    closing = "关闭" if case.key in ("exam", "legacy") else "Escape"
    if closing == "关闭":
        close.click()
    else:
        page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)
    expect(trigger).to_be_focused()
    expect(trigger).to_be_in_viewport()
    assert page.url == original and result["selection"] == snapshot(page, case)
    result.update(tabs=tabs, modal=True, focusReturned=True, selectionRestored=True, sameLocation=True,
                  close=closing, query=kind, matches=len(records), http=[503, 200] if retry else [200],
                  dialogFits=True)
