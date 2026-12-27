# T32 离线复算复验

全部使用模拟输入，**真人首测 0 次**。这里只验证复算规则，不能据此推断真人节时或确认现场身份。

每个场景用第二十轮源码包内的 `weekly_trial_test.events` 合成四轮记录。两版 `weekly_trial.py --review` 分别在独立进程中读取同一份输入。脚本逐项核对差值与退出状态，12 次复算前后文件逐字节一致。临时目录随运行结束清理。

| 场景 | 第二十轮 | 第二十一轮 |
|---|---|---|
| 第一轮同一条观察中 `help` 先写 `y` 再写 `n` | 输出 X、Y | 退出 1，提示重复字段 help，标准输出为空 |
| `study.json` 和四个 `start.study` 同时删除 `jarSha256`、`fixtureSha256` | 输出 X、Y | 退出 1，首先报 jarSha256 缺失，标准输出为空 |
| 第一轮只登记一次求助 | 仅 Y | 仅 Y |
| 正常对照 | X、Y | X、Y |
| 不带计时版本的旧格式 | 仅旧版字段有 X、Y | 仅旧版字段有 X、Y |
| 演练 | 无差值，首测 0 | 无差值，首测 0 |

## 复跑

需要 Python 3.10+、pytest 和两份可信的原始源码 ZIP。无需 Java、浏览器或数据库。在项目根目录用 PowerShell 执行，若归档位置有变，请按旧版、新版的顺序替换两个 ZIP 路径。

```powershell
$trial = '02-交付报告/2026-12-23-迭代验收/第二十一轮/trial'
python -B -X utf8 "$trial/verify_cli.py" backend/target/assessment/r20release/distribution/Folio-source.zip backend/target/assessment/r21release/distribution/Folio-source.zip
```

成功时退出 0 并打印摘要。可追加 `--output 新文件.json` 另存。核对 [result.json](result.json) 中的源码包和复算脚本 SHA-256 后再比较结果。
