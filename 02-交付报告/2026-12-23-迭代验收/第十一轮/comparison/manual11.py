"""从 backend 执行 python -B -X utf8 路径/manual11.py --jar JAR --out 新目录 --sha256 SHA256。

Edge + 每条路径独立的 H2 进程。登录及题设用本地教学样本，操作使用实际页面。
"""
import argparse
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

sys.modules["_wmi"] = None
sys.dont_write_bytecode = True
TOOLS = Path("tools").resolve(strict=True)
sys.path.insert(0, str(TOOLS))

from playwright.sync_api import expect, sync_playwright
import local_test_server as server
from schedule_ui_test import button, login
from weekly_trial import ROOM, compare, package_digest, slots

VIEW = dict(width=1366, height=900)
MOBILE = dict(width=320, height=820)
COURSE = "JavaWeb 应用开发"
REASON = "四周实验课，请核对教室"
REJECT = "后三周上午有冲突，请重新核对。"
AMENDED = "四周实验课，时间与教室已核对。"
APPROVE = "已核对时间及教室，同意补课。"
ORIGIN = date(2027, 1, 4)
ANCHOR = date(2038, 1, 4)
DAYS = [(ANCHOR + timedelta(weeks=i)).isoformat() for i in range(4)]
ZONE = "[data-retry-weekly]"


def clock(start):
    return f"{start // 60:02}:{start % 60:02}"


def slot(week, start, end=None, course="crs_01"):
    return dict(courseId=course, roomId="rm_a", date=DAYS[week - 1],
                start=clock(start), end=clock(end or start + 90))


def busy(week, start, end):
    return slot(week, start, end, "crs_02")


ORIGINAL = [slot(i, 540) for i in range(1, 5)]
TARGET = [slot(i, m) for i, m in enumerate((540, 630, 840, 900), 1)]
COMMON = [busy(2, 540, 630), busy(3, 360, 840), busy(4, 360, 900)]
PAIRED = COMMON + [busy(1, 630, 990), busy(2, 720, 990)]


def dump(out, data):
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def shifted(original, target):
    changes = {"2026 秋季学期": "2037 秋季学期"}
    for value in ("2026-09-01", "2027-01-31", "2026-12-14", "2026-12-15", "2027-01-08"):
        shifted_day = date.fromisoformat(value) + (ANCHOR - ORIGIN)
        changes[f"'{value}'"] = f"'{shifted_day}'"
    raw = original.read_bytes()
    for token, replacement in changes.items():
        assert raw.count(token.encode()) == 1, token
        raw = raw.replace(token.encode(), replacement.encode())
    target.write_bytes(raw)
    return dict(changes=changes, fixture=package_digest(original), used=package_digest(target))


@contextmanager
def package(jar, out, data):
    server.assert_runtime_fixture_free(jar)
    old = server.FIXTURE
    with TemporaryDirectory(dir=out) as tmp:
        copied = Path(shutil.copyfile(jar, Path(tmp) / "app.jar"))
        assert package_digest(copied) == data["jarSha256"]
        try:
            server.FIXTURE = Path(tmp).resolve() / "fixture.sql"
            data["fixture"] = shifted(old, server.FIXTURE)
            yield copied.resolve()
            assert package_digest(copied) == package_digest(jar) == data["jarSha256"]
        finally:
            server.FIXTURE = old


class Trial:
    def __init__(self, browser, base, out, item):
        self.base, self.out, self.item = base, out, item
        self.mode = item["mode"]
        self.pages = {}
        self.phase = "setup"
        self.expected = {}
        self.approved = []
        item.update(controls=[], errors=[], audit=[], screenshots=[], ui=[], network=[], readback={})
        for name, user in (("teacher", "teacher01"), ("office", "admin01"), ("student", "s2026010101")):
            page = browser.new_page(viewport=VIEW, locale="zh-CN", timezone_id="Asia/Shanghai")
            page.set_default_timeout(12000)
            page.on("pageerror", lambda err, role=name: item["errors"].append([role, str(err)]))
            page.goto(base + "/#/login")
            login(page, (user, "123456"))
            self.pages[name] = page
        self.teacher, self.office, self.student = self.pages.values()

    def close(self):
        for page in self.pages.values():
            page.context.close()

    def api(self, path="schedule", data=None, method=None, role="office"):
        page = self.pages[role]
        method = method or ("GET" if data is None else "POST")
        result = page.request.fetch(self.base + "/api/" + path, method=method,
                                    headers=page.evaluate("Store.headers()"), data=data)
        self.item["controls"].append(dict(stage=self.phase, role=role, path=path,
                                          method=method, status=result.status, payload=data))
        assert result.ok, (path, result.status, result.text()[:160])
        return result.json()

    def setup(self, blocks):
        term = dict(termId="term_autumn", classId="", version=0, allowConflict=False,
                    requireApproval=True, creditLimit=None)
        self.api("academic/policies", term, "PUT")
        course = next(c for c in self.api(role="teacher")["courses"] if c["courseId"] == "crs_01")
        assert (course["teacher"], course["name"]) == ("李明", COURSE)
        assert next(c for c in self.api(role="student")["courses"] if c["courseId"] == "crs_01")["joined"]
        self.origin = dict(expectedRevision=course["revision"], expectedCode=course["code"])
        self.members = self.api("teacher/courses/crs_01/members", role="teacher")
        self.ids = sorted(m["studentId"] for m in self.members["members"])
        assert len(set(self.ids)) == len(self.ids) == 8 and "stu_0101" in self.ids
        before = self.api()["sessions"]
        assert not any(s["date"] in DAYS for s in before)
        self.parent = self.api("academic/requests", dict(kind="EXTRA", reason=REASON, courseId="crs_01",
                               slot=ORIGINAL[0], weeklyStarts=[540] * 4, **self.origin), role="teacher")["id"]
        self.api(f"academic/requests/{self.parent}/decision", dict(action="REJECT", version=1, note=REJECT))
        self.api("schedule/sessions", dict(kind="CLASS", rows=blocks))
        self.baseline = self.api()["sessions"]
        assert compare(before, self.baseline, sorted(blocks, key=lambda x: (x["date"], x["start"])))["savedCorrect"]
        self.expected[self.parent] = dict(status="REJECTED", reason=REASON, decision=REJECT, rows=ORIGINAL)
        self.item.update(parent=self.parent, memberIds=self.ids, baseline=self.baseline,
                         task=dict(term=term, offering=self.origin, occupied=blocks, original=ORIGINAL, goal=TARGET))
        self.teacher.goto(self.base + "/#/campus/requests?view=inbox&requestId=" + self.parent)
        record = self.teacher.locator(".ac-request")
        for word in (REASON, REJECT, "已驳回"):
            expect(record).to_contain_text(word)
        self.rows(record.locator("[data-weekly-request] li"), ORIGINAL)
        self.zone = self.teacher.locator(ZONE)
        expect(button(self.zone, "核对后重提")).to_be_enabled()
        self.audit()
        self.teacher.bring_to_front()
        self.item["start"] = {k: urlsplit(page.url).fragment for k, page in self.pages.items()}

    @staticmethod
    def rows(lines, rows):
        expect(lines).to_have_count(len(rows))
        for i, row in enumerate(rows):
            for value in (f"第 {i+1} 周", row["date"], row["start"] + "–" + row["end"], ROOM):
                expect(lines.nth(i)).to_contain_text(value)
        return lines.all_inner_texts()

    def audit(self, role="office"):
        view = self.api("academic?page=1", role=role)
        records = view["requests"]
        assert len(records) == view["page"]["total"] == len(self.expected)
        for key, want in self.expected.items():
            rec, = [r for r in records if r["request_id"] == key]
            for k in ("status", "reason", "decision", "retryOf"):
                assert rec.get(k) == want.get(k), (k, rec, want)
            assert (rec["actor_id"], rec["actor_role"], rec["course_id"], rec["kind"]) == (
                "t_01", "TEACHER", "crs_01", "EXTRA")
            assert slots([dict(s, courseId="crs_01") for s in rec["weeklySlots"]]) == want["rows"]
        current = self.api()["sessions"]
        delta = compare(self.baseline, current, self.approved)
        assert delta["savedCorrect"], delta
        self.item["audit"].append(dict(stage=self.phase, role=role, afterAction=len(self.item["ui"]), records=records,
                                       added=delta["added"], existingIntact=delta["originalIntact"]))
        return delta["added"]

    def shot(self, name, target=None, page=None):
        filename = self.mode + "-" + name + ".png"
        page = page or self.teacher
        page.wait_for_function("() => !document.documentElement.classList.contains('leaving-page')")
        (target or page).screenshot(path=self.out / filename)
        self.item["screenshots"].append(filename)
        return filename


    def narrow(self):
        page = self.teacher
        page.set_viewport_size(MOBILE)
        page.wait_for_function("""() => !document.documentElement.classList.contains('leaving-page')
            && !document.getAnimations().some(a => ['folio-enter','shan-requests'].includes(a.id)
            && a.playState === 'running')""")
        keys = self.item["keys"] = []
        steps = self.item["steps"] = []
        self.item["issues"] = []

        def press(key):
            keys.append(key)
            page.keyboard.press(key)

        def tab(target):
            for _ in range(80):
                if target.evaluate("el=>el===document.activeElement"):
                    return
                press("Tab")
            raise AssertionError(f"Tab未到达 {target}")

        def capture(label, control):
            step = control.evaluate(MEASURE)
            step.update(name=label, throughKey=len(keys), shot=self.shot(label))
            steps.append(step)
            checks = ("focus", "focusVisible", "noOverflow", "inside", "outlineInside", "hit9", "toastClear")
            issues = [k for k in checks if not step[k]]
            if step["interactive"] and min(step["width"], step["height"]) < 24:
                issues.append("under24px")
            if issues:
                self.item["issues"].append([label, issues])
            print(label, step["width"], step["height"], issues or "OK", flush=True)

        panel = self.zone
        trigger = button(panel, "核对后重提")
        adjust = button(panel, "手动调整时段")
        third, fourth = [panel.locator(f'[name=week{i}]') for i in (2, 3)]
        check = button(panel, "核对调整结果")
        back = button(panel, "返回")
        memo = panel.locator("textarea")
        send = button(panel, "确认重新送审")
        cancel = button(panel, "取消")
        edit = button(panel, "修改手动时段")
        self.phase = "keyboard"
        tab(trigger)
        press("Enter")
        expect(adjust).to_be_visible()
        expect(trigger).to_be_focused()
        capture("01-trigger", trigger)
        tab(adjust)
        capture("02-adjust", adjust)
        press("Enter")
        expect(third).to_be_focused()
        capture("03-week3", third)
        for key in "1400":
            press(key)
        expect(third).to_have_value("14:00")
        tab(fourth)
        capture("04-week4", fourth)
        for key in "1500":
            press(key)
        expect(fourth).to_have_value("15:00")
        tab(check)
        capture("05-check", check)
        tab(back)
        capture("06-back", back)
        press("Shift+Tab")
        expect(check).to_be_focused()
        press("Enter")
        heading = panel.locator("h3")
        expect(heading).to_be_focused()
        capture("07-heading", heading)
        self.rows(panel.locator("[data-retry-preview] li"), TARGET)
        tab(memo)
        capture('08a-focus', memo)
        press("Control+a")
        keys.append("insert_text " + AMENDED)
        page.keyboard.insert_text(AMENDED)
        capture("08-reason", memo)
        page.wait_for_timeout(650)
        capture('08b-settled', memo)
        tab(send)
        capture("09-send", send)
        tab(cancel)
        capture("10-cancel", cancel)
        tab(edit)
        capture("11-edit", edit)
        press("Enter")
        expect(third).to_be_focused()
        expect(third).to_have_value("14:00")
        expect(fourth).to_have_value("15:00")
        capture("12-retained", third)
        tab(check)
        press("Enter")
        expect(heading).to_be_focused()
        expect(memo).to_have_value(AMENDED)
        self.rows(panel.locator("[data-retry-preview] li"), TARGET)
        self.audit()
        tab(send)
        with page.expect_response("**/api/academic/requests") as sent:
            press("Enter")
        record = sent.value
        assert record.ok and record.request.post_data_json["retryOf"] == self.parent
        assert record.json()["status"] == "OFFICE"
        rid = record.json()["id"]
        self.expected[rid] = dict(status="OFFICE", reason=AMENDED, rows=TARGET, retryOf=self.parent)
        link = panel.get_by_role("link", name="查看新申请", exact=True)
        expect(link).to_be_focused()
        capture("13-receipt", link)
        press("Enter")
        expect(page.locator(".ac-request")).to_contain_text("待教务审核")
        assert page.url.endswith("requestId=" + rid)
        self.rows(page.locator("[data-weekly-request] li"), TARGET)
        self.audit()
        assert not self.item["errors"]



    def observe(self):
        self.pending = {}
        self.responses = []
        self.phase = "teacher"

        def request(role, req):
            url = urlsplit(req.url)
            if not url.path.startswith(("/api/academic", "/api/schedule")):
                return
            rec = dict(phase=self.phase, role=role, method=req.method, path=url.path,
                       query=url.query, status=None, action=len(self.item["ui"]))
            if req.method == "POST":
                rec["payload"] = req.post_data_json
            self.pending[req] = rec
            self.item["network"].append(rec)

        def response(resp):
            rec = self.pending.pop(resp.request, None)
            if rec is not None:
                rec["status"] = resp.status
                if rec["method"] == "POST":
                    self.responses.append((rec, resp))

        for role, page in self.pages.items():
            page.on("request", lambda req, name=role: request(name, req))
            page.on("response", response)

    def flush(self):
        while self.responses:
            rec, resp = self.responses.pop(0)
            rec["result"] = resp.json()
            assert resp.ok, rec
            if rec["path"] == "/api/schedule/sessions":
                assert rec["payload"]["preview"] and not rec["result"]["saved"]
            if rec["path"] == "/api/schedule/suggestions":
                assert rec["result"]["approvalRequired"]
        assert not self.pending and not self.item["errors"]
        assert all(ev["status"] == 200 for ev in self.item["network"])

    def act(self, name, fn, *args):
        action = dict(phase=self.phase, n=len(self.item["ui"]) + 1, action=name, completed=False)
        self.item["ui"].append(action)
        fn(*args)
        action["completed"] = True

    def open_table(self, page):
        self.act("打开课表", page.goto, self.base + "/#/campus/timetable")
        expect(page.locator(".edu[data-area=timetable] .sc-view")).to_be_visible()

    def from_scratch(self, week, weeks, start):
        page = self.teacher
        if week == 1:
            self.open_table(page)
        self.act("新增安排", button(page, "新增安排").click)
        panel = page.locator(".sc-editor")
        defaults = {}
        for key, value in dict(slot(week, start), weeks=str(weeks)).items():
            field = panel.locator(f"[name={key}]")
            defaults[key] = field.input_value()
            if defaults[key] != value:
                fn = field.select_option if key in ("courseId", "roomId") else field.fill
                self.act(f"填写 {key}={value}", fn, value)
            expect(field).to_have_value(value)
        self.item.setdefault("defaults", []).append(defaults)
        with page.expect_response("**/api/schedule/suggestions") as found:
            self.act("查找可用时段", button(panel, "查找可用时段").click)
        plan = found.value.json()
        assert plan["weeks"] == weeks
        expect(panel.locator("[data-slots] .slot-summary").first).to_be_visible()
        if self.mode == "probe":
            assert plan["conflictWeeks"] == [2, 3, 4] and plan["availableStarts"] == 0
            status = panel.locator("[data-flex]")
            expect(status).to_contain_text("没有可用时段")
            for num in (3, 4):
                expect(status).to_contain_text(f"第 {num} 周（{DAYS[num-1]}）")
            expect(button(panel, "采用分周方案")).to_have_count(0)
            expect(button(panel, "提交教务审批")).to_have_count(0)
            expect(button(panel, "保存安排")).to_be_disabled()
            self.item["blocked"] = status.inner_text()
            self.shot("no-solution", panel.locator("[data-slots]"))
            self.audit()
            return None

        wanted = TARGET[week-1:week-1+weeks]
        plan_button = button(panel, "采用分周方案")
        if plan_button.count():
            self.act("采用分周方案", plan_button.click)
        else:
            start = wanted[-1]["start"]
            option = panel.locator("button[data-slot]").filter(has_text=start).filter(has_text=ROOM)
            if not option.count():
                self.act("原教室", button(panel, "原教室").click)
            self.act("采用原教室 " + start, option.click)
            self.act("仅调整冲突周", button(panel, "仅调整冲突周").click)
        preview = self.rows(panel.locator("[data-week-preview] li"), wanted)
        self.item.setdefault("preview", []).append(preview)
        self.shot(f"plan{week}", panel.locator("[data-slots]"))
        with page.expect_response("**/api/schedule/sessions") as checked:
            self.act("生成教务清单", button(panel, "生成教务清单").click)
        assert checked.value.json()["approvalRows"] == list(range(1, weeks + 1))
        assert not checked.value.json()["conflicts"]
        assert checked.value.request.post_data_json["rows"] == wanted
        target = panel.locator("[data-online]")
        expect(target.locator("textarea")).to_have_value("")
        return self.submit(target, wanted, retry=False)

    def from_receipt(self):
        panel = self.zone
        self.act("核对后重提", button(panel, "核对后重提").click)
        adjust = button(panel, "手动调整时段")
        expect(adjust).to_be_visible()
        for num in (3, 4):
            expect(panel).to_contain_text(f"第 {num} 周（{DAYS[num-1]}）")
        self.item["blocked"] = panel.inner_text()
        self.act("手动调整时段", adjust.click)
        fields = panel.locator("input[type=time]")
        expect(fields).to_have_count(2)
        for i, field in enumerate(fields.all(), 2):
            expect(field).to_have_value("")
            start = TARGET[i]["start"]
            self.act(f"第 {i+1} 周 {start}", field.fill, start)
        self.shot("filled", panel)
        self.act("核对调整结果", button(panel, "核对调整结果").click)
        self.item["preview"] = [self.rows(panel.locator("[data-retry-preview] li"), TARGET)]
        expect(panel.locator("textarea")).to_have_value(REASON)
        return self.submit(panel, TARGET, retry=True)

    def submit(self, panel, rows, retry):
        page = self.teacher
        label = "确认重新送审" if retry else "提交教务审批"
        self.flush()
        self.audit()
        self.act("填写申请理由", panel.locator("textarea").fill, AMENDED)
        if retry:
            self.shot("preview", panel)
        with page.expect_response("**/api/academic/requests") as sent:
            self.act(label, button(panel, label).click)
        response = sent.value
        body = dict(kind="EXTRA", courseId="crs_01", reason=AMENDED, slot=rows[0],
                    weeklyStarts=[sum(int(part)*n for part, n in zip(r["start"].split(":"), (60, 1)))
                                  for r in rows], **self.origin)
        expected = dict(status="OFFICE", reason=AMENDED, rows=rows)
        if retry:
            expected["retryOf"] = body["retryOf"] = self.parent
        assert response.ok and response.request.post_data_json == body
        assert response.json()["status"] == "OFFICE"
        rid = response.json()["id"]
        assert rid not in self.expected
        self.expected[rid] = expected
        expect(panel).to_contain_text("已提交")
        expect(panel.locator("a")).to_have_js_property("href", self.base + "/#/campus/requests?view=inbox&requestId=" + rid)
        self.flush()
        self.audit()
        return rid

    def approve(self, requests):
        page = self.office
        self.phase = "office"
        page.bring_to_front()
        self.act("打开申请审核", page.goto, self.base + "/#/campus/requests?view=inbox")
        for i, rid in enumerate(requests, 1):
            receipt = self.expected[rid]
            card = page.locator(".ac-request").filter(has_text=AMENDED).filter(has_text=receipt["rows"][0]["date"])
            expect(card).to_have_count(1)
            for word in ("待教务审核", "李明", "crs_01", COURSE):
                expect(card).to_contain_text(word)
            lines = self.rows(card.locator("[data-weekly-request] li"), receipt["rows"])
            source = card.locator("[data-retry-source]")
            if "retryOf" in receipt:
                expect(source).to_have_attribute("href", "#/campus/requests?view=inbox&requestId=" + self.parent)
            else:
                expect(source).to_have_count(0)
            self.item.setdefault("review", []).append(lines)
            self.act("填写办理意见", card.locator("[name=note]").fill, APPROVE)
            self.shot(f"review{i}", card, page)
            with page.expect_response(f"**/api/academic/requests/{rid}/decision") as reply:
                self.act("通过", button(card, "通过").click)
            assert reply.value.ok and reply.value.json()["status"] == "APPROVED"
            assert reply.value.request.post_data_json == dict(action="APPROVE", version=1, note=APPROVE)
            receipt.update(status="APPROVED", decision=APPROVE)
            self.approved.extend(receipt["rows"])
            expect(card).to_contain_text("已通过")
            expect(card).to_contain_text(APPROVE)
            self.flush()
            self.audit()
        assert self.approved == TARGET
        added = self.audit("teacher")
        assert self.api("teacher/courses/crs_01/members", role="teacher") == self.members
        for entry in added:
            attendance = self.api("schedule/attendance/" + entry["sessionId"], role="teacher")
            ids = sorted(s["studentId"] for s in attendance["students"])
            assert ids == self.ids and not attendance["rollTaken"]
            self.item.setdefault("attendance", []).append(dict(date=entry["date"], session=entry["sessionId"], ids=ids))

    def readback(self):
        for name in ("teacher", "student"):
            self.phase = name + "-readback"
            page = self.pages[name]
            page.bring_to_front()
            if not page.url.endswith("#/campus/timetable"):
                self.open_table(page)
            with page.expect_response("**/api/schedule") as fetched:
                self.act("刷新课表", page.reload)
            actual = slots(s for s in fetched.value.json()["sessions"]
                           if s["date"] in DAYS and s["courseId"] == "crs_01")
            assert actual == TARGET
            rec = self.item["readback"][name] = dict(rows=actual, visible=[])
            for i, value in enumerate(TARGET):
                day = value["date"]
                self.act("核对 " + day, page.locator(f'[data-date="{day}"]').click)
                line = page.locator("[data-list] tr").filter(has_text=day).filter(has_text=COURSE)
                expect(line).to_have_count(1)
                for word in (value["start"] + "–" + value["end"], ROOM, "李明"):
                    expect(line).to_contain_text(word)
                rec["visible"].append(line.inner_text())
                if i == 3:
                    self.shot(name + "-readback", page.locator("[data-list]"), page)
            self.flush()

    def execute(self):
        self.observe()
        if self.mode == "keys":
            self.narrow()
        elif self.mode == "probe":
            self.from_scratch(1, 4, 540)
        else:
            if self.mode.endswith("retry"):
                requests = [self.from_receipt()]
            elif self.mode == "common-split":
                requests = [self.from_scratch(1, 2, 540), self.from_scratch(3, 2, 840)]
            else:
                assert self.mode == "paired-new"
                requests = [self.from_scratch(1, 4, 720)]
            self.approve(requests)
            self.readback()
        self.flush()

MEASURE = """el => {
  const root = document.documentElement, body = document.querySelector('.body')
  const r = el.getBoundingClientRect(), s = getComputedStyle(el), v = body.getBoundingClientRect()
  const ring = Math.max(0,parseFloat(s.outlineWidth)+parseFloat(s.outlineOffset))
  const left = Math.max(0,v.left + body.clientLeft), top = Math.max(0,v.top + body.clientTop)
  const right = Math.min(innerWidth,v.left + body.clientLeft + body.clientWidth)
  const bottom = Math.min(innerHeight,v.top + body.clientTop + body.clientHeight)
  const inside = pad => r.x >= left+pad && r.y >= top+pad && r.right <= right-pad && r.bottom <= bottom-pad
  const toast = [...document.querySelectorAll('#toast-host .toast')].map(n => {
    const t = n.getBoundingClientRect()
    const dx = Math.max(0,Math.min(t.right,r.right+ring)-Math.max(t.left,r.x-ring))
    const dy = Math.max(0,Math.min(t.bottom,r.bottom+ring)-Math.max(t.top,r.y-ring))
    return {text:n.innerText,overlap:dx*dy,opacity:getComputedStyle(n).opacity}
  })
  const points = [.1,.5,.9]
  const hits = points.flatMap(x => points.map(y => {
    const here = document.elementFromPoint(r.x+x*r.width, r.y+y*r.height)
    return el.contains(here) ? true : here?.tagName || false
  }))
  return {tag:el.tagName, text:el.labels?.[0]?.innerText||el.innerText, value:el.value,
          focus:el===document.activeElement,focusVisible:el.matches(':focus-visible'),interactive:el.matches('button,a,input,textarea'),
          outline:s.outline,ring,viewport:[innerWidth,innerHeight],clientArea:{left,top,right,bottom},
          x:r.x,y:r.y,width:r.width,height:r.height,inside:inside(0),outlineInside:inside(ring),
          noOverflow:root.scrollWidth<=innerWidth && body.scrollWidth<=body.clientWidth,
          hit9:hits.every(hit=>hit===true),hits,toast,toastClear:toast.every(n=>!n.overlap)}
}"""


MODES = ("common-split", "common-retry", "paired-new", "paired-retry", "probe", "keys")


def summary(item):
    result = {}
    for phase in ("teacher", "office", "teacher-readback", "student-readback", "save", "all"):
        labels = ["teacher", "office"] if phase == "save" else [phase]
        actions = [s for s in item["ui"] if phase == "all" or s["phase"] in labels]
        events = [e for e in item["network"] if phase == "all" or e["phase"] in labels]
        result[phase] = dict(actions=len(actions), requests=len(events),
                             posts=sum(e["method"] == "POST" for e in events))
    return result


def main():
    if not __debug__:
        raise RuntimeError("需启用断言")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jar", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--sha256", type=str.lower, required=True)
    parser.add_argument("--mode", nargs="+", choices=MODES, default=MODES)
    args = parser.parse_args()
    jar = args.jar.resolve(strict=True)
    assert package_digest(jar) == args.sha256
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    data = dict(jarSha256=args.sha256, scriptSha256=package_digest(Path(__file__)),
                utc=datetime.now(timezone.utc).isoformat(), humanAttempts=0, humanMinutes=None,
                viewport=VIEW, keyboardViewport=MOBILE, results={}, complete=False)
    with package(jar, out, data) as copied, sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=True)
        data["edge"] = browser.version
        expect.set_options(timeout=9000)
        try:
            for mode in args.mode:
                print("START", mode, flush=True)
                item = dict(mode=mode, passed=False)
                try:
                    with server.test_server(jar=copied, verification_fixture=True) as base:
                        t = Trial(browser, base, out, item)
                        try:
                            t.setup(PAIRED if mode.startswith("paired-") else COMMON)
                            t.execute()
                            if mode != "keys":
                                item["totals"] = summary(item)
                                print(mode, item["totals"], flush=True)
                            item["passed"] = not item.get("issues")
                        except BaseException:
                            for role, page in t.pages.items():
                                page.screenshot(path=out / (mode + "-error-" + role + ".png"))
                            raise
                        finally:
                            t.close()
                finally:
                    dump(out / (mode + ".json"), item)
                    data["results"][mode] = dict(passed=item["passed"], totals=item.get("totals"),
                                                 issues=item.get("issues"), sha256=package_digest(out / (mode + ".json")))
                    dump(out / "manual.json", data)
        finally:
            browser.close()
    data["complete"] = set(args.mode) == set(MODES)
    data["passed"] = all(r["passed"] for r in data["results"].values())
    dump(out / "manual.json", data)
    return int(not data["passed"])


if __name__ == "__main__":
    raise SystemExit(main())
