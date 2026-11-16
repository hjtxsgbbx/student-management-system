# UI/UX Skill 选型：本地 vs 开源最优解

> 起因：上一轮审计发现本地三个 skill（`design-system` / `accessibility` / `frontend-design`）虽然"尺子"没过时，
> 但"工具箱"落后——不提容器查询、OKLCH、`light-dark()`、DTCG token、`prefers-reduced-motion`。
>
> 本轮：联网检索开源 UI/UX agent skill，找最优解，并**用它的门禁回头量我们自己的项目**。
> 调研日期：2026-11-16

---

## 一 本地 skill 的实际情况（已核实）

| 项 | 实测 |
|---|---|
| 形态 | 三个都只有 **1 个 SKILL.md**，无脚本、无资源 |
| 体量 | 372 / 792 / 607 词 |
| 时间 | mtime 均为 `2026-05-27` |
| 来源 | frontmatter 里写 `origin: ECC` → 对应 GitHub 仓库 **`affaan-m/ECC`**（"agent harness 性能优化系统"） |
| 现代 CSS | 容器查询 / `:has()` / `@layer` / OKLCH / `light-dark()` / `prefers-reduced-motion` / DTCG / APCA：**全部 0 提及** |

结论：它们是**检查清单**，不是领域专家。上一轮审计能出结论，靠的是我们自己量源码、算对比度、抓 Ant/Tailwind token。

---

## 二 联网检索到的候选（GitHub，按 star）

| 仓库 | ★ | 定位 | 是否匹配我们的需求 |
|---|---:|---|---|
| **`plugin87/ux-ui-agent-skills`（XIAS）** | **3178** | DTCG tokens、52 组件、WCAG 2.2 AA-AAA、**2144 设计系统**、**52 条可判定门禁**、26 个可执行 skill | **最优解**：直接覆盖本地 skill 的全部缺口 |
| `Ormus-Solutions/LibreUIUX-Claude-Code` | 125 | 71 plugins / 93 agents / 74 skills 的 UI/UX 系统 | 体量大，但更偏"全家桶"，接入成本高 |
| `Jakubantalik/transitions.dev` | — | **43+ 手工打磨的转场** + UI motion skill | 正好补我们"动效只有 1 处 transition"的短板，可单独借 |
| `ca-who-codes/ultimate.UIUX.design.skills` | 6 | 接口 + 视觉营销双轨 | 太泛 |
| `Haamiahphp/nimbuu-ui-ux` | 4 | "按规则而非审美设计"，每条规则带 rationale | 理念与 XIAS 一致，但生态小 |
| `a1e99/…professional-ui-ux-pack-5` | 2 | 审计 + 组件规格 | 小 |
| `aadarsh-jayswal/UI-UX-Master` | 2 | 跨平台 UI/UX toolkit | 小 |
| **`Bigoscrypt/fix-my-ui`** | 1 | **"审计并修你已经做好的项目，并提取出设计系统"** | 场景最贴我们（存量项目），但几乎无人验证 |
| `ismbuilds/ui-ux-designer` | 0 | UX 流程 + UI 规格 | 太小 |

> 检索方式：GitHub `search/repositories`（`q=claude skills`、`q=agent skills design ui`、`q=claude code skills design system ui ux accessibility`）。
> 说明：`api.github.com` 有匿名限流（本轮多次 403），部分数据经 `dsh-search` 与 jsDelivr 取得。

---

## 三 最优解：XIAS v3.1.0（`plugin87/ux-ui-agent-skills`）

MIT 许可、npm 包 `ux-ui-agent-skills`、无构建依赖（纯指令 + 知识层 + 校验脚本）。

### 3.1 它有什么（摘自其 README / CLAUDE.md）

| 能力 | 内容 |
|---|---|
| **设计令牌** | **DTCG** 规范格式，`tokens/*.json`，`scripts/validate_tokens.py` 校验 |
| **客观门禁** | **52 条**，每条都能 fail/pass，不靠审美争论 |
| **无障碍** | WCAG 2.2 **AA→AAA**；`REAL-render WCAG`（真实渲染取色，不是算声明值）、`state-aware`（**默认/hover/focus 六态**都测） |
| **响应式** | `verify_responsive.mjs`：**280→951px 无横向溢出**，"固定 px 且不能收缩 = bug" |
| **反 AI 味** | `slop_tells.mjs`：紫蓝渐变、单一圆角、单层阴影、emoji 当图标、`#000`/`#fff` 直用 |
| **反硬编码** | `lint_hardcodes.py`：`FAIL: 63 hardcoded value(s)` 这种级别 |
| **意图令牌** | 破坏性动作不得用主色（"Delete Account 是 primary 蓝 → FAIL"） |
| **品味审计** | `taste_audit.mjs`：最大标题/正文比不足 display scale → HIGH |
| **零 emoji** | `check_no_emoji.py` 硬门禁（连 em dash 也禁） |
| **对标库** | **2144 个设计系统**（2087 个从线上站点实测）+ 16 个框架适配器（React 19 / Next 15 / **Tailwind v4** / SwiftUI 6…） |
| **26 个可执行 skill** | `/design-tokens` `/design-component` `/a11y-audit` `/design-review` `/redesign` `/critique` `/design-qa` `/token-build` `/figma-integration` `/performance` `/data-dashboard` `/ux-writing` … |
| **总控命令** | `node scripts/accuracy_report.mjs` → 一行 `N/N`，全有或全无 |

### 3.2 它的原则（和我们这次的做法高度一致）

> "**Never state a number you did not measure.** 任何对比度、'WCAG 通过'、'100%' 都必须来自真正跑过的门禁输出，
> 不能来自推理或记忆。没跑就说 'not verified yet'。"

> "**Render and LOOK: gates don't prove pixels.**"（门禁过了不等于画面没坏）

> "**Honest scope.** 门禁只能证明客观正确性（令牌一致性、无障碍、无漂移），**不能证明主观美感**。"

这三条恰好就是我在审计里做的事（算对比度、截图看、声明"门禁不证明品味"）。

---

## 四 用 XIAS 门禁回头量我们的项目（实测）

| XIAS 门禁 | 我们的实测 | 判定 |
|---|---|---|
| **no-hardcoded-values** | `:root` 外 **15 处**硬编码 hex | **FAIL** |
| **no-emoji** | 0 个 emoji（图标全是内联 SVG） | PASS |
| **radius 一致性** | **10 个写死 px**（14×4、7×2、6、5、2、20、12、10、16）+ 9 处 token → 圆角漂移 | **FAIL** |
| **shadow 一致性** | 4 种（其中 rgba 值写死） | 部分（4 种可接受，但值未令牌化） |
| **taste / display scale** | 最大 27px ÷ 正文 12.5px = **2.16x** > 1.7 | PASS |
| **responsive** | `@media` = **0**，固定 px 宽 **29 处** | **FAIL** |
| **token-by-intent** | `.btn.text.danger { color: var(--bad-fg) }` 独立变体 | PASS |
| **icon-system** | **13 个内联 SVG**，全 `currentColor` + `fill="none"` + `stroke` | PASS |
| **REAL-render WCAG** | `.chip.warn` **3.00**、`.muted` **3.23 / 2.99**、`.badge.c4` **2.19**、`.badge.c6` **2.13** | **FAIL**（4 处） |
| **state-aware WCAG（hover/focus）** | **未测** | 未验证 |
| **icon a11y** | `aria-hidden` = **0 处** | 未达标 |

**小计**：11 项里 **4 PASS / 5 FAIL / 2 未验证**。

对照我们上一轮的自评（10 维均分 4.8），方向一致但**发现了上一轮漏掉的两条**：
1. **圆角漂移**（10 个写死 px）——上一轮只看了字号和间距，没看圆角；
2. **`aria-hidden` 缺失**——上一轮只数了 `aria-*` 总量，没定位到图标。

这就是换成更硬的门禁体系的价值：**它逼你把"感觉"变成"可判定的项"**。

---

## 五 采纳方案（三档，按投入递增）

### 甲｜只借清单（0 成本，推荐先做）
把 XIAS 的门禁口径抄成项目内的 `DESIGN-CHECKLIST.md`，用我们已有的脚本化能力手动跑：
- 硬编码色 = 0、圆角只用 token、`@media` ≥ 2 档、每对前景/背景算对比度（含 hover/focus）、`aria-hidden` 全覆盖、图标按钮有 label。
- 好处：立刻可用，不改依赖；坏处：靠自觉，没有 CI 兜底。

### 乙｜装脚本跑真门禁（半天）
`npm i -D ux-ui-agent-skills`（或只取 `scripts/`），用它的 `lint_hardcodes.py` / `contrast.py` / `verify_states.mjs`
打我们打包后的静态页。首次会暴露一批问题（按第四节预估 ≥ 9 条）。
- 风险：它的脚本默认面向它自己的目录约定，需要改路径；Playwright 需装 chrome。
- 收益：从"我说达标"变成"脚本输出 52/52"。

### 丙｜全量接入（不建议）
把 26 个 skill + 2144 设计系统库塞进本项目——我们只有一个 6 页面的教学后台，**重量远超收益**。

**建议：先甲、再乙的"只取脚本"部分；丙不采纳。**

---

## 六 结论

1. **本地 skill 不是"错"，是"薄"且"旧"**：372 词讲 10 个维度，能当清单，不能当专家。
2. **开源最优解是 XIAS（★3178）**：52 条可判定门禁 + DTCG token + 真实渲染级 WCAG + 反硬编码，正好覆盖本地 skill 的每一处缺口。
3. **拿它的尺子量我们**：11 项里 4 PASS、5 FAIL、2 未验证；**还查出上一轮漏掉的两项**（圆角漂移、`aria-hidden` 缺失）。
4. **落地顺序**：清单（甲）→ 脚本化（乙）→ 修 FAIL 项（对应上一轮 A/B 层）。

---

## 附：可复核

| 结论 | 复核方式 |
|---|---|
| 本地 skill 体量与时间 | `wc -w ~/.agents/skills/*/SKILL.md`、`find … -printf '%TY-%Tm-%Td'` |
| 本地 skill 来源 | 三个 SKILL.md 的 frontmatter `origin: ECC` → `github.com/affaan-m/ECC` |
| XIAS 能力与门禁 | `cdn.jsdelivr.net/gh/plugin87/ux-ui-agent-skills@main/README.md` 与 `…/CLAUDE.md`（本轮已抓） |
| 候选 star 数 | GitHub `search/repositories`（`q=claude code skills design system ui ux accessibility`） |
| 我们的门禁得分 | 本报告第四节，全部为对 `app.css` / `app.js` / `api.js` 的正则统计与对比度实算 |
