# 第二十七轮复验说明

[本轮结论与依赖](../第二十七轮.md) · [键盘实录和截图](keyboard/README.md) · [通用回查设计](../第二十五轮/trace/README.md)

## 核对受测版本

独立本机验收仓库的源码节点为 `fbf56c5a27ba8742f99f64de22dd0c478ad38763`。应用 SHA-256 为 `da6b16a6d3211c572801bb798a9dc6a82df7f4e2805c3a1d1aed53e8c8430380`。[源码包](rebuild.json)中 398 个文件与工作区对应文件一致。工作区分支基线 b758f41 只供追溯，单独签出它不能重现此版本。

将 Folio-source.zip、Folio-trial.zip 和 Folio-standalone.bundle 放在同一目录。解压验收包并保留历次目录及同级团队协作目录中的两份工作簿。在本目录使用 Python 3.12 运行以下命令，按实际情况替换目录。

~~~powershell
python -B -X utf8 verify_round.py --distribution D:/Folio
~~~

末行应以 `PASS R27` 开头。不传参数仅查归档。核验[文件摘要](records.sha256)、软件包、测试标识、按键和截图，递归复算上一轮材料。此命令不启动浏览器或数据库。只运行可信来源的脚本。文件一致性无法证明作者身份。

| 证据 | 核查范围 |
|---|---|
| [键盘操作](keyboard/README.md) | 两个宽度、三条路线，6 次完整路径、12 个截图。与第二十六轮同路线成对复算。登录后从首页开始，未计数据准备 |
| [通用回查](trace/after/evidence.json) | 在新版重走十条教务路径和十二个教师、学生页面。另有 21 张实测图。该组使用鼠标选择导航，与纯键盘实验分别报告 |
| [Java](java.json) | 在全新克隆中运行 42 组共 445 项，逐项核对名称和结果，无跳过 |
| [HTTP](routes.md) 与 [工具](tools.json) | H2 实测 104 条方法与路径。11 个工具模块共 326 项。工具不计为应用接口 |
| [浏览器和 Node](browser/full/page-evidence.md) | 23 个模块 398 项全部通过，包括浏览器 395 项和 Node 3 项，按版本、用例、结果逐个匹配。使用单独的 Chromium 目录。保留[早期故障](../第二十一轮/confirmed/README.md)及复跑说明 |
| [第二条和翻页](approval/README.md) | 26 张合成申请。10 次精确查找、8 个附加情境和 8 张截图。核对申请号、批准请求号与 3 个不同课次编号，另起独立库[按课表核对九个编号](approval/sessions.json) |
| [查询规模](query/README.md) | 1,000 和 50,000 行，192 次有效样本、8 份执行计划，按命中和未命中分开统计 |
| [MySQL](mysql/result.json) | 两次批准获胜，两次直排获胜，均一方成功一方冲突，另有两次故障回滚。停写恢复 46 表 199 行。24 份异常副本均被拒绝 |
| [持续写入](recovery/live.md) | 304 笔确认，快照 5 笔，回放两段日志补回 299 笔，46 表 909 行，14 个反例全部被拒绝。仅覆盖同一主机 |
| [报名](load.md) | 9 批共 1,080 次，全部成功，递补与审计核对 9/9。并发 24 三批 P95 分别为 305.7、252.9、257.4 毫秒。系统同时运行其他测试 |
| [交接](T95-check.json) | 在原件旁另存 T95 增补表。核工作簿摘要、版本与未签收状态。离线命令不重新运行电子表格程序，不能替代成员判断 |

## 从源码现场重做

分别解压源码和试用包，将验收材料的 02-交付报告 放在源码 backend 同级。从 backend 运行。使用 Windows、Java 17、已缓存依赖的 Maven、Node.js、Edge、Python 3.12 及 tools/requirements-test.txt 指定环境。输出用全新路径，测试进程仅保留必要环境变量，避免将凭据带入诊断文件。数据库测试需要本机 Windows MySQL 8.4.11 全套二进制程序，使用独立临时实例。

~~~powershell
$dir = '../02-交付报告/2026-12-23-迭代验收/第二十七轮'
$jar = 'D:/Folio/Folio/app.jar'
python -B -X utf8 "$dir/java_check.py" D:/Folio/Folio-standalone.bundle D:/Folio/Folio-source.zip target/rebuilt-27
python -B -X utf8 tools/verify_routes.py --jar $jar --output target/routes-27.md
python -B -X utf8 "$dir/approval/run.py" $jar target/approval-27
python -B -X utf8 "$dir/approval/reconcile.py" $jar target/approval-sessions-27.json
python -B -X utf8 "$dir/keyboard/run.py" after $jar target/keys-27
python -B -X utf8 "$dir/../第二十五轮/trace/run.py" after $jar target/trace-27
$bin = 'target/mysql-8.4.11-winx64/bin'
python -B -X utf8 "$dir/mysql/collect.py" --jar $jar --mysql-bin $bin --out target/race-27.json
python -B -X utf8 "$dir/recovery/collect.py" --jar $jar --mysql-bin $bin --out target/recovery-27
python -B -X utf8 tools/verify_local_reliability.py --jar $jar --mysql-bin $bin --output target/load-27.md --samples target/samples-27.json
python -B -X utf8 "$dir/query/collect.py" --jar $jar --mysql-bin $bin --out target/query-27.json
$env:SMS_BROWSER_CHANNEL = 'chromium'
$env:PLAYWRIGHT_BROWSERS_PATH = 'D:/Folio/isolated-chromium'
python -B -X utf8 -m playwright install chromium
python -B -X utf8 "$dir/../第二十一轮/check_ui.py" --jar $jar --workers 3 --out target/ui-27
~~~

## 独立交接

[复建](bundle-verified.json)用无前置提交的 Folio-standalone.bundle 全新克隆。398 份源文件与源码 ZIP 一致，重新打包的整包摘要及内部 566 份文件一致。[差异清单](changes.json)列出相对上一版改变的 7 个前端文件及其对应的 7 份 JAR 资源。

[快进记录](merge.json)用增量历史包和带主线 `3d54e15` 历史的仓库，在临时副本验证到 validation/reviewlog27。95 个提交，273 份文件字节相同，125 份仅换行不同，静态检查通过。validation/r27 另含记录、计划和复查脚本。原仓库的主线和远端均未修改。

~~~powershell
python -B -X utf8 "$dir/rehearse27.py" D:/Folio/original-repository D:/Folio/Folio-history.bundle D:/Folio/Folio-source.zip D:/Folio/handoff-result.json
~~~
