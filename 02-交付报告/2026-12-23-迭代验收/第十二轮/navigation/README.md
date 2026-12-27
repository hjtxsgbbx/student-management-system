# 第十一轮旧包教师看板请求取消调查

**首次失败保留，原因未能唯一确定。** 切课表时取消未完成的旧页面请求，足以在同一包和同一脚本上重现首次失败的全部错误记录。在看板停留至超时也会出现相同错误码。首次只保存了路径和错误码，没有对应请求的时间、路由、状态码或请求 ID，无法判定当时是哪一种。请勿将该接口的取消全部忽略，也不能据此认定服务器故障。

本目录仅调查第十一轮 JAR（SHA-256 为 `16ea471955efb4824143347e4dd81d7d12316973782249d2cab8bfd96dca730c`）。环境为 Edge 159.0.4402.72 无头模式、320×820 CSS 像素、隔离 H2 教学样本。第十二轮候选包没有参与这组实验。

## 完整流程与首次记录

| 目录 | 开始时间 UTC，2026-12-23 | 原脚本结果 |
|---|---|---|
| [original/keys-first](original/keys-first/keys9.json) | 11:31:26 | 失败，唯一错误为 gradebook 的 net::ERR_ABORTED |
| [original/keys](original/keys/keys9.json) | 11:35:37 | 第十一轮后续通过 |
| [pristine](pristine/keys9.json) | 11:45:21 | 本次原脚本直接运行通过 |
| [held/flow](held/flow/keys9.json) | 11:47:06 | 暂停看板响应后，原脚本仍判失败，错误与首次相同 |

四次均完成 22 帧，记录两次预期的 409 冲突，最终保存三节课，原申请链接、教师回读、草稿恢复和已有安排校验均通过。后续通过不冲销首次失败。`held.log` 末行只表示探针核实了预期失败。

[原脚本](original/keys9.py) 第 205–238 行监听请求失败，仅将重载时关闭的 GET /api/live 单列。登录等待 /api/me 和侧栏可见后返回，第 314–315 行立即直达课表，未等待看板数据读完。第 570 行检查累计错误。旧包内 `BOOT-INF/classes/static/gradebook.js` 第 307、314 行发起概览与成绩册请求，`app.js` 第 2148 行启动新路由，`enterprise.js` 第 19–25 行取消未完成请求，第 45–60 行也在超时后取消请求，默认 15 秒。

[受控完整轨迹](held/trace.jsonl) 第 26–43 行可按请求 ID `35936.165` 串联。Edge 的响应阶段已观察到上游 HTTP 200，探针暂停交付。教师看板切换到课表，触发路由事件后该 GET 报 `canceled=true` 和 `net::ERR_ABORTED`，课表 GET 返回 200。请求发出至取消为 75.63 毫秒。耗时仅用同一请求的 CDP 时间戳计算。各事件通道到达探针的顺序可能交错，尤其是暂停和发出事件。上游状态不能证明页面已收到正文。

## 七组单独对照

所有对照先在响应阶段暂停上游 200。切页组保持暂停直接访问课表，等待组放行并等看板读取完毕后切页。故障组在看板停留，确认提示，再点刷新恢复并进入课表。故障由探针注入或延迟触发。

| 原始轨迹 | 观察结果 |
|---|---|
| [switch](controls/switch/trace.jsonl) | 成绩册 GET 切页取消，801.07 毫秒 |
| [wait](controls/wait/trace.jsonl) | 成绩册 200，后续切页无请求失败 |
| [switch-overview](controls/switch-overview/trace.jsonl) | 改为暂停概览 GET，切页取消的是概览，611.69 毫秒 |
| [wait-overview](controls/wait-overview/trace.jsonl) | 概览 200，后续切页无请求失败 |
| [timeout](controls/timeout/trace.jsonl) | 看板停留 15009.31 毫秒，同样是 ERR_ABORTED 和 canceled=true，显示“请求超时” |
| [disconnect](controls/disconnect/trace.jsonl) | ERR_CONNECTION_RESET，canceled=false，显示“网络连接中断” |
| [http503](controls/http503/trace.jsonl) | 收到 HTTP 503，没有 requestfailed，显示“上游服务不可用” |

七组的课表检查点均保留教师身份，无待处理请求或错误浮层。各组前后读取的成绩分组、课表和申请第一页计数及摘要相同。每组均有 verified 和截图。总日志 `controls.log` 只写到最后一组名称，未留下整批结束行或退出码，故仅确认七组各自的断言及离线核验结果。未重跑以补写日志。

## 复核

本目录内执行 `python -B -X utf8 verify.py` 即可仅用标准库核对两份脚本摘要、各次输入记录、四次原判、截图存在性和八份事件轨迹。保留的脚本与首次记录位于 original，未修改原判逻辑。

如需复做，在项目 backend 目录运行下面的 PowerShell 命令。需保留第十一轮交付目录、上述同摘要 JAR、项目 tools 与教学样本，安装 Java、Python Playwright 和 Edge。原样探针根据路径定位 backend，故复制至同样深度的新目录运行，避免覆盖归档。默认输出写入新目录，脚本拒绝覆盖已有结果。

```powershell
$evidence = '../02-交付报告/2026-12-23-迭代验收/第十二轮/navigation'
$work = New-Item -ItemType Directory -Path ("target/score-main/nav-" + [guid]::NewGuid().ToString('N'))
Copy-Item -LiteralPath "$evidence/probe.py" -Destination $work.FullName
$probe = Join-Path $work.FullName 'probe.py'
$jar = 'target/assessment/r11brelease/student-management-system-1.0.0.jar'
python -B -X utf8 "$evidence/original/keys9.py" --jar $jar --out "$work/pristine" --sha256 16ea471955efb4824143347e4dd81d7d12316973782249d2cab8bfd96dca730c
python -B -X utf8 $probe held
python -B -X utf8 $probe controls
```

未注入时能否遇到取消取决于时序。单独复做对照可在 controls 后追加 `--cases switch wait timeout`。后续验收宜将看板正常加载与快速切页分别测量，保存请求 ID、路由变化及超时提示，继续保留对非预期失败的检查。
