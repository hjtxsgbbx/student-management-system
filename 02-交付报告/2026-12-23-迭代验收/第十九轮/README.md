# 第十九轮复验说明

[交付结论](../第十九轮.md) · [长度对照](bounds/length-c.json) · [横屏键盘](conflict/landscape/results.json) · [四周补课](comparison/README.md) · [FET](fet/README.md) · [错误类型对照](types.txt)

本轮 23 个模块首跑通过 398/398，其中 395 个使用浏览器夹具，另有 3 个 Node 用例。 [首次执行顺序](confirmed/first-run.txt) · [分类依据](runtimes.json) · [模块明细](confirmed/browser/) · [汇总](confirmed/summary.json)

## 离线检查

从验收压缩包完整解压，保留第六到第十九轮的相对位置。先在本目录使用 Python 3.12 标准库执行以下命令。将 D:/Folio 换成实际交付目录。最后一项会读取试用包解压出的应用和原始源码压缩包。

~~~powershell
python -B -X utf8 verify_round.py
python -B -X utf8 verify_samples.py
python -B -X utf8 verify_delivery.py --jar D:/Folio/Folio/app.jar --source D:/Folio/Folio-source.zip --trial D:/Folio/Folio-trial.zip
~~~

verify_round.py 核对本轮和前一轮的记录及脚本结果。verify_samples.py 复算本轮 1080 次报名，mixed/verify.py 另算 240 次混合读写。verify_round.py 同时执行这两项，检查恢复报告字段与版本，不会再次启动数据库或逐行读取已释放的数据库。verify_rejections.py 在内存里构造 37 个错误样本，检查提前候补、标记类型错误、错误汇总和高度缺失是否被拒绝。原需求的完整复核还需要历史仓库。校验原始材料时不用 Python 的 -O 模式。

## 在 Windows 上重新运行

解压源码和验收材料，使 backend 与 02-交付报告 同级。使用 JDK 17、Maven、Node.js、Git 和 Python 3.12。从 backend 开始，选一个全新目录。以下安装命令需联网。浏览器位于单独目录，不清理用户现有目录。

~~~powershell
$here = '../02-交付报告/2026-12-23-迭代验收/第十九轮'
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
& $python -B -X utf8 "$here/preflight.py" --source $source --jar $jar --out "$job/primary" --workers 3
~~~

[启动检查](preflight.py)逐个比较源码文件、核对包摘要和两项锁定依赖，再打开本机表格检查列标题。失败会在新目录写 preflight.json 并以非零状态退出，未启动时不计任何用例通过。只做准备检查可加 `--probe-only`。单独复跑可加 `--suite schedule_ui_test`，每次使用不同的 --out。check_ui.py 按模块保留 pytest 状态、解释器与模块版本、请求的浏览器通道和是否指定安装目录。通道由测试夹具读取，不能把请求参数本身当作每个用例的运行轨迹。

[Playwright 文档](https://playwright.dev/python/docs/browsers)区分完整 Chromium 的新无头模式与默认的独立无头程序。这里选择 chromium 通道。--no-shell 不下载独立无头程序，所以同一目录下的空通道检查会找不到该程序。复查系统 Edge 时显式选择 msedge。远端流水线使用 Ubuntu，本轮仅验证本机 Windows。

### 单独检查测试组成与打包

~~~powershell
& $python -B -X utf8 "$here/classify.py" "$job/runtimes.json"
& $python -B -X utf8 "$here/java_check.py" "$root/Folio-standalone.bundle" $source "$job/build"
& $python -B -X utf8 "$here/verify_delivery.py" --jar $jar --source $source --rebuild "$job/build/copy/backend/target/student-management-system-1.0.0.jar"
~~~

classify.py 只收集，不执行测试。它按每个 pytest 项的夹具依赖区分 395 个浏览器场景和三个 Node 检查。java_check.py 需要已缓存的 Maven 依赖，执行离线 package，输出到新目录的 java.json，并核对 42 份 XML 的 441 项结果。无参核验时使用归档的 [java.json](java.json)。保留每份 XML 摘要与逐项状态，不分发日志、机内路径和运行参数。确认没有重复、失败、错误、跳过或测试框架报告的重试通过。

在含原项目 main 历史的本机仓库中，可用 `python -B -X utf8 "$here/rehearse19.py" .. "$root/Folio-history.bundle" $source "$job/merge.json"` 复演快进。只操作临时克隆。验证分支 validation/source19 的工作树与压缩包逐项比较，允许记录换行符差异，其他内容差异均需排查。再核对仅变更两个 README 的 validation/docs19。原仓库和远端不作变更。

试用包检验同时核对[试用包摘要](trial.json)、应用及与源码共有的 13 个文件。用包内脚本复算四次演练，与归档一致。工具测试的 11 个模块和 228 个用例名称见 [tools.json](tools.json)。工具测试使用本机 Python，浏览器模块另用前述锁定依赖。工具测试报告去除了主机名，保留原 XML 的摘要。

## 本轮业务复验

从 backend 运行，浏览器采集另需本机 Edge。每次选择新目录。上轮旧包须放在第十八轮源码对应的环境运行，以免验收工具拒绝混用不同版本的静态资源。本轮首次从旧工作区测试候选时，资源校验即中止。使用与包对应的目录后，逐项核验本轮新旧结果。

~~~powershell
& $python -B -X utf8 tools/verify_routes.py --jar $jar --output "$job/routes.md"
& $python -B -X utf8 "$here/classes/run.py" $jar "$job/classes"
& $python -B -X utf8 "$here/original/run.py" $jar "$job/original"
& $python -B -X utf8 "$here/conflict/run.py" $jar "$job/current" 850
& $python -B -X utf8 "$here/conflict/run.py" $jar "$job/short" 568
& $python -B -X utf8 "$here/conflict/run.py" $jar "$job/many" 568 --many
& $python -B -X utf8 "$here/conflict/keyboard.py" $jar "$job/keyboard"
& $python -B -X utf8 "$here/conflict/geometry.py" $jar "$job/geometry"
& $python -B -X utf8 "$here/conflict/landscape.py" $jar "$job/landscape"
& $python -B -X utf8 "$here/deferred/run.py" $jar "$job/deferred"
& $python -B -X utf8 tools/weekly_trial.py --drill --jar $jar --out "$job/drill"
& $python -B -X utf8 tools/weekly_trial.py --review --out "$here/drill"
~~~

[横屏实测](conflict/landscape.py)通过两个窗口真实暂存与冲突操作，检查焦点和保留输入。增加滚动到底和逐格测量后重新采集两组横屏。verify_round.py 另核对前后截图不同，滚动距离等于总高度减可视高度，版本、列名和末行的三处坐标均命中。[几何检查](conflict/geometry.py)向本机页面注入合成数据，主动聚焦并居中快照，不写成绩。对照组为中间候选，其摘要和三处失败均保留在 [first](conflict/first/results.json)，不另发中间应用包。采集后补强了比对脚本中的行数、列名和末行断言，并对保留的记录离线重验。未把几何检查当作真人使用、系统读屏或后端实测。

[试排演练](drill/review.json)没有计时值，timingVersion 为空。两位真实参与者和四次首测仍缺。四周审批与 [FET 对照](comparison/README.md)另有独立采集和复验入口，须保留第十三轮的采集和校验脚本。

## 独立 MySQL 复测

使用 Windows MySQL 8.4 的二进制目录和全新输出路径。测试在本机临时目录创建实例，仅监听回环地址。确保临时目录可写且路径为 ASCII。依次运行，不需要传入现有数据目录。$mysqlBin 改为本机目录。

~~~powershell
$mysqlBin = 'target/mysql-8.4.11-winx64/bin'
& $python -B -X utf8 "$here/bounds/run.py" --jar $jar --mysql-bin $mysqlBin --out "$job/length.json"
& $python -B -X utf8 "$here/race/run.py" --mysql-bin $mysqlBin --jar $jar --samples "$job/race.json"
& $python -B -X utf8 "$here/race/run.py" --verify --samples "$job/race.json"
& $python -B -X utf8 tools/verify_live_restore.py --windows-source --mysql-bin $mysqlBin --jar $jar --output "$job/live.md"
& $python -B -X utf8 tools/verify_local_reliability.py --mysql-bin $mysqlBin --jar $jar --output "$job/load.md" --samples "$job/samples.json"
& $python -B -X utf8 "$here/verify_samples.py" $job
& $python -B -X utf8 "$here/mixed/run.py" --mysql-bin $mysqlBin --jar $jar --samples "$job/mixed.json"
& $python -B -X utf8 "$here/mixed/verify.py" "$job/mixed.json"
~~~

比较每批错误、录取和候补人数、先后次序、读取时点、逐表一致性和恢复前后业务值。计时受本机负载影响。新实验的日志位点、写入量、耗时和摘要应按实测保留。归档检查中的固定值只用于识别本次结果。


长度对照另需第十八轮 JAR 和同轮源码。用第十八轮 backend 作为当前目录，指定本轮 bounds/run.py 的完整路径和新输出文件，增加 --before。无旧包时可核对 [旧样本](bounds/before.json)。程序校验了两个数据库各自的旧响应，旧程序中只有 MySQL 接受 99 个汉字加书本表情。按 [浏览器字符串计数规则](https://developer.mozilla.org/en-US/docs/Web/JavaScript/Reference/Global_Objects/String/length)，这一例长度为 101 个 UTF-16 单元。对照记录先采集，随后补入了旧版逐格断言。没有重写原请求记录。
