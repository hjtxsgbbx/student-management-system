# 第十七轮复验说明

[交付结论](../第十七轮.md) · [v6 和 v7 冲突原例](original/results.json) · [缓考审批](deferred/results.json) · [窄屏修改前](conflict/previous/results.json) · [修改后](conflict/current/results.json) · [混合请求](mixed/README.md)

正式包 23 个模块首次通过 395/395，按测试依赖分为 392 个浏览器用例和 3 个 Node 用例。 [首次执行顺序](confirmed/first-run.txt) · [分类依据](runtimes.json) · [逐模块状态](confirmed/browser/) · [汇总](confirmed/summary.json)。[候选包](candidate/)先单独运行 12 项录分和两项缓考，不计入正式包总数。

## 离线检查

从验收压缩包完整解压，保留第六到第十七轮的相对位置。先在本目录使用 Python 3.12 标准库执行以下命令。将 D:/Folio 换成实际交付目录。最后一项会读取试用包解压出的应用和原始源码压缩包。

~~~powershell
python -B -X utf8 verify_round.py
python -B -X utf8 verify_samples.py
python -B -X utf8 verify_delivery.py --jar D:/Folio/Folio/app.jar --source D:/Folio/Folio-source.zip
~~~

verify_round.py 核对本轮和前一轮的记录及脚本结果。verify_samples.py 复算本轮 1080 次报名，mixed/verify.py 另算 240 次混合读写。verify_round.py 同时执行这两项，检查恢复报告字段与版本，不会再次启动数据库或逐行读取已释放的数据库。verify_rejections.py 在内存里构造 11 个错误样本，检查提前候补、标记类型错误、错误汇总和高度缺失是否被拒绝。原需求的完整复核还需要历史仓库。校验原始材料时不用 Python 的 -O 模式。

## 在 Windows 上重新运行

解压源码和验收材料，使 backend 与 02-交付报告 同级。使用 JDK 17、Maven、Node.js、Git 和 Python 3.12。从 backend 开始，选一个全新目录。以下安装命令需联网。浏览器位于单独目录，不清理用户现有目录。

~~~powershell
$here = '../02-交付报告/2026-12-23-迭代验收/第十七轮'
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

classify.py 只收集，不执行测试。它按每个 pytest 项的夹具依赖区分 392 个浏览器场景和三个 Node 检查。java_check.py 需要已缓存的 Maven 依赖，执行离线 package，输出到新目录的 java.json，并核对 42 份 XML 的 435 项结果。无参核验时使用归档的 [java.json](java.json)。保留每份 XML 摘要与逐项状态，不分发日志、机内路径和运行参数。确认没有重复、失败、错误、跳过或测试框架报告的重试通过。

在含原项目 main 历史的本机仓库中，可用 `python -B -X utf8 "$here/rehearse17.py" .. "$root/Folio-history.bundle" $source "$job/merge.json"` 复演快进。只操作临时克隆。验证分支 validation/source17 的工作树与压缩包逐项比较，允许记录换行符差异，其他内容差异均需排查。原仓库和远端不作变更。



## 复验本轮调整

从 backend 执行，教学样本与主运行库隔离。原例和对比截图使用 Edge，命令中的 $previous 指向上轮归档试用包解出的 app.jar，SHA-256 为 f3b298fa8dff7dab45386e862c15c90745b4a7a83791b150dd950795e91e6cbd。各目标目录必须为新目录。没有旧包时可仅检查归档中的对照结果。相同宽度不代表相同设备。

~~~powershell
& $python -B -X utf8 tools/verify_routes.py --jar $jar --output "$job/routes.md"
& $python -B -X utf8 "$here/original/run.py" $jar "$job/original"
& $python -B -X utf8 "$here/conflict/run.py" $previous "$job/previous" 850
& $python -B -X utf8 "$here/conflict/run.py" $jar "$job/current" 850
& $python -B -X utf8 "$here/conflict/run.py" $jar "$job/short" 568
& $python -B -X utf8 "$here/deferred/run.py" $jar "$job/deferred"
~~~

原例中，S05 校验删除再改名时的提示和自动刷新。S18 从 v6 遇到 v7，重提后 v8。窄屏对照另起教学库，v3 遇到 v4，提交后 v5。按 Enter 展开、空格收起。检查整屏截图和测点，组件单独截图会触发自动滚动。缓考实验又另起一库，最终 v4。浏览器确实打开了录分窗口，申请、审批使用相应角色的接口。

## 建档和检查顺序

第一次静态检查在本轮报告与复验说明生成前运行，报出索引、计划和待办中的五处目标缺失。两份文档生成后重新检查，342 份文档、2862 处本地引用检查通过。[初次输出](static-before.txt) · [复查输出](static-final.txt)。该次错误发生在文档归档阶段，与浏览器首轮计数分别保留。

## 独立 MySQL 复测

使用 Windows MySQL 8.4 的二进制目录和全新输出路径。测试在本机临时目录创建实例，仅监听回环地址。确保临时目录可写且路径为 ASCII。依次运行，不需要传入现有数据目录。$mysqlBin 改为本机目录。

~~~powershell
$mysqlBin = 'target/mysql-8.4.11-winx64/bin'
& $python -B -X utf8 tools/verify_live_restore.py --windows-source --mysql-bin $mysqlBin --jar $jar --output "$job/live.md"
& $python -B -X utf8 tools/verify_local_reliability.py --mysql-bin $mysqlBin --jar $jar --output "$job/load.md" --samples "$job/samples.json"
& $python -B -X utf8 "$here/verify_samples.py" $job
& $python -B -X utf8 "$here/mixed/run.py" --mysql-bin $mysqlBin --jar $jar --samples "$job/mixed.json"
& $python -B -X utf8 "$here/mixed/verify.py" "$job/mixed.json"
~~~

比较每批错误、录取和候补人数、先后次序、读取时点、逐表一致性和恢复前后业务值。计时受本机负载影响。新实验的日志位点、写入量、耗时和摘要应按实测保留。归档检查中的固定值只用于识别本次结果。
