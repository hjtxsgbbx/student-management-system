"""5 个应用界面方向样张：同一个「课程工作台（成绩录入）」页面，5 种信息架构。

不是 PPT。这是系统真实页面的 UI 原型，共用同一份数据与同一套功能。
数据取自 seed：张伟未录入 / 李静 0 / 王强 59.9 / 赵敏 60。

用法：python tools/build_ui_directions.py
输出：03-分析与审计/ui-directions/d1..d5.html
"""
import os

PROJECT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(PROJECT, "03-分析与审计", "ui-directions")
os.makedirs(OUT, exist_ok=True)

# 同一份数据
ROWS = [
    ("2026010101", "张伟", "", "未录入"),
    ("2026010102", "李静", "0", "已录入"),
    ("2026010103", "王强", "59.9", "已录入"),
    ("2026010104", "赵敏", "60", "已录入"),
    ("2026010105", "陈曦", "88.5", "已录入"),
    ("2026010106", "刘洋", "", "未录入"),
]
COURSES = [("计1", "2026计算机应用 1 班", "4 人", True), ("计2", "2026计算机应用 2 班", "4 人", False)]

# ---------------------------------------------------------------- D1 密排表格
D1 = """
<style>
*{margin:0;padding:0;box-sizing:border-box}
body{width:1440px;height:900px;overflow:hidden;font-family:'Microsoft YaHei',sans-serif;
 background:#FAFBFC;color:#111820;font-size:13px}
.app{display:flex;height:900px}
.side{width:236px;background:#F1F3F5;border-right:1px solid #E3E6EA;padding:14px 10px;display:flex;flex-direction:column}
.logo{width:26px;height:26px;border-radius:6px;background:#111820;color:#fff;display:flex;
 align-items:center;justify-content:center;font-size:13px;margin-bottom:18px;font-weight:700}
.course{padding:7px 9px;border-radius:5px;margin-bottom:3px;display:flex;gap:8px;align-items:center;cursor:default}
.course.on{background:#fff;box-shadow:0 1px 2px rgba(0,0,0,.06);font-weight:600}
.course .tag{font-size:11px;color:#8A939E;background:#E7EAEE;border-radius:3px;padding:1px 4px}
.nav{margin-top:16px;font-size:12px;color:#5B6470}
.nav div{padding:6px 9px;border-radius:5px}
.nav div:hover{background:#E9ECEF}
.side .me{margin-top:auto;display:flex;gap:9px;align-items:center;padding:9px;border-top:1px solid #E3E6EA}
.me .av{width:26px;height:26px;border-radius:50%;background:#111820;color:#fff;display:flex;
 align-items:center;justify-content:center;font-size:12px}
.main{flex:1;display:flex;flex-direction:column;min-width:0}
.top{height:52px;border-bottom:1px solid #E3E6EA;display:flex;align-items:center;
 padding:0 20px;gap:12px;background:#fff}
.top h1{font-size:15px;font-weight:600}
.top .meta{font-size:12px;color:#8A939E}
.top .btn{margin-left:auto;background:#111820;color:#fff;border:0;border-radius:5px;
 padding:7px 13px;font-size:12px;font-family:inherit;cursor:default}
.tabs{display:flex;gap:2px;padding:0 20px;border-bottom:1px solid #E3E6EA;background:#fff}
.tabs div{padding:11px 13px;font-size:13px;color:#5B6470;border-bottom:2px solid transparent}
.tabs div.on{color:#111820;font-weight:600;border-bottom-color:#111820}
.bar{padding:12px 20px;display:flex;align-items:center;gap:10px}
.sel{border:1px solid #D5DAE0;border-radius:5px;padding:6px 10px;background:#fff;font-size:13px}
.badge{font-size:12px;color:#8A5A00;background:#FFF4DC;border:1px solid #F0DFB8;
 border-radius:4px;padding:3px 8px}
.tablewrap{padding:0 20px;flex:1;overflow:hidden}
table{width:100%;border-collapse:collapse;font-size:13px}
th{text-align:left;font-weight:500;color:#8A939E;font-size:11.5px;letter-spacing:.02em;
 padding:0 10px 7px;border-bottom:1px solid #E3E6EA}
td{padding:0 12px;height:56px;border-bottom:1px solid #F0F2F5}
tr:hover td{background:#F7F9FB}
td.n{font-family:Consolas,monospace;font-size:13px;color:#5B6470}
input.sc{width:100px;height:32px;border:1px solid #D5DAE0;border-radius:4px;padding:0 8px;
 font-family:Consolas,monospace;font-size:13px;text-align:left}
input.sc.empty{border-style:dashed;border-color:#C3CAD2;color:#A6AEB8}
.dot{display:inline-block;width:6px;height:6px;border-radius:50%;margin-right:6px;vertical-align:1px}
.s-none{color:#8A939E}.s-none .dot{background:#C3CAD2}
.s-ok{color:#1E6B3A}.s-ok .dot{background:#2E9E5B}
.s-fail{color:#A32B22}.s-fail .dot{background:#D24B40}
.notes{padding:10px 20px 0;display:flex;flex-direction:column;gap:6px}
.note{font-size:12.5px;padding:7px 11px;border-radius:4px;border-left:2px solid}
.note.w{background:#FFFBEF;border-color:#E0B84C;color:#6B5320}
.note.d{background:#FEF1F0;border-color:#D24B40;color:#8A2E27}
.foot{height:46px;border-top:1px solid #E3E6EA;display:flex;align-items:center;padding:0 20px;
 gap:16px;font-size:12px;color:#8A939E;background:#fff}
.foot .btn{border:0;border-radius:5px;padding:7px 14px;font-size:12.5px;font-family:inherit}
.foot .b1{background:#EFF1F4;color:#3A424C}
.foot .b2{background:#1E6B3A;color:#fff;margin-left:auto}
</style>
<div class="app">
 <aside class="side">
  <div class="logo">学</div>
  <div style="font-size:11px;color:#8A939E;margin-bottom:8px">我的课程</div>
  <div class="course on"><span class="tag">计1</span>2026计算机应用 1 班</div>
  <div class="course"><span class="tag">计2</span>2026计算机应用 2 班</div>
  <div class="nav" style="font-size:12px;color:#5B6470;margin-top:20px">
    <div>成员与成绩</div><div>全部成员</div><div>按班批量加入</div>
  </div>
  <div class="me"><div class="av">李</div><div><div style="font-size:12.5px">李明</div>
   <div style="font-size:11px;color:#8A939E">教师 · 计算机系</div></div></div>
 </aside>
 <div class="main">
  <div class="top"><h1>JavaWeb 应用开发</h1>
   <span class="meta">JAV2026A · 8 名成员 · 2 个班级分组</span>
   <button class="btn">批量加入</button></div>
  <div class="tabs"><div class="on">成绩录入</div><div>成员管理</div><div>作业</div><div>设置</div></div>
  <div class="bar"><div class="sel">2026计算机应用1班　▾</div><div class="badge">草稿 · 未确认</div>
   <span style="margin-left:auto;font-size:12px;color:#A6AEB8">暂存与确认按整张成绩单</span></div>
  <div class="tablewrap">
   <table>
    <tr><th style="width:130px">学号</th><th>姓名</th><th style="width:110px">成绩</th><th style="width:110px">状态</th></tr>
    {ROWS_D1}
   </table>
  </div>
  <div class="notes">
   <div class="note w">1 名成员尚未录入 —— 留空表示「未录入」，与 0 分是两种不同的事实</div>
   <div class="note d">2 名成员不及格 —— 及格线 60 分，按已填分数统计</div>
  </div>
  <div class="foot"><span>6 名成员　·　未录入 2 名　·　不及格 2 名</span>
   <button class="btn b1">暂存草稿</button><button class="btn b2">最终确认</button></div>
 </div>
</div>"""

# ---------------------------------------------------------------- D2 纸质点名册
D2 = """
<style>
*{margin:0;padding:0;box-sizing:border-box}
body{width:1440px;height:900px;overflow:hidden;background:#E8E3D6;
 font-family:'Microsoft YaHei',sans-serif;color:#1E1B16}
.sheet{position:absolute;inset:0;padding:26px 40px;background:#FFFCF2}
.hd{display:flex;align-items:flex-end;justify-content:space-between;border-bottom:2px solid #1E1B16;padding-bottom:10px}
.hd h1{font-family:'Noto Serif SC',SimSun,serif;font-size:34px;font-weight:700;letter-spacing:.1em}
.hd .r{font-size:12px;color:#6E665A;text-align:right;line-height:1.7}
.sub{margin:12px 0 6px;display:flex;gap:26px;font-size:13px;color:#4A443B}
.sub b{font-weight:600}
.stamp{position:absolute;right:44px;top:132px;width:132px;height:132px;border:4px double #A8322A;
 border-radius:50%;display:flex;align-items:center;justify-content:center;color:#A8322A;
 transform:rotate(-12deg);opacity:.82;font-family:'Noto Serif SC',serif;font-size:19px;
 font-weight:700;text-align:center;line-height:1.35;letter-spacing:.1em}
table{width:100%;border-collapse:collapse;margin-top:14px;font-size:14px}
th{font-family:'Noto Serif SC',serif;font-size:13px;font-weight:600;letter-spacing:.08em;
 text-align:left;padding:9px 12px;border-bottom:1.5px solid #1E1B16;border-top:1px solid #1E1B16}
td{padding:0 12px;height:52px;border-bottom:1px solid #CFC7B6}
tr:nth-child(even) td{background:#FBF7EA}
.rn{width:44px;color:#9A9082;font-family:Consolas,monospace;font-size:12px}
.mono{font-family:Consolas,monospace}
.blank{border-bottom:1.5px dashed #A8322A;display:inline-block;min-width:74px;color:#A8322A}
.pen{font-family:'Noto Serif SC',serif;color:#A8322A}
.tag{font-size:12px;letter-spacing:.06em}
.tag.no{color:#A8322A}.tag.ok{color:#4A6B3A}
.foot2{position:absolute;left:40px;right:40px;bottom:24px;display:flex;align-items:center;
 gap:18px;border-top:1.5px solid #1E1B16;padding-top:12px;font-size:12.5px;color:#4A443B}
.btn{font-family:'Noto Serif SC',serif;border:1.5px solid #1E1B16;background:transparent;
 padding:8px 18px;font-size:14px;letter-spacing:.08em;color:#1E1B16}
.btn.solid{background:#1E1B16;color:#FFFCF2}
.note{position:absolute;left:40px;right:200px;bottom:78px;font-size:13px;line-height:1.9;color:#4A443B}
.note em{font-style:normal;color:#A8322A;font-family:'Noto Serif SC',serif}
</style>
<div class="sheet">
 <div class="hd">
  <h1>成绩记录册</h1>
  <div class="r">课程　JavaWeb 应用开发<br>编号　JAV2026A　·　共 8 名成员</div>
 </div>
 <div class="sub">
  <span>班级　<b>2026计算机应用1班</b></span>
  <span>教师　<b>李明</b></span>
  <span>状态　<b class="pen">草稿 · 未确认</b></span>
  <span style="margin-left:auto">第 <b>1</b> 页</span>
 </div>
 <div class="stamp">草稿<br>未确认</div>
 <table>
  <tr><th class="rn">序</th><th>学号</th><th>姓名</th><th style="width:150px">成绩</th><th style="width:110px">备注</th></tr>
  {ROWS_D2}
 </table>
 <div class="note">
  <em>一、</em>留空为「未录入」，不计入统计；<em>二、</em>填 0 为合法分数，计入不及格（BR08）；
  <em>三、</em>确认后整班只读，学生侧方可查询。
 </div>
 <div class="foot2"><span>共 6 名成员　未录入 2 名　不及格 2 名</span>
  <span style="margin-left:auto"></span>
  <button class="btn">暂存</button><button class="btn solid">最终确认</button></div>
</div>"""

# ---------------------------------------------------------------- D3 大字号投影
D3 = """
<style>
*{margin:0;padding:0;box-sizing:border-box}
body{width:1440px;height:900px;overflow:hidden;background:#FFFFFF;color:#000;
 font-family:'Microsoft YaHei',sans-serif}
.hd{height:96px;border-bottom:6px solid #000;display:flex;align-items:center;padding:0 34px;gap:18px}
.hd h1{font-size:32px;font-weight:800;letter-spacing:-.01em}
.hd .b{margin-left:auto;font-size:20px;font-weight:700;border:3px solid #000;padding:9px 18px}
.sb{height:64px;display:flex;align-items:center;padding:0 34px;gap:22px;border-bottom:3px solid #000}
.sb .k{font-size:20px;font-weight:700}
.sb .st{font-size:19px;font-weight:800;color:#fff;background:#8A5A00;padding:6px 14px}
.wrap{display:flex;height:calc(900px - 96px - 64px - 132px)}
.col{flex:1;display:flex;flex-direction:column;border-right:4px solid #000}
.col:last-child{border-right:0}
.row{display:flex;align-items:center;height:76px;border-bottom:3px solid #000;padding:0 26px;gap:16px}
.row.h{height:52px;background:#000;color:#fff;font-size:19px;font-weight:700}
.row .id{width:150px;font-family:Consolas,monospace;font-size:17px;color:#333}
.row .nm{flex:1;font-size:24px;font-weight:700}
.row .sc{width:110px;font-family:Consolas,monospace;font-size:28px;font-weight:800;text-align:right}
.row .sc.blank{color:#8A5A00;font-size:22px}
.row .st{width:96px;font-size:17px;font-weight:800;text-align:right}
.st.no{color:#8A5A00}.st.ok{color:#0B5A2B}.st.bad{color:#A3151B}
.ft{height:132px;border-top:6px solid #000;display:flex;align-items:center;padding:0 34px;gap:26px}
.ft .s{font-size:22px;font-weight:800}
.ft .s b{font-size:30px}
.ft button{margin-left:auto;font-family:inherit;font-size:24px;font-weight:800;
 border:4px solid #000;background:#fff;color:#000;padding:14px 30px}
.ft button.p{background:#000;color:#fff}
</style>
<div class="hd"><h1>JavaWeb 应用开发　成绩录入</h1><div class="b">未确认</div></div>
<div class="sb"><span class="k">2026计算机应用1班</span>
 <span class="st">草稿</span>
 <span style="font-size:19px;font-weight:700;margin-left:auto">6 名成员 · 未录入 2 · 不及格 2</span></div>
<div class="wrap">
 <div class="col">
  <div class="row h"><span class="id">学号</span><span class="nm">姓名</span><span class="sc">成绩</span><span class="st">状态</span></div>
  {ROWS_D3A}
 </div>
 <div class="col">
  {ROWS_D3B}
 </div>
</div>
<div class="ft"><div class="s">留空 = <b>未录入</b>　｜　0 = <b>0 分</b>（计不及格）</div>
 <button>暂存</button><button class="p">最终确认</button></div>"""

# ---------------------------------------------------------------- D4 分栏卡片
D4 = """
<style>
*{margin:0;padding:0;box-sizing:border-box}
body{width:1440px;height:900px;overflow:hidden;background:#F5F6F8;
 font-family:'Microsoft YaHei',sans-serif;color:#20262E}
.hd{padding:22px 34px 6px;display:flex;align-items:baseline;gap:14px}
.hd h1{font-size:24px;font-weight:700}
.hd .m{font-size:13px;color:#7A828C}
.hd .r{margin-left:auto;font-size:13px;color:#7A828C}
.bar{padding:8px 34px 16px;display:flex;gap:10px;align-items:center}
.sel{background:#fff;border:1px solid #DFE3E8;border-radius:8px;padding:8px 12px;font-size:13.5px}
.pill{font-size:12.5px;font-weight:600;border-radius:999px;padding:6px 13px;background:#FFF3D6;color:#8A5A00}
.stat{margin-left:auto;display:flex;gap:8px}
.stat span{background:#fff;border:1px solid #DFE3E8;border-radius:8px;padding:7px 12px;font-size:12.5px;color:#5B6470}
.stat b{color:#20262E;font-size:15px}
.grid{padding:0 34px;display:grid;grid-template-columns:repeat(3,1fr);gap:20px}
.card{background:#fff;border:1px solid #E4E8EC;border-radius:12px;padding:22px 22px;
 display:flex;flex-direction:column;gap:16px}
.card .t{display:flex;align-items:center;gap:10px}
.card .av{width:34px;height:34px;border-radius:50%;background:#E9EDF2;color:#5B6470;
 display:flex;align-items:center;justify-content:center;font-size:14px;font-weight:600}
.card .nm{font-size:15.5px;font-weight:600}
.card .id{font-size:11.5px;color:#95A0AC;font-family:Consolas,monospace}
.card .badge{margin-left:auto;font-size:11.5px;border-radius:999px;padding:3px 9px}
.b-none{background:#F0F2F5;color:#7A828C}
.b-ok{background:#E7F4EB;color:#1E6B3A}
.b-bad{background:#FDECEA;color:#A32B22}
.field{display:flex;align-items:center;gap:10px}
.field label{font-size:12px;color:#7A828C;width:34px}
.field input{flex:1;height:48px;border:1px solid #DFE3E8;border-radius:8px;padding:0 12px;
 font-family:Consolas,monospace;font-size:17px;font-weight:600;text-align:right}
.field input.empty{border-style:dashed;background:#FBFCFD;color:#A6AEB8;font-weight:500}
.hint{font-size:12px;color:#95A0AC}
.foot{position:absolute;left:0;right:0;bottom:0;height:72px;background:#fff;border-top:1px solid #E4E8EC;
 display:flex;align-items:center;padding:0 34px;gap:20px;font-size:13px;color:#5B6470}
.foot .btn{border-radius:9px;padding:11px 22px;font-size:14px;font-family:inherit;border:1px solid #DFE3E8;background:#fff}
.foot .p{background:#1E6B3A;color:#fff;border-color:#1E6B3A;margin-left:auto}
.note{position:absolute;left:34px;right:34px;bottom:86px;display:flex;gap:12px}
.note div{flex:1;font-size:12.5px;border-radius:9px;padding:10px 14px}
.n1{background:#FFFBEF;color:#6B5320;border:1px solid #F0DFB8}
.n2{background:#FEF1F0;color:#8A2E27;border:1px solid #F3D3CF}
</style>
<div class="hd"><h1>JavaWeb 应用开发</h1><span class="m">JAV2026A · 8 名成员</span>
 <span class="r">成绩录入</span></div>
<div class="bar"><div class="sel">2026计算机应用1班　▾</div><div class="pill">草稿 · 未确认</div>
 <div class="stat"><span>成员 <b>6</b></span><span>未录入 <b>2</b></span><span>不及格 <b>2</b></span></div></div>
<div class="grid">{CARDS_D4}</div>
<div class="note"><div class="n1">留空 = 未录入，不进统计　·　填 0 = 0 分，计入不及格</div>
 <div class="n2">及格线 60 分，按已填分数统计</div></div>
<div class="foot"><span>暂存与确认均以整张成绩单为单位</span>
 <button class="btn">暂存草稿</button><button class="btn p">最终确认</button></div>"""

# ---------------------------------------------------------------- D5 终端等宽
D5 = """
<style>
*{margin:0;padding:0;box-sizing:border-box}
body{width:1440px;height:900px;overflow:hidden;background:#0E1418;color:#C8D3D9;
 font-family:Consolas,'Cascadia Mono',monospace;font-size:14.5px;line-height:1.75}
.pad{padding:22px 28px;height:900px;display:flex;flex-direction:column}
.hd{color:#7FD1A0}
.hd .dim{color:#5C6B75}
.sep{color:#2A3740;white-space:pre;overflow:hidden;height:1.6em}
.box{border:1px solid #2A3740;padding:12px 16px;margin:10px 0}
.k{color:#5C6B75}
.v{color:#E6EEF2}
.warn{color:#D9B45A}.bad{color:#E06C5E}.ok{color:#7FD1A0}.blank{color:#8A9AA4}
table{width:100%;border-collapse:collapse;margin-top:6px}
th{text-align:left;color:#5C6B75;font-weight:400;padding:4px 10px;border-bottom:1px solid #2A3740}
td{padding:13px 12px;border-bottom:1px solid #1B262D}
tr:hover td{background:#141C22}
td.n{color:#8A9AA4}
.cur{background:#141C22;outline:1px solid #2A3740}
.cur td{color:#E6EEF2}
.inp{display:inline-block;min-width:80px;border-bottom:1px dashed #3B4C57;color:#8A9AA4}
.inp.filled{border-bottom:1px solid #7FD1A0;color:#E6EEF2}
.prompt{color:#7FD1A0}
.bar{display:flex;gap:10px;margin-top:auto;padding-top:14px;border-top:1px solid #2A3740}
.btn{border:1px solid #2A3740;color:#C8D3D9;background:transparent;padding:8px 18px;
 font-family:inherit;font-size:13px}
.btn.p{border-color:#7FD1A0;color:#0E1418;background:#7FD1A0}
.hint{margin-top:10px;color:#5C6B75;font-size:12.5px}
</style>
<div class="pad">
 <div class="hd">scoresheet <span class="dim">// JavaWeb 应用开发 · JAV2026A</span></div>
 <div class="hd"><span class="dim">group=</span>2026计算机应用1班 <span class="dim">status=</span>DRAFT <span class="dim">members=</span>8</div>
 <div class="sep">─────────────────────────────────────────────────────────────────────────────</div>
 <div><span class="k">rules:</span> <span class="warn">blank → NOT_RECORDED (excluded from stats)</span>　
  <span class="bad">0 → ZERO_SCORE (counts as failed)</span></div>
 <table>
  <tr><th style="width:150px">student_id</th><th>name</th><th style="width:130px">score</th><th style="width:150px">state</th></tr>
  {ROWS_D5}
 </table>
 <div class="hint"><span class="prompt">$</span> summary: 6 members · 2 not_recorded · 2 failed · pass_line=60</div>
 <div class="bar"><button class="btn">:w 暂存</button><button class="btn p">:confirm 最终确认</button>
  <span style="margin-left:auto;color:#5C6B75">mode=DRAFT　整张成绩单覆盖</span></div>
</div>"""

# ---------------------------------------------------------------- 组装数据
rows_d1 = []
for sid, nm, sc, st in ROWS:
    cls = "" if sc else " empty"
    val = sc if sc else "未录入"
    dot = {"未录入": "s-none", "已录入": "s-ok"}[st]
    if sc and float(sc) < 60:
        dot = "s-fail"
    rows_d1.append(
        f'<tr><td class="n">{sid}</td><td>{nm}</td>'
        f'<td><input class="sc{cls}" value="{val}" readonly></td>'
        f'<td><span class="{dot}"><span class="dot"></span>{st}</span></td></tr>')

rows_d2 = []
for i, (sid, nm, sc, st) in enumerate(ROWS, 1):
    if sc == "":
        cell = '<span class="blank">&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;</span>'
        tag = '<span class="tag no">未录入</span>'
    else:
        fail = float(sc) < 60
        cell = f'<span class="mono">{sc}</span>'
        tag = f'<span class="tag {"no" if fail else "ok"}">{"不及格" if fail else "已录"}</span>'
    rows_d2.append(f'<tr><td class="rn">{i:02d}</td><td class="mono">{sid}</td>'
                   f'<td>{nm}</td><td>{cell}</td><td>{tag}</td></tr>')

def d3row(sid, nm, sc, st, head=False):
    if head:
        return '<div class="row h"><span class="id">学号</span><span class="nm">姓名</span><span class="sc">成绩</span><span class="st">状态</span></div>'
    if sc == "":
        return (f'<div class="row"><span class="id">{sid}</span><span class="nm">{nm}</span>'
                f'<span class="sc blank">未录入</span><span class="st no">待填</span></div>')
    fail = float(sc) < 60
    return (f'<div class="row"><span class="id">{sid}</span><span class="nm">{nm}</span>'
            f'<span class="sc">{sc}</span>'
            f'<span class="st {"bad" if fail else "ok"}">{"不及格" if fail else "已录"}</span></div>')

d3a = "\n".join([d3row(*r) for r in ROWS[:3]])
d3b = d3row(None, None, None, None, head=True) + "\n" + "\n".join([d3row(*r) for r in ROWS[3:]])

cards = []
for sid, nm, sc, st in ROWS:
    if sc == "":
        badge, bcls = "未录入", "b-none"
        inp = '<input class="empty" value="未录入" readonly>'
        hint = "留空不计入统计"
    else:
        fail = float(sc) < 60
        badge, bcls = ("不及格", "b-bad") if fail else ("已录入", "b-ok")
        inp = f'<input value="{sc}" readonly>'
        hint = "低于及格线 60" if fail else "已计入统计"
    cards.append(f"""<div class="card">
  <div class="t"><div class="av">{nm[0]}</div>
   <div><div class="nm">{nm}</div><div class="id">{sid}</div></div>
   <span class="badge {bcls}">{badge}</span></div>
  <div class="field"><label>成绩</label>{inp}</div>
  <div class="hint">{hint}</div></div>""")

rows_d5 = []
for sid, nm, sc, st in ROWS:
    if sc == "":
        cell = '<span class="inp">________</span>'
        state = '<span class="warn">NOT_RECORDED</span>'
        cur = ""
    else:
        fail = float(sc) < 60
        cell = f'<span class="inp filled">{sc}</span>'
        state = f'<span class="{"bad" if fail else "ok"}">{"FAILED" if fail else "RECORDED"}</span>'
        cur = ""
    rows_d5.append(f'<tr{cur}><td class="n">{sid}</td><td>{nm}</td>'
                   f'<td>{cell}</td><td>{state}</td></tr>')

PAGES = [
    ("d1", "D1 密排表格", D1.replace("{ROWS_D1}", "\n".join(rows_d1))),
    ("d2", "D2 纸质点名册", D2.replace("{ROWS_D2}", "\n".join(rows_d2))),
    ("d3", "D3 大字号投影", D3.replace("{ROWS_D3A}", d3a).replace("{ROWS_D3B}", d3b)),
    ("d4", "D4 分栏卡片", D4.replace("{CARDS_D4}", "\n".join(cards))),
    ("d5", "D5 终端等宽", D5.replace("{ROWS_D5}", "\n".join(rows_d5))),
]

for key, name, body in PAGES:
    with open(os.path.join(OUT, f"{key}.html"), "w", encoding="utf-8") as fh:
        fh.write(f'<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
                 f'<title>{name}</title></head><body>{body}</body></html>')

print(f"已生成 {len(PAGES)} 个界面方向 → {OUT}")
for k, n, _ in PAGES:
    print(f"  {k}.html  {n}")
