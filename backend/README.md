# 学序 Folio · 学生管理系统后端与前端

[项目首页](../README.md) · [工程导航](../docs/README.md) · [验收工具](tools/README.md) · [部署运行手册](../02-交付报告/企业部署运行手册.md)

基础流程对应[系统页面设计详情](../01-需求与设计/系统页面设计详情/README.md)。[设计依据](../03-分析与审计/期末成绩册设计依据.md)区分原始需求与后续扩展。下文命令均从 `backend/` 执行。

## 一 这是什么

一份可编译、可运行的 Spring Boot 学生管理系统，包含教务中心、教师教学工作区与学生自助端。

| 项 | 内容 |
|---|---|
| 技术栈 | Java 17 · Spring Boot 3.5.16 · MyBatis Starter 3.0.5 · MySQL 8（另带 H2 免安装模式） |
| 覆盖页面 | 教务中心、校园服务、登录、学生注册、教师看板、课程目录与总览、班级与学生目录、课程工作台、学生课程与单课成绩详情、个人成绩单、账号安全、教学历史 |
| 接口 | **103** 个映射方法，按 HTTP 方法与路径去重共 104 项（§四） |
| 数据表 | 47 张应用表，含 V8 的教务业务表、V9 的选课记录与 V10 的课次学习表及 V11 的回访与更新记录。V12 将 `campus_log.details` 扩至 4096 字符，V13 新增排课日志引用表 `schedule_log_ref`。V14 在 MySQL 的申请表增加日期查询索引。V15 为新补课申请保留提交时的课程名与代码。生产另计 Flyway history |
| 前端 | 原生 JS/CSS，免构建；校园图随应用打包，无 CDN 依赖 |
| 自测 | 见第九节的用例清单、[验证命令](tools/README.md)、[版本验收](../02-交付报告/课次学习验收-2026-12-20/README.md)与[历史并发基线](../02-交付报告/选课并发优化-2026-12-15/README.md) |

**前端已包含**，浏览器打开 <http://127.0.0.1:8080/> 即为可交互原型：登录 →（教务）教务概览／班级目录／学期与开课／成绩审批，（教师）看板／我的课程／课程工作台（课程总览 + 成绩录入 + 成员管理）；（学生）登录进入成绩页，可切换到今日课历、课程和服务。
设计稿里的 `优化页面/*.html` 是视觉稿，本工程按 `页面设计规范.md` 的骨架/组件规则重新实现，代码见 [static](src/main/resources/static/)。桌面使用顶部主导航，窄屏切换到底部导航。教师在「山河讲堂」内切换看板、课程、班级、校园服务和历史。教务员在「山河教务」内直接进入排课和审批，其他入口集中在「全部教务」。头像通往账号与安全，Ctrl / ⌘ K 打开快捷操作。

---

## 二 本地启动

### 方式 A：H2 内存库（不用装 MySQL，推荐先跑通）

```bash
python -X utf8 tools/demo.py
```

需要 Python 3.10+、JDK 17 和 Maven。启动器读取本机 Maven 或 SMS_MVN，在 `target/demo/` 构建并启动独立内存库。教学数据、登录选项和示例账号来自 `src/test/resources/`，服务只监听本机，重启复位。正常 `h2` 配置只建表，关闭演示、注册和 H2 控制台。

### 方式 B：独立 MySQL 教学库

```bash
# 1. 建库
mysql -u root -p -e "CREATE DATABASE sms DEFAULT CHARSET utf8mb4;"

# 2. 建表 + 灌数据（顺序导入）
# ⚠️ 必须加 --default-character-set=utf8mb4，否则中文会变成乱码
#    （不指定的话客户端按 latin1 发送，UTF-8 字节被二次编码，HEX 会变成 C3A6C29D…）
mysql -u root -p --default-character-set=utf8mb4 sms < sql/01-schema.sql
mysql -u root -p --default-character-set=utf8mb4 sms < sql/02-data.sql
mysql -u root -p sms < sql/03-indexes-mysql.sql   # 可选：二级索引
# 只有"导入历史数据"时才需要下面这步：把发号表对齐到现有最大编号
# mysql -u root -p sms < sql/04-sync-id-seq.sql

# 3. 在本地设置 SPRING_DATASOURCE_URL、SPRING_DATASOURCE_USERNAME、SPRING_DATASOURCE_PASSWORD，然后
mvn spring-boot:run
```

以上 `<` 为 Bash / cmd 输入重定向；PowerShell 用户可在 `backend/` 启动 `mysql -u root -p --default-character-set=utf8mb4 sms`，再在 mysql 提示符依次执行 `SOURCE sql/01-schema.sql;`、`SOURCE sql/02-data.sql;`、`SOURCE sql/03-indexes-mysql.sql;`。

**已有 MySQL 数据库**。先备份并停止旧服务，已有 Flyway 历史的库先核对历史、只迁移待执行版本。仅原始十表且没有 Flyway 历史的库按[企业部署运行手册](../02-交付报告/企业部署运行手册.md)执行显式 `baseline 1`、`migrate`、离线 `passwords --dry-run` / `--execute`，验证后再启动 `prod`。`01-schema.sql` 仅是完整演示建表脚本，不能替代旧库增量迁移。**不要对已有库重跑种子文件 `02-data.sql`**。生产空库由 Flyway 执行 V1 至 V15，不导入演示账号；首位教务员用 `deploy/database_admin.py init-admin` 创建，口令通过隐藏输入或秘密环境变量提供。

**已有演示库的升级**。以下步骤只适用于无 Flyway 历史、表结构和索引与对应旧版教学脚本完全相符的 MySQL 演示库。停写、备份、恢复到隔离副本后操作。升级失败时停止切换并从备份重建副本，勿套用十表基线或重复执行。

1. 若副本有 46 张业务表、无 `schedule_log_ref` 且 `campus_log.details` 容量为 4096 字符，在副本上用 UTF-8 客户端执行一次 [V13](src/main/resources/db/migration/V13__schedule_log_refs.sql)。核对表数已达 47，原日志和样本内容未变，按课次号和申请号能查到创建记录。
2. 已符合 V13 的 47 表副本，若 `academic_request` 还没有 `idx_approval_day`，在副本上执行一次 [V14](src/main/resources/db/migration/V14__approval_day_index.sql)。核对索引、申请总数和原文，用已知课日验证单次补课、连续多周及未命中。核对完成后再执行下一步。
3. 已符合 V14 的副本执行一次 [V15](src/main/resources/db/migration/V15__submitted_course.sql)。确认原申请数量与内容未变，两个新增字段为空。核对新申请的提交时名称、课程代码和按日期查档结果后再切换演示实例，保留原备份。

### 打开方式

用 IntelliJ IDEA 打开 `backend/` 即可识别 Maven 工程。使用已验收的 JAR 启动 H2 教学实例时，启动器会从本工程测试目录加载样例数据。直接执行 `java -jar` 使用默认 MySQL 配置。

```bash
python -X utf8 tools/demo.py --jar target/verification/student-management-system-1.0.0.jar
```

### 账号（仅本机虚构教学数据）

| 角色 | 登录名 | 口令 |
|---|---|---|
| 教务员 | `admin01` | `123456` |
| 教师（李明） | `teacher01` | `123456` |
| 教师（王芳，用于验证越权） | `teacher02` | `123456` |
| 学生（张伟） | `s2026010101` | `123456` |

浏览器使用同源 HttpOnly 会话 Cookie，发送 `X-SMS-Client: browser`，并在写请求附上 `GET /api/me` 响应头提供的 `X-CSRF-Token`。生产网站须使用 HTTPS。命令行客户端仍可使用 `Authorization: Bearer <token>`。

演示快捷入口和自助注册由本机教学启动器显式启用。生产 `prod` 默认关闭两者；新建口令为 15–128 个 Unicode 字符，允许空格，数据库使用 Argon2id。会话仅存 token 摘要，空闲 120 分钟、绝对 12 小时到期，重启应用后仍保留；页面「账号与安全」可撤销会话或修改口令。

---

## 三 目录结构

[工程导航](../docs/README.md)按业务关联 Java 包、页面脚本、测试和数据库。应用与测试分开打包，生产镜像的构建输入见 [Dockerfile](Dockerfile) 和 [.dockerignore](.dockerignore)。

| 目录 | 维护内容 |
|---|---|
| [src/main/java](src/main/java/com/example/sms/) | 认证、教务、排课、名册、成绩、审计与学生自助 |
| [src/main/resources](src/main/resources/) | 配置、MyBatis XML、H2 建表、Flyway 迁移、封面模型与前端 |
| [src/test](src/test/) | JUnit、测试配置、教学样例与演示账号 |
| [sql](sql/) | 独立教学库脚本及历史数据发号器核对脚本 |
| [tools](tools/README.md) | 构建验证、端到端流程、接口回查、性能与截图 |
| `target/` | 本机构建和验证产物，不提交到 Git |

学生页面从 [daybook.js](src/main/resources/static/daybook.js) 进入导航、今日课历、成绩提醒和服务目录。[student-catalog.js](src/main/resources/static/student-catalog.js) 处理书封、成绩列表与筛选。[daybook.css](src/main/resources/static/daybook.css) 定义课历、单册阅读和移动导航。

## 四 接口清单（103 个映射方法，104 项方法与路径组合）

[课次学习、成长档案和同步的 9 个接口与权限边界](../docs/lessons.md)覆盖课程课次目录、读取和编辑课次、答题与折角、回访与抚平、学期档案、作业版本对比和跨端更新。

[教务申请与抽签操作](../docs/academic.md)使用以下接口。路径均相对 `/api`。

| 方法 | 路径 | 用途 |
|---|---|---|
| GET | `/academic` | 按身份查看申请、规则和预选信息 |
| PUT | `/academic/policies` | 保存学期及班级规则 |
| POST | `/academic/requests` | 提交缓考、超限、冲突、复核、调停补课申请 |
| POST | `/academic/requests/{id}/decision` | 初审、终审、驳回、本人撤回 |
| POST | `/academic/lotteries` | 开启指定教学班预选 |
| PUT | `/academic/lotteries/{course}/entry` | 参加或撤销预选 |
| POST | `/academic/lotteries/{course}/draw` | 截止并抽签 |
| DELETE | `/campus/programs/{classId}` | 校验当前院系、专业与年级后解除专业归属 |

新增或调整的入口如下。

| 方法 | 路径 | 验证重点 |
|---|---|---|
| PUT | `/api/teacher/courses/{courseId}` | 教师修改空课，提交原代码与名称以核对并发修改 |
| PUT | `/api/campus/offerings/{id}` | 教务维护课程、容量和选退课日期，核对主讲人与版本，释放名额时按票号递补 |
| GET | `/api/campus/notices` | `q`、`unreadOnly`、`page`、`size` 联查。默认 25 条，未读数独立统计 |
| GET | `/api/campus/directory` | 学籍按学号分页，默认 50 条，单页最多 100 条 |
| GET | `/api/campus/overview` | 教务按学期、课程与异常类别筛选，按页查课程和异常，全局合计独立计算 |
| GET | `/api/campus/history` | 教务按记录日期、关键词与页码查操作和转班历史 |
| POST | `/api/teacher/courses/batch/preview`、`/api/teacher/courses/batch` | 教师批量建课，逐行预览和整批提交 |
| GET | `/api/campus/offerings/batch/sources` | 教务按原学期查参考课程 |
| POST | `/api/campus/offerings/batch/preview`、`/api/campus/offerings/batch` | 教务批量开课和跨学期复制，提交时重查版本 |
| POST | `/api/auth/assisted-recovery` | 教务核验后发放 15 分钟内有效的一次性恢复码 |
| GET | `/api/schedule/clock` | 登录后读取学校日期和时间。响应禁止缓存，供首次多周送审与重提使用 |
| GET | `/api/schedule/enroll` | 按学期、关键字和页码读取教学班，默认 20 条 |
| GET | `/api/schedule/enroll/{courseId}/sessions` | 仅取指定教学班的时间与教室 |
| POST | `/api/auth/recovery-code` | 核对当前口令后生成一次性恢复码 |
| POST | `/api/auth/recover` | 登录名、恢复码与新口令。成功后注销该账号的所有会话 |

当前版本的接口回查见[版本验收](../02-交付报告/课次学习验收-2026-12-20/README.md#验收范围)。12 月 16 日的明细保留在 [H2 实测](../02-交付报告/待办验收-2026-12-16/H2接口.md)和[MySQL 实测](../02-交付报告/待办验收-2026-12-16/MySQL接口.md)。批量加入成员的两种 URL 共用一个方法。每次验收在独立的回环地址启动被测包，读取该进程的 Spring MVC 应用映射，并校验正常业务请求和写入后的回查。下面的命令在 `backend` 下、全量构建完成后运行。

```powershell
python tools/verify_routes.py --jar target/verification/student-management-system-1.0.0.jar --output target/verification/routes.md
```

`POST /api/schedule/suggestions` 接收 `slot`（`courseId`、`roomId`、`date`、`start`、`end`）和 `weeks`（1 至 52 周，末次须在同一学期内）。调课还需原 `sessionId`、`version`，只能查一周。返回原时段从 1 起算的冲突周 `conflictWeeks`、原教室容量提示 `roomTooSmall` 和可用起点数 `availableStarts`。候选保持时长和星期，单次查询生成三组结果，每组最多三项。采用只回填表单，保存时在事务内重查冲突。

| 字段 | 排序依据 |
|---|---|
| `choices` | 时间偏移绝对值最小，同距离先推后。同一起点优先原教室，其次选满足容量的较小教室 |
| `spread` | 界面默认。保留最近可行项，最大化各时段覆盖的不同分钟数，再最小化总偏移 |
| `sameRoom` | 严格限于原教室，按时间偏移排序。空列表表示在搜索范围内没有符合要求的方案 |

`GET /api/results/changes/{id}/impact` 只允许教务员预览待审申请。返回申请 ID、班级成绩单版本以及同代码课程的 `before` 和 `after`，含有效学期、状态、分数、已获学分和单科绩点。预览不生成存档。这里的版本与学生学期成绩单的存档序号分别计数。

网页批准时把整份预览作为 `preview` 发给 `POST /api/results/changes/{id}/decision`。服务端在事务中用实际申请重新计算，跨学期学分依据或版本变化返回 409，需重新核对。批准必须带预览。旧客户端迁移时，先调用同一申请的 GET /api/results/changes/{id}/impact，展示当前版本与前后变化。教务核对后，将完整对象作为 preview 与 approve、decision 一起提交。缺失、空值或已过期时返回 409 RESULT_CONFLICT，保留意见并重新核对，不可自动获取后直接重试。驳回不要求预览。驳回不增加成绩单版本。进度按同代码最近一次通过计学分，没有通过记录时展示最近已公布的分数或考试状态。该学期考次见 `terms[].courses[].state`，学分认定见 `progress.subjects[].status`。每门课的 `earned` 与 `credits` 分别对应已获和计划学分，供审批预览和进度汇总共用。

成绩单响应的 `componentMode` 标识总分是否由分项计算。启用后用 `PUT /api/results/weights/{sheetId}` 暂存，普通总分写入返回 409。录入完整度与有效成绩人数分开计算，`examState` 的 `ABSENT`、`DEFERRED` 分别对应缺考、缓考。补考生效后按数值统计。班级 CSV 在原有五列后追加「状态」列。公布校验返回的未录入行带从 1 开始的 `position`，与按学号排序的成绩册一致。

### 课程封面

| 接口 | 用途 |
|---|---|
| `POST /api/course-covers/suggest` | 教师和教务用 `name` 取本地语义候选。模型关闭或忙时返回 `available=false`，不会影响建课。 |
| `PUT /api/teacher/courses/{courseId}/cover` | 任课教师提交 `coverKey` 与 `coverRevision`。修改冲突返回 409，需重新加载。 |

### 教务、排课与成绩流程（36 个映射）

教务从课程表、考试安排或已批准补课单进入「查创建记录」。沿用教务历史接口，分别以 `kind=creationSession` 或 `kind=creationApplication` 携带完整编号。列表查询和页面路由数未变化。

| 前缀 | 职责 | 接口定义 |
|---|---|---|
| `/api/campus` | 学期、教师、学籍、交接、通知和异常 | [CampusController](src/main/java/com/example/sms/campus/CampusController.java) |
| `/api/schedule` | 教室、课表、跨周空档建议、考勤、排考、选退课和候补 | [ScheduleController](src/main/java/com/example/sms/schedule/ScheduleController.java) |
| `/api/results` | 成绩复核、更正、分项权重、重修、学分和成绩单 | [成绩模块各控制器](src/main/java/com/example/sms/results/) |

演示和验证见[三端教务验收](../02-交付报告/三端教务验收/README.md)。以下按需求编号列出其余 34 个映射，E1-2 和 E2-1 共用一个方法。

| 编号 | 方法 | 路径 | 职责 | 实现位置 |
|---|---|---|---|---|
| E1-1 | POST | `/api/auth/login` | 按凭据判断身份，返回角色与落点 | `AuthController.login` |
| E1-2 | GET | `/api/me` | 当前会话身份（会话失效 → 401） | `AuthController.me` |
| **E1-3** | POST | `/api/auth/register` | **学生自助注册**：学号+姓名须匹配教师名单，注册即登录（返回 token） | `AuthController.register` |
| E2-1 | GET | `/api/me` | 同上，额外下发 `navigation[]` | 同上 |
| E3-1 | GET | `/api/teacher/courses` | 本人课程列表 + 三项统计 | `CourseController.list` |
| E3-2 | POST | `/api/teacher/courses` | 新建课程（归属自动记当前教师） | `CourseController.create` |
| E3-3 | DELETE | `/api/teacher/courses/{courseId}` | 删除课程（成员数必须 0） | `CourseController.delete` |
| E4-1 | GET | `/api/classes` | 共享班级列表 | `ClassController.list` |
| E4-2 | POST | `/api/classes` | 新建班级（名称全局唯一） | `ClassController.create` |
| E4-3 | PATCH | `/api/classes/{classId}` | 重命名（不改 classId） | `ClassController.rename` |
| E4-4 | DELETE | `/api/classes/{classId}` | 删除班级（BR06） | `ClassController.delete` |
| E4-5 | GET | `/api/classes/{classId}/students` | 该班学生（搜索 + 分页）；响应含 `registered` 标记（false = 已建档但学生还没注册） | `ClassController.students` |
| E4-6 | POST | `/api/student-accounts` | 添加学生建账号（原子；`dryRun` 预览） | `StudentController.create` |
| E4-7 | DELETE | `/api/students/{studentId}` | 删除学生（BR06） | `StudentController.delete` |
| D1 | POST | `/api/student-accounts/import` | 教师或教务员批量建档，最多 100 人，支持 dryRun 预览与整批提交 | `StudentController.importStudents` |
| D2 | PATCH | `/api/students/{studentId}/class` | 教师或教务员转班，校验 classId 和 expectedClassId，保留历史成绩与班级快照 | `StudentController.transferStudent` |
| E5-1 | GET | `/api/teacher/courses/{courseId}/members` | 成员（按加入时班级分组） | `WorkspaceController.members` |
| E5-2 | POST | `/api/teacher/courses/{courseId}/members:bulk` | 按班批量加入（`dryRun` 预览，提交必须回传 `preview`） | `WorkspaceController.addBulk` |
| E5-3 | POST | `/api/teacher/courses/{courseId}/members` | 单人加入 | `WorkspaceController.addOne` |
| E5-4 | DELETE | `/api/teacher/courses/{courseId}/members/{studentId}` | 按课程、成绩单顺序加锁。有草稿或已锁定时拒绝移除，移除时一并清理空分数行 | `WorkspaceController.removeMember` |
| E5-5 | GET | `/api/teacher/courses/{courseId}/scoresheets/{groupId}` | 成绩单 | `WorkspaceController.scoresheet` |
| E5-6 | PUT | `/api/teacher/courses/{courseId}/scoresheets/{groupId}` | 校验整张版本。基础教学校验全班，只改有变化的行。扩展模式可按行提交 | `WorkspaceController.saveDraft` |
| E5-7 | POST | `/api/teacher/courses/{courseId}/scoresheets/{groupId}/confirm` | 必须提交 `?version=N`。缺少版本返回 400，版本过期返回 409。 | `WorkspaceController.confirm` |
| E6-1 | GET | `/api/student/me` | 学生身份与当前班级 | `StudentSelfController.me` |
| E6-2 | GET | `/api/student/courses` | 本人全部课程与成绩（可 `?status=`） | `StudentSelfController.courses` |
| — | POST | `/api/auth/logout` | 退出（设计稿未列，外壳需要；BR14） | `AuthController.logout` |
| G1 | GET | `/api/teacher/gradebook` | 本人课程各分组的录入进度、总分与分段人数；无成员课程也返回 | `GradebookController.board` |
| G2 | GET | `/api/teacher/courses/{courseId}/scoresheets/{groupId}/export` | 本班所有已公布分数（跨页 CSV，UTF-8 BOM）；草稿返回 409 | `GradebookController.export` |
| G3 | PUT | `/api/teacher/courses/{courseId}/scoresheets/{groupId}/feedback/{studentId}` | `{note, version}`，首次传 0；仅已公布分数可写，版本冲突 409 | `GradebookController.feedback` |
| A1 | GET | `/api/auth/options` | 演示/注册开关及统一口令长度策略 | `AuthController.options` |
| A2 | GET | `/api/auth/sessions` | 本人有效会话，标识当前会话 | `AuthController.sessions` |
| A3 | DELETE | `/api/auth/sessions/{sessionId}` | 撤销本人指定会话 | `AuthController.revokeSession` |
| A4 | POST | `/api/auth/sessions/revoke-others` | 撤销除当前以外的本人会话 | `AuthController.revokeOthers` |
| A5 | PUT | `/api/auth/password` | 验证当前口令、更新摘要并撤销全部会话 | `AuthController.changePassword` |
| A6 | GET | `/api/teacher/audit` | 本人课程教学历史，按课程/动作/关键字筛选与分页 | `GradeAuditController.list` |

> `members:bulk` 同时接受 `/members/bulk`，避免个别容器对路径冒号的兼容问题。

成员页读取的 `courseVersion` 用作预览及单人加入的 `expectedCourseVersion`。整班加入先传 `classId` 和 `dryRun: true`，确认时传同一班级、`dryRun: false` 和预览响应里的完整 `preview` 对象。后端锁定课程、班级及学生后复核整份名单和待加入集合，并重新检查人数限制、候补和锁定规则。预览返回前三人样例 `sample` 和全班 `roster`，含学号、姓名、加入状态。同一对话框内重新预览会标出名单变动，切换班级后清空对比。整班已加入时重复确认返回新增 0 人。

缺少预览时返回 409 `PREVIEW_REQUIRED`，名单已变返回 409 `ROSTER_CHANGED`，须重新预览。课程已变返回 409 `OFFERING_CHANGED`，须先刷新课程。已修改过的开课也拒绝未带版本的单人加入。

数据库连接中断时，请求可能返回 503 `SERVICE_UNAVAILABLE`。写操作的响应中断时，结果不确定。连接恢复后应先刷新核对名单或审批记录，避免直接重发。
>
> 另有两处**搜索/分页参数**（设计稿在 mock 里体现、契约里未单列）：
> `?q=` 用于班级学生与成绩单搜索，`?page=&pageSize=` 用于分页。

E5-5 支持 `q` 与 `filter` 联用，筛选先于分页。可选 `all`、`missing`、`failed`、`from60`、`from70`、`from85`、`ABSENT`、`DEFERRED`。页面实时过滤当前页，按回车或「查全班」查全部已暂存记录。修改中的草稿需先保存。`classTotal` 和 `classRecorded` 始终按整班计算。

E5-5 返回当前查询范围的 `total`、已处理人数 `recorded`，全班有漏分时返回未筛选名单中从 1 起算的 `firstMissingPage`。传入非空搜索词时 `matchedOf` 是全班人数。E6-2 只向学生展示已公布记录的 `confirmedAt`，未公布时不下发草稿分数和评语。

---

## 五 设计与代码的对应

| 设计稿 | 读什么 | 落到代码 |
|---|---|---|
| `mock/_seed.json` | 实体字段、`globalRules` | `sql/02-data.sql`、`domain/*` |
| `mock/P1—P6-*.json` | 22 个端点与 fixtures（含错误形状） | `common/GlobalExceptionHandler`、各 Service 的异常分支 |
| `pages/00-应用外壳.md` | 导航由服务端下发 | `AuthService.navigationOf` |
| `pages/03-我的课程.md` | 三项统计口径 | `CourseMapper.xml` 的 `statCols` |
| `pages/04-班级与学生目录.md` | 账号原子性、一次性凭据 | `StudentAccountService` |
| `pages/05-课程工作台.md` | 版本号、锁定、分数校验 | `ScoresheetService` |
| `pages/06-我的课程与成绩.md` | 未公布不得泄露草稿 | `StudentSelfService.courses` |
| `pages/07-横切规则.md` | 权限矩阵、三态、六组不许合并 | `AuthInterceptor`、`AuthContext` |

---

## 六 业务规则落地表

| 规则 | 要求 | 代码位置 |
|---|---|---|
| **BR01** | 身份由服务器判定，不接受页面自称 | `AuthService.login`（按凭据查库定角色） |
| **BR02** | 教师只见本人课程；学生只见本人数据；越权 403 且响应体无业务数据 | `CourseService.requireOwnedCourse`、`AuthContext.forbidden` |
| **BR04** | 账号与档案一起成功或一起失败；凭据只显示一次 | `StudentAccountService.create`（`@Transactional`，`showOnce`） |
| **BR05** | 加入时班级分组是快照，转班不变 | `course_group.class_name_snapshot`、`course_member.joined_class_name` |
| **BR06** | 三类删除的拒绝条件 | `CourseService.delete`、`ClassService.delete`、`StudentAccountService.delete` |
| **BR07** | 无教学记录时可修改基础信息，已有教学记录保留名称与科目代码 | [教师与教务编辑规则](../docs/courses.md) |
| **BR08** | 分数为 0 时计入分数统计。分数为空时，缺考和缓考计入录入进度，其他情况仍待补录 | `ScoreMapper.effectiveExamState`、`ScoreEditor` |
| **BR10** | 公布锁定原成绩单，重复确认只生效一次。补录、更正、补考与重修另行申请，经教务审批后生效 | `ScoresheetService.confirm`、`ScoresheetMapper.confirmIfDraft`、`ReviewController.decide` |
| **BR11/BR15** | 未公布不下发草稿；未公布 ≠ 未通过 | `StudentSelfService.courses`（未公布时 `score`/`passStatus` 置 null） |
| **BR12** | 并发冲突并列双方的值，不自动重试/覆盖；**版本递增本身就是闸门**（`UPDATE … WHERE version = ?`，抢不到就放弃） | `ScoresheetService.saveDraft` + `ScoresheetMapper.increaseVersionIfMatch`，用 `tools/concurrency_probe.py` 验证 |
| **BR13** | 三项统计口径（含草稿，未录入不计不及格） | `CourseMapper.xml` |
| **BR14** | 退出只撤销当前会话，改密或成功找回会撤销该账号全部会话 | `TokenStore.revoke`、`AuthService.changePassword` |

---

### 成绩公布和分项暂存

在旧库导入前后分别执行[只读名册核查](sql/check_grade_rosters.sql)（MySQL 8，V3 及以上）。按课程与加入时的班级快照核对分组，学生后来转班不会改变原成绩单。`NO_SHEET` 表示入课快照没有对应成绩单，`detached_grades` 是已存总分或分项记录中无法匹配本组成员的人数。核实原始选课凭证后再修复关联。已公布的历史异常由教务走补录或更正审批。

教师工作台 `classTotal` 包含按分组编号或入课快照关联到本班的成员，分页 `total` 只计能正常显示且匹配筛选的记录。空名单、缺档、成员归属错误或成绩失去对应成员时显示 `rosterIssue`。服务端在课程和成绩单锁内再次核对。异常时阻止公布、全班分项替换和移除成员，返回 409 `ROSTER_INCOMPLETE`。普通分数仍可按有效成员逐人暂存，修复后仍须补齐缺分。

提交 `PUT /api/results/weights/{sheetId}` 时，正常考试的正权重分项和已有值的分项均需逐行提交。零分是有效值，零权重也要保留已存成绩。主动清空使用 JSON `null`。缺少必传字段、空字符串或字符串 `"null"` 会导致整批返回 400，不更新分项、总分、版本和审计。缺考、缓考可省略从未录入的分项。

### 选退课确认与追溯

学生从选课列表读取当前教学班的 `rosterVersion`。选课、退课、取消候补提交 `expectedRosterVersion`，换班还要传 `expectedSourceRosterVersion` 和目标班本次看到的开课版本、科目代码、教师编号。教师移除成员同样使用名单中该学生的版本。版本按字符串原样传递，遇到 HTTP 409 和 `ROSTER_CHANGED` 时刷新核对，不自动重试。即使同一人退课又加入、候补取消又排队，旧确认也会失效。整班加入的预览包含每名在班学生的变更版本。

新页面总是带版本。旧客户端仍能直接发起普通选课，省略版本的退课或取消只在该类关系没有退出或替换历史时兼容。已有数据从版本 0 开始，客户端升级前先刷新页面。不要清空 `roster_event`，它同时用来判断确认是否过期。

教务员在「教务操作记录」选择「选课与候补」，可按课程编号、学生编号、触发人编号、操作代码或请求号检索。点「同次操作」核对退课和递补。接口为 `GET /api/campus/history?kind=roster`，仅教务员可用。记录与名单在同一事务写入，失败回滚不产生成功记录。无请求上下文的后台任务由系统身份记录。

### 自助选课的锁顺序

普通选课 `POST /api/schedule/enroll/{courseId}` 在 READ COMMITTED 事务里执行。MySQL 8.4 先共享锁定 `campus_mutex` 的单行，再独占锁定目标 `course` 行。其他学生可同时选择另一门课。同一课程的容量、教室上限、名单和票序在该课程行保护下检查。H2 沿用校园独占锁。

[换平行班](../docs/courses.md#学生换平行班)通过同一路径提交原班及两位已确认的教师编号。换班先独占校园锁，再锁课程，核对原班、科目、学分、教师和期限。退出原班、加入目标班、原班递补均处在同一事务。目标班已有合格候补优先，换班失败时撤销本次名册、请假、票号和通知变动。

开放日检查沿用单课录取锁，每班独立提交。默认每轮结束后等待 60 秒，跨实例通过加锁后的名额和票号复查防止重复录取。调额、改期、已阻塞票及历史账号的处理详见[开课规则](../docs/courses.md#选退课日期)。

校验资格前锁定申请人的 `student` 行，随后检查班级成绩单、同学期同代码课程和课表冲突。同一学生同时选择两门课时，后持锁的事务会看到先提交的名单。若有空位且存在活跃候补，先按学生 ID 的固定顺序锁定本次申请人和候补人，再按票号递补。无候补时直接加入，有名额限制且已满时仅保留一张有效候补票。

排课、退课、教师增删成员、手工递补等写操作仍需独占校园锁。`MemberService.admitUnderLock` 要求已有事务且调用方已持锁，避免在选课中把共享锁升级为独占锁。新增写入口须沿用相同顺序。窗口及请假归档需要 V5 和 V7。

## 七 数据模型要点

- `auth_session` 只保存 SHA-256 token 校验值，公开会话 ID 与秘密 token 分离；失效、撤销与改密的敏感写入在账号锁内复核会话。
- `grade_audit_event` 在成绩或评语业务事务中写入前后值、操作者/对象快照、版本、时间及请求 ID；教师查询再次校验课程归属。该表是应用追溯记录，不具有独立于数据库管理员的防篡改保证。

- 课程、学生等业务 ID 用字符串。成员和分数使用联合主键，候补按自增的 `ticket` 排序。
- **时间对外带时区偏移**：库里存 `DATETIME`，DTO 转 `OffsetDateTime`，输出 `2026-09-27T15:42:00+08:00`。
- `score` 可为数值（含 `0`）或 `NULL`。空分还要看 `result_component.exam_state` 区分未录入、缺考和缓考。对学生可见性取决于 `scoresheet.status`。
- **`course_group` 与 `scoresheet` 一对一**：分组是快照，成绩单挂在分组上。
- 分数 `DECIMAL(4,1)`：天然限制一位小数，服务端仍做 `0—100 且最多一位小数` 校验（三处都拦）。

---

## 八 Folio 前端（可交互）

补课查档参数 `approvedQuery` 按 Unicode 码点计数，去掉首尾空白后限 120 个，文字模式的 # 计入长度。从旧摘要识别申请时课名时，复用建课的 100 码点约束。格式无法唯一识别时不推断旧名称。申请和决定由 `AcademicRequests` 管理事务，先锁校园互斥行再读取业务记录，通知、课次和审计写入共同提交。直接调用服务仍须提供认证身份和审计请求号。

课表查询 `POST /api/schedule/suggestions` 的 `roomTimeline`、`availableStarts` 和共同方案仍按原起点每隔 15 分钟取样。教室容纳得下、某周无可用常规起点时，`minuteFallback` 返回该周最近的分钟起点，等距时保留两项。每项只含 `week`、`start`、`end`，沿用原教室、原时长、同一天和前后 180 分钟的边界。分周安排优先保留常规候选，在等距选项中尽量减少换时。有常规时段的周不查找更近的非整格起点。回填后仍需确认，保存时重新校验冲突。教务申请中的重提入口仍按常规间隔查找。

教务申请中，同教室、相同起止时间、连续周的已驳回补课单可以选「只往后找 6 小时」。只在原教室内按 15 分钟间隔向后查找。临近午夜会缩短范围。原课结束后距午夜不足以再推迟 15 分钟时不显示该入口。时间建议用一次原有时段查询取得，另用带教学班版本的整单预览核实。无解时仍核对原申请，版本失效须先回课表。提交前再次读取学校时间，待教务批准才写入课表。原「核对后重提」保留前后三小时的查询。

试用记录可用 `python -B -X utf8 tools/weekly_trial.py --review --out 记录目录` 复算。按[试用说明](tools/weekly_trial.md)保留原始记录。课表缺字段、编号异常、布尔值和数字混用时先查原件，切勿自行补成通过。求助和失败分别保留。三周新建的计时不能套到四周重提。

### 8.1 怎么打开

```bash
python -X utf8 tools/demo.py
# 浏览器打开 http://127.0.0.1:8080/
```

在登录页「演示账号」下选 **教务员**、**教师** 或 **学生** 即可填入虚构教学凭据，再点「登录」。

### 8.2 已实现并实测的界面与状态

| 界面 | 路由 | 实测确认的行为 |
|---|---|---|
| 教务中心 | `#/campus/home` | 教务员查看概览，办理开课、交接、排课和成绩审批。班级目录入口为 `#/campus/roster` |
| 账号与安全 | `#/account/security` | 三种角色均可访问，列出/撤销会话，按统一口令策略改密；成功后退出并重新登录 |
| 教学历史 | `#/teacher/audit` | 仅教师，课程/动作/关键字筛选与分页，包含加载、空态和错误态 |
| 登录 | `#/login` | 凭据错误 → 401 提示、**口令清空而登录名保留**；按角色落到不同页面 |
| 教师看板 | 课堂版 `/teacher/dashboard`，扩展版 `#/teacher/dashboard` | 可按课程筛选；「继续录分」优先打开筛选范围内的待补录班级；分布可切换含草稿 / 仅已公布 |
| 我的课程 | `#/teacher/courses` | 课程名称/代码检索、待办状态筛选、排序、卡片/列表切换；统计明确保持全部本人课程的口径 |
| 课程总览 | `#/teacher/courses/{id}?view=overview` | 单课程汇总、班级待办优先级、该课程范围的成绩分布；可直达录分/成员管理 |
| 班级与学生目录 | `#/teacher/classes` | 桌面横向班级列表，窄屏点「切换班级」，均可按班名搜索。学生表支持分页；删除被拒时**回填关联数**；添加学生**一次性凭据**；学号冲突**点名到人**；搜索无匹配报「本班共 6 名，0 人匹配」 |
| 课程工作台 · 成绩录入 | `#/teacher/courses/{id}` | 每页 50 人，可按学号、姓名和录入状态筛选。Enter / Shift+Enter 换行，Ctrl / ⌘ + S 只暂存修改行。离开前提示，公布前复核人数和版本，定位漏分可跳到其他页，先暂存本页修改可避免丢失。手机上点姓名展开学号与评语操作 |
| 课程工作台 · 成员管理 | 同上（选项卡） | 按**加入时班级**分组、`hasDraftScore` 决定能否移除、BR05 快照说明 |
| 课程工作台 · 已确认只读 | 同上 | **中性灰**只读条、分数变纯文本、顶栏「批量加入」消失、页脚无暂存/确认 |
| 师生课次学习 | `#/lessons/{courseId}?session={sessionId}` | 省略查询参数可看课次目录。教师备课、发布回访和批改，学生作答、折角、交稿和对照修订。详见[操作与权限](../docs/lessons.md) |
| 学期成长档案 | `#/student/growth` | 学生按学期查看本人在当前教学班已发布课次中的活动，可打开原课次。回访和作业不计入正式成绩 |
| 学生今日课历 | `#/student/today` | 按浏览器本地日期查看七天课历，用方向键换日。从当前课次进入请假，点开信封查看最近公布的成绩。课历和成绩可以分别重试 |
| 学生课程 | `#/student/courses` | 一册书封与课程目录联动，按选中的范围顺序翻阅。返回时保留搜索、学期、排序与原行位置 |
| 学生成绩 | 课堂版 `/student/grades`，扩展版 `#/student/grades` | 学生登录后的首屏，展示班级归属、课程和成绩状态。0 分计入均分，缺考、缓考和未公布分别显示。按状态、学期和名称筛选，查看分项、复核和成绩单 |
| 学生服务 | `#/campus/home` | 按上课、成绩、消息与账号分组，保留原有单页链接 |
| 学生单课成绩详情 | `#/student/courses/{id}` | 只读本人数据；草稿不下发、不显示；0.0 与「未公布」分开；公开评语可单独查看并刷新 |
| 个人成绩单 | `#/student/report` | 只列本人已公布课程与评语；A4 打印不含导航或按钮 |

### 8.3 关键交互（评审看点）

1. **三种分数形状**：未录入＝白底虚线框、有值＝实底粗体、非法＝白底红边红字。**不只靠颜色**区分（BR08）。
2. **未公布不泄露**：学生页未公布课程只画一条破折号，服务端本来就只给 `score: null`。
3. **并发冲突并列两个动作**：旧版本暂存被拒时，页面列出原分、最新分和你的修改。可以放弃本页修改，或按最新版本仅重试修改行（BR12）。
4. **学生页只加载一次**：设计稿要求「四块内容共用同一次加载」，所以学生页数据取一次就缓存在内存里，
   切筛选在本地过滤——**切筛选不再发请求**（`tools/e2e_test.py::test_switch_filter_does_not_refetch` 会盯着这件事）。
   早期实现每次切筛选都重新 fetch（而且是两次），既浪费又容易让两处口径漂移。

成绩暂存接口 `PUT /api/teacher/courses/{courseId}/scoresheets/{groupId}` 只更新提交的学生。请求中的 `scores` 必须是非空数组，每名学生最多出现一次，每行必须提供 `studentId` 和 `score`。只有显式的 `"score": null` 会清空成绩，数字 `0` 表示零分。缺少分数字段、空字符串、字符串 `"null"`、重复学生和空批次均整批拒绝，返回 HTTP 400，原有分数、版本号和审计记录保持不变。

基础教学页面会随全班名单附带 `editedStudentIds`，列出这次由教师编辑的学生。列表为空、包含重复 ID 或包含未提交的 ID 时返回 400。名单之外的分数有变化时返回 409，整批不写。未传该字段的旧客户端沿用原来的整单语义。`savedDraftCount` 表示通过校验的行数，实际改分以审计记录为准。详见[整班保存与审计](../02-交付报告/整班保存与审计.md)。

### 8.4 验证范围

- 本版工作台提供课程总览、成绩录入、成员管理三个可操作页签。课程总览有独立路由，可刷新恢复，并按当前课程展示录入进度和成绩分布。
- 班级新建、重命名、空班、删除与学生筛选已有 Edge E2E；图表可不依赖颜色读取。没有宣称覆盖所有浏览器或通过无障碍认证。

---

## 九 自测怎么跑（三层）

按[工具说明](tools/README.md)准备 Node.js 和 Python 依赖后，在 `backend/` 执行 `python -X utf8 tools/run_all_tests.py`。脚本先检查环境和资源隔离，默认打包到 `target/verification/`，再以独立 H2 运行冒烟与浏览器测试，最后检查文档并汇总。可用 `--build-dir target/ux-verification` 切换目录，用 `--skip-e2e` 跳过浏览器层。

| 验证层 | 服务与数据 | 主要覆盖 |
|---|---|---|
| JUnit + MockMvc | 由测试创建应用上下文和 H2 | 业务规则、错误分支、权限和事务 |
| 黑盒冒烟 | 本次 JAR、独立服务 | HTTP 状态、序列化、跨请求写入和回查 |
| 浏览器与交互 | 真实页面、独立服务或模拟响应 | 三端操作、弹窗、会话、网络错误和请求竞态 |

单独验证 MySQL、API 清单、并发与恢复的命令见[工具说明](tools/README.md)。

### 9.1 第一层：JUnit 5 + MockMvc 集成测试（**不需要起服务**）

```bash
mvn test
```

**459 个用例定义**，分 43 个测试类。DirectoryApiTest、DirectoryOperationsTest、AccountRecoveryTest、AssistedRecoveryTest 和 RosterContentionTest 的 9 组参数化展开后共运行 481 项。

| 测试类 | 用例 | 覆盖 |
|---|---|---|
| `AcademicWorkflowTest` | 23 | 开课版本、关联删除、缓考、学分、换班冲突、预选时段、录取通知、调停补课与历史课名 |
| `AccountRecoveryTest` | 7 | 恢复码轮换、一次性消费、限流与会话撤销 |
| `BrowserSessionTest` | 4 | 浏览器 Cookie、CSRF 与非浏览器凭据兼容 |
| `CourseLifecycleTest` | 15 | 教师改课、开课名称、授课交接、跨学期代码、调额、平行班与历史保护 |
| `CoreTeachingTest` | 15 | 跨入口课程代码唯一、批量预览后冲突、归档、身份锁定、容量与越权、整班暂存与错误定位、审计与学生查询、公布后更正申请和在途审批限制、空分拦截、缓考审批及跨页提示、四人班统计与零分回读 |
| `PortalPagingTest` | 2 | 跨页通知检索、未读计数与学籍查询 |
| `CampusApiTest` | 8 | 角色隔离、停用、交接、开课、锁定及转班 |
| `ScheduleApiTest` | 50 | 排课审计追溯、 学校时钟、 时段精度与边界、原教室全部起点、跨周清单、站内送审、申请定位、驳回重提、原申请关联与审批规则变化、调课、教室、请假审批、考勤更正与隐私 |
| `LessonFlowTest` | 13 | 发布撤回、回访门槛、成长档案、跨端更新、答题、折角、批改、成员变化与学籍衔接 |
| `RosterHistoryTest` | 6 | 旧确认、重新入课、候补、换班回滚、同次操作与权限核对 |
| `EnrollmentRulesTest` | 15 | 直接录取、重复请求、票序递补、过期与失效候补、撤销和容量保护 |
| `ScheduleConcurrencyTest` | 4 | 竞争最后一席、候补顺序、无人操作时自动递补、通知写入失败后的审批回滚 |
| `WaitlistRecheckTest` | 9 | 开放日、分批续查、旧票与账号隔离、失败回滚及多实例递补 |
| `SectionSwitchTest` | 9 | 跨页换班、教师与学分校验、双队列竞争、原名额与请假回滚、原班候补递补 |
| `PublicationRulesTest` | 4 | 分项权重、舍入、缺考和公布前重新核算 |
| `ResultsApiTest` | 17 | 缺失、过期和刷新后批准， 复核、更正、原分变化、缓考补考、分项漏传与显式清空、缺考统计、异常名册保护、跨学期预览和成绩单 |
| `ResultsRaceTest` | 1 | 双人审批的一次生效约束 |
| `AuthApiTest` | 18 | E1-1／E1-2／E2-1、BR01 角色判定与登录入口刷新、BR14 退出、X-01 双向越权 |
| `CoverApiTest` | 3 | 本地语义检索、图案白名单、跨端同步、越权及并发冲突 |
| `CourseApiTest` | 19 | 字面搜索、 E3-1～E3-3、扩展汉字、零宽标题与组合字符、长度边界、BR02 只列本人、BR06 有成员不可删、BR13 统计口径、时区偏移 |
| `DirectoryApiTest` | 29 | 字面查询和分页、 单人预览与保存共用字段长度、不可见输入、空白及重名的字段错误、缺失名称、首尾空白和 100 个 UTF-16 单元的长度限制、E4-1～E4-7、BR04 原子性与一次性凭据、BR06 两类删除闸、搜索/分页 |
| `DirectoryOperationsTest` | 31 | 批量预览、原子创建、事务外准备凭据、撤销会话、转班快照与并发验证，参数化展开 45 项 |
| `AssistedRecoveryTest` | 5 | 签发范围、过期与重放、凭据和日志回滚 |
| `CourseBatchTest` | 8 | 逐行预览、扩展汉字、名称与落库一致、跨学期复制、录分错误定位 |
| `EnrollmentPreviewTest` | 4 | 选课冲突、预计候补和换班风险 |
| `OfficeQueriesTest` | 3 | 大课表、历史记录日期分页、处理后异常统计 |
| `ParallelSectionsTest` | 1 | 同教师平行班、名册与课表隔离 |
| `RosterAnomalyTest` | 11 | 缺档、空名单、分组失效、同人数错组、移除保护、转班与修复后的公布 |
| `RosterContentionTest` | 4 | 并发唯一键与重试 |
| `StudentRemindersTest` | 3 | 提醒范围、改期与去重 |
| `H2RuntimeIsolationTest` | 1 | 普通 H2 启动后无教学账号与成绩，演示和注册关闭 |
| `ServiceAvailabilityTest` | 2 | 数据库连接中断返回 503，其他异常保留原错误分类 |
| `WriteSnapshotTest` | 8 | 整班预览与名单变更、旧开课、补课审批及无变化调课 |
| `WorkspaceApiTest` | 30 | E5-1～E5-7、BR08 null≠0、BR10 锁定只读、BR12 并发冲突、名单版本、批量加入、缺失和格式错误的分数、跨课权限及 HTTP 405/415 |
| `RosterIntegrityTest` | 8 | 重复加人、锁定名单、空组清理、跨组读取、无效成绩整批拒绝与发号恢复 |
| `StudentSelfApiTest` | 11 | E6-1／E6-2、BR15 不下发草稿、BR08 0 分计未通过、筛选无匹配 |
| `DeleteGuardMapperTest` | 6 | 删除闸门**在 SQL 里**是否真的拦得住（有成员 / 有学生 / 有成绩时影响 0 行；不存在的 ID 不抛异常） |
| `IdGeneratorTest` | 3 | 发号器契约：从种子值递增、四类序号互不干扰、连取 20 次不重复 |
| `GradebookApiTest` | 6 | 零值与空课程、分段边界、读写归属、CSV 内容、评语版本、学生可见性 |
| `EnterpriseAuthApiTest` | 20 | Argon2id、会话期限与撤销、账号失效、注册重名、改密与 Unicode/空格口令 |
| `AuthConcurrencyTest` | 8 | 集中登录与失败限额、队列超时恢复、改密时拒绝旧凭据、恢复码并发核销仅成功一次 |
| `ProductionPolicyApiTest` | 3 | 生产关闭注册、统一长度策略、随机初始口令与摘要存储 |
| `GradeAuditApiTest` | 12 | 暂存/公布/评语追溯、归属和角色隔离、筛选分页、请求 ID 与事务回滚 |

隔离方式：常规 MockMvc 用例在 H2 与 `@Transactional` 回滚下运行；生产策略用例单独加载关闭演示和注册的配置。并发用例使用独立事务、账号行锁及显式清理，验证改密提交后旧凭据不能补发会话。JUnit 不使用共享 MySQL 服务。

> **这套测试已经抓到过一个真 bug**（记录在第 9.7 节），这是它比"肉眼看接口返回"更有价值的地方。

### 9.2 第二层：黑盒冒烟（**需要先起服务**）

```bash
# 1. 启动本机教学实例
python -X utf8 tools/demo.py

# 2. 另一个窗口
python tools/smoke_test.py
```

覆盖 **92 项断言**，走真实 HTTP，与第 9.1 节互补：
- JUnit 走 MockMvc（不起端口），冒烟走真的 servlet 容器与 JSON 序列化；
- 冒烟脚本会**写数据**（建课程、确认成绩单），跑完建议重启服务复位；
- 脚本内部有先后依赖（先确认 crs_01 再验"已锁定"），**别打乱顺序**。

### 9.3 第三层：前端 E2E（Playwright，**需要先起服务**）

```bash
# 一次性依赖（浏览器复用系统自带 Edge，不必下载 Playwright 专属 chromium）
python -m pip install -r tools/requirements-test.txt

# 起服务后，另开窗口
python -m pytest tools/e2e_test.py -v
```

两位录分者先后保存时，旧窗口会保留输入。「查看最新值」显示冲突时本页的服务器快照。要查询当前状态，请用「重新读取全班」。可以在只读预览中翻页，或切换到「只看差异」比较冲突时和重新读取时的值。读取操作不会自动暂存。两端同时修改同一学生且分数不同，按「保留我填的」时须再次确认，取消后仍保留输入。保存请求继续核对整张成绩单的版本号，实际写入修改行。 冲突响应的 `latestValues` 仅包含本成绩单有权查看的记录。全班对照用稳定的学生编号匹配，显示姓名与学号，标明新增和已移除的人数。重新读取时也核对本次冲突期间已接受的姓名与学号。同一版本的名单或分数不一致时，保留草稿并要求重新读取。多人需要覆盖时，逐人核对姓名、学号、对方分数与本次输入后再确认。

录分与视口回归共 **9 条**，覆盖缺分定位、两窗口冲突、旧版公布、网络中断、改班后预览失效和四档宽度。原型套件共 **11 条**，另有 **6 条**成绩册 E2E 和 **26 条**工作区 UX 测试。

课程深化测试共 **42 条**，覆盖课程检索与封面、开卷过程中用鼠标或触控进入详情、表格校验、预览取消与编辑、103 人跨页暂存、版本冲突、公布竞态、成员变化、学生详情保密和窄屏布局等场景。可在独立种子上单跑 `python -m pytest -q tools/learning_ui_test.py`，推荐使用总入口自动隔离。

| 用例 | 验什么 |
|---|---|
| `test_login_lands_on_role_page` | 教师进入看板，学生直达学期成绩。检查四个学生导航入口和当前页标记 |
| `test_course_list_stats` | 三项统计 15 / 3 / 6 与种子数据一致 |
| `test_workspace_null_vs_zero` | **未录入=虚线空框、0 分=实底框**（查 `hasvalue` 类，不靠颜色） |
| `test_guarded_route_redirects_to_login` | 未登录进受保护路由 → 回登录页，且页面上没有业务数据 |
| `test_demo_chain_save_confirm_then_student_sees_score` | **演示主链**：录入 → 暂存(v6→v7) → 确认 → 只读 → 学生侧由「未公布」变「78.0 已通过」 |
| `test_directory_create_class_then_empty_state` | 新建班级弹窗 → 空班态（绿条：0 人可删）→ 重命名 → 删除成功 |
| `test_directory_name_conflict_inline` | 名称重复：错误落字段、弹窗不关、班级数不变 |
| `test_directory_search_no_match` | 回显搜索词 +「本班共 6 名，0 人匹配」，顶栏人数不跟着变 0 |
| `test_directory_delete_rejected_shows_relation` | 删除被拒时回填关联数（BR06） |
| `test_switch_filter_does_not_refetch` | 学生成绩筛选时不重复请求。身份或课程加载失败时，可用键盘重试并重新读取两项数据。等待时主动移到导航，响应到达后仍保留焦点。核查正常和延迟后退、二次导航，拒绝重复选课记录、课程总数不符与分数状态冲突 |
| `test_student_can_register_then_lands_on_grades` | 教学模式下学生注册后直达成绩，检查空课程列表 |

**单跑原型套件前重启专用 H2 演示服务**。演示流程会锁定 crs_01 的 1 班成绩单，注册流程也会消耗一次性样本。单独运行 pytest 时，已锁定的成绩单会使该用例跳过。总验收将跳过视为失败。

企业 UI 另有 **31 条**用例，覆盖师生导航、改密、会话撤销、审计筛选、生产选项失败默认关闭、旧请求/401 和跨标签登录切换隔离。

### 9.4 并发探针

[早期鲁棒性复核](../02-交付报告/鲁棒性复核/README.md)增加了移除成员与保存成绩同时提交的场景。运行 `python -X utf8 tools/verify_member_race.py --jar target/verification/student-management-system-1.0.0.jar --mysql` 可在 H2 和一次性 MySQL 容器中复现，省略 `--mysql` 只跑 H2。

已存在的草稿成绩单在成员加入或退出时会更新版本。若录分或公布前名单发生变化，即使人数相同，使用旧版本提交也会返回 409 `STALE_VERSION`。请重新读取最新名单并核对。新班首批加入仍从版本 1 开始，移走最后一名成员时会删除空分组和成绩单。

以下命令会写入目标服务，请单独启动教学实例后再执行。

```bash
python tools/concurrency_probe.py                    # 默认压「暂存」的乐观锁闸门
python tools/concurrency_probe.py --target confirm    # 压「最终确认」
python tools/concurrency_probe.py --target bulk -n 8  # 压「按班批量加入」的幂等性
python tools/concurrency_probe.py --target create -n 8  # 核对并发建课的编号唯一性
```

四个场景各验一件事：

| target | 压什么 | 期望 | 实测 |
|---|---|---|---|
| `save` | 8 个请求带**同一个版本号**暂存 | 只 1 个成功，版本只 +1 | `200×1 / 409 STALE_VERSION×7`，v6→v7 ✔ |
| `confirm` | 8 个请求同时点最终确认 | 只 1 个成功，`confirmed_by` 不被覆盖 | `200×1 / 409 SHEET_LOCKED×7`，`confirmedBy=t_01` ✔ |
| `bulk` | 8 个请求同时按班批量加入 | **一个 5xx 都不能有**，成员数正确 | `200×8`，5xx **0**，成员 6 ✔ |
| `create` | 8 个请求同时新建课程 | **一个 5xx 都不能有，ID 全唯一** | `201×8`，`crs_06…crs_13` 唯一 ✔ |

**为什么需要它**：这四类问题串行调用永远是对的（功能测试照不出来），只有并发才暴露。
`bulk` 那一项在修复前实测是 **1 成功 + 3 个 500**——数据最终是对的，但用户看到服务器错误。
数据已终态时（比如成绩单已确认）探针会输出「跳过」并返回退出码 2，不会被误读成失败。

### 9.5 隔离 MySQL 验收

```bash
python -X utf8 tools/verify_mysql.py --jar target/verification/student-management-system-1.0.0.jar
# 只验证生产迁移、口令及持久会话：追加 --migrations-only
```

脚本新建随机回环端口的 MySQL 8.4 容器，各场景使用独立数据库，退出时仅清理本次创建的容器及匿名卷。它验证空库迁移、旧库显式基线与数据保留、离线口令转换、首位教务员引导、数据库与 JVM 重启后的会话、四类并发写、冒烟和常规浏览器回归。另加 `--campus-ui-only` 单独运行三端 MySQL 浏览器套件。首位教师引导和容器重启见[镜像验收](tools/README.md#生产镜像与重启)。

### 9.6 边界态审计（哪些"空"和"错"真的看过）

界面上的空态和错误态最容易"代码写了但没人看过"。这一轮逐个在浏览器里点开确认：

| 状态 | 怎么到达 | 结果 |
|---|---|---|
| 未知路由 `#/nonsense-path` | 地址栏直接改 | 回落看板 ✔ |
| 不存在的课程 `crs_99` | 地址栏直接改 | 「读取失败 / 该课程已被删除 / NOT_FOUND · req-xxx / 数据没有丢失」＋重试按钮 ✔ |
| 0 成员的课程（`crs_04`） | 直接打开 | 「这门课还没有成员」＋说明"成员由按班批量加入建立分组"＋按钮 ✔ |
| 搜索无匹配 | 搜索框输入不存在的学号 | 「本班共 6 名，0 人匹配」＋清除搜索 ✔ |
| 筛选无匹配（学生侧） | 筛「未通过」 | 「当前筛选没有课程」＋清除筛选 ✔ |
| 课后文字作业 | 教师发布含作业的课次，学生先暂存再提交 | 暂存仅本人可见。交稿后教师可批改，退回修订后保留旧稿与意见。见[师生回归](tools/lessons_ui_test.py) |
| **「还没有班级」** | 需要 0 个班级 | **种子里造不出**（4 个班都有学生，删不掉）；代码在 `app.js` 空态分支里 |
| **「还没有课程」** | 需要有 0 门课的教师 | **造不出**（两个教师各有课程）；代码同上 |
| **学生「未分班」** | 需要 `classId = null` | **造不出**（创建学生必须选班）；后端 `StudentSelfService` 会返回 `classLabel="未分班"` |

> 后三行如实标为"造不出"，而不是假装测过。要真验证它们，得先给种子数据加一个空班 / 一个没课的教师 / 一个未分班学生。

### 9.7 测试抓到的真 bug（修复记录）

`MemberService.findScoreOf` 原来写成：

```java
.map(MemberRow::getScore).findFirst()   // ← score 为 null 时抛 NPE
```

`Stream.findFirst()` 内部是 `Optional.of(value)`，**遇到 null 直接 NPE**。
后果：**"移除一个没有草稿成绩的成员"会 500**，以及"重复加入一个成绩为空的学生"也 500。

- 为什么冒烟测试没抓到：它只覆盖了移除的两条**拒绝**路径（有草稿成绩 / 已锁定），没走**成功**路径。
- 修法：先在"行"上 `findFirst()`，再在 `Optional` 上 `map`（null 会安全变成 empty）。
- 回归用例：`WorkspaceApiTest.removeMemberWithoutScore` 与 `addExistingMemberWithNullScore`。
- 已用浏览器复验：成员管理页移除"无成绩"的孙悦，成员数 8 → 7，页面各处同步刷新。

---

## 十 与设计稿的差异 / 未决项（必读）

### 1）两处设计稿明确未决，本工程**没有擅自定规则**

| 编号 | 问题 | 本工程的处理 |
|---|---|---|
| **Q01** | 能否修改课程基础信息 | 有条件开放，个人未归档空课由教师改，学期开课由教务改。教学历史受保护 |
| **Q04** | 成绩单锁定后能否新增成员 | 教师加入成员由 `app.rules.q04-reject-new-member-when-locked` 控制，默认 `true`，拒绝新增。兼容模式可关闭。学生自行选课仍受已确认班级限制。 |

### 2）一处样例数据与 seed 的冲突

P6 样例 `E6-2.ok` 里张伟在 `crs_02` 显示 `88.5 / 已通过`，但 `_seed.json` 里 `sh_02a` 是**草稿**。
本工程**以 seed 为准**，所以学生侧 `crs_02` 显示「未公布」——这恰好是 BR15 的正确表现。
要复现那份样例的改法写在 `sql/02-data.sql` 文件末尾（会连带改变 P3 的三项统计，需知悉）。

### 3）账号自动后缀（E4-6.suffixAllocated）的触发条件

账号基础名 = `s` + 学号，学号唯一 ⇒ 正常流程下不会撞名，**后缀规则是防御性实现**
（`StudentAccountService.allocateLoginName` 循环加 `-2`/`-3`）。只有当历史导入数据里已存在同基础名的账号时才会触发。

### 4）企业化一期的安全与容量边界

| 项 | 现状 | 生产建议 |
|---|---|---|
| 口令存储 | Argon2id、数据库限流和一次性恢复码 | 学校需提供遗失恢复码时的人工核验渠道 |
| 会话 | 数据库存储会话摘要，Web 端使用 HttpOnly Cookie 与 CSRF 请求头 | 生产启用 HTTPS，保留同源访问并检查代理配置 |
| 分页 | `LIMIT/OFFSET` | 数据量大时改游标分页 |

### 5）另外两点已实现但值得复核

- `/api/me` 比 mock 多返回一个 `department`（教师部门／学生当前班级），顶栏用户条需要它；其余字段与 mock 完全一致。
- `auth/logout` 供退出按钮使用，会撤销当前会话。

---

### 安全加固（2026-11-16，已实测）

| 项 | 加固前 | 加固后 | 实测证据 |
|---|---|---|---|
| CORS | `allowedOriginPatterns("*")` + `allowCredentials(true)`（任意站点可带凭据调用） | 改由 `app.cors.allowed-origin-patterns` 控制，**默认仅本机**：`http://localhost:[*],http://127.0.0.1:[*]` | `Origin: http://evil.example.com` → 响应无 `Access-Control-Allow-Origin`；`http://localhost:5173` → 放行 |
| H2 控制台 | `enabled: true`（未限制来源） | 普通 H2 与教学演示均禁用控制台 | 见 `application-h2.yml` |
| SQL 日志 | 生产 profile 也是 `com.example.sms.mapper: DEBUG`（会打印登录名、分数等参数） | 生产默认 `INFO`；要看 SQL 时用 `--logging.level.com.example.sms.mapper=DEBUG` 临时打开 | 改造后启动日志中 `==> Parameters` 行数为 **0** |

 > 浏览器应用与 API 须对外保持同源。前端分开部署时用反向代理合并入口。
> 不配就是仅本机；IPv6 回环 `[::1]` 不在默认白名单，需要时显式加上。

## 十一 适用边界

Q01 和 Q04 的现行口径见[待确认问题清单](../04-规划与待定/待确认问题清单.md)。单机测试覆盖合成选课负载与逻辑恢复，未验证学校实际峰值、异地灾备、多租户或外部审计。正式部署前按[企业部署运行手册](../02-交付报告/企业部署运行手册.md)复核备份、TLS、秘密注入和回滚。

## 十二 文档一致性检查

```bash
python tools/check_docs.py
```

脚本对照源码核验首页总数、JUnit 定义总数、测试类明细与重复项，同时检查项目 Markdown 的本地行内链接与图片、首页资源、双 schema、V1 至 V15、生产配置和离线管理命令。页内锚点和外部网址不在扫描范围。指定 `--contracts-only` 时仅检查部署契约。

## 目录批量与交互（2026-12-11）

在班级目录选择班级，点「批量导入」，下载 UTF-8 CSV 模板或粘贴“学号、姓名”两列。单批 1–100 人，256 KiB；支持 BOM、引号、CRLF 和前导 0 学号。预览列出错误，确认时重新校验，整批原子提交。成功凭据仅在结果显示一次，可下载 CSV；预览/目录响应不含口令。

每行「转班」只修改当前班级，历史加入班级和已公布成绩保持不变。目标班级变更提交 expectedClassId，过时来源返回 409。并发删除班级与转班/导入共用班级行锁闸门，避免孤立档案或死锁。

顶栏「快捷跳转」支持 Ctrl/Cmd+K、页面/课程搜索和方向键；仅显示当前角色可用项目。共享请求 15 秒超时，批量目录操作 30 秒；写入失败提示核对结果，绝不自动重放。动效遵循系统减少动态效果与打印偏好。

新增测试：`tools/directory_ui_test.py`（隔离客户端故障/输入验证，runner 通过 `SMS_DIRECTORY_LIVE_TESTS=1` 启用预览联调，禁止 skip）、`tools/directory_flow_test.py`（真实数据库建档/凭据/转班/窄屏）、`tools/interaction_ui_test.py`（网络超时、路由、快捷导航与加载竞态）。单独跑时需为真实流程提供全新 `SMS_BASE_URL`。完整验收见 `../02-交付报告/体验与鲁棒性验收-2026-12-11.md`。


## 山河日课

登录、教务、教师、学生和账号页面共用 `app.css` 的纸色、正文和状态色。`daybook.css` 负责课历和课程目录，`mountains.css` 负责画卷和翻书布局。四个景深图层各有日夜两套本地 WebP，Canvas 增加飞鸟、落叶和萤光。关闭动态效果后保留静态山水与翻阅功能。显示偏好保存在当前浏览器中。

输入课名先在浏览器匹配关键词，遇到跨学科课程可叠加两个图案。对未知标题，先生成稳定纹样，再由本机 BGE 检索候选。建议初值为首选分数不低于 0.60，且领先次选至少 0.08 才自动应用。分数是向量相似度，仍需按本校选课数据验证。手选或提交后，迟到的建议不会替换已选封面。旧课的 `cover_key` 为空时按原规则显示。新建、沿用开课与修改封面通过版本化的 `v1.主图` 或 `v1.主图.副图` 保存，调色和动效由绘图版本及标准化课名决定。旧课归档不改封面。

模型由 [BAAI/bge-small-zh-v1.5](https://huggingface.co/BAAI/bge-small-zh-v1.5/tree/7999e1d3359715c523056ef9478215996d62a620) 导出，许可见 [NOTICE](src/main/resources/covers/NOTICE.txt)。运行只需 Java，首次检索按需读取本地量化权重，不会向外部传送课名。短标题截取前 32 个词元。可设 `APP_COVERS_SEMANTIC_ENABLED=false` 关闭检索，仍可手选和自动生成通用图案。扩展主题时同步更新 `course-art.js`、`CoverCatalog` 和 `covers/topics.txt`，使用 `python tools/export_cover_encoder.py 模型快照目录` 重新生成本地权重与参考向量，依赖见脚本开头。封面字段始于 V4，当前部署须完成 V13 迁移。

成绩册沿用当前账号的课程列表与筛选顺序。翻阅时可用左右键、按钮或横向手势。只剩一门课程时收起翻页工具。成绩为零会显示 `0.0`，未公布和无有效分数的课程只显示状态。打印仍使用独立的成绩单排版。

学生成绩、我的课程、课程详情、打印成绩单、今日成绩提醒和快捷搜索都从 `GET /api/student/courses` 读取全部课程。响应须提供 `items` 数组、与条数相等的 `total` 和数值 `passLine = 60`。带 `filter` 或 `matchedOf` 的结果只适用于显式筛选请求。完整列表可以为空。若响应不完整或成绩状态矛盾，页面提示重新读取，避免把部分结果当作全部成绩。快捷搜索仍保留页面入口，重新打开即可重试。

查看成绩或打印前，页面会检查学生资料中的身份与当前登录账号是否相符，并核对姓名、学号和班级。未分班时保留明确的“未分班”标签。已公布记录可以缺少历史时间，此时今日提醒只写“已公布”。存在发布时间时必须是带偏移或 Z 的有效日期时间。数据校验失败不会显示为连接中断。

学生课程响应的顶层 `studentId` 由服务端从登录会话取得。即使返回空列表或按状态筛选，也必须提供这个字段。学生页面和快捷查找会核对整份课程列表的归属。部署时请同步更新前后端，分步发布时先更新后端。旧服务缺少标识时，新页面会显示读取失败并允许重试。

今日提醒、个人成绩单或课程成绩详情读取失败时，若焦点仍在文档主体，页面会聚焦错误标题。按一次 Tab 可到重试，按 Enter 成功后回到信封或内容标题。等待期间切到主导航的焦点会保留。

[学生端与画卷验收](../02-交付报告/山河学卷验收/README.md)

## 山河讲堂与山河教务

`app.js` 按登录身份选择学生的 `Daybook.header` 或教职工的 `Staff.header`。三端共用页眉组件样式、日夜切换、显示偏好、命令搜索与账号入口。宽度在 790 像素及以下时，主导航固定在底部。教师和教务员可在班级页搜索、切换或新建班级。课程详情的教学班菜单保留分组状态和批量加入功能。

- `staff.js` 按 `CampusUI.commands` 返回的角色入口生成服务菜单。首次展开才创建链接。Esc 返回触发按钮。服务端继续逐请求鉴权。
- `staff.css` 负责公共布局，`teacher-studio.css` 负责教学首页、目录与成绩册，`staff-campus.css` 负责校园服务及教务办理。打印样式独立。
- 教师看板按当前响应准备排序、检索文本和课程缩略图。切换列表与比较视图只修改展示状态，切换成绩统计范围只更新图表。刷新后重新建立本页数据。
- `application.yml` 对至少 2 KB 的 CSS、JavaScript 和 SVG 启用 HTTP 压缩。JSON 不在压缩清单中。浏览器和反向代理是否协商压缩会影响实际传输量。

[页面示例、交互检验和测试边界](../02-交付报告/山河讲堂与山河教务-2026-12-16/README.md)

## 历史实现记录

<details>
<summary>2026 年 12 月 11 至 12 日的目录、工作台与动效演进（含旧版数字）</summary>

### 上一轮验收记录：动效与目录补全

以下为上一轮冻结记录；其中的30fps上限已在下一节的连续动效版本移除。该轮起于 2026-12-11，收尾跨日。H2 完整执行 176 项 Java 测试、92 项接口冒烟、139 项浏览器测试与 24 项验收隔离检查；浏览器数字含本地 mock 场景和真实服务流程，并非全部属于完整端到端测试。测试入口拒绝 skip/deselect 或遗漏必需 live 用例。

- 空间动效：`atmosphere.js/css` 提供原创纸页/纸飞机景深、轨迹、指针视差和课程卡片光影，30fps 绘制上限；单共享调度，支持暂停、系统减少动态效果、后台/离屏停止与 Canvas 不可用降级。
- 验收入口：`tools/pytest_entry.py` 让 Windows 的 Python 系统信息采用标准库备用路径，避免本机 WMI 挂起；保留 pytest 退出码和 JUnit XML 检查。每个 Playwright 套件独立进程，避免同步事件循环交叉。
- 目录写测试必须指定相同的 `SMS_BASE_URL` 与 `SMS_ISOLATED_BASE_URL`，仅允许独立回环服务；共享预览 18179 不作写测试。完整 runner 自动分配测试端口。
- 真实截图、GIF、MySQL 结果及边界见[本轮验收报告](../02-交付报告/体验与鲁棒性验收-2026-12-11.md)。


### 2026-12-12 连续动效与教学工作台（历史记录）

这是上一轮目录与网络补全后的持续增强。`atmosphere.js` 去除固定30fps主动跳帧，timestamp驱动、预绘纸翼、缓存轨道和复用对象；超预算时降低装饰细节。保留单RAF、暂停、reduce、隐藏/离屏停止，增加图元null/throw降级、双画布context恢复与Observer裁剪状态保护。真实包性能原始采样、设备范围和指标定义见[本轮验收](../02-交付报告/连续动效与教学工作台验收-2026-12-12.md)。

教学看板基于原有 `GET /api/teacher/gradebook`：课程/状态/关键词联动、三种排序、任务列表/进度比较、下一步分组跳转、当前范围CSV、刷新与URL恢复。空班已公布仍显示公布状态；初次读取失败不会伪装成零课程；迟到请求在处理401之前先核对当前请求与会话。

`board_studio_ui_test.py` 使用真实页面路由和资源、mock聚合API；`gradebook_e2e_test.py` 另有真实包＋真实聚合API的筛选、比较、下载、URL重载及刷新测试。`motion_scheduler_test.py` 以60/120Hz模拟时钟验证速度一致、ID0和性能预算。`verify_mysql.py` 会在启动前逐字节核对全部静态资源，拒绝拿旧JAR搭配新工作区测试。每个浏览器套件仍独立进程。

2026-12-12 早期工作台验收记录（保留原始计数） H2 176项Java、92项接口、202项浏览器、2项动效时钟、42项验收隔离检查；MySQL 92项接口、171项浏览器、2项动效时钟、4类各8请求并发与迁移/会话验证均通过。全部资源与真实预览包逐字节核对。

实际性能采样（独立预览运行中）：

```powershell
python -u -X utf8 tools/motion_profile.py --base http://127.0.0.1:18181 --output target/studio-audit/release
python -u -X utf8 tools/motion_profile.py --base http://127.0.0.1:18181 --output target/studio-audit/release-cpu4 --cpu-rate 4
```

`wholeWindowDrawRateHz` 是整个实际窗口内的绘制回调率；`drawingRafCadenceHz` 是绘制期间的RAF时间戳节奏；二者都不是GPU呈现帧率。不要用采样截图GIF判断性能。

### 2026-12-12 看板筛选和飞行动效（历史记录）

[查看横幅录像、手机菜单和验证结果](../02-交付报告/看板交互与动效/README.md)。当时的纸飞机和校园背景已归档。动态效果统一在「显示偏好」中设置。`tools/motion_profile.py` 通过这个入口验证暂停后是否停止绘制。

`whole-system.css` 使用 `::picker(select)` 设置单选菜单样式，不支持该特性的浏览器沿用系统菜单。`gradebook.js` 在筛选时保留进度的上一次比例，`board-studio.css` 负责进度条和进度环的过渡。

</details>

### 可复现打包

本次发布在 pom.xml 中固定归档时间为 2026-12-23 00:00:00 UTC。它是构建输入，不表示实际测试时间。使用同一 Java 17、Maven 和插件依赖，对两份相同字节的交付源码分别执行 `mvn -o package`。离线命令要求依赖已在本机缓存。用 `Get-FileHash -Algorithm SHA256` 比较两个 JAR。若摘要不同，先比较解压内容和文件名次序，再检查行尾、工具版本与 ZIP 时间戳。项目主线的检出设置可能转换文本行尾，需先与交付源码逐字节核对。归档时间不能代替签名或来源证明。
