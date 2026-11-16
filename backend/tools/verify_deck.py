"""校验演示文稿（fixed-stage 架构）。

对应 vendor/frontend-slides 的 Fixed Stage Rules：
  1. 画布固定 1920×1080，整体等比缩放（不得重排版面）
  2. 每页内容必须完全落在画布内（越界即不合格）
  3. 页面本身不可滚动（滚动高度 = 视口高度）
  4. 键盘/数字键翻页可用

用法（在 backend/ 下）：
    python tools/verify_deck.py
退出码：全部通过 0，有问题 1。
"""
import os
import sys

from playwright.sync_api import sync_playwright

TOOLS = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(TOOLS)
PROJECT = os.path.dirname(BACKEND)
DECK = os.path.join(PROJECT, "03-分析与审计", "项目演示-成绩管理系统.html")
FILE_URL = "file:///" + DECK.replace("\\", "/")

# 固定画布：任何窗口尺寸下都只缩放到这个画布，不重排
SIZES = [
    ("1920x1080", 1920, 1080),
    ("1440x900", 1440, 900),
    ("1280x720", 1280, 720),
    ("1024x768", 1024, 768),
    ("768x1024", 768, 1024),
    ("667x375", 667, 375),
    ("375x667", 375, 667),
]

# 逐页把每个元素和它所在 slide 的盒子比较；超出 1px 即越界
OVERFLOW_JS = """() => {
  const bad = [];
  document.querySelectorAll('.slide').forEach((sl, i) => {
    const sr = sl.getBoundingClientRect();
    sl.querySelectorAll('*').forEach(el => {
      const r = el.getBoundingClientRect();
      if (!r.width && !r.height) return;
      const d = Math.max(
        Math.round(sr.left - r.left), Math.round(r.right - sr.right),
        Math.round(sr.top - r.top), Math.round(r.bottom - sr.bottom));
      if (d > 1) bad.push({ slide: i + 1, over: d,
        tag: el.tagName.toLowerCase(), cls: (el.className || '').toString().slice(0, 24) });
    });
  });
  return bad;
}"""


def main():
    if not os.path.exists(DECK):
        print(f"  ✘ 找不到演示文稿：{DECK}")
        sys.exit(1)

    problems = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=os.environ.get("SMS_BROWSER_CHANNEL", "msedge"))
        for label, w, h in SIZES:
            page = browser.new_page(viewport={"width": w, "height": h})
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(FILE_URL)
            page.wait_for_timeout(700)

            info = page.evaluate("""() => {
              const stage = document.querySelector('.deck-stage');
              const st = getComputedStyle(stage);
              const scale = (() => {
                const m = new DOMMatrixReadOnly(st.transform);
                return Math.round((m.a || 1) * 1000) / 1000;
              })();
              return {
                slides: document.querySelectorAll('.slide').length,
                active: document.querySelectorAll('.slide.active').length,
                scale: scale,
                docScroll: document.documentElement.scrollHeight,
                viewH: window.innerHeight
              };
            }""")

            # 画布缩放是否合理（宽度方向应贴合，高度方向不超出）
            expect = round(min(w / 1920, h / 1080), 3)
            okScale = abs(info["scale"] - expect) < 0.02

            # 逐页体检
            total_bad = []
            for n in range(info["slides"]):
                page.evaluate(
                    "(() => { document.querySelectorAll('.slide')"
                    f".forEach((s,i)=>s.classList.toggle('active', i==={n})); }})()")
                page.wait_for_timeout(110)
                total_bad += page.evaluate(OVERFLOW_JS)

            scrolled = info["docScroll"] > info["viewH"] + 1
            line = f"  {label:<10} 缩放{info['scale']:<6}"
            line += f" 页数{info['slides']:<3} 越界{len(total_bad):<3}"
            if okScale and not total_bad and not scrolled and not errors and info["active"] == 1:
                print(line + " OK")
            else:
                detail = []
                if not okScale:
                    detail.append(f"缩放应为{expect}")
                if total_bad:
                    seen = {(b["slide"], b["cls"]) for b in total_bad}
                    detail.append("越界: " + ", ".join(f"p{s}/{c}" for s, c in sorted(seen)[:4]))
                if scrolled:
                    detail.append(f"页面可滚动({info['docScroll']}>{info['viewH']})")
                if info["active"] != 1:
                    detail.append(f"active={info['active']}")
                if errors:
                    detail.append("JS错误: " + errors[0][:40])
                print(line + " 问题 -> " + "; ".join(detail))
                problems.append(label)

            # 键盘与数字键（只在 1280x720 抽检一次）
            if label == "1280x720":
                page.keyboard.press("ArrowRight")
                page.wait_for_timeout(220)
                a = page.evaluate("document.querySelectorAll('.slide.active')[0]?.dataset.idx || ''")
                idx_txt = page.inner_text("#idx")
                page.keyboard.press("6")
                page.wait_for_timeout(220)
                jump = page.inner_text("#idx")
                ok_nav = idx_txt.startswith("2 /") and jump.startswith("6 /")
                print(f"  键盘抽检     → 下一页 {idx_txt} / 数字键6 {jump} "
                      f"{'OK' if ok_nav else '失败'}")
                if not ok_nav:
                    problems.append("keyboard")
            page.close()
        browser.close()

    print()
    if problems:
        print(f"  不合格：{len(problems)} 项（{', '.join(problems)}）")
        sys.exit(1)
    print("  全部通过：7 种尺寸下画布缩放正确、无一页越界、页面不可滚动 ✔")


if __name__ == "__main__":
    main()
