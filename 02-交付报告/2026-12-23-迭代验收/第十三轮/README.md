# 第十三轮复验说明

[本轮报告](../第十三轮.md) · [四周对照](comparison/README.md) · [52 周测量](long/README.md) · [FET 对照](fet/README.md) · [原文与映射](stories/README.md) · [独立样本](property/README.md)

本轮新增[教师目录](views/README.md)、[身份与首页](entry/README.md)、[双标签冲突](concurrent/README.md)、[并发看板](diagnostics/README.md)以及[首次执行与复验](first-run/README.md)。

交付文件先核对 SHA256SUMS.txt，再分别解压 Folio-evidence.zip、Folio-source.zip 和 Folio-trial.zip。可让 02-交付报告、backend、Folio 位于同一父目录。保留相邻的验收目录。推荐使用 Python 3.12、Java 17、Node.js 和已安装 Playwright 的 Edge。命令在 backend 内运行，目录名按实际位置调整。离线复算使用标准库，不要用 Python 的 -O 或 -OO。

## 核对记录

~~~powershell
$e = "../02-交付报告/2026-12-23-迭代验收/第十三轮"
$jar = (Resolve-Path "../Folio/app.jar").Path
$src = (Resolve-Path "../Folio-source.zip").Path
python -B -X utf8 "$e/verify_samples.py"
python -B -X utf8 "$e/verify_round.py"
python -B -X utf8 "$e/verify_delivery.py" --jar "$jar" --source "$src"
~~~

verify_round.py 核对第六至十三轮的相邻记录，含 23 组浏览器结果、时钟题、两组四周课、两次独立目录重建、提交状态与课表读回。它会重算第十、十三轮的 52 周统计、168 道混合起点题和操作记录。交付包完整性另由 verify_delivery.py 对照 564 个条目、源码及静态资源。核对整包字节时还应比较 [重建记录](rebuild.json) 中的 jarSha256 与 Get-FileHash 的结果。脚本校验文件和已留存的记录，不能证明实际生产运行。

## 用新目录复跑

以下命令在 backend 中执行。先装好项目验收依赖及可用的 Edge。重新采样需要 Node.js。数据库使用本机临时实例，勿指向教务生产库。PowerShell 需在每项结束检查退出码。

~~~powershell
$dir = "target/review-$([guid]::NewGuid())"
New-Item -ItemType Directory -Path $dir
python -B -X utf8 "$e/server11.py" "$jar" "$dir/server"
python -B -X utf8 "$e/student/run.py" "$jar" "$dir/student"
python -B -X utf8 "$e/multi10.py" --jar "$jar" --out "$dir/multi"
python -B -X utf8 "$e/initial10.py" "$jar" "$dir/multi"
python -B -X utf8 "$e/check_ui.py" --workers 2 --jar "$jar" --out "$dir/browser"
~~~

[服务日期](server/server.json)按启动日建新学期。[第十轮独立模型](../第十轮/Timefold/README.md)的输入、输出及独立程序保留原位。本轮直接在新包重跑 392 题和其中可比的 38 题，复用已核验的独立结果，本轮另行实跑 FET。日期平移的完整四周任务见[对照命令](comparison/README.md)。

以下对比还需要第十轮应用包。前一包、后一包的 SHA-256 依次以 48346023 和 5f845745 开头。需从可信的对应归档读取，不在输出报告中执行未核实的代码。没有旧包仍可运行上面的离线核对。

~~~powershell
$old = (Resolve-Path "../第十轮/Folio/app.jar").Path
python -B -X utf8 "$e/today.py" "$old" "$jar" "$dir/today.json"
python -B -X utf8 "$e/slider.py" "$old" "$jar" "$dir/slider.json"
python -B -X utf8 "$e/property/property11.py" --old "$old" --new "$jar" --out "$dir/property"
~~~

[键盘](keys9.py)、[人工改时的脚本演练](manual10.py)、[时钟模拟](clock10.py)、[四道冲突](real9.py)和[同分题](tied.py)保留原样例日期，最早从 2027 年 1 月 4 日起，原教学学期截至 1 月 31 日。原样运行应在 1 月 4 日前。过后可复验存档或用 2038 年对照，不能改真实学校时钟。[跨日校时](clock/README.md)的脚本需要按其约定放置两个包。

## 重建与合入演练

使用 JDK 17、Git、已缓存本项目离线依赖的 Maven。后一项要用包含 3d54e15 历史的原仓库，操作在临时克隆中。Folio-standalone.bundle 的 release 分支不需要原仓库，包含运行所需的 397 个文件。

~~~powershell
python -B -X utf8 "$e/same_source13.py" "$src" "$jar" "$dir/rebuild"
python -B -X utf8 "$e/rehearse13.py" "原项目路径" ../Folio-history.bundle "$src" "$dir/merge.json"
~~~

演示时运行解压目录 Folio 中的 Demo.cmd，以 teacher01 登录，密码 123456。进入「全部服务 → 教务申请 → 九月实验课」，点「核对后重提」再点「手动调整时段」。可给第二、三周分别输入 14:00 与 15:00。不要向正式首测人员提前展示演练或答案。现场试用按 backend/tools/weekly_trial.md 另开干净环境。
