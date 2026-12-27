# 五万单按开课代码查询，P95 能否低于一秒？

[第 32 轮同机重测](before.csv) · [初包](pilot.csv) · [交付包](after.csv) · [门槛复算](goal.py) · [多种数据分布与写入](../matrix/README.md) · [同库逐页比较](../compat/README.md)

**本次达到目标。** 两个教务会话按开课代码查询，返回五万条命中中的一页。交付包第 95 百分位用时为 645.936 毫秒，较旧版重测下降 58.56%。这个样本有大量相同的申请内容。另测各不相同的时段、损坏档和索引成本，见[分组实测](../matrix/observed.csv)。后者按日期查，单会话，每组只取 20 次，不能混合计算。

| 每种查询每版 100 次 | 上轮重测 P95 / P99 毫秒 | 交付包 P95 / P99 毫秒 | 两版每次主查询检查 / 排序行数 |
|---|---:|---:|---:|
| 五万条 | 1558.856 / 1583.758 | 645.936 / 720.199 | 200000 / 50000 |
| 9 月 16 日，31 条 | 34.893 / 39.719 | 33.932 / 37.956 | 124 / 31 |
| 9 月 17 日，0 条 | 29.536 / 32.473 | 37.039 / 40.842 | 0 / 0 |

空结果的 P95 增加 7.503 毫秒，增幅 25.40%。仍符合原有条件。门槛按未舍入的时间核验，全量与空结果两组 P95 都须严格小于 1 秒。日期检查量的历史基线是[第 31 轮软件在上轮的重测](../../第三十二轮/scale/before.csv)，两种日期各检查 20 万行，要求各减少至少 90%。复算含五个边界或反例。全量没有减少检查行数。

## 改了什么

- 读取每批申请时，按课程编号和完整的申请原文复用解析结果，批次结束后丢弃。流式查询只解析一次列标签，仍由 Spring 读取各列值。严格解析规则继续检查重复键和尾随内容。没有在用户间复用结果。
- MySQL 在读取重提原单时，缺少有效版本或原文中不含数组起始字符的行可跳过原单键提取。使用 [LOCATE](https://dev.mysql.com/doc/refman/8.4/en/string-functions.html) 只做排除。原单身份、课次、版本等仍由 Java 核实。转义键、异常版本及相同原文跨课见[兼容性复测](../compat/README.md)。
- 仍按提交时间和申请号倒序取数，未牺牲跨页结果版本。[MySQL 的排序说明](https://dev.mysql.com/doc/refman/8.4/en/order-by-optimization.html)用于分析为什么主查询仍可能排序。[Performance Schema 的检查行数](https://dev.mysql.com/doc/refman/8.4/en/performance-schema-events-statements-current-table.html)只覆盖服务层，无法据此推算磁盘开销。零命中仍执行主查询。
- [Connector/J 的流式读取约束](https://dev.mysql.com/doc/connector-j/en/connector-j-reference-implementation-notes.html)要求消费完结果或关闭它再发下一条语句。取数期间的等待可能计入数据库语句耗时。SQL 和 HTTP 区间有重叠，不能直接相加或相减来归因。

## 如何测

每版用独立 Windows MySQL 8.4.11 教学库，49,999 条合成记录和 1 条经正常流程批准的记录。每个条件预热一对，随后轮换顺序，两个合成账号交替查首末页。每版 150 对、300 次正式请求，三版均零错误。另在新增一条批准前后读 5 次，核对首末页、版本变化及重读。客户端时钟记录请求区间，100 次升序取第 95、99 项。每对客户端区间都交叠。交付包全量、少量和空结果分别有 50、31、30 对主查询在数据库端交叠。

[旧版](before.json)使用第 32 轮脚本本次重采。[初包](pilot.json)全量 P95 为 874.109 毫秒。[交付版](after.json)和初包只有 student-catalog.js 的内容不同，参见[初包清单](pilot-contents.sha256)和[交付清单](../contents.sha256)。两次后端相同也有明显波动，主机未锁定负载，单次差值不能完全归因于代码。不能据此承诺线上时延或真人效率。

## 复算与复跑

在本目录运行前三条命令即可离线复算。另行采集从源码 backend 运行后两条命令，保留历次验收目录，提供 Windows MySQL 8.4.11、Java 17 及交付版应用，使用新的输出文件名。

~~~powershell
python -B -X utf8 verify.py --pilot
python -B -X utf8 verify.py
python -B -X utf8 goal.py

$dir = '../02-交付报告/2026-12-23-迭代验收/第三十三轮/scale'
python -B -X utf8 "$dir/parallel.py" D:/Folio/Folio/app.jar target/mysql-8.4.11-winx64/bin target/parallel33.json
python -B -X utf8 "$dir/verify.py" target/parallel33.json
~~~
