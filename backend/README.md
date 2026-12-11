# 学序 Folio · 学生管理系统后端与前端

> 基础流程对应 `01-需求与设计/系统页面设计详情/`；期末增量加入了教学概览、班级导出、评语与个人成绩单；企业化一期加入口令摘要、持久会话、账号安全、教学历史和生产迁移。[设计依据](../03-分析与审计/期末成绩册设计依据.md)区分了原始需求与新增设计。

---

## 一 这是什么

一份可编译、可运行的 Spring Boot 学生管理系统，含教师教学工作区与学生自助端：

| 项 | 内容 |
|---|---|
| 技术栈 | Java 17 · Spring Boot 3.5.16 · MyBatis Starter 3.0.5 · MySQL 8（另带 H2 免安装模式） |
| 覆盖页面 | 登录、学生注册、教师看板、课程目录与总览、班级与学生目录、课程工作台、学生课程与单课成绩详情、个人成绩单、账号安全、教学历史 |
| 接口 | **32** 个独立映射，含会话管理、改密与成绩审计（§四） |
| 数据表 | 12 张应用表：9 张教学业务表、`id_seq`、`auth_session`、`grade_audit_event`；生产另有 Flyway history |
| 前端 | 原生 JS/CSS，免构建；校园图随应用打包，无 CDN 依赖 |
| 自测 | **133 个 JUnit 用例**、**92 项黑盒冒烟**、**69 条浏览器测试**（原型 11、成绩册 5、工作区 6、课程深化 18、企业 UI 29，见 §九） |

**前端已包含**，浏览器打开 <http://127.0.0.1:8080/> 即为可交互原型：登录 →（教师）看板／我的课程／课程工作台（课程总览 + 成绩录入 + 成员管理）；（学生）我的课程与成绩。
设计稿里的 `优化页面/*.html` 是视觉稿，本工程按 `页面设计规范.md` 的骨架/组件规则重新实现，没有直接复用；
桌面共用一个侧栏，手机用底部导航和可收起的班级/筛选面板；样式和入口都在 `src/main/resources/static/`。旧 `ivy.css` 仅作设计参考。

---

## 二 30 秒跑起来

### 方式 A：H2 内存库（不用装 MySQL，推荐先跑通）

```bash
cd backend
mvn package
java -jar target/student-management-system-1.0.0.jar --spring.profiles.active=h2 --server.address=127.0.0.1
```

启动即自动建表 + 灌入种子数据（每次重启复位）。控制台在 <http://127.0.0.1:8080/h2-console>。

### 方式 B：MySQL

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

**已有上一版 MySQL 数据库**：先备份并停止旧服务，按[企业部署运行手册](../02-交付报告/企业部署运行手册.md)执行显式 `baseline 1`、`migrate`、离线 `passwords --dry-run` / `--execute`，验证后再启动 `prod`。`01-schema.sql` 仅是完整演示建表脚本，不能替代旧库增量迁移。**不要对已有库重跑种子文件 `02-data.sql`**。生产空库由 Flyway 执行 V1→V2，不导入演示账号；首位教师用 `deploy/database_admin.py init-teacher` 创建，口令通过隐藏输入或秘密环境变量提供。

### 打开方式

用 **IntelliJ IDEA 打开 `backend/` 目录**（不是上一级）即可识别为 Maven 工程。
没装 Maven 也没关系：IDEA 自带，或直接用打包好的 jar：

```bash
mvn package -DskipTests
java -jar target/student-management-system-1.0.0.jar --spring.profiles.active=h2
```

### 账号（仅本机虚构教学数据）

| 角色 | 登录名 | 口令 |
|---|---|---|
| 教师（李明） | `teacher01` | `123456` |
| 教师（王芳，用于验证越权） | `teacher02` | `123456` |
| 学生（张伟） | `s2026010101` | `123456` |

调用受保护接口带 token：`Authorization: Bearer <token>`（也接受 `X-Token`）。

演示快捷入口和自助注册仅在 `h2` 演示配置启用。生产 `prod` 默认关闭两者；新建口令为 15–128 个 Unicode 字符，允许空格，数据库使用 Argon2id。会话仅存 token 摘要，空闲 120 分钟、绝对 12 小时到期，重启应用后仍保留；页面「账号与安全」可撤销会话或修改口令。

---

## 三 目录结构

```
backend/
├── pom.xml
├── README.md                      ← 本文件
├── sql/                           ← MySQL 侧脚本（手工导入）
│   ├── 01-schema.sql
│   ├── 02-data.sql
│   └── 03-indexes-mysql.sql
├── tools/
│   ├── gen_domain.py              ← 生成 domain 层样板（getter/setter）
│   └── smoke_test.py              ← 92 项接口与规则自测
└── src/main/
    ├── java/com/example/sms/
    │   ├── SmsApplication.java
    │   ├── common/                ← 错误模型、异常处理、ID 生成、时间口径
    │   ├── config/                ← 拦截器与 CORS
    │   ├── auth/                  ← Argon2id、JDBC 会话、改密与导航
    │   ├── audit/                 ← 成绩变动、公布与评语审计
    │   ├── course/                ← P3 我的课程
    │   ├── directory/             ← P4 班级与学生目录
    │   ├── workspace/             ← P5 课程工作台
    │   ├── student/               ← P6 学生侧
    │   ├── domain/                ← 实体与查询结果行（MyBatis 映射）
    │   └── mapper/                ← Mapper 接口
    └── resources/
        ├── application.yml        ← MySQL 配置
        ├── application-h2.yml     ← H2 演示配置
        ├── application-prod.yml   ← 生产配置、Flyway 与健康探针
        ├── mapper/*.xml           ← SQL
        ├── db/h2/{schema,data}.sql
        ├── db/migration/V*.sql     ← 生产增量迁移
        └── static/                ← 前端原型（本服务直接托管）
            ├── index.html
            ├── app.css            ← 共用外壳、色板与组件
            ├── screens.css        ← 登录、注册与响应式布局
            ├── api.js             ← 接口客户端、错误模型、工具
            ├── app.js             ← 外壳、课程、工作台与路由
            ├── workspace.js       ← 品牌、图标、页签与对话框
            ├── gradebook.js       ← 看板、成绩单、导出与评语
            ├── gradebook.css      ← 看板、窄屏与打印规则
            ├── learning.js        ← 课程总览、粘贴录分、学生单课详情
            ├── learning.css       ← 课程目录、总览与详情版式
            ├── enterprise.js      ← 账号安全、会话与教学历史
            ├── enterprise.css     ← 企业增量页面样式
            └── art/               ← 本地校园插画、图标与许可证
```

---

## 四 接口清单（32 个独立映射）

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
| E5-1 | GET | `/api/teacher/courses/{courseId}/members` | 成员（按加入时班级分组） | `WorkspaceController.members` |
| E5-2 | POST | `/api/teacher/courses/{courseId}/members:bulk` | 按班批量加入（`dryRun` 预览） | `WorkspaceController.addBulk` |
| E5-3 | POST | `/api/teacher/courses/{courseId}/members` | 单人加入 | `WorkspaceController.addOne` |
| E5-4 | DELETE | `/api/teacher/courses/{courseId}/members/{studentId}` | 移除成员 | `WorkspaceController.removeMember` |
| E5-5 | GET | `/api/teacher/courses/{courseId}/scoresheets/{groupId}` | 成绩单 | `WorkspaceController.scoresheet` |
| E5-6 | PUT | `/api/teacher/courses/{courseId}/scoresheets/{groupId}` | 按整张版本号校验，只写提交的学生行；未提交的页不变 | `WorkspaceController.saveDraft` |
| E5-7 | POST | `/api/teacher/courses/{courseId}/scoresheets/{groupId}/confirm` | 最终确认（整班只读） | `WorkspaceController.confirm` |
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
>
> 另有两处**搜索/分页参数**（设计稿在 mock 里体现、契约里未单列）：
> `?q=` 用于班级学生与成绩单搜索，`?page=&pageSize=` 用于分页。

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
| **BR07** | 课程代码与名称创建后不可修改 | 没有提供任何编辑端点（Q01 未决） |
| **BR08** | `null`（未录入）≠ `0` 分 | `score` 列可空；统计用 `CASE WHEN score IS NULL` |
| **BR10** | 确认后整班永久只读；**重复确认也只成功一次**（`WHERE status='DRAFT' AND version=?`） | `ScoresheetService.confirm` + `ScoresheetMapper.confirmIfDraft` |
| **BR11/BR15** | 未公布不下发草稿；未公布 ≠ 未通过 | `StudentSelfService.courses`（未公布时 `score`/`passStatus` 置 null） |
| **BR12** | 并发冲突并列双方的值，不自动重试/覆盖；**版本递增本身就是闸门**（`UPDATE … WHERE version = ?`，抢不到就放弃） | `ScoresheetService.saveDraft` + `ScoresheetMapper.increaseVersionIfMatch`，用 `tools/concurrency_probe.py` 验证 |
| **BR13** | 三项统计口径（含草稿，未录入不计不及格） | `CourseMapper.xml` |
| **BR14** | 退出只撤销当前 Bearer 会话；改密撤销该账号全部会话 | `TokenStore.revoke`、`AuthService.changePassword` |

---

## 七 数据模型要点

- `auth_session` 只保存 SHA-256 token 校验值，公开会话 ID 与秘密 token 分离；失效、撤销与改密的敏感写入在账号锁内复核会话。
- `grade_audit_event` 在成绩或评语业务事务中写入前后值、操作者/对象快照、版本、时间及请求 ID；教师查询再次校验课程归属。该表是应用追溯记录，不具有独立于数据库管理员的防篡改保证。

- **所有主键是字符串**（设计稿 `$conventions.idType`），如 `crs_01`、`stu_0107`。
- **时间对外带时区偏移**：库里存 `DATETIME`，DTO 转 `OffsetDateTime`，输出 `2026-09-27T15:42:00+08:00`。
- **`score` 三态**：`NULL` 未录入 / 数值（含 `0`）/ 由 `scoresheet.status` 决定能否对外发布。
- **`course_group` 与 `scoresheet` 一对一**：分组是快照，成绩单挂在分组上。
- 分数 `DECIMAL(4,1)`：天然限制一位小数，服务端仍做 `0—100 且最多一位小数` 校验（三处都拦）。

---

## 八 Folio 前端（可交互）

### 8.1 怎么打开

```bash
java -jar target/student-management-system-1.0.0.jar --spring.profiles.active=h2
# 浏览器打开 http://127.0.0.1:8080/
```

在登录页「演示账号」下选 **教师** 或 **学生** 即可填入虚构教学凭据，再点「登录」。

### 8.2 已实现并实测的界面与状态

| 界面 | 路由 | 实测确认的行为 |
|---|---|---|
| 账号与安全 | `#/account/security` | 师生可访问，列出/撤销会话，按统一口令策略改密；成功后退出并重新登录 |
| 教学历史 | `#/teacher/audit` | 仅教师，课程/动作/关键字筛选与分页，包含加载、空态和错误态 |
| 登录 | `#/login` | 凭据错误 → 401 提示、**口令清空而登录名保留**；按角色落到不同页面 |
| 教师看板 | `#/teacher/dashboard` | 可按课程筛选；「继续录分」优先打开筛选范围内的待补录班级；分布可切换含草稿 / 仅已公布 |
| 我的课程 | `#/teacher/courses` | 课程名称/代码检索、待办状态筛选、排序、卡片/列表切换；统计明确保持全部本人课程的口径 |
| 课程总览 | `#/teacher/courses/{id}?view=overview` | 单课程汇总、班级待办优先级、该课程范围的成绩分布；可直达录分/成员管理 |
| 班级与学生目录 | `#/teacher/classes` | 主从视图（侧栏班级 ＋ 学生表 ＋ 分页）；删除被拒时**回填关联数**；添加学生**一次性凭据**；学号冲突**点名到人**；搜索无匹配报「本班共 6 名，0 人匹配」 |
| 课程工作台 · 成绩录入 | `#/teacher/courses/{id}` | 空框不等于零分；「下一项空分」定位本页，Enter / Shift+Enter 上下换行；逐行标记未暂存，离开前提示。点「最终确认」后须核对班级、课程与人数，再点「确认公布」 |
| 课程工作台 · 成员管理 | 同上（选项卡） | 按**加入时班级**分组、`hasDraftScore` 决定能否移除、BR05 快照说明 |
| 课程工作台 · 已确认只读 | 同上 | **中性灰**只读条、分数变纯文本、顶栏「批量加入」消失、页脚无暂存/确认 |
| 学生我的课程与成绩 | `#/student/grades` | 78.0 已通过 / — 未公布 / 42.0 未通过 / **0.0 未通过**；四档筛选带计数；本地搜索/排序不额外请求；信息条讲清 BR08／BR15 |
| 学生单课成绩详情 | `#/student/courses/{id}` | 只读本人数据；草稿不下发、不显示；0.0 与「未公布」分开；公开评语可单独查看并刷新 |
| 个人成绩单、账号安全、教学历史 | `#/student/report` | 只列本人已公布课程与评语；A4 打印不含导航或按钮 |

### 8.3 关键交互（评审看点）

1. **三种分数形状**：未录入＝白底虚线框、有值＝实底粗体、非法＝白底红边红字。**不只靠颜色**区分（BR08）。
2. **未公布不泄露**：学生页未公布课程只画一条破折号，服务端本来就只给 `score: null`。
3. **并发冲突并列两个动作**：旧版本暂存被拒时，页面上出现「保留我填的」「查看最新值」，**页面不替教师做决定**，输入值仍留在框里（BR12）。
4. **学生页只加载一次**：设计稿要求「四块内容共用同一次加载」，所以学生页数据取一次就缓存在内存里，
   切筛选在本地过滤——**切筛选不再发请求**（`tools/e2e_test.py::test_switch_filter_does_not_refetch` 会盯着这件事）。
   早期实现每次切筛选都重新 fetch（而且是两次），既浪费又容易让两处口径漂移。

### 8.4 验证范围

- 本版工作台提供课程总览、成绩录入、成员管理三个可操作页签。课程总览有独立路由，可刷新恢复，并按当前课程展示录入进度和成绩分布。
- 班级新建、重命名、空班、删除与学生筛选已有 Edge E2E；图表可不依赖颜色读取。没有宣称覆盖所有浏览器或通过无障碍认证。

---

## 九 自测怎么跑（三层）

> **一条命令跑完三层**：`python -X utf8 tools/run_all_tests.py`。脚本将本次 JAR 打包到 `target/verification/`，冒烟和五组浏览器测试各起独立 H2；运行前先检查 3 项环境隔离回归，最后检查文档并汇总。加 `--skip-e2e` 可跳过浏览器层。

三层互补，不是重复：

| 层 | 要起服务 | 速度 | 别的层验不到的 |
|---|---|---|---|
| JUnit + MockMvc | 否 | ~0.5s/类 | 每个错误分支；`@Transactional` 每测回滚，可放心造数据 |
| 黑盒冒烟 | 是 | ~2s | 真实 servlet 容器、真实的 JSON 序列化 |
| 前端 E2E | 是 | ~14s | **人点得动吗**：弹窗、跳转、localStorage 会话 |


### 9.1 第一层：JUnit 5 + MockMvc 集成测试（**不需要起服务**）

```bash
mvn test
```

**133 个用例，0 失败**，分 12 个测试类：

| 测试类 | 用例 | 覆盖 |
|---|---|---|
| `AuthApiTest` | 17 | E1-1／E1-2／E2-1、BR01 角色判定、BR14 退出、X-01 双向越权 |
| `CourseApiTest` | 14 | E3-1～E3-3、BR02 只列本人、BR06 有成员不可删、BR13 统计口径、时区偏移 |
| `DirectoryApiTest` | 23 | E4-1～E4-7、BR04 原子性与一次性凭据、BR06 两类删除闸、搜索/分页 |
| `WorkspaceApiTest` | 21 | E5-1～E5-7、BR08 null≠0、BR10 锁定只读、BR12 并发冲突、批量加入 |
| `StudentSelfApiTest` | 11 | E6-1／E6-2、BR15 不下发草稿、BR08 0 分计未通过、筛选无匹配 |
| `DeleteGuardMapperTest` | 6 | 删除闸门**在 SQL 里**是否真的拦得住（有成员 / 有学生 / 有成绩时影响 0 行；不存在的 ID 不抛异常） |
| `IdGeneratorTest` | 3 | 发号器契约：从种子值递增、四类序号互不干扰、连取 20 次不重复 |
| `GradebookApiTest` | 6 | 零值与空课程、分段边界、读写归属、CSV 内容、评语版本、学生可见性 |
| `EnterpriseAuthApiTest` | 15 | Argon2id、持久会话、空闲/绝对到期、本人撤销、在途撤销、改密与 Unicode/空格口令 |
| `AuthConcurrencyTest` | 2 | 教师/学生旧凭据登录等待改密提交后必须失败 |
| `ProductionPolicyApiTest` | 3 | 生产关闭注册、统一长度策略、随机初始口令与摘要存储 |
| `GradeAuditApiTest` | 12 | 暂存/公布/评语追溯、归属和角色隔离、筛选分页、请求 ID 与事务回滚 |

隔离方式：常规 MockMvc 用例在 H2 与 `@Transactional` 回滚下运行；生产策略用例单独加载关闭演示和注册的配置。并发用例使用独立事务、账号行锁及显式清理，验证改密提交后旧凭据不能补发会话。JUnit 不使用共享 MySQL 服务。

> **这套测试已经抓到过一个真 bug**（记录在第 9.7 节），这是它比"肉眼看接口返回"更有价值的地方。

### 9.2 第二层：黑盒冒烟（**需要先起服务**）

```bash
# 1. 起服务（h2 profile）
java -jar target/student-management-system-1.0.0.jar --spring.profiles.active=h2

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
pip install playwright pytest

# 起服务后，另开窗口
python -m pytest tools/e2e_test.py -v
```

原型套件共 **11 条**，部分关键场景如下。另有 **5 条**成绩册 E2E（分组跳转、CSV 与报告、窄屏筛选、评语冲突、公布后刷新与打印）、**6 条**原工作区 UX（登录口令、键盘录分、手机导航、批量预检、公布复核、快速搜索），以及 **18 条**课程深化测试（课程搜索/状态/视图、总览统计与范围、表格格式与校验、预览取消/编辑生命周期、103 人跨页暂存保留未修改成绩、版本冲突和公布竞态、批量扫描期成员变化、学生详情保密/筛选、手机与平板布局）。可在独立种子上单跑 `python -m pytest -q tools/learning_ui_test.py`；推荐使用总入口自动隔离。

| 用例 | 验什么 |
|---|---|
| `test_login_lands_on_role_page` | 教师落看板／学生落成绩页；轨道导航项按角色不同（4 项 vs 2 项） |
| `test_course_list_stats` | 三项统计 15 / 3 / 6 与种子数据一致 |
| `test_workspace_null_vs_zero` | **未录入=虚线空框、0 分=实底框**（查 `hasvalue` 类，不靠颜色） |
| `test_guarded_route_redirects_to_login` | 未登录进受保护路由 → 回登录页，且页面上没有业务数据 |
| `test_demo_chain_save_confirm_then_student_sees_score` | **演示主链**：录入 → 暂存(v6→v7) → 确认 → 只读 → 学生侧由「未公布」变「78.0 已通过」 |
| `test_directory_create_class_then_empty_state` | 新建班级弹窗 → 空班态（绿条：0 人可删）→ 重命名 → 删除成功 |
| `test_directory_name_conflict_inline` | 名称重复：错误落字段、弹窗不关、班级数不变 |
| `test_directory_search_no_match` | 回显搜索词 +「本班共 6 名，0 人匹配」，顶栏人数不跟着变 0 |
| `test_directory_delete_rejected_shows_relation` | 删除被拒时回填关联数（BR06） |

⚠️ **重复跑之前要重启服务**：`test_demo_chain_...` 会真的把 crs_01 的 1 班成绩单**最终确认**（不可逆）。
脚本里已加保护——检测到已锁定就 `pytest.skip`，不会误报失败。

企业 UI 另有 **29 条**用例（4 条真实 JAR 集成、25 条静态页面与受控 API 测试），覆盖师生导航、改密、会话撤销、审计筛选、生产选项失败默认关闭、旧请求/401 和跨标签登录切换隔离。

### 9.4 并发探针

```bash
python tools/concurrency_probe.py                    # 默认压「暂存」的乐观锁闸门
python tools/concurrency_probe.py --target confirm    # 压「最终确认」
python tools/concurrency_probe.py --target bulk -n 8  # 压「按班批量加入」的幂等性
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

脚本新建随机回环端口的 MySQL 8.4 容器，各场景使用独立数据库，退出仅清理本次创建的容器 ID。它验证：空库 V1→V2 且无演示种子；旧库拒绝自动 baseline，显式 baseline 后保留成绩、NULL/0、评语与序号；离线口令预览/转换、首教师引导；数据库/JVM 重启后的会话、到期、撤销与改密；四类并发、冒烟与五组浏览器回归。不会复位已有 MySQL 服务。实际运行结果见[企业化一期验收报告](../02-交付报告/企业化一期验收报告.md)。

### 9.6 边界态审计（哪些"空"和"错"真的看过）

界面上的空态和错误态最容易"代码写了但没人看过"。这一轮逐个在浏览器里点开确认：

| 状态 | 怎么到达 | 结果 |
|---|---|---|
| 未知路由 `#/nonsense-path` | 地址栏直接改 | 回落看板 ✔ |
| 不存在的课程 `crs_99` | 地址栏直接改 | 「读取失败 / 该课程已被删除 / NOT_FOUND · req-xxx / 数据没有丢失」＋重试按钮 ✔ |
| 0 成员的课程（`crs_04`） | 直接打开 | 「这门课还没有成员」＋说明"成员由按班批量加入建立分组"＋按钮 ✔ |
| 搜索无匹配 | 搜索框输入不存在的学号 | 「本班共 6 名，0 人匹配」＋清除搜索 ✔ |
| 筛选无匹配（学生侧） | 筛「未通过」 | 「当前筛选没有课程」＋清除筛选 ✔ |
| 「作业」「设置」页签 | 点它们 | `disabled` ＋ 悬停提示「本期不做（设计稿留白页签，保留版式）」✔ |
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
| **Q01** | 能否修改课程基础信息 | 不提供任何编辑入口与端点（S23 不排开发） |
| **Q04** | 成绩单锁定后能否新增成员 | **做成配置开关**，不写死规则：`app.rules.q04-reject-new-member-when-locked`（默认 `false`＝不拒绝）。评审定稿后改这一处即可，见 `MemberService.rejectWhenLockedIfConfigured` |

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
| 口令存储 | Argon2id，生产随机初始口令，旧口令离线转换 | 配套泄漏口令检查、恢复流程与集中限流 |
| 会话 | JDBC 持久化、仅存摘要、服务端到期与撤销 | 前端 Bearer 仍可被 JS 读取；评估 HttpOnly Cookie/CSRF、SSO/MFA |
| 分页 | `LIMIT/OFFSET` | 数据量大时改游标分页 |

### 5）另外两点已实现但值得复核

- `/api/me` 比 mock 多返回一个 `department`（教师部门／学生当前班级），顶栏用户条需要它；其余字段与 mock 完全一致。
- `auth/logout` 是设计稿没列的补充端点（外壳的退出按钮需要）。若不想要，删掉 `AuthController.logout` 即可，不影响其它接口。

---

### 安全加固（2026-11-16，已实测）

| 项 | 加固前 | 加固后 | 实测证据 |
|---|---|---|---|
| CORS | `allowedOriginPatterns("*")` + `allowCredentials(true)`（任意站点可带凭据调用） | 改由 `app.cors.allowed-origin-patterns` 控制，**默认仅本机**：`http://localhost:[*],http://127.0.0.1:[*]` | `Origin: http://evil.example.com` → 响应无 `Access-Control-Allow-Origin`；`http://localhost:5173` → 放行 |
| H2 控制台 | `enabled: true`（未限制来源） | 加 `settings.web-allow-others: false`，只监听本机；仅 h2 演示 profile 加载 | 见 `application-h2.yml` |
| SQL 日志 | 生产 profile 也是 `com.example.sms.mapper: DEBUG`（会打印登录名、分数等参数） | 生产默认 `INFO`；要看 SQL 时用 `--logging.level.com.example.sms.mapper=DEBUG` 临时打开 | 改造后启动日志中 `==> Parameters` 行数为 **0** |

> 前端单独部署到别的域名/端口时，启动加 `--app.cors.allowed-origin-patterns=http://192.168.1.10:5173`。
> 不配就是仅本机；IPv6 回环 `[::1]` 不在默认白名单，需要时显式加上。

## 十一 期末版的边界

前端与后端已接通，企业化一期覆盖账号安全、教学追溯和可复现生产迁移。Q01、Q04 仍以课程评审意见为准。SSO/MFA、租户隔离、集中限流、外部防篡改审计、容量压测及正式备份恢复演练未纳入本轮；测试通过不等同于生产认证。部署前按[企业部署运行手册](../02-交付报告/企业部署运行手册.md)使用独立生产数据库，验证备份、TLS、秘密注入和回滚。历史审计报告保留当时数字，本轮证据见[企业化一期验收报告](../02-交付报告/企业化一期验收报告.md)。

## 十二 文档一致性检查

```bash
python tools/check_docs.py
```

它把"代码里的真实数字"和"文档里写的数字"对一遍，检查四类含义明确的约束：

| 检查 | 抓什么错 |
|---|---|
| 总览表 | 根 README §8、本文件 §一 里"接口/表/类/Mapper"的总数写错 |
| 测试分类表 | 行数与声明的类数不符、各行用例数之和与总数不符、**同一个测试类出现两次** |
| 图片引用 | 报告里 `![](实验报告截图/xxx.png)` 的路径不存在 |
| 部署契约 | V1 来源、双 schema、V2 增量、生产配置、种子与离线管理命令不一致 |

> 第二类是有来历的：一次核对时发现表格里 `DeleteGuardMapperTest` 出现了两次——
> **数字加总正好对**（86），但行数是 8 而文档写"7 个测试类"。这种"数字对、结构错"最容易漏。

自检过：故意把接口数改成 99、再插一行重复的测试类，检查器报出 4 个问题并点名重复的是哪个类；
恢复后立刻回到"全部一致"。所以它不是一个永远输出 OK 的摆设。
