# Java 接口实测

- 验证时工作区 b758f4100b9f31e41f62ecb853ecef5d5413256b（含未提交改动）
- 被测 JAR SHA-256 为 891064a596c3a65f5dba112a75fa1097c5e425d7174b9c999d50616b4823c300
- 验证时间 2026-12-23T12:00:57+00:00
- 通过 **104 / 104** 项。每行对应上述同一构建。
- 连续两周样例逐一预检了 25 个候选。按相同顺序，第 14 次预检找到第三个可用时间，一次建议请求按少调时间返回相同的前三项。只比较该样例的请求次数。
- 另核对原教室全部起点的起止时间与冲突周。目标班满员时换班失败，原班名额保留。教务扩容并拒绝过期提交后，换班成功，原班按序递补。逐个账号重新读取名册。
- 错开时段实测 30 组，均保留最近可行项且与逐分钟枚举的最佳覆盖及调整量一致。其中 30 组比仅按距离排序覆盖更多不同分钟。以上为同一课表下不同起点与时长的教学样例。
- 缓考学生的补考申请被驳回后，学生成绩单、历史版本、学习进度、教师成绩册版本和导出内容均保持原样。

在独立 JVM 和隔离的 MySQL 8.4.11 教学库，Windows 临时实例上，按 Spring 运行时的应用控制器映射枚举 HTTP 方法和路径。别名分别验证，同一接口重复调用只计一次。每行列出最后一次成功调用所在的流程。必须同时通过响应校验和本流程的业务断言。拒绝请求用来验证保护条件，不计为成功。该比例仅代表接口覆盖，无法替代网页操作、并发、性能或生产验收。

| 方法 | 路径 | Java 处理方法 | HTTP | 通过的流程 |
|---|---|---|---|---|
| GET | /api/academic | AcademicController#desk | 200 | 学分审批与热门课预选抽签 |
| POST | /api/academic/lotteries | AcademicController#start | 200 | 学分审批与热门课预选抽签 |
| POST | /api/academic/lotteries/{course}/draw | AcademicController#draw | 200 | 学分审批与热门课预选抽签 |
| PUT | /api/academic/lotteries/{course}/entry | AcademicController#enter | 200 | 学分审批与热门课预选抽签 |
| PUT | /api/academic/policies | AcademicController#policy | 200 | 学分审批与热门课预选抽签 |
| POST | /api/academic/requests | AcademicController#apply | 200 | 学分审批与热门课预选抽签 |
| POST | /api/academic/requests/{id}/decision | AcademicController#decide | 200 | 学分审批与热门课预选抽签 |
| POST | /api/auth/assisted-recovery | AuthController#assistedRecovery | 200 | 批量开课、跨学期复制与教务协助恢复 |
| POST | /api/auth/login | AuthController#login | 200 | 学分审批与热门课预选抽签 |
| POST | /api/auth/logout | AuthController#logout | 200 | 注册、会话撤销与改密 |
| GET | /api/auth/options | AuthController#options | 200 | 注册、会话撤销与改密 |
| PUT | /api/auth/password | AuthController#changePassword | 200 | 注册、会话撤销与改密 |
| POST | /api/auth/recover | AuthController#recover | 200 | 批量开课、跨学期复制与教务协助恢复 |
| POST | /api/auth/recovery-code | AuthController#issueCode | 200 | 注册、会话撤销与改密 |
| POST | /api/auth/register | AuthController#register | 200 | 注册、会话撤销与改密 |
| GET | /api/auth/sessions | AuthController#sessions | 200 | 注册、会话撤销与改密 |
| POST | /api/auth/sessions/revoke-others | AuthController#revokeOthers | 200 | 注册、会话撤销与改密 |
| DELETE | /api/auth/sessions/{sessionId} | AuthController#revokeSession | 200 | 注册、会话撤销与改密 |
| POST | /api/campus/courses/{id}/handoff | CampusController#handoff | 200 | 开课、培养要求、递补与交接 |
| GET | /api/campus/directory | CampusController#directory | 200 | 教师停用、建班与转班 |
| GET | /api/campus/history | CampusController#history | 200 | 教师停用、建班与转班 |
| GET | /api/campus/notices | CampusController#notices | 200 | 复核、更正与历史成绩单 |
| POST | /api/campus/notices/{id}/read | CampusController#read | 200 | 复核、更正与历史成绩单 |
| POST | /api/campus/offerings | CampusController#offering | 200 | 学分审批与热门课预选抽签 |
| POST | /api/campus/offerings/batch | CourseBatchController#createOfferings | 200 | 批量开课、跨学期复制与教务协助恢复 |
| POST | /api/campus/offerings/batch/preview | CourseBatchController#previewOfferings | 200 | 批量开课、跨学期复制与教务协助恢复 |
| GET | /api/campus/offerings/batch/sources | CourseBatchController#sources | 200 | 批量开课、跨学期复制与教务协助恢复 |
| PUT | /api/campus/offerings/{id} | CampusController#editOffering | 200 | 开课、培养要求、递补与交接 |
| GET | /api/campus/overview | CampusController#overview | 200 | 批量开课、跨学期复制与教务协助恢复 |
| DELETE | /api/campus/programs/{classId} | CampusController#release | 200 | 教师停用、建班与转班 |
| PUT | /api/campus/programs/{classId} | CampusController#program | 200 | 教师停用、建班与转班 |
| POST | /api/campus/students/{id}/transfer | CampusController#transfer | 200 | 教师停用、建班与转班 |
| POST | /api/campus/teachers | CampusController#staff | 200 | 教师停用、建班与转班 |
| PUT | /api/campus/teachers/{id}/state | CampusController#state | 200 | 教师停用、建班与转班 |
| POST | /api/campus/terms | CampusController#term | 200 | 学分审批与热门课预选抽签 |
| GET | /api/classes | ClassController#list | 200 | 教师停用、建班与转班 |
| POST | /api/classes | ClassController#create | 201 | 教师停用、建班与转班 |
| DELETE | /api/classes/{classId} | ClassController#delete | 200 | 教师停用、建班与转班 |
| PATCH | /api/classes/{classId} | ClassController#rename | 200 | 教师停用、建班与转班 |
| GET | /api/classes/{classId}/students | ClassController#students | 200 | 教师停用、建班与转班 |
| POST | /api/course-covers/suggest | CoverController#suggest | 200 | 课程封面与成员增删 |
| GET | /api/lessons/course/{courseId} | LessonController#index | 200 | 按课次发布、折角、讲解和作业修订 |
| GET | /api/lessons/growth/archive | LessonController#growth | 200 | 按课次发布、折角、讲解和作业修订 |
| GET | /api/lessons/{sessionId} | LessonController#detail | 200 | 按课次发布、折角、讲解和作业修订 |
| PUT | /api/lessons/{sessionId} | LessonController#edit | 200 | 按课次发布、折角、讲解和作业修订 |
| PUT | /api/lessons/{sessionId}/study | LessonController#respond | 200 | 按课次发布、折角、讲解和作业修订 |
| GET | /api/lessons/{sessionId}/work | LessonController#work | 200 | 按课次发布、折角、讲解和作业修订 |
| GET | /api/lessons/{sessionId}/work/{workId} | LessonController#history | 200 | 按课次发布、折角、讲解和作业修订 |
| PUT | /api/lessons/{sessionId}/work/{workId} | LessonController#review | 200 | 按课次发布、折角、讲解和作业修订 |
| GET | /api/live | LiveController#changes | 200 | 按课次发布、折角、讲解和作业修订 |
| GET | /api/me | AuthController#me | 200 | 批量开课、跨学期复制与教务协助恢复 |
| POST | /api/results/changes | ReviewController#propose | 200 | 草稿、公布、分项与导出 |
| POST | /api/results/changes/{id}/decision | ReviewController#decide | 200 | 草稿、公布、分项与导出 |
| GET | /api/results/changes/{id}/impact | ReviewController#impact | 200 | 草稿、公布、分项与导出 |
| GET | /api/results/curriculum | CurriculumController#list | 200 | 开课、培养要求、递补与交接 |
| POST | /api/results/curriculum | CurriculumController#assign | 200 | 开课、培养要求、递补与交接 |
| POST | /api/results/curriculum/remove | CurriculumController#remove | 200 | 开课、培养要求、递补与交接 |
| GET | /api/results/records | ReviewController#records | 200 | 复核、更正与历史成绩单 |
| POST | /api/results/reviews | ReviewController#ask | 200 | 复核、更正与历史成绩单 |
| POST | /api/results/reviews/{id}/reply | ReviewController#answer | 200 | 复核、更正与历史成绩单 |
| GET | /api/results/transcript | TranscriptController#current | 200 | 草稿、公布、分项与导出 |
| POST | /api/results/transcript/{termId} | TranscriptController#archive | 200 | 复核、更正与历史成绩单 |
| GET | /api/results/transcript/{termId}/{revision} | TranscriptController#version | 200 | 复核、更正与历史成绩单 |
| GET | /api/results/weights | ComponentController#list | 200 | 草稿、公布、分项与导出 |
| PUT | /api/results/weights/{sheetId} | ComponentController#save | 200 | 草稿、公布、分项与导出 |
| GET | /api/schedule | ScheduleController#board | 200 | 跨周排课、调课与点名 |
| GET | /api/schedule/attendance/{sessionId} | ScheduleController#roster | 200 | 跨周排课、调课与点名 |
| POST | /api/schedule/attendance/{sessionId} | ScheduleController#attend | 200 | 跨周排课、调课与点名 |
| GET | /api/schedule/clock | ScheduleController#clock | 200 | 跨周排课、调课与点名 |
| GET | /api/schedule/enroll | ScheduleController#catalog | 200 | 跨周排课、调课与点名 |
| DELETE | /api/schedule/enroll/{courseId} | ScheduleController#withdraw | 200 | 开课、培养要求、递补与交接 |
| POST | /api/schedule/enroll/{courseId} | ScheduleController#enroll | 200 | 开课、培养要求、递补与交接 |
| GET | /api/schedule/enroll/{courseId}/sessions | ScheduleController#meetings | 200 | 跨周排课、调课与点名 |
| POST | /api/schedule/rooms | ScheduleController#addRoom | 200 | 跨周排课、调课与点名 |
| POST | /api/schedule/sessions | ScheduleController#create | 200 | 跨周排课、调课与点名 |
| PUT | /api/schedule/sessions/{sessionId} | ScheduleController#move | 200 | 跨周排课、调课与点名 |
| POST | /api/schedule/suggestions | ScheduleController#suggest | 200 | 跨周排课、调课与点名 |
| DELETE | /api/schedule/waitlist/{courseId} | ScheduleController#cancel | 200 | 开课、培养要求、递补与交接 |
| POST | /api/schedule/waitlist/{courseId} | ScheduleController#promote | 200 | 开课、培养要求、递补与交接 |
| POST | /api/student-accounts | StudentController#create | 201 | 教师停用、建班与转班 |
| POST | /api/student-accounts/import | StudentController#importStudents | 201 | 教师停用、建班与转班 |
| GET | /api/student/courses | StudentSelfController#courses | 200 | 草稿、公布、分项与导出 |
| GET | /api/student/me | StudentSelfController#me | 200 | 复核、更正与历史成绩单 |
| DELETE | /api/students/{studentId} | StudentController#delete | 200 | 教师停用、建班与转班 |
| PATCH | /api/students/{studentId}/class | StudentController#transferStudent | 200 | 教师停用、建班与转班 |
| GET | /api/teacher/audit | GradeAuditController#list | 200 | 草稿、公布、分项与导出 |
| GET | /api/teacher/courses | CourseController#list | 200 | 批量开课、跨学期复制与教务协助恢复 |
| POST | /api/teacher/courses | CourseController#create | 201 | 课程封面与成员增删 |
| POST | /api/teacher/courses/batch | CourseBatchController#createCourses | 200 | 批量开课、跨学期复制与教务协助恢复 |
| POST | /api/teacher/courses/batch/preview | CourseBatchController#previewCourses | 200 | 批量开课、跨学期复制与教务协助恢复 |
| DELETE | /api/teacher/courses/{courseId} | CourseController#delete | 200 | 课程封面与成员增删 |
| PUT | /api/teacher/courses/{courseId} | CourseController#edit | 200 | 课程封面与成员增删 |
| PUT | /api/teacher/courses/{courseId}/cover | CoverController#save | 200 | 课程封面与成员增删 |
| GET | /api/teacher/courses/{courseId}/members | WorkspaceController#members | 200 | 课程封面与成员增删 |
| POST | /api/teacher/courses/{courseId}/members | WorkspaceController#addOne | 200 | 课程封面与成员增删 |
| POST | /api/teacher/courses/{courseId}/members/bulk | WorkspaceController#addBulk | 200 | 课程封面与成员增删 |
| DELETE | /api/teacher/courses/{courseId}/members/{studentId} | WorkspaceController#removeMember | 200 | 课程封面与成员增删 |
| POST | /api/teacher/courses/{courseId}/members:bulk | WorkspaceController#addBulk | 200 | 课程封面与成员增删 |
| GET | /api/teacher/courses/{courseId}/scoresheets/{groupId} | WorkspaceController#scoresheet | 200 | 草稿、公布、分项与导出 |
| PUT | /api/teacher/courses/{courseId}/scoresheets/{groupId} | WorkspaceController#saveDraft | 200 | 草稿、公布、分项与导出 |
| POST | /api/teacher/courses/{courseId}/scoresheets/{groupId}/confirm | WorkspaceController#confirm | 200 | 草稿、公布、分项与导出 |
| GET | /api/teacher/courses/{courseId}/scoresheets/{groupId}/export | GradebookController#export | 200 | 草稿、公布、分项与导出 |
| PUT | /api/teacher/courses/{courseId}/scoresheets/{groupId}/feedback/{studentId} | GradebookController#feedback | 200 | 草稿、公布、分项与导出 |
| GET | /api/teacher/gradebook | GradebookController#board | 200 | 草稿、公布、分项与导出 |

## 迁移与大列表

使用当前 JAR 将空库迁至 V4 并写入合成数据，随后升级至 V11。核对离班申请归档、在读申请和已点名快照。再分别新增 1,001 个教学班和 1,001 条通知。首批 20 门课的本机 HTTP 请求用时 148.2 毫秒，未嵌入课次。验证目录第 51 页、通知第 41 页、旧通知检索和已读后全局未读数。此耗时为单次观测，不代表浏览器渲染或学校网络性能。
