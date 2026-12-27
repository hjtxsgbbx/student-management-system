# 四周补课的 FET 独立对照

**结论**　对同一教室、同一批日期和时长，原来的 09:00 查找窗口使两组的后两周都无解。换窗口或按老师手填的时间锁定后两周，FET 都能排满。B 组改以 12:00 查找时，第三周有五个可行起点，FET 选了 14:45，学序选了 14:00。两项都满足约束。单次选到不同答案，不能作为产品优劣的证据。

## 输入和边界

[生成脚本](run.py)直接读取第十三轮 Edge 测试的请求、教室时间线和占用数据。四个周一 2038-01-04、11、18、25 各建为 FET 的一天，每天固定一节 90 分钟的 JavaWeb 应用开发课，在明德楼 302 上课。以 15 分钟为一格，全天网格 06:00 至 18:30，末格从 18:15 开始。用同一教师和一个含 8 人的学生集合，教室容量 90，时间及教室约束均为 100%。已有课转作教室禁用时间。A 组占用第 2 周 09:00 至 10:30、第 3 周 06:00 至 14:00、第 4 周 06:00 至 15:00。B 组再占用第 1 周 10:30 至 16:30 和第 2 周 12:00 至 16:30。前一节结束时可立即开课。

只比较固定日期内的排课可行性。FET 采用独立命令行程序读取 XML、生成课表、导出 CSV 和冲突报告，再从文件回读。两边都保留原始输入和结果。FET 没有配置靠近原时刻的偏好，也没有模拟原单关联、审批、课堂数据保留或师生课表回查。此处不比较操作数、运行速度、真人体验或整校排课能力。

## 八次运行

四个数均按周次排列。可行起点数由[离线复核脚本](verify.py)直接检查每个 90 分钟区间与占用有无重叠。每周固定不同日期，四周之间没有其他联动约束。右列来自原始 CSV。学序实际完成审批的四条路径均在师生两端读回 09:00、10:30、14:00、15:00。

| FET 试验 | 允许开课的时刻 | 各周可行起点数 | 导出课表的开始时刻 |
|---|---|---|---|
| [a-original](data/a-original/input_timetable.csv) | 每周 06:00–12:00 | 25、14、0、0 | 07:30、12:00、缺、缺 |
| [b-original](data/b-original/input_timetable.csv) | 每周 06:00–12:00 | 13、8、0、0 | 07:30、06:00、缺、缺 |
| [a-manual](data/a-manual/input_timetable.csv) | 前两周同上，后两周分别限 14:00、15:00 | 25、14、1、1 | 07:30、11:00、14:00、15:00 |
| [b-manual](data/b-manual/input_timetable.csv) | 同上 | 13、8、1、1 | 07:30、06:45、14:00、15:00 |
| [a-split](data/a-split/input_timetable.csv) | 前两周 06:00–12:00，后两周 11:00–17:00 | 25、14、13、9 | 07:30、12:00、14:30、16:30 |
| [b-noon](data/b-noon/input_timetable.csv) | 每周 09:00–15:00 | 1、1、5、1 | 09:00、10:30、14:45、15:00 |
| [a-wide](data/a-wide/input_timetable.csv) | 每周 06:00–15:00 | 37、26、5、1 | 12:15、14:30、14:30、15:00 |
| [b-wide](data/b-wide/input_timetable.csv) | 同上 | 13、8、5、1 | 07:30、06:45、15:00、15:00 |

- original 对应 A 组的 probe 和 B 组 paired-retry 手调前的提示。[A 组](data/a-original/input_soft_conflicts.txt)和[B 组](data/b-original/input_soft_conflicts.txt)均在 2 秒时限结束后导出最高完成度的部分课表，每份 12 格。程序退出码均为 0。后两周无解可由枚举证实，仅凭超时或退出码无法判定。
- manual 读取 common-retry、paired-retry 实际提交的后两周时间，保留前两周的搜索范围。a-split 复用 common-split 两次查找的窗口，合成一个求解任务。b-noon 使用 paired-new 的四周搜索范围。其余六次运行都导出完整的 24 格课表，软冲突为零。
- wide 两行只用 FET 改变范围，观察同时覆盖 09:00 与 12:00 的查找窗口时有无可行解。学序没有执行相同的扩窗请求，不列作同条件胜负。

## 复查与复跑

[清单](data/manifest.json)记录本轮 JAR、采集汇总、单条来源、命令行程序、脚本和各组输入输出的 SHA-256。Windows 64 位 FET 7.14.1，固定六个种子，每组只执行一次。程序来自本机保存的 [FET 官方软件包](https://lalescu.ro/liviu/fet/download.html)，压缩包实测 SHA-256 为 `928cdfd5dcaf04a5fa3b2aefda658de72a0c0619acdc18904cfecd9e3693a99c`。复核每份生成报告中的版本号。交付资料不含 FET 二进制文件。

在此目录使用 Python 3.12 标准库离线执行第一条命令。后续命令用于 Windows 重新运行 FET，请把程序路径换成解压后的实际路径，输出目录需尚不存在。复核脚本会逐格校验日期、时间、授课对象、时长、教室、占用与未排记录。重跑生成时间或部分解可能变化，以可行性和完整性为判据。

```powershell
python -B -X utf8 verify.py
$src = if (Test-Path ../comparison/current/manual.json) { '../comparison/current' } else { '../comparison' }
python -B -X utf8 run.py --cli 'C:/FET/fet-7.14.1/fet-cl.exe' --source $src --out rerun
python -B -X utf8 verify.py --data rerun --source $src
```
