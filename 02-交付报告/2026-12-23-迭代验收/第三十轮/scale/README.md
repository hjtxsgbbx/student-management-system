# 审批单“查全部”规模对照

第 29 轮测的是关联日志查询。本次改测教务按课程号查全部已批准申请。分别用两版应用和临时 MySQL 8.4.11 实例，先预热 2 次，再交替请求第一页与末页共 20 次。每组一条真实接口批准样例，其余为合成同时间存档，查询命中全部。按预期排序核对返回的编号、数量和版本行为。

| 申请数与版本 | 主查询次数 | 检查行数 | 排序行数 | HTTP P50 / P95（毫秒） | 主查询累计 P95（毫秒） |
|---|---:|---:|---:|---:|---:|
| 1,000 · 第 29 轮 | 3 | 6,000 | 1,500 | 46.494 / 74.890 | 13.588 |
| 1,000 · 第 30 轮 | 1 | 4,000 | 1,000 | 35.177 / 73.915 | 11.386 |
| 50,000 · 第 29 轮 | 101 | 5,200,000 | 2,525,000 | 45,435.478 / 53,632.683 | 53,005.046 |
| 50,000 · 第 30 轮 | 1 | 200,000 | 50,000 | 731.890 / 826.949 | 782.942 |

前三列为单次 HTTP 请求内审批主查询的统计，未计认证等其他 SQL。按 [Performance Schema 语句字段](https://dev.mysql.com/doc/refman/8.4/en/performance-schema-events-statements-current-table.html)和[已完成语句历史](https://dev.mysql.com/doc/refman/8.4/en/performance-schema-events-statements-history-long-table.html)解释。检查行数不等于物理读盘次数。旧包运行期间有其他回归任务，新包运行时机器负载不同。可直接复核的是消除重复分批查询，耗时仅描述现场，不能承诺同等倍数加速。

查询改为一次按序读取并关联重提原单。在处理结果集时避免在同一连接另发查询，参照 [Connector/J 流式读取限制](https://dev.mysql.com/doc/connector-j/en/connector-j-reference-implementation-notes.html)。[InnoDB 一致性读](https://dev.mysql.com/doc/refman/8.4/en/innodb-consistent-read.html)的范围受事务隔离与快照约束。跨请求翻页由客户端核对 resultVersion，发现变化需重查。单次依然遍历候选集，连续重复点击会产生多次查询。尚未验证多人同时查 5 万单的容量。

## 复核

[旧包](before.json) · [新包](after.json) · [对照表](comparison.csv) · [采集程序](collect.py)。在此目录运行 `python -B -X utf8 verify.py`，重算各组分位数、语句统计、编号及 11 个反例。重采需另备第 29 轮 JAR，变量见[复建步骤](../README.md)。

~~~powershell
python -B -X utf8 "$dir/scale/collect.py" D:/Folio/previous/Folio/app.jar $bin target/scale-old.json
python -B -X utf8 "$dir/scale/collect.py" $jar $bin target/scale-new.json
~~~
