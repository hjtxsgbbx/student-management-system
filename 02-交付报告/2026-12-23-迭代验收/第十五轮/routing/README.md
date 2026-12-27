# 为什么服务器已经写入，页面却要提示核实

教师先提交三周安排，教务驳回。核对后又出现教室抢占，第一次提交收到 409。重新选择时段后，对照实验再模拟一次已有待审核申请的 409，最后让服务器真实接收重提申请。若浏览器未收到有效单号，应先核实。能看到真实成功单号时，页面显示成功合理。

## 两组实测

| 记录 | 逐次注册一次性监听 | 同一地址持续监听 |
|---|---:|---:|
| [独立本机页面](results.json)，触发 12 轮，每轮 4 个读取请求 | 48 次中 7 次收到直连响应 | 48 次均收到指定内容 |
| [正式应用、临时 H2](../receipt/results.json)，各 4 轮 | 4 次都漏掉第二次模拟，收到带编号的成功回执 | 4 次都拦到两个请求，第二次浏览器收到空对象 |
| 页面判断 | 原断言 4 次失败，页面显示已提交 | 原断言 4 次通过，页面提示先核实 |
| 写入核对 | 每次一条原驳回、一条待审、零个新课次 | 每次一条原驳回、一条待审、零个新课次 |

独立页面使用回环 HTTP 服务，不加载教务代码。正式实验从修正前的排课用例派生，固定浏览器与教学库，将数据分配到不同日期、课程和理由，避免相互污染。每轮记录两个响应拦截的执行情况、浏览器实际回执、上游回应及回查。只有第二次模拟执行后才会调用 route.fetch 并用空对象替换回执。页面显示与收到的内容相符。[Playwright 的网络模拟说明](https://playwright.dev/python/docs/network)列出读取原响应再替换的用法。

原用例没有记录完整拦截轨迹，复现实验支持该现象，无法证明所有历史失败都具有同一原因。看板导航的 2500 毫秒超时另列，未与这个问题合并归因。试验未推断 Playwright 内部缺陷或用户实际遇到的概率。

## 更改与复验

测试文件 e2e_test.py 添加 route_steps，每个独立页面按实际操作排队处理下一次模拟，空队列交给后续处理。workspace_ui_test.py、schedule_ui_test.py、interaction_ui_test.py 使用此方式，原断言保留，并检查排队的模拟已消费。应用生产代码与接口保持原样。四个模块单独跑完 97 项，再独立跑全部模块。单模块复验与完整测试有重叠。

本轮归档可在上级目录直接执行 `python -B -X utf8 verify_routing.py`。要重新采集，按[复验说明](../README.md)准备环境和旧测试目录。从 backend 运行以下命令。正式包实验需在还原后的旧版测试树运行，脚本校验原用例、JAR、pytest、Playwright 和浏览器版本。

~~~powershell
$proof = (Resolve-Path $here).Path
& $python -B -X utf8 "$proof/routing/run.py" "$job/minimal"
Push-Location "$job/old/backend"
try {
    & $python -B -X utf8 "$proof/receipt/run.py" $jar "$job/receipt"
} finally {
    Pop-Location
}
& $python -B -X utf8 "$proof/verify_routing.py" "$job/minimal" "$job/receipt"
~~~

当旧断言出现失败，采集进程会返回非零并保留 results.json。核验脚本另行校验原始失败是否符合所记录的现象。新采集的漏拦数量可变化，未预先规定旧用例必须失败。
