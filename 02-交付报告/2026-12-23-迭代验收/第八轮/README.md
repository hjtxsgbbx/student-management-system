# 第八轮复验入口

对应运行包 SHA-256 为 `d48bc81aec24b6c11e6f25a4b0f3df7ad824b3cd5b76ba84bdf64cb6e53fd22d`。报告正文见[第八轮](../第八轮.md)。以下只处理本机合成数据。应在独立目录解压源码、体验包与验收附件，保留原始证据目录只读。输出选择尚不存在的新目录。

## 先比对结果

在本目录运行以下命令。Python 使用 3.12。将示例路径换为本机实际文件。

```powershell
python -B -X utf8 verify_delivery.py --jar "体验目录/Folio/app.jar" --source "源码目录/Folio-source.zip"
python -B -X utf8 verify_round.py
python -B -X utf8 verify_samples.py
```

第一个脚本按文件清单核对运行包与源码，另传 `--rebuild` 可比对重建结果。第二个脚本从动作及请求明细重算五条路径，检查 MySQL 关联、键盘记录，并从 392 份原始输入重新枚举 674,729 种组合。第三个脚本复算 9 批 1,080 次尝试、分位数和线程峰值。运行记录不是签名凭证，请另核对下载文件的 SHA256SUMS.txt。

## 再实际运行

将验收附件的 02-交付报告 与源码的 backend 放在同一目录。下列命令在 backend 中执行。使用 Java 17、Python 3.12、pytest、Playwright 和 Edge，枚举复测另需 Node.js，旧版结果已随附件保存。`$jar` 使用完整的受测包路径。命令不会使用当前浏览器里打开的系统。

```powershell
$evidence = "../02-交付报告/2026-12-23-迭代验收/第八轮"
$jar = (Resolve-Path "../Folio/app.jar").Path
$expected = 'd48bc81aec24b6c11e6f25a4b0f3df7ad824b3cd5b76ba84bdf64cb6e53fd22d'
python -B -X utf8 "$evidence/check_ui.py" --jar $jar --workers 2 --out target/new-browser
python -B -X utf8 "$evidence/online_cost8.py" --jar $jar --sha256 $expected --out target/new-cost
python -B -X utf8 "$evidence/clock_retry.py" $jar target/new-clock
python -B -X utf8 "$evidence/tied.py" $jar target/new-actual
python -B -X utf8 "$evidence/keys8.py" --jar $jar --sha256 $expected --out target/new-retry
python -B -X utf8 "$evidence/multi8.py" --jar $jar --js src/main/resources/static/academic.js --out target/new-matrix
```

窄屏脚本的观测结果与脚本同目录保存。脚本复用第六轮的两个测量模块。先将脚本单独复制到新的目录。

```powershell
New-Item -ItemType Directory -Path "target/new-keys"
Copy-Item -LiteralPath "$evidence/keyboard/keyboard.py" -Destination "target/new-keys/keyboard.py"
python -B -X utf8 target/new-keys/keyboard.py $jar "$evidence/../第六轮" $expected
```

若本机有解压版 Windows MySQL 8.4，下面的程序在全新的临时实例上复验驳回与重提。不要提供现有数据库目录、服务器地址或账号。

```powershell
python -B -X utf8 "$evidence/mysql_retry.py" $jar "MySQL 8.4 的 bin 目录" target/new-mysql
```

每个场景对应的登录都是教学账号。真人试用须独立记录，参考 backend/tools/weekly_trial.md。不要向首次试用的人员提前展示脚本答案或演示数据。

## 原单、换时与集成

- 新单保存直接原单编号。用教学包的 Demo.cmd 启动，在独立浏览器里先后用教师与教务身份核对。12 月样例有两个冲突周，11 月样例只有第三周失去空档。
- 要独立重跑旧版，使用同一个 multi8.py，将 --js 与 --jar 改为第七轮对应的文件，并给 --out 指定新目录。以第八轮目标回测第七轮有 41 题换时更多、215 题仅同分顺序不同，脚本会报告差异并以状态码 1 退出。核查现有附件只需 verify_round.py。浏览器复测使用实际服务，枚举复测使用模拟教室日历。
- 历史包中包含本轮源码与验收提交。若有主线仍指向 3d54e15 的原始本地仓库，可在任意目录执行以下命令。脚本生成全新的临时副本，执行快进、逐文件比较与文档检查。原仓库不做切换或提交，脚本不向外部服务发送资料。

```powershell
python -B -X utf8 "验收目录/rehearse.py" "原仓库" "交付目录/Folio-history.bundle" "交付目录/Folio-source.zip" "新的结果文件.json"
```

## 固定时间戳的附加试验

另取两份相同源码，在不同目录固定构建时间戳。参考 [Maven 的可复现构建说明](https://maven.apache.org/guides/mini/guide-reproducible-builds.html)。使用当前主机已缓存的 Maven 依赖，仅运行打包，独立于上述 Java 回归。

```powershell
python -B -X utf8 "$evidence/same_source.py" "Folio-source.zip 的实际路径" $jar target/new-rebuild-check
```

本次附加试验返回 1，比较项见 [fixed-time.json](fixed-time.json)。两次固定时间的产物逐字节相同，但与正常构建的受测包相比，BOOT-INF/classpath.idx 对同一组 54 个依赖改变了排列顺序，未达到与受测包内部文件完全一致的条件。因此体验包仍分发原受测 JAR。此试验不参与自动化通过数，不据此推断更换机器或工具版本后也可重现。
