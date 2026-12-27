"""Test actual keyboard movement from the last schedule field to and beyond rejection."""
import json
from pathlib import Path
import sys

sys.modules["_wmi"] = None
sys.path.insert(0, str(Path("tools").resolve()))
from local_test_server import test_server, assert_runtime_fixture_free
from playwright.sync_api import sync_playwright, expect
from page_evidence import package_digest
from schedule_ui_test import button, visit, login


def checked_focus(locator, page):
    expect(locator).to_be_focused()
    expect(locator).to_be_in_viewport(ratio=1)
    data = locator.evaluate("""el => {
      const r=el.getBoundingClientRect()
      return {width:r.width,height:r.height,focused:document.activeElement === el,
        hit:el.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2)),
        noOverflow:document.documentElement.scrollWidth <= innerWidth}
    }""")
    assert data['focused'] and data['hit'] and data['noOverflow']
    assert data['width'] >= 24 and data['height'] >= 24
    return data


def main():
    if not __debug__:
        raise RuntimeError("Assertion mode required")
    jar = Path(sys.argv[1]).resolve(strict=True)
    out = Path(sys.argv[2])
    out.mkdir(exist_ok=False, parents=True)
    assert_runtime_fixture_free(jar)
    digest = package_digest(jar)
    report = dict(sha256=digest, width=320, scenarios=[])
    with test_server(verification_fixture=True, jar=jar) as base, sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge")
        report['browser'] = browser.version
        admin, teacher = (browser.new_page(viewport=dict(width=1366,height=900)) for _ in range(2))
        for user, name in [(admin,'admin01'),(teacher,'teacher01')]:
            user.set_default_timeout(10000)
            user.goto(base + "/#/login")
            login(user, (name, '123456'))

        def api(method,path,body=None):
            reply = admin.request.fetch(base+'/api/'+path, method=method, data=body,
                                        headers=admin.evaluate("Store.headers()"))
            assert reply.ok, (path,reply.status)
            return reply.json()

        term = api("POST","campus/terms", dict(title="审批键盘核对",start="2098-01-01",end="2098-12-31"))["termId"]
        course = api("POST","campus/offerings", dict(termId=term,code="KB-01",name="教务流程",
                     teacherId="t_01",credits=2,capacity=12))["courseId"]
        api("PUT", "academic/policies", dict(termId=term, classId="", version=0, creditLimit=None,
            allowConflict=False,requireApproval=True))
        teacher.set_viewport_size(dict(width=320,height=820))
        previous = api("GET","schedule")["sessions"]
        for weeks in [1,3]:
            visit(teacher,base,"timetable")
            button(teacher,"新增安排").click()
            editor=teacher.locator(".sc-editor")
            editor.locator("[name=courseId]").select_option(course)
            editor.locator("[name=roomId]").select_option("rm_a")
            editor.locator("[name=date]").fill("2098-10-09")
            field=editor.locator("[name=weeks]")
            field.fill(str(weeks))
            expect(field).to_be_focused()
            keys = ["Tab","Tab","Enter"]
            teacher.keyboard.press("Tab")
            expect(button(editor,"查找可用时段")).to_be_focused()
            teacher.keyboard.press("Tab")
            expect(button(editor,"保存安排")).to_be_focused()
            with teacher.expect_response("**/api/schedule/sessions") as denied:
                teacher.keyboard.press("Enter")
            assert denied.value.status==409 and denied.value.json()["error"]=="APPROVAL_REQUIRED"
            note=editor.locator("[data-approval]")
            expect(note).to_contain_text("需教务审批")
            anchor=note.get_by_role("link")
            expect(anchor).to_have_count(int(weeks==1))
            focus=anchor if weeks==1 else button(editor,"生成教务清单")
            metrics=checked_focus(focus,teacher)
            teacher.screenshot(path=out/f"week-{weeks}.png",animations='disabled')
            record=dict(weeks=weeks,keys=keys,target="link" if weeks==1 else "generate",http=409,metrics=metrics)
            if weeks==1:
                with teacher.expect_popup() as popup:
                    teacher.keyboard.press("Enter")
                keys.append("Enter")
                form=popup.value.locator('[data-desk="apply"] .ac-form')
                expect(form.locator("[name=date]")).to_have_value("2098-10-09")
                expect(form.locator("[name=courseId]")).to_have_value(course)
                popup.value.close()
                teacher.bring_to_front()
                record['prefilled']=True
            else:
                expect(note).to_contain_text("多周课表请交教务统一安排")
            teacher.keyboard.press("Tab")
            keys.append("Tab")
            expect(button(editor,"取消")).to_be_focused()
            teacher.keyboard.press("Enter")
            keys.append("Enter")
            expect(editor).to_have_count(0)
            assert previous == api("GET","schedule")["sessions"]
            assert not api("GET","academic")["requests"]
            record.update(scheduleUnchanged=True,requests=0)
            report['scenarios'].append(record)
        browser.close()
    assert package_digest(jar)==digest
    (out/'focus.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf8')
    print("PASS 320px, single and weekly, original sessions unchanged")


if __name__=='__main__':
    main()
