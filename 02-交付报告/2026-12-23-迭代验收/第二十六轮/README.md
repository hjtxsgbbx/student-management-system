# 第二十六轮复验说明

[本轮结论与依赖](../第二十六轮.md) · [键盘实录和截图](keyboard/README.md) · [上轮通用回查设计](../第二十五轮/trace/README.md)

## 核对受测版本

独立本机验收仓库的源码节点为 `918c5c0b069590312fdb398b4a5e835975d2fe7e`。应用 SHA-256 为 `ec838cb8ac6c55c6ef8c12494a0f2e4a9815df4f3c13c45ac082048012dfcb11`。[源码包](rebuild.json)中 398 个文件与工作区对应文件一致。工作区分支基线 b758f41 只供追溯，单独签出它不能重现此版本。

将 Folio-source.zip、Folio-trial.zip 和 Folio-standalone.bundle 放在同一目录。解压验收包并保留历次目录。在本目录使用 Python 3.12 运行以下命令，按实际情况替换目录。

~~~powershell
python -B -X utf8 verify_round.py --distribution D:/Folio
~~~

末行应以 `PASS R26` 开头。不传参数仅查归档。核验[文件摘要](records.sha256)、软件包、测试标识、按键和截图，递归复算上一轮材料。此命令不启动浏览器或数据库。只运行可信来源的脚本。文件一致性无法证明作者身份。

| 证据 | 核查范围 |
|---|---|
| [键盘操作](keyboard/README.md) | 两个宽度、三条路线，两版共 12 次，22 个控件截图。旧版允许观测到的日期截断。登录后从首页开始，未计数据准备 |
| [通用回查](trace/after/evidence.json) | 在新版重走十条教务路径和十二个教师、学生页面。另有 21 张实测图。该组使用鼠标选择导航，与纯键盘实验分别报告 |
| [Java](java.json) | 在全新克隆中运行 42 组共 445 项，逐项核对名称和结果，无跳过 |
| [HTTP](routes.md) 与 [工具](tools.json) | H2 实测 104 条方法与路径。11 个工具模块共 326 项。工具不计为应用接口 |
| [浏览器和 Node](browser/full/page-evidence.md) | 23 个模块 398 项全部通过，包括浏览器 395 项和 Node 3 项，按版本、用例、结果逐个匹配。使用单独的 Chromium 目录。保留[早期故障](../第二十一轮/confirmed/README.md)及复跑说明 |

只改了静态文件。[MySQL 时差和排课冲突](../第二十五轮/mysql/README.md)与[持续写入恢复](../第二十五轮/recovery/README.md)使用上一版。两组负载测试见[第二十四轮](../第二十四轮.md)。本轮没有以旧结果替代新版本的容量、跨主机恢复或人工验收。

## 从源码现场重做

分别解压源码和试用包，将验收材料的 02-交付报告 放在源码 backend 同级。从 backend 运行。使用 Windows、Java 17、已缓存依赖的 Maven、Node.js、Edge、Python 3.12 及 tools/requirements-test.txt 指定环境。输出用全新路径，测试进程仅保留必要环境变量，避免将凭据带入诊断文件。复测旧版需另解压第二十五轮的试用包。

~~~powershell
$dir = '../02-交付报告/2026-12-23-迭代验收/第二十六轮'
$jar = 'D:/Folio/Folio/app.jar'
python -B -X utf8 "$dir/java_check.py" D:/Folio/Folio-standalone.bundle D:/Folio/Folio-source.zip target/rebuilt-26
python -B -X utf8 tools/verify_routes.py --jar $jar --output target/routes-26.md
python -B -X utf8 "$dir/keyboard/run.py" before D:/Folio-25/Folio/app.jar target/keys-25
python -B -X utf8 "$dir/keyboard/run.py" after $jar target/keys-26
python -B -X utf8 "$dir/../第二十五轮/trace/run.py" after $jar target/trace-26
$env:SMS_BROWSER_CHANNEL = 'chromium'
$env:PLAYWRIGHT_BROWSERS_PATH = 'D:/Folio/isolated-chromium'
python -B -X utf8 -m playwright install chromium
python -B -X utf8 "$dir/../第二十一轮/check_ui.py" --jar $jar --workers 3 --out target/ui-26
~~~

## 独立交接

[复建](bundle-verified.json)用无前置提交的 Folio-standalone.bundle 全新克隆。398 份源文件与源码 ZIP 一致，重新打包的整包摘要及内部 566 份文件一致。[差异清单](changes.json)列出相对上一版改变的 5 个前端文件及其对应的 5 份 JAR 资源。

[快进记录](merge.json)用增量历史包和带主线 `3d54e15` 历史的仓库，在临时副本验证到 validation/handoff26。91 个提交，273 份文件字节相同，125 份仅换行不同，静态检查通过。validation/r26 另含记录、计划和复查脚本。原仓库的主线和远端均未修改。

~~~powershell
python -B -X utf8 "$dir/rehearse26.py" D:/Folio/original-repository D:/Folio/Folio-history.bundle D:/Folio/Folio-source.zip D:/Folio/handoff-result.json
~~~
