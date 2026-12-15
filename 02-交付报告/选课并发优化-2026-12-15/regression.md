# 分套件验收明细

[返回验收报告](README.md) · [按命令复现](../../backend/tools/README.md)

## 浏览器、交互与动效

按成功运行的套件汇总。一次用例跨数据库执行两次时各计入对应列。补测、重复构建、额外的请求延迟实验均不重复计数。网络模拟、前端本地检查和动效时钟测试也在表内，部分用例无需访问数据库。

| 套件 | H2 验收 | MySQL 验收 |
|---|---:|---:|
| 原型 E2E | 11 | 11 |
| 成绩册 E2E | 6 | 6 |
| 工作区 UX | 10 | 10 |
| 录分与响应式布局 | 9 | 9 |
| 课程深化 UX | 37 | 37 |
| 企业 UI | 30 | 30 |
| 目录交互 | 31 | — |
| 目录完整流程 | 4 | 4 |
| 动效 UI | 22 | 22 |
| 教学洞察 | 62 | 62 |
| 导入列映射 | 5 | 5 |
| 教务中心 | 5 | 5 |
| 排课考勤选课 | 5 | 5 |
| 教务成绩 | 3 | 3 |
| 动效时钟 | 2 | 2 |
| 交互与网络 | 16 | 16 |
| 慢请求竞态 | 6 | 6 |
| **合计** | **264** | **233** |

- MySQL 常规回归 220 项，另在独立测试库运行教务中心、排课考勤选课和教务成绩共 13 项。
- 目录交互的 31 项只在 H2 总入口运行。两种数据库都执行了目录完整流程的 4 项测试。
- 两组各 92 项 HTTP 冒烟、60 项验收脚本检查、逐条接口与并发演练另计。

## Java 测试

从最新 H2 构建的 22 份 Surefire XML 读取。参数化用例按执行次数展开，失败、错误和跳过均为零。

| 测试类 | 通过 |
|---|---:|
| AuthApiTest | 17 |
| AuthConcurrencyTest | 2 |
| CampusApiTest | 8 |
| CourseApiTest | 14 |
| CoverApiTest | 3 |
| DeleteGuardMapperTest | 6 |
| DirectoryApiTest | 23 |
| DirectoryOperationsTest | 43 |
| EnrollmentRulesTest | 9 |
| EnterpriseAuthApiTest | 20 |
| GradeAuditApiTest | 12 |
| GradebookApiTest | 6 |
| H2RuntimeIsolationTest | 1 |
| IdGeneratorTest | 3 |
| ProductionPolicyApiTest | 3 |
| ResultsApiTest | 11 |
| ResultsRaceTest | 1 |
| RosterIntegrityTest | 8 |
| ScheduleApiTest | 18 |
| ScheduleConcurrencyTest | 1 |
| StudentSelfApiTest | 11 |
| WorkspaceApiTest | 25 |
| **合计** | **245** |
