# 驳回后重提的 392 道排课题

本目录保存 Timefold Solver 1.35.0 的独立 Java 模型、原始输入、求解器日志和逐题比较。使用第八轮构造的题目，每题固定一间教室和一组每周日期。题目中包含 52 周稀疏冲突、午夜、末分钟、当日当前分钟、边界相接等情形。这里只比较选时结果，没跑真人、浏览器操作或实际教室占用服务。

## 实测

| 指标 | 结果 |
|---|---:|
| 求解并核对 | 392 题 |
| 可排 | 389 题 |
| 无解 | 3 题 |
| 不满足硬约束的组合也计入的理论搜索空间 | 2,670,176 |
| Python 独立检查的可行方案 | 674,729 |
| 可排题累计绝对偏移 | 74,760 分钟 |
| 可排题累计相邻周换时 | 492 次 |
| 时间、目标向量或可行性不一致 | 0 题 |

[摘要](result/summary.json)记录了源文件与输入的 SHA-256、软件版本及统计。[逐题比较](result/comparison.jsonl)每行一题，按原文件顺序编号，从 1 开始。第 5 题的前两周各提前 90 分钟，第三周不动，三周均从 07:30 开始。196 个可行组合中，最小总偏移为 180 分钟，最少换时 0 次。

| 无解题 | 被阻断的周次 | 原因 |
|---|---:|---|
| 383 · today-expired-options | 1 | 当天未开始且仍空闲的候选不足 |
| 389 · over-radius | 1 | 需要移出前后 180 分钟窗口 |
| 390 · blocked-last | 3 | 最后一周教室被占满 |

[原始输出](result/output.tsv)保留了三个无解题的负硬分对应的候选值。feasible 为 false 时，候选只用于追查违规数，不能作为课表提交，也未纳入偏移与换时统计。全部 [原始日志](result/engine.txt)各含 392 条求解开始、穷举结束和求解结束记录。

## 输入与评分方法

1. [运行脚本](run.py)先提取每题的原始课次、时长、当前时间与教室占用。只把 [题目流](result/input.tsv)经标准输入交给独立 JVM。每个题头为周数、时长、当天日期和当前分钟，之后每周一行，含课次日期、原起点、零至多对教室占用起止分钟。没有候选答案、原系统报错、评分、题名和冲突清单。原题的重复、倒序标记只影响页面预检回包顺序，不改变可行域。
2. [Java 模型](RetryTrial.java)按周独立计算原时间是否撞课。未撞课的周只许 0 偏移，冲突周提供从 −180 至 +180 分钟的 25 个候选，间隔 15 分钟。禁止负起点、结束晚于 23:59、与占用区间交叠或已过期。当日必须严格晚于当前分钟。首尾相接不算占用。
3. 每题由 Timefold 使用 BRUTE_FORCE 完整穷举。一个硬分检查违规周数。54 个软分按字典序依次最小化总绝对偏移、相邻周起点改变次数和从首周到末周的开始分钟数。未使用的周次分量为 0。未设置提前终止。理论搜索空间为各周候选个数的乘积之和，不是引擎步数。
4. 求解进程退出并关闭原始输出后，Python 才读取页面函数的结果和上次枚举记录。它重建每周合法域、遍历可行组合，并逐题核对 Timefold 的完整起点向量、无解周次与页面返回的可行性。时间均为零时起的分钟数。无解题会核对实际受阻周与求解器硬约束违规周，页面报错文案和日期需另查界面测试。

## 复验

使用 Python 3.10 以上版本，执行位置为本目录。第八轮与第九轮使用相同的原始题目，页面的提示文字可能不同。验证存档时，请选用摘要里 sourceSHA256 对应的 cases.json。下列命令自动匹配目录下相应的源文件。离线核查只需 Python 标准库，不会重新运行 Java。

```powershell
$summary = Get-Content -Raw -Encoding utf8 result/summary.json | ConvertFrom-Json
$cases = Get-ChildItem -Path "../../第*/multi/cases.json" | Where-Object {
    (Get-FileHash -Algorithm SHA256 -LiteralPath $_.FullName).Hash -eq $summary.sourceSHA256
} | Select-Object -First 1 -ExpandProperty FullName
if (!$cases) { throw "缺少摘要对应的原始对照记录" }
python -B -X utf8 run.py "$cases" result --verify
```

实际重跑需要 JDK 17 与 [依赖声明](pom.xml)里的库。已有同版本库时，可用所在目录替代 --lib 的值并跳过 Maven。选择新的输出目录，保留原始记录。

```powershell
mvn -B "-DoutputDirectory=$PWD/lib" org.apache.maven.plugins:maven-dependency-plugin:3.10.0:copy-dependencies
python -B -X utf8 run.py "$cases" repeated --lib lib
python -B -X utf8 run.py "$cases" repeated --verify
```

每次编译在新输出目录内创建临时目录，退出时自动清理。引擎日志包含实测耗时，字节摘要可能因机器和负载而异。应比较逐题结果。若出现差异，脚本会保存原始输出与比较记录，并以非零状态退出。
