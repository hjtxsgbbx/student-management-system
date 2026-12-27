# 首跑与依赖复查

主回归在 Windows、Python 3.12.8、pytest 9.2.0、Playwright 1.65.1 下运行，SMS_BROWSER_CHANNEL 设为 msedge。两名并行执行进程从同一套源码及交付包跑完 23 个模块。首次 389/389，通过清单与第十三轮全量用例名称逐一相符，未重试。19 个关键场景引用了其中 25 个用例。[模块结果](expected.json) · [首跑日志](../pinned/ui14.txt) · [场景索引](../browser/page-evidence.md)

另建虚拟环境，按 tools/requirements-test.txt 安装 pytest 8.3.4 与 Playwright 1.58.0。只复测学习与教师看板两个模块，分别有 47 项和 63 项。学习模块用实际应用，看板模块用本地静态资源和模拟接口。下表只描述本机。

| SMS_BROWSER_CHANNEL | 结果 | 证据 |
|---|---|---|
| chromium | 浏览器启动报 spawn UNKNOWN。110 项均为准备阶段错误，无业务通过记录。 | [错误摘要](../pinned/startup.json) · [学习](../pinned/chromium/learning_ui_test.json) · [看板](../pinned/chromium/board_studio_ui_test.json) |
| msedge | 110/110 | [日志](../pinned/pinEdge14.txt) · [学习](../pinned/edge/learning_ui_test.json) · [看板](../pinned/edge/board_studio_ui_test.json) |
| 空字符串 | Chromium 无头运行 110/110 | [日志](../pinned/pinShell14.txt) · [学习](../pinned/shell/learning_ui_test.json) · [看板](../pinned/shell/board_studio_ui_test.json) |

模块 JSON 仅记录包摘要、用例、退出码与状态。启动配置来自运行命令。随后在同一虚拟环境通过相同的 browser 夹具独立[复查版本与启动](../pinned/environment.json)。Edge 为 159.0.4402.72，无头版本为 145.0.7632.6，指定 chromium 仍无法启动。不能据此判定远程持续集成通过或失败。完整错误日志含本机路径，仅附清理后的错误计数与原始日志摘要。

从 backend 运行 [probe.py](../pinned/probe.py) 并指定新的输出 JSON。PowerShell 7.5 以上可把 SMS_BROWSER_CHANNEL 环境变量设为空字符串。用 check_ui.py 增加 `--workers 1 --suite learning_ui_test --suite board_studio_ui_test` 并指定新目录即可重复两模块复查。
