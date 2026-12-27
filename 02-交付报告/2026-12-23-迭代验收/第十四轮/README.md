# 第十四轮复验说明

先看[本轮范围](../第十四轮.md)。本轮复核使用 Python 3.12，Linux 和 Windows 的终端语法不同。归档核对只读，无需启动应用。在本目录执行前两条。第三条另需从 Folio-trial.zip 解压 Folio/app.jar，保留 Folio-source.zip 原样。示例中以交付文件所在目录替换 D:/Folio。

~~~powershell
python -B -X utf8 verify_round.py
python -B -X utf8 verify_samples.py
python -B -X utf8 verify_delivery.py --jar D:/Folio/Folio/app.jar --source D:/Folio/Folio-source.zip
~~~

保留第六至第十四轮的相对目录结构。verify_round.py 核对本轮交付、首次执行与启动错误，再调用第十三轮的归档检查。verify_samples.py 复算第十三轮 MySQL 样本。完整性清单在交付目录的 SHA256SUMS.txt。复验无法证明未归档的真实设备、真人首测或独立签收。

## 实际重跑

解压源码与验收材料，使 backend 和 02-交付报告 同级。使用 JDK 17、Maven、Python 3.12，安装 tools/requirements-test.txt 中锁定的依赖。以下命令从 backend 运行。选择全新输出目录。脚本使用本机隔离教学库，包含测试夹具的应用包会被拒绝。

~~~powershell
$here = '../02-交付报告/2026-12-23-迭代验收/第十四轮'
$jar = 'D:/Folio/Folio/app.jar'
$env:SMS_BROWSER_CHANNEL = 'msedge'
python -B -X utf8 "$here/check_ui.py" --jar $jar --workers 2 --out target/new-ui
python -B -X utf8 "$here/columns/run.py" $jar target/new-columns
python -B -X utf8 "$here/columns/verify.py" target/new-columns --jar $jar --require-fixed
python -B -X utf8 "$here/members/run.py" $jar target/new-members
python -B -X utf8 "$here/realboard/run.py" target/new-board $jar
python -B -X utf8 "$here/realboard/verify.py" target/new-board
~~~

[主回归与锁定依赖](first-run/README.md)分别列出版本、启动条件及未通过的环境。主回归的环境与锁定依赖不同。运行复验前选择对应的解释器。需要重做看板轮换时见[脚本及方法](rotated/README.md)。查看业务验收依据请读[原例清单](stories/README.md)。核对 [独立克隆](bundle-verified.json) 与实际快进需要 Git、正式历史包、匹配 main 分支及原项目历史。

## 两轮差异

本轮校验可以独立使用现有清单。重做整个对比另需第十三轮原始交付包。分别用旧、新路径替换以下参数。

~~~powershell
python -B -X utf8 "$here/compare.py" --source 旧源码.zip 新源码.zip --jar 旧应用.jar 新应用.jar
python -B -X utf8 "$here/views14.py" 旧应用.jar 新应用.jar target/new-views
python -B -X utf8 "$here/views/verify.py" target/new-views
python -B -X utf8 "$here/same_source14.py" 新源码.zip 新应用.jar target/fresh-build
python -B -X utf8 "$here/rehearse14.py" .. D:/Folio/Folio-history.bundle D:/Folio/Folio-source.zip target/new-merge.json
~~~

compare.py 先核对两轮文件摘要，再逐项比对压缩包成员。views14.py 在两个应用上分别实测六档宽度，原包必须能读取对应夹具。same_source14.py 用本机 Maven 缓存执行两次离线打包，跳过测试。rehearse14.py 在临时克隆演练快进，不更新远端。
