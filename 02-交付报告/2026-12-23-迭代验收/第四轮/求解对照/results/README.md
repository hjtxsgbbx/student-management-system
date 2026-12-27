# 第四轮原教室分周排课独立对照

112 / 112 组结果一致，差异 0 组。16 组定向边界，96 组固定种子模拟（40261223），其中共 20 组为 52 周。候选顺序和冲突周顺序另用种子 40261224 打乱。

| 模拟情形 | 组数 |
|---|---:|
| 原时间全程可用，接口应返回 null | 5 |
| 原时间冲突，存在共同可用起点 | 42 |
| 无共同起点，按周可全排 | 38 |
| 至少一周无解，应仅列出全部受阻周 | 27 |

Node 从 JAR 的 `BOOT-INF/classes/static/weekly-planner.js` 直接执行求解函数。[SciPy milp](https://docs.scipy.org/doc/scipy/reference/generated/scipy.optimize.milp.html) 调用 HiGHS，在原起点前后 180 分钟内每 15 分钟取一个同日候选，保留全部可用选项。每周必须选一个起点，12 个二元变量之和限制最大偏移步数，相邻周换时各用一个二元变量。按顺序最小化改动周数、最大绝对偏移、总绝对偏移和相邻换时次数，每次固定上一步最优值。仍相同时，按周优先较晚起点，每四周按 25 进制精确比较，固定后继续。HiGHS 单线程，最优相对间隙要求为零。

逐例核对完整起止时间、逐周偏移、汇总值或受阻周。定向用例含对称平局、末周迫使前 51 周统一提前、共同起点更远、可行周锁定、51 次切换、首尾周受阻、单周和日界。原时无冲突的 null 表示无需改排。此处仅测合成可用性网格上的函数行为，不涉及真人、生产数据、其他产品、界面、跨教室联排或服务端冲突识别。

[逐例输入和输出](cases.jsonl) 中 objective 数组依次为改动周数、最大偏移分钟、累计偏移分钟、换时次数，status 每项对应一次求解，0 表示最优，2 表示无解。[统计和摘要](summary.json) 记录文件哈希和差异编号。

Python 3.12.8，NumPy 2.5.3，SciPy 1.18.1，HiGHS 1.12.0，Node v24.11.1。SHA-256 如下。

| 文件 | SHA-256 |
|---|---|
| student-management-system-1.0.0.jar | `4f1c4e3b2a8e58bc22ce177ac96ee94cd9475efa5ff7fa5a3fbd3de9e88cf49c` |
| weekly-planner.js | `e1b1ccd02a32e62148bfff17117626029094f69addf6ccd58a70151df22eb8d6` |
| compare_milp.py | `61b36e82b1e9dc0e7d6d4180634748295b993ceffa3dd2936ec833177b56d1e6` |
| cases.jsonl | `afd3944263057744d3cb31bc8e5ae5207ca2f221214e64ff0c1b2e8bd8ac9289` |

在 backend 目录用相同版本重跑，脚本复制后可替换路径，输出目录须为新目录。

```powershell
& "$env:LOCALAPPDATA/Programs/Python/Python312/python.exe" -B target/assessment/solver4/compare_milp.py --jar target/assessment/r4/student-management-system-1.0.0.jar --out target/assessment/solver4/replay
```
