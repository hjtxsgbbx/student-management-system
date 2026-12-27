# 先保留首跑，再记录单独复跑

[按模块计数](summary.json) · [首跑明细](browser/results_ui_test.json) · [复跑明细](recheck/results_ui_test.json) · [环境核对](preflight.json)

首次启动 23 个模块，3 个工作进程，共收集 398 个用例。394 个浏览器用例及 3 个 Node 用例通过。成绩复核模块 results_ui_test 的 test_reopened_request_is_counted_during_partial_refresh 在创建测试服务时出错。

错误链为 NoClassDefFoundError 和 ClassNotFoundException，均指向 TranscriptService$Progress。源包复建的 JAR 与受测包逐字节一致，JAR 中有该类，归档检查未发现损坏。使用同一 JAR、锁定浏览器和测试源文件，在独立进程中单独跑完整个模块，20/20 通过。未确认最初的类加载失败原因，不能说所有测试首次就通过，也不把第二次的 20 项计作新增用例。

首轮采集使用上一版的 check_ui.py。当前复跑脚本改用短回溯，降低环境信息被写入诊断的风险。报告仅保留用例级结果和上述故障摘要。在 backend 目录指定独立的输出目录，按[复验指南](../README.md)准备锁定环境。

~~~powershell
$proof = '../02-交付报告/2026-12-23-迭代验收/第二十一轮'
$env:SMS_BROWSER_CHANNEL = 'chromium'
python -B -X utf8 "$proof/check_ui.py" --jar D:/Folio/Folio/app.jar --suite results_ui_test --workers 1 --out target/results-recheck
~~~
