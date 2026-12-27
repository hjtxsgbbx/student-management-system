# 第 24、25 版教务回查对照

本机 Edge 159.0.4402.72 在 1280 × 900 和 320 × 900 两种视口分别走了 5 条教务路径。第 24 版的 10 个目标都没有“查创建记录”入口，也没在目标行或卡片上显示可直接用于回查的课次号、申请号或请求号。第 25 版的 10 个目标都有入口。8 次查到唯一记录，另 2 次是同一条早期课次在两种视口下的空结果。两版都没有未捕获的页面异常。

[第 24 版实测数据](before/evidence.json) · [第 25 版实测数据](after/evidence.json) · [浏览器脚本](run.py) · [弹窗断言](check_dialog.py) · [隔离数据](scenario.py) · [离线校验器](verify_trace.py)

## 如何找到这条记录

1. 从登录页进入教务工作区。课程走“排课中心”，考试和申请走“全部教务”中的“考试安排”和“教务申请”。脚本仅在登录时直接打开地址。
2. 在课程或考试页，按周次和日期筛选，再用课程名称确认目标行。申请页按理由和首周日期核对已通过的三周申请。没有在页面、导航地址或查询框里输入内部编号。
3. 新版从目标页面按 Tab 找到“查创建记录”，按 Enter 打开原生模态框。脚本在浏览器发出请求后核对查询种类和完整编号。课程表与考试按课次查，申请卡按申请查。
4. 命中后逐项核对操作人、动作、创建时间、请求号和场次。请求号与准备阶段创建或批准响应的 X-Request-ID 一致。批准补课另核对原申请号。继续按 Tab 和 Enter 展开编号列表，依序核对该批次的每个课次号。100 场直排还按 End，确认末条进入视野。
5. 课程直排、补课行和申请卡用 Escape 返回，考试和旧课点击“关闭”。两种视口合计 6 次 Escape 和 4 次按钮关闭。10 次均回到原入口，地址和周次、日期或申请审核页签均保持不变。每次均检查页面和弹窗宽度，弹窗没有水平溢出。

## 实测截图

下表各列均链接到实际页面局部截图。第 25 版入口截图取自关窗后。灰色遮罩覆盖教师姓名、申请人、内部编号和操作人。展开列表逐项核对后收起再截图。实测使用单独的内存库和合成课程，2097 年是测试排课日期，运行时间见两份数据中的 UTC。

| 视口宽度 | 目标 | 第 24 版 | 第 25 版 | 第 25 版结果 |
|---|---|---|---|---|
| 1280 | 100 场直排末场 | [原位置](before/1280-last-source.png) | [返回位置](after/1280-last-source.png) | [第 100 场 / 共 100 场](after/1280-last-dialog.png) |
| 1280 | 三周补课中段 | [原位置](before/1280-extra-source.png) | [返回位置](after/1280-extra-source.png) | [第 2 场 / 共 3 场](after/1280-extra-dialog.png) |
| 1280 | 考试安排 | [原位置](before/1280-exam-source.png) | [返回位置](after/1280-exam-source.png) | [第 1 场 / 共 1 场](after/1280-exam-dialog.png) |
| 1280 | 已通过的补课申请 | [原位置](before/1280-approval-source.png) | [返回位置](after/1280-approval-source.png) | [批准补课，共 3 场](after/1280-approval-dialog.png) |
| 1280 | 早期课次 | [原位置](before/1280-legacy-source.png) | [返回位置](after/1280-legacy-source.png) | [没有找到创建记录](after/1280-legacy-dialog.png) |
| 320 | 100 场直排末场 | [原位置](before/320-last-source.png) | [返回位置](after/320-last-source.png) | [第 100 场 / 共 100 场](after/320-last-dialog.png) |
| 320 | 三周补课中段 | [原位置](before/320-extra-source.png) | [返回位置](after/320-extra-source.png) | [第 2 场 / 共 3 场](after/320-extra-dialog.png) |
| 320 | 考试安排 | [原位置](before/320-exam-source.png) | [返回位置](after/320-exam-source.png) | [第 1 场 / 共 1 场](after/320-exam-dialog.png) |
| 320 | 已通过的补课申请 | [原位置](before/320-approval-source.png) | [返回位置](after/320-approval-source.png) | [批准补课，共 3 场](after/320-approval-dialog.png) |
| 320 | 早期课次 | [原位置](before/320-legacy-source.png) | [返回位置](after/320-legacy-source.png) | [没有找到创建记录](after/320-legacy-dialog.png) |

320 宽补课行另测一次[读取失败](after/320-extra-retry.png)。仅该次读取在浏览器端模拟 503。按 Tab 和 Enter 触发“重试”，真实服务正常返回 200，再按同一标准核对结果。早期课次返回 200 和空列表，两者提示不同。

每版另从教师和学生工作区检查课程、考试及申请页，两种视口各 6 页，均没有教务回查入口。教师的审核列表含这条已通过的补课申请。学生视图检查本人可见的页面。此处只验证界面显示范围。自动化浏览器实测不计入真人首测，也不覆盖生产数据库鉴权。

最终包首次复跑时，100 场列表末条已可见，紧接着按 Home 后等待列表标题回到视野超时。归档脚本等滚动到达底部后再按 Home，仍检查末条和返回后的标题可见性。以上结果来自修改后的完整复跑。

## 离线复核

在本目录使用 Python 3.12 运行。无需 Edge、Java 或网络。

~~~powershell
py -3.12 -B -X utf8 verify_trace.py
~~~

可追加 `--jar D:/Folio/Folio/app.jar` 核对第 25 版应用摘要。校验器检查两版应用摘要字段、脚本摘要、场景映射、周次和日期、返回状态、角色覆盖、截图文件清单及图像摘要。校验器不会重新打开浏览器或从截图识别文字。编号只在运行中逐项核对，归档不含原始请求头、编号清单或响应正文。

## 重做浏览器实验

需要 Java、Python 3.12、项目 tools/requirements-test.txt 所列依赖和本机 Microsoft Edge。在本目录记录脚本路径，再切到已解压源码的 backend 目录。用实际安装包路径替换示例路径，输出目录须为新目录。只有重做对照组时需要第 24 版 JAR。

~~~powershell
$d = (Get-Location).Path
Set-Location -LiteralPath 'D:/Folio/source/backend'
py -3.12 -B -X utf8 "$d/run.py" before D:/Folio/r24/app.jar target/trace-before
py -3.12 -B -X utf8 "$d/run.py" after D:/Folio/r25/app.jar target/trace-after
py -3.12 -B -X utf8 "$d/verify_trace.py" --before target/trace-before --after target/trace-after --jar D:/Folio/r25/app.jar
~~~

脚本复制应用到临时目录，启动只监听本机的随机端口和全新 H2 库，用接口准备测试数据。完成后检查原包与临时副本的摘要并关闭进程。失败只输出异常类别与脚本位置。重新运行时生成的时间、编号和截图摘要可能变化。
