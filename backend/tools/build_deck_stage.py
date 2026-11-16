"""生成《成绩管理系统》演示文稿 v2 —— 依据 vendor/frontend-slides 的官方规范。

风格：bold-template-pack 的 `soft-editorial`（暖纸 + 鼠尾草绿 + 高正式度 + 低密度），
配色改为本项目青藤色板；架构改为官方 fixed-stage（1920×1080 + deck-stage.js 整体缩放），
因此不存在"内容溢出"这种缺陷——画布固定，缩放交给组件。

用法：python build_deck_stage.py
输出：<项目根>/03-分析与审计/项目演示-成绩管理系统.html
"""
import base64
import io as _io
import os
import re

from PIL import Image

PROJECT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
VENDOR = os.path.join(PROJECT, "vendor", "frontend-slides")
ASSETS = os.path.join(PROJECT, "03-分析与审计", "deck-assets")
REPORTS = os.path.join(PROJECT, "02-交付报告", "实验报告截图")
OUT = os.path.join(PROJECT, "03-分析与审计", "项目演示-成绩管理系统.html")

# ---------------------------------------------------------------- 素材
def data_uri(path, width=1400, quality=84):
    im = Image.open(path).convert("RGB")
    if im.width > width:
        im = im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)
    buf = _io.BytesIO()
    im.save(buf, "JPEG", quality=quality, optimize=True, progressive=True)
    return f"data:image/jpeg;base64,{base64.b64encode(buf.getvalue()).decode()}", len(buf.getvalue())


SHOTS, TOTAL = {}, 0
for key, path, w in [
    ("login",    os.path.join(ASSETS, "01-登录.png"), 1400),
    ("dash",     os.path.join(ASSETS, "02-教师看板.png"), 1400),
    ("courses",  os.path.join(ASSETS, "03-我的课程.png"), 1400),
    ("dir",      os.path.join(ASSETS, "04-班级目录-未注册.png"), 1400),
    ("sheet",    os.path.join(ASSETS, "05-课程工作台-成绩录入.png"), 1600),
    ("skeleton", os.path.join(ASSETS, "05a-骨架屏-加载中.png"), 1200),
    ("student",  os.path.join(ASSETS, "06-学生成绩-三态.png"), 1400),
    ("locked",   os.path.join(REPORTS, "06-已确认-整班只读.png"), 1400),
    ("conflict", os.path.join(REPORTS, "04-并发冲突并列双方值.png"), 1400),
]:
    uri, size = data_uri(path, w)
    SHOTS[key] = uri
    TOTAL += size
    print(f"  内嵌 {key:<9} {size // 1024:>4} KB")
print(f"  图片合计 {TOTAL // 1024} KB")

# 官方 fixed-stage 基础样式（vendor/frontend-slides/viewport-base.css），内联保证离线可放。
# 运行时用 html-template.md 规定的 40 行缩放/翻页实现，不依赖 web component。
viewport_css = open(os.path.join(VENDOR, "viewport-base.css"), encoding="utf-8").read()

RUNTIME = """
(function () {
  var RATIO_W = 1920, RATIO_H = 1080;
  var stage = document.querySelector('.deck-stage');
  var slides = Array.prototype.slice.call(document.querySelectorAll('.slide'));
  var idxEl = document.getElementById('idx');
  var barEl = document.getElementById('bar');
  var current = 0;

  // 固定画布整体等比缩放：只缩放，不重排版面（Fixed Stage Rule）
  function fit() {
    var s = Math.min(window.innerWidth / RATIO_W, window.innerHeight / RATIO_H);
    var x = (window.innerWidth - RATIO_W * s) / 2;
    var y = (window.innerHeight - RATIO_H * s) / 2;
    stage.style.transform = 'translate(' + x + 'px,' + y + 'px) scale(' + s + ')';
  }

  function paint() {
    slides.forEach(function (el, i) { el.classList.toggle('active', i === current); });
    if (idxEl) idxEl.textContent = (current + 1) + ' / ' + slides.length;
    if (barEl) barEl.style.width = ((current + 1) / slides.length * 100) + '%';
  }

  function go(n) {
    current = Math.max(0, Math.min(slides.length - 1, n));
    paint();
  }

  document.addEventListener('keydown', function (e) {
    if (['ArrowRight', 'ArrowDown', 'PageDown', ' ', 'Enter'].indexOf(e.key) >= 0) { e.preventDefault(); go(current + 1); }
    else if (['ArrowLeft', 'ArrowUp', 'PageUp', 'Backspace'].indexOf(e.key) >= 0) { e.preventDefault(); go(current - 1); }
    else if (e.key === 'Home') { e.preventDefault(); go(0); }
    else if (e.key === 'End') { e.preventDefault(); go(slides.length - 1); }
    else if (e.key === 'r' || e.key === 'R') { go(0); }
    else if (/^[1-9]$/.test(e.key)) { go(parseInt(e.key, 10) - 1); }
  });

  // 触摸 / 滚轮（节流）
  var y0 = null;
  document.addEventListener('touchstart', function (e) { y0 = e.touches[0].clientY; }, { passive: true });
  document.addEventListener('touchend', function (e) {
    if (y0 === null) return;
    var dy = e.changedTouches[0].clientY - y0;
    if (Math.abs(dy) > 48) go(current + (dy < 0 ? 1 : -1));
    y0 = null;
  }, { passive: true });

  var lock = false;
  window.addEventListener('wheel', function (e) {
    if (lock || Math.abs(e.deltaY) < 12) return;
    lock = true; go(current + (e.deltaY > 0 ? 1 : -1));
    setTimeout(function () { lock = false; }, 480);
  }, { passive: true });

  window.addEventListener('resize', fit);
  fit(); paint();
})();
"""

# ---------------------------------------------------------------- 页面片段
def chrome(num, total, eyebrow):
    """顶部 eyebrow + 右上页码 + 底部细线（soft-editorial 的 chrome frame）。"""
    return f"""
    <div class="eyebrow">{eyebrow}</div>
    <div class="pagenum">{num:02d} <span>/ {total:02d}</span></div>
    <div class="footrule"></div>"""


def shot_slide(num, total, eyebrow, headline, lead, img_key, note="", side="right"):
    """图文页：大图 + 标题 + 一句话。图为绝对定位卡片，不重排版面。"""
    fig_left, text_left = (960, 100) if side == "right" else (100, 1040)
    text_w = 760 if side == "right" else 740
    return f"""
  <section class="slide">
    {chrome(num, total, eyebrow)}
    <div class="txt" style="left:{text_left}px; top:265px; width:{text_w}px">
      <h2>{headline}</h2>
      <p class="lead">{lead}</p>
      {f'<p class="note">{note}</p>' if note else ''}
    </div>
    <figure class="shot" style="left:{fig_left}px; top:170px; width:880px">
      <img src="{SHOTS[img_key]}" alt="{headline}">
    </figure>
  </section>"""


SLIDES = []
TOTAL_SLIDES = 15

# 01 封面
SLIDES.append(f"""
  <section class="slide cover">
    {chrome(1, TOTAL_SLIDES, "课程增量开发　·　第 8 / 10 / 12 周交付")}
    <h1>成绩管理<em>系统</em></h1>
    <p class="cover-sub">教师建课、整班录入、最终确认；学生只看自己的。<br>权限由服务器判定，界面只显示你获准访问的数据。</p>
    <div class="cover-stats">
      <div><b>6</b><i>个界面</i></div>
      <div><b>23</b><i>个接口</i></div>
      <div><b>198</b><i>项自动化测试</i></div>
    </div>
    <div class="swatches"><i style="background:var(--sage)"></i><i style="background:var(--blush)"></i><i style="background:var(--lilac)"></i><i style="background:var(--lemon)"></i><i style="background:var(--ivy-soft)"></i></div>
    <div class="cover-foot">Spring Boot 3.4.5　·　MyBatis　·　MySQL / H2 双库</div>
  </section>""")

# 02 三个数字
SLIDES.append(f"""
  <section class="slide">
    {chrome(2, TOTAL_SLIDES, "这套系统是什么规模")}
    <h2 class="wide">三层测试，<em>各管一段</em></h2>
    <div class="trio">
      <div class="tcard sage">
        <b>95</b>
        <i>JUnit 集成测试</i>
        <em>MockMvc 打真接口，覆盖每个错误分支</em>
      </div>
      <div class="tcard blush">
        <b>92</b>
        <i>黑盒冒烟断言</i>
        <em>真实 HTTP，独立进程跑完整链路</em>
      </div>
      <div class="tcard lilac">
        <b>11</b>
        <i>浏览器 E2E</i>
        <em>Playwright 点页面，验证真实交互</em>
      </div>
    </div>
    <p class="footnote">逻辑对不对　·　接口通不通　·　页面能不能点</p>
  </section>""")

# 03-06 界面巡礼
SLIDES.append(shot_slide(3, TOTAL_SLIDES, "界面 01 / 06", "登录",
                         "一个页面两个身份入口：教师与学生各落到自己的界面。<br>去哪由服务端决定，页面不自行拼路由。",
                         "login"))
SLIDES.append(shot_slide(4, TOTAL_SLIDES, "界面 02 / 06", "教师看板",
                         "两条并列的路：管理本人课程，或维护全体教师共享的班级目录。",
                         "dash", "不查任何列表 —— 打开即知道该往哪走。", side="left"))
SLIDES.append(shot_slide(5, TOTAL_SLIDES, "界面 03 / 06", "我的课程",
                         "每门课三列统计：学生数 · 未录入 · 不及格。<br>零值也显示 0，不留空。",
                         "courses"))
SLIDES.append(shot_slide(6, TOTAL_SLIDES, "界面 04 / 06　·　核心", "成绩录入工作台",
                         "按「加入时班级」分组逐张录入。留空是<b>未录入</b>，<br>填 0 是<b>0 分</b>——两件不同的事。",
                         "sheet", "同一张成绩单带版本号；暂存是整张覆盖，不做部分保存。", side="left"))

# 07 三态
SLIDES.append(f"""
  <section class="slide">
    {chrome(7, TOTAL_SLIDES, "交互细节")}
    <h2 class="wide">加载中 / 空结果 / 失败，<em>三件事必须长不一样</em></h2>
    <div class="state-row">
      <div class="state">
        <div class="state-label">加载中</div>
        <div class="state-img"><img src="{SHOTS['skeleton']}" alt="加载中骨架屏"></div>
        <p>用骨架屏占位，不用空态模板</p>
      </div>
      <div class="state">
        <div class="state-label">空结果</div>
        <div class="state-blank"><span>搜索无匹配</span><span>本身没有数据</span></div>
        <p>两种空再分开说，并回显搜索词</p>
      </div>
      <div class="state">
        <div class="state-label">失败</div>
        <div class="state-blank bad"><span>错误码</span><span>请求号</span><span>重试</span></div>
        <p>给得出原因，也给得出下一步</p>
      </div>
    </div>
  </section>""")

# 08-11
SLIDES.append(shot_slide(8, TOTAL_SLIDES, "规则 · BR10", "确认之后，整班永久只读",
                         "最终确认是不可逆动作：整班写入一律拒绝，<br>学生侧此刻才第一次看到分数。",
                         "locked"))
SLIDES.append(shot_slide(9, TOTAL_SLIDES, "界面 05 / 06", "学生端：三种形态并存",
                         "未公布是「—」加标签，不是 0 分；<br>42.0 是未通过，0.0 也是未通过，但它是真实分数。",
                         "student", "草稿期间服务端连分数都不下发，前端无从反推。", side="left"))
SLIDES.append(shot_slide(10, TOTAL_SLIDES, "规则 · BR12", "两个人同时改，后来的人不该悄悄覆盖",
                         "版本号不匹配就拒绝写入，并把双方的值并列摆出来，<br>让人自己决定「保留我填的」还是「看最新值」。",
                         "conflict"))
SLIDES.append(shot_slide(11, TOTAL_SLIDES, "扩展 · E1-3", "学生可以自己注册，但不能凭空造人",
                         "凭「学号 + 姓名」注册，两者都要和教师维护的名单对得上。<br>教师侧能看到谁还没注册。",
                         "dir", "", side="left"))

# 12 架构
SLIDES.append(f"""
  <section class="slide">
    {chrome(12, TOTAL_SLIDES, "它是怎么搭起来的")}
    <h2 class="wide">一条竖线到底，<em>没有隐藏的捷径</em></h2>
    <div class="arch">
      <div class="layer"><b>浏览器</b><i>免构建原生 JS 单页 · 6 个界面</i></div>
      <div class="layer"><b>Controller</b><i>23 个端点 · 统一错误体与状态码</i></div>
      <div class="layer"><b>Service</b><i>业务规则 BR01–BR15 全落在这里</i></div>
      <div class="layer"><b>Mapper</b><i>9 个 XML · 全部 #{{}} 参数化，无拼接</i></div>
      <div class="layer last"><b>MySQL / H2</b><i>9 张表 · 同一套 schema 两种库都跑通</i></div>
    </div>
    <p class="footnote">权限在拦截器一刀切；删除闸门与并发条件更新下沉到 SQL，避免「先查后写」的竞态。</p>
  </section>""")

# 13 三条硬规则
SLIDES.append(f"""
  <section class="slide">
    {chrome(13, TOTAL_SLIDES, "三条最容易做错的规则")}
    <div class="rules">
      <div class="rule">
        <b>i.</b>
        <p>未录入 ≠ 0 分</p>
        <em>null 不进任何统计；0 分是合法分数，计入不及格</em>
      </div>
      <div class="rule">
        <b>ii.</b>
        <p>未公布 ≠ 未通过</p>
        <em>教师没确认，学生侧连分数都不下发</em>
      </div>
      <div class="rule">
        <b>iii.</b>
        <p>越权 ≠ 空列表</p>
        <em>返回 403，且响应体里一个字段都不带</em>
      </div>
    </div>
    <p class="footnote">这三条各有一条以上的集成测试盯着，改坏了会红。</p>
  </section>""")

# 14 证据
SLIDES.append(f"""
  <section class="slide">
    {chrome(14, TOTAL_SLIDES, "测试不是摆设")}
    <h2 class="wide">它<em>真的</em>抓到过 bug</h2>
    <div class="trio">
      <div class="tcard blush"><b>7</b><i>个 500</i><em>批量加入在 MySQL 并发下崩溃 —— H2 是 READ COMMITTED，MySQL 是 REPEATABLE READ，只有真库才暴露</em></div>
      <div class="tcard"><b>1</b><i>次丢更新</i><em>两个窗口同时暂存，后写的覆盖了先写的 —— 补上版本号与条件更新</em></div>
      <div class="tcard"><b>1</b><i>次 NPE</i><em>重复加入时成绩为 null，Optional.of(null) 直接抛异常 —— 回归用例已留下</em></div>
    </div>
    <p class="footnote">并发探针 4 类 + 真 MySQL 复核，是这轮最值钱的部分。</p>
  </section>""")

# 15 收尾
SLIDES.append(f"""
  <section class="slide cover">
    {chrome(15, TOTAL_SLIDES, "谢谢")}
    <h1 class="closer">两个增量，一个窄口子做透</h1>
    <p class="cover-sub">成绩录入与确认　·　学生成绩查询<br>不追求功能多，追求「规则说得清、错了能发现」。</p>
    <div class="cover-foot">teacher01 / 123456　　·　　学生 s2026010101 / 123456　　·　　注册 2026010408 / 龚悦 / 任意 6 位</div>
  </section>""")

# ---------------------------------------------------------------- 样式
THEME = """
/* ===== soft-editorial × 青藤色板 ===== */
:root{
  --paper:#F7F7EC; --paper-2:#FBFAF2; --panel-warm:#F1F1E3;
  --ink:#232D24; --ink-soft:#626B56; --ink-3:#8A9280;
  --ivy:#3A7D4E; --ivy-deep:#26603A; --ivy-soft:#7DB58C; --ivy-tint:#E7F2E7;
  --sage:#B7C7A8; --blush:#E8C9B6; --lilac:#C9BEDC; --lemon:#D6DD63; --pink:#E1A4C2;
  --rule-soft:rgba(35,45,36,.16); --rule-med:rgba(35,45,36,.32);
  --card-fill:rgba(255,255,255,.58);
  --serif:'Cormorant Garamond','Noto Serif SC','Songti SC','SimSun',serif;
  --sans:'Work Sans','Microsoft YaHei','PingFang SC','Noto Sans SC',sans-serif;
  --stage-bg:#E8E8DA; --slide-bg:var(--paper);
}
.slide{ background:var(--paper); font-family:var(--sans); color:var(--ink); }
.slide *{ box-sizing:border-box; margin:0; padding:0; }

/* chrome：eyebrow / 页码 / 底部细线（尺寸按 1920×1080 画布） */
.eyebrow{ position:absolute; left:80px; top:60px; font-family:var(--sans);
  font-size:21px; letter-spacing:.22em; color:var(--ivy); font-weight:500; text-transform:uppercase; }
.pagenum{ position:absolute; right:80px; top:58px; font-family:var(--serif);
  font-style:italic; font-size:26px; color:var(--ink-soft); letter-spacing:.02em; }
.pagenum span{ color:var(--ink-3); font-size:20px; font-style:italic; }
.footrule{ position:absolute; left:80px; right:80px; bottom:50px; height:1px; background:var(--rule-soft); }

/* 标题体系（Carant 的体量换算到 1920 画布） */
h1{ position:absolute; left:80px; top:270px; font-family:var(--serif); font-weight:500;
  font-size:168px; line-height:.94; letter-spacing:-.02em; }
h1.closer{ font-size:118px; top:330px; max-width:1400px; }
h2{ font-family:var(--serif); font-weight:500; font-size:104px; line-height:.98; letter-spacing:-.015em; }
h2.wide{ position:absolute; left:80px; top:170px; right:80px; font-size:88px; }
.lead{ font-family:var(--serif); font-size:38px; line-height:1.5; color:var(--ink-soft); margin-top:34px; }
h1 em, h2 em, .lead em{ font-style:normal; font-weight:400; color:var(--ivy-deep); }
h1 em, h2 em{ letter-spacing:-.01em; }
.lead b{ color:var(--ivy-deep); font-weight:600; }
.note{ font-size:25px; line-height:1.6; color:var(--ink-3); margin-top:26px;
  padding-left:20px; border-left:2px solid var(--sage); }
.footnote{ position:absolute; left:80px; right:80px; bottom:86px; font-size:24px;
  color:var(--ink-3); letter-spacing:.02em; }

/* 封面 */
.cover h1{ font-size:196px; top:255px; max-width:1180px; }
.dropcap::first-letter{ float:left; font-family:var(--serif); font-size:132px; font-weight:500;
  line-height:.85; padding:8px 14px 0 0; color:var(--ivy-deep); }
.cover-sub{ position:absolute; left:84px; top:660px; font-size:33px; line-height:1.72; color:var(--ink-soft); }
.cover-stats{ position:absolute; right:80px; top:300px; width:420px; display:flex; flex-direction:column; gap:44px;
  border-left:1px solid var(--rule-soft); padding-left:52px; }
.cover-stats div{ display:flex; align-items:baseline; gap:18px; }
.cover-stats b{ font-family:var(--serif); font-size:92px; font-weight:500; color:var(--ivy-deep); line-height:1; }
.cover-stats i{ font-style:normal; font-size:22px; color:var(--ink-3); letter-spacing:.1em; }
.cover-foot{ position:absolute; left:84px; bottom:86px; font-size:23px; color:var(--ink-3); }
/* Cover swatch row：3–5 个 56px 圆形色盘，Soft Editorial 的色彩签名 */
.swatches{ position:absolute; right:80px; top:120px; display:flex; gap:16px; }
.swatches i{ width:56px; height:56px; border-radius:999px; display:block; }

/* 图文页 */
.txt{ position:absolute; }   /* 必须有定位，否则 left/top 被忽略（踩过） */
.txt h2{ font-size:86px; }
.shot{ position:absolute; border-radius:32px; overflow:hidden; background:var(--paper-2);
  border:1px solid var(--rule-soft); box-shadow:0 40px 90px -50px rgba(35,45,36,.5); }
.shot img{ display:block; width:100%; height:auto; }

/* 三张卡 */
.trio{ position:absolute; left:80px; right:80px; top:320px; display:grid;
  grid-template-columns:repeat(3,1fr); gap:36px; }
.tcard{ background:var(--card-fill); border:1px solid var(--rule-soft); border-radius:32px;
  padding:56px 48px; min-height:540px; display:flex; flex-direction:column; justify-content:center; }
.tcard.sage{ background:var(--sage); border-color:transparent; }
.tcard.blush{ background:var(--blush); border-color:transparent; }
.tcard.lilac{ background:var(--lilac); border-color:transparent; }
.tcard b{ font-family:var(--serif); font-size:150px; font-weight:500; line-height:.9; letter-spacing:-.02em; }
.tcard i{ font-style:normal; font-size:26px; font-weight:600; margin-top:14px; }
.tcard em{ font-style:normal; font-size:24px; line-height:1.7; color:var(--ink-soft); margin-top:16px; }

.pill{ display:inline-block; border-radius:999px; padding:6px 18px; font-size:20px;
  background:var(--panel-warm); border:1px solid var(--rule-soft); color:var(--ink-soft); }
/* 三态 */
.state-row{ position:absolute; left:80px; right:80px; top:320px; display:grid;
  grid-template-columns:repeat(3,1fr); gap:32px; }
.state-label{ font-size:22px; font-weight:600; color:var(--ivy-deep); letter-spacing:.12em; margin-bottom:16px; }
.state-img{ border-radius:24px; overflow:hidden; border:1px solid var(--rule-soft); height:440px; }
.state-img img{ width:100%; height:100%; object-fit:cover; object-position:top; }
.state-blank{ height:440px; border-radius:24px; border:1px dashed var(--rule-med); background:var(--paper-2);
  display:flex; flex-direction:column; align-items:center; justify-content:center; gap:12px; }
.state-blank span{ font-size:22px; color:var(--ink-3); }
.state-blank.bad{ border-color:#DCB3B8; background:#FAE7E9; }
.state-blank.bad span{ color:#9C2F3C; }
.state p{ font-size:24px; color:var(--ink-soft); margin-top:16px; }

/* 架构 */
.arch{ position:absolute; left:80px; top:310px; width:1520px; }
.layer{ display:flex; align-items:baseline; gap:36px; padding:30px 0 30px 30px;
  border-left:2px solid var(--sage); margin-bottom:14px; }
.layer.last{ border-left-color:var(--ivy); }
.layer b{ font-family:var(--serif); font-size:44px; min-width:300px; color:var(--ivy-deep); font-weight:500; }
.layer i{ font-style:normal; font-size:27px; color:var(--ink-soft); }

/* 硬规则 */
.rules{ position:absolute; left:80px; right:80px; top:400px; display:grid;
  grid-template-columns:repeat(3,1fr); gap:44px; }
.rule{ border-top:1px solid var(--rule-med); padding-top:34px; }
.rule b{ font-family:var(--serif); font-style:italic; font-size:38px; color:var(--ivy);
  letter-spacing:.02em; text-transform:lowercase; }
.rule p{ font-family:var(--serif); font-size:74px; line-height:1.22; margin:26px 0 20px; }
.rule em{ font-style:normal; font-size:25px; line-height:1.66; color:var(--ink-3); }

@media (prefers-reduced-motion: reduce){ *{ transition:none !important; animation:none !important; } }
"""

HTML = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>成绩管理系统 · 项目演示</title>
<style>
/* ---------- 官方 fixed-stage 基础（vendor/frontend-slides/viewport-base.css） ---------- */
{viewport_css}
/* ---------- soft-editorial × 青藤 ---------- */
{THEME}
</style>
</head>
<body>
<div id="bar"></div>
<div id="idx"></div>
<div class="deck-viewport">
  <main class="deck-stage">
{chr(10).join(SLIDES)}
  </main>
</div>
<script>
{RUNTIME}
</script>
</body>
</html>
"""

with open(OUT, "w", encoding="utf-8") as fh:
    fh.write(HTML)

size_mb = os.path.getsize(OUT) / 1024 / 1024
print(f"\n已生成：{OUT}")
print(f"  幻灯片 {len(SLIDES)} 页 · 文件 {size_mb:.2f} MB")
print(f"  架构：fixed-stage 1920×1080（viewport-base.css + 40 行缩放运行时）")
