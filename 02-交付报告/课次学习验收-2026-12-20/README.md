# 学序 Folio 版本验收 · 2026 年 12 月 20 日

[项目首页](../../README.md) · [师生演示步骤](../../docs/lessons.md#用演示账号走完一节课) · [复测命令](../../backend/tools/README.md) · [交付索引](../课程资料与交付索引.md)

本次核对的应用版本为 [`c7e5894`](https://github.com/hjtxsgbbx/student-management-system/commit/c7e58944ca7ab8be2461d32c33ebdc0ae12e3003)。该版本通过了本机标准回归和 [GitHub Actions 运行记录](https://github.com/hjtxsgbbx/student-management-system/actions/runs/50593410083)。以下结果只对应这次构建，后续提交请按提交号查找相应运行记录。

## 师生如何回看一次修订

演示课用「刷新页面，为什么作业又交了一次？」讲解表单提交。教师请学生解释浏览器会重复哪一次请求。学生第二稿补写了保存后的跳转顺序，以及连续点击提交时还要处理的问题。截图使用虚构教学账号和单独准备的课程内容。

![学生在作业区对照第一稿、教师批注和第二稿的增删](compare.png)

| 想核对什么 | 页面证据 |
|---|---|
| 教师能否在批改时查阅上一稿和当时的意见 | [教师批改与修订对照](review.png) |
| 学生遇到相同概念的新题时，能否重新作答 | [从交作业换到社团报名的回访题](revisit.png) |
| 学生能否回看首次选择、折角、回应和每稿状态 | [桌面成长档案](archive.png) · [窄屏成长档案](archive-mobile.png) |

## 验收范围

| 执行位置 | 结果 | 核对内容 |
|---|---|---|
| 本机 Windows、JDK 17、H2、Edge | 标准回归 883 项通过，文档检查另计 | 验收工具与环境隔离 77 项、JUnit 展开 406 项、黑盒冒烟 92 项、浏览器与交互等 23 组共 308 项。部分交互测试模拟网络或响应 |
| 本机 MySQL 8.4 | 两个课次浏览器场景通过 | 从发布到回访和两次交稿，第二个会话接收更新时保留未保存输入。与 H2 重复的场景不累加 |
| 本机两个 Java 进程共享 MySQL | 专项复测通过 | 同账号跨节点恢复作答与草稿。交稿、批注和全班回应分别可见，同学作答触发刷新后教师仍看到批改回执。只覆盖本次双进程样本 |
| GitHub Actions | [完整运行成功](https://github.com/hjtxsgbbx/student-management-system/actions/runs/50593410083) | H2 与 MySQL 各回查 103/103 个 HTTP 方法与路径组合，旧库从 V4 升至 V11，另测名册异常、容器重启、教务浏览器操作与双进程并发 |
| 首页画面对照 | 4 组 PNG 逐字节一致 | 同一测试环境对照 `c366bcc` 与本版前端，在 1360 × 910 和 390 × 844 两种视口检查学生首页、教师看板。固定数据和减少动态效果，仅比较这四个静态画面 |

本机验收 JAR 的 SHA-256 为 `DD9BB37BF7D32B1408C709C113B4E41DC3B31EB10B7BCB07A676CEB6BF6247B9`。重建时请记录实际产物的摘要。接口数按 HTTP 方法和路径去重，代码中批量加入成员的一个映射方法对应两条路径。

## 如何复测

1. 按[构建说明](../../backend/tools/README.md#先验证当前源码)安装依赖。在 `backend/` 执行 `python -X utf8 tools/run_all_tests.py --workers 2 --build-dir target/folio-release`。检查末尾各组结果。
2. 将 PowerShell 的 `$dir` 设为 `'target/folio-release'`，将 `$jar` 设为 `(Resolve-Path "$dir/student-management-system-1.0.0.jar").Path`。可[单跑师生课次](../../backend/tools/README.md#单独验证课次学习)，或按[整包复测](../../backend/tools/README.md#复用同一验收包)检查路由、MySQL 和迁移。
3. 对照[工作流](../../.github/workflows/verify.yml)确认镜像、重启及并发专项。双进程课次联动和首页截图对照为本机补充检查，未计入标准回归。

## 仍待确认

窄屏截图和触控模拟仅覆盖浏览器环境。两名排课人员的现场试排、手机真机验证及组员独立复核，分别按[交叉试用表](../2026-12-16-排课交叉试用记录.md)与[本周计划](../../SPRINT.md)登记。生产容量和故障恢复需在目标环境复测，参见[选课与恢复记录](../../03-分析与审计/高峰选课与追溯-2026-12-20/README.md)。
