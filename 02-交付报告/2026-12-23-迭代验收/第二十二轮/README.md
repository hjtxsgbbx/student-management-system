# 第二十二轮复验说明

[结论与问题处理](../第二十二轮.md) · [两版首测复算](trial/README.md) · [四周补课的三次占用](race/README.md) · [上一轮启动异常](../第二十一轮/confirmed/README.md)

## 先核对三个交付物

解压可信的 Folio-evidence.zip，保留各轮相对目录。进入本目录，用 Python 3.12 运行下列命令。将 D:/Folio 替换为存放 Folio-source.zip、Folio-trial.zip 和 Folio-standalone.bundle 的目录。

~~~powershell
python -B -X utf8 verify_round.py --distribution D:/Folio
~~~

末行应是 `PASS R22 trial checks, scheduling conflicts, release and earlier evidence`。不带 --distribution 时只检查归档记录。此命令不会开浏览器、运行数据库或另做真人试用。摘要用于核对内容，不能证明作者身份。运行前应核对来源，不要执行不信任的脚本。

## 重新实测

把源码包、试用包分别解压。将验收包的 02-交付报告 放在源码 backend 同级。使用 Windows、Python 3.12、Java 17、Maven、Node.js、Edge 和按 tools/requirements-test.txt 安装的独立测试环境。复建依赖本机 Maven 离线缓存，所有输出路径均用尚未创建的新目录。从 backend 运行。

~~~powershell
$dir = '../02-交付报告/2026-12-23-迭代验收/第二十二轮'
$prev = '../02-交付报告/2026-12-23-迭代验收/第二十一轮'
$jar = 'D:/Folio/Folio/app.jar'
python -B -X utf8 "$dir/java_check.py" D:/Folio/Folio-standalone.bundle D:/Folio/Folio-source.zip target/rebuilt-22
python -B -X utf8 -m pytest -q --tb=short -p no:cacheprovider tools/weekly_trial_test.py
python -B -X utf8 tools/weekly_trial.py --drill --jar $jar --out target/drill-22
python -B -X utf8 tools/weekly_trial.py --review --out target/drill-22
~~~

首测反例需要两轮源码包，详见[17 组输入](trial/README.md)。真实页面测试详见[抢占测试](race/README.md)。便于独立复核，将三个时机的截图、网络响应与读回分开留存。试用版不含真人首测。

## 复跑成绩模块

本次从第二十一轮的源码包干净解压至独立目录，用该轮原 JAR 副本和测试脚本。第二十二轮只改变三份试用工具文件，23 个模块的测试文件和 JAR 均未改变。先用三个工作进程跑完 23 个模块，再并行复跑最先启动的三个模块。使用独立的 Chromium 安装目录。下列命令中的 Python 指锁定版本的解释器，浏览器目录需预先准备。

~~~powershell
$env:SMS_BROWSER_CHANNEL = 'chromium'
$env:PLAYWRIGHT_BROWSERS_PATH = 'D:/Folio/isolated-chromium'
python -B -X utf8 "$prev/check_ui.py" --jar $jar --workers 3 --out target/all-22
python -B -X utf8 "$prev/check_ui.py" --jar $jar --workers 3 --suite results_ui_test --suite enterprise_ui_test --suite score_editor_ui_test --out target/repeat-22
~~~

[整套成绩模块](browser/full/results_ui_test.json)与[另外复跑](browser/repeat/results_ui_test.json)不合并计数。上一次启动异常尚未定位。只保存用例名、状态、工具版本和应用摘要等结构化记录。失败时留意命令输出和临时日志可能包含本机环境信息，不要把原始日志放入交付包。

## 本地 Git 交接

- [复建记录](rebuild.json)和[独立 Git 包](bundle-verified.json)对应可直接克隆的 Folio-standalone.bundle。397 份文件与源码压缩包逐字节相同。
- [历史演练](merge.json)使用另一个 Folio-history.bundle。它依赖主线 3d54e15 及其历史，不能单独克隆。下列命令仅在临时副本快进到 validation/handoff22，含本次代码、说明与页面实测。validation/r22 还包含最终验收材料。首个交接版本只打包说明，静态核查发现 README 中的截图链接缺少目标。补齐实测文件后通过。
- [早期记录传递](transport.json)修复的是 Git 自动换行。对比 validation/r21 与 validation/transport22，旧文件只有换行差异，另增加一条局部 Git 属性。关闭自动换行检出后，3,206 份旧记录与原件一致。validation/r21 的第十三轮旧校验曾因第十轮求解器文件换行而失败。保留原始历史，不更改旧摘要。

~~~powershell
python -B -X utf8 "$dir/rehearse22.py" D:/Folio/original-repository D:/Folio/Folio-history.bundle D:/Folio/handoff-result.json
~~~
