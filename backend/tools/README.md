# 演示、回归与截图

[工程导航](../../docs/README.md) · [接口和业务规则](../README.md) · [持续集成](../../.github/workflows/verify.yml)

命令从 `backend/` 执行。准备 JDK 17、Maven、Python 3.10+ 和 Node.js。验收工具会调用 `node` 核对动效采样与时钟，无需安装 npm 包。本机默认使用 Edge，CI 在 Linux 使用 Chromium。前端随 JAR 打包。使用 Docker 前确认当前上下文指向本机。

## 先验证当前源码

本机若在同时打开课堂版和扩展版时报告 JVM 原生内存分配失败，可在本次终端给 `run_all_tests.py` 设置 `SMS_UI_COMPACT=1`，并使用 `--workers 1`。这个开关仅用于带测试样例的临时 H2 服务。它把单个服务的最大堆设为 256 MB，限制即时编译层级为 1，可用处理器数为 2。默认运行、JUnit、演示和 MySQL 不受影响。切换配置后请分开报告耗时，常规性能采样时取消该变量。

排课验收先看[两周试用复算](review_observation.md)与[三周交叉试用](weekly_trial.md)。三周工具分开保存演练与现场观察，同一构建的试用目录不得重复覆盖。运行全套验收时也会执行这两个工具和本机可靠性脚本的离线测试。

Windows 本机的独立 MySQL 核验见[审批与可靠性验收](../../02-交付报告/2026-12-23-迭代验收/第二轮.md)。仅使用可信的构建和本机 MySQL 程序目录。命令会另起临时实例并移除这些实例的数据，不能用现有数据目录。

[版本验收](../../02-交付报告/课次学习验收-2026-12-20/README.md)区分标准回归、专项和持续集成。[12 月 16 日专项复现说明](../../02-交付报告/待办验收-2026-12-16/README.md)集中列出混合压测、概览对照、批量建档、持续写入恢复和数据库及网关切换的命令。先从当前源码打包。不要将中途构建的 JAR 与后续修改的脚本或静态文件混用。

```powershell
python -X utf8 tools/run_all_tests.py --static-only
python -m pip install -r tools/requirements-test.txt
python -X utf8 tools/run_all_tests.py
if ($LASTEXITCODE -ne 0) { throw "H2 验收失败" }
$dir = 'target/verification'
$jar = (Resolve-Path "$dir/student-management-system-1.0.0.jar").Path
```

[依赖清单](requirements-test.txt)与 CI 共用。没有 Edge 时，先运行 `python -m playwright install chromium`，然后在当前 PowerShell 设置 `$env:SMS_BROWSER_CHANNEL = 'chromium'`。Linux 对应 `python -m playwright install --with-deps chromium` 和 `export SMS_BROWSER_CHANNEL=chromium`。

[主脚本](run_all_tests.py)先检查测试工具、配置隔离和运行包约束，再运行 Maven、JUnit、独立 H2 HTTP 冒烟、浏览器与动效测试，最后检查文档。每个浏览器套件使用单独的 Python 进程。部分场景模拟 API 或时钟，旨在稳定复现断网、慢请求、竞态和渲染异常。

完整运行成功后，在构建目录打开 `page-evidence.md`。每个场景对应[明确指定的用例和参数](page_evidence.py)，例如审批回查要求新旧两种到达顺序都通过。报告只使用这次 pytest 生成的 XML，核对浏览器运行前后的 JAR 摘要。测试缺项、构建变化或任一层失败均不能生成通过报告。重新构建前先另存需要保留的旧报告。CI 也会把这一页写入验证摘要。

对照同一轮的 `routes.md` 时先核对 SHA-256。路由报告用于查接口，页面报告用于按角色重做关键操作。出现新功能时，应先补能验证保存及回查的用例，再登记场景。课堂原编号、功能等级和独立人工验收单独记录。

| 参数 | 适用场景 |
|---|---|
| `--static-only` | 仅运行文档、资源和部署契约检查，无需安装浏览器依赖 |
| `--skip-e2e` | 保留工具检查、构建、JUnit、冒烟与文档检查 |
| `--build-dir target/another-check` | 预览占用旧包或想保留独立证据。后续同步修改 `$dir` 并重新解析 `$jar` |
| `--workers 3` | 并行运行独立套件。主脚本和 MySQL 常规回归默认串行，资源紧张时沿用默认值 |

## 单独验证课次学习

在 `backend/` 下复用上一步的 `$jar`。以下 PowerShell 命令在子作用域内保存并还原原有的 JAR 和数据库选项。默认使用临时 H2。若要用一次性 MySQL 容器，把 `'0'` 改为 `'1'`，先确认 Docker 可用。

```powershell
& {
    $oldJar = $env:SMS_TEST_JAR
    $oldDb = $env:SMS_CAMPUS_DOCKER
    try {
        $env:SMS_TEST_JAR = $jar
        $env:SMS_CAMPUS_DOCKER = '0'
        python -X utf8 tools/pytest_entry.py -o addopts= -p no:cacheprovider -q --tb=short tools/lessons_ui_test.py
        if ($LASTEXITCODE -ne 0) { throw "课次验收失败" }
    } finally {
        $env:SMS_TEST_JAR = $oldJar
        $env:SMS_CAMPUS_DOCKER = $oldDb
    }
}
```

预期为 `2 passed`。第一项从发布走到回访、退回修订与两稿对比，第二项检查跨会话更新和未存输入保护。核对成绩公布的跨端通知时还要运行 [gradebook_e2e_test.py](gradebook_e2e_test.py)，它已纳入标准回归。

## 复测 Java 分支覆盖率

在 `backend/` 下用独立目录运行一次完整 JUnit。JaCoCo 只采集这次测试 JVM，不合并外部服务、浏览器或 MySQL 演练的数据。Windows 下项目的中文绝对路径传给测试 JVM 时可能乱码，导致报告被跳过。下例用相对路径写入执行数据，并检查本次生成的 XML。若修改了 Maven 本地仓库位置，请同步调整 `$agent`。

```powershell
$coverage = 'target/coverage'
$agent = "$HOME/.m2/repository/org/jacoco/org.jacoco.agent/0.8.14/org.jacoco.agent-0.8.14-runtime.jar"
mvn -B org.jacoco:jacoco-maven-plugin:0.8.14:prepare-agent
if ($LASTEXITCODE -ne 0 -or !(Test-Path $agent)) { throw "未找到 JaCoCo agent" }
$started = Get-Date
mvn -B "-Dsms.build.directory=$PWD/$coverage" "-DargLine=-javaagent:$agent=destfile=$coverage/jacoco.exec,append=false -Xmx512m -XX:ActiveProcessorCount=3 -XX:+UseSerialGC" "-Djacoco.dataFile=$coverage/jacoco.exec" test org.jacoco:jacoco-maven-plugin:0.8.14:report
$xml = "$coverage/site/jacoco/jacoco.xml"
if ($LASTEXITCODE -ne 0 -or !(Test-Path $xml) -or (Get-Item $xml).LastWriteTime -lt $started) { throw "JUnit 失败或本次未生成覆盖率报告" }
[xml]$report = Get-Content $xml -Raw -Encoding utf8
$report.report.counter | Where-Object type -eq BRANCH | Select-Object covered,missed
```

打开 `target/coverage/site/jacoco/index.html` 可逐包查看。分支覆盖率等于已覆盖分支数除以已覆盖和未覆盖分支数之和。比较两版时要保留各自分母，新增判断会改变总数。

## 复用同一验收包

以下命令复用上面的 `$dir`、`$jar`。按顺序逐条执行，每步检查退出码。生成报告的脚本失败时可能保留上次文件，核对报告内的 JAR SHA-256 与 `Get-FileHash $jar`。

```powershell
python -X utf8 tools/verify_routes.py --jar $jar --output "$dir/routes.md"
python -X utf8 tools/prepare_observation.py --jar $jar
python -X utf8 tools/prepare_observation.py --jar $jar --trial-html "$dir/trial.html"
python -X utf8 tools/verify_waitlist.py --jar $jar --output "$dir/waitlist.md"
python -X utf8 tools/verify_mysql.py --jar $jar
python -X utf8 tools/verify_upgrade.py --jar $jar --output "$dir/mysql-routes.md"
python -X utf8 tools/verify_grade_integrity.py --jar $jar
python -X utf8 tools/verify_mysql.py --campus-ui-only --jar $jar
python -X utf8 tools/verify_member_race.py --mysql --jar $jar
python -X utf8 tools/verify_touch.py --jar $jar
python -X utf8 tools/check_layout.py --jar $jar --output "$dir/layout"
python -X utf8 tools/shan_audit.py --jar $jar --output "$dir/shan"
```

- [生产迁移验收](verify_mysql.py)在独立 V12 库写入直接排课、批准补课和异常日志，经过 V13 后逐项核对引用和原文，覆盖 100 课次上限、重复编号、错误角色及日志删除级联。另在 V13 旧库迁移到 V15，核验申请原文、课日索引与新增字段的空值。加 `--migrations-only` 也会执行迁移验收。
- [升级回归](verify_upgrade.py)用当前 JAR 和 Flyway target=4 准备旧库，迁至 V15，检查失效请假归档、点名快照和原有 500 字教务日志，再用教学配置在 MySQL 上逐条回查接口，验证 1,001 门课程和 1,001 条通知的首尾页与搜索。
- [成绩完整性回归](verify_grade_integrity.py)在一次性 MySQL 的 V4 名册中构造缺档，验证升级前后的[只读排查](../sql/check_grade_rosters.sql)、分组失效、移除拦截、修复后的公布与学生可见性，以及跨课程错组、漏传分项和主动清空的区别。
- [接口回查](verify_routes.py)以运行时 MVC 映射为分母，包含 30 组排课排序对照、审批预览权限和批准、驳回后的回查。
- [试用样本](prepare_observation.py)核验两份 121 人漏分样本和两组跨周排课样本。加 `--serve` 可保留本次回环服务直到在该终端按回车。详见[主持人说明](../../02-交付报告/五维进阶/试用说明.md)和[离线观察表](../../02-交付报告/五维进阶/任务观察.html)。
- 加 `--trial-html` 只准备排课任务。50 个起点的逐周结果与建议一致后生成独立记录表。现场试用同时加 `--serve`，由主持人打开生成的文件，参见[四轮试用流程](../../02-交付报告/2026-12-16-排课交叉试用记录.md)。浏览器自动化仅测试表单，不会写入真人记录。
- 每次选新的 HTML 文件名，和该表直接导出的 CSV 一同封存。请另一人按[离线复算说明](review_observation.md)检查网格、作答、首轮与重试记录。原表包含答案，只交给主持人及复核人。
- 运行 `python -B -X utf8 tools/verify_weekly_plans.py --jar $jar --output "$dir/weekly.json"`，用 60 组样本核对统一起点、分周选时与真实无解。可选 `--baseline` 加旧版 JAR 路径，两版各用独立 H2 教学库，输出选新文件。需要 Node。
- [候补容量对照](verify_waitlist.py)使用独立的 MySQL 容器。先逐次比对 1、3、5 人班的候补票与通知，再让两个独立 JVM 连接同一库，模拟开放日到达。输出仅含合成标识。
- MySQL 各脚本用 Docker 新建一次性容器、随机回环端口和独立数据库。默认退出时清理。常规回归含生产迁移与教学流程，`--migrations-only` 仅查生产迁移和会话。用 `python -X utf8 tools/verify_mysql.py --campus-only --jar $jar` 可单独检查三端接口、双人审批和并发选课。
- 选课并发测试从独立连接锁住课程 A，查 `performance_schema.data_locks` 确认 A 的选课请求正在等待，要求同班另一人先完成课程 B 的选课。此时排课写入必须等待。释放锁后复核两个请求均已完成，再检查同一学生的冲突课、顺序相反的两条候补队列和 10 轮最后一席竞争。
- `--campus-ui-only` 单独运行教务、排课、成绩、[教务申请](academic_ui_test.py)和[课次学习](lessons_ui_test.py)五组 MySQL 浏览器流程。各套件独立建库、串行运行，使用默认镜像。主脚本与该入口都会核查 pytest 执行结果，跳过、漏跑必需场景和空报告均判失败。
- [窄屏触控](verify_touch.py)在新的 H2 临时库中用 390 × 844 的触屏浏览器模拟学籍翻页、通知末页已读、选课与查看未公布成绩。它不连接手机。
- [录分交互](score_editor_ui_test.py)覆盖断网重试、两窗口版本冲突、缺分定位、批量操作和四档宽度。
- [网络回归](interaction_ui_test.py)分别模拟单个请求超时和看板仍有课表请求时的超时。前者须清空进度，后者须保留进度至课表返回。

## 生产镜像与重启

从 `backend/` 运行，使用本机 Docker、支持 `!override` 的 Compose 插件和 JDK 17。若已运行 MySQL 验收，可复用已下载的 MySQL 镜像。

```powershell
docker pull mysql:8.4.11
docker build --secret id=maven-settings,src=../.github/maven-ci.xml --tag folio-verify:local .
if ($LASTEXITCODE -ne 0) { throw "镜像构建失败" }
python -X utf8 tools/verify_compose.py --image folio-verify:local
```

[镜像验收](verify_compose.py)以[部署样例](../../deploy/examples/docker-compose.mysql8.yml)为基础，使用随机项目名、临时口令和全新数据卷。仅在验收时给应用与数据库映射随机回环端口，以便运行离线账号引导。应用重启后重新读取端口，验证原会话可用、退出后被拒绝。脚本在退出时清理本次项目和卷，保留镜像。不会读取已有的 `deploy/.env`。

双节点演练还要准备 [HA 配置](../../deploy/examples/docker-compose.ha.yml)指定的网关镜像。测试脚本不联网拉取 Compose 镜像。

```powershell
docker pull mirror.gcr.io/library/nginx@sha256:65645c7bb6a0661892a8b03b89d0743208a18dd2f3f17a54ef4b76fb8e2f2a10
python -X utf8 tools/verify_compose.py --image folio-verify:local --failover
```

脚本模拟 HTTPS 终止后的私网请求，检查浏览器会话属性与 CSRF、跨节点错误登录计数、停止主应用后的查询、备用节点退出与主应用重启后的撤销状态。公网 TLS 证书与数据库容灾另行验收。

## 选课负载与逻辑恢复

在其他套件结束后单独运行，避免读数受同机并行测试影响。脚本使用临时 MySQL 与合成账号。

```powershell
python -X utf8 tools/verify_enrollment_load.py --jar $jar --output "$dir/enrollment.md"
python -X utf8 tools/verify_enrollment_load.py --jar $jar --peak --output "$dir/peak.md"
python -X utf8 tools/verify_failover.py --jar $jar --output "$dir/failover.md"
python -X utf8 tools/verify_enrollment_load.py --jar $jar --large-cohorts --verify-history --output "$dir/large-cohorts.md"
python -X utf8 tools/verify_peak_recovery.py --jar $jar --output "$dir/mixed.md"
python -X utf8 tools/verify_bulk_recovery.py --jar $jar --output "$dir/recovery.json"
```

[选课负载](verify_enrollment_load.py)比较并发上限 1、8、24。`--peak` 固定 500 名学生和 30 个名额，以 24、96、192 三档并发分别验证录取、候补和递补。可选 `--large-cohorts` 在同一临时库分三轮核对 500、1,000、3,000 名学生，最多同时发送 24 个选课请求。大规模分组在各线程内复用 HTTP 连接，不跨账号传递会话 Cookie，不自动重试写入。`--verify-history` 额外使用页面中的版本字段，并逐一核对每个学生的记录、排队顺序和请求号，适用于 V9 及后续版本。

[混合压力](verify_peak_recovery.py)预热 1 轮后测量 15 轮，验证名额、候补顺序、审批、分数版本和审计，再把内存逻辑备份恢复到同一主机上另一个全新 MySQL 容器的空库，比对表定义、数据行和历史成绩单。

[整班加入故障复测](verify_bulk_recovery.py)只使用脚本新建的 MySQL 容器和本地服务。需要 Docker 支持暂停容器。脚本用临时约束分别模拟第四名学生的成员行、事件行写入失败，暂停数据库模拟短时断连，再延迟写入使客户端在 350 毫秒后超时。重启测试服务后，按同一预览并发重试 8 次并核对实际学生、分组、成绩单和同一请求下的 6 条选课记录。报告中的故障状态码用于记录现场，不能证明生产环境的可用率。

[持续写入与日志恢复](verify_live_restore.py)在 Linux MySQL 容器中写入合成数据，在两个临时 Windows 实例中分别验证快照和快照加二进制日志。仅使用本次运行创建的数据库与日志。需要 Windows 原生 MySQL 的 `bin` 目录，其中应包含 `mysqld.exe`、`mysql.exe`、`mysqladmin.exe`、`mysqldump.exe` 和 `mysqlbinlog.exe`。脚本不会读取既有数据库服务的连接信息。

```powershell
python -X utf8 tools/verify_live_restore.py --jar $jar --mysql-bin $mysqlBin --output "$dir/replay.md"
```

[主备切换](verify_failover.py)在临时 Docker 网络内启动两台 MySQL、代理、双网关和应用。脚本中断并恢复本次创建的主库及主网关，在每次切换后检查会话、名单、候补递补、成绩和主从数据。需预先准备脚本列出的镜像。这里只能验证同一主机上的故障恢复。

对照两版时分别指定不同的 JAR 和输出路径，保持同一套脚本和 MySQL 镜像。混合压力脚本一次查询同时采样 `campus_mutex`、`course`、`student` 上的等待事务。每次查询后间隔 200 毫秒，较短的等待可能未被采到。各场景用五轮中位数比较，另保留每档单次读数。详见[对照结果](../../02-交付报告/选课并发优化-2026-12-15/README.md)。

## 截图和专项检查

| 脚本 | 覆盖范围 |
|---|---|
| [measure_staff.py](measure_staff.py) | 在本机隔离样例库用 Edge 比较静态资源响应体、登录页首次内容绘制和看板切换开销。运行 `python -X utf8 tools/measure_staff.py --jar $jar --rounds 4`。如有可信旧包，加 `--baseline 旧包路径` 交替测量。每组先预热一次。 |
| [shan_audit.py](shan_audit.py) | 用独立样例库检查日景和月夜，覆盖六档视口、三端路由、弹窗、表单校验、断网重试、书册和空状态。按上面的命令打开 `$dir/shan/index.html` 可并排查看日夜截图，`audit.json` 记录全部检查。对比度检测只分析可计算纯色底上的直接文本。 |
| [check_layout.py](check_layout.py) | 登录、教师、学生和教务共 51 个页面状态。各检查 320、390、768、1280、1366、1440 像素宽度，检查主要容器溢出、脚本与 HTTP 错误。截图默认写到 `target/layout/`，可加 `--output` 指定目录。 |
| [lessons_ui_test.py](lessons_ui_test.py) | 独立教师、学生会话，从课次发布走到折角、解析、作业重交和反馈回查。H2 与 MySQL 使用同样的浏览器流程。 |
| [verify_member_race.py](verify_member_race.py) | 先分别验证两种写入顺序，再对同一学生同时发起移除和暂存，逐轮回读全班成绩。默认 20 轮，省略 `--mysql` 只检查 H2。 |
| [verify_mysql.py](verify_mysql.py) | 校验运行包、迁移、口令、会话和业务流程。加 `--migrations-only` 只运行生产迁移相关场景。 |
| [check_docs.py](check_docs.py) | 检查 README 计数、逐类测试定义数、Markdown 本地行内链接和图片、首页资源、迁移与部署。可用 `--extra 文件.md` 追加检查。 |

## 启动演示

```powershell
python -X utf8 tools/demo.py
```

启动器仅绑定本机，默认端口 8080，可用 `--port` 指定空闲端口。首次运行在 `target/demo/` 构建，后续检测到生产源码或构建文件更新时重新打包。也可以用 `--jar` 指定已核验的运行包。演示数据来自测试目录，停止进程后清空。

## 课程资料工具

- [gen_domain.py](gen_domain.py) 仅复现历史设计稿的实体样板。运行 `python -X utf8 tools/gen_domain.py` 会更新 `target/legacy-domain/`，当前应用的实体由 [domain](../src/main/java/com/example/sms/domain/) 维护。
- [早期封面](build_design_previews.py)、[界面方向](build_ui_directions.py)和[成绩单样张](build_v4_system.py)用于设计对照，脚本内的示例数字对应当时的版本。它们会写入 `03-分析与审计/`。
- [verify_deck.py](verify_deck.py) 在七档视口下验证[离线演示](../../03-分析与审计/项目演示-成绩管理系统.html)是否越界及键盘翻页是否可用。
- [capture_gradebook.py](capture_gradebook.py) 启动独立 H2 并更新期末截图及 PDF。若使用总验收包，先在 PowerShell 执行 `$env:SMS_TEST_JAR = (Resolve-Path $jar).Path`。
- `capture_screenshots.py`、`capture_student_screenshots.py`、`capture_deck_shots.py` 用于原课程报告。生成命令见[交付索引](../../02-交付报告/课程资料与交付索引.md)。
- 单独执行旧截图脚本、`smoke_test.py`、`concurrency_probe.py` 或部分浏览器套件会写入目标实例，部分操作会锁定成绩。请使用专门的教学实例，日常回归优先使用总脚本。
