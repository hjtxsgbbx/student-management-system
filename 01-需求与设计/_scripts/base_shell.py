# -*- coding: utf-8 -*-
"""统一骨架封装 · 浅蓝教育风
几何常量 + 教师/学生两套导航 + 造画布(new_canvas)/套骨架(shell)/存图(save) 三件套。
gen_bases.py 与 gen_states.py 共用本文件：骨架改一次，框图与底图一起变。
"""
import os
from palette import *
from raster_lib import doc, render, rail, userbar, side_head, sgroup, srow, shell, chead, cfoot, ic
import raster_lib as L

OUT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "系统页面设计详情", "底图"))

# ── 数据速查（源自 mock/_seed.json，字段与 seed 一致） ──
TEACHER = ("李明", "教师 · 计算机系", "李")
STUDENT = ("张伟", "学生 · 2026计算机应用1班", "张")
COURSES = [  # (名称, 代码, badge 色序, 学生数, 未录入, 不及格)
    ("JavaWeb 应用开发", "JAVA2026A", 0, 8, 2, 3),
    ("Web 前端基础", "WEB-101", 1, 4, 1, 2),
    ("数据库应用", "DB-201", 2, 3, 0, 1),
    ("Python 程序设计", "PY-101", 3, 0, 0, 0),
]
CLASSES = [  # (名称, 人数, badge 色序)
    ("2026计算机应用1班", 6, 0), ("2026计算机应用2班", 10, 1),
    ("2026软件技术1班", 9, 2), ("2026网络技术1班", 8, 3),
]
BADGE_ICON = "book"
UPDATED = "数据更新于 2026-09-27 21:30"

def save(html, filename):
    return render(html, os.path.join(OUT, filename))

def new_canvas(body, extra_css=""):
    return doc(body, extra_css)

# 教师 / 学生侧栏通用的「待处理」「快捷入口」分组构造器
def side_pending(note1=("3 项成绩未录入", "涉及 2 门课程"), note2=("6 项不及格待跟进", "涉及 3 门课程"), empty=False):
    if empty:
        return sgroup("待处理", srow(("ic", "check"), "暂无待处理", "", icol=OK))
    r1 = srow(("ic", "clock"), note1[0], note1[1], icol=WARN, name_color=INK1)
    r2 = srow(("ic", "warn"), note2[0], note2[1], icol=DANGER, name_color=INK1)
    return sgroup("待处理", r1 + r2)

def side_quick(pairs, title="快捷入口"):
    rows = "".join(srow(("ic", icn), name, sub) for icn, name, sub in pairs)
    return sgroup(title, rows)
