# 第九轮 · 可复验的交付

本轮源代码提交为 `14a252318055dd17ef11ce940ea1f6e163744962`，正式受测 JAR 的 SHA-256 为 `1d00dab1236edb653659e898fc9b473161f07ad8a30aee2b3932cffa506aed12`。应先校验交付目录中的 SHA256SUMS.txt，再分别解压验收资料、体验包及源码。保留相邻各轮目录。命令使用 Python 3.12、Java 17、Node.js、Playwright 与 Edge。运行实际试验时，输出使用新的空路径，原始证据只读。

## 离线复算

在本目录执行。浏览器与 MySQL 记录可先复算，重跑另见下节。请勿使用 Python 的 -O 或 -OO 选项。演示与脚本使用合成数据，不能证明真人效率。

```powershell
python -B -X utf8 verify_samples.py
python -B -X utf8 verify_round.py
python -B -X utf8 Timefold/run.py multi/cases.json Timefold/result --verify
python -B -X utf8 verify_delivery.py --jar "体验目录/Folio/app.jar" --source "交付目录/Folio-source.zip"
```

- 第一项复算九批报名。第二项复核两轮的控件尺寸和遮挡、四个服务样例、五条操作路径、MySQL 新旧单关联、构造题与重建记录。第七、八轮保留了旧构建与反例。
- 第三项检查独立求解器的输入、输出、日志及每个目标。另见 [Timefold 真实复跑](Timefold/README.md)。使用本轮的 multi/cases.json，求解器只接收题目字段。
- 第四项逐个核查 563 个运行包文件和 397 个交付源码文件，其中 79 个静态资源逐字节对应。另传 --rebuild 选项可比较重建包。若要确认整个 JAR 一致，还需直接比对两个文件的 SHA-256。

## 实际重跑

复跑日期以服务所在机器的本地时间为准。四道实测题的首课从 2027 年 1 月 4 日开始，键盘与多周重提样例从 1 月 12 日开始。请在 1 月 4 日前按原脚本复跑。此后可随时离线复算原记录。若需要重做实验，请在隔离环境中使用原测试日期，或同步平移学期、样例与断言，保留星期对应关系。

将解压后的 02-交付报告、backend、Folio 与两个压缩包放在同一父目录，命令在 backend 内执行。路径按实际放置位置调整。完整的浏览器回归需要数分钟。演示与验收脚本启动独立本地进程，不占用当前站点或已有数据库。

```powershell
$e = "../02-交付报告/2026-12-23-迭代验收/第九轮"
$jar = (Resolve-Path "../Folio/app.jar").Path
$sha = '1d00dab1236edb653659e898fc9b473161f07ad8a30aee2b3932cffa506aed12'
python -B -X utf8 "$e/check_ui.py" --jar $jar --workers 2 --out target/new-browser
python -B -X utf8 "$e/real9.py" --jar $jar --out target/new-actual
python -B -X utf8 "$e/keys9.py" --jar $jar --sha256 $sha --out target/new-keys
python -B -X utf8 "$e/clock9.py" $jar target/new-clock
python -B -X utf8 "$e/tied.py" $jar target/new-tied
python -B -X utf8 "$e/multi8.py" --jar $jar --js src/main/resources/static/academic.js --out target/new-matrix
python -B -X utf8 "$e/online_cost8.py" --jar $jar --sha256 $sha --out target/new-cost
```

为复现修复前的结果，将 real9.py 与 keys9.py 的运行包改为第八轮对应的 JAR，键盘脚本的摘要也应切换到旧版。旧包会因为未写日期或链接高度不足返回 1，保留 new-actual 和 new-keys 的结果再换新目录复跑。通知到达的具体时点取决于页面和事件流，原始两轮样本都保留了逐帧记录。时钟脚本使用模拟时间，另四道实际页面题的日历来自临时 H2 服务。

本机有独立安装的 Windows MySQL 8.4 时，可执行下列命令。只传程序 bin 目录，脚本自行在临时路径创建数据、监听本地端口，勿指向现有数据库。

```powershell
python -B -X utf8 "$e/mysql_retry.py" $jar "MySQL 8.4 的 bin 目录" target/new-native
```

## 交付一致性

1. 独立包无需原项目即可克隆。对正式测试使用相同的 Java 版本和 Maven 依赖。没有缓存时先联网准备依赖。已有 Maven 与完整缓存时，使用以下命令在全新目录再构建两次，检查是否与正式包逐字节相同。两次只验证打包，完整单测另见 [JUnit](JUnit.json)。
2. 增量历史包只适用于原项目。rehearse9.py 使用临时克隆演练快进，原始本地仓库的 main 应指向 3d54e15。另一个目录用 release 引用克隆 Folio-standalone.bundle，可直接核对交付源文件。临时演练不会执行远端写入。
3. 运行环境、源码和文本行尾都可能影响构建。这里比较的是相同工具版本、同一主机、两份同字节的交付源码。不要把摘要一致写成代码签名、远端合入或跨平台保证。

```powershell
python -B -X utf8 "$e/same_source9.py" ../Folio-source.zip $jar target/clean-rebuild
python -B -X utf8 "$e/rehearse9.py" "原项目路径" ../Folio-history.bundle ../Folio-source.zip target/new-merge.json
```

演示时，完整解压 Folio-trial.zip 后双击 Demo.cmd，教师进入教务申请查看九月、十一月、十二月三个样例。真人首次试用应当另开干净环境，遵循 backend/tools/weekly_trial.md，不提前演示答案。
