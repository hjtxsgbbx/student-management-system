# 学序 Folio · 五维验收与演示

本页保留上一轮的界面和测试记录。[本轮验收](../五维进阶/README.md)增加了三种排课排序、审批影响预览和混合负载恢复演练。复现本页的排课时刻请切换到「少调时间」。

2026 年 12 月 14 日。以 `550c412` 为本轮起点。成绩与排课见 `c536823`，接口和选课验收见 `0b7bcf8`，学生目录修复见 `5c77662`，登录分步核验见 `9289f42`。所有学号、姓名、课程和成绩均为教学样例。

| 评分维度 | 本轮要回答的问题 | 可复核的材料 |
|---|---|---|
| 实用性 25% | 教师能否少试排几次？大班漏分能否直达？ | 下文的连续两周排课与 121 人录分操作 |
| 创新性 15% | 同类产品怎样提供备选安排？本项目做了哪些取舍？ | [UniTime 对照与本班约束](#跨周排课) |
| 完整度 25% | 各接口是否有本版本的真实通过记录？网页操作能否保存并回查？ | [接口实测](Java接口实测.md)、[教师与学生课表回查](../../backend/tools/schedule_ui_test.py)、[教师录分至教务审批](../../backend/tools/results_ui_test.py) |
| 难度 15% | 多周冲突、抢占、并发改分与递补如何保证正确？ | [时段算法](../../backend/src/main/java/com/example/sms/schedule/SlotFinder.java)、[排课回归](../../backend/src/test/java/com/example/sms/schedule/ScheduleApiTest.java)、[并发实测](选课并发实测.md) |
| 团队合作与项目管理 20% | 任务目标、验收条件、问题复现与主线结果是否可追踪？ | [本周任务与复测](#本周任务与复测)、[自动验证](../../.github/workflows/verify.yml) |

现场演示可先用[三分钟师生流程](../期末演示.md)展示暂存和公布，再按提问选择下面的场景。每个场景都从新启动的教学实例开始，操作前请确认使用教学账号。

## 四人班级的成绩核对

1. 用教学账号 `teacher01` 打开「校园服务 → 分项成绩」，选 Web 前端基础的 1 班。实训设 40%，平时设 0%，期末设 60%。按表填写后暂存。
2. 从「我的课程」进入这个班的成绩录入，检查总分与状态。分项班级显示计算结果，点「编辑分项」返回同一班。草稿对学生不可见。
3. 回到分项计分公布。重新打开成绩册、总览和成员管理，导出 CSV。核对 4 行学生数据，缺考和缓考的分数列应为空，状态分别保留。
4. 用 `s2026010102` 查看缺考状态。教师从「补考与重修」为其提交补考 77 分，由 `admin01` 审批。刷新后核对教师成绩册、学生课程和成绩单。首次缺考仍可在考次记录里查到。

| 学生 | 实训 | 期末 | 公布结果 | 计入录入进度 | 计入分数统计 |
|---|---:|---:|---|---|---|
| 张伟 | 80 | 90 | 86 | 是 | 是 |
| 李静 | 留空 | 留空 | 缺考 | 是 | 否 |
| 王强 | 留空 | 留空 | 缓考 | 是 | 否 |
| 赵敏 | 0 | 0 | 0 分，不及格 | 是 | 是 |

旧成绩册把两种考试状态都标成「未录入」，导致已公布班级仍显示 2/4。现在进度为 **4/4**，有效分数有 2 个，平均 43.0，及格率 50%。补考 77 分生效后进度仍为 4/4，有效分数增到 3 个，平均 54.3，及格率 66.7%。单纯未填的分数仍会阻止公布。

![实测成绩册同时显示四种结果和有效分数统计](grades.png)

![实测课程总览显示已录入四人、已公布一个班级](overview.png)

### 121 人的跨页录分

[大班网页用例](../../backend/tools/learning_ui_test.py)中搜索 `test_paste_saves_across_all_pages`。成绩册每页 50 人，预览接口每批读取 100 人。先保存第 51 人 56.2 分，再粘贴首尾两人的 0 和 88.5 分，回查这三个分值及其余 118 个空值。接着补齐除第 120 人以外的成绩。

在第一页尝试公布时，服务器按完整名单返回漏分学生的位置。点击「定位第 3 页空分」，页面会核对学生 ID 和分数是否仍为空，再聚焦输入框。补上 68.5 分、暂存并公布，刷新总览应为 **121/121**。测试使用临时库，常规演示账号不会预置这个大班。

### 批量导入后立即搜索

在「班级与学生目录」导入一名新同学，下载初始账号，关闭对话框，立即按学号查找并转班。选择目标班级，应能再次找到同一学号。连续输入两个不同学号时，结果和输入框都应保留第二个学号。

初次验收时，弹窗消失后旧搜索框还能接收输入，紧接着的名单刷新会清空学号。另一次复现中，第一条查询在第二条等待发送期间返回，页面重绘后第二条根本没有发出。修复后关闭弹窗立即更新目录，输入变化时立即作废上一条查询。[目录流程测试](../../backend/tools/directory_flow_test.py)同时检查关闭瞬间的输入框、真实请求的返回顺序、搜索结果和转班后的名单。

## 跨周排课

[UniTime 的 Suggestions](https://help.unitime.org/suggestions) 支持比较时间和教室、模拟连续调动其他课程，选好方案后再提交。学序的场景是教师只安排本人教学班，其他班原有安排保持不动。系统优先找出连续数周都可用的同一间教室、同一时段，让教师核对后再保存。

1. 用 `teacher01` 在「校园服务 → 课程表 → 新增安排」选 JavaWeb 应用开发、明德楼 302。填写 2026 年 12 月 7 日、09:00 至 10:30、连续两周。
2. 12 月 14 日撞课，整批保存会被拒绝。也可在提交前点「查找可用时段」。改成一周时原时间可用，改回两周后旧建议清空。
3. 两周的前三个可选时间为 10:30–12:00、07:30–09:00、10:45–12:15。点「采用」只回填时间与教室。保存后刷新，用 `s2026010101` 查看两个日期的安排。

![冲突只出现在第二周，老师可以采用共同空档](slots.png)

<details>
<summary>查看 390 像素宽度下的时段建议</summary>

![手机端也能直接核对冲突周和选择建议时段](mobile.png)

</details>

**可验证的改进**　[验收脚本](../../backend/tools/verify_routes.py)用原有批量预检接口逐个检查前后 3 小时内的 25 个起点。固定原教室，按距离排序，同距离优先推后。样例中第 14 次才得到第三个可行时间。一次新接口调用给出相同的前三项。这个对照只统计查找建议的请求数，不推算普遍节省的劳动时间。

**算法与边界**　学生重叠、同班或教师冲突会封锁所有教室的对应起点。单纯场地占用只影响该教室。对时长为 d 分钟的安排，已占时段 [a,b) 排除的整数起点是 [a−d+1,b)。用位图合并各周不可用的起点，首尾相接允许排课。筛掉座位不足的教室，同等时间优先原教室，再选较小的合适教室。最多查 52 周，受学期边界限制。结果不保留座位。写入时会加锁重查，任一周被抢占都不会留下半批安排。调课还要检查版本、已有考勤与请假记录。

## 本周任务与复测

| 负责范围 | 本周目标与验收条件 | 可复现检查 |
|---|---|---|
| 业务与数据 | 教师、学生、教务的考试状态一致，实训 0 分不因退课或移除丢失 | [成绩规则测试](../../backend/src/test/java/com/example/sms/results/ResultsApiTest.java)、[分项保护测试](../../backend/src/test/java/com/example/sms/schedule/ScheduleApiTest.java) |
| 页面交互 | 同屏区分零分、缺考、缓考、未录入。大班能定位空分。排课采用后仍需保存 | [分项成绩与行高](../../backend/tools/results_ui_test.py)、[大班与粘贴](../../backend/tools/learning_ui_test.py)、[排课与窄屏](../../backend/tools/schedule_ui_test.py) |
| 目录与账号 | 导入后可立即搜索，慢响应不会覆盖新学号。点击按钮和回车均能进入相应身份的工作区 | [名单回查](../../backend/tools/directory_flow_test.py)、[登录与身份](../../backend/tools/e2e_test.py)、[回车与口令控件](../../backend/tools/workspace_ui_test.py) |
| 集成与验收 | 主流程写入后跨账号回查，新增接口缺少成功记录时阻止验证通过 | [逐接口验证](../../backend/tools/verify_routes.py)、[成员移除与保存竞态](../../backend/tools/verify_member_race.py)、[MySQL 迁移和并发](../../backend/tools/verify_mysql.py) |

团队共用账号，表格记录协作范围和产物。Git 作者字段无法区分个人投入，不据此推算人数或贡献比例。

接口按 HTTP 方法与路径计数，两个批量加入成员的 URL 各实测一次。JUnit 定义数量、展开用例数量、截图和浏览器检查单独记录。每次主线验证都会重新枚举当前 JAR 的 Spring 应用映射，逐行报告发布在 [GitHub Actions](https://github.com/hjtxsgbbx/student-management-system/actions/workflows/verify.yml?query=branch%3Amain) 的运行摘要中。

评分表要求跟踪受阻流程。局部受阻且有替代路径、关键步骤受限、核心流程中断分别对应 3、6、12 分。保留首次失败记录，直到原入口能完成操作、保存和回查。若放弃一项功能，应撤回影响并复测，放弃项不计新增贡献。

本机初测中，教师点击登录、学生按回车登录都曾在等待页面元素的 5 秒内未完成。复测把登录响应和读取身份拆开检查，再执行原页面断言，避免将网络、身份和渲染错误混为一谈。这个改动提高了错误定位精度，未测量或承诺生产登录时延。

### 发布前验证记录

本次检查使用独立的 H2 实例和 MySQL 8.4.11 临时容器。接口表、选课实测和截图均来自同一份构建，两个实测文件内的 JAR 摘要可以相互核对。重新打包可能改变归档时间戳。对照完整测试生成的包，`BOOT-INF/classes` 中的 270 份文件内容一致。

| 检查 | 验证结果 |
|---|---|
| Java 与 HTTP | JUnit 展开 209 项，无失败、错误或跳过。H2 和 MySQL 各通过 92 项黑盒断言。独立检查 71 个控制器方法对应的 72 种请求，68 次返回 200，4 次返回 201。重复调用按方法和路径去重。 |
| 浏览器 | 本机首轮通过全部套件时，H2 脚本覆盖 17 组 256 项，MySQL 脚本覆盖 13 组 212 项。另用 MySQL 临时库补测教务成绩 3 项、课程安排 5 项、教务中心 5 项，全部通过。随后为两套脚本各加了 2 项进度条时序测试。各脚本有重复场景，也包含离线交互测试，不能相加作为独立功能数。 |
| 数据库升级 | 新库从空库迁移到 V4，旧库拒绝自动设基线，显式设置基线后升级到 V4。经过认证转换、重启、会话撤销和过期检查。 |
| 同时移除成员与保存草稿 | 两种数据库各验证两种先后顺序和 20 轮竞争。H2 中保存先完成 12 轮，移除先完成 8 轮。MySQL 中各 10 轮。已保存的草稿均得到保留，已移除的学生无法再写入该班成绩。 |
| 选课和候补 | 4 人抢最后一个席位，连续 10 轮均只录取 1 人，退课后首位候补递补。另用 120 个账号分别在 1、8、24 并发上限下选课，每次录取 30 人，候补 90 人。详见[耗时与测试边界](选课并发实测.md)。 |

### 主线构建问题与修复

- [首次验证](https://github.com/hjtxsgbbx/student-management-system/actions/runs/49235303833)中，Maven Central 返回限流响应，生产镜像打包时未能解析 `commons-codec 1.17.0`。在隔离缓存里去掉对应 POM 后复现失败。构建阶段增加 [Google Cloud 托管的 Maven Central 镜像](https://docs.cloud.google.com/docs/buildpacks/java)，保留原仓库。本地屏蔽两个原下载地址后重新构建成功，下一轮主线也通过了镜像检查。
- [第二次验证](https://github.com/hjtxsgbbx/student-management-system/actions/runs/49236696885)中，手动模拟的进度事件被真实请求完成事件覆盖。现在[交互测试](../../backend/tools/interaction_ui_test.py)同时挂起课程列表与快捷面板请求，先放行列表，要求进度条仍然可见，放行面板后才隐藏。[时序测试](../../backend/tools/interaction_race_test.py)分别以即时和延迟 500 毫秒发起请求。主线最终结果按本页上方的 GitHub Actions 入口和提交号核对。

### 本机复验

在 `backend` 目录运行。前两条使用独立 H2 实例，其余命令需要 Docker，使用临时 MySQL 数据库。负载测试单独执行，避免把 CI 主机的波动误作性能门槛。

```powershell
python -X utf8 tools/run_all_tests.py
$jar = "target/verification/student-management-system-1.0.0.jar"
python -X utf8 tools/verify_routes.py --jar $jar --output target/verification/routes.md
python -X utf8 tools/verify_mysql.py --jar $jar
python -X utf8 tools/verify_member_race.py --mysql --jar $jar
python -X utf8 tools/verify_enrollment_load.py --jar $jar --output target/verification/load.md
```

单独补测 MySQL 三端页面时，以下命令在子进程中设置隔离容器和 JAR 路径，退出后不改变当前终端配置。

```powershell
@'
import sys
from pathlib import Path
sys.path.insert(0, "tools")
from run_all_tests import run_pytest, test_environment

env = dict(test_environment(), SMS_CAMPUS_DOCKER="1", SMS_TEST_JAR=str(Path(sys.argv[1]).resolve()))
for suite in ("results_ui_test", "schedule_ui_test", "campus_ui_test"):
    run = run_pytest(f"tools/{suite}.py", env=env)
    print(run.stdout, run.stderr)
    run.check_returncode()
'@ | python -X utf8 - $jar
```
