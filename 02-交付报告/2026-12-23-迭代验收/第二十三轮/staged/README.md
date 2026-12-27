# 三个占用时机的 MySQL 页面复验

[确认前](before-submit-feedback.png) · [批准前](before-approval-feedback.png) · [查找前](before-search-feedback.png) · [审批前预览](before-approval-preview.png) · [读回原件](result.json)

在三个全新的 Windows MySQL 8.4.11 临时实例中，分别用 Edge 159 和真实教学应用运行上轮的三条路线。两条路线都涉及第三周 2038 年 1 月 18 日 14:00 的预览，另一条在查找前就已占满时间窗。教务直接排入另一门课，时间为 14:00 至 16:30。

| 插入时机 | 操作结果 | 重新读取 |
|---|---|---|
| 教师看到预览后 | 重提返回 409，提示第三周教师、教室及 4 名学生冲突 | 只有已驳回原单 |
| 教务批准前 | 审批返回 409，保留办理意见 | 原单已驳回，关联的新单仍为待教务审核、版本 1 |
| 教师查找前 | 第三周 25 个起点无解，未送审 | 只有已驳回原单 |

插入前、插入后、尝试办理后、关闭 JVM 后各读取七张表的选定字段。每组课次依次为 8、9、9、9，教师、学生和教务三方课表在前三个时点逐条匹配。两门课名单分别为 8 和 4 人，申请、名单、通知和原有课表内容不变，新增的只有插入课。没有点名记录，也没有录入 campus_log 或 roster_event 记录。通知与申请状态不能代替独立审计。

本组刻意控制**先后顺序**。[同时争用](../mysql/README.md)另用两个重叠请求测量。

## 复验

离线进入本目录执行 `python -B -X utf8 verify.py`。脚本复用上轮的页面和网络核对规则，再核对四次 SQL 快照。保留上轮目录。

重新采集从解压的源码 backend 运行，需要 Java 17、Python 3.12、Playwright、pytest、Edge 及 Windows MySQL 8.4.11 二进制目录。按本机位置替换以下路径。请使用全新的输出目录。

~~~powershell
$dir = '../02-交付报告/2026-12-23-迭代验收/第二十三轮/staged'
python -B -X utf8 "$dir/run.py" --mysql-bin D:/MySQL/bin --jar D:/Folio/Folio/app.jar --out target/staged-23
python -B -X utf8 "$dir/verify.py" target/staged-23
~~~
