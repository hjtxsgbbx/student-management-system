# 关键页面操作与回查

自动复测覆盖 19 个场景，逐一匹配 25 个浏览器用例。使用隔离 H2 教学库，准备数据时会调用接口，故障用例会模拟网络异常。场景由项目组挑选，课堂功能等级和人工验收结果另行登记。

- 生成时间 2026-12-23T12:05:06+00:00
- 被测 JAR SHA-256 为 `891064a596c3a65f5dba112a75fa1097c5e425d7174b9c999d50616b4823c300`
- 在 backend 目录运行 `python -B -X utf8 "../02-交付报告/2026-12-23-迭代验收/第十二轮/check_ui.py" --jar 受测包 --out 新目录`。下表从本轮 pytest XML 中核对，用例名按 `tools/文件名（省略 .py）::测试函数[参数]` 查找。

| 角色与场景 | 本轮通过的检查 | 用例 |
|---|---|---|
| 教师 · 批量开课 | 定位重复行，编辑使旧预览失效。重新核对后仅出现新清单中的甲、丙两门课。 | `course_batch_ui_test::test_teacher_batch_maps_lines_and_keeps_edited_preview_closed` |
| 教务 → 新教师 · 跨学期复制 | 无效日期阻止保存。复制两门历史课程后，新教师看到两门待加入成员的课。 | `course_batch_ui_test::test_office_batch_copy_is_empty_and_uses_the_new_teacher` |
| 排课 · 跨周冲突 | 第二周冲突时拒绝原安排，核对备选时段，保存后到学生课表回查。 | `schedule_ui_test::test_conflict_in_second_week_to_student_timetable` |
| 排课 · 保留无冲突周 | 仅改冲突周，并复查采用建议后又发生占用的情形。 | `schedule_ui_test::test_conflict_weeks_preserve_unaffected_sessions`<br>`schedule_ui_test::test_conflict_weeks_recheck_on_race` |
| 排课 · 各周没有共同起点 | 分周选择前后两个时段，保留原本可行的周。核对师生课表，另验抢占整批拒绝与无解日期。 | `schedule_ui_test::test_weekly_plan_no_common_start_and_student_readback`<br>`schedule_ui_test::test_weekly_plan_late_conflict_is_atomic_and_explains_blocked_week` |
| 审批 · 排课草稿交给教务 | 预检后变更规则，禁止直存和混合批次。教师申请后教务批准，确认唯一课次，带入调课草稿。 | `schedule_ui_test::test_approval_required_before_import_and_after_policy_change` |
| 审批 · 重新确认原课次 | 教务先改期，教师刷新后必须重新选择原课次。保留理由与目标时段，并核对补课时教学班的变更。 | `academic_ui_test::test_rescheduled_session_requires_reselection_before_request`<br>`academic_ui_test::test_teachers_review_changes_before_writing` |
| 教师 → 教务 · 多周清单 | 前两周分别移动，第三周保留。生成清单不落库，教务预检后遇抢占整批拒绝，重新确认后教师读回三周。 | `schedule_ui_test::test_office_rechecks_teacher_weekly_handoff` |
| 教师 → 教务 · 站内送审 | 教师提交三周安排与理由，教务逐周核对后一次批准。批准前课表不变，批准后教师与教务重载核对。 | `schedule_ui_test::test_weekly_office_online_request` |
| 教师 · 驳回后重新核对 | 第三周再次被占，保留修改的理由并重查。写入后丢失回执，不显示成功或编造申请号。 | `schedule_ui_test::test_rejected_weeks_retry_rechecks_and_preserves_reason` |
| 学生 · 候补递补 | 两人申请一个名额。第一人退课后，候补第一位刷新页面可退课。 | `schedule_ui_test::test_students_wait_for_one_place_and_receive_it_on_withdrawal` |
| 学生 · 安全换班 | 他人抢先占位时原席保留。席位释放后用键盘换班，回原班查新去向。 | `schedule_ui_test::test_switch_sections_from_filtered_target_retains_original_seat_on_race` |
| 教务 · 选退课追溯 | 旧标签页无法撤销新一轮选课。按请求号查到同一次退课和候补转正两条记录。 | `academic_ui_test::test_roster_history_protects_old_tabs` |
| 教师 ↔ 教务 · 删除班级 | 关联必修课的班级不能直接删除。教务解除要求及归属后，教师删除并核对列表。 | `academic_ui_test::test_protected_class_requires_explicit_release` |
| 教师 · 跨页录分 | 121 人中定位第 3 页漏分，补录 68.5，公布后刷新，核对锁定和 121 / 121。 | `learning_ui_test::test_paste_saves_across_all_pages_without_touching_other_members` |
| 教师 → 学生 · 公布与打印 | 另一会话自动显示 78.0 分，成绩单显示评语并能生成 PDF。 | `gradebook_e2e_test::test_publish_feedback_refresh_and_print_same_student` |
| 学生 → 教师 → 教务 · 复核 | 答复后原分仍为 42。批准后学生看到 82.5，按版本核对两份成绩单。 | `results_ui_test::test_review_reply_correction_and_versioned_transcript` |
| 教务 · 审批断网与乱序 | 提交后模拟断连和网关错误，交换两次回查的到达顺序，核实已处理项不会重回待办。 | `results_ui_test::test_empty_next_opinion_and_lost_decision_receipt[disconnect]`<br>`results_ui_test::test_empty_next_opinion_and_lost_decision_receipt[gateway]`<br>`results_ui_test::test_late_gateway_read_cannot_reopen_a_completed_decision[oldest_first]`<br>`results_ui_test::test_late_gateway_read_cannot_reopen_a_completed_decision[newest_first]` |
| 师生 · 作业修订与回访 | 跟踪课次发布、自测、退回修订与回访。学生成长档案显示自己的反馈，隐藏同桌反馈。 | `lessons_ui_test::test_lesson_cycle` |

本表含整组复跑，首次运行有 3 个用例未通过。详见 [首轮记录](../first-run/README.md)。
