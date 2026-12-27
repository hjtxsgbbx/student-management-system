# V12 排课日志升级到 V13

2026-12-24 在 Windows 上用 MySQL 8.4.11、Temurin 17.0.18、Maven 3.9.9 和 Python 3.12.8 实测通过。每次验证都启动新的临时 MySQL 实例，使用随机回环端口和合成数据，结束后清理。此处记录迁移正确性，未测量大库耗时。

## 核对结果

以生产配置启动本次构件，指定 Flyway 目标为 12。确认已执行 V1 至 V12 后停止应用，写入 26 条测试日志。使用项目的离线 `migrate` 命令升级至 V13。成功版本顺序、47 张应用表及另计的 Flyway 历史表、引用表联合主键和事件索引均通过核对。逐行比对迁移前后的事件号、操作人、操作、详情与时间，26 条均未改变。

| 样本 | 日志数 | 课次引用 S | 申请引用 A |
|---|---:|---:|---:|
| 教务直接排课，操作人标识长 32 字符 | 1 | 1 | 0 |
| 教师直接排考，单批 100 个不同课次 | 1 | 100 | 0 |
| 教务批准补课，两个课次中一个与申请号相同，另一个也见于直接排课 | 1 | 2 | 1 |
| 不合规日志 | 23 | 0 | 0 |
| 合计 | 26 | 103 | 1 |

测试按事件号、引用类别和编号核对了全部 104 条引用。异常样本覆盖操作人角色和长度、操作名尾空格、申请号缺失或多余、类型不符、请求号错配、大小写、空课次、换行、尾随分隔符、引号与反斜杠、101 个课次和首尾重复的 100 个课次。最后两类整批跳过，申请号也没有入表。

另试写 `s`、`a`、`X`，三次均由 CHECK 拒绝。删除批准补课的测试日志后，仅关联的 3 条引用消失，另两批的 101 条引用保持原样。

在第二个实例中还执行了 V4 至 V13 的迁移段。原有 500 字日志完整保留且没有生成排课引用，离班请假归档、有效申请和历史点名通过核对。

## 复跑

从源码的 `backend` 目录执行以下 PowerShell 命令。准备好 Maven 缓存、项目 Python 测试依赖和 MySQL 8.4.11 Windows ZIP 解压目录，确保系统临时目录路径只含 ASCII 字符。构建目录应使用新的空目录。复跑仅运行这里列出的两段迁移检查。

~~~powershell
mvn -o -q "-Dsms.build.directory=$PWD/target/migrate29" "-Dmaven.test.skip=true" package
if ($LASTEXITCODE -ne 0) { throw "构建失败" }
@'
from pathlib import Path
import sys
sys.path.insert(0, "tools")
import verify_mysql as verify
import verify_upgrade as upgrade
from verify_live_restore import WindowsRecovery

jar = Path("target/migrate29/student-management-system-1.0.0.jar").resolve(strict=True)
mysql_bin = Path("target/mysql-8.4.11-winx64/bin")
database = "sms_verify_restore"
verify.check_jar(jar)
with WindowsRecovery(mysql_bin).open() as db:
    verify.verify_schedule_backfill(db, database, jar)
with WindowsRecovery(mysql_bin).open() as db:
    upgrade.previous_release(db, database, jar)
    db.admin(jar, database, "migrate", "--confirm-database", database)
    verify.check_schema(db, database)
    upgrade.check_archive(db, database)
'@ | python -B -X utf8 -
if ($LASTEXITCODE -ne 0) { throw "迁移核对失败" }
~~~

两段检查 `V12 -> V13` 与 `V4 -> V13` 应均显示 `PASS`，进程退出码为 0。下表仅标识本次迁移复测使用的文件。V13 SQL 在该 JAR 内和源码中的字节一致。

| 文件 | SHA-256 |
|---|---|
| 先行验证包 | `f5a3572af15aae9d3582ae5de7a7429ebfa18c0a1744f003550218650f3975f8` |
| 第二十九轮交付 JAR 复测同样通过两条升级路径 | `bb7ae47cb43280e0ee86238da184101a8df402c298590b8c13a8d607b8bcc14e` |
| `V13__schedule_log_refs.sql` | `22afa92e64b9ff3b0f81528de7175339adb719ed9e81ff7ee0128abf499981f2` |
| `tools/verify_mysql.py` | `9281c1397551091e7dbfeb1a0f7624649fae35a2bc8eecf3b707092cd09492ac` |
| `tools/verify_upgrade.py` | `5f132b63af71dc9a22c12e5fd174c74bcb7855bf8e6f0c795bb3ad0d290c8842` |
