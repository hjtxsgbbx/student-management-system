# -*- coding: utf-8 -*-
"""取色脚本（留档）：从参考插画按色相分桶，量化提取实际用色。
用法：python sample_ref_colors.py
结论（浅蓝教育风 v2 的依据）：
  线稿蓝原彩 #7BA9E5（hue≈215°）｜背景渐变 #DDE9F6→#FDFCFA｜淡粉点缀 ≈#F7C9D8
派生：主色取压暗版 #3E72C4（白字对比度 ≥ 4.5）；底色取极浅版。
"""
from PIL import Image
from collections import Counter
import colorsys, os

REF = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "bg.png")

def main():
    im = Image.open(REF).convert("RGB")
    w, h = im.size
    px = im.load()
    blues, pinks, corners = Counter(), Counter(), {}
    for y in range(0, h, 2):
        for x in range(0, w, 2):
            r, g, b = px[x, y]
            hh, ll, ss = colorsys.rgb_to_hls(r / 255, g / 255, b / 255)
            if ss >= 0.25 and ll < 0.75:
                if 0.5 < hh < 0.65:
                    blues[(r, g, b)] += 1
                elif hh >= 0.83:
                    pinks[(r, g, b)] += 1
    for name, (x, y) in {"TL": (30, 30), "TR": (w - 30, 30), "BL": (30, h - 30), "BR": (w - 30, h - 30)}.items():
        corners[name] = "#%02X%02X%02X" % px[x, y]
    print("线稿蓝 top5:", [("#%02X%02X%02X" % c, n) for c, n in blues.most_common(5)])
    print("淡粉 top3:", [("#%02X%02X%02X" % c, n) for c, n in pinks.most_common(3)])
    print("背景四角:", corners)

if __name__ == "__main__":
    main()
