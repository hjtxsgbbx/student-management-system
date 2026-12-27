# 「全部课程」收到筛选结果时

**第 35 轮拦截 32/32 组异常，按一次 Tab、一次 Enter 后全部恢复真实四门。** 第 34 轮在相同条件下拦截 0/32 组。两版均正确显示 8/8 组合法对照。

2026 年 12 月 24 日，Edge 159.0.4402.72、Playwright 1.65.1，320 × 920、1280 × 920 CSS 像素。两版各自启动回环地址的临时教学 H2。每个宽度单独登录，成绩、课程两页均使用无查询参数的 `GET /api/student/courses`。下表仅在浏览器替换一条 HTTP 200 响应。它们不能证明真实后端曾发送错误数据。

| 模拟输入 | 第 34 轮页面 | 初载 / 手动刷新 |
|---|---|---|
| 空列表、总数 0、通过线 60，另有 `filter=ABSENT, matchedOf=4` | 0 / 0 门，提示还没有加入任何课程，出现选课按钮 | 4 / 4 |
| 单行已通过的 DB-201，91 分、总数 1、通过线 60，另有 `filter=PASSED, matchedOf=4` | 1 / 1 门，成绩页均分 91.0 | 4 / 4 |
| 完整四行分别缺 `total`、缺 `passLine`、只多 `filter=FAILED`、只多 `matchedOf=4` | 四种均照常显示全部四行 | 16 / 0 |

初载指登录后在目标路由重载文档。手动刷新从真实四行出发，点击页面刷新按钮。第 35 轮的 32 次错误均显示一个「课程数据不完整或存在冲突，请重试。」告警，焦点在错误标题，课程表、汇总、空列表提示和选课按钮均未出现。Tab 抵达「重试」，按钮的无障碍描述与告警相同。Enter 触发个人资料和课程两次真实 GET，均为 200，焦点回到当前页标题。

- [320 旧版误报空列表](before/320-grades-emptySubset.png) · [新版告警](after/320-grades-emptySubset.png) · [恢复四行](after/320-grades-recovered.png) · [合法空列表](after/320-grades-empty.png)
- [1280 旧版成绩均分](before/1280-grades-passedSubset.png) · [新版成绩告警](after/1280-grades-passedSubset.png) · [旧版课程](before/1280-courses-passedSubset.png) · [新版课程告警](after/1280-courses-passedSubset.png) · [恢复四行](after/1280-courses-recovered.png)

首次进入、每次重试、手动刷新前和最后重新读取都对照教学库。两门未公布，另两门 42.0、0.0，均未通过。成绩汇总为在读 4、已公布 2、均分 21.0。合法空列表含总数和通过线，无筛选字段，显示 0 / 0 门及选课入口。合法四行对照将 42 改为 91，保留零分及两门未公布，均分 45.5。两种对照各 4 组。两页均核对状态选项、每行分数和标签，成绩页另核对汇总。未见文档横向溢出。

## 原始记录与局限

| 轨迹 | 包 SHA-256 | 用途 |
|---|---|---|
| [before](before/evidence.json) | `b7a113f4f064ee42c18852d8d103df43f36d16818e1cfd8f712c6b717987ca86` | 第 34 轮 |
| [after](after/evidence.json) | `d75f6747d23dbf2d7588247eb8e4adc51d9d33b495b1a3905f1fbe0f323b89d3` | 第 35 轮 |
| [rows](rows/evidence.json) | 同第 35 轮 | 单列上轮行级回归 |

[旧包首采](initial/evidence.json)每个宽度各有 22 条未分类的请求失败。[当时的脚本](initial/collect.py)未记录失败端点，无法追溯首采中每条失败的原因，故不计入比较。两版正式重跑时每个宽度有 22 次文档重载，记录到 22 条 `GET /api/live` 长轮询取消（`net::ERR_ABORTED`），其他请求失败、HTTP 4xx/5xx、脚本及控制台错误均为零。仅凭次数不能确认每次取消都由重载引起。

另用[上轮采集脚本](replay_rows.py)重测缺状态标签、分数越界、重复课程 ID、未公布却附分数、分数与通过状态冲突、分数与考试状态冲突。**24/24 组均拦截并经键盘恢复**，不计入上面 32 组。两版的上轮结果和焦点路径一致。

截图遮挡账号和标题身份区。轨迹只保留课程代码、状态、分数、列表字段、页面读数和请求摘要，不保存身份内容、令牌、原始网络包或 JVM 日志。视口用桌面 Edge 模拟，未测实体手机、读屏器或生产数据。

## 复核

在本目录运行 `python -B -X utf8 verify.py`。仅需标准库。脚本按输入重算行、各状态计数和均分，核对初始、错误、重试、最终状态及焦点，检查 14 张正式 PNG 和 4 张首采 PNG 的尺寸、CRC 与摘要，另拒绝 31 个被改错的样本。上轮行级复测与第 34 轮 focus/after 的 visits 标准化摘要比对，排除截图和标题尺寸，另查标题上下净空各至少 4 像素。

需要重新采集时，在交付源码的 backend 目录备好两版包、项目测试工具与资源、Python 3.12、pytest、Playwright、Edge 和 Java 17，运行以下 PowerShell。输出写入新目录，首采不复跑。

~~~powershell
$dir = '../02-交付报告/2026-12-23-迭代验收/第三十五轮/subset'
$out = 'target/subset-' + [guid]::NewGuid().ToString('N')
New-Item -ItemType Directory -Path $out
$jar = 'student-management-system-1.0.0.jar'
python -B -X utf8 "$dir/collect.py" before "target/assessment/r34bfinal/$jar" "$out/before"
python -B -X utf8 "$dir/collect.py" after "target/assessment/r35final/$jar" "$out/after"
python -B -X utf8 "$dir/replay_rows.py" after "target/assessment/r35final/$jar" "$out/rows"
python -B -X utf8 "$dir/verify.py" $out
~~~
