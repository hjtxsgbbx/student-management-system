# 第 37 轮 · 验收与复建

[上轮意见复验及开放问题](../第三十七轮.md) · [课程归属](owners/README.md) · [键盘路径](focus/README.md) · [课历同时重试](calendar/README.md) · [覆盖与分母](coverage/README.md) · [T95 交接](T95交接单.md) · [课堂复核](教师核对表.md)

交付源码为 validation/source37 的 `ce55cfb1d062f7a5dcaf8d40f33c47a3c545971e`，应用 SHA-256 为 `ef6e829c04aeba24ea1dac604dcf84b5a923823a927947b441bb18f8caf6598f`。与前轮相比，6 个静态资源、1 份生产 Java 源码、1 份 Java 测试和 2 个浏览器测试脚本有变，299 个生产类文件中仅 StudentSelfService.class 发生变化。见[差异](changes.json)与[构建](rebuild.json)。

## 离线检查

解压验收包，保留各轮目录和 deploy。把源码、试用、独立 Git 包放在同一目录。用 Python 3.12 在本目录运行以下命令，路径按实际替换。

~~~powershell
python -B -X utf8 verify_round.py --distribution D:/Folio
~~~

核对[记录清单](records.sha256)、三个交付物、用例身份及前序归档。末行以 PASS R37 开头表示记录一致。输出中的 OPEN ISSUE 指真实未决项。省略 --distribution 时只检查保存的记录。命令不启动服务，不复现真人操作。

| 现场验证 | 实测及限制 |
|---|---|
| [独立构建](bundle-verified.json) · [合入演练](merge.json) | 导出 401 个源码文件，复建 571 个条目，应用字节一致。本地 139 个提交快进，276 份相同、125 份仅换行不同。未推送或签收 |
| [Java](java.json) · [工具](tools.json) · [接口](routes.md) | 42 组 445 项，11 组 327 项，104/104 方法与路径。覆盖率仅计 Java 测试 |
| [浏览器与 Node](browser/full/page-evidence.md) | 23 组，395 个浏览器用例及 3 个 Node 用例。专项 Edge 测试单列，不并入总数 |
| [MySQL](mysql/result.json) · [旧库升级](mysql/upgrade.json) | 四次争用、四个冲突、两次回滚。V13 的 8 条旧档升级 V14。另核对争用库 47 表 231 行 |
| [报名](load.md) | 9 批 1,080 次，270 录取、810 候补，零错误。24 并发三批 P95 各为 386.1、621.7、447.1 毫秒。共享开发机上有其他任务并行，不能外推为生产容量 |
| [持续写入恢复](recovery/live.md) | 同机双实例，371 次确认中快照 3 次、回放 368 次。47 表 1,043 行一致。未做异机断源 |
| [交接页](handoff.json) | 320 与 1280 各核对三个文件和错误输入。合成演练，实际成员提交、签收和独立复核仍待提供 |

## 重跑与开放问题

开发前给原接口增加断言，11 项中全量、筛选、无匹配 3 项因缺少归属字段失败。改后 11 项全部通过。正式版另用确实无课的第二个账号确认，查询参数不能覆盖登录身份。完整测试与覆盖率使用同一份最终源码。资料、日期和课程字段的旧反例仍在回归中。

初包的深色封面焦点框不够明显，改后前端样式和查询版本有变化，停止初包全套界面测试，另起正式包全套。对照见[焦点颜色](focus/颜色复查.md)。两包的课程归属和键盘专项均已执行。本文的改后结果只取正式包。首次尝试 MySQL 争用测试时采集器还校对第 36 轮应用摘要，初次试用包检查脚本也指向了旧目录。修正摘要和路径后两项均重新执行成功。原交付物未动。课历同时重试在 4 种布局中仍有 3 种会把焦点推到视口外，见[失败记录](calendar/README.md)。

## 在新环境复跑

另行解压源码和验收包，让 backend 与 02-交付报告 同级。下面命令从 backend 运行，需要 Java 17、缓存齐全的 Maven、Python 3.12、Windows MySQL 8.4.11 等。浏览器测试用 tools/requirements-test.txt 锁定的环境。学生端和 JaCoCo 分别按专项说明复跑。使用全新的输出位置，运行测试时移除无关的凭据环境变量。

~~~powershell
$dir = '../02-交付报告/2026-12-23-迭代验收/第三十七轮'
$jar = 'D:/Folio/Folio/app.jar'
$bin = 'target/mysql-8.4.11-winx64/bin'
python -B -X utf8 "$dir/java_check.py" D:/Folio/Folio-standalone.bundle D:/Folio/Folio-source.zip target/rebuilt-37
python -B -X utf8 tools/verify_routes.py --jar $jar --output target/routes-37.md
python -B -X utf8 "$dir/mysql/upgrade.py" $jar $bin target/upgrade-37.json
python -B -X utf8 "$dir/mysql/collect.py" --jar $jar --mysql-bin $bin --out target/mysql-37.json
python -B -X utf8 "$dir/mysql/verify.py" target/mysql-37.json
python -B -X utf8 tools/verify_local_reliability.py --jar $jar --mysql-bin $bin --output target/load-37.md --samples target/samples-37.json
python -B -X utf8 "$dir/recovery/collect.py" --jar $jar --mysql-bin $bin --out target/restore-37
python -B -X utf8 "$dir/recovery/verify.py" --directory target/restore-37 --jar-sha256 (Get-FileHash $jar).Hash.ToLowerInvariant()
$env:SMS_BROWSER_CHANNEL = 'chromium'
$env:PLAYWRIGHT_BROWSERS_PATH = 'D:/Folio/isolated-chromium'
python -B -X utf8 -m playwright install chromium
python -B -X utf8 "$dir/owners/collect_owners.py" after $jar target/owner-37
python -B -X utf8 "$dir/owners/verify_owners.py" target/owner-37 --jar $jar
python -B -X utf8 "$dir/focus/collect_focus.py" target/focus-37.json $jar
python -B -X utf8 "$dir/focus/verify_focus.py" target/focus-37.json
python -B -X utf8 "$dir/../第二十一轮/check_ui.py" --jar $jar --workers 3 --out target/ui-37
~~~

如有历史仓库，在单独目录使用下列命令复验快进。增量包依赖主线 `3d54e15` 及其历史。无历史时，可直接用独立源码包复建。

~~~powershell
python -B -X utf8 "$dir/rehearse37.py" D:/Folio/original-repository D:/Folio/Folio-history.bundle D:/Folio/Folio-source.zip target/handoff-37.json
~~~
