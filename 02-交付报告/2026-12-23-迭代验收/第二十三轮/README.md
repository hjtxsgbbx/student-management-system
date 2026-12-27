# 第二十三轮复验指南

[本轮结果](../第二十三轮.md) · [两笔请求同时争用](mysql/README.md) · [三个时机分别插入占用](staged/README.md) · [窄屏键盘重试](focus/README.md)

## 离线核对

完整解压 Folio-evidence.zip，保持各轮目录的相对位置。从本目录运行下列命令，使用 Python 3.12。将 D:/Folio 替换为放置 Folio-source.zip、Folio-trial.zip 与 Folio-standalone.bundle 的目录。

~~~powershell
python -B -X utf8 verify_round.py --distribution D:/Folio
~~~

末行是 `PASS R23 concurrent approvals, MySQL interleavings, keyboard retry, recovery and earlier records`。省略 --distribution 仅核对记录。离线核对使用归档中的脚本、采样和摘要，不重新启动应用或读取已释放的数据库。运行前应核对来源。清单只能用于内容比对，无法证明签发人身份。

应用和三个软件交付物沿用[第二十二轮](../第二十二轮/README.md)，新增验收材料和历史引用 validation/r23。增量 Git 历史需要 3d54e15 所在的原主线历史。独立源码 Git 包可以单独克隆。验收说明、独立评委意见和截图均收入验收 ZIP。

## 重做数据库试验

试用包解出的 app.jar 与源码和验收目录配套使用。独立解压源码后将验收材料中的 02-交付报告 放在 backend 同级。从 backend 目录运行，依赖 Windows、Python 3.12、Java 17 和 MySQL 8.4.11 原生二进制目录。临时目录需可写，路径使用 ASCII 字符。程序使用临时数据目录和独立的本机端口。不要传入现有数据库的数据目录。

~~~powershell
$dir = '../02-交付报告/2026-12-23-迭代验收/第二十三轮'
$jar = 'D:/Folio/Folio/app.jar'
$mysql = 'D:/MySQL/bin'
$job = Join-Path $env:TEMP ('folio-r23-' + [guid]::NewGuid())
New-Item -ItemType Directory -Path $job
python -B -X utf8 tools/verify_local_reliability.py --mysql-bin $mysql --jar $jar --output "$job/load.md" --samples "$job/samples.json"
python -B -X utf8 "$dir/verify_samples.py" $job
python -B -X utf8 tools/verify_live_restore.py --windows-source --mysql-bin $mysql --jar $jar --output "$job/live.md"
python -B -X utf8 "$dir/log_gap.py" --mysql-bin $mysql --out "$job/log-gap.json"
~~~

[九批报名](load.md)的分位数从[逐次记录](samples.json)独立复算。实测受启动、预热和同时进行的本机任务影响，不据此给出生产容量。现场写入数量和时间会变化。

[业务恢复](live.md)先验快照，再在独立实例回放两段日志，核对学期和教务记录、课程名单、成绩、作业和回访。另一次[断档检查](log-gap.json)专用两台同机 MySQL 实例和一张探针表，生成三段日志，只复制首尾两段。调用现有 log_range 时应报日志序列不完整，目标行数仍为 0。补回中段后开启校验和验证，按原位点回放，源端和目标的三条编号须一致。两个实验分开，断档检查没有恢复完整业务库，也没有切断正在使用的业务实例。
