# 用 FET 独立复核四周补课

本轮从[学序的五条浏览器记录](../comparison/manual.json)重新生成 8 份 XML，逐份运行 Windows 64 位 FET 7.14.1。原窗口两次只排出前两周。对每个候选起点分别检查 90 分钟内是否与占用重叠，后两周可行数均为零。调整窗口或单独指定后两周时间后，另六次都排满，软冲突为零。

## 同题条件和结果

按[两组原始占用](../comparison/README.md)把四个周一各建为一天，明德楼 302 容量 90，李明给一个 8 人集合上 JavaWeb 应用开发。网格为 06:00–18:30，每格 15 分钟，每次连续 6 格。已有课在 FET 中对应教室禁用区间，允许上一场结束时立即开课。日期、房间和时间约束权重均为 100%。

每行链接到这次导出的原始 CSV。同目录保留输入 `input.fet`、命令行输出 `stdout.txt` 和冲突报告 `input_soft_conflicts.txt`。时间是允许或实际的**开课时刻**，按第 1 至 4 周排列。

| 试验 | 允许范围 | 枚举可行数 | FET 实排 |
|---|---|---|---|
| [A 原窗口](data/a-original/input_timetable.csv) | 各周 06:00–12:00 | 25、14、0、0 | 07:30、12:00、缺、缺 |
| [B 原窗口](data/b-original/input_timetable.csv) | 同上 | 13、8、0、0 | 07:30、06:00、缺、缺 |
| [A 手填](data/a-manual/input_timetable.csv) | 前两周同上，后两周限 14:00、15:00 | 25、14、1、1 | 07:30、11:00、14:00、15:00 |
| [B 手填](data/b-manual/input_timetable.csv) | 同上 | 13、8、1、1 | 07:30、06:45、14:00、15:00 |
| [A 拆单窗口](data/a-split/input_timetable.csv) | 前两周 06:00–12:00，后两周 11:00–17:00 | 25、14、13、9 | 07:30、12:00、14:30、16:30 |
| [B 午间窗口](data/b-noon/input_timetable.csv) | 各周 09:00–15:00 | 1、1、5、1 | 09:00、10:30、14:45、15:00 |
| [A 扩窗](data/a-wide/input_timetable.csv) | 各周 06:00–15:00 | 37、26、5、1 | 12:15、14:30、14:30、15:00 |
| [B 扩窗](data/b-wide/input_timetable.csv) | 同上 | 13、8、5、1 | 07:30、06:45、15:00、15:00 |

原窗口取 A 的未提交探测和 B 重提前的查询。两次均用满 2 秒，退出码为 0，取最高完成度的部分课表。[A](data/a-original/input_soft_conflicts.txt) 和 [B](data/b-original/input_soft_conflicts.txt) 都缺第 3、4 周。单靠超时或退出码无法判定可行性。手填行仅锁定重提时实际填入的后两周。A 拆单合并两次查询范围一次求解。扩窗两行只在 FET 执行。

B 午间窗口有 5 个完整组合，差异都在第 3 周。[学序](../comparison/paired-new-plan1.png)选了 14:00，FET 选了 14:45，均满足硬约束。FET 未设置贴近查找起点的偏好。这里只比较可行性，不推断算法优劣、人工效率或整校排课能力。旧单关联、审批和师生回查仅在学序执行。

## 复核与复跑

[来源记录](origin.json)保留本机存档的 [FET 官方下载页](https://lalescu.ro/liviu/fet/download.html)、对应安装包和命令行程序摘要。复跑前已逐一核对，未联网下载或随报告附带程序。[运行清单](data/manifest.json)关联冻结 JAR、各条采集记录、[生成脚本](../../第十三轮/fet/run.py)、6 个固定种子、2 秒时限和所有输入输出摘要。每个场景只运行一次，部分解及时戳可能变化。

在 `backend` 下使用 Python 3.12。第一条 Python 命令离线核对本轮已存记录。后续命令承接[学序复跑](../comparison/README.md)，使用本机已有 7.14.1 安装包存档及解压目录。新一轮输出目录应尚不存在。

```powershell
$root = '../02-交付报告/2026-12-23-迭代验收'
$check = "$root/第十九轮/comparison/verify.py"
python -B -X utf8 $check
$out = 'target/assessment/r19release/compare-work/replay'
$fet = 'target/assessment/fet5'
$cli = "$fet/app/fet-7.14.1/fet-cl.exe"
$origin = Get-Content -Raw -Encoding UTF8 "$root/第十九轮/fet/origin.json" | ConvertFrom-Json
if ((Get-FileHash "$fet/archive.bin").Hash -ne $origin.archiveSha256) { throw '安装包摘要不符' }
if ((Get-FileHash $cli).Hash -ne $origin.cliSha256) { throw '程序摘要不符' }
python -B -X utf8 "$root/第十三轮/fet/run.py" --cli $cli --source "$out/ui" --out "$out/data"
if ($LASTEXITCODE -ne 0) { throw 'FET 采集失败' }
python -B -X utf8 $check --source "$out/ui" --data "$out/data"
```
