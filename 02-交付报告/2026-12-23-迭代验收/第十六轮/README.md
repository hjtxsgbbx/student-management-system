# 第十六轮复验说明

[结论](../第十六轮.md) · [v6 和 v7 冲突原例](original/results.json) · [不同宽度](conflict/standard/results.json) · [身份读取失败](identity/README.md) · [模拟与真实看板](firstopen/README.md)

同一构建由独立源码包复建。全量测试 392/392，其中 389 个场景依赖浏览器，另有三项 Node 测试。[首次执行顺序](confirmed/first-run.txt) · [分类依据](runtimes.json) · [首次逐模块状态](confirmed/browser/) · [用例汇总](confirmed/summary.json)。目录和录分模块还在[候选包](candidate/)中单独通过 20 项，未重复计算。录分模块共享隔离数据库，两种宽度的用例完成后会还原分数，版本仍递增。原例与截图实验有独立数据。

## 离线检查

从验收压缩包完整解压，保留第六到第十六轮的相对位置。先在本目录使用 Python 3.12 标准库执行以下命令。将 D:/Folio 换成实际交付目录。最后一项会读取试用包解压出的应用和原始源码压缩包。

~~~powershell
python -B -X utf8 verify_round.py
python -B -X utf8 verify_samples.py
python -B -X utf8 verify_delivery.py --jar D:/Folio/Folio/app.jar --source D:/Folio/Folio-source.zip
~~~

verify_round.py 核对本轮和前一轮的记录及脚本结果。verify_samples.py 复算第十三轮的 1080 个 MySQL 样本。本轮没有重跑该负载。附件原文的完整复核还需要历史仓库。上轮九项差异仅离线核对摘录。校验原始材料时不用 Python 的 -O 模式。

## 在 Windows 上重新运行

解压源码和验收材料，使 backend 与 02-交付报告 同级。使用 JDK 17、Maven、Node.js、Git 和 Python 3.12。从 backend 开始，选一个全新目录。以下安装命令需联网。浏览器位于单独目录，不清理用户现有目录。

~~~powershell
$here = '../02-交付报告/2026-12-23-迭代验收/第十六轮'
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

classify.py 只收集，不执行测试。它按每个 pytest 项的夹具依赖区分 389 个浏览器场景和三个 Node 检查。java_check.py 需要已缓存的 Maven 依赖，执行离线 package，输出到新目录的 java.json，并核对 42 份 XML 的 435 项结果。无参核验时使用归档的 [java.json](java.json)。保留每份 XML 摘要与逐项状态，不分发日志、机内路径和运行参数。确认没有重复、失败、错误、跳过或测试框架报告的重试通过。

在含原项目 main 历史的本机仓库中，可用 `python -B -X utf8 "$here/rehearse16.py" .. "$root/Folio-history.bundle" $source "$job/merge.json"` 复演快进。只操作临时克隆。验证分支 validation/source16 的工作树与压缩包逐项比较，允许记录换行符差异，其他内容差异均需排查。原仓库和远端不作变更。


## 复验本轮调整

以下沿用上面的目录和解释器，仍从 backend 运行。截图脚本还需要本机已安装 Edge。原例只在教学夹具上操作，所有输出目录均须未使用过。对照交付包中的第十六轮目录，从外部输出目录读取新结果，避免覆盖归档。身份和首开脚本中的应用、解释器和浏览器示例路径需要换成本机实际路径。

~~~powershell
& $python -B -X utf8 tools/verify_routes.py --jar $jar --output "$job/routes.md"
& $python -B -X utf8 "$here/original/run.py" $jar "$job/original"
& $python -B -X utf8 "$here/conflict/run.py" $jar "$job/standard" 850
& $python -B -X utf8 "$here/conflict/run.py" $jar "$job/tall" 1120
~~~

[原例](original/run.py)先核 S05，再将第二组成绩由 v3 推进到 v6，两个窗口冲突后核对 v7 和 v8。第一次采集在打开第二个窗口前遇到浏览器上下文错误。第二次在刷新后重复读取旧响应正文时中断。改用显式上下文，在刷新前保存响应字段后才得到完整记录。以上两次采集中断均未计通过。

[预览复验](conflict/run.py)使用另一个版本序列，v3 遇到 v4，保留第一行至 v5。Enter 展开、空格收起，不写入成绩。截图按 850 和 1120 像素高度分组。第一批未写入高度字段，原脚本视口高度固定为 850。[原题展开图](original/conflict-v7.png)显示的是展开后的“收起最新值”，展开前按钮文字见 results.json。区域可滚动，图片仅代表当时可见部分。真实缓考用例在 results_ui_test 的 test_approved_deferral_is_skipped_in_regular_grade_entry 中，另用教学库走两级审批。原例截图不包含缓考行。

**运行准备阶段的失败。** 在改动前的包中，“该班级已被删除”后多出刷新提示。两个测试文件放入同一个 pytest 进程时，浏览器同步夹具不能重复初始化，录分两例未运行。分模块复测旧包，桌面缺少“查看最新值”按钮，首例失败后临时分值未恢复，下一宽度用例未产生变化。当前用例按初值选择不同的临时值，保存前后均断言版本冲突。以本轮逐模块记录为准。
