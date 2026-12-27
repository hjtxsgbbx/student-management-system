# 第 29 轮 · 验收记录和复建步骤

[本轮发现](../第二十九轮.md) · [跨页查找](approval/README.md) · [T95 交接单](T95交接单.md) · [教师核对表](教师核对表.md)

## 核验已归档的结果

把验收包解压，保留历次目录和团队协作材料。将 Folio-source.zip、Folio-trial.zip 和 Folio-standalone.bundle 放在同一个目录。在本目录以 Python 3.12 执行以下命令，按实际位置替换 D:/Folio。

~~~powershell
python -B -X utf8 verify_round.py --distribution D:/Folio
~~~

脚本核对[证据清单](records.sha256)、构件、源码、测试身份及以下实测结果，递归复核历史包，末行以 `PASS R29` 开头。省略 --distribution 时只核对已保存的证据。离线核对不会重启应用或重跑所有实验。摘要用于确认文件一致，无法证明人员身份。

| 核对项 | 结果和限制 |
|---|---|
| [受测版](rebuild.json) | 本地验收仓库 validation/source29 对应 `0d8b8439d15720400e863f7c1e813950ed30163b`。应用 SHA-256 为 `bb7ae47cb43280e0ee86238da184101a8df402c298590b8c13a8d607b8bcc14e`。工作区的原分支 HEAD 不含全部改动 |
| [快进演练](merge.json) | 在隔离主线副本从 3d54e15 快进 103 个提交至 validation/reviewlog29，274 个文件字节一致，125 个仅换行不同。该节点含上轮评语，validation/r29 另存本轮证据和索引。未推送 |
| [独立复建](bundle-verified.json) | 从无前置历史依赖的 Git 包克隆，399 个源文件与压缩包逐一核对。独立构建的 JAR 摘要相同。[变动](changes.json)涉及 20 个源文件、569 个应用文件中的 19 个 |
| [Java](java.json) 与 [HTTP](routes.md) | 42 个测试类共 445 项通过，104 种接口方法与路径成功。新断言加入现有用例。未以 HTTP 成功率推断分支覆盖率 |
| [工具](tools.json) 与[浏览器](browser/full/page-evidence.md) | 11 个 Python 模块 326 项，23 个模块含 395 个浏览器用例和 3 个 Node 用例。全量使用独立 Chromium、Playwright 1.58.0 与 pytest 8.3.4。额外的 Edge 专项不重复计入 |
| [跨页检索](approval/README.md)与[静态数据翻页](mysql/pages.json) | 两版本各自使用独立 H2 数据，Edge 以 320 和 1280 两档查找。MySQL 专项另造 501 条同时间存档，核验第 500 条的排序边界。未证明两次翻页间数据变更时不重复 |
| [日志查询](query/comparison.csv)与[索引升级](upgrade/README.md) | 原版、当前版使用同一批数据，按预期字段重建响应摘要，复算 8 组 P95，检查 16 份执行计划，拒绝 13 个变体。单独用本版应用在 V12 和 V4 两条路径复测 |
| [写入争用](mysql/result.json)与[恢复](recovery/live.md) | 四次并发、两次故障。停写恢复 47 表 231 行，拒绝 33 个错误副本。持续写入确认 289 笔，同机重放 286 笔，47 表共 879 行，拒绝 14 个异常副本 |
| [并发选课](load.md) | 九批 1,080 次，[计时样本](samples.json)逐次校验，拒绝 6 个错误副本。同机回环，样本有预热及并发任务影响 |
| [教师核对表](教师核对表.md) | 将五条原要求与当前版读取结果分开，原 B 级编号和人员意见留空 |

试用包的临时演示库已启动并正常退出。另开的本机演示包含七月和八月的已批准申请。试用包的默认样例与在线演示库初始内容有差异。

## 在新环境复跑

另行解压源码和验收包，让 backend 与 02-交付报告 同级。下面命令从 backend 运行，需要 Java 17、缓存齐全的 Maven、Python 3.12、Windows MySQL 8.4.11 等。浏览器测试用 tools/requirements-test.txt 锁定的环境。审批、登录与成绩冲突按各自说明单独复跑。使用全新的输出位置，运行测试时移除无关的凭据环境变量。

~~~powershell
$dir = '../02-交付报告/2026-12-23-迭代验收/第二十九轮'
$jar = 'D:/Folio/Folio/app.jar'
$bin = 'target/mysql-8.4.11-winx64/bin'
python -B -X utf8 "$dir/java_check.py" D:/Folio/Folio-standalone.bundle D:/Folio/Folio-source.zip target/rebuilt-29
python -B -X utf8 tools/verify_routes.py --jar $jar --output target/routes-29.md
python -B -X utf8 "$dir/mysql/collect.py" --jar $jar --mysql-bin $bin --out target/mysql-29.json
python -B -X utf8 "$dir/mysql/verify.py" target/mysql-29.json
python -B -X utf8 "$dir/mysql/pages.py" $jar $bin target/pages-29.json
python -B -X utf8 tools/verify_local_reliability.py --jar $jar --mysql-bin $bin --output target/load-29.md --samples target/samples-29.json
python -B -X utf8 "$dir/recovery/collect.py" --jar $jar --mysql-bin $bin --out target/restore-29
python -B -X utf8 "$dir/recovery/verify.py" --directory target/restore-29 --jar-sha256 (Get-FileHash $jar).Hash
$env:SMS_BROWSER_CHANNEL = 'chromium'
$env:PLAYWRIGHT_BROWSERS_PATH = 'D:/Folio/isolated-chromium'
python -B -X utf8 -m playwright install chromium
python -B -X utf8 "$dir/../第二十一轮/check_ui.py" --jar $jar --workers 3 --out target/ui-29
~~~

如有历史仓库，在单独目录使用下列命令复验快进。增量包依赖主线 `3d54e15` 及其历史。无历史时，可直接用独立源码包复建。

~~~powershell
python -B -X utf8 "$dir/rehearse29.py" D:/Folio/original-repository D:/Folio/Folio-history.bundle D:/Folio/Folio-source.zip target/handoff-29.json
~~~

## 重新采样创建记录

另需第 28 轮 JAR 和该轮 Folio-source.zip。复跑只写全新位置。日志规模分别为 1,000、50,000。先按上轮源码建库，原版查询完成后执行当前 V13，再以当前包发出相同请求。运行时采集 Performance Schema 的实际 SQL、检查行数、返回行数和时延。

~~~powershell
python -B -X utf8 "$dir/query/collect.py" --old D:/Folio/previous/Folio/app.jar --baseline D:/Folio/previous/Folio-source.zip --jar $jar --mysql-bin $bin --out target/paired-29.json
~~~

复跑应比较返回行和查询计划。新机器的耗时和采样时间会不同，请保留归档原件。
