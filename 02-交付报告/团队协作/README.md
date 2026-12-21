# 第 12 组如何分工、交付和复查

2026 年 12 月 21 日 · [产品待办](../../TODO.md) · [本周计划](../../SPRINT.md#12-月-21-日至-27-日) · [上周任务 #1](https://github.com/hjtxsgbbx/student-management-system/issues/1) · [返回首页](../../README.md)

**[查看已填好的交接表和开发时间线](第12组交接表.xlsx)**。表内有 10 项任务的产物和核查结果、5 项原型修改、67 个仓库提交、34 次 GitHub 验证。点击提交号可打开原始变更，点击运行编号可查具体检查步骤。

截至 `56fa088`，主线有 43 个提交，开发分支另有 24 个。67 个提交使用同一作者名。能逐人核实的最早材料是 10 月 26 日的原型修改记录。12 月的提交、自动测试和计划分工分别展示，避免把计划负责人直接写成代码作者。

## 从原型到分支验收

| 开发日期 | 当日提交数 | 交付内容 | 当时如何核验 |
|---|---:|---|---|
| 10 月 26 日 | 建库前 | 五人共同完成登录原型，分别修改请求、校验、账号、提示和退出 | [实验一图 4](实验一图4.png)逐人列出修改文件及结果 |
| 11 月 16 日 | 2 | [首次入库](https://github.com/hjtxsgbbx/student-management-system/commit/63b4695)并整理演示文稿和课程附件 | 对照[交付索引](../课程资料与交付索引.md)查看两个开发增量 |
| 12 月 8 日 | 2 | 增加成绩分析、反馈与可打印成绩单 | [查看业务提交](https://github.com/hjtxsgbbx/student-management-system/commit/c89cd1b)和当期报告 |
| 12 月 9 日 | 1 | 重组教师成绩工作区 | [查看改动范围](https://github.com/hjtxsgbbx/student-management-system/commit/b0151e8)，该提交没有单独的验证运行 |
| 12 月 11 日 | 3 | 扩充课程详情、账号安全和成绩审计 | [首次失败](https://github.com/hjtxsgbbx/student-management-system/actions/runs/48724118551)后调整取消导航的等待顺序，[复测通过](https://github.com/hjtxsgbbx/student-management-system/actions/runs/48726252915) |
| 12 月 14 日 | 21 | 三端校园流程、跨周排课、审批预览、交叉试用工具 | [排课、成绩和目录复现过程](../五维验收/README.md) |
| 12 月 15 日 | 6 | 调整选课锁顺序、成绩公布、通知和账号恢复 | [最后一席竞争](../选课并发优化-2026-12-15/README.md)与[全流程回归](../全流程回归-2026-12-15/README.md) |
| 12 月 16 日 | 8 | 建立[周任务](https://github.com/hjtxsgbbx/student-management-system/issues/1)，加入安全换班、调额和开放日递补 | [代理复测](../待办验收-2026-12-16/代理放行.md)和[主线验证](https://github.com/hjtxsgbbx/student-management-system/actions/runs/49755231111)通过 |
| 12 月 19 日 | 9 | 先用[七个失败场景](https://github.com/hjtxsgbbx/student-management-system/commit/4f249ba)暴露问题，再修复教务申请、抽签和整班保护 | [修复提交](https://github.com/hjtxsgbbx/student-management-system/commit/32b5a32)及[双库复测](../../03-分析与审计/批量与调课复测-2026-12-19/README.md) |
| 12 月 20 日 | 14 | 选课追溯、课次作业、师生回访、同步和草稿保护 | [课次验收](../课次学习验收-2026-12-20/README.md)有通过记录。[当天最后一版验证失败](https://github.com/hjtxsgbbx/student-management-system/actions/runs/50633589657)，保留原记录 |
| 12 月 21 日 | 1 | 修复过期公布、审批回包及重复建档问题 | [四项复测通过](复测摘录.txt)，[完整分支验证通过](https://github.com/hjtxsgbbx/student-management-system/actions/runs/50740651986)，仍待合入主线 |

提交按 Git 作者日期计数。GitHub 的 34 次运行包含 **19 次通过、12 次失败、3 次取消**。同一提交可能执行两次，也可能没有单独执行。最新一次分支通过不能替代合并后的主线验证。

## 分支交接时具体查什么

12 月 21 日核对 T26。以 `3d54e15` 为主线基线，`56fa088` 为待交接的应用版本。主线是该版本的祖先，两者之间有 24 个提交，涉及 206 个文件。数据库从 V7 增至 V11。交接时按下面三个问题查验。

| 问题 | 已有证据 | 复核时要检查什么 |
|---|---|---|
| 旧库升级后能否保留数据 | [迁移目录](../../backend/src/main/resources/db/migration)和[分支验证](https://github.com/hjtxsgbbx/student-management-system/actions/runs/50740651986)的第 11、12 步通过 | V8 教务、V9 名单事件、V10 课次、V11 回访依次执行。用隔离副本查升级前后成绩和名册 |
| 两人同时操作会不会错发成绩或多录一人 | [名单变化用例](../../backend/src/test/java/com/example/sms/workspace/WorkspaceApiTest.java#L256)和[审批用例](../../backend/tools/results_ui_test.py#L409)。同一次验证的第 15 至 17 步通过 | 核对同人数替换、审批回包顺序、最后一席和候补通知。出现差异时先保留失败输入和原结果 |
| 这次交付是否进入主线 | [主线 3d54e15](https://github.com/hjtxsgbbx/student-management-system/actions/runs/49755231111)和[分支 56fa088](https://github.com/hjtxsgbbx/student-management-system/actions/runs/50740651986)各自验证通过 | 截至本次核对仍未合入。合入后核对提交包含已评审的变更，再登记该次主线运行。不能拿旧主线结果替代 |

## 六项评分依据

本维度占总评 20%。下表的分值来自[课堂要求记录](../../SPRINT.md#团队合作与项目管理)，表示各项满分。实际成绩由老师评定。

| 项目 | 可以当场打开的材料 | 还缺什么 |
|---|---|---|
| 产品待办 15 分 | [优先顺序和变更原因](../../TODO.md#12-月-21-日的处理顺序)。名单换人可能造成成绩错发，先修 T25，再安排合并 | 每次改顺序时记下原因和日期 |
| Sprint 15 分 | [本周安排及上周复盘](../../SPRINT.md#12-月-21-日至-27-日)。有接手人、建议复核日和完成条件 | 周末按实际结果更新，未完成的继续保留 |
| 个人贡献 20 分 | [实验一原始分工图](实验一图4.png)有五人的修改内容、文件和结果。[这周的五份交接任务](#这周每个人交什么)单独列出 | 本周实际参与人须说明自己交付了什么，附可核对的产物 |
| 协同交付 20 分 | [12 月 16 日主线](https://github.com/hjtxsgbbx/student-management-system/actions/runs/49755231111)与[12 月 21 日分支](https://github.com/hjtxsgbbx/student-management-system/actions/runs/50740651986)各有验证结果。[比较两版](https://github.com/hjtxsgbbx/student-management-system/compare/3d54e15...56fa088)可看出尚未合入的改动 | 组员交接、评审结论、合并后的主线版本与检查 |
| 测试 20 分 | [四次失败和针对性复测](复测摘录.txt)、[浏览器用例](../../backend/tools/results_ui_test.py)、[完整验证](https://github.com/hjtxsgbbx/student-management-system/actions/runs/50740651986) | [现场排课](../2026-12-16-排课交叉试用记录.md)仍为 0/4，手机测试仍限模拟 |
| 评审 10 分 | [技术复查意见、处理及复测](#一次审批如何从出错到验证通过)可逐项核对，技术复查由 AI 辅助完成 | 另一名同学亲自检查并给出带依据的结论。保留不同意见和修改过程 |

## 哪些贡献有原始记录

2026 年 10 月 26 日《实验报告一—工具验证与登录原型—第十二组》图 4 记录了五次个人修改。下表对照了同一份课程提交包中的源码。文件路径均相对于当时原型的 `src/`，教师可用原提交包核对。这里仅展示实验一的分工，不能据此把 12 月平台代码分配给个人。

| 成员 | 原型中做了什么 | 可核对的位置与现象 |
|---|---|---|
| 黄景太 · M1 | 控制登录等待时间和模拟请求失败 | `services/auth.js` 第 14–24 行。等待时不能重复点击，失败后可重新尝试 |
| 彭进 · M2 | 提交前检查两个必填项 | `components/LoginForm.vue` 第 48–65 行。空表单分别提示缺失字段，不发送登录请求 |
| 张洋华 · M3 | 把两条模拟账号独立存放 | `data/accounts.js` 和 `services/auth.js` 第 32 行。正确输入能登录，凭据不匹配时提示错误 |
| 胡晨 · M4 | 区分等待、失败和成功状态，适配窄屏 | `style.css` 第 103–122 行及第 310 行起。等待和错误用不同提示色，窄屏改为单列 |
| 鲁平 · M5 | 展示当前用户与角色，处理退出 | `components/WelcomeView.vue` 第 17–35 行和 `App.vue` 第 15–16 行。退出清空用户并返回登录页 |

<details>
<summary>展开实验一图 4 原图及出处</summary>

![实验一中每位成员的修改文件、目标和实际结果](实验一图4.png)

原图取自报告的 `word/media/image5.png`，仅含课堂演示账号。已比对单独保存的报告与原型提交包内同名文件，两份内容一致。原报告包含学号，未附全文。

原报告 SHA-256 为 `d4a57f3a6fcee0a2941602667760f88e60cd7908166210b14070c19af2a89a1e`。

</details>

## 这周每个人交什么

以下沿用[上周分工](../../SPRINT.md#本周任务与分工)，日期是新一轮建议检查日。已有结果写在交接表的「交付与复核」页。交付人先说明实际参与部分，复核人再独立操作。若分工有变化，按实际参与人登记。

| 交付人 → 复核人 | 到哪一步，交什么 | 复核人要回答的问题 |
|---|---|---|
| 黄景太 → 鲁平 · 12 月 22 日 | T25。用下方命令重跑审批，附被测版本和浏览器结果 | 更换回包顺序后是否都清零？另一份未提交意见是否仍在？ |
| 黄景太 → 鲁平 · 12 月 23 日 | T02。对照 D01 至 D06 的提交和报告，汇总实际分工及差异 | 10 个提交能否追溯到交付物？哪些由本人确认，哪些只有共享账号？ |
| 彭进 → 张洋华 · 12 月 23 日 | T01-A。按[样本准备步骤](../2026-12-16-排课交叉试用记录.md#准备现场)准备 X、Y 两份数据，交版本和分周预检结果 | 换成只安排第一周还会冲突吗？第二周冲突能否单独定位？ |
| 胡晨 → 彭进 · 12 月 23 日 | T01-B。按[现场记录表](../2026-12-16-排课交叉试用记录.md#现场记录)记录 P01、P02 各两轮。如没到场，记缺席原因和下次安排 | 两人是否交换方法？中断、求助、重测是否分开保留？ |
| 张洋华 → 胡晨 · 12 月 23 日 | T01-C、T04。逐周核对时段。等现场数据期间先复查[满班换班](../../backend/src/test/java/com/example/sms/schedule/SectionSwitchTest.java#L157)，交前后对照 | 换班被拒后，原班席位、请假和候补队列是否保持原样？ |
| 鲁平 → 黄景太 · 12 月 23 日 | T03、T06。按[同一申请顺序](../待办验收-2026-12-16/候补与开放日.md)重放 1、3、5 个名额，交实际名单、递补票号和通知数 | 每次递补的是不是最早的有效候补人？同一个人有没有收到两次通知？ |
| 彭进 → 胡晨 · 12 月 23 日 | T05。对照[调额预检](../../backend/tools/campus_ui_test.py)记录教室和考场容量、版本及拒绝结果 | 调额后还能用旧版本写入吗？考场容量不足时能否提交？ |
| 黄景太 → 鲁平 · 12 月 25 日 | T26。提交[主线和分支对照](https://github.com/hjtxsgbbx/student-management-system/compare/3d54e15...56fa088)、评审意见及处理决定 | 哪个版本真正合入？对应主线运行是否成功？ |

**填写办法**　保留原表，另存一份用于本人复核。在第二页按编号找到自己的任务，交付人在 C 至 F 列登记实际贡献和依据。另一位同学在 H 至 K 列登记复核结果。原有自动验证记录和首次失败的凭证应随附保留。同一人负责的不同任务分别确认。

**交付人**在[原周任务](https://github.com/hjtxsgbbx/student-management-system/issues/1)下按[交付和复核格式](../../.github/ISSUE_TEMPLATE/weekly-task.md)记录自己的工作。**复核人**在同一条记录下回复，写明自己实际跑过的输入、看到的结果和判断。发现问题时保留第一次失败的记录，交付人补修复版本，原复核人再测并回复。没有 GitHub 账号时可提交本人填写的脱敏记录，注明整理人和原始出处。

## 一次审批如何从出错到验证通过

T25 的测试用教学数据。每次先让审批真正写入，再控制浏览器收到的响应。以下四项均在旧版本复现，技术复查意见来自独立 AI 会话，操作结果来自浏览器测试。没有代替同学填写评审。

| 复查发现 | 处理决定 | 修复后实际结果 |
|---|---|---|
| 服务器已驳回，网关回 502，页面还留着一份“未提交”意见 | 只读回查。申请、审批人、动作、意见都一致，且输入未被改动时才清除本地标记 | 批复可查，残留标记从 1 个降到 0 个 |
| 批准后收到 504，第一次回查已拿到 83 分，第二次断网却显示“待核对” | 直接使用已经核实的记录，保留另一份草稿与光标 | 只放行一次回查，仍显示 83.0 分 |
| 两份驳回都已生效，旧回包晚到，使待办重新变成 1 条 | 按每条记录的版本和审批历史保留较新的结果 | 待办 0 条，切回全部仍能看到第二份批复 |
| 交换回包次序后，待办清零，地址却仍指向已办结学生 | 等最后一笔回查结束，确认没有编辑中的内容再清理定位参数 | 两种顺序都能回到审批列表，原筛选保留 |

[修复提交 56fa088](https://github.com/hjtxsgbbx/student-management-system/commit/56fa088) · [成绩页面](../../backend/src/main/resources/static/results.js) · [回归用例](../../backend/tools/results_ui_test.py#L409) · [原始断言与复测摘录](复测摘录.txt)

**独立复测办法**　使用版本 `56fa088`，按[验收说明](../../backend/tools/README.md#先验证当前源码)在 `backend/` 打包并安装测试依赖。在装有 Edge 的 Windows 上运行下面的 PowerShell 命令。测试会单独启动 H2 教学库，不需要学校账号。

```powershell
$env:SMS_TEST_JAR = (Resolve-Path "target/verification/student-management-system-1.0.0.jar").Path
$env:SMS_BROWSER_CHANNEL = "msedge"
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = "1"
python -X utf8 -m pytest -v -p no:cacheprovider --confcutdir=. --rootdir=. tools/results_ui_test.py -k "late_gateway_read or lost_decision_receipt" --junitxml=target/team-check.xml --tb=short
```

12 月 21 日用同版已构建的安装包单独重跑，选中 4 项，全部通过。两项检查回包先后，另两项检查断网重试和 504、502 接连出现。只跑这四项不能替代完整回归。
