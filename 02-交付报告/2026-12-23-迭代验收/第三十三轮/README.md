# 第 33 轮 · 验收记录和复建步骤

[本轮发现](../第三十三轮.md) · [学生键盘重试](focus/README.md) · [T95 交接单](T95交接单.md) · [教师核对表](教师核对表.md)

## 核验已归档的结果

把验收包解压，保留历次目录、团队协作材料及 deploy 中的 database_admin.py、DatabaseAdmin.java。将 Folio-source.zip、Folio-trial.zip 和 Folio-standalone.bundle 放在同一个目录。在本目录以 Python 3.12 执行以下命令，按实际位置替换 D:/Folio。

~~~powershell
python -B -X utf8 verify_round.py --distribution D:/Folio
~~~

脚本核对[证据清单](records.sha256)、构件、源码、测试身份及以下实测结果，递归复核历史包，末行以 `PASS R33` 开头。省略 --distribution 时只核对已保存的证据。离线核对不会重启应用或重跑所有实验。摘要用于确认文件一致，无法证明人员身份。

| 核对项 | 结果和限制 |
|---|---|
| [受测版](rebuild.json) | 本地验收仓库 validation/source33 对应 `79534266e64a50f9b333c4fbb6f3778d2d6680b1`。应用 SHA-256 为 `581bcde438222d350fd00d2453743d639e38896ce24b01f08f999b6a470c4a59`。工作区的原分支 HEAD 不含全部改动 |
| [快进演练](merge.json) | 在隔离主线副本从 3d54e15 快进 122 个提交至 validation/handoff33，276 个文件字节一致，125 个仅换行不同。此前的 validation/reviewlog33 保留上轮评语，validation/source33 受测后仅补两处说明。validation/r33 另存本轮证据和索引。未推送 |
| [独立复建](bundle-verified.json) | 从无前置历史依赖的 Git 包克隆，401 个源文件与压缩包逐一核对。独立构建的 JAR 摘要相同。[变动](changes.json)涉及 7 个源码包文件、571 个应用文件中的 15 个 |
| [Java](java.json) 与 [HTTP](routes.md) | 42 个测试类共 445 项通过，104 种接口方法与路径成功。新断言加入现有用例。未以 HTTP 成功率推断分支覆盖率 |
| [工具](tools.json) 与[浏览器](browser/full/page-evidence.md) | 11 个 Python 模块 327 项，23 个模块含 395 个浏览器用例和 3 个 Node 用例。全量使用独立 Chromium、Playwright 1.58.0 与 pytest 8.3.4。额外的 Edge 专项不重复计入 |
| [键盘重试](focus/README.md) | Edge 320 和 1280 像素，8 组从错误标题到重试均为一次 Tab。另有 4 组连续失败、4 组迟到 401、16 组空响应。保留 32 张遮挡截图与 58 个反例。未做真人读屏 |
| [五万单](scale/README.md)与[兼容性](compat/README.md) | 三版各 300 次双账号请求。按开课代码全量查，本版 P95 645.936 毫秒。另在同库 51 条记录上对照三组各 23 次读取，旧版的两次拒绝单列 |
| [六种数据分布](matrix/README.md) | 每种分有无日期索引，240 次正式查询、各 240 次新增和修改。四个全命中组的 P95 均超过 1 秒。归档核验检查原始输入和统计量，不将性能目标判为通过 |
| [异常旧档](malformed/observed.json)与[升级](mysql/upgrade.json) | 本版新建库复验 18 条，教务读 9 次，按日期查教师、学生各 403，拒绝 13 个反例。另在 V13 上带 8 条旧档升至 V14，核对范围访问、课日变更及事务回滚 |
| [MySQL 争用](mysql/result.json)与[选课](load.md) | 四次争用、两次晚失败，停写恢复 47 表 231 行。报名 9 批 1080 次，270 人次录取、810 人次候补，无错误。24 并发三批 P95 为 348.3、250.2、237.1 毫秒 |
| [持续写入恢复](recovery/live.md) | 已确认 307 笔，快照 3 笔，回放 304 笔，47 表 915 行一致。校验器拒绝 14 份错误记录。限同机独立进程，源端主动停写，日志完整 |
| [离线交接](T95交接核验.html)与[双宽度测试](handoff.json) | 三个文件按摘要核对，导入须再次选文件。损坏文件、错误字段和过期版本被拦截。实际成员签收未提供 |

## 未通过的两项检查

- 四组时段各异的全命中日期查询 P95 均未进一秒。两名合成教务会话按开课代码查询另一套数据时达标。两类分别给出读数。
- [后退与再次导航](focus/return/README.md)在两种宽度都出现旧链接抢回焦点。首次后退时用户按 Tab 移到导航，焦点当时被保留。再去成绩、回到课程后，旧课程链接获焦。常规自动化没有覆盖这条完整路径。离线核验保留 OPEN ISSUE，检查失败记录完整性。

[观看课程封面展开、收回和成绩重试](focus/preview.mp4)。本机 Edge 原速实录，13.76 秒。录像中遮住学生身份，模拟一次 503。第一次正常后退与键盘重试可直接看到。另行发现的焦点问题见上方单独复现实验。

## 复核范围

交付包与初包只有学生目录脚本不同。初包在详情返回时没有封面回收动画，响应为空时还可能触发脚本异常。修订后用交付版重做测试。因测试拦截规则提前失效而中止的迟到响应调试另记在[学生重试](focus/README.md)，未算作通过。学生页面的自动化用例核对封面几何位置与焦点，不判断主观流畅度。试用包已单独启动并正常退出。

矩阵采集按源码包中的字节计算文件摘要。Git 克隆的自动换行可能改变部分输入的字节，所以 [offline.py](matrix/offline.py) 使用 [inputs](matrix/inputs/) 内的七个原始文件。提供三个交付物时总核验逐个对照。归档验证不需要已启动的数据库，现场重新采集仍按各实验的依赖要求进行。

## 在新环境复跑

另行解压源码和验收包，让 backend 与 02-交付报告 同级。下面命令从 backend 运行，需要 Java 17、缓存齐全的 Maven、Python 3.12、Windows MySQL 8.4.11 等。浏览器测试用 tools/requirements-test.txt 锁定的环境。学生键盘、兼容性、规模和写入查询按各自说明单独复跑。使用全新的输出位置，运行测试时移除无关的凭据环境变量。

~~~powershell
$dir = '../02-交付报告/2026-12-23-迭代验收/第三十三轮'
$jar = 'D:/Folio/Folio/app.jar'
$bin = 'target/mysql-8.4.11-winx64/bin'
python -B -X utf8 "$dir/java_check.py" D:/Folio/Folio-standalone.bundle D:/Folio/Folio-source.zip target/rebuilt-33
python -B -X utf8 tools/verify_routes.py --jar $jar --output target/routes-33.md
python -B -X utf8 "$dir/mysql/upgrade.py" $jar $bin target/upgrade-33.json
python -B -X utf8 "$dir/malformed/capture.py" --jar $jar --mysql-bin $bin --out target/denials-33.json
python -B -X utf8 "$dir/malformed/verify.py" target/denials-33.json
python -B -X utf8 "$dir/mysql/collect.py" --jar $jar --mysql-bin $bin --out target/mysql-33.json
python -B -X utf8 "$dir/mysql/verify.py" target/mysql-33.json
python -B -X utf8 tools/verify_local_reliability.py --jar $jar --mysql-bin $bin --output target/load-33.md --samples target/samples-33.json
python -B -X utf8 "$dir/recovery/collect.py" --jar $jar --mysql-bin $bin --out target/restore-33
python -B -X utf8 "$dir/recovery/verify.py" --directory target/restore-33 --jar-sha256 (Get-FileHash $jar).Hash.ToLowerInvariant()
$env:SMS_B915ER_CHANNEL = 'chromium'
$env:PLAYWRIGHT_B915ERS_PATH = 'D:/Folio/isolated-chromium'
python -B -X utf8 -m playwright install chromium
python -B -X utf8 "$dir/../第二十一轮/check_ui.py" --jar $jar --workers 3 --out target/ui-33
~~~

如有历史仓库，在单独目录使用下列命令复验快进。增量包依赖主线 `3d54e15` 及其历史。无历史时，可直接用独立源码包复建。

~~~powershell
python -B -X utf8 "$dir/rehearse33.py" D:/Folio/original-repository D:/Folio/Folio-history.bundle D:/Folio/Folio-source.zip target/handoff-33.json
~~~
