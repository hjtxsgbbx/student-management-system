# -*- coding: utf-8 -*-
"""设计令牌（Design Tokens）· 浅蓝教育风 v2
来源：《学生管理系统》背景插画实测（sample_ref_colors.py）：
  - 线稿蓝原彩  #7BA9E5（hue≈215°，高饱和像素众数）
  - 背景渐变    #DDE9F6（左上）→ #FDFCFA（右下）
  - 淡粉点缀    ≈#F7C9D8（铅笔橡皮）
派生规则：亮底上一律用压暗版（保证对比度）；底色用极浅版（同色相、低饱和）。
"""

# ── 主色 ────────────────────────────────────────────────
PRI       = "#3E72C4"   # 主色：线稿蓝 #7BA9E5 的亮底压暗版（对白字对比度 ≥ 4.5）
PRI_DEEP  = "#2F5CA8"   # 主色深（hover / 强调文字）
PRI_SOFT  = "#7BA9E5"   # 线稿原彩：只用于装饰（轨道渐变、识别点缀），不做文字色
PRI_TINT  = "#E9F1FB"   # 极浅主色底（当前项底、信息条底、圆徽章浅底）

# ── 中性 ────────────────────────────────────────────────
INK1  = "#253349"      # 主文字
INK2  = "#5A6B82"      # 次文字
INK3  = "#8C9AAF"      # 弱文字 / 占位
LINE  = "#DDE7F2"      # 分隔线 / 边框
CARD  = "#FFFFFF"      # 卡片
PANEL = "#F3F7FC"      # 浅色面板（极浅蓝灰）
SKELE = "#E4EBF4"      # 骨架条

# ── 骨架三栏 ────────────────────────────────────────────
RAIL_TOP    = "#5288CE"   # 图标轨道渐变上端
RAIL_BOT    = "#3E72C4"   # 图标轨道渐变下端
SIDE_BG     = "#EFF4FA"   # 次级侧栏底
SIDE_LINE   = "#DCE6F2"
CONTENT_BG  = "#F9FBFE"   # 内容区底（转亮）

# ── 语义色（浅色系派生） ─────────────────────────────────
OK     = "#3F9D6B";  OK_BG   = "#E4F4EB"
WARN   = "#B07A18";  WARN_BG = "#FBF3DA"
DANGER = "#C4544E";  DANGER_BG = "#FAE9E8"
INFO   = PRI;        INFO_BG = PRI_TINT

# ── 识别色（BADGE_SET · 6 色轮换；同一实体侧栏与内容区必须同色） ──
BADGES = ["#5B8ACF", "#4FA8A0", "#D98F4A", "#D77FA8", "#8B7FC7", "#C9A227"]
BADGE_TINTS = ["#E9F1FB", "#E3F3F2", "#FAEFE2", "#FBE9F1", "#EEEcF8".upper(), "#F8F1DC"]

# ── 字体 ────────────────────────────────────────────────
FONT = "'Microsoft YaHei','PingFang SC',sans-serif"
MONO = "Consolas,'Courier New',monospace"

# ── 几何常量（E 版三栏骨架，与旧版一致） ─────────────────
VIEW_W, VIEW_H = 1440, 900
RAIL_W, SIDE_W = 72, 236
CONTENT_X      = RAIL_W + SIDE_W          # 308
CONTENT_W      = VIEW_W - CONTENT_X       # 1132
PAD_X          = 24
HEAD_H         = 56
FOOT_H         = 52
