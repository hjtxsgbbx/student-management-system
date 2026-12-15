# 分套件实测记录

[回到验收报告](README.md) · [复测步骤](../../backend/tools/README.md)

## Java 回归

下表按 Surefire 报告统计实际执行数，参数化测试按展开结果计入。

| JUnit 测试类 | 执行数 | 失败 | 错误 | 跳过 |
|---|---:|---:|---:|---:|
| GradeAuditApiTest | 12 | 0 | 0 | 0 |
| AccountRecoveryTest | 9 | 0 | 0 | 0 |
| AuthApiTest | 17 | 0 | 0 | 0 |
| AuthConcurrencyTest | 4 | 0 | 0 | 0 |
| BrowserSessionTest | 4 | 0 | 0 | 0 |
| EnterpriseAuthApiTest | 20 | 0 | 0 | 0 |
| ProductionPolicyApiTest | 3 | 0 | 0 | 0 |
| CampusApiTest | 8 | 0 | 0 | 0 |
| CourseLifecycleTest | 9 | 0 | 0 | 0 |
| PortalPagingTest | 2 | 0 | 0 | 0 |
| CourseApiTest | 14 | 0 | 0 | 0 |
| CoverApiTest | 3 | 0 | 0 | 0 |
| DeleteGuardMapperTest | 6 | 0 | 0 | 0 |
| DirectoryApiTest | 23 | 0 | 0 | 0 |
| DirectoryOperationsTest | 43 | 0 | 0 | 0 |
| GradebookApiTest | 6 | 0 | 0 | 0 |
| H2RuntimeIsolationTest | 1 | 0 | 0 | 0 |
| IdGeneratorTest | 3 | 0 | 0 | 0 |
| PublicationRulesTest | 4 | 0 | 0 | 0 |
| ResultsApiTest | 11 | 0 | 0 | 0 |
| ResultsRaceTest | 1 | 0 | 0 | 0 |
| EnrollmentRulesTest | 15 | 0 | 0 | 0 |
| ScheduleApiTest | 23 | 0 | 0 | 0 |
| ScheduleConcurrencyTest | 2 | 0 | 0 | 0 |
| StudentSelfApiTest | 11 | 0 | 0 | 0 |
| RosterIntegrityTest | 8 | 0 | 0 | 0 |
| WorkspaceApiTest | 27 | 0 | 0 | 0 |
| **合计** | **289** | **0** | **0** | **0** |

## HTTP 与界面

H2 和 MySQL 各通过 92 项黑盒冒烟，另有 60 项测试工具和环境隔离检查。以下为浏览器、交互和动效时钟测试。两个数据库的套件范围不同，横线表示该环境下未列为独立套件。跨库重复运行不计为新功能。

| 套件 | H2 | MySQL |
|---|---:|---:|
| 原型 E2E | 11 | 11 |
| 成绩册 E2E | 6 | 6 |
| 工作区 UX | 10 | 10 |
| 录分与响应式布局 | 9 | 9 |
| 课程深化 UX | 37 | 37 |
| 企业 UI | 31 | 31 |
| 目录交互 | 31 | — |
| 目录完整流程 | 4 | 4 |
| 动效 UI | 22 | 22 |
| 教学洞察 | 62 | 62 |
| 导入列映射 | 5 | 5 |
| 教务中心 | 6 | 6 |
| 排课考勤选课 | 6 | 6 |
| 教务成绩 | 3 | 3 |
| 动效时钟 | 2 | 2 |
| 交互与网络 | 16 | 16 |
| 慢请求竞态 | 6 | 6 |
| **合计** | **267** | **236** |

## 服务和会话

以下摘录自独立测试进程。仅保留校验状态和统计，不包含凭据或容器名称。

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
PASS H2: 2 ordered cases, 20 races (save first 7, remove first 13)
PASS MySQL: 2 ordered cases, 20 races (save first 9, remove first 11)
PASS: probes, UID 10001, JAR, V1–V7, empty school and production auth flags
PASS: shared login rate limit across both nodes
PASS: HTTPS origin, Secure cookie and CSRF across primary stop
PASS: same gateway after primary stop, first successful GET 2.05s, standby logout
PASS: teacher bootstrap, login, restart, session persistence and revocation
PASS directory with 103 hits: page 3, transfer selected
PASS notifications 26 hits: last page, open oldest, unread = 25
PASS enrollment page 2, joining and checking unpublished grades with touch emulation
```
