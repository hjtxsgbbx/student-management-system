# 第 37 轮候选版课历重试焦点复核

2026-12-24 用 Edge 159.0.4402.72 实测。课历首次响应较慢的 4 组均通过。课历先失败再重试的 4 组中，3 组的成绩提醒「重试」按钮仍持有键盘焦点，但已完全移到可视区下方。

| 视口 | 近期安排 | 主体底边 Y | 课历重试完成后按钮 Y 范围 | 结果 |
|---|---:|---:|---:|---|
| 320 × 568 | 0 | 512 | 571–611 | 不可见 |
| 1280 × 720 | 0 | 720 | 773–812 | 不可见 |
| 320 × 920 | 4 | 864 | 1024–1064 | 不可见 |
| 1280 × 920 | 4 | 920 | 773–812 | 可见 |

## 复跑

读取正式包源码。为保留原观测，在仓库根目录将采集脚本复制到新目录再执行。若使用交付包，先将正式源码放入下述 candidate37b 目录。

```powershell
$work = New-Item -ItemType Directory -Path ('backend/target/score-main/calendar-' + [guid]::NewGuid().ToString('N'))
Copy-Item -LiteralPath '02-交付报告/2026-12-23-迭代验收/第三十七轮/calendar/check_calendar.py' -Destination $work.FullName
python -B "$work/check_calendar.py"
```

脚本固定读取 `backend/target/assessment/candidate37b/backend/src/main/resources/static`，由 Playwright 在浏览器内拦截请求并提供静态资源及模拟响应，无需启动服务。每次运行覆盖同目录的 `observations.json`，其中包含文件摘要、浏览器版本、按钮位置和中心点命中结果。有任一用例失败时退出码为 1。

1. 进入今日课历，暂缓课程列表响应。课历首次请求返回 503，用 Tab 选中课历「重试」，按 Enter 并暂缓重试响应。对照组直接暂缓首次课历响应。
2. 课程列表返回 503，确认成绩提醒的失败标题获得焦点。按一次 Tab 到成绩提醒「重试」，记录位置。
3. 释放课历成功响应，等布局稳定后检查同一按钮的焦点、可视范围和中心点命中。脚本未调用点击、聚焦或滚动方法。

`daybook.js` 第 338 行的重试直接调用 `loadCalendar()`。第 361–365 行的可见性校正仅在首次请求结束后执行。可将该校正移入 `loadCalendar()` 的 `finally`，限定当前视图且焦点仍在成绩提醒区域，原位置的 `restore()` 继续只执行一次。
