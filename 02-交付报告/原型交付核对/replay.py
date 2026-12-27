"""离线重放第十二组工具实验的已构建页面。只接受原件，不执行压缩包中的安装脚本。"""

import argparse
import hashlib
import io
import json
from pathlib import Path
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright


def sha(data):
    return hashlib.sha256(data).hexdigest()


def original(archive, report):
    snapshot = Path(__file__).resolve().parents[1] / "团队协作" / "实验一图4.png"
    raw = archive.read_bytes()
    if sha(raw) != "6b289d9ddb242060807d7a1fb1f4b4871202c4965dded3ebe19f644f66b708f4":
        raise ValueError("未识别的工具实验原件")
    with ZipFile(io.BytesIO(raw)) as z:
        if len(set(z.namelist())) != len(z.namelist()):
            raise ValueError("包内有重名条目")
        files = {n: z.read(n) for n in z.namelist() if not n.endswith("/")}
    digest = sha(snapshot.read_bytes())
    if files[report.name] != report.read_bytes() or sha(files["截图/成员小修改记录.png"]) != digest:
        raise ValueError("实验报告或成员截图与外部原件不符")
    with ZipFile(io.BytesIO(files[report.name])) as doc:
        media, = [n for n in doc.namelist() if n.startswith("word/media/") and sha(doc.read(n)) == digest]
    site = {"/" + name.split("/dist/", 1)[1]: body for name, body in files.items() if "/dist/" in name}
    if len(site) != 3 or "/index.html" not in site:
        raise ValueError("静态交付内容与预期不一致")
    proof = {"archive": sha(raw), "report": sha(files[report.name]),
             "figure": digest, "embedded": media, "files": {n: sha(b) for n, b in files.items()}}
    return site, proof


def scenario(browser, site, output, width, height):
    context = browser.new_context(viewport={"width": width, "height": height}, service_workers="block")
    base = "http://127.0.0.1"
    loaded, unexpected, errors = set(), [], []

    def local(route):
        url = route.request.url
        key = url.removeprefix(base)
        if url != base + key or key not in site or route.request.method != "GET":
            unexpected.append("unmatched")
            route.abort()
            return
        loaded.add(key)
        mime = {".html": "text/html", ".js": "application/javascript", ".css": "text/css"}[Path(key).suffix]
        route.fulfill(body=site[key], content_type=mime + "; charset=utf-8")

    context.route("**/*", local)
    page = context.new_page()
    page.on("pageerror", lambda exc: errors.append(exc.name))
    page.goto(base + "/index.html")
    user, pwd, button, notice, fail = map(page.get_by_test_id, (
        "username", "password", "login-button", "notice", "simulate-failure"))
    button.click()
    expect(page.locator(".field-error")).to_have_count(2)
    expect(page.locator("input.invalid")).to_have_count(2)
    expect(page.locator(".field-error").first).to_contain_text("用户名")
    expect(page.locator(".field-error").last).to_contain_text("密码")
    page.screenshot(path=output / f"{width}-blank.png", full_page=True)
    user.fill("teacher01")
    pwd.fill("invalid")
    button.click()
    expect(button).to_be_disabled()
    expect(notice).to_contain_text("正在校验")
    info = notice.evaluate("e => getComputedStyle(e).backgroundColor")
    expect(notice).to_contain_text("账号或密码错误")
    expect(button).to_be_enabled()
    error = notice.evaluate("e => getComputedStyle(e).backgroundColor")
    pwd.fill("123456")
    fail.check()
    button.click()
    expect(button).to_be_disabled()
    expect(notice).to_contain_text("模拟请求失败")
    expect(button).to_be_enabled()
    page.screenshot(path=output / f"{width}-retry.png", full_page=True)
    fail.uncheck()
    result = {"width": width, "height": height, "invalidFields": 2, "restoredButton": True,
              "noticeColors": [info, error], "roles": []}
    for account, name, role in (("teacher01", "李明", "教师"), ("s2026010101", "张伟", "学生")):
        user.fill(account)
        pwd.fill("123456")
        button.click()
        card = page.locator(".welcome-card")
        for value in (account, name, role):
            expect(card).to_contain_text(value)
        page.screenshot(path=output / f"{width}-{role}.png", full_page=True)
        page.get_by_test_id("logout").click()
        expect(user).to_have_value("")
        expect(pwd).to_have_value("")
        expect(card).to_have_count(0)
        result["roles"].append(role)
    result["documentWidth"] = page.evaluate("document.documentElement.scrollWidth")
    context.close()
    if loaded != set(site) or errors or unexpected or info == error:
        raise AssertionError((loaded, errors, unexpected, result))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    site, proof = original(args.archive, args.report)
    args.output.mkdir(parents=True, exist_ok=False)
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge")
        proof["browser"] = browser.version
        proof["cases"] = [scenario(browser, site, args.output, *size) for size in ((1440, 900), (320, 710))]
        browser.close()
    proof["scope"] = "原型包内 dist，浏览器拦截并返回原静态文件，无真实后端。不能证明实际作者、成员复测或签收。"
    proof["images"] = {f.name: sha(f.read_bytes()) for f in args.output.glob("*.png")}
    (args.output / "proof.json").write_text(json.dumps(proof, ensure_ascii=False, indent=2), encoding="utf8")
    print(proof["embedded"], proof["cases"])


if __name__ == "__main__":
    main()
