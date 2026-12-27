"""Compare S04 name errors and S05 on a disposable local teaching database."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

from playwright.sync_api import expect, sync_playwright

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path("tools").resolve()))
import e2e_test
from local_test_server import FIXTURE, assert_runtime_fixture_free, test_server


DUPLICATE = "复验甲班"
ORIGINAL = "复验乙班"
RENAMED = "复验丙班"
BLANK = "班级名称不能为空"
TAKEN = "该班级名称已存在"
OLD = "00be90dd5637fc44736aed17a8a5f39936637ca1718e625ab8a4e6062e4829b5"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def api_cases(call, directory, saved, path, method, before):
    records = []
    for label, body in [
        ("empty", {"name": ""}), ("spaces", {"name": "   "}),
        ("ideographic", {"name": "\u3000"}), ("duplicate", {"name": DUPLICATE}),
        ("missing", {}), ("null", {"name": None}),
    ]:
        print(method, label, flush=True)
        # R17 accepts U+3000. Verify that the write really occurred, then undo
        # only this synthetic change before checking the next input.
        if before and label == "ideographic":
            status = 201 if method == "POST" else 200
            accepted = call(method, path, status, body)
            current = directory()
            key = accepted["classId"]
            assert accepted["name"] == body["name"]
            expected = [r for r in saved if r["classId"] != key]
            assert [r for r in current if r["classId"] != key] == expected
            changed, = [r for r in current if r["classId"] == key]
            assert changed["name"] == body["name"]
            if method == "POST":
                assert len(current) == len(saved) + 1
                assert call("DELETE", "/" + key)["deleted"] is True
            else:
                assert len(current) == len(saved) and "/" + key == path
                call("PATCH", path, 200, {"name": RENAMED})
            assert directory() == saved
            records.append(dict(case=label, status=status, directoryUnchanged=False,
                                readback="U+3000", restored=True))
            continue
        blank = label in ("empty", "spaces", "ideographic")
        status = 400 if label in ("missing", "null") or (blank and before) else 409
        res = call(method, path, status, body)
        assert res["code"] == status
        fields = res.get("fieldErrors", [])
        if status == 400:
            assert res["error"] == "VALIDATION_FAILED"
            assert len(fields) == 1 and fields[0]["field"] == "name"
        else:
            assert res["error"] == "NAME_TAKEN"
            assert res["message"] == (BLANK if blank else TAKEN)
            if not before:
                assert fields == [{"field": "name", "reason": res["message"]}]
        assert directory() == saved
        records.append(dict(case=label, status=status, error=res["error"], message=res["message"],
                            fieldErrors=fields, directoryUnchanged=True))
    return records


def form_rejection(page, url, method, label, folder, before):
    empty = label == "blank"
    value = "\u3000" if empty else DUPLICATE
    message = BLANK if empty else TAKEN
    page.click("#new-class-side" if method == "POST" else "#rename-class")
    field = page.locator("#cls-name")
    error = page.locator("#cls-err")
    expect(field).to_have_value("" if method == "POST" else RENAMED)
    field.fill(value)
    writes = []

    def watch(req):
        if "/api/classes" in req.url and req.method in ("POST", "PATCH", "DELETE", "PUT"):
            writes.append(req)

    page.on("request", watch)
    try:
        if empty:
            page.click("#cls-ok")
        else:
            with page.expect_response(lambda res: res.url == url and res.request.method == method) as sent:
                page.click("#cls-ok")
            assert sent.value.status == 409 and sent.value.json()["error"] == "NAME_TAKEN"
            assert sent.value.request.post_data_json == {"name": DUPLICATE}
        expect(error).to_be_visible()
        expect(error).to_have_text(message)
        expect(field).to_have_value(value)
        expect(field).to_be_editable()
        if not before:
            expect(field).to_be_focused()
            expect(field).to_have_attribute("aria-invalid", "true")
            expect(field).to_have_attribute("aria-describedby", "cls-err")
        focus = page.evaluate("document.activeElement.id || document.activeElement.tagName")
        invalid = field.get_attribute("aria-invalid")
        described = field.get_attribute("aria-describedby")
        filename = f"{method.lower()}-{label}.png"
        page.locator("dialog[open] .modal").screenshot(path=folder / filename, animations="disabled")
        page.click("#cls-cancel")
        expect(field).to_be_hidden()
        assert [r.method for r in writes] == ([] if empty else [method])
        return dict(case=label, message=message, focus=focus, ariaInvalid=invalid,
                    ariaDescribedBy=described, writes=len(writes),
                    status=None if empty else sent.value.status, shot=filename)
    finally:
        page.remove_listener("request", watch)


def exercise(page, base, folder, before):
    url = base + "/api/classes"
    headers = page.evaluate("Store.headers()")

    def call(method, suffix="", status=200, data=None):
        response = page.request.fetch(url + suffix, method=method, data=data, headers=headers)
        assert response.status == status, (method, status, response.status)
        return response.json()

    def directory():
        return sorted(call("GET")["items"], key=lambda row: row["classId"])

    initial = directory()
    sibling = call("POST", "", 201, {"name": DUPLICATE})["classId"]
    created = call("POST", "", 201, {"name": ORIGINAL})
    assert created["name"] == ORIGINAL and created["classId"] != sibling
    target = created["classId"]
    path = "/" + target
    renamed = call("PATCH", path, 200, {"name": RENAMED})
    assert renamed["classId"] == target and renamed["name"] == RENAMED
    saved = directory()
    assert len(saved) == len(initial) + 2
    names = {r["classId"]: r["name"] for r in saved}
    assert names[target] == RENAMED and names[sibling] == DUPLICATE

    api = {method: api_cases(call, directory, saved, suffix, method, before)
           for method, suffix in (("POST", ""), ("PATCH", path))}
    print("S04 API 12 readbacks", flush=True)
    page.goto(base + "/#/teacher/classes")
    page.locator(f'[data-class="{target}"]').click()
    forms = {}
    for method, suffix in (("POST", ""), ("PATCH", path)):
        forms[method] = []
        for label in ("blank", "duplicate"):
            forms[method].append(form_rejection(page, url + suffix, method, label, folder, before))
            assert directory() == saved
    print("S04 UI four rejection readbacks", flush=True)
    assert call("DELETE", path)["deleted"] is True
    removed = directory()
    assert removed == [r for r in saved if r["classId"] != target]
    missing = call("PATCH", path, 404, {"name": "撤销后改名"})
    assert missing["error"] == "NOT_FOUND" and missing["message"] == "该班级已被删除"
    assert directory() == removed
    assert call("DELETE", "/" + sibling)["deleted"] is True
    assert directory() == initial
    return dict(S04=dict(sameId=True, api=api, forms=forms, uiDirectoryUnchanged=True),
                S05=dict(status=404, error=missing["error"], message=missing["message"],
                         directoryUnchanged=True), restored=True)


def main():
    if not __debug__:
        raise RuntimeError("Do not use -O")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("jar", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--before", action="store_true", help="Require the archived R17 JAR")
    args = parser.parse_args()
    jar = args.jar.resolve(strict=True)
    folder = args.output.resolve()
    assert_runtime_fixture_free(jar)
    record = dict(jar=digest(jar), fixture=digest(FIXTURE), before=args.before)
    assert record["jar"] == (OLD if args.before else "e4adc123fb8d4344c69256db367d1224e396a5c92ffff48b5a0ebb52204a9852")
    folder.mkdir(parents=True, exist_ok=False)
    with test_server(jar=jar, verification_fixture=True) as base, sync_playwright() as pw:
        e2e_test.BASE = base
        browser = pw.chromium.launch(channel="msedge")
        record["edge"] = browser.version
        page = browser.new_page(viewport={"width": 1366, "height": 970}, reduced_motion="reduce")
        e2e_test.login(page, e2e_test.TEACHER)
        record.update(exercise(page, base, folder, args.before))
        browser.close()
    assert digest(jar) == record["jar"] and digest(FIXTURE) == record["fixture"]
    record["shots"] = {p.name: digest(p) for p in sorted(folder.glob("*.png"))}
    assert len(record["shots"]) == 4
    (folder / "results.json").write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", "utf8")
    print("PASS", "R17 comparison" if args.before else "S04 and S05", record["jar"])


if __name__ == "__main__":
    main()
