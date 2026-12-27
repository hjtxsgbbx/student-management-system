# 第二十五轮复验说明

[本轮结论与外部依赖](../第二十五轮.md) · [教务回查](trace/README.md) · [数据库争用及故障](mysql/README.md) · [恢复](recovery/README.md)

## 先查真实版本

本轮 [398 份源码](rebuild.json)对应独立本机验收仓库的 `7209443d155b967fd8d277dcae1c48c91c142740`。受测 JAR 的 SHA-256 为 `02c2fdb76424ca0b7870908eeb2b66041dfdc14588db207987b8b7bb0cb8612e`。脚本显示的工作区分支基线 `b758f41` 不能单独定位受测内容。请使用源码 ZIP 的提交标识、应用摘要和[内部文件清单](contents.sha256)核对。

将三个软件交付物 Folio-source.zip、Folio-trial.zip、Folio-standalone.bundle 放在同一目录。解压验收包，保留历史子目录。在本目录用 Python 3.12 运行，替换下方目录。

~~~powershell
python -B -X utf8 verify_round.py --distribution D:/Folio
~~~

成功时末行以 `PASS R25` 开头。不带参数时仅查存档。程序核对[验收文件清单](records.sha256)、三个交付物、工具及浏览器测试源码、[接口](routes.md)、[Java 结果](java.json)、[工具结果](tools.json)、[教务操作](trace/after/evidence.json)、[数据库结果](mysql/result.json)与[逐条恢复记录](recovery/evidence.json)，并调用上轮离线复验。旧轮引用各自版本，本轮只用新版交付物。本命令不会再次启动数据库或浏览器。只对可信来源执行。摘要校验不证明署名或签收。

## 对照原始运行

| 项目 | 当前样本和通过条件 |
|---|---|
| Java | 最终版 Maven 测试 445 项。归档取自独立克隆的 42 份测试报告。每项保留测试名、状态、时长及所属报告摘要，无跳过。新增断言附在四项已有测试中，不重复计数 |
| 应用与脚本 | [104 个 HTTP 方法与路径](routes.md)均完成业务断言。工具测试 11 个模块，共 326 项。工具使用源码文件摘要核对，未计为应用接口 |
| 浏览器和 Node | 23 个模块共 398 项，其中 3 项在 Node 运行。按同一应用、模块、用例标识和结果逐个匹配。[上次启动故障](../第二十一轮/confirmed/README.md)原因仍未确定。本轮无须用往轮成绩替代 |
| 新增页面核对 | [Edge 脚本](trace/run.py)走登录及可见导航，按课程和日期定位。在两种宽度下分别检查直排的第 100 场、批准补课的第 2 场、考试、已批准申请和旧课。另核教师与学生没有相关入口。两版各 12 个角色页面，均不作为新增课堂验收项 |
| MySQL | [争用、检索与时钟](mysql/README.md)和[持续写入回放](recovery/README.md)分别使用临时实例。旧版 V12 迁移和九批并发报名见[第二十四轮](../第二十四轮/README.md)。切勿将同机数据用于承诺生产容量或异地恢复时间 |

## 从源码现场重做

分别解压源码和试用包，将验收材料的 02-交付报告 放在源码 backend 同级。从 backend 运行。使用 Windows、Java 17、已缓存依赖的 Maven、Node.js、Edge、Python 3.12 及 tools/requirements-test.txt 指定环境。输出用全新路径，测试进程仅保留必要环境变量，避免将凭据带入诊断文件。MySQL 测试按上表分项说明重做。

~~~powershell
$dir = '../02-交付报告/2026-12-23-迭代验收/第二十五轮'
$jar = 'D:/Folio/Folio/app.jar'
python -B -X utf8 "$dir/java_check.py" D:/Folio/Folio-standalone.bundle D:/Folio/Folio-source.zip target/rebuilt-25
python -B -X utf8 tools/verify_routes.py --jar $jar --output target/routes-25.md
python -B -X utf8 "$dir/trace/run.py" after $jar target/trace-25
$env:SMS_BROWSER_CHANNEL = 'chromium'
$env:PLAYWRIGHT_BROWSERS_PATH = 'D:/Folio/isolated-chromium'
python -B -X utf8 -m playwright install chromium
python -B -X utf8 "$dir/../第二十一轮/check_ui.py" --jar $jar --workers 3 --out target/ui-25
~~~

## 独立交接

[复建](bundle-verified.json)用无前置提交的 Folio-standalone.bundle 全新克隆。398 份源文件与源码 ZIP 一致，重新打包的整包摘要及内部 566 份文件一致。[差异清单](changes.json)列出相对上一版改变的 7 份源码和 7 份 JAR 内文件。

[快进记录](merge.json)用增量历史包和带主线 `3d54e15` 历史的仓库，在临时副本验证到 validation/handoff25。88 个提交，273 份文件字节相同，125 份仅换行不同，静态检查通过。validation/r25 另含记录、计划和复查脚本。原仓库的主线和远端均未修改。

~~~powershell
python -B -X utf8 "$dir/rehearse25.py" D:/Folio/original-repository D:/Folio/Folio-history.bundle D:/Folio/Folio-source.zip D:/Folio/handoff-result.json
~~~
