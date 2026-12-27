# MySQL 实测 · B 组「只往后找 6 小时」

本轮交付 JAR 在 Windows MySQL 8.4.11 和无头 Edge 159.0.4402.72 上跑通 `paired-forward`。四周原申请均为 09:00–10:30。教务驳回后，教师在原单点击新入口，检查预览并重新送审。教务从审核页通过，教师与学生各自刷新课表，逐日查看。三个角色均使用独立浏览器上下文。关闭测试 JVM 后，脚本通过 MySQL 客户端再读申请与课次。

| 日期 | 预览、审批、师生课表及 MySQL 一致的时段 | 较原单延后 |
| --- | --- | --- |
| 2038-01-04 | 09:00–10:30 | 0 分钟 |
| 2038-01-11 | 10:30–12:00 | 90 分钟 |
| 2038-01-18 | 14:00–15:30 | 300 分钟 |
| 2038-01-25 | 15:00–16:30 | 360 分钟 |

四周均在明德楼 302。按 15 分钟步长，四周各有 1、1、5、1 个可行起点，无共同起点。复用本轮 `comparison/verify.py` 枚举 5 个组合并校验选择。原申请保持驳回状态，新申请的 `retryOf` 指向原单，审批前未新增课次。审批后新增 4 节，原课表记录不变。教师通过接口核对每节签到名单，均与 8 人选课名单相符，尚未点名。

`result.json` 中 `addedPerAudit` 顺序为题设完成、预览、重新送审、审批后教务视角、审批后教师视角。`sqlOriginal` 和 `sqlRetry` 分别给出状态、每日零点起算的开课分钟数和课长。仅归档摘要，完整业务响应和临时截图不保留。原采集和严格校验版各跑一次，除时间和复验脚本摘要外结果相同，这里保存后一份。离线入口另用重复字段、非有限数字和整数代替布尔真的副本核验，三项均拒绝。

## 复核与重跑

在仓库的 `backend` 目录用 PowerShell 执行。第一条 Python 命令只检查已归档摘要和脚本摘要。第二条才重建并运行案例，需 Python 3.10+、项目测试依赖、Edge、Java 17 和本机 MySQL 8.4.11 Win64 二进制目录。

```powershell
$case = '../02-交付报告/2026-12-23-迭代验收/第二十一轮/mysql'
python -B -X utf8 "$case/run.py" --verify "$case/result.json"
python -B -X utf8 "$case/run.py" --out "$env:TEMP/mysql-forward-$([guid]::NewGuid()).json"
```

默认读取 `target/assessment/r21release/student-management-system-1.0.0.jar` 与 `target/mysql-8.4.11-winx64/bin`。可用 `--jar` 和 `--mysql-bin` 指定其他路径，脚本核对交付 JAR 摘要及服务端版本。Windows 的临时目录路径须为 ASCII。保留第十三轮、第二十一轮的 comparison 目录、第十九轮的 strict_build.py 和项目测试工具。

脚本复用 `verify_local_reliability.WindowsRecovery` 创建空数据目录、回环端口及临时数据库，核对实例身份后才导入项目 `sql/01-schema.sql`、平移日期后的 `sql/02-data.sql` 和 `sql/03-indexes-mysql.sql`。日期按第十三轮用例平移至 2037 秋季学期，避免真实日期变化影响四周安排。测试 JVM 使用交付包副本和 mysql 教学配置，端口由系统分配。此次只覆盖 B 组这一条路线，未覆盖其余路线、生产配置或并发场景。
