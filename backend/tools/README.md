# 演示、回归与截图

命令从 `backend/` 目录执行。需要 JDK 17、Maven 和 Python 3.10+。浏览器检查使用 Playwright、pytest 和本机 Edge。CI 在 Linux 上设置 `SMS_BROWSER_CHANNEL=chromium`，并提前安装对应浏览器。

## 成绩、课表与恢复验收

先运行 `python -X utf8 tools/run_all_tests.py`。下列操作都从 `backend` 执行，验收包采用默认输出位置。更换目录时请同步替换 JAR 路径。MySQL 验收需要 Docker。

```powershell
$jar = (Resolve-Path 'target/verification/student-management-system-1.0.0.jar').Path
python -X utf8 tools/verify_routes.py --jar $jar --output target/verification/routes.md
python -X utf8 tools/verify_mysql.py --jar $jar
python -X utf8 tools/verify_member_race.py --mysql --jar $jar
python -X utf8 tools/verify_peak_recovery.py --jar $jar --output target/verification/peak.md
```

接口验收包括 30 组排课排序对照、越权预览、审批和驳回后的回查。压力脚本使用全新的 MySQL 容器、合成身份和独立空库，在内存中做逻辑备份恢复。它会跑 1 轮预热和 15 轮测量，建议单独执行。请以本次命令退出码和报告内构建摘要为准，不要引用旧文件作为重跑结果。

要单独复验真实浏览器的 MySQL 流程，在新终端把 `SMS_TEST_JAR` 指向上述 JAR 的绝对路径，设置 `SMS_CAMPUS_DOCKER=1`，分别运行 `python -m pytest -q tools/schedule_ui_test.py` 和 `python -m pytest -q tools/results_ui_test.py`。各套件独立建库。

### 双流程试用

`python -X utf8 tools/prepare_observation.py --jar target/verification/student-management-system-1.0.0.jar` 自动生成并核验两份 121 人漏分样本和两组跨周排课样本。加 `--serve` 可保留本次回环服务，直到在该终端按回车。详见[主持人说明](../../02-交付报告/五维进阶/试用说明.md)和[离线观察表](../../02-交付报告/五维进阶/任务观察.html)。

## 启动演示

```powershell
python -X utf8 tools/demo.py
```

启动器仅绑定本机，默认端口 8080，可用 `--port` 指定空闲端口。首次运行在 `target/demo/` 构建，后续检测到生产源码或构建文件更新时重新打包。也可以用 `--jar` 指定已核验的运行包。演示数据来自测试目录，停止进程后清空。

## 验收当前源码

```powershell
python -m pip install pytest playwright
python -X utf8 tools/run_all_tests.py
```

主脚本先核对测试环境，再通过 Maven 执行 JUnit 和打包，用独立的内存数据库跑接口与浏览器测试，最后核对文档。测试跳过、未收集或产物包含教学数据时，会报告失败。默认包在 `target/verification/`。可用 `--build-dir target/another-check` 避开已被占用的构建目录。

- 只查文档、图片、首页静态文件和数据库部署约定时，加 `--static-only`。
- 保留构建、JUnit 和接口冒烟，跳过浏览器套件时，加 `--skip-e2e`。
- `run_all_tests.py` 和 `verify_mysql.py` 可加 `--workers 3` 并行运行独立场景，默认单进程顺序调度。机器资源吃紧时采用默认值。MySQL 的 `--campus-only` 可单独复核三端接口、双人审批、并发选课和候补。
- 录分工作流见 [score_editor_ui_test.py](score_editor_ui_test.py)，包含断网重试、两窗口版本冲突、缺分定位、批量操作和四档宽度。

## 复用验收包

下列 PowerShell 命令可按需选择。MySQL 检查需要 Docker，工具自行创建并清理容器，使用随机本机端口和独立数据库。

```powershell
$jar = 'target/verification/student-management-system-1.0.0.jar'
python -X utf8 tools/check_layout.py --jar $jar
python -X utf8 tools/shan_audit.py --jar $jar
python -X utf8 tools/verify_member_race.py --jar $jar --mysql
python -X utf8 tools/verify_mysql.py --jar $jar
```

| 脚本 | 覆盖范围 |
|---|---|
| [shan_audit.py](shan_audit.py) | 用独立样例库检查日景和月夜，覆盖四档视口、三端路由、弹窗、表单校验、断网重试、书册和空状态。打开 `target/shan-audit/index.html` 可并排查看日夜截图，`audit.json` 记录全部检查。对比度检测只分析可计算纯色底上的直接文本。 |
| [check_layout.py](check_layout.py) | 登录、教师、学生和教务共 49 个页面状态。各检查 320、390、768、1366 像素宽度，检查主要容器溢出、脚本与 HTTP 错误。截图默认写到 `target/layout/`，可加 `--output` 指定目录。 |
| [verify_member_race.py](verify_member_race.py) | 先分别验证两种写入顺序，再对同一学生同时发起移除和暂存，逐轮回读全班成绩。默认 20 轮，省略 `--mysql` 只检查 H2。 |
| [verify_mysql.py](verify_mysql.py) | 校验运行包、迁移、口令、会话和业务流程。加 `--migrations-only` 只运行生产迁移相关场景。 |
| [check_docs.py](check_docs.py) | 检查 README 计数、测试分类、图片、首页资源、迁移与部署。可用 `--extra` 追加 Markdown 图片检查。 |

## 单独复核三端办理流程

总运行器默认在 H2 上覆盖教务建档、跨学期、交接、排课、选课、请假、审批与成绩单。要另用真实 MySQL 运行新增浏览器流程，先启动 Docker，并从 `backend/` 执行以下命令。每个模块会新建一次性 MySQL 容器，各组数据独立。分进程启动避免 Playwright 事件循环互相影响。

```powershell
$env:SMS_TEST_JAR = (Resolve-Path 'target/verification/student-management-system-1.0.0.jar').Path
$env:SMS_CAMPUS_DOCKER = '1'
try {
    foreach ($suite in 'results', 'campus', 'schedule') {
        python -X utf8 tools/pytest_entry.py -q -p no:cacheprovider "tools/${suite}_ui_test.py"
        if ($LASTEXITCODE -ne 0) { throw "$suite failed" }
    }
} finally {
    Remove-Item Env:SMS_CAMPUS_DOCKER, Env:SMS_TEST_JAR -ErrorAction SilentlyContinue
}
```

## 课程资料工具

- [capture_gradebook.py](capture_gradebook.py) 启动独立 H2 并更新期末截图及 PDF。若使用总验收包，先在 PowerShell 执行 `$env:SMS_TEST_JAR = (Resolve-Path $jar).Path`。
- `capture_screenshots.py`、`capture_student_screenshots.py`、`capture_deck_shots.py` 用于原课程报告。生成命令见[交付索引](../../02-交付报告/课程资料与交付索引.md)。
- 单独执行旧截图脚本、`smoke_test.py`、`concurrency_probe.py` 或部分浏览器套件会写入目标实例，部分操作会锁定成绩。请使用专门的教学实例，日常回归优先使用总脚本。
