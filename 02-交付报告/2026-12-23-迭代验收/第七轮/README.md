# 第七轮复验入口

对应运行包 SHA-256 为 `a4cdc7e0525bb45af52b2cd5d073cc4a9bac46dd78920e9ff6bcd8aee20137c2`。报告正文见[第七轮](../第七轮.md)。以下只处理本机合成数据。应在独立目录解压源码、体验包与验收附件，保留原始证据目录只读。输出选择尚不存在的新目录。

## 先比对结果

在本目录运行以下命令。Python 使用 3.12。将示例路径换为本机实际文件。

```powershell
python -B -X utf8 verify_delivery.py --jar "体验目录/Folio/app.jar" --source "源码目录/Folio-source.zip"
python -B -X utf8 verify_round.py
python -B -X utf8 verify_samples.py
```

第一个脚本按文件清单核对运行包与源码，另传 `--rebuild` 可比对重建结果。第二个脚本从动作及请求明细重算五条路径，检查 MySQL 查询结果、浏览器与求解器记录。第三个脚本复算 9 批 1,080 次尝试、分位数和线程峰值。运行记录不是签名凭证，请另核对下载文件的 SHA256SUMS.txt。

## 再实际运行

将验收附件的 02-交付报告 与源码的 backend 放在同一目录。下列命令在 backend 中执行。使用 Java 17、Python 3.12、pytest、Playwright 和 Edge，Timefold 实验另见[求解器环境](Timefold/README.md)。`$jar` 使用完整的受测包路径。命令不会使用当前浏览器里打开的系统。

```powershell
$evidence = "../02-交付报告/2026-12-23-迭代验收/第七轮"
$jar = (Resolve-Path "../Folio/app.jar").Path
$expected = 'a4cdc7e0525bb45af52b2cd5d073cc4a9bac46dd78920e9ff6bcd8aee20137c2'
python -B -X utf8 "$evidence/check_ui.py" --jar $jar --workers 2 --out target/new-browser
python -B -X utf8 "$evidence/online_cost7.py" --jar $jar --sha256 $expected --out target/new-cost
python -B -X utf8 "$evidence/clock_retry.py" $jar target/new-clock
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
