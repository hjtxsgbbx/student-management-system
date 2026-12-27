# 学生遇到读取失败后，需要按几次 Tab？

**从 12 次降到 1 次。** 在「我的课程」或「我的成绩」读取失败后，第 33 轮把焦点放到带有页面名称的错误标题。按一次 Tab 即到「重试」，按 Enter 后，焦点回到已恢复的页面标题。两版各测 8 组，分别覆盖 320 和 1280 像素宽度、两个页面、身份或课程接口单项 503。

| 对照 | 失败后的焦点 | 按 Tab 到「重试」 | 恢复后的焦点 |
|---|---|---|---|
| [第 32 轮修订版记录](before/evidence.json) | 文档主体，标题是四级「读取失败」 | 12 次，第一站是「跳至主要内容」 | 文档主体 |
| [第 33 轮记录](after/evidence.json) | 一级标题「我的课程读取失败」或「我的成绩读取失败」 | 1 次，按钮为 96 × 44 CSS 像素，键盘焦点框可见 | 对应页面的一级标题 |

| 实测截图 | 原错误页 | 新错误页 | 按 Tab | 按 Enter 恢复 |
|---|---|---|---|---|
| 320 课程 | [旧版](before/320-courses-courses-error.png) | [新版](after/320-courses-courses-error.png) | [重试](after/320-courses-tab.png) | [我的课程](after/320-courses-result.png) |
| 320 成绩 | [旧版](before/320-grades-courses-error.png) | [新版](after/320-grades-courses-error.png) | [重试](after/320-grades-tab.png) | [我的成绩](after/320-grades-result.png) |
| 1280 课程 | [旧版](before/1280-courses-courses-error.png) | [新版](after/1280-courses-courses-error.png) | [重试](after/1280-courses-tab.png) | [我的课程](after/1280-courses-result.png) |
| 1280 成绩 | [旧版](before/1280-grades-courses-error.png) | [新版](after/1280-grades-courses-error.png) | [重试](after/1280-grades-tab.png) | [我的成绩](after/1280-grades-result.png) |

## 课程封面的往返与重试录像

[播放 13.76 秒实录](preview.mp4) · [复拍脚本](record_preview.py)

录自交付包的本机教学演示。Edge 浏览器视口 1280 × 864，25 帧每秒，无音频。隐藏账号与学生身份区，开头剪去 0.35 秒，按原速播放。约第 2 秒筛选 DB-201，第 4 秒展开课程详情，第 6 秒后退回课程列表，第 8 秒用浏览器拦截模拟一次 503，第 10 秒按 Tab，第 11 秒按 Enter。捕获到正向和反向的封面动画各一次。录像帮助观察场景，不能测出真实屏幕刷新率。下方涉及导航的失败为不同操作路径。

复拍需另装 FFmpeg。从交付包 backend 目录，传入本机独立教学实例的回环地址和新的 MP4 路径。复拍脚本增加了回环地址及防覆盖检查。页面中的测试账号均来自临时教学库。

~~~powershell
python -B -X utf8 ../02-交付报告/2026-12-23-迭代验收/第三十三轮/focus/record_preview.py http://127.0.0.1:50781 target/record-again.mp4
~~~

## 另行发现的失败

[从详情后退时先移走焦点](return/README.md)，当次返回保留在导航，切换到成绩再进课程后却重新聚焦旧课程。320 和 1280 像素都复现。下文的读取失败重试测试没有覆盖这一步。

## 键盘、数据与焦点

[采集脚本](collect.py)先在出发页把一次课程响应中的首门课名改为「重试前样本」，确认表内出现一行标记。随后点击另一页的导航，令身份或课程请求单独收到 503。此后仅发送键盘按键，未调用脚本聚焦。错误页没有残留课程行。新版错误标题设有 `tabindex="-1"`，错误说明具有 `role="alert"`，重试按钮通过 `aria-describedby` 关联该说明。脚本核对按钮的可访问名称和描述，记录 `document.activeElement` 和每一次 Tab 的落点。

两版按 Enter 后都重新请求 `GET /api/student/me` 和 `GET /api/student/courses` 各一次，均为 200。四行课程名称与原始响应一致，旧标记归零。两门未公布仍显示横线，42.0 和 0.0 均显示未通过。新版两种宽度的成绩标题焦点框下缘都紧贴「全部课程」汇总首行，仍有改善间距的空间。

新版另做 4 组同页连续失败。先让身份请求失败，再用键盘重试并令课程请求失败，两次焦点都落在错误标题。随后分别挂起重试中的身份请求，等用户用 Tab 移到「今日」后再放行。收到失败或成功响应时，焦点都保持在「今日」。此时再次到「重试」要从当前导航继续走，表中一次 Tab 的起点仅指错误标题。

## 迟到的 401 和不完整的成功响应

[补充采集脚本](supplement.py)和[逐项结果](extra/evidence.json)覆盖同样的宽度与页面。所有异常响应均由 Playwright 在浏览器端模拟。

1. **迟到的 401，4 组。** 同页刷新前安装路由拦截。用 `expect_request` 取得浏览器已经发出的首个身份 GET，并核对它就是挂起的请求。课程请求返回 503 后，用 Tab 和 Enter 重试。新身份请求与旧请求是不同对象，两项读取均成功，表内已显示四行，应用报告尚有一项请求在途。
2. 仅对旧请求送回 401。用原请求对象匹配 `response` 与 `requestfinished`，核对响应体，并等应用的 `folio:requests` 计数从 1 归零。四组都保留相同的表格节点、四行文本及同一个获焦标题。再单独读取 `GET /api/me`，四次均为 200 且角色仍为学生。这里只模拟过期响应，服务端会话未主动失效。
3. **不完整响应，16 组。** 每个接口各试 204 和 200 空对象 `{}`。错误说明区分[个人资料不完整](extra/320-grades-me-204.png)和[课程数据不完整](extra/1280-courses-courses-200.png)。每次均能从错误标题按一次 Tab、一次 Enter 恢复四行。

首次调试时两个一次性拦截规则同时耗尽，旧请求在重试前已收到真实 200，采集因在途计数不符而停止。正式脚本保留身份拦截规则，只挂起第一条，后续请求正常放行，确认旧请求完成后才移除规则。首次调试未计入结果。

## 核对和复跑

2026 年 12 月 24 日，使用 Edge 159.0.4402.72、Playwright 1.65.1 和独立的临时 H2 教学库，视口高 920 像素。账号和学生信息区均遮挡。三组记录未捕获页面脚本异常，采样时文档宽度均与视口一致。请求统计只覆盖两个学生接口，补充试验另记录一次会话核对。未测试实体手机、读屏软件、真人操作或动效质量。

在本目录运行 `python -B -X utf8 verify.py`，使用标准库核对两个应用包的构建记录、脚本与教学数据摘要、三组采集记录、32 张截图及 58 个内存反例。保留相邻的[第 32 轮](../../第三十二轮/rebuild.json)和[第 33 轮](../rebuild.json)构建记录。三组原始采集分别从 `backend/target/score-main/focus33/` 下的 `old01`、`final01`、`extra02` 原样复制。

现场复跑请从项目的 `backend` 目录执行，使用 Python 3.12、Java 17、Edge 和 Playwright。每次采集仅接受与对应构建记录摘要相同的 JAR，并新建独立临时库和输出目录。

~~~powershell
$dir = '../02-交付报告/2026-12-23-迭代验收/第三十三轮/focus'
$out = 'target/score-main/focus33/' + [guid]::NewGuid().ToString('N')
New-Item -ItemType Directory -Path $out
$jar = 'student-management-system-1.0.0.jar'
python -B -X utf8 "$dir/collect.py" before "target/assessment/r32bfinal/$jar" "$out/before"
python -B -X utf8 "$dir/collect.py" after "target/assessment/r33final/$jar" "$out/after"
python -B -X utf8 "$dir/supplement.py" "target/assessment/r33final/$jar" "$out/extra"
python -B -X utf8 "$dir/verify.py" $out
~~~

