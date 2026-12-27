# 第十五轮复验说明

[本轮结论](../第十五轮.md) · [错误回执与监听](routing/README.md) · [登录与首屏](entry/README.md) · [原题对照](requirements/README.md)

第十四、十五轮的正式 JAR 相同。两轮源码 ZIP 的差异限于四个 Python 测试文件。先看[四份文件的摘要](test-changes.json)，再看[修正前清单](first-run.json)与[修正后的独立全量记录](confirmed/summary.json)。单独复跑、对照实验和全量验收分别计数。

## 离线检查

从验收压缩包完整解压，保留第六到第十五轮的相对位置。先在本目录使用 Python 3.12 标准库执行以下命令。将 D:/Folio 换成实际交付目录。最后一项会读取试用包解压出的应用和原始源码压缩包。

~~~powershell
python -B -X utf8 verify_round.py
python -B -X utf8 verify_samples.py
python -B -X utf8 verify_delivery.py --jar D:/Folio/Folio/app.jar --source D:/Folio/Folio-source.zip
~~~

verify_round.py 核对本轮和前一轮的记录及脚本结果。verify_samples.py 复算第十三轮的 1080 个 MySQL 样本。本轮没有重跑该负载。附件原文的完整复核还需要历史仓库，离线检查仅核对归档摘录。校验原始材料时不用 Python 的 -O 模式。

## 在 Windows 上重新运行

解压源码和验收材料，使 backend 与 02-交付报告 同级。使用 JDK 17、Maven、Node.js、Git 和 Python 3.12。从 backend 开始，选一个全新目录。以下安装命令需联网。浏览器位于单独目录，不清理用户现有目录。

~~~powershell
$here = '../02-交付报告/2026-12-23-迭代验收/第十五轮'
$root = 'D:/Folio'
$source = "$root/Folio-source.zip"
$jar = "$root/Folio/app.jar"
$job = (New-Item -ItemType Directory -Path 'target/independent-run' -ErrorAction Stop).FullName
py -3.12 -m venv "$job/env"
$python = "$job/env/Scripts/python.exe"
& $python -m pip install -r tools/requirements-test.txt
$env:PLAYWRIGHT_BROWSERS_PATH = "$job/browser"
$env:SMS_BROWSER_CHANNEL = 'chromium'
& $python -m playwright install chromium --no-shell
& $python -B -X utf8 "$here/preflight.py" --source $source --jar $jar --out "$job/primary" --workers 2
~~~

[启动检查](preflight.py)逐个比较源码文件、核对包摘要和两项锁定依赖，再打开本机表格检查列标题。失败会在新目录写 preflight.json 并以非零状态退出，未启动时不计任何用例通过。只做准备检查可加 `--probe-only`。单独复跑可加 `--suite schedule_ui_test`，每次使用不同的 --out。check_ui.py 按模块保留 pytest 状态、解释器与模块版本、请求的浏览器通道和是否指定安装目录。通道由测试夹具读取，不能把请求参数本身当作每个用例的运行轨迹。

[Playwright 文档](https://playwright.dev/python/docs/browsers)区分完整 Chromium 的新无头模式与默认的独立无头程序。这里选择 chromium 通道。--no-shell 不下载独立无头程序，所以同一目录下的空通道检查会找不到该程序。复查系统 Edge 时显式选择 msedge。远端流水线使用 Ubuntu，本轮仅验证本机 Windows。

### 单独检查测试组成与打包

~~~powershell
& $python -B -X utf8 "$here/classify.py" "$job/runtimes.json"
& $python -B -X utf8 "$here/java_check.py" "$root/Folio-standalone.bundle" $source "$job/build"
& $python -B -X utf8 "$here/verify_delivery.py" --jar $jar --source $source --rebuild "$job/build/copy/backend/target/student-management-system-1.0.0.jar"
~~~

classify.py 只收集，不执行测试。它按每个 pytest 项的夹具依赖区分 386 个浏览器场景和三个 Node 检查。java_check.py 需要已缓存的 Maven 依赖，执行离线 package，输出到新目录的 java.json，并核对 42 份 XML 的 435 项结果。无参核验时使用归档的 [java.json](java.json)。保留每份 XML 摘要与逐项状态，不分发日志、机内路径和运行参数。确认没有重复、失败、错误、跳过或测试框架报告的重试通过。

在含原项目 main 历史的本机仓库中，可用 `python -B -X utf8 "$here/rehearse15.py" .. "$root/Folio-history.bundle" $source "$job/merge.json"` 复演快进。只操作临时克隆。验证分支 validation/source15 的工作树与压缩包逐项比较，允许记录换行符差异，其他内容差异均需排查。原仓库和远端不作变更。

### 还原修正前的测试

~~~powershell
& $python -B -X utf8 "$here/restore_baseline.py" $source "$job/old"
~~~

这个操作只在新目录还原四个测试文件，其余 393 文件按当前导出内容解压。已经用第十四轮原始源码逐文件对照，[397 个文件全部匹配](restored.json)。原始用例中，两个分别注册一次的回执在本机可能漏掉第二次模拟。还原用于诊断，当前交付以 Folio-source.zip 为准。
