# -*- coding: utf-8 -*-
"""总览拼图 + 3:2 生图输入（Pillow）
  make_overview.py base   → 底图/_总览-7张底图.png ＋ _3x2生图输入/（7 张 1536×1024）
  make_overview.py states → 底图/_总览-其余状态(26张).png
  make_overview.py facade → 门面成图/_总览-门面成图(6张).png
"""
import os, sys
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
DETAIL = os.path.normpath(os.path.join(HERE, "..", "系统页面设计详情"))
BASE = os.path.join(DETAIL, "底图")
FACADE = os.path.join(DETAIL, "门面成图")

INITIAL = ["P1-01-登录-底图.png", "P2-01-教师看板-底图.png", "P3-04-我的课程-底图.png",
           "P4-01-班级与学生目录-底图.png", "P5-01-课程工作台-成绩录入草稿-底图.png",
           "P5-02-课程工作台-已确认只读-底图.png", "P6-01-我的课程与成绩-底图.png"]
STATES = ["P1-02-登录-必填校验失败-底图.png", "P1-03-登录-凭据错误-底图.png", "P1-04-登录-提交中-底图.png",
          "P2-02-教师看板-加载中-底图.png", "P2-03-会话失效-返回登录-底图.png",
          "P3-01-我的课程-加载中-底图.png", "P3-02-我的课程-无课程-底图.png", "P3-03-我的课程-失败重试-底图.png",
          "P3-05-我的课程-搜索无匹配-底图.png", "P3-06-我的课程-新建课程弹窗-底图.png",
          "P4-02-班级与学生目录-加载中-底图.png", "P4-03-班级与学生目录-暂无班级-底图.png",
          "P4-04-班级与学生目录-该班尚无学生-底图.png", "P4-05-班级与学生目录-搜索无匹配-底图.png",
          "P4-06-班级与学生目录-失败重试-底图.png", "P4-07-班级与学生目录-添加学生弹窗-底图.png",
          "P5-03-课程工作台-加载中-底图.png", "P5-04-课程工作台-分组无成员-底图.png",
          "P5-05-课程工作台-搜索无匹配-底图.png", "P5-06-课程工作台-失败重试-底图.png",
          "P5-07-课程工作台-并发冲突保留输入-底图.png", "P5-08-课程工作台-分数非法-底图.png",
          "P6-02-我的课程与成绩-加载中-底图.png", "P6-03-我的课程与成绩-无课程-底图.png",
          "P6-04-我的课程与成绩-失败重试-底图.png", "P6-05-我的课程与成绩-筛选无匹配-底图.png"]
FACADES = ["门面-P1-01-登录.png", "门面-P2-01-教师看板.png", "门面-P3-04-我的课程.png",
           "门面-P4-01-班级与学生目录.png", "门面-P5-01-课程工作台（初始·草稿）.png", "门面-P6-01-我的课程与成绩.png"]

def overview(files, src_dir, out, cols=4, thumb_w=352):
    imgs = [Image.open(os.path.join(src_dir, f)).convert("RGB") for f in files]
    th = round(thumb_w * imgs[0].height / imgs[0].width)
    gap, pad = 10, 14
    rows = (len(imgs) + cols - 1) // cols
    W = pad * 2 + cols * thumb_w + (cols - 1) * gap
    H = pad * 2 + rows * th + (rows - 1) * gap
    canvas = Image.new("RGB", (W, H), "#E8EFF7")
    for i, im in enumerate(imgs):
        im = im.resize((thumb_w, th), Image.LANCZOS)
        r, c = divmod(i, cols)
        canvas.paste(im, (pad + c * (thumb_w + gap), pad + r * (th + gap)))
    canvas.save(out)
    print("OK", os.path.basename(out), canvas.size)

def make_3x2(files):
    outdir = os.path.join(BASE, "_3x2生图输入")
    os.makedirs(outdir, exist_ok=True)
    for f in files:
        im = Image.open(os.path.join(BASE, f)).convert("RGB")
        padded = Image.new("RGB", (1440, 960), "#FFFFFF")
        padded.paste(im, (0, 30))          # 上下各补 30px 白边 → 3:2
        padded = padded.resize((1536, 1024), Image.LANCZOS)
        name = f.replace("-底图.png", "-底图-3x2.png")
        padded.save(os.path.join(outdir, name))
    print("OK 3x2 x", len(files))

if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "all"
    if mode in ("base", "all"):
        overview(INITIAL, BASE, os.path.join(BASE, "_总览-7张底图.png"))
        make_3x2(INITIAL)
    if mode in ("states", "all"):
        overview(STATES, BASE, os.path.join(BASE, "_总览-其余状态(26张).png"))
    if mode in ("facade", "all"):
        overview(FACADES, FACADE, os.path.join(FACADE, "_总览-门面成图(6张).png"))
