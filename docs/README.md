# 学序 Folio 工程导航

[启动与演示账号](../README.md#本机体验) · [业务规则和接口](../backend/README.md) · [测试命令](../backend/tools/README.md) · [第 37 轮验收](../02-交付报告/2026-12-23-迭代验收/第三十七轮.md) · [12 月 20 日课次验收](../02-交付报告/课次学习验收-2026-12-20/README.md) · [生产手册](../02-交付报告/企业部署运行手册.md) · [课程资料](../02-交付报告/课程资料与交付索引.md)

项目只有一个 Maven 应用。用 IDE 打开 [backend](../backend/)，启动类是 [SmsApplication](../backend/src/main/java/com/example/sms/SmsApplication.java)。Spring Boot 同时提供网页和 JSON 接口。前端按 [index.html](../backend/src/main/resources/static/index.html) 的顺序加载本地脚本和样式，无需 npm 构建。

## 日常操作与升级

- [用演示账号走完一节课](lessons.md#用演示账号走完一节课)从教师发布、学生自测到作业修订、回访、成长档案。文末列出同步机制、权限和接口。
- [教务申请、学分与预选](academic.md)列出学生、教师和教务员分别能办什么。
- [教师和教务工作区](../02-交付报告/山河讲堂与山河教务-2026-12-16/README.md)列出新入口、三端验收和性能复测方法。
- [新课、学期与平行班](courses.md)说明教师创建课程、教务安排学期和学生选课的顺序，含更名保护和截止日规则。
- [批量开课与录分校验](course-batch.md)说明教师粘贴、自查行号、教务跨学期复制与提交时的再次核对。
- [会话与账号恢复](account.md)说明一次性恢复码、生产浏览器入口和多实例限流。
- [验收脚本](../backend/tools/README.md)列出从空库、旧库、测试包到部署演练的复测命令。

## 按业务找代码

下表的脚本位于 [static](../backend/src/main/resources/static/)，Java 包位于 [com.example.sms](../backend/src/main/java/com/example/sms/)。[JUnit 测试](../backend/src/test/java/com/example/sms/)沿用业务包名，浏览器脚本放在 [tools](../backend/tools/)。

| 任务 | 网页入口 | 后端入口 | 重点回归 |
|---|---|---|---|
| 登录、导航、会话撤销 | `app.js`、`staff.js`、`daybook.js`、`api.js`、`enterprise.js` | [auth](../backend/src/main/java/com/example/sms/auth/) 的 AuthService、TokenStore、BrowserSession、AuthAttempts、AccountRecovery | BrowserSessionTest、AccountRecoveryTest、AuthApiTest、EnterpriseAuthApiTest、`enterprise_ui_test.py` |
| 教务开课、交接、通知 | `campus.js`、`campus-lists.js` | [campus](../backend/src/main/java/com/example/sms/campus/) 的 CampusOffice、CampusDashboard、CampusInbox | PortalPagingTest、CourseLifecycleTest、CampusApiTest、`campus_ui_test.py` |
| 建班、导入、转班 | `directory-tools.js`、`app.js` | [directory](../backend/src/main/java/com/example/sms/directory/) 的 ClassService、DirectoryOperationsService | DirectoryOperationsTest、`directory_flow_test.py` |
| 课程目录与封面 | `learning.js`、`course-art.js`、`cover-picker.js` | [course](../backend/src/main/java/com/example/sms/course/) 与[本地模型资源](../backend/src/main/resources/covers/) | CourseApiTest、CoverApiTest、`learning_ui_test.py` |
| 课表、考勤、选课与候补 | `schedule.js` | [schedule](../backend/src/main/java/com/example/sms/schedule/) 的 TimetableService、SlotFinder、AttendanceService、EnrollmentService、EnrollmentGuard | ScheduleApiTest、EnrollmentRulesTest、ScheduleConcurrencyTest、`schedule_ui_test.py`、`verify_mysql.py` |
| 教务申请、调停补课与预选 | `academic.js` | [schedule](../backend/src/main/java/com/example/sms/schedule/) 的 AcademicController、AcademicRequests、AcademicRules | AcademicWorkflowTest、`academic_ui_test.py` |
| 课次发布、自测、作业与回访 | `lessons.js`、`revisions.js` | [lessons](../backend/src/main/java/com/example/sms/lessons/) 的 LessonController、LessonAccess、LessonService、LessonStudy、LessonWork、LessonReflection | LessonFlowTest、`lessons_ui_test.py` |
| 学期成长档案与多端同步 | `growth.js`、`live.js`、`enterprise.js` | [LessonGrowth](../backend/src/main/java/com/example/sms/lessons/LessonGrowth.java) 与 [common](../backend/src/main/java/com/example/sms/common/) 的 LiveController、LiveUpdates | `lessons_ui_test.py`、`gradebook_e2e_test.py` |
| 成员、成绩暂存与公布 | `app.js`、`score-editor.js` | [workspace](../backend/src/main/java/com/example/sms/workspace/) 的 MemberService、ScoresheetService | WorkspaceApiTest、RosterIntegrityTest、`score_editor_ui_test.py`、`verify_member_race.py` |
| 看板、评语、导出和教学历史 | `gradebook.js`、`enterprise.js` | [gradebook](../backend/src/main/java/com/example/sms/gradebook/) 和 [audit](../backend/src/main/java/com/example/sms/audit/) | GradebookApiTest、GradeAuditApiTest、`gradebook_e2e_test.py` |
| 分项、复核、更正与学分 | `results.js` | [results](../backend/src/main/java/com/example/sms/results/) 的 ResultPublication、ReviewController、TranscriptService | ResultsApiTest、ResultsRaceTest、`results_ui_test.py` |
| 学生今日课历、课程与成绩 | `daybook.js`、`student-catalog.js`、`learning.js` | [student](../backend/src/main/java/com/example/sms/student/) 的 StudentSelfService，课历另读 CampusDashboard | StudentSelfApiTest、`workspace_ui_test.py`、`e2e_test.py` |

## 跟踪一次成绩变更

1. 教师在成绩册暂存修改行。页面提交已读的成绩单版本号，服务端在 [ScoresheetService](../backend/src/main/java/com/example/sms/workspace/ScoresheetService.java) 校验归属、锁定状态、成员与分数。分项计分班级从 [ComponentController](../backend/src/main/java/com/example/sms/results/ComponentController.java) 进入。
2. [ScoreMapper.xml](../backend/src/main/resources/mapper/ScoreMapper.xml) 按学号排序，统计已处理行和首个漏分位置。零分、缺考、缓考均算已处理。均分只包含有效分数。输入姓名或学号后按回车可跨页查询，选择「查全班」可将状态与分数段筛选应用于全班。
3. 公布前重新核对整班，网页带上复核时的版本。服务端拒绝缺少版本的公布请求（400）和已过期的版本（409）。学生查询由 [StudentMapper.xml](../backend/src/main/resources/mapper/StudentMapper.xml) 限制成绩与评语可见性，[StudentSelfService](../backend/src/main/java/com/example/sms/student/StudentSelfService.java) 组织公布状态、考试状态和时间。
4. 已公布的成绩走审批流程。检查 [ReviewController](../backend/src/main/java/com/example/sms/results/ReviewController.java) 的复核和版本判断，再核对成绩单、学分与审计记录。

## 运行环境与数据边界

| 场景 | 配置与数据 | 生命周期 |
|---|---|---|
| 本机演示和 H2 验收 | [demo.py](../backend/tools/demo.py) 或 [local_test_server.py](../backend/tools/local_test_server.py) 显式加载[测试资源](../backend/src/test/resources/) | 独立内存库，进程结束后清空 |
| 普通 H2 | [application-h2.yml](../backend/src/main/resources/application-h2.yml) 和 [schema.sql](../backend/src/main/resources/db/h2/schema.sql) | 仅建表，默认无教学账号 |
| 独立 MySQL 教学库 | [sql](../backend/sql/) 的建表、种子、索引脚本，使用[默认配置](../backend/src/main/resources/application.yml) | 手工导入后持久化，限新建教学库 |
| 生产 MySQL | [prod 配置](../backend/src/main/resources/application-prod.yml)、[Flyway](../backend/src/main/resources/db/migration/)、[离线管理工具](../deploy/database_admin.py) | 保留业务记录，首位账号需引导。升级与回滚按运行手册执行 |
| MySQL 自动验证 | [verify_mysql.py](../backend/tools/verify_mysql.py) 用 Docker 新建实例，分库验证生产迁移和教学业务 | 随机回环端口，默认清理本轮容器和匿名卷 |

[common](../backend/src/main/java/com/example/sms/common/) 统一错误、时间、请求 ID 和发号，[config](../backend/src/main/java/com/example/sms/config/) 配置拦截器与跨域。[domain](../backend/src/main/java/com/example/sms/domain/) 存放持久化对象和查询行。[Mapper 接口](../backend/src/main/java/com/example/sms/mapper/) 对应 [XML](../backend/src/main/resources/mapper/)，教务、排课和成绩审批也直接使用 JdbcTemplate。查 SQL 时两处都要看。

## 文件放在哪里

[首页](../README.md)提供启动方式。[TODO](../TODO.md)记录未完成事项与验收条件，[Sprint](../SPRINT.md)记录版本和交接进度。按轮次找复测材料可从[交付索引](../02-交付报告/课程资料与交付索引.md#历轮验收)进入。

| 目录 | 放置内容 |
|---|---|
| [backend](../backend/) | 应用、测试、SQL 和工具。构建、原始日志、批量截图写到忽略目录 `backend/target/` |
| [deploy](../deploy/) 与 [.github](../.github/workflows/verify.yml) | 离线管理、[Compose 示例](../deploy/examples/README.md)与持续集成工作流 |
| [01-需求与设计](../01-需求与设计/) | 原始附件、页面设计、草图与早期模拟数据 |
| [02-交付报告](../02-交付报告/) | 实验报告、部署手册、演示与分版本验收。历史数据对应各报告注明的构建 |
| [03-分析与审计](../03-分析与审计/README.md) | 设计依据、评审、研究与历史审计 |
| [04-规划与待定](../04-规划与待定/) | 教学计划、选题、[待确认规则](../04-规划与待定/待确认问题清单.md) |
| [docs/history](history/2026-12-24/SPRINT.md) | 整理前的迭代记录和[原始待办](history/2026-12-24/TODO.md)，按归档日期保存 |
| [docs/superpowers](superpowers/) | 历史设计说明和实施计划 |
| [vendor](../vendor/) | 设计与演示参考工具，保留原许可，不参与应用打包 |

变更 API 后重跑 `verify_routes.py`。变更表结构时同步核对两份完整 schema 和增量迁移。更新测试、图片或说明后运行 `python -X utf8 tools/run_all_tests.py --static-only`（在 `backend/` 下）。验收结论在交付报告中记录被测包摘要、环境与范围。


### 本机构建与交付文件

- `backend/target/` 由 Maven 和验收工具共用。演示程序可能仍在使用其中的 JAR。本地验收用的独立 Git 仓库、数据库和复测日志也可能在这里。运行 `mvn clean` 前先核对进程与需要保留的文件。
- `02-交付报告/本机交付/` 用于已核验的本机副本，Git 忽略此目录。版本归属按对应的 `SHA256SUMS.txt` 核对。受测应用的摘要见[第 37 轮复建记录](../02-交付报告/2026-12-23-迭代验收/第三十七轮/README.md)。
- `02-交付报告/2026-12-23-迭代验收/` 的轮次之间存在校验依赖。新一次验收另建目录，保留原来的文件名、内容和相对路径。
