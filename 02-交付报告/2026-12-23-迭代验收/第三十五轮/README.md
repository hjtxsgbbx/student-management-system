# 第 35 轮 · 验收与复建

[上轮意见复验及开放问题](../第三十五轮.md) · [子集测试](subset/README.md) · [其他入口](continuity/README.md) · [覆盖与分母](coverage/README.md) · [T95 交接](T95交接单.md) · [课堂复核](教师核对表.md)

交付源码为 validation/source35 的 `a99bfe1b66d26e1d7d85a718eab5bf4d67945d2b`，应用 SHA-256 为 `d75f6747d23dbf2d7588247eb8e4adc51d9d33b495b1a3905f1fbe0f323b89d3`。仅 6 个静态资源变化，另更新 3 个浏览器测试文件。[差异](changes.json)与[构建](rebuild.json)可核对。

## 离线检查

解压验收包，保留各轮目录和 deploy。把源码、试用、独立 Git 包放在同一目录。用 Python 3.12 在本目录运行以下命令，路径按实际替换。

~~~powershell
python -B -X utf8 verify_round.py --distribution D:/Folio
~~~

核对[记录清单](records.sha256)、三个交付物、用例身份及前序归档。末行以 PASS R35 开头表示记录一致。输出中的 OPEN ISSUE 指真实未决项。省略 --distribution 时只检查保存的记录。命令不启动服务，不复现真人操作。

| 现场验证 | 实测及限制 |
|---|---|
| [独立构建](bundle-verified.json) · [合入演练](merge.json) | 导出 401 个源码文件，复建 571 个条目，应用字节一致。本地 130 个提交快进，276 份相同、125 份仅换行不同。未推送或签收 |
| [Java](java.json) · [工具](tools.json) · [接口](routes.md) | 42 组 445 项，11 组 327 项，104/104 方法与路径。覆盖率仅计 Java 测试 |
| [浏览器与 Node](browser/full/page-evidence.md) | 23 组，395 个浏览器用例及 3 个 Node 用例。专项 Edge 测试单列，不并入总数 |
| [MySQL](mysql/result.json) · [旧库升级](mysql/upgrade.json) | 四次争用、四个冲突、两次回滚。V13 的 8 条旧档升级 V14。另核对争用库 47 表 231 行 |
| [报名](load.md) | 9 批 1,080 次，270 录取、810 候补，零错误。24 并发三批 P95 各为 386.4、419.1、551.5 毫秒。共享开发机上有其他任务并行，不能外推为生产容量 |
| [持续写入恢复](recovery/live.md) | 同机双实例，337 次确认中快照 3 次、回放 334 次。47 表 975 行一致。未做异机断源 |
| [个人资料异常](profile_probe.json) | 12 次 Edge 操作。资料接口单次替换，点击打印只计调用次数。详情报错与空身份可打印为未解决项 |
| [交接页](handoff.json) | 320 与 1280 各核对三个文件和错误输入。合成演练，不代表实际成员提交或复核 |

首次交接页脚本还期待第 34 轮下载名，首次快进脚本还要求 docs/academic.md 有变动，分别在名称与变更清单断言失败。已将预期改为 T95-35 和仅 backend/README.md，原交付物未变，重新执行两项检查。第一次调用含恢复检查的预检时记录尚未生成，恢复完成后重新校验。子集测试的初采与长轮询分类见专项说明。

复现[资料异常](profile_probe.py)时，先启动隔离教学试用实例，再在 backend 目录运行以下命令。传入该实例实际地址、试用包内应用和新的输出路径。

~~~powershell
python -B -X utf8 "../02-交付报告/2026-12-23-迭代验收/第三十五轮/profile_probe.py" http://127.0.0.1:64719 D:/Folio/Folio/app.jar target/profile-check.json
~~~

## 在新环境复跑

另行解压源码和验收包，让 backend 与 02-交付报告 同级。下面命令从 backend 运行，需要 Java 17、缓存齐全的 Maven、Python 3.12、Windows MySQL 8.4.11 等。浏览器测试用 tools/requirements-test.txt 锁定的环境。学生端和 JaCoCo 分别按专项说明复跑。使用全新的输出位置，运行测试时移除无关的凭据环境变量。

~~~powershell
$dir = '../02-交付报告/2026-12-23-迭代验收/第三十五轮'
$jar = 'D:/Folio/Folio/app.jar'
$bin = 'target/mysql-8.4.11-winx64/bin'
python -B -X utf8 "$dir/java_check.py" D:/Folio/Folio-standalone.bundle D:/Folio/Folio-source.zip target/rebuilt-35
python -B -X utf8 tools/verify_routes.py --jar $jar --output target/routes-35.md
python -B -X utf8 "$dir/mysql/upgrade.py" $jar $bin target/upgrade-35.json
python -B -X utf8 "$dir/mysql/collect.py" --jar $jar --mysql-bin $bin --out target/mysql-35.json
python -B -X utf8 "$dir/mysql/verify.py" target/mysql-35.json
python -B -X utf8 tools/verify_local_reliability.py --jar $jar --mysql-bin $bin --output target/load-35.md --samples target/samples-35.json
python -B -X utf8 "$dir/recovery/collect.py" --jar $jar --mysql-bin $bin --out target/restore-35
python -B -X utf8 "$dir/recovery/verify.py" --directory target/restore-35 --jar-sha256 (Get-FileHash $jar).Hash.ToLowerInvariant()
$env:SMS_BROWSER_CHANNEL = 'chromium'
$env:PLAYWRIGHT_BROWSERS_PATH = 'D:/Folio/isolated-chromium'
python -B -X utf8 -m playwright install chromium
python -B -X utf8 "$dir/../第二十一轮/check_ui.py" --jar $jar --workers 3 --out target/ui-35
~~~

如有历史仓库，在单独目录使用下列命令复验快进。增量包依赖主线 `3d54e15` 及其历史。无历史时，可直接用独立源码包复建。

~~~powershell
python -B -X utf8 "$dir/rehearse35.py" D:/Folio/original-repository D:/Folio/Folio-history.bundle D:/Folio/Folio-source.zip target/handoff-35.json
~~~
