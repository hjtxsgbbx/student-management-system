# 两周补课申请跨日校时｜第十三轮

对同一份两周清单按 Enter 送审。旧版发出申请，服务端返回真实的 `409 APPLICATION_CHANGED`。新版先读取学校时间，识别首周已经开始，提示重新选时，未发出申请。首次送审和驳回后重提均验证了断网、响应缺字段及恢复后的重试。

## 结果

| 操作 | 教师页面最终送审阶段的请求 | 页面及管理员回读 |
| --- | --- | --- |
| [旧版跨日](baseline/expired.png) | 1 次 POST，409 | 原因保留，申请总数 0 |
| [新版跨日](candidate/expired.png) | 1 次 GET，200，0 次 POST | 显示“首周时段已开始”，焦点回到提交按钮，申请总数 0 |
| [重提恰好开课](resubmit/expired.png) | 1 次 GET，模拟校时结果为开课瞬间，0 次 POST | 焦点进入状态提示，保留原驳回记录 |
| 断网、缺 `today`、缺 `localTime`，两条新版路径各测三次 | 每次仅 1 次 GET，0 次 POST | 显示未能核对学校时间，理由保留且可编辑，可再次送审，焦点同上 |
| [首次送审恢复](candidate/retry.png) | 先 GET 200，再 POST 200，各 1 次 | 待教务审核 1 笔，申请总数从 0 到 1 |
| [重提恢复](resubmit/retry.png) | 先 GET 200，再 POST 200，各 1 次 | 原驳回记录保持不变，新记录的 `retryOf` 指向原记录，总数从 1 到 2 |

GET 指 `/api/schedule/clock`，POST 指 `/api/academic/requests`。统计区间从最后一次按送审按钮开始，准备清单与重提核对另有预览 POST。每次预览都返回两行需审批、零行保存。故障后和送审后均由管理员读取申请与课表，各阶段的完整 `sessions` 与初始值相同。恢复成功时，分别在 GET 和 POST 尚未放行时，对禁用且处于忙碌状态的按钮各双击一次，最终仍只新增一笔两周申请。成功焦点转到查看申请的链接，并在教师和管理员两端核对待审记录。

## 证据与边界

- [旧版原始记录](baseline/results.json)、[新版首次送审](candidate/results.json)、[新版重提](resubmit/results.json) 保存了教师页面课表与教务请求、响应、故障注入、焦点、理由及管理员回读。登录与 API 建数不计入教师页面送审流量。旧版记录来自较早的同一场景采集，仅有过期步骤，省略新版专用字段。
- 测试当天学校日期为 2026-12-23。首次送审只将教师读取课表和首次建议中的 `today/localTime` 改为前一天 23:59:50，并固定教师页 `performance.now()`。首周从当天 00:00 开始。旧版 409 与新版首次过期校时响应都来自真实服务。没有调整机器或 JVM 的时间，也没有实际等待电脑休眠跨日。
- 新版初次送审拦截后，将首周改至次日并重新生成两周清单。重提则先建立一笔次日开始的申请并由管理员驳回，在页面核对后送审。为测试等于开课时刻的边界，仅重提的过期步骤替换校时响应为次日 00:00:00。断网仅中止校时请求，缺字段分别删除真实校时响应中的一个字段。最终成功的校时与提交均使用真实服务响应。
- 三次均用打包应用、副本校验和外部教学测试数据，每次独立 JVM、随机本机端口及独立内存 H2。教师与管理员使用独立浏览器上下文。页面载入的相关 JS 与各自 JAR 字节逐一比对。覆盖范围为本机 Edge 无头桌面端和 H2，不涵盖 MySQL、真实休眠或多设备并发。
- 环境为 Windows、Temurin 17.0.18、Python 3.12.8、Playwright 1.65.1、pytest 9.2.0、Edge 159.0.4402.72。使用工作区已装版本。脚本依赖的 `backend/tools` 与 `backend/src/test/resources` 供在线复跑使用，离线复核只需 Python 标准库。

## 离线复核

在本目录运行 `python -B verify_clock.py`。核验脚本检查 SHA256SUMS、两个固定版本的 JAR 摘要记录、两版初始预览一致性、各阶段请求方法和次序、焦点、理由、申请与课表回读以及 19 张截图。无需运行应用。若两份 JAR 可用，可追加 `--old 旧包路径 --new 新包路径` 复算 JAR 摘要并比对浏览器所载 JS 的摘要。文件哈希用于发现转存变化，离线复核不会重新执行浏览器交互。

| 包 | SHA-256 |
| --- | --- |
| 旧版 | `16ea471955efb4824143347e4dd81d7d12316973782249d2cab8bfd96dca730c` |
| 新版 | `5f8457454ccfb1d54ba63033654f1516725970a8e5bc5ea441a1f37b421a973c` |

## 实机复跑

从本目录打开 PowerShell，按实际位置填写含 tools 和 src/test/resources 的 backend 目录及两份 JAR 路径。三个模式应在同一学校日期内完成，避免恰好跨午夜。每次产生新目录，保留随附证据。

```powershell
$backend = 'C:\项目\backend'
$old = Join-Path $backend 'target/assessment/r11brelease/student-management-system-1.0.0.jar'
$new = Join-Path $backend 'target/assessment/r13release/student-management-system-1.0.0.jar'
$run = Join-Path $PWD ('repeat-' + (Get-Date -Format yyyyMMdd-HHmmss))
python -B stale12.py baseline  $old "$run/baseline"  --backend $backend
python -B stale12.py candidate $new "$run/candidate" --backend $backend
python -B stale12.py resubmit  $new "$run/resubmit"  --backend $backend
python -B verify_clock.py --root $run --old $old --new $new
```

复跑的新目录没有预置哈希清单，核验会直接检查该次数据与指定包。不要使用 Python 优化模式，测试与复核依赖断言。
