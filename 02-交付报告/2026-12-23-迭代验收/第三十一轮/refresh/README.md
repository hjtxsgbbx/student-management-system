# 重新查找和修改意见后，迟到的响应会怎样

第 31 轮初包在两个场景都复现了问题。修订包在 320 和 1280 像素的 Edge 窗口都能识别新增的批准记录，修改意见后也能让键盘焦点留在“查全部”。

| 每个窗口的结果 | [第 31 轮初包](before/evidence.json) | [第 31 轮修订包](after/evidence.json) |
|---|---|---|
| 另一位教务批准后，再次翻到第 2 页 | 沿用旧响应，仍显示 502 条 | 重新读取 503 条的结果，提示变化并聚焦搜索框 |
| 修改意见，按一次 Shift+Tab 回到“查全部”，再放行原查询 | 焦点移到首条结果的“查创建记录” | 焦点留在“查全部”，编辑后的意见仍在 |
| 8 次检索操作发出的 GET | 7 次 | 8 次 |

两种宽度共发出 14 次和 16 次 GET。修订包多出的两次请求都来自重新翻页。在[重复操作和反向翻页](../approval/README.md)中比较的是第 30 轮和第 31 轮修订包，两组使用不同的操作序列，分别计数。

## 怎样复现

1. 教务甲用课程编号 `JAVA2026A` 查到 502 条补课记录。在“下一页”上按回车，先保留应用实际返回的第 2 页响应（`older`）。甲再次查全部（`refresh`），先显示刚查到的第 1 页。
2. 教务乙在另一个浏览器上下文批准一单。通过甲的独立接口会话确认办理人、批准课日和另一单的待审状态后，甲再次翻第 2 页（`recheck`）。此时才把之前保留的响应交给页面。
3. 初包显示了旧的第 2 页，首条为归档补课 477。修订包仍显示第 1 页的原有 25 条并等待新响应。放行新响应后，页面提示「补课结果已变化，已返回本页。请点“查全部”重新查询。」初包按 Esc 返回后，两版都再查一次。两版新结果的前 50 条分别按各自的样本编号逐一匹配，第 25 条为 479，第 26 条为 478。
4. 按 Esc 回到申请页，点击“查全部”（`lookup`）。先保留响应，修改另一单的办理意见，再按一次 Shift+Tab 回到“查全部”。修订包在编辑时已清除忙碌状态。放行旧响应后，修订包的按钮焦点、提示和意见保持原样。初包转到了第一条结果，按 Esc 仍能找回草稿。两版再主动按回车查询（`explicit`）都发出了新请求，退出后均保留修改后的意见。甲的两个页面均未发送审批写请求。

| 截图 | 初包 | 修订包 |
|---|---|---|
| 再次翻页 | [320](before/320-outcome.png) · [1280](before/1280-outcome.png) | [320](after/320-outcome.png) · [1280](after/1280-outcome.png) |
| 重查后的第 26 条 | [320](before/320-second.png) · [1280](before/1280-second.png) | [320](after/320-second.png) · [1280](after/1280-second.png) |
| 修改办理意见 | [320](before/320-draft.png) · [1280](before/1280-draft.png) | [320](after/320-draft.png) · [1280](after/1280-draft.png) |
| 旧响应返回后的焦点 | [320](before/320-focus.png) · [1280](before/1280-focus.png) | [320](after/320-focus.png) · [1280](after/1280-focus.png) |

## 复核和复跑

每版单独启动一个回环端口上的 H2 内存库，沿用[审批样本和采集方法](../approval/collect.py)。两个窗口共享乙的一次批准。Playwright 暂存真实 HTTP 响应以控制到达次序，完整响应在现场比对，归档仅保留编号与意见的摘要、界面状态、请求顺序和局部截图。灰条遮挡申请号，截图中的办理意见为合成样例。时间线按各窗口启动后的相对纳秒记录。这项自动化检查只覆盖上述桌面浏览器场景，未做真人、手机、读屏或网络耗时测试。

在本目录用 Python 3.12 标准库复核[初包构建](../initial/rebuild.json)、[修订包构建](../rebuild.json)与采集记录的摘要、16 张截图、请求及界面变化，并在内存中检查 40 个篡改反例。

~~~powershell
python -I -B -S -X utf8 verify.py
~~~

现场复跑需要完整源码、两版 JAR、Java 17、Python 3.12、Playwright 和 Edge。在 `backend` 目录执行，输出写到新目录。

~~~powershell
$dir = '../02-交付报告/2026-12-23-迭代验收/第三十一轮/refresh'
$initial = 'target/assessment/r31final/student-management-system-1.0.0.jar'
$current = 'target/assessment/r31bfinal/student-management-system-1.0.0.jar'
$out = 'target/refresh-' + [guid]::NewGuid().ToString('N')
python -B -X utf8 "$dir/capture.py" $initial "$out/before"
python -B -X utf8 "$dir/capture.py" $current "$out/after"
python -I -B -S -X utf8 "$dir/verify.py" "$out/before" "$out/after" $current
~~~
