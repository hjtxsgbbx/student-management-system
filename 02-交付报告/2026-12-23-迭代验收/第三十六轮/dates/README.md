# 未知发布时间与错投资料

[本轮结论](../../第三十六轮.md) · [旧版原始数据](before/evidence.json) · [新版原始数据](after/evidence.json) · [复核代码](verify_dates.py)

Edge 在本机启动的隔离 H2 教学库实测。320 和 1280 像素各一条会话路线，覆盖成绩、课程、今日。每次在浏览器替换一个 GET 的 HTTP 200 响应，业务数据库不变。各版共 60 个替换样本，另有每页进入时的正常对照。表中只统计替换样本。

| 变动 | 样本 | 第 35 轮 | 第 36 轮 |
|---|---:|---|---|
| 非法字符串、数组、9 月 31 日 | 18 | 都被接收，日期无效时今日可能选择较早一条，也可能将越界日期滚到下月 | 均提示重试，重读恢复原记录 |
| 完整资料带其他学生编号、已分班又出现未分班标签 | 8 | 均显示成绩 | 均拒绝，重试恢复四行 |
| 日期带时区偏移或 Z | 12 | 可读取 | 可读取，按真实先后显示 |
| 一条缺时间、一条时间为 null、所有发布时间均缺失或为 null | 18 | 今日仍写“最近公布” | 允许读取，今日六次均写“已公布” |
| 未分班学生 | 4 | 可读取 | 可读取，保留“未分班” |

[旧版今日](before/320-today-calendar.png) · [新版今日](after/320-today-calendar.png) · [重试](after/320-today-calendar-retry.png) · [缺少时间](after/320-today-null.png) · [旧版错投](before/1280-courses-wrongId.png) · [新版错投](after/1280-courses-wrongId.png) · [恢复](after/1280-courses-wrongId-retry.png)

合法时间样本用 UTC 与不同偏移，检查打开信封后显示的课程、分数及详情链接。打开提醒前不显示分数。新版拦截 26/26 组异常，26 次原位重试均成功。完整课程对照为 42.0、0.0 和两门未公布。脚本只记录错误正文第一行，不能据此判断是否有额外诊断码。另见[全文与键盘复测](../keyboard/README.md)。

第一次新版采集在完成前中断，临时截图没有配套 JSON，未纳入统计。重新完整采集后，校验器核对每个输入、响应摘要、调用顺序和界面输出。测试未覆盖实体手机和读屏软件，也没有发现真实服务发生错投。

## 复跑

在 backend 目录运行。需 Python 3.12、项目测试依赖、Edge 与 JDK 17。离线检查不启动浏览器，只需 Python 标准库。以下两段分别核对归档和启动新实例，替换应用及输出位置。

~~~powershell
$d = '../02-交付报告/2026-12-23-迭代验收/第三十六轮/dates'
python -B -X utf8 "$d/verify_dates.py"
~~~

~~~powershell
python -B -X utf8 "$d/collect_dates.py" after D:/Folio/Folio/app.jar target/dates36-check
python -B -X utf8 "$d/verify_dates.py" --after target/dates36-check
~~~
