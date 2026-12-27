"""Local-only Edge test. All names and form contents below are temporary synthetic inputs."""
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
PAGE = HERE / "T95交接核验.html"
NAMES = ["Folio-source.zip", "Folio-trial.zip", "Folio-standalone.bundle"]


def run(dist, output):
    assert not output.exists() and not (output.parent / 'handoff.png').exists()
    paths = [dist / n for n in NAMES]
    expected = {p.name: sha256(p.read_bytes()).hexdigest() for p in paths}
    source = json.loads((HERE / "rebuild.json").read_text("utf8"))["commit"]
    with sync_playwright() as app, TemporaryDirectory() as td:
        b = app.chromium.launch(channel="msedge")
        report = dict(version=b.version, source=source, page=sha256(PAGE.read_bytes()).hexdigest(),
                      script=sha256(Path(__file__).read_bytes()).hexdigest(), files=expected, cases=[])
        for width in [320, 1280]:
            p = b.new_page(viewport=dict(width=width, height=875), accept_downloads=True)
            errors, outbound, downloads = [], [], []
            p.on("download", lambda e: downloads.append(e.suggested_filename))
            p.on("pageerror", lambda e: errors.append(type(e).__name__))
            p.on("request", lambda r: outbound.append(1) if r.url.startswith(("http:", "https:")) else None)
            p.goto(PAGE.as_uri())
            p.set_default_timeout(25000)
            state = p.locator("#state")
            expect(state).to_have_text("待补记录")
            expect(p.locator("#revision")).to_have_text(source)
            assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
            if width == 1280:
                p.screenshot(path=output.parent/"handoff.png", animations="disabled")
            pick = p.locator("#artifacts")
            pick.set_input_files(paths)
            expect(p.locator('#files [data-state="ok"]')).to_have_count(3, timeout=30000)
            assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
            broken = dict(name=NAMES[0], mimeType="application/zip", buffer=b"wrong content")
            pick.set_input_files(broken)
            expect(p.locator('#files [data-state="failed"]')).to_have_count(1)
            with p.expect_download() as event:
                p.locator("#save").click()
            tmp = Path(td) / "test.json"
            event.value.save_as(tmp)
            draft = json.loads(tmp.read_text("utf8"))
            assert draft["source"] == source and len(draft["checks"]) == 2 and draft["pending"]
            pick.set_input_files(paths[0])
            expect(p.locator('#files [data-state="ok"]')).to_have_count(3, timeout=30000)
            for name, val in dict(author="演练甲", reviewer="演练乙", source="测试原件", work="演练说明",
                                  claimed="2026-12-24T08:00", delivered="2026-12-24T09:00",
                                  reviewed="2026-12-24T10:00", retested="2026-12-24T11:00",
                                  estimate="1", hours="1", reviewEvidence="模拟记录",
                                  grade="试填", approval="试填", action="试填", retestEvidence="临时记录",
                                  retestCommit=source, merge=source, checked=source,
                                  run="https://example.invalid/test").items():
                p.locator(f'[name="{name}"]').fill(val)
            p.locator('[name=verdict]').select_option(label="同意交付")
            p.locator('[name=result]').select_option(label="通过")
            expect(state).to_contain_text("待人工查验")
            for name, bad, warning in [
                ("reviewer", " 演练 甲", "不同成员"),
                ("retested", "2026-12-24T09:15", "时间顺序"),
                ("reviewer", "演\u200b练甲", "不同成员"),
                ("reviewEvidence", "\u200b", "还缺"),
                ("checked", "e" * 40, "不一致"),
                ("retestCommit", "d" * 40, "复测源码"),
                ("merge", "c" * 40, "差异核对"),
                ("hours", "-1", "工时"),
                ("run", "file:///invalid", "运行链接")
            ]:
                el = p.locator(f'[name="{name}"]')
                previous = el.input_value()
                el.fill(bad)
                expect(p.locator("#missing")).to_contain_text(warning)
                el.fill(previous)
                expect(state).to_contain_text("待人工查验")
            with p.expect_download() as event:
                p.locator("#save").click()
            event.value.save_as(tmp)
            ready = json.loads(tmp.read_text("utf8"))
            assert ready["checks"] == expected and ready["pending"] == []
            p.locator("[name=run]").fill("https://example@example.invalid/test")
            p.locator("#save").click()
            expect(p.locator("#report")).to_contain_text("移除")
            p.locator("[name=run]").fill("https://example.invalid/test")
            p.locator("[name=hours]").fill("0" * 123 + "1")
            with p.expect_download() as event:
                p.locator("#save").click()
            event.value.save_as(tmp)
            assert float(json.loads(tmp.read_text("utf8"))["fields"]["hours"]) == 1
            p.reload()
            pick.set_input_files(paths)
            expect(p.locator('#files [data-state="ok"]')).to_have_count(3, timeout=30000)
            p.locator("#import").set_input_files(tmp)
            expect(p.locator("[name=hours]")).to_have_value("1")
            expect(p.locator("[name=reviewer]")).to_have_value("演练乙")
            expect(p.locator("#missing")).to_contain_text("三个交付文件")
            expect(p.locator('#files [data-state="ok"]')).to_have_count(0)
            ready["source"] = "0" * 40
            ready["fields"]["reviewer"] = "其他版本"
            tmp.write_text(json.dumps(ready), "utf8")
            p.locator("#import").set_input_files(tmp)
            expect(p.locator("#notice")).to_contain_text("记录无效")
            expect(p.locator("[name=reviewer]")).to_have_value("演练乙")
            assert downloads == ["T95-37-draft.json", "T95-37-review.json", "T95-37-review.json"]
            assert not errors and not outbound
            report["cases"].append(dict(width=width, correctFiles=3, failedFiles=1,
                                        rejectedFields=9, userinfoBlocked=True, downloads=len(downloads), longHoursRestored=True, staleVersionRejected=True,
                                        recheckOnImport=True, httpRequests=len(outbound), pageErrors=len(errors)))
            p.close()
            print("PASS", width, "3 files, corrupt replacement, 9 checks, URL and hours, import and stale version")
        b.close()
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", "utf8", newline="\n")


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 3:
        sys.exit("handoff_test.py DISTRIBUTION NEW_OUTPUT_JSON")
    run(*(Path(i).resolve() for i in sys.argv[1:]))
