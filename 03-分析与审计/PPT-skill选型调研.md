# PPT / 幻灯片 Skill 深度调研（2026-11-16）

> 目的：为「给成绩管理系统做一份能直接放映、不用再开项目讲解的演示」选一个 **开源、许可证干净** 的 skill。
>
> 上一版我的调研太浅（两三个关键词、只看了 3 个候选，还把 `frontend-slides` 说成"本地 skill，origin ECC"）。
> 这一版重做：先找**公开横评**当底图，再逐个核许可证与活跃度。

---

## 一 调研怎么做的

| 步骤 | 做法 |
|---|---|
| ① 找横向对比 | 找到 **`brycewang-stanford/many-ppt-skills`（★78）**：收录 **227 个** AI 幻灯片 skill（39 个人工读过、合计 30.4 万 star），自带**决策树 + Tier 分层 + 许可证列**，数据由 `data/skills.json` 自动生成 |
| ② 自己补充检索 | GitHub `search/repositories`，多组关键词：`claude skill presentation deck slides pptx` / `pptx mcp server powerpoint` / `academic defense presentation skill thesis slides` |
| ③ 逐个核许可证 | 直接抓各仓库 `LICENSE` 原文（jsDelivr 直出），**不采信 README 里的口头说法** |
| ④ 核对"我用的那个" | 本地 `~/.agents/skills/frontend-slides/` 的 frontmatter 写 `origin: ECC`，但横评说它属于 `zarazhangrui` → 我去比对了两个仓库的 SKILL.md 与 LICENSE |

> 限制：GitHub API 有匿名限流（本轮多次 403），部分数据只能靠 jsDelivr 或搜索摘要；
> 下表凡标「未核」的，就是我没拿到原文，不是"我猜它开源"。

---

## 二 唯一真正重要的决策（与审美无关）

横评把整件事压缩成一个问题：

> **有人需要用 PowerPoint 打开你的交付物、并编辑它吗？**

| | **HTML 路线** | **原生 PPTX 路线** |
|---|---|---|
| 产出 | 单个 `.html`，浏览器放映 | 真正的 `.pptx` |
| 设计天花板 | ★★★★★（Chrome 能渲染的都行） | ★★★☆☆（受 OOXML 限制） |
| 动效 | ★★★★★（CSS / WebGL） | ★★☆☆☆（原生转场） |
| 交接 | 对方**不能**用 Office 编辑 | 对方正常编辑 |
| 版本控制 | ★★★★★ 纯文本 diff | ★☆☆☆☆ 二进制 |
| 套企业模板 | ✗ | ✓ |

**我们项目的答案：走 HTML。** 理由是用户的三条需求——「PPT 和项目绑在一起」「不需要再打开项目讲解」「能直接放」——
本质是"**自包含 + 现场放映**"，而 PPTX 恰恰在这两点上更弱（图片化、动效弱、要开 Office）。
**除非老师明确要收 `.pptx` 文件**，否则 HTML 是更优解。

---

## 三 Tier S（5k+ star）与许可证——**这是我上一版缺的东西**

| 项目 | ⭐ | 路线 | License（我核到的原文） |
|---|---:|---|---|
| **PPT Master** `hugohe3/ppt-master` | **51,948** | PPTX | **MIT**，© 2025-2026 Hugo He ✓ |
| **Slidev** `slidevjs/slidev` | 48,413 | 框架 | MIT（横评标注，未核原文） |
| **Frontend Slides** `zarazhangrui/frontend-slides` | **28,720** | HTML | **MIT**，© 2025 Zara Zhang ✓ |
| **Guizang PPT Skill** `op7418/guizang-ppt-skill` | 25,613 | HTML | ⚠️ **AGPL-3.0** |
| **Huashu Design** `alchaincyf/huashu-design` | 23,872 | 双路线 | MIT（横评标注） |
| Quarkdown `iamgio/quarkdown` | 16,069 | 框架 | GPL-3.0 |
| **Banana Slides** `Anionex/banana-slides` | 15,547 | PPTX | ⚠️ **AGPL-3.0** |
| **Visual Explainer** `nicobailon/visual-explainer` | 9,647 | HTML | MIT |
| HTML Anything `nexu-io/html-anything` | 8,650 | 套件 | Apache-2.0 |
| HTML PPT Studio `lewislulu/html-ppt-skill` | 8,220 | HTML | MIT |
| **Dashi PPT Skill** `chuspeeism/dashi-ppt-skill` | 7,500 | 双路线 | ⚠️ **AGPL-3.0** |
| open-slide `1weiho/open-slide` | 7,387 | 框架 | MIT |
| Codex PPT Skill `ningzimu/codex-ppt-skill` | 5,578 | 图片 | MIT |
| Anthropic PPTX（官方）`anthropics/skills` | 173,891* | PPTX | 见仓库（未核） |

> `*` = 该 star 数是整个 monorepo 的，不是单个 skill 的。

### ⚠️ 许可证红线（课程项目必看）

**`guizang-ppt-skill`、`banana-slides`、`dashi-ppt-skill` 都是 AGPL-3.0。**
AGPL 是**传染性**许可证：你把产出物或派生物公开分发/部署，理论上要把源码也按 AGPL 开放。
**课程作业/毕设别用这三个**，换成 MIT 的等价物（Frontend Slides / Huashu Design / HTML PPT Studio）。

---

## 四 我实际用的那个，到底是什么

**这是我上一版说错的地方，必须更正：**

| 项 | 我上次说的 | 实际情况（已核） |
|---|---|---|
| 我用的是哪个 | 「本地 `frontend-slides`，`origin: ECC`」 | 真正的正源是 **`zarazhangrui/frontend-slides`（★28,720，MIT © 2025 Zara Zhang）** |
| ECC 是什么 | 我把它当成来源 | ECC（`affaan-m/ECC`，MIT © 2026 Affaan Mustafa）**只是二手分发**——它仓库里确实有一份 `skills/frontend-slides/SKILL.md`，与本地一致 |
| 许可证 | 没查 | **MIT**（正源已核到 LICENSE 原文） |

结论：**是开源、MIT、可商用可改造、可署名分发**。但**归属应该给 Zara Zhang，不是 ECC**。
横评也把 Frontend Slides 列为「**如果只装一个就装它**」——所以这个选择本身是对的，只是我上次把出处说糊了。

---

## 五 如果确实要一份 `.pptx`：三条路

| 方案 | 做法 | 许可证 | 评价 |
|---|---|---|---|
| **A. 现有 HTML → 可编辑 PPTX** `Hasasasa/html-to-editable-pptx`（★100） | 把它装成 skill，直接说「把 deck.html 转 pptx」；文字保留**原生文本框**（不是整页截图），渐变/阴影作为底图层，文字仍是矢量 | **未核**（LICENSE 抓取连续失败：超时 / 404 / 限流） | **最贴我们现状**：不重做，直接把已做好的 15 页转过去。需 Python 3.10+ / Playwright |
| **B. 换 PPTX 路线从头做** `hugohe3/ppt-master`（★51,948） | 文档/主题 → 原生可编辑 PPTX | **MIT** ✓ | 生态最大、最稳；但等于重做一份，动效会弱 |
| **C. 官方基线** `anthropics/skills` 的 `pptx` | 创建/读取/编辑/合并 pptx | 未核 | 更偏"程序化改已有 deck"，不适合从零设计 |

---

## 六 额外发现：答辩专用

**`Faust-Donf/beamer-academic`（★337）** —— 「一键从论文生成高质量学术答辩 PPT」，
标注支持 Claude Code / Codex Skill。**许可证未核**（本轮没取到）。
如果老师按"答辩"口径要求（而不只是"演示"），这个方向值得单独看一眼。

---

## 七 结论与建议

1. **路线选 HTML，不选 PPTX**——符合"自包含 + 现场放映 + 不用再开项目"的真实需求。
2. **skill 选 Frontend Slides（★28,720，MIT，Zara Zhang）**——横评的第一推荐，也是我已经在用的那份；
   我只需补一行归属说明，把 credit 从 ECC 改成 Zara Zhang。
3. **别碰 AGPL 那三个**（guizang / banana / dashi），课程提交有风险。
4. **若老师要收 `.pptx`**：优先试 **`html-to-editable-pptx`**（现有 deck 直接转，文字可编辑），
   退路是 **`ppt-master`（★51.9k MIT）** 重做一份。
5. **我的教训**：上一版把"本地文件"当成"开源出处"就下了结论，没核 LICENSE、也没发现正源。
   这次核到原文才敢说"MIT"。

---

## 附：本次核实清单

| 结论 | 怎么核的 |
|---|---|
| 227 个 skill 的横评与决策树 | `cdn.jsdelivr.net/gh/brycewang-stanford/many-ppt-skills@main/README.md` |
| Frontend Slides 正源为 MIT © 2025 Zara Zhang | `.../gh/zarazhangrui/frontend-slides@main/LICENSE` |
| PPT Master 为 MIT © 2025-2026 Hugo He | `.../gh/hugohe3/ppt-master@main/LICENSE` |
| ECC 为 MIT © 2026 Affaan Mustafa（二手分发） | `.../gh/affaan-m/ECC@main/LICENSE`；其 `skills/frontend-slides/SKILL.md` 与本地一致 |
| ppt-agent-skill 为 MIT © 2025 sunbigfly | `.../gh/Akxan/ppt-agent-skill@main/LICENSE` |
| decklet 为 MIT © 2026 Grunion | `.../gh/grunion-ai/decklet@main/LICENSE` |
| html-to-editable-pptx 许可证 | **未核**（超时 / 404 / 403 三次失败） |
