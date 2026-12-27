# 第 36 轮 · 验收与复建

[上轮意见复验及开放问题](../第三十六轮.md) · [身份与打印](profile/README.md) · [公布时间](dates/README.md) · [键盘路径](keyboard/README.md) · [覆盖与分母](coverage/README.md) · [T95 交接](T95交接单.md) · [课堂复核](教师核对表.md)

交付源码为 validation/corrected36 的 `b635b52bd555ee4f35a63a709eb2d259ba7cc582`，应用 SHA-256 为 `cf6d1670a79a6052dc65922ce4bfab0df75dd260bb107e837c69c559a82d7407`。与前轮相比，6 个静态资源和 2 个测试脚本有变，Java 的 299 个生产类文件相同。见[差异](changes.json)与[构建](rebuild.json)。

## 离线检查

解压验收包，保留各轮目录和 deploy。把源码、试用、独立 Git 包放在同一目录。用 Python 3.12 在本目录运行以下命令，路径按实际替换。

~~~powershell
python -B -X utf8 verify_round.py --distribution D:/Folio
~~~

核对[记录清单](records.sha256)、三个交付物、用例身份及前序归档。末行以 PASS R36 开头表示记录一致。输出中的 OPEN ISSUE 指真实未决项。省略 --distribution 时只检查保存的记录。命令不启动服务，不复现真人操作。

| 现场验证 | 实测及限制 |
|---|---|
| [独立构建](bundle-verified.json) · [合入演练](merge.json) | 导出 401 个源码文件，复建 571 个条目，应用字节一致。本地 135 个提交快进，276 份相同、125 份仅换行不同。未推送或签收 |
| [Java](java.json) · [工具](tools.json) · [接口](routes.md) | 42 组 445 项，11 组 327 项，104/104 方法与路径。覆盖率仅计 Java 测试 |
| [浏览器与 Node](browser/full/page-evidence.md) | 23 组，395 个浏览器用例及 3 个 Node 用例。专项 Edge 测试单列，不并入总数 |
| [MySQL](mysql/result.json) · [旧库升级](mysql/upgrade.json) | 四次争用、四个冲突、两次回滚。V13 的 8 条旧档升级 V14。另核对争用库 47 表 231 行 |
| [报名](load.md) | 9 批 1,080 次，270 录取、810 候补，零错误。24 并发三批 P95 各为 274.9、208.1、325.9 毫秒。共享开发机上有其他任务并行，不能外推为生产容量 |
| [持续写入恢复](recovery/live.md) | 同机双实例，273 次确认中快照 3 次、回放 270 次。47 表 847 行一致。未做异机断源 |
| [同角色账号不一致](identity_probe.json) | 320 和 1280 各测教师、学生两种角色，4 次均拒绝身份不匹配的模拟响应，清除会话后正确账号均可登录 |
| [交接页](handoff.json) | 320 与 1280 各核对三个文件和错误输入。合成演练，实际成员提交、签收和独立复核仍待提供 |

## 首轮失败与复测

[第一次浏览器测试](browser/first/enterprise_ui_test.json)的 31 项中有 2 项失败。延迟登录测试用的旧响应缺少账号标识，未满足当前会话约定。修正[原测试数据](browser/first/enterprise_ui_test.py)后重跑整组并保留两次结果。新源码包只调整这一份测试脚本，应用摘要未变。另用上述 4 组反例区分同角色不同账号。新包复建和快进演练以最终交付为准。

[个人资料与打印对照](profile/README.md)中，28 组身份异常及 6 组结果集不完整均阻止了显示和打印，重试后 34 组均恢复。[日期对照](dates/README.md)中，26 组异常均被拒绝，34 组合法或历史数据可用。输入异常来自受控响应替换。打印只计浏览器调用。18 次键盘重试均恢复内容，但焦点全部落回文档主体。五万单性能、真人排课和独立机器恢复仍按[开放项](../第三十六轮.md)处理。

## 在新环境复跑

另行解压源码和验收包，让 backend 与 02-交付报告 同级。下面命令从 backend 运行，需要 Java 17、缓存齐全的 Maven、Python 3.12、Windows MySQL 8.4.11 等。浏览器测试用 tools/requirements-test.txt 锁定的环境。学生端和 JaCoCo 分别按专项说明复跑。使用全新的输出位置，运行测试时移除无关的凭据环境变量。

~~~powershell
$dir = '../02-交付报告/2026-12-23-迭代验收/第三十六轮'
$jar = 'D:/Folio/Folio/app.jar'
$bin = 'target/mysql-8.4.11-winx64/bin'
python -B -X utf8 "$dir/java_check.py" D:/Folio/Folio-standalone.bundle D:/Folio/Folio-source.zip target/rebuilt-36
python -B -X utf8 tools/verify_routes.py --jar $jar --output target/routes-36.md
python -B -X utf8 "$dir/mysql/upgrade.py" $jar $bin target/upgrade-36.json
python -B -X utf8 "$dir/mysql/collect.py" --jar $jar --mysql-bin $bin --out target/mysql-36.json
python -B -X utf8 "$dir/mysql/verify.py" target/mysql-36.json
python -B -X utf8 tools/verify_local_reliability.py --jar $jar --mysql-bin $bin --output target/load-36.md --samples target/samples-36.json
python -B -X utf8 "$dir/recovery/collect.py" --jar $jar --mysql-bin $bin --out target/restore-36
python -B -X utf8 "$dir/recovery/verify.py" --directory target/restore-36 --jar-sha256 (Get-FileHash $jar).Hash.ToLowerInvariant()
$env:SMS_BROWSER_CHANNEL = 'chromium'
$env:PLAYWRIGHT_BROWSERS_PATH = 'D:/Folio/isolated-chromium'
python -B -X utf8 -m playwright install chromium
python -B -X utf8 "$dir/identity_probe.py" $jar target/identity-36.json
python -B -X utf8 "$dir/../第二十一轮/check_ui.py" --jar $jar --workers 3 --out target/ui-36
~~~

如有历史仓库，在单独目录使用下列命令复验快进。增量包依赖主线 `3d54e15` 及其历史。无历史时，可直接用独立源码包复建。

~~~powershell
python -B -X utf8 "$dir/rehearse36.py" D:/Folio/original-repository D:/Folio/Folio-history.bundle D:/Folio/Folio-source.zip target/handoff-36.json
~~~
