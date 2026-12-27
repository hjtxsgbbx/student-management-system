# 第 34 轮 · 验收记录和复建步骤

[本轮发现](../第三十四轮.md) · [学生键盘重试](focus/README.md) · [T95 交接单](T95交接单.md) · [教师核对表](教师核对表.md)

## 核验已归档的结果

把验收包解压，保留历次目录、团队协作材料及 deploy 中的 database_admin.py、DatabaseAdmin.java。将 Folio-source.zip、Folio-trial.zip 和 Folio-standalone.bundle 放在同一个目录。在本目录以 Python 3.12 执行以下命令，按实际位置替换 D:/Folio。

~~~powershell
python -B -X utf8 verify_round.py --distribution D:/Folio
~~~

脚本核对[证据清单](records.sha256)、构件、源码、测试身份及以下实测结果，递归复核历史包，末行以 `PASS R34` 开头。省略 --distribution 时只核对已保存的证据。离线核对不会重启应用或重跑所有实验。摘要用于确认文件一致，无法证明人员身份。

| 核对项 | 结果和限制 |
|---|---|
| [受测版](rebuild.json) | 本地验收仓库 validation/source34 对应 `a718d62dd330f19d5facea96a32f21fed8103b38`。应用 SHA-256 为 `b7a113f4f064ee42c18852d8d103df43f36d16818e1cfd8f712c6b717987ca86`。工作区的原分支 HEAD 不含全部改动 |
| [快进演练](merge.json) | 在隔离主线副本从 3d54e15 快进 126 个提交至 validation/handoff34，276 个文件字节一致，125 个仅换行不同。此前的 validation/reviewlog34 保留上轮评语，validation/source34 受测后仅补两处说明。validation/r34 另存本轮证据和索引。未推送 |
| [独立复建](bundle-verified.json) | 从无前置历史依赖的 Git 包克隆，401 个源文件与压缩包逐一核对。独立构建的 JAR 摘要相同。[变动](changes.json)涉及 6 个源码包文件、571 个应用文件中的 4 个 |
| [Java](java.json) 与 [HTTP](routes.md) | 42 个测试类共 445 项通过，104 种接口方法与路径成功。新断言加入现有用例。未以 HTTP 成功率推断分支覆盖率 |
| [工具](tools.json) 与[浏览器](browser/full/page-evidence.md) | 11 个 Python 模块 327 项，23 个模块含 395 个浏览器用例和 3 个 Node 用例。全量使用独立 Chromium、Playwright 1.58.0 与 pytest 8.3.4。额外的 Edge 专项不重复计入 |
| [成绩与焦点](focus/README.md) | Edge 在 320、1280 像素复查，6 次异常返回不再抢焦，24 组模拟矛盾全部可用键盘恢复。另核对合法缺考、缓考、零分和未公布。25 项反例，正式对照 8 张图 |
| [四周送审](comparison/README.md) | 四周补课的两组教学题中，原单手调各需 22 次操作、15 个业务请求，选择只往后找各需 18 次、11 个请求。6 条完成路径均由师生分开回查四天，另有 1 条无解路径未送审。 |
| [五万单](scale/README.md)与[旧档](compat/README.md) | 两个模拟账号按开课代码查全量，交付包 P95 为 979.516 毫秒。V13 旧版、本版和加 V14 索引后本版各查同一批 51 条申请 23 次 |
| [按日期查](matrix/README.md)与[双账号对照](duo/README.md) | 以每组 P95 严格低于一秒判断，单账号 1/4 组达标，双账号首轮 4/4、复跑 1/4。单会话 360 次正式请求，新增、修改各 240 条 SQL。双会话两轮各 200 次，保留首次预热核验失败 |
| [语句选择](plans/README.md)与[分段诊断](profile/README.md) | 独立教学库中 18 条主查询的完整语句摘要，15 条匹配快速筛选，3 条匹配普通表达式。后者均为完好档、31 条命中且有课日索引的对照。 单独计时的诊断副本中，四组每次读取 5 万候选，组内中位数分别为取数和字段映射 267.5～464.7 毫秒、解析 217.5～580.3 毫秒、版本序列化及摘要 111.0～214.8 毫秒。 |
| [异常旧档](malformed/observed.json)与[升级](mysql/upgrade.json) | 本版新建库复验 18 条，教务读 9 次，按日期查教师、学生各 403，拒绝 13 个反例。另在 V13 上带 8 条旧档升至 V14，核对范围访问、课日变更及事务回滚 |
| [MySQL 争用](mysql/result.json)与[选课](load.md) | 四次争用、两次晚失败，停写恢复 47 表 231 行。报名 9 批共 1,080 次，270 人次录取、810 人次候补，零错误。24 并发三批 P95 为 490.2、312.6、242.2 毫秒 |
| [持续写入恢复](recovery/live.md) | 已确认 311 笔，快照 5 笔，回放 306 笔，47 表 923 行一致。校验器拒绝 14 份错误记录。限同机独立进程，源端主动停写，日志完整 |
| [离线交接](T95交接核验.html)与[双宽度测试](handoff.json) | 三个文件按摘要核对，导入须再次选文件。损坏文件、错误字段和过期版本被拦截。实际成员签收未提供 |

## 怎样读未达标记录

以每组 P95 严格低于一秒判断，单账号 1/4 组达标，双账号首轮 4/4、复跑 1/4。双账号首轮 P95 为 720.127～814.766 毫秒。两次预热因检查行数与假设不符，最初未通过离线校验。保留了原核验器和全部数据，按库内计数复查后又独立采集了一轮。每次分四组，每组 50 次。达到或超过 1 秒的请求分别为 37、0 和 109 次，各以 200 次为分母。主程序相同的初包单账号有 4/4 组达标。样本不同时间采集，不能推断双账号更快，也不能由最快的一批保证上线表现。总核验通过表示记录及计算可以重现。按组单列的 MISSED 和历史发现仍然保留，不能凭核验程序正常退出认定性能达标。

[学生端实录](focus/preview.mp4)用本机 Edge 展示正常打开课程、返回、模拟 503 及键盘重试。身份已遮挡。另有非常规路径使用事件记录复核。没有据此评价主观流畅度或真人读屏。

## 复核范围

两包 JAR 仅 student-catalog.js 不同。初包先修正成绩互相矛盾的情况，复核又发现返回总数可能与实际行数不符。最终包额外校验总数，测试保留在原浏览器用例内。诊断副本只有一处 Java 类插入计时点，不计入交付包和性能目标。试用包另行启动和退出。

矩阵采集按源码包中的字节计算文件摘要。Git 克隆的自动换行可能改变部分输入的字节，所以 [offline.py](matrix/offline.py) 使用 [inputs](matrix/inputs/) 内的七个原始文件。提供三个交付物时总核验逐个对照。归档验证不需要已启动的数据库，现场重新采集仍按各实验的依赖要求进行。

## 在新环境复跑

另行解压源码和验收包，让 backend 与 02-交付报告 同级。下面命令从 backend 运行，需要 Java 17、缓存齐全的 Maven、Python 3.12、Windows MySQL 8.4.11 等。浏览器测试用 tools/requirements-test.txt 锁定的环境。学生键盘、兼容性、规模和写入查询按各自说明单独复跑。使用全新的输出位置，运行测试时移除无关的凭据环境变量。

~~~powershell
$dir = '../02-交付报告/2026-12-23-迭代验收/第三十四轮'
$jar = 'D:/Folio/Folio/app.jar'
$bin = 'target/mysql-8.4.11-winx64/bin'
python -B -X utf8 "$dir/java_check.py" D:/Folio/Folio-standalone.bundle D:/Folio/Folio-source.zip target/rebuilt-34
python -B -X utf8 tools/verify_routes.py --jar $jar --output target/routes-34.md
python -B -X utf8 "$dir/mysql/upgrade.py" $jar $bin target/upgrade-34.json
python -B -X utf8 "$dir/malformed/capture.py" --jar $jar --mysql-bin $bin --out target/denials-34.json
python -B -X utf8 "$dir/malformed/verify.py" target/denials-34.json
python -B -X utf8 "$dir/mysql/collect.py" --jar $jar --mysql-bin $bin --out target/mysql-34.json
python -B -X utf8 "$dir/mysql/verify.py" target/mysql-34.json
python -B -X utf8 tools/verify_local_reliability.py --jar $jar --mysql-bin $bin --output target/load-34.md --samples target/samples-34.json
python -B -X utf8 "$dir/recovery/collect.py" --jar $jar --mysql-bin $bin --out target/restore-34
python -B -X utf8 "$dir/recovery/verify.py" --directory target/restore-34 --jar-sha256 (Get-FileHash $jar).Hash.ToLowerInvariant()
$env:SMS_BROWSER_CHANNEL = 'chromium'
$env:PLAYWRIGHT_BROWSERS_PATH = 'D:/Folio/isolated-chromium'
python -B -X utf8 -m playwright install chromium
python -B -X utf8 "$dir/../第二十一轮/check_ui.py" --jar $jar --workers 3 --out target/ui-34
~~~

如有历史仓库，在单独目录使用下列命令复验快进。增量包依赖主线 `3d54e15` 及其历史。无历史时，可直接用独立源码包复建。

~~~powershell
python -B -X utf8 "$dir/rehearse34.py" D:/Folio/original-repository D:/Folio/Folio-history.bundle D:/Folio/Folio-source.zip target/handoff-34.json
~~~
