# 第十轮复验说明

[本轮报告](../第十轮.md) · [独立求解](Timefold/README.md) · [远期课表](future10.md)

交付文件先核对 SHA256SUMS.txt，再分别解压 Folio-evidence.zip、Folio-source.zip 和 Folio-trial.zip。可让 02-交付报告、backend、Folio 位于同一父目录。保留相邻的验收目录。推荐使用 Python 3.12、Java 17、Node.js 和已安装 Playwright 的 Edge。命令在 backend 内运行，目录名按实际位置调整。离线复算使用标准库，不要用 Python 的 -O 或 -OO。

## 核对记录

~~~powershell
$e = "../02-交付报告/2026-12-23-迭代验收/第十轮"
$jar = (Resolve-Path "../Folio/app.jar").Path
$src = (Resolve-Path "../Folio-source.zip").Path
python -B -X utf8 "$e/verify_samples.py"
python -B -X utf8 "$e/verify_round.py"
python -B -X utf8 "$e/future10.py" --compare --year 2038 --jar "$jar"
python -B -X utf8 "$e/verify_delivery.py" --jar "$jar" --source "$src"
~~~

第二项核验正式包标识、交接与审批状态、两次干净打包、手填时间、原始请求、预热剔除、中位数、峰值和独立模型记录，自动调用 verify_bias.py。第三项还需要源码中的原始教学样例，第四项核对运行包内 563 个文件、归档源码与静态资源。要比对完整归档，请另外核对实际 JAR 的 SHA-256 是否与 [rebuild.json](rebuild.json) 相同。

## 从头运行

命令使用本机新进程和教学内存库。输出写入新目录，已存证据只读。原教学学期截至 2027 年 1 月 31 日。real9.py 和 manual10.py 的首周从 1 月 4 日起，keys9.py、tied.py 和 clock10.py 的样例从 1 月 12 日起。按原日期运行应在 1 月 4 日前。此后可继续核验存档，用 [future10.py](future10.py) 平移 real9、keys9、tied 并复跑。该工具不改系统时钟，不自动调整其余验收脚本。新增长学期测试使用服务日期另设学期。

~~~powershell
$dir = "target/review-$([guid]::NewGuid())"
New-Item -ItemType Directory -Path "$dir"
python -B -X utf8 "$e/manual10.py" --jar "$jar" --out "$dir/manual"
python -B -X utf8 "$e/clock10.py" "$jar" "$dir/clock"
python -B -X utf8 "$e/longterm10.py" --edition 10 --jar "$jar" --out "$dir/long"
python -B -X utf8 "$e/real9.py" --jar "$jar" --out "$dir/real"
python -B -X utf8 "$e/keys9.py" --jar "$jar" --out "$dir/keys"
python -B -X utf8 "$e/tied.py" "$jar" "$dir/tied"
python -B -X utf8 "$e/check_ui.py" --workers 2 --jar "$jar" --out "$dir/browser"
~~~

长学期对照使用第九轮体验包内的 JAR，选 --edition 9 并另设输出目录。两个版本的正式结果在 [long-before.json](long-before.json) 与 [long-after.json](long-after.json)。现场脚本允许在途数低于上限，verify_round.py 对这次存档逐项核对实测峰值。外部模型复跑见 [Timefold 说明](Timefold/README.md)。

## 交付重建

需已有 Java 17、Maven 与本项目离线依赖。增量历史包依赖原仓库主线 3d54e15 及祖先。脚本在临时克隆内验证快进。独立源码可使用 Folio-standalone.bundle 的 release 分支，不需要原仓库。

~~~powershell
python -B -X utf8 "$e/same_source10.py" "$src" "$jar" "$dir/rebuild"
python -B -X utf8 "$e/rehearse10.py" "原项目路径" ../Folio-history.bundle "$src" "$dir/merge.json"
~~~

演示时运行解压目录 Folio 中的 Demo.cmd，以 teacher01 登录，密码 123456。进入「全部服务 → 教务申请 → 九月实验课」，点「核对后重提」再点「手动调整时段」。可给第二、三周分别输入 14:00 与 15:00。不要向正式首测人员提前展示演练或答案。现场试用按 backend/tools/weekly_trial.md 另开干净环境。
