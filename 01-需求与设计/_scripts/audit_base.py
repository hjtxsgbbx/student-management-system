# -*- coding: utf-8 -*-
"""底图体检脚本：主色精确命中率 / 近主色占比 / 主色系占比 / 平均亮度 / 颜色总数
用法：python audit_base.py
"""
import os, sys
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.normpath(os.path.join(HERE, "..", "系统页面设计详情", "底图"))

PRI = (0x3E, 0x72, 0xC4)          # 主色（压暗版）
def near(c, t, tol=18):
    return all(abs(a - b) <= tol for a, b in zip(c, t))
def hue_of(c):
    import colorsys
    h, l, s = colorsys.rgb_to_hls(c[0] / 255, c[1] / 255, c[2] / 255)
    return h * 360

def audit(path):
    im = Image.open(path).convert("RGB")
    im.thumbnail((360, 225))
    px = list(im.getdata())
    n = len(px)
    exact = sum(1 for c in px if c == PRI)
    nearp = sum(1 for c in px if near(c, PRI) and c != PRI)
    blueish = sum(1 for c in px if 200 <= hue_of(c) <= 235 and c[2] > c[0] + 12)
    avg_l = sum(0.299 * r + 0.587 * g + 0.114 * b for r, g, b in px) / n
    colors = len(set(px))
    return exact / n * 100, nearp / n * 100, blueish / n * 100, avg_l, colors

if __name__ == "__main__":
    files = sorted(f for f in os.listdir(BASE) if f.endswith(".png") and not f.startswith("_"))
    print(f"{'文件':<44}{'主色精确%':>9}{'近主色%':>8}{'主色系%':>8}{'亮度':>7}{'颜色数':>7}")
    for f in files:
        e, nr, bl, l, cn = audit(os.path.join(BASE, f))
        print(f"{f:<44}{e:>9.2f}{nr:>8.2f}{bl:>8.2f}{l:>7.0f}{cn:>7}")
