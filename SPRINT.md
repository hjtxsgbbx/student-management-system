# Sprint 计划与任务完成记录｜学序 Folio

第 12 组 · 教务与学习平台 · 2026-12-14 至 2026-12-20 · 更新于 2026-12-20

[产品待办列表](TODO.md) · [排课试用记录表](02-交付报告/2026-12-16-排课交叉试用记录.md) · [12 月 16 日验证记录](02-交付报告/本周验证-2026-12-16/README.md) · [交付索引](02-交付报告/课程资料与交付索引.md)

**本周目标**是核对选课、排课和成绩流程在主线上的交付结果，并用两名排课人员的操作记录检验时段建议。12 月 14 至 15 日已交付的内容按提交回查。12 月 16 日根据课堂反馈调整本周剩余计划。

**12 月 20 日核对。** 12 月 16 日的合入与本周后半段的分支交付分开记录。T21 至 T24 已在 `codex/academic-workflows-1219` 验证，应用版本为 [`c7e5894`](02-交付报告/课次学习验收-2026-12-20/README.md)。[周任务 #1](https://github.com/hjtxsgbbx/student-management-system/issues/1)仍开放。尚缺两人现场记录、组员独立复核与真机结果。

## 本周任务与分工

组长黄景太统筹进度，组员彭进、张洋华、胡晨、鲁平分别负责样本、冲突复查、试用记录与候补验证。下表是 12 月 16 日起的计划分工。D01 至 D06 对应本周需要核对的交付物，历史作者和实际评审意见仍以可核查的记录为准。

| 待办 | 计划与产物 | 负责人 | 复核人 | 目标复核日 | 当前状态 |
|---|---|---|---|---|---|
| T01-A | 回查 D01，准备 X、Y 同一课表的脱敏输入、版本与预期时段 | 彭进 | 张洋华 | 12-18 | 自动校验通过，待现场确认 |
| T01-B | 邀请两名排课人员交叉操作，记录四轮用时、报出时段与失败情况 | 胡晨 | 彭进 | 12-18 | 代理 4/4，现场 0/4 |
| T01-C | 对照两周课表逐项预检，提交冲突漏检数、差异原因和复现路径 | 张洋华 | 胡晨 | 12-18 | 代理漏检 0，待现场答案 |
| T02 | 统筹 D01 至 D06 主线验收，核对待办、分工、交付、回归和未完项，更新周任务 | 黄景太 | 鲁平 | 12-18 | 代理核对 10 个提交，待本人确认 |
| T03 | 回查 D04，在三种课程容量下核对候补顺序，提交名单与票号对照 | 鲁平 | 黄景太 | 12-20 | 三档代理复测通过，待组员抽查 |
| T04 | 重放满班、授课交接、双队列和最后一席竞争，核对原班名额与请假 | 张洋华 | 鲁平 | 12-20 | 代理复测通过，待组员复核 |
| T05 | 在教务端核对调额、教室与考场限制、版本冲突、通知和操作记录 | 彭进 | 胡晨 | 12-20 | 代理复测通过，待组员复核 |
| T06 | 检查开放日两实例的名单与通知，复查旧账号候补票的处理 | 鲁平 | 黄景太 | 12-20 | 代理复测通过，待组员复核 |

### 本周待办事件

在 [GitHub 待办 #1](https://github.com/hjtxsgbbx/student-management-system/issues/1) 记录进展。T01 与 T02 原定 **2026-12-18** 复核，目前仍缺实际记录。负责人演示，复核人按同一输入独立检查。日期为组内建议，按实际进度更新。

- [x] 整理带来源、优先顺序、变更理由、验收条件与复核日期的[产品待办列表](TODO.md)。
- [x] 核对[本周主线交付](#本周完成记录)及[交叉试用样本](02-交付报告/2026-12-16-排课交叉试用记录.md)。
- [x] 为五人列出计划任务、各自产物、负责人和复核人。
- [x] 补充原教室逐周冲突表和四轮计时、复核、导出工具。自动演练单独标记。
- [x] 对照三档候补容量，补充换班、调额和开放日递补的回归用例。
- [x] 完成[代理验收与放行记录](02-交付报告/待办验收-2026-12-16/代理放行.md)。AI 交叉排课 4 轮、触摸模拟 6 组、后端专项 31 项均通过。
- [ ] 核对各自实际交付物及历史贡献，记录与计划分工的差异。
- [ ] 两名排课人员交换逐次试排与时段建议，记录四轮的输入、预期与实际结果、用时、冲突漏检数和版本。
- [ ] 复核人回放两周课表，填写结论与问题。涉及改动时附修复提交和主线回归结果。
- [ ] 周末写明未完成项、原因及下次复核日，更新原任务的状态。

## 12 月 16 日补充验收

本机已补齐教务协助恢复、概览与历史分页、平行班开关、选课预览、批量开课与录分校验、异常处理和站内提醒。另有并发回滚、混合压测、跨系统恢复、故障切换及历史数据建档核查。详见[逐项结果和复现说明](02-交付报告/待办验收-2026-12-16/README.md)。本次按授权依据[代理验收与放行记录](02-交付报告/待办验收-2026-12-16/代理放行.md)合入 `main`。下表中的个人分工与实际贡献仍待本人复核。

## 本周完成记录

| 日期 | 任务及独立产物 | 验收结果与复查入口 |
|---|---|---|
| 12-14 | D01 跨周排课建议 [eb3862f](https://github.com/hjtxsgbbx/student-management-system/commit/eb3862f)，试用样本 [a0be731](https://github.com/hjtxsgbbx/student-management-system/commit/a0be731) | [排课与现场准备](02-交付报告/五维进阶/发布前验证.md)中两组样本的逐次预检与原教室建议前三项一致。真人用时和漏检数留给 T01 |
| 12-14 | D02 成绩复核与学分预览 [5d5ccd9](https://github.com/hjtxsgbbx/student-management-system/commit/5d5ccd9)、[e969f78](https://github.com/hjtxsgbbx/student-management-system/commit/e969f78) | [成绩流程](02-交付报告/五维进阶/README.md)区分缺考、缓考与零分。跨学期依据变化后旧预览被拒绝，驳回保留原成绩 |
| 12-14 至 12-15 | D03 成绩流程登录复测 [749835a](https://github.com/hjtxsgbbx/student-management-system/commit/749835a)，验收材料 [2c7b1c8](https://github.com/hjtxsgbbx/student-management-system/commit/2c7b1c8) | [失败及复测](02-交付报告/五维进阶/发布前验证.md)记录 MySQL 首轮 1 项超时。分步检查登录、身份及页面后，MySQL 与 H2 成绩流程各 3 项通过 |
| 12-15 | D04 选课并发控制 [2d55bc8](https://github.com/hjtxsgbbx/student-management-system/commit/2d55bc8) | [锁等待与递补](02-交付报告/选课并发优化-2026-12-15/README.md)中独立课程可先完成，最后一席竞争 10 轮均只录取 1 人，退课后按票递补 |
| 12-15 | D05 新课和选退课、公布版本、通知及账号恢复 [56f037c](https://github.com/hjtxsgbbx/student-management-system/commit/56f037c)，测试与报告 [14baa72](https://github.com/hjtxsgbbx/student-management-system/commit/14baa72) | [全流程回归](02-交付报告/全流程回归-2026-12-15/README.md)中 289 项 JUnit 通过，[H2](02-交付报告/全流程回归-2026-12-15/routes.md) 与 [MySQL](02-交付报告/全流程回归-2026-12-15/mysql-routes.md) 各 79/79。旧版公布请求被拒绝，恢复码无法重复使用 |
| 12-15 | D06 清理登录页装饰题签 [993e0fd](https://github.com/hjtxsgbbx/student-management-system/commit/993e0fd) | 登录页移除「图版 01」「山河学卷」，[主线验证](https://github.com/hjtxsgbbx/student-management-system/actions/runs/49519267473)通过，含浏览器登录、路由、迁移和镜像检查 |
| 12-16 | T01 样本与[记录工具](backend/tools/prepare_observation.py) | [两组样本](02-交付报告/2026-12-16-排课交叉试用记录.md)各 25 个起点，逐周预检对照通过。试用工具可记录计时、漏检、异常和重测，真人数据待采集 |
| 12-16 | T02 本周计划与交付核对 | [09ffc88 的主线检查](https://github.com/hjtxsgbbx/student-management-system/actions/runs/49700371259)通过。[本周验证](02-交付报告/本周验证-2026-12-16/README.md)单独记录后续功能版本、发现的问题和复测 |
| 12-16 | T03 [三档候补容量对照](02-交付报告/待办验收-2026-12-16/候补与开放日.md) | 24 次申请，容量 1、3、5 各发生 7、5、3 次递补，名单、票号、通知逐次核对 |
| 12-16 | T04 [换班事务](backend/src/main/java/com/example/sms/schedule/EnrollmentService.java) | [专项用例](backend/src/test/java/com/example/sms/schedule/SectionSwitchTest.java)覆盖目标满员、交接、课表冲突、两人争一席和队首同时候补两班 |
| 12-16 | T05 [开课容量与预览](docs/courses.md#选退课日期) | [浏览器复查](backend/tools/campus_ui_test.py)含考场小于设定容量、在册人数保护、校正客户端日期偏差。旧版本写入另由接口验证 |
| 12-16 | T06 [开放日检查](backend/src/main/java/com/example/sms/schedule/WaitlistRecheck.java) | [专项用例](backend/src/test/java/com/example/sms/schedule/WaitlistRecheckTest.java)核对并发、回滚、旧票和日期边界。[双实例 MySQL 记录](02-交付报告/待办验收-2026-12-16/候补与开放日.md)另含截止提醒、已读和取消候补复测 |

### 12 月 19 至 20 日分支交付

| 日期 | 补记任务与应用提交 | 验收入口 |
|---|---|---|
| 12-19 | T21 教务申请和预选 [95a8a0a](https://github.com/hjtxsgbbx/student-management-system/commit/95a8a0a) | [教务四组流程与旧页面复测](03-分析与审计/教务流程验收-2026-12-19/README.md) |
| 12-19 | T22 整班预览与调课 [d4a0029](https://github.com/hjtxsgbbx/student-management-system/commit/d4a0029) | [确认时换人、补课变更与断连重试](03-分析与审计/批量与调课复测-2026-12-19/README.md) |
| 12-20 | T23 选课追溯 [44736a7](https://github.com/hjtxsgbbx/student-management-system/commit/44736a7) | [旧页保护、集中选课与恢复](03-分析与审计/高峰选课与追溯-2026-12-20/README.md) |
| 12-20 | T24 课次发布和作业 [90ebfce](https://github.com/hjtxsgbbx/student-management-system/commit/90ebfce)，回访、成长档案和同步 [02e7670](https://github.com/hjtxsgbbx/student-management-system/commit/02e7670)，批改回执修复 [c7e5894](https://github.com/hjtxsgbbx/student-management-system/commit/c7e5894) | [师生演示与验收](02-交付报告/课次学习验收-2026-12-20/README.md) · [分支持续集成](https://github.com/hjtxsgbbx/student-management-system/actions/runs/50593410083) |

## 团队合作与项目管理

按 12 月 16 日课堂说明，本维度占总评 20%。表中分值为各项权重，实际评分由老师核定。

| 核对项 | 本周可复核证据及缺口 |
|---|---|
| 产品待办列表 15 分 | [TODO](TODO.md)按顺序列出来源、变化理由、验收条件与复核日 |
| Sprint 计划与完成记录 15 分 | [本周分工](#本周任务与分工)、[完成记录](#本周完成记录)与[未完成项](#未完成事项与下一步)按编号对应 |
| 贡献 20 分 | 按 D01 至 D06 中的提交、测试和报告逐项核对。共享账号的作者字段无法区分成员，线下贡献由实际参与人确认 |
| 协同交付 20 分 | [排课和成绩](https://github.com/hjtxsgbbx/student-management-system/actions/runs/49333834358) → [选课并发](https://github.com/hjtxsgbbx/student-management-system/actions/runs/49460522667) → [全流程回归](https://github.com/hjtxsgbbx/student-management-system/actions/runs/49512733208) → [登录页](https://github.com/hjtxsgbbx/student-management-system/actions/runs/49519267473)。以上四次运行均通过。`56f037c` 的单次运行已取消，后续 `14baa72` 含该改动 |
| 测试 20 分 | [前期分套件结果](02-交付报告/全流程回归-2026-12-15/regression.md)和[12 月 16 日验收](02-交付报告/待办验收-2026-12-16/README.md)保留测试条件。模拟触摸与跨系统恢复均注明环境限制 |
| 评审 10 分 | 待复核人填写日期、任务号、意见、处理决定与复测链接。当前历史提交按主线记录，尚无对应的 GitHub PR 评审记录 |

## 未完成事项与下一步

| 事项 | 影响与下一步 | 原定复核日 |
|---|---|---|
| T01 | 缺少两名实际排课人员的数据。可先演示预检与建议结果，暂不推断节省的时间或漏检率 | 2026-12-18 |
| T02 | 黄景太汇总实际产物，鲁平交叉核对主线记录，保留差异和评审意见 | 2026-12-18 |
| T03 至 T06 | 复核人用同版本独立回放，分别写明任务号、实际参与人、版本、输入、预期和实际、评审意见、处理决定、复测链接和日期。共享账号提交不用于认定个人贡献 | 2026-12-20 |
| T07 至 T20 | [12 月 16 日技术验收](02-交付报告/待办验收-2026-12-16/README.md)已记录自动验证结果。T10 仅在测试环境启用同教师多班，T17 待真机。T18 和 T19 均限同一物理机。 | 2026-12-23 |
| T21 至 T24 | 已有分支提交和自动验证。团队复核时分别记录实际参与人、意见及最终合入版本 | 待安排 |

每周保留当周记录。遇到阻塞写明影响、可用替代路径、修复版本和复测结果。可沿用[周任务模板](.github/ISSUE_TEMPLATE/weekly-task.md)和[合并检查表](.github/PULL_REQUEST_TEMPLATE.md)。
