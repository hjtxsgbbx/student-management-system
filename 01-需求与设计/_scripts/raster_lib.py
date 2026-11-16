# -*- coding: utf-8 -*-
"""位图 UI 库（HTML 组件版）· 浅蓝教育风 v2.0
与旧版 raster_lib 的职责一致：骨架层 / 构件层 / 状态层三层组件，返回 HTML 片段。
渲染器改为「Edge 无头浏览器截图」：真实字体度量、2× 清晰边缘由浏览器负责。
"""
import os, subprocess, tempfile, uuid
from palette import *

ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")
BUILD  = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_build")
EDGE   = r"C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"

# ─────────────────────────── 图标（线性 SVG） ───────────────────────────
_P = {
 "logo":    '<path d="M4 5h9a3 3 0 0 1 3 3v9a2.5 2.5 0 0 0-2.5-1H4z"/><path d="M20 5h-2.2c-.5 0-1 .1-1.3.4"/>',
 "dash":    '<rect x="3.5" y="3.5" width="7" height="7" rx="1.5"/><rect x="13.5" y="3.5" width="7" height="7" rx="1.5"/><rect x="3.5" y="13.5" width="7" height="7" rx="1.5"/><rect x="13.5" y="13.5" width="7" height="7" rx="1.5"/>',
 "book":    '<path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H19v15H6.5A2.5 2.5 0 0 0 4 20.5z"/><path d="M4 18.5A2.5 2.5 0 0 1 6.5 16H19"/>',
 "users":   '<circle cx="9" cy="8.5" r="3.2"/><path d="M3.5 19c.6-3 2.8-4.8 5.5-4.8s4.9 1.8 5.5 4.8"/><path d="M15.5 5.8a3.2 3.2 0 0 1 0 5.4"/><path d="M17.5 14.6c1.7.7 2.7 2.2 3 4.4"/>',
 "layers":  '<path d="M12 3.5 21 8l-9 4.5L3 8z"/><path d="m4.5 12.5 7.5 3.7 7.5-3.7"/><path d="m4.5 16.5 7.5 3.7 7.5-3.7"/>',
 "bell":    '<path d="M6 16v-5a6 6 0 0 1 12 0v5l1.5 2.5h-15z"/><path d="M10 21a2.2 2.2 0 0 0 4 0"/>',
 "gear":    '<circle cx="12" cy="12" r="3"/><path d="M12 2.8 13.5 5h3l1 2.6 2.5 1.4-.5 3 1.5 2.5-2 2.3v3l-2.8.9L14 22l-2-1.2L10 22l-2.2-1.3-2.8-.9v-3l-2-2.3L4.5 12 3 9.5 5.5 8l1-2.6h3z" opacity=".0"/><path d="m12 5 1.2-2h3.6l1.2 2.2 2.4.6.4 2.5 2 1.7-1 2.4 1 2.4-2 1.7-.4 2.5-2.4.6L17 21h-3.8L12 19"/>',
 "search":  '<circle cx="11" cy="11" r="6.5"/><path d="m16 16 4.5 4.5"/>',
 "plus":    '<path d="M12 5v14M5 12h14"/>',
 "filter":  '<path d="M4 5.5h16l-6.2 7v6l-3.6-2v-4z"/>',
 "sort":    '<path d="M7 5v14M7 19l-3-3M7 19l3-3"/><path d="M17 19V5M17 5l-3 3M17 5l3 3"/>',
 "right":   '<path d="m9 5.5 6.5 6.5L9 18.5"/>',
 "left":    '<path d="M15 5.5 8.5 12l6.5 6.5"/>',
 "down":    '<path d="m6 9.5 6 6 6-6"/>',
 "clock":   '<circle cx="12" cy="12" r="8.5"/><path d="M12 7v5.4l3.4 2"/>',
 "warn":    '<path d="M12 3.8 21.4 20H2.6z"/><path d="M12 10v4.4"/><circle cx="12" cy="17.2" r=".4"/>',
 "alert":   '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V13"/><circle cx="12" cy="16.2" r=".4"/>',
 "check":   '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
 "x":       '<path d="m6 6 12 12M18 6 6 18"/>',
 "trash":   '<path d="M4.5 6.5h15"/><path d="M8 6.5V4.5h8v2"/><path d="M6.5 6.5 7.5 20h9l1-13.5"/><path d="M10 10.5v6M14 10.5v6"/>',
 "shield":  '<path d="M12 3 20 6v6c0 4.6-3.4 7.7-8 9-4.6-1.3-8-4.4-8-9V6z"/><path d="m8.8 12 2.2 2.2 4.2-4.4"/>',
 "file":    '<path d="M6 3.5h8L19 8.5v12H6z"/><path d="M14 3.5v5h5"/>',
 "list":    '<path d="M9 6h11M9 12h11M9 18h11"/><circle cx="4.8" cy="6" r=".9"/><circle cx="4.8" cy="12" r=".9"/><circle cx="4.8" cy="18" r=".9"/>',
 "edit":    '<path d="M14.5 5.5 18.5 9.5 8 20H4v-4z"/><path d="m12.5 7.5 4 4"/>',
 "import":  '<path d="M12 3v10"/><path d="m8 9.5 4 4 4-4"/><path d="M4.5 16.5v3h15v-3"/>',
 "user":    '<circle cx="12" cy="8.5" r="3.5"/><path d="M5 20c.7-3.5 3.4-5.5 7-5.5s6.3 2 7 5.5"/>',
 "lock":    '<rect x="5.5" y="10.5" width="13" height="9.5" rx="2"/><path d="M8.5 10.5V7.5a3.5 3.5 0 0 1 7 0v3"/>',
 "grid":    '<rect x="4" y="4" width="6.5" height="6.5" rx="1"/><rect x="13.5" y="4" width="6.5" height="6.5" rx="1"/><rect x="4" y="13.5" width="6.5" height="6.5" rx="1"/><rect x="13.5" y="13.5" width="6.5" height="6.5" rx="1"/>',
 "refresh": '<path d="M4.5 12a7.5 7.5 0 0 1 13-5.2L20 9"/><path d="M20 4.5V9h-4.5"/><path d="M19.5 12a7.5 7.5 0 0 1-13 5.2L4 15"/><path d="M4 19.5V15h4.5"/>',
 "books":   '<path d="M5 4.5h4v15H5zM10.5 4.5h4v15h-4z"/><path d="m16.2 5.6 3.8 1-3.6 13.6-3.8-1z"/>',
 "home":    '<path d="m4 11 8-7 8 7"/><path d="M6 9.5V20h12V9.5"/>',
 "info":    '<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5.5"/><circle cx="12" cy="7.8" r=".4"/>',
}
def ic(name, size=16, color=INK2, sw=1.7, style=""):
    return (f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" '
            f'stroke="{color}" stroke-width="{sw}" stroke-linecap="round" stroke-linejoin="round" '
            f'style="flex:0 0 auto;{style}">{_P[name]}</svg>')

# ─────────────────────────── 构件层 ───────────────────────────
def badge(icon, color, tint=None, size=40, isize=19):
    t = tint or "#fff"
    return (f'<span class="rbadge" style="width:{size}px;height:{size}px;background:{t};'
            f'border:1px solid {LINE}">{ic(icon, isize, color, 1.8)}</span>')

def chip(text, fg, bg, bd=None):
    return (f'<span class="chip" style="color:{fg};background:{bg};'
            f'{"border:1px solid "+bd+";" if bd else ""}">{text}</span>')

def meta(items, gap=14):
    return f'<div class="meta" style="gap:{gap}px">{"".join(items)}</div>'

def mitem(icon, text, color=INK3, tcolor=None):
    return f'<span style="display:inline-flex;align-items:center;gap:5px;color:{tcolor or INK3}">{ic(icon,13.5,color)}<span>{text}</span></span>'

def btn(text, kind="primary", icon_name=None, disabled=False):
    if kind == "primary":
        bg, fg, bd = (PRI_DEEP if disabled else PRI), "#fff", "none"
    elif kind == "text":
        return f'<span class="btn-text" style="{"opacity:.55;" if disabled else ""}">{text}</span>'
    else:
        bg, fg, bd = "#fff", INK2, f"1px solid {LINE}"
    i = ic(icon_name, 14, fg) + " " if icon_name else ""
    op = "opacity:.55;" if disabled else ""
    return f'<span class="btn" style="background:{bg};color:{fg};border:{bd};{op}">{i}{text}</span>'

def input_fill(value="", placeholder="", w=220, icon_name="search", error=False, mono=False, note=None, disabled=False):
    bd = f"1.5px solid {DANGER}" if error else f"1px solid {LINE}"
    bg = "#fff" if error else "#F0F5FB"
    v = value or f'<span style="color:{INK3}">{placeholder}</span>'
    fnt = MONO if mono else FONT
    err = f'<div class="ferr">{ic("alert",12,DANGER)} {note}</div>' if note else ""
    op = "opacity:.6;" if disabled else ""
    return (f'<div style="margin-bottom:{13 if note else 0}px"><div class="inp" style="width:{w}px;background:{bg};border:{bd};{op}">'
            f'{ic(icon_name,14,INK3)}<span style="font-family:{fnt};font-size:13px;color:{INK1}">{v}</span></div>{err}</div>')

def field(label, value_html, w=""):
    return (f'<div style="min-width:{w}"><div class="flabel">{label}</div>'
            f'<div class="fval">{value_html}</div></div>')

def block_head(title, note="", right=""):
    n = f'<span class="bh-note">{note}</span>' if note else ""
    r = f'<span style="margin-left:auto">{right}</span>' if right else ""
    return f'<div class="bhead" style="margin:26px 0 12px"><span>{title}</span>{n}{r}</div>'

def panel(inner, pad=22, bg=CARD):
    return f'<div class="panel" style="background:{bg};padding:{pad}px">{inner}</div>'

def stat_card(icon_name, label, value, note, color, tint):
    return (f'<div class="panel stat" style="flex:1">'
            f'<div class="stat-h">{ic(icon_name,15,color)}<span>{label}</span></div>'
            f'<div class="stat-v">{value}</div><div class="stat-n">{note}</div></div>')

def notice(kind, html, bold_prefix=None):
    m = {"danger": (DANGER, DANGER_BG, "alert"), "warn": (WARN, WARN_BG, "alert"),
         "ok": (OK, OK_BG, "check"), "info": (INFO, INFO_BG, "info"),
         "neutral": (INK2, "#F1F4F8", "lock")}[kind]
    c, bg, i = m
    b = f'<b style="color:{c}">{bold_prefix}</b>' if bold_prefix else ""
    return (f'<div class="notice" style="background:{bg}">'
            f'<span class="nbar" style="background:{c}"></span>{ic(i,15,c)}'
            f'<span style="font-size:13px;color:{INK1}">{b}{html}</span></div>')

def empty_state(icon_name, title, desc, actions="", tone="neutral", corner=None):
    cmap = {"neutral": (INK3, PANEL), "search": (PRI, PRI_TINT), "danger": (DANGER, DANGER_BG)}
    c, bg = cmap[tone]
    dot = f'<span style="position:absolute;top:-5px;right:-5px;width:11px;height:11px;border-radius:50%;background:{corner}"></span>' if corner else ""
    btns = f'<div style="margin-top:18px;display:flex;gap:12px;justify-content:center">{actions}</div>' if actions else ""
    return (f'<div style="display:flex;flex-direction:column;align-items:center;text-align:center;padding:74px 40px 60px">'
            f'<span style="position:relative">{"" if not corner else ""}'
            f'<span style="display:flex;width:96px;height:96px;border-radius:20px;background:{bg};border:1px solid {LINE};'
            f'align-items:center;justify-content:center">{ic(icon_name,42,c,1.5)}</span>{dot}</span>'
            f'<div style="margin-top:22px;font-size:16.5px;font-weight:700;color:{INK1}">{title}</div>'
            f'<div style="margin-top:9px;font-size:13px;color:{INK2};line-height:1.75;max-width:460px">{desc}</div>{btns}</div>')

def skel(w, h=12, r=6, style=""):
    return f'<span class="skel" style="width:{w}px;height:{h}px;border-radius:{r}px;{style}"></span>'

def skel_row(badge_w=40, bars=(("60%", 13), ("40%", 11)), lead_gap=14):
    bs = "".join(f'<div style="margin-top:{8 if i else 0}px">{skel(w, h)}</div>' for i, (w, h) in enumerate(bars))
    return (f'<div style="display:flex;align-items:center;gap:{lead_gap}px;padding:15px 0">'
            f'{skel(badge_w, badge_w, badge_w//2)}<div style="flex:1">{bs}</div></div>')

def table(headers, rows, widths=None, mono_cols=()):
    th = "".join(f'<th style="width:{widths[i]}px">{h}</th>' for i, h in enumerate(headers))
    body = ""
    for r in rows:
        tds = ""
        for i, c in enumerate(r):
            cls = ' class="mono"' if i in mono_cols else ""
            tds += f"<td{cls}>{c}</td>"
        body += f"<tr>{tds}</tr>"
    return (f'<table class="tbl"><thead><tr>{th}</tr></thead><tbody>{body}</tbody></table>')

def dialog(title, desc, body, footer, w=520, icon_name="list"):
    return (f'<div class="mask"><div class="dlg" style="width:{w}px">'
            f'<div class="dlg-h">{ic(icon_name,16,INK2)}<b style="font-size:15.5px;color:{INK1}">{title}</b>'
            f'<span style="margin-left:auto;cursor:default">{ic("x",15,INK3)}</span></div>'
            f'<div class="dlg-desc">{desc}</div><div class="dlg-b">{body}</div>'
            f'<div style="border-top:1px solid {LINE};margin:0 -28px;padding:16px 28px 0;text-align:right">{footer}</div></div></div>')

def fld(label, value_html, note=None, error=False):
    er = f'<div class="ferr" style="margin-top:6px">{ic("alert",12,DANGER)} {note}</div>' if note else ""
    bd = f"1.5px solid {DANGER}" if error else f"1px solid {LINE}"
    bg = "#fff" if error else "#F0F5FB"
    return (f'<div style="margin-bottom:18px"><div class="flabel" style="margin-bottom:7px">{label}</div>'
            f'<div class="inp" style="width:100%;box-sizing:border-box;background:{bg};border:{bd}">{value_html}</div>{er}</div>')

# ─────────────────────────── 渲染 ───────────────────────────
BASE_CSS = f"""
*{{margin:0;padding:0;box-sizing:border-box}}
html,body{{width:{VIEW_W}px;height:{VIEW_H}px;overflow:hidden;font-family:{FONT};background:{CONTENT_BG};
  -webkit-font-smoothing:antialiased}}
.app{{display:flex;width:{VIEW_W}px;height:{VIEW_H}px}}
.rail{{width:{RAIL_W}px;height:100%;background:linear-gradient(180deg,{RAIL_TOP},{RAIL_BOT});
  display:flex;flex-direction:column;align-items:center;padding:22px 0;flex:0 0 auto}}
.rail .logo{{width:46px;height:46px;border-radius:14px;background:#fff;display:flex;align-items:center;justify-content:center}}
.rnav{{margin-top:34px;display:flex;flex-direction:column;gap:20px;align-items:center}}
.rnav .ritem{{position:relative;width:48px;height:48px;border-radius:16px;display:flex;align-items:center;justify-content:center}}
.rnav .ritem.cur{{background:#fff}}
.rnav .ritem.cur::before{{content:"";position:absolute;left:-14px;top:10px;width:4px;height:28px;border-radius:4px;background:#fff}}
.rail .rsep{{width:34px;height:1.5px;background:rgba(255,255,255,.32);margin:2px 0 0}}
.side{{width:{SIDE_W}px;height:100%;background:{SIDE_BG};border-right:1px solid {SIDE_LINE};
  display:flex;flex-direction:column;flex:0 0 auto}}
.shead{{height:56px;display:flex;align-items:center;gap:6px;padding:0 14px 0 16px;border-bottom:1px solid {SIDE_LINE}}}
.ssearch{{margin:12px 12px 4px}}
.inp{{display:flex;align-items:center;gap:8px;height:36px;border-radius:8px;padding:0 12px}}
.sbody{{flex:1;overflow:hidden;padding:4px 12px 12px}}
.sgroup{{margin-top:14px}}
.sgroup-h{{font-size:11px;font-weight:700;color:{INK3};letter-spacing:.06em;padding:0 8px 7px}}
.srow{{display:flex;align-items:center;gap:10px;padding:8px 8px;border-radius:10px;position:relative;margin-bottom:2px}}
.srow.cur{{background:#fff;box-shadow:0 1px 3px rgba(37,51,73,.08)}}
.srow.cur::before{{content:"";position:absolute;left:0;top:9px;width:3px;height:26px;border-radius:3px;background:{PRI}}}
.srow .sname{{font-size:13px;font-weight:600;color:{INK1};white-space:nowrap}}
.srow .ssub{{font-size:11px;color:{INK3};margin-top:1px;white-space:nowrap}}
.srow.cur .sname{{color:{PRI_DEEP}}}
.userbar{{height:62px;border-top:1px solid {SIDE_LINE};display:flex;align-items:center;gap:10px;padding:0 14px}}
.avatar{{width:34px;height:34px;border-radius:50%;background:linear-gradient(135deg,{PRI_SOFT},{PRI});
  color:#fff;font-size:14px;font-weight:700;display:flex;align-items:center;justify-content:center}}
.main{{flex:1;display:flex;flex-direction:column;min-width:0;background:{CONTENT_BG}}}
.chead{{height:{HEAD_H}px;background:#fff;border-bottom:1px solid {LINE};display:flex;align-items:center;
  gap:10px;padding:0 {PAD_X}px;flex:0 0 auto}}
.cbody{{flex:1;overflow:hidden;padding:{PAD_X}px}}
.cfoot{{height:{FOOT_H}px;background:#fff;border-top:1px solid {LINE};display:flex;align-items:center;
  gap:22px;padding:0 {PAD_X}px;flex:0 0 auto}}
.chead .ct{{font-size:15.5px;font-weight:700;color:{INK1}}}
.chead .cm{{font-size:12px;color:{INK3};display:flex;align-items:center;gap:8px}}
.meta{{display:flex;align-items:center}}
.meta>span{{display:inline-flex;align-items:center;gap:5px;font-size:12px}}
.meta .div{{width:1px;height:12px;background:{LINE}}}
.btn{{display:inline-flex;align-items:center;gap:6px;height:34px;padding:0 15px;border-radius:8px;
  font-size:13px;font-weight:600;white-space:nowrap}}
.btn-text{{font-size:13px;font-weight:600;color:{PRI};display:inline-flex;align-items:center;gap:5px}}
.chip{{display:inline-flex;align-items:center;height:23px;padding:0 9px;border-radius:5px;font-size:12px;font-weight:600;white-space:nowrap}}
.rbadge{{display:inline-flex;align-items:center;justify-content:center;border-radius:50%;flex:0 0 auto}}
.flabel{{font-size:11.5px;font-weight:600;color:{INK3}}}
.fval{{font-size:13.5px;font-weight:600;color:{INK1};margin-top:4px}}
.ferr{{display:flex;align-items:center;gap:5px;font-size:12px;color:{DANGER};margin-top:6px}}
.bhead{{display:flex;align-items:baseline;gap:12px;font-size:14.5px;font-weight:700;color:{INK1}}}
.bh-note{{font-size:12px;font-weight:400;color:{INK3}}}
.panel{{background:{CARD};border:1px solid {LINE};border-radius:10px}}
.panel.stat .stat-h{{display:flex;align-items:center;gap:8px;font-size:12.5px;font-weight:600;color:{INK2}}}
.panel.stat .stat-v{{font-size:27px;font-weight:700;color:{INK1};margin-top:9px;font-family:{MONO}}}
.panel.stat .stat-n{{font-size:11.5px;color:{INK3};margin-top:7px}}
.notice{{position:relative;display:flex;align-items:center;gap:10px;border-radius:8px;padding:12px 16px 12px 20px;overflow:hidden}}
.notice .nbar{{position:absolute;left:0;top:0;bottom:0;width:4px}}
.tbl{{width:100%;border-collapse:collapse}}
.tbl th{{text-align:left;font-size:12px;font-weight:600;color:{INK3};padding:10px 8px;border-bottom:1px solid {LINE}}}
.tbl td{{font-size:13px;color:{INK1};padding:12.5px 8px;border-bottom:1px solid #ECF1F8;vertical-align:middle}}
.tbl tr:last-child td{{border-bottom:none}}
.tbl .mono{{font-family:{MONO};font-size:12.8px;letter-spacing:.02em}}
.mask{{position:fixed;inset:0;background:rgba(37,51,73,.45);display:flex;align-items:center;justify-content:center;z-index:50}}
.dlg{{background:#fff;border-radius:12px;box-shadow:0 18px 50px rgba(15,30,60,.28);padding:22px 28px 20px}}
.dlg-h{{display:flex;align-items:center;gap:9px}}
.dlg-desc{{font-size:12px;color:{INK3};margin:7px 0 0 25px}}
.dlg-b{{padding:20px 0 6px}}
.skel{{display:inline-block;background:{SKELE}}}
.score-box{{display:inline-flex;align-items:center;justify-content:flex-end;width:110px;height:32px;
  border-radius:7px;background:#EEF3F9;padding:0 12px;font-family:{MONO};font-size:13.5px;font-weight:700;color:{INK1}}}
.score-box.dash{{background:#fff;border:1.6px dashed {INK3};color:{INK3};font-weight:400;font-family:{FONT};font-size:12px;justify-content:center}}
.score-box.err{{background:#fff;border:1.6px solid {DANGER};color:{DANGER}}}
.score-plain{{font-family:{MONO};font-size:14px;font-weight:600;color:{INK1}}}
"""

def doc(body, extra_css=""):
    return (f'<!DOCTYPE html><html><head><meta charset="utf-8"><style>{BASE_CSS}{extra_css}</style></head>'
            f'<body>{body}</body></html>')

def render(html, out_png):
    """写入临时 HTML → Edge 无头截图 → 输出 PNG（1440×900）"""
    os.makedirs(BUILD, exist_ok=True)
    os.makedirs(os.path.dirname(out_png), exist_ok=True)
    hp = os.path.join(BUILD, uuid.uuid4().hex + ".html")
    with open(hp, "w", encoding="utf-8") as f:
        f.write(html)
    subprocess.run([
        EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars",
        "--force-device-scale-factor=1", "--no-first-run", "--disable-extensions",
        "--window-size=%d,%d" % (VIEW_W, VIEW_H),
        "--screenshot=" + out_png, "file:///" + hp.replace("\\", "/"),
    ], check=True, capture_output=True, timeout=60)
    os.remove(hp)
    return out_png

def rail(active, role="teacher"):
    """图标轨道：教师 4 项导航 / 学生 1 项；当前项白块 + 主色图标 + 左缘白色指示条"""
    nav = ([("dash", "我的看板"), ("book", "我的课程"), ("users", "班级与学生目录"), ("layers", "课程工作台")]
           if role == "teacher" else [("book", "我的课程与成绩")])
    items = ""
    for i, (icn, _t) in enumerate(nav):
        cur = " cur" if icn == active else ""
        col = PRI if icn == active else "rgba(255,255,255,.86)"
        items += f'<div class="ritem{cur}">{ic(icn,24,col,1.8)}</div>'
    return (f'<div class="rail"><div class="logo">{ic("logo",24,PRI,1.9)}</div>'
            f'<div class="rnav">{items}</div>'
            f'<div style="flex:1"></div><div class="rsep"></div>'
            f'<div style="margin-top:16px">{ic("bell",22,"rgba(255,255,255,.86)",1.8)}</div></div>')

def userbar(name, sub, initial):
    return (f'<div class="userbar"><div class="avatar">{initial}</div>'
            f'<div style="flex:1"><div style="font-size:13px;font-weight:700;color:{INK1}">{name}</div>'
            f'<div style="font-size:11px;color:{INK3};margin-top:2px">{sub}</div></div>'
            f'{ic("gear",15,INK3)}<span style="width:8px"></span>{ic("bell",15,INK3)}</div>')

def side_head(title):
    return (f'<div class="shead"><span style="font-size:14px;font-weight:700;color:{INK1}">{title}</span>'
            f'{ic("down",13,INK3)}<span style="margin-left:auto">{ic("plus",15,INK3)}</span></div>')

def sgroup(title, rows):
    return f'<div class="sgroup"><div class="sgroup-h">{title}</div>{rows}</div>'

def srow(icon_or_badge, name, sub="", cur=False, name_color=None, icol=None):
    """icon_or_badge: ('ic', name, color) 或 ('badge', idx) 用 BADGES[idx]"""
    if icon_or_badge[0] == "badge":
        col = BADGES[icon_or_badge[1]]
        lead = f'<span class="rbadge" style="width:30px;height:30px;background:{BADGE_TINTS[icon_or_badge[1]]}">{ic("book",14,col,1.9)}</span>'
    else:
        lead = ic(icon_or_badge[1], 15, icol or INK2)
    c = " cur" if cur else ""
    nc = name_color or (PRI_DEEP if cur else INK1)
    s = f'<div class="ssub">{sub}</div>' if sub else ""
    return (f'<div class="srow{c}">{lead}<div style="min-width:0"><div class="sname" style="color:{nc}">{name}</div>{s}</div></div>')

def shell(role="teacher", active="book", side_title="", side_search=None, side_body="",
          user=("李明", "教师 · 计算机系", "李"), chead="", cbody="", cfoot=""):
    search = ""
    if side_search is not None:
        ph = side_search
        search = (f'<div class="ssearch"><div class="inp" style="background:#fff;border:1px solid {SIDE_LINE}">'
                  f'{ic("search",13.5,INK3)}<span style="font-size:12.5px;color:{INK3}">{ph}</span></div></div>')
    return (f'<div class="app">{rail(active, role)}'
            f'<div class="side">{side_head(side_title)}{search}'
            f'<div class="sbody">{side_body}</div>'
            f'{userbar(user[0], user[1], user[2])}</div>'
            f'<div class="main"><div class="chead">{chead}</div>'
            f'<div class="cbody">{cbody}</div>{cfoot}</div></div>')

def chead(title, meta_html="", right="", lead_icon="book", badge_html=None):
    lead = badge_html or f'<span class="rbadge" style="width:30px;height:30px;background:{PRI_TINT}">{ic(lead_icon,15,PRI,1.9)}</span>'
    r = f'<span style="margin-left:auto;display:flex;align-items:center;gap:16px">{right}</span>' if right else ""
    return f'{lead}<span class="ct">{title}</span><span class="cm">{meta_html}</span>{r}'

def cfoot(items, right=""):
    left = '<span style="display:flex;align-items:center;gap:6px;font-size:12px;color:%s">%s<span>%s</span></span>'
    l = "".join(left % (INK3, ic(icn, 14, col), t) for icn, col, t in items)
    r = f'<span style="margin-left:auto;font-size:12px;color:{INK3}">{right}</span>' if right else ""
    return f'<div class="cfoot">{l}{r}</div>'
