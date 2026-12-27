# 2038 年多周补课复验

2026 年 12 月 23 日，用 Edge 159.0.4402.72 实跑第九、十轮交付包。为避免固定日期过期，把教学学期和三条既有课表、脚本中的相关日期及键盘输入整体平移 574 周，首场由 2027 年 1 月 4 日移至 2038 年 1 月 4 日。每条路径独立启动回环端口、内存 H2 和无头 Edge，保留真实时钟。这里只验证将来的课表日期和自动化流程，未模拟系统时钟走到 2038 年，也未做真人或实体手机试用。

**同分时改选较晚时段。** 四周均申请 09:00 至 10:30，第 2、3 周该时段已占。196 种组合中有两种都偏移 180 分钟、换时两次。第 1、4 周均保留 09:00。第 2、3 周在[第九轮预览](future-new/earlier/real9/equal.png)中为 07:30，在[第十轮预览](future-new/later/real9/equal.png)中为 10:30。按周比较，首个不同的周次决定选择。两版的提交、审批回执、师生课表都与各自预览一致。

**原有三条路径结果相同。** [第九轮存档](future/summary.json)与[第十轮存档](future-new/summary.json)各有 27 张截图。四组候选数为 5,472、2,160、0、0，后两组分别定位第 2 周与第 4 周。320 × 820 键盘流程通过 22 帧检查，两次预期的 HTTP 409 后写入三节课。原三周等距例的第三周已定在 07:30，前两周也选 07:30 可避免换时，因而两版都保留三周 07:30 至 09:00。

## 离线复核

从项目根目录运行。使用 Python 3.12、原测试 SQL 和相邻第九轮脚本。复核会从占用区间重建候选，与服务返回的时间线比对，枚举最优方案，再核对审批、课表、原始 JSON 及 56 张截图的 SHA-256。保留存档和输入文件的原始换行。

```powershell
Set-Location -LiteralPath backend
$test = '../02-交付报告/2026-12-23-迭代验收/第十轮/future10.py'
python -B -X utf8 "$test" --compare --year 2038
```

可附加 `--old-jar 第九轮包路径 --jar 第十轮包路径` 核查两个 JAR 的实际字节。单独复核一份存档时，用 `--verify 目录` 替换 `--compare`。

## 重新实跑

还需 Java 17、pytest、Playwright 和 Microsoft Edge。把下列包路径改为实际位置，结果写入全新目录。`--tie` 使用独立数据库，把第九轮四周脚本的题目换成上述同分题，在临时副本中指定枚举的末级比较方向。原始脚本和交付包保持不变。

```powershell
$old = 'target/assessment/r9release/student-management-system-1.0.0.jar'
$new = 'target/assessment/r10release/student-management-system-1.0.0.jar'
$out = "target/future-$([guid]::NewGuid())"
python -B -X utf8 "$test" --jar "$old" --out "$out/future" --year 2038
python -B -X utf8 "$test" --jar "$new" --out "$out/future-new" --year 2038
python -B -X utf8 "$test" --jar "$old" --tie earlier --out "$out/future-new/earlier" --year 2038
python -B -X utf8 "$test" --jar "$new" --tie later --out "$out/future-new/later" --year 2038
python -B -X utf8 "$test" --compare "$out" --old-jar "$old" --jar "$new"
```

首场须晚于实跑日期。省略 `--year` 时，从下一自然年开始，取 2028 至 2200 年之间第一个 1 月 4 日为周一的年份。
