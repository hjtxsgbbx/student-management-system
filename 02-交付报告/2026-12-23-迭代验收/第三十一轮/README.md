# 第 31 轮修订版 · 验收记录和复建步骤

[本轮发现](../第三十一轮.md) · [跨页查找](approval/README.md) · [T95 交接单](T95交接单.md) · [教师核对表](教师核对表.md)

## 核验已归档的结果

把验收包解压，保留历次目录和团队协作材料。将 Folio-source.zip、Folio-trial.zip 和 Folio-standalone.bundle 放在同一个目录。在本目录以 Python 3.12 执行以下命令，按实际位置替换 D:/Folio。

~~~powershell
python -B -X utf8 verify_round.py --distribution D:/Folio
~~~

脚本核对[证据清单](records.sha256)、构件、源码、测试身份及以下实测结果，递归复核历史包，末行以 `PASS R31` 开头。省略 --distribution 时只核对已保存的证据。离线核对不会重启应用或重跑所有实验。摘要用于确认文件一致，无法证明人员身份。

| 核对项 | 结果和限制 |
|---|---|
| [受测版](rebuild.json) | 本地验收仓库 validation/revised31 对应 `76c3fcb66defb764df7d398ee3cfa785e5ae23d5`。应用 SHA-256 为 `004d17db43d10a3858f27690aecb129d30dbdccec4676d33d0602ccccec6f0aa`。工作区的原分支 HEAD 不含全部改动 |
| [快进演练](merge.json) | 在隔离主线副本从 3d54e15 快进 113 个提交至 validation/revisedDocs31，274 个文件字节一致，125 个仅换行不同。该节点含上轮评语，validation/r31 另存本轮证据和索引。未推送 |
| [独立复建](bundle-verified.json) | 从无前置历史依赖的 Git 包克隆，399 个源文件与压缩包逐一核对。独立构建的 JAR 摘要相同。[变动](changes.json)涉及 8 个源文件、569 个应用文件中的 5 个 |
| [Java](java.json) 与 [HTTP](routes.md) | 42 个测试类共 445 项通过，104 种接口方法与路径成功。新断言加入现有用例。未以 HTTP 成功率推断分支覆盖率 |
| [工具](tools.json) 与[浏览器](browser/full/page-evidence.md) | 11 个 Python 模块 326 项，23 个模块含 395 个浏览器用例和 3 个 Node 用例。全量使用独立 Chromium、Playwright 1.58.0 与 pytest 8.3.4。额外的 Edge 专项不重复计入 |
| [连续查询](approval/README.md)与[响应顺序](refresh/README.md) | 相同 58 次操作，查询从 58 次降至 34 次。新检索、修改意见及后续选择让旧结果失效。另两次翻页需要重新查询 |
| [成员变化](conflict/README.md)与[同名学生](identity/README.md) | 两种宽度共核对 408 行。每种宽度另有 8 位同名学生，错误身份被拒绝，取消后再确认并回读 v16 |
| [两人查五万单](scale/README.md) | 初包、修订包各 300 次正式查询。每次一条主查询，均检查 20 万行。限合成数据和同机测试 |
| [MySQL 争用](mysql/result.json)与[选课](load.md) | 四次争用、两次晚失败。停写恢复 47 表 231 行。报名 9 批合计 1,080 次，全部核对名单、递补和审计。24 并发三批 P95 为 221.8、341.4、381.9 毫秒 |
| [持续写入恢复](recovery/live.md) | 确认 253 笔，快照 3 笔，回放 250 笔，47 表 807 行一致。拒绝 14 个错误副本。仅在同机不同进程验证 |
| [课堂要求](classroom/README.md)与[现场表](教师核对表.md) | 原登录和成绩要求仍有差异。课程更名十次写入尝试配二十次回读，教师裁定待补 |
| [离线交接](T95交接核验.html)与[双宽度测试](handoff.json) | 三个文件均按摘要核对，导入须再次选文件。损坏文件、错误字段和过期版本被拦截。实际成员签收未提供 |

## 先前失败与复测

[初包](initial/rebuild.json)在 398 项中通过 397 项。[成绩用例](initial/score_editor_ui_test.json)记录仅含状态和时长，现场观察到滚动后点击确认等待超过 10 秒，不能仅据此断定根因。复查期间另复现翻页误用过期响应和跨版本身份错置。修订源码补充校验、完整展示同名更改行，并加强按钮状态断言。对修订包重新运行全部 23 个模块，398 项通过。目录 initial 中旧版记录不计入修订包通过数。

[修订版首次复建](initial/revised-attempt.json)留下 32 个测试类、347 项记录，JVM 申请 1,111,456 字节本机内存失败，未产出该次 JAR。同期恢复演练在启动测试服务时中断，后者未查明具体原因。关闭 11 组旧的本机 H2 演示进程后，使用新的隔离目录完整复建并以新实例重采恢复结果，保留两次中断记录。未更改测试门槛。该环境同时运行其他任务，时延不能直接外推。

试用包的临时演示库已启动并正常退出。另开的本机演示包含七月和八月的已批准申请。试用包的默认样例与在线演示库初始内容有差异。

## 在新环境复跑

另行解压源码和验收包，让 backend 与 02-交付报告 同级。下面命令从 backend 运行，需要 Java 17、缓存齐全的 Maven、Python 3.12、Windows MySQL 8.4.11 等。浏览器测试用 tools/requirements-test.txt 锁定的环境。审批、规模查询与成绩冲突按各自说明单独复跑。使用全新的输出位置，运行测试时移除无关的凭据环境变量。

~~~powershell
$dir = '../02-交付报告/2026-12-23-迭代验收/第三十一轮'
$jar = 'D:/Folio/Folio/app.jar'
$bin = 'target/mysql-8.4.11-winx64/bin'
python -B -X utf8 "$dir/java_check.py" D:/Folio/Folio-standalone.bundle D:/Folio/Folio-source.zip target/rebuilt-31
python -B -X utf8 tools/verify_routes.py --jar $jar --output target/routes-31.md
python -B -X utf8 "$dir/mysql/collect.py" --jar $jar --mysql-bin $bin --out target/mysql-31.json
python -B -X utf8 "$dir/mysql/verify.py" target/mysql-31.json
python -B -X utf8 tools/verify_local_reliability.py --jar $jar --mysql-bin $bin --output target/load-31.md --samples target/samples-31.json
python -B -X utf8 "$dir/recovery/collect.py" --jar $jar --mysql-bin $bin --out target/restore-31
python -B -X utf8 "$dir/recovery/verify.py" --directory target/restore-31 --jar-sha256 (Get-FileHash $jar).Hash.ToLowerInvariant()
$env:SMS_BROWSER_CHANNEL = 'chromium'
$env:PLAYWRIGHT_BROWSERS_PATH = 'D:/Folio/isolated-chromium'
python -B -X utf8 -m playwright install chromium
python -B -X utf8 "$dir/../第二十一轮/check_ui.py" --jar $jar --workers 3 --out target/ui-31
~~~

如有历史仓库，在单独目录使用下列命令复验快进。增量包依赖主线 `3d54e15` 及其历史。无历史时，可直接用独立源码包复建。

~~~powershell
python -B -X utf8 "$dir/rehearse31.py" D:/Folio/original-repository D:/Folio/Folio-history.bundle D:/Folio/Folio-source.zip target/handoff-31.json
~~~
