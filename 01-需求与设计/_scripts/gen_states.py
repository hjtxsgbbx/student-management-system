# -*- coding: utf-8 -*-
"""其余状态底图生成（26 张）
用法：python gen_states.py        → 全部
      python gen_states.py p5     → 只跑 P5
"""
import sys
from palette import *
from raster_lib import (ic, badge, chip, meta, mitem, btn, input_fill, field, block_head,
                        panel, stat_card, notice, table, shell, chead, cfoot, sgroup, srow,
                        empty_state, fld)
import raster_lib as R
from base_shell import save, new_canvas, TEACHER, STUDENT, UPDATED, side_pending, side_quick
import gen_bases as B

# ══════════════════════════ P1 / P3 / P4 的状态在 gen_bases 内 ══════════════════════════

# ══════════════════════════ P2 ══════════════════════════
def p2_02():
    """加载中：轨道与侧栏骨架化，不显示退出按钮"""
    sk_side = ('<div class="sgroup"><div class="sgroup-h">正在获取身份…</div>'
               '<div style="display:flex;flex-direction:column;gap:14px;padding:6px 8px">'
               + "".join(f'<div style="display:flex;gap:10px;align-items:center">{R.skel(30,30,15)}'
                         f'<div>{R.skel(120,12)}<div style="margin-top:7px">{R.skel(78,10)}</div></div></div>'
                         for _ in range(3)) + "</div></div>")
    body_c = (f'<div style="margin-top:8px">{R.skel(220,22,6)}</div>'
              f'<div style="margin-top:12px">{R.skel(430,13,6)}</div>'
              f'<div style="display:flex;gap:24px;margin-top:30px">'
              + "".join(f'<div class="panel" style="flex:1;padding:24px">{R.skel(38,38,19)}'
                        f'<div style="margin-top:16px">{R.skel(90,15,6)}</div>'
                        f'<div style="margin-top:10px">{R.skel(215,12,6)}</div>'
                        f'<div style="margin-top:18px">{R.skel(60,13,6)}</div></div>' for _ in range(2))
              + "</div>"
              + f'<div class="panel" style="margin-top:24px;padding:24px">{R.skel(110,14,6)}'
              + '<div style="display:flex;gap:80px;margin-top:20px">'
              + "".join(f'<div>{R.skel(44,10,5)}<div style="margin-top:9px">{R.skel(88,14,6)}</div></div>' for _ in range(4))
              + "</div></div>")
    head = f'<span class="rbadge" style="width:30px;height:30px;background:{SKELE}"></span>{R.skel(84,15,6)}{R.skel(150,12,6)}'
    foot = cfoot([("info", INK3, "正在获取当前身份…")], "侧栏与内容区骨架化 · 不显示退出按钮")
    html = shell("teacher", "dash", "我的看板", None, sk_side, user=TEACHER, chead=head, cbody=body_c, cfoot=foot)
    return save(new_canvas(html), "P2-02-教师看板-加载中-底图.png")

def p2_03():
    """会话失效 → 直接落回登录页并叠「登录已过期」说明，不显示任何业务数据"""
    n = notice("warn", "登录已过期，请重新登录（401 UNAUTHORIZED）。为保护数据，已退出原页面且不保留任何业务内容。", bold_prefix="会话已失效：")
    body = (f'<div style="width:{VIEW_W}px;height:{VIEW_H}px;background:url(\'{B.BG_URL}\') center/cover;'
            f'display:flex;align-items:center;justify-content:center">{B._login_card(notice_html=n)}</div>')
    return save(new_canvas(body), "P2-03-会话失效-返回登录-底图.png")

# ══════════════════════════ P5 ══════════════════════════
def _p5_foot(left, right_html=None):
    r = right_html
    if r is None:
        r = f'<span style="margin-left:auto;display:flex;gap:14px;align-items:center">{btn("暂存草稿","ghost","edit")}{btn("✓ 最终确认","primary")}</span>'
    return f'<div class="cfoot"><span style="font-size:12px;color:{INK3}">{left}</span>{r}</div>'

def p5_03():
    """加载中：表格骨架（保留徽章位与成绩框位），侧栏照常"""
    rows = "".join(
        f'<div style="display:flex;align-items:center;gap:12px;padding:13px 8px;border-bottom:1px solid #ECF1F8">'
        f'{R.skel(96,13,6)}{R.skel(60,13,6)}<span style="flex:1"></span>'
        f'<span class="score-box" style="background:{SKELE}"></span>{R.skel(52,22,5)}</div>'
        for _ in range(4))
    tb = (f'<div style="display:flex;gap:12px;padding:10px 8px;border-bottom:1px solid {LINE}">'
          + "".join(f'<span style="font-size:12px;color:{INK3};width:{w}px">{h}</span>' for h, w in [("学号", 250), ("姓名", 220), ("成绩", 320), ("状态", 220)]) + "</div>" + rows)
    foot = _p5_foot("正在读取成绩单… · 整张覆盖暂存 · 带版本号")
    html = shell("teacher", "layers", "JavaWeb 应用开发", "搜索成员", B._p5_side(), user=TEACHER,
                 chead=B._p5_head(), cbody=B._p5_tabs() + B._p5_toolrow(chip_html=chip("读取中…", INK2, "#F1F4F8")) + tb, cfoot=foot)
    return save(new_canvas(html), "P5-03-课程工作台-加载中-底图.png")

def p5_04():
    """空 · 该分组没有成员：空态必须给出路"""
    es = empty_state("users", "这个分组还没有成员",
                     "成员被全部移除后，分组不会残留在这里。<br>可以从共享目录逐个加入，或按班级整批加入。",
                     btn("+ 按班批量加入", "primary", "plus") + btn("从共享目录加入", "ghost", "user"))
    foot = _p5_foot("本班共 0 名成员 · 未录入 0 名 · 不及格 0 名")
    html = shell("teacher", "layers", "JavaWeb 应用开发", "搜索成员", B._p5_side(), user=TEACHER,
                 chead=B._p5_head(), cbody=B._p5_tabs() + B._p5_toolrow() + es, cfoot=foot)
    return save(new_canvas(html), "P5-04-课程工作台-分组无成员-底图.png")

def p5_05():
    """搜索无匹配：落在「成员管理」选项卡（成绩录入页本就没有搜索框）"""
    q = "2026019999"
    es = empty_state("search", f"没有匹配「{q}」的成员",
                     "<b>8 名成员中 0 人命中</b>。搜索依据是学号前缀或姓名片段。<br>这不是「没有成员」——清除筛选即可看到全部成员。",
                     btn("清除筛选", "ghost", "x"), tone="search", corner=PRI)
    search = ('<div style="display:flex;align-items:center;gap:14px;margin:18px 0 4px">'
              + input_fill(value=q, w=280) + "</div>")
    foot = _p5_foot("搜索无匹配 · 命中 0 / 8 名成员")
    html = shell("teacher", "layers", "JavaWeb 应用开发", q, B._p5_side(), user=TEACHER,
                 chead=B._p5_head(), cbody=B._p5_tabs("成员管理") + search + es, cfoot=foot)
    return save(new_canvas(html), "P5-05-课程工作台-搜索无匹配-底图.png")

def p5_06():
    """失败 ＋ 重试"""
    es = empty_state("alert", "成绩单读取失败",
                     "服务器暂时没有返回数据，<b>已暂存的分数没有丢失</b>。<br>不得显示成「该分组没有成员」；请重试。",
                     btn("重试", "primary", "refresh"), tone="danger")
    err_line = f'<div style="text-align:center;margin-top:-38px;font-size:11.5px;color:{INK3};font-family:{MONO}">500 INTERNAL_ERROR · 请求号 REQ-20260927-1857</div>'
    foot = _p5_foot("读取失败 500 INTERNAL_ERROR · 未录入 — · 不及格 —")
    html = shell("teacher", "layers", "JavaWeb 应用开发", "搜索成员", B._p5_side(), user=TEACHER,
                 chead=B._p5_head(), cbody=B._p5_tabs() + B._p5_toolrow() + es + err_line, cfoot=foot)
    return save(new_canvas(html), "P5-06-课程工作台-失败重试-底图.png")

def p5_07():
    """并发冲突 · 保留已填输入（BR12：并列两个动作，不自动重试）"""
    n = notice("danger", "成绩单已被其他教师修改（服务器版本 v7，你基于 v6 编辑）。你的输入已保留，请核对后再保存（BR12）。不会自动覆盖。", bold_prefix="保存失败：")
    chips = [chip("待保存", WARN, WARN_BG)] * 4
    tb = B._p5_scores_table([("2026010101", "张伟", 85), ("2026010102", "李静", 0),
                             ("2026010103", "王强", 59.9), ("2026010104", "赵敏", 60)], chips)
    ver = (block_head("保存状态", "冲突时保留拟填值，不自动覆盖任何人（BR12）") +
           f'<div class="panel" style="padding:20px 24px;display:flex;gap:90px">'
           + field("你编辑的版本", "v6") + field("服务器当前版本", "v7")
           + field("冲突时间", "2026-09-27 22:41") + field("你的输入", "已保留 · 待核对") + "</div>")
    foot = (f'<div class="cfoot"><span style="font-size:12px;color:{INK3}">本页 4 名成员 · 修改尚未保存到服务器</span>'
            f'<span style="margin-left:auto;display:flex;gap:14px;align-items:center">'
            f'{btn("保留我填的", "primary", "check")}{btn("查看最新值", "ghost")}</span></div>')
    html = shell("teacher", "layers", "JavaWeb 应用开发", "搜索成员", B._p5_side(), user=TEACHER,
                 chead=B._p5_head(), cbody=B._p5_tabs() + B._p5_toolrow(note="暂存／确认按整张成绩单，不只当前页") +
                                      f'<div style="margin:12px 0 4px">{n}</div>' + tb + ver, cfoot=foot)
    return save(new_canvas(html), "P5-07-课程工作台-并发冲突保留输入-底图.png")

def p5_08():
    """分数非法：提示条点名到人 + 输入框描红（400 INVALID_SCORE）"""
    n = notice("danger", "分数非法：王强 · 2026010103 · 100.55 —— 分数必须为 0—100 且最多一位小数。本次没有保存任何一行（400 INVALID_SCORE，不做部分保存）。", bold_prefix="存在非法分数：")
    rows = [
        [("2026010101", "张伟", None), chip("未录入", WARN, WARN_BG)],
        [("2026010102", "李静", 0), chip("已录入", OK, OK_BG)],
        [("2026010103", "王强", None), chip("非法", DANGER, DANGER_BG)],
        [("2026010104", "赵敏", 60), chip("已录入", OK, OK_BG)],
    ]
    trows = []
    for (sno, name, v), st in rows:
        if sno == "2026010103":
            sc = '<span class="score-box err">100.55</span>'
        else:
            sc = B._score_cell(v)
        trows.append([sno, name, sc, st])
    tb = table(["学号", "姓名", "成绩", "状态"], trows, widths=[250, 220, 320, 220], mono_cols=(0,))
    foot = _p5_foot("本页 4 名成员 · 存在非法分数 · 修改尚未保存", )
    html = shell("teacher", "layers", "JavaWeb 应用开发", "搜索成员", B._p5_side(), user=TEACHER,
                 chead=B._p5_head(), cbody=B._p5_tabs() + B._p5_toolrow() +
                                      f'<div style="margin:12px 0 6px">{n}</div>' + tb + B._p5_pending_block(), cfoot=foot)
    return save(new_canvas(html), "P5-08-课程工作台-分数非法-底图.png")

# ══════════════════════════ P6 ══════════════════════════
def _p6_abar(name="张伟", sub="学号 2026010101 · 2026计算机应用1班", right=None, initial_badge="#D98F4A"):
    right = right or (f'共 4 门 · <span style="color:{OK};font-weight:600">已通过 1</span> · '
                      f'<span style="color:{DANGER};font-weight:600">未通过 2</span> · '
                      f'<span style="color:{WARN};font-weight:600">未公布 1</span>')
    return (f'<div class="panel" style="padding:16px 22px;display:flex;align-items:center;gap:13px;margin-top:6px">'
            f'{badge("user", initial_badge, BADGE_TINTS[2], 38, 18)}'
            f'<div><div style="font-size:14.5px;font-weight:700;color:{INK1}">{name}</div>'
            f'<div style="font-size:12px;color:{INK3};margin-top:2px">{sub}</div></div>'
            f'<span style="margin-left:auto;font-size:12.5px;color:{INK2}">{right}</span></div>')

def p6_02():
    """加载中：A 区骨架 + 列表骨架"""
    a = (f'<div class="panel" style="padding:16px 22px;display:flex;align-items:center;gap:13px;margin-top:6px">'
         f'{R.skel(38,38,19)}<div>{R.skel(60,14,6)}<div style="margin-top:8px">{R.skel(190,11,6)}</div></div>'
         f'<span style="margin-left:auto">{R.skel(230,12,6)}</span></div>')
    rows = "".join(f'<div style="display:flex;align-items:center;gap:14px;padding:17px 4px;border-bottom:1px solid #ECF1F8">'
                   f'{R.skel(40,40,20)}<div style="flex:1">{R.skel(150,13,6)}<div style="margin-top:9px">{R.skel(220,11,6)}</div></div>'
                   f'{R.skel(60,20,6)}<span style="width:18px"></span>{R.skel(52,23,6)}</div>' for _ in range(4))
    blk = block_head("我的课程", "已加入的全部课程，含尚未公布成绩的")
    head = chead("我的课程与成绩", meta([R.skel(50,12,6), R.skel(130,12,6)]), lead_icon="book")
    foot = cfoot([("info", INK3, "正在读取身份、班级、课程与成绩…")], UPDATED)
    html = shell("student", "book", "我的课程与成绩", None, B._p6_side(), user=STUDENT,
                 chead=head, cbody=a + blk + rows, cfoot=foot)
    return save(new_canvas(html), "P6-02-我的课程与成绩-加载中-底图.png")

def p6_03():
    """空 · 无课程：「没有课」≠「成绩没出」"""
    es = empty_state("book", "还没有加入任何课程",
                     "课程由任课教师添加；被加入并公布成绩后，分数会出现在这里。<br>这与「成绩未公布」是两回事。",
                     corner=PRI)
    a = _p6_abar(right='共 0 门 · <span style="color:%s;font-weight:600">已通过 0</span> · <span style="color:%s;font-weight:600">未通过 0</span> · <span style="color:%s;font-weight:600">未公布 0</span>' % (OK, DANGER, WARN))
    blk = block_head("我的课程", "已加入的全部课程，含尚未公布成绩的")
    head = chead("我的课程与成绩", meta([mitem("user", "张伟"), mitem("users", "2026计算机应用1班")]), lead_icon="book")
    foot = cfoot([("grid", INK3, "共 0 门课程"), ("check", INK3, "0 门已通过"), ("x", INK3, "0 门未通过"), ("clock", INK3, "0 门未公布")], "暂无数据")
    html = shell("student", "book", "我的课程与成绩", None, B._p6_side(counts=(0, 0, 0, 0)), user=STUDENT,
                 chead=head, cbody=a + blk + es, cfoot=foot)
    return save(new_canvas(html), "P6-03-我的课程与成绩-无课程-底图.png")

def p6_04():
    """失败 ＋ 重试"""
    es = empty_state("alert", "课程与成绩读取失败",
                     "服务器暂时没有返回数据，<b>你的成绩记录没有丢失</b>。<br>不得显示成「无课程」；请重试。",
                     btn("重试", "primary", "refresh"), tone="danger")
    err_line = f'<div style="text-align:center;margin-top:-38px;font-size:11.5px;color:{INK3};font-family:{MONO}">500 INTERNAL_ERROR · 请求号 REQ-20260927-1903</div>'
    head = chead("我的课程与成绩", meta([mitem("user", "张伟"), mitem("users", "2026计算机应用1班")]), lead_icon="book")
    foot = cfoot([("alert", DANGER, "读取失败 500 INTERNAL_ERROR")], UPDATED)
    html = shell("student", "book", "我的课程与成绩", None, B._p6_side(), user=STUDENT,
                 chead=head, cbody=es + err_line, cfoot=foot)
    return save(new_canvas(html), "P6-04-我的课程与成绩-失败重试-底图.png")

def p6_05():
    """筛选无匹配（样例：李静 —— seed 主数据凑不出这一档，header 写明是谁）"""
    es = empty_state("search", "筛选「未通过」下没有课程",
                     "<b>4 门课程中 0 门命中</b>。李静的全部课程都已通过。<br>这不是「无课程」——清除筛选即可查看全部。",
                     btn("清除筛选", "ghost", "x"), tone="search", corner=PRI)
    a = _p6_abar("李静", "学号 2026010102 · 2026计算机应用1班（样例数据）",
                 right=f'共 4 门 · <span style="color:{OK};font-weight:600">已通过 4</span> · 未通过 0 · 未公布 0')
    blk = block_head("我的课程", "筛选档：未通过 · 4 门中 0 门命中")
    head = chead("我的课程与成绩", meta([mitem("user", "李静（样例）"), mitem("filter", "未通过", PRI, PRI)]), lead_icon="book")
    foot = cfoot([("search", PRI, "筛选「未通过」· 命中 0 / 4 门")], "通过线 60 分 · " + UPDATED)
    html = shell("student", "book", "我的课程与成绩", None, B._p6_side(cur="未通过"), user=STUDENT,
                 chead=head, cbody=a + blk + es, cfoot=foot)
    return save(new_canvas(html), "P6-05-我的课程与成绩-筛选无匹配-底图.png")

# ══════════════════════════ 调度 ══════════════════════════
JOBS = {
    "p1": lambda: (B.p1("02"), B.p1("03"), B.p1("04")),
    "p2": lambda: (p2_02(), p2_03()),
    "p3": lambda: (B.p3("01"), B.p3("02"), B.p3("03"), B.p3("05"), B.p3("06")),
    "p4": lambda: (B.p4("02"), B.p4("03"), B.p4("04"), B.p4("05"), B.p4("06"), B.p4("07")),
    "p5": lambda: (p5_03(), p5_04(), p5_05(), p5_06(), p5_07(), p5_08()),
    "p6": lambda: (p6_02(), p6_03(), p6_04(), p6_05()),
}

def main(only=None):
    for k in ([only] if only else list(JOBS)):
        JOBS[k]()
        print(k, "done")

if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)
