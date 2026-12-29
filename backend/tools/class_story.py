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
    elif status == 409:
        assert result.value.json()["error"] == "STALE_VERSION"
    return body["version"]


def studentView(p, hidden):
    row = p.locator(".student-courses tbody tr").filter(has_text="JAVA2026A")
    expect(row).to_have_count(1)
    expect(row.locator(".chip")).to_have_text("未公布" if hidden else "未通过")
    expect(row.locator(".result-number")).to_have_text("—" if hidden else "0.0")
    expect(p.locator(".rail")).to_be_hidden()
    assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
    return row


def publish_and_check(a, note, snap):
    a.click("#ws-confirm")
    # Observe the first two rows from the first locked frame through the
    # entire normal lifetime of a publication notice, including its fade.
    a.evaluate("""() => {
      const sample = window.publicationSample = {frames:0, covered:0, clipped:0, lostIdentity:0};
      const inspect=window.inspectPublication = (table,index=0,count=2) => {
        const rows=[...table.querySelectorAll('tbody tr[data-row]')].slice(index,index+count);
        if (rows.length !== count) return {lostIdentity:true};
        const cells=rows.flatMap(row=>[row.querySelector('.expand-score'),row.querySelector('.score-box')]);
        if (cells.some(e=>!e)) return {clipped:true};
        const rects=cells.map(e=>e.getBoundingClientRect());
        const footer=document.querySelector('.footbar')?.getBoundingClientRect().top ?? innerHeight;
        const top=document.querySelector('.topbar')?.getBoundingClientRect().bottom ?? 0;
        const clipped=rects.some(b=>b.width<=0 || b.height<=0 || b.top<top-.5 || b.bottom>footer+.5 || b.left<0 || b.right>innerWidth);
        const lostIdentity=rows.some(row=>{
          const label=row.querySelector('.locked-number');
          if (!label || !label.innerText.trim() || label.innerText.trim()!==row.querySelector('td.mono')?.textContent.trim()) return true;
          const range=document.createRange();
          range.selectNodeContents(label);
          const text=range.getBoundingClientRect();
          if (text.width<=0 || text.height<=0 || range.getClientRects().length!==1) return true;
          for(const host of [label,label.closest('button'),label.closest('td')]) {
            const b=host.getBoundingClientRect();
            if (text.left<b.left-.75 || text.right>b.right+.75 || text.top<b.top-2 || text.bottom>b.bottom+2) return true;
          }
          return false;
        });
        const covered=[...document.querySelectorAll('#toast-host .toast')].some(el=>{
          const box=el.getBoundingClientRect();
          return box.width>0 && box.height>0 && rects.some(b=>
            b.left<box.right && b.right>box.left && b.top<box.bottom && b.bottom>box.top);
        });
        return {covered,clipped,lostIdentity};
      };
      function tick(now) {
        const table=document.querySelector('#score-table.is-locked');
        if (!table) {requestAnimationFrame(tick); return;}
        sample.first ??= now;
        sample.frames++;
        const result=inspect(table);
        for (const key of ['covered','clipped','lostIdentity']) if (result[key]) sample[key]++;
        sample.durationMs=now-sample.first;
        if (sample.durationMs>=2800) sample.done=true;
        else requestAnimationFrame(tick);
      }
      requestAnimationFrame(tick);
    }""")

    with a.expect_response(
        lambda r: "/confirm?version=" in r.url and r.request.method == "POST"
    ) as sent:
        a.click("#publish-now")
    assert sent.value.ok and sent.value.json()["locked"]
    expect(a.locator(".published-notice")).to_contain_text("永久只读")
    expect(a.locator(".published-actions a")).to_have_count(0)
    snap(a, "06-locked")
    a.wait_for_function("window.publicationSample.done || window.publicationSample.error")
    record = a.evaluate("window.publicationSample")
    note("公布后名册遮挡与学号显示", receipt=record)
    assert record.get("done") and "error" not in record
    controls = a.evaluate("""() => {
      const table=document.querySelector('#score-table.is-locked');
      const label=table.querySelectorAll('.locked-number')[1];
      const style=label.getAttribute('style');
      const host=document.querySelector('#toast-host');
      const notes=[document.createElement('div'),document.createElement('div')];
      try {
        const b=label.getBoundingClientRect();
        label.style.cssText='display:block!important;overflow:hidden!important;width:4ch!important;max-width:4ch!important';
        const cropped=inspectPublication(table).lostIdentity;
        label.style.cssText=style||'';
        notes.forEach((el,i)=>{
          el.className='toast';
          el.style.cssText='position:fixed!important;animation:none!important;transform:none!important;inset:auto!important;'+
            'top:'+(i?b.top:0)+'px!important;left:'+b.x+'px!important;width:20px!important;height:10px!important';
          host.append(el);
        });
        return {cropped,secondNotice:inspectPublication(table).covered};
      } finally {
        for (const el of notes) el.remove();
        if (style===null) label.removeAttribute('style'); else label.setAttribute('style',style);
      }
    }""")
    note("合成反例，仅变更当前页面布局", **controls)
    assert controls == {"cropped": True, "secondNotice": True}, controls
    assert record["covered"] == 0 and record["clipped"] == 0 and record["lostIdentity"] == 0, record
    # Inspect every student after scrolling, separately from the timed sample.
    roster = a.evaluate("""async () => {
      const table=document.querySelector('#score-table.is-locked');
      const rows=[...table.querySelectorAll('tbody tr[data-row]')];
      const results=[];
      for (const [i,row] of rows.entries()) {
        row.scrollIntoView({block:'center',behavior:'instant'});
        await new Promise(requestAnimationFrame);
        const name=row.querySelector('.expand-score span:first-child');
        const label=row.querySelector('.locked-number');
        const mark=row.querySelector('.score-box');
        results.push({name:name.innerText.trim(), number:label.innerText.trim(), score:mark.innerText.trim(),
          ...inspectPublication(table,i,1)});
      }
      const last=rows.at(-1).querySelector('.locked-number');
      const style=last.getAttribute('style');
      try {
        last.style.cssText='display:block!important;overflow:hidden!important;max-width:4ch!important';
        return {results,croppedLast:inspectPublication(table,rows.length-1,1).lostIdentity};
      } finally {
        if (style===null) last.removeAttribute('style'); else last.setAttribute('style',style);
        delete window.inspectPublication;
      }
    }""")
    note("公布后滚动核对每名学生", **roster)
    snap(a, "06-last")
    assert roster["croppedLast"], roster
    rows = roster["results"]
    assert [r["name"] for r in rows] == ["孙悦", "周航", "吴迪", "郑爽"]
    assert [r["number"] for r in rows] == [f"202601020{i}" for i in range(1, 5)]
    assert [r["score"] for r in rows] == ["0", "89", "88", "45"]
    assert not any(r["lostIdentity"] or r["covered"] or r["clipped"] for r in rows), rows


def main():
    if not __debug__:
        raise RuntimeError("Run the classroom check without -O so assertions remain active.")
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
            expect(a).to_have_url(base + "/teacher/dashboard")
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
            target = base + "/api/teacher/courses/crs_01/scoresheets/grp_01b"
            writes = []

            def watch_sheet(request):
                if request.method == "PUT" and request.url.split("?")[0] == target:
                    writes.append(request.post_data_json["version"])

            def reread():
                response = peer.request.get(target, headers=peer.evaluate("Store.headers()"))
                assert response.ok, response.status
                data = response.json()
                marks = {r["studentId"]: r["score"] for r in data["scores"]}
                assert len(marks) == 4
                return data["version"], [marks[f"stu_020{i}"] for i in range(1, 5)]

            a.on("request", watch_sheet)
            stale = save(a, 409)
            assert stale == version and writes == [version]
            note("陈旧草稿被拒绝", http=409, error="STALE_VERSION", requests=len(writes), version=stale)
            writes.clear()
            choices = a.locator("[data-use-server]")
            expect(choices).to_have_count(2)
            expect(field(a, 1)).to_have_value("72")
            preview, keep, refresh = (a.locator("#"+name) for name in ("preview-latest", "keep-mine", "refresh-scores"))
            expect(preview).to_have_text("查看最新值")
            expect(keep).to_have_text("保留我填的")
            expect(a.locator("#conflict-help")).to_contain_text("输入已保留")
            snap(a, "03-initial")
            choices.first.check()
            snap(a, "03-conflict")
            layout = a.evaluate("""() => {
                const bounds = id => document.querySelector(id).getBoundingClientRect();
                const start = bounds(".scholar-head").bottom, end = bounds(".footbar").top;
                const ids = ["#preview-latest", "#keep-mine", "#see-latest", "#refresh-scores"];
                const actions = ids.map(id => {
                    const el = document.querySelector(id), r = bounds(id);
                    return {id, top:r.top, bottom:r.bottom, height:r.height,
                            hit:el.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2))};
                });
                return {start,end,actions};
            }""")
            note("冲突操作位置", **layout)
            assert all(layout["start"] <= r["top"] and r["bottom"] <= layout["end"]
                       and r["height"] >= 44 and r["hit"] for r in layout["actions"]), layout
            assert abs(layout["actions"][0]["top"] - layout["actions"][1]["top"]) < 1
            reads = []

            def watch_reads(req):
                if req.method == "GET" and req.url.split("?")[0] == target:
                    reads.append(req.url.split("?")[-1])

            a.on("request", watch_reads)
            preview.tap()
            expect(a.locator("#snapshot-version")).to_contain_text(f"v{version+1}")
            expect(a.locator("#latest-snapshot tbody tr")).to_have_count(4)
            preview.tap()
            expect(a.locator("#latest-snapshot")).to_be_hidden()
            assert not reads and not writes
            note("只读本页快照", reads=len(reads), writes=len(writes), version=version+1)
            refresh.tap()
            heading = a.locator("#class-version")
            expect(heading).to_be_focused()
            expect(heading).to_contain_text(f"v{version+1}")
            expect(preview).to_contain_text("冲突快照")
            expect(choices.first).to_be_checked()
            expect(field(a, 1)).to_have_value("72")
            expect(field(a, 2)).to_have_value("89")
            expect(a.locator("#class-snapshot tbody tr")).to_have_count(4)
            expect(a.locator("#snapshot-prev")).to_be_hidden()
            expect(a.locator("#snapshot-next")).to_be_hidden()
            expect(a.locator("#snapshot-changes")).to_be_hidden()
            expect(a.locator("#snapshot-page")).to_contain_text("共 4 人")
            rows = a.locator("#class-snapshot .conflict-rows")
            assert rows.evaluate("""el => {
                const bottom = document.querySelector(".footbar").getBoundingClientRect().top;
                return el.scrollHeight <= el.clientHeight+1 && el.getBoundingClientRect().bottom <= bottom;
            }""")
            assert len(reads) == 1 and not writes, (reads, writes)
            a.remove_listener("request", watch_reads)
            note("重新读取全班保留选择", reads=len(reads), writes=len(writes), version=version+1)
            snap(a, "03-class")
            prior = reread()
            assert prior == (version + 1, [0, 83, 88, 45])
            a.click("#keep-mine")
            question = a.locator(".decision-dialog")
            expect(question).to_contain_text("保留 0")
            question.locator("[value=cancel]").click()
            expect(question).to_have_count(0)
            expect(field(a, 1)).to_have_value("72")
            expect(field(a, 2)).to_have_value("89")
            assert reread() == prior
            assert not writes
            note("取消后输入保留，另一窗口读到原版本", putCount=len(writes),
                 inputs=[72, 89], version=prior[0], scores=prior[1])
            a.click("#keep-mine")
            expect(question).to_be_visible()
            assert not writes
            with a.expect_response(lambda r: r.request.method == "PUT" and r.url == target) as result:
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
            assert reread() == (version + 2, [0, 89, 88, 45])
            assert writes == [version + 1]
            a.remove_listener("request", watch_sheet)
            note(
                "第二个窗口重新读取整班草稿",
                putCount=len(writes),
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
            publish_and_check(a, note, snap)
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
            # Preserve the test failure if the browser has already disconnected.
            for i, ctx in enumerate(b.contexts):
                for j, p in enumerate(ctx.pages):
                    try:
                        if not p.is_closed():
                            snap(p, "failure-%d-%d" % (i, j))
                    except Exception as capture_error:
                        print("Diagnostic screenshot unavailable:", type(capture_error).__name__, flush=True)
            raise
        finally:
            b.close()


if __name__ == "__main__":
    main()
