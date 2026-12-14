# Java 接口实测

- 验证时工作区 9289f4221c8c6657ce5175c7a9ef91a06a5d71cb
- 被测 JAR SHA-256 为 c391274e440df24c7eb9c130a9b3f6dde3ed4cf39fb1049dad5a899c13ca976f
- 验证时间 2026-12-14T07:15:40+00:00
- 通过 **72 / 72** 项。每行对应上述同一构建。
- 连续两周样例逐一预检了 25 个候选。按相同顺序，第 14 次预检找到第三个可用时间，一次建议请求返回相同的前三项。只比较该样例的请求次数。

在独立 JVM 和临时 H2 教学库上，按 Spring 运行时的应用控制器映射枚举 HTTP 方法和路径。别名分别验证，同一接口重复调用只计一次。每行列出最后一次成功调用所在的流程。必须同时通过响应校验和本流程的业务断言。拒绝请求用来验证保护条件，不计为成功。该比例仅代表接口覆盖，无法替代网页操作、并发、性能或生产验收。

| 方法 | 路径 | Java 处理方法 | HTTP | 通过的流程 |
|---|---|---|---|---|
| POST | /api/auth/login | AuthController#login | 200 | 开课、培养要求、递补与交接 |
| POST | /api/auth/logout | AuthController#logout | 200 | 注册、会话撤销与改密 |
| GET | /api/auth/options | AuthController#options | 200 | 注册、会话撤销与改密 |
| PUT | /api/auth/password | AuthController#changePassword | 200 | 注册、会话撤销与改密 |
| POST | /api/auth/register | AuthController#register | 200 | 注册、会话撤销与改密 |
| GET | /api/auth/sessions | AuthController#sessions | 200 | 注册、会话撤销与改密 |
| POST | /api/auth/sessions/revoke-others | AuthController#revokeOthers | 200 | 注册、会话撤销与改密 |
| DELETE | /api/auth/sessions/{sessionId} | AuthController#revokeSession | 200 | 注册、会话撤销与改密 |
| POST | /api/campus/courses/{id}/handoff | CampusController#handoff | 200 | 开课、培养要求、递补与交接 |
| GET | /api/campus/directory | CampusController#directory | 200 | 教师停用、建班与转班 |
| POST | /api/campus/notices/{id}/read | CampusController#read | 200 | 复核、更正与历史成绩单 |
| POST | /api/campus/offerings | CampusController#offering | 200 | 开课、培养要求、递补与交接 |
| GET | /api/campus/overview | CampusController#overview | 200 | 复核、更正与历史成绩单 |
| PUT | /api/campus/programs/{classId} | CampusController#program | 200 | 教师停用、建班与转班 |
| POST | /api/campus/students/{id}/transfer | CampusController#transfer | 200 | 教师停用、建班与转班 |
| POST | /api/campus/teachers | CampusController#staff | 200 | 教师停用、建班与转班 |
| PUT | /api/campus/teachers/{id}/state | CampusController#state | 200 | 教师停用、建班与转班 |
| POST | /api/campus/terms | CampusController#term | 200 | 开课、培养要求、递补与交接 |
| GET | /api/classes | ClassController#list | 200 | 教师停用、建班与转班 |
| POST | /api/classes | ClassController#create | 201 | 教师停用、建班与转班 |
| DELETE | /api/classes/{classId} | ClassController#delete | 200 | 教师停用、建班与转班 |
| PATCH | /api/classes/{classId} | ClassController#rename | 200 | 教师停用、建班与转班 |
| GET | /api/classes/{classId}/students | ClassController#students | 200 | 教师停用、建班与转班 |
| POST | /api/course-covers/suggest | CoverController#suggest | 200 | 课程封面与成员增删 |
| GET | /api/me | AuthController#me | 200 | 注册、会话撤销与改密 |
| POST | /api/results/changes | ReviewController#propose | 200 | 复核、更正与历史成绩单 |
| POST | /api/results/changes/{id}/decision | ReviewController#decide | 200 | 复核、更正与历史成绩单 |
| GET | /api/results/curriculum | CurriculumController#list | 200 | 开课、培养要求、递补与交接 |
| POST | /api/results/curriculum | CurriculumController#assign | 200 | 开课、培养要求、递补与交接 |
| POST | /api/results/curriculum/remove | CurriculumController#remove | 200 | 开课、培养要求、递补与交接 |
| GET | /api/results/records | ReviewController#records | 200 | 复核、更正与历史成绩单 |
| POST | /api/results/reviews | ReviewController#ask | 200 | 复核、更正与历史成绩单 |
| POST | /api/results/reviews/{id}/reply | ReviewController#answer | 200 | 复核、更正与历史成绩单 |
| GET | /api/results/transcript | TranscriptController#current | 200 | 复核、更正与历史成绩单 |
| POST | /api/results/transcript/{termId} | TranscriptController#archive | 200 | 复核、更正与历史成绩单 |
| GET | /api/results/transcript/{termId}/{revision} | TranscriptController#version | 200 | 复核、更正与历史成绩单 |
| GET | /api/results/weights | ComponentController#list | 200 | 草稿、公布、分项与导出 |
| PUT | /api/results/weights/{sheetId} | ComponentController#save | 200 | 草稿、公布、分项与导出 |
| GET | /api/schedule | ScheduleController#board | 200 | 跨周排课、调课与点名 |
| GET | /api/schedule/attendance/{sessionId} | ScheduleController#roster | 200 | 跨周排课、调课与点名 |
| POST | /api/schedule/attendance/{sessionId} | ScheduleController#attend | 200 | 跨周排课、调课与点名 |
| GET | /api/schedule/enroll | ScheduleController#catalog | 200 | 开课、培养要求、递补与交接 |
| DELETE | /api/schedule/enroll/{courseId} | ScheduleController#withdraw | 200 | 开课、培养要求、递补与交接 |
| POST | /api/schedule/enroll/{courseId} | ScheduleController#enroll | 200 | 开课、培养要求、递补与交接 |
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
| GET | /api/teacher/courses | CourseController#list | 200 | 开课、培养要求、递补与交接 |
| POST | /api/teacher/courses | CourseController#create | 201 | 课程封面与成员增删 |
| DELETE | /api/teacher/courses/{courseId} | CourseController#delete | 200 | 课程封面与成员增删 |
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
