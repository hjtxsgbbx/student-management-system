# -*- coding: utf-8 -*-
"""初始态底图生成 · 浅蓝教育风（7 张）
用法：python gen_bases.py       → 全部
      python gen_bases.py 3     → 只跑 P3（改一页只跑一页）
"""
import sys, os
from urllib.parse import quote
from palette import *
from raster_lib import (ic, badge, chip, meta, mitem, btn, input_fill, field, block_head,
                        panel, stat_card, notice, table, doc, shell, chead, cfoot, sgroup, srow,
                        userbar, side_head, ASSETS, empty_state, fld)
import raster_lib as L
from base_shell import (save, new_canvas, TEACHER, STUDENT, COURSES, CLASSES, UPDATED,
                        side_pending, side_quick, OUT, BADGE_ICON)

BG_URL = "file:///" + quote(os.path.join(ASSETS, "bg.png").replace("\\", "/"))

def _course_side_rows(counts=(("JAVA2026A", 8), ("WEB-101", 4), ("DB-201", 3), ("PY-101", 0)), cur=None):
    rows = ""
    for i, (name, code, bi, n, nr, fd) in enumerate(COURSES[:len(counts)]):
        code_s, n_s = counts[i]
        rows += srow(("badge", i), name, f"{code_s} · {n_s} 名学生", cur=(name == cur))
    return rows

def _classes_side_rows(cur="2026计算机应用1班", counts=None):
    rows = ""
    for i, (name, n, bi) in enumerate(CLASSES):
        nn = n if counts is None else counts[i]
        rows += srow(("badge", i), name, f"{nn} 名学生", cur=(name == cur))
    return rows

# ══════════════════════════ P1 登录 ══════════════════════════
SEAM = ["#D77FA8", "#D98F4A", "#C9A227", "#4FA8A0"]

def _login_card(user_val="", pwd_val="", name_err=None, pwd_err=None, notice_html="",
                btn_text="登录", btn_disabled=False, pwd_placeholder="口令"):
    def inp(icon, v, ph, err, note):
        bd = f"1.6px solid {DANGER}" if err else f"1px solid {LINE}"
        bg = "#fff" if err else "#F2F6FC"
        vv = v if v else f'<span style="color:{INK3}">{ph}</span>'
        e = f'<div class="ferr">{ic("alert",12,DANGER)} {note}</div>' if note else ""
        return (f'<div style="margin-bottom:14px"><div class="inp" style="height:42px;background:{bg};border:{bd}">'
                f'{ic(icon,15,INK3)}<span style="font-size:13.5px;color:{INK1}">{vv}</span></div>{e}</div>')
    btn_bg = "#8FB2DE" if btn_disabled else PRI
    notice_h = f'<div style="margin-bottom:16px">{notice_html}</div>' if notice_html else ""
    bricks = [
        ("users", "#D77FA8", "班级目录", "共享班级与学生"),
        ("edit", "#4FA8A0", "整班录入", "一次录入、整班确认"),
        ("clock", "#C9A227", "状态分档", "未录入不算 0 分"),
        ("shield", "#5B8ACF", "视角隔离", "师生各见其分"),
    ]
    bh = "".join(
        f'<div style="display:flex;gap:11px;align-items:center;background:rgba(255,255,255,.88);'
        f'border-radius:10px;padding:13px 14px">{badge(bi, c, tint="#fff", size=34, isize=16)}'
        f'<div><div style="font-size:13px;font-weight:700;color:{INK1}">{t}</div>'
        f'<div style="font-size:11px;color:{INK2};margin-top:2px">{d}</div></div></div>'
        for bi, c, t, d in bricks)
    return f"""
<div style="width:1040px;height:580px;border-radius:14px;overflow:hidden;display:flex;
  box-shadow:0 24px 70px rgba(30,55,100,.30)">
  <div style="width:497px;height:100%;background:linear-gradient(rgba(228,239,252,.55),rgba(228,239,252,.25)),url('{BG_URL}') center/cover;
       padding:44px 46px 34px;display:flex;flex-direction:column">
    <div style="display:flex;align-items:center;gap:13px">
      <div style="width:48px;height:48px;border-radius:14px;background:#fff;display:flex;align-items:center;justify-content:center;box-shadow:0 4px 14px rgba(30,55,100,.15)">{ic('logo',26,PRI,1.9)}</div>
    </div>
    <div style="margin-top:26px;font-size:23px;font-weight:800;color:{INK1}">成绩管理系统</div>
    <div style="margin-top:7px;font-size:13px;color:{INK2}">JavaWeb 应用开发 · 教学演示</div>
    <div style="margin-top:30px;display:grid;grid-template-columns:1fr 1fr;gap:13px">{bh}</div>
    <div style="flex:1"></div>
    <div style="font-size:11.5px;color:{INK2}">仅供教师与学生两类账号，不开放注册</div>
  </div>
  <div style="width:6px;height:100%;display:flex;flex-direction:column">
    {''.join(f'<span style="flex:1;background:{c}"></span>' for c in SEAM)}
  </div>
  <div style="flex:1;height:100%;background:#fff;padding:64px 56px 34px;display:flex;flex-direction:column">
    <div style="font-size:24px;font-weight:800;color:{INK1}">登录</div>
    <div style="margin-top:8px;font-size:13px;color:{INK2}">请使用教师或学生账号登录</div>
    <div style="margin-top:30px">{notice_h}
      {inp('user', user_val, '登录名，如 teacher01', name_err, name_err)}
      {inp('lock', pwd_val, pwd_placeholder, pwd_err, pwd_err)}
      <div style="height:44px;border-radius:9px;background:{btn_bg};color:#fff;display:flex;align-items:center;
        justify-content:center;font-size:14.5px;font-weight:700;margin-top:6px">{btn_text}</div>
    </div>
    <div style="flex:1"></div>
    <div style="border-top:1px solid {LINE};padding-top:16px;font-size:11.5px;color:{INK3};line-height:1.8">
      登录名与口令由教师创建，忘记口令请联系任课教师重置。<br>初始口令仅在创建时发放一次，请勿转借他人。</div>
  </div>
</div>"""

P1_NAMES = {
    "01": "P1-01-登录-底图.png",
    "02": "P1-02-登录-必填校验失败-底图.png",
    "03": "P1-03-登录-凭据错误-底图.png",
    "04": "P1-04-登录-提交中-底图.png",
}

def p1(state="01"):
    if state == "01":
        body = f'<div style="width:{VIEW_W}px;height:{VIEW_H}px;background:url(\'{BG_URL}\') center/cover;display:flex;align-items:center;justify-content:center">{_login_card()}</div>'
    elif state == "02":  # 必填校验失败：两个字段级就地报错
        body = f'<div style="width:{VIEW_W}px;height:{VIEW_H}px;background:url(\'{BG_URL}\') center/cover;display:flex;align-items:center;justify-content:center">{_login_card(name_err="请输入登录名", pwd_err="请输入口令")}</div>'
    elif state == "03":  # 凭据错误：错误条 + 保留登录名 + 清空口令
        n = notice("danger", "登录名或口令不正确（401 BAD_CREDENTIALS）。口令已清空，登录名已保留。", bold_prefix="凭据错误：")
        body = f'<div style="width:{VIEW_W}px;height:{VIEW_H}px;background:url(\'{BG_URL}\') center/cover;display:flex;align-items:center;justify-content:center">{_login_card(user_val="teacher01", notice_html=n)}</div>'
    elif state == "04":  # 提交中：按钮置灰 + 登录中…
        n = notice("info", "正在校验凭据…期间不响应再次点击。")
        body = f'<div style="width:{VIEW_W}px;height:{VIEW_H}px;background:url(\'{BG_URL}\') center/cover;display:flex;align-items:center;justify-content:center">{_login_card(user_val="teacher01", pwd_val="••••••", notice_html=n, btn_text="登录中…", btn_disabled=True)}</div>'
    return save(new_canvas(body), P1_NAMES[state])

# ══════════════════════════ P2 教师看板 ══════════════════════════
def p2(state="01"):
    side = (sgroup("概览", srow(("ic", "dash"), "看板总览", "身份与入口", cur=True)) +
            side_pending() +
            side_quick([("book", "我的课程", "4 门课程"), ("users", "班级与学生目录", "4 个班级")]))
    # P2-02 / P2-03 属于其余状态，见 gen_states.py

    # P2-01 正常
    head = chead("我的看板", meta([mitem("user", "李明"), mitem("grid", "教师 · teacher01", INK3)]),
                 right=chip("教师", PRI, PRI_TINT), lead_icon="dash")
    def entry(icon, color, title, desc, m1, m2):
        return (f'<div class="panel" style="flex:1;padding:24px 26px">'
                f'<div style="display:flex;align-items:center;gap:12px">{badge(icon,color,PRI_TINT,size=38,isize=18)}'
                f'<span style="font-size:15.5px;font-weight:700;color:{INK1}">{title}</span></div>'
                f'<div style="margin-top:14px;font-size:12.5px;color:{INK2};line-height:1.7">{desc}</div>'
                f'<div style="margin-top:14px">{meta([m1, m2])}</div>'
                f'<div style="margin-top:18px;display:flex;align-items:center;gap:3px;color:{PRI};font-size:13px;font-weight:700">进入 {ic("right",13,PRI,2)}</div></div>')
    cards = ('<div style="display:flex;gap:24px;margin-top:26px">' +
             entry("book", PRI, "我的课程", "创建与管理本人的课程，按班分组录入成绩。",
                   mitem("grid", "4 门课程"), mitem("users", "15 名学生")) +
             entry("users", "#4FA8A0", "班级与学生目录", "维护共享班级，添加学生并为其开通账号。",
                   mitem("users", "4 个班级"), mitem("user", "33 名学生")) + "</div>")
    acct = (f'<div class="panel" style="margin-top:24px;padding:22px 26px">'
            f'<div style="display:flex;align-items:baseline;gap:12px"><b style="font-size:14.5px;color:{INK1}">账号与身份</b>'
            f'<span style="font-size:12px;color:{INK3}">来自 GET /api/me</span></div>'
            f'<div style="display:flex;gap:80px;margin-top:18px">'
            + field("登录名", "teacher01") + field("姓名", "李明") + field("角色", "教师") + field("所属", "计算机系") +
            "</div></div>")
    expl = (f'<div class="panel" style="margin-top:24px;padding:22px 26px;display:flex;gap:14px">'
            f'{badge("shield", PRI, PRI_TINT, 38, 18)}<div>'
            f'<div style="font-size:14px;font-weight:700;color:{INK1}">为什么只看到这些?</div>'
            f'<div style="margin-top:8px;font-size:12.5px;color:{INK2};line-height:1.75">教师只能看到本人创建的课程与成绩单；班级与学生目录为全体教师共享，因此其他教师新建或改名的班级，刷新后也会出现在这里。</div>'
            f'<div style="margin-top:10px;font-size:11.5px;color:{INK3}">BR02 权限隔离 · BR05 班级快照</div></div></div>')
    foot = cfoot([("book", PRI, "4 门课程"), ("users", "#4FA8A0", "15 名学生"), ("home", "#D98F4A", "4 个班级")], UPDATED)
    html = shell("teacher", "dash", "我的看板", None, side, user=TEACHER, chead=head,
                 cbody=f'<div style="margin-top:8px;font-size:20px;font-weight:800;color:{INK1}">欢迎回来，李明</div>'
                       f'<div style="margin-top:8px;font-size:13px;color:{INK2}">你是教师，只能看到本人创建的课程与成绩单；班级与学生目录为全体教师共享。</div>'
                       + cards + acct + expl, cfoot=foot)
    return save(new_canvas(html), "P2-01-教师看板-底图.png")

# ══════════════════════════ P3 我的课程 ══════════════════════════
def _p3_side(empty=False):
    if empty:
        return (sgroup("本学期 · 0 门", srow(("ic", "clock"), "暂无课程", "创建后出现在这里", icol=INK3)) +
                side_pending(empty=True) +
                side_quick([("dash", "我的看板", "统计总览"), ("users", "班级与学生目录", "管理班级与成员")]))
    rows = "".join(srow(("badge", i), name, f"{code} · {n} 名学生") for i, (name, code, bi, n, nr, fd) in enumerate(COURSES))
    return (sgroup("本学期 · 4 门", rows) + side_pending() +
            side_quick([("dash", "我的看板", "统计总览"), ("users", "班级与学生目录", "管理班级与成员")]))

def _p3_course_row(i, name, code, n, nr, fd):
    b = badge(BADGE_ICON, BADGES[i], BADGE_TINTS[i])
    warn = mitem("clock", f"{nr} 项未录入", WARN, WARN) if nr else ""
    m = meta([mitem("grid", code), f'<span class="div" style="width:1px;height:12px;background:{LINE}"></span>',
              mitem("users", f"{n} 名学生")] + ([f'<span style="width:1px;height:12px;background:{LINE}"></span>', warn] if nr else []))
    nums = "".join(f'<div style="width:64px;text-align:right"><div style="font-family:{MONO};font-size:15px;font-weight:700;color:{INK1}">{v}</div><div style="font-size:11px;color:{INK3};margin-top:3px">{lb}</div></div>'
                   for v, lb in [(n, "学生"), (nr, "未录入"), (fd, "不及格")])
    return (f'<div style="display:flex;align-items:center;gap:14px;padding:17px 4px;border-bottom:1px solid #ECF1F8">'
            f'{b}<div style="flex:1;min-width:0"><div style="font-size:14px;font-weight:700;color:{INK1}">{name}</div>'
            f'<div style="margin-top:6px">{m}</div></div>{nums}'
            f'<span style="width:26px"></span>{ic("right",15,INK3,1.9)}</div>')

def p3(state="04"):
    if state == "04":
        rows = "".join(_p3_course_row(i, n, c, st, nr, fd) for i, (n, c, bi, st, nr, fd) in enumerate(COURSES))
        stats = (block_head("统计概览", "口径：只统计已加入课程；未录入不计为 0 分") +
                 '<div style="display:flex;gap:20px">' +
                 stat_card("users", "学生总数", "15", "本页 4 门课程合计", PRI, PRI_TINT) +
                 stat_card("clock", "未录入成绩", "3", "未录入不计为 0 分", WARN, WARN_BG) +
                 stat_card("warn", "不及格", "6", "已录入且低于 60 分", DANGER, DANGER_BG) + "</div>")
        head = chead("全部课程", meta([mitem("grid", "4 门课程"), mitem("users", "15 名学生")]),
                     right=btn("筛选", "ghost", "filter") + btn("排序", "ghost", "sort") + btn("+ 新建课程", "primary", "plus"))
        foot = cfoot([("grid", PRI, "4 门课程"), ("users", "#4FA8A0", "15 名学生"), ("clock", WARN, "3 项未录入"), ("warn", DANGER, "6 项不及格")], UPDATED)
        html = shell("teacher", "book", "我的课程", "搜索课程", _p3_side(), user=TEACHER, chead=head, cbody=rows + stats, cfoot=foot)
        return save(new_canvas(html), "P3-04-我的课程-底图.png")

    if state == "01":  # 加载中：列表骨架（保留徽章位）
        body = "".join(L.skel_row() for _ in range(4))
        body += (block_head("统计概览") + '<div style="display:flex;gap:20px">' +
                 "".join(f'<div class="panel" style="flex:1;padding:22px">{L.skel(90,12,6)}<div style="margin-top:12px">{L.skel(52,26,6)}</div><div style="margin-top:10px">{L.skel(120,11,6)}</div></div>' for _ in range(3)) + "</div>")
        head = chead("全部课程", meta([L.skel(70,12,6), L.skel(70,12,6)]),
                     right=btn("筛选", "ghost", "filter") + btn("排序", "ghost", "sort") + btn("+ 新建课程", "primary", "plus"))
        foot = cfoot([("info", INK3, "正在读取课程列表…")], UPDATED)
        html = shell("teacher", "book", "我的课程", "搜索课程", _p3_side(), user=TEACHER, chead=head, cbody=body, cfoot=foot)
        return save(new_canvas(html), "P3-01-我的课程-加载中-底图.png")

    if state == "02":  # 空 · 无课程：空态必须自带「新建课程」入口
        es = empty_state("books", "还没有创建任何课程",
                         "创建课程后，可以把学生按班级分组加入，再整班录入成绩。<br>学生只会看到你已经最终确认的成绩单。",
                         btn("+ 新建课程", "primary", "plus"), corner=PRI)
        side = (sgroup("本学期 · 0 门", srow(("ic", "clock"), "暂无课程", "创建后出现在这里", icol=INK3)) +
                side_pending(empty=True) +
                side_quick([("dash", "我的看板", "统计总览"), ("users", "班级与学生目录", "管理班级与成员")]))
        head = chead("全部课程", meta([mitem("grid", "0 门课程"), mitem("users", "0 名学生")]),
                     right=btn("筛选", "ghost", "filter") + btn("排序", "ghost", "sort") + btn("+ 新建课程", "primary", "plus"))
        foot = cfoot([("grid", INK3, "0 门课程"), ("users", INK3, "0 名学生"), ("clock", INK3, "0 项未录入"), ("warn", INK3, "0 项不及格")], "暂无数据")
        html = shell("teacher", "book", "我的课程", "搜索课程", side, user=TEACHER, chead=head, cbody=es, cfoot=foot)
        return save(new_canvas(html), "P3-02-我的课程-无课程-底图.png")

    if state == "03":  # 失败 ＋ 重试
        es = empty_state("alert", "课程列表读取失败",
                         "服务器暂时没有返回数据，<b>已填写的课程数据没有丢失</b>。<br>可以稍后重试；若反复失败，请联系管理员。",
                         btn("重试", "primary", "refresh"),
                         tone="danger",
                         )
        err_line = f'<div style="text-align:center;margin-top:-38px;font-size:11.5px;color:{INK3};font-family:{MONO}">500 INTERNAL_ERROR · 请求号 REQ-20260927-1831</div>'
        side = (sgroup("本学期 · —", srow(("ic", "clock"), "读取失败", "稍后重试", icol=DANGER)) +
                side_pending(empty=True) +
                side_quick([("dash", "我的看板", "统计总览"), ("users", "班级与学生目录", "管理班级与成员")]))
        head = chead("全部课程", meta([mitem("grid", "— 门课程"), mitem("users", "— 名学生")]),
                     right=btn("筛选", "ghost", "filter") + btn("排序", "ghost", "sort") + btn("+ 新建课程", "primary", "plus"))
        foot = cfoot([("alert", DANGER, "读取失败 500 INTERNAL_ERROR")], UPDATED)
        html = shell("teacher", "book", "我的课程", "搜索课程", side, user=TEACHER, chead=head, cbody=es + err_line, cfoot=foot)
        return save(new_canvas(html), "P3-03-我的课程-失败重试-底图.png")

    if state == "05":  # 搜索无匹配（主色系）
        q = "PY-9"
        es = empty_state("search", f"没有匹配「{q}」的课程",
                         f"没有课程名称或代码包含「{q}」。<br>试试其他关键词，或清除筛选查看全部 4 门课程。",
                         btn("清除筛选", "ghost", "x"), tone="search", corner=PRI)
        head = chead("全部课程", meta([mitem("filter", f"搜索：{q}", PRI, PRI), mitem("grid", "4 门课程 · 命中 0")]),
                     right=btn("筛选", "ghost", "filter") + btn("排序", "ghost", "sort") + btn("+ 新建课程", "primary", "plus"))
        foot = cfoot([("search", PRI, "搜索无匹配 · 命中 0 / 4 门")], UPDATED)
        html = shell("teacher", "book", "我的课程", f"{q}", _p3_side(), user=TEACHER, chead=head, cbody=es, cfoot=foot)
        return save(new_canvas(html), "P3-05-我的课程-搜索无匹配-底图.png")

    if state == "06":  # 新建课程弹窗（名称冲突落在字段上）
        base_rows = "".join(_p3_course_row(i, n, c, st, nr, fd) for i, (n, c, bi, st, nr, fd) in enumerate(COURSES))
        stats = (block_head("统计概览", "口径：只统计已加入课程；未录入不计为 0 分") +
                 '<div style="display:flex;gap:20px">' +
                 stat_card("users", "学生总数", "15", "本页 4 门课程合计", PRI, PRI_TINT) +
                 stat_card("clock", "未录入成绩", "3", "未录入不计为 0 分", WARN, WARN_BG) +
                 stat_card("warn", "不及格", "6", "已录入且低于 60 分", DANGER, DANGER_BG) + "</div>")
        head = chead("全部课程", meta([mitem("grid", "4 门课程"), mitem("users", "15 名学生")]),
                     right=btn("筛选", "ghost", "filter") + btn("排序", "ghost", "sort") + btn("+ 新建课程", "primary", "plus"))
        foot = cfoot([("grid", PRI, "4 门课程"), ("users", "#4FA8A0", "15 名学生"), ("clock", WARN, "3 项未录入"), ("warn", DANGER, "6 项不及格")], UPDATED)
        dlg_body = (
            fld("课程名称", f'<span style="font-size:13.5px;color:{INK1}">JavaWeb 应用开发</span>',
                note="你已经有一门同名课程（JAVA2026A），请换一个名称", error=True) +
            fld("课程代码", f'<span class="rbadge" style="width:18px;height:18px;background:{PRI_TINT}">{ic("grid",10,PRI)}</span><span style="font-family:{MONO};font-size:13px;color:{INK1};margin-left:8px">JAVA2026A</span>') +
            f'<div style="font-size:11.5px;color:{INK3}">课程代码与课程名称在创建后不可修改。</div>')
        dlg = L.dialog("新建课程", "课程代码在全体教师范围内唯一", dlg_body,
                       btn("取消", "ghost") + f'<span style="margin-left:10px"></span>' + btn("+ 创建课程", "primary", "plus"), w=520, icon_name="book")
        html = shell("teacher", "book", "我的课程", "搜索课程", _p3_side(), user=TEACHER, chead=head, cbody=base_rows + stats, cfoot=foot) + dlg
        return save(new_canvas(html), "P3-06-我的课程-新建课程弹窗-底图.png")

# ══════════════════════════ P4 班级与学生目录 ══════════════════════════
def _p4_side(cur="2026计算机应用1班", counts=None, empty=False):
    if empty:
        cls = sgroup("班级 · 0 个", srow(("ic", "users"), "暂无班级", "创建后出现在这里", icol=INK3))
    else:
        cls = sgroup("班级 · 4 个", _classes_side_rows(cur, counts))
    return (cls + side_quick([("plus", "新建班级", ""), ("import", "批量添加学生", "")], title="快捷操作"))

def _p4_students_table(rows, n=5):
    body = []
    for sno, name in rows:
        body.append([sno, name, "2026计算机应用1班",
                     f'<span style="display:inline-flex;align-items:center;gap:5px;color:{DANGER};font-size:12.5px;font-weight:600">{ic("trash",13,DANGER)}删除</span>'])
    return table(["学号", "姓名", "当前班级", "操作"], body, widths=[250, 200, 260, 200], mono_cols=(0,))

STU_PAGE1 = [("2026010101", "张伟"), ("2026010102", "李静"), ("2026010103", "王强"),
             ("2026010104", "赵敏"), ("2026010105", "陈晨")]

def _p4_head(name="2026计算机应用1班", count_label="6 名学生", right_extra=None, badge_idx=0, students_label=True):
    right = (right_extra or "") + btn("批量导入", "ghost", "import") + btn("+ 添加学生", "primary", "plus")
    bh = f'<span class="rbadge" style="width:32px;height:32px;background:{BADGE_TINTS[badge_idx]}">{ic("users",16,BADGES[badge_idx],1.9)}</span>'
    mm = mitem("users", count_label + " · 共享目录") if students_label else mitem("users", count_label)
    return bh + f'<span class="ct">{name}</span><span class="cm">{meta([mm])}</span>' + \
           f'<span style="margin-left:auto;display:flex;align-items:center;gap:16px">{right}</span>'

def p4(state="01"):
    if state == "01":
        tb = _p4_students_table(STU_PAGE1)
        pager = (f'<div style="display:flex;align-items:center;margin-top:12px;font-size:12px;color:{INK3}">'
                 f'共 6 名学生 · 第 1 / 2 页<span style="margin-left:auto;display:flex;gap:8px">'
                 f'<span class="inp" style="width:30px;height:28px;justify-content:center;background:#fff">{ic("left",13,INK3)}</span>'
                 f'<span class="inp" style="width:30px;height:28px;justify-content:center;background:#fff">{ic("right",13,INK3)}</span></span></div>')
        cls_info = (block_head("班级信息", "删除前会先检查下列关联（BR06）") +
            f'<div class="panel" style="padding:20px 24px;display:flex;gap:90px">'
            + field("班级名称", "2026计算机应用1班") + field("学生人数", "6 人")
            + field("被历史课程分组引用", "2 次") + field("历史成绩单", "1 份 · 仍可查") + "</div>")
        nt = notice("danger", "仍有 6 名学生，且被 2 个历史课程分组引用 → 删除会被拒绝（BR06）。历史成绩保持可查。")
        tool = ('<div style="display:flex;align-items:center;margin:18px 0 4px">' +
                input_fill(placeholder="按学号或姓名搜索", w=280) +
                f'<span style="margin-left:auto;display:flex;align-items:center;gap:5px;font-size:13px;font-weight:600;color:{INK2}">{ic("filter",14,INK2)}筛选</span></div>')
        foot = cfoot([("users", "#D98F4A", "4 个班级"), ("user", PRI, "33 名学生"), ("check", OK, "当前班级 6 名学生")], UPDATED)
        html = shell("teacher", "users", "班级与学生目录", "搜索班级", _p4_side(), user=TEACHER,
                     chead=_p4_head(), cbody=tool + tb + pager + cls_info + f'<div style="margin-top:16px">{nt}</div>', cfoot=foot)
        return save(new_canvas(html), "P4-01-班级与学生目录-底图.png")

    if state == "02":  # 加载中：两栏骨架
        side = ('<div class="sgroup"><div class="sgroup-h">正在读取共享班级…</div><div style="display:flex;flex-direction:column;gap:12px;padding:4px 8px">' +
                "".join(L.skel_row(30, (("70%", 12), ("45%", 10)), 10) for _ in range(4)) + "</div></div>")
        body = (f'<div style="display:flex;align-items:center;gap:12px"><span class="rbadge" style="width:32px;height:32px;background:{SKELE}"></span>{L.skel(170,15,6)}{L.skel(110,12,6)}</div>'
                + '<div style="margin-top:22px">' + L.skel(280, 34, 8) + "</div>"
                + '<div style="margin-top:18px">' + "".join(L.skel_row(34, (("30%", 13), ("26%", 13), ("26%", 13)), 12) for _ in range(5)) + "</div>")
        head = f'<span class="rbadge" style="width:32px;height:32px;background:{SKELE}"></span>{L.skel(160,15,6)}{L.skel(120,12,6)}'
        foot = cfoot([("info", INK3, "正在读取共享目录…")], UPDATED)
        html = shell("teacher", "users", "班级与学生目录", "搜索班级", side, user=TEACHER, chead=head, cbody=body, cfoot=foot)
        return save(new_canvas(html), "P4-02-班级与学生目录-加载中-底图.png")

    if state == "03":  # 空 · 暂无班级
        es = empty_state("users", "共享目录还没有班级",
                         "班级由全体教师共同维护：你新建的班级，其他教师刷新后也能看到。<br>先建一个班级，再往里添加学生。",
                         btn("+ 新建班级", "primary", "plus"), corner="#D98F4A")
        head = _p4_head("班级与学生目录", "0 个班级 · 共享目录", students_label=False, badge_idx=2)
        foot = cfoot([("users", INK3, "0 个班级"), ("user", INK3, "0 名学生")], "暂无数据")
        html = shell("teacher", "users", "班级与学生目录", "搜索班级", _p4_side(empty=True), user=TEACHER,
                     chead=head, cbody=es, cfoot=foot)
        return save(new_canvas(html), "P4-03-班级与学生目录-暂无班级-底图.png")

    if state == "04":  # 空 · 该班尚无学生（BR06 反面：绿条）
        es = empty_state("user", "这个班还没有学生",
                         "从共享目录逐个添加，或直接从已有班级整批导入。<br>添加学生时账号与档案一起创建。",
                         btn("+ 添加学生", "primary", "plus"))
        cls_info = (block_head("班级信息", "删除前会先检查下列关联（BR06）") +
            f'<div class="panel" style="padding:20px 24px;display:flex;gap:90px">'
            + field("班级名称", "2026计算机应用2班") + field("学生人数", "0 人")
            + field("被历史课程分组引用", "0 次") + field("历史成绩单", "无") + "</div>")
        nt = notice("ok", "0 名学生，且未被任何历史课程分组引用 → 目前可以删除（BR06）。")
        head = _p4_head("2026计算机应用2班", "0 名学生 · 共享目录", badge_idx=1)
        foot = cfoot([("users", "#D98F4A", "4 个班级"), ("user", PRI, "33 名学生"), ("info", INK3, "当前班级 0 名学生")], UPDATED)
        html = shell("teacher", "users", "班级与学生目录", "搜索班级", _p4_side(cur="2026计算机应用2班"), user=TEACHER,
                     chead=head, cbody=es + cls_info + f'<div style="margin-top:16px">{nt}</div>', cfoot=foot)
        return save(new_canvas(html), "P4-04-班级与学生目录-该班尚无学生-底图.png")

    if state == "05":  # 搜索无匹配：回显搜索词 + 「6 人中 0 人命中」
        q = "2026019999"
        es = empty_state("search", f"没有匹配「{q}」的学生",
                         f"<b>6 人中 0 人命中</b>。搜索依据是学号前缀或姓名片段。<br>这不是「该班没有学生」——清除筛选即可看到全班。",
                         btn("清除筛选", "ghost", "x"), tone="search", corner=PRI)
        pager = f'<div style="display:flex;align-items:center;margin-top:10px;font-size:12px;color:{INK3}">匹配 0 条 · 本班共 6 名学生</div>'
        tool = ('<div style="display:flex;align-items:center;margin:18px 0 4px">' +
                input_fill(value=q, w=280) +
                f'<span style="margin-left:auto;display:flex;align-items:center;gap:5px;font-size:13px;font-weight:600;color:{PRI}">{ic("filter",14,PRI)}筛选 · 未通过</span></div>')
        foot = cfoot([("users", "#D98F4A", "4 个班级"), ("user", PRI, "33 名学生"), ("search", PRI, "当前班级 6 名学生 · 命中 0")], UPDATED)
        head = _p4_head()
        html = shell("teacher", "users", "班级与学生目录", "搜索班级", _p4_side(), user=TEACHER,
                     chead=head, cbody=tool + es + pager, cfoot=foot)
        return save(new_canvas(html), "P4-05-班级与学生目录-搜索无匹配-底图.png")

    if state == "06":  # 失败 ＋ 重试
        es = empty_state("alert", "共享目录读取失败",
                         "服务器暂时没有返回数据，<b>班级与学生数据没有丢失</b>。<br>不得显示成「没有学生」；请重试。",
                         btn("重试", "primary", "refresh"), tone="danger")
        err_line = f'<div style="text-align:center;margin-top:-38px;font-size:11.5px;color:{INK3};font-family:{MONO}">500 INTERNAL_ERROR · 请求号 REQ-20260927-1842</div>'
        head = _p4_head("班级与学生目录", "— · 共享目录", students_label=False, badge_idx=0)
        foot = cfoot([("alert", DANGER, "读取失败 500 INTERNAL_ERROR")], UPDATED)
        html = shell("teacher", "users", "班级与学生目录", "搜索班级", _p4_side(), user=TEACHER,
                     chead=head, cbody=es + err_line, cfoot=foot)
        return save(new_canvas(html), "P4-06-班级与学生目录-失败重试-底图.png")

    if state == "07":  # 添加学生弹窗（预览态）
        tb = _p4_students_table(STU_PAGE1)
        tool = ('<div style="display:flex;align-items:center;margin:18px 0 4px">' +
                input_fill(placeholder="按学号或姓名搜索", w=280) +
                f'<span style="margin-left:auto;display:flex;align-items:center;gap:5px;font-size:13px;font-weight:600;color:{INK2}">{ic("filter",14,INK2)}筛选</span></div>')
        head = _p4_head()
        foot = cfoot([("users", "#D98F4A", "4 个班级"), ("user", PRI, "33 名学生"), ("check", OK, "当前班级 6 名学生")], UPDATED)
        body = (fld("学号", f'<span style="font-family:{MONO};font-size:13px;color:{INK1}">2026010107</span>') +
                fld("姓名", f'<span style="font-size:13.5px;color:{INK1}">孙悦</span>') +
                fld("初始口令", f'<span style="font-size:13px;color:{INK3}">由系统生成</span><span style="margin-left:auto">{ic("refresh",13,INK3)}</span>') +
                f'<div style="font-size:11.5px;color:{INK3};line-height:1.7">账号与档案一起创建（BR04，原子操作）；<br>初始凭据<b>只在创建结果里显示一次</b>，目录与列表永不重复显示。</div>')
        dlg = L.dialog("添加学生", "加入班级：2026计算机应用1班 · 学号在全体学生范围内唯一",
                       body, btn("取消", "ghost") + f'<span style="margin-left:10px"></span>' + btn("创建并开通账号", "primary", "plus"), w=560, icon_name="user")
        html = shell("teacher", "users", "班级与学生目录", "搜索班级", _p4_side(), user=TEACHER,
                     chead=head, cbody=tool + tb, cfoot=foot) + dlg
        return save(new_canvas(html), "P4-07-班级与学生目录-添加学生弹窗-底图.png")

# ══════════════════════════ P5 课程工作台 ══════════════════════════
def _p5_side(cur="2026计算机应用1班", subs=("4 人 · 草稿", "4 人 · 草稿")):
    g = (srow(("badge", 0), "2026计算机应用1班", subs[0], cur=True) +
         srow(("badge", 1), "2026计算机应用2班", subs[1]))
    return (sgroup("班级分组 · 2 个", g) +
            side_quick([("list", "全部成员", "8 人"), ("import", "按班批量加入", "")], title="成员与成绩") +
            side_quick([("gear", "课程设置", "")], title="课程管理"))

def _p5_head(right=None, batch=True):
    r = right if right is not None else (btn("+ 批量加入", "primary", "plus") if batch else "")
    return (f'<span class="rbadge" style="width:32px;height:32px;background:{PRI_TINT}">{ic("book",16,PRI,1.9)}</span>'
            f'<span class="ct">JavaWeb 应用开发</span><span class="cm">{meta([mitem("grid","JAVA2026A"),mitem("users","8 名成员"),mitem("layers","2 个班级分组")])}</span>'
            f'<span style="margin-left:auto;display:flex;align-items:center;gap:16px">{r}</span>')

def _p5_tabs(cur="成绩录入"):
    t = ""
    for name in ["成绩录入", "成员管理", "作业", "设置"]:
        c = cur == name
        col = PRI if c else INK2
        w = f'border-bottom:2.5px solid {PRI};' if c else ""
        t += f'<span style="font-size:13.5px;font-weight:{700 if c else 600};color:{col};padding:14px 2px 12px;margin-right:26px;{w}">{name}</span>'
    return f'<div style="display:flex;border-bottom:1px solid {LINE};margin-top:4px">{t}</div>'

def _p5_toolrow(sel="2026计算机应用1班", chip_html=None, note="整张覆盖暂存 · 带版本号 · 校验范围含其他分页", search_q=None):
    ch = chip_html or chip("草稿 · 未确认", WARN, WARN_BG)
    return (f'<div style="display:flex;align-items:center;gap:14px;margin:18px 0 6px">'
            f'<span class="inp" style="width:250px;background:#fff;justify-content:space-between">'
            f'<span style="font-size:13px;font-weight:600;color:{INK1}">{sel}</span>{ic("down",14,INK3)}</span>{ch}'
            f'<span style="margin-left:auto;font-size:11.5px;color:{INK3}">{note}</span></div>')

def _score_cell(v):
    if v is None:
        return '<span class="score-box dash">未录入</span>'
    return f'<span class="score-box">{v:g}</span>' if isinstance(v, float) or isinstance(v, int) else v

def _p5_scores_table(scores, chips=None, plain=False):
    rows = []
    for i, (sno, name, v) in enumerate(scores):
        if plain:
            sc = f'<span class="score-plain">{v:g}</span>'
        else:
            sc = _score_cell(v)
        st = chips[i] if chips else (chip("未录入", WARN, WARN_BG) if v is None else chip("已录入", OK, OK_BG))
        rows.append([sno, name, sc, st])
    return table(["学号", "姓名", "成绩", "状态"], rows, widths=[250, 220, 320, 220], mono_cols=(0,))

SCORES_DRAFT = [("2026010101", "张伟", None), ("2026010102", "李静", 0), ("2026010103", "王强", 59.9), ("2026010104", "赵敏", 60)]
SCORES_CONF = [("2026010101", "张伟", 78), ("2026010102", "李静", 91.5), ("2026010103", "王强", 63), ("2026010104", "赵敏", 55)]

def _p5_pending_block():
    hd = block_head("本班待处理", "未填好前不能整班确认（BR10）")
    n1 = notice("warn", "1 名成员尚未录入成绩：张伟 · 2026010101 —— 未录入不计为 0 分（BR08）。", bold_prefix="")
    n2 = notice("danger", "2 名成员不及格：李静 0.0 · 王强 59.9 —— 已录入且低于及格线 60 分。", bold_prefix="")
    return hd + f'<div style="display:flex;flex-direction:column;gap:10px">{n1}{n2}</div>'

def p5(state="01"):
    if state == "01":
        tb = _p5_scores_table(SCORES_DRAFT)
        foot = (f'<div class="cfoot">'
                f'<span style="font-size:12px;color:{INK3}">本页 4 名成员 · 未录入 1 名 · 不及格 2 名 · 本班共 8 名成员（含其他分页）</span>'
                f'<span style="margin-left:auto;display:flex;gap:14px;align-items:center">{btn("暂存草稿","ghost","edit")}{btn("✓ 最终确认","primary")}</span></div>')
        html = shell("teacher", "layers", "JavaWeb 应用开发", "搜索成员", _p5_side(), user=TEACHER,
                     chead=_p5_head(), cbody=_p5_tabs() + _p5_toolrow() + tb + _p5_pending_block(), cfoot=foot)
        return save(new_canvas(html), "P5-01-课程工作台-成绩录入草稿-底图.png")

    if state == "02":  # 只读 · 已确认：中性色提示条、纯文本分数、无批量加入
        neutral = notice("neutral", "整班永久只读：确认于 2026-09-27 15:42 · 确认人 王芳（t_02）。同课程其他班级不受影响（BR10）。")
        chips = [chip("已确认", OK, OK_BG)] * 4
        tb = _p5_scores_table(SCORES_CONF, chips, plain=True)
        foot = (f'<div class="cfoot">'
                f'<span style="font-size:12px;color:{INK3}">本页 4 名成员 · 未录入 0 名 · 不及格 1 名 · 本班共 8 名成员（含其他分页）</span>'
                f'<span style="margin-left:auto;display:flex;gap:14px;align-items:center">{chip("已确认 · 整班永久只读", OK, OK_BG)}</span></div>')
        html = shell("teacher", "layers", "JavaWeb 应用开发", "搜索成员",
                     _p5_side(subs=("4 人 · 已确认", "4 人 · 草稿")), user=TEACHER,
                     chead=_p5_head(batch=False),
                     cbody=_p5_tabs() + _p5_toolrow(chip_html=chip("已确认 · 整班永久只读", OK, OK_BG)) + tb +
                           f'<div style="margin-top:22px">{neutral}</div>', cfoot=foot)
        return save(new_canvas(html), "P5-02-课程工作台-已确认只读-底图.png")

# ══════════════════════════ P6 我的课程与成绩 ══════════════════════════
def _p6_side(cur="全部课程", counts=(4, 1, 2, 1)):
    rows = (
        srow(("ic", "list"), "全部课程", f"{counts[0]} 门", cur=(cur == "全部课程")) +
        srow(("ic", "check"), "已通过", f"{counts[1]} 门", cur=(cur == "已通过"), icol=OK, name_color=(OK if cur == "已通过" else None)) +
        srow(("ic", "x"), "未通过", f"{counts[2]} 门", cur=(cur == "未通过"), icol=DANGER, name_color=(DANGER if cur == "未通过" else None)) +
        srow(("ic", "clock"), "未公布", f"{counts[3]} 门", cur=(cur == "未公布"), icol=WARN, name_color=(WARN if cur == "未公布" else None)))
    mine = sgroup("我的信息", srow(("ic", "grid"), "学号 2026010101", "") +
                  srow(("ic", "users"), "2026计算机应用1班", "当前班级"))
    return sgroup("按状态筛选 · 4 门", rows) + mine

P6_ITEMS = [  # (名称, 代码, badge序, 分数或None, 标签, meta)
    ("JavaWeb 应用开发", "JAVA2026A", 0, None, ("未公布", WARN, WARN_BG), "教师尚未最终确认整班成绩单"),
    ("Web 前端基础", "WEB-101", 1, "88.5", ("已通过", OK, OK_BG), "已到通过线 60 分"),
    ("数据库应用", "DB-201", 2, "42.0", ("未通过", DANGER, DANGER_BG), "低于通过线 60 分"),
    ("Python 程序设计（提高）", "PY-301", 3, "0.0", ("未通过", DANGER, DANGER_BG), "低于通过线 60 分 · 0 分是真实分数"),
]

def _p6_row(item):
    name, code, bi, score, (lb, fg, bg), m = item
    dv = f'<span style="width:1px;height:12px;background:{LINE};display:inline-block"></span>'
    sc = f'<span style="width:26px;height:4px;border-radius:3px;background:{INK3};display:inline-block"></span>' if score is None \
         else f'<span style="font-family:{MONO};font-size:19px;font-weight:700;color:{INK1}">{score}</span>'
    return (f'<div style="display:flex;align-items:center;gap:14px;padding:16px 4px;border-bottom:1px solid #ECF1F8">'
            f'{badge(BADGE_ICON, BADGES[bi], BADGE_TINTS[bi])}'
            f'<div style="flex:1"><div style="font-size:14px;font-weight:700;color:{INK1}">{name}</div>'
            f'<div style="margin-top:5px">{meta([mitem("grid", code), dv, mitem("info", m)])}</div></div>'
            f'{sc}<span style="width:18px"></span>{chip(lb, fg, bg)}</div>')

def p6(state="01"):
    if state == "01":
        rows = "".join(_p6_row(it) for it in P6_ITEMS)
        info = notice("info", "「未公布」表示教师尚未最终确认整班成绩单，此时不显示分数，也不代表未通过；「0 分」是真实分数，计入未通过。")
        a_bar = (f'<div class="panel" style="padding:16px 22px;display:flex;align-items:center;gap:13px;margin-top:6px">'
                 f'{badge("user", "#D98F4A", BADGE_TINTS[2], 38, 18)}'
                 f'<div><div style="font-size:14.5px;font-weight:700;color:{INK1}">张伟</div>'
                 f'<div style="font-size:12px;color:{INK3};margin-top:2px">学号 2026010101 · 2026计算机应用1班</div></div>'
                 f'<span style="margin-left:auto;font-size:12.5px;color:{INK2}">共 4 门 · <span style="color:{OK};font-weight:600">已通过 1</span> · <span style="color:{DANGER};font-weight:600">未通过 2</span> · <span style="color:{WARN};font-weight:600">未公布 1</span></span></div>')
        blk = block_head("我的课程", "已加入的全部课程，含尚未公布成绩的")
        head = chead("我的课程与成绩", meta([mitem("user", "张伟"), mitem("users", "2026计算机应用1班")]), lead_icon="book")
        foot = cfoot([("grid", PRI, "共 4 门课程"), ("check", OK, "1 门已通过"), ("x", DANGER, "2 门未通过"), ("clock", WARN, "1 门未公布")], "通过线 60 分 · " + UPDATED)
        html = shell("student", "book", "我的课程与成绩", None, _p6_side(), user=STUDENT,
                     chead=head, cbody=a_bar + blk + rows + f'<div style="margin-top:18px">{info}</div>', cfoot=foot)
        return save(new_canvas(html), "P6-01-我的课程与成绩-底图.png")

def main(only=None):
    jobs = {"1": lambda: p1("01"), "2": lambda: p2("01"), "3": lambda: p3("04"),
            "4": lambda: p4("01"), "5": lambda: (p5("01"), p5("02")), "6": lambda: p6("01")}
    for k in ([only] if only else ["1", "2", "3", "4", "5", "6"]):
        jobs[k]()
        print("P%s done" % k)

if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)
