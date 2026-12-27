# 第二十八轮复验

[改动、证据及限制](../第二十八轮.md) · [审批实测](approval/README.md) · [排课并列题](solver/README.md) · [恢复报告](recovery/live.md)

## 自行核对

保留验收包里的历次目录及团队协作目录。把 Folio-source.zip、Folio-trial.zip 和 Folio-standalone.bundle 放在同一目录。进入本目录，以 Python 3.12 执行下列命令，按实际路径替换 D:/Folio。

~~~powershell
python -B -X utf8 verify_round.py --distribution D:/Folio
~~~

核验脚本比对[清单](records.sha256)、应用与软件包、源文件及代码差异、实际测试身份、数据库恢复和历次材料，并独立枚举排课题。末行应为 `PASS R28` 开头。省略 --distribution 时只查归档，不启动应用。只运行可信来源的脚本。摘要用于比对内容，不能证明人员身份。

| 项目 | 证据和条件 |
|---|---|
| [版本](rebuild.json) | 独立验收仓库 validation/source28 对应 `2ea8e36a44492071b4aee5babfc8e29f8c46bb4a`。应用 SHA-256 为 `fcd59145340a2fb49fa2341d574610c1fd5172741839730b49e2ace48d4d5211`。当前工作区所在分支的旧提交不含全部改动 |
| [交接验证](merge.json) | 在临时主线副本上从 3d54e15 快进 99 个提交到 validation/reviewlog28。273 文件字节一致，125 仅换行不同。含截至第 27 轮的评语。validation/r28 另含当轮证据及索引，没有改动原主线或远端 |
| [独立复建](bundle-verified.json) | 从无前置依赖的 Git 包克隆，398 份源码与源码包逐一比对。JAR 全包和 566 个文件的摘要一致。[变更清单](changes.json)中 7 个改动源文件对应 6 个变更应用条目，含 3 个 Java 类文件、3 个前端资源 |
| [Java](java.json) 与 [HTTP](routes.md) | 42 个测试类共 445 项，104 种接口方法与路径。新断言纳入原有用例。另跑两个相关测试类 67 项，不重复计数 |
| [工具](tools.json) | 11 个 Python 工具测试模块，326 项。XML 仅保存摘要、测试标识和结果，原始运行环境不放入包内 |
| [浏览器与 Node](browser/full/page-evidence.md) | 23 个模块，浏览器 395 项、Node 3 项。使用单独安装的 Chromium、Playwright 1.58.0 和 pytest 8.3.4。核对原有测试名和本次修改的 schedule_ui_test.py 摘要 |
| [日期检索](approval/README.md) | 旧版在新增回归测试中错误启用了跳转，修正后同一测试通过。另用桌面 Edge 与 Playwright 1.65.1 做两版本同题对照 |
| [第四目标](solver/README.md) | 2 个 H2 实例，Edge 和 Playwright 1.65.1。每题独立枚举 40,950 个课表。默认复核留档的整数规划，另有 --highs 重算入口 |
| [MySQL](mysql/result.json) | 四次争用各一方成功、一方冲突，两次迟发故障全部回滚。逐笔核对教务、教师的响应，审批前后和异常路径都检查搜索字段。停写恢复 46 表 199 行。拒绝 29 个错误副本，包括课日逆序、漏周和越权返回 |
| [持续写入](recovery/live.md) | 285 笔确认，快照 3 笔，回放补回 282 笔，46 表共 871 行。核查 14 个错误副本。源机仍可读，同一主机上的进程隔离恢复无法验证异机容灾 |

试用包的首次自动检查把回环地址的 127 误改成了 128，启动脚本已正常退出，检测脚本未识别就绪提示。更正本地检测地址后，同一个试用包再次启动并正常退出。包内教学账号只用于临时数据。独立在线演示另加了已批准申请，普通试用包的初始数据与此不同。

## 在新环境复跑

另行解压源码和验收包，让 backend 与 02-交付报告 同级。下面命令从 backend 运行，需要 Java 17、缓存齐全的 Maven、Python 3.12、Windows MySQL 8.4.11 等。浏览器测试用 tools/requirements-test.txt 锁定的环境。审批与排课对照按各自说明单独复跑。使用全新的输出位置，运行测试时移除无关的凭据环境变量。

~~~powershell
$dir = '../02-交付报告/2026-12-23-迭代验收/第二十八轮'
$jar = 'D:/Folio/Folio/app.jar'
$bin = 'target/mysql-8.4.11-winx64/bin'
python -B -X utf8 "$dir/java_check.py" D:/Folio/Folio-standalone.bundle D:/Folio/Folio-source.zip target/rebuilt-28
python -B -X utf8 tools/verify_routes.py --jar $jar --output target/routes-28.md
python -B -X utf8 "$dir/mysql/collect.py" --jar $jar --mysql-bin $bin --out target/mysql-28.json
python -B -X utf8 "$dir/mysql/verify.py" target/mysql-28.json
python -B -X utf8 "$dir/recovery/collect.py" --jar $jar --mysql-bin $bin --out target/restore-28
python -B -X utf8 "$dir/recovery/verify.py" --directory target/restore-28 --jar-sha256 (Get-FileHash $jar).Hash
$env:SMS_BROWSER_CHANNEL = 'chromium'
$env:PLAYWRIGHT_BROWSERS_PATH = 'D:/Folio/isolated-chromium'
python -B -X utf8 -m playwright install chromium
python -B -X utf8 "$dir/../第二十一轮/check_ui.py" --jar $jar --workers 3 --out target/ui-28
~~~

如有历史仓库，在单独目录使用下列命令复验快进。增量包依赖主线 `3d54e15` 及其历史。无历史时，可直接用独立源码包复建。

~~~powershell
python -B -X utf8 "$dir/rehearse28.py" D:/Folio/original-repository D:/Folio/Folio-history.bundle D:/Folio/Folio-source.zip target/handoff-28.json
~~~
