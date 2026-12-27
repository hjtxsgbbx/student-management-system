# 第二十四轮复验说明

[本轮结论与外部依赖](../第二十四轮.md) · [教务回查](office.json) · [数据库争用及故障](mysql/README.md) · [V12 升级](upgrade/README.md) · [恢复](live.md)

## 先查真实版本

本轮 [398 份源码](rebuild.json)对应独立本机验收仓库的 `b627179adad039c186a10c521cad4cf28e4daeeb`。受测 JAR 的 SHA-256 为 `88239d845b7e4d2863ecc99e9df2fd1afbb9d7130b0bc0864d9ab604a5a2fb45`。脚本显示的工作区分支基线 `b758f41` 不能单独定位受测内容。请使用源码 ZIP 的提交标识、应用摘要和[内部文件清单](contents.sha256)核对。

将三个软件交付物 Folio-source.zip、Folio-trial.zip、Folio-standalone.bundle 放在同一目录。解压验收包，保留历史子目录。在本目录用 Python 3.12 运行，替换下方目录。

~~~powershell
python -B -X utf8 verify_round.py --distribution D:/Folio
~~~

成功时末行以 `PASS R24` 开头。不带参数时仅查存档。程序核对[验收文件清单](records.sha256)、三个交付物、工具及浏览器测试源码、[接口](routes.md)、[Java 结果](java.json)、[工具结果](tools.json)、[第一组报名采样](samples.json)、[浏览器任务结束后另测](repeat-load/samples.json)、升级、故障和恢复，并调用上轮离线复验。旧轮引用各自版本，本轮只用新版交付物。本命令不会再次启动数据库或浏览器。只对可信来源执行。摘要校验不证明署名或签收。

## 对照原始运行

| 项目 | 当前样本和通过条件 |
|---|---|
| Java | 两次完整 Maven 测试各 445 项，不叠加。归档取自独立克隆的 42 份测试报告。每项保留测试名、状态、时长及所属报告摘要，无跳过。另列旧实现的[四项失败](red.json) |
| 应用与脚本 | [104 个 HTTP 方法与路径](routes.md)均完成业务断言。工具测试 11 个模块，共 326 项。工具使用源码文件摘要核对，未计为应用接口 |
| 浏览器和 Node | 23 个模块共 398 项，其中 3 项在 Node 运行。按同一应用、模块、用例标识和结果逐个匹配。[上次启动故障](../第二十一轮/confirmed/README.md)原因仍未确定。本轮无须用往轮成绩替代 |
| 新增页面核对 | [Edge 脚本](office.py)在独立 H2 上用接口准备两批共五节课，再以教务身份通过界面回查。四次搜索均命中一行，核对内容和页面宽度。此项单列，不另加课程页面验收数 |
| MySQL | [升级](upgrade/README.md)、[排课](mysql/README.md)、[九批并发报名](load.md)、[持续写入回放](live.md)各用独立临时实例。不可将这些记录当作真实学校负载、跨主机灾备或真人首测 |

## 从源码现场重做

分别解压源码和试用包，将验收材料的 02-交付报告 放在源码 backend 同级。从 backend 运行。使用 Windows、Java 17、已缓存依赖的 Maven、Node.js、Edge、Python 3.12 及 tools/requirements-test.txt 指定环境。输出用全新路径，测试进程仅保留必要环境变量，避免将凭据带入诊断文件。MySQL 测试按上表分项说明重做。

~~~powershell
$dir = '../02-交付报告/2026-12-23-迭代验收/第二十四轮'
$jar = 'D:/Folio/Folio/app.jar'
python -B -X utf8 "$dir/java_check.py" D:/Folio/Folio-standalone.bundle D:/Folio/Folio-source.zip target/rebuilt-24
python -B -X utf8 tools/verify_routes.py --jar $jar --output target/routes-24.md
python -B -X utf8 "$dir/office.py" $jar target/office-24.json
$env:SMS_BROWSER_CHANNEL = 'chromium'
$env:PLAYWRIGHT_BROWSERS_PATH = 'D:/Folio/isolated-chromium'
python -B -X utf8 -m playwright install chromium
python -B -X utf8 "$dir/../第二十一轮/check_ui.py" --jar $jar --workers 3 --out target/ui-24
~~~

## 独立交接

[复建](bundle-verified.json)用无前置提交的 Folio-standalone.bundle 全新克隆。398 份源文件与源码 ZIP 一致，重新打包的整包摘要及内部 565 份文件一致。[差异清单](changes.json)列出相对上一版改变的 13 份源码和 15 份 JAR 内文件。

[快进记录](merge.json)用增量历史包和带主线 `3d54e15` 历史的仓库，在临时副本验证到 validation/docs24。83 个提交，273 份文件字节相同，125 份仅换行不同，静态检查通过。validation/r24 另含记录、计划及手册一处历史版本号订正。原仓库的主线和远端均未修改。

~~~powershell
python -B -X utf8 "$dir/rehearse24.py" D:/Folio/original-repository D:/Folio/Folio-history.bundle D:/Folio/Folio-source.zip D:/Folio/handoff-result.json
~~~
