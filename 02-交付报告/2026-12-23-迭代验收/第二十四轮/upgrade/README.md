# 已有 V11 库升级到 V12

[应用与数据库记录](result.json) · [现场复跑](probe.py) · [离线核验](verify.py)

两版 JAR 在同一临时 MySQL 8.4.11 实例依次运行，使用 prod 配置及回环随机端口。先用上一版在空库跑完 V1 至 V11，再写入一条正好 500 个汉字的历史记录。替换新版后再启动两次。三个 JVM 启动后都要等就绪探针返回 UP。每次观察包括表引擎、列定义、历史迁移版本、脚本名、校验值、执行状态与时间及测试行摘要。

| 阶段 | 核对项 |
|---|---|
| V11 | InnoDB，utf8mb4，details 非空，最多 500 字符。500 个汉字占 1,500 字节。501 个字符写入返回 MySQL 1406 |
| V12 初次运行 | 增加 V12__schedule_log_details.sql 一项，V1 至 V11 的历史记录原样保留。原事件的编号、操作人、动作、微秒时间戳、字符数、字节数和 SHA-256 不变 |
| V12 扩容后 | 新行 4,096 个汉字占 12,288 字节。4,097 个字符返回 1406，空值返回 1048。边界写入均显式启用严格模式 |
| 新版重启和关闭后 | 46 张业务表及一张 Flyway 历史表，迁移总数仍为 12，两条测试记录与重启前一致 |

边界数据由 SQL 直接写入测试表，用于检查列宽和升级保留情况。没有测量大表升级所需时间、元数据锁或停机时长，也没有在真实业务库操作。

## 复跑

离线进入本目录执行 `python -B -X utf8 verify.py`。可追加结果文件及新版 JAR 路径，核对应用 SHA-256。

重新采集需要 Windows、Java 17、Python 3.12、MySQL 8.4.11 Win64 二进制目录。将两轮可信试用包分别解压。保留验收材料的目录结构，从本轮源码 backend 目录运行，先替换以下路径。脚本只创建临时实例，无需连接现有数据库。临时目录须可写且路径为 ASCII。输出使用新文件。

~~~powershell
$dir = '../02-交付报告/2026-12-23-迭代验收/第二十四轮/upgrade'
$result = Join-Path $env:TEMP ('folio-v12-' + [guid]::NewGuid() + '.json')
python -B -X utf8 "$dir/probe.py" --mysql-bin D:/MySQL/bin --old D:/V11/Folio/app.jar --jar D:/V12/Folio/app.jar --out $result
python -B -X utf8 "$dir/verify.py" $result D:/V12/Folio/app.jar
~~~
