"""验证 V4「成绩单」方向能否撑起整体风格：同一套语言做 4 种页型。

页型：封面 / 图文页（放界面截图）/ 状态页（三态）/ 收尾页
关键考验：截图怎么嵌进「成绩单」的语言里而不违和。
"""
import base64, io as _io, os
from PIL import Image

PROJECT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(PROJECT, "03-分析与审计", "design-previews", "v4-system")
ASSETS = os.path.join(PROJECT, "03-分析与审计", "deck-assets")
os.makedirs(OUT, exist_ok=True)

def uri(path, w=1500, q=86):
    im = Image.open(path).convert("RGB")
    if im.width > w:
        im = im.resize((w, round(im.height * w / im.width)), Image.LANCZOS)
    b = _io.BytesIO(); im.save(b, "JPEG", quality=q, optimize=True)
    return "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode()

SHOT = uri(os.path.join(ASSETS, "05-课程工作台-成绩录入.png"))
SHOT_SK = uri(os.path.join(ASSETS, "05a-骨架屏-加载中.png"), 1100)

CSS = """
*{margin:0;padding:0;box-sizing:border-box}
html,body{width:1920px;height:1080px;overflow:hidden}
.slide{width:1920px;height:1080px;position:relative;overflow:hidden;
 background:#FFFDF8;color:#20242B;font-family:'Microsoft YaHei',sans-serif}
.serif{font-family:'Noto Serif SC','Songti SC',SimSun,serif}
.mono{font-family:Consolas,'Cascadia Mono',monospace;font-variant-numeric:tabular-nums}
.form{position:absolute;left:120px;right:120px;top:88px;bottom:88px;border:2px solid #20242B}
.tt{text-align:center;font-family:'Noto Serif SC',serif;font-size:56px;font-weight:700;
 letter-spacing:.16em;padding:26px 0 22px;border-bottom:2px solid #20242B}
.meta{display:grid;grid-template-columns:repeat(4,1fr);font-size:19px;border-bottom:1px solid #20242B}
.meta div{padding:14px 18px;border-right:1px solid #CBD0D6}
.meta div:last-child{border-right:0}
.meta b{font-weight:600;font-family:Consolas,monospace;margin-left:9px}
.red{color:#B3261E;font-weight:700}
.pen{font-family:'Noto Serif SC',serif;color:#B3261E}
.stamp{position:absolute;width:196px;height:196px;border:6px double #B3261E;border-radius:50%;
 display:flex;flex-direction:column;align-items:center;justify-content:center;color:#B3261E;
 transform:rotate(-11deg);opacity:.9}
.stamp .a{font-size:24px;font-weight:700;letter-spacing:.13em}
.stamp .b{font-size:17px;margin-top:8px;letter-spacing:.1em}
.foot{position:absolute;left:120px;right:120px;bottom:100px;font-size:20px;color:#5C646F;
 border-top:1px solid #CBD0D6;padding-top:16px;display:flex;justify-content:space-between}
"""

# ---------- 1 封面 ----------
P1 = f"""
<div class="slide">
 <div class="form">
  <div class="tt">成 绩 单</div>
  <div class="meta">
   <div>课程<b>JavaWeb 应用开发</b></div><div>班级<b>2026 计算机应用 1 班</b></div>
   <div>成员<b>6 人</b></div><div>状态<b class="red">草稿 · 未确认</b></div>
  </div>
  <div style="position:absolute;left:60px;top:150px;font-size:150px;font-weight:700;
   font-family:'Noto Serif SC',serif;letter-spacing:.10em;line-height:1.28">成绩管理<br>系统</div>
  <div style="position:absolute;left:66px;top:530px;font-size:25px;line-height:2;color:#3A424C">
   课程增量开发　第 8 / 10 / 12 周交付<br>
   教师建课 · 整班录入 · 最终确认 · 学生查询
  </div>
  <div style="position:absolute;right:60px;top:170px;display:grid;grid-template-columns:1fr 1fr;gap:0;width:600px;border:1px solid #20242B">
   <div style="padding:20px 24px;border-right:1px solid #CBD0D6;border-bottom:1px solid #CBD0D6">
     <div style="font-size:17px;color:#6A727C">界面</div>
     <div class="mono" style="font-size:60px;font-weight:600">6</div></div>
   <div style="padding:20px 24px;border-bottom:1px solid #CBD0D6">
     <div style="font-size:17px;color:#6A727C">接口</div>
     <div class="mono" style="font-size:60px;font-weight:600">23</div></div>
   <div style="padding:20px 24px;border-right:1px solid #CBD0D6">
     <div style="font-size:17px;color:#6A727C">自动化测试</div>
     <div class="mono" style="font-size:60px;font-weight:600">198</div></div>
   <div style="padding:20px 24px">
     <div style="font-size:17px;color:#6A727C">数据表</div>
     <div class="mono" style="font-size:60px;font-weight:600">9</div></div>
  </div>
  <div class="stamp" style="right:150px;bottom:150px"><span class="a">尚 未 确 认</span><span class="b">DRAFT</span></div>
 </div>
</div>"""

# ---------- 2 图文页：截图当「附表」 ----------
P2 = f"""
<div class="slide">
 <div class="form">
  <div class="tt" style="font-size:44px">附 表 一 · 成 绩 录 入 界 面</div>
  <div class="meta">
   <div>对应规则<b>BR08 / BR10</b></div><div>接口<b>/api/scoresheets</b></div>
   <div>版本<b>v6</b></div><div>状态<b>草稿</b></div>
  </div>
  <div style="position:absolute;left:30px;top:170px;width:1000px;border:1px solid #20242B;background:#fff">
   <img src="{SHOT}" style="display:block;width:100%">
   <div style="font-size:16px;color:#6A727C;padding:10px 14px;border-top:1px solid #DCE0E5;font-family:Consolas,monospace">
     图 1　按「加入时班级」分组逐张录入
   </div>
  </div>
  <div style="position:absolute;left:1080px;top:180px;width:640px">
   <div style="font-size:40px;font-family:'Noto Serif SC',serif;font-weight:700;line-height:1.35">
     留空是<b class="red">未录入</b><br>填 0 是<b class="red">0 分</b>
   </div>
   <div style="width:70px;height:5px;background:#B3261E;margin:26px 0"></div>
   <div style="font-size:22px;line-height:2;color:#3A424C">
    同一列里的两种事实：<br>
    空值不进任何统计；<br>
    0 分是合法分数，计入不及格。<br><br>
    暂存与确认都以整张成绩单为单位，<br>
    不做部分保存。
   </div>
  </div>
  <div class="pen" style="position:absolute;left:1090px;bottom:180px;font-size:22px;transform:rotate(-4deg)">
   统计口径不同 → 不能合并成一个「0」
  </div>
 </div>
 <div class="foot"><span>成绩管理系统　·　附表一</span><span>2 / 4</span></div>
</div>"""

# ---------- 3 状态页：三种批注 ----------
P3 = f"""
<div class="slide">
 <div class="form">
  <div class="tt" style="font-size:44px">附 表 二 · 三 种 页 面 状 态</div>
  <div class="meta">
   <div>覆盖<b>加载中 / 空结果 / 失败</b></div><div>原则<b>三者必须可区分</b></div>
   <div>实测<b>Playwright 11 条</b></div><div>状态<b>已验收</b></div>
  </div>
  <div style="display:grid;grid-template-columns:1fr 1fr 1fr;position:absolute;left:30px;right:30px;top:168px;height:720px">
   <div style="border-right:1px solid #DCE0E5;padding:0 26px">
     <div style="font-size:26px;font-family:'Noto Serif SC',serif;font-weight:700;margin-bottom:16px">一、加载中</div>
     <div style="border:1px solid #20242B;overflow:hidden;height:340px">
       <img src="{SHOT_SK}" style="width:100%;height:100%;object-fit:cover;object-position:top">
     </div>
     <div style="font-size:20px;line-height:1.9;color:#3A424C;margin-top:18px">
       用<b>骨架行</b>占位，不使用空态模板。<br>让「还没到」看起来像还没填的表。
     </div>
   </div>
   <div style="border-right:1px solid #DCE0E5;padding:0 26px">
     <div style="font-size:26px;font-family:'Noto Serif SC',serif;font-weight:700;margin-bottom:16px">二、空结果</div>
     <div style="border:1px dashed #9AA2AC;height:340px;display:flex;flex-direction:column;
      align-items:center;justify-content:center;gap:14px;color:#6A727C;font-size:21px">
       <span>搜索无匹配</span><span style="color:#C3C9D0">·</span><span>本身没有数据</span>
     </div>
     <div style="font-size:20px;line-height:1.9;color:#3A424C;margin-top:18px">
       两种空<b>分开说</b>，并回显搜索词。<br>本栏无记录 ≠ 查不到。
     </div>
   </div>
   <div style="padding:0 26px">
     <div style="font-size:26px;font-family:'Noto Serif SC',serif;font-weight:700;margin-bottom:16px">三、失败</div>
     <div style="border:1px solid #B3261E;height:340px;display:flex;flex-direction:column;
      align-items:center;justify-content:center;gap:12px;color:#B3261E;font-size:21px;position:relative">
       <span>错误码</span><span>请求号</span><span>重试</span>
       <div class="pen" style="position:absolute;right:24px;bottom:18px;font-size:40px;transform:rotate(-14deg)">✗</div>
     </div>
     <div style="font-size:20px;line-height:1.9;color:#3A424C;margin-top:18px">
       给得出<b>原因</b>，也给得出<b>下一步</b>。<br>只写「出错了」等于没写。
     </div>
   </div>
  </div>
 </div>
 <div class="foot"><span>成绩管理系统　·　附表二</span><span>3 / 4</span></div>
</div>"""

# ---------- 4 收尾 ----------
P4 = f"""
<div class="slide">
 <div class="form">
  <div class="tt" style="font-size:52px">确 认 与 交 付</div>
  <div style="position:absolute;left:70px;top:210px;width:1050px">
   <div style="font-size:64px;font-family:'Noto Serif SC',serif;font-weight:700;line-height:1.5">
    两个增量，<br>一个窄口子做透。
   </div>
   <div style="width:90px;height:5px;background:#B3261E;margin:30px 0"></div>
   <div style="font-size:23px;line-height:2.1;color:#3A424C">
    增量一　成绩录入与确认（含并发与锁定）<br>
    增量二　学生成绩查询（草稿不下发）<br>
    不追求功能多，追求「规则说得清、错了能发现」。
   </div>
  </div>
  <div style="position:absolute;right:70px;top:220px;width:560px;border:1px solid #20242B">
   <div style="background:#EEF0F3;padding:14px 20px;font-size:17px;font-weight:600;border-bottom:1px solid #20242B">
     演示账号
   </div>
   <div style="font-size:20px;line-height:2.4;padding:20px 22px;font-family:Consolas,monospace">
    教师　teacher01 / 123456<br>
    学生　s2026010101 / 123456<br>
    注册　2026010408 / 龚悦 / 任意 6 位
   </div>
  </div>
  <div class="stamp" style="right:130px;bottom:170px;transform:rotate(-9deg)">
   <span class="a">已 确 认</span><span class="b">CONFIRMED</span>
  </div>
  <div class="pen" style="position:absolute;left:76px;bottom:210px;font-size:24px;transform:rotate(-3deg)">
   确认后整班只读，学生侧方可查询
  </div>
 </div>
 <div class="foot"><span>成绩管理系统　·　结课交付</span><span>4 / 4</span></div>
</div>"""

pages = [("p1", "封面", P1), ("p2", "图文页", P2), ("p3", "状态页", P3), ("p4", "收尾", P4)]
for k, name, body in pages:
    with open(os.path.join(OUT, f"{k}.html"), "w", encoding="utf-8") as fh:
        fh.write(f'<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
                 f'<title>V4 {name}</title><style>{CSS}</style></head><body>{body}</body></html>')
print(f"已生成 {len(pages)} 页 → {OUT}")
for k, n, _ in pages:
    print(f"  {k}.html  {n}")
