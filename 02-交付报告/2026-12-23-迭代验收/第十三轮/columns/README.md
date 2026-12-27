# 教师课程列表的统计表头

第十三轮实包在 320 和 540 CSS 像素宽时，三个统计表头仍在 DOM 中，均有 scope="col"，但计算样式为 display:none。Playwright 的表头 ARIA 快照与按名称查询 columnheader 均未找到“学生数”“未录入”“不及格”。屏幕上的统计值仍有标签，12 个数据格的 ARIA 名称也都含标签和数值，例如“学生数 8”。此次未进行真人读屏测试，无法判断特定读屏软件的朗读行为。

| 宽度 | 实包可查的统计表头 | 实包数据格名称 | 临时覆盖后可查的统计表头 |
| --- | --- | --- | --- |
| 320 | 0/3 | 12/12 含标签与数值 | 3/3 |
| 540 | 0/3 | 12/12 含标签与数值 | 3/3 |
| 541 | 3/3 | 12/12 含标签与数值 | 3/3 |
| 768 | 3/3 | 12/12 含标签与数值 | 3/3 |
| 1280 | 3/3 | 12/12 为数值，另有列头 | 3/3 |

教学 H2 中共四行课程。每个宽度都核实了三列共十二格的计算样式、ARIA 快照和角色查询。窄屏时 thead 用 clip-path 裁剪，数据格由 ::before 显示标签。teaching-polish.css 第 240 行在 540 像素及以下另行隐藏了 .num 表头和数据格。library.css 第 88 行只恢复了数据格。

evidence/results.json 的 release 保存原包状态，temporary 保存页面内增加 temporaryCSS 后的对照，restored 保存移除样式后 320 像素下的结果。恢复结果与初测完全一致。临时样式仅针对小屏的 thead th.num 恢复 display:table-cell，保留 thead 原有裁剪。没有改动源码或 JAR。记录仅保留相关表头、统计数字和探测信息，未保存登录资料、课程名称或服务日志。

## 离线核对

在本目录使用 Python 3.11 或更新版本，无需启动浏览器或服务。

~~~sh
python verify.py
python verify.py evidence --jar path/to/release.jar
~~~

默认核对归档文件摘要和实测记录的一致性。指定 --jar 时还对照实包 SHA-256。校验通过表示记录一致，原包缺失表头的情况也会单独报告。

## 复跑

从项目根目录或 backend 目录调用本目录下的脚本。脚本也可留在 backend 的任意下级目录。依赖 Java 17、已安装的 Microsoft Edge、Python 3.11+、pytest、Playwright，以及该项目 backend/tools 中的 local_test_server、enterprise_ui_test 和 src/test/resources 教学数据。本次使用 Edge 159.0.4402.72 和 Playwright 1.65.1。

~~~sh
python run.py path/to/release.jar new-folder
python verify.py new-folder --jar path/to/release.jar
python verify.py new-folder --jar path/to/release.jar --require-fixed
~~~

将示例路径替换为实际路径。输出目录必须尚不存在。脚本在输出目录内临时复制并核对实包，只启动一个回环地址随机端口的 H2 教学服务和一个无头 Edge 实例，在同一页面依次切换宽度。结束时关闭两者并清理实包副本。最后一条命令用于修正后验收，要求原包状态下所有宽度均可按名称查询到三个统计表头，在第十三轮原包上应返回非零。校验面向此次样式修正，若另行改变教学数据行数、表格结构或标签实现，需要重新确认基线。
