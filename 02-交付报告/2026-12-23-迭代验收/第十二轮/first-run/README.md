# 浏览器首次执行与整组复验

首次三个工作进程并行，23 组共 385 例，382 通过、3 失败。全部失败来自 board_studio_ui_test，见[首测逐例](board_studio_ui_test.json)与[调度日志](ui12.txt)。涉及未录状态、组合筛选和异常查询字符。该组本地加载静态页面并模拟接口，未直接请求正式服务。首次采集只留下状态、名称和时间，未保存错误栈，无法确定根因。

相同受测包与用例，另开一个工作进程独立执行整组，未等待其他套件全部退出。[复验](second12.txt) 63/63，见[复验逐例](../browser/board_studio_ui_test.json)。未改动产品、断言或等待上限。采集脚本增加失败时打印错误摘要。首测与复验分列，不能据此认定偶发失败已经消除。

在 backend 执行 `python -B -X utf8 <本轮目录>/reconcile.py <本轮JAR>`，核对模块、用例集合及首测三项记录。另可用 `python -B -X utf8 <本轮目录>/check_ui.py --jar <本轮JAR> --out <新目录> --workers 1 --suite board_studio_ui_test`。
