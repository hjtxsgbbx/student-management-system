# 教师与学生登录后的第一步

2026 年 12 月 24 日，用第二十九轮交付包、临时 H2 库及合成教学数据分别登录两个新浏览器上下文。对照[附件三的故事原文](../../第十三轮/stories/original.json)和[第十八轮复核清单](../../第十八轮/课堂复核.md)。本次只复测成功登录后的页面落点、部分业务读取和学生转入成绩页的路径。三项均保留原编号，原要求是否允许调整仍待教师裁定。

| 条目 | 原要求 | 本版可复现的差异 | 需要确认 |
|---|---|---|---|
| S01a，段 4–6 | 教师登录进入看板，学生登录进入成绩页 | 教师实际进入 `/teacher/dashboard`，学生实际进入 `/student/today`。两人的身份均经 `/api/me` 核对 | 学生首屏应恢复为成绩页，还是允许先看日程 |
| S01b，段 7–9 | 教师看到等权双入口，打开时不查列表 | [班级进度](record/teacher.png)自动列出 5 条任务，登录后收到 `GET /api/teacher/gradebook` 和 `GET /api/campus/overview` 的 200 响应 | 是否允许教学概览自动加载业务数据 |
| S02，段 10–12 | 同一界面一次显示班级归属、全部课程和成绩状态 | [今日课历](record/today.png)读取了课程数据，有成绩提醒，没有可见的完整成绩表。点击一次「学期成绩」转入 `/student/grades`，[成绩页](record/grades.png)显示 4 行课程，2 项未公布、2 项未通过。页面上的班级与接口结果一致 | 是否允许把归属及全表放在第二个页面 |

[采集记录](record/evidence.json)只含摘要、角色、路由、所观察到的 GET 路径与状态、界面计数等。仅统计路径进入页面后完成响应的时段，其他请求可能稍后完成。截图取自相关区块，成绩图用灰条遮挡姓名和班级。未检查授权失效、重复提交或真人操作。核验通过仅说明记录符合本次实测结果，不能据此认定原要求通过。

## 复核

从本目录执行以下命令。离线仅需 Python 3.12 标准库。

~~~powershell
python -I -B -S -X utf8 verify.py
~~~

从同版源码的 `backend` 目录现场复跑。需安装 Java 17、Python 3.12、pytest、Playwright 和 Edge。此次 Edge 159.0.4402.72，Playwright 1.65.1，窗口 1440 × 1440 CSS 像素。采集脚本仅接受交付包 SHA-256，临时实例使用独立端口，复跑时传入新目录。

~~~powershell
$dir = '../02-交付报告/2026-12-23-迭代验收/第二十九轮/classroom'
$out = Join-Path $env:TEMP ([guid]::NewGuid().ToString('N'))
python -B -X utf8 "$dir/collect.py" D:/Folio/Folio/app.jar $out
python -I -B -S -X utf8 "$dir/verify.py" $out
~~~
