# 第十三轮 · 附件三用户故事与测试对照

下表只统计 JUnit 与 23 组浏览器套件。第十三轮的独立补测包括[登录与跳转 S01a、01b、02](../entry/README.md)、[班级与课程 S05、07、11、12、14](../catalog/README.md)、[双标签 S16、18](../concurrent/README.md)、[成绩 S17、19、22、25](../grades/README.md)、[学生 S21、24](../student/README.md)。S10 和 S22 在本轮已增加四种宽度的逐课断言，另有[六种宽度、两版本的浏览器对照](../views/README.md)。[首测与复验](../first-run/README.md)和[看板受压测试](../diagnostics/README.md)分开统计。

附件三有 27 条正文、26 个不同编号。按正文顺序统计，部分覆盖 17 条、直接覆盖 9 条、挂起 1 条。S20 原样出现两次，两行共用同一证据。S21 排在 S13 前。S23 仍挂起，现版的课程纠错功能单独列出。此表不据此推定教师评定。

**编号分歧**　附件三没有 S26 正文。附件二《产品待办列表》第 33 段写“S26 转班之后（BR05）”，可查 S13 的转班测试。《系统页面设计详情/页面划分-方案与依据.md》第 35 行把 S26 写成区分已通过与未通过，参见附件三 S25。两种解释均不补号。

**读表**　¶ 从 Word 正文第一段起算，包含标题、故事和验收条件。[原文三段](original.json)逐条保留。[结果明细](results.json)给出完整实现路径、测试文件、用例名和耗时。Java 路径以 `backend/src/main/java/com/example/sms/` 开始，脚本路径以 `backend/src/main/resources/static/` 开始，# 后为方法或函数。

**证据范围**　按用例去重，共 51 条 [JUnit 记录](../JUnit.json)和 16 条浏览器通过记录，含挂起项的现版对照。JUnit 清单只列类名、方法与时间，故逐例标“收录”。浏览器逐例要求 passed，且整套完成、退出码为零、发行包摘要一致。“直接覆盖”表示所列断言对应主要验收条件，可使用等价样本。“部分覆盖”指出实现差异或尚未验证的条件。测试结果与原需求符合程度分别记录。

| 顺序 | 原编号、标题与段落 | 实现位置 | 用例和执行记录 | 对照结论 |
|---|---|---|---|---|
| 01 | S01a 登录（未登录者）<br>¶4–6 | `auth/AuthController.java#login`<br>`app.js#renderLogin`<br>`app.js#renderPage` | [AT.teacherLogin](../JUnit.json) 收录<br>[AT.studentLogin](../JUnit.json) 收录<br>[AT.badCredentials](../JUnit.json) 收录<br>[E.test_login_lands_on_role_page](../browser/e2e_test.json) 通过 | **部分覆盖**　教师进看板，错误凭据返回 401。学生进 #/student/today，原定 #/student/grades。未逐项核验空字段拦截。 |
| 02 | S01b 教师落点<br>¶7–9 | `gradebook.js#board`<br>`app.js#renderPage` | [E.test_login_lands_on_role_page](../browser/e2e_test.json) 通过<br>[E.test_guarded_route_redirects_to_login](../browser/e2e_test.json) 通过<br>[WI.test_board_starts_both_reads_before_roster_and_never_shows_a_stale_sheet](../browser/workspace_ui_test.json) 通过 | **部分覆盖**　看板加载统计与进度。原定两张等权入口卡且不读列表，此布局未覆盖。路由守卫用例未模拟身份接口 401。 |
| 03 | S02 学生落点<br>¶10–12 | `daybook.js#today`<br>`student-catalog.js#render` | [E.test_login_lands_on_role_page](../browser/e2e_test.json) 通过<br>[ST.currentIdentity](../JUnit.json) 收录<br>[ST.listsAllJoinedCourses](../JUnit.json) 收录 | **部分覆盖**　今日、课程和成绩分页。成绩页并行读取归属与课程，未满足单一首页展示要求。 |
| 04 | S03 浏览共享目录<br>¶14–16 | `directory/ClassController.java#students`<br>`app.js#paintStudentList` | [DT.searchBySnoPrefix](../JUnit.json) 收录<br>[DT.searchByNameFragment](../JUnit.json) 收录<br>[DT.studentPaginationBounds](../JUnit.json) 收录<br>[E.test_directory_search_no_match](../browser/e2e_test.json) 通过 | **部分覆盖**　检索前缀 2026010，第一页 5 人、第二页 1 人，6 个学号均命中。无匹配回显搜索词并提示 6 人中 0 人命中。空班提示语仍为“这个班还没有学生”。 |
| 05 | S04 新建班级<br>¶17–19 | `directory/ClassController.java#create`<br>`app.js#openClassModal` | [DT.createClass](../JUnit.json) 收录<br>[DT.duplicateClassName](../JUnit.json) 收录<br>[DT.blankClassName](../JUnit.json) 收录<br>[E.test_directory_name_conflict_inline](../browser/e2e_test.json) 通过 | **部分覆盖**　成功 201，重名 409 NAME_TAKEN。空名实际 400 VALIDATION_FAILED，原文要求 409 NAME_TAKEN。 |
| 06 | S05 班级改名<br>¶20–22 | `directory/ClassController.java#rename`<br>`app.js#openClassModal` | [DT.renameClass](../JUnit.json) 收录<br>[DT.renameMissingClass](../JUnit.json) 收录 | **部分覆盖**　改名 ID 不变，目标消失返回 404。未联测改名后归属和历史分组。 |
| 07 | S06 删除班级<br>¶23–25 | `directory/ClassController.java#delete`<br>`app.js#openDeleteClass` | [DT.deleteEmptyClass](../JUnit.json) 收录<br>[DT.deleteClassInUse](../JUnit.json) 收录<br>[RT.renameIsIdempotentButCannotReuseAnotherClassNameOrRemoveReferencedClasses](../JUnit.json) 收录<br>[E.test_directory_delete_rejected_shows_relation](../browser/e2e_test.json) 通过 | **直接覆盖**　空班可删，有学生或历史引用时拒绝并返回关联信息。 |
| 08 | S07 添加学生（原子）<br>¶26–28 | `directory/StudentAccountService.java#create`<br>`app.js#openStudentModal` | [DT.createStudentAccount](../JUnit.json) 收录<br>[DT.snoConflict](../JUnit.json) 收录<br>[DF.test_single_account_completion_cannot_create_again_or_lose_credentials_to_preview](../browser/directory_flow_test.json) 通过 | **部分覆盖**　核对一次性凭据及 409 SNO_TAKEN。冲突时断言响应中账号、档案均未创建，未再回查数据库。 |
| 09 | S08 账号名冲突自动后缀<br>¶29–31 | `directory/StudentAccountService.java#allocateLoginName` | [DT.loginNameGetsSuffixWhenBaseTaken](../JUnit.json) 收录 | **直接覆盖**　同规则换样本，基础名 s2026010199 被占用后分配 s2026010199-2。 |
| 10 | S09 删除学生<br>¶32–34 | `directory/StudentAccountService.java#delete`<br>`app.js#openDeleteStudent` | [DT.deleteStudentWithoutCourse](../JUnit.json) 收录<br>[DT.deleteStudentInCourse](../JUnit.json) 收录 | **直接覆盖**　无关联可删，有关联返回 409 STUDENT_IN_COURSE，列出 4 门课程。 |
| 11 | S10 查看我的课程<br>¶36–38 | `course/CourseController.java#list`<br>`app.js#renderCourses` | [CT.listsOnlyOwnCourses](../JUnit.json) 收录<br>[CT.statsFollowBr13](../JUnit.json) 收录<br>[E.test_course_list_stats](../browser/e2e_test.json) 通过<br>[LI.test_catalog_visible_course_statistics_including_zero[320]](../browser/learning_ui_test.json) 通过<br>[LI.test_catalog_visible_course_statistics_including_zero[375]](../browser/learning_ui_test.json) 通过<br>[LI.test_catalog_visible_course_statistics_including_zero[768]](../browser/learning_ui_test.json) 通过<br>[LI.test_catalog_visible_course_statistics_including_zero[1280]](../browser/learning_ui_test.json) 通过 | **直接覆盖**　核对本人四门课程。卡片和列表在四种宽度下逐门验证学生数、未录入和不及格。含 4 / 1 / 2、0 / 0 / 0 两个原例。 |
| 12 | S11 新建课程<br>¶39–41 | `course/CourseController.java#create`<br>`app.js#openCreateCourse` | [CT.createCourse](../JUnit.json) 收录<br>[CT.duplicateCodeRejected](../JUnit.json) 收录<br>[CT.blankNameRejected](../JUnit.json) 收录<br>[CT.zeroStatsAreRealZeros](../JUnit.json) 收录 | **部分覆盖**　201、代码冲突 400 及字段错误有断言。创建响应只断言人数为零，完整零统计用既有空课验证。 |
| 13 | S12 删除课程<br>¶42–44 | `course/CourseController.java#delete`<br>`app.js#confirmDeleteCourse` | [CT.deleteEmptyCourse](../JUnit.json) 收录<br>[CT.deleteWithMembersRejected](../JUnit.json) 收录 | **部分覆盖**　空课可删，有成员返回 409 HAS_MEMBERS。未单测全员无成绩和界面二次确认。 |
| 14 | S21 学生查看课程<br>¶45–47 | `student/StudentSelfController.java#courses`<br>`student-catalog.js#render` | [ST.listsAllJoinedCourses](../JUnit.json) 收录<br>[ST.unpublishedNeverLeaksDraft](../JUnit.json) 收录<br>[LI.test_student_course_detail_unpublished_and_zero](../browser/learning_ui_test.json) 通过 | **部分覆盖**　4 门含未公布课程。界面有无课提示，所列用例未走无课分支。 |
| 15 | S13 查看课程成员<br>¶49–51 | `workspace/WorkspaceController.java#members`<br>`app.js#renderMembersTab` | [WT.membersGroupedByJoinedClass](../JUnit.json) 收录<br>[OT.transferChangesOnlyCurrentClassAndPreservesHistoricalMembershipAndGrades](../JUnit.json) 收录 | **直接覆盖**　8 名成员按加入时的两个班分组。转班保留原分组。 |
| 16 | S14 加入成员<br>¶52–54 | `workspace/WorkspaceController.java#addBulk`<br>`workspace/WorkspaceController.java#addOne`<br>`app.js#openBulk` | [WT.bulkPreview](../JUnit.json) 收录<br>[WT.bulkExecute](../JUnit.json) 收录<br>[WT.addExistingMember](../JUnit.json) 收录 | **部分覆盖**　预览后新增 6 人、跳过 4 人，单人重复返回 409。后加学生不自动入课的提示只核对源码。 |
| 17 | S15 移除成员<br>¶55–57 | `workspace/WorkspaceController.java#removeMember` | [WT.removeMemberWithoutScore](../JUnit.json) 收录<br>[WT.removeMemberWithDraftScore](../JUnit.json) 收录<br>[WT.removeMemberFromLockedSheet](../JUnit.json) 收录 | **直接覆盖**　无成绩可移除。草稿成绩、锁定分别触发 HAS_DRAFT_SCORE、SHEET_LOCKED。 |
| 18 | S16 录入成绩（草稿）<br>¶58–60 | `workspace/WorkspaceController.java#saveDraft`<br>`app.js#saveDraft` | [WT.saveDraftSucceeds](../JUnit.json) 收录<br>[WT.invalidScoreRejected](../JUnit.json) 收录<br>[WT.rejectedWriteDoesNotPersist](../JUnit.json) 收录 | **部分覆盖**　版本 6 升 7，非法行定位且拒写。当前仅提交修改行并保留其他页，与原定整张覆盖不同。 |
| 19 | S17 清空即恢复未录入<br>¶61–63 | `workspace/WorkspaceController.java#saveDraft`<br>`app.js#renderScoresTab` | [WT.clearingBecomesNull](../JUnit.json) 收录<br>[WT.nullIsNotZero](../JUnit.json) 收录<br>[E.test_workspace_null_vs_zero](../browser/e2e_test.json) 通过 | **部分覆盖**　清空后读回 null，界面区分 0 与空。未联测清空后所有统计项。 |
| 20 | S18 并发冲突处理<br>¶64–66 | `workspace/WorkspaceController.java#saveDraft`<br>`score-editor.js#conflict` | [WT.staleVersionRejected](../JUnit.json) 收录<br>[SI.test_two_reviewers_preserve_unrelated_changes_and_block_stale_publication](../browser/score_editor_ui_test.json) 通过 | **部分覆盖**　旧版本返回 409 STALE_VERSION。界面提供仅暂存本次修改和放弃修改加载最新值，按钮文案有别。 |
| 21 | S19 最终确认<br>¶67–69 | `workspace/WorkspaceController.java#confirm`<br>`app.js#renderScoresTab` | [WT.confirmLocksSheet](../JUnit.json) 收录<br>[WT.confirmWithMissingScoresRejected](../JUnit.json) 收录<br>[RA.outOfRangeHistoricalScoresAndMissingMarksAreReportedTogetherWithoutPublishing](../JUnit.json) 收录<br>[E.test_demo_chain_save_confirm_then_student_sees_score](../browser/e2e_test.json) 通过 | **部分覆盖**　确认后原单只读、学生可见。缺分及越界拒绝。未单独验证缺分恰在另一分页的组合。 |
| 22 | S20 锁定后拒绝写入<br>¶70–72 | `workspace/WorkspaceController.java#saveDraft`<br>`workspace/WorkspaceController.java#confirm` | [WT.confirmLocksSheet](../JUnit.json) 收录 | **直接覆盖**　原成绩单再次暂存返回 409 SHEET_LOCKED 且 noWrite 为真。审批更正另行处理。 |
| 23 | S20 锁定后拒绝写入<br>¶74–76 | `workspace/WorkspaceController.java#saveDraft`<br>`workspace/WorkspaceController.java#confirm` | [WT.confirmLocksSheet](../JUnit.json) 收录 | **直接覆盖**　原文重复，复用第 70–72 段的同一用例，不重复计算独立证据。 |
| 24 | S22 课程统计<br>¶77–79 | `course/CourseController.java#list`<br>`app.js#renderCourses` | [CT.statsFollowBr13](../JUnit.json) 收录<br>[CT.zeroStatsAreRealZeros](../JUnit.json) 收录<br>[E.test_course_list_stats](../browser/e2e_test.json) 通过<br>[LI.test_catalog_visible_course_statistics_including_zero[320]](../browser/learning_ui_test.json) 通过<br>[LI.test_catalog_visible_course_statistics_including_zero[375]](../browser/learning_ui_test.json) 通过<br>[LI.test_catalog_visible_course_statistics_including_zero[768]](../browser/learning_ui_test.json) 通过<br>[LI.test_catalog_visible_course_statistics_including_zero[1280]](../browser/learning_ui_test.json) 通过 | **直接覆盖**　核对本人四门课程。卡片和列表在四种宽度下逐门验证学生数、未录入和不及格。含 4 / 1 / 2、0 / 0 / 0 两个原例。 |
| 25 | S23 修改课程信息（候选·挂起）<br>¶80–82 | `course/CourseController.java#edit`<br>`app.js#openCreateCourse` | [CL.onlyOwnerMayCorrectUnusedUnassignedCourseAndStaleFormCannotOverwrite](../JUnit.json) 收录 | **挂起**　原文 Q01 与 BR07 冲突，要求挂起。现版另有受限纠错，相关用例不计原故事验收。 |
| 26 | S24 学生查看归属<br>¶83–85 | `student/StudentSelfController.java#me`<br>`gradebook.js#transcript` | [ST.currentIdentity](../JUnit.json) 收录<br>[ST.unassignedStudent](../JUnit.json) 收录 | **部分覆盖**　接口断言学号、当前班级及未分班标签。个人成绩单有同屏显示，未单独做未分班界面断言。 |
| 27 | S25 学生查看成绩状态<br>¶86–88 | `student/StudentSelfController.java#courses`<br>`student-catalog.js#row` | [ST.failingScore](../JUnit.json) 收录<br>[ST.zeroScoreIsRealScore](../JUnit.json) 收录<br>[ST.unpublishedNeverLeaksDraft](../JUnit.json) 收录<br>[LI.test_student_course_detail_unpublished_and_zero](../browser/learning_ui_test.json) 通过<br>[E.test_demo_chain_save_confirm_then_student_sees_score](../browser/e2e_test.json) 通过 | **部分覆盖**　验证 42、0、未公布及公布后读分。演示链使用 78，未按 88.5 逐字核对列表标签。 |

## 复核与更新

在本目录用 Python 3.10 以上执行 `python -B -X utf8 trace.py`。默认只读，核对上级目录的 JUnit.json 和 browser 清单，再逐字比对结果。更换同结构的测试记录后，用 `python -B -X utf8 trace.py --update` 更新本页与 results.json。脚本不重新运行测试，覆盖判断由人工核对后维护在 [mapping.txt](mapping.txt)。可用 `--round` 指向验收轮次目录，用 `--root` 指向项目根目录。

原项目在场时核对原文、编号分歧及源码符号。只有交付包时可按随附段落和清单复算。以下缩写对应测试类或浏览器脚本。

- AT　auth.AuthApiTest
- DT　directory.DirectoryApiTest
- CT　course.CourseApiTest
- WT　workspace.WorkspaceApiTest
- ST　student.StudentSelfApiTest
- RT　workspace.RosterIntegrityTest
- OT　directory.DirectoryOperationsTest
- CL　campus.CourseLifecycleTest
- RA　workspace.RosterAnomalyTest
- E　e2e_test
- WI　workspace_ui_test
- DF　directory_flow_test
- SI　score_editor_ui_test
- LI　learning_ui_test
