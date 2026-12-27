# 第 30 轮 · 验收记录和复建步骤

[本轮发现](../第三十轮.md) · [跨页查找](approval/README.md) · [T95 交接单](T95交接单.md) · [教师核对表](教师核对表.md)

## 核验已归档的结果

把验收包解压，保留历次目录和团队协作材料。将 Folio-source.zip、Folio-trial.zip 和 Folio-standalone.bundle 放在同一个目录。在本目录以 Python 3.12 执行以下命令，按实际位置替换 D:/Folio。

~~~powershell
python -B -X utf8 verify_round.py --distribution D:/Folio
~~~

脚本核对[证据清单](records.sha256)、构件、源码、测试身份及以下实测结果，递归复核历史包，末行以 `PASS R30` 开头。省略 --distribution 时只核对已保存的证据。离线核对不会重启应用或重跑所有实验。摘要用于确认文件一致，无法证明人员身份。

| 核对项 | 结果和限制 |
|---|---|
| [受测版](rebuild.json) | 本地验收仓库 validation/source30 对应 `3bbb58186e946fc9a039297e2e388213aa5d155d`。应用 SHA-256 为 `6a929f1edda173882f1e6c8337b3ddaa9f79a53058c124e8c304ac273839d9ae`。工作区的原分支 HEAD 不含全部改动 |
| [快进演练](merge.json) | 在隔离主线副本从 3d54e15 快进 107 个提交至 validation/reviewlog30，274 个文件字节一致，125 个仅换行不同。该节点含上轮评语，validation/r30 另存本轮证据和索引。未推送 |
| [独立复建](bundle-verified.json) | 从无前置历史依赖的 Git 包克隆，399 个源文件与压缩包逐一核对。独立构建的 JAR 摘要相同。[变动](changes.json)涉及 8 个源文件、569 个应用文件中的 15 个 |
| [Java](java.json) 与 [HTTP](routes.md) | 42 个测试类共 445 项通过，104 种接口方法与路径成功。新断言加入现有用例。未以 HTTP 成功率推断分支覆盖率 |
| [工具](tools.json) 与[浏览器](browser/full/page-evidence.md) | 11 个 Python 模块 326 项，23 个模块含 395 个浏览器用例和 3 个 Node 用例。全量使用独立 Chromium、Playwright 1.58.0 与 pytest 8.3.4。额外的 Edge 专项不重复计入 |
| [审批](approval/README.md)与[成绩](conflict/README.md) | 双教务交错批准、快速换向与延迟响应，51 人双窗口从 v6 到 v12，101 人分批读取冲突。脚本模拟角色，未计入真人首测 |
| [查询规模](scale/README.md)与[异常存档](malformed/README.md) | 两版本各两个规模，共 80 次正式请求。单独对照原单三种变化、12 张无效批准单、教师与学生被拒 |
| [写入争用](mysql/result.json) | 四次并发、两次晚失败。停写恢复 47 表 231 行，拒绝 38 个错误副本 |
| [报名首次](load.md)与[再测](repeat/load.md) | 各 9 批 1,080 次，错误均为零，含名单、队列和审计核对。24 并发的 3 批 P95 首次为 655.4、144.1、204.8 毫秒，再测为 132.2、218.6、110.0 毫秒。首次和恢复演练有重叠，不能单独把时延差异归因于代码 |
| [持续写入恢复](recovery/live.md) | 267 笔已确认，快照含 3 笔，回放 264 笔，47 表共 835 行，拒绝 14 个变体。只测同机独立进程 |
| [教师核对表](教师核对表.md) | 五条原要求、八个 B 级编号与技术认级分开保留。T95 交接待当事人确认 |

## 首次恢复计时的失败记录

[首次原件](recovery/initial/live.md)含 241 笔确认，不能算作通过。采集器在调用内部单独计时，记录到 539,496 微秒。程序在外层计时，报告舍入为 0.540 秒。差值 504 微秒超过容限 501 微秒。保留原始报告、数据、采集和校验脚本，入口要求旧样例仍然因计时不符被拒绝。修改后的[采集器](recovery/collect.py)直接观察演练程序读取的两个时刻，阈值与被测应用不变。以新实例重跑后独立验算通过。

试用包的临时演示库已启动并正常退出。另开的本机演示包含七月和八月的已批准申请。试用包的默认样例与在线演示库初始内容有差异。

## 在新环境复跑

另行解压源码和验收包，让 backend 与 02-交付报告 同级。下面命令从 backend 运行，需要 Java 17、缓存齐全的 Maven、Python 3.12、Windows MySQL 8.4.11 等。浏览器测试用 tools/requirements-test.txt 锁定的环境。审批、规模查询与成绩冲突按各自说明单独复跑。使用全新的输出位置，运行测试时移除无关的凭据环境变量。

~~~powershell
$dir = '../02-交付报告/2026-12-23-迭代验收/第三十轮'
$jar = 'D:/Folio/Folio/app.jar'
$bin = 'target/mysql-8.4.11-winx64/bin'
python -B -X utf8 "$dir/java_check.py" D:/Folio/Folio-standalone.bundle D:/Folio/Folio-source.zip target/rebuilt-30
python -B -X utf8 tools/verify_routes.py --jar $jar --output target/routes-30.md
python -B -X utf8 "$dir/mysql/collect.py" --jar $jar --mysql-bin $bin --out target/mysql-30.json
python -B -X utf8 "$dir/mysql/verify.py" target/mysql-30.json
python -B -X utf8 "$dir/malformed/capture.py" --jar $jar --mysql-bin $bin --out target/malformed-30.json
python -B -X utf8 tools/verify_local_reliability.py --jar $jar --mysql-bin $bin --output target/load-30.md --samples target/samples-30.json
python -B -X utf8 "$dir/recovery/collect.py" --jar $jar --mysql-bin $bin --out target/restore-30
python -B -X utf8 "$dir/recovery/verify.py" --directory target/restore-30 --jar-sha256 (Get-FileHash $jar).Hash.ToLowerInvariant()
$env:SMS_BROWSER_CHANNEL = 'chromium'
$env:PLAYWRIGHT_BROWSERS_PATH = 'D:/Folio/isolated-chromium'
python -B -X utf8 -m playwright install chromium
python -B -X utf8 "$dir/../第二十一轮/check_ui.py" --jar $jar --workers 3 --out target/ui-30
~~~

如有历史仓库，在单独目录使用下列命令复验快进。增量包依赖主线 `3d54e15` 及其历史。无历史时，可直接用独立源码包复建。

~~~powershell
python -B -X utf8 "$dir/rehearse30.py" D:/Folio/original-repository D:/Folio/Folio-history.bundle D:/Folio/Folio-source.zip target/handoff-30.json
~~~
