# 第二十一轮复验说明

[主要结果](../第二十一轮.md) · [四周补课记录](comparison/README.md) · [独立求解](solver/README.md) · [MySQL](mysql/README.md) · [试用反例](trial/README.md)

## 先核对交付包

完整解压可信的验收材料，保留历轮目录。进入本目录，用 Python 3.12 标准库运行。D:/Folio 指放有 Folio-source.zip、Folio-trial.zip 和 Folio-standalone.bundle 的目录。

~~~powershell
python -B -X utf8 verify_round.py --distribution D:/Folio
~~~

应以 `PASS R21 delivery controls, scheduling, study review and earlier evidence` 结束。省略 --distribution 仅检查原有记录。核验不会启动数据库或重新进行浏览器操作。清单用于发现与冻结记录的差异，无法证明签发人身份。旧版记录按当时的构建复核。

## 实际复建和跑测试

单独解压源码包及试用包，令 D:/Folio/Folio/app.jar 指向解出的应用。将验收材料中的 02-交付报告 放在源码 backend 同级。进入 backend，按 tools/requirements-test.txt 准备测试环境。使用 Windows、Python 3.12、JDK 17、Maven、Node.js、Edge 和对应 Playwright Chromium。下列输出目录应尚不存在。Java 复建使用独立 Git 包与离线 Maven 缓存。

~~~powershell
$proof = '../02-交付报告/2026-12-23-迭代验收/第二十一轮'
$jar = 'D:/Folio/Folio/app.jar'
python -B -X utf8 "$proof/java_check.py" D:/Folio/Folio-standalone.bundle D:/Folio/Folio-source.zip target/rebuilt-21
python -B -X utf8 -m pytest -q --tb=short -p no:cacheprovider tools/weekly_trial_test.py
python -B -X utf8 tools/weekly_trial.py --drill --jar $jar --out target/drill-21
python -B -X utf8 tools/weekly_trial.py --review --out target/drill-21
python -B -X utf8 tools/verify_routes.py --jar $jar --output target/routes-21.md
node "$proof/forward_test.js" src/main/resources/static/academic.js
python -B -X utf8 "$proof/forward_focus.py" src/main/resources/static/academic.js --channel msedge
$env:SMS_BROWSER_CHANNEL = 'chromium'
python -B -X utf8 "$proof/forward_focus.py" src/main/resources/static/academic.js --channel chromium
python -B -X utf8 "$proof/preflight.py" --jar $jar --source D:/Folio/Folio-source.zip --out target/interaction-21 --workers 3
~~~

- [Node 边界](forward_test.json)使用真实前端函数和模拟响应。8 种课长逐分钟覆盖 9,075 个可后延组合和 120 个无后延空间的组合。33 组检查包含异常审批、过期学校时间、无解周和再次冲突。未向业务服务提交。
- [Chromium](chromium.json)和 [Edge](edge.json)在 320 × 800 视口使用实际控件与模拟 API。脚本确认版本过期、审批变更和周次变化不会进入手调，返回、重新编辑和取消能恢复焦点。超过校时界线不送审，连续提交只发一次，请求结果未知时转到核查入口。相同脚本不同通道不重复计为业务用例。
- 浏览器套件沿用第十九轮采集入口，读取新版包。当前复跑入口增加简短异常输出，避免诊断展开环境变量。环境核对在独立目录完成。[首跑逐项记录](confirmed/browser/)和[单独复跑](confirmed/recheck/)分开保存。
- [旧新 CLI 对照](trial/README.md)需要两份原 ZIP。上一版另存于本机历史目录。仅有本版时可直接执行上述 T32 测试。两周试排 T01 与三周交叉试用 T32 分开记录。勿向尚未参加首测的人员展示答案。
- [临时合入演练](rehearse21.py)需要含主线 3d54e15 的原项目和增量历史包，在原项目 backend 下执行。仅对临时副本做快进，未写共享仓库。

~~~powershell
python -B -X utf8 "$proof/rehearse21.py" .. D:/Folio/Folio-history.bundle D:/Folio/Folio-source.zip target/merge-21.json
~~~
