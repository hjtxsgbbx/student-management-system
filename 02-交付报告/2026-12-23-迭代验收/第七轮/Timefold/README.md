# 第七轮独立对照 · Timefold Solver

正式题集来自第七轮交付包的合成测试。实包 SHA-256 为 a4cdc7e0525bb45af52b2cd5d073cc4a9bac46dd78920e9ff6bcd8aee20137c2。paired.json 是用于复核的原始文件，摘要同时记录了该文件和运行时依赖的 SHA-256。

## 结果

60 题共 120 个周次。Timefold 和学序的阻塞周集合逐题相同，45 题可行，15 题无解。45 题的偏移向量和四项指标均一致。含 16 道原时可用、无需调动的题，原文件未给出 shifts 时仅在 conflicts 和 blocked 都为空的情况下按原时比较。其余 29 道可行题实际需要改动。

| 仅统计双方可行的 45 题 | Timefold | 学序 |
|---|---:|---:|
| 周次数 | 90 | 90 |
| 改动周次数 | 43 | 43 |
| 单周最大绝对偏移（分钟） | 180 | 180 |
| 逐题最大绝对偏移之和（分钟） | 3270 | 3270 |
| 总绝对偏移（分钟） | 4050 | 4050 |
| 同一题内相邻周偏移不同的次数 | 43 | 43 |

## 实验怎么做

1. 从 paired.json 每题只提取首日、周数、原始起止时间，再加顺序编号，形成 result/input.tsv。Java 进程通过标准输入接收这 5 列。它没有读学序答案、阻塞周或服务端程序。
2. 用官方开源 Java 库 ai.timefold.solver:timefold-solver-core:1.35.0 建模。每题单独运行，每周一节课，教师 T、教室 R、日期与课长固定。唯一变量是该周相对原时的偏移，从 −180 到 +180 分钟，步长 15 分钟。共 25 个取值，全都交给求解器，包括与占用时段冲突的值。
3. 日期按首日起每 7 天递增。严禁跨日或与 R 的占用重叠。2026 年 10 月 5 日占用 06:00–10:30，12 日占用 09:00–13:30，19 日无占用，26 日占用 05:00–15:00。左闭右开，首尾相接允许。每周只有一节，同一题没有两节同日课程。
4. Trial.java 用 EasyScoreCalculator 和 BendableScore 实现一个硬层及四个软层，依次最小化违规数、改动周数、最大绝对偏移、总绝对偏移、相邻周偏移变化次数。Timefold 内部使用相反数，按词典序最大化。选择 BRUTE_FORCE 全遍历，种子 7001，单线程，每题至多 25³ 种组合。没有按运行时间截断。Python 的 90 秒进程超时只用于异常退出，不会把超时算成无解。
5. run.py 另用时钟字符串定义占用，检查每条输出的日期、教室、教师、课长、起止时间、偏移及分层结果。独立遍历 253,500 个完整组合，验证每题最小违规数和其余四个目标。最后才对照学序的结果字段。15 道无解题的第 2 周均无任何合法起点，原始返回值保留在 returned，plan 为 null，未计入可行方案指标。

例如第 1 题从 10 月 5 日起连续三周，原时 08:00–09:00。首周延后 150 分钟到 10:30，次周 09:00 正好在占用开始时结束，第三周没有占用。返回偏移为 [150, 0, 0]。第 60 题第二周落在 26 日，所有候选均冲突，求解器保留负硬分的候选供检查。

## 文件与复跑

- result/input.tsv 是完整求解输入，无表头。result/output.tsv 是每个周次的原始结果，fromMinute 和 toMinute 以午夜为零点。
- result/solver.log 保留引擎输出和 60 次穷举阶段结束记录。result/cases.jsonl 为逐题核验，result/summary.json 为汇总。central-metadata.xml 为查询时保存的 Maven Central 版本列表。
- 在导出目录的工作副本中执行下列命令。实测环境为 Windows、Temurin 17.0.18、Maven 3.9.16 和 Python 3.12。deps.ps1 优先使用 PATH 中的 mvn.cmd，也支持该机已有的 3.9.16 包装器。下载写入当前目录的 repo 和 lib，现有 Maven 缓存作为只读补充。复跑输出目录须为新目录。

~~~powershell
./deps.ps1
python run.py paired.json replay
Get-FileHash result/output.tsv,replay/output.tsv
~~~

求解日志中的耗时、速率随硬件和运行时变化。固定题集、版本和参数时可比较输出表的字节摘要。

## 适用范围与依据

这是为同一小型问题编写的 Timefold 适配模型。只有单教室、单教师、四个日期、每题一至三周，没有多门课程同时竞争时段。全遍历开销随周数指数增长。该实验只支持此题集和这些目标下的结果一致性，不能推断大型排课效率、产品全面能力或其他输入上的最优性。

本机 JDK 17 对应 [Timefold 1.x 的 Java 要求](https://docs.timefold.ai/timefold-solver/1.x/quickstart/shared/java-prerequisites)。查询 [Maven Central 版本清单](https://repo.maven.apache.org/maven2/ai/timefold/solver/timefold-solver-core/maven-metadata.xml) 时，1.x 稳定版为 [1.35.0](https://repo.maven.apache.org/maven2/ai/timefold/solver/timefold-solver-core/1.35.0/)，2.x 最新稳定版为 2.9.0，2.10.0-rc-1 为候选版。[2.x 文档](https://docs.timefold.ai/timefold-solver/latest/introduction) 要求 Java 21 或更高。

模型参考官方[学校课表示例](https://docs.timefold.ai/timefold-solver/1.x/quickstart/hello-world/hello-world-quickstart)及[规划实体和取值范围](https://docs.timefold.ai/timefold-solver/1.x/using-timefold-solver/modeling-planning-problems)。分层目标见[约束与分值](https://docs.timefold.ai/timefold-solver/1.x/constraints-and-score/overview)，全遍历及规模限制见[穷举搜索](https://docs.timefold.ai/timefold-solver/1.x/optimization-algorithms/exhaustive-search)。
