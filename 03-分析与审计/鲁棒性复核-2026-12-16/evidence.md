# 鲁棒性复核记录

2026-12-16 · 提交 `4299070e852f2619d191858fe694ad8ab5485213` · 未修改业务代码、数据库迁移或项目测试阈值。

被测 JAR 的 SHA-256 为 `62a72b7fd8c9f7a06b93c0fdadaf10b124eb36a84a64ebec830690ffdfea8e06`。Windows 本机，JDK 17.0.18，Python 3.13.5，Node 24.11.1，pytest 8.3.4，Playwright 1.58.0，Edge，MySQL 8.4.11。浏览器套件中部分场景采用模拟数据或时钟。以下摘录省略用户名、随机端口、容器编号和临时绝对路径。

## 成绩专项

两次使用独立的 MySQL 临时库。脚本在预期保护缺失时返回非零。本次两次均返回 1，实际业务响应见下方。第二轮追加了补回档案和缺整行的对照。脚本返回的 `roster_guard` 对应 P0，`component_omission_guard` 对应 P1。

- `members_profiles_scores` 依次为成员数、有效档案数和有分数的人数。
- `before` 和 `after` 依次为成绩单状态、版本、公布审计数和公布通知数。
- `full` 和 `after_omission` 依次为版本、实训非空数、平时非空数、期末非空数和总分非空数。

### 首次复现

```text
V4 fixture -> V7, prod profile, disposable MySQL
control: missing score for a student with profile -> 409 INCOMPLETE_SHEET, DRAFT
{"members_profiles_scores": ["5", "4", "4"], "shown": 4, "recorded": 4, "confirm_http": 200, "before": ["DRAFT", "3", "0", "0"], "after": ["CONFIRMED", "4", "1", "4"], "student_sees_result": true}
FAIL: incomplete roster was published. Retry returned 409 with unchanged state.
{"omitted_exam_http": 200, "full": ["7", "4", "4", "4", "4"], "after_omission": ["8", "4", "4", "0", "0"], "cleared_totals_audit": "4"}
RISK: omitted exam fields cleared saved marks. Publication rejected with 409.
roster_guard=False component_omission_guard=False
```

### 第二次复现

```text
V4 fixture -> V7, prod profile, disposable MySQL
control: missing score for a student with profile -> 409 INCOMPLETE_SHEET, DRAFT
{"members_profiles_scores": ["5", "4", "4"], "shown": 4, "recorded": 4, "confirm_http": 200, "before": ["DRAFT", "3", "0", "0"], "after": ["CONFIRMED", "4", "1", "4"], "student_sees_result": true}
FAIL: incomplete roster was published. Retry returned 409 with unchanged state.
after profile restored: 4/5 recorded, locked=true, regular save -> 409 SHEET_LOCKED
control: omitted total score -> 400, version=6
control: omitted student -> 409, all components unchanged
{"omitted_exam_http": 200, "full": ["7", "4", "4", "4", "4"], "after_omission": ["8", "4", "4", "0", "0"], "cleared_totals_audit": "4"}
RISK: omitted exam fields cleared saved marks. Publication rejected with 409.
roster_guard=False component_omission_guard=False
```

### 只读 SQL 对照

```text
clean: 0 groups
two synthetic gaps: ['crs_02\tgrp_02a\tsh_02a\tDRAFT\t5\t4\t1', 'crs_03\tgrp_03a\tsh_03a\tCONFIRMED\t4\t3\t1']
restored: 0 groups
```

### 移除成员与暂存竞争

```text
PASS H2: 2 ordered cases, 20 races (save first 9, remove first 11)
PASS MySQL: 2 ordered cases, 20 races (save first 10, remove first 10)
```

### 移动触控模拟

```text
PASS directory with 103 hits: page 3, transfer selected
PASS notifications 26 hits: last page, open oldest, unread = 25
PASS enrollment page 2, grades via navigation, unpublished score, Back preserves filter
```

## 构建与覆盖率

两轮 Maven 的 Surefire XML 各有 37 个测试类、349 个唯一测试用例，名称集合相同，各轮失败、错误、跳过均为 0。第二轮为独立 JaCoCo 0.8.14 采集。已逐文件比较覆盖率目录与 JAR 内的 231 个应用 class 文件，内容相同。覆盖率不含浏览器、MySQL、Python 脚本或 SQL 分支。

| Java 范围 | 命中行 / 总行 | 命中分支 / 总分支 |
|---|---:|---:|
| 全部 | 3,803 / 3,975（95.67%） | 1,947 / 2,235（87.11%） |
| ScoresheetService | 220 / 226 | 120 / 138 |
| ComponentController | 38 / 40 | 15 / 22 |
| ReviewController | 120 / 124 | 79 / 83 |
| EnrollmentService | 123 / 123 | 96 / 100 |
| AuthService | 148 / 149 | 99 / 121 |

[覆盖率命令](../../backend/tools/README.md#复测-java-分支覆盖率)使用独立构建目录。另用 Node 逐个检查 28 份前端脚本语法，均通过。新增复测脚本通过 Ruff 和 mypy（检查未标注类型的函数体，跳过导入模块）。

## H2 与浏览器首轮

主脚本使用 3 个并行工作线程，同时本机还有其他验收任务。主脚本退出码为 1。21 组前端与交互测试共 288 项，284 项通过，4 项失败。以下为摘要，脚本只保留失败套件末尾输出，无法据此确认四个失败都由相同原因导致。

```text
[OK]  验收工具与环境隔离：73 passed
[OK]  JUnit：349 个用例 / 失败 0 / 错误 0
[OK]  黑盒冒烟：通过 92 项，失败 0 项
[OK]  原型 E2E：11 passed
[OK]  成绩册 E2E：6 passed
[OK]  工作区 UX：15 passed
[OK]  录分与响应式布局：9 passed
[OK]  课程深化 UX：37 passed
[OK]  企业 UI：31 passed
[OK]  目录交互：31 passed
[OK]  目录完整流程：4 passed
[OK]  动效 UI：22 passed
[FAIL]  教学洞察
E           playwright._impl._errors.TimeoutError: Page.goto: Timeout 2500ms exceeded.
FAILED tools/board_studio_ui_test.py::test_refresh_failure_keeps_snapshot_and_retry_filters
FAILED tools/board_studio_ui_test.py::test_same_mount_session_change_rejects_late_unauthorized_response[token]
FAILED tools/board_studio_ui_test.py::test_same_route_remount_ignores_old_response_and_does_not_duplicate_controls
FAILED tools/board_studio_ui_test.py::test_csv_neutralizes_each_formula_and_control_prefix[-42]
4 failed, 59 passed in 145.83s (0:02:25)
[OK]  导入列映射：5 passed
[OK]  教务中心：7 passed
[OK]  排课考勤选课：8 passed
[OK]  排课交叉试用：4 passed
[OK]  教务成绩：3 passed
[OK]  教务恢复：1 passed
[OK]  批量开课：3 passed
[OK]  教务筛选：4 passed
[OK]  动效时钟：2 passed
[OK]  交互与网络：16 passed
[OK]  慢请求竞态：6 passed
[OK]  文档一致性：全部一致
```

### 看板单独复跑

测试走本地静态页面、模拟接口和 [2.5 秒默认超时](../../backend/tools/board_studio_ui_test.py#L60)。在 H2 主脚本和覆盖率运行完毕后单独启动看板套件，MySQL 验收仍在运行。没有延长阈值、改代码或过滤用例。输出为 `63 passed in 59.73s`，JUnit XML 核对 63 项，失败、错误、跳过均为 0。以下四项均包含在本次执行内。

| 首轮失败项 | 复跑用时（秒） |
|---|---:|
| test_refresh_failure_keeps_snapshot_and_retry_filters | 0.845 |
| test_same_mount_session_change_rejects_late_unauthorized_response[token] | 0.811 |
| test_same_route_remount_ignores_old_response_and_does_not_duplicate_controls | 0.796 |
| test_csv_neutralizes_each_formula_and_control_prefix[-42] | 0.893 |

建议用固定并行度重复测量，失败时保留每项完整堆栈、页面加载耗时及截图。现有数据不能确定具体根因。

## MySQL 常规回归

脚本退出码为 0，13 组前端、交互和时钟测试共 227 项通过。测试组与 H2 有重合，两个总数不相加。教学流程使用隔离库，生产配置下的迁移与会话检查另行执行。看板使用模拟接口，因此看板通过不能证明生产环境的接口延迟。

```text
PASS: synthetic environment isolation; external Spring/JVM/auth settings never inherited
PASS: empty database -> V1+V2+V3+V4+V5+V6+V7, no demo seeds, counters, indexes, production probes
PASS: malformed PHC rejects preview/execute; all credentials and sessions unchanged
PASS: old schema refuses auto-baseline -> explicit baseline 1 -> V2+V3+V4+V5+V6+V7; plaintext rejection, offline conversion, restart, revocation, expiry, password change
PASS: same-class student enrolled in B while A was demonstrably blocked; A resumed
PASS: exclusive scheduling writer waited for the admission and resumed
PASS: one student racing overlapping class and exam received exactly one seat
PASS: opposite student queues preserved FIFO on both courses
PASS: MySQL double approval + 10 races of four students for one seat with FIFO promotion
PASS: MySQL campus roles, terms, handoff, notices, roster locks, schedule and grade review
PASS: concurrency save: ✔ 通过
PASS: smoke: 通过 92 项，失败 0 项
PASS: concurrency confirm: ✔ 通过
PASS: concurrency bulk: ✔ 通过
PASS: concurrency create: ✔ 通过
PASS: prototype: 11 passed
PASS: gradebook: 6 passed
PASS: workspace: 15 passed
PASS: score-editor: 9 passed
PASS: import-mapping: 5 passed
PASS: enterprise: 31 passed
PASS: learning: 37 passed
PASS: directory: 4 passed
PASS: atmosphere: 22 passed
PASS: motion-clock: 2 passed
PASS: board-studio: 63 passed
PASS: interaction: 16 passed
PASS: interaction-race: 6 passed
```

## 复测命令

从 `backend` 目录运行。将 `$run` 设为新的输出目录。按项目工具说明准备 Java、Maven、Python、Node、Edge 和本机 Docker。以下为复现顺序，先检查每条命令的退出状态。本轮部分功能套件在同机重叠运行，负载测试待功能套件结束后依次执行。

```powershell
$run = 'target/robust-4299070'
python -X utf8 tools/run_all_tests.py --static-only
python -X utf8 tools/run_all_tests.py --workers 3 --build-dir $run
$jar = (Resolve-Path "$run/student-management-system-1.0.0.jar").Path
Get-FileHash $jar
python -X utf8 tools/verify_routes.py --jar $jar --output "$run/routes.md"
python -X utf8 tools/verify_mysql.py --jar $jar --workers 2
python -X utf8 tools/verify_upgrade.py --jar $jar --output "$run/upgrade.md"
python -X utf8 tools/verify_waitlist.py --jar $jar --output "$run/waitlist.md"
python -X utf8 tools/verify_member_race.py --jar $jar --mysql
python -X utf8 tools/verify_touch.py --jar $jar
python -X utf8 "../03-分析与审计/鲁棒性复核-2026-12-16/probe_grades.py" --jar $jar
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = '1'
python -X utf8 tools/pytest_entry.py -q -o addopts= -p no:cacheprovider --junitxml="$run/board_retry.xml" tools/board_studio_ui_test.py
python -X utf8 tools/verify_login_enrollment_load.py --jar $jar --output "$run/mixed.md"
python -X utf8 tools/verify_peak_recovery.py --jar $jar --output "$run/recovery.md"
```

初次打包失败时不要复用旧包。本轮 JUnit 和打包均成功，失败发生在其后的浏览器套件。成绩专项只针对本轮发现的问题，与常规正向接口用例分别判定。
