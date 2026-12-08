"""生成 5 个设计方向的封面样张（1920x1080）。

依据 anthropics/skills 的 frontend-design：
  · 方向必须从**题材本身**长出来（教务 / 成绩 / 规则 / 记录），不是通用模板
  · 每版给一个 memorable detail
  · 主动回避它列的 5 类「AI 生成破绽」：
      ① 暖奶油底 + 高对比衬线 + 暖色强调
      ② 近黑底 + 荧光酸绿/朱红
      ③ 报纸式细线 + 零圆角 + 密栏
      ④ SaaS 卡片套件（同一圆角 + 同一软阴影）
      ⑤ 模板外壳（大写 eyebrow / 中点拼接 / 破折号标签 / 单词变色强调）

用法：python tools/build_design_previews.py
输出：03-分析与审计/design-previews/v1..v5.html + index.html
"""
import os

PROJECT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(PROJECT, "03-分析与审计", "design-previews")
os.makedirs(OUT, exist_ok=True)

# 真实数字（与项目一致）
DATA = dict(ui=6, api=23, junit=95, smoke=92, e2e=11, tables=9, classes=73)

BASE = """
*{margin:0;padding:0;box-sizing:border-box}
html,body{width:1920px;height:1080px;overflow:hidden}
.slide{width:1920px;height:1080px;position:relative;overflow:hidden}
.serif{font-family:'Noto Serif SC','Songti SC',SimSun,serif}
.sans{font-family:'Microsoft YaHei','PingFang SC',sans-serif}
.mono{font-family:Consolas,'Cascadia Mono','Courier New',monospace;font-variant-numeric:tabular-nums}
"""

# ---------------------------------------------------------------- V1 台账
V1 = f"""
<style>
{BASE}
.slide{{background:#FAFAF7;color:#1B2430;font-family:'Microsoft YaHei',sans-serif}}
.hdr{{position:absolute;left:110px;top:96px;right:110px;display:flex;justify-content:space-between;
 align-items:flex-end;border-bottom:3px solid #1B2430;padding-bottom:18px}}
.hdr h1{{font-size:72px;font-weight:700;letter-spacing:-.02em}}
.hdr .sub{{font-size:22px;color:#5A6673;padding-bottom:8px}}
.nums{{position:absolute;left:110px;top:250px;width:520px}}
.row{{display:flex;align-items:baseline;justify-content:space-between;
 border-bottom:1px solid #C9CFD6;padding:26px 0}}
.row .k{{font-size:20px;color:#5A6673}}
.row .v{{font-family:Consolas,monospace;font-size:76px;font-weight:600;letter-spacing:-.03em;
 font-variant-numeric:tabular-nums;color:#12456B}}
.tbl{{position:absolute;left:740px;top:250px;right:110px}}
.tbl .hd{{display:grid;grid-template-columns:1.1fr 2fr 1.2fr 1fr;gap:0;
 font-size:19px;color:#fff;background:#12456B;padding:14px 18px;letter-spacing:.02em}}
.tbl .tr{{display:grid;grid-template-columns:1.1fr 2fr 1.2fr 1fr;font-size:21px;
 padding:17px 18px;border-bottom:1px solid #DDE2E8}}
.tbl .tr:nth-child(even){{background:#F1F3F6}}
.tbl .tr b{{font-family:Consolas,monospace;font-weight:600;font-variant-numeric:tabular-nums}}
.tag{{font-size:18px;color:#8A2F2F}}
.stamp{{position:absolute;left:110px;bottom:96px;font-size:20px;color:#7A848E}}
.stamp b{{color:#1B2430}}
</style>
<div class="slide">
  <div class="hdr">
    <h1>成绩管理系统</h1>
    <div class="sub">课程增量开发　第 8 / 10 / 12 周交付</div>
  </div>
  <div class="nums">
    <div class="row"><span class="k">界面</span><span class="v">{DATA['ui']}</span></div>
    <div class="row"><span class="k">接口</span><span class="v">{DATA['api']}</span></div>
    <div class="row"><span class="k">自动化测试</span><span class="v">{DATA['junit']+DATA['smoke']+DATA['e2e']}</span></div>
    <div class="row"><span class="k">数据表</span><span class="v">{DATA['tables']}</span></div>
  </div>
  <div class="tbl">
    <div class="hd"><span>学号</span><span>姓名</span><span>成绩</span><span>状态</span></div>
    <div class="tr"><b>2026010101</b><span>张伟</span><b>—</b><span class="tag">未录入</span></div>
    <div class="tr"><b>2026010102</b><span>李静</span><b>0</b><span>已录入</span></div>
    <div class="tr"><b>2026010103</b><span>王强</span><b>59.9</b><span class="tag">不及格</span></div>
    <div class="tr"><b>2026010104</b><span>赵敏</span><b>60</b><span>已录入</span></div>
    <div class="tr"><b>2026010105</b><span>陈曦</span><b>88.5</b><span>已录入</span></div>
  </div>
  <div class="stamp">核心差别　<b>未录入（—）</b> 与 <b>0 分</b> 是两件事，统计口径也不同</div>
</div>"""

# ---------------------------------------------------------------- V2 公文
V2 = f"""
<style>
{BASE}
.slide{{background:#FFFFFF;color:#1A1A1A;font-family:'Noto Serif SC',SimSun,serif;padding:0 150px}}
.redbar{{height:10px;background:#B02418;margin-top:70px}}
.redbar2{{height:3px;background:#B02418;margin-top:5px}}
.doc{{position:absolute;left:150px;right:150px;top:112px;text-align:center}}
.org{{font-size:26px;color:#B02418;letter-spacing:.34em;margin-bottom:40px}}
.title{{font-size:96px;font-weight:700;letter-spacing:.04em;line-height:1.2}}
.no{{font-size:20px;color:#666;margin-top:26px;letter-spacing:.06em}}
.body{{position:absolute;left:150px;right:150px;top:520px;font-size:27px;line-height:2.05;color:#2A2A2A}}
.body p{{text-indent:2em;margin-bottom:14px}}
.body em{{font-style:normal;font-weight:700}}
.items{{position:absolute;left:150px;top:760px;font-size:26px;line-height:1.95;color:#333}}
.items div{{display:flex;gap:22px}}
.items .n{{font-weight:700;color:#B02418;min-width:2.2em}}
.seal{{position:absolute;right:190px;bottom:150px;width:186px;height:186px;border:5px solid #B02418;
 border-radius:6px;display:flex;align-items:center;justify-content:center;text-align:center;
 color:#B02418;font-size:25px;line-height:1.5;letter-spacing:.1em;transform:rotate(-7deg);opacity:.86;
 font-weight:700}}
.date{{position:absolute;right:190px;bottom:104px;font-size:22px;color:#555;letter-spacing:.08em}}
</style>
<div class="slide">
  <div class="redbar"></div><div class="redbar2"></div>
  <div class="doc">
    <div class="org">成 绩 管 理 系 统</div>
    <div class="title">课程增量交付说明</div>
    <div class="no">编号：SMS－2026－11－001</div>
  </div>
  <div class="body">
    <p>本期交付覆盖教师建课、整班录入、最终确认与学生查询四个环节，共 <em>{DATA['ui']} 个界面、{DATA['api']} 个接口</em>，
       对应业务规则 BR01 至 BR15。</p>
    <p>系统以服务器判定权限，界面只呈现获批数据；<em>成绩单一经最终确认，整班写入即被拒绝</em>，学生侧此刻方可查询。</p>
  </div>
  <div class="items">
    <div><span class="n">一、</span><span>未录入与 0 分为两种事实，前者不进统计，后者计入不及格。</span></div>
    <div><span class="n">二、</span><span>教师未确认时，学生侧不下发任何分数字段。</span></div>
    <div><span class="n">三、</span><span>越权访问返回 403，响应体不携带业务字段。</span></div>
  </div>
  <div class="seal">成绩管理<br>系统专用章</div>
  <div class="date">二〇二六年十一月十六日</div>
</div>"""

# ---------------------------------------------------------------- V3 黑板
V3 = f"""
<style>
{BASE}
.slide{{background:#2F3D35;color:#E8EFE4;font-family:'Noto Serif SC',serif;
 background-image:radial-gradient(circle at 22% 18%, rgba(255,255,255,.055), transparent 42%),
                  radial-gradient(circle at 78% 76%, rgba(255,255,255,.045), transparent 46%)}}
.t{{position:absolute;left:150px;top:140px;font-size:154px;line-height:1.14;letter-spacing:.03em}}
.t .u{{position:relative;display:inline-block}}
.t .u:after{{content:"";position:absolute;left:-6px;right:-6px;bottom:2px;height:13px;
 background:#D9C77A;transform:rotate(-1.3deg);border-radius:7px;opacity:.95}}
.chalk{{position:absolute;left:152px;top:520px;font-size:34px;line-height:1.95;color:#C9D6C6}}
.circle{{position:absolute;border:3px solid #D9C77A;border-radius:50%;opacity:.9}}
.c1{{width:146px;height:146px;left:150px;top:686px;transform:rotate(-8deg)}}
.c1t{{position:absolute;left:192px;top:730px;font-size:56px;color:#F0E3AE;font-family:Consolas,monospace}}
.c2{{width:146px;height:146px;left:352px;top:686px;transform:rotate(6deg)}}
.c2t{{position:absolute;left:394px;top:730px;font-size:56px;color:#F0E3AE;font-family:Consolas,monospace}}
.lbl1{{position:absolute;left:140px;top:850px;font-size:25px;color:#A9B9A6}}
.lbl2{{position:absolute;left:342px;top:850px;font-size:25px;color:#A9B9A6}}
.arrow{{position:absolute;right:250px;top:470px;font-size:32px;color:#C9D6C6;transform:rotate(-6deg)}}
.arrow b{{color:#D9C77A}}
.note{{position:absolute;right:180px;top:560px;width:620px;font-size:34px;line-height:1.85;color:#CBD8C8}}
.note:before{{content:"";position:absolute;left:-34px;top:14px;width:3px;height:120px;background:#D9C77A;opacity:.7}}
.ft{{position:absolute;left:152px;bottom:96px;font-size:21px;color:#8FA18C}}
</style>
<div class="slide">
  <div class="t">成绩管理<br><span class="u">系统</span></div>
  <div class="chalk">一门课，一张成绩单，一群学生。<br>规则先讲清，剩下的交给界面。</div>
  <div class="circle c1"></div><div class="c1t">{DATA['ui']}</div>
  <div class="circle c2"></div><div class="c2t">{DATA['api']}</div>
  <div class="circle" style="width:146px;height:146px;left:554px;top:686px;transform:rotate(-5deg)"></div><div style="position:absolute;left:588px;top:726px;font-size:44px;color:#F0E3AE;font-family:Consolas,monospace">198</div><div class="lbl1">个 界面</div><div class="lbl2">个 接口</div><div style="position:absolute;left:544px;top:850px;font-size:25px;color:#A9B9A6">项 测试</div>
  <div class="arrow">← <b>记住这两个数</b></div>
  <div class="note">最容易讲错的一条：<br>留空不是 0 分，是「还没录」。</div>
  <div class="ft">第 8 / 10 / 12 周交付　·　BR01–BR15</div>
</div>"""

# ---------------------------------------------------------------- V4 成绩单
V4 = f"""
<style>
{BASE}
.slide{{background:#FFFDF8;color:#20242B;font-family:'Microsoft YaHei',sans-serif;padding:96px 120px}}
.form{{position:absolute;left:120px;right:120px;top:96px;border:2px solid #20242B}}
.tt{{text-align:center;font-family:'Noto Serif SC',serif;font-size:64px;font-weight:700;
 letter-spacing:.16em;padding:34px 0 26px;border-bottom:2px solid #20242B}}
.meta{{display:grid;grid-template-columns:repeat(4,1fr);font-size:20px;border-bottom:1px solid #20242B}}
.meta div{{padding:16px 20px;border-right:1px solid #CBD0D6}}
.meta div:last-child{{border-right:0}}
.meta b{{font-weight:600;font-family:Consolas,monospace;margin-left:10px}}
.grid{{display:grid;grid-template-columns:2.6fr 1fr 1fr 1.6fr;font-size:23px}}
.grid .h{{background:#EEF0F3;font-weight:600;padding:16px 20px;border-bottom:1px solid #20242B;
 border-right:1px solid #CBD0D6}}
.grid .c{{padding:19px 20px;border-bottom:1px solid #DCE0E5;border-right:1px solid #DCE0E5}}
.grid .c.n{{font-family:Consolas,monospace;font-variant-numeric:tabular-nums}}
.pen{{position:absolute;right:150px;top:326px;font-family:'Noto Serif SC',serif;font-size:26px;
 color:#B3261E;transform:rotate(-6deg)}}
.red{{color:#B3261E;font-weight:700}}
.stamp{{position:absolute;right:170px;bottom:120px;width:210px;height:210px;border:6px double #B3261E;
 border-radius:50%;display:flex;flex-direction:column;align-items:center;justify-content:center;
 color:#B3261E;transform:rotate(-11deg);opacity:.9}}
.stamp .a{{font-size:26px;font-weight:700;letter-spacing:.14em}}
.stamp .b{{font-size:19px;margin-top:10px;letter-spacing:.1em}}
.foot{{position:absolute;left:120px;bottom:120px;font-size:21px;color:#5C646F;line-height:1.9}}
.foot b{{color:#20242B}}
</style>
<div class="slide">
  <div class="form">
    <div class="tt">成 绩 单</div>
    <div class="meta">
      <div>课程<b>JavaWeb 应用开发</b></div>
      <div>班级<b>2026 计算机应用 1 班</b></div>
      <div>成员<b>{DATA['ui']} 人</b></div>
      <div>状态<b class="red">草稿 · 未确认</b></div>
    </div>
    <div class="grid">
      <div class="h">项目</div><div class="h">权重</div><div class="h">得分</div><div class="h">备注</div>
      <div class="c">期末总评</div><div class="c n">100%</div><div class="c n">—</div><div class="c red">未录入</div>
      <div class="c">阶段一</div><div class="c n">30%</div><div class="c n">0</div><div class="c">计不及格</div>
      <div class="c">阶段二</div><div class="c n">30%</div><div class="c n">59.9</div><div class="c">差 0.1</div>
      <div class="c">阶段三</div><div class="c n">40%</div><div class="c n">60</div><div class="c">刚好通过</div>
    </div>
  </div>
  <div class="pen">留空 ≠ 0 分 ↗</div>
  <div class="stamp"><span class="a">尚 未 确 认</span><span class="b">DRAFT</span></div>
  <div class="foot">共 <b>{DATA['ui']} 个界面 · {DATA['api']} 个接口 · {DATA['junit']+DATA['smoke']+DATA['e2e']} 项自动化测试</b><br>
      确认之后整班只读，学生侧方可查询</div>
</div>"""

# ---------------------------------------------------------------- V5 蓝图
V5 = f"""
<style>
{BASE}
.slide{{background:#12365A;color:#DCE9F5;
 background-image:linear-gradient(rgba(255,255,255,.055) 1px,transparent 1px),
                  linear-gradient(90deg,rgba(255,255,255,.055) 1px,transparent 1px);
 background-size:48px 48px;font-family:'Microsoft YaHei',sans-serif}}
.frame{{position:absolute;inset:64px;border:1.5px solid rgba(220,233,245,.55)}}
.title{{position:absolute;left:120px;top:132px;font-size:88px;font-weight:700;letter-spacing:.01em}}
.title span{{color:#7FD1E8}}
.rule{{position:absolute;left:120px;top:262px;width:640px;height:1.5px;background:#7FD1E8}}
.sub{{position:absolute;left:120px;top:292px;font-size:23px;color:#9DB8CF;letter-spacing:.04em}}
.dims{{position:absolute;left:120px;top:400px;width:700px}}
.dim{{display:flex;align-items:center;gap:18px;margin-bottom:26px;font-family:Consolas,monospace;font-size:20px}}
.dim .k{{width:150px;color:#9DB8CF}}
.dim .bar{{height:16px;background:rgba(127,209,232,.28);border:1px solid #7FD1E8}}
.dim .v{{color:#DCE9F5}}
.leader{{position:absolute;left:940px;top:400px;font-size:22px;color:#9DB8CF;line-height:2.1}}
.leader b{{color:#DCE9F5;font-family:Consolas,monospace}}
.block{{position:absolute;right:120px;bottom:120px;width:520px;border:1.5px solid rgba(220,233,245,.6)}}
.block .r{{display:grid;grid-template-columns:150px 1fr;font-size:18px;border-bottom:1px solid rgba(220,233,245,.28)}}
.block .r:last-child{{border-bottom:0}}
.block .r span{{padding:11px 16px}}
.block .r span:first-child{{color:#9DB8CF;border-right:1px solid rgba(220,233,245,.28)}}
.block .r span:last-child{{font-family:Consolas,monospace;color:#DCE9F5}}
.anno{{position:absolute;left:120px;bottom:150px;font-size:20px;color:#8FB0C9;max-width:660px;line-height:1.9}}
</style>
<div class="slide">
  <div class="frame"></div>
  <div class="title">成绩管理<span>系统</span></div>
  <div class="rule"></div>
  <div class="sub">课程增量交付　·　BR01–BR15　·　第 8 / 10 / 12 周</div>
  <div class="dims">
    <div class="dim"><span class="k">界面  UI</span><span class="bar" style="width:{DATA['ui']*26}px"></span><span class="v">{DATA['ui']}</span></div>
    <div class="dim"><span class="k">接口  API</span><span class="bar" style="width:{DATA['api']*20}px"></span><span class="v">{DATA['api']}</span></div>
    <div class="dim"><span class="k">数据表  TBL</span><span class="bar" style="width:{DATA['tables']*24}px"></span><span class="v">{DATA['tables']}</span></div>
    <div class="dim"><span class="k">测试  TEST</span><span class="bar" style="width:594px"></span><span class="v">{DATA['junit']+DATA['smoke']+DATA['e2e']}</span></div>
  </div>
  <div class="leader">分层：浏览器 → Controller → Service → Mapper → MySQL / H2<br>
    规则落点：<b>Service</b>（BR01–BR15）· 闸门下沉到 <b>SQL</b><br>
    权限：拦截器一刀切，越权返回 <b>403</b> 且不带业务字段</div>
  <div class="anno">留空 = 未录入（不进统计）　／　填 0 = 0 分（计入不及格）<br>
    最终确认后整班写入拒绝，学生侧方才下发</div>
  <div class="block">
    <div class="r"><span>图名</span><span>SMS-COVER</span></div>
    <div class="r"><span>版本</span><span>v1.0</span></div>
    <div class="r"><span>日期</span><span>2026-11-16</span></div>
    <div class="r"><span>比例</span><span>1920 × 1080</span></div>
  </div>
</div>"""

MAP = [("v1", "台账 Ledger", V1), ("v2", "公文 Official", V2), ("v3", "黑板 Chalkboard", V3),
       ("v4", "成绩单 Report", V4), ("v5", "蓝图 Blueprint", V5)]

for key, name, html in MAP:
    path = os.path.join(OUT, f"{key}.html")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(f'<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
                 f'<title>{name}</title></head><body>{html}</body></html>')

# 索引页
cards = "\n".join(
    f'<div class="c"><div class="cap">{key.upper()}　{name}</div>'
    f'<iframe src="{key}.html" width="1920" height="1080" style="transform:scale(.42);'
    f'transform-origin:0 0;border:1px solid #bbb"></iframe></div>'
    for key, name, _ in MAP)

index = f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>5 个方向</title>
<style>
body{{margin:0;padding:32px;background:#EDEEF0;font-family:'Microsoft YaHei',sans-serif}}
h1{{font-size:20px;margin:0 0 22px}}
.wrap{{display:flex;flex-wrap:wrap;gap:28px}}
.c{{width:806px;height:486px;overflow:hidden;background:#fff;box-shadow:0 2px 10px rgba(0,0,0,.12);position:relative}}
.c iframe{{position:absolute}}
.cap{{position:absolute;bottom:0;left:0;right:0;height:32px;line-height:32px;padding-left:14px;
 font-size:14px;background:rgba(255,255,255,.94);border-top:1px solid #ddd}}
</style></head><body><h1>按 anthropics/skills 的 frontend-design 做的 5 个方向（每版 1920×1080，缩略到 42%）</h1>
<div class="wrap">{cards}</div></body></html>"""
with open(os.path.join(OUT, "index.html"), "w", encoding="utf-8") as fh:
    fh.write(index)

print(f"已生成 {len(MAP)} 版 + index.html → {OUT}")
for key, name, _ in MAP:
    print(f"  {key}.html  {name}")
