# 第 12 组 · 待办验收记录

2026-12-16　[产品待办](../../TODO.md) · [本周 Sprint](../../SPRINT.md) · [工程导航](../../docs/README.md) · [脚本说明](../../backend/tools/README.md)

**[代理复测通过，准予合入 main](代理放行.md)。** 12 月 16 日修复窄屏筛选误触后，用 `75c48a27…` 构建完成四轮排课和六组触摸模拟。以下各表保留修复前的回归范围和各轮构建信息。

本次验收覆盖本地工作区。报告中的账号、名册、分数和历史记录都来自隔离测试库。每份报告保留当次使用的构建或对照条件。后续修正包括平行班班号、审批学期筛选、日期输入校验、提醒去重和批量建档的会话复核。复跑前请重新打包，避免沿用以前的缓存包。

## 自动回归

| 执行范围 | 结果 |
|---|---|
| 完整浏览器轮次 | 21 个套件共 288 项通过。覆盖三端、成绩册、录分、导入、教务、排课、动效和慢请求竞态。包含早期版本的审批与批量开课用例 |
| 补入撤权测试后的后端全量回归 | 37 个测试类展开 349 项，失败、错误、跳过均为 0。另通过 73 项验收工具和环境隔离检查、92 项黑盒冒烟 |
| HTTP 接口 | [H2](H2接口.md) 和 [MySQL](MySQL接口.md) 各 86 / 86。升级验证覆盖 V4 至 V7，分别新增 1,001 门课和 1,001 条通知后回查尾页 |
| MySQL 8.4.11 后端专项 | 空库迁移、旧库显式建立基线、凭据转换、重启、会话撤销及 92 项冒烟检查通过。另核对不同课程独立选课、排课写入等待、课考冲突、反向队列、重复审批、10 轮四人争一席，以及并发暂存、公布、整班加入和新建 |
| 触摸模拟 | 390 × 844 的 Edge 浏览器中，103 个目录结果翻到第 3 页，26 条通知读完最早一条后余 25 条未读。第 2 页选课后通过主导航查看成绩，筛选后打开详情核对未公布状态，返回时筛选词和唯一结果均保留 |
| 上轮验收构建的浏览器专项 | 教务筛选 4 项、批量开课与录分提示 3 项、教务成绩 3 项、教务中心 7 项、成绩册 6 项、教学洞察 63 项，合计 86 项通过 |

各轮的重叠用例不累加。浏览器全量轮次完成后，对入口筛选、班号、日期和审批提示的修改另作专项复查。上轮验收构建的 SHA-256 为 `f93d131b781abbc4860e17328527a52f754903c085937ce32286fdc0720576f7`。逐项比对 JAR 内的应用文件，和跑完 349 项检查的构建仅相差 `results.js` 中未归档学期的筛选处理。两个数据库的接口复测、浏览器专项和双实例站内提醒都使用上轮验收构建。

## 本次合入后保留的人工核查

| 编号 | 已准备 | 还需完成 |
|---|---|---|
| T01 | [排课交叉试用记录表](../2026-12-16-排课交叉试用记录.md)和[试用工具回归](../../backend/tools/trial_ui_test.py) | 两位排课人员交换方法，共 4 轮，当前 0 轮。没有实际用时和漏检数据 |
| T02 | [计划分工及已有证据](../../SPRINT.md) | 本人确认实际贡献，复核人登记意见和日期。共享账号不能区分作者 |
| T03 至 T06 | 自动回归及复现入口见下表 | 组员复核结果和签字由本人完成 |
| T10 | 测试专用开关可独立验证两班 | 是否在学校启用由校方决定，默认沿用原限制 |
| T17 | [浏览器触摸检查](../../backend/tools/verify_touch.py)覆盖 390 × 844 视口 | 待真实手机检查遮挡、误触、系统返回与浏览器差异 |

## 功能与异常回归

| 编号 | 核对内容 | 证据 |
|---|---|---|
| T03、T06 | 容量 1、3、5 各 8 人固定顺序申请，逐次检查 15 次递补。两进程复核开放日和旧账号候补票 | [候补与开放日](候补与开放日.md) |
| T04 | 换班失败保留原席和请假，成功时原班按序递补 | [换班回归](../../backend/src/test/java/com/example/sms/schedule/SectionSwitchTest.java) |
| T05 | 调额核对在册、教室、考试、旧版本、通知与递补 | [开课生命周期](../../backend/src/test/java/com/example/sms/campus/CourseLifecycleTest.java) |
| T07 | 教务核验后协助恢复，凭据过期和重放均拒绝，旧会话失效并留痕 | [操作说明](../../docs/account.md) · [接口测试](../../backend/src/test/java/com/example/sms/auth/AssistedRecoveryTest.java) |
| T08、T09、T13 | 1,001 门课、151 条操作和 101 条转班记录，按学期、日期和类型核对分页与办理入口。概览正文缩小 95.74%，最终轮中位耗时从 73.17 变为 73.73 毫秒 | [概览对照](教务概览.md) · [浏览器测试](../../backend/tools/office_ui_test.py) |
| T10 | 仅在测试中开启 `--sms.allow-parallel-sections=true`。班号、名单、候补、课表、成绩互相独立，同学期不重复选入同科 | [规则](../../docs/courses.md) · [双班核对](../../backend/src/test/java/com/example/sms/campus/ParallelSectionsTest.java) |
| T11 | 预览冲突周、排队位置和换班风险，提交时重新核验 | [选课预览](../../backend/src/test/java/com/example/sms/schedule/EnrollmentPreviewTest.java) |
| T12 | 教师批量新建、教务跨学期复制，逐行提示错误，录分异常定位到学生 | [操作说明](../../docs/course-batch.md) · [浏览器测试](../../backend/tools/course_batch_ui_test.py) |
| T14 | 仅向相关学生发送站内提醒。复查选课资格、已读、改期、重复扫描和成绩公布 | [双实例实测](候补与开放日.md) · [选课与考试](../../backend/src/test/java/com/example/sms/schedule/StudentRemindersTest.java) · [公布去重](../../backend/src/test/java/com/example/sms/campus/ParallelSectionsTest.java) |
| T15 | 并发、异常和回滚的专项用例由 35 增至 45。所选 4 类命中 207 / 260 个分支，仍有 53 个未命中 | [专项范围与剩余分支](异常回归.md) |

## 容量与恢复边界

| 编号 | 本机结果 | 范围 |
|---|---|---|
| T16 | [首轮](混合压测.md)与[上轮验收构建复测](混合压测复测.md)每档均为 120 人，1、8、24 并发全部完成。48 并发分别有 9 次、20 次登录限流，均未超录或重复候补 | 同一回环地址，限流后未重试。成功包含进入候补。未取得学校峰值和部署规格 |
| T18 | [持续写入与跨系统恢复](跨系统恢复.md)核对源库、备份、恢复库以及写入时间线，保留成绩快照 | Docker Linux 虚拟机至独立 Windows MySQL，同一物理机。快照后的写入需另外回放日志，未验证物理主机失效 |
| T19 | [数据库和网关切换、回切](故障切换.md)核对名单、会话、审批与审计 | 同机受控故障，隔离旧主后才允许写入。未测跨机网络分区或全自动接管 |
| T20 | [建档对照](批量建档.md)检查历史编号、共享锁等待和 5 张原票。建档事务内重新核对会话，撤权后不创建学生账号。另附[100 人复测](建档权限复测.md) | 合成历史库。[只读核查 SQL](../../backend/sql/audit_waitlist_identity.sql)只标出疑似旧票，不自动改写生产记录 |

## 复现

在 `backend` 下用 PowerShell 运行。需要 JDK 17、Maven、Python 和项目测试依赖、Edge 以及可用的 Docker。完整命令和隔离约束见[测试说明](../../backend/tools/README.md)。报告另写入 `target`，保留本次原始记录。

```powershell
python -X utf8 tools/run_all_tests.py --build-dir target/acceptance --workers 3
$jar = 'target/acceptance/student-management-system-1.0.0.jar'
$dir = 'target/acceptance/reports'
New-Item -ItemType Directory -Force -Path $dir | Out-Null
python -X utf8 tools/verify_routes.py --jar $jar --output "$dir/h2.md"
python -X utf8 tools/verify_mysql.py --jar $jar --workers 2 --skip-e2e
python -X utf8 tools/verify_upgrade.py --jar $jar --output "$dir/mysql.md"
python -X utf8 tools/verify_waitlist.py --jar $jar --output "$dir/waitlist.md"
python -X utf8 tools/verify_touch.py --jar $jar
python -X utf8 tools/verify_login_enrollment_load.py --jar $jar --output "$dir/mixed.md"
python -X utf8 tools/verify_history_import.py --jar $jar --output "$dir/history.md"
python -X utf8 tools/verify_failover.py --jar $jar --output "$dir/failover.md"
```

[H2 接口](H2接口.md)和 [MySQL 接口](MySQL接口.md)按运行时 HTTP 方法与路径核对。概览性能对照需另备未分页的旧包，见[两包比较](教务概览.md)。并发和耗时测量应单独运行。

T18 在 Windows 上另备官方 MySQL 8.4.11 便携版，解压后将 `--mysql-bin` 指向其中的 `bin`。脚本生成临时数据目录，不连接日常使用的 MySQL。

```powershell
python -X utf8 tools/verify_live_restore.py --jar $jar --mysql-bin target/mysql-8.4.11-winx64/bin --output "$dir/restore.md"
```
