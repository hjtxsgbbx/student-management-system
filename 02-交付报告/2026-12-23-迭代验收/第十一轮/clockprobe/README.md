# 第十一轮学校时钟与合并窗口独立复核

从学生管理系统仓库根目录运行。探针需要 PATH 中的 Node.js 和 Python 3。本次使用 Node.js v24.11.1。

```powershell
node backend/target/score-main/clockprobe11/probe.cjs
```

若已复制到其他目录，从仓库根目录把命令中的脚本路径换成副本路径。脚本向标准输出写 JSON，退出码 0 表示断言通过。`results.json` 为本次原始输出，保留它可供比对。

运行时从以下两个目录各读取一个 JAR，逐字节比对终版三个脚本与 `backend/src/main/resources/static/` 下的同名文件。

- `backend/target/assessment/r10release/`，本次 JAR SHA-256 前缀为 `48346023`。
- `backend/target/assessment/r11brelease/`，本次 JAR SHA-256 前缀为 `16ea4719`。

完整哈希见输出的 sha 字段。重跑前需确认目录中各只有一个预期 JAR，脚本会记录实际哈希。若目录中缺少历史 JAR，留存的 JSON 仍可阅读。

本次用 Node 执行完整周计划求解器和从 schedule.js、academic.js 提取的原函数，模拟学校时间、控件与接口。空教室首周到点时仅推迟第一周。正常跨年午夜拦截过期提交并保留理由。13 个起点的建议查询由 13 次降为 2 次，结果相同。重叠快照冲突、缺少时间点及第二次预检出现冲突均返回重新核对提示。

## 局限

- 没有运行浏览器、数据库、Java 服务或 Maven。GET 记录中的空路径代表课表接口的相对根路径。模拟控件无法呈现真实焦点或页面替换，成功路径请看 calls，旧控件上的“正在提交…”不代表页面停滞。
- frozen 用例模拟学校日期已变化但前端计时未推进。终版跳过校时并尝试 POST。输出中的 server expired 是模拟拒绝，未验证真实休眠行为或后端响应。后端拒绝过期首周的依据来自静态阅读 AcademicRequests.java 的 proposed 方法。
- 本组只测试首次送审、合并建议计算和二次预检。未覆盖真实重提写入、最终审批、并发事务或全流程回归。脚本按函数名截取代码，源码结构调整后可能需要更新探针。
