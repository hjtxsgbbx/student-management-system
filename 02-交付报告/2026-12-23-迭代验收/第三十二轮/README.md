# 第 32 轮修订版 · 验收记录和复建步骤

[本轮发现](../第三十二轮.md) · [学生首屏](classroom/README.md) · [T95 交接单](T95交接单.md) · [教师核对表](教师核对表.md)

## 核验已归档的结果

把验收包解压，保留历次目录、团队协作材料及 deploy 中的 database_admin.py、DatabaseAdmin.java。将 Folio-source.zip、Folio-trial.zip 和 Folio-standalone.bundle 放在同一个目录。在本目录以 Python 3.12 执行以下命令，按实际位置替换 D:/Folio。

~~~powershell
python -B -X utf8 verify_round.py --distribution D:/Folio
~~~

脚本核对[证据清单](records.sha256)、构件、源码、测试身份及以下实测结果，递归复核历史包，末行以 `PASS R32` 开头。省略 --distribution 时只核对已保存的证据。离线核对不会重启应用或重跑所有实验。摘要用于确认文件一致，无法证明人员身份。

| 核对项 | 结果和限制 |
|---|---|
| [受测版](rebuild.json) | 本地验收仓库 validation/checked32 对应 `e48d79a0fe39719ba701530eeb9f86e19787c03f`。应用 SHA-256 为 `be7736ee9de53eb011ea84a3d5cdb9ab36d4deb38715669b599b2f8e6591ac33`。工作区的原分支 HEAD 不含全部改动 |
| [快进演练](merge.json) | 在隔离主线副本从 3d54e15 快进 118 个提交至 validation/checked32，276 个文件字节一致，125 个仅换行不同。其父节点 validation/reviewlog32 保留上轮评语，validation/r32 另存本轮证据和索引。未推送 |
| [独立复建](bundle-verified.json) | 从无前置历史依赖的 Git 包克隆，401 个源文件与压缩包逐一核对。独立构建的 JAR 摘要相同。[变动](changes.json)涉及 28 个源码包文件、570 个应用文件中的 18 个 |
| [Java](java.json) 与 [HTTP](routes.md) | 42 个测试类共 445 项通过，104 种接口方法与路径成功。新断言加入现有用例。未以 HTTP 成功率推断分支覆盖率 |
| [工具](tools.json) 与[浏览器](browser/full/page-evidence.md) | 11 个 Python 模块 327 项，23 个模块含 395 个浏览器用例和 3 个 Node 用例。全量使用独立 Chromium、Playwright 1.58.0 与 pytest 8.3.4。额外的 Edge 专项不重复计入 |
| [学生首屏与重试](classroom/README.md) | Edge 320 和 1280 像素，学生直达成绩。模拟一次 503 后初包未重读，修订版重新取回身份与课程。保留三版截图、24 个反例和[教师核对表](教师核对表.md) |
| [日期查询](scale/README.md)与[兼容性](compat/README.md) | 两个教务会话，三版各 300 次正式查询。另用同一库比较三组各 16 次读取，51 条申请结果一致。旧版的两次拒绝单列 |
| [异常旧档](malformed/observed.json)与[升级](mysql/upgrade.json) | 本版新建库复验 18 条，教务读 9 次，按日期查教师、学生各 403，拒绝 13 个反例。另在 V13 上带 8 条旧档升至 V14，核对范围访问、课日变更及事务回滚 |
| [MySQL 争用](mysql/result.json)与[选课](load.md) | 四次争用、两次晚失败，停写恢复 47 表 231 行。报名 9 批 1080 次，270 人次录取、810 人次候补，无错误。24 并发三批 P95 为 296.0、321.0、204.5 毫秒 |
| [持续写入恢复](recovery/live.md) | 确认 275 笔，快照 3 笔，回放 272 笔，47 表 851 行一致。校验器拒绝 14 份错误记录。限同机独立进程，源端主动停写，日志完整 |
| [离线交接](T95交接核验.html)与[双宽度测试](handoff.json) | 三个文件按摘要核对，导入须再次选文件。损坏文件、错误字段和过期版本被拦截。实际成员签收未提供 |

## 复核范围

初包和修订包的应用条目仅有学生目录脚本和静态首页不同。初包在两种宽度都复用了旧缓存，模拟故障后点重试，标记样本仍在。修订包重读成功。[选择器对照](interaction/README.md)记录同一 JAR 在修正测试前首次 397/398，单独重跑交互模块 32/33。上表的 398 项对应修正测试后的全量复跑。初包仅用于专项对照，不计入全量通过数。临时试用包已启动并正常退出。另开的本机演示导入了额外的补课数据，试用包默认库没有这些额外样本。为回收内存，关闭了第 24、25、28、29、30 轮的五个旧 H2 临时演示实例。



## 在新环境复跑

另行解压源码和验收包，让 backend 与 02-交付报告 同级。下面命令从 backend 运行，需要 Java 17、缓存齐全的 Maven、Python 3.12、Windows MySQL 8.4.11 等。浏览器测试用 tools/requirements-test.txt 锁定的环境。学生登录、兼容性与规模查询按各自说明单独复跑。使用全新的输出位置，运行测试时移除无关的凭据环境变量。

~~~powershell
$dir = '../02-交付报告/2026-12-23-迭代验收/第三十二轮'
$jar = 'D:/Folio/Folio/app.jar'
$bin = 'target/mysql-8.4.11-winx64/bin'
python -B -X utf8 "$dir/java_check.py" D:/Folio/Folio-standalone.bundle D:/Folio/Folio-source.zip target/rebuilt-32
python -B -X utf8 tools/verify_routes.py --jar $jar --output target/routes-32.md
python -B -X utf8 "$dir/mysql/upgrade.py" $jar $bin target/upgrade-32.json
python -B -X utf8 "$dir/malformed/capture.py" --jar $jar --mysql-bin $bin --out target/denials-32.json
python -B -X utf8 "$dir/malformed/verify.py" target/denials-32.json
python -B -X utf8 "$dir/mysql/collect.py" --jar $jar --mysql-bin $bin --out target/mysql-32.json
python -B -X utf8 "$dir/mysql/verify.py" target/mysql-32.json
python -B -X utf8 tools/verify_local_reliability.py --jar $jar --mysql-bin $bin --output target/load-32.md --samples target/samples-32.json
python -B -X utf8 "$dir/recovery/collect.py" --jar $jar --mysql-bin $bin --out target/restore-32
python -B -X utf8 "$dir/recovery/verify.py" --directory target/restore-32 --jar-sha256 (Get-FileHash $jar).Hash.ToLowerInvariant()
$env:SMS_BROWSER_CHANNEL = 'chromium'
$env:PLAYWRIGHT_BROWSERS_PATH = 'D:/Folio/isolated-chromium'
python -B -X utf8 -m playwright install chromium
python -B -X utf8 "$dir/../第二十一轮/check_ui.py" --jar $jar --workers 3 --out target/ui-32
~~~

如有历史仓库，在单独目录使用下列命令复验快进。增量包依赖主线 `3d54e15` 及其历史。无历史时，可直接用独立源码包复建。

~~~powershell
python -B -X utf8 "$dir/rehearse32.py" D:/Folio/original-repository D:/Folio/Folio-history.bundle D:/Folio/Folio-source.zip target/handoff-32.json
~~~
