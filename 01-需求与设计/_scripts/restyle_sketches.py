# -*- coding: utf-8 -*-
"""
restyle_sketches.py — 把旧版状态草图（顶栏布局 · 1280×848）改版为
E 版三栏骨架（轨道 72 ＋ 侧栏 236 ＋ 内容区 1132）× 浅蓝教育风 v2，画布 1440×900。

编号对齐《系统页面设计详情/页面清单与状态总表.md》：
  · 33 张主状态草图与底图编号一一对应（P1-01…P6-05）；
  · 底图未出图但必须实现的状态保留为补充草图，编号加 A 后缀（如 P5-A1）；
  · 旧 P3-05「统计为零」按总表口径并入 P3-04（PY-101 一行本就是 0/0/0），不再单独出图。

输入：_scripts/_sketch_source_v1/（旧草图 ＋ 旧索引的只读副本，改版前已备份）
输出：../页面草图与Mock数据/{sketches/*.svg, sketches/_registry.json,
      00-汇总盘点.md, _预览.html}
mock/*.json 不改动（已与《系统页面设计详情/mock》逐字节一致，键与总表 §三 对齐）。

用法：python restyle_sketches.py
"""

import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)                       # 第三周/
SRC = os.path.join(HERE, "_sketch_source_v1")
OUT = os.path.join(ROOT, "页面草图与Mock数据")
SKETCH_DIR = os.path.join(OUT, "sketches")

# ---------------------------------------------------------------- 几何常量
W, H = 1440, 900
INFO_H = 46                     # 顶部信息条（草图索引条，非系统骨架）
BODY_TOP, BODY_BOT = 46, 832    # 系统骨架主体带
FOOT_TOP = 832                  # 触发/数据来源页脚带 832..900
CX, CW = 308, 1132              # 内容区起点与宽（72 + 236）
PADX_L, PADX_R = 332, 1412      # 内容左右留白 24

KX = 0.884375                   # 旧内容 x → 新内容 x（308 + x·KX）
KY = 854.0 / 734.0              # 旧主体带 y → 新（46 + (y-46)·KY）
K4 = 1080.0 / 840.0             # P4 右栏（旧 400..1240）→ 新 332..1412


def ymap(y):
    if y <= 46:
        return y
    if y >= 780:
        return FOOT_TOP + (y - 780)
    return BODY_TOP + (y - 46) * KY


def f1(v):
    s = ("%.2f" % v).rstrip("0").rstrip(".")
    return s if s else "0"


# ---------------------------------------------------------------- 色板映射
COLOR_MAP = {
    # 文字 / 墨色
    "#1F2430": "#253349", "#0F1723": "#253349", "#2A3140": "#3E72C4",
    "#5A6472": "#5A6B82", "#8B94A3": "#8C9AAF",
    # 主色系
    "#2E6FD9": "#3E72C4", "#E8F0FE": "#E9F1FB", "#9DBEEF": "#E9F1FB",
    # 语义色（浅底 / 深字成对）
    "#A96A12": "#B07A18", "#FDF3E2": "#FBF3DA",
    "#C8382F": "#C4544E", "#FCEBE9": "#FAE9E8", "#FFFDFD": "#FFFFFF",
    "#1F8A5B": "#3F9D6B", "#E6F6EE": "#E4F4EB",
    # 面板 / 分隔 / 骨架
    "#EDF1F7": "#EFF4FA", "#E6EAF1": "#ECF1F8", "#D6DBE4": "#DDE7F2",
    "#E7EBF1": "#E4EBF4", "#F4F6F9": "#F9FBFE", "#FBFCFE": "#F9FBFE",
    "#EFF1F5": "#F1F4F8", "#F0F3F7": "#F1F4F8", "#F5F6F8": "#F1F4F8",
    "#F3F5F9": "#F3F7FC", "#E9EEF7": "#EFF4FA",
}

BADGES = {  # 识别色（深 / 浅成对）——同一实体两处同色
    "blue": ("#5B8ACF", "#E9F1FB"), "teal": ("#4FA8A0", "#E3F3F2"),
    "orange": ("#D98F4A", "#FAEFE2"), "pink": ("#D77FA8", "#FBE9F1"),
    "purple": ("#8B7FC7", "#EEECF8"), "gold": ("#C9A227", "#F8F1DC"),
}

PRI, PRI_DEEP, PRI_SOFT = "#3E72C4", "#2F5CA8", "#7BA9E5"
INK, INK2, INK3 = "#253349", "#5A6B82", "#8C9AAF"
LINE, BORDER = "#ECF1F8", "#DDE7F2"
SIDE_BG, SIDE_BORDER = "#EFF4FA", "#DCE6F2"
CONTENT_BG, PANEL, SKELETON = "#F9FBFE", "#F3F7FC", "#E4EBF4"

COURSES = [  # (代码, 名称, 侧栏副文字, 识别色)——与 mock/_seed.json 一致
    ("JAVA2026A", "JavaWeb 应用开发", "8 名学生", "blue"),
    ("WEB-101", "Web 前端基础", "4 名学生", "teal"),
    ("DB-201", "数据库应用", "3 名学生", "orange"),
    ("PY-101", "Python 程序设计", "0 名学生", "pink"),
]
CLASSES = [  # (名称, 人数, 识别色)
    ("2026计算机应用1班", "6 名学生", "blue"),
    ("2026计算机应用2班", "10 名学生", "teal"),
    ("2026软件技术1班", "9 名学生", "orange"),
    ("2026网络技术1班", "8 名学生", "pink"),
]
TEACHER = ("李明", "教师 · 计算机系")
STUDENT = ("张伟", "学生 · 2026计算机应用1班")

FONT = "-apple-system,'Segoe UI','Microsoft YaHei',sans-serif"


def esc(t):
    return t.replace("&", "&amp;").replace("<", "&lt;")


def text(x, y, s, size=13, fill=INK, anchor="start", weight=400):
    return ('<text x="%s" y="%s" font-size="%s" fill="%s" text-anchor="%s" '
            'font-weight="%s">%s</text>'
            % (f1(x), f1(y), size, fill, anchor, weight, esc(s)))


def rect(x, y, w, h, fill, stroke=None, sw=1, rx=0, opacity=None, dash=None):
    a = ' x="%s" y="%s" width="%s" height="%s" fill="%s"' % (
        f1(x), f1(y), f1(w), f1(h), fill)
    if rx:
        a += ' rx="%s"' % f1(rx)
    if stroke:
        a += ' stroke="%s" stroke-width="%s"' % (stroke, f1(sw))
    if dash:
        a += ' stroke-dasharray="%s"' % dash
    if opacity is not None:
        a += ' opacity="%s"' % opacity
    return "<rect%s/>" % a


def line(x1, y1, x2, y2, stroke=LINE, sw=1):
    return '<line x1="%s" y1="%s" x2="%s" y2="%s" stroke="%s" stroke-width="%s"/>' % (
        f1(x1), f1(y1), f1(x2), f1(y2), stroke, f1(sw))


def circle(cx, cy, r, fill="none", stroke=None, sw=1.4):
    a = ' cx="%s" cy="%s" r="%s" fill="%s"' % (f1(cx), f1(cy), f1(r), fill)
    if stroke:
        a += ' stroke="%s" stroke-width="%s"' % (stroke, f1(sw))
    return "<circle%s/>" % a


# ---------------------------------------------------------------- 小图标
def icon(name, cx, cy, color, sw=2.0):
    """返回以 (cx,cy) 为中心的 24px 线性图标组。"""
    g = ['<g transform="translate(%s,%s)" fill="none" stroke="%s" '
         'stroke-width="%s" stroke-linecap="round" stroke-linejoin="round">'
         % (f1(cx), f1(cy), color, f1(sw))]
    if name == "grid":
        for dx in (-8, 1):
            for dy in (-8, 1):
                g.append(rect(dx, dy, 7, 7, "none", color, sw, 2))
    elif name == "book":
        g.append(rect(-8, -9, 16, 18, "none", color, sw, 2))
        g.append(line(-4, -9, -4, 9, color, sw))
    elif name == "users":
        g.append(circle(-3.5, -4, 3.6, "none", color, sw))
        g.append('<path d="M -9.5 8 A 6 6 0 0 1 2.5 8"/>')
        g.append(circle(5.5, -3, 2.8, "none", color, sw))
        g.append('<path d="M 4 5.5 A 5 5 0 0 1 10.5 9"/>')
    elif name == "clip":
        g.append(rect(-7, -8, 14, 18, "none", color, sw, 3))
        g.append(rect(-3.5, -11, 7, 4.5, "none", color, sw, 1.5))
        g.append(line(-3, 0, 3, 0, color, sw))
        g.append(line(-3, 4, 3, 4, color, sw))
    elif name == "cap":
        g.append('<path d="M -10 -2.5 L 0 -7.5 L 10 -2.5 L 0 2.5 Z"/>')
        g.append('<path d="M -5.5 0.5 L -5.5 4.5 C -5.5 6.5 5.5 6.5 5.5 4.5 L 5.5 0.5"/>')
    elif name == "bell":
        g.append('<path d="M -5 3 A 5 5 0 0 1 5 3 L 5 6 L 6.5 8 L -6.5 8 L -5 6 Z"/>')
        g.append('<path d="M -2 10.5 A 2 2 0 0 0 2 10.5"/>')
    elif name == "gear":
        g.append(circle(0, 0, 4.4, "none", color, sw))
        g.append(circle(0, 0, 1.4, "none", color, sw))
        for a in range(0, 360, 60):
            import math
            r1, r2 = 6.4, 8.4
            x1, y1 = r1 * math.cos(math.radians(a)), r1 * math.sin(math.radians(a))
            x2, y2 = r2 * math.cos(math.radians(a)), r2 * math.sin(math.radians(a))
            g.append(line(x1, y1, x2, y2, color, sw))
    elif name == "search":
        g.append(circle(-2, -2, 6.5, "none", color, sw))
        g.append(line(3, 3, 8, 8, color, sw))
    g.append("</g>")
    return "".join(g)


# ---------------------------------------------------------------- 应用外壳
RAIL_ITEMS = ["dash", "book", "users", "clip", "cap"]


def rail(current):
    """图标轨道：x 0..72，y 46..900。"""
    out = ['<defs>'
           '<linearGradient id="railG" x1="0" y1="0" x2="0" y2="1">'
           '<stop offset="0" stop-color="#5288CE"/>'
           '<stop offset="1" stop-color="#3E72C4"/></linearGradient>'
           '<linearGradient id="avaG" x1="0" y1="0" x2="0" y2="1">'
           '<stop offset="0" stop-color="#7BA9E5"/>'
           '<stop offset="1" stop-color="#3E72C4"/></linearGradient>'
           "</defs>"]
    out.append(rect(0, 46, 72, H - 46, "url(#railG)"))
    out.append(rect(13, 66, 46, 46, "#FFFFFF", rx=14))
    out.append(rect(27.5, 80.5, 17, 17, "none", PRI, 2.4, 5.5))
    for i, name in enumerate(RAIL_ITEMS):
        y = 140 + i * 56
        cur = name == current
        out.append(rect(12, y, 48, 48, "#FFFFFF" if cur else "rgba(255,255,255,.16)", rx=16))
        if cur:
            out.append(rect(0, y + 10, 4, 28, "#FFFFFF", rx=2))
        out.append(icon(name, 36, y + 24, PRI if cur else "#D5E4F7", 2.2))
    return out


def side_row(y, label, sub=None, badge=None, current=False, trailing=None):
    out = []
    h = 46 if sub else 34
    if current:
        out.append(rect(80, y, 220, h, "#FFFFFF", rx=10))
        out.append(rect(80, y + 6, 3, h - 12, PRI, rx=1.5))
    tx = 92
    if badge:
        deep, light = BADGES[badge]
        out.append(circle(99, y + h / 2, 6.5, deep))
        tx = 114
    color = PRI if current else INK2
    out.append(text(tx, y + (h + 4) / 2 if not sub else y + 18, label, 12.5, color,
                    weight=600 if current else 400))
    if sub:
        out.append(text(tx, y + 35, sub, 10.5, INK3))
    if trailing:
        out.append(text(290, y + (h + 4) / 2, trailing, 11, INK3, "end"))
    return out, y + h + 6


def sidebar(mode="normal", groups=None):
    """次级侧栏：x 72..308，y 46..900；底部用户条。"""
    out = [rect(72, 46, 236, H - 46, SIDE_BG), line(308, 46, 308, H, SIDE_BORDER)]
    y = 76
    if mode == "skeleton":
        for w in (90, 150, 120, 136, 104):
            out.append(rect(88, y, w, 12, SKELETON, rx=6))
            y += 34
    else:
        for title, items in (groups or []):
            out.append(text(88, y, title, 11, INK3, weight=500))
            y += 24
            if not items:
                out.append(text(88, y + 14, "（暂无）", 12, INK3))
                y += 30
                continue
            for it in items:
                row, y = side_row(y, it["label"], it.get("sub"), it.get("badge"),
                                  it.get("current", False), it.get("trailing"))
                out.extend(row)
            y += 12
    return out


def userbar(who):
    name, sub = who
    out = [line(72, 838, 308, 838, SIDE_BORDER),
           circle(97, 869, 17, "url(#avaG)"),
           text(97, 874, name[0], 13, "#FFFFFF", "middle", 700),
           text(124, 866, name, 13, INK, weight=700),
           text(124, 884, sub, 11, INK3),
           icon("gear", 262, 868, INK3, 1.7),
           icon("bell", 290, 868, INK3, 1.7)]
    return out


def shell(rail_cur, side_mode, groups, who):
    out = []
    out += rail(rail_cur)
    out += sidebar(side_mode, groups)
    out += userbar(who)
    return out


def g_courses(current_code=None):
    items = [{"label": n, "sub": "%s · %s" % (c, s), "badge": b,
              "current": c == current_code} for c, n, s, b in COURSES]
    return ("本学期 · 4 门", items)


def g_classes(current_name=None, mode="normal"):
    if mode == "empty":
        return ("班级 · 0 个", [])
    items = [{"label": n, "sub": s, "badge": b, "current": n == current_name}
             for n, s, b in CLASSES]
    return ("班级 · 4 个", items)


def g_groups(current_name=None, g2_status="草稿"):
    items = [
        {"label": "2026计算机应用1班", "sub": "4 人 · 草稿", "badge": "blue",
         "current": current_name == "g1"},
        {"label": "2026计算机应用2班", "sub": "4 人 · %s" % g2_status, "badge": "teal"},
    ]
    return ("课程内班级分组 · 2 个", items)


SIDE = {
    "P2": ("dash", [("概览", [{"label": "今日概览", "current": True}]),
                    ("待处理", [{"label": "3 项成绩未录入", "badge": None},
                               {"label": "6 项不及格待跟进"}]),
                    ("快捷入口", [{"label": "我的课程"}, {"label": "班级与学生目录"}])]),
    "P3": ("book", [g_courses(), ("待处理", [{"label": "3 项成绩未录入"},
                                            {"label": "6 项不及格待跟进"}]),
                    ("快捷入口", [{"label": "我的看板"}, {"label": "班级与学生目录"}])]),
    "P6": ("cap", [("按状态筛选", [{"label": "全部课程"}, {"label": "已通过"},
                                  {"label": "未通过"}, {"label": "未公布"}]),
                   ("我的信息", [{"label": "个人资料"}, {"label": "退出登录"}])]),
}


def side_for(code):
    """按新编号返回 (rail当前项, 侧栏模式, 分组)。"""
    if code == "P2-01":
        return ("dash", "normal", SIDE["P2"][1])
    if code == "P2-02":
        return ("dash", "skeleton", None)
    if code == "P2-03":
        return ("dash", "normal", SIDE["P2"][1])
    if code.startswith("P3"):
        return ("book", "normal", SIDE["P3"][1])
    if code == "P4-02" or code == "P4-06":
        return ("users", "skeleton", None)
    if code == "P4-03":
        return ("users", "normal", [g_classes(mode="empty"),
                                    ("快捷操作", [{"label": "新建班级"},
                                                {"label": "批量添加学生"}])])
    if code.startswith("P4"):
        g = [g_classes("2026计算机应用1班"),
             ("快捷操作", [{"label": "新建班级"}, {"label": "批量添加学生"}])]
        return ("users", "normal", g)
    if code == "P5-03":
        g = [g_groups("g1"), ("成员与操作", [{"label": "全部成员", "trailing": "8 人"},
                                            {"label": "按班级批量加入"}]),
             ("课程管理", [{"label": "课程设置"}])]
        return ("clip", "normal", g)
    if code.startswith("P5"):
        g2 = "已确认" if code == "P5-02" else "草稿"
        g = [g_groups("g1", g2), ("成员与操作", [{"label": "全部成员", "trailing": "8 人"},
                                               {"label": "按班级批量加入"}]),
             ("课程管理", [{"label": "课程设置"}])]
        return ("clip", "normal", g)
    if code.startswith("P6"):
        cur = {"P6-A1": "已通过", "P6-A2": "未通过", "P6-A3": "未公布"}.get(code, "全部课程")
        g = [("按状态筛选", [{"label": "全部课程", "current": cur == "全部课程"},
                            {"label": "已通过", "current": cur == "已通过"},
                            {"label": "未通过", "current": cur == "未通过"},
                            {"label": "未公布", "current": cur == "未公布"}]),
             ("我的信息", [{"label": "个人资料"}, {"label": "退出登录"}])]
        return ("cap", "normal", g)
    if code == "X-01":
        return SIDE["P6"][0], "normal", SIDE["P6"][1]
    return SIDE["P2"][0], "normal", SIDE["P2"][1]  # X-02 等通用


# ---------------------------------------------------------------- 元素改写
ATTR_NUM = re.compile(r'\b(x|y|x1|y1|x2|y2|cx|cy|width|height)="(-?[\d.]+)"')
ATTR_FILL = re.compile(r'(fill|stroke)="(#[0-9A-Fa-f]{6})"')
ELM = re.compile(
    r'<rect[^>]*/>|<line[^>]*/>|<circle[^>]*/>|<path[^>]*/>'
    r'|<text[^>]*>.*?</text>|<g[^>]*>.*?</g>', re.S)


def map_color(m):
    c = m.group(2).upper()
    return '%s="%s"' % (m.group(1), COLOR_MAP.get(c, c))


def rewrite(el, fx, fy, fw=None, drop=False):
    """对单个元素做坐标与颜色改写；drop=True 返回 ''。"""
    def num(m):
        k, v = m.group(1), float(m.group(2))
        if k in ("x", "x1", "cx"):
            return '%s="%s"' % (k, f1(fx(v)))
        if k in ("x2",):
            return '%s="%s"' % (k, f1(fx(v)))
        if k in ("y", "y1", "y2", "cy"):
            return '%s="%s"' % (k, f1(fy(v)))
        if k == "width":
            return '%s="%s"' % (k, f1(fw(v) if fw else v))
        return m.group(0)  # height 特殊处理
    if drop:
        return ""

    def num_all(m):
        k, v = m.group(1), float(m.group(2))
        if k in ("x", "x1", "x2", "cx"):
            return '%s="%s"' % (k, f1(fx(v)))
        if k in ("y", "y1", "y2", "cy"):
            return '%s="%s"' % (k, f1(fy(v)))
        if k == "width":
            return '%s="%s"' % (k, f1(fw(v) if fw else v))
        if k == "height":
            return m.group(0)
        return m.group(0)
    el = ATTR_NUM.sub(num_all, el)
    el = ATTR_FILL.sub(map_color, el)
    el = el.replace('opacity="0.34"', 'opacity="0.45"')
    return el


def elem_y(el):
    m = re.search(r'[ >]y1?="(-?[\d.]+)"', el) or re.search(r'cy="(-?[\d.]+)"', el)
    return float(m.group(1)) if m else None


def elem_x(el):
    m = re.search(r'[ >]x1?="(-?[\d.]+)"', el) or re.search(r'cx="(-?[\d.]+)"', el)
    return float(m.group(1)) if m else None


def elem_w(el):
    m = re.search(r'width="(-?[\d.]+)"', el)
    return float(m.group(1)) if m else None


def transform_shell_page(src, page_key):
    """旧顶栏草图 → 新三栏草图的内容区改写（外壳由 shell() 重画）。"""
    s = src
    mi = s.find("#0F1723")
    if mi >= 0:
        mi = s.rfind("<", 0, mi)          # 回到遮罩元素的起始
    footer_re = s.find('y1="780.0"')
    if footer_re < 0:
        footer_re = s.find('y="780.0"')
    splits = sorted(x for x in (mi, footer_re) if x >= 0)
    pre = s[:splits[0]] if splits else s
    dialog = s[splits[0]:splits[1]] if len(splits) > 1 else ""
    tail = s[splits[-1]:] if splits else ""
    if mi < 0:
        dialog, tail = "", (s[footer_re:] if footer_re >= 0 else "")

    split4 = page_key.startswith("P4")
    out = []

    for el in ELM.findall(pre):
        if el.startswith("<g"):
            continue
        y = elem_y(el)
        if y is None:
            continue
        if y < 46:                       # 旧信息条 → 重建
            continue
        if y == 46:                      # 主体底 / 旧顶栏（底色由 main 统一画）
            continue
        if y <= 98:                      # 旧顶栏带（导航／品牌／用户）
            continue
        if y >= 780:
            continue                     # 页脚单独处理
        x = elem_x(el) or 0
        w = elem_w(el)
        full = w is not None and w >= 1200
        if split4 and not full:
            if y >= 225 and x < 395:
                continue                 # 旧主从视图的左栏 → 移入侧栏
            if y >= 225 and x >= 395:
                out.append(rewrite(el, lambda v: PADX_L + (v - 400) * K4,
                                   ymap, lambda v: v * K4))
                continue
        out.append(rewrite(el, lambda v: CX + v * KX, ymap, lambda v: v * KX))

    # 弹窗簇（遮罩＋卡片＋字段）：整体平移到新内容区中心
    if dialog:
        my = None
        m = re.search(r'<rect x="([\d.]+)" y="([\d.]+)" width="([\d.]+)"', dialog[dialog.find("#0F1723") - 60:])
        dx, dy = 234.0, 6.0
        for el in ELM.findall(dialog) :
            if el.startswith("<g"):
                gm = re.search(r'translate\(([\d.]+),\s*([\d.]+)\)', el)
                if gm:
                    tx, ty = float(gm.group(1)), float(gm.group(2))
                    el = el.replace(gm.group(0), "translate(%s,%s)" % (f1(tx + dx), f1(ty + dy)))
                out.append(ATTR_FILL.sub(map_color, el))
                continue
            if "#0F1723" in el:
                out.append(rect(0, 46, W, BODY_BOT - 46, "#253349", opacity="0.45"))
                continue
            out.append(rewrite(el, lambda v: v + dx, lambda v: v + dy))

    # 页脚带（触发 / 数据来源 / 口径注记）——只铺内容区，x 从 [24,1256] 映到 [332,1416]
    if tail:
        out.append(line(CX, FOOT_TOP, W, FOOT_TOP, LINE))
        out.append(rect(CX, FOOT_TOP, CW, H - FOOT_TOP, "#FFFFFF"))
        fxf = lambda v: 332 + (v - 24) * 0.8799
        for el in ELM.findall(tail):
            if el.startswith("<g"):
                continue
            y = elem_y(el)
            if y is None or y < 781:
                continue
            out.append(rewrite(el, fxf, ymap))
    return out


# ---------------------------------------------------------------- 登录族
LOGIN_IMG = ('<image href="../../参考页面/00-来源图-学生管理系统背景插画.png" '
             'x="0" y="46" width="1440" height="786" '
             'preserveAspectRatio="xMidYMid slice"/>')


def login_page(err_field=None, err_msg=None, cred_error=False, submitting=False,
               expired_note=False, name_filled=True):
    out = [LOGIN_IMG]
    cy, ch = 149, 580
    out.append(rect(200, cy, 1040, ch, "#FFFFFF", rx=10))
    out.append(rect(200, cy, 520, ch, "#EDF3FA", rx=10))
    out.append(rect(700, cy, 14, ch, "#EDF3FA"))          # 左面右缘取直
    seg = ch / 4.0
    for i, c in enumerate(("#D77FA8", "#D98F4A", "#C9A227", "#4FA8A0")):
        out.append(rect(714, cy + i * seg, 6, seg + 0.5, c))
    # 左品牌面
    out.append(rect(240, 193, 44, 44, "#FFFFFF", rx=12))
    out.append(rect(253.5, 206.5, 17, 17, "none", PRI, 2.4, 5.5))
    out.append(text(240, 288, "成绩管理系统", 23, INK, weight=700))
    out.append(text(240, 314, "JavaWeb 项目开发 · 教学演示", 13, INK2))
    bricks = [("班", "blue", "班级目录", "全体教师共用共享目录"),
              ("录", "teal", "整班录入", "一次录入整班成绩"),
              ("分", "gold", "整分成绩", "未录入与 0 分分档"),
              ("视", "pink", "视角隔离", "教师学生视角隔离")]
    for i, (glyph, bk, t, sub) in enumerate(bricks):
        bx = 240 + (i % 2) * 236
        by = 352 + (i // 2) * 102
        out.append(rect(bx, by, 218, 86, "#FFFFFF", stroke=BORDER, rx=10))
        deep = BADGES[bk][0]
        out.append(rect(bx + 20, by + 20, 22, 22, deep, rx=7))
        out.append(text(bx + 31, by + 36, glyph, 12, "#1F3350", "middle", 700))
        out.append(text(bx + 54, by + 36, t, 13, INK, weight=600))
        out.append(text(bx + 20, by + 66, sub, 11, INK3))
    out.append(text(240, 690, "教师维护课程与成绩，学生查看本人结果。", 11.5, INK3))
    # 右表单面
    rx0 = 760
    out.append(text(rx0, 218, "登录", 24, INK, weight=700))
    out.append(text(rx0, 246, "请使用教师或学生账号登录", 13, INK2))
    y1, y2 = 290, 348
    name_filled = "teacher01"
    if err_field == "name":
        out.append(rect(rx0, y1, 440, 42, "#FFFFFF", stroke="#C4544E", sw=1.5, rx=8))
        out.append(text(rx0 + 12, y1 + 26, "", 13, INK3))
        out.append(text(rx0, y1 + 60, "请输入登录名", 12, "#C4544E"))
    elif name_filled:
        out.append(rect(rx0, y1, 440, 42, "#F0F5FB", rx=8))
        out.append(text(rx0 + 12, y1 + 26, "teacher01", 13, INK))
    else:
        out.append(rect(rx0, y1, 440, 42, "#F0F5FB", rx=8))
        out.append(text(rx0 + 12, y1 + 26, "登录名，如 teacher01", 13, INK3))
    if err_field == "pass":
        out.append(rect(rx0, y2, 440, 42, "#FFFFFF", stroke="#C4544E", sw=1.5, rx=8))
        out.append(text(rx0, y2 + 60, "请输入口令", 12, "#C4544E"))
    elif submitting:
        out.append(rect(rx0, y2, 440, 42, "#F0F5FB", rx=8))
        out.append(text(rx0 + 12, y2 + 26, "●●●●●●", 13, INK))
    else:
        out.append(rect(rx0, y2, 440, 42, "#F0F5FB", rx=8))
        out.append(text(rx0 + 12, y2 + 26, "口令", 13, INK3))
    by = 410 + 26 * ((cred_error or expired_note) or err_field is not None)
    if cred_error:
        out.append(rect(rx0, by - 46, 440, 40, "#FAE9E8", rx=8))
        out.append(rect(rx0, by - 46, 4, 40, "#C4544E", rx=2))
        out.append(text(rx0 + 16, by - 21, "登录名或口令不正确（BAD_CREDENTIALS）", 13, "#C4544E"))
    if expired_note:
        out.append(rect(rx0, by - 46, 440, 40, "#E9F1FB", rx=8))
        out.append(rect(rx0, by - 46, 4, 40, PRI, rx=2))
        out.append(text(rx0 + 16, by - 21, "登录已过期，请重新登录（UNAUTHORIZED）", 13, PRI))
    if submitting:
        out.append(rect(rx0, by, 440, 42, "#8FB2DE", rx=8))
        out.append(text(rx0 + 220, by + 27, "登录中…", 14, "#FFFFFF", "middle", 600))
        out.append(text(rx0, by + 62, "提交中：按钮置灰并拦截重复点击，等待服务器判定身份", 11.5, INK3))
    else:
        out.append(rect(rx0, by, 440, 42, PRI, rx=8))
        out.append(text(rx0 + 220, by + 27, "登 录", 14, "#FFFFFF", "middle", 600))
    out.append(text(rx0, 528, "登录名与口令均必填；提交由服务器判定身份与跳转。", 11.5, INK3))
    out.append(text(rx0, 548, "口令在任何状态都不明文回显。", 11.5, INK3))
    return out


def footer_band(trigger, api, note=None, note_color="#B07A18", content_only=False):
    x0 = CX if content_only else 24
    x1 = PADX_R if content_only else 1416
    k = 1.125 if not content_only else 1.0
    out = []
    if content_only:
        out.append(line(CX, FOOT_TOP, W, FOOT_TOP, LINE))
        out.append(rect(CX, FOOT_TOP, CW, H - FOOT_TOP, "#FFFFFF"))
    else:
        out.append(line(0, FOOT_TOP, W, FOOT_TOP, LINE))
        out.append(rect(0, FOOT_TOP, W, H - FOOT_TOP, "#FFFFFF"))
    out.append(text(x0 * (1.125 if not content_only else 1), 858,
                    "触发：" + trigger, 11.5, INK2))
    out.append(text(x1, 858, "数据来源：" + api, 11.5, INK3, "end"))
    if note:
        out.append(rect(x0, 870, 3, 16, note_color, rx=1.5))
        out.append(text(x0 + 10, 883, note, 11.5, note_color))
    return out


def infobar(code, page_label, state, tier):
    right = "状态：" + state + ("　｜　补充状态（未出底图）" if tier == "extra" else "")
    return [rect(0, 0, W, INFO_H, SIDE_BG),
            line(0, INFO_H, W, INFO_H, LINE),
            text(24, 29, "%s · %s" % (code, page_label), 12.5, INK2, weight=500),
            text(1416, 29, right, 13.5, INK, "end", 700)]


def svg_doc(body):
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" '
            'viewBox="0 0 %d %d" font-family="%s">' % (W, H, W, H, FONT)
            + "".join(body) + "</svg>")


# ---------------------------------------------------------------- 手绘新页
def page_P1(code, state, tier, trigger, api, note, **kw):
    body = infobar(code, "登录", state, tier)
    body += login_page(**kw)
    body += footer_band(trigger, api, note)
    return svg_doc(body)


def page_P2_03():
    body = infobar("P2-03", "教师看板", "会话失效 → 返回登录", "primary")
    body += login_page(expired_note=True, name_filled=False)
    body += footer_band("访问受保护页面时 GET /api/me 返回 401",
                        "GET /api/me → 401 UNAUTHORIZED（E2-1.expired）",
                        "会话失效不显示任何业务数据，直接落回登录页并叠「登录已过期」说明；与「凭据错误」分开")
    return svg_doc(body)


def page_P0(code, state, tier, trigger, api, note, who, rail_cur, groups):
    body = infobar(code, "应用外壳", state, tier)
    body.append(rect(0, 46, W, BODY_BOT - 46, CONTENT_BG))
    body += shell(rail_cur, "normal", groups, who)
    body.append(rect(PADX_L, 190, CW - 48, 560, "none", INK3, 1.4, 10,
                     dash="6 6"))
    body.append(text(CX + CW / 2, 440, "页面内容区（随路由变化）", 16.5, INK3, "middle", 700))
    body.append(text(CX + CW / 2, 470,
                     "图标轨道 72 ＋ 次级侧栏 236 ＋ 内容区 1132；六个页面共用，不占路由",
                     13, INK3, "middle"))
    body.append(text(CX + CW / 2, 494,
                     "轨道当前项左缘白色指示条 ＋ 侧栏底部用户条，是骨架的两处招牌",
                     12, INK3, "middle"))
    body += footer_band(trigger, api, note, content_only=True)
    return svg_doc(body)


def page_P3_05():
    body = infobar("P3-05", "我的课程", "搜索无匹配", "primary")
    body.append(rect(0, 46, W, BODY_BOT - 46, CONTENT_BG))
    body += shell(*side_for("P3-05"), TEACHER)
    q = "机器学习"
    body.append(text(343, 118, "我的课程", 19, INK, weight=600))
    body.append(text(343, 152, "只列本人创建的课程", 12, INK3))
    body.append(rect(1334, 108, 78, 34, PRI, rx=8))
    body.append(text(1373, 130, "新建课程", 12.5, "#FFFFFF", "middle", 500))
    body.append(rect(332, 231, 320, 36, "#F0F5FB", rx=8))
    body.append(icon("search", 348, 249, INK3, 1.7))
    body.append(text(366, 254, q, 13, INK))
    body.append(text(646, 254, "✕", 12, INK3))
    body.append(text(672, 254, "清除搜索", 12.5, PRI))
    body.append(text(332, 306, "0 门课程匹配「%s」" % q, 12, INK3))
    ex, ey = CX + CW / 2, 470
    body.append(rect(ex - 48, ey - 110, 96, 96, "#E9F1FB", rx=20))
    body.append(icon("search", ex, ey - 62, PRI, 2.2))
    body.append(text(ex, ey + 26, "没有匹配的课程", 16.5, INK, "middle", 700))
    body.append(text(ex, ey + 54, "没有课程匹配「%s」。" % q, 13, INK2, "middle"))
    body.append(text(ex, ey + 74, "换个关键词，或清除搜索查看全部 4 门课程。", 13, INK2, "middle"))
    body.append(rect(ex - 61, ey + 100, 122, 34, "#FFFFFF", stroke=BORDER, rx=8))
    body.append(text(ex, ey + 121, "清除搜索", 12.5, PRI, "middle", 500))
    body += footer_band("搜索词没有命中任何课程",
                        "GET /api/teacher/courses?q=… → 200 []（E3-1.ok 筛选后为空）",
                        "搜索无匹配 ≠ 本身没有数据：本态回显搜索词并给「清除搜索」出路；一门课都没有见 P3-02",
                        content_only=True)
    return svg_doc(body)


def page_P6_A1():
    body = infobar("P6-A1", "我的课程与成绩", "筛选 · 已通过", "extra")
    body.append(rect(0, 46, W, BODY_BOT - 46, CONTENT_BG))
    body += shell(*side_for("P6-A1"), STUDENT)
    body.append(text(343, 118, "我的课程与成绩", 19, INK, weight=600))
    body.append(text(343, 152, "归属、全部课程、成绩与通过状态", 12, INK3))
    # 身份归属卡
    body.append(rect(332, 174, 1080, 74, "#FFFFFF", stroke=BORDER, rx=10))
    body.append(circle(366, 211, 17, "url(#avaG)"))
    body.append(text(366, 216, "张", 13, "#FFFFFF", "middle", 700))
    body.append(text(398, 205, "张伟　2026010101", 13.5, INK, weight=600))
    body.append(text(398, 226, "当前班级：2026计算机应用1班（BR05：显示当前班级，不是加入时快照）",
                     11.5, INK3))
    # 筛选 chips
    chips = [("全部课程", 0, False), ("已通过", 96, True), ("未通过", 192, False),
             ("未公布", 288, False)]
    for label, dx, act in chips:
        x = 332 + dx
        body.append(rect(x, 272, 88, 30, PRI if act else "#FFFFFF",
                         stroke=None if act else BORDER, rx=15))
        body.append(text(x + 44, 292, label, 12, "#FFFFFF" if act else INK2, "middle",
                         600 if act else 400))
    body.append(text(1240, 292, "1 门已通过课程", 12, INK3, "end"))
    # 表
    body.append(rect(332, 318, 1080, 36, PANEL))
    for cx0, label in ((356, "课程"), (700, "代码"), (980, "成绩"), (1140, "状态")):
        body.append(text(cx0, 341, label, 12, INK3, weight=500))
    body.append(line(332, 398, 1412, 398, LINE))
    body.append(text(356, 382, "Web 前端基础", 13, INK, weight=600))
    body.append(text(700, 382, "WEB-101", 12.5, INK2))
    body.append(text(980, 382, "88.5", 13.5, INK, weight=700))
    body.append(rect(1140, 366, 52.5, 23, "#E4F4EB", rx=5))
    body.append(text(1166, 382, "已通过", 12, "#3F9D6B", "middle", 600))
    body.append(text(332, 428, "共 1 门 · 第 1 / 1 页", 11.5, INK3))
    body += footer_band("选中「已通过」筛选档，且该档有课程",
                        "GET /api/student/courses?status=PASSED（E6-2.filterPassed）",
                        "与 P6-05「筛选无匹配」对照：有档无课 ≠ 无课程；0 分属于「未通过」，不会出现在本档",
                        content_only=True)
    return svg_doc(body)


# ---------------------------------------------------------------- 主流程
def main():
    reg_old = json.load(open(os.path.join(SRC, "_registry.json"), encoding="utf-8"))
    old_by_code = {r["code"]: r for r in reg_old}

    # 旧盘点里的「关键取值」列，按旧编号取用
    key_vals = {}
    with open(os.path.join(SRC, "00-汇总盘点.md"), encoding="utf-8") as f:
        for ln in f:
            m = re.match(r"\|\s*`([PXE][\d-]+)`\s*\|", ln)
            if m:
                cells = [c.strip() for c in ln.split("|")]
                if len(cells) >= 7:
                    key_vals[m.group(1)] = cells[6]

    # (旧编号 → 新编号) 映射；None = 丢弃；"NEW:*" = 手绘
    MAP = [
        # P0 应用外壳（重画为轨道＋侧栏）
        ("P0-01", "P0-01", "教师视角"), ("P0-02", "P0-02", "学生视角"),
        # P1 登录（重画为插画门面卡）
        ("P1-01", "P1-01", "初始（空表单）"),
        ("P1-02", "P1-04", "提交中"),
        ("P1-03", "P1-03", "凭据错误"),
        ("P1-04", "P1-A1", "登录过期返回"),
        # P2 教师看板
        ("P2-02", "P2-01", "正常（身份有效）"),
        ("P2-01", "P2-02", "加载中"),
        # P3 我的课程
        ("P3-01", "P3-01", "加载中"),
        ("P3-02", "P3-02", "空结果 · 无课程"),
        ("P3-03", "P3-03", "失败 ＋ 重试"),
        ("P3-04", "P3-04", "正常（列表 ＋ 三项统计）"),
        ("P3-06", "P3-06", "新建课程弹窗"),
        ("P3-08", "P3-A1", "删除二次确认"),
        ("P3-09", "P3-A2", "删除被拒"),
        ("P3-07", "P3-A3", "新建校验失败"),
        # P4 班级与学生目录
        ("P4-03", "P4-01", "正常（主从视图）"),
        ("P4-01", "P4-02", "加载中"),
        ("P4-02", "P4-03", "空 · 暂无班级"),
        ("P4-04", "P4-04", "空 · 该班尚无学生"),
        ("P4-05", "P4-05", "搜索无匹配"),
        ("P4-06", "P4-06", "失败 ＋ 重试"),
        ("P4-10", "P4-07", "添加学生弹窗"),
        ("P4-07", "P4-A1", "新建班级弹窗"),
        ("P4-08", "P4-A2", "名称冲突"),
        ("P4-09", "P4-A3", "目标已消失"),
        ("P4-11", "P4-A4", "添加学生 · 结果态（一次性凭据）"),
        ("P4-12", "P4-A5", "学号冲突"),
        ("P4-13", "P4-A6", "账号名被占用 · 自动后缀"),
        ("P4-14", "P4-A7", "删除被拒 · 班级"),
        ("P4-15", "P4-A8", "删除被拒 · 学生"),
        ("P4-16", "P4-A9", "凭据不再重复显示"),
        # P5 课程工作台
        ("P5-03", "P5-01", "正常 · 草稿（可编辑）"),
        ("P5-09", "P5-02", "只读 · 已确认"),
        ("P5-01", "P5-03", "加载中"),
        ("P5-04", "P5-04", "空 · 该分组无成员"),
        ("P5-05", "P5-05", "搜索无匹配"),
        ("P5-06", "P5-06", "失败 ＋ 重试"),
        ("P5-11", "P5-07", "并发冲突 · 保留已填输入"),
        ("P5-08", "P5-08", "分数非法"),
        ("P5-07", "P5-A1", "失败 · 暂存失败（保留已填输入）"),
        ("P5-10", "P5-A2", "确认被拒"),
        ("P5-12", "P5-A3", "冲突后再写入 · 已锁定"),
        ("P5-13", "P5-A4", "移除被拒 · 有草稿成绩"),
        ("P5-14", "P5-A5", "移除被拒 · 已锁定"),
        ("P5-15", "P5-A6", "按班批量加入 · 预览"),
        ("P5-16", "P5-A7", "按班批量加入 · 结果"),
        ("P5-17", "P5-A8", "单人加入 · 重复提示"),
        ("P5-02", "P5-A9", "成员区 · 正常（分区详情）"),
        # P6 我的课程与成绩（学生）
        ("P6-03", "P6-01", "正常（含未公布）"),
        ("P6-01", "P6-02", "加载中"),
        ("P6-07", "P6-03", "空 · 无课程"),
        ("P6-02", "P6-04", "失败 ＋ 重试"),
        ("P6-08", "P6-05", "筛选无匹配"),
        ("P6-04", "P6-A2", "正常 · 含未通过（0 分）"),
        ("P6-05", "P6-A3", "未公布档"),
        ("P6-06", "P6-A4", "未分班"),
        ("P6-09", "P6-A5", "转班之后"),
        # X 横切
        ("X-01", "X-01", "越权被拒（403）"),
        ("X-02", "X-02", "加载中／空结果／失败三者可区分"),
    ]
    # 旧 P3-05「统计为零」按总表口径并入 P3-04，不再单独出图
    DROP = {"P3-05"}

    BASE_IMG = {
        "P1-01": "P1-01-登录-底图.png", "P1-02": "P1-02-登录-必填校验失败-底图.png",
        "P1-03": "P1-03-登录-凭据错误-底图.png", "P1-04": "P1-04-登录-提交中-底图.png",
        "P2-01": "P2-01-教师看板-底图.png", "P2-02": "P2-02-教师看板-加载中-底图.png",
        "P2-03": "P2-03-会话失效-返回登录-底图.png",
        "P3-01": "P3-01-我的课程-加载中-底图.png", "P3-02": "P3-02-我的课程-无课程-底图.png",
        "P3-03": "P3-03-我的课程-失败重试-底图.png", "P3-04": "P3-04-我的课程-底图.png",
        "P3-05": "P3-05-我的课程-搜索无匹配-底图.png",
        "P3-06": "P3-06-我的课程-新建课程弹窗-底图.png",
        "P4-01": "P4-01-班级与学生目录-底图.png", "P4-02": "P4-02-班级与学生目录-加载中-底图.png",
        "P4-03": "P4-03-班级与学生目录-暂无班级-底图.png",
        "P4-04": "P4-04-班级与学生目录-该班尚无学生-底图.png",
        "P4-05": "P4-05-班级与学生目录-搜索无匹配-底图.png",
        "P4-06": "P4-06-班级与学生目录-失败重试-底图.png",
        "P4-07": "P4-07-班级与学生目录-添加学生弹窗-底图.png",
        "P5-01": "P5-01-课程工作台-成绩录入草稿-底图.png",
        "P5-02": "P5-02-课程工作台-已确认只读-底图.png",
        "P5-03": "P5-03-课程工作台-加载中-底图.png",
        "P5-04": "P5-04-课程工作台-分组无成员-底图.png",
        "P5-05": "P5-05-课程工作台-搜索无匹配-底图.png",
        "P5-06": "P5-06-课程工作台-失败重试-底图.png",
        "P5-07": "P5-07-课程工作台-并发冲突保留输入-底图.png",
        "P5-08": "P5-08-课程工作台-分数非法-底图.png",
        "P6-01": "P6-01-我的课程与成绩-底图.png", "P6-02": "P6-02-我的课程与成绩-加载中-底图.png",
        "P6-03": "P6-03-我的课程与成绩-无课程-底图.png",
        "P6-04": "P6-04-我的课程与成绩-失败重试-底图.png",
        "P6-05": "P6-05-我的课程与成绩-筛选无匹配-底图.png",
    }

    def fname(code, state):
        for a, b in ((" · ", "·"), (" → ", "→"), (" ＋ ", "＋"),
                     (" / ", "／"), ("／", "／"), (" ", "")):
            state = state.replace(a, b)
        bad = '\\/:*?"<>|'
        safe = "".join("-" if ch in bad else ch for ch in state)
        return "%s-%s.svg" % (code, safe)

    def footer_of(old_file):
        s = open(os.path.join(SRC, old_file), encoding="utf-8").read()
        trig = re.search(r'>触发：([^<]+)<', s)
        api = re.search(r'>数据来源：([^<]+)<', s)
        note = re.search(r'fill="#A96A12"[^>]*>([^<]+)</text>', s)
        return ((trig.group(1) if trig else ""),
                (api.group(1) if api else ""),
                (note.group(1) if note else None))

    os.makedirs(SKETCH_DIR, exist_ok=True)
    registry = []
    new_files = set()
    new_files = set()

    def emit(code, page_label, state, tier, role, doc, trigger, api, note, base, src_note):
        fn = fname(code, state)
        open(os.path.join(SKETCH_DIR, fn), "w", encoding="utf-8").write(doc)
        registry.append({"code": code, "page": page_label, "state": state,
                         "tier": tier, "trigger": trigger, "api": api,
                         "note": note, "role": role, "file": fn,
                         "baseImage": base, "source": src_note})
        new_files.add(fn)
        new_files.add(fn)

    for old_code, new_code, state in MAP:
        if old_code in DROP:
            continue
        o = old_by_code[old_code]
        page_label = o["page"]
        role = o.get("role", "teacher")
        old_file = o["file"]
        if old_code.startswith("P1"):
            kw = {"err_field": None, "cred_error": False, "submitting": False,
                  "expired_note": False}
            if state == "提交中":
                kw["submitting"] = True
            elif state == "凭据错误":
                kw["cred_error"] = True
            elif "过期" in state:
                kw["expired_note"] = True
            else:
                kw["name_filled"] = False
            trig, api, note = footer_of(old_file)
            emit(new_code, page_label, state,
                 "extra" if new_code.endswith("A1") else "primary", role,
                 page_P1(new_code, state, "extra" if "A1" in new_code else "primary",
                         trig, api, note, **kw),
                 trig, api, note, BASE_IMG.get(new_code),
                 "旧「%s」重绘为插画门面卡版式" % old_code)
            continue
        if old_code.startswith("P0"):
            trig, api, note = footer_of(old_file)
            if new_code == "P0-01":
                who, rc, groups = TEACHER, "dash", SIDE["P2"][1]
            else:
                who, rc, groups = STUDENT, "cap", SIDE["P6"][1]
            emit(new_code, page_label, state, "extra", role,
                 page_P0(new_code, state, "extra", trig, api, note, who, rc, groups),
                 trig, api, note, None, "旧「%s」重画为轨道＋侧栏外壳" % old_code)
            continue
        # 常规壳页：内容区改写 ＋ 新外壳
        src = open(os.path.join(SRC, old_file), encoding="utf-8").read()
        if new_code == "P4-03":
            src = re.sub(r"<text[^>]*>该班学生[^<]*</text>",
                         '<text x="452" y="286" font-size="12" fill="#8C9AAF" '
                         'text-anchor="start" font-weight="400">尚未选中班级</text>', src)
        body = infobar(new_code, page_label, state,
                       "extra" if "-A" in new_code else "primary")
        body.append(rect(0, 46, W, BODY_BOT - 46, CONTENT_BG))
        rc, smode, groups = side_for(new_code)
        body += shell(rc, smode, groups, TEACHER if role == "teacher" else STUDENT)
        body += transform_shell_page(src, old_code[:2])
        trig, api, note = footer_of(old_file)
        body += footer_band(trig, api, note, content_only=True)
        emit(new_code, page_label, state,
             "extra" if "-A" in new_code else "primary", role, svg_doc(body),
             trig, api, note, BASE_IMG.get(new_code),
             "旧「%s」改版：换骨架与 v2 色板%s" %
             (old_code, "；P4 左栏并入侧栏" if old_code.startswith("P4") else ""))

    # 全新状态
    o = old_by_code["P1-01"]
    emit("P1-02", "登录", "必填校验失败", "primary", "none",
         page_P1("P1-02", "必填校验失败", "primary",
                 "提交时登录名或口令为空", "—（前端校验，不发请求）",
                 "字段级就地报错：红描边 ＋ 字段下小字，不弹窗、不整页跳转",
                 err_field="pass", name_filled=True),
         "提交时登录名或口令为空", "—（前端校验，不发请求）",
         "字段级就地报错：红描边 ＋ 字段下小字，不弹窗、不整页跳转",
         BASE_IMG["P1-02"], "按 pages/01-登录.md 新增（旧版无此状态图）")
    emit("P2-03", "教师看板", "会话失效 → 返回登录", "primary", "teacher",
         page_P2_03(),
         "访问受保护页面时会话已失效", "GET /api/me → 401 UNAUTHORIZED（E2-1.expired）",
         "会话失效不显示任何业务数据，直接落回登录页；与「凭据错误」分开",
         BASE_IMG["P2-03"], "按页面清单与状态总表新增（旧版无此状态图）")
    emit("P3-05", "我的课程", "搜索无匹配", "primary", "teacher", page_P3_05(),
         "搜索词没有命中任何课程", "GET /api/teacher/courses?q=… → 200 []",
         "空态回显搜索词并给「清除搜索」出路；与 P3-02「本身没有数据」区分",
         BASE_IMG["P3-05"], "按页面清单与状态总表新增（旧版无此状态图）")
    emit("P6-A1", "我的课程与成绩", "筛选 · 已通过", "extra", "student", page_P6_A1(),
         "选中「已通过」筛选档", "GET /api/student/courses?status=PASSED",
         "筛选是服务端行为（E6-2.filterPassed）；与 P6-05「筛选无匹配」对照",
         None, "按 mock 的 E6-2.filterPassed 新增筛选态")

    for old in os.listdir(SKETCH_DIR):          # 清掉不在新集合里的旧文件
        if old.endswith(".svg") and old not in new_files:
            os.remove(os.path.join(SKETCH_DIR, old))
    for old in os.listdir(SKETCH_DIR):          # 清掉不在新集合里的旧文件
        if old.endswith(".svg") and old not in new_files:
            os.remove(os.path.join(SKETCH_DIR, old))
    registry.sort(key=lambda r: (r["code"].split("-")[0], r["code"]))
    json.dump(registry, open(os.path.join(SKETCH_DIR, "_registry.json"), "w",
                             encoding="utf-8"), ensure_ascii=False, indent=2)
    print("sketches:", len(registry))

    build_summary(registry, key_vals)
    build_preview(registry)


PAGE_TITLES = [("P0", "应用外壳（不占路由）"), ("P1", "登录"), ("P2", "教师看板"),
               ("P3", "我的课程"), ("P4", "班级与学生目录"), ("P5", "课程工作台"),
               ("P6", "我的课程与成绩（学生）"), ("X", "横切 · 权限与三态")]


def build_summary(registry, key_vals):
    L = []
    a = L.append
    a("# 页面草图与 Mock 数据 · 汇总盘点")
    a("")
    a("> **v2 改版说明**：本目录已按《系统页面设计详情》（`底图/` ＋ `门面成图/` ＋ `README.md`）整体改版——")
    a("> 画布 **1280×848 → 1440×900**；外壳 **顶栏 → 图标轨道 72 ＋ 次级侧栏 236 ＋ 内容区 1132**；")
    a("> 配色换为 **浅蓝教育风 v2**（主色 `#3E72C4`，内容区转亮 `#F9FBFE`，规范见 `../系统页面设计详情/页面设计规范.md`）。")
    a("> 编号对齐 `../系统页面设计详情/页面清单与状态总表.md`：**33 张主状态与底图一一对应**；")
    a("> 底图未出图但必须实现的状态保留为**补充草图（编号带 A）**。旧版备份在 `../_scripts/_sketch_source_v1/`。")
    a("> **本文件由 `../_scripts/restyle_sketches.py` 自动生成**，改内容请改脚本，不要直接改本文件。")
    a("")
    a("## 一 交付物与目录")
    a("")
    a("| 路径 | 是什么 |")
    a("|---|---|")
    a("| `_预览.html` | **全部草图的可视化总览**（图形内联，直接打开即可看图） |")
    a("| `sketches/*.svg` | 64 张状态草图（1440×900，E 版三栏骨架 × 浅蓝教育风 v2） |")
    a("| `sketches/_registry.json` | 草图索引（编号／层级／状态／触发／接口／对应底图） |")
    a("| `mock/_seed.json` | **共享种子数据**：班级、学生、课程、成绩单与全局口径 |")
    a("| `mock/P{1..6}-*.json` | 六个页面各自的接口清单与按状态区分的 fixtures |")
    a("| `00-汇总盘点.md` | 本文件 |")
    a("")
    a("## 二 工作量总览")
    a("")
    a("| 页面 | 主状态（与底图对应） | 补充状态（未出底图） | 小计 | 主要组件（粗估） |")
    a("|---|---|---|---|---|")
    counts = {}
    for r in registry:
        k = r["code"].split("-")[0]
        counts.setdefault(k, [0, 0])
        counts[k][0 if r["tier"] == "primary" else 1] += 1
    comp = {
        "P0": "图标轨道、次级侧栏（按页不同）、用户条、左缘指示条",
        "P1": "插画门面卡、能力砖 2×2、四色缝、填充式输入、主按钮（含提交中）、字段级报错、错误条",
        "P2": "入口卡（两条并列）、骨架屏",
        "P3": "课程卡、三项统计位、搜索框、新建弹窗、删除确认、空态、失败态、骨架卡",
        "P4": "侧栏班级列表（识别色徽章）、学生表、分页、班级信息区、添加学生弹窗与结果区、空态／失败态",
        "P5": "两区分段、成员表、成绩表（分数框三态）、分页、暂存／确认条、弹窗族、空态／失败态、骨架",
        "P6": "身份归属卡、筛选 chips、课程表、状态徽章、空态／失败态、骨架",
        "X": "403 拒绝页、通用三态组件（加载／空／失败）",
    }
    tot = [0, 0]
    for k, label in PAGE_TITLES:
        c = counts.get(k, [0, 0])
        tot[0] += c[0]
        tot[1] += c[1]
        a("| **%s · %s** | %d | %d | %d | %s |" % (k, label.split("（")[0].split(" · ")[0],
                                                   c[0], c[1], c[0] + c[1], comp[k]))
    a("| — | **%d** | **%d** | **%d** | 手工估算，仅作切任务参考 |" % (tot[0], tot[1], sum(tot)))
    a("")
    a("**怎么读这张表**：`主状态` 与《页面清单与状态总表》的 33 张底图一一对应；`补充状态` 是底图")
    a("未出图但 `pages/*.md` 与 mock 里**必须实现**的状态（弹窗结果态、被拒态、筛选档等），")
    a("其结构与同页主状态同族，开发时拿该页初始状态的门面成图当风格基准。")
    a("")
    a("## 三 状态 ↔ 草图 ↔ 需要请求的 Mock 数据（主表）")
    a("")
    cur = None
    for r in registry:
        k = r["code"].split("-")[0]
        if k != cur:
            cur = k
            label = dict(PAGE_TITLES)[k]
            a("")
            a("### %s · %s" % (k, label))
            a("")
            a("| 编号 | 层级 | 状态 | 草图文件 | 对应底图 | 需要请求 | Mock 键 | 关键取值 |")
            a("|---|---|---|---|---|---|---|---|")
        old_code = r["source"]
        m = re.search(r"旧「([PXE][\d-]+)」", old_code)
        kv = key_vals.get(m.group(1), "") if m else ""
        if r["code"] == "P6-A1":
            kv = "WEB-101 88.5 已通过（filterPassed total=1）"
        a("| `%s` | %s | %s | `%s` | %s | %s | %s | %s |" % (
            r["code"], "主" if r["tier"] == "primary" else "补", r["state"],
            r["file"],
            ("`" + r["baseImage"] + "`") if r["baseImage"] else "—",
            r["trigger"], r["api"], kv))
    a("")
    a("## 四 接口清单（按页面）")
    a("")
    a("> 与 `mock/*.json` 逐键对应（同《页面清单与状态总表》§三），mock 文件本身未改动。")
    a("")
    api_rows = {
        "mock/P1-登录.json": [("E1-1", "POST /api/auth/login", "按凭据判定身份，返回角色与本人基本信息", "提交中、凭据错误、成功"),
                              ("E1-2", "GET /api/me", "读取当前会话身份；失效返回 401", "登录过期返回（P1-A1／P2-03）")],
        "mock/P2-教师看板.json": [("E2-1", "GET /api/me", "读取当前身份", "加载中、正常、会话失效")],
        "mock/P3-我的课程.json": [("E3-1", "GET /api/teacher/courses", "本人创建的课程列表（含三项统计）", "加载中／空／失败／正常／搜索无匹配"),
                                  ("E3-2", "POST /api/teacher/courses", "新建课程", "新建弹窗、新建校验失败"),
                                  ("E3-3", "DELETE /api/teacher/courses/{courseId}", "删除课程（成员数必须为 0）", "删除二次确认、删除被拒")],
        "mock/P4-班级与学生目录.json": [("E4-1", "GET /api/classes", "共享班级列表", "加载中／空／正常／失败"),
                                        ("E4-2", "POST /api/classes", "新建班级（名称全局唯一）", "新建弹窗、名称冲突"),
                                        ("E4-3", "PATCH /api/classes/{classId}", "重命名班级", "目标已消失"),
                                        ("E4-4", "DELETE /api/classes/{classId}", "删除班级", "删除被拒 · 班级"),
                                        ("E4-5", "GET /api/classes/{id}/students", "该班学生（搜索＋分页）", "正常／该班没有学生／搜索无匹配／凭据不重复显示"),
                                        ("E4-6", "POST /api/student-accounts", "添加学生并建账号（原子）", "预览、结果态、学号冲突、账号名占用"),
                                        ("E4-7", "DELETE /api/students/{studentId}", "删除学生", "删除被拒 · 学生")],
        "mock/P5-课程工作台.json": [("E5-1", "GET …/members", "课程成员，按加入时班级分组", "加载中、成员区 · 正常"),
                                    ("E5-2", "POST …/members:bulk", "按班批量加入（dryRun 区分预览）", "批量加入 · 预览／结果"),
                                    ("E5-3", "POST …/members", "单人加入", "单人加入 · 重复提示"),
                                    ("E5-4", "DELETE …/members/{studentId}", "移除成员", "移除被拒 · 草稿／已锁定"),
                                    ("E5-5", "GET …/scoresheets/{groupId}", "某班级分组的成绩单", "加载中／草稿／只读／空／无匹配／失败"),
                                    ("E5-6", "PUT …/scoresheets/{groupId}", "暂存（整张覆盖，带版本号）", "暂存失败、分数非法、并发冲突、已锁定"),
                                    ("E5-7", "POST …/scoresheets/{groupId}/confirm", "最终确认（整班永久只读）", "确认被拒、只读")],
        "mock/P6-我的课程与成绩.json": [("E6-1", "GET /api/student/me", "学生本人身份与当前归属班级", "加载中、正常、未分班、转班之后"),
                                        ("E6-2", "GET /api/student/courses", "本人全部课程与成绩，支持状态筛选", "正常／筛选档／空／无匹配／失败")],
    }
    for fn, rows in api_rows.items():
        a("### `%s`" % fn)
        a("")
        a("| 接口 | 方法 路径 | 用途 | 用于哪些状态 |")
        a("|---|---|---|---|")
        for r in rows:
            a("| `%s` | `%s` | %s | %s |" % r)
        a("")
    a("## 五 没有独立画面的状态（不要漏掉，但没有草图可画）")
    a("")
    a("| 页面 | 状态 | 为什么没有画面 |")
    a("|---|---|---|")
    a("| P1 | 成功（凭据正确） | 按 `redirectTo` 分流跳转，页面不再保留表单内容 |")
    a("| P3 | 统计为零 | 并入 P3-04：PY-101 一行本就是 0/0/0，零值照常显示 0 |")
    a("| P6 | 未分班／转班之后的变体 | 与 P6-01 同版式，仅「我的信息」条与元信息不同（补充草图 P6-A4／A5 已画出差异） |")
    a("| P3 | S23 候选故事 | 「修改课程基础信息」本期不排开发、不出入口 |")
    a("| P5 | ⚠️ Q04 未决 | 成绩单锁定后能否新增成员 —— 尚未决定，开发前必须先定 |")
    a("")
    a("## 六 六组不许被合并的状态（对着两张草图看差异）")
    a("")
    a("| 不许合并 | 对比这两张草图 | 合并后会怎样 |")
    a("|---|---|---|")
    a("| 未录入 ≠ 0 分 | `P5-01` 与 `P6-A2` | 把「没填」显示成「考了 0 分」 |")
    a("| 未公布 ≠ 未通过 | `P6-01` 与 `P6-A2` | 把「还没确认」读成「没通过」 |")
    a("| 无课程 ≠ 未公布 | `P6-03` 与 `P6-01` | 把「没选课」读成「成绩没公布」 |")
    a("| 搜索无匹配 ≠ 本身没有数据 | `P4-05` 与 `P4-04` | 把筛选结果误读成数据为空 |")
    a("| 当前班级 ≠ 加入时班级分组 | `P6-A5` 与 `P5-01` | 转班后两边看到的班级对不上 |")
    a("| 退出 ≠ 凭据全面失效 | `P2-03`（登录过期）与 `X-01`（403） | 声称做了做不到的事 |")
    a("")
    a("## 七 怎么用这套东西")
    a("")
    a("1，**先对底图**：33 张主状态草图与 `../系统页面设计详情/底图/` 编号一一对应；草图看结构，底图量尺寸取色。")
    a("2，**看工作量**：打开 `_预览.html`，64 张图滚一遍；补充状态（A 编号）按同页主状态的同族结构实现。")
    a("3，**切任务**：一张草图 ＋ 它那一行 Mock 键，就是一个可独立验收的增量。")
    a("4，**对接口**：第四节是接口清单，可直接映射成后端的 Controller 方法。")
    a("5，**改内容**：改 `../_scripts/restyle_sketches.py` 后重跑即可整体再生成（旧版留档在 `../_scripts/_sketch_source_v1/`）。")
    open(os.path.join(OUT, "00-汇总盘点.md"), "w", encoding="utf-8").write("\n".join(L) + "\n")
    print("summary ok")


def build_preview(registry):
    parts = ["""<!DOCTYPE html><html lang="zh"><head><meta charset="utf-8">
<title>页面草图与 Mock 数据 · 预览（v2 · 1440×900）</title><style>
body{margin:0;background:#EEF2F8;font-family:'Segoe UI','Microsoft YaHei',sans-serif;color:#253349}
header{padding:28px 36px 10px}header h1{font-size:22px;margin:0 0 6px}
header p{margin:0;color:#5A6B82;font-size:13px}
h2{margin:34px 36px 4px;font-size:17px}.sub{margin:0 36px 14px;color:#8C9AAF;font-size:12px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(560px,1fr));gap:20px;padding:0 36px 30px}
.card{background:#fff;border:1px solid #DDE7F2;border-radius:12px;padding:14px;box-shadow:0 1px 3px rgba(37,51,73,.06)}
.card svg{width:100%;height:auto;display:block;border-radius:8px;border:1px solid #ECF1F8}
.cap{margin-top:9px;font-size:12.5px;display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.code{font-weight:700}.tag{font-size:11px;padding:2px 8px;border-radius:10px}
.pri{background:#E9F1FB;color:#3E72C4}.ext{background:#FBF3DA;color:#B07A18}
.api{color:#8C9AAF}
</style></head><body><header><h1>页面草图与 Mock 数据 · v2 预览</h1>
<p>E 版三栏骨架（轨道 72 ＋ 侧栏 236 ＋ 内容 1132）× 浅蓝教育风 v2 · 画布 1440×900 ·
编号对齐《页面清单与状态总表》：主状态 33 张对应底图，A 编号为补充状态</p></header>"""]
    cur = None
    for r in registry:
        k = r["code"].split("-")[0]
        if k != cur:
            if cur is not None:
                parts.append("</div>")
            cur = k
            label = dict(PAGE_TITLES)[k]
            parts.append("<h2>%s · %s</h2><p class='sub'>草图 %d 张</p><div class='grid'>"
                         % (k, label, sum(1 for x in registry if x["code"].startswith(k + "-"))))
        svg = open(os.path.join(SKETCH_DIR, r["file"]), encoding="utf-8").read()
        svg = svg.replace('href="../../参考页面/', 'href="../参考页面/')
        tag = "<span class='tag pri'>主 · 对应底图</span>" if r["tier"] == "primary" \
            else "<span class='tag ext'>补充 · 未出底图</span>"
        base = r["baseImage"] or ""
        parts.append(
            "<div class='card'>%s<div class='cap'><span class='code'>%s</span>%s"
            "<span>%s</span><span class='api'>%s%s</span></div></div>"
            % (svg, r["code"], tag, r["state"],
               ("底图：" + base + "　") if base else "", r["api"]))
    parts.append("</div></body></html>")
    open(os.path.join(OUT, "_预览.html"), "w", encoding="utf-8").write("".join(parts))
    print("preview ok")


if __name__ == "__main__":
    main()
