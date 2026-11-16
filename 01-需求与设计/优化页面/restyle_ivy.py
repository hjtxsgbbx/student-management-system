# -*- coding: utf-8 -*-
"""把 index.html 从蓝色顶部导航风格换成参考的「青藤教务 · 晨山」风格（保留全部功能逻辑）。"""
import io, re

P = "index.html"
s = io.open(P, encoding="utf-8").read()

# ---------- 1) 读出新 CSS（与本脚本同目录的 ivy.css） ----------
NEW_CSS = io.open("ivy.css", encoding="utf-8").read()
assert "</style>" in s and "<style>" in s
s = re.sub(r"<style>[\s\S]*?</style>", "<style>" + NEW_CSS + "</style>", s, count=1)

# ---------- 2) 晨山母题 SVG defs：插到 <body> 之后（#app 之外，重渲染不丢） ----------
DEFS = '''<body>
<svg style="position:absolute;width:0;height:0;overflow:hidden" aria-hidden="true" focusable="false"><defs>
  <linearGradient id="lgSky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FEF6E7"/><stop offset=".52" stop-color="#FBEBD2"/><stop offset="1" stop-color="#F6DEC0"/></linearGradient>
  <radialGradient id="rgSun"><stop offset="0" stop-color="#FFDCA6" stop-opacity=".95"/><stop offset=".45" stop-color="#F7C284" stop-opacity=".5"/><stop offset="1" stop-color="#F7C284" stop-opacity="0"/></radialGradient>
  <linearGradient id="lgFar" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#DAE2C4"/><stop offset="1" stop-color="#CCD9B5"/></linearGradient>
  <linearGradient id="lgMid" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#B7CC9E"/><stop offset="1" stop-color="#A5BF8A"/></linearGradient>
  <linearGradient id="lgNear" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#85A979"/><stop offset="1" stop-color="#6F9868"/></linearGradient>
  <linearGradient id="lgMistA" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FDF6E9" stop-opacity="0"/><stop offset=".55" stop-color="#FDF6E9" stop-opacity=".72"/><stop offset="1" stop-color="#FDF6E9" stop-opacity="0"/></linearGradient>
  <linearGradient id="lgMistB" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FDF6E9" stop-opacity="0"/><stop offset=".55" stop-color="#FDF6E9" stop-opacity=".5"/><stop offset="1" stop-color="#FDF6E9" stop-opacity="0"/></linearGradient>
  <symbol id="sym-ridge-xl" viewBox="0 0 1200 300" preserveAspectRatio="xMidYMax slice">
    <rect width="1200" height="300" fill="url(#lgSky)"/>
    <circle cx="872" cy="94" r="92" fill="url(#rgSun)"/><circle cx="872" cy="94" r="30" fill="#F8CB8F"/>
    <path d="M736 76q7-8 14 0M756 62q7-8 14 0M776 82q6-7 12 0" fill="none" stroke="#7E8A6C" stroke-width="2.4" stroke-linecap="round" opacity=".7"/>
    <path d="M0 186C70 158 128 136 208 142 276 147 318 122 396 118 458 115 506 136 574 146 646 156 692 136 756 128 826 120 884 142 952 152 1022 162 1096 150 1200 164L1200 300 0 300Z" fill="url(#lgFar)" opacity=".92"/>
    <rect y="148" width="1200" height="74" fill="url(#lgMistA)"/>
    <path d="M0 226C84 206 148 190 224 195 302 200 352 178 432 181 516 184 560 206 638 210 716 214 780 193 852 191 932 189 994 208 1062 212 1124 216 1172 210 1200 207L1200 300 0 300Z" fill="url(#lgMid)"/>
    <rect y="202" width="1200" height="58" fill="url(#lgMistB)"/>
    <path d="M0 266C96 250 168 238 256 244 344 250 414 234 516 238 616 242 696 256 796 254 896 252 978 240 1078 245 1136 248 1180 252 1200 253L1200 300 0 300Z" fill="url(#lgNear)"/>
    <g fill="#628C5C"><circle cx="176" cy="241" r="11"/><rect x="174.5" y="249" width="3" height="13" rx="1.5"/><circle cx="197" cy="248" r="7.5"/><rect x="195.9" y="253.5" width="2.4" height="10" rx="1.2"/><circle cx="988" cy="242" r="10"/><rect x="986.6" y="249.5" width="2.8" height="12" rx="1.4"/><circle cx="1008" cy="249" r="7"/><rect x="1006.8" y="254" width="2.4" height="9.5" rx="1.2"/></g>
  </symbol>
  <symbol id="sym-ridge-m" viewBox="0 0 600 120" preserveAspectRatio="xMidYMax slice">
    <circle cx="494" cy="32" r="38" fill="url(#rgSun)"/><circle cx="494" cy="32" r="13" fill="#F8CB8F"/>
    <path d="M96 30q5-6 10 0M113 21q5-6 10 0" fill="none" stroke="#7E8A6C" stroke-width="2" stroke-linecap="round" opacity=".65"/>
    <path d="M0 74C60 56 108 44 168 49 226 54 262 38 320 37 372 36 408 52 456 58 508 64 552 54 600 60L600 120 0 120Z" fill="url(#lgFar)" opacity=".85"/>
    <rect y="52" width="600" height="40" fill="url(#lgMistA)"/>
    <path d="M0 92C48 82 88 72 140 76 196 80 224 66 276 68 330 70 356 84 408 86 458 88 500 78 548 80 572 81 590 82 600 83L600 120 0 120Z" fill="url(#lgMid)"/>
    <path d="M0 108C40 100 76 94 120 97 168 100 196 92 244 94 296 96 324 104 376 103 428 102 468 95 516 98 560 100 584 102 600 103L600 120 0 120Z" fill="url(#lgNear)"/>
  </symbol>
  <symbol id="sym-ridge-s" viewBox="0 0 24 24"><circle cx="16.4" cy="7.6" r="2.7"/><path d="M2.4 18.6 8.2 10l3.5 5 2.2-3 6 6.6"/></symbol>
</defs></svg>'''
s = s.replace("<body>", DEFS, 1)
s = s.replace("<title>成绩管理系统 · 优化版原型（教师 / 学生）</title>",
              "<title>青藤教务 · 成绩管理（教师 / 学生）</title>")

# ---------- 3) 识别色 → 植物园六色 ----------
s = s.replace(
  'const BADGE={blue:["#5B8ACF","#E9F1FB"],teal:["#4FA8A0","#E3F3F2"],orange:["#D98F4A","#FAEFE2"],pink:["#D77FA8","#FBE9F1"],purple:["#8B7FC7","#EEECF8"],gold:["#C9A227","#F8F1DC"]};',
  'const BADGE={blue:["#4E9463","#E7F2E7"],teal:["#0F7A6B","#E0F2EE"],orange:["#E0934D","#FBEFE0"],pink:["#A9643C","#F6ECE4"],purple:["#35699B","#E4EEF7"],gold:["#7E8C46","#F1F2E0"]};')

# ---------- 4) 外壳：顶部导航 → 侧边导航 + 顶栏 ----------
old_nav = re.search(r"function nav\(\)\{[\s\S]*?A\.renderDemo\(\);\n\}", s).group(0)
new_nav = '''function nav(){
  if(!S.role){location.hash="#/login";return}
  const r=renderPage();
  const meta={dashboard:["总览","今日校园 · 数据一览"],
    courses:["我的课程","只列本人创建的课程（BR02）"],
    classes:["班级与学生目录","共享目录 · 全体教师共同维护"],
    workspace:[(wsCourse()||{}).name||"课程工作台",(wsCourse()||{}).code||"成员与成绩登记"],
    grades:["我的课程与成绩","通过线 60.0 · 未公布不可反推"]};
  const m=meta[S.page]||meta.dashboard;
  const missN=S.role==="teacher"?DB.courses.reduce((a,c)=>a+courseStats(c).missing,0):0;
  $("#app").innerHTML=`
  <div class="shell">
    <aside class="sidebar">
      <div class="brand"><div class="brand__mark"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><use href="#sym-ridge-s"/></svg></div>
        <div class="brand__text"><div class="brand__name">青藤教务</div><div class="brand__sub">IVY CAMPUS</div></div></div>
      <nav class="nav-group"><div class="nav-group__label">${S.role==="teacher"?"教学工作台":"学习空间"}</div>
        ${NAV[S.role].map(([k,t,ic])=>`<button class="nav-item ${S.page===k?"on":""}" onclick="A.go('${k}')">${I(ic)}<span>${t}</span>${k==="courses"&&missN?`<em class="nav-item__badge num">${missN}</em>`:""}</button>`).join("")}
      </nav>
      <nav class="nav-group"><div class="nav-group__label">辅助</div>
        <button class="nav-item" onclick="A.toastDemo()">${I("bell")}<span>通知</span><em class="nav-item__badge num">2</em></button>
        <button class="nav-item" onclick="A.switchRole()">${I("swap")}<span>切换角色（演示）</span></button>
        <button class="nav-item" onclick="A.logout()">${I("out")}<span>退出登录</span></button>
      </nav>
      <div class="sidebar__foot">
        <div class="tip-card"><svg class="scene-ridge" aria-hidden="true"><use href="#sym-ridge-m"/></svg>
          <div class="tip-card__title">本学期进度</div>
          <div class="tip-card__text">已完成 68%，还有 6 周进入期末复习周。</div>
          <div class="tip-card__bar"><span style="width:68%"></span></div></div>
      </div>
    </aside>
    <div class="main">
      <header class="topbar">
        <div class="page-title">${m[0]}<small>${m[1]}</small></div>
        <div class="search">${I("search")}<input id="gq" placeholder="搜索学生、学号、课程…" autocomplete="off" oninput="A.search(this.value)" onblur="setTimeout(()=>{const p=document.getElementById('search-pop');if(p)p.style.display='none'},180)"><kbd>Ctrl K</kbd>
          <div id="search-pop"></div></div>
        <button class="icon-btn" onclick="A.toastDemo()" aria-label="通知，有未读">${I("bell")}<i class="icon-btn__dot"></i></button>
        <button class="avatar" onclick="A.userMenu()" aria-label="账户菜单：${S.user.name}">${S.user.name[0]}</button>
        <div id="user-menu"></div>
      </header>
      <main class="views"><div class="view">${r}</div></main>
    </div>
  </div>`;
  A.renderDemo();
}'''
s = s.replace(old_nav, new_nav)

# ---------- 5) 登录页：晨山插画 + 植物园语言 ----------
old_login = re.search(r"function viewLogin\(\)\{[\s\S]*?`\;\n\}", s).group(0)
new_login = '''function viewLogin(){
  return `<div id="login">
  <div class="lg-left">
    <svg class="lg-art" aria-hidden="true"><use href="#sym-ridge-xl"/></svg>
    <div class="lg-brand"><div class="brand__mark"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><use href="#sym-ridge-s"/></svg></div>
      <div><b>青藤教务</b><span>IVY CAMPUS · 成绩管理</span></div></div>
    <div class="lg-head">
      <h1>像一片安静的后花园，<br><span style="color:var(--pri)">而不是一间嘈杂的机房。</span></h1>
      <p>面向教师与学生的成绩工作台：教师维护课程与成绩，学生只看得到自己的结果。暖象牙底、叶片绿与晨山母题，让长时间录入不再紧绷。</p>
    </div>
    <div class="lg-feats">
      ${[["班","blue","共享班级目录","全体教师共同维护，谁建谁都看得到"],["录","teal","整班成绩单","按「加入时班级」分组，一张一张确认"],["分","gold","口径分得清","未录入 ≠ 0 分 ≠ 不及格，三处都分开"],["视","pink","视角隔离","未公布的课程，学生侧不显示分数也不可反推"]]
        .map(f=>`<div class="lg-feat"><span class="badge" style="background:${BADGE[f[1]][1]};color:${BADGE[f[1]][0]}">${f[0]}</span><div><b>${f[2]}</b><span>${f[3]}</span></div></div>`).join("")}
    </div>
    <div class="lg-copy">© 教学演示环境 · 数据均为虚构</div>
  </div>
  <div class="lg-right">
    <div class="lg-card">
      <h1>登录</h1><div class="sub">请使用教师或学生账号登录，身份由服务器判定</div>
      <div class="lg-field"><label>登录名</label><input class="input" id="lg-name" placeholder="如 teacher01 / s2026010101" oninput="A.lgClear()"></div>
      <div class="lg-field"><label>口令</label><input class="input" id="lg-pass" type="password" placeholder="••••••" oninput="A.lgClear()"></div>
      <div id="lg-err"></div>
      <button class="btn btn-pri" id="lg-btn" style="width:100%;height:46px;justify-content:center;font-size:15px" onclick="A.login()">登 录</button>
      <div class="lg-quick">
        <button onclick="A.fill('teacher01')">一键填入 · 教师</button>
        <button onclick="A.fill('s2026010101')">一键填入 · 学生</button>
      </div>
      <div class="lg-foot">登录名与口令均必填；口令在任何状态都不明文回显。<br>固定教学初始口令 <b class="mono">123456</b> 只用于演示数据。</div>
    </div>
  </div></div>`;
}'''
s = s.replace(old_login, new_login)

# ---------- 6) 看板横幅：蓝渐变 → 晨山 hero-scene ----------
old_hello = re.search(r'  <div class="hello">[\s\S]*?</div>\n  <div class="kpis">', s).group(0)
new_hello = '''  <div class="hello">
    <svg class="hello-art" aria-hidden="true"><use href="#sym-ridge-xl"/></svg>
    <div class="hello-body">
      <div><span class="hello-eyebrow">2026-09-27 星期日 · 教学第 4 周</span>
        <h1>下午好，${S.user.name}老师</h1>
        <p>今天有 ${todos.length} 件事等你处理。山色正好，从 ${DB.courses[0].name} 的成绩录入开始。</p></div>
      <div class="acts"><button class="btn btn-pri btn-sm" onclick="A.newCourse()">${I("plus")}新建课程</button>
      <button class="btn btn-ghost btn-sm" onclick="A.go('classes')">${I("users")}打开班级目录</button></div>
    </div>
  </div>
  <div class="kpis">'''
s = s.replace(old_hello, new_hello)

# ---------- 7) 残留的蓝色内联样式清理 ----------
s = s.replace('style="background:rgba(255,255,255,.18);color:#fff"', 'class="btn btn-ghost btn-sm" style="background:var(--surface)"')
s = s.replace('#8FB2DE', '#B7BCA6')

io.open(P, "w", encoding="utf-8").write(s)
print("restyled ok, len:", len(s))
