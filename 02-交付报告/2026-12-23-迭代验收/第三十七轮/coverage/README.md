# 第 37 轮 Java 覆盖率

JaCoCo 0.8.14 随独立 Maven 构建执行 42 组、445 项 JUnit 测试，失败、错误、跳过和重试波动均为 0。[运行记录](attempts.json)中完整构建及独立探针复算均通过，失败尝试 0 次。交付 JAR 与原始探针复算得到的 XML 和 CSV 均与首次输出逐字节一致。外部 HTTP、浏览器和 MySQL 联测未计入覆盖率。未据此换算课堂分数。

| 统计项 | 命中 | 未命中 | 合计 | 覆盖率 |
|---|---:|---:|---:|---:|
| 字节码指令 | 37,637 | 1,881 | 39,518 | 95.24% |
| 分支 | 3,210 | 588 | 3,798 | 84.52% |
| 可执行行 | 5,297 | 250 | 5,547 | 95.49% |
| 含可执行代码的类 | 279 | 7 | 286 | 97.55% |

从本轮源码包重新编译，受测 JAR 与交付 JAR 的 SHA-256 一致。[299 个生产类文件](classes.json)逐一比对通过。JaCoCo 的类分母只计有可执行代码的类。与第 36 轮逐个文件比对，146 个生产 Java 源文件只有 StudentSelfService.java 改动，43 个测试 Java 源文件只有 StudentSelfApiTest.java 改动。299 个生产类只有 StudentSelfService.class 改动。

- 源码包 SHA-256 为 `d60e06ac849c3fce17812eaaa65719e8facf3e458939dd619148b9c27cb2a86e`
- 应用 SHA-256 为 `ef6e829c04aeba24ea1dac604dcf84b5a923823a927947b441bb18f8caf6598f`

## 重点业务

按 [XML](jacoco.xml) 的 sourcefile 节点统计，含同一文件中的内部类。表中每项均为命中数除以总数。部分条件已执行的行可计作命中，该行仍可能有未走到的分支。

| 业务 | 源文件 | 行 | 分支 |
|---|---|---:|---:|
| 学生课程归属 | StudentSelfService.java | 46/47（97.87%） | 41/44（93.18%） |
| 登录 | AuthService.java | 148/149（99.33%） | 99/121（81.82%） |
| 名册维护 | DirectoryOperationsService.java | 118/119（99.16%） | 62/66（93.94%） |
| 录分 | ScoresheetService.java | 236/243（97.12%） | 137/158（86.71%） |
| 成绩册 | GradebookService.java | 57/60（95.00%） | 46/59（77.97%） |
| 公布成绩 | ResultPublication.java | 51/52（98.08%） | 67/70（95.71%） |
| 复核 | ReviewController.java | 130/135（96.30%） | 90/96（93.75%） |
| 成绩单 | TranscriptService.java | 111/117（94.87%） | 57/66（86.36%） |
| 选课 | EnrollmentService.java | 138/138（100.00%） | 98/102（96.08%） |
| 候补复查 | WaitlistRecheck.java | 17/17（100.00%） | 4/4（100.00%） |
| 教务申请 | AcademicRequests.java | 455/473（96.19%） | 426/557（76.48%） |
| 排课查空 | SlotFinder.java | 81/82（98.78%） | 58/64（90.62%） |
| 考勤 | AttendanceService.java | 88/88（100.00%） | 59/60（98.33%） |

588 个未命中分支中，AcademicRequests.java 占 131 个，CourseBatchService.java 占 36 个，LessonMaterial.java 占 24 个。可在 XML 的对应 sourcefile 下按 line 的 mb 属性定位未命中分支。覆盖率仅说明执行情况，无法判断断言是否充分。

## 离线复核

在本目录用 Python 3.12 执行。第一条只读[摘要](summary.json)、[用例](tests.json)、逐行 XML 和[按类 CSV](jacoco.csv)等归档，重算覆盖率并核对文件摘要。第二条还核对交付件。路径按实际位置替换。

~~~powershell
python -B -X utf8 verify_coverage.py
$src = 'D:/Folio/Folio-source.zip'
$jar = 'D:/Folio/student-management-system-1.0.0.jar'
python -B -X utf8 verify_coverage.py --source $src --jar $jar
~~~

要从[原始探针](jacoco.exec)和交付 JAR 重新生成报表，执行带 --replay 的命令。要重跑测试，执行后两条命令。需要 JDK 17、Maven 和已缓存的项目与 JaCoCo 0.8.14 依赖。各工作目录选新路径，脚本会复制本地 Maven 仓库作隔离。也可让 --replay 使用成功复跑过的目录，复用隔离缓存，另建 replay 子目录。Maven 未在 PATH 中时给 run_coverage.py 加 --maven 并指定 mvn.cmd 路径。

~~~powershell
python -B -X utf8 run_coverage.py --source $src --jar $jar --work D:/Folio/replay37 --replay
python -B -X utf8 run_coverage.py --source $src --jar $jar --work D:/Folio/retest37
python -B -X utf8 verify_coverage.py --source $src --jar $jar --work D:/Folio/retest37
~~~

复跑核对用例身份、构件与生产类文件字节，打印本次实测值。并发路径可导致命中数变化。Surefire 原报告可能包含本机配置，归档只留逐例结果、计数和原报告摘要。
