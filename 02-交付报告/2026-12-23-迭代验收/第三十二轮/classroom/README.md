# 学生登录后能直接看到成绩吗？

2026 年 12 月 24 日（北京时间），分别用三个应用包、各自新建的 H2 教学库和同一份合成数据实测。每个版本分别打开宽 320、1280 像素，高 920 像素的 Edge 窗口。两种宽度下，学生登录成功后到成绩表所需的额外点击从一次降为零次。

| 观察对象 | 成功登录后的第一屏 | 从成绩页进入课程，遇到 503 后点击重试 |
|---|---|---|
| [第 31 轮修订版](before/evidence.json) | [窄屏](before/320-landing.png) · [宽屏](before/1280-landing.png)　先到今日课历，点一次「学期成绩」才见四行成绩 | 本次未在此版本模拟错误 |
| [第 32 轮初包](pilot/evidence.json) | [窄屏](pilot/320-landing.png) · [宽屏](pilot/1280-landing.png)　直接进入成绩，四行齐全 | [窄屏](pilot/320-retry.png) · [宽屏](pilot/1280-retry.png)　两个接口均未重读。仍有一条「重试前样本」，其余三门名称与原数据一致 |
| [第 32 轮修订版](after/evidence.json) | [窄屏](after/320-landing.png) · [宽屏](after/1280-landing.png)　直接进入成绩，汇总标明「全部课程」 | [窄屏](after/320-retry.png) · [宽屏](after/1280-retry.png)　身份与课程各发出一次 GET，均返回 200。四门课名称与原数据一致，旧标记消失 |

## 课堂要求和观察范围

对照[附件三复原的故事段号](../../第十三轮/stories/original.json)及[第 31 轮课堂观察](../../第三十一轮/classroom/README.md)。课堂认定仍请教师填写[现场核对表](../教师核对表.md)。

- **S01a，第 4–6 段**。核对登录响应中的目标、身份请求返回的角色、页面实际路由与导航标记。修订版学生直达 `/student/grades`。点击「今日」仍能打开课历，课历上的成绩入口仍可见。此处只测试成功登录。
- **S02，第 10–12 段**。两版新包首次进入和刷新后的标题及四行成绩文本相同。将刷新后的姓名、学号、当前班级与身份接口核对，三个字段均对应。截图遮挡学生身份区，记录只保存比对结果。旧版从课历进入成绩后，标题含姓名和班级，未看到学号。修订版仍保留多处导航，原题对单一学生界面的限制尚待教师确认。
- **S01b，第 7–9 段**。仅在修订版用 1280 像素窗口实测教师登录。实际路由为 `/teacher/dashboard`，[班级进度](after/queue.png)自动显示五项任务。成绩册和教务概览均返回 200。原题要求两张等权入口且不查列表，本项保留差异。

## 如何辨别旧数据

先在成绩页核对两门未公布的课程显示横线，另外两门为 42.0 和 0.0 分，均未通过。选「未通过」只剩两门，再按课程名称筛选，只剩 PY-301，仍显示 0.0。清空并恢复「全部课程」后四行重新出现。该过程三版都没有再请求学生身份或课程。修订版的[窄屏筛选](after/320-filter.png)和[宽屏筛选](after/1280-filter.png)仍显示该学生全部四门课的汇总。

在两个第 32 轮包中，脚本先刷新成绩，仅在浏览器收到的一次课程响应里把首门课名改为「重试前样本」。随后切到课程页，让下一次课程请求收到模拟的 503。核对[窄屏错误页](after/320-error.png)与[宽屏错误页](after/1280-error.png)，再点「重试」。两次响应改写均已耗尽，没有修改数据库。由此可区分重新读取与复用缓存。

记录只统计 `/api/student/me` 和 `/api/student/courses` 两个 GET 以及相应的响应状态。教师部分另记成绩册和教务概览。这些数字不代表页面全部请求。所有学生观察阶段的文档宽度与窗口宽度一致，未捕获脚本异常。视口模拟没有覆盖真机、读屏和真人首次操作。

## 离线核对与现场复跑

在本目录执行下列命令，需 Python 3.12，保留验收包相邻目录。脚本核对三个应用摘要、教学数据和采集脚本摘要、页面阶段、网络状态、19 张截图及 24 个内存反例。初包未重读是必须保留的失败证据。

~~~powershell
python -B -X utf8 verify.py
~~~

从项目的 `backend` 目录重新采集时，需 Java 17、Edge 与 Playwright。本次用 Edge 159.0.4402.72 和 Playwright 1.65.1。三个包分别取自对应版本的独立构建。以下为本机目录示例，替换为相同摘要的实际文件路径。三次采集各用新目录，最后一次性复核。

~~~powershell
$dir = '../02-交付报告/2026-12-23-迭代验收/第三十二轮/classroom'
$out = 'target/login-' + [guid]::NewGuid().ToString('N')
New-Item -ItemType Directory -Path $out
$jar = 'student-management-system-1.0.0.jar'
python -B -X utf8 "$dir/collect.py" before "target/assessment/r31bfinal/$jar" "$out/before"
python -B -X utf8 "$dir/collect.py" pilot "target/assessment/r32final/$jar" "$out/pilot"
python -B -X utf8 "$dir/collect.py" after "target/assessment/r32bfinal/$jar" "$out/after"
python -B -X utf8 "$dir/verify.py" $out
~~~
