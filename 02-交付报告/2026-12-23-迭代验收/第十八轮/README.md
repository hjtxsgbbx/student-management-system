# 第十八轮复验说明

[交付结论](../第十八轮.md) · [班名](classes/current/results.json) · [同名并发](race/samples.json) · [短屏](conflict/many/results.json) · [键盘](conflict/keys/results.json) · [原题](课堂复核.md)

正式包 23 个模块首次通过 396/396，按测试依赖分为 393 个浏览器用例和 3 个 Node 用例。 [首次执行顺序](confirmed/first-run.txt) · [分类依据](runtimes.json) · [模块明细](confirmed/browser/) · [汇总](confirmed/summary.json)

## 离线检查

从验收压缩包完整解压，保留第六到第十八轮的相对位置。先在本目录使用 Python 3.12 标准库执行以下命令。将 D:/Folio 换成实际交付目录。最后一项会读取试用包解压出的应用和原始源码压缩包。

~~~powershell
python -B -X utf8 verify_round.py
python -B -X utf8 verify_samples.py
python -B -X utf8 verify_delivery.py --jar D:/Folio/Folio/app.jar --source D:/Folio/Folio-source.zip --trial D:/Folio/Folio-trial.zip
~~~

verify_round.py 核对本轮和前一轮的记录及脚本结果。verify_samples.py 复算本轮 1080 次报名，mixed/verify.py 另算 240 次混合读写。verify_round.py 同时执行这两项，检查恢复报告字段与版本，不会再次启动数据库或逐行读取已释放的数据库。verify_rejections.py 在内存里构造 25 个错误样本，检查提前候补、标记类型错误、错误汇总和高度缺失是否被拒绝。原需求的完整复核还需要历史仓库。校验原始材料时不用 Python 的 -O 模式。

## 在 Windows 上重新运行

解压源码和验收材料，使 backend 与 02-交付报告 同级。使用 JDK 17、Maven、Node.js、Git 和 Python 3.12。从 backend 开始，选一个全新目录。以下安装命令需联网。浏览器位于单独目录，不清理用户现有目录。

~~~powershell
$here = '../02-交付报告/2026-12-23-迭代验收/第十八轮'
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

classify.py 只收集，不执行测试。它按每个 pytest 项的夹具依赖区分 393 个浏览器场景和三个 Node 检查。java_check.py 需要已缓存的 Maven 依赖，执行离线 package，输出到新目录的 java.json，并核对 42 份 XML 的 437 项结果。无参核验时使用归档的 [java.json](java.json)。保留每份 XML 摘要与逐项状态，不分发日志、机内路径和运行参数。确认没有重复、失败、错误、跳过或测试框架报告的重试通过。

在含原项目 main 历史的本机仓库中，可用 `python -B -X utf8 "$here/rehearse18.py" .. "$root/Folio-history.bundle" $source "$job/merge.json"` 复演快进。只操作临时克隆。验证分支 validation/source18 的工作树与压缩包逐项比较，允许记录换行符差异，其他内容差异均需排查。再核对仅变更两个 README 的 validation/docs18。原仓库和远端不作变更。




试用包检验同时核对[试用包摘要](trial.json)、应用及与源码共有的 13 个文件。打包初稿曾沿用旧版计时工具与说明，已同步。使用解压出的工具复算本轮四次演练，逐字段与归档一致。

## 本轮业务复验

以下命令从 backend 运行，沿用前面的变量。另需本机 Edge。每次选择新目录。$previous 指向第十七轮应用包，SHA-256 为 00be90dd5637fc44736aed17a8a5f39936637ca1718e625ab8a4e6062e4829b5，没有旧包可直接核查保留的截图和记录。

~~~powershell
& $python -B -X utf8 tools/verify_routes.py --jar $jar --output "$job/routes.md"
& $python -B -X utf8 "$here/classes/run.py" $previous "$job/before" --before
& $python -B -X utf8 "$here/classes/run.py" $jar "$job/classes"
& $python -B -X utf8 "$here/original/run.py" $jar "$job/original"
& $python -B -X utf8 "$here/conflict/run.py" $jar "$job/current" 850
& $python -B -X utf8 "$here/conflict/run.py" $jar "$job/short" 568
& $python -B -X utf8 "$here/conflict/run.py" $jar "$job/many" 568 --many
& $python -B -X utf8 "$here/conflict/keyboard.py" $jar "$job/keyboard"
& $python -B -X utf8 "$here/deferred/run.py" $jar "$job/deferred"
& $python -B -X utf8 tools/weekly_trial.py --drill --jar $jar --out "$job/drill"
& $python -B -X utf8 tools/weekly_trial.py --review --out "$job/drill"
& $python -B -X utf8 tools/weekly_trial.py --review --out "$here/drill"
~~~

自动演练与真人使用不同的目录，现场流程见源码包 backend/tools/weekly_trial.md。归档 drill 中的 sessionId 表示课次标识。归档核验可重读合成课表和题目。新一轮的课次编号及试验标识由应用生成，不与旧值逐字比较。两个教师账号仅操作教学数据。浏览器操作与接口操作分开描述。缓考的申请和审批经学生、教师和教务接口，两个录分窗口在浏览器中运行。

## 建档时遇到的问题

- 旧包用新断言测班名，25 例中有 3 例失败。首采预期全角空格收到 400，实际收到 201，中断后在新库补做全角空格读回和还原。新版本按原需求改为 409，缺字段和 null 仍为 400。
- [短屏旧版](candidate/shortOld18.txt)折叠时按钮可见比例约 56%。[初版联跑](candidate/shortNew18.txt)短屏通过，另外两项因浏览器同步夹具冲突未运行。按模块分进程后录分 13、目录 9 项通过。加入四行差异时[标题又滚出视口](candidate/four-first/expanded-viewport-320.png)。第二版仅改变包内 teaching-polish.css，正式包重新测试。
- 键盘查末行的初采等待 End 滚动超时。第二次保留了[未滚动的画面](candidate/keyboard-before.png)，8 次方向键后也未到末行。第三次在另一窗口写完后关闭它并让录分窗口回到前台，记录焦点与滚动位置。不把前两次算通过。
- [首次并发](candidate/race-first.json)应用包与静态资源不一致，检查时中止，发送 0 次请求。更换为当前包后才采集。当前包和复验输入均须对应本次摘要，脚本还会拒绝未重叠的请求对。[首次临时克隆](candidate/merge-before.txt)发现两份 README 中计数未同步，补齐后重跑通过。
- 报名复算曾附加“运行线程数不大于连接数”的假设。24 并发的原始记录出现 12 和 11。按 [MySQL 8.4 状态变量说明](https://dev.mysql.com/doc/refman/8.4/en/server-status-variables.html#statvar_Threads_running)，两项分别统计未休眠线程和已打开连接。原样保留两列，独立校验整数与峰值。未确定两者差异的具体成因。

## 独立 MySQL 复测

使用 Windows MySQL 8.4 的二进制目录和全新输出路径。测试在本机临时目录创建实例，仅监听回环地址。确保临时目录可写且路径为 ASCII。依次运行，不需要传入现有数据目录。$mysqlBin 改为本机目录。

~~~powershell
$mysqlBin = 'target/mysql-8.4.11-winx64/bin'
& $python -B -X utf8 "$here/race/run.py" --mysql-bin $mysqlBin --jar $jar --samples "$job/race.json"
& $python -B -X utf8 "$here/race/run.py" --verify --samples "$job/race.json"
& $python -B -X utf8 tools/verify_live_restore.py --windows-source --mysql-bin $mysqlBin --jar $jar --output "$job/live.md"
& $python -B -X utf8 tools/verify_local_reliability.py --mysql-bin $mysqlBin --jar $jar --output "$job/load.md" --samples "$job/samples.json"
& $python -B -X utf8 "$here/verify_samples.py" $job
& $python -B -X utf8 "$here/mixed/run.py" --mysql-bin $mysqlBin --jar $jar --samples "$job/mixed.json"
& $python -B -X utf8 "$here/mixed/verify.py" "$job/mixed.json"
~~~

比较每批错误、录取和候补人数、先后次序、读取时点、逐表一致性和恢复前后业务值。计时受本机负载影响。新实验的日志位点、写入量、耗时和摘要应按实测保留。归档检查中的固定值只用于识别本次结果。
