"""生成《成绩管理系统》项目演示文稿（单文件 HTML，图片 base64 内嵌，离线双击可放映）。

用法：
    python build_deck.py
输出：
    <项目根>/03-分析与审计/项目演示-成绩管理系统.html

设计依据：本地 skill `frontend-slides`（Swiss Modern 骨架 + 强制视口适配 + 密度上限），
配色改用项目自己的青藤色板，保证演示与项目视觉一致。
"""
import base64
import io as _io
import os

from PIL import Image

PROJECT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ASSETS = os.path.join(PROJECT, "03-分析与审计", "deck-assets")
OUT = os.path.join(PROJECT, "03-分析与审计", "项目演示-成绩管理系统.html")
REPORTS = os.path.join(PROJECT, "02-交付报告", "实验报告截图")


def img(path, width=1500, quality=86):
    """读图 -> 缩放 -> JPEG -> base64 data URI（内嵌后单文件可离线放映）。"""
    im = Image.open(path).convert("RGB")
    if im.width > width:
        im = im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)
    buf = _io.BytesIO()
    im.save(buf, "JPEG", quality=quality, optimize=True, progressive=True)
    b64 = base64.b64encode(buf.getvalue()).decode()
    return f"data:image/jpeg;base64,{b64}", len(buf.getvalue())


def asset(name):
    return os.path.join(ASSETS, name)


def report(name):
    return os.path.join(REPORTS, name)


# ---------------------------------------------------------------- 素材
SHOTS = {}
TOTAL = 0
for key, path, w in [
    ("login",    asset("01-登录.png"), 1500),
    ("dash",     asset("02-教师看板.png"), 1500),
    ("courses",  asset("03-我的课程.png"), 1500),
    ("dir",      asset("04-班级目录-未注册.png"), 1500),
    ("sheet",    asset("05-课程工作台-成绩录入.png"), 1600),
    ("skeleton", asset("05a-骨架屏-加载中.png"), 1100),
    ("student",  asset("06-学生成绩-三态.png"), 1500),
    ("locked",   report("06-已确认-整班只读.png"), 1300),
    ("conflict", report("04-并发冲突并列双方值.png"), 1300),
]:
    uri, size = img(path, w)
    SHOTS[key] = uri
    TOTAL += size
    print(f"  内嵌 {key:<9} {size // 1024:>4} KB")

print(f"  图片合计 {TOTAL // 1024} KB（base64 后约 {int(TOTAL * 1.34) // 1024} KB）")


# ---------------------------------------------------------------- 幻灯片
def shot_slide(kicker, title, lead, img_key, note="", flip=False):
    """图文页：图片占大头，文字只留一句。"""
    side = "right" if not flip else "left"
    return f"""
<section class="slide{' flip' if flip else ''}">
  <div class="slide-content shot-layout">
    <div class="shot-text">
      <div class="kicker">{kicker}</div>
      <h2>{title}</h2>
      <p class="lead">{lead}</p>
      {f'<p class="note">{note}</p>' if note else ''}
    </div>
    <figure class="shot shot-{side}">
      <img src="{SHOTS[img_key]}" alt="{title}">
    </figure>
  </div>
</section>"""


SLIDES = []

# 1 封面
SLIDES.append("""
<section class="slide cover">
  <div class="slide-content">
    <div class="cover-grid">
      <div class="cover-left">
        <div class="kicker">课程增量开发 · 第 8 / 10 / 12 周交付</div>
        <h1>成绩管理系统</h1>
        <p class="tagline">教师建课、整班录入、最终确认；学生只看自己的<br>权限由服务器判定，界面只显示你获准访问的数据</p>
      </div>
      <div class="cover-right">
        <div class="stat"><b>6</b><span>个界面</span></div>
        <div class="stat"><b>23</b><span>个接口</span></div>
        <div class="stat"><b>198</b><span>项自动化测试</span></div>
      </div>
    </div>
    <div class="cover-foot">
      <span>Spring Boot 3.4.5 · MyBatis · MySQL / H2 双库</span>
      <span class="hint">← → 或空格翻页</span>
    </div>
  </div>
</section>""")

# 2 三个数字（大字页，几乎无文字）
SLIDES.append("""
<section class="slide numbers">
  <div class="slide-content">
    <div class="kicker">这套系统是什么规模</div>
    <div class="big-three">
      <div class="big">
        <b>95</b>
        <span>JUnit 集成测试</span>
        <em>MockMvc 打真接口，覆盖每个错误分支</em>
      </div>
      <div class="big">
        <b>92</b>
        <span>黑盒冒烟断言</span>
        <em>真实 HTTP，另起进程跑完整链路</em>
      </div>
      <div class="big">
        <b>11</b>
        <span>浏览器 E2E</span>
        <em>Playwright 点页面，验证真实交互</em>
      </div>
    </div>
    <p class="footline">三层测试各管一段：逻辑对不对 · 接口通不通 · 页面能不能点</p>
  </div>
</section>""")

# 3 界面巡礼：登录
SLIDES.append(shot_slide(
    "界面 01 / 06", "登录",
    "一个页面两个身份入口：教师与学生各落到自己的界面，<br>服务端决定去哪，页面不自行拼路由。",
    "login"))

# 4 教师看板
SLIDES.append(shot_slide(
    "界面 02 / 06", "教师看板",
    "两条并列的路：管理本人课程，或维护全体教师共享的班级目录。",
    "dash", "不查任何列表 —— 打开即知道该往哪走。", flip=True))

# 5 我的课程
SLIDES.append(shot_slide(
    "界面 03 / 06", "我的课程",
    "每门课三列统计：学生数 · 未录入 · 不及格。<br>零值也显示 0，不留空。",
    "courses"))

# 6 成绩录入工作台（重点页）
SLIDES.append(shot_slide(
    "界面 04 / 06 · 核心", "成绩录入工作台",
    "按「加入时班级」分组逐张录入。留空是<b>未录入</b>，<br>填 0 是<b>0 分</b>——两件不同的事，统计口径也不同。",
    "sheet", "同一张成绩单带版本号；暂存是整张覆盖，不做部分保存。", flip=True))

# 7 三态对照（骨架屏 + 一句）
SLIDES.append(f"""
<section class="slide three-states">
  <div class="slide-content">
    <div class="kicker">交互细节</div>
    <h2>加载中 / 空结果 / 失败，三件事必须长不一样</h2>
    <div class="state-row">
      <div class="state-card">
        <div class="state-label">加载中</div>
        <div class="state-img skeleton"><img src="{SHOTS['skeleton']}" alt="加载中骨架屏"></div>
        <p>用骨架屏占位，不用空态模板</p>
      </div>
      <div class="state-card">
        <div class="state-label">空结果</div>
        <div class="state-blank">
          <span>搜索无匹配</span>
          <span>本身没有数据</span>
        </div>
        <p>两种空再分开说，并回显搜索词</p>
      </div>
      <div class="state-card">
        <div class="state-label">失败</div>
        <div class="state-blank error">
          <span>错误码</span>
          <span>请求号</span>
          <span>重试</span>
        </div>
        <p>给得出原因，也给得出下一步</p>
      </div>
    </div>
  </div>
</section>""")

# 8 整班确认后只读
SLIDES.append(shot_slide(
    "规则 · BR10", "确认之后，整班永久只读",
    "最终确认是不可逆动作：整班写入一律拒绝，<br>学生侧此刻才第一次看到分数。",
    "locked"))

# 9 学生端三态
SLIDES.append(shot_slide(
    "界面 05 / 06", "学生端：三种形态并存",
    "未公布是「—」+ 标签，不是 0 分；<br>42.0 是未通过，0.0 也是未通过但它是真实分数。",
    "student", "草稿期间服务端连分数都不下发，前端无从反推。", flip=True))

# 10 并发冲突
SLIDES.append(shot_slide(
    "规则 · BR12", "两个人同时改，后来的人不该悄悄覆盖",
    "版本号不匹配就拒绝写入，并把双方的值并列摆出来，<br>让人自己决定「保留我填的」还是「看最新值」。",
    "conflict"))

# 11 注册 / 未注册
SLIDES.append(shot_slide(
    "扩展 · E1-3", "学生可以自己注册，但不能凭空造人",
    "凭「学号 + 姓名」注册，两者都要和教师维护的名单对得上；<br>对不上就是「学号不在名单里」。教师侧能看到谁还没注册。",
    "dir"))

# 12 架构（纯 CSS 画的抽象图，不用外部图）
SLIDES.append("""
<section class="slide arch">
  <div class="slide-content">
    <div class="kicker">它是怎么搭起来的</div>
    <h2>一条竖线到底，没有隐藏的捷径</h2>
    <div class="arch-flow">
      <div class="layer"><b>浏览器</b><span>免构建原生 JS 单页 · 6 个界面</span></div>
      <div class="arrow"></div>
      <div class="layer mid"><b>Controller</b><span>23 个端点 · 统一错误体与状态码</span></div>
      <div class="arrow"></div>
      <div class="layer mid"><b>Service</b><span>业务规则 BR01–BR15 全落在这里</span></div>
      <div class="arrow"></div>
      <div class="layer"><b>Mapper</b><span>9 个 XML · 全部 #{} 参数化，无拼接</span></div>
      <div class="arrow"></div>
      <div class="layer last"><b>MySQL / H2</b><span>9 张表 · 同一套 schema 两种库都跑通</span></div>
    </div>
    <p class="footline">权限在拦截器一刀切；删除闸门、并发条件更新下沉到 SQL，避免"先查后写"的竞态。</p>
  </div>
</section>""")

# 13 三条硬规则（大字）
SLIDES.append("""
<section class="slide rules">
  <div class="slide-content">
    <div class="kicker">三条最容易做错的规则</div>
    <div class="rule-list">
      <div class="rule">
        <b>01</b>
        <p>未录入 ≠ 0 分</p>
        <em>null 不进任何统计；0 分是合法分数，计入不及格</em>
      </div>
      <div class="rule">
        <b>02</b>
        <p>未公布 ≠ 未通过</p>
        <em>教师没确认，学生侧连分数都不下发</em>
      </div>
      <div class="rule">
        <b>03</b>
        <p>越权 ≠ 空列表</p>
        <em>返回 403，且响应体里一个字段都不带</em>
      </div>
    </div>
    <p class="footline">这三条各有一条以上的集成测试盯着，改坏了会红。</p>
  </div>
</section>""")

# 14 测试抓到的 bug（证据页）
SLIDES.append("""
<section class="slide evidence">
  <div class="slide-content">
    <div class="kicker">测试不是摆设</div>
    <h2>它真的抓到过 bug</h2>
    <div class="ev-grid">
      <div class="ev">
        <b>7 个 500</b>
        <span>批量加入成员在 MySQL 并发下崩溃 —— H2 是 READ COMMITTED，MySQL 是 REPEATABLE READ，只有真库才暴露</span>
      </div>
      <div class="ev">
        <b>1 次丢更新</b>
        <span>两个窗口同时暂存，后写的把先写的覆盖掉 —— 补上版本号与条件更新</span>
      </div>
      <div class="ev">
        <b>1 次 NPE</b>
        <span>重复加入时成绩为 null，Optional.of(null) 直接抛异常 —— 回归用例已留下</span>
      </div>
    </div>
    <p class="footline">并发探针 4 类 + 真 MySQL 复核，是这轮最值钱的部分。</p>
  </div>
</section>""")

# 15 收尾
SLIDES.append("""
<section class="slide closing">
  <div class="slide-content">
    <div class="kicker">谢谢</div>
    <h2>两个增量，一个窄口子做透</h2>
    <p class="lead">成绩录入与确认 · 学生成绩查询<br>不追求功能多，追求“规则说得清、错了能发现”。</p>
    <div class="closing-meta">
      <span>演示账号 teacher01 / 123456</span>
      <span>学生 s2026010101 / 123456</span>
      <span>学生注册 2026010408 / 龚悦 / 任意 6 位口令</span>
    </div>
  </div>
</section>""")

HTML = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>成绩管理系统 · 项目演示</title>
<style>
/* ============================================================
   VIEWPORT FITTING: MANDATORY BASE（来自 frontend-slides）
   ============================================================ */
/* 注意：不要给 html/body 设 height:100% —— 那会把文档锁成一屏高，
   滚动容器变成 body，window.scrollTo 就失效（页码走画面不走）。
   这里让内容自己撑开，滚动交给 html。 */
html, body { margin: 0; overflow-x: hidden; }
html { scroll-snap-type: y mandatory; scroll-behavior: smooth; height: auto; }
body { height: auto; }
.slide {
  width: 100vw; height: 100vh; height: 100dvh; overflow: hidden;
  scroll-snap-align: start; display: flex; flex-direction: column; position: relative;
}
.slide-content {
  flex: 1; display: flex; flex-direction: column; justify-content: center;
  max-height: 100%; overflow: hidden; padding: var(--slide-padding);
}

:root{
  /* 青藤色板（与项目界面一致） */
  --ivy:#3A7D4E; --ivy-deep:#26603A; --ivy-soft:#7DB58C; --ivy-tint:#E7F2E7;
  --cream:#F7F7EC; --panel:#FBFAF2; --ink:#232D24; --ink-2:#5E6753; --ink-3:#8A9280;
  --line:#DEDFCC; --warn:#8A6113;
  --slide-padding: clamp(1.6rem, 5vw, 5rem);
  --title-size: clamp(1.8rem, 5.2vw, 4.2rem);
  --h2-size: clamp(1.25rem, 3.4vw, 2.6rem);
  --body-size: clamp(0.8rem, 1.15vw, 1.05rem);
  --small-size: clamp(0.68rem, 0.85vw, 0.82rem);
  --font: -apple-system, "Segoe UI Variable", "Segoe UI", "PingFang SC",
          "HarmonyOS Sans SC", "MiSans", "Microsoft YaHei", sans-serif;
}

*{ box-sizing: border-box; margin: 0; padding: 0; }
body {
  font-family: var(--font); background: var(--cream); color: var(--ink);
  font-variant-numeric: tabular-nums; -webkit-font-smoothing: antialiased;
  line-height: 1.6;
}
.slide { background: var(--cream); }
.slide:nth-child(even) { background: var(--panel); }

.kicker {
  font-size: var(--small-size); letter-spacing: .18em; text-transform: uppercase;
  color: var(--ivy); font-weight: 700; margin-bottom: clamp(.5rem, 1.4vh, 1.1rem);
}
h1 { font-size: var(--title-size); line-height: 1.08; letter-spacing: -.02em; font-weight: 800; }
h2 { font-size: var(--h2-size); line-height: 1.22; letter-spacing: -.015em; font-weight: 750; }
.lead { font-size: var(--body-size); color: var(--ink-2); margin-top: clamp(.6rem, 1.8vh, 1.3rem); line-height: 1.75; }
.note { font-size: var(--small-size); color: var(--ivy-deep); margin-top: clamp(.4rem, 1.2vh, .9rem);
        padding-left: .8rem; border-left: 2px solid var(--ivy-soft); }
.footline { font-size: var(--small-size); color: var(--ink-3); margin-top: clamp(.7rem, 2vh, 1.4rem); }
b { font-weight: 750; }

/* ---------- 封面 ---------- */
.cover .cover-grid {
  display: grid; grid-template-columns: 1.35fr .65fr; gap: clamp(1.5rem, 5vw, 4.5rem);
  align-items: center;
}
.cover h1 { font-size: clamp(2.1rem, 6.4vw, 5.4rem); }
.tagline { font-size: var(--body-size); color: var(--ink-2); margin-top: clamp(.8rem, 2.4vh, 1.8rem); line-height: 1.8; }
.cover-right { display: flex; flex-direction: column; gap: clamp(.6rem, 1.8vh, 1.3rem);
               border-left: 1px solid var(--line); padding-left: clamp(1rem, 2.5vw, 2.2rem); }
.cover-right .stat { display: flex; align-items: baseline; gap: .6rem; }
.cover-right .stat b { font-size: clamp(1.6rem, 3.2vw, 2.6rem); color: var(--ivy-deep); letter-spacing: -.02em; }
.cover-right .stat span { font-size: var(--small-size); color: var(--ink-3); letter-spacing: .08em; }
.cover-foot {
  display: flex; justify-content: space-between; align-items: center; margin-top: auto;
  border-top: 1px solid var(--line); padding-top: clamp(.6rem, 1.6vh, 1rem);
  font-size: var(--small-size); color: var(--ink-3); margin-top: clamp(1rem, 3vh, 2.4rem);
}
.cover-foot .hint { color: var(--ivy); }

/* ---------- 三个大数字 ---------- */
.big-three { display: grid; grid-template-columns: repeat(3, 1fr); gap: clamp(1rem, 3vw, 3rem);
             margin-top: clamp(1rem, 3vh, 2rem); }
.big { border-top: 2px solid var(--ivy); padding-top: clamp(.6rem, 1.6vh, 1.1rem); }
.big b { display: block; font-size: clamp(2.2rem, 6vw, 4.6rem); line-height: 1; color: var(--ivy-deep); letter-spacing: -.03em; }
.big span { display: block; font-size: var(--body-size); font-weight: 700; margin-top: .5rem; }
.big em { display: block; font-style: normal; font-size: var(--small-size); color: var(--ink-3); margin-top: .35rem; line-height: 1.7; }

/* ---------- 图文页 ---------- */
.shot-layout { display: grid; grid-template-columns: .74fr 1.26fr; gap: clamp(1.2rem, 4vw, 3.4rem);
               align-items: center; height: 100%; }
.flip .shot-layout { grid-template-columns: 1.26fr .74fr; }
.flip .shot-text { order: 2; }
.shot figure {
  border-radius: 14px; overflow: hidden; border: 1px solid var(--line);
  box-shadow: 0 18px 40px -22px rgba(35,45,36,.35); background: #fff;
}
.shot img { display: block; width: 100%; height: auto; max-height: 76vh; }

/* ---------- 三态 ---------- */
.state-row { display: grid; grid-template-columns: repeat(3, 1fr); gap: clamp(.8rem, 2.2vw, 1.8rem);
             margin-top: clamp(.8rem, 2.4vh, 1.6rem); }
.state-card { border-top: 2px solid var(--line); padding-top: .7rem; }
.state-label { font-size: var(--small-size); font-weight: 700; color: var(--ivy-deep); letter-spacing: .1em; }
.state-img { margin-top: .6rem; border: 1px solid var(--line); border-radius: 10px; overflow: hidden; height: clamp(6rem, 17vh, 11rem); }
.state-img img { width: 100%; height: 100%; object-fit: cover; object-position: top; opacity: .85; }
.state-blank { margin-top: .6rem; border: 1px dashed var(--line); border-radius: 10px;
               height: clamp(6rem, 17vh, 11rem); display: flex; flex-direction: column;
               align-items: center; justify-content: center; gap: .4rem; background: #fff; }
.state-blank span { font-size: var(--small-size); color: var(--ink-3); }
.state-blank.error { border-color: #E3C0C4; background: #FAE7E9; }
.state-blank.error span { color: #9C2F3C; }
.state-card p { font-size: var(--small-size); color: var(--ink-2); margin-top: .55rem; }

/* ---------- 架构 ---------- */
.arch-flow { display: flex; flex-direction: column; gap: 0; margin-top: clamp(.8rem, 2.4vh, 1.6rem);
             max-width: 62rem; }
.layer { border-left: 3px solid var(--ivy-soft); padding: .5rem 0 .5rem 1rem; display: flex;
         align-items: baseline; gap: 1rem; background: linear-gradient(90deg, rgba(58,125,78,.05), transparent 60%); }
.layer b { font-size: var(--body-size); min-width: 6.5rem; color: var(--ivy-deep); }
.layer span { font-size: var(--small-size); color: var(--ink-2); }
.layer.last { border-left-color: var(--ivy); }
.arrow { height: clamp(.5rem, 1.4vh, .9rem); border-left: 1px dashed var(--line); margin-left: 1.1rem; }

/* ---------- 三条规则 ---------- */
.rule-list { display: grid; grid-template-columns: repeat(3, 1fr); gap: clamp(1rem, 3vw, 2.6rem);
             margin-top: clamp(.8rem, 2.4vh, 1.8rem); }
.rule b { display: block; font-size: var(--small-size); color: var(--ivy); letter-spacing: .16em; }
.rule p { font-size: clamp(1.05rem, 2.3vw, 1.75rem); font-weight: 750; margin: .5rem 0 .45rem; line-height: 1.35; }
.rule em { font-style: normal; font-size: var(--small-size); color: var(--ink-3); line-height: 1.75; display: block; }

/* ---------- 证据 ---------- */
.ev-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: clamp(1rem, 2.6vw, 2.2rem);
           margin-top: clamp(.9rem, 2.6vh, 1.8rem); }
.ev { border-top: 2px solid var(--warn); padding-top: .7rem; }
.ev b { display: block; font-size: clamp(1.05rem, 2vw, 1.5rem); color: var(--warn); margin-bottom: .5rem; }
.ev span { font-size: var(--small-size); color: var(--ink-2); line-height: 1.8; display: block; }

/* ---------- 收尾 ---------- */
.closing h2 { font-size: clamp(1.6rem, 4.2vw, 3.2rem); }
.closing .lead { margin-top: clamp(1rem, 2.6vh, 1.8rem); }
.closing-meta { display: flex; flex-wrap: wrap; gap: clamp(.6rem, 2vw, 1.6rem); margin-top: clamp(1.2rem, 3.4vh, 2.4rem);
                padding-top: clamp(.7rem, 1.8vh, 1.1rem); border-top: 1px solid var(--line);
                font-size: var(--small-size); color: var(--ink-3); }

/* ---------- 进度与页码 ---------- */
#bar { position: fixed; left: 0; top: 0; height: 3px; background: var(--ivy); width: 0;
       transition: width .25s ease; z-index: 20; }
#idx { position: fixed; right: clamp(.8rem, 2vw, 1.6rem); bottom: clamp(.6rem, 1.6vh, 1rem);
       font-size: var(--small-size); color: var(--ink-3); z-index: 20; letter-spacing: .08em; }

/* ---------- 入场动画 ---------- */
.slide-content > * { opacity: 0; transform: translateY(10px); }
.slide.in .slide-content > * { opacity: 1; transform: none;
       transition: opacity .35s ease, transform .35s cubic-bezier(.22,.61,.36,1); }
.slide.in .slide-content > *:nth-child(2) { transition-delay: .06s; }
.slide.in .slide-content > *:nth-child(3) { transition-delay: .12s; }
.slide.in .slide-content > *:nth-child(4) { transition-delay: .18s; }

@media (prefers-reduced-motion: reduce) {
  html { scroll-behavior: auto; }
  .slide-content > * { opacity: 1 !important; transform: none !important; transition: none !important; }
  #bar { transition: none; }
}

/* ---------- 窄屏适配（保持一屏一页，不出现内滚动） ---------- */
/* ---------- 矮屏（横屏手机 667x375 这类） ---------- */
@media (max-height: 430px) {
  :root { --slide-padding: .7rem 1.2rem; --title-size: clamp(1.3rem, 4.4vw, 2.2rem);
          --h2-size: clamp(.9rem, 2.5vw, 1.25rem); --body-size: .74rem; --small-size: .62rem; }
  .kicker { margin-bottom: .25rem; letter-spacing: .12em; }
  .lead { margin-top: .3rem; line-height: 1.5; }
  .note { margin-top: .25rem; padding-left: .5rem; }
  .footline { margin-top: .35rem; }
  .big-three { margin-top: .35rem; gap: .6rem; }
  .big { padding-top: .35rem; }
  .big b { font-size: clamp(1.3rem, 3.8vw, 2rem); }
  .big span { margin-top: .2rem; }
  .big em { display: none; }              /* 矮屏优先保数字与标签 */
  .state-row { margin-top: .35rem; gap: .5rem; }
  .state-img, .state-blank { height: 4rem; margin-top: .3rem; }
  .state-card p { margin-top: .25rem; }
  .rule-list, .ev-grid { margin-top: .35rem; gap: .6rem; }
  .rule p { font-size: clamp(.85rem, 2.4vw, 1.15rem); margin: .25rem 0; }
  .ev b { font-size: .9rem; margin-bottom: .25rem; }
  .shot img { max-height: 52vh; }
  .arch-flow { margin-top: .35rem; }
  .layer { padding: .28rem 0 .28rem .7rem; }
  .arrow { height: .45rem; }
  .cover-foot { margin-top: .5rem; padding-top: .35rem; }
  .closing .lead { margin-top: .5rem; }
  .closing-meta { margin-top: .6rem; padding-top: .4rem; gap: .5rem; }
}

/* 只在「窄且高」时改成竖排；矮屏（横屏手机）保持横排，否则三张卡堆起来必然溢出 */
@media (max-width: 900px) and (min-height: 431px) {
  .cover .cover-grid, .shot-layout, .flip .shot-layout { grid-template-columns: 1fr; gap: .8rem; }
  .cover-right { flex-direction: row; border-left: 0; border-top: 1px solid var(--line);
                 padding-left: 0; padding-top: .7rem; gap: 1.4rem; }
  .big-three, .state-row, .rule-list, .ev-grid { grid-template-columns: 1fr; gap: .7rem; }
  .shot img { max-height: 42vh; }
  .state-img, .state-blank { height: 6rem; }
  .flip .shot-text { order: 0; }
  .layer b { min-width: 5rem; }
}
</style>
</head>
<body>
<div id="bar"></div>
<main>
__SLIDES__
</main>
<div id="idx"></div>
<script>
(function () {
  var slides = Array.prototype.slice.call(document.querySelectorAll('.slide'));
  var bar = document.getElementById('bar');
  var idx = document.getElementById('idx');
  var current = 0;
  var navLock = false;   // 程序化翻页期间锁住 scroll 监听，避免"平滑滚动途中被改写当前页"导致跳页

  function paint() {
    bar.style.width = (current + 1) / slides.length * 100 + '%';
    idx.textContent = (current + 1) + ' / ' + slides.length;
  }

  function go(n) {
    var target = Math.max(0, Math.min(slides.length - 1, n));
    if (target === current) { paint(); return; }
    current = target;
    navLock = true;
    // 瞬时跳转（临时关闭 CSS 平滑），保证位置精确等于 target 页起点
    var root = document.documentElement;
    var prev = root.style.scrollBehavior;
    root.style.scrollBehavior = 'auto';
    window.scrollTo(0, current * window.innerHeight);
    requestAnimationFrame(function () {
      window.scrollTo(0, current * window.innerHeight);
      root.style.scrollBehavior = prev || '';
      setTimeout(function () { navLock = false; }, 90);
    });
    paint();
  }

  // 入场动画：进入视口才播，离开时复位（返回上一页也会重播）
  var io = new IntersectionObserver(function (entries) {
    entries.forEach(function (e) {
      if (e.isIntersecting) { e.target.classList.add('in'); }
      else { e.target.classList.remove('in'); }
    });
  }, { threshold: 0.55 });
  slides.forEach(function (s) { io.observe(s); });

  // 键盘
  document.addEventListener('keydown', function (e) {
    if (['ArrowRight', 'ArrowDown', 'PageDown', ' ', 'Enter'].indexOf(e.key) >= 0) { e.preventDefault(); go(current + 1); }
    if (['ArrowLeft', 'ArrowUp', 'PageUp', 'Backspace'].indexOf(e.key) >= 0) { e.preventDefault(); go(current - 1); }
    if (e.key === 'Home') { e.preventDefault(); go(0); }
    if (e.key === 'End') { e.preventDefault(); go(slides.length - 1); }
  });

  // 滚轮（节流，避免一下翻好几页）
  var lock = false;
  window.addEventListener('wheel', function (e) {
    if (lock) return;
    if (Math.abs(e.deltaY) < 12) return;
    lock = true;
    go(current + (e.deltaY > 0 ? 1 : -1));
    setTimeout(function () { lock = false; }, 620);
  }, { passive: true });

  // 触摸
  var y0 = null;
  window.addEventListener('touchstart', function (e) { y0 = e.touches[0].clientY; }, { passive: true });
  window.addEventListener('touchend', function (e) {
    if (y0 === null) return;
    var dy = e.changedTouches[0].clientY - y0;
    if (Math.abs(dy) > 48) { go(current + (dy < 0 ? 1 : -1)); }
    y0 = null;
  }, { passive: true });

  // 用滚动位置校准当前页（比如拖滚动条）
  window.addEventListener('scroll', function () {
    if (navLock) return;               // 翻页中，忽略滚动带来的位置抖动
    var i = Math.round(window.scrollY / window.innerHeight);
    i = Math.max(0, Math.min(slides.length - 1, i));
    if (i !== current) { current = i; paint(); }
  }, { passive: true });

  paint();
  slides[0].classList.add('in');
})();
</script>
</body>
</html>
"""

html = HTML.replace("__SLIDES__", "\n".join(SLIDES))
with open(OUT, "w", encoding="utf-8") as fh:
    fh.write(html)

print(f"\n已生成：{OUT}")
print(f"  幻灯片 {len(SLIDES)} 页 · 文件 {os.path.getsize(OUT) / 1024 / 1024:.2f} MB")
